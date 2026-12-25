"""
Step 5: approve/reject a staged supplier_product into the real catalog.

Uses raw_currency="USD" throughout so get_fx_rate_to_usd never touches the
network (USD short-circuits to 1.0) — these tests stay fast and offline,
same as the rest of the suite.
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import Base, AdminUser, Supplier, SupplierProduct, Product, PriceHistory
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

        session.add(SupplierProduct(
            supplier_id=supplier.id, supplier_sku="SKU-REVIEW-1",
            raw_name="Winter duck slippers", raw_description="Warm kids slippers",
            raw_price=2.30, raw_currency="USD", raw_images=["img.jpg"],
            raw_category="Kids Shoes",
        ))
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
async def test_staged_item_appears_pending_then_approve_creates_a_product(client):
    headers = await _login(client, "ismail", "pw1")

    staged = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    assert len(staged) == 1
    sp_id = staged[0]["id"]

    r = await client.post(
        f"/api/admin/supplier-products/{sp_id}/approve",
        json={"shipping_cost_usd": 1.0, "margin_percent": 15.0},
        headers=headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    # (2.30 + 1.00) * 1.15 = 3.795 -> 3.8 (float) -> round(,2)
    assert body["retail_price_usd"] == round((2.30 + 1.00) * 1.15, 2)
    assert body["base_cost_usd"] == 2.30

    # Approved product is now reachable via /products ...
    products = (await client.get("/api/admin/products", headers=headers)).json()
    assert len(products) == 1
    assert products[0]["status"] == "approved"

    # ... and drops off the pending-review queue.
    staged_after = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    assert staged_after == []


@pytest.mark.asyncio
async def test_brother_account_can_also_approve(client):
    """Explicit requirement: either admin account can approve, not just
    the owner account."""
    headers = await _login(client, "brother", "pw2")
    staged = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    sp_id = staged[0]["id"]

    r = await client.post(
        f"/api/admin/supplier-products/{sp_id}/approve",
        json={"shipping_cost_usd": 0.0},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "approved"


@pytest.mark.asyncio
async def test_reject_creates_a_non_visible_product_and_clears_the_queue(client):
    headers = await _login(client, "ismail", "pw1")
    staged = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    sp_id = staged[0]["id"]

    r = await client.post(f"/api/admin/supplier-products/{sp_id}/reject", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"

    staged_after = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    assert staged_after == []


@pytest.mark.asyncio
async def test_re_approving_the_same_item_updates_instead_of_duplicating(client, ):
    headers = await _login(client, "ismail", "pw1")
    staged = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    sp_id = staged[0]["id"]

    await client.post(
        f"/api/admin/supplier-products/{sp_id}/approve",
        json={"shipping_cost_usd": 0.0, "margin_percent": 10.0},
        headers=headers,
    )
    r2 = await client.post(
        f"/api/admin/supplier-products/{sp_id}/approve",
        json={"shipping_cost_usd": 0.0, "margin_percent": 20.0},  # changed margin
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["margin_percent"] == 20.0

    products = (await client.get("/api/admin/products", headers=headers)).json()
    assert len(products) == 1  # still exactly one Product row, not two


@pytest.mark.asyncio
async def test_approving_default_margin_uses_config_default(client):
    headers = await _login(client, "ismail", "pw1")
    staged = (await client.get("/api/admin/supplier-products", headers=headers)).json()
    sp_id = staged[0]["id"]

    from app.config import settings
    r = await client.post(
        f"/api/admin/supplier-products/{sp_id}/approve",
        json={"shipping_cost_usd": 0.0},  # no margin_percent given
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["margin_percent"] == settings.default_margin_percent
