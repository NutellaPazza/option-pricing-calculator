"""The chosen contract in the real market, next to what the model says."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import streamlit as st

from pricing import Contract
from ui import charts, compute, market_data, text
from ui.layout import current_contract, header, metrics
from ui.market_data import Asset, Chain, MarketDataError

EXAMPLES = {"AAPL": "Apple", "SPY": "S&P 500 fund", "^SPX": "S&P 500 index", "GLD": "Gold fund"}


def _with_prices(quotes: pd.DataFrame, asset: Asset) -> pd.DataFrame:
    """Add one market price for each contract: the middle of bid and ask, or the last trade.

    A last trade only counts as current when it was made on the day of the asset price.
    """
    quoted = (quotes["bid"] > 0) & (quotes["ask"] >= quotes["bid"])
    middle = (quotes["bid"] + quotes["ask"]) / 2
    traded = quotes["traded"].dt.tz_convert(market_data.NEW_YORK)
    same_day = traded.dt.date == asset.time.astimezone(market_data.NEW_YORK).date()
    return quotes.assign(
        traded=traded,
        quoted=quoted,
        current=quoted | same_day,
        price=middle.where(quoted, quotes["last"]),
    )


def _open(symbol: str) -> None:
    st.session_state["asset_query"] = symbol


def _use_volatility(percent: float) -> None:
    st.session_state["contract_vol"] = percent


def _asset(asset: Asset, c: Contract) -> None:
    month, year = asset.volatility(21), asset.volatility()
    closes = asset.closes
    items = [("Price", f"{text.money(asset.spot)} {asset.currency}".strip(), None)]
    if len(closes) > 200:
        change = asset.spot / float(closes.iloc[0]) - 1
        items.append(("Change in a year", f"{100 * change:+.1f}%", "Dividends included."))
    if month:
        items.append(("Volatility, last month", text.percent(month), "From 21 daily returns."))
    if year:
        items.append(("Volatility, last year", text.percent(year), "From daily returns."))
    items.append(("Dividend yield", text.percent(asset.dividend, 2), "Continuous."))
    metrics(items)
    if len(closes) > 1:
        charts.show(charts.history(closes, c.strike, asset.currency), "history")


def _contract(c: Contract, quotes: pd.DataFrame) -> None:
    st.subheader("This contract")
    row = quotes[(quotes["kind"] == c.kind) & np.isclose(quotes["strike"], c.strike)].iloc[0]
    value = compute.value(c)
    if not row["price"] > 0:
        st.info(f"The market has no price for this {c.kind}. The model says {text.money(value)}.")
        return
    if not row["current"]:
        metrics([("Model price", text.money(value), "With the volatility in the sidebar.")])
        st.caption(
            f"No price to compare it with: the last trade, at {text.money(row['price'])}, was on "
            f"{row['traded']:%d %b %Y}, and the asset may have moved since. The table below has "
            "the strikes with a current price."
        )
        return
    items = [
        ("Model price", text.money(value), "With the volatility in the sidebar."),
        ("Model minus market", f"{value - row['price']:+,.2f}", None),
    ]
    if row["quoted"]:
        spread = f"{text.money(row['bid'])} to {text.money(row['ask'])}"
        items = [
            ("Market price", text.money(row["price"]), "Middle of bid and ask."),
            ("Bid and ask", spread, None),
            *items,
        ]
    else:
        items.insert(0, ("Last trade", text.money(row["price"]), None))
    implied = compute.implied_volatility(c, float(row["price"]))
    if not math.isnan(implied):
        meaning = "The volatility at which the model gives the market price."
        items.append(("Implied volatility", text.percent(implied), meaning))
    metrics(items)
    if not row["quoted"]:
        st.caption(
            f"No bid and ask right now: {market_data.HOURS}. The last trade was on "
            f"{row['traded']:%d %b at %H:%M}, so the asset price may have been a little different."
        )
    if math.isnan(implied):
        st.caption("No volatility gives this market price. The contract hardly depends on it.")
        return
    st.write(
        f"The model uses {text.percent(c.volatility)} volatility and the market price implies "
        f"{text.percent(implied)}. That difference explains the gap between the two prices."
    )
    st.button(
        f"Use {text.percent(implied)} on every page",
        on_click=_use_volatility,
        args=(round(100 * implied, 2),),
    )


def _chain(c: Contract, quotes: pd.DataFrame) -> None:
    st.subheader(f"Every {c.kind} with this expiry")
    reach = max(3 * c.volatility * math.sqrt(c.maturity), 0.05)
    side = quotes[(quotes["kind"] == c.kind) & quotes["current"] & (quotes["price"] > 0)]
    near = side[np.abs(np.log(side["strike"] / c.spot)) < reach].sort_values("strike")
    if near.empty:
        st.info("No contract near the asset price has a current market price.")
        return
    # An even selection keeps the page quick: some indices list hundreds of strikes.
    near = near.iloc[np.unique(np.linspace(0, len(near) - 1, min(len(near), 60)).astype(int))]
    model = compute.against_market(c, tuple(near["strike"]), tuple(near["price"]))
    table = {"Strike": near["strike"].to_numpy()}
    if near["quoted"].any():
        table["Bid"] = near["bid"].where(near["quoted"]).to_numpy()
        table["Ask"] = near["ask"].where(near["quoted"]).to_numpy()
    if not near["quoted"].all():
        table["Last trade"] = near["last"].to_numpy()
    table |= {
        "Model": model["model"],
        "Model minus market": model["model"] - near["price"].to_numpy(),
        "Implied volatility": 100 * model["iv"],
        "Volume": near["volume"].to_numpy(),
    }
    number = st.column_config.NumberColumn
    st.dataframe(
        pd.DataFrame(table),
        hide_index=True,
        column_config={
            **{name: number(format="%.2f") for name in ("Strike", "Bid", "Ask", "Last trade")},
            "Model": number(format="%.2f"),
            "Model minus market": number(format="%+.2f"),
            "Implied volatility": number(format="%.1f%%"),
            "Volume": number(format="%d"),
        },
    )
    st.caption(
        "Only contracts quoted now or traded on the day of the asset price. The model uses one "
        "volatility for every strike, so it misses the smile: see the Volatility page."
    )


def _quotes(asset: Asset) -> Chain | None:
    expiry = st.session_state["listed_expiry"]
    if expiry is None:
        return None
    try:
        return market_data.option_quotes(asset.symbol, expiry)
    except MarketDataError as problem:
        st.warning(str(problem))
        return None


def render() -> None:
    c = current_contract()
    asset: Asset | None = st.session_state.get("asset")
    if asset is None:
        header("Market")
        st.write(
            "Choose a stock, ETF or index in the sidebar. Its price, volatility, dividends and "
            "interest rate fill the inputs of every page, and its listed options appear here next "
            "to the model price."
        )
        with st.container(horizontal=True):
            for symbol, name in EXAMPLES.items():
                st.button(name, key=f"open_{symbol}", on_click=_open, args=(symbol,))
        st.caption("Data from Yahoo Finance, about 15 minutes late. For study, not for trading.")
        return
    header(asset.name, c)
    _asset(asset, c)
    chain = _quotes(asset)
    if chain is not None:
        quotes = _with_prices(chain.quotes, asset)
        spot = market_data.spot_in_options(asset, chain, c.maturity, c.rate, c.dividend)
        if abs(c.spot / spot - 1) > 0.001:
            st.caption(
                f"The options are priced with the asset at {text.money(spot)}, not at the "
                f"{text.money(c.spot)} in the sidebar. This section uses {text.money(spot)}."
            )
        _contract(c.with_(spot=spot), quotes)
        _chain(c.with_(spot=spot), quotes)
    st.caption("Data from Yahoo Finance, about 15 minutes late. For study, not for trading.")
