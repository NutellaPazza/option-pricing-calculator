"""Quotes from outside: what is read, and what is refused with a sentence people understand."""

import io
import math
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yfinance

from pricing import black_scholes as bs
from pricing.chain import REQUIRED_COLUMNS
from ui import market_data
from ui.market_data import MarketDataError

from .test_app import PAGES, assert_healthy
from .test_app import open_page as open_with


def open_page(page, asset, **link):
    """Open a link that names an asset, with nothing else unless given."""
    return open_with(page, link={"asset": asset, **link})


class FakeYahoo:
    """Stands in for yfinance.Ticker. Prices come from Black-Scholes, so answers are known."""

    spot, rate, dividend, volatility = 200.0, 0.04, 0.01, 0.3
    days = (0, 3, 30, 60, 90, 1000)
    live = True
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
        return tuple((market_data.today() + timedelta(days=d)).isoformat() for d in self.days)

    def history(self, period, auto_adjust=True):
        index = pd.date_range(end="2026-12-30", periods=252, freq="B", tz="America/New_York")
        if self.symbol in {"^IRX", "^FVX", "^TNX"}:
            return pd.DataFrame({"Close": 4.0}, index=index)
        returns = np.resize([0.01, -0.01], 252)
        return pd.DataFrame({"Close": self.spot * np.exp(np.cumsum(returns))}, index=index)

    def option_chain(self, day):
        maturity = max((date.fromisoformat(day) - market_data.today()).days, 1) / 365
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
                    "lastTradeDate": pd.Timestamp.now("UTC"),
                    "volume": 1,
                    "openInterest": 1,
                }
            )
        return SimpleNamespace(**sides, underlying={"regularMarketPrice": self.spot})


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
    market_data.find_asset.clear()
    market_data.option_quotes.clear()
    market_data._yield_curve.clear()


def test_asset_is_read(yahoo):
    asset = market_data.find_asset("aapl")
    assert (asset.symbol, asset.spot, asset.is_index) == ("AAPL", 200, False)
    assert asset.dividend == pytest.approx(math.log(1.01))
    # Returns of plus and minus 1% a day, about 261 working days a year.
    assert asset.volatility() == pytest.approx(0.01 * math.sqrt(261), rel=0.01)
    assert min(asset.expiries) > market_data.today()


def test_company_name_finds_the_ticker(yahoo):
    assert market_data.find_asset("apple company").symbol == "AAPL"


def test_index_takes_the_dividend_of_its_fund(yahoo):
    asset = market_data.find_asset("^GSPC")
    assert (asset.symbol, asset.is_index) == ("^SPX", True)
    assert asset.dividend == pytest.approx(math.log(1.01))


def test_unknown_name_is_explained(yahoo):
    with pytest.raises(MarketDataError, match="Nothing found for “nope”"):
        market_data.find_asset("nope")


def test_network_failure_is_explained(monkeypatch):
    def broken(symbol):
        raise ConnectionError("socket 10054")

    monkeypatch.setattr(yfinance, "Ticker", broken)
    clear_caches()
    with pytest.raises(MarketDataError, match="did not answer") as caught:
        market_data.find_asset("AAPL")
    assert "10054" not in str(caught.value)


def test_interest_rate(yahoo):
    # A 4% bank discount over 91 days, and a 4% half-yearly yield, both made continuous.
    bill = -math.log(1 - 0.04 * 91 / 360) * 365 / 91
    assert market_data.interest_rate("USD", 0.1) == pytest.approx(bill)
    assert market_data.interest_rate("USD", 5) == pytest.approx(2 * math.log(1.02))
    assert market_data.interest_rate("XYZ", 1) is None


def test_chain_skips_dates_too_near_or_too_far(yahoo):
    chain = market_data.option_chain(market_data.find_asset("AAPL"), 0.04)
    assert sorted((chain.quotes["expiry_years"] * 365).round().unique()) == [30, 60, 90]
    assert set(REQUIRED_COLUMNS) <= set(chain.quotes.columns)


def test_closed_market_is_explained(yahoo):
    yahoo.live = False
    with pytest.raises(MarketDataError, match="New York"):
        market_data.option_chain(market_data.find_asset("AAPL"), 0.04)


def test_index_options_show_where_the_market_moved(yahoo):
    yahoo.options_spot = 196.0
    chain = market_data.option_chain(market_data.find_asset("^SPX"), 0.04)
    assert chain.spot == pytest.approx(196, abs=0.1)


def test_asset_fills_every_input(yahoo):
    app = open_page("market", asset="AAPL")
    contract = app.session_state["contract"]
    assert contract.style == "american"
    assert (contract.spot, contract.strike) == (200, 200)
    assert contract.maturity == pytest.approx(30 / 365)
    assert contract.volatility == pytest.approx(0.01 * math.sqrt(261), rel=0.01)
    assert contract.rate == pytest.approx(0.0406, abs=0.001)
    assert_healthy(app)


def test_market_price_gives_back_its_volatility(yahoo):
    app = open_page("market", asset="AAPL", strike=210, style="european")
    shown = {m.label: m.value for m in app.metric}
    assert shown["Implied volatility"] in ("29.9%", "30.0%", "30.1%")
    next(b for b in app.button if b.label.startswith("Use ")).click().run()
    assert app.session_state["contract"].volatility == pytest.approx(0.3, abs=0.002)
    shown = {m.label: m.value for m in app.metric}
    assert float(shown["Model minus market"]) == pytest.approx(0, abs=0.01)


def test_link_keeps_the_contract_and_refreshes_the_market(yahoo):
    expiry = (market_data.today() + timedelta(days=60)).isoformat()
    app = open_page("price", asset="AAPL", strike=180, expiry=expiry, kind="put", spot=999)
    contract = app.session_state["contract"]
    assert (contract.kind, contract.strike, contract.spot) == ("put", 180, 200)
    assert contract.maturity == pytest.approx(60 / 365)


def test_link_keeps_a_chosen_volatility(yahoo):
    app = open_page("market", asset="AAPL", strike=210, style="european")
    next(b for b in app.button if b.label.startswith("Use ")).click().run()
    chosen = app.session_state["contract"].volatility
    link = {k: v[0] if isinstance(v, list) else v for k, v in app.query_params.items()}
    reopened = open_with("price", link=link)
    assert reopened.session_state["contract"].volatility == pytest.approx(chosen)


def test_leaving_the_asset_keeps_the_numbers(yahoo):
    app = open_page("price", asset="AAPL")
    before = app.session_state["contract"]
    app.sidebar.selectbox[0].set_value(None).run()
    assert_healthy(app)
    assert app.session_state["contract"] == before


def test_reset_leaves_the_asset(yahoo):
    app = open_page("price", asset="AAPL")
    next(b for b in app.button if b.label == "Reset").click().run()
    assert app.session_state["asset"] is None
    assert app.session_state["contract"].spot == 100


def test_asset_without_options_asks_for_a_strike(yahoo):
    app = open_page("market", asset="NOOPT")
    assert_healthy(app)
    assert "Strike price" in [n.label for n in app.sidebar.number_input]


@pytest.mark.parametrize("live", [True, False])
@pytest.mark.parametrize("symbol", ["AAPL", "^SPX", "nope"])
@pytest.mark.parametrize("page", PAGES)
def test_every_page_survives_market_data(yahoo, page, symbol, live):
    yahoo.live = live
    assert_healthy(open_page(page, asset=symbol))


def test_csv_headers_are_forgiving():
    file = io.BytesIO(b" Expiry_Years,STRIKE,Kind,bid,ask\n0.5,100,call,5,5.2\n")
    chain = market_data.from_csv(file, 100.0)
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
        market_data.from_csv(io.BytesIO(content), 100.0)
