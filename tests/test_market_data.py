"""Quotes from outside: what is read, and what is refused with a sentence people understand."""

import io
import math
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yfinance
from fastapi.testclient import TestClient

from api.index import app
from market import cache, data
from market.data import MarketDataError
from pricing import Contract, chain, tree
from pricing import black_scholes as bs
from pricing.chain import REQUIRED_COLUMNS

client = TestClient(app)
SAMPLE = data.SAMPLE_PATH.read_bytes()


class FakeYahoo:
    """Stands in for yfinance.Ticker. Prices come from Black-Scholes, so answers are known."""

    spot, rate, dividend, volatility = 200.0, 0.04, 0.01, 0.3
    days = (0, 3, 30, 60, 90, 1000)
    live = True
    traded = None
    options_spot = spot

    def __init__(self, symbol):
        self.symbol = symbol
        self.known = symbol in {"AAPL", "NOOPT", "^SPX", "SPY", "^IRX", "^FVX", "^TNX"}

    @property
    def info(self):
        if not self.known:
            raise RuntimeError("HTTP Error 404: Quote not found")
        return {
            "shortName": f"{self.symbol} Inc.",
            "quoteType": "INDEX" if self.symbol.startswith("^") else "EQUITY",
            "currency": "USD",
            "regularMarketPrice": self.spot,
            "regularMarketTime": datetime.now(UTC).timestamp(),
            "dividendRate": None if self.symbol.startswith("^") else self.spot * self.dividend,
        }

    @property
    def options(self):
        if self.symbol == "NOOPT":
            return ()
        return tuple((data.today() + timedelta(days=d)).isoformat() for d in self.days)

    def history(self, period, auto_adjust=True):
        index = pd.date_range(end="2026-12-30", periods=252, freq="B", tz="America/New_York")
        if self.symbol in {"^IRX", "^FVX", "^TNX"}:
            return pd.DataFrame({"Close": 4.0}, index=index)
        returns = np.resize([0.01, -0.01], 252)
        return pd.DataFrame({"Close": self.spot * np.exp(np.cumsum(returns))}, index=index)

    def option_chain(self, day):
        maturity = max((date.fromisoformat(day) - data.today()).days, 1) / 365
        strikes = np.arange(150.0, 251.0, 5)
        sides = {}
        for kind in ("call", "put"):
            fair = bs.price(
                self.options_spot,
                strikes,
                maturity,
                self.rate,
                self.volatility,
                self.dividend,
                kind,
            )
            sides[f"{kind}s"] = pd.DataFrame(
                {
                    "strike": strikes,
                    "bid": fair * 0.99 if self.live else 0.0,
                    "ask": fair * 1.01 if self.live else 0.0,
                    "lastPrice": fair,
                    "lastTradeDate": self.traded or pd.Timestamp.now("UTC"),
                    "volume": 1,
                    "openInterest": 1,
                }
            )
        return SimpleNamespace(**sides, underlying=self.info)


@pytest.fixture
def yahoo(monkeypatch):
    fake = type("Fake", (FakeYahoo,), {})
    found = [{"symbol": "AAPL", "quoteType": "EQUITY"}]

    def search(query, **options):
        return SimpleNamespace(quotes=found if "company" in query else [])

    monkeypatch.setattr(yfinance, "Ticker", fake)
    monkeypatch.setattr(yfinance, "Search", search)
    clear_caches()
    yield fake
    clear_caches()


def clear_caches():
    data.find_asset.clear()
    data.option_quotes.clear()
    data._listed_expiries.clear()
    data._yield_curve.clear()


def test_asset_is_read(yahoo):
    asset = data.find_asset("aapl")
    assert (asset.symbol, asset.spot, asset.is_index) == ("AAPL", 200, False)
    assert asset.dividend == pytest.approx(math.log(1.01))
    # Returns of plus and minus 1% a day, about 261 working days a year.
    assert asset.volatility() == pytest.approx(0.01 * math.sqrt(261), rel=0.01)
    assert min(asset.expiries) > data.today()


def test_company_name_finds_the_ticker(yahoo):
    assert data.find_asset("apple company").symbol == "AAPL"


def test_index_takes_the_dividend_of_its_fund(yahoo):
    asset = data.find_asset("^GSPC")
    assert (asset.symbol, asset.is_index) == ("^SPX", True)
    assert asset.dividend == pytest.approx(math.log(1.01))


def test_unknown_name_is_explained(yahoo):
    with pytest.raises(MarketDataError, match="Nothing found for “nope”"):
        data.find_asset("nope")


def test_network_failure_is_explained(monkeypatch):
    def broken(symbol):
        raise ConnectionError("socket 10054")

    monkeypatch.setattr(yfinance, "Ticker", broken)
    clear_caches()
    with pytest.raises(MarketDataError, match="did not answer") as caught:
        data.find_asset("AAPL")
    assert "10054" not in str(caught.value)


def test_interest_rate(yahoo):
    # A 4% bank discount over 91 days, and a 4% half-yearly yield, both made continuous.
    bill = -math.log(1 - 0.04 * 91 / 360) * 365 / 91
    assert data.interest_rate("USD", 0.1) == pytest.approx(bill)
    assert data.interest_rate("USD", 5) == pytest.approx(2 * math.log(1.02))
    assert data.interest_rate("XYZ", 1) is None


def test_chain_skips_dates_too_near_or_too_far(yahoo):
    chain = data.option_chain("AAPL", 0.04, 0.01)
    assert sorted((chain.quotes["expiry_years"] * 365).round().unique()) == [30, 60, 90]
    assert set(REQUIRED_COLUMNS) <= set(chain.quotes.columns)


def test_closed_market_is_explained(yahoo):
    yahoo.live = False
    with pytest.raises(MarketDataError, match="New York"):
        data.option_chain("AAPL", 0.04, 0.01)


def test_index_options_show_where_the_market_moved(yahoo):
    yahoo.options_spot = 196.0
    chain = data.option_chain("^SPX", 0.04, 0.01)
    assert chain.spot == pytest.approx(196, abs=0.1)


def ask(route, **query):
    return client.get(f"/api/{route}", params=query)


CONTRACT = {"spot": 200, "strike": 210, "days": 30, "vol": 25, "rate": 4, "yield": 1}


def in_days(days):
    return (data.today() + timedelta(days=days)).isoformat()


def test_asset_answer_fills_every_input(yahoo):
    found = ask("asset", query="AAPL").json()
    assert (found["symbol"], found["spot"], found["is_index"]) == ("AAPL", 200, False)
    assert found["volatility"]["year"] == pytest.approx(0.01 * math.sqrt(261), rel=0.01)
    assert found["rate_source"] == "US Treasury yields"
    assert [e["days"] for e in found["expiries"]] == [3, 30, 60, 90, 1000]
    assert all(e["rate"] == pytest.approx(0.0406, abs=0.001) for e in found["expiries"])


def test_asset_without_options(yahoo):
    assert ask("asset", query="NOOPT").json()["expiries"] == []


def test_strikes(yahoo):
    found = ask("strikes", symbol="AAPL", expiry=in_days(30)).json()
    assert found["call"] == found["put"] == list(range(150, 251, 5))


@pytest.mark.parametrize("style", ["european", "american"])
def test_market_price_gives_back_its_volatility(yahoo, style):
    found = ask("market", **CONTRACT, style=style, symbol="AAPL", expiry=in_days(30)).json()
    assert found["contract"]["quoted"]
    assert found["contract"]["implied"] == pytest.approx(0.3, abs=0.002)
    assert all(row["implied"] == pytest.approx(0.3, abs=0.02) for row in found["rows"])
    again = CONTRACT | {"vol": 100 * found["contract"]["implied"]}
    found = ask("market", **again, style=style, symbol="AAPL", expiry=in_days(30)).json()
    assert found["contract"]["model"] == pytest.approx(found["contract"]["price"], abs=0.001)


def test_closed_market_falls_back_to_trades_of_the_day(yahoo):
    yahoo.live = False
    found = ask("market", **CONTRACT, symbol="AAPL", expiry=in_days(30)).json()
    contract = found["contract"]
    assert (contract["quoted"], contract["current"]) == (False, True)
    assert contract["implied"] == pytest.approx(0.3, abs=0.002)
    assert all(row["bid"] is None for row in found["rows"])


def test_old_trades_are_not_compared(yahoo):
    yahoo.live, yahoo.traded = False, pd.Timestamp("2026-01-05", tz="UTC")
    found = ask("market", **CONTRACT, symbol="AAPL", expiry=in_days(30)).json()
    assert found["contract"]["implied"] is None
    assert found["rows"] == []


def test_market_uses_the_price_the_index_options_are_built_on(yahoo):
    yahoo.options_spot = 196.0
    found = ask("market", **CONTRACT, symbol="^SPX", expiry=in_days(30)).json()
    assert found["spot"] == pytest.approx(196, abs=0.1)


@pytest.mark.parametrize("shift", [0.0, 0.05, -3.0, 3.0])
def test_late_stock_quotes_reveal_their_own_price(yahoo, shift):
    """Yahoo sends the stock price at once and the options about 15 minutes later."""
    yahoo.options_spot = 200 + shift
    listed = data.option_quotes("AAPL", data.today() + timedelta(days=30))
    found = data.spot_in_options(listed, 30 / 365, 0.04, 0.01)
    # Half a spread of 1% around premiums near 7 is about 0.14: less than that proves nothing.
    assert found == pytest.approx(200 + (shift if abs(shift) > 1 else 0), abs=0.1)


def test_unlisted_strike(yahoo):
    query = CONTRACT | {"strike": 211}
    assert ask("market", **query, symbol="AAPL", expiry=in_days(30)).json()["contract"] is None


def test_chain_is_fitted(yahoo):
    found = ask("chain", **CONTRACT, symbol="AAPL").json()
    assert [smile["days"] for smile in found["smiles"]] == [30, 60, 90]
    assert found["error"] < 0.005
    assert found["time"] is not None


@pytest.mark.parametrize(
    ("route", "query", "status", "message"),
    [
        ("asset", {"query": "nope"}, 404, "Nothing found"),
        ("chain", {"symbol": "NOOPT"} | CONTRACT, 404, "no options"),
        ("asset", {"query": ""}, 422, "missing or cannot be read"),
    ],
)
def test_refusals(yahoo, route, query, status, message):
    answer = ask(route, **query)
    assert answer.status_code == status
    assert message in answer.json()["message"]


def test_closed_market_has_a_status_the_cdn_understands(yahoo):
    yahoo.live = False
    answer = ask("chain", symbol="AAPL", **CONTRACT)
    assert answer.status_code == 503
    assert "New York" in answer.json()["message"]


def test_uploaded_chain_is_fitted():
    answer = client.post("/api/chain", params=CONTRACT | {"spot": 100}, content=SAMPLE)
    assert answer.json()["source"] == "Your file"


@pytest.mark.parametrize(
    ("content", "status", "message"),
    [
        (b"strike,bid\n100,5\n", 422, "expiry_years, kind, ask"),
        (
            b"expiry_years,strike,kind,bid,ask\n0.5,100,call,5,5.2\n",
            422,
            "No quote in this chain has a usable bid",
        ),
        (b"0" * 2_000_001, 413, "2 MB"),
    ],
)
def test_bad_uploads_are_explained(content, status, message):
    answer = client.post("/api/chain", params=CONTRACT, content=content)
    assert answer.status_code == status
    assert message in answer.json()["message"]


def test_last_good_answer_survives_a_failure(monkeypatch):
    clock, broken = [0.0], [False]
    monkeypatch.setattr(cache.time, "time", lambda: clock[0])

    @cache.remember(seconds=60)
    def fetch(name):
        if broken[0]:
            raise ConnectionError
        return clock[0]

    assert fetch("a") == 0
    clock[0], broken[0] = 30, True
    assert fetch("a") == 0
    clock[0] = 3600
    assert fetch("a") == 0
    clock[0] = 2 * 24 * 3600
    with pytest.raises(ConnectionError):
        fetch("a")


def test_csv_headers_are_forgiving():
    file = io.BytesIO(b" Expiry_Years,STRIKE,Kind,bid,ask\n0.5,100,call,5,5.2\n")
    chain = data.from_csv(file, 100.0)
    assert chain.quotes.loc[0, "strike"] == 100


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "cannot be read"),
        (b"\xff\xfe\x00\x81", "cannot be read"),
        (b"strike,bid\n100,5\n", "expiry_years, kind, ask"),
    ],
)
def test_bad_csv_is_explained(content, message):
    with pytest.raises(MarketDataError, match=message):
        data.from_csv(io.BytesIO(content), 100.0)


@pytest.mark.parametrize("dividend", [0.0, 0.06])
def test_american_quotes_give_back_the_price_they_were_made_with(dividend):
    rows = []
    for strike in range(85, 120, 5):
        for kind in ("call", "put"):
            c = Contract(102, strike, 1.0, 0.05, 0.25, dividend, kind=kind, style="american")
            fair = tree.price(c)
            rows.append({"strike": strike, "kind": kind, "bid": fair - 0.02, "ask": fair + 0.02})
    found = chain.american_spot(pd.DataFrame(rows), 100, 1.0, 0.05, dividend)
    assert found == pytest.approx(102, abs=0.1)
