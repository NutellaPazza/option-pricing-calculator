"""Implied volatility: from one price, from a whole option chain, and from the Heston model."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import streamlit as st

from pricing import Contract, heston
from pricing import black_scholes as bs
from ui import charts, compute, market_data, text
from ui.layout import current_contract, header, metrics

SECTIONS = ["Option chain", "One price", "Heston model"]


def _one_price(c: Contract) -> None:
    st.write("Which volatility makes Black-Scholes give the price you see in the market?")
    c = c.with_(style="european")
    fair = bs.contract_price(c)
    quote = st.number_input(
        "Market price",
        min_value=0.0,
        value=round(fair * 1.1, 4),
        step=max(round(fair / 50, 4), 0.0001),
        format="%.4f",
        width=220,
        key=f"quote_{fair:.6g}",
    )
    solved = float(
        bs.implied_volatility(quote, c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind)
    )
    if math.isnan(solved):
        low, high = bs.no_arbitrage_bounds(c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind)
        st.warning(
            f"No volatility gives this price. A European {c.kind} like this one must cost more "
            f"than {text.precise(float(low))} and less than {text.precise(float(high))}."
        )
        return
    metrics(
        [
            ("Implied volatility", text.percent(solved, 2), None),
            ("Volatility in the sidebar", text.percent(c.volatility, 2), None),
            ("Price at that volatility", text.precise(fair), None),
        ]
    )


def _pick_chain(c: Contract) -> market_data.Chain | None:
    source = st.segmented_control(
        "Quotes from",
        ["Example", "Yahoo Finance", "CSV file"],
        default="Example",
        key="chain_source",
    )
    if source == "Yahoo Finance":
        with (
            st.form("ticker", border=False),
            st.container(horizontal=True, vertical_alignment="bottom"),
        ):
            ticker = st.text_input("Ticker", placeholder="AAPL", max_chars=12, width=180)
            asked = st.form_submit_button("Get quotes")
        if asked:
            st.session_state["ticker_loaded"] = ticker.strip()
        loaded = st.session_state.get("ticker_loaded")
        if not loaded:
            st.caption("Delayed quotes. Bid and ask are often empty while the market is closed.")
            return None
        with st.spinner("Asking Yahoo Finance"):
            return market_data.from_yahoo(loaded)
    if source == "CSV file":
        file = st.file_uploader(
            "Option chain",
            type="csv",
            help="Columns: expiry_years, strike, kind (call or put), bid, ask.",
        )
        spot = st.number_input("Spot price of the asset", 0.01, 1e6, c.spot, 1.0, width=220)
        st.caption("Columns needed: expiry_years, strike, kind (call or put), bid, ask.")
        return market_data.from_csv(file, spot) if file else None
    st.caption(
        "Invented quotes, produced by a Heston model with some noise added. They are here to show "
        "how the page works and describe no real asset."
    )
    return market_data.example_chain()


def _liquid(table: pd.DataFrame) -> pd.DataFrame:
    """Quotes worth fitting: within three standard deviations, at most 25 for each expiry."""
    level = table["iv"].median()
    distance = table["log_moneyness"].abs() / (level * np.sqrt(table["expiry_years"]))
    near = table[distance < 3]
    parts = []
    for _, rows in near.groupby("expiry_years"):
        if len(rows) >= 3:
            picks = np.unique(np.linspace(0, len(rows) - 1, min(len(rows), 25)).round().astype(int))
            parts.append(rows.iloc[picks])
    return pd.concat(parts) if parts else near.iloc[:0]


def _parameters_table(p: heston.HestonParameters) -> None:
    metrics(
        [
            ("Volatility today", text.percent(math.sqrt(p.variance)), "Square root of v0."),
            (
                "Long-run volatility",
                text.percent(math.sqrt(p.long_variance)),
                "Square root of theta, the level it returns to.",
            ),
            ("Speed of return", f"{p.reversion:.2f}", "Kappa, per year."),
            ("Volatility of volatility", f"{p.vol_of_vol:.2f}", "Xi."),
            (
                "Correlation",
                f"{p.correlation:+.2f}",
                "Rho. Negative means volatility rises when the price falls.",
            ),
        ]
    )


def _surface(spot: float, rate: float, dividend: float, p: heston.HestonParameters, longest: float):
    maturities = np.linspace(min(0.08, longest / 3), longest, 24)
    moneyness = np.linspace(0.7, 1.3, 31)
    vols = np.array(
        [heston.implied_vols(spot, spot * moneyness, t, rate, p, dividend) for t in maturities]
    )
    charts.show(charts.surface(maturities * 365, moneyness, vols), "vol_surface")


def _chain(c: Contract) -> None:
    try:
        chain = _pick_chain(c)
    except market_data.MarketDataError as error:
        st.warning(str(error))
        return
    if chain is None:
        return
    try:
        table, expiries = compute.solve_chain(chain.quotes, chain.spot, c.rate, c.dividend)
    except ValueError as error:
        st.warning(str(error))
        return
    fitted = _liquid(table)
    if len(fitted) < 5:
        st.warning("Too few usable quotes to fit a model. Try a more traded asset.")
        return
    result = compute.calibrate(fitted, chain.spot)
    p = result.parameters

    st.subheader("Smile")
    names = {text.days(e.maturity * 365): e for e in expiries}
    chosen = (
        st.select_slider("Expiry", list(names), list(names)[len(names) // 2])
        if len(names) > 1
        else next(iter(names))
    )
    expiry = names[chosen]
    quotes = table[table["expiry_years"] == expiry.maturity]
    shown = quotes[quotes["log_moneyness"].abs() < 4 * quotes["iv"].median() * expiry.maturity**0.5]
    shown = quotes if shown.empty else shown
    strikes = np.linspace(shown["strike"].min(), shown["strike"].max(), 80)
    model = heston.implied_vols(
        chain.spot, strikes, expiry.maturity, expiry.rate, p, expiry.dividend
    )
    charts.show(charts.smile(shown, strikes, model, expiry.forward), "smile")
    origin = (
        "the one that makes calls and puts agree at the rate used"
        if expiry.from_parity
        else "taken from the sidebar, because too few calls and puts share a strike"
    )
    st.caption(
        f"{chain.source}, spot {text.money(chain.spot)}. Dividend yield "
        f"{text.percent(expiry.dividend, 2)}, {origin}. Rate {text.percent(expiry.rate, 2)}, from "
        "the sidebar. American quotes are read as European, a small error away from the money."
    )

    st.subheader("Heston fitted to all expiries")
    _parameters_table(p)
    st.caption(
        f"Average error {100 * result.rmse:.2f} volatility points on {result.quotes} quotes."
        + ("" if p.feller else " With these values the variance can touch zero.")
    )
    st.subheader("Fitted surface")
    _surface(chain.spot, c.rate, expiries[-1].dividend, p, expiries[-1].maturity)

    with st.expander("Quotes and implied volatilities"):
        view = table.assign(days=table["expiry_years"] * 365, iv=100 * table["iv"])
        columns = ["days", "strike", "kind", "bid", "ask", "iv"]
        st.dataframe(
            view[columns],
            hide_index=True,
            column_config={
                "days": st.column_config.NumberColumn("Days", format="%.0f"),
                "strike": st.column_config.NumberColumn("Strike", format="%.2f"),
                "kind": "Type",
                "bid": st.column_config.NumberColumn("Bid", format="%.2f"),
                "ask": st.column_config.NumberColumn("Ask", format="%.2f"),
                "iv": st.column_config.NumberColumn("Implied volatility", format="%.2f%%"),
            },
        )


def _heston(c: Contract) -> None:
    st.write(
        "Black-Scholes keeps volatility still. In the Heston model it moves, and that alone is "
        "enough to bend the smile. Change the parameters to see how."
    )
    left, right = st.columns([2, 3], gap="large")
    with left:
        today = st.slider("Volatility today (%)", 5.0, 100.0, 20.0, 1.0)
        long_run = st.slider("Long-run volatility (%)", 5.0, 100.0, 25.0, 1.0)
        reversion = st.slider("Speed of return", 0.1, 10.0, 1.5, 0.1)
        vol_of_vol = st.slider("Volatility of volatility", 0.05, 2.0, 0.6, 0.05)
        correlation = st.slider("Correlation with the price", -0.95, 0.95, -0.7, 0.05)
    p = heston.HestonParameters(
        (today / 100) ** 2, (long_run / 100) ** 2, reversion, vol_of_vol, correlation
    )
    spread = math.sqrt(p.mean_variance(c.maturity) * c.maturity)
    strikes = c.forward * np.exp(np.linspace(-2.2, 1.8, 80) * spread)
    vols = heston.implied_vols(c.spot, strikes, c.maturity, c.rate, p, c.dividend)
    with right:
        charts.show(charts.smile(None, strikes, vols, c.forward), "heston_smile")
        value = float(heston.price(c.spot, c.strike, c.maturity, c.rate, p, c.dividend, c.kind))
        flat = c.with_(volatility=math.sqrt(p.mean_variance(c.maturity)), style="european")
        metrics(
            [
                (f"This {c.kind} under Heston", text.precise(value), "European exercise."),
                (
                    "Black-Scholes, same average variance",
                    text.precise(bs.contract_price(flat)),
                    None,
                ),
            ]
        )
    st.subheader("Surface")
    _surface(c.spot, c.rate, c.dividend, p, max(c.maturity, 0.5))


def render() -> None:
    c = current_contract()
    header("Volatility")
    section = st.segmented_control(
        "Start from", SECTIONS, default=SECTIONS[0], key="volatility_section"
    )
    {"Option chain": _chain, "One price": _one_price, "Heston model": _heston}[
        section or SECTIONS[0]
    ](c)
