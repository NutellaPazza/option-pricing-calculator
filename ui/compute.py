"""Cached calls to the engine, for work that takes more than a few milliseconds."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
import streamlit as st

from pricing import Contract, chain, heston, monte_carlo, tree
from pricing import black_scholes as bs
from pricing.exotics import BarrierType

_CACHE = {"max_entries": 200, "show_spinner": False}

AXES = ("spot", "maturity", "volatility")


@st.cache_data(**_CACHE)
def tree_result(contract: Contract, steps: int) -> tree.TreeResult:
    return tree.solve(contract, steps)


@st.cache_data(**_CACHE)
def all_greeks(contract: Contract) -> dict[str, float]:
    """Closed form when it applies, the tree when the option is American."""
    if contract.style == "european":
        return bs.contract_greeks(contract)
    return tree.greeks(contract)


def value(contract: Contract) -> float:
    if contract.style == "european":
        return bs.contract_price(contract)
    return tree_result(contract, tree.DEFAULT_STEPS).price


@st.cache_data(**_CACHE)
def greek_curves(contract: Contract, axis: str, points: Sequence[float]) -> pd.DataFrame:
    """The five Greeks along one input, the others held still."""
    grid = np.array(points)
    if contract.style == "european":
        inputs = {name: getattr(contract, name) for name in ("spot", "maturity", "volatility")}
        inputs[axis] = grid
        values = bs.greeks(
            inputs["spot"],
            contract.strike,
            inputs["maturity"],
            contract.rate,
            inputs["volatility"],
            contract.dividend,
            contract.kind,
        )
        return pd.DataFrame({name: np.broadcast_to(values[name], grid.shape) for name in bs.GREEKS})
    return pd.DataFrame([tree.greeks(contract.with_(**{axis: float(x)}), 201) for x in grid])


@st.cache_data(**_CACHE)
def price_grid(
    contract: Contract, spots: Sequence[float], maturities: Sequence[float], vols: Sequence[float]
) -> np.ndarray:
    """Prices at matching rows of spots x (maturities, vols). A maturity of zero is expiry."""
    s = np.array(spots)
    t, v = np.array(maturities), np.array(vols)
    if contract.style == "european":
        return bs.price(
            s[None, :],
            contract.strike,
            t[:, None],
            contract.rate,
            v[:, None],
            contract.dividend,
            contract.kind,
        )
    out = np.empty((t.size, s.size))
    for i, (maturity, vol) in enumerate(zip(t, v, strict=True)):
        for j, spot in enumerate(s):
            if maturity <= 0:
                out[i, j] = max(contract.sign * (spot - contract.strike), 0.0)
            else:
                shifted = contract.with_(spot=float(spot), maturity=float(maturity), volatility=vol)
                out[i, j] = tree.price(shifted, 201)
    return out


@st.cache_data(**_CACHE)
def simulate(contract: Contract, paths: int, seed: int) -> monte_carlo.MonteCarloResult:
    if contract.style == "american":
        return monte_carlo.american(contract, paths, seed=seed)
    return monte_carlo.european(contract, paths, seed)


@st.cache_data(**_CACHE)
def simulate_asian(
    contract: Contract, fixings: int, paths: int, seed: int
) -> monte_carlo.MonteCarloResult:
    return monte_carlo.asian(contract, fixings, paths, seed)


@st.cache_data(**_CACHE)
def simulate_barrier(
    contract: Contract, level: float, barrier_type: BarrierType, paths: int, seed: int
) -> monte_carlo.MonteCarloResult:
    return monte_carlo.barrier(contract, level, barrier_type, paths=paths, seed=seed)


@st.cache_data(**_CACHE)
def tree_convergence(contract: Contract, steps: Sequence[int]) -> dict[str, list[float]]:
    return {
        method: [tree.price(contract, n, method) for n in steps]  # type: ignore[arg-type]
        for method in ("lr", "crr")
    }


@st.cache_data(**_CACHE)
def exercise_boundary(contract: Contract) -> tree.ExerciseBoundary:
    return tree.exercise_boundary(contract)


@st.cache_data(max_entries=20, show_spinner=False)
def solve_chain(
    quotes: pd.DataFrame, spot: float, rate: float, dividend: float
) -> tuple[pd.DataFrame, list[chain.Expiry]]:
    return chain.implied_volatilities(quotes, spot, rate, dividend)


@st.cache_data(max_entries=20, show_spinner=False)
def calibrate(table: pd.DataFrame, spot: float) -> heston.Calibration:
    return heston.calibrate(
        spot,
        table["strike"].to_numpy(),
        table["expiry_years"].to_numpy(),
        table["iv"].to_numpy(),
        table["rate"].to_numpy(),
        table["dividend"].to_numpy(),
    )


def implied_volatility(contract: Contract, price: float) -> float:
    """NaN when no volatility gives this price."""
    c = contract
    if c.style == "american":
        return tree.implied_volatility(c, price)
    return float(
        bs.implied_volatility(price, c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind)
    )


@st.cache_data(max_entries=50, show_spinner=False)
def against_market(
    contract: Contract, strikes: Sequence[float], prices: Sequence[float]
) -> pd.DataFrame:
    """Model price and implied volatility at each strike, next to what the market asks."""
    contracts = [contract.with_(strike=float(k)) for k in strikes]
    return pd.DataFrame(
        {
            "model": [
                bs.contract_price(c) if c.style == "european" else tree.price(c, 201)
                for c in contracts
            ],
            "iv": [implied_volatility(c, float(q)) for c, q in zip(contracts, prices, strict=True)],
        }
    )
