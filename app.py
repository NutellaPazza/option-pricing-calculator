"""Entry point of the Streamlit app: streamlit run app.py"""

from __future__ import annotations

import logging

import streamlit as st

from ui.sidebar import contract_inputs
from views import (
    exercise,
    exotics,
    greeks,
    market,
    method,
    price,
    scenarios,
    strategies,
    volatility,
)

log = logging.getLogger("app")

REPOSITORY = "https://github.com/NutellaPazza/option-pricing-calculator"

st.set_page_config(
    page_title="Option Pricing Calculator",
    page_icon=":material/show_chart:",
    layout="wide",
    menu_items={
        "Report a bug": f"{REPOSITORY}/issues",
        "About": f"Option pricing engine and app by Giovanni De Stasio. [Code]({REPOSITORY})",
    },
)

PAGES = [
    st.Page(price.render, title="Price", url_path="price", default=True),
    st.Page(market.render, title="Market", url_path="market"),
    st.Page(greeks.render, title="Greeks", url_path="greeks"),
    st.Page(scenarios.render, title="Scenarios", url_path="scenarios"),
    st.Page(strategies.render, title="Strategies", url_path="strategies"),
    st.Page(volatility.render, title="Volatility", url_path="volatility"),
    st.Page(exercise.render, title="Early exercise", url_path="early-exercise"),
    st.Page(exotics.render, title="Exotics", url_path="exotics"),
    st.Page(method.render, title="Method", url_path="method"),
]

page = st.navigation(PAGES, position="top")
# The inputs are drawn here and not in the pages, so they survive a change of page.
st.session_state["contract"] = contract_inputs()

try:
    page.run()
except ValueError as error:
    # The engine raises ValueError with a sentence written for the reader.
    log.warning("Refused input on %s: %s", page.title, error)
    st.warning(f"{error} Change the inputs in the sidebar to continue.")
except Exception:
    log.exception("Page %s failed", page.title)
    st.error(
        "This page could not be calculated. Press Reset in the sidebar to go back to the "
        "starting contract, and please report the inputs you used."
    )
