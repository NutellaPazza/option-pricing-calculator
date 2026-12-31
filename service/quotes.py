"""The pages that start from market prices: one asset, one contract, a whole option chain."""

from __future__ import annotations

import math
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

import market.data as source
from market.data import Asset, Chain, MarketDataError
from pricing import Contract, chain, heston, tree
from pricing import black_scholes as bs

from .pages import GRID_STEPS, value

Json = dict[str, Any]
MIN_QUOTES = 15  # Three for each of the five Heston parameters.
MOST_ROWS = 60  # Some indices list hundreds of strikes.


def days_to(expiry: date) -> int:
    return max((expiry - source.today()).days, 1)


def asset(query: str) -> Json:
    """Everything needed to fill the inputs, with the rate that belongs to each expiry."""
    a: Asset = source.find_asset(query)
    closes = a.closes
    year = len(closes) > 200
    return {
        "symbol": a.symbol,
        "name": a.name,
        "currency": a.currency,
        "is_index": a.is_index,
        "spot": a.spot,
        "time": a.time,
        "dividend": a.dividend,
        "volatility": {"month": a.volatility(21), "year": a.volatility()},
        "change": a.spot / float(closes.iloc[0]) - 1 if year else None,
        "history": {
            "date": [d.date().isoformat() for d in closes.index],
            "close": closes.to_numpy(),
        },
        "expiries": [
            {
                "date": d.isoformat(),
                "days": days_to(d),
                "rate": source.interest_rate(a.currency, days_to(d) / 365),
            }
            for d in a.expiries
        ],
        "rate": source.interest_rate(a.currency, 1.0),
        "rate_source": source.RATE_SOURCES.get(a.currency, (None,))[0],
    }


def strikes(symbol: str, expiry: date) -> Json:
    quotes = source.option_quotes(symbol, expiry).quotes
    return {
        kind: sorted(quotes.loc[quotes["kind"] == kind, "strike"].unique().tolist())
        for kind in ("call", "put")
    }


def _with_prices(chain: Chain) -> pd.DataFrame:
    """Add one market price for each contract: the middle of bid and ask, or the last trade.

    A last trade only counts as current when it was made on the day of the asset price.
    """
    quotes = chain.quotes
    quoted = (quotes["bid"] > 0) & (quotes["ask"] >= quotes["bid"])
    middle = (quotes["bid"] + quotes["ask"]) / 2
    traded = quotes["traded"].dt.tz_convert(source.NEW_YORK)
    today = chain.time.astimezone(source.NEW_YORK).date() if chain.time else None
    return quotes.assign(
        traded=traded,
        quoted=quoted,
        current=quoted | (traded.dt.date == today),
        price=middle.where(quoted, quotes["last"]),
    )


def _implied(c: Contract, price: float) -> float:
    """NaN when no volatility gives this price."""
    if c.style == "american":
        return tree.implied_volatility(c, price)
    return float(
        bs.implied_volatility(price, c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind)
    )


def against_market(symbol: str, expiry: date, c: Contract) -> Json:
    """The model next to the market, for one contract and for its neighbours.

    Asset price and quotes come from the same answer, so they belong to the same moment.
    """
    listed = source.option_quotes(symbol, expiry)
    spot = source.spot_in_options(listed, c.maturity, c.rate, c.dividend)
    c = c.with_(spot=spot)
    quotes = _with_prices(listed)
    side = quotes[quotes["kind"] == c.kind]

    mine = side[np.isclose(side["strike"], c.strike)]
    contract = None
    if len(mine):
        row = mine.iloc[0]
        contract = {
            "model": value(c),
            "price": row["price"],
            "bid": row["bid"],
            "ask": row["ask"],
            "quoted": bool(row["quoted"]),
            "current": bool(row["current"]),
            "traded": None if pd.isna(row["traded"]) else row["traded"],
            "implied": _implied(c, float(row["price"]))
            if row["current"] and row["price"] > 0
            else None,
        }

    reach = max(3 * c.volatility * math.sqrt(c.maturity), 0.05)
    near = side[side["current"] & (side["price"] > 0)].sort_values("strike")
    near = near[np.abs(np.log(near["strike"] / spot)) < reach]
    if len(near) > MOST_ROWS:
        near = near.iloc[np.linspace(0, len(near) - 1, MOST_ROWS).astype(int)]
    contracts = [c.with_(strike=float(k)) for k in near["strike"]]
    return {
        "spot": spot,
        "time": listed.time,
        "contract": contract,
        "rows": [
            {
                "strike": row.strike,
                "bid": row.bid if row.quoted else None,
                "ask": row.ask if row.quoted else None,
                "price": row.price,
                "model": bs.contract_price(k)
                if k.style == "european"
                else tree.price(k, GRID_STEPS),
                "implied": _implied(k, float(row.price)),
                "volume": row.volume,
            }
            for row, k in zip(near.itertuples(), contracts, strict=True)
        ],
    }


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


def _surface(
    spot: float, rate: float, dividend: float, p: heston.HestonParameters, longest: float
) -> Json:
    maturities = np.linspace(min(0.08, longest / 3), longest, 16)
    moneyness = np.linspace(0.7, 1.3, 21)
    return {
        "days": maturities * 365,
        "strike": moneyness * 100,
        "vol": [
            heston.implied_vols(spot, spot * moneyness, t, rate, p, dividend) for t in maturities
        ],
    }


def _smile(rows: pd.DataFrame, expiry: chain.Expiry, spot: float, p: heston.HestonParameters):
    near = rows[rows["log_moneyness"].abs() < 4 * rows["iv"].median() * expiry.maturity**0.5]
    shown = rows if near.empty else near
    strikes = np.linspace(shown["strike"].min(), shown["strike"].max(), 60)
    fitted = heston.implied_vols(spot, strikes, expiry.maturity, expiry.rate, p, expiry.dividend)
    columns = ("strike", "iv", "iv_bid", "iv_ask")
    return {
        "days": round(expiry.maturity * 365),
        "forward": expiry.forward,
        "dividend": expiry.dividend,
        "from_parity": expiry.from_parity,
        "quotes": {name: shown[name].to_numpy() for name in columns},
        "fit": {"strike": strikes, "vol": fitted},
    }


def fit(quotes: Chain, rate: float, dividend: float) -> Json:
    """Implied volatility of every quote, and the Heston model that comes closest to them all."""
    table, expiries = chain.implied_volatilities(quotes.quotes, quotes.spot, rate, dividend)
    chosen = _liquid(table)
    if len(chosen) < MIN_QUOTES:
        raise MarketDataError(
            f"Only {len(chosen)} usable quotes, and the model needs at least {MIN_QUOTES}. "
            "Add more quotes, or try a more traded asset."
        )
    result = heston.calibrate(
        quotes.spot,
        chosen["strike"].to_numpy(),
        chosen["expiry_years"].to_numpy(),
        chosen["iv"].to_numpy(),
        chosen["rate"].to_numpy(),
        chosen["dividend"].to_numpy(),
    )
    p, last = result.parameters, expiries[-1]
    return {
        "source": quotes.source,
        "time": quotes.time,
        "spot": quotes.spot,
        "smiles": [
            _smile(table[table["expiry_years"] == e.maturity], e, quotes.spot, p) for e in expiries
        ],
        "parameters": _parameters(p),
        "error": result.rmse,
        "quotes": result.quotes,
        "surface": _surface(quotes.spot, rate, last.dividend, p, last.maturity),
    }


def _parameters(p: heston.HestonParameters) -> Json:
    return {
        "today": math.sqrt(p.variance),
        "long_run": math.sqrt(p.long_variance),
        "reversion": p.reversion,
        "vol_of_vol": p.vol_of_vol,
        "correlation": p.correlation,
        "feller": p.feller,
    }


def heston_model(c: Contract, p: heston.HestonParameters) -> Json:
    average = p.mean_variance(c.maturity)
    strikes = c.forward * np.exp(np.linspace(-2.2, 1.8, 60) * math.sqrt(average * c.maturity))
    flat = c.with_(volatility=math.sqrt(average), style="european")
    return {
        "price": float(heston.price(c.spot, c.strike, c.maturity, c.rate, p, c.dividend, c.kind)),
        "flat": bs.contract_price(flat),
        "forward": c.forward,
        "smile": {
            "strike": strikes,
            "vol": heston.implied_vols(c.spot, strikes, c.maturity, c.rate, p, c.dividend),
        },
        "surface": _surface(c.spot, c.rate, c.dividend, p, max(c.maturity, 0.5)),
    }


def implied(c: Contract, price: float) -> Json:
    """The volatility behind one price, or the prices between which there would be one."""
    c = c.with_(style="european")
    solved = _implied(c, price)
    low, high = bs.no_arbitrage_bounds(c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind)
    return {
        "implied": solved,
        "fair": bs.contract_price(c),
        "low": float(low),
        "high": float(high),
    }
