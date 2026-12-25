"""
Step 5: promoting a staged supplier_product into the real, curated catalog.

Approve and reject are both idempotent per supplier_product — re-approving
or re-rejecting the same item updates the existing Product row instead of
creating a duplicate, so a double-click or a retried request can't create
two Product rows for one staged item. Nothing here is reachable by the
customer-facing app unless status == 'approved' (enforced in Step 6).
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Product, PriceHistory, SupplierProduct, SyncRevision
from app.services.pricing import price_supplier_product


async def _get_existing_product(db: AsyncSession, supplier_product_id: int) -> Product | None:
    result = await db.execute(
        select(Product).where(Product.supplier_product_id == supplier_product_id)
    )
    return result.scalar_one_or_none()


async def approve_supplier_product(
    db: AsyncSession,
    supplier_product: SupplierProduct,
    admin_username: str,
    shipping_cost_usd: float = 0.0,
    margin_percent: float | None = None,
    fx_client=None,
) -> Product:
    margin = margin_percent if margin_percent is not None else settings.default_margin_percent

    base_cost_usd, retail_price_usd = await price_supplier_product(
        db,
        raw_price=supplier_product.raw_price,
        raw_currency=supplier_product.raw_currency,
        shipping_cost_usd=shipping_cost_usd,
        margin_percent=margin,
        fx_client=fx_client,
    )

    product = await _get_existing_product(db, supplier_product.id)
    old_price = product.retail_price_usd if product is not None else None

    if product is None:
        product = Product(supplier_product_id=supplier_product.id)
        db.add(product)

    product.name = supplier_product.raw_name
    product.description = supplier_product.raw_description
    product.category = supplier_product.raw_category or "Uncategorized"
    product.images = supplier_product.raw_images
    product.base_cost_native = supplier_product.raw_price
    product.base_cost_currency = supplier_product.raw_currency
    product.base_cost_usd = base_cost_usd
    product.shipping_cost_usd = shipping_cost_usd
    product.margin_percent = margin
    product.retail_price_usd = retail_price_usd
    product.status = "approved"
    product.stock_status = "in_stock"
    product.approved_at = datetime.now(timezone.utc)
    product.approved_by = admin_username

    await db.flush()  # need product.id for PriceHistory if this is a brand-new row

    db.add(PriceHistory(
        product_id=product.id,
        old_price_usd=old_price if old_price is not None else retail_price_usd,
        new_price_usd=retail_price_usd,
        reason="initial_import" if old_price is None else "manual_admin_edit",
    ))

    await db.commit()
    await db.refresh(product)
    return product


async def reject_supplier_product(
    db: AsyncSession,
    supplier_product: SupplierProduct,
    admin_username: str,
) -> Product:
    """A rejected item still gets a Product row (status='rejected') so it
    stops appearing as pending in ZHAO Admin. status='rejected' means the
    customer-facing app is structurally forbidden from ever reading it,
    exactly like pending_review."""
    product = await _get_existing_product(db, supplier_product.id)

    if product is None:
        product = Product(
            supplier_product_id=supplier_product.id,
            base_cost_usd=0.0,
            shipping_cost_usd=0.0,
            margin_percent=0.0,
            retail_price_usd=0.0,
        )
        db.add(product)

    product.name = supplier_product.raw_name
    product.description = supplier_product.raw_description
    product.category = supplier_product.raw_category or "Uncategorized"
    product.images = supplier_product.raw_images
    product.base_cost_native = supplier_product.raw_price
    product.base_cost_currency = supplier_product.raw_currency
    product.status = "rejected"
    product.approved_at = datetime.now(timezone.utc)
    product.approved_by = admin_username

    await db.commit()
    await db.refresh(product)
    return product


async def approve_sync_revision(
    db: AsyncSession,
    revision: SyncRevision,
    admin_username: str,
) -> Product:
    """Step 7: apply a pending price-sync revision to the real Product row.
    This is the ONLY place a sync-detected price change ever reaches the
    live catalog — it never happens automatically."""
    product = await db.get(Product, revision.product_id)
    old_price = product.retail_price_usd

    product.base_cost_usd = revision.new_base_cost_usd
    product.retail_price_usd = revision.new_retail_price_usd
    product.updated_at = datetime.now(timezone.utc)

    db.add(PriceHistory(
        product_id=product.id,
        old_price_usd=old_price,
        new_price_usd=revision.new_retail_price_usd,
        reason="supplier_price_change",
    ))

    revision.status = "approved"
    revision.reviewed_at = datetime.now(timezone.utc)
    revision.reviewed_by = admin_username

    await db.commit()
    await db.refresh(product)
    return product


async def reject_sync_revision(
    db: AsyncSession,
    revision: SyncRevision,
    admin_username: str,
) -> SyncRevision:
    """Dismiss a detected price change without touching the live Product."""
    revision.status = "rejected"
    revision.reviewed_at = datetime.now(timezone.utc)
    revision.reviewed_by = admin_username

    await db.commit()
    await db.refresh(revision)
    return revision
