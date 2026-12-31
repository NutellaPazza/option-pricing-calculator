"""Closed forms for digital, barrier and geometric Asian options under Black-Scholes."""

from __future__ import annotations

import math
from typing import Literal

from scipy.special import log_ndtr, ndtr

from . import black_scholes
from .contract import Contract

BarrierType = Literal["down-and-out", "down-and-in", "up-and-out", "up-and-in"]
BARRIER_TYPES: tuple[BarrierType, ...] = ("down-and-out", "down-and-in", "up-and-out", "up-and-in")


def digital(contract: Contract, cash: float = 1.0) -> float:
    """Pays `cash` at expiry if the option finishes in the money."""
    c = contract
    total = c.volatility * math.sqrt(c.maturity)
    d2 = math.log(c.forward / c.strike) / total - total / 2
    return float(cash * c.discount * ndtr(c.sign * d2))


def geometric_asian(contract: Contract, fixings: int) -> float:
    """Option on the geometric average of equally spaced prices, the last one at expiry.

    A geometric average of lognormals is lognormal, so this is Black-Scholes with the mean and
    variance of the average.
    """
    if fixings < 1:
        raise ValueError("An Asian option needs at least one fixing.")
    c, m = contract, fixings
    mean_time = c.maturity * (m + 1) / (2 * m)
    variance = c.volatility**2 * c.maturity * (m + 1) * (2 * m + 1) / (6 * m * m)
    log_mean = math.log(c.spot) + (c.rate - c.dividend - 0.5 * c.volatility**2) * mean_time
    total = math.sqrt(variance)
    d1 = (log_mean - math.log(c.strike) + variance) / total
    forward = math.exp(log_mean + 0.5 * variance)
    w = c.sign
    value = w * (forward * ndtr(w * d1) - c.strike * ndtr(w * (d1 - total)))
    return float(max(c.discount * value, 0.0))


def check_barrier(contract: Contract, level: float, barrier_type: BarrierType) -> None:
    if not (math.isfinite(level) and level > 0):
        raise ValueError("The barrier must be a positive number.")
    if barrier_type not in BARRIER_TYPES:
        raise ValueError(f"Unknown barrier type {barrier_type!r}.")


def already_touched(contract: Contract, level: float, barrier_type: BarrierType) -> bool:
    if barrier_type.startswith("down"):
        return contract.spot <= level
    return contract.spot >= level


def barrier(contract: Contract, level: float, barrier_type: BarrierType) -> float:
    """Single-barrier option watched continuously, without rebate (Reiner and Rubinstein, 1991)."""
    check_barrier(contract, level, barrier_type)
    c = contract
    vanilla = black_scholes.contract_price(c)
    knock_in = barrier_type.endswith("in")
    if already_touched(c, level, barrier_type):
        return vanilla if knock_in else 0.0

    phi = c.sign
    eta = 1 if barrier_type.startswith("down") else -1
    total = c.volatility * math.sqrt(c.maturity)
    mu = (c.rate - c.dividend) / c.volatility**2 - 0.5
    asset = c.spot * math.exp(-c.dividend * c.maturity)
    cash = c.strike * c.discount
    log_ratio = math.log(level / c.spot)

    def plain(x: float) -> float:
        return phi * (asset * ndtr(phi * x) - cash * ndtr(phi * (x - total)))

    def reflected(y: float) -> float:
        # The power of the barrier ratio can be huge while the probability is tiny: multiply logs.
        first = math.exp(min(2 * (mu + 1) * log_ratio + log_ndtr(eta * y), 700.0))
        second = math.exp(min(2 * mu * log_ratio + log_ndtr(eta * (y - total)), 700.0))
        return phi * (asset * first - cash * second)

    shift = (1 + mu) * total
    a = plain(math.log(c.spot / c.strike) / total + shift)
    b = plain(-log_ratio / total + shift)
    reflected_strike = reflected(math.log(level**2 / (c.spot * c.strike)) / total + shift)
    reflected_level = reflected(log_ratio / total + shift)

    strike_above = c.strike > level
    if (phi > 0) == (eta > 0):
        # Down barriers on calls and up barriers on puts.
        simple = strike_above if phi > 0 else not strike_above
        value_in = reflected_strike if simple else a - b + reflected_level
    else:
        simple = strike_above if phi > 0 else not strike_above
        value_in = a if simple else b - reflected_strike + reflected_level

    value_in = min(max(value_in, 0.0), vanilla)
    return float(value_in if knock_in else vanilla - value_in)
