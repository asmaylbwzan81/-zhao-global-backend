"""
Step 7: reviewing (approving/rejecting) a pending sync_revision through
ZHAO Admin's HTTP API. Same open-to-either-admin rule as Step 5.
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import (
    Base, AdminUser, Supplier, SupplierProduct, Product, SyncRevision,
)
from app.security import hash_password
import app.db as db_module
from app.main import app


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    TestSession = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with TestSession() as session:
        session.add(AdminUser(username="ismail", password_hash=hash_password("pw1"), role="owner"))
        session.add(AdminUser(username="brother", password_hash=hash_password("pw2"), role="importer"))

        supplier = Supplier(code="cjdropshipping", display_name="CJdropshipping",
                              api_base_url="https://example.test", credentials_ref="CJ_API_KEY")
        session.add(supplier)
        await session.flush()

        sp = SupplierProduct(
            supplier_id=supplier.id, supplier_sku="SKU-1", supplier_pid="P1",
            raw_name="Winter duck slippers", raw_price=2.30, raw_currency="USD",
            raw_images=[], raw_category="Kids Shoes",
        )
        session.add(sp)
        await session.flush()

        product = Product(
            supplier_product_id=sp.id, name="Winter duck slippers", category="Kids Shoes",
            images=[], base_cost_native=2.30, base_cost_currency="USD", base_cost_usd=2.30,
            shipping_cost_usd=1.0, margin_percent=15.0, retail_price_usd=3.80,
            status="approved", stock_status="in_stock",
        )
        session.add(product)
        await session.flush()

        revision = SyncRevision(
            product_id=product.id, old_base_cost_usd=2.30, new_base_cost_usd=3.00,
            old_retail_price_usd=3.80, new_retail_price_usd=round((3.00 + 1.0) * 1.15, 2),
            change_percent=5.0,
        )
        session.add(revision)
        await session.commit()

    async def override_get_db():
        async with TestSession() as session:
            yield session

    app.dependency_overrides[db_module.get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


async def _login(client, username, password):
    r = await client.post("/api/admin/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.asyncio
async def test_pending_revision_is_listed_with_product_name(client):
    headers = await _login(client, "ismail", "pw1")
    r = await client.get("/api/admin/sync-revisions", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1
    assert body[0]["product_name"] == "Winter duck slippers"
    assert body[0]["status"] == "pending"
    assert body[0]["old_retail_price_usd"] == 3.80


@pytest.mark.asyncio
async def test_approving_a_revision_updates_the_live_product_and_clears_the_queue(client):
    headers = await _login(client, "ismail", "pw1")
    revisions = (await client.get("/api/admin/sync-revisions", headers=headers)).json()
    rev_id = revisions[0]["id"]

    r = await client.post(f"/api/admin/sync-revisions/{rev_id}/approve", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    assert body["base_cost_usd"] == 3.00
    assert body["retail_price_usd"] == round((3.00 + 1.0) * 1.15, 2)

    # No longer in the pending queue.
    remaining = (await client.get("/api/admin/sync-revisions", headers=headers)).json()
    assert remaining == []

    # And the change really did land on the real product list.
    products = (await client.get("/api/admin/products", headers=headers)).json()
    assert products[0]["retail_price_usd"] == round((3.00 + 1.0) * 1.15, 2)


@pytest.mark.asyncio
async def test_brother_account_can_also_approve_a_sync_revision(client):
    headers = await _login(client, "brother", "pw2")
    revisions = (await client.get("/api/admin/sync-revisions", headers=headers)).json()
    rev_id = revisions[0]["id"]

    r = await client.post(f"/api/admin/sync-revisions/{rev_id}/approve", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "approved"


@pytest.mark.asyncio
async def test_rejecting_a_revision_leaves_the_live_product_untouched(client):
    headers = await _login(client, "ismail", "pw1")
    revisions = (await client.get("/api/admin/sync-revisions", headers=headers)).json()
    rev_id = revisions[0]["id"]

    r = await client.post(f"/api/admin/sync-revisions/{rev_id}/reject", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"

    remaining = (await client.get("/api/admin/sync-revisions", headers=headers)).json()
    assert remaining == []

    products = (await client.get("/api/admin/products", headers=headers)).json()
    assert products[0]["retail_price_usd"] == 3.80  # unchanged


@pytest.mark.asyncio
async def test_reviewing_an_already_reviewed_revision_is_rejected_with_409(client):
    headers = await _login(client, "ismail", "pw1")
    revisions = (await client.get("/api/admin/sync-revisions", headers=headers)).json()
    rev_id = revisions[0]["id"]

    await client.post(f"/api/admin/sync-revisions/{rev_id}/approve", headers=headers)
    r2 = await client.post(f"/api/admin/sync-revisions/{rev_id}/approve", headers=headers)
    assert r2.status_code == 409
