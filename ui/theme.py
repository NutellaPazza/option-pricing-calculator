"""Colours for the charts, one set for each Streamlit theme."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True, slots=True)
class Palette:
    """One accent on neutral greys. `loss` appears only where a number is a loss."""

    ink: str
    muted: str
    faint: str
    grid: str
    surface: str
    accent: str
    loss: str
    middle: str  # Neutral centre of the profit and loss scale.
    tint: str  # Pale accent, the low end of a surface.

    @property
    def profit_scale(self) -> list[tuple[float, str]]:
        return [(0.0, self.loss), (0.5, self.middle), (1.0, self.accent)]

    @property
    def magnitude_scale(self) -> list[tuple[float, str]]:
        return [(0.0, self.middle), (1.0, self.accent)]


LIGHT = Palette(
    ink="#1a1a19",
    muted="#666663",
    faint="#a8a8a3",
    grid="#e6e6e2",
    surface="#fbfbfa",
    accent="#2370cd",
    loss="#dc3c3d",
    middle="#efefec",
    tint="#cce3fd",
)
DARK = Palette(
    ink="#ededea",
    muted="#a3a39e",
    faint="#6b6b67",
    grid="#2c2c2a",
    surface="#151514",
    accent="#519ced",
    loss="#eb6263",
    middle="#2e2e2c",
    tint="#17324f",
)


def palette() -> Palette:
    return DARK if st.context.theme.type == "dark" else LIGHT
