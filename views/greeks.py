"""How the sensitivities change with price, time and volatility."""

from __future__ import annotations

import numpy as np
import streamlit as st

from pricing import Contract
from pricing import black_scholes as bs
from ui import charts, compute, text
from ui.layout import GREEK_HELP, current_contract, header, metrics

AXES = {
    "Asset price": "spot",
    "Days to expiry": "maturity",
    "Volatility": "volatility",
}


def _grid(c: Contract, axis: str) -> np.ndarray:
    count = 81 if c.style == "european" else 41
    if axis == "spot":
        reach = min(max(3 * c.volatility * c.maturity**0.5, 0.1), 1.2)
        ends = sorted((c.spot, c.strike))
        return np.linspace(ends[0] * np.exp(-reach), ends[1] * np.exp(min(reach, 0.8)), count)
    if axis == "maturity":
        return np.linspace(min(1 / 365, c.maturity / 2), c.maturity, count)
    return np.linspace(max(c.volatility * 0.25, 0.005), c.volatility * 2, count)


def render() -> None:
    c = current_contract()
    header("Greeks", c)
    now = compute.all_greeks(c)

    choice = st.segmented_control(
        "Show them against", list(AXES), default="Asset price", key="greeks_axis"
    )
    label = choice or "Asset price"
    axis = AXES[label]
    grid = _grid(c, axis)
    curves = compute.greek_curves(c, axis, tuple(float(x) for x in grid))
    scale = {"spot": 1, "maturity": 365, "volatility": 100}[axis]
    x_title = f"{label} (%)" if axis == "volatility" else label
    at = getattr(c, axis) * scale

    for row in (bs.GREEKS[:3], bs.GREEKS[3:]):
        for column, name in zip(st.columns(3, gap="large"), row, strict=False):
            with column:
                st.metric(name.capitalize(), text.precise(now[name]), help=GREEK_HELP[name])
                charts.show(
                    charts.curve(
                        grid * scale,
                        curves[name].to_numpy(),
                        (at, now[name]),
                        x_title,
                        name.capitalize(),
                        c.strike if axis == "spot" else None,
                    ),
                    f"greek_{name}",
                )

    if c.style == "european":
        st.subheader("Second order")
        metrics(
            [
                (
                    "Vanna",
                    f"{now['vanna']:.6f}",
                    "Change in delta when volatility rises by one point.",
                ),
                (
                    "Volga",
                    f"{now['volga']:.6f}",
                    "Change in vega when volatility rises by one point.",
                ),
                ("Charm", f"{now['charm']:.6f}", "Change in delta when one day passes."),
            ]
        )
    else:
        st.caption(
            "American Greeks come from the binomial tree. Where exercising at once is optimal the "
            "option behaves like the asset itself: delta is 1 or -1 and the others are zero."
        )
