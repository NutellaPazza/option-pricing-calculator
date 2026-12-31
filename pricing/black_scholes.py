"""Black-Scholes-Merton: prices, Greeks and implied volatility of European options.

Every function takes scalars or NumPy arrays and broadcasts them, so a whole heatmap is one call.
Theta is per calendar day; vega, rho, vanna and volga are per percentage point.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.special import ndtr

from .contract import DAYS_PER_YEAR, Contract, OptionKind

FloatArray = NDArray[np.float64]

GREEKS = ("delta", "gamma", "theta", "vega", "rho")
SECOND_ORDER_GREEKS = ("vanna", "volga", "charm")

_MAX_VOLATILITY = 20.0


def _pdf(x: FloatArray) -> FloatArray:
    return np.exp(-0.5 * x * x) / np.sqrt(2 * np.pi)


def _sign(kind: OptionKind | NDArray[np.str_]) -> FloatArray:
    return np.where(np.asarray(kind) == "call", 1.0, -1.0)


def _d1_d2(
    spot: FloatArray,
    strike: FloatArray,
    maturity: FloatArray,
    rate: FloatArray,
    volatility: FloatArray,
    dividend: FloatArray,
) -> tuple[FloatArray, FloatArray]:
    total = volatility * np.sqrt(maturity)
    log_moneyness = np.log(spot / strike) + (rate - dividend) * maturity
    with np.errstate(divide="ignore", invalid="ignore"):
        # With no variance left the option is worth its discounted forward intrinsic value,
        # which is the limit d = +inf or -inf (0 exactly at the money forward).
        ratio = np.where(
            total > 0,
            log_moneyness / np.where(total > 0, total, 1.0),
            np.where(log_moneyness == 0, 0.0, np.sign(log_moneyness) * np.inf),
        )
    return ratio + 0.5 * total, ratio - 0.5 * total


def _as_arrays(*values: ArrayLike) -> list[FloatArray]:
    return [np.asarray(value, dtype=float) for value in values]


def price(
    spot: ArrayLike,
    strike: ArrayLike,
    maturity: ArrayLike,
    rate: ArrayLike,
    volatility: ArrayLike,
    dividend: ArrayLike = 0.0,
    kind: OptionKind | NDArray[np.str_] = "call",
) -> FloatArray:
    """European option value. Zero maturity or zero volatility give the intrinsic limit."""
    s, k, t, r, v, q = _as_arrays(spot, strike, maturity, rate, volatility, dividend)
    w = _sign(kind)
    d1, d2 = _d1_d2(s, k, t, r, v, q)
    value = w * (s * np.exp(-q * t) * ndtr(w * d1) - k * np.exp(-r * t) * ndtr(w * d2))
    return np.maximum(value, 0.0)


def greeks(
    spot: ArrayLike,
    strike: ArrayLike,
    maturity: ArrayLike,
    rate: ArrayLike,
    volatility: ArrayLike,
    dividend: ArrayLike = 0.0,
    kind: OptionKind | NDArray[np.str_] = "call",
) -> dict[str, FloatArray]:
    """Closed-form Greeks. Requires positive maturity and volatility."""
    s, k, t, r, v, q = _as_arrays(spot, strike, maturity, rate, volatility, dividend)
    if np.any(t <= 0) or np.any(v <= 0):
        raise ValueError("Greeks need a positive maturity and a positive volatility.")
    w = _sign(kind)
    d1, d2 = _d1_d2(s, k, t, r, v, q)
    root_t = np.sqrt(t)
    carry, discount = np.exp(-q * t), np.exp(-r * t)
    density = _pdf(d1)

    vega = s * carry * density * root_t
    theta = (
        -s * carry * density * v / (2 * root_t)
        - w * r * k * discount * ndtr(w * d2)
        + w * q * s * carry * ndtr(w * d1)
    )
    charm = w * q * carry * ndtr(w * d1) - carry * density * (2 * (r - q) * t - d2 * v * root_t) / (
        2 * t * v * root_t
    )
    return {
        "delta": w * carry * ndtr(w * d1),
        "gamma": carry * density / (s * v * root_t),
        "theta": theta / DAYS_PER_YEAR,
        "vega": vega / 100,
        "rho": w * k * t * discount * ndtr(w * d2) / 100,
        "vanna": -carry * density * d2 / v / 100,
        "volga": vega * d1 * d2 / v / 100**2,
        "charm": charm / DAYS_PER_YEAR,
    }


def contract_price(contract: Contract) -> float:
    """European value of a contract, whatever its exercise style."""
    c = contract
    return float(price(c.spot, c.strike, c.maturity, c.rate, c.volatility, c.dividend, c.kind))


def contract_greeks(contract: Contract) -> dict[str, float]:
    """European Greeks of a contract, whatever its exercise style."""
    c = contract
    values = greeks(c.spot, c.strike, c.maturity, c.rate, c.volatility, c.dividend, c.kind)
    return {name: float(value) for name, value in values.items()}


def no_arbitrage_bounds(
    spot: ArrayLike,
    strike: ArrayLike,
    maturity: ArrayLike,
    rate: ArrayLike,
    dividend: ArrayLike = 0.0,
    kind: OptionKind | NDArray[np.str_] = "call",
) -> tuple[FloatArray, FloatArray]:
    """Lowest and highest price a European option can have without arbitrage."""
    s, k, t, r, q = _as_arrays(spot, strike, maturity, rate, dividend)
    w = _sign(kind)
    asset, cash = s * np.exp(-q * t), k * np.exp(-r * t)
    return np.maximum(w * (asset - cash), 0.0), np.where(w > 0, asset, cash)


def implied_volatility(
    market_price: ArrayLike,
    spot: ArrayLike,
    strike: ArrayLike,
    maturity: ArrayLike,
    rate: ArrayLike,
    dividend: ArrayLike = 0.0,
    kind: OptionKind | NDArray[np.str_] = "call",
) -> FloatArray:
    """The volatility that reproduces a market price, or NaN when none does.

    A price outside the no-arbitrage bounds has no implied volatility. The solver works on the
    out-of-the-money side of put-call parity, where the price is all time value and no digits are
    lost, and runs Newton steps that fall back on bisection when they leave the bracket.
    """
    p, s, k, t, r, q = _as_arrays(market_price, spot, strike, maturity, rate, dividend)
    w = _sign(kind)
    p, s, k, t, r, q, w = np.broadcast_arrays(p, s, k, t, r, q, w)
    asset, cash = s * np.exp(-q * t), k * np.exp(-r * t)

    lower = np.maximum(w * (asset - cash), 0.0)
    time_value = p - lower
    out_kind = np.where(asset <= cash, "call", "put")
    # Below this the time value is rounding noise of the price itself.
    noise = 8 * np.finfo(float).eps * np.maximum(asset, cash)
    solvable = (time_value > noise) & (p < np.where(w > 0, asset, cash)) & (t > 0)

    low = np.full(p.shape, 1e-6)
    high = np.full(p.shape, _MAX_VOLATILITY)
    # Starting at the inflection point of price against volatility makes Newton monotone.
    with np.errstate(divide="ignore", invalid="ignore"):
        guess = np.sqrt(2 * np.abs(np.log(asset / cash)) / np.where(t > 0, t, 1.0))
    guess = np.clip(np.nan_to_num(guess, nan=0.2), 0.05, 5.0)

    safe_t = np.where(t > 0, t, 1.0)
    for _ in range(100):
        error = price(s, k, safe_t, r, guess, q, out_kind) - time_value
        high = np.where(error > 0, guess, high)
        low = np.where(error <= 0, guess, low)
        d1, _d2 = _d1_d2(s, k, safe_t, r, guess, q)
        slope = asset * _pdf(d1) * np.sqrt(safe_t)
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            newton = guess - error / slope
        inside = np.isfinite(newton) & (newton > low) & (newton < high)
        step = np.where(inside, newton, 0.5 * (low + high))
        if np.all(np.abs(step - guess)[solvable] <= 1e-13 * guess[solvable]):
            guess = step
            break
        guess = step

    solvable &= guess < _MAX_VOLATILITY * 0.999
    return np.where(solvable, guess, np.nan)
