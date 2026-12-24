"""Build GPUI `Scene2D` vector scenes from a `FigureLayout`.

All geometry comes from `layout.py`; this module only turns boxes, ticks,
polylines, text and selection chrome into GPU-rendered primitives. The
`gpui_toolkit` import is delayed until a scene is actually built, so layout
tests and the Qt app never need the optional package.
"""

from __future__ import annotations

import importlib
import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .chart_ux import DataView, ShapeKind
from .geometry import Rect, clamp, format_tick, map_scale
from .layout import (
    AxisLayout,
    Element,
    FigureLayout,
    PanelLayout,
    SeriesLayout,
    ThemeTokens,
    Tick,
)

_SELECTION_KINDS = {"title", "label", "annotation", "legend"}
_HANDLE_NAMES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
_LINE_STYLES = ("solid", "dash", "dot", "dashdot", "longdash")
_DASH_PATTERNS = {
    "solid": None,
    "dash": (9.0, 5.0),
    "dot": (2.0, 4.0),
    "dashdot": (9.0, 4.0, 2.0, 4.0),
    "longdash": (16.0, 6.0),
}


@dataclass
class HoverInfo:
    """Data under the pointer, rendered as a small floating readout."""

    series_id: str
    layer_index: int
    plot_index: int
    legend: str
    x: float
    y: float
    row: int
    screen_x: float
    screen_y: float
    raw_y: float | None = None


@dataclass
class Crosshair:
    """Pointer guides anchored to one panel's data coordinates."""

    panel_index: int
    x: float
    y: float
    x_value: float
    y_value: float
    x_label: str
    y_label: str


def _sdk():
    module = importlib.import_module("gpui_toolkit.scene2d")
    return module


def hex_alpha(color: str, alpha: float) -> str:
    """Append an alpha channel to a ``#rgb`` / ``#rrggbb`` colour string."""
    alpha = max(0.0, min(1.0, float(alpha)))
    text = str(color or "").strip()
    if not text.startswith("#"):
        return text
    digits = text[1:]
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    if len(digits) not in (6, 8):
        return text
    if len(digits) == 8:
        digits = digits[:6]
    return f"#{digits}{round(alpha * 255):02x}"


def handle_positions(rect: Rect) -> dict[str, tuple[float, float]]:
    x0, y0, x1, y1 = rect.x0, rect.y0, rect.x1, rect.y1
    cx, cy = rect.cx, rect.cy
    return {
        "nw": (x0, y0),
        "n": (cx, y0),
        "ne": (x1, y0),
        "e": (x1, cy),
        "se": (x1, y1),
        "s": (cx, y1),
        "sw": (x0, y1),
        "w": (x0, cy),
    }


def _clip_rect(rect: Rect) -> tuple[float, float, float, float]:
    return (rect.x, rect.y, max(0.0, rect.width), max(0.0, rect.height))


def _text_at(
    sdk: Any,
    node_id: str,
    text: str,
    rect: Rect,
    *,
    size: float,
    color: str,
    align: str = "left",
    hit_id: str | None = None,
    opacity: float = 1.0,
) -> Any:
    text = str(text or "")
    if "\n" in text or "\r" in text:
        text = text.replace("\r", " ").replace("\n", " ")
    if align == "center":
        x = rect.cx
    elif align == "right":
        x = rect.x1
    else:
        x = rect.x0
    y = rect.y0
    return sdk.SceneText(
        node_id,
        float(x),
        float(y),
        text,
        float(max(1.0, size)),
        color,
        align=align,
        hit_id=hit_id,
        opacity=max(0.0, min(1.0, opacity)),
    )


def _element_rect_without_edit(
    element: Element, editing: dict[str, Any] | None
) -> Rect:
    return element.rect


def _draw_text_element(
    sdk: Any,
    nodes: list[Any],
    element: Element,
    *,
    editing: dict[str, Any] | None,
    selection: str | None,
) -> None:
    is_editing = bool(editing and editing.get("id") == element.id)
    text = str(editing.get("text", "")) if is_editing and editing else element.text
    rect = _editable_rect(element, text) if is_editing else element.rect
    node = _text_at(
        sdk,
        f"text-{element.id}",
        text,
        rect,
        size=element.font_size,
        color=element.color,
        align=element.align,
        hit_id=element.id,
    )
    nodes.append(node)
    if is_editing:
        caret_x = rect.x0 + _text_width(text, element.font_size)
        nodes.append(
            sdk.SceneLine(
                f"caret-{element.id}",
                (caret_x, rect.y0 - 1.0),
                (caret_x, rect.y0 + max(rect.height, element.font_size * 1.25)),
                sdk.Stroke(element.color, 1.5),
                hit_id=None,
            )
        )


def _editable_rect(element: Element, text: str) -> Rect:
    from .geometry import text_size

    width, height = text_size(text or " ", element.font_size)
    align = element.align
    if align == "center":
        rect = Rect(element.rect.cx - width / 2.0, element.rect.y0, width, height)
    elif align == "right":
        rect = Rect(element.rect.x1 - width, element.rect.y0, width, height)
    else:
        rect = Rect(element.rect.x0, element.rect.y0, width, height)
    return rect


def _text_width(text: str, size: float) -> float:
    return max(len(text), 1) * size * 0.58


def _draw_panel_grid(
    sdk: Any, nodes: list[Any], panel: PanelLayout, theme: ThemeTokens
) -> None:
    plot = panel.plot_rect
    color = hex_alpha(theme.foreground, max(0.08, min(0.5, theme.grid_alpha * 1.2)))
    stroke = sdk.Stroke(color, 1.0)
    for tick in panel.x_axis.ticks:
        x = tick.position[0]
        nodes.append(
            sdk.SceneLine(
                f"grid-x-{panel.index}-{len(nodes)}",
                (x, plot.y0),
                (x, plot.y1),
                stroke,
                hit_id=None,
            )
        )
    for tick in panel.y_axis.ticks:
        y = tick.position[1]
        nodes.append(
            sdk.SceneLine(
                f"grid-y-{panel.index}-{len(nodes)}",
                (plot.x0, y),
                (plot.x1, y),
                stroke,
                hit_id=None,
            )
        )


def _draw_axes(
    sdk: Any, nodes: list[Any], panel: PanelLayout, theme: ThemeTokens
) -> None:
    plot = panel.plot_rect
    axis_color = theme.foreground
    spine_stroke = sdk.Stroke(axis_color, 1.2)

    if panel.x_axis.visible:
        axis = panel.x_axis
        ox = float(axis.meta.get("offset_x", 0.0) or 0.0)
        oy = float(axis.meta.get("offset_y", 0.0) or 0.0)
        nodes.append(
            sdk.SceneLine(
                f"spine-{axis.id}",
                (plot.x0 + ox, plot.y1 + oy),
                (plot.x1 + ox, plot.y1 + oy),
                spine_stroke,
                hit_id=axis.id,
            )
        )
        sign = _tick_sign(axis.tick_direction)
        for index, tick in enumerate(axis.ticks):
            _draw_tick(
                sdk,
                nodes,
                tick,
                axis,
                axis_rect=plot,
                orientation="x",
                sign=sign,
                theme=theme,
                suffix=f"{panel.index}-{index}",
                offset=(ox, oy),
            )
        for index, tick in enumerate(axis.minor_ticks):
            _draw_minor_tick(
                sdk,
                nodes,
                tick,
                axis,
                plot,
                orientation="x",
                sign=sign,
                suffix=f"{panel.index}-{index}",
                offset=(ox, oy),
            )

    if panel.y_axis.visible:
        axis = panel.y_axis
        ox = float(axis.meta.get("offset_x", 0.0) or 0.0)
        oy = float(axis.meta.get("offset_y", 0.0) or 0.0)
        nodes.append(
            sdk.SceneLine(
                f"spine-{axis.id}",
                (plot.x0 + ox, plot.y0 + oy),
                (plot.x0 + ox, plot.y1 + oy),
                spine_stroke,
                hit_id=axis.id,
            )
        )
        sign = _tick_sign(axis.tick_direction)
        for index, tick in enumerate(axis.ticks):
            _draw_tick(
                sdk,
                nodes,
                tick,
                axis,
                axis_rect=plot,
                orientation="y",
                sign=sign,
                theme=theme,
                suffix=f"{panel.index}-{index}",
                offset=(ox, oy),
            )
        for index, tick in enumerate(axis.minor_ticks):
            _draw_minor_tick(
                sdk,
                nodes,
                tick,
                axis,
                plot,
                orientation="y",
                sign=sign,
                suffix=f"{panel.index}-{index}",
                offset=(ox, oy),
            )

    if panel.y2_axis.visible:
        axis = panel.y2_axis
        ox = float(axis.meta.get("offset_x", 0.0) or 0.0)
        oy = float(axis.meta.get("offset_y", 0.0) or 0.0)
        nodes.append(
            sdk.SceneLine(
                f"spine-{axis.id}",
                (plot.x1 + ox, plot.y0 + oy),
                (plot.x1 + ox, plot.y1 + oy),
                spine_stroke,
                hit_id=axis.id,
            )
        )
        sign = -_tick_sign(axis.tick_direction)
        for index, tick in enumerate(axis.ticks):
            _draw_tick(
                sdk,
                nodes,
                tick,
                axis,
                axis_rect=plot,
                orientation="y2",
                sign=sign,
                theme=theme,
                suffix=f"{panel.index}-{index}",
                offset=(ox, oy),
            )

    # Axis labels are text elements.
    for key, text_key, axis in (
        ("x_label_rect", "x_label_text", panel.x_axis),
        ("y_label_rect", "y_label_text", panel.y_axis),
        ("y2_label_rect", "y2_label_text", panel.y2_axis),
    ):
        label_id = axis.label_id
        rect = panel.meta.get(key)
        text = panel.meta.get(text_key, "")
        if label_id and rect is not None and text:
            size = float(panel.meta.get("label_font_size", 12.0))
            nodes.append(
                _text_at(
                    sdk,
                    f"label-{label_id}",
                    text,
                    rect,
                    size=size,
                    color=theme.foreground,
                    align="center",
                    hit_id=label_id,
                )
            )


def _tick_sign(direction: str) -> float:
    if direction == "in":
        return -1.0
    if direction == "inout":
        return 0.5
    return 1.0


def _draw_tick(
    sdk: Any,
    nodes: list[Any],
    tick: Tick,
    axis: AxisLayout,
    *,
    axis_rect: Rect,
    orientation: str,
    sign: float,
    theme: ThemeTokens,
    suffix: str,
    offset: tuple[float, float] = (0.0, 0.0),
) -> None:
    length = float(axis.meta.get("tick_len", 6.0)) * sign
    x, y = tick.position
    x += offset[0]
    y += offset[1]
    if orientation == "x":
        nodes.append(
            sdk.SceneLine(
                f"tick-{axis.id}-{suffix}",
                (x, y),
                (x, y + length),
                sdk.Stroke(axis.color, 1.1),
                hit_id=axis.id,
            )
        )
        label_y = (
            y + max(8.0, length) + 2.0
            if sign >= 0
            else y - max(8.0, abs(length)) - tick.size * 1.2
        )
        nodes.append(
            sdk.SceneText(
                f"ticklabel-{axis.id}-{suffix}",
                float(x),
                float(label_y),
                tick.label,
                float(tick.size),
                tick.color,
                align="center",
                hit_id=axis.id,
            )
        )
    elif orientation == "y":
        nodes.append(
            sdk.SceneLine(
                f"tick-{axis.id}-{suffix}",
                (x, y),
                (x + length, y),
                sdk.Stroke(axis.color, 1.1),
                hit_id=axis.id,
            )
        )
        label_x = (
            x - max(8.0, abs(length)) - 4.0
            if sign >= 0
            else x + max(8.0, abs(length)) + 4.0
        )
        nodes.append(
            sdk.SceneText(
                f"ticklabel-{axis.id}-{suffix}",
                float(label_x),
                float(y - tick.size * 0.68),
                tick.label,
                float(tick.size),
                tick.color,
                align="right",
                hit_id=axis.id,
            )
        )
    else:
        nodes.append(
            sdk.SceneLine(
                f"tick-{axis.id}-{suffix}",
                (x, y),
                (x + length, y),
                sdk.Stroke(axis.color, 1.1),
                hit_id=axis.id,
            )
        )
        label_x = (
            x + max(8.0, abs(length)) + 4.0
            if sign >= 0
            else x - max(8.0, abs(length)) - 4.0
        )
        nodes.append(
            sdk.SceneText(
                f"ticklabel-{axis.id}-{suffix}",
                float(label_x),
                float(y - tick.size * 0.68),
                tick.label,
                float(tick.size),
                tick.color,
                align="left",
                hit_id=axis.id,
            )
        )


def _draw_minor_tick(
    sdk: Any,
    nodes: list[Any],
    tick: Tick,
    axis: AxisLayout,
    plot: Rect,
    *,
    orientation: str,
    sign: float,
    suffix: str,
    offset: tuple[float, float] = (0.0, 0.0),
) -> None:
    length = (float(axis.meta.get("tick_len", 6.0)) * 0.5) * sign
    x, y = tick.position
    x += offset[0]
    y += offset[1]
    if orientation == "x":
        nodes.append(
            sdk.SceneLine(
                f"minortick-{axis.id}-{suffix}",
                (x, y),
                (x, y + length),
                sdk.Stroke(tick.color, 0.8),
                hit_id=axis.id,
            )
        )
    else:
        nodes.append(
            sdk.SceneLine(
                f"minortick-{axis.id}-{suffix}",
                (x, y),
                (x + length, y),
                sdk.Stroke(tick.color, 0.8),
                hit_id=axis.id,
            )
        )


def _dashed_subpaths(
    points: list[tuple[float, float]], pattern: tuple[float, ...] | None
):
    """Split a polyline into dash subpaths; each subpath is a list of points."""
    if pattern is None:
        return [points] if points else []
    if len(points) < 2:
        return [points] if points else []
    result: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = [points[0]]
    pattern_index = 0
    remaining = pattern[0]
    drawing = True
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        dx, dy = x1 - x0, y1 - y0
        segment_length = math.hypot(dx, dy)
        if segment_length == 0:
            continue
        travelled = 0.0
        ux, uy = dx / segment_length, dy / segment_length
        while travelled < segment_length:
            step = min(remaining, segment_length - travelled)
            nx = x0 + ux * (travelled + step)
            ny = y0 + uy * (travelled + step)
            if drawing:
                current.append((nx, ny))
            travelled += step
            remaining -= step
            if remaining <= 1e-9:
                if drawing and len(current) >= 2:
                    result.append(current)
                current = [] if drawing else [(nx, ny)]
                drawing = not drawing
                pattern_index = (pattern_index + 1) % len(pattern)
                remaining = pattern[pattern_index]
                if drawing:
                    current = [(nx, ny)]
        if drawing and current:
            if (current[-1][0], current[-1][1]) != (x1, y1):
                current.append((x1, y1))
        elif drawing is False:
            # Start next dash from the exact segment end if needed.
            pass
    if drawing and len(current) >= 2:
        result.append(current)
    return result or ([points] if len(points) >= 2 else [])


def _path_from_subpaths(
    sdk: Any, node_id: str, subpaths, stroke, *, hit_id: str | None = None
):
    commands = []
    for points in subpaths:
        if len(points) < 2:
            continue
        commands.append(
            sdk.PathCommand("move_to", ((float(points[0][0]), float(points[0][1])),))
        )
        for px, py in points[1:]:
            commands.append(sdk.PathCommand("line_to", ((float(px), float(py)),)))
    if not commands:
        return None
    return sdk.ScenePath(node_id, commands, stroke=stroke, hit_id=hit_id)


def _line_style_pattern(style: str) -> tuple[float, ...] | None:
    return _DASH_PATTERNS.get(str(style or "solid"), _DASH_PATTERNS["dash"])


def _draw_series(
    sdk: Any,
    nodes: list[Any],
    series: SeriesLayout,
    panel: PanelLayout,
    theme: ThemeTokens,
    *,
    selection: str | None,
) -> None:
    if not series.points:
        return
    plot = panel.plot_rect
    selected = selection == series.id
    color = series.color or theme.palette[0]
    style = series.style
    if style in ("3d scatter", "3d surface"):
        nodes.append(
            sdk.SceneText(
                f"placeholder-{series.id}",
                float(plot.cx),
                float(plot.cy),
                f"{style} preview (GPUI 3D in M2)",
                13.0,
                theme.muted,
                align="center",
                hit_id=series.id,
            )
        )
        return

    if selected:
        halo = hex_alpha(theme.selection, 0.28)
        for sub in _dashed_subpaths(series.points, None):
            node = _path_from_subpaths(
                sdk,
                f"plot-halo-{series.id}-{len(nodes)}",
                [sub],
                sdk.Stroke(halo, max(4.0, series.line_width + 5.0)),
                hit_id=None,
            )
            if node is not None:
                nodes.append(node)

    line_style = str(series.line_style or "solid")
    if style in (
        "line",
        "line+symbol",
        "line_symbol",
        "errorbar",
        "error bar",
        "area",
        "step",
    ):
        points = series.points
        if style == "step":
            points = _step_points(points)
        if style == "area":
            baseline = map_scale(
                0.0,
                panel.y_axis.domain,
                (plot.y1, plot.y0),
                log=panel.y_axis.log and panel.y_axis.domain[0] > 0,
            )
            if not math.isfinite(baseline):
                baseline = plot.y1
            baseline = max(plot.y0, min(plot.y1, baseline))
            closed = (
                [(points[0][0], baseline), *points, (points[-1][0], baseline)]
                if len(points) >= 2
                else []
            )
            if len(closed) >= 3:
                commands = [sdk.PathCommand("move_to", (closed[0],))]
                commands.extend(
                    sdk.PathCommand("line_to", (point,)) for point in closed[1:-1]
                )
                commands.append(sdk.PathCommand("close", ()))
                nodes.append(
                    sdk.ScenePath(
                        f"area-{series.id}",
                        commands,
                        fill=hex_alpha(color, 0.22),
                        stroke=sdk.Stroke(color, max(1.0, series.line_width)),
                        hit_id=series.id,
                    )
                )
        for index, sub in enumerate(
            _dashed_subpaths(points, _line_style_pattern(line_style))
        ):
            node = _path_from_subpaths(
                sdk,
                f"plot-{series.id}-{index}",
                [sub],
                sdk.Stroke(color, max(1.0, series.line_width)),
                hit_id=series.id,
            )
            if node is not None:
                nodes.append(node)
        if style in ("line+symbol", "line_symbol", "errorbar", "error bar"):
            _draw_markers(sdk, nodes, series, color, hit_id=series.id)
    elif style == "scatter":
        _draw_markers(sdk, nodes, series, color, hit_id=series.id)
    elif style == "bar":
        _draw_bars(sdk, nodes, series, panel, color, hit_id=series.id)
    elif style == "color-mapped scatter":
        _draw_color_scatter(sdk, nodes, series, panel, color, hit_id=series.id)
    elif style in ("heatmap", "contour"):
        _draw_heatmap(sdk, nodes, series, panel, hit_id=series.id)
    else:
        for index, sub in enumerate(
            _dashed_subpaths(series.points, _line_style_pattern(line_style))
        ):
            node = _path_from_subpaths(
                sdk,
                f"plot-{series.id}-{index}",
                [sub],
                sdk.Stroke(color, max(1.0, series.line_width)),
                hit_id=series.id,
            )
            if node is not None:
                nodes.append(node)

    if style in ("errorbar", "error bar") and series.yerr is not None:
        _draw_errorbars(sdk, nodes, series, panel, color)


def _step_points(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for index, (x, y) in enumerate(points):
        if index == 0:
            result.append((x, y))
            continue
        _prev_x, prev_y = points[index - 1]
        result.append((x, prev_y))
        result.append((x, y))
    return result


def _marker_indices(count: int, *, limit: int = 260) -> np.ndarray:
    if count <= limit:
        return np.arange(count, dtype=int)
    stride = max(1, count // limit)
    indices = list(range(0, count, stride))
    if indices[-1] != count - 1:
        indices.append(count - 1)
    return np.asarray(indices, dtype=int)


def _draw_markers(
    sdk: Any,
    nodes: list[Any],
    series: SeriesLayout,
    color: str,
    *,
    hit_id: str | None,
) -> None:
    points = series.points
    if not points:
        return
    indices = _marker_indices(len(points), limit=260)
    size = max(2.5, float(series.marker_size))
    symbol = str(series.symbol or "o")
    for marker_index, point_index in enumerate(indices):
        x, y = points[point_index]
        node = _marker_node(
            sdk,
            f"marker-{series.id}-{marker_index}",
            x,
            y,
            size,
            symbol,
            color,
            hit_id,
        )
        if node is not None:
            nodes.append(node)


def _marker_node(
    sdk: Any,
    node_id: str,
    x: float,
    y: float,
    size: float,
    symbol: str,
    color: str,
    hit_id: str | None,
):
    stroke = sdk.Stroke(color, max(1.2, size * 0.25))
    if symbol in ("s", "square"):
        return sdk.SceneRect(
            node_id,
            float(x - size),
            float(y - size),
            float(size * 2),
            float(size * 2),
            fill=color,
            stroke=stroke,
            hit_id=hit_id,
        )
    if symbol in ("^", "triangle"):
        commands = [
            sdk.PathCommand("move_to", ((x, y - size * 1.2),)),
            sdk.PathCommand("line_to", ((x - size, y + size),)),
            sdk.PathCommand("line_to", ((x + size, y + size),)),
            sdk.PathCommand("close", ()),
        ]
        return sdk.ScenePath(
            node_id, commands, fill=color, stroke=stroke, hit_id=hit_id
        )
    if symbol in ("v",):
        commands = [
            sdk.PathCommand("move_to", ((x, y + size * 1.2),)),
            sdk.PathCommand("line_to", ((x - size, y - size),)),
            sdk.PathCommand("line_to", ((x + size, y - size),)),
            sdk.PathCommand("close", ()),
        ]
        return sdk.ScenePath(
            node_id, commands, fill=color, stroke=stroke, hit_id=hit_id
        )
    if symbol in ("d", "diamond"):
        commands = [
            sdk.PathCommand("move_to", ((x, y - size * 1.2),)),
            sdk.PathCommand("line_to", ((x + size, y),)),
            sdk.PathCommand("line_to", ((x, y + size * 1.2),)),
            sdk.PathCommand("line_to", ((x - size, y),)),
            sdk.PathCommand("close", ()),
        ]
        return sdk.ScenePath(
            node_id, commands, fill=color, stroke=stroke, hit_id=hit_id
        )
    if symbol in ("+", "x"):
        horizontal = symbol == "+"
        stroke_hit = sdk.Stroke(color, max(1.4, size * 0.35))
        if horizontal:
            return sdk.SceneGroup(
                node_id,
                [
                    sdk.SceneLine(
                        f"{node_id}-h",
                        (x - size, y),
                        (x + size, y),
                        stroke_hit,
                        hit_id=hit_id,
                    ),
                    sdk.SceneLine(
                        f"{node_id}-v",
                        (x, y - size),
                        (x, y + size),
                        stroke_hit,
                        hit_id=hit_id,
                    ),
                ],
                hit_id=hit_id,
            )
        return sdk.SceneGroup(
            node_id,
            [
                sdk.SceneLine(
                    f"{node_id}-a",
                    (x - size, y - size),
                    (x + size, y + size),
                    stroke_hit,
                    hit_id=hit_id,
                ),
                sdk.SceneLine(
                    f"{node_id}-b",
                    (x - size, y + size),
                    (x + size, y - size),
                    stroke_hit,
                    hit_id=hit_id,
                ),
            ],
            hit_id=hit_id,
        )
    return sdk.SceneCircle(
        node_id,
        float(x),
        float(y),
        float(size),
        fill=color,
        stroke=stroke,
        hit_id=hit_id,
    )


def _draw_bars(
    sdk: Any,
    nodes: list[Any],
    series: SeriesLayout,
    panel: PanelLayout,
    color: str,
    *,
    hit_id: str | None,
) -> None:
    points = series.points
    if not points:
        return
    plot = panel.plot_rect
    baseline = map_scale(
        0.0,
        panel.y_axis.domain,
        (plot.y1, plot.y0),
        log=False,
    )
    if not math.isfinite(baseline):
        baseline = plot.y1
    baseline = max(plot.y0, min(plot.y1, baseline))
    count = len(points)
    width = max(2.0, min(42.0, plot.width / max(1, count) * 0.72))
    indices = _marker_indices(count, limit=260)
    for bar_index, point_index in enumerate(indices):
        x, y = points[point_index]
        top = min(y, baseline)
        height = abs(baseline - y)
        nodes.append(
            sdk.SceneRect(
                f"bar-{series.id}-{bar_index}",
                float(x - width / 2.0),
                float(top),
                float(width),
                float(max(1.0, height)),
                fill=hex_alpha(color, 0.65),
                stroke=sdk.Stroke(color, 1.0),
                hit_id=hit_id,
            )
        )


def _viridis_color(fraction: float) -> str:
    # Compact approximation of viridis for colour-mapped scatter/heatmaps.
    stops = (
        (0.0, (68, 1, 84)),
        (0.25, (59, 82, 139)),
        (0.5, (33, 145, 140)),
        (0.75, (94, 201, 98)),
        (1.0, (253, 231, 37)),
    )
    fraction = max(0.0, min(1.0, float(fraction)))
    for (left_pos, left_rgb), (right_pos, right_rgb) in itertools.pairwise(stops):
        if fraction <= right_pos:
            span = right_pos - left_pos
            t = 0.0 if span == 0 else (fraction - left_pos) / span
            r, g, b = (
                round(a + (b_ - a) * t)
                for a, b_ in zip(left_rgb, right_rgb, strict=False)
            )
            return f"#{r:02x}{g:02x}{b:02x}"
    return "#fde725"


def _draw_color_scatter(
    sdk: Any,
    nodes: list[Any],
    series: SeriesLayout,
    panel: PanelLayout,
    color: str,
    *,
    hit_id: str | None,
) -> None:
    points = series.points
    if not points:
        return
    z = series.point_z if series.point_z is not None else series.z
    if z is not None and z.size:
        finite = z[np.isfinite(z)]
        low, high = (
            (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
        )
        span = high - low or 1.0
    else:
        low, high, span = 0.0, 1.0, 1.0
    indices = _marker_indices(len(points), limit=420)
    size = max(2.5, float(series.marker_size))
    for marker_index, point_index in enumerate(indices):
        x, y = points[point_index]
        fraction = 0.5
        if (
            z is not None
            and point_index < z.size
            and math.isfinite(float(z[point_index]))
        ):
            fraction = (float(z[point_index]) - low) / span
        fill = _viridis_color(fraction)
        nodes.append(
            sdk.SceneCircle(
                f"cscatter-{series.id}-{marker_index}",
                float(x),
                float(y),
                float(size),
                fill=fill,
                stroke=sdk.Stroke(hex_alpha("#000000", 0.25), 0.8),
                hit_id=hit_id,
            )
        )


def _draw_heatmap(
    sdk: Any,
    nodes: list[Any],
    series: SeriesLayout,
    panel: PanelLayout,
    *,
    hit_id: str | None,
) -> None:
    """Coarse GPU-friendly preview of heatmap/contour data."""
    points = series.points
    if not points:
        return
    z = series.point_z if series.point_z is not None else series.z
    if z is not None and z.size:
        finite = z[np.isfinite(z)]
        low, high = (
            (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
        )
        span = high - low or 1.0
    else:
        low, high, span = 0.0, 1.0, 1.0
    indices = _marker_indices(len(points), limit=900)
    size = max(
        3.0,
        min(16.0, panel.plot_rect.width / max(1, int(math.sqrt(len(points)))) * 0.55),
    )
    for marker_index, point_index in enumerate(indices):
        x, y = points[point_index]
        fraction = 0.5
        if (
            z is not None
            and point_index < z.size
            and math.isfinite(float(z[point_index]))
        ):
            fraction = (float(z[point_index]) - low) / span
        nodes.append(
            sdk.SceneRect(
                f"cell-{series.id}-{marker_index}",
                float(x - size / 2.0),
                float(y - size / 2.0),
                float(size),
                float(size),
                fill=_viridis_color(fraction),
                hit_id=hit_id,
            )
        )


def _draw_errorbars(
    sdk: Any,
    nodes: list[Any],
    series: SeriesLayout,
    panel: PanelLayout,
    color: str,
) -> None:
    if series.yerr is None or not series.points:
        return
    yerr = np.asarray(series.yerr, dtype=float)
    x_arr = np.asarray(series.x, dtype=float)
    y_arr = np.asarray(series.y_drawn, dtype=float)
    if x_arr.size == 0:
        return
    n = min(x_arr.size, y_arr.size, yerr.size)
    indices = _decimate_indices(n, 180)
    plot = panel.plot_rect
    domain_x = panel.x_axis.domain
    domain_y = panel.y2_axis.domain if series.y_axis == "right" else panel.y_axis.domain
    log_y = panel.y2_axis.log if series.y_axis == "right" else panel.y_axis.log
    stroke = sdk.Stroke(color, max(1.0, series.line_width * 0.75))
    for error_index, index in enumerate(indices):
        xv, yv, ev = x_arr[index], y_arr[index], yerr[index]
        if not (
            math.isfinite(float(xv))
            and math.isfinite(float(yv))
            and math.isfinite(float(ev))
        ):
            continue
        x = map_scale(float(xv), domain_x, (plot.x0, plot.x1), log=panel.x_axis.log)
        low_y = map_scale(float(yv - ev), domain_y, (plot.y1, plot.y0), log=log_y)
        high_y = map_scale(float(yv + ev), domain_y, (plot.y1, plot.y0), log=log_y)
        if not (math.isfinite(x) and math.isfinite(low_y) and math.isfinite(high_y)):
            continue
        nodes.append(
            sdk.SceneLine(
                f"error-{series.id}-{error_index}",
                (float(x), float(low_y)),
                (float(x), float(high_y)),
                stroke,
                hit_id=series.id,
            )
        )
        for cap_index, cap_y in enumerate((low_y, high_y)):
            nodes.append(
                sdk.SceneLine(
                    f"errorcap-{series.id}-{error_index}-{cap_index}",
                    (float(x - 3.5), float(cap_y)),
                    (float(x + 3.5), float(cap_y)),
                    stroke,
                    hit_id=series.id,
                )
            )


def _decimate_indices(count: int, limit: int) -> list[int]:
    if count <= limit:
        return list(range(count))
    step = max(1, count // limit)
    indices = list(range(0, count, step))
    if indices[-1] != count - 1:
        indices.append(count - 1)
    return indices


def _draw_reference_lines(
    sdk: Any,
    nodes: list[Any],
    layout: FigureLayout,
    panel: PanelLayout,
) -> None:
    plot = panel.plot_rect
    for _element_id, element in sorted(layout.elements.items()):
        if element.kind != "refline" or element.layer_index is None:
            continue
        owner_panel = layout.panel_for_layer(element.layer_index)
        if owner_panel is not None and owner_panel is not panel:
            continue
        meta = element.meta
        orientation = meta.get("orientation", "h")
        position = float(meta.get("position", 0.0))
        if orientation == "h":
            y = map_scale(
                position, panel.y_axis.domain, (plot.y1, plot.y0), log=panel.y_axis.log
            )
            if not math.isfinite(y):
                continue
            points = [(plot.x0, y), (plot.x1, y)]
        else:
            x = map_scale(
                position, panel.x_axis.domain, (plot.x0, plot.x1), log=panel.x_axis.log
            )
            if not math.isfinite(x):
                continue
            points = [(x, plot.y0), (x, plot.y1)]
        for index, sub in enumerate(_dashed_subpaths(points, _DASH_PATTERNS["dash"])):
            node = _path_from_subpaths(
                sdk,
                f"refline-{element.id}-{index}",
                [sub],
                sdk.Stroke(element.color, 1.5),
                hit_id=element.id,
            )
            if node is not None:
                nodes.append(node)
        if element.text:
            tx = plot.x0 + 6.0 if orientation == "h" else points[0][0] + 5.0
            ty = points[0][1] - 15.0 if orientation == "h" else plot.y0 + 6.0
            nodes.append(
                sdk.SceneText(
                    f"refline-label-{element.id}",
                    float(tx),
                    float(ty),
                    element.text,
                    10.5,
                    element.color,
                    hit_id=element.id,
                )
            )


def _draw_legend(
    sdk: Any,
    nodes: list[Any],
    element: Element,
    layout: FigureLayout,
) -> None:
    rect = element.rect
    nodes.append(
        sdk.SceneRect(
            f"legend-bg-{element.id}",
            float(rect.x),
            float(rect.y),
            float(rect.width),
            float(rect.height),
            fill=hex_alpha(layout.theme.background, 0.88),
            stroke=sdk.Stroke(hex_alpha(layout.theme.foreground, 0.18), 1.0),
            hit_id=element.id,
        )
    )
    font_size = element.font_size
    line_height = font_size * 1.45
    padding = 8.0
    swatch = 18.0
    entries = element.meta.get("series", [])
    for index, series_id in enumerate(entries):
        series = layout.series.get(series_id)
        if series is None:
            continue
        y = rect.y0 + padding + index * line_height + line_height * 0.5
        nodes.append(
            sdk.SceneLine(
                f"legend-swatch-{element.id}-{index}",
                (rect.x0 + padding, y),
                (rect.x0 + padding + swatch, y),
                sdk.Stroke(series.color, 2.0),
                hit_id=element.id,
            )
        )
        nodes.append(
            sdk.SceneCircle(
                f"legend-dot-{element.id}-{index}",
                rect.x0 + padding + swatch * 0.5,
                y,
                2.8,
                fill=series.color,
                hit_id=element.id,
            )
        )
        nodes.append(
            sdk.SceneText(
                f"legend-text-{element.id}-{index}",
                float(rect.x0 + padding + swatch + 8.0),
                float(rect.y0 + padding + index * line_height),
                series.legend or series.id,
                float(font_size),
                layout.theme.foreground,
                hit_id=element.id,
            )
        )


def _drawing_view(layout: FigureLayout) -> DataView | None:
    if not layout.panels:
        return None
    panel = layout.panels[0]
    return DataView(
        panel.plot_rect,
        panel.x_axis.domain,
        panel.y_axis.domain,
        panel.x_axis.log,
        panel.y_axis.log,
    )


def _ray_endpoint(
    start: tuple[float, float],
    through: tuple[float, float],
    plot: Rect,
) -> tuple[float, float]:
    x1, y1 = start
    x2, y2 = through
    dx, dy = x2 - x1, y2 - y1
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return through
    candidates: list[float] = []
    if abs(dx) > 1e-9:
        for bound in (plot.x0, plot.x1):
            t = (bound - x1) / dx
            if t > 1.0:
                candidates.append(t)
    if abs(dy) > 1e-9:
        for bound in (plot.y0, plot.y1):
            t = (bound - y1) / dy
            if t > 1.0:
                candidates.append(t)
    if not candidates:
        return through
    t = min(candidates)
    return (x1 + dx * t, y1 + dy * t)


def _draw_drawings(sdk: Any, nodes: list[Any], layout: FigureLayout) -> None:
    view = _drawing_view(layout)
    if view is None:
        return
    plot = view.plot_rect
    clip = sdk.Scene2DClip(
        float(plot.x), float(plot.y), float(plot.width), float(plot.height)
    )
    for shape in layout.drawings.values():
        if not shape.visible:
            continue
        hit_id = f"drawing:{shape.id}"
        stroke = sdk.Stroke(
            shape.color or layout.theme.accent, max(0.5, shape.line_width)
        )
        children: list[Any] = []
        if shape.kind in (ShapeKind.HLINE, ShapeKind.VLINE):
            x, y = view.to_view(shape.x1, shape.y1)
            if not (math.isfinite(x) and math.isfinite(y)):
                continue
            if shape.kind is ShapeKind.HLINE:
                children.append(
                    sdk.SceneLine(
                        f"drawing-{shape.id}-line",
                        (plot.x0, y),
                        (plot.x1, y),
                        stroke,
                        hit_id=hit_id,
                    )
                )
            else:
                children.append(
                    sdk.SceneLine(
                        f"drawing-{shape.id}-line",
                        (x, plot.y0),
                        (x, plot.y1),
                        stroke,
                        hit_id=hit_id,
                    )
                )
        elif shape.kind is ShapeKind.TEXT:
            x, y = view.to_view(shape.x1, shape.y1)
            if not (math.isfinite(x) and math.isfinite(y)):
                continue
            children.append(
                sdk.SceneText(
                    f"drawing-{shape.id}-text",
                    float(x),
                    float(y),
                    shape.text or " ",
                    max(1.0, shape.font_size),
                    shape.color or layout.theme.foreground,
                    hit_id=hit_id,
                )
            )
        else:
            x1, y1 = view.to_view(shape.x1, shape.y1)
            x2 = x1 if shape.x2 is None else shape.x2
            y2 = y1 if shape.y2 is None else shape.y2
            x2, y2 = view.to_view(x2, y2)
            if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
                continue
            if shape.kind is ShapeKind.RECTANGLE:
                left, right = min(x1, x2), max(x1, x2)
                top, bottom = min(y1, y2), max(y1, y2)
                fill = hex_alpha(shape.fill, 0.22) if shape.fill else None
                children.append(
                    sdk.SceneRect(
                        f"drawing-{shape.id}-rect",
                        float(left),
                        float(top),
                        float(max(1.0, right - left)),
                        float(max(1.0, bottom - top)),
                        fill=fill,
                        stroke=stroke,
                        hit_id=hit_id,
                    )
                )
            elif shape.kind is ShapeKind.ELLIPSE:
                left, right = min(x1, x2), max(x1, x2)
                top, bottom = min(y1, y2), max(y1, y2)
                cx, cy = (left + right) / 2.0, (top + bottom) / 2.0
                rx, ry = max(0.5, (right - left) / 2.0), max(0.5, (bottom - top) / 2.0)
                points = []
                for step in range(32):
                    angle = 2.0 * math.pi * step / 32.0
                    points.append(
                        (cx + rx * math.cos(angle), cy + ry * math.sin(angle))
                    )
                commands = [sdk.PathCommand("move_to", (points[0],))]
                commands.extend(sdk.PathCommand("line_to", (p,)) for p in points[1:])
                commands.append(sdk.PathCommand("close", ()))
                children.append(
                    sdk.ScenePath(
                        f"drawing-{shape.id}-ellipse",
                        commands,
                        fill=hex_alpha(shape.fill, 0.22) if shape.fill else None,
                        stroke=stroke,
                        hit_id=hit_id,
                    )
                )
            else:
                p2 = (x2, y2)
                if shape.kind is ShapeKind.RAY:
                    p2 = _ray_endpoint((x1, y1), (x2, y2), plot)
                children.append(
                    sdk.SceneLine(
                        f"drawing-{shape.id}-line",
                        (float(x1), float(y1)),
                        (float(p2[0]), float(p2[1])),
                        stroke,
                        hit_id=hit_id,
                    )
                )
                if shape.kind is ShapeKind.ARROW:
                    ex, ey = p2
                    vx, vy = ex - x1, ey - y1
                    length = math.hypot(vx, vy) or 1.0
                    ux, uy = vx / length, vy / length
                    head = max(8.0, shape.line_width * 4.0)
                    for sign, suffix in ((1.0, "a"), (-1.0, "b")):
                        hx = ex - ux * head + sign * -uy * head * 0.45
                        hy = ey - uy * head + sign * ux * head * 0.45
                        children.append(
                            sdk.SceneLine(
                                f"drawing-{shape.id}-head-{suffix}",
                                (float(ex), float(ey)),
                                (float(hx), float(hy)),
                                stroke,
                                hit_id=hit_id,
                            )
                        )
        if children:
            nodes.append(
                sdk.Scene2DGroup(
                    f"drawing-group-{shape.id}",
                    children,
                    clip=clip,
                    hit_id=None,
                )
            )


def _draw_selection(
    sdk: Any,
    nodes: list[Any],
    element: Element,
    *,
    selection_color: str,
    handle_fill: str,
    drawing_handles: dict[str, tuple[float, float]] | None = None,
) -> None:
    rect = element.rect.expanded(4.0)
    nodes.append(
        sdk.SceneRect(
            f"selection-frame-{element.id}",
            float(rect.x),
            float(rect.y),
            float(rect.width),
            float(rect.height),
            fill=None,
            stroke=sdk.Stroke(selection_color, 1.5),
            hit_id=None,
        )
    )
    if drawing_handles is not None:
        for name, (x, y) in drawing_handles.items():
            if not (math.isfinite(x) and math.isfinite(y)):
                continue
            nodes.append(
                sdk.SceneRect(
                    f"handle-{name}-{element.id}",
                    float(x - 4.5),
                    float(y - 4.5),
                    9.0,
                    9.0,
                    fill=handle_fill,
                    stroke=sdk.Stroke(selection_color, 1.5),
                    hit_id=f"handle:{name}",
                )
            )
        return
    if element.kind not in _SELECTION_KINDS:
        return
    for name, (x, y) in handle_positions(rect).items():
        nodes.append(
            sdk.SceneRect(
                f"handle-{name}-{element.id}",
                float(x - 4.0),
                float(y - 4.0),
                8.0,
                8.0,
                fill=handle_fill,
                stroke=sdk.Stroke(selection_color, 1.5),
                hit_id=f"handle:{name}",
            )
        )


def _draw_crosshair(
    sdk: Any,
    nodes: list[Any],
    crosshair: Crosshair,
    layout: FigureLayout,
) -> None:
    panel = next(
        (p for p in layout.panels if p.index == crosshair.panel_index),
        None,
    )
    if panel is None:
        return
    plot = panel.plot_rect
    theme = layout.theme
    guide_color = hex_alpha(theme.foreground, 0.38)
    pattern = (3.0, 4.0)
    for suffix, points in (
        ("v", [(crosshair.x, plot.y0), (crosshair.x, plot.y1)]),
        ("h", [(plot.x0, crosshair.y), (plot.x1, crosshair.y)]),
    ):
        for index, sub in enumerate(_dashed_subpaths(points, pattern)):
            node = _path_from_subpaths(
                sdk,
                f"crosshair-{suffix}-{index}",
                [sub],
                sdk.Stroke(guide_color, 1.0),
                hit_id=None,
            )
            if node is not None:
                nodes.append(node)
    badge_fill = hex_alpha("#111827", 0.94)
    badge_text = "#f8fafc"
    x_width = max(46.0, len(crosshair.x_label) * 6.4 + 14.0)
    x_height = 17.0
    x_rect = Rect(
        clamp(crosshair.x - x_width / 2.0, plot.x0 + 2.0, plot.x1 - x_width - 2.0),
        plot.y1 - x_height - 6.0,
        x_width,
        x_height,
    )
    nodes.append(
        sdk.SceneRoundedRect(
            "crosshair-badge-x",
            float(x_rect.x),
            float(x_rect.y),
            float(x_rect.width),
            float(x_rect.height),
            fill=badge_fill,
            stroke=sdk.Stroke(hex_alpha(theme.accent, 0.85), 1.0),
            radius=4.0,
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneText(
            "crosshair-badge-x-text",
            float(x_rect.cx),
            float(x_rect.y + 2.0),
            crosshair.x_label,
            10.5,
            badge_text,
            align="center",
            hit_id=None,
        )
    )
    y_width = max(44.0, len(crosshair.y_label) * 6.4 + 14.0)
    y_height = 17.0
    y_rect = Rect(
        plot.x0 + 6.0,
        clamp(crosshair.y - y_height / 2.0, plot.y0 + 2.0, plot.y1 - y_height - 2.0),
        y_width,
        y_height,
    )
    nodes.append(
        sdk.SceneRoundedRect(
            "crosshair-badge-y",
            float(y_rect.x),
            float(y_rect.y),
            float(y_rect.width),
            float(y_rect.height),
            fill=badge_fill,
            stroke=sdk.Stroke(hex_alpha(theme.accent, 0.85), 1.0),
            radius=4.0,
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneText(
            "crosshair-badge-y-text",
            float(y_rect.cx),
            float(y_rect.y + 2.0),
            crosshair.y_label,
            10.5,
            badge_text,
            align="center",
            hit_id=None,
        )
    )


def _draw_hover(
    sdk: Any, nodes: list[Any], hover: HoverInfo, layout: FigureLayout
) -> None:
    raw = hover.raw_y if hover.raw_y is not None else hover.y
    lines = [
        f"{hover.legend or 'Series'}",
        f"x = {format_tick(hover.x)}   y = {format_tick(float(raw))}",
    ]
    if hover.row is not None:
        lines.append(f"row {hover.row + 1}")
    width = max(len(line) for line in lines) * 10.5 * 0.58 + 18.0
    height = len(lines) * 16.0 + 12.0
    x = min(
        max(hover.screen_x + 16.0, layout.page_rect.x0), layout.page_rect.x1 - width
    )
    y = min(
        max(hover.screen_y - height - 14.0, layout.page_rect.y0),
        layout.page_rect.y1 - height,
    )
    nodes.append(
        sdk.SceneLine(
            "hover-leader",
            (hover.screen_x, hover.screen_y),
            (x + width / 2.0, y + height),
            sdk.Stroke(hex_alpha(layout.theme.accent, 0.6), 1.0),
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneCircle(
            "hover-point",
            float(hover.screen_x),
            float(hover.screen_y),
            4.5,
            fill=None,
            stroke=sdk.Stroke(layout.theme.accent, 2.0),
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneRoundedRect(
            "hover-box",
            float(x),
            float(y),
            float(width),
            float(height),
            fill=hex_alpha("#111827", 0.92),
            stroke=sdk.Stroke(hex_alpha(layout.theme.accent, 0.8), 1.0),
            radius=6.0,
            hit_id=None,
        )
    )
    for index, line in enumerate(lines):
        nodes.append(
            sdk.SceneText(
                f"hover-text-{index}",
                float(x + 9.0),
                float(y + 7.0 + index * 16.0),
                line,
                10.5,
                "#f8fafc" if index == 0 else "#cbd5e1",
                hit_id=None,
            )
        )


def build_scene(
    layout: FigureLayout,
    *,
    revision: int = 1,
    hover: HoverInfo | None = None,
    crosshair: Crosshair | None = None,
    editing: dict[str, Any] | None = None,
    selection: str | None = None,
) -> Any:
    """Build a validated ``Scene2D`` for ``layout``.

    The scene is clipped to its declared width/height; every node has a stable
    unique ID so the app can send revision-checked Scene2DPatches while dragging.
    """
    sdk = _sdk()
    selection = selection if selection is not None else layout.selection
    scene_width = max(1.0, float(layout.width))
    scene_height = max(1.0, float(layout.height))
    theme = layout.theme
    nodes: list[Any] = []

    # Workspace + page/artboard.
    nodes.append(
        sdk.SceneRect(
            "canvas-workspace",
            0.0,
            0.0,
            scene_width,
            scene_height,
            fill=theme.workspace,
            hit_id="workspace",
        )
    )
    page = layout.page_rect
    nodes.append(
        sdk.SceneRect(
            "page-shadow",
            page.x + 4.0,
            page.y + 4.0,
            page.width,
            page.height,
            fill=hex_alpha("#000000", 0.28),
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneRect(
            "page",
            page.x,
            page.y,
            page.width,
            page.height,
            fill=theme.background,
            stroke=sdk.Stroke(hex_alpha(theme.foreground, 0.12), 1.0),
            hit_id="page",
        )
    )

    for panel in layout.panels:
        if panel.grid_visible:
            _draw_panel_grid(sdk, nodes, panel, theme)
        _draw_axes(sdk, nodes, panel, theme)
        _draw_reference_lines(sdk, nodes, layout, panel)
        plot_clip = sdk.Scene2DClip(
            float(panel.plot_rect.x),
            float(panel.plot_rect.y),
            float(panel.plot_rect.width),
            float(panel.plot_rect.height),
        )
        for series in panel.series:
            start = len(nodes)
            _draw_series(
                sdk,
                nodes,
                series,
                panel,
                theme,
                selection=selection,
            )
            children = nodes[start:]
            if not children:
                continue
            del nodes[start:]
            nodes.append(
                sdk.Scene2DGroup(
                    f"series-clip-{series.id}",
                    children,
                    clip=plot_clip,
                    hit_id=None,
                )
            )
        if panel.legend is not None:
            _draw_legend(sdk, nodes, panel.legend, layout)

    # Title, annotations, and all text-like elements.
    drawn_text: set[str] = set()
    for panel in layout.panels:
        for key, axis in (
            ("x_label_rect", panel.x_axis),
            ("y_label_rect", panel.y_axis),
            ("y2_label_rect", panel.y2_axis),
        ):
            if axis.label_id and panel.meta.get(key) is not None:
                drawn_text.add(axis.label_id)
    title = layout.elements.get("title")
    if title is not None:
        _draw_text_element(sdk, nodes, title, editing=editing, selection=selection)
        drawn_text.add(title.id)

    for element_id, element in layout.elements.items():
        if element.kind == "annotation":
            _draw_text_element(
                sdk, nodes, element, editing=editing, selection=selection
            )
            drawn_text.add(element_id)

    # Any label elements from layout.elements that weren't drawn as part of a panel.
    for element_id, element in layout.elements.items():
        if element.kind == "label" and element_id not in drawn_text:
            _draw_text_element(
                sdk, nodes, element, editing=editing, selection=selection
            )
        elif element.kind == "legend" and not any(
            panel.legend is not None and panel.legend.id == element_id
            for panel in layout.panels
        ):
            # Already drawn above from panel.legend; fallback if detached.
            _draw_legend(sdk, nodes, element, layout)

    # Data-anchored drawing tools sit above series/labels, below selection.
    _draw_drawings(sdk, nodes, layout)
    # Crosshair guides sit above the data, below selection chrome and hover.
    if crosshair is not None and layout.hover_enabled:
        _draw_crosshair(sdk, nodes, crosshair, layout)
    # Selection chrome and hover readout are drawn last.
    selected_element = layout.elements.get(selection) if selection else None
    if selected_element is not None:
        display_element = selected_element
        if (
            editing
            and editing.get("id") == selected_element.id
            and selected_element.kind in _SELECTION_KINDS
        ):
            rect = _editable_rect(selected_element, str(editing.get("text", "")))
            display_element = Element(
                id=selected_element.id,
                kind=selected_element.kind,
                rect=rect,
                text=selected_element.text,
                font_size=selected_element.font_size,
                color=selected_element.color,
                align=selected_element.align,
                layer_index=selected_element.layer_index,
                editable=selected_element.editable,
                resizable=selected_element.resizable,
                meta=selected_element.meta,
            )
        drawing_handles = None
        if display_element.kind == "drawing":
            shape_id = display_element.meta.get("shape_id")
            shape = layout.drawings.get(shape_id) if shape_id else None
            view = _drawing_view(layout)
            if shape is not None and view is not None:
                drawing_handles = shape.handles(view)
        _draw_selection(
            sdk,
            nodes,
            display_element,
            selection_color=theme.selection,
            handle_fill=theme.handle_fill,
            drawing_handles=drawing_handles,
        )
    if hover is not None and layout.hover_enabled:
        _draw_hover(sdk, nodes, hover, layout)

    # Deduplicate IDs defensively; Scene2D rejects duplicates.
    seen: set[str] = set()
    unique_nodes = []
    for node in nodes:
        node_id = getattr(node, "id", None)
        if node_id is None:
            continue
        if node_id in seen:
            node_id = f"{node_id}-{len(unique_nodes)}"
            node = _with_id(node, node_id)
        seen.add(node_id)
        unique_nodes.append(node)

    return sdk.Scene2D(
        "graph-scene",
        scene_width,
        scene_height,
        unique_nodes,
        input=sdk.Scene2DInputConfig(
            pointer=True,
            continuous=True,
            capture=True,
            keyboard=True,
        ),
        revision=max(1, int(revision)),
        background=theme.workspace,
    )


def _with_id(node: Any, new_id: str) -> Any:
    from dataclasses import replace

    return replace(node, id=new_id)


__all__ = ["Crosshair", "HoverInfo", "build_scene", "handle_positions", "hex_alpha"]
