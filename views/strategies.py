"""Positions with several legs."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import streamlit as st

from pricing.strategies import PRESETS, Leg, Market, Position
from ui import charts, text
from ui.layout import current_contract, greeks_row, header, metrics

INSTRUMENTS = ["call", "put", "stock"]


def _round_step(spot: float) -> float:
    """A round distance between strikes, about 5% of the spot."""
    target = spot * 0.05
    power = 10.0 ** math.floor(math.log10(target))
    return min((power * m for m in (1.0, 2.0, 2.5, 5.0, 10.0)), key=lambda step: abs(step - target))


def _legs_from(table: pd.DataFrame) -> tuple[Leg, ...]:
    legs = []
    for number, row in enumerate(table.itertuples(index=False), start=1):
        if pd.isna(row.Instrument) and pd.isna(row.Quantity) and pd.isna(row.Strike):
            continue
        if pd.isna(row.Instrument) or pd.isna(row.Quantity) or pd.isna(row.Side):
            raise ValueError(f"Leg {number} is incomplete.")
        if row.Instrument != "stock" and pd.isna(row.Strike):
            raise ValueError(f"Leg {number} needs a strike.")
        sign = 1 if row.Side == "Buy" else -1
        strike = 0.0 if row.Instrument == "stock" else float(row.Strike)
        legs.append(Leg(row.Instrument, sign * float(row.Quantity), strike))
    return tuple(legs)


def _edit_legs(spot: float) -> tuple[Leg, ...]:
    names = [preset.name for preset in PRESETS]
    with st.container(horizontal=True, vertical_alignment="bottom"):
        name = st.selectbox("Strategy", names, index=names.index("Iron condor"), width=260)
        width = st.number_input(
            "Distance between strikes",
            min_value=spot / 1000,
            max_value=spot * 0.45,
            value=_round_step(spot),
            step=_round_step(spot) / 5,
            width=220,
            key=f"width_{spot:g}",
        )
    preset = PRESETS[names.index(name)]
    st.caption(f"Pays when: {preset.view[0].lower()}{preset.view[1:]}.")
    legs = preset.build(spot, width)
    table = pd.DataFrame(
        [
            {
                "Side": "Buy" if leg.quantity > 0 else "Sell",
                "Quantity": abs(leg.quantity),
                "Instrument": leg.instrument,
                "Strike": None if leg.instrument == "stock" else leg.strike,
            }
            for leg in legs
        ]
    ).astype({"Quantity": float, "Strike": float})
    edited = st.data_editor(
        table,
        key=f"legs_{name}_{spot:g}_{width:g}",
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "Side": st.column_config.SelectboxColumn(
                options=["Buy", "Sell"], required=True, width=60
            ),
            "Quantity": st.column_config.NumberColumn(
                "Units", min_value=0.01, format="%g", required=True, width=70
            ),
            "Instrument": st.column_config.SelectboxColumn(
                "Type", options=INSTRUMENTS, required=True, width=85
            ),
            "Strike": st.column_config.NumberColumn(min_value=0.01, format="%.2f", width=70),
        },
    )
    return _legs_from(edited)


def _leg_name(leg: Leg) -> str:
    side = "Buy" if leg.quantity > 0 else "Sell"
    strike = "" if leg.instrument == "stock" else f" {leg.strike:g}"
    return f"{side} {abs(leg.quantity):g} {leg.instrument}{strike}"


def render() -> None:
    c = current_contract()
    header("Strategies")
    st.caption(
        f"Spot {text.money(c.spot)} · {text.days(c.maturity * 365)} · volatility "
        f"{text.percent(c.volatility)} · rate {text.percent(c.rate, 2)}. European options, "
        "all with the same expiry. The strike in the sidebar is not used here."
    )
    left, right = st.columns([2, 3], gap="large")
    with left:
        try:
            legs = _edit_legs(c.spot)
        except ValueError as error:
            st.warning(str(error))
            return
        if not legs:
            st.info("Add a leg to the table to see the position.")
            return

    market = Market(c.spot, c.maturity, c.rate, c.volatility, c.dividend)
    position = Position(legs, market)
    summary = position.summary()

    with right:
        total_days = c.maturity * 365
        strikes = [leg.strike for leg in legs if leg.instrument != "stock"] or [c.spot]
        reach = min(max(2.5 * c.volatility * math.sqrt(c.maturity), 0.08), 0.9)
        low = max(min(*strikes, c.spot) * (1 - reach / 2) - 0.1 * c.spot * reach, 0.0)
        high = max(*strikes, c.spot) * (1 + reach / 2)
        low = max(low, c.spot * 1e-3)
        spots = np.unique(np.concatenate([np.linspace(low, high, 241), strikes]))
        passed = 0
        if total_days > 1:
            passed = st.slider("Days passed", 0, int(total_days) - 1, 0, key="strategy_days")
        show_legs = len(legs) > 1 and st.toggle("Show each leg", key="strategy_show_legs")
        lines = (
            {_leg_name(leg): leg.value_at_expiry(spots) - position.leg_cost(leg) for leg in legs}
            if show_legs
            else None
        )
        charts.show(
            charts.profit(
                spots,
                position.profit(spots, passed),
                position.profit_at_expiry(spots),
                c.spot,
                lines,
                "If closed today" if passed == 0 else f"If closed after {text.days(passed)}",
            ),
            "strategy_profit",
        )

    cost = ("Cost", "What the position costs today.")
    if summary.cost < 0:
        cost = ("Received", "What the position brings in today.")
    metrics(
        [
            (cost[0], text.money(abs(summary.cost)), cost[1]),
            ("Most it can make", text.money(summary.max_profit), "At expiry."),
            ("Most it can lose", text.money(-summary.max_loss), "At expiry."),
            (
                "Break-even",
                " and ".join(text.money(x) for x in summary.break_evens) or "None",
                "Asset prices at expiry where the position changes from loss to profit.",
            ),
            (
                "Chance of profit",
                text.percent(summary.probability_of_profit),
                "Risk-neutral probability at expiry, not a forecast.",
            ),
        ]
    )
    st.subheader("Greeks of the position")
    greeks_row(position.greeks())
