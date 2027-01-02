"""Shared row selection model: stable source-row IDs and range analysis."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np

from . import dates
from .analysis import descriptive, ranged, regression
from .analysis.result import AnalysisResult
from .model import Column, ColumnType

_SELECTION_ACTIONS = [
    "Fit selected range",
    "Compute slope on selection",
    "Copy values",
    "Clear",
]


def _label(col: Any) -> str:
    if col is None:
        return ""
    text = str(getattr(col, "name", ""))
    units = getattr(col, "units", "")
    if units:
        text += f" ({units})"
    return text


def _is_date_column(col: Any) -> bool:
    if col is None:
        return False
    kind = getattr(col, "col_type", None)
    col_type = str(getattr(kind, "value", kind) or "")
    dtype = getattr(col, "dtype", None)
    return col_type == "Date" or (
        dtype is not None and getattr(dtype, "kind", "") == "M"
    )


def _x_values(col: Any, timezone: str = "") -> np.ndarray:
    if _is_date_column(col):
        return dates.column_epoch_seconds(col, timezone or None)
    return col.float_data()


def _row_ids(sheet: Any, indices: list[int]) -> list[int]:
    ensure = getattr(sheet, "ensure_row_ids", None)
    if callable(ensure):
        ensure()
    ids = getattr(sheet, "row_ids", None)
    if isinstance(ids, list) and len(ids) >= (max(indices) + 1 if indices else 0):
        return [int(ids[i]) for i in indices]
    return [int(i) + 1 for i in indices]


def _range_text(lo: float, hi: float) -> str:
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return "—"
    return f"{lo:.4g} – {hi:.4g}"


@dataclass
class Selection:
    source: str = ""
    row_ids: list[int] = field(default_factory=list)
    rows: list[int] = field(default_factory=list)
    row_start: int = 0
    row_end: int = 0
    x_column: str = ""
    y_column: str = ""
    x_min: float = 0.0
    x_max: float = 0.0
    y_min: float = 0.0
    y_max: float = 0.0
    count: int = 0
    total: int = 0
    graph: str = ""
    panel: int = 0
    active: bool = False
    x_label: str = ""
    y_label: str = ""
    x_text: str = ""
    y_text: str = ""
    linked_views: list[dict[str, str]] = field(default_factory=list)
    actions: list[str] = field(default_factory=lambda: list(_SELECTION_ACTIONS))

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": bool(self.active),
            "source": self.source,
            "graph": self.graph,
            "panel": int(self.panel),
            "x_column": self.x_column,
            "y_column": self.y_column,
            "row_ids": [int(v) for v in self.row_ids],
            "row_start": int(self.row_start),
            "row_end": int(self.row_end),
            "x_label": self.x_label,
            "y_label": self.y_label,
            "x_min": float(self.x_min),
            "x_max": float(self.x_max),
            "y_min": float(self.y_min),
            "y_max": float(self.y_max),
            "count": int(self.count),
            "total": int(self.total),
            "x_text": self.x_text,
            "y_text": self.y_text,
            "linked_views": [dict(item) for item in self.linked_views],
            "actions": list(self.actions),
        }

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Selection:
        return cls(
            active=bool(payload.get("active", False)),
            source=str(payload.get("source", "") or ""),
            graph=str(payload.get("graph", "") or ""),
            panel=int(payload.get("panel", 0) or 0),
            x_column=str(payload.get("x_column", "") or ""),
            y_column=str(payload.get("y_column", "") or ""),
            row_ids=[int(v) for v in payload.get("row_ids", []) or []],
            rows=[int(v) for v in payload.get("rows", []) or []],
            row_start=int(payload.get("row_start", 0) or 0),
            row_end=int(payload.get("row_end", 0) or 0),
            x_label=str(payload.get("x_label", "") or ""),
            y_label=str(payload.get("y_label", "") or ""),
            x_min=float(payload.get("x_min", 0.0) or 0.0),
            x_max=float(payload.get("x_max", 0.0) or 0.0),
            y_min=float(payload.get("y_min", 0.0) or 0.0),
            y_max=float(payload.get("y_max", 0.0) or 0.0),
            count=int(payload.get("count", 0) or 0),
            total=int(payload.get("total", 0) or 0),
            x_text=str(payload.get("x_text", "") or ""),
            y_text=str(payload.get("y_text", "") or ""),
            linked_views=[dict(item) for item in (payload.get("linked_views") or [])],
            actions=[str(a) for a in (payload.get("actions") or _SELECTION_ACTIONS)],
        )


def _linked_views(
    project: Any, sheet: Any, source: str, graph: str
) -> list[dict[str, str]]:
    views = [{"name": getattr(sheet, "name", source), "detail": "highlighted rows"}]
    for item in getattr(project, "graphs", []):
        for layer in getattr(item, "layers", []):
            if any(getattr(spec, "source", "") == source for spec in layer.plots):
                views.append({"name": item.name, "detail": "overlay"})
                break
    for item in getattr(project, "graphs", []):
        if item.name == graph and not any(v["name"] == graph for v in views):
            views.append({"name": graph, "detail": "overlay"})
    return views


def _make_selection(
    project: Any,
    sheet: Any,
    indices: list[int],
    x_values: np.ndarray,
    y_values: np.ndarray,
    *,
    source: str,
    x_column: str,
    y_column: str,
    graph: str,
    panel: int,
) -> Selection:
    total = int(getattr(sheet, "num_rows", 0) or 0)
    xcol = sheet.column(x_column) if x_column else None
    ycol = sheet.column(y_column) if y_column else None
    if not indices:
        return Selection(
            active=False,
            source=source,
            graph=graph,
            panel=int(panel),
            x_column=x_column,
            y_column=y_column,
            total=total,
            x_label=_label(xcol),
            y_label=_label(ycol),
            linked_views=_linked_views(project, sheet, source, graph),
        )
    xs = np.asarray(x_values, dtype=float)[indices]
    ys = np.asarray(y_values, dtype=float)[indices]
    finite_x = xs[np.isfinite(xs)]
    finite_y = ys[np.isfinite(ys)]
    x_min = float(finite_x.min()) if finite_x.size else 0.0
    x_max = float(finite_x.max()) if finite_x.size else 0.0
    y_min = float(finite_y.min()) if finite_y.size else 0.0
    y_max = float(finite_y.max()) if finite_y.size else 0.0
    return Selection(
        active=True,
        source=source,
        graph=graph,
        panel=int(panel),
        x_column=x_column,
        y_column=y_column,
        row_ids=_row_ids(sheet, indices),
        rows=list(indices),
        row_start=int(indices[0]) + 1,
        row_end=int(indices[-1]) + 1,
        x_label=_label(xcol),
        y_label=_label(ycol),
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        count=len(indices),
        total=total,
        x_text=_range_text(x_min, x_max),
        y_text=_range_text(y_min, y_max),
        linked_views=_linked_views(project, sheet, source, graph),
    )


def select_rows(
    sheet: Any,
    row_start: int,
    row_end: int,
    *,
    source: str = "",
    x_column: str = "",
    y_column: str = "",
    graph: str = "",
    panel: int = 0,
    project: Any = None,
) -> Selection:
    """Select an inclusive 1-based row range, preserving stable row IDs."""
    total = int(getattr(sheet, "num_rows", 0) or 0)
    if total <= 0:
        return Selection(
            source=source,
            x_column=x_column,
            y_column=y_column,
            graph=graph,
            panel=int(panel),
        )
    start = int(row_start)
    end = int(row_end)
    if start > end:
        start, end = end, start
    start = max(1, min(start, total))
    end = max(1, min(end, total))
    indices = list(range(start - 1, end))
    xcol = sheet.column(x_column) if x_column else None
    ycol = sheet.column(y_column) if y_column else None
    x_values = _x_values(xcol) if xcol is not None else np.full(total, np.nan)
    y_values = ycol.float_data() if ycol is not None else np.full(total, np.nan)
    n = min(total, x_values.size, y_values.size)
    if n < total:
        x_values = np.pad(x_values[:n], (0, total - n), constant_values=np.nan)
        y_values = np.pad(y_values[:n], (0, total - n), constant_values=np.nan)
    selection = _make_selection(
        project if project is not None else _NullProject(),
        sheet,
        indices,
        x_values,
        y_values,
        source=source,
        x_column=x_column,
        y_column=y_column,
        graph=graph,
        panel=panel,
    )
    return selection


class _NullProject:
    graphs: ClassVar[list[Any]] = []


def _build_x_selection(
    project: Any,
    sheet: Any,
    x_column: str,
    y_column: str,
    x_values: np.ndarray,
    x_min: float | None,
    x_max: float | None,
    *,
    graph: str = "",
    panel: int = 0,
) -> Selection:
    source = project.source_for(sheet)
    ycol = sheet.column(y_column)
    if ycol is None:
        raise KeyError(f"no column {y_column!r} in {source!r}")
    y_values = ycol.float_data()
    x_arr = np.asarray(x_values, dtype=float).reshape(-1)
    total = int(sheet.num_rows)
    n = min(total, x_arr.size, y_values.size)
    x_arr = x_arr[:n]
    y_values = y_values[:n]
    mask = np.isfinite(x_arr)
    if x_min is not None or x_max is not None:
        lo = -math.inf if x_min is None else min(float(x_min), float(x_max))
        hi = math.inf if x_max is None else max(float(x_min), float(x_max))
        mask &= (x_arr >= lo) & (x_arr <= hi)
    indices = [int(i) for i in np.nonzero(mask)[0].tolist()]
    # Pad x/y to sheet length so _make_selection indexing is safe.
    if n < total:
        x_full = np.pad(x_arr, (0, total - n), constant_values=np.nan)
        y_full = np.pad(y_values, (0, total - n), constant_values=np.nan)
    else:
        x_full, y_full = x_arr, y_values
    return _make_selection(
        project,
        sheet,
        indices,
        x_full,
        y_full,
        source=source,
        x_column=x_column,
        y_column=y_column,
        graph=graph,
        panel=panel,
    )


def select_x_range(
    project: Any,
    source: str,
    x_column: str,
    y_column: str,
    x_min: float | None,
    x_max: float | None,
    *,
    graph: str = "",
    panel: int = 0,
) -> Selection:
    """Select rows whose X lies inside ``[x_min, x_max]`` (inclusive)."""
    sheet = project.sheet(source)
    if sheet is None:
        raise KeyError(f"no worksheet {source!r}")
    xcol = sheet.column(x_column)
    if xcol is None:
        raise KeyError(f"no column {x_column!r} in {source!r}")
    x_values = _x_values(xcol)
    return _build_x_selection(
        project,
        sheet,
        x_column,
        y_column,
        x_values,
        x_min,
        x_max,
        graph=graph,
        panel=panel,
    )


def _sheet_indices(project: Any, selection: Selection) -> tuple[Any, list[int]]:
    sheet = project.sheet(selection.source)
    if sheet is None:
        raise KeyError(f"no worksheet {selection.source!r}")
    total = int(sheet.num_rows)
    if selection.rows:
        rows = [int(r) for r in selection.rows if 0 <= int(r) < total]
        if rows:
            return sheet, rows
    indices: list[int] = []
    row_index = getattr(sheet, "row_index", None)
    if callable(row_index):
        for rid in selection.row_ids:
            found = row_index(rid)
            if found is not None:
                indices.append(int(found))
    if not indices and selection.row_ids:
        total = int(sheet.num_rows)
        for rid in selection.row_ids:
            idx = int(rid) - 1
            if 0 <= idx < total:
                indices.append(idx)
    if not indices and selection.row_start and selection.row_end:
        indices = list(
            range(
                max(0, selection.row_start - 1),
                min(int(sheet.num_rows), selection.row_end),
            )
        )
    return sheet, indices


def selection_arrays(project: Any, selection: Selection) -> dict[str, Any]:
    """Return the selected rows' X/Y arrays plus row indices/IDs."""
    sheet, indices = _sheet_indices(project, selection)
    xcol = sheet.column(selection.x_column) if selection.x_column else None
    ycol = sheet.column(selection.y_column) if selection.y_column else None
    if xcol is None:
        raise KeyError(f"no column {selection.x_column!r} in {selection.source!r}")
    if ycol is None:
        raise KeyError(f"no column {selection.y_column!r} in {selection.source!r}")
    x = _x_values(xcol)
    y = ycol.float_data()
    if indices:
        idx = np.asarray(indices, dtype=int)
        x = x[idx]
        y = y[idx]
    else:
        x = np.asarray([], dtype=float)
        y = np.asarray([], dtype=float)
    return {
        "x": np.asarray(x, dtype=float),
        "y": np.asarray(y, dtype=float),
        "indices": indices,
        "row_ids": list(selection.row_ids),
        "sheet": sheet,
        "source": selection.source,
        "x_label": selection.x_label or _label(xcol),
        "y_label": selection.y_label or _label(ycol),
    }


def selection_analysis(
    project: Any,
    selection: Selection,
    kind: str = "fit",
    **params: Any,
) -> AnalysisResult:
    """Run fit/slope/stats on exactly the selected rows."""
    arrays = selection_arrays(project, selection)
    x, y = arrays["x"], arrays["y"]
    mode = str(kind or "fit").strip().lower()
    if mode == "slope":
        result = ranged.slope_between(
            x,
            y,
            params.get("x0", params.get("x_min")),
            params.get("x1", params.get("x_max")),
        )
    elif mode == "stats":
        result = descriptive.summarize(
            y,
            name=selection.y_column or "Selection",
            cl=float(params.get("cl", 0.95) or 0.95),
        )
        finite_x = x[np.isfinite(x)]
        result.summary["Selected rows"] = float(min(x.size, y.size))
        if finite_x.size:
            result.summary["X N"] = float(finite_x.size)
            result.summary["X Mean"] = float(np.mean(finite_x))
            result.summary["X Min"] = float(np.min(finite_x))
            result.summary["X Max"] = float(np.max(finite_x))
            result.summary["X Std Dev"] = (
                float(np.std(finite_x, ddof=1)) if finite_x.size > 1 else 0.0
            )
        if finite_x.size and np.isfinite(y).any():
            # Keep the result table-friendly for the active selection panel.
            pass
    else:
        result = regression.linear_fit(
            x,
            y,
            x_min=params.get("x_min"),
            x_max=params.get("x_max"),
            confidence=float(params.get("confidence", 0.95) or 0.95),
            through_origin=bool(params.get("through_origin", False)),
        )
        if result.parameters:
            result.summary["Slope"] = float(result.parameters[0].value)
        if len(result.parameters) > 1:
            result.summary["Intercept"] = float(result.parameters[1].value)
        result.summary["Selected rows"] = float(min(x.size, y.size))
    if selection.active:
        note = (
            f"Selection {selection.source}: rows {selection.row_start}–"
            f"{selection.row_end} ({selection.count} of {selection.total})"
        )
        result.notes = f"{result.notes}\n{note}" if result.notes else note
    return result


def _safe_name(text: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "_" else "_" for ch in text)
    return cleaned or "Result"


def result_columns(result: AnalysisResult) -> dict[str, np.ndarray]:
    """Convert an analysis result's curves to named worksheet columns."""
    columns: dict[str, np.ndarray] = {}
    for name, (x, y) in (result.curves or {}).items():
        prefix = "Fit" if str(name).strip().lower() == "fit" else _safe_name(str(name))
        columns[f"{prefix}_X"] = np.asarray(x, dtype=float)
        columns[f"{prefix}_Y"] = np.asarray(y, dtype=float)
    return columns


def _annotation_text(selection: Selection, result: AnalysisResult) -> str:
    title = result.title or result.kind
    parts = [title]
    if "Slope" in result.summary and math.isfinite(float(result.summary["Slope"])):
        parts.append(f"slope={float(result.summary['Slope']):.4g}")
    if "R²" in result.summary and math.isfinite(float(result.summary["R²"])):
        parts.append(f"R²={float(result.summary['R²']):.4g}")
    if "N" in result.summary and math.isfinite(float(result.summary["N"])):
        parts.append(f"N={int(result.summary['N'])}")
    parts.append(f"rows {selection.row_start}–{selection.row_end}")
    return " · ".join(parts)


def apply_selection_result(
    api: Any,
    selection: Selection,
    result: AnalysisResult,
    mode: str = "both",
) -> dict[str, Any]:
    """Add result columns and/or a graph annotation as one undoable step."""
    from .commands import (
        AddAnnotationCommand,
        AddColumnCommand,
        MacroCommand,
    )
    from .model import Annotation
    from .model.graph import next_annotation_position

    if not selection.source:
        raise ValueError("selection has no source sheet")
    sheet = api.sheet(selection.source)
    source = api.qualified_source(selection.source)
    mode_text = str(mode or "both").strip().lower()
    commands: list[Any] = []
    added_columns: list[str] = []
    if mode_text in ("both", "columns", "column", "graph"):
        for name, values in result_columns(result).items():
            unique = sheet.unique_column_name(name)
            col_type = ColumnType.X if unique.endswith("_X") else ColumnType.Y
            column = Column(unique, col_type, values)
            commands.append(AddColumnCommand(sheet, column, source=source))
            added_columns.append(unique)
    annotation_text = ""
    target_graph = None
    if mode_text in ("both", "annotation", "graph"):
        graph_name = selection.graph
        if not graph_name and getattr(api.project, "graphs", None):
            graph_name = api.project.graphs[0].name
        if graph_name:
            try:
                target_graph = api.graph(graph_name)
            except KeyError:
                target_graph = None
        if target_graph is not None:
            annotation_text = _annotation_text(selection, result)
            x, y = next_annotation_position(target_graph)
            annotation = Annotation(
                text=annotation_text,
                x=x,
                y=y,
                panel=int(selection.panel or 0),
            )
            commands.append(AddAnnotationCommand(target_graph, annotation))
    macro = MacroCommand(commands, label="Apply selection analysis")
    if commands:
        api._push(macro)
    macro.columns = added_columns  # type: ignore[attr-defined]
    macro.annotation = annotation_text  # type: ignore[attr-defined]
    macro.graph = target_graph.name if target_graph is not None else ""  # type: ignore[attr-defined]
    macro.mode = mode_text  # type: ignore[attr-defined]
    return macro


__all__ = [
    "Selection",
    "apply_selection_result",
    "result_columns",
    "select_rows",
    "select_x_range",
    "selection_analysis",
    "selection_arrays",
]
