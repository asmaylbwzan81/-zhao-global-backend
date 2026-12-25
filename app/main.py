"""
ZHAO Global backend — Step 1: skeleton only.

Scope for this step, deliberately: a health check that proves the service
is reachable and the database is reachable. No supplier calls, no admin
auth, no customer-facing endpoint yet — those are Steps 2+ and each gets
built and tested on its own, per the agreed incremental sequence.
"""
import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from sqlalchemy import text, select
from app.db import engine, SessionLocal
from app.config import settings
from app.models import AdminUser
from app.security import hash_password
from app.routers import admin as admin_router
from app.routers import storefront as storefront_router
from app.services.sync import run_price_sync

logger = logging.getLogger("zhao_global.sync")


async def seed_admin_accounts():
    """Create admin accounts from ADMIN_SEED_JSON, but only the ones that
    don't already exist (by username) — safe to leave this variable set
    across restarts/redeploys, it never overwrites a password once created."""
    if not settings.admin_seed_json:
        return

    try:
        accounts = json.loads(settings.admin_seed_json)
    except ValueError:
        return

    async with SessionLocal() as db:
        for acc in accounts:
            existing = await db.execute(
                select(AdminUser).where(AdminUser.username == acc["username"])
            )
            if existing.scalar_one_or_none() is not None:
                continue
            db.add(AdminUser(
                username=acc["username"],
                password_hash=hash_password(acc["password"]),
                role=acc.get("role", "admin"),
            ))
        await db.commit()


async def _price_sync_loop():
    """Step 7: runs run_price_sync() on a timer, forever, in the background.
    This ONLY ever creates pending sync_revisions rows for an admin to
    review — it never touches a live Product price by itself. One failed
    iteration (e.g. CJ API hiccup) is logged and the loop keeps going; it
    never crashes the server."""
    interval_seconds = max(settings.sync_interval_hours, 0.01) * 3600
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            async with SessionLocal() as db:
                log = await run_price_sync(db)
                logger.info(
                    "price sync finished: checked=%s price_changes=%s",
                    log.products_checked, log.price_changes_detected,
                )
        except Exception:  # pragma: no cover - defensive, loop must survive
            logger.exception("price sync iteration failed, will retry next interval")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await seed_admin_accounts()
    sync_task = asyncio.create_task(_price_sync_loop())
    try:
        yield
    finally:
        sync_task.cancel()


app = FastAPI(title="ZHAO Global Backend", version="0.1.0", lifespan=lifespan)

# Step 6: the storefront app runs from its own origin (a Capacitor/Android
# WebView, not this server), so it needs CORS to call /api/storefront/*.
# Scoped to GET only — this never grants write access to anything.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(admin_router.router)
app.include_router(storefront_router.router)

# ZHAO Admin — the actual page your brother (and you) log into. Served
# directly from this same service, so there's one URL for everything.
app.mount("/admin", StaticFiles(directory="app/static/admin", html=True), name="admin")


@app.get("/")
async def root():
    return RedirectResponse(url="/admin")


@app.get("/api")
async def api_root():
    return {"service": "zhao-global-backend", "status": "ok"}


@app.get("/healthz")
async def healthz():
    db_ok = False
    db_error = None
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception as e:  # pragma: no cover - surfaced in the response, not hidden
        db_error = str(e)

    return {
        "service": "zhao-global-backend",
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "unreachable",
        "database_error": db_error,
    }
