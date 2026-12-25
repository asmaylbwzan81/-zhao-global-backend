"""
Step 7: scheduled price sync for already-approved products.

Rule (explicit, from Ismail — 2026-12-25): a detected change is NEVER
applied automatically. It's written as a pending SyncRevision row; an admin
(either account — same as Step 5's review queue) has to approve it in ZHAO
Admin before the live Product's price actually changes.

Scope note: CJdropshipping's API client (app/suppliers/cjdropshipping.py)
only exposes price today, not stock/inventory — so this only detects PRICE
changes for now. `SyncLog.stock_changes_detected` stays 0 until a stock
field is added to the CJ client; this sync never fabricates a stock change
it can't actually see.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, Supplier, SupplierProduct, SyncLog, SyncRevision
from app.services.imports import _parse_cj_price
from app.services.pricing import calculate_retail_price_usd
from app.suppliers.cjdropshipping import CJApiError, CJClient


async def run_price_sync(
    db: AsyncSession,
    supplier_code: str = "cjdropshipping",
    client: CJClient | None = None,
) -> SyncLog:
    cj = client or CJClient()

    result = await db.execute(select(Supplier).where(Supplier.code == supplier_code))
    supplier = result.scalar_one_or_none()

    log = SyncLog(
        supplier_id=supplier.id if supplier is not None else 0,
        started_at=datetime.now(timezone.utc),
    )
    db.add(log)
    await db.flush()

    products_checked = 0
    price_changes_detected = 0

    result = await db.execute(
        select(Product, SupplierProduct)
        .join(SupplierProduct, Product.supplier_product_id == SupplierProduct.id)
        .where(Product.status == "approved")
    )
    rows = result.all()

    for product, supplier_product in rows:
        if not supplier_product.supplier_pid:
            # Imported before supplier_pid was tracked (pre-Step-7) — can't
            # re-query CJ for this exact item until it's re-imported. Skip
            # rather than guess.
            continue

        products_checked += 1

        try:
            detail = await cj.get_product_details(supplier_product.supplier_pid)
        except CJApiError:
            # One supplier/network hiccup shouldn't kill the whole sync run.
            continue

        new_base_cost_usd = _parse_cj_price(detail.sell_price)
        if new_base_cost_usd <= 0 or new_base_cost_usd == product.base_cost_usd:
            continue  # no real change (or an unparsable read) — nothing to flag

        new_retail_price_usd = calculate_retail_price_usd(
            new_base_cost_usd, product.shipping_cost_usd, product.margin_percent
        )
        if new_retail_price_usd == product.retail_price_usd:
            continue

        change_percent = (
            abs(new_retail_price_usd - product.retail_price_usd) / product.retail_price_usd * 100
            if product.retail_price_usd
            else 0.0
        )

        db.add(SyncRevision(
            product_id=product.id,
            sync_log_id=log.id,
            old_base_cost_usd=product.base_cost_usd,
            new_base_cost_usd=new_base_cost_usd,
            old_retail_price_usd=product.retail_price_usd,
            new_retail_price_usd=new_retail_price_usd,
            change_percent=round(change_percent, 2),
        ))
        price_changes_detected += 1

    log.products_checked = products_checked
    log.price_changes_detected = price_changes_detected
    log.finished_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(log)
    return log
