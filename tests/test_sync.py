"""
Step 7: scheduled price sync detects price changes for approved products
and writes them as PENDING sync_revisions — it must never touch the live
Product row by itself. Uses raw_currency="USD" throughout (same as the
rest of the suite) so fx lookups never touch the network.
"""
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import Base, Product, Supplier, SupplierProduct, SyncRevision
from app.services.sync import run_price_sync
from app.suppliers.cjdropshipping import CJApiError, CJProductDetail


class FakeCJClient:
    def __init__(self, details_by_pid, raise_for_pid=None):
        self._details = details_by_pid
        self._raise_for_pid = raise_for_pid or set()

    async def get_product_details(self, pid):
        if pid in self._raise_for_pid:
            raise CJApiError("simulated CJ hiccup")
        return self._details[pid]


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        yield session


async def _make_approved_product(
    db, *, supplier_pid="P1", base_cost_usd=2.30, shipping_cost_usd=1.0,
    margin_percent=15.0, retail_price_usd=None,
):
    supplier = Supplier(code="cjdropshipping", display_name="CJdropshipping",
                         api_base_url="https://example.test", credentials_ref="CJ_API_KEY")
    db.add(supplier)
    await db.flush()

    sp = SupplierProduct(
        supplier_id=supplier.id, supplier_sku="SKU-1", supplier_pid=supplier_pid,
        raw_name="Winter duck slippers", raw_price=base_cost_usd, raw_currency="USD",
        raw_images=[], raw_category="Kids Shoes",
    )
    db.add(sp)
    await db.flush()

    if retail_price_usd is None:
        retail_price_usd = round((base_cost_usd + shipping_cost_usd) * (1 + margin_percent / 100), 2)

    product = Product(
        supplier_product_id=sp.id, name="Winter duck slippers", category="Kids Shoes",
        images=[], base_cost_native=base_cost_usd, base_cost_currency="USD",
        base_cost_usd=base_cost_usd, shipping_cost_usd=shipping_cost_usd,
        margin_percent=margin_percent, retail_price_usd=retail_price_usd,
        status="approved", stock_status="in_stock",
    )
    db.add(product)
    await db.commit()
    await db.refresh(product)
    return product, sp


@pytest.mark.asyncio
async def test_price_increase_creates_one_pending_revision_and_leaves_product_unchanged(db_session):
    product, sp = await _make_approved_product(db_session)  # cost 2.30, retail 3.80

    fake = FakeCJClient({"P1": CJProductDetail(
        pid="P1", product_sku="SKU-1", name_en="Winter duck slippers",
        description=None, sell_price="3.00",  # was 2.30 -> up
    )})

    log = await run_price_sync(db_session, client=fake)

    assert log.products_checked == 1
    assert log.price_changes_detected == 1

    result = await db_session.execute(select(SyncRevision))
    revisions = result.scalars().all()
    assert len(revisions) == 1
    rev = revisions[0]
    assert rev.status == "pending"
    assert rev.old_base_cost_usd == 2.30
    assert rev.new_base_cost_usd == 3.00
    assert rev.old_retail_price_usd == product.retail_price_usd

    # The live Product must NOT have changed — only a pending row was written.
    await db_session.refresh(product)
    assert product.base_cost_usd == 2.30
    # (2.30 + 1.00) * 1.15 == 3.795 in exact math, but in float arithmetic
    # it's 3.794999... so round(..., 2) gives 3.79, not 3.80 (same float
    # quirk documented in test_pricing.py's duck-slippers test).
    assert product.retail_price_usd == 3.79


@pytest.mark.asyncio
async def test_no_price_change_creates_no_revision(db_session):
    await _make_approved_product(db_session)  # cost 2.30

    fake = FakeCJClient({"P1": CJProductDetail(
        pid="P1", product_sku="SKU-1", name_en="Winter duck slippers",
        description=None, sell_price="2.30",  # unchanged
    )})

    log = await run_price_sync(db_session, client=fake)

    assert log.products_checked == 1
    assert log.price_changes_detected == 0
    result = await db_session.execute(select(SyncRevision))
    assert result.scalars().all() == []


@pytest.mark.asyncio
async def test_product_without_supplier_pid_is_skipped_not_guessed(db_session):
    """Rows imported before Step 7 tracked supplier_pid have nothing to
    re-query CJ with — the sync must skip them, not fabricate a pid."""
    await _make_approved_product(db_session, supplier_pid=None)

    fake = FakeCJClient({})  # should never even be called
    log = await run_price_sync(db_session, client=fake)

    assert log.products_checked == 0
    assert log.price_changes_detected == 0


@pytest.mark.asyncio
async def test_one_cj_api_error_does_not_kill_the_whole_sync_run(db_session):
    product1, sp1 = await _make_approved_product(db_session, supplier_pid="P1")

    db_session.add(SupplierProduct(
        supplier_id=sp1.supplier_id, supplier_sku="SKU-2", supplier_pid="P2",
        raw_name="Kids rain boots", raw_price=3.40, raw_currency="USD", raw_images=[],
    ))
    await db_session.flush()
    sp2_result = await db_session.execute(
        select(SupplierProduct).where(SupplierProduct.supplier_sku == "SKU-2")
    )
    sp2 = sp2_result.scalar_one()
    product2 = Product(
        supplier_product_id=sp2.id, name="Kids rain boots", category="Kids Shoes",
        images=[], base_cost_native=3.40, base_cost_currency="USD", base_cost_usd=3.40,
        shipping_cost_usd=0.5, margin_percent=15.0, retail_price_usd=round(3.90 * 1.15, 2),
        status="approved", stock_status="in_stock",
    )
    db_session.add(product2)
    await db_session.commit()

    fake = FakeCJClient(
        {"P2": CJProductDetail(pid="P2", product_sku="SKU-2", name_en="Kids rain boots",
                                description=None, sell_price="4.00")},
        raise_for_pid={"P1"},  # P1's CJ lookup blows up
    )

    log = await run_price_sync(db_session, client=fake)

    # P1 was attempted and failed (still counted as "checked"), P2 succeeded
    # and produced exactly one revision — the run as a whole didn't crash.
    assert log.products_checked == 2
    assert log.price_changes_detected == 1
    result = await db_session.execute(select(SyncRevision))
    revisions = result.scalars().all()
    assert len(revisions) == 1
    assert revisions[0].product_id == product2.id


@pytest.mark.asyncio
async def test_same_cost_formatted_differently_creates_no_revision(db_session):
    """A supplier price re-read as "2.3" instead of "2.30" is the same
    number, not a change — nothing worth a human's time to review."""
    await _make_approved_product(db_session, base_cost_usd=2.30, shipping_cost_usd=1.0, margin_percent=15.0)
    fake = FakeCJClient({"P1": CJProductDetail(
        pid="P1", product_sku="SKU-1", name_en="x", description=None, sell_price="2.3",
    )})

    log = await run_price_sync(db_session, client=fake)
    assert log.price_changes_detected == 0
