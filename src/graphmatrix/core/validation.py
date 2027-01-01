"""Shared validation for plot/graph style tokens (Qt-free core)."""

from __future__ import annotations

from typing import Any

from .bands import Y_MODES
from .journals import JOURNAL_PRESETS, journal_names
from .model import LINE_STYLES, SYMBOLS, TICK_DIRECTIONS, AxisScale
from .plot_themes import APP_CANVAS_THEMES, PLOT_THEMES


def color(value: Any, *, field: str = "color", allow_empty: bool = True) -> str:
    """Validate a matplotlib colour string (name or hex); empty is optional."""
    text = "" if value is None else str(value).strip()
    if not text:
        if allow_empty:
            return ""
        raise ValueError(f"{field} must not be empty")
    try:
        from matplotlib.colors import is_color_like
    except ImportError:  # pragma: no cover - matplotlib is a dependency
        return text
    if not is_color_like(text):
        raise ValueError(
            f"invalid {field} {value!r} (have: a colour name or '#rrggbb')"
        )
    return text


def colormap(value: Any, *, field: str = "cmap") -> str:
    """Validate a matplotlib colormap name."""
    text = "" if value is None else str(value).strip()
    try:
        import matplotlib

        names = sorted(matplotlib.colormaps)
    except ImportError:  # pragma: no cover - matplotlib is a dependency
        return text or "viridis"
    if not text:
        text = "viridis"
    if text not in names:
        raise ValueError(f"unknown {field} {value!r} (have: {', '.join(names)})")
    return text


def symbol(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.strip().lower() == "none":
        return "none"
    if text not in SYMBOLS:
        allowed = ", ".join(repr(item) for item in SYMBOLS)
        raise ValueError(f"unknown symbol {value!r} (have: {allowed})")
    return text


def line_style(value: Any) -> str:
    text = "" if value is None else str(value).strip().lower()
    if text not in LINE_STYLES:
        raise ValueError(
            f"unknown line_style {value!r} (have: {', '.join(LINE_STYLES)})"
        )
    return text


def tick_direction(value: Any) -> str:
    text = "" if value is None else str(value).strip().lower()
    if text not in TICK_DIRECTIONS:
        raise ValueError(
            f"unknown tick_direction {value!r} (have: {', '.join(TICK_DIRECTIONS)})"
        )
    return text


def y_mode(value: Any) -> str:
    text = "" if value is None else str(value).strip().lower()
    if text not in Y_MODES:
        raise ValueError(f"unknown y_mode {value!r} (have: {', '.join(Y_MODES)})")
    return text


def axis_scale(value: Any, *, field: str = "scale") -> AxisScale:
    try:
        return AxisScale(str(value).strip().lower())
    except ValueError as exc:
        raise ValueError(f"{field} must be 'linear' or 'log', got {value!r}") from exc


def plot_theme(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        return ""
    allowed = sorted(set(PLOT_THEMES) | set(APP_CANVAS_THEMES))
    if text not in allowed:
        raise ValueError(f"unknown plot_theme {value!r} (have: {', '.join(allowed)})")
    return text


def journal_preset(value: Any, *, allow_empty: bool = True) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        if allow_empty:
            return ""
        raise ValueError(
            f"journal_preset must not be empty (have: {', '.join(journal_names())})"
        )
    if text not in JOURNAL_PRESETS:
        raise ValueError(
            f"unknown journal_preset {value!r} (have: {', '.join(journal_names())})"
        )
    return text


__all__ = [
    "axis_scale",
    "color",
    "colormap",
    "journal_preset",
    "line_style",
    "plot_theme",
    "symbol",
    "tick_direction",
    "y_mode",
]
