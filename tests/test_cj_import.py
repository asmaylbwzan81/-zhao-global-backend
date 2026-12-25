"""
Step 3 smoke test: CJdropshipping import into staging, with the dedupe
guarantee as the central assertion. No network call ever happens here —
CJClient is replaced with a fake that returns fixed data, so this test
needs no real CJ_API_KEY and never touches CJ's real API.
"""
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import Base, SupplierProduct
from app.services.imports import run_cj_import, get_or_create_cj_supplier, _parse_cj_price
from app.suppliers.cjdropshipping import CJProductSummary, CJProductDetail


class FakeCJClient:
    """Returns the same two fixed products every time — a stand-in for a
    real CJ response, not a real network client."""

    def __init__(self, summaries, details_by_pid):
        self._summaries = summaries
        self._details = details_by_pid
        self.detail_call_count = 0

    async def search_products(self, keyword, page=1, size=20):
        return self._summaries[:size]

    async def get_product_details(self, pid):
        self.detail_call_count += 1
        return self._details[pid]


def _make_fake_client():
    summaries = [
        CJProductSummary(pid="P1", sku="SKU-1", name_en="Winter duck slippers",
                          big_image="img1.jpg", sell_price="2.10"),
        CJProductSummary(pid="P2", sku="SKU-2", name_en="Kids rain boots",
                          big_image="img2.jpg", sell_price="3.40"),
    ]
    details = {
        "P1": CJProductDetail(pid="P1", product_sku="SKU-1", name_en="Winter duck slippers",
                               description="Warm kids slippers", images=["img1.jpg"],
                               sell_price="2.10", category_name="Kids Shoes"),
        "P2": CJProductDetail(pid="P2", product_sku="SKU-2", name_en="Kids rain boots",
                               description="Waterproof rain boots", images=["img2.jpg"],
                               sell_price="3.40", category_name="Kids Shoes"),
    }
    return FakeCJClient(summaries, details)


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        yield session


@pytest.mark.asyncio
async def test_first_import_creates_two_staged_products(db_session):
    supplier = await get_or_create_cj_supplier(db_session)
    fake = _make_fake_client()

    job = await run_cj_import(db_session, supplier, "kids winter shoes", max_items=20, client=fake)

    assert job.status == "done"
    assert job.items_found == 2
    assert job.items_new == 2
    assert job.items_updated == 0

    result = await db_session.execute(select(SupplierProduct))
    rows = result.scalars().all()
    assert len(rows) == 2
    assert {r.supplier_sku for r in rows} == {"SKU-1", "SKU-2"}


@pytest.mark.asyncio
async def test_second_import_updates_instead_of_duplicating(db_session):
    """This is the dedupe guarantee Step 3 was explicitly asked to prove:
    running the same import twice must not create duplicate rows."""
    supplier = await get_or_create_cj_supplier(db_session)
    fake = _make_fake_client()

    await run_cj_import(db_session, supplier, "kids winter shoes", max_items=20, client=fake)

    # Run again with the same (fake) CJ data.
    job2 = await run_cj_import(db_session, supplier, "kids winter shoes", max_items=20, client=fake)

    assert job2.items_found == 2
    assert job2.items_new == 0       # nothing new the second time
    assert job2.items_updated == 2   # both existing rows refreshed instead

    result = await db_session.execute(select(SupplierProduct))
    rows = result.scalars().all()
    assert len(rows) == 2  # still exactly 2 — no duplicates


@pytest.mark.asyncio
async def test_staging_never_touches_the_real_products_table(db_session):
    """Rule #9: nothing is customer-visible until a human approves it.
    Step 3 must never write to `products` — only to `supplier_products`."""
    from app.models import Product

    supplier = await get_or_create_cj_supplier(db_session)
    fake = _make_fake_client()
    await run_cj_import(db_session, supplier, "kids winter shoes", max_items=20, client=fake)

    result = await db_session.execute(select(Product))
    assert result.scalars().all() == []


def test_parse_cj_price_handles_a_plain_number():
    assert _parse_cj_price("2.10") == 2.10
    assert _parse_cj_price(2.10) == 2.10


def test_parse_cj_price_handles_a_range_discovered_in_a_real_live_import():
    """A real CJ live import returned sellPrice="1.45-1.61" for a
    multi-variant product — this crashed the server (ValueError) before
    this fix. We take the midpoint as the single-product cost basis."""
    assert _parse_cj_price("1.45-1.61") == 1.53
    assert _parse_cj_price("3.71-4.94") == 4.33


def test_parse_cj_price_handles_missing_or_junk_values():
    assert _parse_cj_price(None) == 0.0
    assert _parse_cj_price("") == 0.0
    assert _parse_cj_price("not-a-number") == 0.0


@pytest.mark.asyncio
async def test_import_survives_a_range_priced_product(db_session):
    """End-to-end proof the 500 we saw live can't happen again: a
    range-priced product must land in staging, not crash the import."""
    supplier = await get_or_create_cj_supplier(db_session)
    summaries = [
        CJProductSummary(pid="P3", sku="SKU-3", name_en="Variant slippers",
                          big_image="img3.jpg", sell_price="1.45-1.61"),
    ]
    details = {
        "P3": CJProductDetail(pid="P3", product_sku="SKU-3", name_en="Variant slippers",
                               description="Comes in several sizes", images=["img3.jpg"],
                               sell_price="1.45-1.61", category_name="Kids Shoes"),
    }
    fake = FakeCJClient(summaries, details)

    job = await run_cj_import(db_session, supplier, "variant slippers", max_items=20, client=fake)

    assert job.status == "done"
    assert job.items_new == 1

    result = await db_session.execute(
        select(SupplierProduct).where(SupplierProduct.supplier_sku == "SKU-3")
    )
    row = result.scalar_one()
    assert row.raw_price == 1.53
