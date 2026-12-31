"""One function for each page. Numbers go out unformatted; the site decides how to write them."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.special import ndtr

from pricing import Contract, exotics, monte_carlo, tree
from pricing import black_scholes as bs
from pricing.strategies import PRESETS, Leg, Market, Position

Json = dict[str, Any]

GRID_STEPS = 201  # Steps in the tree when one page needs many American prices.
EXOTIC_PATHS = 40_000
CONVERGENCE_STEPS = [5, 7, 9, 11, 15, 16, 21, 22, 27, 31, 36, 41, 50, 51, 64, 75, 90, 101]
CONVERGENCE_STEPS += [126, 151, 180, 201]


def value(c: Contract) -> float:
    return bs.contract_price(c) if c.style == "european" else tree.price(c)


def all_greeks(c: Contract) -> dict[str, float]:
    """Closed form when it applies, the tree when the option is American."""
    return bs.contract_greeks(c) if c.style == "european" else tree.greeks(c)


def _prices(c: Contract, spots: np.ndarray, maturity: float, volatility: float) -> np.ndarray:
    """Prices along the asset price. A maturity of zero is expiry."""
    if maturity <= 0:
        return np.maximum(c.sign * (spots - c.strike), 0.0)
    if c.style == "european":
        return bs.price(spots, c.strike, maturity, c.rate, volatility, c.dividend, c.kind)
    moved = c.with_(maturity=maturity, volatility=volatility)
    return np.array([tree.price(moved.with_(spot=float(s)), GRID_STEPS) for s in spots])


def price(c: Contract) -> Json:
    now = value(c)
    total = c.volatility * math.sqrt(c.maturity)
    width = max(3 * total, 0.05)
    low = min(c.spot, c.strike) * math.exp(-min(width, 1.2))
    high = max(c.spot, c.strike) * math.exp(min(width, 0.9))
    count = 121 if c.style == "european" else 61
    spots = np.unique(np.append(np.linspace(low, high, count), c.strike))
    return {
        "value": now,
        "intrinsic": c.intrinsic,
        "early_exercise": max(now - bs.contract_price(c), 0.0) if c.style == "american" else None,
        "break_even": c.strike + c.sign * now,
        "chance": float(ndtr(c.sign * (math.log(c.forward / c.strike) / total - total / 2))),
        "greeks": all_greeks(c),
        "profit": {
            "spot": spots,
            "today": _prices(c, spots, c.maturity, c.volatility) - now,
            "expiry": _prices(c, spots, 0, c.volatility) - now,
        },
    }


def methods(c: Contract, steps: int, paths: int, seed: int) -> Json:
    """The same price from independent methods. The first one is the reference."""
    lattice = tree.solve(c, steps)
    if c.style == "american":
        simulated = monte_carlo.american(c, paths, seed=seed)
        how = f"Least squares, 50 exercise dates, {simulated.paths:,} paths"
        rows: list[tuple[str, float, float | None, str]] = []
    else:
        simulated = monte_carlo.european(c, paths, seed)
        how = f"Final price, {simulated.paths:,} paths"
        rows = [("Black-Scholes", bs.contract_price(c), None, "Exact formula")]
    rows.append(("Binomial tree", lattice.price, None, f"Leisen-Reimer, {lattice.steps} steps"))
    rows.append(("Simulation", simulated.price, 1.96 * simulated.std_error, how))
    names = ("name", "price", "margin", "how")
    return {"methods": [dict(zip(names, row, strict=True)) for row in rows]}


def greeks(c: Contract) -> Json:
    """The five Greeks along price, time and volatility, the other inputs held still."""
    count = 81 if c.style == "european" else 31
    reach = min(max(3 * c.volatility * c.maturity**0.5, 0.1), 1.2)
    low, high = sorted((c.spot, c.strike))
    grids = {
        "spot": np.linspace(low * np.exp(-reach), high * np.exp(min(reach, 0.8)), count),
        "maturity": np.linspace(min(1 / 365, c.maturity / 2), c.maturity, count),
        "volatility": np.linspace(max(c.volatility * 0.25, 0.005), c.volatility * 2, count),
    }
    curves = {}
    for axis, grid in grids.items():
        if c.style == "european":
            at: Json = {name: getattr(c, name) for name in grids} | {axis: grid}
            found = bs.greeks(
                at["spot"], c.strike, at["maturity"], c.rate, at["volatility"], c.dividend, c.kind
            )
            lines = {name: np.broadcast_to(found[name], grid.shape) for name in bs.GREEKS}
        else:
            points = [tree.greeks(c.with_(**{axis: float(x)}), GRID_STEPS) for x in grid]
            lines = {name: np.array([p[name] for p in points]) for name in bs.GREEKS}
        curves[axis] = {"x": grid, **lines}
    return {"now": all_greeks(c), "curves": curves}


def scenarios(c: Contract, against: str, reach: float) -> Json:
    """Prices for a grid of asset prices and volatilities, or asset prices and days passed."""
    spots = c.spot * (1 + np.linspace(-reach, reach, 7) / 100)
    if against == "time":
        total = round(c.maturity * 365)
        rows = np.unique(np.round(np.linspace(0, total, 9)))
        grid = [_prices(c, spots, max(total - d, 0) / 365, c.volatility) for d in rows]
    else:
        rows = c.volatility * np.linspace(1.5, 0.5, 9)
        grid = [_prices(c, spots, c.maturity, v) for v in rows]
    return {"value": value(c), "spots": spots, "rows": rows, "prices": grid}


def explain(c: Contract, move: float, shift: float, passed: int) -> Json:
    """Split the change in price between the Greeks; what they miss is the residual."""
    passed = min(passed, max(round(c.maturity * 365) - 1, 0))
    volatility = max(c.volatility + shift / 100, 0.001)
    moved = c.with_(
        spot=c.spot * (1 + move / 100),
        volatility=volatility,
        maturity=c.maturity - passed / 365,
    )
    before, after, now = value(c), value(moved), all_greeks(c)
    change = moved.spot - c.spot
    parts = {
        "Delta": now["delta"] * change,
        "Gamma": 0.5 * now["gamma"] * change**2,
        "Theta": now["theta"] * passed,
        "Vega": now["vega"] * 100 * (volatility - c.volatility),
    }
    predicted = sum(parts.values())
    parts["Residual"] = after - before - predicted
    return {"price": after, "change": after - before, "predicted": predicted, "parts": parts}


def _round_step(spot: float) -> float:
    """A round distance between strikes, about 5% of the asset price."""
    target = spot * 0.05
    power = 10.0 ** math.floor(math.log10(target))
    return min((power * m for m in (1.0, 2.0, 2.5, 5.0, 10.0)), key=lambda step: abs(step - target))


def _legs_json(legs: Sequence[Leg]) -> list[Json]:
    return [
        {
            "instrument": leg.instrument,
            "quantity": leg.quantity,
            "strike": None if leg.instrument == "stock" else round(leg.strike, 6),
        }
        for leg in legs
    ]


def presets(spot: float, width: float | None) -> Json:
    """The ready-made strategies, with strikes around the asset price."""
    width = width or _round_step(spot)
    if not 0 < width <= 0.45 * spot:
        raise ValueError("The distance between strikes must be less than 45% of the asset price.")
    # Strikes on round numbers, as listed ones are, and never far from the asset price.
    centre = round(spot / (width / 5)) * (width / 5)
    return {
        "width": width,
        "presets": [
            {"name": p.name, "view": p.view, "legs": _legs_json(p.build(centre, width))}
            for p in PRESETS
        ],
    }


def strategy(c: Contract, legs: Sequence[Leg], passed: int) -> Json:
    position = Position(tuple(legs), Market(c.spot, c.maturity, c.rate, c.volatility, c.dividend))
    summary = position.summary()
    strikes = [leg.strike for leg in legs if leg.instrument != "stock"] or [c.spot]
    reach = min(max(2.5 * c.volatility * math.sqrt(c.maturity), 0.08), 0.9)
    low = max(min(*strikes, c.spot) * (1 - reach / 2) - 0.1 * c.spot * reach, c.spot * 1e-3)
    high = max(*strikes, c.spot) * (1 + reach / 2)
    spots = np.unique(np.concatenate([np.linspace(low, high, 161), strikes]))
    passed = min(passed, max(round(c.maturity * 365) - 1, 0))
    return {
        "cost": summary.cost,
        "max_profit": None if math.isinf(summary.max_profit) else summary.max_profit,
        "max_loss": None if math.isinf(summary.max_loss) else summary.max_loss,
        "break_evens": summary.break_evens,
        "chance": summary.probability_of_profit,
        "greeks": position.greeks(),
        "profit": {
            "spot": spots,
            "today": position.profit(spots, passed),
            "expiry": position.profit_at_expiry(spots),
            "legs": [leg.value_at_expiry(spots) - position.leg_cost(leg) for leg in legs],
        },
    }


def exercise(c: Contract) -> Json:
    c = c.with_(style="american")
    boundary = tree.exercise_boundary(c)
    return {
        "american": tree.price(c, 1001),
        "european": bs.contract_price(c),
        "boundary": {"days": boundary.time * 365, "spot": boundary.critical_spot}
        if boundary.exists
        else None,
        "convergence": {
            "steps": CONVERGENCE_STEPS,
            "lr": [tree.price(c, n) for n in CONVERGENCE_STEPS],
            "crr": [tree.price(c, n, "crr") for n in CONVERGENCE_STEPS],
            "reference": tree.price(c, 2001),
        },
    }


def _exotic(c: Contract, result: monte_carlo.MonteCarloResult | None, **more: Any) -> Json:
    steps = 80
    simulated = result and {
        "price": result.price,
        "margin": 1.96 * result.std_error,
        "paths": result.paths,
    }
    return {
        "plain": bs.contract_price(c),
        "simulated": simulated,
        "days": np.linspace(0, c.maturity * 365, steps + 1),
        "paths": monte_carlo.sample_paths(c, steps, 40, seed=4),
        **more,
    }


def barrier(c: Contract, level: float, kind: exotics.BarrierType) -> Json:
    c = c.with_(style="european")
    return _exotic(
        c,
        monte_carlo.barrier(c, level, kind, paths=EXOTIC_PATHS, seed=0),
        exact=exotics.barrier(c, level, kind),
        touched=exotics.already_touched(c, level, kind),
    )


def asian(c: Contract, fixings: int) -> Json:
    c = c.with_(style="european")
    return _exotic(
        c,
        monte_carlo.asian(c, fixings, EXOTIC_PATHS, 0),
        geometric=exotics.geometric_asian(c, fixings),
    )


def digital(c: Contract, cash: float) -> Json:
    c = c.with_(style="european")
    exact = exotics.digital(c, cash)
    return _exotic(c, None, exact=exact, chance=exact / (cash * c.discount))
