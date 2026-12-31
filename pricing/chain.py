"""From a raw option chain to implied volatilities.

The forward and the discount factor come from the quotes themselves, through put-call parity, so
nobody has to guess the dividend yield or the financing rate the market is using.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import black_scholes, tree
from .contract import Contract

REQUIRED_COLUMNS = ("expiry_years", "strike", "kind", "bid", "ask")


@dataclass(frozen=True, slots=True)
class Expiry:
    maturity: float
    forward: float
    rate: float
    dividend: float
    from_parity: bool  # False when too few pairs were quoted and the inputs were used instead.


def _implied_forward(
    calls: pd.Series, puts: pd.Series, spot: float, maturity: float, rate: float, dividend: float
) -> Expiry:
    """Fit call - put = discount * (forward - strike) on the strikes nearest the money."""
    guess = Expiry(maturity, spot * math.exp((rate - dividend) * maturity), rate, dividend, False)
    pairs = (calls - puts).dropna()
    near = pairs[np.abs(np.log(pairs.index.to_numpy(dtype=float) / spot)) < 0.1]
    if len(near) < 4:
        return guess
    # The rate is kept as given: short expiries cannot tell discounting from bid-ask noise.
    discount = math.exp(-rate * maturity)
    forward = float(np.median(near.index.to_numpy(dtype=float) + near.to_numpy() / discount))
    if not 0.8 < forward / guess.forward < 1.25:
        return guess
    implied_dividend = rate - math.log(forward / spot) / maturity
    return Expiry(maturity, forward, rate, implied_dividend, True)


def parity_forward(quotes: pd.DataFrame, spot: float, maturity: float, rate: float) -> float | None:
    """Forward price that calls and puts of one expiry agree on, or None with too few quotes."""
    live = quotes[(quotes["bid"] > 0) & (quotes["ask"] >= quotes["bid"])]
    middle = live.assign(mid=(live["bid"] + live["ask"]) / 2).drop_duplicates(["strike", "kind"])
    mids = middle.pivot(index="strike", columns="kind", values="mid").reindex(
        columns=["call", "put"]
    )
    expiry = _implied_forward(mids["call"], mids["put"], spot, maturity, rate, 0.0)
    return expiry.forward if expiry.from_parity else None


def american_spot(
    quotes: pd.DataFrame, spot: float, maturity: float, rate: float, dividend: float
) -> float | None:
    """Asset price at which American calls and puts of one expiry imply the same volatility.

    Quotes can be older than the asset price, and the market can expect other dividends or rates.
    Both look like a different asset price. Returns None when the difference is too small to tell
    from the bid-ask spread, or when there are too few quotes.
    """
    live = quotes[(quotes["bid"] > 0) & (quotes["ask"] >= quotes["bid"])]
    live = live.assign(mid=(live["bid"] + live["ask"]) / 2, half=(live["ask"] - live["bid"]) / 2)
    table = (
        live.drop_duplicates(["strike", "kind"])
        .pivot(index="strike", columns="kind", values=["mid", "half"])
        .dropna()
    )
    if len(table) < 3:
        return None
    distance = np.abs(np.log(table.index.to_numpy(dtype=float) / spot))
    near = table.iloc[np.argsort(distance)[:7]]
    found, doubt = [], []
    for strike, row in near.iterrows():
        call, put = float(row["mid", "call"]), float(row["mid", "put"])
        c = Contract(
            spot, float(strike), maturity, rate, 0.2, dividend, kind="call", style="american"
        )
        volatility = tree.implied_volatility(c, call, steps=101)
        if not volatility > 0:  # Also skips NaN: this quote fits no volatility.
            continue
        for kind, sign in (("call", -1), ("put", 1)):
            # Remove what early exercise is worth, so that put-call parity holds.
            american = c.with_(kind=kind, volatility=volatility)
            european = black_scholes.contract_price(american.with_(style="european"))
            premium = tree.price(american, 101) - european
            call += sign * premium
        found.append((call - put + float(strike) * c.discount) * math.exp(dividend * maturity))
        doubt.append(float(row["half", "call"] + row["half", "put"]))
    if len(found) < 3:
        return None
    middle = float(np.median(found))
    if not np.median(doubt) < abs(middle - spot) < 0.1 * spot:
        return None
    return middle


def implied_volatilities(
    chain: pd.DataFrame,
    spot: float,
    rate: float,
    dividend: float = 0.0,
    max_relative_spread: float = 0.5,
) -> tuple[pd.DataFrame, list[Expiry]]:
    """Clean a chain and solve the implied volatility of its out-of-the-money quotes.

    Quotes without a bid, crossed or with a spread wider than `max_relative_spread` of the mid are
    dropped. Only the out-of-the-money side of each strike is kept: it is the liquid one, and the
    least affected by early exercise.
    """
    missing = [name for name in REQUIRED_COLUMNS if name not in chain.columns]
    if missing:
        raise ValueError(f"The chain is missing these columns: {', '.join(missing)}.")
    if not (math.isfinite(spot) and spot > 0):
        raise ValueError("The spot price must be positive.")

    data = chain.loc[:, list(REQUIRED_COLUMNS)].copy()
    data["kind"] = data["kind"].astype(str).str.strip().str.lower()
    for name in ("expiry_years", "strike", "bid", "ask"):
        data[name] = pd.to_numeric(data[name], errors="coerce")
    data = data.dropna()
    data = data[data["kind"].isin(["call", "put"])]
    data = data[(data["expiry_years"] > 0) & (data["strike"] > 0)]
    data = data[(data["bid"] > 0) & (data["ask"] >= data["bid"])]
    data["mid"] = (data["bid"] + data["ask"]) / 2
    data = data[(data["ask"] - data["bid"]) <= max_relative_spread * data["mid"]]
    data = data.drop_duplicates(["expiry_years", "strike", "kind"])

    slices, expiries = [], []
    for maturity, rows in data.groupby("expiry_years"):
        mids = rows.pivot(index="strike", columns="kind", values="mid").reindex(
            columns=["call", "put"]
        )
        expiry = _implied_forward(mids["call"], mids["put"], spot, float(maturity), rate, dividend)
        out = rows[(rows["kind"] == "call") == (rows["strike"] >= expiry.forward)].copy()
        market = (spot, out["strike"], maturity, expiry.rate)
        kinds = out["kind"].to_numpy(dtype=str)
        for column, quote in (("iv", "mid"), ("iv_bid", "bid"), ("iv_ask", "ask")):
            out[column] = black_scholes.implied_volatility(
                out[quote], *market, expiry.dividend, kinds
            )
        out["log_moneyness"] = np.log(out["strike"] / expiry.forward)
        out["rate"], out["dividend"] = expiry.rate, expiry.dividend
        out = out.dropna(subset=["iv"])
        if len(out):
            slices.append(out)
            expiries.append(expiry)
    if not slices:
        raise ValueError("No quote in this chain has a usable bid, ask and implied volatility.")
    table = pd.concat(slices).sort_values(["expiry_years", "strike"]).reset_index(drop=True)
    return table, expiries
