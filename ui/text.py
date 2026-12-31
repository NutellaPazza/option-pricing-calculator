"""How numbers are written, the same way on every page."""

from __future__ import annotations

import math


def money(value: float) -> str:
    """Two decimals for ordinary prices, more digits for very small ones."""
    if math.isinf(value):
        return "Unlimited"
    size = abs(value)
    if 0 < size < 0.0001:
        return "< 0.0001" if value > 0 else "> -0.0001"
    decimals = 4 if size < 1 and size != 0 else 2
    return f"{value:,.{decimals}f}"


def precise(value: float) -> str:
    return f"{value:,.4f}"


def percent(value: float, decimals: int = 1) -> str:
    return f"{100 * value:.{decimals}f}%"


def days(count: float) -> str:
    whole = round(count)
    return f"{whole} day" if whole == 1 else f"{whole:,} days"
