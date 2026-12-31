"""Options whose payoff depends on more than the final price."""

from __future__ import annotations

import numpy as np
import streamlit as st

from pricing import Contract, monte_carlo
from pricing import black_scholes as bs
from pricing import exotics as closed
from ui import charts, compute, text
from ui.layout import current_contract, header, metrics

PATHS = 40_000
KINDS = ["Barrier", "Asian", "Digital"]


def _draw_paths(c: Contract, level: float | None = None) -> None:
    steps = 120
    prices = monte_carlo.sample_paths(c, steps, 60, seed=4)
    times = np.linspace(0, c.maturity * 365, steps + 1)
    charts.show(charts.paths(times, prices, c.strike, level), "exotic_paths")
    st.caption("60 simulated prices, drawn to show the idea. The price above uses many more.")


def _simulated(result: monte_carlo.MonteCarloResult) -> tuple[str, str, str]:
    return (
        "Monte Carlo",
        f"{text.precise(result.price)} ± {text.precise(1.96 * result.std_error)}",
        f"{result.paths:,} paths, 95% margin.",
    )


def _barrier(c: Contract) -> None:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        barrier_type = st.selectbox(
            "Barrier type",
            closed.BARRIER_TYPES,
            format_func=lambda name: name.replace("-", " ").capitalize(),
            width=220,
        )
        down = barrier_type.startswith("down")
        level = st.number_input(
            "Barrier",
            min_value=c.spot * 0.01,
            max_value=c.spot * 10,
            value=c.spot * (0.85 if down else 1.2),
            step=c.spot * 0.01,
            width=220,
            key=f"barrier_{'down' if down else 'up'}_{c.spot:g}",
        )
    if barrier_type.endswith("out"):
        st.write("Works like the plain option, but dies if the price touches the barrier.")
    else:
        st.write("Comes to life only if the price touches the barrier.")
    if closed.already_touched(c, level, barrier_type):
        fate = "is a plain option" if barrier_type.endswith("in") else "is worth nothing"
        st.info(f"The spot price is already past the barrier, so this contract {fate}.")
    metrics(
        [
            (
                "Exact formula",
                text.precise(closed.barrier(c, level, barrier_type)),
                "Reiner and Rubinstein, barrier watched at every instant.",
            ),
            _simulated(compute.simulate_barrier(c, level, barrier_type, PATHS, 0)),
            ("Plain option", text.precise(bs.contract_price(c)), None),
        ]
    )
    _draw_paths(c, level)


def _asian(c: Contract) -> None:
    fixings = st.slider("Prices in the average", 1, 60, 12, width=320)
    st.write(
        "Pays on the average price over the life of the option, not on the last one. An average "
        "moves less, so the option is usually cheaper."
    )
    metrics(
        [
            _simulated(compute.simulate_asian(c, fixings, PATHS, 0)),
            (
                "Geometric average",
                text.precise(closed.geometric_asian(c, fixings)),
                "Exact formula. The simulation uses it to cancel most of its noise.",
            ),
            ("Plain option", text.precise(bs.contract_price(c)), None),
        ]
    )
    _draw_paths(c)


def _digital(c: Contract) -> None:
    cash = st.number_input("Fixed amount", 0.01, 1_000_000.0, 100.0, 10.0, width=220)
    side = "above" if c.kind == "call" else "below"
    st.write(f"Pays the fixed amount if the price ends {side} the strike, nothing otherwise.")
    value = closed.digital(c, cash)
    metrics(
        [
            ("Exact formula", text.precise(value), None),
            (
                "Chance of paying",
                text.percent(value / (cash * c.discount)),
                "Risk-neutral probability, not a forecast.",
            ),
        ]
    )
    _draw_paths(c)


def render() -> None:
    c = current_contract().with_(style="european")
    header("Exotics", c)
    kind = st.segmented_control("Contract", KINDS, default="Barrier", key="exotic_kind")
    {"Barrier": _barrier, "Asian": _asian, "Digital": _digital}[kind or "Barrier"](c)
