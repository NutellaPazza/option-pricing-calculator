"""Where option chains come from: Yahoo Finance, a CSV file or the bundled example."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

import pandas as pd
import streamlit as st

from pricing.chain import REQUIRED_COLUMNS

log = logging.getLogger(__name__)

SAMPLE_PATH = Path(__file__).parent.parent / "data" / "example_chain.csv"
SAMPLE_SPOT = 100.0
_MAX_EXPIRIES = 8


class MarketDataError(Exception):
    """A problem with the data, described for the person using the app."""


@dataclass(frozen=True)
class Chain:
    quotes: pd.DataFrame
    spot: float
    source: str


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


@st.cache_data(ttl=900, max_entries=20, show_spinner=False)
def from_yahoo(ticker: str) -> Chain:
    """Delayed quotes for up to eight expiries spread over the next two years."""
    import yfinance as yf  # Imported here because it is slow and most sessions never need it.

    symbol = ticker.strip().upper()
    try:
        asset = yf.Ticker(symbol)
        dates = asset.options
        if not dates:
            raise MarketDataError(f"Yahoo Finance lists no options for {symbol}.")
        spot = float(asset.fast_info["lastPrice"])
        now = datetime.now(UTC)
        years = {
            date: (datetime.fromisoformat(f"{date}T21:00:00+00:00") - now).total_seconds()
            / (365 * 86_400)
            for date in dates
        }
        usable = [date for date in dates if 5 / 365 < years[date] < 2]
        stride = max(1, -(-len(usable) // _MAX_EXPIRIES))
        rows = []
        for date in usable[::stride]:
            sides = asset.option_chain(date)
            for kind, table in (("call", sides.calls), ("put", sides.puts)):
                part = table[["strike", "bid", "ask"]].copy()
                part["kind"], part["expiry_years"] = kind, years[date]
                rows.append(part)
    except MarketDataError:
        raise
    except Exception as error:
        # yfinance raises many unrelated types: network, rate limits, changed pages.
        log.exception("Yahoo Finance request failed for %s", symbol)
        raise MarketDataError(
            f"Yahoo Finance did not answer for {symbol}. "
            "Check the ticker, or wait a minute and try again."
        ) from error
    if not rows:
        raise MarketDataError(f"{symbol} has no expiry between 5 days and 2 years from now.")
    return Chain(pd.concat(rows, ignore_index=True), spot, symbol)
