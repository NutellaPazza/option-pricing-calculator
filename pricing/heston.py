"""Heston (1993): volatility that moves on its own and is correlated with the price.

Its European prices are not lognormal, so read through Black-Scholes they show a smile. That is
what makes it possible to fit the whole surface of market prices with five parameters.
"""

from __future__ import annotations

import math
from dataclasses import astuple, dataclass
from functools import lru_cache

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import least_squares

from . import black_scholes
from .contract import OptionKind

FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class HestonParameters:
    variance: float  # v0, today's variance
    long_variance: float  # theta, the level it returns to
    reversion: float  # kappa, how fast it returns
    vol_of_vol: float  # xi, how much it moves
    correlation: float  # rho, with the asset price

    def __post_init__(self) -> None:
        if not all(math.isfinite(x) for x in astuple(self)):
            raise ValueError("Heston parameters must be finite numbers.")
        if min(self.variance, self.long_variance, self.reversion, self.vol_of_vol) <= 0:
            raise ValueError("Heston variances, reversion and vol of vol must be positive.")
        if not -1 < self.correlation < 1:
            raise ValueError("The Heston correlation must be between -1 and 1.")

    @property
    def feller(self) -> bool:
        """True when the variance never reaches zero."""
        return 2 * self.reversion * self.long_variance >= self.vol_of_vol**2

    def mean_variance(self, maturity: float) -> float:
        """Average variance expected until maturity."""
        x = self.reversion * maturity
        return self.long_variance + (self.variance - self.long_variance) * -math.expm1(-x) / x


@dataclass(frozen=True, slots=True)
class Calibration:
    parameters: HestonParameters
    fitted_vols: FloatArray
    rmse: float  # In volatility points: 0.01 is one point.
    quotes: int


def _log_characteristic(
    u: NDArray[np.complex128], t: float, p: HestonParameters
) -> NDArray[np.complex128]:
    """Log characteristic function of log(S_T / F), in the form that has no branch cuts."""
    xi2 = p.vol_of_vol**2
    beta = p.reversion - p.correlation * p.vol_of_vol * 1j * u
    d = np.sqrt(beta**2 + xi2 * (1j * u + u * u))
    g = (beta - d) / (beta + d)
    decay = np.exp(-d * t)
    level = (beta - d) * t - 2 * np.log((1 - g * decay) / (1 - g))
    pull = (beta - d) * (1 - decay) / (1 - g * decay)
    return (p.reversion * p.long_variance * level + p.variance * pull) / xi2


@lru_cache(maxsize=4)
def _quadrature(nodes: int) -> tuple[FloatArray, FloatArray]:
    x, w = np.polynomial.legendre.leggauss(nodes)
    return (1 + x) / (1 - x), 2 * w / (1 - x) ** 2


def price(
    spot: float,
    strike: ArrayLike,
    maturity: float,
    rate: float,
    parameters: HestonParameters,
    dividend: float = 0.0,
    kind: OptionKind | NDArray[np.str_] = "call",
    nodes: int = 1024,
) -> FloatArray:
    """European prices for many strikes at one maturity (Lewis, 2000).

    Only the difference from a Black-Scholes price with the same average variance is integrated.
    It is small and smooth, so the integral converges quickly. The error is below 1e-4 of price
    even with violent parameters, and around 1e-10 with ordinary ones.
    """
    if spot <= 0 or maturity <= 0:
        raise ValueError("Spot and maturity must be positive.")
    strikes = np.atleast_1d(np.asarray(strike, dtype=float))
    base_variance = parameters.mean_variance(maturity)
    base = black_scholes.price(
        spot, strikes, maturity, rate, math.sqrt(base_variance), dividend, "call"
    )

    points, weights = _quadrature(nodes)
    # The integrand dies out at the slower of two speeds: the lognormal one and the Heston tail.
    p = parameters
    tail = (p.variance + p.reversion * p.long_variance * maturity) / p.vol_of_vol
    tail *= math.sqrt(1 - p.correlation**2)
    scale = max(2 / math.sqrt(base_variance * maturity), 3 / tail)
    u, du = points * scale, weights * scale
    shifted = u - 0.5j
    characteristic = np.exp(_log_characteristic(shifted, maturity, parameters))
    lognormal = np.exp(-0.5 * base_variance * maturity * (u * u + 0.25))
    forward = spot * math.exp((rate - dividend) * maturity)
    log_moneyness = np.log(forward / strikes)
    phases = np.exp(1j * np.outer(log_moneyness, u))
    integral = (phases * ((characteristic - lognormal) * du / (u * u + 0.25))).real.sum(axis=1)

    discount = math.exp(-rate * maturity)
    call = base - discount * np.sqrt(forward * strikes) / math.pi * integral
    put = call - discount * (forward - strikes)
    values = np.where(np.asarray(kind) == "call", call, put)
    return np.maximum(values, 0.0).reshape(np.shape(strike))


def implied_vols(
    spot: float,
    strike: ArrayLike,
    maturity: float,
    rate: float,
    parameters: HestonParameters,
    dividend: float = 0.0,
) -> FloatArray:
    """The Black-Scholes smile that Heston prices imply. NaN where the option is worthless."""
    strikes = np.asarray(strike, dtype=float)
    forward = spot * math.exp((rate - dividend) * maturity)
    kind = np.where(strikes >= forward, "call", "put")
    values = price(spot, strikes, maturity, rate, parameters, dividend, kind)
    # Below a millionth of the spot a price is too close to the error of the integral.
    values = np.where(values > 1e-6 * spot, values, np.nan)
    return black_scholes.implied_volatility(values, spot, strikes, maturity, rate, dividend, kind)


def calibrate(
    spot: float,
    strikes: ArrayLike,
    maturities: ArrayLike,
    market_vols: ArrayLike,
    rates: ArrayLike,
    dividends: ArrayLike = 0.0,
) -> Calibration:
    """Fit the five parameters to implied volatilities by least squares.

    Price errors are divided by vega, which turns them into volatility errors, so every quote
    counts the same whatever its price.
    """
    k, t, vol, r, q = (
        np.array(x, dtype=float)
        for x in np.broadcast_arrays(strikes, maturities, market_vols, rates, dividends)
    )
    if k.size < 5:
        raise ValueError("Calibrating five parameters needs at least five quotes.")
    if not np.all(np.isfinite(vol) & (vol > 0) & (t > 0) & (k > 0)):
        raise ValueError("Every quote needs a positive strike, maturity and volatility.")

    kind = np.where(k >= spot * np.exp((r - q) * t), "call", "put")
    market = black_scholes.price(spot, k, t, r, vol, q, kind)
    vega = 100 * black_scholes.greeks(spot, k, t, r, vol, q, kind)["vega"]
    vega = np.maximum(vega, 1e-3 * spot * np.sqrt(t))
    expiries = [
        np.flatnonzero((t == a) & (r == b) & (q == c))
        for a, b, c in np.unique(np.stack([t, r, q], axis=1), axis=0)
    ]

    def errors(x: FloatArray) -> FloatArray:
        parameters = HestonParameters(*x)
        out = np.empty(k.size)
        for rows in expiries:
            first = rows[0]
            model = price(
                spot, k[rows], t[first], r[first], parameters, q[first], kind[rows], nodes=256
            )
            out[rows] = (model - market[rows]) / vega[rows]
        return out

    level = float(np.median(vol)) ** 2
    lower = [1e-4, 1e-4, 0.05, 0.05, -0.99]
    upper = [4.0, 4.0, 15.0, 5.0, 0.99]
    starts = ([level, level, 2.0, 0.6, -0.6], [level, 1.5 * level, 0.8, 1.2, -0.3])
    fits = [
        least_squares(
            errors, np.clip(x, lower, upper), bounds=(lower, upper), x_scale=[0.05, 0.05, 2, 1, 0.5]
        )
        for x in starts
    ]
    best = min(fits, key=lambda fit: fit.cost)
    parameters = HestonParameters(*(float(x) for x in best.x))

    fitted = np.empty(k.size)
    for rows in expiries:
        first = rows[0]
        fitted[rows] = implied_vols(spot, k[rows], t[first], r[first], parameters, q[first])
    rmse = float(np.sqrt(np.nanmean((fitted - vol) ** 2)))
    return Calibration(parameters, fitted, rmse, k.size)
