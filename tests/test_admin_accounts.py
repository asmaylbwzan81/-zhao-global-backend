"""
Admin-account housekeeping (list/delete). Lets a temporary admin account
created for a one-off batch job be removed afterward without ever touching
anyone else's password.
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
        session.add(AdminUser(username="ismail", password_hash=hash_password("pw1"), role="owner"))
        session.add(AdminUser(username="temp_batch", password_hash=hash_password("pw2"), role="owner"))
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
async def test_list_admins(client):
    headers = await _login(client, "ismail", "pw1")
    r = await client.get("/api/admin/admins", headers=headers)
    assert r.status_code == 200
    usernames = {a["username"] for a in r.json()}
    assert usernames == {"ismail", "temp_batch"}


@pytest.mark.asyncio
async def test_delete_an_account_leaves_the_other_untouched(client):
    headers = await _login(client, "ismail", "pw1")
    r = await client.delete("/api/admin/admins/temp_batch", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "deleted"

    remaining = (await client.get("/api/admin/admins", headers=headers)).json()
    assert {a["username"] for a in remaining} == {"ismail"}

    # ismail's own login still works, untouched
    await _login(client, "ismail", "pw1")


@pytest.mark.asyncio
async def test_an_account_can_delete_itself(client):
    headers = await _login(client, "temp_batch", "pw2")
    r = await client.delete("/api/admin/admins/temp_batch", headers=headers)
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_cannot_delete_the_last_remaining_admin(client):
    headers = await _login(client, "ismail", "pw1")
    await client.delete("/api/admin/admins/temp_batch", headers=headers)

    r = await client.delete("/api/admin/admins/ismail", headers=headers)
    assert r.status_code == 409

    remaining = (await client.get("/api/admin/admins", headers=headers)).json()
    assert len(remaining) == 1


@pytest.mark.asyncio
async def test_deleting_an_unknown_username_is_404(client):
    headers = await _login(client, "ismail", "pw1")
    r = await client.delete("/api/admin/admins/does-not-exist", headers=headers)
    assert r.status_code == 404
