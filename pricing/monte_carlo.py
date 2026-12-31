"""Monte Carlo pricing, with an honest error bar on every number.

The estimators draw antithetic pairs and use a control variate: a quantity simulated on the same
paths whose exact value is known. The standard error is computed on independent pair averages, so
the confidence interval really covers the price as often as it says.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from . import black_scholes, exotics
from .contract import Contract

FloatArray = NDArray[np.float64]
VarianceReduction = Literal["none", "antithetic", "full"]

DEFAULT_PATHS = 100_000
_BATCH_CELLS = 5_000_000  # Path-steps held in memory at once.


@dataclass(frozen=True, slots=True)
class MonteCarloResult:
    price: float
    std_error: float
    paths: int

    def interval(self, z: float = 1.959964) -> tuple[float, float]:
        """Confidence interval, 95% by default."""
        return self.price - z * self.std_error, self.price + z * self.std_error


def _estimate(
    payoff: FloatArray, control: FloatArray | None, control_mean: float, paths: int
) -> MonteCarloResult:
    sample = payoff
    if control is not None:
        centred = control - control.mean()
        variance = float(np.sum(centred**2))
        beta = float(np.sum(centred * (payoff - payoff.mean()))) / variance if variance > 0 else 0.0
        sample = payoff - beta * (control - control_mean)
    error = float(sample.std(ddof=1)) / math.sqrt(sample.size)
    return MonteCarloResult(float(sample.mean()), error, paths)


def _check_paths(paths: int) -> None:
    if paths < 100:
        raise ValueError("Use at least 100 paths.")


def european(
    contract: Contract,
    paths: int = DEFAULT_PATHS,
    seed: int | None = 0,
    reduction: VarianceReduction = "full",
) -> MonteCarloResult:
    """European value, drawing the terminal price from its exact distribution.

    The payoff only depends on the last price, so simulating the path would add cost and nothing
    else. "full" simulates the out-of-the-money side only and gets the other from put-call parity.
    Near the money it uses the discounted terminal price as control variate. Further away it
    shifts the draws towards the strike: an option that pays once in a thousand draws would
    otherwise get an error bar far too small, because most samples never see a payoff.
    """
    _check_paths(paths)
    c = contract
    rng = np.random.default_rng(seed)
    drift = (c.rate - c.dividend - 0.5 * c.volatility**2) * c.maturity
    total = c.volatility * math.sqrt(c.maturity)

    def discounted(normals: FloatArray, sign: int) -> tuple[FloatArray, FloatArray]:
        terminal = c.spot * np.exp(drift + total * normals)
        return c.discount * np.maximum(sign * (terminal - c.strike), 0.0), c.discount * terminal

    if reduction == "none":
        payoff, _ = discounted(rng.standard_normal(paths), c.sign)
        return _estimate(payoff, None, 0.0, paths)

    half = rng.standard_normal(paths // 2)
    normals = np.concatenate([half, -half])
    if reduction == "antithetic":
        payoff, _ = discounted(normals, c.sign)
        return _estimate(_pair_mean(payoff), None, 0.0, normals.size)

    sign = 1 if c.forward <= c.strike else -1
    strike_at = sign * (math.log(c.strike / c.spot) - drift) / total
    asset_today = c.spot * math.exp(-c.dividend * c.maturity)
    if strike_at < 0.5:
        payoff, asset = discounted(normals, sign)
        result = _estimate(_pair_mean(payoff), _pair_mean(asset), asset_today, normals.size)
    else:
        # Centre the draws on the strike, then undo it by weighting each one with its likelihood.
        # The asset price would be a poor control here: its weighted variance explodes.
        shift = sign * strike_at
        weights = np.exp(-shift * normals - 0.5 * shift**2)
        payoff, _ = discounted(normals + shift, sign)
        result = _estimate(_pair_mean(weights * payoff), None, 0.0, normals.size)
    if sign == c.sign:
        return result
    parity = c.sign * (asset_today - c.discount * c.strike)
    return MonteCarloResult(result.price + parity, result.std_error, result.paths)


def _batches(
    contract: Contract, steps: int, pairs: int, rng: np.random.Generator
) -> Iterator[FloatArray]:
    """Batches of log-price paths of shape (2 * pairs, steps + 1), antithetic halves stacked."""
    c = contract
    dt = c.maturity / steps
    drift = (c.rate - c.dividend - 0.5 * c.volatility**2) * dt
    batch = max(1, _BATCH_CELLS // (2 * steps))
    for start in range(0, pairs, batch):
        size = min(batch, pairs - start)
        shocks = c.volatility * math.sqrt(dt) * rng.standard_normal((size, steps))
        logs = np.empty((2 * size, steps + 1))
        logs[:, 0] = 0.0
        np.cumsum(drift + shocks, axis=1, out=logs[:size, 1:])
        np.cumsum(drift - shocks, axis=1, out=logs[size:, 1:])
        yield logs + math.log(c.spot)


def _pair_mean(values: FloatArray) -> FloatArray:
    half = values.size // 2
    return 0.5 * (values[:half] + values[half:])


def sample_paths(contract: Contract, steps: int, count: int, seed: int | None = 0) -> FloatArray:
    """Price paths to draw, of shape (count, steps + 1)."""
    rng = np.random.default_rng(seed)
    logs = next(_batches(contract, steps, (count + 1) // 2, rng))
    return np.exp(logs[:count])


def american(
    contract: Contract, paths: int = 40_000, steps: int = 50, seed: int | None = 0
) -> MonteCarloResult:
    """American value by least-squares regression (Longstaff and Schwartz, 2001).

    One set of paths learns when to exercise and a second, independent set prices that rule. A
    learned rule cannot beat the optimal one, so the estimate is a lower bound, slightly below the
    true price also because exercise is only allowed on `steps` dates.
    """
    _check_paths(paths)
    c = contract
    rng = np.random.default_rng(seed)
    dt = c.maturity / steps
    step_discount = math.exp(-c.rate * dt)
    scale = c.volatility * math.sqrt(c.maturity)

    def basis(spots: FloatArray) -> FloatArray:
        x = np.log(spots / c.strike) / scale
        return np.stack([np.ones_like(x), x, x * x, x * x * x, spots / c.strike], axis=1)

    def exercise(spots: FloatArray) -> FloatArray:
        return np.maximum(c.sign * (spots - c.strike), 0.0)

    fit_pairs = min(paths // 2, 20_000)
    fitting = np.exp(np.concatenate(list(_batches(c, steps, fit_pairs, rng))))
    cash = exercise(fitting[:, -1])
    rules: list[FloatArray | None] = [None] * steps
    for step in range(steps - 1, 0, -1):
        cash *= step_discount
        payoff = exercise(fitting[:, step])
        money = payoff > 0
        if np.count_nonzero(money) < 50:
            continue
        features = basis(fitting[money, step])
        fitted = np.linalg.lstsq(features, cash[money], rcond=None)[0]
        rules[step] = fitted
        stop = payoff[money] > features @ fitted
        cash[np.flatnonzero(money)[stop]] = payoff[money][stop]

    payoffs: list[FloatArray] = []
    controls: list[FloatArray] = []
    for logs in _batches(c, steps, paths // 2, rng):
        spots = np.exp(logs)
        stopped_at = np.full(spots.shape[0], steps)
        alive = np.ones(spots.shape[0], dtype=bool)
        for step in range(1, steps):
            rule = rules[step]
            if rule is None:
                continue
            payoff = exercise(spots[:, step])
            candidates = np.flatnonzero(alive & (payoff > 0))
            stop = payoff[candidates] > basis(spots[candidates, step]) @ rule
            stopped_at[candidates[stop]] = step
            alive[candidates[stop]] = False
        final = spots[np.arange(spots.shape[0]), stopped_at]
        time = stopped_at * dt
        discount = np.exp(-c.rate * time)
        payoffs.append(_pair_mean(discount * exercise(final)))
        # The discounted European price is a martingale, so its mean at any stopping time is
        # today's European price: an excellent control variate.
        left = np.maximum(c.maturity - time, 0.0)
        european_value = black_scholes.price(
            final, c.strike, left, c.rate, c.volatility, c.dividend, c.kind
        )
        controls.append(_pair_mean(discount * european_value))

    result = _estimate(
        np.concatenate(payoffs),
        np.concatenate(controls),
        black_scholes.contract_price(c),
        2 * (paths // 2),
    )
    if c.intrinsic > result.price:
        return MonteCarloResult(c.intrinsic, 0.0, result.paths)
    return result


def asian(
    contract: Contract, fixings: int = 12, paths: int = DEFAULT_PATHS, seed: int | None = 0
) -> MonteCarloResult:
    """Option on the arithmetic average of `fixings` equally spaced prices, the last at expiry.

    No closed form exists. The same option on the geometric average has one, and the two payoffs
    are almost identical, so using it as control variate removes nearly all the noise.
    """
    _check_paths(paths)
    c = contract
    rng = np.random.default_rng(seed)
    payoffs: list[FloatArray] = []
    controls: list[FloatArray] = []
    for logs in _batches(c, fixings, paths // 2, rng):
        arithmetic = np.exp(logs[:, 1:]).mean(axis=1)
        geometric = np.exp(logs[:, 1:].mean(axis=1))
        for average, store in ((arithmetic, payoffs), (geometric, controls)):
            payoff = np.maximum(c.sign * (average - c.strike), 0.0)
            store.append(_pair_mean(c.discount * payoff))
    return _estimate(
        np.concatenate(payoffs),
        np.concatenate(controls),
        exotics.geometric_asian(c, fixings),
        2 * (paths // 2),
    )


def barrier(
    contract: Contract,
    level: float,
    barrier_type: exotics.BarrierType,
    steps: int = 50,
    paths: int = DEFAULT_PATHS,
    seed: int | None = 0,
) -> MonteCarloResult:
    """Barrier option watched continuously.

    Between two simulated dates the price may touch the barrier unseen. The probability of that
    is known for a Brownian bridge, and weighting each path by it removes the bias.
    """
    _check_paths(paths)
    exotics.check_barrier(contract, level, barrier_type)
    c = contract
    down, knock_in = barrier_type.startswith("down"), barrier_type.endswith("in")
    if exotics.already_touched(c, level, barrier_type):
        return european(c, paths, seed) if knock_in else MonteCarloResult(0.0, 0.0, paths)

    rng = np.random.default_rng(seed)
    step_variance = c.volatility**2 * c.maturity / steps
    log_level = math.log(level)
    payoffs: list[FloatArray] = []
    controls: list[FloatArray] = []
    for logs in _batches(c, steps, paths // 2, rng):
        gap = np.maximum(logs - log_level if down else log_level - logs, 0.0)
        touch = np.exp(-2 * gap[:, :-1] * gap[:, 1:] / step_variance)
        survival = np.prod(1 - touch, axis=1)
        vanilla = c.discount * np.maximum(c.sign * (np.exp(logs[:, -1]) - c.strike), 0.0)
        payoffs.append(_pair_mean(vanilla * ((1 - survival) if knock_in else survival)))
        controls.append(_pair_mean(vanilla))
    return _estimate(
        np.concatenate(payoffs),
        np.concatenate(controls),
        black_scholes.contract_price(c),
        2 * (paths // 2),
    )
