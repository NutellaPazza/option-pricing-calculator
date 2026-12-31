"""Binomial trees for European and American options.

Two lattices are available. "crr" is Cox, Ross and Rubinstein (1979), the textbook tree, whose
price zigzags as steps are added. "lr" is Leisen and Reimer (1996), which centres the tree on the
strike and converges smoothly, so it is the default.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import brentq, isotonic_regression

from .contract import DAYS_PER_YEAR, Contract

FloatArray = NDArray[np.float64]
TreeMethod = Literal["lr", "crr"]

DEFAULT_STEPS = 501


@dataclass(frozen=True, slots=True)
class TreeResult:
    price: float
    delta: float
    gamma: float
    theta: float
    steps: int


@dataclass(frozen=True, slots=True)
class ExerciseBoundary:
    """Critical spot at each date; NaN where early exercise is never optimal."""

    time: FloatArray
    critical_spot: FloatArray

    @property
    def exists(self) -> bool:
        return bool(np.any(np.isfinite(self.critical_spot)))


@dataclass(frozen=True, slots=True)
class _Lattice:
    up: float
    down: float
    probability: float
    steps: int


def _lattice(contract: Contract, steps: int, method: TreeMethod) -> _Lattice:
    c = contract
    if steps < 3:
        raise ValueError("A tree needs at least 3 steps.")

    if method == "crr":
        # The up probability only lies in (0, 1) when the drift over one step is smaller than one
        # move. With a strong drift and little volatility that takes more steps than requested.
        drift = abs(c.rate - c.dividend)
        steps = max(steps, math.ceil(1.05 * (drift / c.volatility) ** 2 * c.maturity) + 1)
        if steps > 20_000:
            raise ValueError("The drift is too strong for this volatility to build a CRR tree.")
        dt = c.maturity / steps
        up = math.exp(c.volatility * math.sqrt(dt))
        down = 1 / up
        growth = math.exp((c.rate - c.dividend) * dt)
        return _Lattice(up, down, (growth - down) / (up - down), steps)

    steps += 1 - steps % 2  # Leisen-Reimer needs an odd number of steps.
    dt = c.maturity / steps
    growth = math.exp((c.rate - c.dividend) * dt)
    total = c.volatility * math.sqrt(c.maturity)
    d1 = math.log(c.forward / c.strike) / total + total / 2
    d2 = d1 - total
    if max(abs(d1), abs(d2)) > 4 * math.sqrt(steps):
        # So far from the strike that centring on it would push the probabilities to 0 or 1.
        # A tree centred on the forward keeps them near one half.
        move = math.exp(c.volatility * math.sqrt(dt))
        probability = 1 / (1 + move)
        return _Lattice(growth * move, growth / move, probability, steps)

    def peizer_pratt(z: float) -> float:
        inner = (z / (steps + 1 / 3 + 0.1 / (steps + 1))) ** 2 * (steps + 1 / 6)
        return 0.5 + math.copysign(math.sqrt(0.25 - 0.25 * math.exp(-inner)), z)

    probability = peizer_pratt(d2)
    share_probability = peizer_pratt(d1)
    up = growth * share_probability / probability
    down = growth * (1 - share_probability) / (1 - probability)
    return _Lattice(up, down, probability, steps)


def _roll_back(
    contract: Contract,
    lattice: _Lattice,
    visit: Callable[[int, FloatArray, FloatArray, FloatArray], None],
) -> float:
    """Walk from expiry to today, calling visit(step, spots, values, continuation) at each date."""
    c, w = contract, contract.sign
    dt = c.maturity / lattice.steps
    log_up, log_down = math.log(lattice.up), math.log(lattice.down)
    up_weight = lattice.probability * math.exp(-c.rate * dt)
    down_weight = (1 - lattice.probability) * math.exp(-c.rate * dt)

    moves = np.arange(lattice.steps + 1, dtype=float)
    with np.errstate(over="ignore"):
        spots = c.spot * np.exp(moves * log_up + (lattice.steps - moves) * log_down)
    if not np.all(np.isfinite(spots)):
        raise ValueError("The tree overflows: lower the volatility, the maturity or the steps.")
    values = np.maximum(w * (spots - c.strike), 0.0)
    visit(lattice.steps, spots, values, values)

    for step in range(lattice.steps - 1, -1, -1):
        spots = spots[:-1] / lattice.down
        continuation = up_weight * values[1:] + down_weight * values[:-1]
        if c.style == "american":
            values = np.maximum(continuation, w * (spots - c.strike))
        else:
            values = continuation
        visit(step, spots, values, continuation)
    return float(values[0])


def solve(contract: Contract, steps: int = DEFAULT_STEPS, method: TreeMethod = "lr") -> TreeResult:
    """Price, delta, gamma and theta from a single pass over the tree."""
    lattice = _lattice(contract, steps, method)
    early: dict[int, tuple[FloatArray, FloatArray]] = {}

    def keep(step: int, spots: FloatArray, values: FloatArray, _: FloatArray) -> None:
        if step <= 2:
            early[step] = (spots, values)

    value = _roll_back(contract, lattice, keep)
    (s1, v1), (s2, v2) = early[1], early[2]
    slopes = np.diff(v2) / np.diff(s2)
    gamma = float((slopes[1] - slopes[0]) / (0.5 * (s2[2] - s2[0])))
    # The slope between the two step-1 nodes is the delta at their midpoint; move it to the spot.
    delta = float((v1[1] - v1[0]) / (s1[1] - s1[0]))
    delta += gamma * (contract.spot - 0.5 * (s1[0] + s1[1]))

    c = contract
    if c.style == "american" and value <= c.intrinsic * (1 + 1e-12) and c.intrinsic > 0:
        # Exercising now is optimal: the option already is its intrinsic value.
        return TreeResult(c.intrinsic, float(c.sign), 0.0, 0.0, lattice.steps)
    # Where the option is held, its value solves the Black-Scholes equation, which gives theta.
    theta = (
        c.rate * value
        - (c.rate - c.dividend) * c.spot * delta
        - 0.5 * c.volatility**2 * c.spot**2 * gamma
    )
    return TreeResult(value, float(delta), gamma, float(theta) / DAYS_PER_YEAR, lattice.steps)


def price(contract: Contract, steps: int = DEFAULT_STEPS, method: TreeMethod = "lr") -> float:
    return _roll_back(contract, _lattice(contract, steps, method), lambda *_: None)


def implied_volatility(contract: Contract, target: float, steps: int = 201) -> float:
    """Volatility at which the tree gives this price, or NaN when none does."""

    def gap(volatility: float) -> float:
        return price(contract.with_(volatility=volatility), steps) - target

    low, high = 0.01, 5.0
    # At the lowest volatility an option is worth its floor: there every volatility looks the same.
    if not math.isfinite(target) or gap(low) >= -1e-9 * contract.spot or gap(high) <= 0:
        return math.nan
    return float(brentq(gap, low, high, xtol=1e-6))


def greeks(
    contract: Contract, steps: int = DEFAULT_STEPS, method: TreeMethod = "lr"
) -> dict[str, float]:
    """Greeks in the same units as the closed form.

    Delta, gamma and theta are read off the tree. Vega and rho reprice it with a bumped input.
    """
    result = solve(contract, steps, method)
    vol_bump = min(0.001, contract.volatility / 2)
    rate_bump = 0.0001

    def slope(field: str, bump: float) -> float:
        base = getattr(contract, field)
        up = price(contract.with_(**{field: base + bump}), steps, method)
        down = price(contract.with_(**{field: base - bump}), steps, method)
        return (up - down) / (2 * bump)

    return {
        "delta": result.delta,
        "gamma": result.gamma,
        "theta": result.theta,
        "vega": slope("volatility", vol_bump) / 100,
        "rho": slope("rate", rate_bump) / 100,
    }


def exercise_boundary(contract: Contract, steps: int = 1000) -> ExerciseBoundary:
    """The spot at which exercising an American option becomes optimal, at each date.

    The boundary depends on the time left and not on today's spot, so the tree is rooted at the
    strike and started before today. By today it is already wide enough to contain the boundary.
    """
    lead = steps // 4
    total_steps = steps + lead
    rooted = contract.with_(
        spot=contract.strike,
        maturity=contract.maturity * total_steps / steps,
        style="american",
    )
    lattice = _lattice(rooted, total_steps, "crr")
    lead = lattice.steps - round(lattice.steps * steps / total_steps)
    w, strike = contract.sign, contract.strike
    dt = rooted.maturity / lattice.steps
    critical = np.full(lattice.steps + 1, np.nan)

    def find(step: int, spots: FloatArray, _: FloatArray, continuation: FloatArray) -> None:
        if step < lead or step == lattice.steps:
            return
        intrinsic = w * (spots - strike)
        exercised = np.flatnonzero((intrinsic > continuation + 1e-12 * strike) & (intrinsic > 0))
        if exercised.size == 0:
            return
        edge = exercised[0] if w > 0 else exercised[-1]
        near, far = edge - 2 * w, edge - 4 * w
        if not (0 <= far < spots.size and 0 <= near < spots.size):
            critical[step] = spots[edge]
            return
        # Past the boundary the time value grows like the square of the distance from it, so its
        # square root is a straight line that reaches zero exactly at the boundary.
        root_near, root_far = np.sqrt(np.maximum((continuation - intrinsic)[[near, far]], 0.0))
        if root_far > root_near:
            slope = (spots[far] - spots[near]) / (root_far - root_near)
            critical[step] = spots[near] - root_near * slope
        else:
            critical[step] = spots[edge]

    _roll_back(rooted, lattice, find)
    time = (np.arange(lead, lattice.steps + 1) - lead) * dt
    critical = critical[lead:]
    found = np.isfinite(critical)
    if np.any(found):
        critical[-1] = _boundary_at_expiry(contract)
        found[-1] = True
        # The true boundary moves steadily towards the strike; only lattice noise goes back.
        critical[found] = isotonic_regression(critical[found], increasing=w < 0).x
    return ExerciseBoundary(time, critical)


def _boundary_at_expiry(contract: Contract) -> float:
    """Just before expiry, exercise pays when interest earned beats dividends given up."""
    r, q, strike = contract.rate, contract.dividend, contract.strike
    if contract.kind == "put":
        return strike * min(1.0, r / q) if q > 0 else strike
    return strike * max(1.0, r / q) if q > 0 else math.nan
