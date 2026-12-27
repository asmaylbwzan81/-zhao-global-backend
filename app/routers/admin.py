"""
ZHAO Admin — login, "who am I", Suppliers/Products, (Step 3) triggering a
CJdropshipping import into staging, and (Step 5) approving/rejecting a
staged item into the real catalog.

Approve/reject is intentionally open to ANY authenticated admin account —
both Ismail's and his brother's — there is no owner-only restriction here:
either of them can review and approve products.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_admin
from app.db import get_db
from app.models import AdminUser, Supplier, Product, SupplierProduct, SyncRevision
from app.schemas import (
    LoginRequest, LoginResponse, MeResponse, SupplierOut, ProductOut,
    ImportJobRequest, ImportJobOut, SupplierProductOut,
    ReviewDecisionRequest, ReviewDecisionOut,
    SyncRevisionOut, SyncLogOut, AdminUserOut,
)
from app.security import verify_password, create_access_token
from app.services.imports import run_cj_import, get_or_create_cj_supplier
from app.services.products import (
    approve_supplier_product, reject_supplier_product,
    approve_sync_revision, reject_sync_revision,
)
from app.services.sync import run_price_sync

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(AdminUser).where(AdminUser.username == body.username))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(body.password, user.password_hash):
        # Same error for "no such user" and "wrong password" — never reveal
        # which one it was.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    token = create_access_token(subject=user.username, role=user.role)
    return LoginResponse(access_token=token, username=user.username, role=user.role)


@router.get("/me", response_model=MeResponse)
async def me(current=Depends(get_current_admin)):
    return MeResponse(username=current["sub"], role=current["role"])


@router.get("/suppliers", response_model=list[SupplierOut])
async def list_suppliers(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    result = await db.execute(select(Supplier))
    return result.scalars().all()


@router.get("/products", response_model=list[ProductOut])
async def list_products(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    result = await db.execute(select(Product))
    return result.scalars().all()


@router.post("/import-jobs", response_model=ImportJobOut)
async def trigger_cj_import(
    body: ImportJobRequest,
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    """Searches CJdropshipping for `keyword` and writes results into the
    STAGING table only (supplier_products). Nothing here is customer-visible
    — promoting a staged item into the real catalog is a separate, manual
    step in Step 5."""
    supplier = await get_or_create_cj_supplier(db)
    job = await run_cj_import(db, supplier, body.keyword, body.max_items)
    return job


@router.get("/supplier-products", response_model=list[SupplierProductOut])
async def list_staged_products(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    """Staged items NOT YET reviewed — once an admin approves or rejects
    one, it drops off this list (it has a Product row now, reviewed or
    not) so the review queue only ever shows what's actually pending."""
    reviewed_ids = select(Product.supplier_product_id).where(
        Product.supplier_product_id.is_not(None)
    )
    result = await db.execute(
        select(SupplierProduct).where(SupplierProduct.id.not_in(reviewed_ids))
    )
    return result.scalars().all()


async def _get_staged_product_or_404(db: AsyncSession, supplier_product_id: int) -> SupplierProduct:
    result = await db.execute(
        select(SupplierProduct).where(SupplierProduct.id == supplier_product_id)
    )
    supplier_product = result.scalar_one_or_none()
    if supplier_product is None:
        raise HTTPException(status_code=404, detail="Staged product not found")
    return supplier_product


@router.post("/supplier-products/{supplier_product_id}/approve", response_model=ReviewDecisionOut)
async def approve_staged_product(
    supplier_product_id: int,
    body: ReviewDecisionRequest,
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    """Either admin account (owner or importer) may approve — see the
    module docstring. Computes base_cost_usd/retail_price_usd through the
    Step 4 pricing engine, then makes the item customer-visible (Step 6
    is what actually wires that into the storefront app)."""
    supplier_product = await _get_staged_product_or_404(db, supplier_product_id)
    product = await approve_supplier_product(
        db,
        supplier_product,
        admin_username=current["sub"],
        shipping_cost_usd=body.shipping_cost_usd,
        margin_percent=body.margin_percent,
    )
    return product


@router.post("/supplier-products/{supplier_product_id}/reject", response_model=ReviewDecisionOut)
async def reject_staged_product(
    supplier_product_id: int,
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    supplier_product = await _get_staged_product_or_404(db, supplier_product_id)
    product = await reject_supplier_product(db, supplier_product, admin_username=current["sub"])
    return product


# ---------------------------------------------------------------------------
# Step 7: scheduled price sync — review queue for detected supplier price
# changes. Same open-to-either-admin rule as the Step 5 review queue above.
# ---------------------------------------------------------------------------

@router.post("/sync/run-now", response_model=SyncLogOut)
async def trigger_price_sync_now(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    """Manually trigger a price-sync run (the same thing the background
    scheduler runs automatically every few hours). Never changes a live
    Product's price by itself — it only ever creates pending SyncRevision
    rows, below, for a human to approve or reject."""
    log = await run_price_sync(db)
    return log


@router.get("/sync-revisions", response_model=list[SyncRevisionOut])
async def list_sync_revisions(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    """Pending price changes found by the sync, waiting for a decision."""
    result = await db.execute(
        select(SyncRevision, Product.name)
        .join(Product, SyncRevision.product_id == Product.id)
        .where(SyncRevision.status == "pending")
    )
    return [
        SyncRevisionOut(
            id=revision.id,
            product_id=revision.product_id,
            product_name=product_name,
            old_retail_price_usd=revision.old_retail_price_usd,
            new_retail_price_usd=revision.new_retail_price_usd,
            change_percent=revision.change_percent,
            status=revision.status,
        )
        for revision, product_name in result.all()
    ]


async def _get_sync_revision_or_404(db: AsyncSession, revision_id: int) -> SyncRevision:
    result = await db.execute(select(SyncRevision).where(SyncRevision.id == revision_id))
    revision = result.scalar_one_or_none()
    if revision is None:
        raise HTTPException(status_code=404, detail="Sync revision not found")
    if revision.status != "pending":
        raise HTTPException(status_code=409, detail="This revision was already reviewed")
    return revision


@router.post("/sync-revisions/{revision_id}/approve", response_model=ReviewDecisionOut)
async def approve_sync_revision_endpoint(
    revision_id: int,
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    revision = await _get_sync_revision_or_404(db, revision_id)
    product = await approve_sync_revision(db, revision, admin_username=current["sub"])
    return product


@router.post("/sync-revisions/{revision_id}/reject")
async def reject_sync_revision_endpoint(
    revision_id: int,
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    revision = await _get_sync_revision_or_404(db, revision_id)
    await reject_sync_revision(db, revision, admin_username=current["sub"])
    return {"id": revision.id, "status": "rejected"}


# ---------------------------------------------------------------------------
# Admin-account housekeeping. Accounts are normally created once via
# ADMIN_SEED_JSON (see app/main.py:seed_admin_accounts) and never touched
# again. These two endpoints exist so a temporary admin account (e.g. one
# created just to run a one-off batch job) can be listed and removed
# afterward, without ever resetting ismail's or his brother's passwords.
# ---------------------------------------------------------------------------

@router.get("/admins", response_model=list[AdminUserOut])
async def list_admins(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    result = await db.execute(select(AdminUser))
    return result.scalars().all()


@router.delete("/admins/{username}")
async def delete_admin(
    username: str,
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    result = await db.execute(select(AdminUser).where(AdminUser.username == username))
    target = result.scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Admin account not found")

    total = (await db.execute(select(AdminUser))).scalars().all()
    if len(total) <= 1:
        raise HTTPException(status_code=409, detail="Cannot delete the last remaining admin account")

    await db.delete(target)
    await db.commit()
    return {"username": username, "status": "deleted"}
