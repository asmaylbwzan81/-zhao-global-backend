"""
Step 4: the pricing engine.

One formula, in one place, that every later step (Step 5 approve, Step 7
sync) must call through — so a customer-facing price is always computed
the same way, never re-derived ad hoc somewhere else:

    retail_price_usd = (base_cost_usd + shipping_cost_usd) * (1 + margin% / 100)

`calculate_retail_price_usd` takes no DB/network and is fully
deterministic — see tests/test_pricing.py for the exact numbers this is
expected to produce. `price_supplier_product` is the convenience wrapper
that also does the FX lookup for a raw supplier cost.
"""
from app.services.fx import get_fx_rate_to_usd


def calculate_retail_price_usd(
    base_cost_usd: float,
    shipping_cost_usd: float,
    margin_percent: float,
) -> float:
    if base_cost_usd < 0 or shipping_cost_usd < 0:
        raise ValueError("Costs cannot be negative")
    if margin_percent < 0:
        raise ValueError("Margin percent cannot be negative")

    retail = (base_cost_usd + shipping_cost_usd) * (1 + margin_percent / 100)
    return round(retail, 2)


async def price_supplier_product(
    db,
    raw_price: float,
    raw_currency: str,
    shipping_cost_usd: float,
    margin_percent: float,
    fx_client=None,
) -> tuple[float, float]:
    """Returns (base_cost_usd, retail_price_usd) for a supplier's raw cost.
    Used when approving a staged product (Step 5) and on every stock/price
    sync (Step 7), so both paths price identically."""
    rate_to_usd = await get_fx_rate_to_usd(db, raw_currency, client=fx_client)
    base_cost_usd = round(raw_price * rate_to_usd, 2)
    retail_price_usd = calculate_retail_price_usd(base_cost_usd, shipping_cost_usd, margin_percent)
    return base_cost_usd, retail_price_usd
