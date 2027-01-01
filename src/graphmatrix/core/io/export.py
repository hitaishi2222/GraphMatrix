"""Publication-quality graph export (M4) via matplotlib.

The live canvas uses pyqtgraph, but export goes through matplotlib's vector
backends for font-embedded PDF/SVG/EPS and high-DPI raster output. Both render
the *same* resolved series (``core.plotting``) with the same style mapping.
"""

from __future__ import annotations

import contextlib
import math
import textwrap
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from graphmatrix.log import get_logger

from ..bands import band_baselines, layer_band_transform, layer_is_normalized
from ..gpui_layout_export import (
    MIN_FONT_SIZE,
    LayoutOverride,
    figure_delta,
    wysiwyg_overrides,
)
from ..grid import resolve_grid
from ..journals import export_rcparams, figure_size
from ..model import Z_STYLES, AxisScale, Graph, PlotStyle, Project, is_3d_style
from ..plot_themes import (
    DEFAULT_PALETTE,
    palette_for_theme,
    resolve_theme,
    series_color,
)
from ..plotting import auto_axis_labels, grid_xyz, resolve_layer_plots

log = get_logger(__name__)

#: Plot-theme (canvas) colours live in ``core.plot_themes`` so the live canvas
#: and this exporter cannot drift apart.

_FORMATS = {".pdf", ".svg", ".eps", ".png", ".tif", ".tiff", ".jpg", ".jpeg"}

#: Human-readable list of the formats users may export to.
SUPPORTED_FORMATS = ("pdf", "svg", "eps", "png", "tif", "jpg")

#: GraphMatrix line-style token -> matplotlib linestyle.
_LINESTYLES = {
    "solid": "-",
    "dash": "--",
    "dot": ":",
    "double-dash": (0, (7, 3, 7, 7)),
    "dashdot": "-.",
    "longdash": (0, (8, 3)),
}


def _linestyle(name: str) -> object:
    return _LINESTYLES.get((name or "solid").lower(), "-")


def _axis_is_log(value: object) -> bool:
    """True when an axis-scale value means "log" (enum or plain string)."""
    try:
        return AxisScale(value).value == "log"
    except (TypeError, ValueError):
        return False


def export_graph(
    graph: Graph,
    project: Project,
    path: str | Path,
    *,
    width_mm: float | None = None,
    height_mm: float | None = None,
    dpi: int = 300,
    transparent: bool = False,
    preset: str | None = None,
    theme: str = "",
    aspect: float | None = None,
    scale: float = 1.0,
    white_background: bool = False,
    view_limits: dict[int, tuple[float, float, float, float]] | None = None,
    show_grid: bool | None = None,
) -> Path:
    """Render a graph to a file.

    ``theme`` is the application preset the canvas follows (the graph's own
    ``plot_theme`` wins over it), so the exported figure looks like the
    preview. ``aspect`` (``width / height``) overrides the requested height so
    the file can keep the on-screen proportions. ``scale`` shrinks the
    typography, line widths and markers by that factor, which is what keeps a
    small export looking like a big on-screen canvas.

    ``white_background`` forces the print-safe palette (white paper, black
    ink). A dark application theme otherwise produces a black-background
    figure, which is fine on screen but unusable in a paper.

    ``view_limits`` maps a layer index to the limits
    ``(x_min, x_max, y_min, y_max)`` of the view on screen. Passing them
    keeps the "what you see is what you get" rule for a figure that was
    zoomed or panned.

    ``show_grid`` draws the axis grid lines. ``None`` follows the graph's own
    ``show_grid`` (off by default), so an export normally looks like the
    preview; the export dialog passes an explicit choice.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib as mpl
    import matplotlib.pyplot as plt

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    preset_name = preset if preset is not None else getattr(graph, "journal_preset", "")
    raw_layout = getattr(graph, "layout", None)
    if not isinstance(raw_layout, dict):
        raw_layout = {}
    if width_mm is None and raw_layout.get("width_mm") is not None:
        with contextlib.suppress(TypeError, ValueError):
            width_mm = float(raw_layout["width_mm"])
    if height_mm is None and raw_layout.get("height_mm") is not None:
        with contextlib.suppress(TypeError, ValueError):
            height_mm = float(raw_layout["height_mm"])
    if preset_name:
        p_width, p_height = figure_size(preset_name)
        if width_mm is None:
            width_mm = p_width
        if height_mm is None:
            height_mm = p_height
    width_mm = 100.0 if width_mm is None else width_mm
    if aspect:
        height_mm = width_mm / max(0.05, float(aspect))
    height_mm = 75.0 if height_mm is None else height_mm
    figsize = (width_mm / 25.4, height_mm / 25.4)

    rc = export_rcparams(preset_name) if preset_name else _scaled_rcparams(scale)
    use_3d = any(
        is_3d_style(spec.style)
        for graph_layer in graph.layers
        for spec in graph_layer.plots
    )
    with mpl.rc_context(rc):
        fig = plt.figure(figsize=figsize, dpi=dpi)
        _use_constrained_layout(fig, graph)
        rows = max(1, int(getattr(graph, "layout_rows", 1) or 1))
        cols = max(1, int(getattr(graph, "layout_cols", 1) or 1))
        gtype = str(getattr(graph, "graph_type", "") or "simple")
        if gtype == "stack-line":
            # Every band of a stacked-line figure shares the one panel.
            rows, cols = 1, 1
        if use_3d:
            axes = [fig.add_subplot(111, projection="3d")]
        elif gtype == "grid":
            try:
                eff_rows, eff_cols, placements = resolve_grid(graph, strict=False)
            except Exception:  # noqa: BLE001 - keep fallback
                eff_rows, eff_cols = rows, cols
                from ..grid import PanelPlacement

                placements = [
                    PanelPlacement(i // max(1, cols), i % max(1, cols), 1, 1)
                    for i in range(len(graph.layers))
                ]
            if eff_rows * eff_cols > 1:
                gs = fig.add_gridspec(eff_rows, eff_cols)
                axes = []
                for idx, placement in enumerate(placements):
                    if idx >= len(graph.layers):
                        break
                    axes.append(
                        fig.add_subplot(
                            gs[
                                placement.row : placement.row_end,
                                placement.col : placement.col_end,
                            ]
                        )
                    )
            else:
                axes = [fig.add_subplot(111)]
        elif rows * cols > 1:
            grid = fig.subplots(rows, cols, squeeze=False)
            axes = [ax for row in grid for ax in row]
        else:
            axes = [fig.add_subplot(111)]
        view3d = None
        raw_layout = getattr(graph, "layout", None)
        if isinstance(raw_layout, dict) and isinstance(raw_layout.get("view3d"), dict):
            view3d = raw_layout["view3d"]
        for _ax in axes:
            if hasattr(_ax, "view_init"):
                elev = 30.0
                azim = -60.0
                if view3d is not None:
                    with contextlib.suppress(TypeError, ValueError):
                        elev = max(
                            -89.0, min(89.0, float(view3d.get("elevation", elev)))
                        )
                        azim = float(view3d.get("azimuth", azim))
                _ax.view_init(elev=elev, azim=azim)
        plot_theme = getattr(graph, "plot_theme", "")
        if white_background:
            # Print request: white paper, black ink, whatever the app looks like.
            bg, fg, grid_alpha = resolve_theme("plot-publication")
        elif plot_theme:
            # An explicit per-graph theme wins.
            bg, fg, grid_alpha = resolve_theme(plot_theme)
        elif preset_name:
            # A journal preset is a publication request: white paper, black ink.
            bg, fg, grid_alpha = resolve_theme("plot-publication")
        elif theme:
            bg, fg, grid_alpha = resolve_theme("", theme)
        else:
            # Default matches the GPUI paper canvas (light publication page),
            # so an export with no explicit theme looks like the preview.
            bg, fg, grid_alpha = ("#FCFCF8", "#18222F", 0.12)
        palette = palette_for_theme(plot_theme) if plot_theme else DEFAULT_PALETTE
        _render_figure(
            fig,
            axes,
            graph,
            project,
            (bg, fg, grid_alpha),
            scale,
            view_limits=view_limits,
            palette=palette,
        )
        _apply_theme(
            fig,
            bg,
            fg,
            grid_alpha,
            getattr(graph, "show_grid", False) if show_grid is None else show_grid,
        )
        _layout_export_labels(fig, axes, graph, scale)
        fmt = path.suffix.lower().lstrip(".") if path.suffix else "pdf"
        if fmt == "tiff":
            fmt = "tif"
        elif fmt == "jpeg":
            fmt = "jpg"
        if fmt not in SUPPORTED_FORMATS:
            plt.close(fig)
            supported = ", ".join(f".{f}" for f in SUPPORTED_FORMATS)
            raise ValueError(
                f"Unsupported export format '.{fmt}'. Choose one of: {supported}."
            )
        fig.savefig(path, format=fmt, dpi=dpi, transparent=transparent)
        plt.close(fig)
    return path


def _use_constrained_layout(fig, graph: Graph) -> None:
    """Let matplotlib lay the panels out without label collisions.

    The constrained-layout engine reserves the space each panel's tick
    labels, axis labels and legend need, so a figure exported at print size
    (where the panels are small) never draws one panel's labels on top of
    its neighbour. The panel gaps of the graph are passed on as the spacing
    between the panels, so the layout still follows the user's settings.
    """
    gap_x = max(0.0, float(getattr(graph, "panel_gap_x", 12.0) or 0.0) / 100.0)
    gap_y = max(0.0, float(getattr(graph, "panel_gap_y", 12.0) or 0.0) / 100.0)
    try:
        fig.set_layout_engine("constrained", wspace=gap_x, hspace=gap_y)
    except Exception as exc:  # noqa: BLE001 - very old matplotlib
        log.debug("constrained layout unavailable: %s", exc)


def _share_y_for_twins(fig, axes, graph: Graph) -> None:
    """Give every panel of an X-Twin graph the same Y range.

    An X-Twin is defined by panels that share their Y axis, so the panels
    must be scaled to the same data range - otherwise the two halves of the
    figure cannot be compared by eye.
    """
    if str(getattr(graph, "graph_type", "")) != "x-twin":
        return
    low = None
    high = None
    for ax in axes:
        try:
            bottom, top = ax.get_ylim()
        except Exception as exc:  # noqa: BLE001 - axes may not be scaled yet
            log.debug("no Y limits yet for an X-Twin panel: %s", exc)
            continue
        low = bottom if low is None else min(low, bottom)
        high = top if high is None else max(high, top)
    if low is None or high is None or low == high:
        return
    for ax in axes:
        try:
            ax.set_ylim(low, high)
        except Exception as exc:  # noqa: BLE001 - leave that panel alone
            log.debug("could not share the Y range: %s", exc)
            continue


def _scaled_rcparams(scale: float) -> dict[str, Any]:
    """matplotlib defaults scaled to the exported figure.

    Font sizes, line widths and marker sizes are absolute (points), so a
    100 mm export of a figure that fills the screen would look completely
    different unless they are scaled with the page.
    """
    factor = max(0.05, float(scale or 1.0))
    if abs(factor - 1.0) < 1e-6:
        return {}
    return {
        "font.size": 10.0 * factor,
        "axes.labelsize": 10.0 * factor,
        "axes.titlesize": 10.0 * factor,
        "xtick.labelsize": 10.0 * factor,
        "ytick.labelsize": 10.0 * factor,
        "legend.fontsize": 10.0 * factor,
        "lines.linewidth": 1.5 * factor,
        "lines.markersize": 6.0 * factor,
        "axes.linewidth": 0.8 * factor,
    }


def _apply_theme(
    fig, bg: str, fg: str, grid_alpha: float, show_grid: bool = False
) -> None:
    """Apply the canvas theme to a rendered figure.

    The live canvas draws the same background, foreground, grid and legend
    colours, so the exported file looks like the preview.
    """
    fig.patch.set_facecolor(bg)
    for ax in fig.axes:
        ax.set_facecolor(bg)
        axis_tick_color = getattr(ax, "_gm_axis_color", fg)
        ax.tick_params(colors=axis_tick_color)
        for axis in (ax.xaxis, ax.yaxis):
            if axis.label is not None:
                custom = getattr(axis.label, "_gm_custom_color", None)
                axis.label.set_color(custom or fg)
        if ax.title is not None:
            ax.title.set_color(fg)
        for spine in ax.spines.values():
            custom = getattr(spine, "_gm_custom_color", None)
            spine.set_color(custom or fg)
        if show_grid:
            ax.grid(True, alpha=grid_alpha, color=fg)
        else:
            ax.grid(False)
        leg = ax.get_legend()
        if leg is not None:
            for text in leg.get_texts():
                text.set_color(fg)


def _render_figure(
    fig,
    axes,
    graph: Graph,
    project: Project,
    colors: tuple[str, str, float],
    scale: float = 1.0,
    view_limits: dict[int, tuple[float, float, float, float]] | None = None,
    palette: tuple[str, ...] | None = None,
) -> None:
    """Draw each layer onto its own panel, honouring the graph's layout type."""
    if not axes:
        return
    _bg, fg, _grid = colors
    factor = max(0.05, float(scale or 1.0))
    single_panel = len(axes) == 1
    graph_type = getattr(graph, "graph_type", "simple")
    right_axes: dict[int, object] = {}
    offset_panels = graph_type in ("stack", "x-twin")
    y_delta = float(getattr(graph, "y_delta", 0.0) or 0.0)
    stack_line = graph_type == "stack-line"
    overrides = wysiwyg_overrides(graph)
    fig_width_in, fig_height_in = (0.0, 0.0)
    if overrides:
        try:
            size_inches = fig.get_size_inches()
            fig_width_in, fig_height_in = (
                float(size_inches[0]),
                float(size_inches[1]),
            )
        except Exception as exc:  # noqa: BLE001 - mocked/old figures
            log.debug("figure size unavailable for layout overrides: %s", exc)
            fig_width_in, fig_height_in = 6.4, 4.8

    # A stacked-line figure draws every layer as a band of the one panel.
    resolved_layers = [resolve_layer_plots(project, layer) for layer in graph.layers]
    layer_transform: dict[int, object] = {}
    layer_err_factor: dict[int, float] = {}
    band_base: dict[int, float] = {}
    if stack_line:
        heights: list[float] = []
        for index, layer in enumerate(graph.layers):
            values = (
                np.concatenate(
                    [
                        np.asarray(data.y, dtype=float)
                        for _, _, data in resolved_layers[index]
                    ]
                )
                if resolved_layers[index]
                else np.array([], dtype=float)
            )
            transform, height, err_factor = layer_band_transform(
                values,
                mode=str(getattr(layer, "y_mode", "absolute") or "absolute"),
                log=_axis_is_log(layer.y_scale),
            )
            layer_transform[index] = transform
            layer_err_factor[index] = err_factor
            heights.append(height)
        pitch = float(getattr(graph, "stack_offset", 1.2) or 1.2)
        for index, base in enumerate(band_baselines(heights, pitch)):
            band_base[index] = base
    else:
        # A normalized layer in any other layout draws 0..1 over its own range;
        # the canvas does this for every layout, so the export must too.
        for index, layer in enumerate(graph.layers):
            if not layer_is_normalized(layer) or _axis_is_log(layer.y_scale):
                continue
            values = (
                np.concatenate(
                    [
                        np.asarray(data.y, dtype=float)
                        for _, _, data in resolved_layers[index]
                    ]
                )
                if resolved_layers[index]
                else np.array([], dtype=float)
            )
            transform, _height, err_factor = layer_band_transform(
                values, mode="normalized", log=False
            )
            layer_transform[index] = transform
            layer_err_factor[index] = err_factor

    for panel_index, layer in enumerate(graph.layers):
        axis_index = 0 if single_panel else min(panel_index, len(axes) - 1)
        ax_left = axes[axis_index]
        ax_right = right_axes.get(axis_index)
        offset = panel_index * y_delta if offset_panels else 0.0
        base = band_base.get(panel_index, 0.0)

        if _axis_is_log(layer.x_scale):
            ax_left.set_xscale("log")
        if _axis_is_log(layer.y_scale) and not stack_line:
            ax_left.set_yscale("log")
            if ax_right is not None:
                ax_right.set_yscale("log")

        transform = layer_transform.get(panel_index)
        err_factor = layer_err_factor.get(panel_index, 1.0)
        for plot_index, spec, data in resolved_layers[panel_index]:
            if getattr(spec, "hidden", False):
                continue
            # Every band of a stacked-line figure is another curve, so the
            # bands take the palette colours one after the other.
            color = spec.color or series_color(
                (panel_index if stack_line else 0) + plot_index,
                palette,
            )
            if color and not str(color).startswith("#"):
                color = f"#{color}"
            _z_label = (
                getattr(layer, "z_label", "") or getattr(data, "z_label", "") or "Value"
            )
            drawn = data
            if transform is not None:
                drawn = replace(data, y=transform(np.asarray(data.y, dtype=float)))
                if data.yerr is not None and err_factor != 1.0:
                    drawn = replace(
                        drawn, yerr=np.asarray(data.yerr, dtype=float) * err_factor
                    )
            if getattr(spec, "y_axis", "left") == "right" and not stack_line:
                if ax_right is None:
                    ax_right = ax_left.twinx()
                    right_axes[axis_index] = ax_right
                    if _axis_is_log(layer.y_scale):
                        ax_right.set_yscale("log")
                _draw(
                    ax_right,
                    spec,
                    drawn,
                    color,
                    fig=fig,
                    z_label=_z_label,
                    y_offset=offset + base,
                    scale=factor,
                )
            else:
                _draw(
                    ax_left,
                    spec,
                    drawn,
                    color,
                    fig=fig,
                    z_label=_z_label,
                    y_offset=offset + base,
                    scale=factor,
                )

        label_kwargs = {}
        if getattr(layer, "label_font_family", ""):
            label_kwargs["fontfamily"] = layer.label_font_family
        label_kwargs["fontsize"] = (
            getattr(layer, "label_font_size", 12.0) or 12.0
        ) * factor
        custom_label_color = getattr(layer, "label_color", "")
        if custom_label_color:
            label_kwargs["color"] = custom_label_color

        def _tag_label_color(label, color=custom_label_color) -> None:
            if color and label is not None:
                label._gm_custom_color = color

        x_label, y_label = auto_axis_labels(project, layer)
        last_panel = panel_index == len(graph.layers) - 1
        if graph_type == "stack" and not last_panel:
            # A stack shares one X axis: the upper panels hide theirs, exactly
            # as the live canvas does.
            ax_left.tick_params(axis="x", which="both", bottom=False, labelbottom=False)
            ax_left.spines["bottom"].set_visible(False)
            ax_left.xaxis.label.set_visible(False)
        if x_label and not (graph_type == "stack" and not last_panel):
            ax_left.set_xlabel(x_label, **label_kwargs)
            _tag_label_color(ax_left.xaxis.label)
        # The bands of a stacked-line figure are relative, so the shared Y axis
        # of such a figure carries no unit.
        if (
            y_label
            and not (graph_type == "x-twin" and panel_index != 0)
            and not stack_line
        ):
            ax_left.set_ylabel(y_label, **label_kwargs)
            _tag_label_color(ax_left.yaxis.label)
        if layer.y2_label and ax_right is not None:
            ax_right.set_ylabel(layer.y2_label, **label_kwargs)
            _tag_label_color(ax_right.yaxis.label)

        if layer.x_min is not None or layer.x_max is not None:
            ax_left.set_xlim(left=layer.x_min, right=layer.x_max)
        if not stack_line and (layer.y_min is not None or layer.y_max is not None):
            ax_left.set_ylim(bottom=layer.y_min, top=layer.y_max)

        # Per-panel title/subtitle.
        panel_title = str(getattr(layer, "title", "") or "").strip()
        panel_subtitle = str(getattr(layer, "subtitle", "") or "").strip()
        if panel_title:
            ax_left.set_title(
                panel_title,
                loc="left",
                fontsize=max(6.0, 10.5 * factor),
                fontweight=600,
                color=fg,
                pad=4.0,
            )
        if panel_subtitle:
            ax_left.text(
                0.0,
                1.015 if not panel_title else 1.10,
                panel_subtitle,
                transform=ax_left.transAxes,
                ha="left",
                va="bottom",
                fontsize=max(5.5, 8.0 * factor),
                color=fg,
            )

        # Custom categorical/tick labels.
        for axis_name, ax_target in (
            ("x", ax_left),
            ("y", ax_left),
        ):
            labels_custom = list(getattr(layer, f"{axis_name}_tick_labels", []) or [])
            positions_custom = list(
                getattr(layer, f"{axis_name}_tick_positions", []) or []
            )
            if labels_custom:
                if not positions_custom:
                    positions_custom = [float(i + 1) for i in range(len(labels_custom))]
                try:
                    if axis_name == "x":
                        ax_target.set_xticks(positions_custom)
                        ax_target.set_xticklabels(labels_custom)
                    else:
                        ax_target.set_yticks(positions_custom)
                        ax_target.set_yticklabels(labels_custom)
                except Exception as exc:  # noqa: BLE001
                    log.debug("ignored custom tick labels: %s", exc)
        # Respect hidden X-axis on arbitrary grid panels (stack handled above).
        if graph_type == "grid" and not bool(getattr(layer, "show_x_axis", True)):
            ax_left.tick_params(axis="x", which="both", bottom=False, labelbottom=False)
            if "bottom" in ax_left.spines:
                ax_left.spines["bottom"].set_visible(False)
            ax_left.xaxis.label.set_visible(False)
        if graph_type == "grid" and not bool(getattr(layer, "show_y_axis", True)):
            ax_left.tick_params(axis="y", which="both", left=False, labelleft=False)
        view = (view_limits or {}).get(panel_index)
        if view is not None:
            # The view on screen wins: a zoomed or panned figure is exported
            # the way it is seen.
            try:
                ax_left.set_xlim(view[0], view[1])
                ax_left.set_ylim(view[2], view[3])
            except Exception as exc:  # noqa: BLE001 - bad limits: keep the auto range
                log.debug("ignored the on-screen limits: %s", exc)

        # Minor ticks + tick direction (publication polish).
        direction = getattr(layer, "tick_direction", "out") or "out"
        if getattr(layer, "minor_ticks", True):
            ax_left.minorticks_on()
            if ax_right is not None:
                ax_right.minorticks_on()
        axis_style = str(getattr(layer, "axis_style", "l") or "l")
        axis_color = str(getattr(layer, "axis_color", "") or "").strip()
        if axis_color and not axis_color.startswith("#"):
            axis_color = f"#{axis_color}"
        try:
            axis_width = float(getattr(layer, "axis_width", 1.4) or 1.4)
        except (TypeError, ValueError):
            axis_width = 1.4
        for _ax in (ax_left, ax_right):
            if _ax is None:
                continue
            _ax.tick_params(which="both", direction=direction)
            if axis_color:
                _ax._gm_axis_color = axis_color
            for _name, _spine in _ax.spines.items():
                if axis_color:
                    _spine.set_color(axis_color)
                    _spine._gm_custom_color = axis_color
                _spine.set_linewidth(axis_width * factor)
                if _name in ("top", "right"):
                    if axis_style in ("two-line", "two_line", "twoline"):
                        _spine.set_visible(False)
                    elif axis_style != "box":
                        _spine.set_alpha(0.35)
                        _spine.set_linewidth(max(0.5, axis_width * 0.6) * factor)

        if not getattr(layer, "show_y_axis", True):
            ax_left.tick_params(axis="y", which="both", left=False, labelleft=False)
            ax_left.spines["left"].set_visible(False)
            ax_left.yaxis.label.set_visible(False)
        elif stack_line:
            # The numbers would be misleading (the bands are relative), but
            # the axis line and its ticks stay.
            ax_left.tick_params(axis="y", which="both", labelleft=False)

        for ref in getattr(layer, "ref_lines", []):
            style = _linestyle(ref.line_style)
            position = (
                ref.position + offset
                if ref.orientation == "h" and offset
                else ref.position
            )
            if base and ref.orientation == "h":
                # The guide belongs to its band, so it moves with it.
                position = position + base
            if hasattr(ax_left, "get_proj"):
                try:
                    x_lo, x_hi = ax_left.get_xlim()
                    y_lo, y_hi = ax_left.get_ylim()
                except Exception:  # noqa: BLE001
                    x_lo, x_hi, y_lo, y_hi = 0.0, 1.0, 0.0, 1.0
                if ref.orientation == "v":
                    ax_left.plot(
                        [position, position],
                        [y_lo, y_hi],
                        [0.0, 0.0],
                        color=ref.color,
                        linewidth=ref.width * factor,
                        linestyle=style,
                    )
                else:
                    ax_left.plot(
                        [x_lo, x_hi],
                        [position, position],
                        [0.0, 0.0],
                        color=ref.color,
                        linewidth=ref.width * factor,
                        linestyle=style,
                    )
                if ref.label:
                    ax_left.text2D(
                        0.98,
                        0.96,
                        ref.label,
                        transform=ax_left.transAxes,
                        color=ref.color,
                        fontsize=8 * factor,
                        ha="right",
                        va="top",
                    )
                continue
            if ref.orientation == "v":
                ax_left.axvline(
                    position,
                    color=ref.color,
                    linewidth=ref.width * factor,
                    linestyle=style,
                )
            else:
                ax_left.axhline(
                    position,
                    color=ref.color,
                    linewidth=ref.width * factor,
                    linestyle=style,
                )
            if ref.label:
                pending = getattr(ax_left, "_gm_ref_labels", None)
                if pending is None:
                    pending = []
                    ax_left._gm_ref_labels = pending
                pending.append((ref, float(position)))

        if getattr(layer, "show_legend", True) and not stack_line:
            handles, labels = _legend_handles_labels(ax_left, ax_right)
            if labels:
                ncols = max(1, int(getattr(layer, "legend_cols", 1) or 1))
                loc, bbox = _legend_location(layer, len(labels), ncols)
                legend = ax_left.legend(
                    handles,
                    labels,
                    loc=loc,
                    ncol=ncols,
                    frameon=False,
                    bbox_to_anchor=bbox,
                )
                for text in legend.get_texts():
                    text.set_color(fg)
                legend_override = _pick_override(
                    overrides,
                    (
                        ("legend:0", f"legend:{panel_index}")
                        if single_panel
                        else (f"legend:{panel_index}",)
                    ),
                )
                if not legend_override.is_empty:
                    _apply_legend_override(
                        legend,
                        fig,
                        legend_override,
                        fig_width_in,
                        fig_height_in,
                        factor,
                    )

    if stack_line and axes:
        # One legend for the whole figure: every band is in the same panel.
        ax_left = axes[0]
        handles, labels = _legend_handles_labels(ax_left, None)
        if labels:
            ncols = max(1, int(getattr(graph.layers[-1], "legend_cols", 1) or 1))
            loc, bbox = _legend_location(graph.layers[-1], len(labels), ncols)
            legend = ax_left.legend(
                handles, labels, loc=loc, ncol=ncols, frameon=False, bbox_to_anchor=bbox
            )
            for text in legend.get_texts():
                text.set_color(fg)
            legend_override = _pick_override(
                overrides,
                ("legend:0", f"legend:{max(0, len(graph.layers) - 1)}"),
            )
            if not legend_override.is_empty:
                _apply_legend_override(
                    legend,
                    fig,
                    legend_override,
                    fig_width_in,
                    fig_height_in,
                    factor,
                )

    _apply_panel_overrides(
        axes,
        right_axes,
        graph,
        overrides,
        fig_width_in,
        fig_height_in,
        factor,
        single_panel=single_panel,
    )

    for panel_index in range(len(axes)):
        _draw_layout_drawings(axes[panel_index], graph, factor, panel=panel_index)

    for annotation in getattr(graph, "annotations", []):
        ann_panel = 0
        with contextlib.suppress(TypeError, ValueError):
            ann_panel = int(getattr(annotation, "panel", 0) or 0)
        if single_panel:
            target_ax = axes[0]
        else:
            target_ax = axes[max(0, min(ann_panel, len(axes) - 1))]
        background = str(getattr(annotation, "background", "") or "").strip()
        text_value = str(annotation.text or "")
        if bool(getattr(annotation, "wrap", True)) and "\n" not in text_value:
            # Soft wrap long single-line callouts so text boxes stay readable.
            text_value = textwrap.fill(text_value, width=58)
        common = {
            "transform": target_ax.transAxes,
            "color": annotation.color,
            "fontsize": annotation.size * factor,
            "ha": str(getattr(annotation, "align", "left") or "left"),
            "va": "top",
        }
        if background:
            common["bbox"] = {
                "boxstyle": "round,pad=0.28",
                "facecolor": background,
                "edgecolor": background,
                "alpha": 0.92,
            }
        if getattr(annotation, "bold", False):
            common["fontweight"] = "bold"
        leader = bool(getattr(annotation, "leader", False))
        lx = getattr(annotation, "leader_x", None)
        ly = getattr(annotation, "leader_y", None)
        if leader and lx is None:
            leader = False
        if hasattr(target_ax, "get_proj"):
            artist = target_ax.text2D(annotation.x, annotation.y, text_value, **common)
        elif leader:
            artist = target_ax.annotate(
                text_value,
                xy=(float(lx), float(ly if ly is not None else annotation.y)),
                xytext=(annotation.x, annotation.y),
                xycoords="axes fraction",
                textcoords="axes fraction",
                arrowprops={"arrowstyle": "-|>", "color": annotation.color, "lw": 1.0},
                **common,
            )
        else:
            artist = target_ax.text(annotation.x, annotation.y, text_value, **common)
        tracked = getattr(fig, "_gm_annotation_artists", None)
        if tracked is None:
            tracked = []
            fig._gm_annotation_artists = tracked
        tracked.append((target_ax, artist, float(annotation.x), float(annotation.y)))

    layout = getattr(graph, "layout", None)
    layout = layout if isinstance(layout, dict) else {}
    title_text = str(layout.get("title_override", graph.title) or "")
    subtitle_text = str(
        layout.get("subtitle", getattr(graph, "subtitle", "") or "") or ""
    )
    show_title = bool(layout.get("show_title", bool(title_text)))
    show_subtitle = bool(layout.get("show_subtitle", bool(subtitle_text)))
    has_title = bool(title_text and show_title)
    has_subtitle = bool(subtitle_text and show_subtitle)
    layout_cfg = getattr(graph, "layout", None)
    layout_cfg = layout_cfg if isinstance(layout_cfg, dict) else {}
    base_title_size = float(
        layout_cfg.get("title_size", 0.0)
        or getattr(graph, "title_font_size", 14.0)
        or 14.0
    )
    base_subtitle_size = float(layout_cfg.get("subtitle_size", 0.0) or 9.0)
    title_size = (
        overrides.get("title").size if overrides.get("title") else None
    ) or base_title_size * factor
    subtitle_size = max(MIN_FONT_SIZE, base_subtitle_size * factor)
    if has_title or has_subtitle:
        fig_height_in = max(1.0, float(fig.get_size_inches()[1]))
        title_h = (title_size * 1.35 / 72.0) / fig_height_in if has_title else 0.0
        sub_h = (subtitle_size * 1.45 / 72.0) / fig_height_in if has_subtitle else 0.0
        top_margin = max(0.55, 1.0 - title_h - sub_h - 0.035)
        with contextlib.suppress(Exception):
            engine = fig.get_layout_engine()
            if engine is not None:
                engine.set(rect=(0.0, 0.0, 1.0, top_margin))
    if has_title:
        title_kwargs = {}
        layout_font = str(layout_cfg.get("title_font", "") or "")
        if layout_font or getattr(graph, "title_font_family", ""):
            title_kwargs["fontfamily"] = layout_font or graph.title_font_family
        title_override = overrides.get("title") or LayoutOverride()
        if title_override.size is not None:
            title_kwargs["fontsize"] = max(MIN_FONT_SIZE, title_override.size) * factor
        else:
            title_kwargs["fontsize"] = title_size
        if getattr(graph, "title_color", ""):
            title_kwargs["color"] = graph.title_color
        else:
            title_kwargs["color"] = fg
        if title_override.has_offset:
            dx_fig, dy_fig = figure_delta(title_override)
            fig.suptitle(
                title_text,
                x=0.5 + dx_fig,
                y=0.995 + dy_fig,
                va="top",
                **title_kwargs,
            )
        else:
            fig.suptitle(title_text, y=0.995, va="top", **title_kwargs)
    if has_subtitle:
        subtitle_y = 0.995
        if has_title:
            fig_height_in = max(1.0, float(fig.get_size_inches()[1]))
            subtitle_y = 0.995 - (title_size * 1.35 / 72.0) / fig_height_in
        fig.text(
            0.5,
            max(0.02, subtitle_y),
            subtitle_text,
            ha="center",
            va="top",
            color=fg,
            fontsize=subtitle_size,
            in_layout=False,
        )

    # The panels are laid out by matplotlib's constrained layout engine: it
    # reserves room for tick labels, axis labels and the title, so a small
    # print-size figure never draws one panel's tick labels on top of its
    # neighbour. The live canvas uses the same engine with the same panel
    # gaps, so the preview and the file agree.
    if len(axes) > 1:
        _share_y_for_twins(fig, axes, graph)


def _axes_frac_for(ax, orientation: str, position: float) -> float:
    try:
        inv = ax.transAxes.inverted()
        if orientation == "h":
            x_lo = ax.get_xlim()[0]
            disp = ax.transData.transform((x_lo, position))
            return float(inv.transform(disp)[1])
        y_lo = ax.get_ylim()[0]
        disp = ax.transData.transform((position, y_lo))
        return float(inv.transform(disp)[0])
    except Exception:  # noqa: BLE001
        return 0.5


def _bbox_overlap(a, b) -> bool:
    try:
        return bool(a.overlaps(b))
    except Exception:  # noqa: BLE001
        return False


def _bbox_score(bbox, axes_bbox, occupied, points) -> int:
    if (
        bbox.x0 < axes_bbox.x0 - 1.0
        or bbox.x1 > axes_bbox.x1 + 1.0
        or bbox.y0 < axes_bbox.y0 - 1.0
        or bbox.y1 > axes_bbox.y1 + 1.0
    ):
        return 10_000_000
    score = 0
    for other in occupied:
        if _bbox_overlap(bbox, other):
            score += 1_000_000
    if points:
        x0, x1 = bbox.x0 - 2.0, bbox.x1 + 2.0
        y0, y1 = bbox.y0 - 2.0, bbox.y1 + 2.0
        for px, py in points:
            if x0 <= px <= x1 and y0 <= py <= y1:
                score += 100
    return score


def _layout_export_labels(fig, axes, graph: Graph, factor: float = 1.0) -> None:
    """Place reference-line labels and annotations without collisions.

    Runs after matplotlib's constrained layout has positioned the panels, so
    labels are measured in real pixels against each panel, its legend, the
    curve samples and each other.
    """
    if not axes:
        return
    try:
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
    except Exception as exc:  # noqa: BLE001 - keep the legacy placement
        log.debug("label layout pass skipped: %s", exc)
        return
    from matplotlib.transforms import Bbox

    occupied: dict[int, list[Any]] = {}
    data_points: dict[int, list[tuple[float, float]]] = {}
    for ax in axes:
        if hasattr(ax, "get_proj"):
            continue
        key = id(ax)
        boxes: list[Any] = []
        legend = ax.get_legend()
        if legend is not None:
            with contextlib.suppress(Exception):
                boxes.append(legend.get_window_extent(renderer))
        ax_bbox = ax.get_window_extent(renderer)
        for ref, position in getattr(ax, "_gm_ref_labels", []):
            try:
                if ref.orientation == "h":
                    y_disp = ax.transData.transform((ax.get_xlim()[0], position))[1]
                    boxes.append(
                        Bbox.from_extents(
                            ax_bbox.x0, y_disp - 2.0, ax_bbox.x1, y_disp + 2.0
                        )
                    )
                else:
                    x_disp = ax.transData.transform((position, ax.get_ylim()[0]))[0]
                    boxes.append(
                        Bbox.from_extents(
                            x_disp - 2.0, ax_bbox.y0, x_disp + 2.0, ax_bbox.y1
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                log.debug("skipped reference-line band: %s", exc)
                continue
        occupied[key] = boxes
        pts: list[tuple[float, float]] = []
        for line in ax.lines:
            try:
                xy = line.get_xydata()
                if len(xy) < 4:
                    continue
                step = max(1, len(xy) // 300)
                disp = ax.transData.transform(xy[::step, :2])
                pts.extend((float(px), float(py)) for px, py in disp)
            except Exception as exc:  # noqa: BLE001
                log.debug("skipped line samples for label layout: %s", exc)
                continue
        for coll in ax.collections:
            try:
                offsets = coll.get_offsets()
                if len(offsets) == 0:
                    continue
                step = max(1, len(offsets) // 300)
                disp = ax.transData.transform(offsets[::step])
                pts.extend((float(px), float(py)) for px, py in disp)
            except Exception as exc:  # noqa: BLE001
                log.debug("skipped collection samples for label layout: %s", exc)
                continue
        data_points[key] = pts
    for ax in axes:
        pending = getattr(ax, "_gm_ref_labels", None)
        if not pending or hasattr(ax, "get_proj"):
            continue
        key = id(ax)
        ax_bbox = ax.get_window_extent(renderer)
        for ref, position in pending:
            frac = _axes_frac_for(ax, ref.orientation, position)
            frac = max(0.04, min(0.96, frac))
            if ref.orientation == "h":
                up = min(0.97, frac + 0.018)
                down = max(0.03, frac - 0.018)
                candidates = [
                    (0.985, up, "right", "bottom"),
                    (0.985, down, "right", "top"),
                    (0.015, up, "left", "bottom"),
                    (0.015, down, "left", "top"),
                    (0.5, up, "center", "bottom"),
                    (0.5, down, "center", "top"),
                ]
            else:
                right = min(0.97, frac + 0.012)
                left = max(0.03, frac - 0.012)
                candidates = [
                    (right, 0.985, "left", "top"),
                    (left, 0.985, "right", "top"),
                    (right, 0.80, "left", "top"),
                    (left, 0.80, "right", "top"),
                    (right, 0.015, "left", "bottom"),
                    (left, 0.015, "right", "bottom"),
                    (right, 0.5, "left", "center"),
                    (left, 0.5, "right", "center"),
                ]
            first = candidates[0]
            text = ax.text(
                first[0],
                first[1],
                ref.label,
                transform=ax.transAxes,
                color=ref.color,
                fontsize=8.0 * max(0.05, factor),
                ha=first[2],
                va=first[3],
            )
            best_bbox = None
            best_pos = first
            best_score = None
            for cand in candidates:
                text.set_position((cand[0], cand[1]))
                text.set_ha(cand[2])
                text.set_va(cand[3])
                try:
                    bbox = text.get_window_extent(renderer)
                except Exception as exc:  # noqa: BLE001
                    log.debug("skipped label candidate bbox: %s", exc)
                    continue
                score = _bbox_score(
                    bbox, ax_bbox, occupied[key], data_points.get(key, [])
                )
                if best_score is None or score < best_score:
                    best_score = score
                    best_bbox = bbox
                    best_pos = cand
                    if score == 0:
                        break
            text.set_position((best_pos[0], best_pos[1]))
            text.set_ha(best_pos[2])
            text.set_va(best_pos[3])
            if best_bbox is not None:
                occupied[key].append(best_bbox)
    for ax, artist, base_x, base_y in getattr(fig, "_gm_annotation_artists", []):
        if hasattr(ax, "get_proj"):
            continue
        key = id(ax)
        ax_bbox = ax.get_window_extent(renderer)
        try:
            base_bbox = artist.get_window_extent(renderer)
        except Exception as exc:  # noqa: BLE001
            log.debug("skipped annotation bbox: %s", exc)
            continue
        if (
            _bbox_score(base_bbox, ax_bbox, occupied[key], data_points.get(key, []))
            == 0
        ):
            occupied[key].append(base_bbox)
            continue
        wfrac = base_bbox.width / max(1.0, ax_bbox.width)
        hfrac = base_bbox.height / max(1.0, ax_bbox.height)
        step_x = wfrac * 0.8 + 0.02
        step_y = hfrac + 0.025
        offsets = [(0.0, 0.0)]
        for ix in (0, -1, 1, -2, 2):
            for iy in (0, -1, 1, -2):
                if ix == 0 and iy == 0:
                    continue
                offsets.append((ix * step_x, iy * step_y))
        best_pos = (base_x, base_y)
        best_bbox = base_bbox
        best_score = _bbox_score(
            base_bbox, ax_bbox, occupied[key], data_points.get(key, [])
        )
        for dx, dy in offsets:
            nx = max(0.01, min(0.99 - wfrac, base_x + dx))
            ny = min(0.99, max(hfrac + 0.01, base_y + dy))
            try:
                if hasattr(artist, "xyann"):
                    old_ann = artist.xyann
                    artist.xyann = (nx, ny)
                    bbox = artist.get_window_extent(renderer)
                    artist.xyann = old_ann
                else:
                    old_pos = artist.get_position()
                    artist.set_position((nx, ny))
                    bbox = artist.get_window_extent(renderer)
                    artist.set_position(old_pos)
            except Exception as exc:  # noqa: BLE001
                log.debug("skipped annotation candidate bbox: %s", exc)
                continue
            score = _bbox_score(bbox, ax_bbox, occupied[key], data_points.get(key, []))
            if score < best_score:
                best_score = score
                best_pos = (nx, ny)
                best_bbox = bbox
                if score == 0:
                    break
        if hasattr(artist, "xyann"):
            artist.xyann = best_pos
        else:
            artist.set_position(best_pos)
        occupied[key].append(best_bbox)


def _auto_bar_width(x: np.ndarray) -> float:
    """Default bar width matching the native renderer's slot-based width.

    Native bars use 72% of a panel slot; in data units that is
    ``0.72 * data_span / point_count``.  We approximate the auto axis span
    (2% padding on each side) so GUI and exported bars line up.
    """
    try:
        arr = np.asarray(x, dtype=float)
        values = arr[np.isfinite(arr)]
    except Exception:  # noqa: BLE001
        return 0.8
    if values.size >= 2:
        lo = float(values.min())
        hi = float(values.max())
        span = abs(hi - lo)
        if span > 1e-12:
            padded = span * 1.04
            return padded / values.size * 0.72
    return 0.8


def _legend_handles_labels(ax_left, ax_right):
    """Collect legend handles, dropping blank/private and duplicate labels."""
    handles, labels = ax_left.get_legend_handles_labels()
    if ax_right is not None:
        h2, l2 = ax_right.get_legend_handles_labels()
        handles, labels = list(handles) + list(h2), list(labels) + list(l2)
    out_h, out_l, seen = [], [], set()
    for handle, label in zip(handles, labels, strict=False):
        text = str(label)
        stripped = text.strip()
        if not stripped or stripped.startswith("_") or stripped in seen:
            continue
        seen.add(stripped)
        out_h.append(handle)
        out_l.append(stripped)
    return out_h, out_l


def _legend_location(layer, entry_count: int, ncols: int):
    anchor = str(getattr(layer, "legend_anchor", "auto") or "auto").lower()
    mapping = {
        "tl": "upper left",
        "tr": "upper right",
        "bl": "lower left",
        "br": "lower right",
        "tc": "upper center",
        "bc": "lower center",
    }
    if anchor == "outside":
        return "lower left", (0.0, 1.02)
    if anchor in mapping:
        return mapping[anchor], None
    if anchor == "auto" and ncols > 1:
        return "upper center", None
    return "best", None


def _draw_layout_drawings(
    ax, graph: Graph, factor: float = 1.0, panel: int | None = None
) -> None:
    """Draw GPUI data-anchored drawing tools onto the exported axes.

    Shapes live in ``graph.layout["drawings"]`` as JSON-compatible dicts so the
    project stays portable. Invalid entries are ignored rather than failing an
    export.
    """
    layout = getattr(graph, "layout", None)
    if not isinstance(layout, dict):
        return
    entries = layout.get("drawings")
    if not isinstance(entries, list) or not entries:
        return
    import matplotlib.patches as patches

    try:
        x_lo, x_hi = ax.get_xlim()
        y_lo, y_hi = ax.get_ylim()
    except Exception:  # noqa: BLE001 - axes may not be bound yet
        x_lo, x_hi, y_lo, y_hi = 0.0, 1.0, 0.0, 1.0
    x_span = (x_hi - x_lo) or 1.0
    y_span = (y_hi - y_lo) or 1.0
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        if raw.get("visible", True) is False:
            continue
        try:
            entry_panel = int(raw.get("panel", 0) or 0)
        except (TypeError, ValueError):
            entry_panel = 0
        if panel is not None and entry_panel != int(panel):
            continue
        kind = str(raw.get("kind", "")).lower()
        try:
            x1 = float(raw.get("x1", 0.0))
            y1 = float(raw.get("y1", 0.0))
            x2 = float(raw.get("x2", x1))
            y2 = float(raw.get("y2", y1))
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
            continue
        color = str(raw.get("color", "#4c8dff") or "#4c8dff")
        try:
            width = max(0.1, float(raw.get("line_width", 1.5))) * factor
        except (TypeError, ValueError):
            width = 1.5
        fill = raw.get("fill")
        fill_color = str(fill) if fill else "none"
        try:
            fill_alpha = max(0.0, min(1.0, float(raw.get("fill_opacity", 0.25) or 0.0)))
        except (TypeError, ValueError):
            fill_alpha = 0.25
        hatch = str(raw.get("hatch", "") or "")
        is_3d = hasattr(ax, "get_proj")
        if is_3d:
            if kind in ("hline", "vline"):
                if kind == "hline":
                    xs, ys = [x_lo, x_hi], [y1, y1]
                else:
                    xs, ys = [x1, x1], [y_lo, y_hi]
                ax.plot(xs, ys, [0.0, 0.0], color=color, linewidth=width)
            elif kind == "text":
                text = str(raw.get("text", ""))
                if text:
                    try:
                        font_size = max(4.0, float(raw.get("font_size", 12.0))) * factor
                    except (TypeError, ValueError):
                        font_size = 12.0 * factor
                    ax.text(x1, y1, 0.0, text, color=color, fontsize=font_size)
            elif kind in ("rectangle", "ellipse"):
                left, right = sorted((x1, x2))
                bottom, top = sorted((y1, y2))
                if kind == "rectangle":
                    xs = [left, right, right, left, left]
                    ys = [bottom, bottom, top, top, bottom]
                else:
                    cx, cy = (left + right) / 2.0, (bottom + top) / 2.0
                    rx, ry = (
                        max(abs(right - left) / 2.0, x_span * 0.001),
                        max(abs(top - bottom) / 2.0, y_span * 0.001),
                    )
                    angles = np.linspace(0.0, 2.0 * math.pi, 25)
                    xs = (cx + rx * np.cos(angles)).tolist()
                    ys = (cy + ry * np.sin(angles)).tolist()
                ax.plot(xs, ys, [0.0] * len(xs), color=color, linewidth=width)
            elif kind in ("trendline", "ray", "arrow"):
                ex, ey = x2, y2
                if kind == "ray":
                    dx, dy = x2 - x1, y2 - y1
                    scale = 1.0
                    if dx:
                        scale = max(scale, abs((x_hi - x1) / dx), abs((x_lo - x1) / dx))
                    if dy:
                        scale = max(scale, abs((y_hi - y1) / dy), abs((y_lo - y1) / dy))
                    ex, ey = x1 + dx * scale, y1 + dy * scale
                ax.plot([x1, ex], [y1, ey], [0.0, 0.0], color=color, linewidth=width)
            continue
        if kind == "hline":
            ax.axhline(y1, color=color, linewidth=width)
        elif kind == "vline":
            ax.axvline(x1, color=color, linewidth=width)
        elif kind == "text":
            text = str(raw.get("text", ""))
            if text:
                try:
                    font_size = max(4.0, float(raw.get("font_size", 12.0))) * factor
                except (TypeError, ValueError):
                    font_size = 12.0 * factor
                ax.text(
                    x1,
                    y1,
                    text,
                    color=color,
                    fontsize=font_size,
                    ha="left",
                    va="top",
                )
        elif kind in ("rectangle", "ellipse"):
            left, right = sorted((x1, x2))
            bottom, top = sorted((y1, y2))
            width_data = max(abs(right - left), x_span * 0.001)
            height_data = max(abs(top - bottom), y_span * 0.001)
            if kind == "rectangle":
                patch = patches.Rectangle(
                    (left, bottom),
                    width_data,
                    height_data,
                    facecolor=fill_color,
                    edgecolor=color,
                    linewidth=width,
                    alpha=fill_alpha if fill_color != "none" else 1.0,
                )
            else:
                patch = patches.Ellipse(
                    ((left + right) / 2.0, (bottom + top) / 2.0),
                    width_data,
                    height_data,
                    facecolor=fill_color,
                    edgecolor=color,
                    linewidth=width,
                    alpha=fill_alpha if fill_color != "none" else 1.0,
                )
            if hatch:
                patch.set_hatch(hatch)
            ax.add_patch(patch)
        elif kind in ("trendline", "ray", "arrow"):
            ex, ey = x2, y2
            if kind == "ray":
                dx, dy = x2 - x1, y2 - y1
                scale = 1.0
                if dx:
                    scale = max(scale, abs((x_hi - x1) / dx), abs((x_lo - x1) / dx))
                if dy:
                    scale = max(scale, abs((y_hi - y1) / dy), abs((y_lo - y1) / dy))
                ex, ey = x1 + dx * scale, y1 + dy * scale
            if kind == "arrow":
                ax.annotate(
                    "",
                    xy=(ex, ey),
                    xytext=(x1, y1),
                    arrowprops={"arrowstyle": "->", "color": color, "lw": width},
                )
            else:
                ax.plot([x1, ex], [y1, ey], color=color, linewidth=width)


def _pick_override(
    overrides: dict[str, LayoutOverride], element_ids: tuple[str, ...]
) -> LayoutOverride:
    for element_id in element_ids:
        entry = overrides.get(element_id)
        if entry is not None and not entry.is_empty:
            return entry
    return LayoutOverride()


def _axis_labelpad(axis_obj: Any) -> float:
    value = getattr(axis_obj, "labelpad", 4.0)
    try:
        pad = float(value)
    except (TypeError, ValueError):
        return 4.0
    return pad if math.isfinite(pad) else 4.0


def _apply_panel_overrides(
    axes: list[Any],
    right_axes: dict[int, Any],
    graph: Graph,
    overrides: dict[str, LayoutOverride],
    fig_width_in: float,
    fig_height_in: float,
    factor: float,
    *,
    single_panel: bool,
) -> None:
    """Apply GPUI axis and axis-label overrides to the matplotlib panels."""
    if not overrides or not axes:
        return
    layer_count = len(getattr(graph, "layers", []) or [])
    if layer_count <= 0:
        return
    used_axes = len(axes) if layer_count >= len(axes) else layer_count
    for axis_index in range(used_axes):
        panel_layer = 0 if single_panel else min(axis_index, layer_count - 1)
        last_layer = layer_count - 1
        ax_left = axes[axis_index]
        ax_right = right_axes.get(axis_index)

        for orientation in ("x", "y"):
            label_ids = [f"label:{panel_layer}:{orientation}"]
            axis_ids = [f"axis:{panel_layer}:{orientation}"]
            if single_panel and last_layer != panel_layer:
                label_ids.append(f"label:{last_layer}:{orientation}")
                axis_ids.append(f"axis:{last_layer}:{orientation}")
            _apply_axis_label_override(
                ax_left,
                orientation,
                _pick_override(overrides, tuple(label_ids)),
                fig_width_in,
                fig_height_in,
                factor,
            )
            _apply_axis_spine_override(
                ax_left,
                orientation,
                _pick_override(overrides, tuple(axis_ids)),
                fig_width_in,
                fig_height_in,
            )

        if ax_right is not None:
            label_ids = [f"label:{panel_layer}:y2"]
            axis_ids = [f"axis:{panel_layer}:y2"]
            if single_panel and last_layer != panel_layer:
                label_ids.append(f"label:{last_layer}:y2")
                axis_ids.append(f"axis:{last_layer}:y2")
            _apply_axis_label_override(
                ax_right,
                "y2",
                _pick_override(overrides, tuple(label_ids)),
                fig_width_in,
                fig_height_in,
                factor,
            )
            _apply_axis_spine_override(
                ax_right,
                "y2",
                _pick_override(overrides, tuple(axis_ids)),
                fig_width_in,
                fig_height_in,
            )


def _apply_axis_label_override(
    ax: Any,
    orientation: str,
    override: LayoutOverride,
    fig_width_in: float,
    fig_height_in: float,
    factor: float,
) -> None:
    """Shift or resize one axis label using a GPUI label override.

    GPUI stores offsets as page fractions with y growing down.  For the
    horizontal x label we move its horizontal axes coordinate and convert the
    vertical component into a ``labelpad`` adjustment (the x label is placed
    below the ticks by matplotlib).  For left/right y labels the horizontal
    component changes their ``labelpad`` and the vertical component moves the
    label's axes y coordinate.  This preserves matplotlib's automatic tick
    label spacing while applying the requested 2D offset.
    """
    if override.is_empty:
        return
    axis_obj = ax.yaxis if orientation in ("y", "y2") else ax.xaxis
    label = getattr(axis_obj, "label", None)
    if label is None:
        return
    try:
        if not label.get_visible() or not str(label.get_text() or ""):
            return
        if override.size is not None:
            label.set_fontsize(max(MIN_FONT_SIZE, override.size) * factor)
        if not override.has_offset:
            return
        dx_in, dy_in = figure_delta(
            override, fig_width=fig_width_in, fig_height=fig_height_in
        )
        bbox = ax.get_position()
        if orientation == "x":
            if override.dx:
                width_in = max(1e-9, float(bbox.width) * fig_width_in)
                base_x = float(label.get_position()[0])
                if not math.isfinite(base_x):
                    base_x = 0.5
                label.set_x(base_x + dx_in / width_in)
            if override.dy:
                # Increasing labelpad pushes the x label down (GPUI +dy).
                axis_obj.labelpad = _axis_labelpad(axis_obj) - dy_in * 72.0
        else:
            if override.dx:
                base_pad = _axis_labelpad(axis_obj)
                if orientation == "y2":
                    # Right-hand label sits to the right of the right spine.
                    axis_obj.labelpad = base_pad + dx_in * 72.0
                else:
                    # Left-hand label sits to the left of the left spine.
                    axis_obj.labelpad = base_pad - dx_in * 72.0
            if override.dy:
                height_in = max(1e-9, float(bbox.height) * fig_height_in)
                base_y = float(label.get_position()[1])
                if not math.isfinite(base_y):
                    base_y = 0.5
                label.set_y(base_y + dy_in / height_in)
    except Exception as exc:  # noqa: BLE001 - exotic axes keep rendering
        log.debug("ignored %s axis label override: %s", orientation, exc)


def _apply_axis_spine_override(
    ax: Any,
    orientation: str,
    override: LayoutOverride,
    fig_width_in: float,
    fig_height_in: float,
) -> None:
    """Move an axis spine (with its ticks/labels) by an axis override.

    The spine is moved perpendicular to its orientation: x-axis drags change
    ``dy`` and y/y2-axis drags change ``dx``.  The parallel component (an x
    axis moved horizontally or a y axis moved vertically) is ignored because
    matplotlib spines are positioned by a single coordinate; the GPUI drag
    reducer likewise only changes the perpendicular offset.  Matplotlib keeps
    tick marks and tick labels attached to the moved spine.
    """
    if override.is_empty:
        return
    try:
        if orientation == "x":
            if not override.dy:
                return
            spine = ax.spines.get("bottom")
            if spine is None or not spine.get_visible():
                return
            _dx_in, dy_in = figure_delta(
                override, fig_width=fig_width_in, fig_height=fig_height_in
            )
            height_in = max(1e-9, float(ax.get_position().height) * fig_height_in)
            spine.set_position(("axes", dy_in / height_in))
            return
        if not override.dx:
            return
        name = "right" if orientation == "y2" else "left"
        spine = ax.spines.get(name)
        if spine is None or not spine.get_visible():
            return
        dx_in, _dy_in = figure_delta(
            override, fig_width=fig_width_in, fig_height=fig_height_in
        )
        width_in = max(1e-9, float(ax.get_position().width) * fig_width_in)
        base = 1.0 if orientation == "y2" else 0.0
        spine.set_position(("axes", base + dx_in / width_in))
    except Exception as exc:  # noqa: BLE001 - exotic axes keep rendering
        log.debug("ignored %s axis spine override: %s", orientation, exc)


def _apply_legend_override(
    legend: Any,
    fig: Any,
    override: LayoutOverride,
    fig_width_in: float,
    fig_height_in: float,
    factor: float,
) -> None:
    """Apply GPUI legend offsets/size while keeping the default best loc."""
    if legend is None or override.is_empty:
        return
    try:
        if override.size is not None:
            size = max(MIN_FONT_SIZE, override.size) * factor
            for text in legend.get_texts():
                text.set_fontsize(size)
        if not override.has_offset:
            return
        dx_fig, dy_fig = figure_delta(override)
        try:
            base_find = legend._findoffset
            box = legend._legend_box

            def _shifted_offset(
                width,
                height,
                xdescent,
                ydescent,
                renderer,
                _base=base_find,
                _dx=dx_fig,
                _dy=dy_fig,
                _fig=fig,
            ):
                x, y = _base(width, height, xdescent, ydescent, renderer)
                # Use renderer pixels so the shift stays a constant fraction
                # of the page at whatever DPI the figure is saved with.
                width_px = getattr(renderer, "width", 0) or _fig.bbox.width
                height_px = getattr(renderer, "height", 0) or _fig.bbox.height
                return x + _dx * width_px, y + _dy * height_px

            box.set_offset(_shifted_offset)
            # A moved legend is an explicit placement: do not let constrained
            # layout resize the panels around it.
            legend.set_in_layout(False)
        except Exception as exc:  # noqa: BLE001 - fallback for other mpl versions
            log.debug("legend offset transform unavailable: %s", exc)
            try:
                anchor = legend.get_bbox_to_anchor()
                shifted = anchor.translated(
                    dx_fig * fig.bbox.width, dy_fig * fig.bbox.height
                )
                legend.set_bbox_to_anchor(shifted)
            except Exception as inner:  # noqa: BLE001 - keep exporting
                log.debug("legend anchor offset unavailable: %s", inner)
    except Exception as exc:  # noqa: BLE001 - legend remains usable
        log.debug("ignored legend override: %s", exc)


def _draw(
    ax, spec, data, color, fig=None, z_label="", y_offset=0.0, scale: float = 1.0
) -> None:
    factor = max(0.05, float(scale or 1.0))
    style = PlotStyle(spec.style)
    label = data.legend or None
    x, y = data.x, data.y
    if y_offset:
        y = np.asarray(y, dtype=float) + y_offset
    ls = _linestyle(getattr(spec, "line_style", "solid"))
    if (
        getattr(spec, "fill", False)
        and style not in Z_STYLES
        and style is not PlotStyle.AREA
    ):
        with contextlib.suppress(Exception):
            ax.fill_between(
                x,
                y,
                alpha=float(getattr(spec, "fill_opacity", 0.15)),
                color=color,
            )

    if style in Z_STYLES:
        render_xyz_mpl(
            ax,
            fig,
            style,
            data,
            cmap=getattr(spec, "cmap", "viridis"),
            color=color,
            width=spec.line_width * factor,
            symbol=spec.symbol,
            symbol_size=spec.symbol_size * factor,
            line_style=ls,
            label=label,
            z_label=z_label or (getattr(data, "z_label", "") or "Value"),
        )
        return

    def _mpl_marker(sym: str, default: str = "o") -> str:
        text = str(sym or "").strip()
        if text.lower() in ("none", ""):
            return "None" if text.lower() == "none" else default
        return text

    if style is PlotStyle.SCATTER:
        ax.plot(
            x,
            y,
            linestyle="none",
            marker=_mpl_marker(spec.symbol, "o"),
            markersize=spec.symbol_size * 0.6 * factor,
            color=color,
            label=label,
        )
    elif style is PlotStyle.LINE:
        ax.plot(
            x,
            y,
            color=color,
            linewidth=spec.line_width * factor,
            linestyle=ls,
            label=label,
        )
    elif style is PlotStyle.LINE_SYMBOL:
        ax.plot(
            x,
            y,
            color=color,
            linewidth=spec.line_width * factor,
            marker=_mpl_marker(spec.symbol, "o"),
            markersize=spec.symbol_size * 0.6 * factor,
            linestyle=ls,
            label=label,
        )
    elif style is PlotStyle.BAR:
        x_arr = np.asarray(x, dtype=float)
        try:
            offset = float(getattr(spec, "bar_offset", 0.0) or 0.0)
        except (TypeError, ValueError):
            offset = 0.0
        bar_width = getattr(spec, "bar_width", None)
        try:
            width_data = (
                float(bar_width) if bar_width is not None else _auto_bar_width(x_arr)
            )
        except (TypeError, ValueError):
            width_data = _auto_bar_width(x_arr)
        bar_kwargs: dict[str, Any] = {
            "width": max(0.0, width_data),
            "color": color,
            "label": label,
        }
        edge_color = str(getattr(spec, "edge_color", "") or "")
        edge_width = float(getattr(spec, "edge_width", 0.0) or 0.0)
        if edge_color:
            bar_kwargs["edgecolor"] = edge_color
            bar_kwargs["linewidth"] = max(0.0, edge_width or 1.0) * factor
        hatch = str(getattr(spec, "hatch", "") or "")
        if hatch:
            bar_kwargs["hatch"] = hatch
        ax.bar(x_arr + offset, y, **bar_kwargs)
    elif style is PlotStyle.AREA:
        ax.fill_between(
            x,
            y,
            alpha=float(getattr(spec, "fill_opacity", 0.15)),
            color=color,
        )
        ax.plot(
            x,
            y,
            color=color,
            linewidth=spec.line_width * factor,
            linestyle=ls,
            label=label,
        )
    elif style is PlotStyle.STEP:
        ax.step(
            x,
            y,
            where="mid",
            color=color,
            linewidth=spec.line_width * factor,
            linestyle=ls,
            label=label,
        )
    elif style is PlotStyle.ERRORBAR:
        ax.errorbar(
            x,
            y,
            yerr=data.yerr,
            xerr=data.xerr,
            color=color,
            linewidth=spec.line_width * factor,
            linestyle=ls,
            marker=_mpl_marker(spec.symbol, "o"),
            markersize=spec.symbol_size * 0.6 * factor,
            capsize=3 * factor,
            label=label,
        )


def _label_reference_line(ax, ref, line) -> None:
    """Attach a small text label to a reference line at the top edge of the axes."""
    if hasattr(ax, "get_proj"):
        with contextlib.suppress(Exception):
            ax.text2D(
                0.98 if ref.orientation == "h" else 0.02,
                0.96,
                ref.label,
                transform=ax.transAxes,
                color=ref.color,
                fontsize=8,
                ha="right" if ref.orientation == "h" else "left",
                va="top",
            )
        return
    try:
        _xmin, xmax = ax.get_xlim()
        ymin, ymax = ax.get_ylim()
    except Exception:  # noqa: BLE001 - axes may be pre-autoscale
        return
    pad = 0.01 * (ymax - ymin if ymax != ymin else 1.0)
    if ref.orientation == "v":
        ax.text(
            ref.position,
            ymax - pad,
            ref.label,
            color=ref.color,
            fontsize=8,
            ha="left",
            va="top",
            rotation=90,
        )
    else:
        ax.text(
            xmax,
            ref.position,
            ref.label,
            color=ref.color,
            fontsize=8,
            ha="right",
            va="bottom",
        )


_CBAR_DEFAULT_CMAP = "viridis"


def render_xyz_mpl(
    ax,
    fig,
    style: PlotStyle,
    data,
    *,
    cmap: str = "viridis",
    color: str = "",
    width: float = 2.0,
    symbol: str = "o",
    symbol_size: float = 7.0,
    line_style: object = "-",
    label: str | None = None,
    z_label: str = "Value",
) -> None:
    """Draw a Z-carrying series (color-mapped / heatmap / contour / 3D) on ``ax``.

    Shared by the live matplotlib canvas and the publication exporter so both
    render the *same* figure. Adds a colourbar to ``fig`` where meaningful.
    """
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401 - needed for 3d projection side effects

    three_d = style in (PlotStyle.SCATTER3D, PlotStyle.SURFACE3D)
    size = symbol_size * 8 if style is PlotStyle.SCATTER3D else symbol_size
    ms = symbol_size * 0.6

    def _finish_colorbar(mapping, label_text: str) -> None:
        try:
            bar = fig.colorbar(mapping, ax=ax, fraction=0.046, pad=0.03)
            if label_text:
                bar.set_label(label_text)
        except Exception as exc:  # noqa: BLE001 - colourbar is decorative
            log.debug("no colourbar for this mapping: %s", exc)

    if three_d and not hasattr(ax, "get_proj"):
        # A 3D series plotted on a 2D set of axes: fall back to a soft warning
        # contour view so the figure still renders.
        if data.z is not None and data.z.size:
            sc = ax.scatter(data.x, data.y, c=data.z, cmap=cmap, s=ms * 12, label=label)
            _finish_colorbar(sc, z_label)
        return

    if style is PlotStyle.COLOR_SCATTER:
        if data.z is None:
            # No colour column: degrade to a plain scatter.
            ax.scatter(
                data.x,
                data.y,
                s=ms * 55,
                c=color or None,
                label=label,
                marker=symbol or "o",
            )
            return
        sc = ax.scatter(
            data.x,
            data.y,
            c=data.z,
            cmap=cmap,
            s=ms * 55,
            marker=symbol or "o",
            label=label,
        )
        _finish_colorbar(sc, z_label)
        return

    if style is PlotStyle.HEATMAP:
        if data.z is None:
            ax.scatter(data.x, data.y, s=ms * 40, c=color or "0.3", label=label)
            return
        gx, gy, grid = grid_xyz(data.x, data.y, data.z)
        mesh = ax.pcolormesh(gx, gy, grid, cmap=cmap, shading="auto")
        _finish_colorbar(mesh, z_label)
        return

    if style is PlotStyle.CONTOUR:
        if data.z is None:
            ax.scatter(data.x, data.y, s=ms * 40, c=color or "0.3", label=label)
            return
        filled = ax.tricontourf(data.x, data.y, data.z, cmap=cmap)
        ax.tricontour(data.x, data.y, data.z, colors="k", linewidths=0.4, alpha=0.4)
        _finish_colorbar(filled, z_label)
        return

    if three_d:
        import numpy as _np

        z = data.z if data.z is not None else _np.zeros_like(data.x)
        if style is PlotStyle.SCATTER3D:
            kwargs = {}
            if data.z is not None:
                kwargs["c"] = data.z
                kwargs["cmap"] = cmap
            else:
                kwargs["color"] = color or "#1f77b4"
            ax.scatter3D(data.x, data.y, z, s=size, depthshade=False, **kwargs)
            return
        # SURFACE3D
        gx, gy, grid = grid_xyz(data.x, data.y, z)
        surface = ax.plot_surface(
            gx,
            gy,
            grid,
            cmap=cmap,
            linewidth=0.1,
            antialiased=True,
            color=color or None,
        )
        _finish_colorbar(surface, z_label)
        return


__all__ = ["SUPPORTED_FORMATS", "_FORMATS", "export_graph", "render_xyz_mpl"]
