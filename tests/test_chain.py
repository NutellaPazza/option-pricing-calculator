import numpy as np
import pandas as pd
import pytest

from pricing import black_scholes as bs
from pricing.chain import implied_volatilities


def make_chain(vol=0.3, dividend=0.02, spread=0.02):
    rows = []
    for maturity in (0.1, 0.5):
        for strike in np.arange(70, 131, 5.0):
            for kind in ("call", "put"):
                mid = float(bs.price(100, strike, maturity, 0.04, vol, dividend, kind))
                rows.append((maturity, strike, kind, mid - spread / 2, mid + spread / 2))
    return pd.DataFrame(rows, columns=["expiry_years", "strike", "kind", "bid", "ask"])


def test_recovers_volatility_and_the_dividend_nobody_told_it():
    table, expiries = implied_volatilities(make_chain(), 100, 0.04, dividend=0.0)
    assert [e.from_parity for e in expiries] == [True, True]
    assert expiries[1].dividend == pytest.approx(0.02, abs=1e-3)
    np.testing.assert_allclose(table["iv"], 0.3, atol=2e-3)
    assert (table["iv_bid"].dropna() <= table.loc[table["iv_bid"].notna(), "iv"]).all()


def test_keeps_one_out_of_the_money_quote_per_strike():
    table, _ = implied_volatilities(make_chain(), 100, 0.04)
    assert not table.duplicated(["expiry_years", "strike"]).any()
    assert (table.loc[table["kind"] == "put", "log_moneyness"] < 0).all()


def test_drops_unusable_quotes():
    chain = make_chain()
    chain.loc[0, "bid"] = 0
    chain.loc[1, "ask"] = chain.loc[1, "bid"] - 1
    chain["bid"] = chain["bid"].astype(object)
    chain.loc[2, "bid"] = "n/a"
    table, _ = implied_volatilities(chain, 100, 0.04)
    assert table["iv"].notna().all()


def test_explains_what_is_wrong():
    with pytest.raises(ValueError, match="missing"):
        implied_volatilities(pd.DataFrame({"strike": [1]}), 100, 0.04)
    empty = make_chain()
    empty["bid"] = 0
    with pytest.raises(ValueError, match="No quote"):
        implied_volatilities(empty, 100, 0.04)
