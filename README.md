# ZHAO Global Backend

New, separate backend for the ZHAO Global multi-supplier product-import
system (Phase 2). Does **not** replace the existing customer-facing app —
that stays IndexedDB-based and only gains one new, optional endpoint read
in Step 6 of the plan.

## Status: Step 1 of 8 — skeleton only
- [x] FastAPI service with `/` and `/healthz`
- [x] Full database schema (Alembic migration `0001_initial_schema`)
- [x] Smoke tests (`tests/`) — run with `python -m pytest tests/ -v`
- [ ] Step 2: ZHAO Admin (authenticated) skeleton
- [ ] Step 3: CJdropshipping adapter → staging table, with dedupe test
- [ ] Step 4: FX + pricing engine, with a deterministic unit test
- [ ] Step 5: Admin review/approve UI
- [ ] Step 6: first additive endpoint read by the existing app
- [ ] Step 7: scheduled stock/price sync (creates pending revisions, never auto-applies)
- [ ] Step 8: 50-product / two-phone pilot

## Display currency
Customer-facing prices are **USD only** (confirmed 2026-12-25). Supplier
costs are stored in their native currency AND converted to USD at
import/sync time, so this never has to be re-derived from history later.

## Local dev
```
pip install -r requirements.txt
cp .env.example .env   # edit DATABASE_URL to point at your own Postgres
alembic upgrade head
uvicorn app.main:app --reload
```

## Deploying
Railway builds this with Nixpacks and runs `alembic upgrade head` before
starting the server (see `railway.toml`). The `DATABASE_URL` variable is
supplied by Railway via a reference to the project's Postgres service —
it is never stored in this repo.
