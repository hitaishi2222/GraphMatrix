"""Pure-Python chart interaction helpers for the GPUI figure canvas.

The module collects small, renderer-independent building blocks adapted from
patterns in trading and scientific plotting systems (see
``docs/TRADING_PLOTTING_RESEARCH.md``):

- :class:`ScaleMode` for linear, logarithmic, percentage and indexed display
  scales with labels;
- :func:`crosshair_guides` and :func:`axis_badge_rect` for pointer guide lines
  and axis-pinned value badges;
- :class:`DataView`, :class:`ShapeKind` and :class:`DrawingShape` for
  data-anchored drawing tools with view handles, hit testing, move/resize maths
  and JSON serialization;
- :func:`visible_autoscale` / :func:`margin_range` for visible-range autoscaling
  with configurable margins;
- :func:`m4_indices` for pixel-column min/max (M4) line decimation that keeps
  peaks instead of uniformly sampling them away.

No GPUI, Qt, numpy or matplotlib imports: standard library plus
:mod:`graphmatrix.gpui.geometry` only, so everything is headless-testable.
"""

from __future__ import annotations

import bisect
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from .geometry import Rect, clamp, map_scale, text_size, unmap_scale

__all__ = [
    "CrosshairGuides",
    "DataView",
    "DrawingShape",
    "ScaleMode",
    "Segment",
    "ShapeKind",
    "axis_badge_rect",
    "crosshair_guides",
    "format_ux_number",
    "m4_indices",
    "margin_range",
    "visible_autoscale",
]


# -- number / scale formatting ----------------------------------------------


def format_ux_number(value: float, *, digits: int = 4, signed: bool = False) -> str:
    """Compact, stable axis/crosshair label with optional explicit sign.

    Avoids ``-0``, trims trailing zeroes and switches to engineering-exponent
    notation outside ``[1e-3, 1e5)``. ``digits`` is the number of fixed decimal
    places for ordinary magnitudes and the significant-digit budget for
    exponent notation.
    """
    number = float(value)
    if not math.isfinite(number):
        return ""
    if abs(number) < 1e-12:
        number = 0.0
    magnitude = abs(number)
    if magnitude != 0.0 and (magnitude >= 1e5 or magnitude < 1e-3):
        raw = f"{number:.{max(1, int(digits) - 1)}g}"
        if "e" in raw:
            mantissa, exponent = raw.split("e", 1)
            exp_sign = "-" if exponent.startswith("-") else "+"
            exp_digits = exponent.lstrip("+-").lstrip("0") or "0"
            raw = f"{mantissa}e{exp_sign}{exp_digits}"
        if signed and number > 0:
            raw = f"+{raw}"
        return raw
    places = max(0, int(digits))
    text = f"{number:+.{places}f}" if signed else f"{number:.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "+", "-", "+0", "-0"):
        text = "0"
    return text


class ScaleMode(str, Enum):
    """Scientific axis scale modes modelled on trading price scales.

    ``PERCENT`` and ``INDEXED`` are relative to a ``reference`` value (the
    first visible value in trading charts, or an explicit baseline in a
    scientific figure). ``INDEXED`` reports an index level with
    ``reference -> 100``; ``PERCENT`` reports percentage change from
    ``reference``. ``transform``/``inverse`` work on display coordinates
    (``log10`` for :attr:`LOG`) and return ``nan`` when undefined.
    """

    LINEAR = "linear"
    LOG = "log"
    PERCENT = "percent"
    INDEXED = "indexed"

    @property
    def is_log(self) -> bool:
        return self is ScaleMode.LOG

    @property
    def is_relative(self) -> bool:
        return self in (ScaleMode.PERCENT, ScaleMode.INDEXED)

    def transform(self, value: float, *, reference: float = 1.0) -> float:
        number = float(value)
        if not math.isfinite(number):
            return math.nan
        if self is ScaleMode.LINEAR:
            return number
        if self is ScaleMode.LOG:
            return math.log10(number) if number > 0 else math.nan
        base = float(reference)
        if not math.isfinite(base) or base == 0.0:
            return math.nan
        ratio = number / base
        if self is ScaleMode.PERCENT:
            return (ratio - 1.0) * 100.0
        return ratio * 100.0

    def inverse(self, value: float, *, reference: float = 1.0) -> float:
        number = float(value)
        if not math.isfinite(number):
            return math.nan
        if self is ScaleMode.LINEAR:
            return number
        if self is ScaleMode.LOG:
            return 10.0**number
        base = float(reference)
        if not math.isfinite(base) or base == 0.0:
            return math.nan
        if self is ScaleMode.PERCENT:
            return base * (1.0 + number / 100.0)
        return base * number / 100.0

    def label(self, value: float, *, reference: float = 1.0, digits: int = 4) -> str:
        """Axis/crosshair label for a raw data ``value`` in this mode."""
        number = float(value)
        if not math.isfinite(number):
            return ""
        if self is ScaleMode.LINEAR:
            return format_ux_number(number, digits=digits)
        if self is ScaleMode.LOG:
            if number <= 0:
                return ""
            return format_ux_number(number, digits=digits)
        display = self.transform(number, reference=reference)
        if not math.isfinite(display):
            return ""
        signed = self is ScaleMode.PERCENT
        text = format_ux_number(display, digits=digits, signed=signed)
        return f"{text}%" if self is ScaleMode.PERCENT else text


# -- crosshair guides and axis badges ----------------------------------------


@dataclass(frozen=True)
class Segment:
    """A two-point line segment in scene/screen coordinates."""

    start: tuple[float, float]
    end: tuple[float, float]


@dataclass(frozen=True)
class CrosshairGuides:
    """Crosshair geometry for one pointer position inside a plot rectangle."""

    visible: bool
    x: float
    y: float
    vertical: Segment | None = None
    horizontal: Segment | None = None


def crosshair_guides(
    x: float,
    y: float,
    plot_rect: Rect,
    *,
    snap_x: float | None = None,
    snap_y: float | None = None,
) -> CrosshairGuides:
    """Build clipped crosshair segments, optionally snapped to data pixels.

    Guides are shown only while the pointer is inside ``plot_rect``. Snapped
    coordinates are clamped to the plot so a guide never leaves the axes area;
    non-finite snaps fall back to the raw pointer coordinate.
    """
    px, py = float(x), float(y)
    if not math.isfinite(px) or not math.isfinite(py) or not plot_rect.contains(px, py):
        return CrosshairGuides(visible=False, x=px, y=py)
    gx = px if snap_x is None else float(snap_x)
    gy = py if snap_y is None else float(snap_y)
    if not math.isfinite(gx):
        gx = px
    if not math.isfinite(gy):
        gy = py
    gx = clamp(gx, plot_rect.x0, plot_rect.x1)
    gy = clamp(gy, plot_rect.y0, plot_rect.y1)
    return CrosshairGuides(
        visible=True,
        x=float(gx),
        y=float(gy),
        vertical=Segment((gx, plot_rect.y0), (gx, plot_rect.y1)),
        horizontal=Segment((plot_rect.x0, gy), (plot_rect.x1, gy)),
    )


def axis_badge_rect(
    axis: str,
    anchor: tuple[float, float],
    plot_rect: Rect,
    label_size: tuple[float, float],
    *,
    gap: float = 4.0,
) -> Rect:
    """Place a value badge just outside an axis, clamped to the plot span.

    ``axis`` is ``"x"`` (below the plot), ``"y"`` (left of the plot) or
    ``"y2"`` (right of the plot). For ``"x"`` the badge is centred on
    ``anchor[0]``; for ``"y"``/``"y2"`` it is centred on ``anchor[1]``.
    ``gap`` is in screen pixels so a badge matches the axis tick inset.
    """
    if axis not in ("x", "y", "y2"):
        raise ValueError(f"unknown axis {axis!r}; expected 'x', 'y' or 'y2'")
    ax, ay = float(anchor[0]), float(anchor[1])
    width = max(0.0, float(label_size[0]))
    height = max(0.0, float(label_size[1]))
    if axis == "x":
        left = ax - width / 2.0
        if width <= plot_rect.width:
            left = clamp(left, plot_rect.x0, plot_rect.x1 - width)
        else:
            left = plot_rect.x0
        return Rect(left, plot_rect.y1 + gap, width, height)
    top = ay - height / 2.0
    if height <= plot_rect.height:
        top = clamp(top, plot_rect.y0, plot_rect.y1 - height)
    else:
        top = plot_rect.y0
    if axis == "y":
        return Rect(plot_rect.x0 - gap - width, top, width, height)
    return Rect(plot_rect.x1 + gap, top, width, height)


# -- data/view coordinates and drawing shapes --------------------------------


@dataclass(frozen=True)
class DataView:
    """Linear or log data<->view transform for one plot rectangle."""

    plot_rect: Rect
    x_domain: tuple[float, float]
    y_domain: tuple[float, float]
    x_log: bool = False
    y_log: bool = False

    def to_view(self, x: float, y: float) -> tuple[float, float]:
        px = map_scale(
            float(x),
            self.x_domain,
            (self.plot_rect.x0, self.plot_rect.x1),
            log=self.x_log,
        )
        py = map_scale(
            float(y),
            self.y_domain,
            (self.plot_rect.y1, self.plot_rect.y0),
            log=self.y_log,
        )
        return (float(px), float(py))

    def to_data(self, px: float, py: float) -> tuple[float, float]:
        x = unmap_scale(
            float(px),
            self.x_domain,
            (self.plot_rect.x0, self.plot_rect.x1),
            log=self.x_log,
        )
        y = unmap_scale(
            float(py),
            self.y_domain,
            (self.plot_rect.y1, self.plot_rect.y0),
            log=self.y_log,
        )
        return (float(x), float(y))


class ShapeKind(str, Enum):
    """Supported data-anchored annotation/drawing primitives."""

    TRENDLINE = "trendline"
    RAY = "ray"
    HLINE = "hline"
    VLINE = "vline"
    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"
    TEXT = "text"
    ARROW = "arrow"


_SINGLE_POINT_KINDS = frozenset({ShapeKind.HLINE, ShapeKind.VLINE, ShapeKind.TEXT})


def _finite_float(name: str, value: Any) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _point_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    length_sq = vx * vx + vy * vy
    if length_sq <= 1e-18:
        return math.hypot(wx, wy)
    t = clamp((wx * vx + wy * vy) / length_sq, 0.0, 1.0)
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _point_ray_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    length_sq = vx * vx + vy * vy
    if length_sq <= 1e-18:
        return math.hypot(wx, wy)
    t = max(0.0, (wx * vx + wy * vy) / length_sq)
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


@dataclass
class DrawingShape:
    """A drawing anchored in data coordinates.

    ``x1/y1`` is the first/only anchor. Two-point kinds (trendline, ray, arrow,
    rectangle, ellipse) use ``x2/y2`` as the second endpoint/opposite corner;
    ``hline`` uses ``y1``; ``vline`` uses ``x1``; ``text`` uses ``(x1, y1)`` as
    the top-left text anchor. Single-point kinds mirror ``x2/y2`` to ``x1/y1``.
    """

    id: str
    kind: ShapeKind | str
    x1: float
    y1: float
    x2: float | None = None
    y2: float | None = None
    text: str = ""
    font_size: float = 12.0
    color: str = "#4c8dff"
    fill: str | None = None
    line_width: float = 1.5
    visible: bool = True
    locked: bool = False

    def __post_init__(self) -> None:
        self.kind = ShapeKind(self.kind)
        self.id = str(self.id)
        if not self.id:
            raise ValueError("drawing shape id must be non-empty")
        self.x1 = _finite_float("x1", self.x1)
        self.y1 = _finite_float("y1", self.y1)
        if self.kind in _SINGLE_POINT_KINDS:
            self.x2 = self.x1
            self.y2 = self.y1
        else:
            if self.x2 is None:
                self.x2 = self.x1
            if self.y2 is None:
                self.y2 = self.y1
            self.x2 = _finite_float("x2", self.x2)
            self.y2 = _finite_float("y2", self.y2)
        self.text = str(self.text)
        self.font_size = _finite_float("font_size", self.font_size)
        if self.font_size <= 0:
            raise ValueError("font_size must be positive")
        self.line_width = _finite_float("line_width", self.line_width)
        if self.line_width < 0:
            raise ValueError("line_width must be non-negative")
        self.color = str(self.color)
        self.fill = None if self.fill is None else str(self.fill)
        self.visible = bool(self.visible)
        self.locked = bool(self.locked)

    # -- geometry ----------------------------------------------------------
    def _p2(self) -> tuple[float, float]:
        x2 = self.x1 if self.x2 is None else self.x2
        y2 = self.y1 if self.y2 is None else self.y2
        return (x2, y2)

    def handles(self, view: DataView) -> dict[str, tuple[float, float]]:
        """Handle centres in view coordinates for selection/resize UI."""
        if self.kind is ShapeKind.HLINE:
            _px, py = view.to_view(self.x1, self.y1)
            return {
                "start": (view.plot_rect.x0, py),
                "end": (view.plot_rect.x1, py),
            }
        if self.kind is ShapeKind.VLINE:
            px, _py = view.to_view(self.x1, self.y1)
            return {
                "start": (px, view.plot_rect.y0),
                "end": (px, view.plot_rect.y1),
            }
        if self.kind is ShapeKind.TEXT:
            return {"anchor": view.to_view(self.x1, self.y1)}
        x2, y2 = self._p2()
        p1 = view.to_view(self.x1, self.y1)
        p2 = view.to_view(x2, y2)
        if self.kind in (ShapeKind.TRENDLINE, ShapeKind.RAY, ShapeKind.ARROW):
            return {"p1": p1, "p2": p2}
        return {
            "p1": p1,
            "p2": p2,
            "p3": view.to_view(x2, self.y1),
            "p4": view.to_view(self.x1, y2),
        }

    def move_data(self, dx: float, dy: float) -> DrawingShape:
        """Translate by data-space deltas."""
        ddx = _finite_float("dx", dx)
        ddy = _finite_float("dy", dy)
        if self.kind is ShapeKind.HLINE:
            return replace(self, y1=self.y1 + ddy)
        if self.kind is ShapeKind.VLINE:
            return replace(self, x1=self.x1 + ddx)
        if self.kind is ShapeKind.TEXT:
            return replace(self, x1=self.x1 + ddx, y1=self.y1 + ddy)
        x2, y2 = self._p2()
        return replace(
            self,
            x1=self.x1 + ddx,
            y1=self.y1 + ddy,
            x2=x2 + ddx,
            y2=y2 + ddy,
        )

    def move_view(self, dx_px: float, dy_px: float, view: DataView) -> DrawingShape:
        """Translate by screen/view deltas, staying correct on log scales."""
        ddx = _finite_float("dx_px", dx_px)
        ddy = _finite_float("dy_px", dy_px)
        if self.kind is ShapeKind.HLINE:
            px, py = view.to_view(self.x1, self.y1)
            _x, y = view.to_data(px, py + ddy)
            return replace(self, y1=y) if math.isfinite(y) else replace(self)
        if self.kind is ShapeKind.VLINE:
            px, py = view.to_view(self.x1, self.y1)
            x, _y = view.to_data(px + ddx, py)
            return replace(self, x1=x) if math.isfinite(x) else replace(self)
        if self.kind is ShapeKind.TEXT:
            px, py = view.to_view(self.x1, self.y1)
            x, y = view.to_data(px + ddx, py + ddy)
            if not (math.isfinite(x) and math.isfinite(y)):
                return replace(self)
            return replace(self, x1=x, y1=y)
        x2, y2 = self._p2()
        p1x, p1y = view.to_view(self.x1, self.y1)
        p2x, p2y = view.to_view(x2, y2)
        nx1, ny1 = view.to_data(p1x + ddx, p1y + ddy)
        nx2, ny2 = view.to_data(p2x + ddx, p2y + ddy)
        if not all(math.isfinite(v) for v in (nx1, ny1, nx2, ny2)):
            return replace(self)
        return replace(self, x1=nx1, y1=ny1, x2=nx2, y2=ny2)

    def with_handle_at(self, handle: str, x: float, y: float) -> DrawingShape:
        """Return a copy with ``handle`` dragged to data coordinates ``(x, y)``."""
        nx = _finite_float("x", x)
        ny = _finite_float("y", y)
        if self.kind is ShapeKind.HLINE:
            if handle not in ("start", "end"):
                raise ValueError(f"unknown handle {handle!r} for hline")
            return replace(self, y1=ny)
        if self.kind is ShapeKind.VLINE:
            if handle not in ("start", "end"):
                raise ValueError(f"unknown handle {handle!r} for vline")
            return replace(self, x1=nx)
        if self.kind is ShapeKind.TEXT:
            if handle != "anchor":
                raise ValueError(f"unknown handle {handle!r} for text")
            return replace(self, x1=nx, y1=ny)
        if handle == "p1":
            return replace(self, x1=nx, y1=ny)
        if handle == "p2":
            return replace(self, x2=nx, y2=ny)
        if self.kind in (ShapeKind.RECTANGLE, ShapeKind.ELLIPSE):
            if handle == "p3":
                return replace(self, x2=nx, y1=ny)
            if handle == "p4":
                return replace(self, x1=nx, y2=ny)
        raise ValueError(f"unknown handle {handle!r} for {self.kind.value}")

    def with_handle_at_view(
        self, handle: str, px: float, py: float, view: DataView
    ) -> DrawingShape:
        """Return a copy with ``handle`` dragged to view coordinates ``(px, py)``."""
        x, y = view.to_data(float(px), float(py))
        if not (math.isfinite(x) and math.isfinite(y)):
            return replace(self)
        return self.with_handle_at(handle, x, y)

    # -- hit testing -------------------------------------------------------
    def hit_test(
        self,
        px: float,
        py: float,
        view: DataView,
        *,
        tolerance: float = 6.0,
    ) -> bool:
        """True when view point ``(px, py)`` hits this visible, unlocked shape."""
        if not self.visible or self.locked:
            return False
        x = float(px)
        y = float(py)
        if not (math.isfinite(x) and math.isfinite(y)):
            return False
        tol = max(0.0, float(tolerance))
        plot = view.plot_rect
        if self.kind is ShapeKind.HLINE:
            _line_x, line_y = view.to_view(self.x1, self.y1)
            if not math.isfinite(line_y):
                return False
            return abs(y - line_y) <= tol and plot.x0 - tol <= x <= plot.x1 + tol
        if self.kind is ShapeKind.VLINE:
            line_x, _line_y = view.to_view(self.x1, self.y1)
            if not math.isfinite(line_x):
                return False
            return abs(x - line_x) <= tol and plot.y0 - tol <= y <= plot.y1 + tol
        if self.kind is ShapeKind.TEXT:
            ax, ay = view.to_view(self.x1, self.y1)
            if not (math.isfinite(ax) and math.isfinite(ay)):
                return False
            width, height = text_size(self.text or " ", self.font_size)
            return Rect(ax, ay, width, height).expanded(tol).contains(x, y)
        x2, y2 = self._p2()
        p1x, p1y = view.to_view(self.x1, self.y1)
        p2x, p2y = view.to_view(x2, y2)
        if not all(math.isfinite(v) for v in (p1x, p1y, p2x, p2y)):
            return False
        if self.kind in (ShapeKind.TRENDLINE, ShapeKind.ARROW):
            line_tol = tol + max(0.0, self.line_width) * 0.5
            return _point_segment_distance(x, y, p1x, p1y, p2x, p2y) <= line_tol
        if self.kind is ShapeKind.RAY:
            line_tol = tol + max(0.0, self.line_width) * 0.5
            return _point_ray_distance(x, y, p1x, p1y, p2x, p2y) <= line_tol
        left, right = min(p1x, p2x), max(p1x, p2x)
        top, bottom = min(p1y, p2y), max(p1y, p2y)
        if self.kind is ShapeKind.RECTANGLE:
            return (
                Rect(left, top, right - left, bottom - top).expanded(tol).contains(x, y)
            )
        cx, cy = (left + right) / 2.0, (top + bottom) / 2.0
        rx, ry = (right - left) / 2.0, (bottom - top) / 2.0
        if rx <= 0.0 and ry <= 0.0:
            return math.hypot(x - cx, y - cy) <= tol
        if rx <= 0.0:
            return _point_segment_distance(x, y, cx, top, cx, bottom) <= tol
        if ry <= 0.0:
            return _point_segment_distance(x, y, left, cy, right, cy) <= tol
        nx = (x - cx) / rx
        ny = (y - cy) / ry
        value = nx * nx + ny * ny
        if value <= 1.0:
            return True
        gradient = 2.0 * math.hypot(nx / rx, ny / ry)
        if gradient <= 1e-12:
            return math.hypot(x - cx, y - cy) <= tol
        return abs(value - 1.0) / gradient <= tol

    def hit_test_handle(
        self,
        px: float,
        py: float,
        view: DataView,
        *,
        tolerance: float = 5.0,
    ) -> str | None:
        """Nearest handle name within ``tolerance`` view pixels, else ``None``."""
        if not self.visible or self.locked:
            return None
        x = float(px)
        y = float(py)
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        limit_sq = max(0.0, float(tolerance)) ** 2
        best: tuple[float, str] | None = None
        for name, (hx, hy) in self.handles(view).items():
            if not (math.isfinite(hx) and math.isfinite(hy)):
                continue
            dist_sq = (hx - x) ** 2 + (hy - y) ** 2
            if dist_sq <= limit_sq and (best is None or dist_sq < best[0]):
                best = (dist_sq, name)
        return best[1] if best is not None else None

    # -- serialization -----------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        x2, y2 = self._p2()
        return {
            "id": self.id,
            "kind": self.kind.value,
            "x1": float(self.x1),
            "y1": float(self.y1),
            "x2": float(x2),
            "y2": float(y2),
            "text": self.text,
            "font_size": float(self.font_size),
            "color": self.color,
            "fill": self.fill,
            "line_width": float(self.line_width),
            "visible": self.visible,
            "locked": self.locked,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DrawingShape:
        if not isinstance(data, dict):
            raise TypeError("drawing shape payload must be a mapping")
        if "kind" not in data:
            raise ValueError("drawing shape requires 'kind'")
        if "id" not in data:
            raise ValueError("drawing shape requires 'id'")
        for required in ("x1", "y1"):
            if required not in data:
                raise ValueError(f"drawing shape missing field: {required!r}")
        kind = ShapeKind(data["kind"])
        x1 = float(data["x1"])
        y1 = float(data["y1"])
        x2 = float(data["x2"]) if data.get("x2") is not None else x1
        y2 = float(data["y2"]) if data.get("y2") is not None else y1
        return cls(
            id=str(data["id"]),
            kind=kind,
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            text=str(data.get("text", "")),
            font_size=float(data.get("font_size", 12.0)),
            color=str(data.get("color", "#4c8dff")),
            fill=None if data.get("fill") is None else str(data.get("fill")),
            line_width=float(data.get("line_width", 1.5)),
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
        )

    @classmethod
    def from_json(cls, payload: str) -> DrawingShape:
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid drawing shape JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("drawing shape JSON must be an object")
        return cls.from_dict(data)


# -- visible-range autoscale --------------------------------------------------


def margin_range(
    low: float,
    high: float,
    *,
    pad: float = 0.05,
    log: bool = False,
    include_zero: bool = False,
) -> tuple[float, float]:
    """Pad ``[low, high]`` by a fraction of its span, linear or log.

    Linear padding is additive in data units. Log padding is multiplicative in
    log10 space, matching how equal percentage changes stay equally tall.
    ``include_zero`` expands a linear range to include zero before padding and
    is ignored for log scales. Equal endpoints are expanded around themselves
    so the result is never degenerate.
    """
    lo = float(low)
    hi = float(high)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError("range endpoints must be finite")
    amount = max(0.0, float(pad))
    if not math.isfinite(amount):
        raise ValueError("pad must be finite")
    if log:
        if lo <= 0.0 or hi <= 0.0:
            raise ValueError("log ranges must be positive")
        if lo > hi:
            lo, hi = hi, lo
        if lo == hi:
            lo /= 1.5
            hi *= 1.5
        lo_log, hi_log = math.log10(lo), math.log10(hi)
        span_log = hi_log - lo_log
        return (
            10.0 ** (lo_log - span_log * amount),
            10.0 ** (hi_log + span_log * amount),
        )
    if lo > hi:
        lo, hi = hi, lo
    if include_zero:
        lo = min(lo, 0.0)
        hi = max(hi, 0.0)
    if lo == hi:
        span = abs(lo) if lo != 0.0 else 1.0
        lo -= 0.5 * span
        hi += 0.5 * span
    span = hi - lo
    return (lo - span * amount, hi + span * amount)


def visible_autoscale(
    x_values: Sequence[float],
    y_values: Sequence[float],
    x_window: tuple[float, float] | None = None,
    *,
    log: bool = False,
    pad: float = 0.05,
    include_zero: bool = False,
    fixed: tuple[float | None, float | None] = (None, None),
    fallback: tuple[float, float] = (0.0, 1.0),
) -> tuple[float, float]:
    """Compute a padded Y range from points visible inside ``x_window``.

    Only finite ``(x, y)`` pairs with ``x_window[0] <= x <= x_window[1]``
    contribute (all x when ``x_window is None``). Log mode ignores non-positive
    y values. Explicit ``fixed`` endpoints pin that side of the result; if both
    are given they must be strictly increasing. When no data qualifies, the
    ``fallback`` range is padded instead. This mirrors autoscale-on-visible-data
    behaviour from TradingView/uPlot while keeping scientific control over
    fixed limits and degenerate ranges.
    """
    x_count = len(x_values)
    y_count = len(y_values)
    lo_x, hi_x = -math.inf, math.inf
    if x_window is not None:
        lo_x, hi_x = float(x_window[0]), float(x_window[1])
        if not (math.isfinite(lo_x) and math.isfinite(hi_x)):
            raise ValueError("x_window endpoints must be finite")
        if lo_x > hi_x:
            lo_x, hi_x = hi_x, lo_x
    low = math.inf
    high = -math.inf
    found = False
    for index in range(min(x_count, y_count)):
        xv = float(x_values[index])
        yv = float(y_values[index])
        if not (math.isfinite(xv) and math.isfinite(yv)):
            continue
        if not (lo_x <= xv <= hi_x):
            continue
        if log and yv <= 0.0:
            continue
        found = True
        low = min(low, yv)
        high = max(high, yv)
    if not found:
        low, high = float(fallback[0]), float(fallback[1])
        if not (math.isfinite(low) and math.isfinite(high)):
            low, high = 0.0, 1.0
        if log and (low <= 0.0 or high <= 0.0):
            low, high = 1.0, 10.0
    fixed_low, fixed_high = fixed
    if fixed_low is not None and fixed_high is not None:
        fixed_low = _finite_float("fixed[0]", fixed_low)
        fixed_high = _finite_float("fixed[1]", fixed_high)
        if fixed_low >= fixed_high:
            raise ValueError("fixed range must be strictly increasing")
        if log and (fixed_low <= 0.0 or fixed_high <= 0.0):
            raise ValueError("log ranges must be positive")
        return (fixed_low, fixed_high)
    if fixed_low is not None:
        fixed_low = _finite_float("fixed[0]", fixed_low)
    if fixed_high is not None:
        fixed_high = _finite_float("fixed[1]", fixed_high)
    padded_low, padded_high = margin_range(
        low, high, pad=pad, log=log, include_zero=include_zero
    )
    if fixed_low is not None:
        padded_low = fixed_low
    if fixed_high is not None:
        padded_high = fixed_high
    if padded_low >= padded_high:
        span = max(abs(padded_low), abs(padded_high), 1.0)
        if fixed_high is None:
            padded_high = padded_low + span * 0.05
        elif fixed_low is None:
            padded_low = padded_high - span * 0.05
        else:
            raise ValueError("fixed range conflicts with visible data")
    if log and (padded_low <= 0.0 or padded_high <= 0.0):
        raise ValueError("log ranges must be positive")
    return (padded_low, padded_high)


# -- M4 min/max decimation ----------------------------------------------------


def m4_indices(
    x_values: Sequence[float],
    y_values: Sequence[float],
    x_range: tuple[float, float] | None = None,
    *,
    columns: int = 800,
) -> list[int]:
    """Return source indices from M4 min/max decimation per pixel column.

    Adapted from the M4 algorithm (Jugel et al.) and the pattern used by
    ``gpui-d3rs``: each x-pixel column keeps its first, minimum-y, maximum-y and
    last sample, so spikes survive zoomed-out rendering where uniform stride
    sampling would erase them. Intended for monotonic non-decreasing x. If x is
    unsorted, returns every visible finite point so the line shape is never
    silently rewritten. Non-finite y samples are skipped; ``x_range`` is
    inclusive and optional (defaults to the finite x extent).
    """
    count = min(len(x_values), len(y_values))
    if count == 0 or columns <= 0:
        return []
    finite_x: list[float] = []
    all_finite = True
    for index in range(count):
        value = float(x_values[index])
        if not math.isfinite(value):
            all_finite = False
            value = math.nan
        finite_x.append(value)
    sorted_x = all_finite and all(
        finite_x[i] >= finite_x[i - 1] for i in range(1, count)
    )
    if x_range is None:
        if sorted_x:
            low, high = finite_x[0], finite_x[-1]
        else:
            visible_x = [value for value in finite_x if math.isfinite(value)]
            if not visible_x:
                return []
            low, high = min(visible_x), max(visible_x)
    else:
        low, high = float(x_range[0]), float(x_range[1])
        if not (math.isfinite(low) and math.isfinite(high)):
            return []
        if low > high:
            low, high = high, low
    if low == high:
        return [
            i
            for i in range(count)
            if finite_x[i] == low and math.isfinite(float(y_values[i]))
        ]
    if not sorted_x:
        return [
            i
            for i in range(count)
            if low <= finite_x[i] <= high and math.isfinite(float(y_values[i]))
        ]
    start = bisect.bisect_left(finite_x, low)
    end = bisect.bisect_right(finite_x, high)
    bucket_width = (high - low) / columns
    output: list[int] = []
    bucket: int | None = None
    first = last = minimum = maximum = 0
    min_y = math.inf
    max_y = -math.inf

    def flush() -> None:
        indices = sorted({first, minimum, maximum, last})
        output.extend(indices)

    for index in range(start, end):
        yv = float(y_values[index])
        if not math.isfinite(yv):
            continue
        next_bucket = int((finite_x[index] - low) / bucket_width)
        next_bucket = min(max(next_bucket, 0), columns - 1)
        if bucket == next_bucket:
            if yv < min_y:
                min_y = yv
                minimum = index
            if yv > max_y:
                max_y = yv
                maximum = index
            last = index
            continue
        if bucket is not None:
            flush()
        bucket = next_bucket
        first = last = minimum = maximum = index
        min_y = max_y = yv
    if bucket is not None:
        flush()
    return output
