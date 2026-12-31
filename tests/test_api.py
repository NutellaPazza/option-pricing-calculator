"""Every route must answer for every contract the website allows, and explain what it refuses."""

import json
import math

import pytest
from fastapi.testclient import TestClient

from api.index import app
from pricing import strategies
from scripts import make_start

client = TestClient(app, raise_server_exceptions=False)

BASE = {"spot": 100, "strike": 100, "days": 365, "vol": 20, "rate": 5, "yield": 0}
CONTRACTS = {
    "default": {},
    "penny": {"spot": 0.01, "strike": 0.02},
    "small": {"spot": 2, "strike": 2.5},
    "huge": {"spot": 1_000_000, "strike": 900_000},
    "far strike": {"spot": 1, "strike": 10_000},
    "deep": {"spot": 10_000, "strike": 1},
    "one day": {"days": 1},
    "ten years": {"days": 3650},
    "calm": {"vol": 0.5, "rate": 50},
    "wild": {"vol": 300, "days": 3650},
    "negative rate": {"rate": -10, "yield": 3},
    "dividends": {"yield": 8, "rate": 2},
}
ROUTES = {
    "price": {},
    "methods": {},
    "greeks": {},
    "scenarios": {"against": "volatility", "reach": 60},
    "scenarios in time": {"against": "time"},
    "explain": {"move": -30, "shift": -20, "passed": 3650},
    "exercise": {},
    "asian": {},
    "digital": {},
    "implied": {"price": 1},
    "heston": {},
}


def ask(route, **query):
    answer = client.get(f"/api/{route.split()[0]}", params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def numbers(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [n for item in value for n in numbers(item)]
    return [value]


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("style", ["european", "american"])
@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("contract", CONTRACTS.values(), ids=CONTRACTS)
def test_route_survives(route, kind, style, contract):
    found = ask(route, **BASE | contract | ROUTES[route], kind=kind, style=style)
    # Only these may hold unknowns: a boundary, an unsolvable volatility, a margin of error.
    if route not in {"digital", "exercise", "implied", "heston", "methods", "price"}:
        assert None not in numbers(found)


@pytest.mark.parametrize("kind", ["down-and-out", "down-and-in", "up-and-out", "up-and-in"])
@pytest.mark.parametrize("contract", CONTRACTS.values(), ids=CONTRACTS)
def test_barriers_survive(kind, contract):
    c = BASE | contract
    found = ask("barrier", **c, barrier=kind, level=c["spot"] * (0.85 if "down" in kind else 1.2))
    assert found["exact"] >= 0
    assert not found["touched"]


@pytest.mark.parametrize("spot", [0.01, 2.5, 100, 339.98, 1e6])
def test_every_strategy_can_be_priced(spot):
    offered = ask("presets", spot=spot)["presets"]
    assert [p["name"] for p in offered] == [p.name for p in strategies.PRESETS]
    for preset in offered:
        assert all(leg["strike"] is None or leg["strike"] > 0 for leg in preset["legs"])
        legs = ",".join(
            f"{leg['instrument']}:{leg['quantity']}:{leg['strike'] or ''}" for leg in preset["legs"]
        )
        found = ask("strategy", **BASE | {"spot": spot}, legs=legs)
        assert len(found["profit"]["legs"]) == len(preset["legs"])


def test_widest_strategy_keeps_strikes_positive():
    for preset in ask("presets", spot=100, width=45)["presets"]:
        assert all(leg["strike"] is None or leg["strike"] > 0 for leg in preset["legs"])


def test_legs_add_up_to_the_position():
    legs = "stock:1:,put:2:95,call:-1:110"
    profit = ask("strategy", **BASE, legs=legs)["profit"]
    for expiry, *each in zip(profit["expiry"], *profit["legs"], strict=True):
        assert sum(each) == pytest.approx(expiry, abs=1e-6)


def test_known_price():
    found = ask("price", **BASE)
    assert found["value"] == pytest.approx(10.4505836)
    # The profit of a buyer is zero where nothing has changed.
    now = found["profit"]["spot"].index(100)
    assert found["profit"]["today"][now] == pytest.approx(0, abs=1e-6)


def test_methods_agree():
    exact, tree, simulated = ask("methods", **BASE)["methods"]
    assert tree["price"] == pytest.approx(exact["price"], abs=1e-4)
    assert abs(simulated["price"] - exact["price"]) < 2 * simulated["margin"]


def test_greeks_explain_a_small_move():
    found = ask("explain", **BASE, move=1, shift=0.5, passed=1)
    assert found["parts"]["Residual"] == pytest.approx(0, abs=0.01)
    assert sum(found["parts"].values()) == pytest.approx(found["change"], abs=1e-6)


def test_scenarios_hold_the_price_in_the_middle():
    found = ask("scenarios", **BASE)
    assert found["prices"][4][3] == pytest.approx(found["value"])
    assert found["rows"] == sorted(found["rows"], reverse=True)


def test_implied_volatility_comes_back():
    assert ask("implied", **BASE, price=10.4505836)["implied"] == pytest.approx(0.2)
    assert ask("implied", **BASE, price=0)["implied"] is None


@pytest.mark.parametrize(
    ("route", "query", "message"),
    [
        ("price", {"vol": 0}, "Volatility must be at least 0.5."),
        ("price", {"vol": 900}, "Volatility must be at most 300."),
        ("price", {"spot": "abc"}, "The asset price is missing or cannot be read."),
        ("price", {"spot": "nan"}, "The asset price"),
        ("price", {"kind": "banana"}, "is missing or cannot be read."),
        ("methods", {"paths": 10**9}, "must be at most 200000."),
        ("methods", {"steps": 10**6}, "must be at most 2001."),
        ("asian", {"fixings": 10**6}, "must be at most 60."),
        ("strategy", {"legs": "call:1"}, "Leg 1 is incomplete."),
        ("strategy", {"legs": "call:1:100,put:0:90"}, "Leg 2 has a quantity"),
        ("strategy", {"legs": ",".join(["call:1:100"] * 13)}, "at most 12 legs"),
        ("strategy", {"legs": "car:1:100"}, "Unknown instrument"),
        ("presets", {"spot": 100, "width": 60}, "less than 45% of the asset price"),
    ],
)
def test_refusals_are_sentences(route, query, message):
    answer = client.get(f"/api/{route}", params=BASE | query)
    assert answer.status_code == 422
    assert message in answer.json()["message"]
    assert answer.headers["cache-control"] == "no-store"


def test_unexpected_failures_stay_in_the_log(monkeypatch):
    def broken(contract):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("service.pages.price", broken)
    answer = client.get("/api/price", params=BASE)
    assert answer.status_code == 500
    assert "secret" not in answer.text
    assert answer.json()["message"].startswith("This could not be calculated.")


def test_report_downloads():
    sheet = client.get("/api/report", params=BASE | {"file": "xlsx"})
    assert sheet.content.startswith(b"PK")
    table = client.get("/api/report", params=BASE | {"file": "csv"})
    assert "Prices,Black-Scholes,10.4505" in table.text
    assert "attachment" in table.headers["content-disposition"]


def test_starting_answers_are_up_to_date():
    """Fails after a change to the engine or the services: run python -m scripts.make_start."""

    def same(old, new):
        if isinstance(new, dict):
            return old.keys() == new.keys() and all(same(old[k], new[k]) for k in new)
        if isinstance(new, list):
            return len(old) == len(new) and all(map(same, old, new))
        if isinstance(new, float):
            return math.isclose(old, new, rel_tol=1e-6, abs_tol=1e-6)
        return old == new

    for name, answer in make_start.answers().items():
        saved = json.loads((make_start.FOLDER / f"{name}.json").read_text())
        # The fit depends on the machine in its last digits.
        assert name == "example" or same(saved, answer), name
    assert set(json.loads((make_start.FOLDER / "index.json").read_text())) == set(
        make_start.PATHS.values()
    )
