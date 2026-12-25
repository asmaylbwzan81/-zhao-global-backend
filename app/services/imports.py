"""
Step 3: import a CJdropshipping search into the STAGING table only.

Nothing here ever touches `products` (the real, customer-facing catalog).
That promotion is a separate, human action in ZHAO Admin (Step 5). This
keeps rule #9 ("nothing publishes until manually approved") true by
construction, not by hoping nobody forgets to check a box.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ImportJob, Supplier, SupplierProduct
from app.suppliers.cjdropshipping import CJClient, CJApiError


def _parse_cj_price(raw) -> float:
    """CJ's `sellPrice` is usually a plain number, but for a product with
    several variants at different prices it comes back as a range string,
    e.g. "1.45-1.61" — discovered from a real live import, not the docs.
    We take the midpoint as the single-product cost basis for now; once
    variants are supported (out of scope for Step 3) each variant will get
    its own exact price instead of this approximation."""
    if raw is None or raw == "":
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if "-" in text:
        low_s, _, high_s = text.partition("-")
        try:
            low, high = float(low_s), float(high_s)
            return round((low + high) / 2, 2)
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


async def run_cj_import(
    db: AsyncSession,
    supplier: Supplier,
    keyword: str,
    max_items: int = 50,
    client: CJClient | None = None,
) -> ImportJob:
    """Search CJ for `keyword`, fetch details for up to `max_items` results,
    and upsert each one into `supplier_products` keyed by (supplier_id,
    supplier_sku) — a second run with the same keyword updates the existing
    rows instead of creating duplicates."""
    cj = client or CJClient()

    job = ImportJob(
        supplier_id=supplier.id,
        query_or_category=keyword,
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(job)
    await db.flush()

    items_found = 0
    items_new = 0
    items_updated = 0

    try:
        summaries = await cj.search_products(keyword, page=1, size=max_items)
        items_found = len(summaries)

        for summary in summaries[:max_items]:
            detail = await cj.get_product_details(summary.pid)

            existing = await db.execute(
                select(SupplierProduct).where(
                    SupplierProduct.supplier_id == supplier.id,
                    SupplierProduct.supplier_sku == detail.product_sku,
                )
            )
            row = existing.scalar_one_or_none()

            if row is None:
                db.add(SupplierProduct(
                    supplier_id=supplier.id,
                    supplier_sku=detail.product_sku,
                    supplier_pid=detail.pid,
                    raw_name=detail.name_en,
                    raw_description=detail.description,
                    raw_price=_parse_cj_price(detail.sell_price),
                    raw_currency="USD",  # CJ's listV2/query prices are quoted in USD
                    raw_images=detail.images,
                    raw_variants=[],  # variants are a separate CJ call, not in Step 3 scope
                    raw_category=detail.category_name,
                ))
                items_new += 1
            else:
                row.supplier_pid = detail.pid
                row.raw_name = detail.name_en
                row.raw_description = detail.description
                row.raw_price = _parse_cj_price(detail.sell_price)
                row.raw_images = detail.images
                row.raw_category = detail.category_name
                row.last_fetched_at = datetime.now(timezone.utc)
                items_updated += 1

        job.status = "done"

    except CJApiError as e:
        job.status = "failed"
        job.error = str(e)

    job.finished_at = datetime.now(timezone.utc)
    job.items_found = items_found
    job.items_new = items_new
    job.items_updated = items_updated

    await db.commit()
    await db.refresh(job)
    return job


async def get_or_create_cj_supplier(db: AsyncSession) -> Supplier:
    """CJdropshipping is always supplier code 'cjdropshipping' — created once,
    idempotently, same pattern as the admin-account seeding in main.py."""
    result = await db.execute(select(Supplier).where(Supplier.code == "cjdropshipping"))
    supplier = result.scalar_one_or_none()
    if supplier is None:
        supplier = Supplier(
            code="cjdropshipping",
            display_name="CJdropshipping",
            api_base_url="https://developers.cjdropshipping.com/api2.0/v1",
            credentials_ref="CJ_API_KEY",  # the Railway env var's NAME, never its value
            active=True,
        )
        db.add(supplier)
        await db.commit()
        await db.refresh(supplier)
    return supplier
