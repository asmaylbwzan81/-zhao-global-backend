"""
Step 4 deterministic tests for the pricing formula. No DB, no network —
these numbers must always come out exactly the same.
"""
import pytest

from app.services.pricing import calculate_retail_price_usd


def test_basic_margin_calculation():
    # (10 cost + 2 shipping) * 1.15 = 13.80
    assert calculate_retail_price_usd(base_cost_usd=10.0, shipping_cost_usd=2.0, margin_percent=15.0) == 13.80


def test_zero_margin_just_covers_cost_plus_shipping():
    assert calculate_retail_price_usd(base_cost_usd=5.0, shipping_cost_usd=1.5, margin_percent=0.0) == 6.50


def test_zero_shipping():
    # 20 * 1.25 = 25.00
    assert calculate_retail_price_usd(base_cost_usd=20.0, shipping_cost_usd=0.0, margin_percent=25.0) == 25.00


def test_result_is_rounded_to_two_decimals():
    # (2.17 + 1.00) * 1.15 = 3.6455 -> 3.65 (banker's-safe: plain round-half-even is fine here, not a cash register)
    assert calculate_retail_price_usd(base_cost_usd=2.17, shipping_cost_usd=1.00, margin_percent=15.0) == 3.65


def test_duck_slippers_real_example_from_this_session():
    # The actual first imported product this session: $2.30 real cost,
    # default 15% margin, no shipping yet -> 2.30 * 1.15 = 2.6449999...
    # (float arithmetic) -> rounds to 2.64, not the "clean" 2.645 you'd
    # get on paper.
    assert calculate_retail_price_usd(base_cost_usd=2.30, shipping_cost_usd=0.0, margin_percent=15.0) == 2.64


def test_negative_cost_is_rejected():
    with pytest.raises(ValueError):
        calculate_retail_price_usd(base_cost_usd=-1.0, shipping_cost_usd=0.0, margin_percent=15.0)


def test_negative_shipping_is_rejected():
    with pytest.raises(ValueError):
        calculate_retail_price_usd(base_cost_usd=1.0, shipping_cost_usd=-1.0, margin_percent=15.0)


def test_negative_margin_is_rejected():
    with pytest.raises(ValueError):
        calculate_retail_price_usd(base_cost_usd=1.0, shipping_cost_usd=0.0, margin_percent=-5.0)
