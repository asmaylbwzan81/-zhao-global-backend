"""
Step 6: the public, no-auth storefront endpoint. The central guarantee
this must prove — explicitly required before this step was considered
done — is the regression case: with ZERO approved products (today's real
state), the endpoint must respond cleanly with an empty list, never an
error, and must never leak a pending/rejected product.
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import Base, Product
import app.db as db_module
from app.main import app


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    TestSession = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with TestSession() as session:
            yield session

    app.dependency_overrides[db_module.get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, TestSession

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_regression_zero_approved_products_returns_empty_list_not_an_error(client):
    """This is the real state of the live system right now: nothing has
    been approved yet. The endpoint must not 500, must not require auth,
    and must return []."""
    ac, _ = client
    r = await ac.get("/api/storefront/products")
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.asyncio
async def test_no_auth_required(client):
    """Unlike every /api/admin/* route, this one needs no token at all —
    it's the public storefront feed."""
    ac, _ = client
    r = await ac.get("/api/storefront/products")
    assert r.status_code != 401
    assert r.status_code != 403


@pytest.mark.asyncio
async def test_only_approved_products_are_ever_returned(client):
    ac, TestSession = client
    async with TestSession() as s:
        s.add(Product(
            name="Approved slippers", category="Kids Shoes", images=["a.jpg"],
            base_cost_native=2.0, base_cost_currency="USD", base_cost_usd=2.0,
            shipping_cost_usd=0.0, margin_percent=15.0, retail_price_usd=2.30,
            status="approved", stock_status="in_stock",
        ))
        s.add(Product(
            name="Still pending", category="Kids Shoes", images=["b.jpg"],
            base_cost_native=3.0, base_cost_currency="USD", base_cost_usd=3.0,
            shipping_cost_usd=0.0, margin_percent=15.0, retail_price_usd=3.45,
            status="pending_review", stock_status="unknown",
        ))
        s.add(Product(
            name="Rejected item", category="Kids Shoes", images=["c.jpg"],
            base_cost_native=1.0, base_cost_currency="USD", base_cost_usd=1.0,
            shipping_cost_usd=0.0, margin_percent=0.0, retail_price_usd=0.0,
            status="rejected", stock_status="unknown",
        ))
        await s.commit()

    r = await ac.get("/api/storefront/products")
    assert r.status_code == 200
    names = [p["name"] for p in r.json()]
    assert names == ["Approved slippers"]


@pytest.mark.asyncio
async def test_internal_fields_are_never_exposed(client):
    """The public shape must never leak cost, margin, or supplier
    linkage — only what a customer should see."""
    ac, TestSession = client
    async with TestSession() as s:
        s.add(Product(
            name="Approved slippers", category="Kids Shoes", images=["a.jpg"],
            base_cost_native=2.0, base_cost_currency="USD", base_cost_usd=2.0,
            shipping_cost_usd=0.0, margin_percent=15.0, retail_price_usd=2.30,
            status="approved", stock_status="in_stock",
        ))
        await s.commit()

    r = await ac.get("/api/storefront/products")
    product = r.json()[0]
    assert "base_cost_usd" not in product
    assert "margin_percent" not in product
    assert "supplier_product_id" not in product
    assert set(product.keys()) == {"id", "name", "description", "category", "images", "retail_price_usd", "stock_status"}


@pytest.mark.asyncio
async def test_admin_endpoints_are_unaffected_by_this_change(client):
    """Regression guarantee for Step 6's own requirement: adding the
    public endpoint must not touch the admin API's auth requirement."""
    ac, _ = client
    r = await ac.get("/api/admin/products")
    assert r.status_code in (401, 403)
