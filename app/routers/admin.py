"""
ZHAO Admin — login, "who am I", Suppliers/Products, and (Step 3) triggering
a CJdropshipping import into staging. No approve/reject yet (Step 5).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_admin
from app.db import get_db
from app.models import AdminUser, Supplier, Product, SupplierProduct
from app.schemas import (
    LoginRequest, LoginResponse, MeResponse, SupplierOut, ProductOut,
    ImportJobRequest, ImportJobOut, SupplierProductOut,
)
from app.security import verify_password, create_access_token
from app.services.imports import run_cj_import, get_or_create_cj_supplier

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
    """Everything imported so far, still in staging — not yet reviewed or
    approved into the real catalog."""
    result = await db.execute(select(SupplierProduct))
    return result.scalars().all()
