"""What happens to the option when the market moves."""

from __future__ import annotations

import numpy as np
import streamlit as st

from pricing import Contract
from ui import charts, compute, text
from ui.layout import current_contract, header, metrics


def _cells(values: np.ndarray) -> list[list[str]]:
    """The same number of decimals everywhere, few enough to fit a cell on a phone."""
    largest = float(np.max(np.abs(values)))
    decimals = 0 if largest >= 100 else 1 if largest >= 10 else 2
    rounded = np.round(values, decimals) + 0.0  # Adding zero turns -0.0 into 0.0.
    return [[f"{v:,.{decimals}f}" for v in row] for row in rounded]


def _heatmap(c: Contract, value: float) -> None:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        shown = st.segmented_control(
            "Show", ["Profit", "Price"], default="Profit", key="scenario_shown"
        )
        against = st.segmented_control(
            "Asset price against",
            ["Volatility", "Days passed"],
            default="Volatility",
            key="scenario_against",
        )
        reach = st.slider("Price range (±%)", 5, 60, 20, 5, width=220)

    moves = np.linspace(-reach, reach, 7) / 100
    spots = c.spot * (1 + moves)
    if against == "Days passed":
        total = c.maturity * 365
        passed = np.unique(np.round(np.linspace(0, total, 9)))
        maturities = np.maximum(total - passed, 0) / 365
        vols = np.full(passed.size, c.volatility)
        rows, y_title = [f"{d:.0f}" for d in passed], "Days passed"
    else:
        vols = c.volatility * np.linspace(0.5, 1.5, 9)
        maturities = np.full(vols.size, c.maturity)
        rows, y_title = [f"{100 * v:.1f}%" for v in vols], "Volatility"

    grid = compute.price_grid(
        c, tuple(map(float, spots)), tuple(map(float, maturities)), tuple(map(float, vols))
    )
    signed = shown != "Price"
    values = grid - value if signed else grid
    columns = [f"{text.money(s)}" for s in spots]
    if len(set(columns)) < len(columns):
        columns = [f"{m:+.1%}" for m in moves]
    charts.show(
        charts.heatmap(
            values,
            columns,
            rows,
            "Asset price",
            y_title,
            signed,
            _cells(values),
        ),
        "scenario_heatmap",
    )
    if signed:
        st.caption(f"Profit of a buyer who paid {text.money(value)}. Blue is a gain, red a loss.")


def _explain(c: Contract, value: float) -> None:
    st.subheader("Where a profit comes from")
    st.write(
        "Move the market and compare the true change in price with the one the Greeks predict. "
        "What they miss is the residual, and it grows with the size of the move."
    )
    left, right = st.columns([2, 3], gap="large")
    longest = max(round(c.maturity * 365) - 1, 0)
    with left:
        move = st.slider("Asset price (%)", -30.0, 30.0, 5.0, 0.5)
        shift = st.slider("Volatility (points)", -20.0, 20.0, 2.0, 0.5)
        if longest:
            passed = st.slider("Days passed", 0, longest, min(7, longest))
        else:
            passed = 0
            st.caption("The option expires tomorrow, so time cannot move here.")

    new_vol = max(c.volatility + shift / 100, 0.001)
    moved = c.with_(
        spot=c.spot * (1 + move / 100), volatility=new_vol, maturity=c.maturity - passed / 365
    )
    actual = compute.value(moved) - value
    greeks = compute.all_greeks(c)
    change = moved.spot - c.spot
    points = 100 * (new_vol - c.volatility)
    parts = {
        "Delta": greeks["delta"] * change,
        "Gamma": 0.5 * greeks["gamma"] * change**2,
        "Theta": greeks["theta"] * passed,
        "Vega": greeks["vega"] * points,
    }
    predicted = sum(parts.values())
    parts["Residual"] = actual - predicted
    with right:
        charts.show(charts.contributions(list(parts), list(parts.values())), "scenario_parts")
    metrics(
        [
            ("New price", text.money(value + actual), None),
            ("True change", f"{actual:+,.4f}", None),
            ("Predicted by the Greeks", f"{predicted:+,.4f}", None),
        ]
    )


def render() -> None:
    c = current_contract()
    header("Scenarios", c)
    value = compute.value(c)
    _heatmap(c, value)
    _explain(c, value)
