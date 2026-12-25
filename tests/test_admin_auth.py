"""
Step 2 smoke test: the whole login flow, against a throwaway SQLite DB —
no Railway/Postgres needed to run this.

Covers:
- wrong password is rejected
- correct password returns a usable token
- /api/admin/me requires that token
- /api/admin/suppliers and /products are reachable once logged in, and
  start empty (nothing has been imported yet)
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models import Base, AdminUser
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
        session.add(AdminUser(
            username="ismail",
            password_hash=hash_password("correct-horse-battery"),
            role="owner",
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


@pytest.mark.asyncio
async def test_wrong_password_rejected(client):
    r = await client.post("/api/admin/login", json={"username": "ismail", "password": "nope"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_unknown_username_rejected_same_as_wrong_password(client):
    r = await client.post("/api/admin/login", json={"username": "ghost", "password": "x"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_correct_login_then_me(client):
    r = await client.post(
        "/api/admin/login",
        json={"username": "ismail", "password": "correct-horse-battery"},
    )
    assert r.status_code == 200
    token = r.json()["access_token"]
    assert r.json()["role"] == "owner"

    r2 = await client.get("/api/admin/me", headers={"Authorization": f"Bearer {token}"})
    assert r2.status_code == 200
    assert r2.json() == {"username": "ismail", "role": "owner"}


@pytest.mark.asyncio
async def test_admin_routes_require_token(client):
    r = await client.get("/api/admin/suppliers")
    assert r.status_code in (401, 403)  # FastAPI's HTTPBearer returns 403 with no header at all


@pytest.mark.asyncio
async def test_products_and_suppliers_start_empty(client):
    login = await client.post(
        "/api/admin/login",
        json={"username": "ismail", "password": "correct-horse-battery"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    r = await client.get("/api/admin/suppliers", headers=headers)
    assert r.status_code == 200
    assert r.json() == []

    r = await client.get("/api/admin/products", headers=headers)
    assert r.status_code == 200
    assert r.json() == []
