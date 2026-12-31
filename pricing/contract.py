"""The option contract and the market it is priced in."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal

OptionKind = Literal["call", "put"]
ExerciseStyle = Literal["european", "american"]

DAYS_PER_YEAR = 365.0


@dataclass(frozen=True, slots=True)
class Contract:
    """A vanilla option on an asset paying a continuous dividend yield.

    Rates, yield and volatility are annualised decimals (0.05 is 5%). Rate and yield are
    continuously compounded. Maturity is in years of 365 days.
    """

    spot: float
    strike: float
    maturity: float
    rate: float
    volatility: float
    dividend: float = 0.0
    kind: OptionKind = "call"
    style: ExerciseStyle = "european"

    def __post_init__(self) -> None:
        numbers = {
            "Spot": self.spot,
            "Strike": self.strike,
            "Maturity": self.maturity,
            "Rate": self.rate,
            "Volatility": self.volatility,
            "Dividend yield": self.dividend,
        }
        for name, value in numbers.items():
            if not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number, got {value}.")
        for name in ("Spot", "Strike", "Maturity", "Volatility"):
            if numbers[name] <= 0:
                raise ValueError(f"{name} must be positive, got {numbers[name]}.")
        if self.kind not in ("call", "put"):
            raise ValueError(f"Kind must be 'call' or 'put', got {self.kind!r}.")
        if self.style not in ("european", "american"):
            raise ValueError(f"Style must be 'european' or 'american', got {self.style!r}.")

    @property
    def sign(self) -> int:
        """+1 for a call, -1 for a put."""
        return 1 if self.kind == "call" else -1

    @property
    def forward(self) -> float:
        return self.spot * math.exp((self.rate - self.dividend) * self.maturity)

    @property
    def discount(self) -> float:
        return math.exp(-self.rate * self.maturity)

    @property
    def intrinsic(self) -> float:
        """What exercising right now would pay."""
        return max(self.sign * (self.spot - self.strike), 0.0)

    def with_(self, **changes: object) -> Contract:
        """A copy with some fields changed."""
        return replace(self, **changes)  # type: ignore[arg-type]
