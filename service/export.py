"""The results of the Price page as files, with plain numbers that a spreadsheet can use."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from pricing import Contract

from . import pages

UNITS = {
    "delta": "per 1 of asset price",
    "gamma": "delta per 1 of asset price",
    "theta": "per day",
    "vega": "per point of volatility",
    "rho": "per point of interest rate",
}
Tables = dict[str, list[tuple[Any, ...]]]


def report(c: Contract, steps: int, paths: int, seed: int) -> Tables:
    """Three tables, each with its header first."""
    inputs = [
        ("Type", c.kind),
        ("Exercise", c.style),
        ("Asset price", c.spot),
        ("Strike price", c.strike),
        ("Days to expiry", round(c.maturity * 365)),
        ("Volatility", c.volatility),
        ("Interest rate", c.rate),
        ("Dividend yield", c.dividend),
        ("Exported at (UTC)", datetime.now(UTC).strftime("%Y-%m-%d %H:%M")),
    ]
    methods = pages.methods(c, steps, paths, seed)["methods"]
    greeks = pages.all_greeks(c)
    return {
        "Contract": [("Input", "Value"), *inputs],
        "Prices": [
            ("Method", "Price", "95% margin", "How"),
            *((m["name"], m["price"], m["margin"], m["how"]) for m in methods),
        ],
        "Greeks": [
            ("Greek", "Value", "Unit"),
            *((name.capitalize(), greeks[name], unit) for name, unit in UNITS.items()),
        ],
    }


def to_excel(tables: Tables) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for name, rows in tables.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
        for column in sheet.columns:
            width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[column[0].column_letter].width = width + 2
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def to_csv(tables: Tables) -> str:
    """One long table: section, name, value."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(("Section", "Name", "Value"))
    for section, (_, *rows) in tables.items():
        writer.writerows((section, *row[:2]) for row in rows)
    return buffer.getvalue()
