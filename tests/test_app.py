"""Every page must survive every contract the sidebar allows."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).parent.parent
PAGES = [
    "price",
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


def open_page(page: str, kind: str = "call", style: str = "european", **contract) -> AppTest:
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
    for name, value in {**BASE, **contract, "kind": kind, "style": style}.items():
        app.query_params[name] = str(value)
    return app.run()


def assert_healthy(app: AppTest) -> None:
    assert not app.exception, [e.message for e in app.exception]
    assert not app.error, [e.value for e in app.error]
    shown = " ".join(str(m.value) for m in app.metric).lower()
    assert "nan" not in shown
    assert app.title


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("style", ["european", "american"])
@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("contract", CONTRACTS.values(), ids=CONTRACTS)
def test_page_survives(page, kind, style, contract):
    app = open_page(page, kind, style, **contract)
    assert_healthy(app)
    assert not app.warning, [w.value for w in app.warning]
