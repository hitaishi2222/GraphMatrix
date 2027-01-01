"""Pure-Python layout for the GPUI WYSIWYG figure canvas.

`compute_layout` resolves a `Graph` against its `Project` and produces every
screen-space rectangle, tick, label, polyline and hit target the GPUI scene
builder needs. Nothing here imports GPUI or Qt, so layout invariants and
drag/resize geometry are unit-testable headlessly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from graphmatrix.core.bands import (
    band_baselines,
    layer_band_transform,
)
from graphmatrix.core.model import (
    AxisScale,
    Graph,
    GraphType,
    Layer,
    PlotSpec,
    PlotStyle,
    Project,
    ReferenceLine,
    is_3d_style,
)
from graphmatrix.core.plot_themes import resolve_theme
from graphmatrix.core.plotting import auto_axis_labels, resolve_plot

from .chart_ux import DataView, DrawingShape, ShapeKind, m4_indices
from .design import LIGHT, PAPER, SERIES_PALETTE, colors_for, is_light_theme
from .geometry import (
    Rect,
    finite_range,
    format_tick,
    map_scale,
    minor_ticks,
    nice_ticks,
    text_size,
)

DEFAULT_WIDTH = 1120.0
DEFAULT_HEIGHT = 740.0
PAGE_MARGIN = 28.0
PLOT_LEFT_INSET = 64.0
PLOT_RIGHT_INSET = 22.0
PLOT_TOP_INSET = 20.0
PLOT_BOTTOM_INSET = 44.0


@dataclass(frozen=True)
class ThemeTokens:
    """Colours the canvas needs, derived from the shared theme tables."""

    background: str
    foreground: str
    grid_alpha: float
    accent: str
    panel_background: str
    muted: str
    border: str
    selection: str
    handle_fill: str
    shadow: str
    workspace: str
    palette: tuple[str, ...] = SERIES_PALETTE

    @classmethod
    def resolve(
        cls,
        graph: Graph,
        app_theme: str = "classic-dark",
        accent: str | None = None,
        selection: str | None = None,
    ) -> ThemeTokens:
        plot_theme = str(getattr(graph, "plot_theme", "") or "")
        light = is_light_theme(app_theme)
        # Photon accent follows the chrome appearance; the workspace is a
        # blueprint grid (dark navy or pale blue-grey for light app themes).
        tokens = colors_for(app_theme)
        photon = tokens["accent.photon"]
        workspace = LIGHT["canvas.grid"] if light else PAPER["blueprint.grid"]
        resolved_accent = accent if accent else photon
        resolved_selection = selection if selection else photon

        if not plot_theme:
            # Default: a publication paper page floating on a blueprint
            # workspace.  The figure itself always stays paper/ink, while
            # selection chrome and series colours use the design system.
            background = PAPER["paper"]
            foreground = PAPER["ink"]
            grid_alpha = 0.12
            muted = PAPER["ink.secondary"]
            border = PAPER["paper.grid"]
            handle_fill = PAPER["paper"]
        else:
            # An explicit plot theme still controls the page colours, but
            # workspace, selection chrome and palette remain design tokens.
            background, foreground, grid_alpha = resolve_theme(plot_theme, app_theme)
            muted = _mute(foreground, background, 0.55)
            border = _mute(foreground, background, 0.25)
            handle_fill = background
        return cls(
            background=background,
            foreground=foreground,
            grid_alpha=grid_alpha,
            accent=resolved_accent,
            panel_background=background,
            muted=muted,
            border=border,
            selection=resolved_selection,
            handle_fill=handle_fill,
            shadow="#00000040",
            workspace=workspace,
            palette=SERIES_PALETTE,
        )


def _parse_hex(color: str) -> tuple[int, int, int] | None:
    text = (color or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError:
        return None


def _shade(color: str, factor: float) -> str:
    rgb = _parse_hex(color)
    if rgb is None:
        return color
    r, g, b = (max(0, min(255, round(channel * factor))) for channel in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _mute(foreground: str, background: str, amount: float) -> str:
    fg = _parse_hex(foreground)
    bg = _parse_hex(background)
    if fg is None or bg is None:
        return foreground
    amount = max(0.0, min(1.0, amount))
    r, g, b = (
        round(f * (1 - amount) + b_ * amount) for f, b_ in zip(fg, bg, strict=False)
    )
    return f"#{r:02x}{g:02x}{b:02x}"


def _fmt(value: float) -> str:
    return format_tick(value, digits=4)


@dataclass
class Element:
    """A selectable object on the canvas."""

    id: str
    kind: str
    rect: Rect
    text: str = ""
    font_size: float = 12.0
    color: str = "#000000"
    align: str = "left"
    layer_index: int | None = None
    plot_index: int | None = None
    annotation_index: int | None = None
    ref_index: int | None = None
    editable: bool = False
    resizable: bool = True
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def selection_id(self) -> str:
        return self.id


@dataclass
class Tick:
    value: float
    position: tuple[float, float]
    label: str
    size: float = 11.0
    color: str = "#000000"
    align: str = "center"


@dataclass
class AxisLayout:
    id: str
    orientation: str  # "x" | "y" | "y2"
    layer_index: int
    rect: Rect
    domain: tuple[float, float]
    log: bool = False
    visible: bool = True
    ticks: list[Tick] = field(default_factory=list)
    minor_ticks: list[Tick] = field(default_factory=list)
    tick_direction: str = "out"
    color: str = "#000000"
    line_width: float = 1.2
    show_labels: bool = True
    label_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SeriesLayout:
    id: str
    layer_index: int
    plot_index: int
    spec: PlotSpec | None
    style: str = "line+symbol"
    color: str = "#1f77b4"
    line_style: str = "solid"
    line_width: float = 2.0
    symbol: str = "o"
    symbol_size: float = 7.0
    legend: str = ""
    y_axis: str = "left"
    marker_size: float = 6.0
    x: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    y_drawn: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    y_raw: np.ndarray | None = None
    yerr: np.ndarray | None = None
    xerr: np.ndarray | None = None
    z: np.ndarray | None = None
    panel_index: int = 0
    points: list[tuple[float, float]] = field(default_factory=list)
    point_x: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    point_y: np.ndarray = field(default_factory=lambda: np.array([], dtype=float))
    point_y_raw: np.ndarray | None = None
    point_rows: np.ndarray = field(default_factory=lambda: np.array([], dtype=int))
    point_z: np.ndarray | None = None
    rows: np.ndarray = field(default_factory=lambda: np.array([], dtype=int))
    visible: bool = True
    bbox: Rect | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def nearest(
        self, x: float, y: float, *, radius: float = 26.0
    ) -> tuple[int, float, float] | None:
        """Nearest plotted point to ``(x, y)`` within ``radius`` screen px."""
        best: tuple[int, float, float] | None = None
        best_dist = radius * radius
        for index, (px, py) in enumerate(self.points):
            if not (math.isfinite(px) and math.isfinite(py)):
                continue
            dist = (px - x) ** 2 + (py - y) ** 2
            if dist <= best_dist:
                best_dist = dist
                best = (index, px, py)
        return best


@dataclass
class PanelLayout:
    index: int
    layer_index: int
    rect: Rect
    plot_rect: Rect
    x_axis: AxisLayout
    y_axis: AxisLayout
    y2_axis: AxisLayout
    series: list[SeriesLayout] = field(default_factory=list)
    legend: Element | None = None
    grid_visible: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def elements(self) -> dict[str, Element]:
        result: dict[str, Element] = {}
        for axis in (self.x_axis, self.y_axis, self.y2_axis):
            if axis.visible:
                result[axis.id] = Element(
                    id=axis.id,
                    kind="axis",
                    rect=axis.rect,
                    color=axis.color,
                    layer_index=axis.layer_index,
                    meta={"orientation": axis.orientation},
                )
        if self.x_axis.label_id:
            result[self.x_axis.label_id] = Element(
                id=self.x_axis.label_id,
                kind="label",
                rect=self.meta["x_label_rect"],
                text=self.meta.get("x_label_text", ""),
                font_size=self.meta.get("label_font_size", 12.0),
                color=self.meta.get("x_label_color", "#000"),
                align="center",
                layer_index=self.layer_index,
                editable=True,
                meta={"axis": "x"},
            )
        if self.y_axis.label_id:
            result[self.y_axis.label_id] = Element(
                id=self.y_axis.label_id,
                kind="label",
                rect=self.meta["y_label_rect"],
                text=self.meta.get("y_label_text", ""),
                font_size=self.meta.get("label_font_size", 12.0),
                color=self.meta.get("y_label_color", "#000"),
                align="center",
                layer_index=self.layer_index,
                editable=True,
                meta={"axis": "y"},
            )
        if self.y2_axis.label_id:
            result[self.y2_axis.label_id] = Element(
                id=self.y2_axis.label_id,
                kind="label",
                rect=self.meta["y2_label_rect"],
                text=self.meta.get("y2_label_text", ""),
                font_size=self.meta.get("label_font_size", 12.0),
                color=self.meta.get("y2_label_color", "#000"),
                align="center",
                layer_index=self.layer_index,
                editable=True,
                meta={"axis": "y2"},
            )
        if self.legend is not None:
            result[self.legend.id] = self.legend
        for series in self.series:
            if series.bbox is not None and series.visible:
                result[series.id] = Element(
                    id=series.id,
                    kind="plot",
                    rect=series.bbox,
                    text=series.legend,
                    color=series.color,
                    layer_index=series.layer_index,
                    plot_index=series.plot_index,
                    meta={"style": series.style},
                )
        return result


@dataclass
class FigureLayout:
    graph: Graph
    project: Project
    width: float
    height: float
    page_rect: Rect
    theme: ThemeTokens
    panels: list[PanelLayout]
    elements: dict[str, Element]
    series: dict[str, SeriesLayout]
    selection: str | None = None
    zoom: float = 1.0
    pan: tuple[float, float] = (0.0, 0.0)
    show_grid: bool = False
    hover_enabled: bool = True
    drawings: dict[str, DrawingShape] = field(default_factory=dict)

    def element(self, element_id: str) -> Element | None:
        return self.elements.get(element_id)

    def panel_for_layer(self, layer_index: int) -> PanelLayout | None:
        for panel in self.panels:
            if panel.layer_index == layer_index:
                return panel
            for series in panel.series:
                if series.layer_index == layer_index:
                    return panel
        return None

    def panel_for_plot(self, layer_index: int, plot_index: int) -> PanelLayout | None:
        for panel in self.panels:
            for series in panel.series:
                if (
                    series.layer_index == layer_index
                    and series.plot_index == plot_index
                ):
                    return panel
        return None

    def annotation_rect(self, annotation, panel: PanelLayout | None = None) -> Rect:
        panel = panel or (self.panels[0] if self.panels else None)
        if panel is None:
            return Rect(self.page_rect.cx, self.page_rect.cy, 10, 10)
        x = panel.plot_rect.x0 + float(annotation.x) * panel.plot_rect.width
        y = panel.plot_rect.y0 + (1.0 - float(annotation.y)) * panel.plot_rect.height
        w, h = text_size(annotation.text or " ", float(annotation.size))
        return Rect(x, y, w, h)


def _wysiwyg_overrides(graph: Graph) -> dict[str, dict[str, Any]]:
    layout = getattr(graph, "layout", None)
    if not isinstance(layout, dict):
        return {}
    overrides = layout.get("wysiwyg")
    if not isinstance(overrides, dict):
        return {}
    return {
        str(key): dict(value)
        for key, value in overrides.items()
        if isinstance(value, dict)
    }


def override_for(graph: Graph, element_id: str) -> dict[str, Any]:
    return dict(_wysiwyg_overrides(graph).get(element_id, {}))


def _apply_offset(
    rect: Rect,
    override: dict[str, Any],
    page: Rect,
    *,
    anchor: str = "center",
) -> Rect:
    dx = float(override.get("dx", 0.0) or 0.0) * page.width
    dy = float(override.get("dy", 0.0) or 0.0) * page.height
    if not dx and not dy:
        return rect
    return rect.moved(dx, dy)


def _element_with_override(
    element: Element,
    override: dict[str, Any],
    page: Rect,
) -> Element:
    rect = _apply_offset(element.rect, override, page)
    size = override.get("size")
    if size is not None:
        try:
            new_size = max(4.0, float(size))
        except (TypeError, ValueError):
            new_size = element.font_size
    else:
        new_size = element.font_size
    if new_size != element.font_size and element.text:
        width, height = text_size(element.text, new_size)
        # Keep the same anchor (centre of the current rect) when resizing.
        rect = Rect(rect.cx - width / 2.0, rect.cy - height / 2.0, width, height)
    return Element(
        id=element.id,
        kind=element.kind,
        rect=rect,
        text=element.text,
        font_size=new_size,
        color=element.color,
        align=element.align,
        layer_index=element.layer_index,
        plot_index=element.plot_index,
        annotation_index=element.annotation_index,
        ref_index=element.ref_index,
        editable=element.editable,
        resizable=element.resizable,
        meta=dict(element.meta),
    )


def _panel_grid(graph: Graph) -> tuple[int, int, bool]:
    """Return ``(rows, cols, stack_line)`` matching the existing canvas."""
    try:
        gtype = GraphType(getattr(graph, "graph_type", GraphType.SIMPLE.value))
    except ValueError:
        gtype = GraphType.SIMPLE
    if gtype == GraphType.STACK_LINE:
        return 1, 1, True
    if gtype == GraphType.STACK:
        return max(1, len(graph.layers)), 1, False
    if gtype == GraphType.X_TWIN:
        return 1, max(1, len(graph.layers)), False
    if gtype == GraphType.GRID:
        return (
            max(1, int(getattr(graph, "layout_rows", 1) or 1)),
            max(1, int(getattr(graph, "layout_cols", 1) or 1)),
            False,
        )
    return 1, 1, False


def _panel_slot_count(
    graph: Graph, gtype: GraphType, rows: int, cols: int, stack_line: bool
) -> int:
    if stack_line:
        return 1
    if gtype == GraphType.GRID:
        return max(1, rows * cols)
    if gtype in (GraphType.STACK, GraphType.X_TWIN):
        return max(1, rows * cols)
    return 1


def _apply_axis_offset(axis: AxisLayout, override: dict[str, Any], page: Rect) -> None:
    try:
        dx = float(override.get("dx", 0.0) or 0.0) * page.width
        dy = float(override.get("dy", 0.0) or 0.0) * page.height
    except (TypeError, ValueError):
        return
    if not dx and not dy:
        return
    axis.meta["offset_x"] = dx
    axis.meta["offset_y"] = dy
    axis.rect = axis.rect.moved(dx, dy)


def _layer_transform_data(
    graph: Graph,
    project: Project,
    *,
    stack_line: bool,
) -> tuple[
    dict[int, Any],
    dict[int, float],
    dict[int, float],
    list[dict[int, list[tuple[PlotSpec, Any]]]],
]:
    """Resolve every layer's data and the band/normalised transforms."""
    layer_data: list[dict[int, list[tuple[PlotSpec, Any]]]] = []
    for each in graph.layers:
        resolved: list[tuple[PlotSpec, Any]] = []
        for spec in each.plots:
            data = resolve_plot(project, spec)
            if data is not None:
                resolved.append((spec, data))
        layer_data.append({id(each): resolved})

    transforms: dict[int, Any] = {}
    error_factors: dict[int, float] = {}
    band_bases: dict[int, float] = {}
    heights: list[float] = []
    if stack_line:
        for layer in graph.layers:
            values = _layer_values(
                layer_data[graph.layers.index(layer)].get(id(layer), [])
            )
            transform, height, factor = layer_band_transform(
                values,
                mode=str(getattr(layer, "y_mode", "absolute") or "absolute"),
                log=AxisScale(layer.y_scale) == AxisScale.LOG,
            )
            transforms[id(layer)] = transform
            error_factors[id(layer)] = factor
            heights.append(height)
        pitch = float(getattr(graph, "stack_offset", 1.2) or 1.2)
        for layer, base in zip(
            graph.layers, band_baselines(heights, pitch), strict=False
        ):
            band_bases[id(layer)] = base
    else:
        for layer in graph.layers:
            if str(getattr(layer, "y_mode", "absolute") or "absolute") != "normalized":
                continue
            if AxisScale(layer.y_scale) == AxisScale.LOG:
                continue
            values = _layer_values(
                layer_data[graph.layers.index(layer)].get(id(layer), [])
            )
            transform, _height, factor = layer_band_transform(
                values, mode="normalized", log=False
            )
            transforms[id(layer)] = transform
            error_factors[id(layer)] = factor
    return transforms, error_factors, band_bases, layer_data


def _layer_values(resolved: list[tuple[PlotSpec, Any]]) -> np.ndarray:
    arrays = [np.asarray(data.y, dtype=float) for _spec, data in resolved]
    if not arrays:
        return np.array([], dtype=float)
    return np.concatenate(arrays)


def _drawn_xy(
    graph: Graph,
    layer: Layer,
    spec: PlotSpec,
    data: Any,
    *,
    transforms: dict[int, Any],
    error_factors: dict[int, float],
    band_bases: dict[int, float],
    stack_line: bool,
    panel_index: int,
    gtype: GraphType,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]:
    raw = np.asarray(data.y, dtype=float)
    transform = transforms.get(id(layer))
    y = np.asarray(transform(raw), dtype=float) if transform is not None else raw
    offset_panels = gtype in (GraphType.STACK, GraphType.X_TWIN)
    if offset_panels and panel_index:
        y = y + panel_index * float(getattr(graph, "y_delta", 0.0) or 0.0)
    if stack_line:
        y = y + band_bases.get(id(layer), 0.0)
    yerr = data.yerr
    factor = error_factors.get(id(layer), 1.0)
    if yerr is not None and factor != 1.0:
        yerr = np.asarray(yerr, dtype=float) * factor
    return np.asarray(data.x, dtype=float), y, yerr, data.xerr


def _decimate_indices(count: int, limit: int) -> np.ndarray:
    if count <= limit or limit <= 0:
        return np.arange(count, dtype=int)
    indices = np.linspace(0, count - 1, limit).astype(int)
    return np.unique(indices)


def _m4_decimate(
    x_arr: np.ndarray,
    y_arr: np.ndarray,
    *,
    x_range: tuple[float, float],
    columns: int,
    max_points: int,
) -> np.ndarray:
    """Select source indices with pixel-column min/max decimation (M4)."""
    n = min(x_arr.size, y_arr.size)
    if n <= 0:
        return np.array([], dtype=int)
    indices = m4_indices(
        x_arr[:n],
        y_arr[:n],
        x_range=x_range,
        columns=max(8, int(columns)),
    )
    if not indices:
        return np.array([], dtype=int)
    if len(indices) > max_points:
        positions = np.linspace(0, len(indices) - 1, max_points).astype(int)
        indices = [indices[int(position)] for position in positions]
    return np.asarray(indices, dtype=int)


def _compute_panel_points(
    series: SeriesLayout,
    panel: PanelLayout,
    *,
    decimate: int,
) -> None:
    x_arr = np.asarray(series.x, dtype=float)
    y_arr = np.asarray(series.y_drawn, dtype=float)
    if x_arr.size == 0 or y_arr.size == 0:
        series.points = []
        series.point_x = np.array([], dtype=float)
        series.point_y = np.array([], dtype=float)
        series.point_y_raw = None
        series.point_rows = np.array([], dtype=int)
        series.point_z = None
        series.bbox = None
        return
    x_min = min(panel.x_axis.domain)
    x_max = max(panel.x_axis.domain)
    y_domain = panel.y2_axis.domain if series.y_axis == "right" else panel.y_axis.domain
    y_min, y_max = min(y_domain), max(y_domain)
    x_log = panel.x_axis.log
    y_log = panel.y_axis.log if series.y_axis != "right" else panel.y2_axis.log
    columns = max(40, min(800, decimate))
    max_points = max(400, columns * 4)
    indices = _m4_decimate(
        x_arr,
        y_arr,
        x_range=(x_min, x_max),
        columns=columns,
        max_points=max_points,
    )
    points: list[tuple[float, float]] = []
    point_x: list[float] = []
    point_y: list[float] = []
    point_y_raw: list[float] = []
    point_rows: list[int] = []
    point_z: list[float] = []
    has_z = series.z is not None
    min_x = min_y = math.inf
    max_x = max_y = -math.inf
    rect = panel.plot_rect
    for source_index in indices:
        index = int(source_index)
        if index >= x_arr.size or index >= y_arr.size:
            continue
        xv = float(x_arr[index])
        yv = float(y_arr[index])
        if not (math.isfinite(xv) and math.isfinite(yv)):
            continue
        if x_log and xv <= 0:
            continue
        if y_log and yv <= 0:
            continue
        px = map_scale(xv, (x_min, x_max), (rect.x0, rect.x1), log=x_log)
        py = map_scale(yv, (y_min, y_max), (rect.y1, rect.y0), log=y_log)
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        points.append((px, py))
        min_x, max_x = min(min_x, px), max(max_x, px)
        min_y, max_y = min(min_y, py), max(max_y, py)
        point_x.append(xv)
        point_y.append(yv)
        if series.y_raw is not None and index < series.y_raw.size:
            point_y_raw.append(float(series.y_raw[index]))
        else:
            point_y_raw.append(yv)
        if index < series.rows.size:
            point_rows.append(int(series.rows[index]))
        else:
            point_rows.append(index)
        if has_z and series.z is not None and index < series.z.size:
            point_z.append(float(series.z[index]))
    series.points = points
    series.point_x = np.asarray(point_x, dtype=float)
    series.point_y = np.asarray(point_y, dtype=float)
    series.point_y_raw = np.asarray(point_y_raw, dtype=float) if point_y_raw else None
    series.point_rows = np.asarray(point_rows, dtype=int)
    series.point_z = np.asarray(point_z, dtype=float) if point_z else None
    if points:
        pad = max(4.0, series.symbol_size * 0.8)
        series.bbox = Rect(
            min_x - pad,
            min_y - pad,
            max(max_x - min_x, 2 * pad),
            max(max_y - min_y, 2 * pad),
        )
    else:
        series.bbox = None


def _apply_view_domain(
    domain: tuple[float, float],
    pan_px: float,
    extent: float,
    zoom: float,
    log: bool,
) -> tuple[float, float]:
    """Apply zoom and pixel pan to a data domain; ``zoom=1, pan=0`` is identity."""
    if zoom == 1.0 and abs(pan_px) < 1e-9:
        return domain
    if extent <= 0:
        return domain
    low, high = float(domain[0]), float(domain[1])
    if log:
        if low <= 0 or high <= 0:
            return domain
        low, high = math.log10(low), math.log10(high)
    span = high - low
    if span <= 0 or not math.isfinite(span):
        return domain
    visible = span / max(0.05, float(zoom))
    center = (low + high) / 2.0 - (pan_px / extent) * visible
    new_low = center - visible / 2.0
    new_high = center + visible / 2.0
    if log:
        return 10.0**new_low, 10.0**new_high
    return new_low, new_high


def _drawing_screen_rect(shape: DrawingShape, view: DataView) -> Rect | None:
    plot = view.plot_rect
    if shape.kind is ShapeKind.HLINE:
        _x, y = view.to_view(shape.x1, shape.y1)
        if not math.isfinite(y):
            return None
        return Rect(plot.x0, y - 5.0, plot.width, 10.0)
    if shape.kind is ShapeKind.VLINE:
        x, _y = view.to_view(shape.x1, shape.y1)
        if not math.isfinite(x):
            return None
        return Rect(x - 5.0, plot.y0, 10.0, plot.height)
    if shape.kind is ShapeKind.TEXT:
        x, y = view.to_view(shape.x1, shape.y1)
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        width, height = text_size(shape.text or " ", shape.font_size)
        return Rect(x, y, width, height)
    x1, y1 = view.to_view(shape.x1, shape.y1)
    x2 = x1 if shape.x2 is None else shape.x2
    y2 = y1 if shape.y2 is None else shape.y2
    x2, y2 = view.to_view(x2, y2)
    if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
        return None
    left, right = min(x1, x2), max(x1, x2)
    top, bottom = min(y1, y2), max(y1, y2)
    pad = max(6.0, shape.line_width * 2.0)
    return Rect(
        left - pad,
        top - pad,
        max(12.0, right - left + 2 * pad),
        max(12.0, bottom - top + 2 * pad),
    )


def compute_layout(
    project: Project,
    graph: Graph,
    *,
    width: float = DEFAULT_WIDTH,
    height: float = DEFAULT_HEIGHT,
    app_theme: str = "classic-dark",
    selection: str | None = None,
    zoom: float = 1.0,
    pan: tuple[float, float] = (0.0, 0.0),
    show_grid: bool | None = None,
    hover_enabled: bool = True,
    selection_line_override: dict[str, Any] | None = None,
) -> FigureLayout:
    """Lay out ``graph`` for a ``width`` x ``height`` scene."""
    width = max(240.0, float(width))
    height = max(180.0, float(height))
    zoom = max(0.25, min(8.0, float(zoom)))
    theme = ThemeTokens.resolve(graph, app_theme=app_theme)

    margin = PAGE_MARGIN
    page = Rect(
        margin, margin, max(80.0, width - 2 * margin), max(60.0, height - 2 * margin)
    )
    rows, cols, stack_line = _panel_grid(graph)
    try:
        gtype = GraphType(getattr(graph, "graph_type", GraphType.SIMPLE.value))
    except ValueError:
        gtype = GraphType.SIMPLE
    grid_placements = None
    if gtype == GraphType.GRID:
        from graphmatrix.core.grid import resolve_grid

        try:
            rows, cols, grid_placements = resolve_grid(graph, strict=False)
        except Exception:  # noqa: BLE001
            grid_placements = None

    transforms, error_factors, band_bases, layer_data = _layer_transform_data(
        graph, project, stack_line=stack_line
    )
    {id(layer): index for index, layer in enumerate(graph.layers)}

    # Figure title and legend sit above/inside the panel grid.
    title_text = str(getattr(graph, "title", "") or "")
    title_size = float(getattr(graph, "title_font_size", 14.0) or 14.0)
    title_color = str(getattr(graph, "title_color", "") or "") or theme.foreground
    top_reserve = 26.0 if title_text else 0.0
    title_rect = Rect(
        page.cx - 1.0,
        page.y + 4.0,
        2.0,
        title_size * 1.25,
    )
    if title_text:
        tw, th = text_size(title_text, title_size)
        title_rect = Rect(page.cx - tw / 2.0, page.y + 4.0, tw, th)
    grid_area = Rect(
        page.x + 6.0,
        page.y + top_reserve + 8.0,
        max(40.0, page.width - 12.0),
        max(40.0, page.height - top_reserve - 14.0),
    )

    gap_x_pct = float(getattr(graph, "panel_gap_x", 12.0) or 0.0) / 100.0
    gap_y_pct = float(getattr(graph, "panel_gap_y", 12.0) or 0.0) / 100.0
    cell_w = (grid_area.width - gap_x_pct * grid_area.width * (cols - 1) / cols) / cols
    cell_h = (
        grid_area.height - gap_y_pct * grid_area.height * (rows - 1) / rows
    ) / rows
    # Clamp so panels stay usable even with large gap inputs.
    cell_w = max(24.0, cell_w)
    cell_h = max(24.0, cell_h)
    gap_x = gap_x_pct * cell_w
    gap_y = gap_y_pct * cell_h

    panels: list[PanelLayout] = []
    panel_by_slot: dict[int, PanelLayout] = {}

    # First collect data per panel so we can compute shared domains.
    panel_specs: dict[int, list[tuple[int, Layer, PlotSpec, Any]]] = {}
    for layer_index, layer in enumerate(graph.layers):
        if grid_placements is not None:
            slot = layer_index
        else:
            slot = 0 if stack_line else layer_index % max(1, rows * cols)
        resolved = layer_data[layer_index].get(id(layer), [])
        for spec, data in resolved:
            panel_specs.setdefault(slot, []).append((layer_index, layer, spec, data))

    x_twin_shared: tuple[float, float] | None = None
    panel_slots = (
        list(range(len(graph.layers)))
        if grid_placements is not None
        else list(range(_panel_slot_count(graph, gtype, rows, cols, stack_line)))
    )

    for slot in panel_slots:
        if grid_placements is not None and slot < len(grid_placements):
            placement = grid_placements[slot]
            row, col = placement.row, placement.col
            rs, cs = placement.row_span, placement.col_span
            x0 = grid_area.x + col * (cell_w + gap_x)
            x1 = grid_area.x + (col + cs) * cell_w + (col + cs - 1) * gap_x
            y0 = grid_area.y + row * (cell_h + gap_y)
            y1 = grid_area.y + (row + rs) * cell_h + (row + rs - 1) * gap_y
            cell = Rect(x0, y0, max(24.0, x1 - x0), max(24.0, y1 - y0))
        else:
            row, col = divmod(slot, cols)
            cell = Rect(
                grid_area.x + col * (cell_w + gap_x),
                grid_area.y + row * (cell_h + gap_y),
                cell_w,
                cell_h,
            )
        layer_index = (
            slot
            if grid_placements is not None
            else (0 if stack_line else min(slot, len(graph.layers) - 1))
        )
        layer = graph.layers[layer_index] if graph.layers else Layer()
        show_x_axis = not (gtype == GraphType.STACK and row != rows - 1)
        show_y_axis = not (gtype == GraphType.X_TWIN and col != 0)
        if grid_placements is not None:
            show_x_axis = bool(getattr(layer, "show_x_axis", True))
            show_y_axis = bool(getattr(layer, "show_y_axis", True))
        if stack_line:
            show_x_axis = True
            show_y_axis = False
        show_y_ticks = not stack_line
        has_right = any(
            str(getattr(spec, "y_axis", "left")) == "right"
            for _li, _layer, spec, _data in panel_specs.get(slot, [])
        )
        label_size = float(getattr(layer, "label_font_size", 12.0) or 12.0)
        x_label_text, y_label_text = auto_axis_labels(project, layer)
        if stack_line:
            y_label_text = ""
        right_inset = PLOT_RIGHT_INSET + (56.0 if has_right else 0.0)
        bottom_inset = PLOT_BOTTOM_INSET if show_x_axis else 12.0
        left_inset = PLOT_LEFT_INSET if show_y_axis else 22.0
        if show_y_axis and y_label_text:
            from .geometry import text_size as _text_size

            label_width, _label_height = _text_size(y_label_text, label_size)
            left_inset = max(left_inset, 56.0 + label_width)
        plot_rect = Rect(
            cell.x + left_inset,
            cell.y + PLOT_TOP_INSET,
            max(20.0, cell.width - left_inset - right_inset),
            max(20.0, cell.height - PLOT_TOP_INSET - bottom_inset),
        )

        entries = panel_specs.get(slot, [])
        x_values: list[float] = []
        y_values: list[float] = []
        y2_values: list[float] = []
        for _entry_index, (_li, each_layer, spec, data) in enumerate(entries):
            x_arr, y_arr, _yerr, _xerr = _drawn_xy(
                graph,
                each_layer,
                spec,
                data,
                transforms=transforms,
                error_factors=error_factors,
                band_bases=band_bases,
                stack_line=stack_line,
                panel_index=slot,
                gtype=gtype,
            )
            finite_x = x_arr[np.isfinite(x_arr)]
            x_values.extend(finite_x.tolist())
            if str(getattr(spec, "y_axis", "left")) == "right" and not stack_line:
                y2_values.extend(y_arr[np.isfinite(y_arr)].tolist())
            else:
                y_values.extend(y_arr[np.isfinite(y_arr)].tolist())

        x_domain = finite_range(x_values, fallback=(0.0, 1.0))
        y_domain = finite_range(y_values, fallback=(0.0, 1.0))
        y2_domain = finite_range(y2_values, fallback=y_domain)

        # Explicit limits on the layer govern the primary axes.
        if (
            layer.x_min is not None
            and layer.x_max is not None
            and layer.x_min < layer.x_max
        ):
            x_domain = (float(layer.x_min), float(layer.x_max))
        else:
            if layer.x_min is not None and float(layer.x_min) < x_domain[1]:
                x_domain = (float(layer.x_min), x_domain[1])
            if layer.x_max is not None and float(layer.x_max) > x_domain[0]:
                x_domain = (x_domain[0], float(layer.x_max))
        if (
            layer.y_min is not None
            and layer.y_max is not None
            and layer.y_min < layer.y_max
        ):
            y_domain = (float(layer.y_min), float(layer.y_max))
        else:
            if layer.y_min is not None and float(layer.y_min) < y_domain[1]:
                y_domain = (float(layer.y_min), y_domain[1])
            if layer.y_max is not None and float(layer.y_max) > y_domain[0]:
                y_domain = (y_domain[0], float(layer.y_max))
        # Five percent padding on auto limits (matplotlib's default eyeball).
        if layer.x_min is None and layer.x_max is None:
            span = x_domain[1] - x_domain[0]
            x_domain = (x_domain[0] - span * 0.05, x_domain[1] + span * 0.05)
        if layer.y_min is None and layer.y_max is None:
            span = y_domain[1] - y_domain[0]
            y_domain = (y_domain[0] - span * 0.05, y_domain[1] + span * 0.05)
        if gtype == GraphType.X_TWIN:
            if x_twin_shared is None:
                x_twin_shared = y_domain
            else:
                low = min(x_twin_shared[0], y_domain[0])
                high = max(x_twin_shared[1], y_domain[1])
                x_twin_shared = (low, high)
                y_domain = x_twin_shared

        x_log = AxisScale(layer.x_scale) == AxisScale.LOG
        y_log = AxisScale(layer.y_scale) == AxisScale.LOG and not stack_line
        if x_log:
            positives = [v for v in x_values if v > 0]
            if positives:
                x_domain = finite_range(positives, fallback=(1.0, 10.0))
                if layer.x_min is not None and float(layer.x_min) > 0:
                    x_domain = (float(layer.x_min), x_domain[1])
                if layer.x_max is not None and float(layer.x_max) > 0:
                    x_domain = (x_domain[0], float(layer.x_max))
            else:
                x_log = False
        if y_log:
            positives = [v for v in y_values if v > 0]
            if positives:
                y_domain = finite_range(positives, fallback=(1.0, 10.0))
            else:
                y_log = False

        y2_log = False
        if y2_values:
            y2_pos = [v for v in y2_values if v > 0]
            if AxisScale(layer.y_scale) == AxisScale.LOG and y2_pos:
                y2_domain = finite_range(y2_pos, fallback=(1.0, 10.0))
                y2_log = True
            if has_right and not y2_log:
                span = y2_domain[1] - y2_domain[0]
                y2_domain = (y2_domain[0] - span * 0.05, y2_domain[1] + span * 0.05)

        # Apply the view zoom/pan transform (anchored at the panel centre) to
        # every axis domain before ticks and screen polylines are generated.
        x_domain = _apply_view_domain(x_domain, pan[0], plot_rect.width, zoom, x_log)
        y_domain = _apply_view_domain(y_domain, pan[1], plot_rect.height, zoom, y_log)
        y2_domain = _apply_view_domain(
            y2_domain, pan[1], plot_rect.height, zoom, y2_log
        )

        x_ticks_values = nice_ticks(*x_domain, target=5, log=x_log)
        y_ticks_values = nice_ticks(*y_domain, target=5, log=y_log)
        y2_ticks_values = nice_ticks(*y2_domain, target=5, log=y2_log)

        # Build axis objects (positions populated after panel is constructed).
        label_family = str(getattr(layer, "label_font_family", "") or "")
        label_color = str(getattr(layer, "label_color", "") or "") or theme.foreground
        tick_len = 6.0 if str(getattr(layer, "tick_direction", "out")) != "in" else -6.0
        x_axis = AxisLayout(
            id=f"axis:{layer_index}:x",
            orientation="x",
            layer_index=layer_index,
            rect=Rect(
                plot_rect.x0,
                plot_rect.y1 - (8.0 if show_x_axis else 0.0),
                plot_rect.width,
                34.0 if show_x_axis else 0.0,
            ),
            domain=x_domain,
            log=x_log,
            visible=show_x_axis,
            color=theme.foreground,
            tick_direction=str(getattr(layer, "tick_direction", "out") or "out"),
            show_labels=show_x_axis,
            label_id=f"label:{layer_index}:x" if show_x_axis and x_label_text else None,
        )
        x_axis.meta["tick_len"] = tick_len
        x_axis.ticks = [
            Tick(
                value=float(value),
                position=(_x_pos(value, x_domain, plot_rect, x_log), plot_rect.y1),
                label=_fmt(value),
                size=10.5,
                color=theme.foreground,
            )
            for value in x_ticks_values
        ]
        if getattr(layer, "minor_ticks", True) and not x_log:
            x_axis.minor_ticks = [
                Tick(
                    value=float(value),
                    position=(_x_pos(value, x_domain, plot_rect, x_log), plot_rect.y1),
                    label="",
                    color=theme.muted,
                )
                for value in minor_ticks(x_ticks_values)
            ]

        y_axis = AxisLayout(
            id=f"axis:{layer_index}:y",
            orientation="y",
            layer_index=layer_index,
            rect=Rect(
                plot_rect.x0 - (55.0 if show_y_axis else 0.0),
                plot_rect.y0,
                55.0 if show_y_axis else 0.0,
                plot_rect.height,
            ),
            domain=y_domain,
            log=y_log,
            visible=show_y_axis,
            color=theme.foreground,
            tick_direction=str(getattr(layer, "tick_direction", "out") or "out"),
            show_labels=show_y_ticks,
            label_id=f"label:{layer_index}:y" if show_y_axis and y_label_text else None,
        )
        y_axis.meta["tick_len"] = tick_len
        y_axis.ticks = [
            Tick(
                value=float(value),
                position=(plot_rect.x0, _y_pos(value, y_domain, plot_rect, y_log)),
                label=_fmt(value),
                size=10.5,
                color=theme.foreground,
                align="right",
            )
            for value in y_ticks_values
        ]
        if getattr(layer, "minor_ticks", True) and not y_log:
            y_axis.minor_ticks = [
                Tick(
                    value=float(value),
                    position=(plot_rect.x0, _y_pos(value, y_domain, plot_rect, y_log)),
                    label="",
                    color=theme.muted,
                )
                for value in minor_ticks(y_ticks_values)
            ]

        y2_label_text = (
            str(getattr(layer, "z_label", "") or "")
            if any(is_3d_style(PlotStyle(spec.style)) for _li, _l, spec, _d in entries)
            else str(getattr(layer, "y2_label", "") or "")
        )
        y2_axis = AxisLayout(
            id=f"axis:{layer_index}:y2",
            orientation="y2",
            layer_index=layer_index,
            rect=Rect(
                plot_rect.x1,
                plot_rect.y0,
                55.0 if has_right else 0.0,
                plot_rect.height,
            ),
            domain=y2_domain if has_right else y_domain,
            log=y2_log,
            visible=bool(has_right),
            color=theme.foreground,
            tick_direction=str(getattr(layer, "tick_direction", "out") or "out"),
            show_labels=bool(has_right),
            label_id=f"label:{layer_index}:y2" if has_right and y2_label_text else None,
        )
        y2_axis.meta["tick_len"] = tick_len
        y2_axis.ticks = [
            Tick(
                value=float(value),
                position=(
                    plot_rect.x1,
                    _y_pos(value, y2_axis.domain, plot_rect, y2_log),
                ),
                label=_fmt(value),
                size=10.5,
                color=theme.foreground,
                align="left",
            )
            for value in y2_ticks_values
        ]

        panel = PanelLayout(
            index=slot,
            layer_index=layer_index,
            rect=cell,
            plot_rect=plot_rect,
            x_axis=x_axis,
            y_axis=y_axis,
            y2_axis=y2_axis,
            grid_visible=bool(
                getattr(graph, "show_grid", False) if show_grid is None else show_grid
            ),
        )
        for axis in (x_axis, y_axis, y2_axis):
            _apply_axis_offset(axis, override_for(graph, axis.id), page)
        panel.meta.update(
            {
                "x_label_text": x_label_text,
                "y_label_text": y_label_text,
                "y2_label_text": y2_label_text,
                "label_font_family": label_family,
                "label_font_size": label_size,
                "label_color": label_color,
                "x_label_color": label_color,
                "y_label_color": label_color,
                "y2_label_color": label_color,
            }
        )
        panels.append(panel)
        panel_by_slot[slot] = panel

    # X-Twin shared Y range: assign to every panel and rebuild their Y ticks.
    if gtype == GraphType.X_TWIN and x_twin_shared is not None:
        shared_height = panels[0].plot_rect.height if panels else 1.0
        shared_domain = _apply_view_domain(
            x_twin_shared,
            pan[1],
            shared_height,
            zoom,
            bool(panels and panels[0].y_axis.log),
        )
        for panel in panels:
            panel.y_axis.domain = shared_domain
            y_values = nice_ticks(*shared_domain, target=5, log=panel.y_axis.log)
            panel.y_axis.ticks = [
                Tick(
                    value=float(value),
                    position=(
                        panel.plot_rect.x0,
                        _y_pos(
                            value,
                            shared_domain,
                            panel.plot_rect,
                            panel.y_axis.log,
                        ),
                    ),
                    label=_fmt(value),
                    size=10.5,
                    color=theme.foreground,
                    align="right",
                )
                for value in y_values
            ]
            panel_layer = graph.layers[min(panel.layer_index, len(graph.layers) - 1)]
            if getattr(panel_layer, "minor_ticks", True) is False:
                panel.y_axis.minor_ticks = []
            else:
                panel.y_axis.minor_ticks = [
                    Tick(
                        value=float(value),
                        position=(
                            panel.plot_rect.x0,
                            _y_pos(
                                value,
                                shared_domain,
                                panel.plot_rect,
                                panel.y_axis.log,
                            ),
                        ),
                        label="",
                        color=theme.muted,
                    )
                    for value in minor_ticks(y_values)
                ]

    # Populate label rectangles and series nodes.
    for panel in panels:
        _populate_labels(graph, panel, page_rect=page)
        entries = panel_specs.get(panel.index, [])
        for entry_index, (li, each_layer, spec, data) in enumerate(entries):
            x_arr, y_arr, yerr, xerr = _drawn_xy(
                graph,
                each_layer,
                spec,
                data,
                transforms=transforms,
                error_factors=error_factors,
                band_bases=band_bases,
                stack_line=stack_line,
                panel_index=panel.index,
                gtype=gtype,
            )
            try:
                style = PlotStyle(spec.style).value
            except ValueError:
                style = PlotStyle.LINE_SYMBOL.value
            color = str(getattr(spec, "color", "") or "")
            if not color:
                palette = theme.palette or SERIES_PALETTE
                color = palette[
                    ((panel.index if stack_line else 0) + entry_index) % len(palette)
                ]
            if style != "color-mapped scatter" and spec.color:
                color = spec.color
            series_id = f"plot:{li}:{each_layer.plots.index(spec) if spec in each_layer.plots else entry_index}"
            series = SeriesLayout(
                id=series_id,
                layer_index=li,
                plot_index=(
                    each_layer.plots.index(spec)
                    if spec in each_layer.plots
                    else entry_index
                ),
                spec=spec,
                style=style,
                color=color,
                line_style=str(getattr(spec, "line_style", "solid") or "solid"),
                line_width=float(getattr(spec, "line_width", 2.0) or 2.0),
                symbol=str(getattr(spec, "symbol", "o") or ""),
                symbol_size=float(getattr(spec, "symbol_size", 7.0) or 7.0),
                legend=str(getattr(spec, "legend", "") or data.legend),
                y_axis=str(getattr(spec, "y_axis", "left") or "left"),
                marker_size=float(getattr(spec, "symbol_size", 7.0) or 7.0) * 0.6,
                x=x_arr,
                y_drawn=y_arr,
                y_raw=np.asarray(data.y, dtype=float),
                yerr=yerr,
                xerr=xerr,
                z=np.asarray(data.z, dtype=float) if data.z is not None else None,
                panel_index=panel.index,
                rows=np.arange(min(x_arr.size, y_arr.size), dtype=int),
            )
            decimate = max(80, int(panel.plot_rect.width * 3.0))
            _compute_panel_points(series, panel, decimate=decimate)
            panel.series.append(series)

        # Legend for the panel: every visible series in the panel.
        entries_for_legend = [s for s in panel.series if s.visible]
        show_legend = (
            stack_line
            and any(getattr(layer, "show_legend", True) for layer in graph.layers)
        ) or (
            not stack_line
            and any(
                getattr(graph.layers[s.layer_index], "show_legend", True)
                for s in entries_for_legend
            )
        )
        if entries_for_legend and show_legend:
            legend_id = "legend:0" if stack_line else f"legend:{panel.layer_index}"
            legend = _build_legend(
                graph,
                panel,
                entries_for_legend,
                legend_id=legend_id,
                theme=theme,
                page=page,
            )
            panel.legend = legend

    # Global elements: title, annotation, reference lines.
    elements: dict[str, Element] = {}
    for panel in panels:
        elements.update(panel.elements)

    if title_text:
        title_override = override_for(graph, "title")
        title_element = _element_with_override(
            Element(
                id="title",
                kind="title",
                rect=title_rect,
                text=title_text,
                font_size=title_size,
                color=title_color,
                align="center",
                editable=True,
            ),
            title_override,
            page,
        )
        elements["title"] = title_element

    for index, annotation in enumerate(graph.annotations):
        ann_panel_index = int(getattr(annotation, "panel", 0) or 0)
        ann_panel = next(
            (
                p
                for p in panels
                if int(getattr(p, "layer_index", 0) or 0) == ann_panel_index
            ),
            panels[0] if panels else None,
        )
        panel = ann_panel
        if panel is not None:
            rect = _annotation_rect(annotation, panel)
        else:
            rect = Rect(page.x + 10, page.y + 10, 10, 10)
        color = annotation.color
        if not color or (
            color.strip().lower() in ("#000000", "black") and _is_dark(theme)
        ):
            color = theme.foreground
        annotation_override = override_for(graph, f"annotation:{index}")
        elements[f"annotation:{index}"] = Element(
            id=f"annotation:{index}",
            kind="annotation",
            rect=rect,
            text=annotation.text,
            font_size=float(annotation.size),
            color=color,
            align="left",
            annotation_index=index,
            editable=True,
            meta={
                "x": annotation.x,
                "y": annotation.y,
                "bold": bool(annotation_override.get("bold", False)),
                "leader": bool(annotation_override.get("leader", False)),
            },
        )

    for layer_index, layer in enumerate(graph.layers):
        panel = panel_by_slot.get(
            layer_index % max(1, rows * cols), panels[0] if panels else None
        )
        if panel is None:
            continue
        for ref_index, ref in enumerate(layer.ref_lines):
            rect = _ref_line_rect(
                ref,
                layer,
                panel,
                gtype=gtype,
                stack_line=stack_line,
                panel_index=layer_index,
                y_delta=float(getattr(graph, "y_delta", 0.0) or 0.0),
            )
            elements[f"refline:{layer_index}:{ref_index}"] = Element(
                id=f"refline:{layer_index}:{ref_index}",
                kind="refline",
                rect=rect,
                text=ref.label,
                color=ref.color or theme.muted,
                layer_index=layer_index,
                ref_index=ref_index,
                meta={"orientation": ref.orientation, "position": ref.position},
            )

    # Data-anchored drawing shapes (drawn on the first panel for now).
    drawing_shapes: dict[str, DrawingShape] = {}
    raw_layout = getattr(graph, "layout", None)
    raw_drawings = raw_layout.get("drawings") if isinstance(raw_layout, dict) else None
    if isinstance(raw_drawings, list) and panels:
        drawing_view = DataView(
            panels[0].plot_rect,
            panels[0].x_axis.domain,
            panels[0].y_axis.domain,
            panels[0].x_axis.log,
            panels[0].y_axis.log,
        )
        for entry in raw_drawings:
            try:
                shape = DrawingShape.from_dict(entry)
            except (TypeError, ValueError, KeyError):
                continue
            if not shape.visible:
                continue
            rect = _drawing_screen_rect(shape, drawing_view)
            if rect is None:
                continue
            drawing_shapes[shape.id] = shape
            elements[f"drawing:{shape.id}"] = Element(
                id=f"drawing:{shape.id}",
                kind="drawing",
                rect=rect,
                text=shape.text,
                font_size=shape.font_size,
                color=shape.color,
                editable=shape.kind is ShapeKind.TEXT,
                resizable=not shape.locked,
                meta={
                    "shape_id": shape.id,
                    "shape_kind": shape.kind.value,
                },
            )

    series_map = {series.id: series for panel in panels for series in panel.series}
    actual_selection = selection if selection in elements else None
    return FigureLayout(
        graph=graph,
        project=project,
        width=width,
        height=height,
        page_rect=page,
        theme=theme,
        panels=panels,
        elements=elements,
        series=series_map,
        selection=actual_selection,
        zoom=zoom,
        pan=pan,
        show_grid=bool(
            getattr(graph, "show_grid", False) if show_grid is None else show_grid
        ),
        hover_enabled=hover_enabled,
        drawings=drawing_shapes,
    )


def _is_dark(theme: ThemeTokens) -> bool:
    rgb = _parse_hex(theme.background)
    if rgb is None:
        return False
    return sum(rgb) / 3.0 < 128.0


def _x_pos(value: float, domain: tuple[float, float], plot: Rect, log: bool) -> float:
    return map_scale(value, domain, (plot.x0, plot.x1), log=log)


def _y_pos(value: float, domain: tuple[float, float], plot: Rect, log: bool) -> float:
    return map_scale(value, domain, (plot.y1, plot.y0), log=log)


def _annotation_rect(annotation, panel: PanelLayout) -> Rect:
    x = panel.plot_rect.x0 + float(annotation.x) * panel.plot_rect.width
    y = panel.plot_rect.y0 + (1.0 - float(annotation.y)) * panel.plot_rect.height
    w, h = text_size(annotation.text or " ", float(annotation.size))
    return Rect(x, y, w, h)


def _populate_labels(graph: Graph, panel: PanelLayout, *, page_rect: Rect) -> None:
    plot = panel.plot_rect
    label_size = float(panel.meta.get("label_font_size", 12.0))
    str(panel.meta.get("label_color", "") or panel.y_axis.color)
    x_text = str(panel.meta.get("x_label_text", "") or "")
    y_text = str(panel.meta.get("y_label_text", "") or "")
    y2_text = str(panel.meta.get("y2_label_text", "") or "")

    if panel.x_axis.label_id and x_text:
        w, h = text_size(x_text, label_size)
        rect = Rect(plot.cx - w / 2.0, plot.y1 + 27.0, w, h)
        override = override_for(graph, panel.x_axis.label_id)
        rect = _apply_offset(rect, override, page_rect)
        if "size" in override:
            rect = _resize_text_rect(rect, x_text, override["size"])
        panel.meta["x_label_rect"] = rect
        panel.meta["label_font_size"] = float(override.get("size", label_size))

    if panel.y_axis.label_id and y_text:
        w, h = text_size(y_text, label_size)
        rect = Rect(plot.x0 - 48.0 - w, plot.cy - h / 2.0, w, h)
        override = override_for(graph, panel.y_axis.label_id)
        rect = _apply_offset(rect, override, page_rect)
        if "size" in override:
            rect = _resize_text_rect(rect, y_text, override["size"])
        panel.meta["y_label_rect"] = rect

    if panel.y2_axis.label_id and y2_text:
        w, h = text_size(y2_text, label_size)
        rect = Rect(plot.x1 + 48.0, plot.cy - h / 2.0, w, h)
        override = override_for(graph, panel.y2_axis.label_id)
        rect = _apply_offset(rect, override, page_rect)
        if "size" in override:
            rect = _resize_text_rect(rect, y2_text, override["size"])
        panel.meta["y2_label_rect"] = rect

    # Store the effective label size for the scene builder.
    sizes = []
    for key, label_id in (
        ("x_label_rect", panel.x_axis.label_id),
        ("y_label_rect", panel.y_axis.label_id),
        ("y2_label_rect", panel.y2_axis.label_id),
    ):
        if key in panel.meta and label_id:
            override = override_for(graph, label_id)
            sizes.append(float(override.get("size", label_size)))
    if sizes:
        panel.meta["label_font_size"] = max(sizes)


def _resize_text_rect(rect: Rect, text: str, size_value: Any) -> Rect:
    try:
        size = max(4.0, float(size_value))
    except (TypeError, ValueError):
        return rect
    width, height = text_size(text, size)
    return Rect(rect.cx - width / 2.0, rect.cy - height / 2.0, width, height)


def _build_legend(
    graph: Graph,
    panel: PanelLayout,
    series: list[SeriesLayout],
    *,
    legend_id: str,
    theme: ThemeTokens,
    page: Rect,
) -> Element:
    font_size = 11.0
    line_height = font_size * 1.45
    padding = 8.0
    swatch = 18.0
    max_label = max((len(s.legend or "") for s in series), default=1)
    width = padding * 2 + swatch + 8.0 + max_label * font_size * 0.58
    height = padding * 2 + line_height * len(series)
    plot = panel.plot_rect
    default_x = plot.x1 - width - 12.0
    default_y = plot.y0 + 12.0
    rect = Rect(default_x, default_y, width, height)
    override = override_for(graph, legend_id)
    rect = _apply_offset(rect, override, page)
    size = override.get("size")
    if size is not None:
        try:
            new_size = max(5.0, float(size))
            scale = new_size / font_size
            rect = Rect(rect.x, rect.y, rect.width * scale, rect.height * scale)
            font_size = new_size
        except (TypeError, ValueError):
            pass
    return Element(
        id=legend_id,
        kind="legend",
        rect=rect,
        text="legend",
        font_size=font_size,
        color=theme.foreground,
        layer_index=None if legend_id == "legend:0" else panel.layer_index,
        editable=False,
        meta={"series": [s.id for s in series]},
    )


def _ref_line_rect(
    ref: ReferenceLine,
    layer: Layer,
    panel: PanelLayout,
    *,
    gtype: GraphType,
    stack_line: bool,
    panel_index: int,
    y_delta: float = 0.0,
) -> Rect:
    plot = panel.plot_rect
    domain_x = panel.x_axis.domain
    domain_y = panel.y_axis.domain
    position = float(ref.position)
    if (
        gtype in (GraphType.STACK, GraphType.X_TWIN)
        and panel_index
        and ref.orientation == "h"
    ):
        position += panel_index * y_delta
    if ref.orientation == "h":
        y = map_scale(position, domain_y, (plot.y1, plot.y0), log=panel.y_axis.log)
        if not math.isfinite(y):
            y = plot.y0
        return Rect(plot.x0, y - 4.0, plot.width, 8.0)
    x = map_scale(position, domain_x, (plot.x0, plot.x1), log=panel.x_axis.log)
    if not math.isfinite(x):
        x = plot.x0
    return Rect(x - 4.0, plot.y0, 8.0, plot.height)


__all__ = [
    "DEFAULT_HEIGHT",
    "DEFAULT_WIDTH",
    "AxisLayout",
    "Element",
    "FigureLayout",
    "PanelLayout",
    "SeriesLayout",
    "ThemeTokens",
    "Tick",
    "compute_layout",
    "override_for",
]
