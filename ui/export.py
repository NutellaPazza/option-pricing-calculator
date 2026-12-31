"""The results of the Price page as files."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd

from pricing import Contract


def report(contract: Contract, prices: pd.DataFrame, greeks: dict[str, float]) -> dict:
    """Tables of the report, with plain numbers that a spreadsheet can use."""
    inputs = pd.DataFrame(
        [
            ("Type", contract.kind),
            ("Exercise", contract.style),
            ("Spot price", contract.spot),
            ("Strike price", contract.strike),
            ("Days to expiry", contract.maturity * 365),
            ("Volatility", contract.volatility),
            ("Interest rate", contract.rate),
            ("Dividend yield", contract.dividend),
            ("Exported at", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ],
        columns=["Input", "Value"],
    )
    units = {
        "delta": "per 1 of asset price",
        "gamma": "delta per 1 of asset price",
        "theta": "per day",
        "vega": "per point of volatility",
        "rho": "per point of interest rate",
    }
    table = pd.DataFrame(
        [
            (name.capitalize(), value, units[name])
            for name, value in greeks.items()
            if name in units
        ],
        columns=["Greek", "Value", "Unit"],
    )
    return {"Contract": inputs, "Prices": prices, "Greeks": table}


def to_excel(tables: dict[str, pd.DataFrame]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, table in tables.items():
            table.to_excel(writer, sheet_name=name, index=False)
            for column in writer.sheets[name].columns:
                width = max(len(str(cell.value or "")) for cell in column)
                writer.sheets[name].column_dimensions[column[0].column_letter].width = width + 2
    return buffer.getvalue()


def to_csv(tables: dict[str, pd.DataFrame]) -> str:
    """One long table: section, name, value."""
    rows = [
        (section, *map(str, row[:2]))
        for section, table in tables.items()
        for row in table.itertuples(index=False)
    ]
    return pd.DataFrame(rows, columns=["Section", "Name", "Value"]).to_csv(index=False)
