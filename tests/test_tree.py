import itertools

import numpy as np
import pytest

from pricing import Contract, tree
from pricing import black_scholes as bs

from . import reference


@pytest.mark.parametrize("method", ["lr", "crr"])
def test_european_tree_converges_to_the_closed_form(method):
    for strike, vol, q, kind in itertools.product(
        (80, 100, 125), (0.1, 0.5), (0.0, 0.04), ("call", "put")
    ):
        c = Contract(100, strike, 1.0, 0.05, vol, q, kind)
        tolerance = 1e-4 if method == "lr" else 3e-2
        assert tree.price(c, 501, method) == pytest.approx(bs.contract_price(c), abs=tolerance)


AMERICAN = [
    Contract(100, strike, days / 365, rate, vol, dividend, kind, "american")
    for strike, days, rate, vol, dividend, kind in itertools.product(
        (85, 100, 120), (90, 730), (0.02, 0.08), (0.15, 0.4), (0.0, 0.05), ("call", "put")
    )
]


@pytest.mark.parametrize("contract", AMERICAN, ids=str)
def test_american_price_and_greeks_match_quantlib(contract):
    option = reference.vanilla(contract)
    ours = tree.solve(contract, 1001)
    assert ours.price == pytest.approx(option.NPV(), abs=4e-3)
    if ours.price > contract.intrinsic * 1.001:
        assert ours.delta == pytest.approx(option.delta(), abs=2e-3)
        assert ours.gamma == pytest.approx(option.gamma(), abs=1e-3)
        assert ours.theta == pytest.approx(option.theta() / 365, abs=5e-4)


def test_tree_greeks_match_the_closed_form():
    # The first version returned four times the right gamma and a theta of the wrong sign.
    c = Contract(100, 100, 1.0, 0.05, 0.2)
    exact, ours = bs.contract_greeks(c), tree.greeks(c, 1001)
    for name, value in ours.items():
        assert value == pytest.approx(exact[name], rel=2e-3), name


def test_american_is_worth_at_least_european_and_intrinsic():
    for c in AMERICAN:
        european = bs.contract_price(c)
        assert tree.price(c) >= max(european, c.intrinsic) - 2e-4


def test_american_call_without_dividends_is_never_exercised_early():
    c = Contract(100, 90, 1.0, 0.05, 0.3, style="american")
    assert tree.price(c) == pytest.approx(bs.contract_price(c), abs=1e-4)
    assert not tree.exercise_boundary(c).exists


@pytest.mark.parametrize("method", ["lr", "crr"])
def test_strong_drift_and_extreme_strikes_stay_sane(method):
    # The first version returned 320,866 for this one: its up probability was 4.7.
    c = Contract(100, 100, 1.0, 0.30, 0.02)
    assert tree.price(c, 10, method) == pytest.approx(bs.contract_price(c), abs=1e-3)
    for spot, kind in itertools.product((0.01, 1, 10_000), ("call", "put")):
        c = Contract(spot, 100, 1.0, 0.05, 0.2, 0.0, kind)
        assert tree.price(c, 201, method) == pytest.approx(bs.contract_price(c), abs=1e-3)


def test_exercise_boundary_separates_waiting_from_exercising():
    put = Contract(100, 100, 1.0, 0.05, 0.2, 0.0, "put", "american")
    boundary = tree.exercise_boundary(put)
    assert boundary.time[0] == 0
    assert boundary.time[-1] == pytest.approx(1.0)
    assert boundary.critical_spot[-1] == 100
    assert np.all(np.isfinite(boundary.critical_spot))
    today = np.median(boundary.critical_spot[:10])
    below, above = put.with_(spot=today - 1.0), put.with_(spot=today + 1.0)
    assert tree.price(below, 2001) == pytest.approx(below.intrinsic, abs=1e-6)
    assert tree.price(above, 2001) > above.intrinsic + 1e-3


def test_exercise_boundary_of_a_call_starts_at_rate_over_dividend():
    call = Contract(100, 100, 1.0, 0.06, 0.2, 0.03, "call", "american")
    boundary = tree.exercise_boundary(call)
    assert boundary.critical_spot[-1] == pytest.approx(200)
    assert boundary.critical_spot[0] > 200


def test_exercised_option_has_the_greeks_of_the_stock():
    deep = Contract(40, 100, 1.0, 0.08, 0.2, 0.0, "put", "american")
    result = tree.solve(deep)
    assert (result.price, result.delta, result.gamma, result.theta) == (60, -1, 0, 0)


@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("strike", [80, 100, 120])
def test_american_implied_volatility_round_trip(kind, strike):
    c = Contract(100, strike, 0.5, 0.04, 0.32, 0.02, kind, "american")
    assert tree.implied_volatility(c, tree.price(c, 201)) == pytest.approx(0.32, abs=1e-4)


def test_american_implied_volatility_refuses_impossible_prices():
    c = Contract(100, 120, 0.5, 0.04, 0.3, kind="put", style="american")
    assert np.isnan(tree.implied_volatility(c, 19.0))  # Below immediate exercise.
    assert np.isnan(tree.implied_volatility(c, 500.0))
