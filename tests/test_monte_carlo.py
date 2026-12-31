import math

import numpy as np
import pytest

from pricing import Contract, exotics, tree
from pricing import black_scholes as bs
from pricing import monte_carlo as mc

CALL = Contract(100, 105, 0.75, 0.04, 0.3, 0.01)


@pytest.mark.parametrize("reduction", ["none", "antithetic", "full"])
def test_confidence_interval_covers_the_true_price_as_often_as_it_says(reduction):
    exact = bs.contract_price(CALL)
    hits = 0
    for seed in range(400):
        low, high = mc.european(CALL, 4000, seed, reduction).interval()
        hits += low <= exact <= high
    assert 0.92 <= hits / 400 <= 0.98


@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("strike", [40, 60, 180, 260])
def test_interval_is_honest_for_options_that_almost_never_pay(kind, strike):
    c = Contract(100, strike, 0.5, 0.03, 0.25, 0.0, kind)
    exact = bs.contract_price(c)
    intervals = [mc.european(c, 4000, seed).interval() for seed in range(400)]
    assert 0.92 <= np.mean([low <= exact <= high for low, high in intervals]) <= 0.98


def test_variance_reduction_reduces_variance():
    errors = [
        mc.european(CALL, 50_000, 1, reduction).std_error
        for reduction in ("none", "antithetic", "full")
    ]
    assert errors[0] > errors[1] > errors[2]
    assert errors[2] < errors[0] / 2


def test_same_seed_same_price_and_no_global_state():
    np.random.seed(7)
    before = np.random.get_state()[1].copy()
    assert mc.european(CALL, 1000, 5) == mc.european(CALL, 1000, 5)
    assert mc.european(CALL, 1000, 5) != mc.european(CALL, 1000, 6)
    assert np.array_equal(before, np.random.get_state()[1])


@pytest.mark.parametrize(
    "contract",
    [
        Contract(100, 100, 1.0, 0.05, 0.2, 0.0, "put", "american"),
        Contract(90, 100, 0.5, 0.08, 0.35, 0.02, "put", "american"),
        Contract(110, 100, 2.0, 0.03, 0.25, 0.07, "call", "american"),
    ],
)
def test_american_estimate_is_a_tight_lower_bound(contract):
    exact = tree.price(contract, 2001)
    result = mc.american(contract, 40_000, seed=3)
    assert result.price < exact + 3 * result.std_error
    assert result.price > exact * 0.99
    assert result.price > bs.contract_price(contract)


def test_american_is_never_below_intrinsic():
    deep = Contract(40, 100, 1.0, 0.08, 0.2, 0.0, "put", "american")
    assert mc.american(deep, 5000).price == 60


@pytest.mark.parametrize("kind", ["call", "put"])
def test_asian_agrees_with_plain_simulation(kind):
    c = Contract(100, 100, 1.0, 0.05, 0.3, 0.02, kind)
    result = mc.asian(c, 12, 100_000, seed=1)
    paths = mc.sample_paths(c, 12, 400_000, seed=99)
    payoff = np.maximum(c.sign * (paths[:, 1:].mean(axis=1) - c.strike), 0) * c.discount
    error = payoff.std() / math.sqrt(payoff.size)
    assert abs(result.price - payoff.mean()) < 4 * math.hypot(error, result.std_error)
    assert result.std_error < error / 3


def test_asian_with_one_fixing_is_european():
    result = mc.asian(CALL, 1, 10_000)
    assert result.price == pytest.approx(bs.contract_price(CALL), abs=1e-9)


@pytest.mark.parametrize("barrier_type", exotics.BARRIER_TYPES)
@pytest.mark.parametrize("kind", ["call", "put"])
def test_barrier_simulation_agrees_with_the_closed_form(barrier_type, kind):
    c = CALL.with_(kind=kind)
    level = 88.0 if barrier_type.startswith("down") else 125.0
    result = mc.barrier(c, level, barrier_type, steps=25, paths=60_000, seed=11)
    exact = exotics.barrier(c, level, barrier_type)
    assert abs(result.price - exact) < 4 * result.std_error


def test_sample_paths_have_the_risk_neutral_drift():
    paths = mc.sample_paths(CALL, 20, 200_001, seed=0)
    assert paths.shape == (200_001, 21)
    assert np.all(paths[:, 0] == pytest.approx(100))
    assert paths[:, -1].mean() == pytest.approx(CALL.forward, rel=2e-3)


def test_too_few_paths_are_refused():
    with pytest.raises(ValueError):
        mc.european(CALL, 10)
