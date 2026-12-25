"""
Step 1 smoke test, part 2: is the service itself alive and does it answer
correctly whether or not the database happens to be reachable from here?

Run: python -m pytest tests/test_health.py -v
"""
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_root_redirects_to_admin():
    """'/' is now the ZHAO Admin page (Step 2) — the JSON status check moved
    to /api."""
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/admin"


def test_api_root_responds():
    r = client.get("/api")
    assert r.status_code == 200
    assert r.json()["service"] == "zhao-global-backend"


def test_admin_page_is_served():
    r = client.get("/admin/")
    assert r.status_code == 200
    assert "ZHAO" in r.text


def test_healthz_always_returns_200_with_a_verdict():
    """Even if the DB is unreachable, /healthz must still respond (status
    'degraded'), never crash — this is what a Railway health check depends on."""
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in ("ok", "degraded")
    assert "database" in body
