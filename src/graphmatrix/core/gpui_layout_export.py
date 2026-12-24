"""Translate GPUI WYSIWYG layout overrides into matplotlib export offsets.

The GPUI canvas stores user drags and resizes in ``Graph.layout["wysiwyg"]``
keyed by the same element ids the canvas uses::

    {
        "title": {"dx": 0.02, "dy": -0.03, "size": 18},
        "label:0:x": {"dx": 0.01, "dy": 0.04},
        "label:0:y": {"dx": 0.02, "size": 16},
        "label:0:y2": {"dx": 0.01},
        "legend:0": {"dx": -0.08, "dy": 0.06, "size": 12},
        "axis:0:x": {"dy": 0.05},
        "axis:0:y": {"dx": 0.02},
    }

Offsets are fractions of the canvas page: ``dx`` points right and ``dy``
points *down* (screen coordinates).  Matplotlib uses a y-up coordinate system,
so the geometry helpers here negate ``dy`` when producing figure/axes deltas.

This module stays pure Python and import-light (no Qt, GPUI or matplotlib
imports) so both the publication exporter and headless tests can use it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

#: Axis suffix tokens the GPUI canvas uses for axis/label element ids.
AXIS_KEYS = ("x", "y", "y2")

#: Smallest font size honoured from a resize override (matches the canvas).
MIN_FONT_SIZE = 4.0


@dataclass(frozen=True)
class LayoutOverride:
    """A validated WYSIWYG override for one canvas element."""

    dx: float = 0.0
    dy: float = 0.0
    size: float | None = None

    @property
    def is_empty(self) -> bool:
        return self.dx == 0.0 and self.dy == 0.0 and self.size is None

    @property
    def has_offset(self) -> bool:
        return self.dx != 0.0 or self.dy != 0.0

    @property
    def clamped_size(self) -> float | None:
        if self.size is None:
            return None
        return max(MIN_FONT_SIZE, self.size)


def _as_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return number


def is_known_element_id(element_id: Any) -> bool:
    """True when ``element_id`` is an element the canvas stores overrides for.

    Annotations and reference lines mutate the model directly on the canvas,
    so ids such as ``annotation:0`` / ``refline:0:0`` are intentionally not
    layout-override targets.
    """
    if not isinstance(element_id, str):
        return False
    if element_id == "title":
        return True
    parts = element_id.split(":")
    if len(parts) == 2 and parts[0] == "legend":
        return parts[1].isdigit()
    if len(parts) == 3 and parts[0] in ("label", "axis"):
        return parts[1].isdigit() and parts[2] in AXIS_KEYS
    return False


def _normalize_entry(payload: Any) -> LayoutOverride | None:
    if not isinstance(payload, Mapping):
        return None
    dx_value = _as_finite_float(payload.get("dx"))
    dy_value = _as_finite_float(payload.get("dy"))
    size_value = _as_finite_float(payload.get("size"))
    if size_value is not None and size_value <= 0.0:
        size_value = None
    dx = 0.0 if dx_value is None else dx_value
    dy = 0.0 if dy_value is None else dy_value
    if dx == 0.0 and dy == 0.0 and size_value is None:
        return None
    return LayoutOverride(dx=dx, dy=dy, size=size_value)


def normalize_overrides(raw: Any) -> dict[str, LayoutOverride]:
    """Validate a raw ``wysiwyg`` mapping, dropping invalid/unknown entries.

    Non-mapping entries, non-finite or unparseable numbers, non-positive font
    sizes and ids the canvas never stores are ignored.  Valid fields of a
    partially malformed entry are kept when at least one field survives.
    """
    if not isinstance(raw, Mapping):
        return {}
    result: dict[str, LayoutOverride] = {}
    for element_id, payload in raw.items():
        if not is_known_element_id(element_id):
            continue
        entry = _normalize_entry(payload)
        if entry is not None and not entry.is_empty:
            result[element_id] = entry
    return result


def wysiwyg_overrides(graph: Any) -> dict[str, LayoutOverride]:
    """Extract validated overrides from ``graph.layout["wysiwyg"]``."""
    layout = getattr(graph, "layout", None)
    if not isinstance(layout, Mapping):
        return {}
    return normalize_overrides(layout.get("wysiwyg"))


def get_override(
    overrides: Mapping[str, LayoutOverride], element_id: str
) -> LayoutOverride:
    """Return the override for ``element_id`` or an empty default."""
    entry = overrides.get(element_id)
    return entry if entry is not None else LayoutOverride()


def _scale(value: float, default: float = 1.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number) or number <= 0.0:
        return default
    return number


def figure_delta(
    override: LayoutOverride,
    *,
    fig_width: float = 1.0,
    fig_height: float = 1.0,
) -> tuple[float, float]:
    """Convert a GPUI override to a matplotlib figure-coordinate delta.

    ``fig_width``/``fig_height`` default to 1, so the result is in figure
    fractions; pass the figure size in inches for an inch delta.  GPUI y grows
    downward while matplotlib y grows upward, so ``dy`` is negated.
    """
    width = _scale(fig_width)
    height = _scale(fig_height)
    return override.dx * width, -override.dy * height


def axes_fraction_delta(
    override: LayoutOverride,
    *,
    fig_width: float,
    fig_height: float,
    axes_width: float,
    axes_height: float,
) -> tuple[float, float]:
    """Convert a GPUI page-fraction offset to axes-fraction coordinates.

    ``fig_width``/``fig_height`` and ``axes_width``/``axes_height`` must use
    the same units (for example figure fractions or inches).  The returned
    ``(dx, dy)`` is in axes fractions with matplotlib's upward y.
    """
    fig_w = _scale(fig_width, 0.0)
    fig_h = _scale(fig_height, 0.0)
    ax_w = _scale(axes_width, 0.0)
    ax_h = _scale(axes_height, 0.0)
    if fig_w <= 0.0 or fig_h <= 0.0 or ax_w <= 0.0 or ax_h <= 0.0:
        return 0.0, 0.0
    return override.dx * fig_w / ax_w, -override.dy * fig_h / ax_h


__all__ = [
    "AXIS_KEYS",
    "MIN_FONT_SIZE",
    "LayoutOverride",
    "axes_fraction_delta",
    "figure_delta",
    "get_override",
    "is_known_element_id",
    "normalize_overrides",
    "wysiwyg_overrides",
]
