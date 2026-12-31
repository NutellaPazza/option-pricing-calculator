"""The price of the contract, from three independent methods."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import streamlit as st
from scipy.special import ndtr

from pricing import Contract, tree
from pricing import black_scholes as bs
from ui import charts, compute, export, text
from ui.layout import current_contract, greeks_row, header, headline, metrics


def _chance_in_the_money(c: Contract) -> float:
    total = c.volatility * math.sqrt(c.maturity)
    return float(ndtr(c.sign * (math.log(c.forward / c.strike) / total - total / 2)))


def _comparison(c: Contract, steps: int, paths: int, seed: int) -> tuple[pd.DataFrame, float]:
    """Price from each method, and the one used as reference."""
    american = c.style == "american"
    lattice = compute.tree_result(c, steps)
    simulated = compute.simulate(c, paths, seed)
    reference = lattice.price if american else bs.contract_price(c)
    rows = []
    if not american:
        rows.append(("Black-Scholes", reference, None, "Exact formula"))
    rows.append(("Binomial tree", lattice.price, None, f"Leisen-Reimer, {lattice.steps} steps"))
    kind = "Least squares, 50 exercise dates" if american else "Terminal price"
    rows.append(
        (
            "Monte Carlo",
            simulated.price,
            1.96 * simulated.std_error,
            f"{kind}, {simulated.paths:,} paths",
        )
    )
    table = pd.DataFrame(rows, columns=["Method", "Price", "95% margin", "How"])
    table.insert(2, "Difference", table["Price"] - reference)
    return table, reference


def _profit_chart(c: Contract, value: float) -> None:
    width = max(3 * c.volatility * math.sqrt(c.maturity), 0.05)
    low = min(c.spot, c.strike) * math.exp(-min(width, 1.2))
    high = max(c.spot, c.strike) * math.exp(min(width, 0.9))
    spots = np.linspace(low, high, 161)
    today = compute.price_grid(c, tuple(spots), (c.maturity,), (c.volatility,))[0] - value
    expiry = np.maximum(c.sign * (spots - c.strike), 0) - value
    charts.show(charts.profit(spots, today, expiry, c.spot), "price_profit")


def render() -> None:
    c = current_contract()
    header("Price", c)

    with st.sidebar.expander("Accuracy"):
        steps = st.slider("Steps in the tree", 51, 2001, tree.DEFAULT_STEPS, 50)
        paths = st.select_slider(
            "Simulated paths",
            [10_000, 20_000, 40_000, 100_000, 200_000],
            40_000,
            format_func=lambda n: f"{n:,}",
        )
        seed = st.number_input("Random seed", 0, 1_000_000, 0, 1)

    table, value = _comparison(c, steps, paths, int(seed))
    headline("Value today", text.money(value), "What the option is worth under these inputs.")
    items = [
        ("If exercised now", text.money(c.intrinsic), "Intrinsic value."),
        (
            "Time value",
            text.money(value - c.intrinsic),
            "Value beyond immediate exercise. It can be negative for a European option.",
        ),
        (
            "Break-even at expiry",
            text.money(c.strike + c.sign * value),
            "Asset price at which a buyer gets the premium back, before interest.",
        ),
        (
            "Chance of ending in the money",
            text.percent(_chance_in_the_money(c)),
            "Risk-neutral probability, not a forecast.",
        ),
    ]
    if c.style == "american":
        premium = value - bs.contract_price(c)
        items.insert(
            0, ("Early exercise adds", text.money(max(premium, 0.0)), "Over the European option.")
        )
    metrics(items)

    st.subheader("Greeks")
    greeks = compute.all_greeks(c)
    greeks_row(greeks)

    left, right = st.columns([5, 4], gap="large")
    with left:
        st.subheader("Profit for the buyer")
        _profit_chart(c, value)
    with right:
        st.subheader("Do the methods agree?")
        st.dataframe(
            pd.DataFrame(
                {
                    "Method": table["Method"],
                    "Price": table["Price"].map(text.precise),
                    "Difference": [
                        "" if row.Difference == 0 else f"{row.Difference:+.6f}"
                        for row in table.itertuples()
                    ],
                    "95% margin": [
                        "" if pd.isna(margin) else f"±{margin:.4f}"
                        for margin in table["95% margin"]
                    ],
                }
            ),
            hide_index=True,
        )
        st.caption(
            ". ".join(
                f"{row.Method}: {row.How[0].lower() + row.How[1:] if not row.How.startswith('Leisen') else row.How}"
                for row in table.itertuples()
            )
            + "."
        )
        if c.style == "american":
            st.caption(
                "The difference is from the tree. Simulation finds a good exercise rule, never a "
                "perfect one, and only exercises on 50 dates, so it should land slightly below."
            )
        else:
            st.caption(
                "The difference is from Black-Scholes. For Monte Carlo it should stay inside the "
                "margin 95 times out of 100: change the random seed to see it move."
            )
        tables = export.report(c, table, greeks)
        with st.container(horizontal=True):
            st.download_button(
                "Download Excel",
                export.to_excel(tables),
                "option.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            st.download_button("Download CSV", export.to_csv(tables), "option.csv", "text/csv")
