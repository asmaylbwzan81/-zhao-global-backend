"""
ZHAO Global backend — Step 1: skeleton only.

Scope for this step, deliberately: a health check that proves the service
is reachable and the database is reachable. No supplier calls, no admin
auth, no customer-facing endpoint yet — those are Steps 2+ and each gets
built and tested on its own, per the agreed incremental sequence.
"""
from fastapi import FastAPI
from sqlalchemy import text
from app.db import engine

app = FastAPI(title="ZHAO Global Backend", version="0.1.0")


@app.get("/")
async def root():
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
