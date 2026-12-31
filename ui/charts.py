"""Every chart of the app. Each function takes data and returns a Plotly figure."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from pricing.tree import ExerciseBoundary

from .theme import Palette, palette

FONT = "Mona Sans, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
CONFIG = {"displayModeBar": False, "scrollZoom": False}


def show(figure: go.Figure, key: str) -> None:
    st.plotly_chart(figure, theme=None, config=CONFIG, key=key)


def _figure(p: Palette, x_title: str, y_title: str, height: int = 380) -> go.Figure:
    figure = go.Figure()
    axis = {
        "gridcolor": p.grid,
        "zeroline": False,
        "linecolor": p.grid,
        "tickfont": {"color": p.muted, "size": 12},
        "title": {"font": {"color": p.muted, "size": 13}, "standoff": 10},
        "automargin": True,
    }
    figure.update_layout(
        height=height,
        margin={"l": 8, "r": 16, "t": 56, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": FONT, "color": p.ink, "size": 13},
        legend={"orientation": "h", "x": 0, "y": 1.09, "yanchor": "bottom", "font": {"size": 13}},
        hovermode="x unified",
        hoverlabel={
            "bgcolor": p.surface,
            "bordercolor": p.faint,
            "font": {"family": FONT, "color": p.ink, "size": 13},
        },
        dragmode=False,
    )
    figure.update_xaxes(**axis, title_text=x_title, showgrid=False)
    figure.update_yaxes(**axis, title_text=y_title)
    return figure


def _line(
    figure: go.Figure,
    x: Sequence[float] | np.ndarray,
    y: Sequence[float] | np.ndarray,
    name: str,
    color: str,
    *,
    dash: str = "solid",
    width: float = 2,
    digits: int = 2,
) -> None:
    figure.add_trace(
        go.Scatter(
            x=x,
            y=y,
            name=name,
            mode="lines",
            line={"color": color, "width": width, "dash": dash},
            hovertemplate=f"%{{y:,.{digits}f}}",
        )
    )


def _marker(figure: go.Figure, p: Palette, x: float, y: float, name: str, digits: int) -> None:
    figure.add_trace(
        go.Scatter(
            x=[x],
            y=[y],
            name=name,
            mode="markers",
            marker={"color": p.accent, "size": 10, "line": {"color": p.surface, "width": 2}},
            hovertemplate=f"%{{y:,.{digits}f}}",
            showlegend=False,
        )
    )


def _vertical(figure: go.Figure, p: Palette, x: float, text: str) -> None:
    """A dotted line with its name above the plot, where no curve can cover it."""
    figure.add_vline(
        x=x,
        line={"color": p.faint, "width": 1, "dash": "dot"},
        annotation={
            "text": text,
            "font": {"color": p.muted, "size": 12},
            "xanchor": "center",
            "yanchor": "bottom",
            "y": 1,
            "yref": "paper",
        },
    )


def profit(
    spots: np.ndarray,
    today: np.ndarray,
    expiry: np.ndarray,
    spot: float,
    legs: dict[str, np.ndarray] | None = None,
    today_name: str = "If closed today",
) -> go.Figure:
    """Profit against the asset price, today and at expiry."""
    p = palette()
    figure = _figure(p, "Asset price", "Profit")
    figure.add_trace(
        go.Scatter(
            x=spots,
            y=np.minimum(expiry, 0),
            mode="lines",
            line={"width": 0},
            fill="tozeroy",
            fillcolor=_fade(p.loss, 0.12),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    figure.add_trace(
        go.Scatter(
            x=spots,
            y=np.maximum(expiry, 0),
            mode="lines",
            line={"width": 0},
            fill="tozeroy",
            fillcolor=_fade(p.accent, 0.12),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    for name, values in (legs or {}).items():
        _line(figure, spots, values, name, p.faint, dash="dash", width=1)
    _line(figure, spots, today, today_name, p.accent)
    _line(figure, spots, expiry, "At expiry", p.ink)
    figure.add_hline(y=0, line={"color": p.faint, "width": 1})
    _vertical(figure, p, spot, "Spot")
    figure.update_xaxes(range=[float(spots[0]), float(spots[-1])])
    return figure


def history(closes: pd.Series, strike: float, currency: str) -> go.Figure:
    """One year of closing prices, with the strike as a reference."""
    p = palette()
    figure = _figure(p, "", f"Close ({currency})" if currency else "Close", height=340)
    _line(figure, closes.index.tz_localize(None), closes.to_numpy(), "Close", p.accent)
    figure.add_hline(
        y=strike,
        line={"color": p.faint, "width": 1, "dash": "dot"},
        annotation={"text": "Strike", "font": {"color": p.muted, "size": 12}},
        annotation_position="top left",
    )
    figure.update_layout(showlegend=False, margin={"l": 8, "r": 16, "t": 12, "b": 8})
    return figure


def curve(
    x: np.ndarray,
    y: np.ndarray,
    at: tuple[float, float],
    x_title: str,
    title: str,
    reference: float | None = None,
) -> go.Figure:
    """One small line with a dot on the current contract."""
    p = palette()
    figure = _figure(p, x_title, "", height=230)
    _line(figure, x, y, title, p.ink, digits=4)
    _marker(figure, p, *at, "Now", 4)
    if reference is not None:
        _vertical(figure, p, reference, "Strike")
    figure.update_layout(margin={"l": 8, "r": 12, "t": 24, "b": 8}, showlegend=False)
    return figure


def heatmap(
    z: np.ndarray,
    x: Sequence[str],
    y: Sequence[str],
    x_title: str,
    y_title: str,
    signed: bool,
    text: Sequence[Sequence[str]],
) -> go.Figure:
    """Grid of values with the number in each cell. Signed grids are centred on zero."""
    p = palette()
    figure = _figure(p, x_title, y_title, height=460)
    limit = float(np.max(np.abs(z))) or 1.0
    figure.add_trace(
        go.Heatmap(
            z=z,
            x=x,
            y=y,
            text=text,
            texttemplate="%{text}",
            textfont={"size": 12},
            colorscale=p.profit_scale if signed else p.magnitude_scale,
            zmin=-limit if signed else 0,
            zmax=limit,
            showscale=False,
            xgap=2,
            ygap=2,
            hovertemplate=(
                f"{x_title}: %{{x}}<br>{y_title}: %{{y}}<br><b>%{{text}}</b><extra></extra>"
            ),
        )
    )
    figure.update_layout(hovermode="closest", margin={"l": 8, "r": 8, "t": 8, "b": 8})
    figure.update_xaxes(type="category")
    figure.update_yaxes(type="category", showgrid=False)
    return figure


def contributions(names: Sequence[str], values: Sequence[float]) -> go.Figure:
    """Signed horizontal bars, one for each source of profit."""
    p = palette()
    figure = _figure(p, "Profit", "", height=300)
    figure.add_trace(
        go.Bar(
            x=values,
            y=names,
            orientation="h",
            marker={"color": [p.accent if v >= 0 else p.loss for v in values], "cornerradius": 4},
            width=0.55,
            text=[f"{v:+,.4f}" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:+,.4f}<extra></extra>",
        )
    )
    reach = max((abs(v) for v in values), default=1.0) * 1.45 or 1.0
    figure.update_layout(hovermode="closest", margin={"l": 8, "r": 8, "t": 8, "b": 8})
    figure.update_xaxes(range=[-reach, reach], zeroline=True, zerolinecolor=p.faint)
    figure.update_yaxes(autorange="reversed", showgrid=False)
    return figure


def convergence(
    steps: Sequence[int], smooth: Sequence[float], textbook: Sequence[float], target: float
) -> go.Figure:
    p = palette()
    figure = _figure(p, "Steps in the tree", "Price")
    _line(figure, steps, textbook, "Cox-Ross-Rubinstein", p.faint, digits=4)
    _line(figure, steps, smooth, "Leisen-Reimer", p.accent, digits=4)
    _line(figure, steps, [target] * len(steps), "Reference", p.ink, dash="dot", width=1, digits=4)
    return figure


def boundary(result: ExerciseBoundary, strike: float, spot: float, kind: str) -> go.Figure:
    """The critical price, with the region where exercising is optimal shaded."""
    p = palette()
    figure = _figure(p, "Days from today", "Asset price")
    critical = result.critical_spot
    finite = critical[np.isfinite(critical)]
    low, high = min(float(finite.min()), spot, strike), max(float(finite.max()), spot, strike)
    pad = 0.12 * (high - low) or 0.1 * strike
    low, high = max(low - pad, 0.0), high + pad
    edge = low if kind == "put" else high
    figure.add_trace(
        go.Scatter(
            x=result.time * 365,
            y=np.full(critical.size, edge),
            mode="lines",
            line={"width": 0},
            hoverinfo="skip",
            showlegend=False,
        )
    )
    figure.add_trace(
        go.Scatter(
            x=result.time * 365,
            y=critical,
            name="Exercise from here on",
            mode="lines",
            line={"color": p.accent, "width": 2},
            fill="tonexty",
            fillcolor=_fade(p.accent, 0.14),
            hovertemplate="%{y:,.2f}",
        )
    )
    for value, name, dash in ((strike, "Strike", "dot"), (spot, "Spot today", "dash")):
        _line(figure, result.time[[0, -1]] * 365, [value, value], name, p.muted, dash=dash, width=1)
    figure.update_yaxes(range=[low, high])
    return figure


def paths(
    times: np.ndarray, prices: np.ndarray, strike: float, level: float | None = None
) -> go.Figure:
    """A few simulated paths; those that touched the barrier are drawn in the accent colour."""
    p = palette()
    figure = _figure(p, "Days from today", "Asset price")
    start = prices[0, 0]
    touched = np.zeros(len(prices), dtype=bool)
    if level is not None:
        touched = (prices.min(axis=1) <= level) if level < start else (prices.max(axis=1) >= level)
    for group, color, name in (
        (~touched, p.faint, "Simulated price" if level is None else "Never touched the barrier"),
        (touched, p.accent, "Touched the barrier"),
    ):
        if not group.any():
            continue
        # One trace with gaps is much lighter than one trace for each path.
        gap = np.full((int(group.sum()), 1), np.nan)
        figure.add_trace(
            go.Scatter(
                x=np.tile(np.append(times, np.nan), int(group.sum())),
                y=np.hstack([prices[group], gap]).ravel(),
                name=name,
                mode="lines",
                line={"color": color, "width": 1},
                hoverinfo="skip",
            )
        )
    lines = [(strike, "Strike", "dot")] + ([(level, "Barrier", "solid")] if level else [])
    for value, name, dash in lines:
        _line(figure, times[[0, -1]], [value, value], name, p.ink, dash=dash, width=1.5)
    figure.update_layout(hovermode=False)
    return figure


def smile(
    quotes: pd.DataFrame | None, model_strikes: np.ndarray, model_vols: np.ndarray, forward: float
) -> go.Figure:
    """Implied volatility against strike: market quotes as dots, the model as a line."""
    p = palette()
    figure = _figure(p, "Strike", "Implied volatility (%)")
    if quotes is not None:
        up = (quotes["iv_ask"] - quotes["iv"]).fillna(0) * 100
        down = (quotes["iv"] - quotes["iv_bid"]).fillna(0) * 100
        figure.add_trace(
            go.Scatter(
                x=quotes["strike"],
                y=quotes["iv"] * 100,
                name="Market, bid to ask",
                mode="markers",
                marker={"color": p.ink, "size": 7},
                error_y={"array": up, "arrayminus": down, "color": p.faint, "width": 0},
                hovertemplate="%{y:.1f}",
            )
        )
    _line(figure, model_strikes, model_vols * 100, "Heston", p.accent, digits=1)
    _vertical(figure, p, forward, "Forward")
    return figure


def surface(days: np.ndarray, moneyness: np.ndarray, vols: np.ndarray) -> go.Figure:
    """Implied volatility for every strike and expiry."""
    p = palette()
    figure = _figure(p, "", "", height=480)
    figure.add_trace(
        go.Surface(
            x=moneyness * 100,
            y=days,
            z=vols * 100,
            colorscale=[(0, p.tint), (1, p.accent)],
            showscale=False,
            contours={"z": {"show": True, "color": p.surface, "width": 1}},
            hovertemplate=(
                "Strike: %{x:.0f}% of spot<br>Days: %{y:.0f}<br>%{z:.1f}%<extra></extra>"
            ),
        )
    )
    axis = {
        "gridcolor": p.grid,
        "backgroundcolor": "rgba(0,0,0,0)",
        "color": p.muted,
        "zerolinecolor": p.grid,
    }
    figure.update_layout(
        dragmode="turntable",
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        scene={
            "xaxis": {**axis, "title": "Strike (% of spot)"},
            "yaxis": {**axis, "title": "Days to expiry"},
            "zaxis": {**axis, "title": "Volatility (%)"},
            "camera": {"eye": {"x": 1.15, "y": -1.35, "z": 0.65}, "center": {"z": -0.15}},
            "aspectratio": {"x": 1.1, "y": 1.1, "z": 0.7},
        },
    )
    return figure


def _fade(color: str, opacity: float) -> str:
    red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return f"rgba({red},{green},{blue},{opacity})"
