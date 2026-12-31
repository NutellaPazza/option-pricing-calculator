"""Pieces that open every page the same way."""

from __future__ import annotations

import streamlit as st

from pricing import Contract
from pricing.black_scholes import GREEKS

from . import text

GREEK_HELP = {
    "delta": "Change in price when the asset gains 1: the shares that hedge one option.",
    "gamma": "Change in delta when the asset gains 1. If high, the hedge ages fast.",
    "theta": "Change in price when one day passes.",
    "vega": "Change in price when volatility rises by one point.",
    "rho": "Change in price when the interest rate rises by one point.",
}

# Streamlit leaves six empty lines above the title, uses one gap for rows and columns alike, and
# has no way to make one figure larger.
STYLE = """
<style>
[data-testid="stMainBlockContainer"] { padding-top: 4.5rem; }
[data-testid="stHorizontalBlock"] { row-gap: 1rem; }
.st-key-headline [data-testid="stMetricValue"] { font-size: 2.6rem; font-weight: 600; }
</style>
"""


def header(title: str, contract: Contract | None = None) -> None:
    """Page title, and the contract in one line for phones, where the sidebar is closed."""
    st.html(STYLE)
    st.title(title)
    if contract is None:
        return
    c = contract
    parts = [
        f"{c.style.capitalize()} {c.kind}",
        f"spot {text.money(c.spot)}",
        f"strike {text.money(c.strike)}",
        text.days(c.maturity * 365),
        f"volatility {text.percent(c.volatility)}",
        f"rate {text.percent(c.rate, 2)}",
    ]
    if c.dividend:
        parts.append(f"dividends {text.percent(c.dividend, 2)}")
    st.caption(" · ".join(parts))


def current_contract() -> Contract:
    return st.session_state["contract"]


def metrics(items: list[tuple[str, str, str | None]]) -> None:
    """A row of figures that wraps on narrow screens. Each item is label, value, help."""
    with st.container(horizontal=True, gap="large"):
        for label, value, help_text in items:
            st.metric(label, value, help=help_text, width="content")


def headline(label: str, value: str, help_text: str) -> None:
    """The one number the page is about."""
    with st.container(key="headline"):
        st.metric(label, value, help=help_text)


def greeks_row(values: dict[str, float]) -> None:
    metrics([(name.capitalize(), text.precise(values[name]), GREEK_HELP[name]) for name in GREEKS])
