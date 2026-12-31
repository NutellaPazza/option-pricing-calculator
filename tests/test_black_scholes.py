import itertools
import math

import numpy as np
import pytest

from pricing import Contract
from pricing import black_scholes as bs

from . import reference

GRID = [
    Contract(100, strike, days / 365, rate, vol, dividend, kind)
    for strike, days, rate, vol, dividend, kind in itertools.product(
        (60, 100, 145), (7, 180, 1095), (-0.02, 0.05), (0.08, 0.6), (0.0, 0.03), ("call", "put")
    )
]


@pytest.mark.parametrize("contract", GRID, ids=str)
def test_price_and_greeks_match_quantlib(contract):
    option = reference.vanilla(contract)
    ours = bs.contract_greeks(contract)
    assert bs.contract_price(contract) == pytest.approx(option.NPV(), abs=1e-9)
    assert ours["delta"] == pytest.approx(option.delta(), abs=1e-9)
    assert ours["gamma"] == pytest.approx(option.gamma(), abs=1e-9)
    assert ours["theta"] == pytest.approx(option.theta() / 365, abs=1e-9)
    assert ours["vega"] == pytest.approx(option.vega() / 100, abs=1e-9)
    assert ours["rho"] == pytest.approx(option.rho() / 100, abs=1e-9)


@pytest.mark.parametrize("kind", ["call", "put"])
def test_second_order_greeks_match_finite_differences(kind):
    c = Contract(100, 110, 0.7, 0.04, 0.25, 0.02, kind)

    def greek(name, **changes):
        return bs.contract_greeks(c.with_(**changes))[name]

    h = 1e-5
    vanna = (greek("delta", volatility=0.25 + h) - greek("delta", volatility=0.25 - h)) / (2 * h)
    volga = (greek("vega", volatility=0.25 + h) - greek("vega", volatility=0.25 - h)) / (2 * h)
    charm = -(greek("delta", maturity=0.7 + h) - greek("delta", maturity=0.7 - h)) / (2 * h)
    ours = bs.contract_greeks(c)
    assert ours["vanna"] == pytest.approx(vanna / 100, rel=1e-5)
    assert ours["volga"] == pytest.approx(volga / 100, rel=1e-5)
    assert ours["charm"] == pytest.approx(charm / 365, rel=1e-5)


def test_put_call_parity_holds_with_dividends():
    strikes = np.linspace(20, 300, 50)
    call = bs.price(100, strikes, 2.0, 0.03, 0.35, 0.05, "call")
    put = bs.price(100, strikes, 2.0, 0.03, 0.35, 0.05, "put")
    parity = 100 * math.exp(-0.1) - strikes * math.exp(-0.06)
    np.testing.assert_allclose(call - put, parity, atol=1e-11)


def test_limits_without_variance():
    assert bs.price(110, 100, 0.0, 0.05, 0.2) == pytest.approx(10)
    assert bs.price(90, 100, 0.0, 0.05, 0.2) == 0
    assert bs.price(100, 100, 1.0, 0.05, 0.0) == pytest.approx(100 - 100 * math.exp(-0.05))
    assert bs.price(100, 100, 0.0, 0.05, 0.2) == 0


def test_implied_volatility_recovers_the_input():
    vols = np.array([0.03, 0.1, 0.35, 1.2, 3.0])[:, None, None]
    strikes = np.array([50, 90, 100, 111, 200.0])[None, :, None]
    maturities = np.array([0.02, 0.5, 5.0])[None, None, :]
    for kind in ("call", "put"):
        price = bs.price(100, strikes, maturities, 0.03, vols, 0.01, kind)
        solved = bs.implied_volatility(price, 100, strikes, maturities, 0.03, 0.01, kind)
        # Where the time value is below 1e-6 the price does not carry the volatility any more.
        floor, _ = bs.no_arbitrage_bounds(100, strikes, maturities, 0.03, 0.01, kind)
        informative = price - floor > 1e-6
        assert informative.sum() > 40
        np.testing.assert_allclose(
            solved[informative], np.broadcast_to(vols, price.shape)[informative], rtol=1e-6
        )


def test_implied_volatility_is_nan_outside_the_no_arbitrage_bounds():
    low, high = bs.no_arbitrage_bounds(100, 90, 1.0, 0.05)
    solved = bs.implied_volatility([low - 0.01, high + 0.01, 0.0], 100, 90, 1.0, 0.05)
    assert np.all(np.isnan(solved))


@pytest.mark.parametrize(
    "changes",
    [
        {"spot": 0},
        {"strike": -1},
        {"maturity": 0},
        {"volatility": 0},
        {"rate": math.nan},
        {"kind": "both"},
        {"style": "bermudan"},
    ],
)
def test_contract_rejects_impossible_inputs(changes):
    good = {"spot": 100, "strike": 100, "maturity": 1, "rate": 0.05, "volatility": 0.2}
    with pytest.raises(ValueError):
        Contract(**{**good, **changes})
