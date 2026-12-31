"""When it pays to exercise an American option, and how trees get there."""

from __future__ import annotations

import streamlit as st

from pricing import black_scholes as bs
from ui import charts, compute, text
from ui.layout import current_contract, header, metrics

STEPS = (5, 7, 9, 11, 15, 16, 21, 22, 27, 31, 36, 41, 50, 51, 64, 75, 90, 101, 126, 151, 180, 201)


def render() -> None:
    c = current_contract().with_(style="american")
    header("Early exercise", c)
    american = compute.tree_result(c, 1001).price
    european = bs.contract_price(c)
    metrics(
        [
            ("American", text.money(american), "Can be exercised on any day."),
            ("European", text.money(european), "Can be exercised only at expiry."),
            ("Right to exercise early", text.money(max(american - european, 0.0)), None),
        ]
    )

    st.subheader("When to exercise")
    boundary = compute.exercise_boundary(c)
    if boundary.exists:
        side = "below" if c.kind == "put" else "above"
        st.write(
            f"In the shaded area, {side} the line, exercising at once is worth more than waiting."
        )
        charts.show(charts.boundary(boundary, c.strike, c.spot, c.kind), "exercise_boundary")
    elif c.kind == "call":
        st.info(
            "Never before expiry. Exercising a call early means paying the strike sooner and "
            "losing the time value, and here no dividend makes up for it. Raise the dividend "
            "yield in the sidebar to see a boundary appear."
        )
    else:
        st.info(
            "Never before expiry. Exercising a put early is worth it for the interest earned on "
            "the strike, and with this rate there is none. Raise the interest rate in the sidebar "
            "to see a boundary appear."
        )

    st.subheader("How fast the tree converges")
    st.write(
        "The textbook tree zigzags because the strike falls at a different place between two nodes "
        "each time a step is added. Leisen and Reimer centre the tree on the strike."
    )
    values = compute.tree_convergence(c, STEPS)
    reference = compute.tree_result(c, 2001).price
    charts.show(
        charts.convergence(STEPS, values["lr"], values["crr"], reference), "tree_convergence"
    )
    st.caption(f"The reference is a tree with 2,001 steps: {text.precise(reference)}.")
