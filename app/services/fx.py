"""
Step 4: FX conversion — turn a supplier's native-currency cost into USD.

ZHAO Global's binding spec (confirmed 2026-12-25): customers only ever see
USD. Suppliers quote costs in whatever currency they use (CNY, EUR, ...);
this module is the one place that turns that into USD.

Rates come from a free, keyless public API (open.er-api.com) and are
cached in `fx_rates` for 24 hours — a transient network failure shouldn't
block an import or a sync, so if the fetch fails we fall back to the last
cached rate (however old) rather than crashing. We only raise if there is
truly no rate available at all (first-ever call for that currency, API
down).
"""
from datetime import datetime, timezone, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FxRate

FX_API_URL = "https://open.er-api.com/v6/latest/USD"
CACHE_MAX_AGE = timedelta(hours=24)


class FxRateError(Exception):
    """Raised only when we have neither a fresh rate nor any cached one."""


def _aware(dt: datetime) -> datetime:
    """SQLite (tests) returns naive datetimes; Postgres (production)
    returns timezone-aware ones. Normalize so age math never crashes."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def _fetch_usd_rates(client: httpx.AsyncClient | None = None) -> dict:
    """Returns {currency_code: units_per_1_usd}, e.g. {"CNY": 7.1, "EUR": 0.92}."""
    http = client or httpx.AsyncClient(timeout=10.0)
    try:
        resp = await http.get(FX_API_URL)
        resp.raise_for_status()
        data = resp.json()
        if data.get("result") != "success":
            raise FxRateError(f"FX provider returned result={data.get('result')!r}")
        return data["rates"]
    finally:
        if client is None:
            await http.aclose()


async def get_fx_rate_to_usd(
    db: AsyncSession,
    currency: str,
    client: httpx.AsyncClient | None = None,
) -> float:
    """1 unit of `currency` is worth this many USD. USD itself is always 1.0
    (and never touches the network or the cache table)."""
    currency = currency.upper()
    if currency == "USD":
        return 1.0

    result = await db.execute(
        select(FxRate)
        .where(FxRate.base_currency == currency, FxRate.quote_currency == "USD")
        .order_by(FxRate.fetched_at.desc())
    )
    cached = result.scalars().first()

    if cached and (datetime.now(timezone.utc) - _aware(cached.fetched_at)) < CACHE_MAX_AGE:
        return cached.rate

    try:
        usd_rates = await _fetch_usd_rates(client)
        if currency not in usd_rates or not usd_rates[currency]:
            raise FxRateError(f"No usable rate for {currency!r} from FX provider")
        rate_to_usd = round(1 / usd_rates[currency], 6)
        db.add(FxRate(base_currency=currency, quote_currency="USD", rate=rate_to_usd))
        await db.commit()
        return rate_to_usd
    except (httpx.HTTPError, FxRateError):
        if cached:
            return cached.rate  # stale beats failing the whole import/sync
        raise
