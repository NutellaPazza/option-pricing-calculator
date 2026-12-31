"""Every page must survive every contract the sidebar allows."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from pricing import strategies

ROOT = Path(__file__).parent.parent
PAGES = [
    "price",
    "market",
    "greeks",
    "scenarios",
    "strategies",
    "volatility",
    "early-exercise",
    "exotics",
    "method",
]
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


def open_page(
    page: str, kind: str = "call", style: str = "european", link: dict | None = None, **contract
) -> AppTest:
    """Open a page with a full contract in the address, or with exactly the given link."""

    def script(root: str, url_path: str) -> None:
        import runpy

        import streamlit as st

        original = st.navigation

        def choose(pages, **options):
            chosen = next(p for p in pages if (p.url_path or "price") == url_path)
            original(pages, **options)
            chosen._can_be_called = True
            return chosen

        st.navigation = choose
        try:
            runpy.run_path(f"{root}/app.py", run_name="__main__")
        finally:
            st.navigation = original

    app = AppTest.from_function(script, args=(str(ROOT), page), default_timeout=120)
    address = {**BASE, **contract, "kind": kind, "style": style} if link is None else link
    for name, value in address.items():
        app.query_params[name] = str(value)
    return app.run()


def assert_healthy(app: AppTest) -> None:
    assert not app.exception, [e.message for e in app.exception]
    assert not app.error, [e.value for e in app.error]
    shown = " ".join(str(m.value) for m in app.metric).lower()
    assert "nan" not in shown
    assert len(app.title) == 1


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("style", ["european", "american"])
@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("contract", CONTRACTS.values(), ids=CONTRACTS)
def test_page_survives(page, kind, style, contract):
    app = open_page(page, kind, style, **contract)
    assert_healthy(app)
    assert app.title[0].value.lower().replace(" ", "-") == page
    assert not app.warning, [w.value for w in app.warning]


def test_link_restores_the_contract():
    app = open_page("price", "put", "american", spot=92, strike=105, days=90, vol=35)
    contract = app.session_state["contract"]
    assert (contract.kind, contract.style) == ("put", "american")
    assert (contract.spot, contract.strike) == (92, 105)
    assert contract.maturity == pytest.approx(90 / 365)
    assert contract.volatility == pytest.approx(0.35)


def test_broken_link_falls_back_to_valid_inputs():
    app = open_page("price", "banana", "martian", spot="abc", vol=-5, days="1e999")
    assert_healthy(app)


def test_reset_restores_every_input():
    app = open_page("price", "put", "american", spot=92, vol=35)
    next(b for b in app.button if b.label == "Reset").click().run()
    assert_healthy(app)
    contract = app.session_state["contract"]
    assert (contract.kind, contract.style) == ("call", "european")
    assert (contract.spot, contract.volatility) == (100, pytest.approx(0.2))


@pytest.mark.parametrize("name", [p.name for p in strategies.PRESETS])
def test_every_strategy_opens(name):
    app = open_page("strategies")
    app.main.selectbox[0].set_value(name).run()
    assert_healthy(app)
    assert not app.warning


@pytest.mark.parametrize("section", ["One price", "Heston model"])
def test_volatility_sections_open(section):
    app = open_page("volatility")
    app.button_group[0].set_value(section).run()
    assert_healthy(app)


@pytest.mark.parametrize("contract", ["Barrier", "Asian", "Digital"])
def test_exotics_open(contract):
    app = open_page("exotics")
    app.button_group[0].set_value(contract).run()
    assert_healthy(app)
