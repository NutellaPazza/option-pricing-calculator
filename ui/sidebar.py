"""The contract, shared by every page and kept in the address bar so it can be sent as a link."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import streamlit as st

from pricing import Contract

from . import market_data, text
from .market_data import Asset, MarketDataError


@dataclass(frozen=True, slots=True)
class Field:
    label: str
    default: float
    low: float
    high: float
    step: float
    help: str
    format: str = "%.2f"


FIELDS = {
    "spot": Field("Spot price", 100.0, 0.01, 1_000_000.0, 1.0, "Price of the asset today."),
    "strike": Field(
        "Strike price", 100.0, 0.01, 1_000_000.0, 1.0, "Price at which the option buys or sells."
    ),
    "days": Field("Days to expiry", 365, 1, 3650, 1, "Calendar days, out of 365 a year.", "%d"),
    "vol": Field(
        "Volatility (% a year)", 20.0, 0.5, 300.0, 1.0, "How much the asset price moves in a year."
    ),
    "rate": Field(
        "Interest rate (% a year)", 5.0, -10.0, 50.0, 0.25, "Risk-free, continuously compounded."
    ),
    "yield": Field(
        "Dividend yield (% a year)", 0.0, -10.0, 50.0, 0.25, "Continuous. For a currency, its rate."
    ),
}
CHOICES = {"kind": ("call", "put"), "style": ("european", "american")}
POPULAR = {
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "NVDA": "Nvidia",
    "AMZN": "Amazon",
    "GOOGL": "Alphabet",
    "META": "Meta",
    "TSLA": "Tesla",
    "JPM": "JPMorgan",
    "KO": "Coca-Cola",
    "^SPX": "S&P 500 index",
    "^NDX": "Nasdaq 100 index",
    "^RUT": "Russell 2000 index",
    "SPY": "S&P 500 fund",
    "QQQ": "Nasdaq 100 fund",
    "GLD": "Gold fund",
    "TLT": "US Treasury bond fund",
}


def _key(name: str) -> str:
    return f"contract_{name}"


def _from_address(name: str) -> float | str:
    """The value in the link, or the default when it is absent or makes no sense."""
    raw = st.query_params.get(name, "")
    if name in CHOICES:
        return raw if raw in CHOICES[name] else CHOICES[name][0]
    field = FIELDS[name]
    try:
        value = float(raw)
    except ValueError:
        return field.default
    if not field.low <= value <= field.high:
        return field.default
    return round(value) if isinstance(field.default, int) else value


def _put(name: str, value: float) -> None:
    """Fill an input, inside the limits it accepts."""
    field = FIELDS[name]
    st.session_state[_key(name)] = min(max(value, field.low), field.high)


def _reset() -> None:
    st.session_state["asset_query"] = None
    for name, options in CHOICES.items():
        st.session_state[_key(name)] = options[0]
    for name, field in FIELDS.items():
        st.session_state[_key(name)] = field.default


def _refresh() -> None:
    market_data.find_asset.clear()
    market_data.option_quotes.clear()
    st.session_state["asset_loaded"] = None


def _number(name: str) -> float:
    field = FIELDS[name]
    return st.sidebar.number_input(
        field.label,
        min_value=field.low,
        max_value=field.high,
        step=field.step,
        format=field.format,
        help=field.help,
        key=_key(name),
    )


def _choice(name: str, label: str) -> str:
    return st.sidebar.radio(
        label, CHOICES[name], format_func=str.capitalize, horizontal=True, key=_key(name)
    )


def _days_to(expiry: date) -> int:
    return max((expiry - market_data.today()).days, 1)


def _fill(asset: Asset) -> None:
    """Replace the inputs with market values.

    The contract and the volatility are choices, so they survive a refresh or a link.
    """
    same = st.query_params.get("asset") == asset.symbol
    _put("spot", round(asset.spot, 2 if asset.spot >= 1 else 4))
    volatility = asset.volatility()
    if volatility and not (same and "vol" in st.query_params):
        _put("vol", round(100 * volatility, 2))
    _put("yield", round(100 * asset.dividend, 2))
    if not (same and "style" in st.query_params):
        # Index options can only be exercised at expiry; options on shares and funds any day.
        st.session_state[_key("style")] = "european" if asset.is_index else "american"
    if not (same and "strike" in st.query_params):
        _put("strike", round(asset.spot, 2))
    if asset.expiries:
        linked = [d for d in asset.expiries if d.isoformat() == st.query_params.get("expiry")]
        later = [d for d in asset.expiries if _days_to(d) >= 30]
        st.session_state["asset_expiry"] = (
            linked[0] if same and linked else later[0] if later else asset.expiries[-1]
        )
        maturity = _days_to(st.session_state["asset_expiry"]) / 365
    else:
        maturity = st.session_state[_key("days")] / 365
    _fill_rate(asset, maturity)


def _fill_rate(asset: Asset, maturity: float) -> None:
    rate = market_data.interest_rate(asset.currency, maturity)
    st.session_state["asset_rate_found"] = rate is not None
    if rate is not None:
        _put("rate", round(100 * rate, 2))


def _expiry_changed() -> None:
    _fill_rate(st.session_state["asset"], _days_to(st.session_state["asset_expiry"]) / 365)


def _pick_asset() -> Asset | None:
    if "asset_query" not in st.session_state:
        st.session_state["asset_query"] = st.query_params.get("asset") or None
    query = st.sidebar.selectbox(
        "Stock, ETF or index",
        list(POPULAR),
        format_func=lambda s: f"{s} · {POPULAR[s]}" if s in POPULAR else s,
        placeholder="Type a ticker or a name",
        accept_new_options=True,
        key="asset_query",
        help="Fills the inputs below with delayed data from Yahoo Finance. Leave it empty to "
        "type your own numbers.",
    )
    query = (query or "").strip()[:60]
    if not query:
        st.session_state["asset"] = st.session_state["asset_loaded"] = None
        return None
    if st.session_state.get("asset_loaded") != query:
        # Remembered even after a failure, so an unknown name is not asked again at every click.
        st.session_state["asset_loaded"] = query
        st.session_state["asset"] = st.session_state["asset_problem"] = None
        try:
            with st.sidebar, st.spinner("Getting market data"):
                asset = market_data.find_asset(query)
                _fill(asset)
            st.session_state["asset"] = asset
        except MarketDataError as problem:
            st.session_state["asset_problem"] = str(problem)
    asset = st.session_state["asset"]
    if asset is None:
        st.sidebar.warning(st.session_state["asset_problem"])
        st.sidebar.button("Try again", on_click=_refresh, width="stretch")
        return None
    st.sidebar.caption(
        f"{asset.name}, {text.money(asset.spot)} {asset.currency}. "
        f"{asset.time.astimezone(market_data.NEW_YORK):%d %b %H:%M} New York time."
    )
    st.sidebar.button("Refresh", on_click=_refresh, width="stretch")
    return asset


def _listed_contract(asset: Asset) -> tuple[date, float] | None:
    """Expiry and strike, chosen among the contracts that really trade."""
    expiry = st.sidebar.selectbox(
        "Expiry",
        asset.expiries,
        format_func=lambda d: f"{d:%d %b %Y} · {text.days(_days_to(d))}",
        key="asset_expiry",
        on_change=_expiry_changed,
    )
    try:
        quotes = market_data.option_quotes(asset.symbol, expiry).quotes
    except MarketDataError as problem:
        st.sidebar.warning(str(problem))
        return None
    kind = st.session_state[_key("kind")]
    strikes = sorted(quotes.loc[quotes["kind"] == kind, "strike"].unique().tolist())
    if not strikes:
        st.sidebar.warning(f"No {kind} is listed for this date. Choose another expiry.")
        return None
    wanted = st.session_state[_key("strike")]
    st.session_state["asset_strike"] = min(strikes, key=lambda k: abs(k - wanted))
    strike = st.sidebar.selectbox(
        "Strike price",
        strikes,
        format_func=lambda k: f"{k:,.2f}",
        key="asset_strike",
        help=FIELDS["strike"].help,
        on_change=lambda: _put("strike", st.session_state["asset_strike"]),
    )
    return expiry, strike


def contract_inputs() -> Contract:
    for name in (*CHOICES, *FIELDS):
        # Writing the value back keeps it alive while its input is not on screen.
        st.session_state[_key(name)] = st.session_state.get(_key(name), _from_address(name))

    st.sidebar.subheader("Market data")
    asset = _pick_asset()

    st.sidebar.subheader("Contract")
    kind = _choice("kind", "Type")
    style = _choice("style", "Exercise")
    listed = _listed_contract(asset) if asset and asset.expiries else None
    if asset and not asset.expiries:
        st.sidebar.caption(
            "Yahoo Finance lists no options for this asset: choose strike and days yourself."
        )
    values = {"spot": _number("spot")}
    if listed:
        expiry, strike = listed
        values["strike"], values["days"] = strike, _days_to(expiry)
        _put("strike", strike)
        _put("days", values["days"])
    else:
        values["strike"], values["days"] = _number("strike"), _number("days")
    values |= {name: _number(name) for name in ("vol", "rate", "yield")}
    if asset:
        source = market_data.RATE_SOURCES.get(asset.currency, ("",))[0]
        st.sidebar.caption(
            "Volatility starts from the daily returns of the last year. "
            + (
                f"The rate comes from {source}."
                if st.session_state["asset_rate_found"]
                else f"No rate found for {asset.currency}: check the one above."
            )
        )
    st.sidebar.button("Reset", on_click=_reset, width="stretch")

    address = {"kind": kind, "style": style}
    address |= {name: f"{value:.10g}" for name, value in values.items()}
    if asset:
        address["asset"] = asset.symbol
    if listed:
        address["expiry"] = listed[0].isoformat()
    st.session_state["listed_expiry"] = listed[0] if listed else None
    st.query_params.from_dict(address)
    return Contract(
        spot=values["spot"],
        strike=values["strike"],
        maturity=values["days"] / 365,
        rate=values["rate"] / 100,
        volatility=values["vol"] / 100,
        dividend=values["yield"] / 100,
        kind=kind,  # type: ignore[arg-type]
        style=style,  # type: ignore[arg-type]
    )
