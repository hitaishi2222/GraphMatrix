"""Resolve plot specs to arrays; shared by the canvas and the exporters.

Keeping this in `core` means the live canvas (pyqtgraph) and the publication
exporter (matplotlib) plot *the same* data with the same fallbacks.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from . import dates
from .model import ColumnType, Graph, Layer, PlotSpec, Project


@dataclass
class ResolvedGrid:
    """A true-coordinate 2-D matrix grid (``z`` shape ``(len(y), len(x))``)."""

    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    mask: np.ndarray | None = None
    x_name: str = "X"
    y_name: str = "Y"
    z_name: str = "Z"
    x_label: str = "X"
    y_label: str = "Y"
    z_label: str = "Z"
    x_units: str = ""
    y_units: str = ""
    z_units: str = ""
    source: str = ""
    source_var: str = ""
    dims: list[str] = field(default_factory=list)
    slice: dict[str, int] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    metadata_rows: list[str] = field(default_factory=list)
    fill_value: float | None = None
    true_coords: bool = True
    masked_count: int = 0


@dataclass
class ResolvedSeries:
    x: np.ndarray
    y: np.ndarray
    yerr: np.ndarray | None
    xerr: np.ndarray | None
    x_label: str
    y_label: str
    legend: str
    z: np.ndarray | None = None
    z_label: str = ""
    grid: ResolvedGrid | None = None
    grouped: dict[str, Any] | None = None
    date_axis: dict[str, Any] | None = None
    fit_surface: dict[str, Any] | None = None
    matrix_meta: dict[str, Any] | None = None
    source: str = ""


def _label(col) -> str:
    if col is None:
        return ""
    text = str(col.name)
    if getattr(col, "units", ""):
        text += f" ({col.units})"
    return text


_MATRIX_STYLES = {"heatmap", "contour", "3d surface", "3d scatter"}
_GROUPED_STYLES = {"box", "violin"}


def _style_value(spec: PlotSpec) -> str:
    style = getattr(spec, "style", "line+symbol")
    return str(getattr(style, "value", style) or "line+symbol")


def _is_date_col(col: Any) -> bool:
    if col is None:
        return False
    kind = getattr(col, "col_type", None)
    col_type = str(getattr(kind, "value", kind) or "")
    dtype = getattr(col, "dtype", None)
    return col_type == "Date" or (
        dtype is not None and getattr(dtype, "kind", "") == "M"
    )


def _view_label(name: str, units: str) -> str:
    if not name:
        return ""
    return f"{name} ({units})" if units else name


def _date_axis_payload(
    epochs: np.ndarray,
    *,
    timezone: str = "",
    locale: str = "",
    date_format: str = "",
    locator: str = "auto",
    missing_policy: str = "skip_report",
) -> dict[str, Any]:
    ticks = dates.axis_ticks(
        epochs,
        timezone=timezone or None,
        locale=locale,
        date_format=date_format,
        locator=locator,
    )
    payload = dict(ticks)
    payload.update(
        {
            "active": True,
            "missing_policy": missing_policy,
            "tick_positions": list(ticks.get("positions", [])),
            "tick_labels": list(ticks.get("labels", [])),
            "gap_ranges": list(ticks.get("missing_dates", [])),
        }
    )
    return payload


def _resolve_matrix_plot(
    project: Project, sheet: Any, spec: PlotSpec
) -> ResolvedSeries | None:
    matrix = getattr(sheet, "matrix", None)
    if matrix is None:
        return None
    x = np.asarray(matrix.x, dtype=float)
    y = np.asarray(matrix.y, dtype=float)
    values = np.asarray(matrix.values, dtype=float)
    if values.ndim != 2 or values.shape != (y.size, x.size):
        return None
    mask_raw = getattr(matrix, "mask", None)
    mask = (
        np.asarray(mask_raw, dtype=bool)
        if mask_raw is not None
        else np.zeros(values.shape, dtype=bool)
    )
    z_grid = np.where(mask, np.nan, values)
    gx, gy = np.meshgrid(x, y)
    x_name = getattr(matrix, "x_name", "X") or "X"
    y_name = getattr(matrix, "y_name", "Y") or "Y"
    z_name = getattr(matrix, "value_name", "Z") or "Z"
    x_units = getattr(matrix, "x_units", "") or ""
    y_units = getattr(matrix, "y_units", "") or ""
    z_units = getattr(matrix, "value_units", "") or ""
    source_name = project.source_for(sheet) or spec.source
    metadata_raw = dict(getattr(matrix, "metadata", {}) or {})
    metadata_text = {str(k): str(v) for k, v in metadata_raw.items()}
    metadata_rows = [f"{k}: {v}" for k, v in metadata_text.items()]
    masked_count = int(np.count_nonzero(mask))
    grid = ResolvedGrid(
        x=x,
        y=y,
        z=z_grid,
        mask=mask,
        x_name=x_name,
        y_name=y_name,
        z_name=z_name,
        x_label=_view_label(x_name, x_units),
        y_label=_view_label(y_name, y_units),
        z_label=_view_label(z_name, z_units),
        x_units=x_units,
        y_units=y_units,
        z_units=z_units,
        source=source_name,
        source_var=str(getattr(matrix, "source_var", "") or ""),
        dims=list(getattr(matrix, "dims", []) or []),
        slice=dict(getattr(matrix, "slice", {}) or {}),
        metadata=metadata_raw,
        metadata_rows=metadata_rows,
        fill_value=getattr(matrix, "fill_value", None),
        true_coords=bool(getattr(matrix, "true_coords", True)),
        masked_count=masked_count,
    )
    matrix_meta = {
        "name": sheet.name,
        "rows": int(y.size),
        "cols": int(x.size),
        "x_name": x_name,
        "y_name": y_name,
        "value_name": z_name,
        "x_units": x_units,
        "y_units": y_units,
        "value_units": z_units,
        "masked_count": masked_count,
        "source": str(getattr(matrix, "source", "") or ""),
        "source_var": str(getattr(matrix, "source_var", "") or ""),
        "dims": list(getattr(matrix, "dims", []) or []),
        "slice": dict(getattr(matrix, "slice", {}) or {}),
        "metadata": metadata_text,
        "true_coords": bool(getattr(matrix, "true_coords", True)),
        "fill_value": getattr(matrix, "fill_value", None),
    }
    legend = spec.legend or z_name
    return ResolvedSeries(
        x=gx.reshape(-1),
        y=gy.reshape(-1),
        yerr=None,
        xerr=None,
        x_label=grid.x_label,
        y_label=grid.y_label,
        legend=legend,
        z=z_grid.reshape(-1),
        z_label=grid.z_label,
        grid=grid,
        matrix_meta=matrix_meta,
        source=spec.source,
    )


def _resolve_grouped_plot(
    project: Project, sheet: Any, spec: PlotSpec
) -> ResolvedSeries | None:
    xcol = sheet.column(spec.x)
    ycol = sheet.column(spec.y)
    if xcol is None or ycol is None:
        return None
    n = min(len(xcol), len(ycol))
    x_text: list[Any] = []
    x_data = np.asarray(getattr(xcol, "data", []), dtype=object).reshape(-1)
    for index in range(n):
        x_text.append(x_data[index] if index < x_data.size else "")
    y_vals = ycol.float_data()[:n]
    group_name = str(getattr(spec, "group", "") or "")
    group_vals: list[Any] | None = None
    if group_name:
        gcol = sheet.column(group_name)
        if gcol is not None:
            g_data = np.asarray(getattr(gcol, "data", []), dtype=object).reshape(-1)
            group_vals = [
                g_data[index] if index < g_data.size else "" for index in range(n)
            ]
    from .analysis import grouped as grouped_stats

    payload = grouped_stats.grouped_box_data(
        x_text,
        y_vals,
        group_vals,
        whisker=float(getattr(spec, "whisker", 1.5) or 1.5),
        test=str(getattr(spec, "stats_test", "welch_holm") or "welch_holm"),
        missing_groups=str(
            getattr(spec, "missing_groups", "omit_report") or "omit_report"
        ),
        palette=str(getattr(spec, "palette", "colorblind-8") or "colorblind-8"),
    )
    cat_index = {name: idx for idx, name in enumerate(payload["categories"])}
    x_numeric = np.asarray(
        [float(cat_index.get(str(value), np.nan)) for value in x_text],
        dtype=float,
    )
    return ResolvedSeries(
        x=x_numeric,
        y=y_vals,
        yerr=None,
        xerr=None,
        x_label=_label(xcol),
        y_label=_label(ycol),
        legend=spec.legend or ycol.name,
        grouped=payload,
        source=spec.source,
    )


def resolve_plot(project: Project, spec: PlotSpec) -> ResolvedSeries | None:
    """Resolve one plot spec to numeric arrays, or None if the source is gone."""
    sheet = project.sheet(spec.source)
    if sheet is None:
        return None
    style = _style_value(spec)
    if (
        getattr(sheet, "kind", "table") == "matrix"
        and getattr(sheet, "matrix", None) is not None
        and style in _MATRIX_STYLES
    ):
        resolved = _resolve_matrix_plot(project, sheet, spec)
        if resolved is not None:
            return resolved
    if style in _GROUPED_STYLES:
        return _resolve_grouped_plot(project, sheet, spec)
    xcol = sheet.column(spec.x)
    ycol = sheet.column(spec.y)
    if xcol is None or ycol is None:
        return None
    yerr_name = spec.yerr
    xerr_name = spec.xerr
    if style == "errorbar":
        if not yerr_name:
            yerr_name = next(
                (c.name for c in sheet.columns if c.col_type == ColumnType.YERR),
                None,
            )
        if not xerr_name:
            xerr_name = next(
                (c.name for c in sheet.columns if c.col_type == ColumnType.XERR),
                None,
            )
    yerrcol = sheet.column(yerr_name) if yerr_name else None
    xerrcol = sheet.column(xerr_name) if xerr_name else None
    zcol = sheet.column(spec.z) if getattr(spec, "z", "") else None

    date_axis: dict[str, Any] | None = None
    if _is_date_col(xcol):
        timezone = str(getattr(xcol, "timezone", "") or "")
        x = dates.column_epoch_seconds(xcol, timezone or None)
        date_axis = _date_axis_payload(
            x,
            timezone=timezone,
            locale=str(getattr(xcol, "date_locale", "") or ""),
            date_format=str(getattr(xcol, "date_format", "") or ""),
            locator="auto",
            missing_policy="skip_report",
        )
    else:
        x = xcol.float_data()
    y = ycol.float_data()
    n = min(x.size, y.size)
    x, y = x[:n], y[:n]
    yerr = yerrcol.float_data()[:n] if yerrcol is not None else None
    xerr = xerrcol.float_data()[:n] if xerrcol is not None else None
    z = zcol.float_data()[:n] if zcol is not None else None

    fit_surface = None
    if (
        bool(getattr(spec, "fit_surface", False))
        and style in ("3d surface", "3d scatter")
        and z is not None
    ):
        try:
            from .analysis import surface as surface_fit_mod

            fit_surface = surface_fit_mod.surface_fit_data(
                x,
                y,
                z,
                model=str(getattr(spec, "fit_model", "") or "Gaussian + plane"),
            )
        except Exception:  # noqa: BLE001 - fit overlay is optional
            fit_surface = None

    legend = spec.legend or ycol.name
    return ResolvedSeries(
        x,
        y,
        yerr,
        xerr,
        _label(xcol),
        _label(ycol),
        legend,
        z=z,
        z_label=_label(zcol),
        date_axis=date_axis,
        fit_surface=fit_surface,
        source=spec.source,
    )


def resolve_layer_date_axis(project: Project, layer: Layer) -> dict[str, Any] | None:
    """Layer-adjusted date axis payload for the first date-X plot in ``layer``."""
    for spec in getattr(layer, "plots", []):
        sheet = project.sheet(spec.source)
        if sheet is None:
            continue
        xcol = sheet.column(spec.x)
        if xcol is None or not _is_date_col(xcol):
            continue
        timezone = str(
            getattr(layer, "x_timezone", "") or getattr(xcol, "timezone", "") or ""
        )
        date_format = str(
            getattr(layer, "x_date_format", "")
            or getattr(xcol, "date_format", "")
            or ""
        )
        locale = str(
            getattr(layer, "x_date_locale", "")
            or getattr(xcol, "date_locale", "")
            or ""
        )
        locator = str(getattr(layer, "x_tick_locator", "auto") or "auto")
        missing_policy = str(
            getattr(layer, "missing_date_policy", "skip_report") or "skip_report"
        )
        epochs = dates.column_epoch_seconds(xcol, timezone or None)
        payload = _date_axis_payload(
            epochs,
            timezone=timezone,
            locale=locale,
            date_format=date_format,
            locator=locator,
            missing_policy=missing_policy,
        )
        if missing_policy == "gap" and payload.get("missing_count"):
            payload["note"] = f"{payload['note']} · gaps kept"
        elif missing_policy == "zero" and payload.get("missing_count"):
            payload["note"] = (
                f"{payload['missing_count']} missing date(s) filled with 0"
            )
        return payload
    return None


def resolve_layer(project: Project, layer: Layer) -> list[ResolvedSeries]:
    series = []
    for spec in layer.plots:
        resolved = resolve_plot(project, spec)
        if resolved is not None:
            series.append(resolved)
    return series


def resolve_layer_plots(
    project: Project, layer: Layer
) -> list[tuple[int, PlotSpec, ResolvedSeries]]:
    """Resolved series bound to their original plot index and spec.

    Keeping the original index/spec lets renderers skip a series whose source
    disappeared without pairing the next plot's style or colour with another
    series' data.
    """
    out: list[tuple[int, PlotSpec, ResolvedSeries]] = []
    for index, spec in enumerate(layer.plots):
        resolved = resolve_plot(project, spec)
        if resolved is not None:
            out.append((index, spec, resolved))
    return out


def auto_axis_labels(project: Project, layer: Layer) -> tuple[str, str]:
    """Axis labels: explicit override, else derived from the first plot."""
    x_label, y_label = layer.x_label, layer.y_label
    if (not x_label or not y_label) and layer.plots:
        resolved = resolve_plot(project, layer.plots[0])
        if resolved is not None:
            x_label = x_label or resolved.x_label
            y_label = y_label or resolved.y_label
    return x_label, y_label


def first_xy(project: Project) -> tuple[np.ndarray, np.ndarray, str, str] | None:
    """First plottable X/Y pair in the project (used to seed a new graph)."""
    from .model import ColumnType

    for book in project.workbooks:
        for sheet in book.sheets:
            xcol = next(
                (c for c in sheet.columns if c.col_type == ColumnType.X and len(c)),
                None,
            )
            ycol = next(
                (c for c in sheet.columns if c.col_type == ColumnType.Y and len(c)),
                None,
            )
            if xcol is not None and ycol is not None and xcol is not ycol:
                return (
                    xcol.float_data(),
                    ycol.float_data(),
                    _label(xcol),
                    _label(ycol),
                )
    return None


def make_plot_for_column(project: Project, source: str, name: str) -> PlotSpec | None:
    """Build a sensible plot spec for a single dragged column.

    An X column is paired with the sheet's first Y column; a Y column is paired with
    the sheet's first X column. Returns None if nothing sensible can be paired.
    """
    from .model import ColumnType, PlotSpec

    sheet = project.sheet(source)
    if sheet is None:
        return None
    column = sheet.column(name)
    if column is None:
        return None
    if column.col_type == ColumnType.X:
        partner = next(
            (
                c
                for c in sheet.columns
                if c.col_type == ColumnType.Y and c is not column
            ),
            None,
        )
        if partner is None:
            return None
        return PlotSpec(source=source, x=name, y=partner.name)
    partner = next(
        (c for c in sheet.columns if c.col_type == ColumnType.X and c is not column),
        None,
    )
    if partner is None:
        partner = next((c for c in sheet.columns if c is not column), None)
    if partner is None:
        return None
    return PlotSpec(source=source, x=partner.name, y=name)


def make_default_graph(project: Project, name: str) -> Graph | None:
    """Create a graph pre-populated with the project's first X/Y pair."""
    from .model import ColumnType, PlotSpec

    graph = Graph(name)
    pair = None
    for book in project.workbooks:
        for sheet in book.sheets:
            xcol = next(
                (c for c in sheet.columns if c.col_type == ColumnType.X and len(c)),
                None,
            )
            ycol = next(
                (c for c in sheet.columns if c.col_type == ColumnType.Y and len(c)),
                None,
            )
            if xcol is not None and ycol is not None and xcol is not ycol:
                pair = (f"{book.name}/{sheet.name}", xcol.name, ycol.name)
                break
        if pair:
            break
    if pair:
        graph.first_layer.add_plot(PlotSpec(source=pair[0], x=pair[1], y=pair[2]))
    return graph


def grid_xyz(
    x: Sequence[float],
    y: Sequence[float],
    z: Sequence[float],
    *,
    nx: int = 80,
    ny: int = 80,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Grid scattered X-Y-Z samples onto a regular mesh for heatmap/3D-surface.

    Returns ``(gx, gy, grid)`` where ``gx``/``gy`` are the 1-D axes and ``grid``
    is a ``(ny, nx)`` matrix of interpolated values (linear interpolation with a
    nearest-neighbour fill at the convex hull edge). Points with non-finite
    coordinates are dropped; if there is not enough usable data every cell is NaN.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    z = np.asarray(z, dtype=float)
    if x.shape != y.shape or x.shape != z.shape:
        x, y, z = np.broadcast_arrays(x, y, z)
        x, y, z = x.astype(float), y.astype(float), z.astype(float)
    mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    x, y, z = x[mask], y[mask], z[mask]
    if x.size < 4 or x.min() >= x.max() or y.min() >= y.max():
        gx = (
            np.linspace(0, 1, nx)
            if x.max() <= x.min()
            else np.linspace(x.min(), x.max(), nx)
        )
        gy = (
            np.linspace(0, 1, ny)
            if y.max() <= y.min()
            else np.linspace(y.min(), y.max(), ny)
        )
        grid = np.full((ny, nx), np.nan)
        return gx, gy, grid

    gx = np.linspace(float(x.min()), float(x.max()), nx)
    gy = np.linspace(float(y.min()), float(y.max()), ny)
    gxx, gyy = np.meshgrid(gx, gy)

    from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator

    linear = LinearNDInterpolator(np.column_stack([x, y]), z)
    nearest = NearestNDInterpolator(np.column_stack([x, y]), z)
    grid = linear(gxx, gyy)
    holes = ~np.isfinite(grid)
    if holes.any():
        grid[holes] = nearest(gxx, gyy)[holes]
    return gx, gy, grid


__all__ = [
    "ResolvedGrid",
    "ResolvedSeries",
    "auto_axis_labels",
    "first_xy",
    "grid_xyz",
    "make_default_graph",
    "make_plot_for_column",
    "resolve_layer",
    "resolve_layer_date_axis",
    "resolve_layer_plots",
    "resolve_plot",
]
