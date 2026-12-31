"""Where market data comes from: Yahoo Finance, the ECB, a CSV file or the bundled example."""

from __future__ import annotations

import io
import logging
import math
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import IO, TypeVar
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from pricing.chain import REQUIRED_COLUMNS, american_spot, parity_forward

from .cache import remember

log = logging.getLogger(__name__)

SAMPLE_PATH = Path(__file__).parent.parent / "data" / "example_chain.csv"
SAMPLE_SPOT, SAMPLE_RATE, SAMPLE_DIVIDEND = 100.0, 0.04, 0.012
T = TypeVar("T")
NEW_YORK = ZoneInfo("America/New_York")
HOURS = "US options trade from 9:30 to 16:00 in New York"
_FRESH = 60  # Seconds. Yahoo's own prices are about 15 minutes late.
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
    """A problem with the data, described for the person using the site."""


class NotFound(MarketDataError):
    """The source answered, and has nothing under this name."""


@dataclass(frozen=True)
class Chain:
    quotes: pd.DataFrame
    spot: float
    source: str
    time: datetime | None = None  # When the asset had this price.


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


@cache
def _yahoo():
    """yfinance, loaded on first use because it is slow and typed numbers never need it."""
    import yfinance

    # Its cache goes where a server may write.
    yfinance.set_tz_cache_location(f"{tempfile.gettempdir()}/yfinance")
    return yfinance


def _ask_yahoo[T](what: str, request: Callable[[], T]) -> T:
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


def _fund_yield(symbol: str) -> float:
    ticker = _yahoo().Ticker(symbol)
    info = ticker.info or {}
    return _paid_yield(ticker, info, float(info["regularMarketPrice"]))


def _expiries(ticker) -> tuple[date, ...]:
    return tuple(d for d in map(date.fromisoformat, ticker.options) if d > today())


@remember(seconds=_FRESH)
def find_asset(query: str) -> Asset:
    """Look up a ticker, or the closest match to a company name."""
    yf = _yahoo()

    def lookup(symbol: str) -> Asset | None:
        symbol = _LISTED_AS.get(symbol, symbol)
        ticker = yf.Ticker(symbol)
        # Asked together, because one after the other they take several seconds.
        with ThreadPoolExecutor(4) as pool:
            asked = pool.submit(lambda: ticker.info)
            history = pool.submit(lambda: ticker.history(period="1y")["Close"].dropna())
            expiries = pool.submit(_expiries, ticker)
            tracked = pool.submit(_fund_yield, _TRACKERS[symbol]) if symbol in _TRACKERS else None
        try:
            info = asked.result() or {}
        except Exception as error:
            # An unknown symbol is an HTTP 404 here; anything else is a real failure.
            if "404" not in str(error):
                raise
            return None
        spot = info.get("regularMarketPrice")
        if not spot or info.get("quoteType") not in _KINDS:
            return None
        return Asset(
            symbol,
            info.get("shortName") or symbol,
            info.get("currency") or "",
            info["quoteType"] == "INDEX",
            float(spot),
            datetime.fromtimestamp(info.get("regularMarketTime") or 0, UTC),
            history.result(),
            tracked.result() if tracked else _paid_yield(ticker, info, float(spot)),
            expiries.result(),
        )

    def request() -> Asset:
        found = lookup(query.upper())
        if found is None:
            matches = yf.Search(query, max_results=5, news_count=0).quotes
            symbols = [m["symbol"] for m in matches if m.get("quoteType") in _KINDS[:3]]
            found = lookup(symbols[0]) if symbols else None
        if found is None:
            raise NotFound(f"Nothing found for “{query}”. Try its ticker, such as AAPL.")
        return found

    return _ask_yahoo(query, request)


def _yahoo_yields() -> tuple[tuple[float, float], ...]:
    yf = _yahoo()

    def last(symbol: str) -> float:
        return float(yf.Ticker(symbol).history(period="5d")["Close"].dropna().iloc[-1]) / 100

    # The 13-week bill is quoted as a discount over 360 days, the notes as half-yearly yields.
    with ThreadPoolExecutor(3) as pool:
        bill, five, ten = pool.map(last, ("^IRX", "^FVX", "^TNX"))
    return (
        (0.25, -math.log(1 - bill * 91 / 360) * 365 / 91),
        (5.0, 2 * math.log1p(five / 2)),
        (10.0, 2 * math.log1p(ten / 2)),
    )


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


@remember(seconds=6 * 3600)
def _yield_curve(currency: str) -> tuple[tuple[float, float], ...]:
    return RATE_SOURCES[currency][1]()


def interest_rate(currency: str, maturity: float) -> float | None:
    """Continuous risk-free rate for a maturity in years, or nothing when no source has it."""
    if currency not in RATE_SOURCES:
        return None
    try:
        years, rates = zip(*_yield_curve(currency), strict=True)
    except Exception:
        # The site works without it: the rate already typed stays and the page says so.
        log.exception("No yield curve for %s", currency)
        return None
    return float(np.interp(maturity, years, rates))


@remember(seconds=_FRESH)
def option_quotes(symbol: str, expiry: date) -> Chain:
    """Every contract of one expiry, with the asset price Yahoo sent along with it."""
    yf = _yahoo()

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
        asset = sides.underlying
        when = datetime.fromtimestamp(asset.get("regularMarketTime") or 0, UTC)
        return Chain(quotes, float(asset["regularMarketPrice"]), symbol, when)

    return _ask_yahoo(symbol, request)


@remember(seconds=6 * 3600)
def _listed_expiries(symbol: str) -> tuple[date, ...]:
    return _ask_yahoo(symbol, lambda: _expiries(_yahoo().Ticker(symbol)))


def spot_in_options(chain: Chain, maturity: float, rate: float, dividend: float) -> float:
    """Asset price the options are built on.

    Index options trade for hours while the index stands still. Quotes of stock options arrive
    later than the price of the stock. In both cases only calls and puts together show it.
    """
    if not chain.source.startswith("^"):  # Yahoo's mark for an index, with European options.
        return american_spot(chain.quotes, chain.spot, maturity, rate, dividend) or chain.spot
    forward = parity_forward(chain.quotes, chain.spot, maturity, rate)
    return forward * math.exp((dividend - rate) * maturity) if forward else chain.spot


def option_chain(symbol: str, rate: float, dividend: float) -> Chain:
    """Quotes for up to eight expiries spread between five days and two years from now."""
    now = today()
    usable = [d for d in _listed_expiries(symbol) if 5 < (d - now).days < 730]
    if not usable:
        raise NotFound(f"{symbol} has no options between 5 days and 2 years from now.")
    chosen = usable[:: max(1, -(-len(usable) // _MAX_EXPIRIES))]
    with ThreadPoolExecutor(_MAX_EXPIRIES) as pool:
        chains = list(pool.map(lambda expiry: option_quotes(symbol, expiry), chosen))
    years = [(expiry - now).days / 365 for expiry in chosen]
    parts = [c.quotes.assign(expiry_years=t) for c, t in zip(chains, years, strict=True)]
    quotes = pd.concat(parts, ignore_index=True)
    # Outside trading hours Yahoo sends zeros, and the few quotes left are stale.
    if ((quotes["bid"] > 0) & (quotes["ask"] > 0)).mean() < 0.2:
        raise MarketDataError(
            f"Yahoo Finance has almost no bid and ask prices for {symbol} right now. "
            f"{HOURS}: try again then, or use the example."
        )
    # The nearest expiry depends the least on rate and dividends.
    spot = spot_in_options(chains[0], years[0], rate, dividend)
    return Chain(quotes, spot, symbol, chains[0].time)
