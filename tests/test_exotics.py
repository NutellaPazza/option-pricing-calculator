import itertools

import pytest

from pricing import Contract, exotics
from pricing import black_scholes as bs

from . import reference

CASES = [
    Contract(100, strike, 1.0, 0.05, vol, dividend, kind)
    for strike, vol, dividend, kind in itertools.product(
        (75, 100, 130), (0.15, 0.5), (0.0, 0.06), ("call", "put")
    )
]


@pytest.mark.parametrize("contract", CASES, ids=str)
def test_barriers_match_quantlib(contract):
    for barrier_type in exotics.BARRIER_TYPES:
        for level in (70, 80, 95) if barrier_type.startswith("down") else (105, 120, 140):
            assert exotics.barrier(contract, level, barrier_type) == pytest.approx(
                reference.barrier(contract, level, barrier_type), abs=1e-8
            ), (barrier_type, level)


@pytest.mark.parametrize("contract", CASES, ids=str)
def test_knock_in_plus_knock_out_is_vanilla(contract):
    for side, level in (("down", 90), ("up", 115)):
        both = sum(exotics.barrier(contract, level, f"{side}-and-{x}") for x in ("in", "out"))
        assert both == pytest.approx(bs.contract_price(contract), abs=1e-10)


def test_touched_barrier():
    c = CASES[0]
    assert exotics.barrier(c, 100, "down-and-out") == 0
    assert exotics.barrier(c, 100, "up-and-in") == bs.contract_price(c)


@pytest.mark.parametrize("contract", CASES, ids=str)
def test_digital_and_geometric_asian_match_quantlib(contract):
    assert exotics.digital(contract, 10) == pytest.approx(reference.digital(contract, 10), abs=1e-9)
    assert exotics.geometric_asian(contract, 5) == pytest.approx(
        reference.geometric_asian(contract, 5), abs=1e-9
    )


def test_barrier_survives_tiny_volatility():
    c = Contract(100, 100, 1.0, 0.05, 0.01)
    for barrier_type, level in (("down-and-in", 60), ("up-and-out", 300)):
        value = exotics.barrier(c, level, barrier_type)
        assert 0 <= value <= bs.contract_price(c) + 1e-12


def test_bad_barriers_are_refused():
    with pytest.raises(ValueError):
        exotics.barrier(CASES[0], -5, "down-and-out")
    with pytest.raises(ValueError):
        exotics.barrier(CASES[0], 90, "sideways")
