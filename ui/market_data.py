"""Where market data comes from: Yahoo Finance, the ECB, a CSV file or the bundled example."""

from __future__ import annotations

import io
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import IO, TypeVar
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import streamlit as st

from pricing.chain import REQUIRED_COLUMNS, parity_forward

log = logging.getLogger(__name__)

SAMPLE_PATH = Path(__file__).parent.parent / "data" / "example_chain.csv"
SAMPLE_SPOT = 100.0
T = TypeVar("T")
NEW_YORK = ZoneInfo("America/New_York")
HOURS = "US options trade from 9:30 to 16:00 in New York"
_FRESH = 900  # Seconds. Yahoo's own prices are about 15 minutes late.
_MAX_EXPIRIES = 8
_KINDS = ("EQUITY", "ETF", "INDEX", "CURRENCY", "CRYPTOCURRENCY", "MUTUALFUND")
# An index pays no dividend itself, so its yield is read from a fund that tracks it.
_TRACKERS = {
    "^SPX": "SPY",
    "^XSP": "SPY",
    "^NDX": "QQQ",
    "^RUT": "IWM",
    "^DJX": "DIA",
    "^DJI": "DIA",
}
# Yahoo lists the options of these indices under another symbol than the one people know.
_LISTED_AS = {"^GSPC": "^SPX", "SPX": "^SPX", "NDX": "^NDX", "RUT": "^RUT", "DJX": "^DJX"}
_ECB = (
    "https://data-api.ecb.europa.eu/service/data/YC/"
    "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_3M+SR_1Y+SR_5Y+SR_10Y"
    "?lastNObservations=1&format=csvdata"
)
_ECB_YEARS = {"SR_3M": 0.25, "SR_1Y": 1.0, "SR_5Y": 5.0, "SR_10Y": 10.0}


class MarketDataError(Exception):
    """A problem with the data, described for the person using the app."""


@dataclass(frozen=True)
class Chain:
    quotes: pd.DataFrame
    spot: float
    source: str


@dataclass(frozen=True)
class Asset:
    """What the market says about one stock, fund or index."""

    symbol: str
    name: str
    currency: str
    is_index: bool
    spot: float
    time: datetime
    closes: pd.Series  # One year of daily closes.
    dividend: float  # Continuous yield.
    expiries: tuple[date, ...]

    def volatility(self, days: int = 252) -> float | None:
        """Yearly volatility of the last daily returns, or nothing with too little history."""
        returns = np.diff(np.log(self.closes.to_numpy(dtype=float)[-(days + 1) :]))
        if returns.size < 20 or not returns.std() > 0:
            return None
        gap = self.closes.index.to_series().diff().dt.days.mean()
        return float(returns.std(ddof=1) * math.sqrt(365.25 / gap))


def today() -> date:
    return datetime.now(NEW_YORK).date()


def example_chain() -> Chain:
    return Chain(pd.read_csv(SAMPLE_PATH), SAMPLE_SPOT, "Example")


def from_csv(file: IO[bytes], spot: float) -> Chain:
    try:
        quotes = pd.read_csv(file)
    except (ValueError, UnicodeDecodeError) as error:
        log.warning("Unreadable CSV: %s", error)
        raise MarketDataError("This file cannot be read as a CSV table.") from error
    quotes.columns = [str(name).strip().lower() for name in quotes.columns]
    missing = [name for name in REQUIRED_COLUMNS if name not in quotes.columns]
    if missing:
        raise MarketDataError(f"The file needs these columns too: {', '.join(missing)}.")
    return Chain(quotes, spot, "Your file")


def _ask_yahoo(what: str, request: Callable[[], T]) -> T:
    try:
        return request()
    except MarketDataError:
        raise
    except Exception as error:
        # yfinance raises many unrelated types: network, rate limits, changed pages.
        log.exception("Yahoo Finance request failed for %s", what)
        raise MarketDataError(
            f"Yahoo Finance did not answer for {what}. Wait a minute and try again, or type the "
            "numbers yourself."
        ) from error


def _paid_yield(ticker, info: dict, spot: float) -> float:
    """Announced yearly dividend if there is one, otherwise what was paid in the last year."""
    paid = info.get("dividendRate")
    if not paid:
        history = ticker.history(period="1y", auto_adjust=False)
        paid = float(history["Dividends"].sum()) if "Dividends" in history else 0.0
    return math.log1p(paid / spot)


@st.cache_data(ttl=_FRESH, max_entries=50, show_spinner=False)
def find_asset(query: str) -> Asset:
    """Look up a ticker, or the closest match to a company name."""
    import yfinance as yf  # Imported here because it is slow and manual use never needs it.

    def lookup(symbol: str) -> Asset | None:
        symbol = _LISTED_AS.get(symbol, symbol)
        ticker = yf.Ticker(symbol)
        try:
            info = ticker.info or {}
        except Exception as error:
            # An unknown symbol is an HTTP 404 here; anything else is a real failure.
            if "404" not in str(error):
                raise
            return None
        spot = info.get("regularMarketPrice")
        if not spot or info.get("quoteType") not in _KINDS:
            return None
        spot = float(spot)
        closes = ticker.history(period="1y")["Close"].dropna()
        is_index = info["quoteType"] == "INDEX"
        if symbol in _TRACKERS:
            tracker = yf.Ticker(_TRACKERS[symbol])
            tracked = tracker.info or {}
            dividend = _paid_yield(tracker, tracked, float(tracked["regularMarketPrice"]))
        else:
            dividend = _paid_yield(ticker, info, spot)
        first = today() + timedelta(days=1)
        expiries = tuple(d for d in map(date.fromisoformat, ticker.options) if d >= first)
        return Asset(
            symbol,
            info.get("shortName") or symbol,
            info.get("currency") or "",
            is_index,
            spot,
            datetime.fromtimestamp(info.get("regularMarketTime") or 0, UTC),
            closes,
            dividend,
            expiries,
        )

    def request() -> Asset:
        found = lookup(query.upper())
        if found is None:
            matches = yf.Search(query, max_results=5, news_count=0).quotes
            symbols = [m["symbol"] for m in matches if m.get("quoteType") in _KINDS[:3]]
            found = lookup(symbols[0]) if symbols else None
        if found is None:
            raise MarketDataError(f"Nothing found for “{query}”. Try its ticker, such as AAPL.")
        return found

    return _ask_yahoo(query, request)


def _yahoo_yields() -> tuple[tuple[float, float], ...]:
    import yfinance as yf

    def last(symbol: str) -> float:
        return float(yf.Ticker(symbol).history(period="5d")["Close"].dropna().iloc[-1]) / 100

    # The 13-week bill is quoted as a discount over 360 days, the notes as half-yearly yields.
    bill = -math.log(1 - last("^IRX") * 91 / 360) * 365 / 91
    notes = [(years, 2 * math.log1p(last(s) / 2)) for years, s in ((5.0, "^FVX"), (10.0, "^TNX"))]
    return ((0.25, bill), *notes)


def _ecb_yields() -> tuple[tuple[float, float], ...]:
    import requests

    answer = requests.get(_ECB, timeout=10)
    answer.raise_for_status()
    table = pd.read_csv(io.StringIO(answer.text))
    points = {_ECB_YEARS[row.DATA_TYPE_FM]: row.OBS_VALUE / 100 for row in table.itertuples()}
    return tuple(sorted(points.items()))


RATE_SOURCES = {
    "USD": ("US Treasury yields", _yahoo_yields),
    "EUR": ("the ECB yield curve", _ecb_yields),
}


@st.cache_data(ttl=6 * 3600, max_entries=5, show_spinner=False)
def _yield_curve(currency: str) -> tuple[tuple[float, float], ...]:
    return RATE_SOURCES[currency][1]()


def interest_rate(currency: str, maturity: float) -> float | None:
    """Continuous risk-free rate for a maturity in years, or nothing when no source has it."""
    if currency not in RATE_SOURCES:
        return None
    try:
        years, rates = zip(*_yield_curve(currency), strict=True)
    except Exception:
        # The app works without it: the rate already in the sidebar stays and the page says so.
        log.exception("No yield curve for %s", currency)
        return None
    return float(np.interp(maturity, years, rates))


@st.cache_data(ttl=_FRESH, max_entries=100, show_spinner=False)
def option_quotes(symbol: str, expiry: date) -> Chain:
    """Every contract of one expiry, with the asset price Yahoo sent along with it."""
    import yfinance as yf

    def request() -> Chain:
        sides = yf.Ticker(symbol).option_chain(expiry.isoformat())
        tables = [sides.calls.assign(kind="call"), sides.puts.assign(kind="put")]
        columns = ["kind", "strike", "bid", "ask", "lastPrice", "lastTradeDate"]
        columns += ["volume", "openInterest"]
        quotes = pd.concat(tables, ignore_index=True)[columns].rename(
            columns={
                "lastPrice": "last",
                "lastTradeDate": "traded",
                "openInterest": "open_interest",
            }
        )
        return Chain(quotes, float(sides.underlying["regularMarketPrice"]), symbol)

    return _ask_yahoo(symbol, request)


def spot_in_options(
    asset: Asset, chain: Chain, maturity: float, rate: float, dividend: float
) -> float:
    """Asset price the options are built on.

    Index options trade for hours while the index stands still, and only put-call parity shows
    where the market has moved. Parity is exact only without early exercise.
    """
    if not asset.is_index:
        return chain.spot
    forward = parity_forward(chain.quotes, chain.spot, maturity, rate)
    return forward * math.exp((dividend - rate) * maturity) if forward else chain.spot


def option_chain(asset: Asset, rate: float) -> Chain:
    """Quotes for up to eight expiries spread between five days and two years from now."""
    now = today()
    usable = [d for d in asset.expiries if 5 < (d - now).days < 730]
    if not usable:
        raise MarketDataError(f"{asset.symbol} has no options between 5 days and 2 years from now.")
    parts, spot = [], asset.spot
    for expiry in usable[:: max(1, -(-len(usable) // _MAX_EXPIRIES))]:
        chain = option_quotes(asset.symbol, expiry)
        years = (expiry - now).days / 365
        if not parts:  # The nearest expiry depends the least on rate and dividends.
            spot = spot_in_options(asset, chain, years, rate, asset.dividend)
        parts.append(chain.quotes.assign(expiry_years=years))
    quotes = pd.concat(parts, ignore_index=True)
    # Outside trading hours Yahoo sends zeros, and the few quotes left are stale.
    if ((quotes["bid"] > 0) & (quotes["ask"] > 0)).mean() < 0.2:
        raise MarketDataError(
            f"Yahoo Finance has almost no bid and ask prices for {asset.symbol} right now. "
            f"{HOURS}: try again then, or use the example."
        )
    return Chain(quotes, spot, asset.symbol)
