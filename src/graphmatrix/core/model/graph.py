"""Graph documents: figures composed of layers, each holding plot specs.

The model stores *references* to worksheet columns (``Book1/Sheet1`` + column
names), not the data. Resolution to arrays happens in ``core.plotting``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..bands import Y_MODES


class PlotStyle(str, Enum):
    LINE = "line"
    SCATTER = "scatter"
    LINE_SYMBOL = "line+symbol"
    BAR = "bar"
    AREA = "area"
    STEP = "step"
    ERRORBAR = "errorbar"
    COLOR_SCATTER = "color-mapped scatter"
    HEATMAP = "heatmap"
    CONTOUR = "contour"
    SCATTER3D = "3d scatter"
    SURFACE3D = "3d surface"
    BOX = "box"
    VIOLIN = "violin"

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


#: Styles that need a third value (colour or height) flowing with the series.
Z_STYLES = (
    PlotStyle.COLOR_SCATTER,
    PlotStyle.HEATMAP,
    PlotStyle.CONTOUR,
    PlotStyle.SCATTER3D,
    PlotStyle.SURFACE3D,
)


def is_3d_style(style: PlotStyle | str) -> bool:
    """True for styles rendered in a 3D scene (PyVista canvas / 3D export)."""
    return PlotStyle(style) in (PlotStyle.SCATTER3D, PlotStyle.SURFACE3D)


class AxisScale(str, Enum):
    LINEAR = "linear"
    LOG = "log"

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


class GraphType(str, Enum):
    """Origin-style figure templates: how a graph arranges its layers.

    The type is a *preset* over ``layout_rows`` / ``layout_cols`` and the panel
    spacing: it does not itself create or delete plots, so switching type never
    loses data.
    """

    SIMPLE = "simple"  # one panel, one plot frame
    STACK = "stack"  # panels stacked vertically, sharing X
    STACK_LINE = "stack-line"  # one panel, one band per layer, sharing X
    DOUBLE_Y = "double-y"  # one panel with a secondary (right) Y axis
    X_TWIN = "x-twin"  # panels side by side, sharing Y
    GRID = "grid"  # an R x C grid of panels

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


#: Every graph type, in the order they appear in menus and combos.
GRAPH_TYPES = (
    GraphType.SIMPLE,
    GraphType.STACK,
    GraphType.STACK_LINE,
    GraphType.DOUBLE_Y,
    GraphType.X_TWIN,
    GraphType.GRID,
)

#: Human-readable labels for the graph types.
GRAPH_TYPE_LABELS = {
    GraphType.SIMPLE.value: "Simple",
    GraphType.STACK.value: "Stack (vertical panels)",
    GraphType.STACK_LINE.value: "Stacked line (bands)",
    GraphType.DOUBLE_Y.value: "Double Y (2Y)",
    GraphType.X_TWIN.value: "X-Twin (side-by-side panels)",
    GraphType.GRID.value: "Grid (multi-panel)",
}


def graph_type_label(value: GraphType | str | None) -> str:
    """Return the display label for a graph type value (tolerant of junk)."""
    try:
        key = GraphType(value or GraphType.SIMPLE).value
    except ValueError:
        key = GraphType.SIMPLE.value
    return GRAPH_TYPE_LABELS.get(key, "Simple")


#: Line-dash presets accepted by every backend (canvas + matplotlib export).
LINE_STYLES = ("solid", "dash", "dot", "double-dash", "dashdot", "longdash")

#: Marker symbols accepted by the UI and export backends (``""`` = no marker).
#: Most are matplotlib marker codes so exports stay one-to-one with the UI.
SYMBOLS = (
    "o",
    "s",
    "^",
    "v",
    "<",
    ">",
    "D",
    "d",
    "p",
    "h",
    "H",
    "8",
    "*",
    "+",
    "x",
    "P",
    "X",
    ".",
    ",",
    "|",
    "_",
    "1",
    "2",
    "3",
    "4",
    "",
)

#: Axis tick-direction tokens accepted by the canvas and exporter.
TICK_DIRECTIONS = ("out", "in", "inout")

#: Orientation tokens for :class:`ReferenceLine`.
REFERENCE_ORIENTATIONS = ("h", "v")


_PALETTE = (
    "#1f77b4",
    "#d62728",
    "#2ca02c",
    "#9467bd",
    "#ff7f0e",
    "#17becf",
    "#8c564b",
    "#e377c2",
)


@dataclass
class PlotSpec:
    """One plotted series: a data source plus style."""

    source: str  # "Book1/Sheet1"
    x: str
    y: str
    yerr: str | None = None
    xerr: str | None = None
    style: PlotStyle = PlotStyle.LINE_SYMBOL
    color: str = ""
    line_width: float = 2.0
    symbol: str = "o"
    symbol_size: float = 7.0
    legend: str = ""
    y_axis: str = "left"  # "left" | "right" (secondary Y axis)
    line_style: str = "solid"  # one of LINE_STYLES
    z: str = ""  # colour/height column for Z_STYLES
    cmap: str = "viridis"  # colormap for colour-mapped / heatmap / contour styles
    fill: bool = False  # paint an area wash under the line
    fill_opacity: float = 0.15  # area wash opacity (0..1)
    hidden: bool = False  # hide series without deleting its data
    #: Bar geometry/export styling (data units; ``None`` = automatic).
    bar_width: float | None = None
    bar_offset: float = 0.0
    edge_color: str = ""
    edge_width: float = 0.0
    hatch: str = ""
    #: Grouped statistical plots (box/violin): grouping column and options.
    group: str = ""
    show_points: bool = True
    show_n: bool = True
    show_outliers: bool = False
    whisker: float = 1.5
    missing_groups: str = "omit_report"
    stats_test: str = "welch_holm"
    significance: bool = True
    show_stats_table: bool = False
    box_opacity: float = 0.22
    palette: str = "colorblind-8"
    #: Matrix/raster rendering options.
    interpolation: str = "none"
    origin: str = "lower"
    equal_aspect: bool = True
    show_colorbar: bool = True
    mask_hatch: bool = True
    #: 3-D surface fit overlay options.
    fit_surface: bool = False
    fit_model: str = ""
    show_ci: bool = False
    residual_colors: bool = False
    surface_opacity: float = 0.85

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "x": self.x,
            "y": self.y,
            "yerr": self.yerr,
            "xerr": self.xerr,
            "style": PlotStyle(self.style).value,
            "color": self.color,
            "line_width": self.line_width,
            "symbol": self.symbol,
            "symbol_size": self.symbol_size,
            "legend": self.legend,
            "y_axis": self.y_axis,
            "line_style": self.line_style,
            "z": self.z,
            "cmap": self.cmap,
            "fill": bool(self.fill),
            "fill_opacity": float(self.fill_opacity),
            "hidden": bool(self.hidden),
            "bar_width": self.bar_width,
            "bar_offset": float(self.bar_offset),
            "edge_color": self.edge_color,
            "edge_width": float(self.edge_width),
            "hatch": self.hatch,
            "group": self.group,
            "show_points": bool(self.show_points),
            "show_n": bool(self.show_n),
            "show_outliers": bool(self.show_outliers),
            "whisker": float(self.whisker),
            "missing_groups": self.missing_groups,
            "stats_test": self.stats_test,
            "significance": bool(self.significance),
            "show_stats_table": bool(self.show_stats_table),
            "box_opacity": float(self.box_opacity),
            "palette": self.palette,
            "interpolation": self.interpolation,
            "origin": self.origin,
            "equal_aspect": bool(self.equal_aspect),
            "show_colorbar": bool(self.show_colorbar),
            "mask_hatch": bool(self.mask_hatch),
            "fit_surface": bool(self.fit_surface),
            "fit_model": self.fit_model,
            "show_ci": bool(self.show_ci),
            "residual_colors": bool(self.residual_colors),
            "surface_opacity": float(self.surface_opacity),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> PlotSpec:
        style_raw = payload.get("style", PlotStyle.LINE_SYMBOL)
        if isinstance(style_raw, str) and style_raw.strip().lower() in (
            "box + points",
            "box+points",
            "box-points",
        ):
            style_raw = PlotStyle.BOX
        return cls(
            source=payload["source"],
            x=payload["x"],
            y=payload["y"],
            yerr=payload.get("yerr"),
            xerr=payload.get("xerr"),
            style=PlotStyle(style_raw),
            color=payload.get("color", ""),
            line_width=payload.get("line_width", 2.0),
            symbol=payload.get("symbol", "o"),
            symbol_size=payload.get("symbol_size", 7.0),
            legend=payload.get("legend", ""),
            y_axis=payload.get("y_axis", "left"),
            line_style=payload.get("line_style", "solid"),
            z=payload.get("z", ""),
            cmap=payload.get("cmap", "viridis"),
            fill=bool(payload.get("fill", False)),
            fill_opacity=float(payload.get("fill_opacity", 0.15)),
            hidden=bool(payload.get("hidden", False)),
            bar_width=(
                None
                if payload.get("bar_width") is None
                else float(payload["bar_width"])
            ),
            bar_offset=float(payload.get("bar_offset", 0.0) or 0.0),
            edge_color=str(payload.get("edge_color", "") or ""),
            edge_width=float(payload.get("edge_width", 0.0) or 0.0),
            hatch=str(payload.get("hatch", "") or ""),
            group=str(payload.get("group", "") or ""),
            show_points=bool(payload.get("show_points", True)),
            show_n=bool(payload.get("show_n", True)),
            show_outliers=bool(payload.get("show_outliers", False)),
            whisker=float(payload.get("whisker", 1.5) or 1.5),
            missing_groups=str(
                payload.get("missing_groups", "omit_report") or "omit_report"
            ),
            stats_test=str(payload.get("stats_test", "welch_holm") or "welch_holm"),
            significance=bool(payload.get("significance", True)),
            show_stats_table=bool(payload.get("show_stats_table", False)),
            box_opacity=float(payload.get("box_opacity", 0.22) or 0.22),
            palette=str(payload.get("palette", "colorblind-8") or "colorblind-8"),
            interpolation=str(payload.get("interpolation", "none") or "none"),
            origin=str(payload.get("origin", "lower") or "lower"),
            equal_aspect=bool(payload.get("equal_aspect", True)),
            show_colorbar=bool(payload.get("show_colorbar", True)),
            mask_hatch=bool(payload.get("mask_hatch", True)),
            fit_surface=bool(payload.get("fit_surface", False)),
            fit_model=str(payload.get("fit_model", "") or ""),
            show_ci=bool(payload.get("show_ci", False)),
            residual_colors=bool(payload.get("residual_colors", False)),
            surface_opacity=float(payload.get("surface_opacity", 0.85) or 0.85),
        )


@dataclass
class Annotation:
    """A text label placed on the figure at axes-fraction coordinates."""

    text: str = ""
    x: float = 0.05
    y: float = 0.95
    color: str = "#000000"
    size: float = 11.0
    bold: bool = False
    leader: bool = False
    leader_x: float | None = None
    leader_y: float | None = None
    #: Panel/layer index this annotation belongs to (0-based).
    panel: int = 0
    #: Optional background box colour (e.g. "#FFFFFF"); empty = no box.
    background: str = ""
    #: Wrap long text to the panel width; newlines are always preserved.
    wrap: bool = True
    align: str = "left"

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "x": self.x,
            "y": self.y,
            "color": self.color,
            "size": self.size,
            "bold": bool(self.bold),
            "leader": bool(self.leader),
            "leader_x": self.leader_x,
            "leader_y": self.leader_y,
            "panel": int(self.panel),
            "background": str(self.background or ""),
            "wrap": bool(self.wrap),
            "align": str(self.align or "left"),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Annotation:
        return cls(
            text=payload.get("text", ""),
            x=payload.get("x", 0.05),
            y=payload.get("y", 0.95),
            color=payload.get("color", "#000000"),
            size=payload.get("size", 11.0),
            bold=bool(payload.get("bold", False)),
            leader=bool(payload.get("leader", False)),
            leader_x=payload.get("leader_x"),
            leader_y=payload.get("leader_y"),
            panel=int(payload.get("panel", 0) or 0),
            background=str(payload.get("background", "") or ""),
            wrap=bool(payload.get("wrap", True)),
            align=str(payload.get("align", "left") or "left"),
        )


@dataclass
class ReferenceLine:
    """A horizontal or vertical guide line drawn across a layer's axes.

    ``orientation`` is ``"h"`` for a line at ``y = position`` or ``"v"`` for a line
    at ``x = position``. Reference lines are *not* data: they are never downsampled,
    never appear in the legend, and carry no worksheet source.
    """

    orientation: str = "h"
    position: float = 0.0
    color: str = "#888888"
    width: float = 1.5
    line_style: str = "dash"
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "orientation": self.orientation,
            "position": self.position,
            "color": self.color,
            "width": self.width,
            "line_style": self.line_style,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ReferenceLine:
        return cls(
            orientation=payload.get("orientation", "h"),
            position=payload.get("position", 0.0),
            color=payload.get("color", "#888888"),
            width=payload.get("width", 1.5),
            line_style=payload.get("line_style", "dash"),
            label=payload.get("label", ""),
        )


@dataclass
class Layer:
    """A plotting layer with its own axes configuration."""

    name: str = "Layer 1"
    plots: list[PlotSpec] = field(default_factory=list)
    ref_lines: list[ReferenceLine] = field(default_factory=list)
    x_scale: AxisScale = AxisScale.LINEAR
    y_scale: AxisScale = AxisScale.LINEAR
    x_label: str = ""
    y_label: str = ""
    y2_label: str = ""
    label_font_family: str = ""
    label_font_size: float = 12.0
    label_color: str = ""
    x_min: float | None = None
    x_max: float | None = None
    y_min: float | None = None
    y_max: float | None = None
    show_legend: bool = True
    minor_ticks: bool = True
    tick_direction: str = "out"
    #: "l" = default (L-shaped axes with light closing lines);
    #: "two-line" = only the left/bottom axis lines; "box" = full rectangle.
    axis_style: str = "l"
    axis_color: str = ""  # empty = theme ink
    axis_width: float = 1.4
    show_y_axis: bool = True  # hide ticks/labels/spine for clean stacked panels
    #: How the layer's Y values are drawn: "absolute" or "normalized" (0..1).
    y_mode: str = "absolute"
    z_label: str = "Value"  # colourbar / 3D z-axis label
    #: Per-panel title/subtitle (rendered above the panel plot).
    title: str = ""
    subtitle: str = ""
    #: Grid placement (zero-based); None row/col = auto-place row-major.
    grid_row: int | None = None
    grid_col: int | None = None
    grid_row_span: int = 1
    grid_col_span: int = 1
    #: Show X axis on this panel (stack auto-hides all but the bottom panel).
    show_x_axis: bool = True
    #: Custom categorical/tick labels.  Empty positions use 1..N.
    x_tick_labels: list[str] = field(default_factory=list)
    y_tick_labels: list[str] = field(default_factory=list)
    x_tick_positions: list[float] = field(default_factory=list)
    y_tick_positions: list[float] = field(default_factory=list)
    #: Legend: columns, anchor (auto/tl/tr/bl/br/tc/bc/outside) and paper-space
    #: x/y for explicit dragging (base 660x440 paper coordinates).
    legend_cols: int = 1
    legend_anchor: str = "auto"
    legend_x: float | None = None
    legend_y: float | None = None
    #: Date/time-aware X axis settings (applied when the X column is a Date).
    x_timezone: str = ""
    x_date_format: str = ""
    x_date_locale: str = ""
    x_tick_locator: str = "auto"
    missing_date_policy: str = "skip_report"

    def __setattr__(self, name: str, value: Any) -> None:
        """Keep axis scales as :class:`AxisScale` even when set from UI strings.

        Widgets store enum values as plain ``str`` (``"linear"``/``"log"``)
        when the enum subclasses ``str``; normalising here means every consumer
        (export, canvas, code generator) can rely on ``.value``.
        """
        if name in ("x_scale", "y_scale"):
            try:
                value = AxisScale(value)
            except (TypeError, ValueError):
                value = AxisScale.LINEAR
        if name == "y_mode":
            value = str(value or "absolute")
            if value not in Y_MODES:
                value = "absolute"
        if name == "tick_direction":
            value = str(value or "out").lower()
            if value in (
                "both",
                "inout",
                "in-out",
                "in_out",
                "inward + outward",
                "middle",
                "mid",
                "center",
            ):
                value = "inout"
            elif value in ("inward", "inside", "in"):
                value = "in"
            elif value in ("outward", "outside", "out"):
                value = "out"
            if value not in TICK_DIRECTIONS:
                value = "out"
        if name == "axis_style":
            value = str(value or "l").lower().strip()
            if value in (
                "default",
                "l-shape",
                "lshape",
                "open",
                "l_shape",
                "l-shape only",
                "l only",
            ):
                value = "l"
            elif value in (
                "two-line",
                "two_line",
                "twoline",
                "two line",
                "two-line axes",
                "two line axes",
            ):
                value = "two-line"
            elif value in (
                "rectangle",
                "rectangle axes",
                "closed",
                "full",
                "frame",
                "box",
                "full closed rectangle",
                "closed rectangle",
            ):
                value = "box"
            if value not in ("l", "box", "two-line"):
                value = "l"
        super().__setattr__(name, value)

    def add_plot(self, spec: PlotSpec) -> PlotSpec:
        self.plots.append(spec)
        return spec

    def remove_plot(self, spec: PlotSpec) -> int:
        index = self.plots.index(spec)
        del self.plots[index]
        return index

    def add_ref_line(self, line: ReferenceLine) -> ReferenceLine:
        self.ref_lines.append(line)
        return line

    def remove_ref_line(self, line: ReferenceLine) -> int:
        index = self.ref_lines.index(line)
        del self.ref_lines[index]
        return index

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "plots": [p.to_dict() for p in self.plots],
            "ref_lines": [r.to_dict() for r in self.ref_lines],
            "x_scale": AxisScale(self.x_scale).value,
            "y_scale": AxisScale(self.y_scale).value,
            "x_label": self.x_label,
            "y_label": self.y_label,
            "y2_label": self.y2_label,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "show_legend": self.show_legend,
            "minor_ticks": self.minor_ticks,
            "tick_direction": self.tick_direction,
            "axis_style": self.axis_style,
            "axis_color": self.axis_color,
            "axis_width": self.axis_width,
            "show_y_axis": self.show_y_axis,
            "y_mode": self.y_mode,
            "z_label": self.z_label,
            "label_font_family": self.label_font_family,
            "label_font_size": self.label_font_size,
            "label_color": self.label_color,
            "title": self.title,
            "subtitle": self.subtitle,
            "grid_row": self.grid_row,
            "grid_col": self.grid_col,
            "grid_row_span": int(self.grid_row_span or 1),
            "grid_col_span": int(self.grid_col_span or 1),
            "show_x_axis": bool(self.show_x_axis),
            "x_tick_labels": [str(v) for v in self.x_tick_labels],
            "y_tick_labels": [str(v) for v in self.y_tick_labels],
            "x_tick_positions": [float(v) for v in self.x_tick_positions],
            "y_tick_positions": [float(v) for v in self.y_tick_positions],
            "legend_cols": int(self.legend_cols or 1),
            "legend_anchor": str(self.legend_anchor or "auto"),
            "legend_x": self.legend_x,
            "legend_y": self.legend_y,
            "x_timezone": str(self.x_timezone or ""),
            "x_date_format": str(self.x_date_format or ""),
            "x_date_locale": str(self.x_date_locale or ""),
            "x_tick_locator": str(self.x_tick_locator or "auto"),
            "missing_date_policy": str(self.missing_date_policy or "skip_report"),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Layer:
        layer = cls(payload.get("name", "Layer 1"))
        layer.plots = [PlotSpec.from_dict(p) for p in payload.get("plots", [])]
        layer.ref_lines = [
            ReferenceLine.from_dict(r) for r in payload.get("ref_lines", [])
        ]
        layer.x_scale = AxisScale(payload.get("x_scale", "linear"))
        layer.y_scale = AxisScale(payload.get("y_scale", "linear"))
        layer.x_label = payload.get("x_label", "")
        layer.y_label = payload.get("y_label", "")
        layer.y2_label = payload.get("y2_label", "")
        layer.x_min = payload.get("x_min")
        layer.x_max = payload.get("x_max")
        layer.y_min = payload.get("y_min")
        layer.y_max = payload.get("y_max")
        layer.show_legend = payload.get("show_legend", True)
        layer.minor_ticks = payload.get("minor_ticks", True)
        layer.show_y_axis = bool(payload.get("show_y_axis", True))
        layer.y_mode = str(payload.get("y_mode", "absolute") or "absolute")
        td = payload.get("tick_direction", "out")
        if td == "both":
            td = "inout"
        layer.tick_direction = td
        layer.axis_style = payload.get("axis_style", payload.get("border_style", "l"))
        layer.axis_color = str(payload.get("axis_color", "") or "")
        layer.axis_width = float(payload.get("axis_width", 1.4) or 1.4)
        layer.z_label = payload.get("z_label", "Value")
        layer.label_font_family = payload.get("label_font_family", "")
        layer.label_font_size = payload.get("label_font_size", 12.0)
        layer.label_color = payload.get("label_color", "")
        layer.title = str(payload.get("title", "") or "")
        layer.subtitle = str(payload.get("subtitle", "") or "")
        raw_row = payload.get("grid_row")
        raw_col = payload.get("grid_col")
        layer.grid_row = None if raw_row is None else int(raw_row)
        layer.grid_col = None if raw_col is None else int(raw_col)
        layer.grid_row_span = max(1, int(payload.get("grid_row_span", 1) or 1))
        layer.grid_col_span = max(1, int(payload.get("grid_col_span", 1) or 1))
        layer.show_x_axis = bool(payload.get("show_x_axis", True))
        layer.x_tick_labels = [str(v) for v in (payload.get("x_tick_labels") or [])]
        layer.y_tick_labels = [str(v) for v in (payload.get("y_tick_labels") or [])]
        layer.x_tick_positions = [
            float(v) for v in (payload.get("x_tick_positions") or [])
        ]
        layer.y_tick_positions = [
            float(v) for v in (payload.get("y_tick_positions") or [])
        ]
        layer.legend_cols = max(1, int(payload.get("legend_cols", 1) or 1))
        layer.legend_anchor = str(payload.get("legend_anchor", "auto") or "auto")
        lx = payload.get("legend_x")
        ly = payload.get("legend_y")
        layer.legend_x = None if lx is None else float(lx)
        layer.legend_y = None if ly is None else float(ly)
        layer.x_timezone = str(payload.get("x_timezone", "") or "")
        layer.x_date_format = str(payload.get("x_date_format", "") or "")
        layer.x_date_locale = str(payload.get("x_date_locale", "") or "")
        layer.x_tick_locator = str(payload.get("x_tick_locator", "auto") or "auto")
        layer.missing_date_policy = str(
            payload.get("missing_date_policy", "skip_report") or "skip_report"
        )
        return layer

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"Layer(name={self.name!r}, plots={len(self.plots)})"


@dataclass
class Inset:
    """A nested axes view placed on a composed figure (mm page coordinates).

    ``source_graph`` names another graph to render inside the inset; when empty
    the inset is a zoomed view of ``linked_panel`` (or the first panel) in the
    owning graph. ``linked_panel`` shares the X (and optionally Y) range with a
    main panel; ``x_min/x_max/y_min/y_max`` override limits when set.
    """

    id: str = ""
    name: str = ""
    source_graph: str = ""
    source_panel: int = 0
    title: str = ""
    x_mm: float = 0.0
    y_mm: float = 0.0
    w_mm: float = 40.0
    h_mm: float = 30.0
    x_min: float | None = None
    x_max: float | None = None
    y_min: float | None = None
    y_max: float | None = None
    linked_panel: int | None = None
    share_x: bool = True
    share_y: bool = False
    clip: bool = True
    show_axes: bool = True
    show_legend: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "source_graph": self.source_graph,
            "source_panel": int(self.source_panel),
            "title": self.title,
            "x_mm": float(self.x_mm),
            "y_mm": float(self.y_mm),
            "w_mm": float(self.w_mm),
            "h_mm": float(self.h_mm),
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "linked_panel": self.linked_panel,
            "share_x": bool(self.share_x),
            "share_y": bool(self.share_y),
            "clip": bool(self.clip),
            "show_axes": bool(self.show_axes),
            "show_legend": bool(self.show_legend),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Inset:
        def _opt_float(key: str) -> float | None:
            value = payload.get(key)
            return None if value is None else float(value)

        raw_panel = payload.get("linked_panel")
        return cls(
            id=str(payload.get("id", "") or ""),
            name=str(payload.get("name", "") or ""),
            source_graph=str(payload.get("source_graph", "") or ""),
            source_panel=int(payload.get("source_panel", 0) or 0),
            title=str(payload.get("title", "") or ""),
            x_mm=float(payload.get("x_mm", 0.0) or 0.0),
            y_mm=float(payload.get("y_mm", 0.0) or 0.0),
            w_mm=float(payload.get("w_mm", 40.0) or 40.0),
            h_mm=float(payload.get("h_mm", 30.0) or 30.0),
            x_min=_opt_float("x_min"),
            x_max=_opt_float("x_max"),
            y_min=_opt_float("y_min"),
            y_max=_opt_float("y_max"),
            linked_panel=None if raw_panel is None else int(raw_panel),
            share_x=bool(payload.get("share_x", True)),
            share_y=bool(payload.get("share_y", False)),
            clip=bool(payload.get("clip", True)),
            show_axes=bool(payload.get("show_axes", True)),
            show_legend=bool(payload.get("show_legend", False)),
        )


class Graph:
    """A figure: a stack of layers sharing a canvas."""

    def __init__(self, name: str = "Graph1", title: str = "") -> None:
        self.name = name
        self.title = title
        self.subtitle: str = ""
        self.title_font_family: str = ""
        self.title_font_size: float = 14.0
        self.title_color: str = ""
        self.graph_type: str = GraphType.SIMPLE.value
        self.layout_rows: int = 1
        self.layout_cols: int = 1
        #: Space between panels, as a percentage of a panel's size (grid/x-twin).
        self.panel_gap_x: float = 12.0
        self.panel_gap_y: float = 12.0
        #: Vertical offset between stacked panels (the "Y delta" of a stack).
        self.y_delta: float = 0.0
        #: Distance between two bands of a stacked-line figure, in band units.
        self.stack_offset: float = 1.2
        #: Draw the axis grid lines. Off by default: a clean figure is what a
        #: journal wants, and the grid is one click away in the canvas tools.
        self.show_grid: bool = False
        self.layers: list[Layer] = [Layer()]
        self.annotations: list[Annotation] = []
        self.journal_preset: str = ""
        self.plot_theme: str = ""
        #: Optional WYSIWYG frontend geometry overrides (GPUI branch). Kept
        #: as plain JSON-compatible data so projects round-trip without the
        #: frontend installed; empty for projects created elsewhere.
        self.layout: dict[str, Any] = {}
        #: Nested inset panels and page-level composition template.
        self.insets: list[Inset] = []
        self.composition: dict[str, Any] = {}
        self.show_panel_labels: bool = False

    def add_layer(self, layer: Layer | None = None) -> Layer:
        layer = layer or Layer(f"Layer {len(self.layers) + 1}")
        self.layers.append(layer)
        self.sync_layout()
        return layer

    def remove_layer(self, layer: Layer) -> int:
        index = self.layers.index(layer)
        del self.layers[index]
        self.sync_layout()
        return index

    def sync_layout(self) -> None:
        """Recompute ``layout_rows``/``layout_cols`` from the graph type.

        Simple and Double-Y graphs use a single panel; a Stack lays its layers
        out in one column; an X-Twin lays them out in one row; a Grid keeps the
        user's explicit rows/columns. This keeps the number of panels in step
        with the number of layers as layers are added or removed.
        """
        try:
            gtype = GraphType(getattr(self, "graph_type", GraphType.SIMPLE.value))
        except ValueError:
            gtype = GraphType.SIMPLE
        layers = max(1, len(self.layers))
        if gtype == GraphType.STACK:
            self.layout_rows, self.layout_cols = layers, 1
        elif gtype == GraphType.STACK_LINE:
            # One panel holds every band: the layers are the curves, not the
            # panels.
            self.layout_rows, self.layout_cols = 1, 1
        elif gtype == GraphType.X_TWIN:
            self.layout_rows, self.layout_cols = 1, layers
        elif gtype == GraphType.GRID:
            self.layout_rows = max(1, int(self.layout_rows or 1))
            self.layout_cols = max(1, int(self.layout_cols or 1))
        else:
            self.layout_rows, self.layout_cols = 1, 1

    @property
    def first_layer(self) -> Layer:
        if not self.layers:
            self.layers.append(Layer())
        return self.layers[0]

    @property
    def num_layers(self) -> int:
        return len(self.layers)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "subtitle": self.subtitle,
            "title_font_family": self.title_font_family,
            "title_font_size": self.title_font_size,
            "title_color": self.title_color,
            "graph_type": self.graph_type,
            "layout_rows": self.layout_rows,
            "layout_cols": self.layout_cols,
            "panel_gap_x": self.panel_gap_x,
            "panel_gap_y": self.panel_gap_y,
            "y_delta": self.y_delta,
            "stack_offset": self.stack_offset,
            "show_grid": self.show_grid,
            "layers": [layer.to_dict() for layer in self.layers],
            "annotations": [a.to_dict() for a in self.annotations],
            "journal_preset": self.journal_preset,
            "plot_theme": self.plot_theme,
            "layout": copy.deepcopy(self.layout),
            "insets": [inset.to_dict() for inset in self.insets],
            "composition": copy.deepcopy(self.composition),
            "show_panel_labels": bool(self.show_panel_labels),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Graph:
        graph = cls(payload.get("name", "Graph1"), payload.get("title", ""))
        graph.subtitle = str(payload.get("subtitle", "") or "")
        graph.title_font_family = payload.get("title_font_family", "")
        graph.title_font_size = payload.get("title_font_size", 14.0)
        graph.title_color = payload.get("title_color", "")
        graph.graph_type = payload.get("graph_type", GraphType.SIMPLE.value)
        graph.layout_rows = int(payload.get("layout_rows", 1) or 1)
        graph.layout_cols = int(payload.get("layout_cols", 1) or 1)
        graph.panel_gap_x = float(payload.get("panel_gap_x", 12.0))
        graph.panel_gap_y = float(payload.get("panel_gap_y", 12.0))
        graph.y_delta = float(payload.get("y_delta", 0.0))
        graph.stack_offset = float(payload.get("stack_offset", 1.2))
        graph.show_grid = bool(payload.get("show_grid", False))
        layers = [Layer.from_dict(item) for item in payload.get("layers", [])]
        if layers:
            graph.layers = layers
        graph.annotations = [
            Annotation.from_dict(a) for a in payload.get("annotations", [])
        ]
        graph.journal_preset = payload.get("journal_preset", "")
        graph.plot_theme = payload.get("plot_theme", "")
        raw_layout = payload.get("layout", {})
        graph.layout = copy.deepcopy(raw_layout) if isinstance(raw_layout, dict) else {}
        graph.insets = [
            Inset.from_dict(item)
            for item in (payload.get("insets") or [])
            if isinstance(item, dict)
        ]
        raw_composition = payload.get("composition", {})
        graph.composition = (
            copy.deepcopy(raw_composition) if isinstance(raw_composition, dict) else {}
        )
        graph.show_panel_labels = bool(payload.get("show_panel_labels", False))
        return graph

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"Graph(name={self.name!r}, layers={self.num_layers})"


def next_annotation_position(graph: Graph) -> tuple[float, float]:
    """A free-ish axes-fraction spot for a newly added annotation.

    Repeated "Annotate on graph" clicks used to place every label at exactly
    ``(0.05, 0.95)``. Stagger successive labels downward (then wrap into a
    second column) so they stay readable and individually selectable.
    """
    count = len(getattr(graph, "annotations", []))
    if count == 0:
        return 0.05, 0.95
    row = count % 10
    col = count // 10
    x = min(0.85, 0.05 + 0.04 * (col % 6))
    y = max(0.08, 0.95 - 0.085 * row)
    return round(x, 4), round(y, 4)
