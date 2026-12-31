import math

import numpy as np
import pytest

from pricing.strategies import PRESETS, Leg, Market, Position

MARKET = Market(100, 0.5, 0.04, 0.25, 0.01)


def build(name, market=MARKET, width=10):
    preset = next(p for p in PRESETS if p.name == name)
    return Position(preset.build(market.spot, width), market)


def test_long_straddle():
    # The first version analysed a price range of zero width and reported a sure loss.
    position = build("Long straddle")
    summary = position.summary()
    assert summary.max_profit == math.inf
    assert summary.max_loss == pytest.approx(-position.cost)
    assert summary.break_evens == pytest.approx((100 - position.cost, 100 + position.cost))


def test_short_straddle_can_lose_without_limit():
    summary = build("Short straddle").summary()
    assert summary.max_loss == -math.inf
    assert summary.max_profit == pytest.approx(-summary.cost)


def test_vertical_spread():
    position = build("Bull call spread")
    summary = position.summary()
    assert summary.max_loss == pytest.approx(-position.cost)
    assert summary.max_profit == pytest.approx(10 - position.cost)
    assert summary.break_evens == pytest.approx((100 + position.cost,))


def test_iron_condor():
    summary = build("Iron condor").summary()
    credit = -summary.cost
    assert credit > 0
    assert summary.max_profit == pytest.approx(credit)
    assert summary.max_loss == pytest.approx(credit - 10)
    assert summary.break_evens == pytest.approx((90 - credit, 110 + credit))


def test_covered_call_loses_the_stock_at_worst():
    position = build("Covered call")
    summary = position.summary()
    assert summary.max_loss == pytest.approx(-position.cost)
    assert summary.max_profit == pytest.approx(110 - position.cost)


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.name)
def test_summary_agrees_with_brute_force(preset):
    for width in (2.5, 10, 30):
        position = Position(preset.build(100, width), MARKET)
        summary = position.summary()
        spots = np.linspace(0, 400, 400_001)
        profits = position.profit_at_expiry(spots)
        if math.isfinite(summary.max_profit):
            assert summary.max_profit == pytest.approx(profits.max(), abs=1e-2)
        else:
            assert profits[-1] == profits.max()
        if math.isfinite(summary.max_loss):
            assert summary.max_loss == pytest.approx(profits.min(), abs=1e-2)
        else:
            assert profits[-1] == profits.min()
        assert len(summary.break_evens) == np.count_nonzero(np.diff(np.sign(profits)))
        normals = np.random.default_rng(0).standard_normal(400_000)
        total = 0.25 * math.sqrt(0.5)
        ends = 100 * np.exp(0.03 * 0.5 - total**2 / 2 + total * normals)
        wins = np.mean(position.profit_at_expiry(ends) > 0)
        assert summary.probability_of_profit == pytest.approx(wins, abs=0.004)


def test_free_position_touching_zero_at_a_corner():
    legs = (Leg("stock", 1), Leg("put", 1, 100), Leg("call", -1, 100))
    summary = Position(legs, Market(100, 1.0, 0.0, 0.2)).summary()
    assert summary.max_profit == 0
    assert summary.max_loss == 0
    assert summary.break_evens == ()


def test_profit_moves_from_zero_today_to_the_payoff_at_expiry():
    position = build("Butterfly")
    spots = np.linspace(50, 150, 101)
    assert position.profit(100.0) == pytest.approx(0, abs=1e-12)
    np.testing.assert_allclose(
        position.profit(spots, 0.5 * 365), position.profit_at_expiry(spots), atol=1e-9
    )


def test_position_greeks_match_finite_differences():
    position = build("Iron condor")
    greeks = position.greeks()
    h = 0.01
    up, mid, down = (float(position.profit(100.0 + x)) for x in (h, 0, -h))
    assert greeks["delta"] == pytest.approx((up - down) / (2 * h), abs=1e-6)
    assert greeks["gamma"] == pytest.approx((up - 2 * mid + down) / h**2, abs=1e-4)
    assert greeks["theta"] == pytest.approx(float(position.profit(100.0, 0.01)) / 0.01, abs=1e-4)


def test_bad_legs_are_refused():
    with pytest.raises(ValueError):
        Leg("call", 0, 100)
    with pytest.raises(ValueError):
        Leg("call", 1)
    with pytest.raises(ValueError):
        Position((), MARKET)
