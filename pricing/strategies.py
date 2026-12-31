"""Positions made of several legs that expire together.

At expiry the profit is a piecewise linear function of the price, with a corner at each strike.
Maximum profit, maximum loss and break-evens are read from the corners and from the slope after
the last one, so they are exact and an unlimited profit is reported as unlimited.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.special import ndtr

from . import black_scholes

FloatArray = NDArray[np.float64]
Instrument = Literal["call", "put", "stock"]


@dataclass(frozen=True, slots=True)
class Market:
    spot: float
    maturity: float
    rate: float
    volatility: float
    dividend: float = 0.0


@dataclass(frozen=True, slots=True)
class Leg:
    """`quantity` is positive when bought and negative when sold. A stock leg has no strike."""

    instrument: Instrument
    quantity: float
    strike: float = 0.0

    def __post_init__(self) -> None:
        if self.instrument not in ("call", "put", "stock"):
            raise ValueError(f"Unknown instrument {self.instrument!r}.")
        if not math.isfinite(self.quantity) or self.quantity == 0:
            raise ValueError("Every leg needs a quantity other than zero.")
        if self.instrument != "stock" and not (math.isfinite(self.strike) and self.strike > 0):
            raise ValueError("Every option leg needs a positive strike.")

    def value_at_expiry(self, spots: FloatArray) -> FloatArray:
        if self.instrument == "call":
            return self.quantity * np.maximum(spots - self.strike, 0.0)
        if self.instrument == "put":
            return self.quantity * np.maximum(self.strike - spots, 0.0)
        return self.quantity * spots

    def value(
        self, market: Market, spots: ArrayLike, maturity: ArrayLike, volatility: ArrayLike
    ) -> FloatArray:
        spots = np.asarray(spots, dtype=float)
        if self.instrument == "stock":
            return self.quantity * spots
        return self.quantity * black_scholes.price(
            spots, self.strike, maturity, market.rate, volatility, market.dividend, self.instrument
        )


@dataclass(frozen=True, slots=True)
class Summary:
    cost: float  # Positive when the position costs money, negative when it brings some in.
    max_profit: float  # math.inf when unlimited.
    max_loss: float  # Zero or negative; -math.inf when unlimited.
    break_evens: tuple[float, ...]
    probability_of_profit: float


@dataclass(frozen=True, slots=True)
class Position:
    legs: tuple[Leg, ...]
    market: Market

    def __post_init__(self) -> None:
        if not self.legs:
            raise ValueError("A position needs at least one leg.")

    def leg_cost(self, leg: Leg) -> float:
        m = self.market
        return float(leg.value(m, m.spot, m.maturity, m.volatility))

    @property
    def cost(self) -> float:
        return sum(self.leg_cost(leg) for leg in self.legs)

    def profit_at_expiry(self, spots: ArrayLike) -> FloatArray:
        spots = np.asarray(spots, dtype=float)
        return np.sum([leg.value_at_expiry(spots) for leg in self.legs], axis=0) - self.cost

    def profit(
        self, spots: ArrayLike, days_passed: ArrayLike = 0.0, volatility: ArrayLike | None = None
    ) -> FloatArray:
        """Profit if the position were closed after some days, at a given volatility."""
        m = self.market
        left = np.maximum(m.maturity - np.asarray(days_passed, dtype=float) / 365, 0.0)
        volatility = m.volatility if volatility is None else volatility
        values = np.broadcast_arrays(*(leg.value(m, spots, left, volatility) for leg in self.legs))
        return np.sum(values, axis=0) - self.cost

    def greeks(self) -> dict[str, float]:
        m = self.market
        total = dict.fromkeys(black_scholes.GREEKS, 0.0)
        for leg in self.legs:
            if leg.instrument == "stock":
                total["delta"] += leg.quantity
                continue
            values = black_scholes.greeks(
                m.spot, leg.strike, m.maturity, m.rate, m.volatility, m.dividend, leg.instrument
            )
            for name in total:
                total[name] += leg.quantity * float(values[name])
        return total

    def summary(self) -> Summary:
        strikes = sorted({leg.strike for leg in self.legs if leg.instrument != "stock"})
        corners = np.array([0.0, *strikes])
        profits = self.profit_at_expiry(corners)
        scale = max(self.market.spot, corners[-1])
        # Amounts this small are rounding left over from adding the premiums.
        profits = np.where(np.abs(profits) < 1e-10 * scale, 0.0, profits)
        final_slope = sum(leg.quantity for leg in self.legs if leg.instrument != "put")
        if abs(final_slope) < 1e-12:
            final_slope = 0.0

        crossings: list[float] = []
        winning = 0.0
        for i, start in enumerate(corners):
            end = corners[i + 1] if i + 1 < corners.size else math.inf
            y0 = float(profits[i])
            slope = (
                (float(profits[i + 1]) - y0) / (end - start) if math.isfinite(end) else final_slope
            )
            root = start - y0 / slope if slope != 0 else math.nan
            if start < root < end:
                crossings.append(root)
                low, high = (root, end) if slope > 0 else (start, root)
                winning += self._probability_between(low, high)
            else:
                # No change of sign inside: any interior point tells whether the segment wins.
                inside = y0 + slope * ((end - start) / 2 if math.isfinite(end) else 1.0)
                if inside > 0:
                    winning += self._probability_between(start, end)
            if i > 0 and y0 == 0 and self._changes_sign_at(i, profits, slope, corners):
                crossings.append(float(start))

        return Summary(
            cost=self.cost,
            max_profit=math.inf if final_slope > 0 else float(profits.max()),
            max_loss=-math.inf if final_slope < 0 else float(min(profits.min(), 0.0)),
            break_evens=tuple(sorted(crossings)),
            probability_of_profit=min(max(winning, 0.0), 1.0),
        )

    @staticmethod
    def _changes_sign_at(
        i: int, profits: FloatArray, slope_after: float, corners: FloatArray
    ) -> bool:
        """Whether a corner at exactly zero separates profit from the rest."""
        before = profits[i - 1]
        after = slope_after
        return (
            bool(before != 0 or after != 0)
            and not (before > 0 and after > 0)
            and not (before < 0 and after < 0)
        )

    def _probability_between(self, low: float, high: float) -> float:
        """Risk-neutral probability that the price ends between two levels."""
        m = self.market
        total = m.volatility * math.sqrt(m.maturity)
        centre = math.log(m.spot) + (m.rate - m.dividend) * m.maturity - total**2 / 2

        def below(level: float) -> float:
            if level <= 0:
                return 0.0
            if math.isinf(level):
                return 1.0
            return float(ndtr((math.log(level) - centre) / total))

        return below(high) - below(low)


@dataclass(frozen=True, slots=True)
class Preset:
    """A named strategy. `build` gets the spot and the distance between strikes."""

    name: str
    view: str
    build: Callable[[float, float], tuple[Leg, ...]]


def _legs(*legs: tuple[Instrument, float, float]) -> tuple[Leg, ...]:
    return tuple(Leg(instrument, quantity, strike) for instrument, quantity, strike in legs)


PRESETS: tuple[Preset, ...] = (
    Preset("Long call", "The price rises", lambda s, w: _legs(("call", 1, s))),
    Preset("Long put", "The price falls", lambda s, w: _legs(("put", 1, s))),
    Preset(
        "Covered call",
        "The price stays flat or rises a little",
        lambda s, w: _legs(("stock", 1, 0), ("call", -1, s + w)),
    ),
    Preset(
        "Protective put",
        "The price rises, with a floor under the loss",
        lambda s, w: _legs(("stock", 1, 0), ("put", 1, s - w)),
    ),
    Preset(
        "Collar",
        "Hold the stock inside a range",
        lambda s, w: _legs(("stock", 1, 0), ("put", 1, s - w), ("call", -1, s + w)),
    ),
    Preset(
        "Bull call spread",
        "The price rises, up to a point",
        lambda s, w: _legs(("call", 1, s), ("call", -1, s + w)),
    ),
    Preset(
        "Bull put spread",
        "The price does not fall",
        lambda s, w: _legs(("put", 1, s - w), ("put", -1, s)),
    ),
    Preset(
        "Bear put spread",
        "The price falls, down to a point",
        lambda s, w: _legs(("put", 1, s), ("put", -1, s - w)),
    ),
    Preset(
        "Bear call spread",
        "The price does not rise",
        lambda s, w: _legs(("call", -1, s), ("call", 1, s + w)),
    ),
    Preset(
        "Long straddle",
        "A big move, either way",
        lambda s, w: _legs(("call", 1, s), ("put", 1, s)),
    ),
    Preset(
        "Short straddle",
        "Very little movement",
        lambda s, w: _legs(("call", -1, s), ("put", -1, s)),
    ),
    Preset(
        "Long strangle",
        "A very big move, either way",
        lambda s, w: _legs(("put", 1, s - w), ("call", 1, s + w)),
    ),
    Preset(
        "Short strangle",
        "The price stays inside a range",
        lambda s, w: _legs(("put", -1, s - w), ("call", -1, s + w)),
    ),
    Preset(
        "Butterfly",
        "The price ends near the middle strike",
        lambda s, w: _legs(("call", 1, s - w), ("call", -2, s), ("call", 1, s + w)),
    ),
    Preset(
        "Iron condor",
        "The price stays inside a range, with limited loss",
        lambda s, w: _legs(
            ("put", 1, s - 2 * w), ("put", -1, s - w), ("call", -1, s + w), ("call", 1, s + 2 * w)
        ),
    ),
    Preset(
        "Iron butterfly",
        "The price ends near the middle strike, with limited loss",
        lambda s, w: _legs(("put", 1, s - w), ("put", -1, s), ("call", -1, s), ("call", 1, s + w)),
    ),
)
