"""The contract, shared by every page and kept in the address bar so it can be sent as a link."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from pricing import Contract


@dataclass(frozen=True, slots=True)
class Field:
    label: str
    default: float
    low: float
    high: float
    step: float
    help: str
    format: str = "%.2f"


FIELDS = {
    "spot": Field("Spot price", 100.0, 0.01, 1_000_000.0, 1.0, "Price of the asset today."),
    "strike": Field(
        "Strike price", 100.0, 0.01, 1_000_000.0, 1.0, "Price at which the option buys or sells."
    ),
    "days": Field("Days to expiry", 365, 1, 3650, 1, "Calendar days, out of 365 a year.", "%d"),
    "vol": Field(
        "Volatility (% a year)", 20.0, 0.5, 300.0, 1.0, "How much the asset price moves in a year."
    ),
    "rate": Field(
        "Interest rate (% a year)", 5.0, -10.0, 50.0, 0.25, "Risk-free, continuously compounded."
    ),
    "yield": Field(
        "Dividend yield (% a year)", 0.0, -10.0, 50.0, 0.25, "Continuous. For a currency, its rate."
    ),
}
CHOICES = {"kind": ("call", "put"), "style": ("european", "american")}


def _key(name: str) -> str:
    return f"contract_{name}"


def _from_address(name: str) -> float | str:
    """The value in the link, or the default when it is absent or makes no sense."""
    raw = st.query_params.get(name, "")
    if name in CHOICES:
        return raw if raw in CHOICES[name] else CHOICES[name][0]
    field = FIELDS[name]
    try:
        value = float(raw)
    except ValueError:
        return field.default
    if not field.low <= value <= field.high:
        return field.default
    return round(value) if isinstance(field.default, int) else value


def _reset() -> None:
    for name, options in CHOICES.items():
        st.session_state[_key(name)] = options[0]
    for name, field in FIELDS.items():
        st.session_state[_key(name)] = field.default


def _number(name: str) -> float:
    field = FIELDS[name]
    return st.sidebar.number_input(
        field.label,
        min_value=field.low,
        max_value=field.high,
        step=field.step,
        format=field.format,
        help=field.help,
        key=_key(name),
    )


def _choice(name: str, label: str) -> str:
    return st.sidebar.radio(
        label, CHOICES[name], format_func=str.capitalize, horizontal=True, key=_key(name)
    )


def contract_inputs() -> Contract:
    for name in (*CHOICES, *FIELDS):
        if _key(name) not in st.session_state:
            st.session_state[_key(name)] = _from_address(name)

    st.sidebar.subheader("Contract")
    kind = _choice("kind", "Type")
    style = _choice("style", "Exercise")
    values = {name: _number(name) for name in FIELDS}
    st.sidebar.button("Reset", on_click=_reset, width="stretch")

    st.query_params.from_dict(
        {"kind": kind, "style": style, **{name: f"{value:g}" for name, value in values.items()}}
    )
    return Contract(
        spot=values["spot"],
        strike=values["strike"],
        maturity=values["days"] / 365,
        rate=values["rate"] / 100,
        volatility=values["vol"] / 100,
        dividend=values["yield"] / 100,
        kind=kind,  # type: ignore[arg-type]
        style=style,  # type: ignore[arg-type]
    )
