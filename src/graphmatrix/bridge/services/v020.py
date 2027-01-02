"""Bridge helpers for GraphMatrix 0.2.0.

Selection, reproducible recipes, matrix/NetCDF imports, figure composition,
formula-status snapshots and date-axis payloads live here so ``runtime.py``
stays a thin dispatcher. All functions receive the runtime as their first
argument (duck-typed) and keep view state separate from project mutations.
"""

from __future__ import annotations

import contextlib
import copy
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from graphmatrix.core.model import Inset
from graphmatrix.core.model.formula import column_letter


def _json_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def json_safe(value: Any) -> Any:
    """Recursively convert numpy/NaN values into strict JSON-safe objects."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return [json_safe(v) for v in value.tolist()]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, Path):
        return str(value)
    return value


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


def selection_default() -> dict[str, Any]:
    return {
        "active": False,
        "source": "",
        "graph": "",
        "panel": 0,
        "x_column": "",
        "y_column": "",
        "row_ids": [],
        "rows": [],
        "row_start": 0,
        "row_end": 0,
        "x_min": 0.0,
        "x_max": 0.0,
        "y_min": 0.0,
        "y_max": 0.0,
        "count": 0,
        "total": 0,
        "x_label": "",
        "y_label": "",
        "x_text": "",
        "y_text": "",
        "linked_views": [],
        "actions": ["fit", "slope", "stats", "copy", "clear"],
    }


def selection_payload(runtime: Any, graph: Any = None) -> dict[str, Any]:
    state = copy.deepcopy(
        getattr(runtime, "selection_state", None) or selection_default()
    )
    out = selection_default()
    out.update(state)
    # Drop internal 0-based rows from the transport payload (keep row_ids).
    out.pop("rows", None)
    if out.get("active"):
        out["row_ids"] = [int(v) for v in (out.get("row_ids") or [])]
        out["row_start"] = int(out.get("row_start", 0) or 0)
        out["row_end"] = int(out.get("row_end", 0) or 0)
        out["count"] = int(out.get("count", len(out["row_ids"])) or len(out["row_ids"]))
        out["total"] = int(out.get("total", 0) or 0)
        out["x_min"] = float(out.get("x_min", 0.0) or 0.0)
        out["x_max"] = float(out.get("x_max", 0.0) or 0.0)
        out["y_min"] = float(out.get("y_min", 0.0) or 0.0)
        out["y_max"] = float(out.get("y_max", 0.0) or 0.0)
        out["x_text"] = str(out.get("x_text") or "")
        out["y_text"] = str(out.get("y_text") or "")
        out["linked_views"] = list(out.get("linked_views") or [])
        out["actions"] = ["fit", "slope", "stats", "copy", "clear"]
    else:
        out["row_ids"] = []
        out["rows"] = []
    if graph is not None:
        out["graph"] = str(getattr(graph, "name", "") or out.get("graph", ""))
    out.pop("rows", None)
    return json_safe(out)


def _source_has_data(runtime: Any, source: str) -> bool:
    try:
        return runtime._sheet(source) is not None
    except Exception:  # noqa: BLE001
        return False


def _resolve_selection_target(
    runtime: Any, params: dict[str, Any]
) -> tuple[Any, int, str, str, str]:
    """Resolve ``(sheet, panel, source, x_column, y_column)`` for a selection."""
    project = runtime.state.project
    graph = None
    graph_name = str(params.get("graph") or "")
    if graph_name:
        graph = project.graph(graph_name)
        if graph is None:
            raise ValueError(f"unknown graph: {graph_name}")
    else:
        graph = runtime.state.active_graph
    panel = int(params.get("panel", 0) or 0)

    source = str(params.get("sheet") or params.get("source") or "")
    x_column = str(params.get("x") or params.get("x_column") or "")
    y_column = str(params.get("y") or params.get("y_column") or "")
    if graph is not None and (not source or not x_column or not y_column):
        layers = list(graph.layers) or [graph.first_layer]
        layer = layers[max(0, min(panel, len(layers) - 1))]
        spec = None
        for candidate in layer.plots:
            if source and candidate.source != source:
                continue
            if x_column and candidate.x != x_column:
                continue
            spec = candidate
            break
        if spec is None and not source and layer.plots:
            spec = layer.plots[0]
        if spec is not None:
            source = source or spec.source
            x_column = x_column or spec.x
            y_column = y_column or spec.y
            with contextlib.suppress(ValueError):
                panel = layers.index(layer)
    if not source:
        sheet = runtime._sheet()
    else:
        sheet = project.sheet(source)
        if sheet is None:
            raise ValueError(f"unknown sheet: {source}")
    if sheet is None:
        raise ValueError("no worksheet available for selection")
    if not x_column:
        xcol = next((c for c in sheet.columns if c.col_type.value == "X"), None)
        if xcol is None and sheet.columns:
            xcol = sheet.columns[0]
        x_column = xcol.name if xcol is not None else ""
    if not y_column:
        ycol = next(
            (
                c
                for c in sheet.columns
                if c.col_type.value == "Y" and c.name != x_column
            ),
            None,
        )
        if ycol is None:
            ycol = next((c for c in sheet.columns if c.name != x_column), None)
        y_column = ycol.name if ycol is not None else x_column
    source = project.source_for(sheet) or source
    return sheet, panel, source, x_column, y_column


def _linked_views(
    runtime: Any, graph_name: str, source: str, count: int
) -> list[dict[str, str]]:
    project = runtime.state.project
    views: list[dict[str, str]] = []
    sheet_name = source.split("/")[-1] if "/" in source else source
    views.append(
        {
            "name": f"{sheet_name} · highlighted rows",
            "detail": f"{count} rows",
        }
    )
    for graph in project.graphs:
        if graph.name == graph_name:
            continue
        for layer in graph.layers:
            if any(spec.source == source for spec in layer.plots):
                views.append(
                    {
                        "name": f"{graph.name} · overlay",
                        "detail": "linked source",
                    }
                )
                break
    return views


def apply_selection_state(
    runtime: Any,
    *,
    source: str,
    graph_name: str,
    panel: int,
    x_column: str,
    y_column: str,
    rows: list[int],
    row_ids: list[int],
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    total: int,
    x_label: str,
    y_label: str,
) -> dict[str, Any]:
    rows_sorted = sorted({int(r) for r in rows if int(r) >= 0})
    row_ids = [int(v) for v in row_ids]
    count = len(rows_sorted)
    state = {
        "active": count > 0,
        "source": source,
        "graph": graph_name,
        "panel": int(panel),
        "x_column": x_column,
        "y_column": y_column,
        "row_ids": row_ids,
        "rows": rows_sorted,
        "row_start": (rows_sorted[0] + 1) if rows_sorted else 0,
        "row_end": (rows_sorted[-1] + 1) if rows_sorted else 0,
        "x_min": float(x_min),
        "x_max": float(x_max),
        "y_min": float(y_min),
        "y_max": float(y_max),
        "count": count,
        "total": int(total),
        "x_label": x_label,
        "y_label": y_label,
        "x_text": f"{x_min:.3g}–{x_max:.3g}",
        "y_text": f"{y_min:.3g}–{y_max:.3g}",
        "linked_views": _linked_views(runtime, graph_name, source, count),
    }
    runtime.selection_state = state
    # Keep worksheet selection rows in step for linked highlighting.
    if rows_sorted and runtime.ws_ui:
        ws_sel = runtime.ws_ui.setdefault("selection", {})
        ws_sel["row_start"] = rows_sorted[0] + 1
        ws_sel["row_end"] = rows_sorted[-1] + 1
    return state


def selection_set_range(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.selection import select_x_range

    sheet, panel, source, x_column, y_column = _resolve_selection_target(
        runtime, params
    )
    x_min = params.get("x_min", params.get("x0", params.get("from")))
    x_max = params.get("x_max", params.get("x1", params.get("to")))
    if x_min is None or x_max is None:
        raise ValueError("selection.set_range requires x_min and x_max")
    if not x_column:
        raise ValueError("selection.set_range could not resolve an X column")
    graph_name = str(params.get("graph") or "") or (
        runtime.state.active_graph.name if runtime.state.active_graph else ""
    )
    selection = select_x_range(
        runtime.state.project,
        source,
        x_column,
        y_column,
        float(x_min),
        float(x_max),
        graph=graph_name,
        panel=panel,
    )
    apply_selection_state(
        runtime,
        source=source,
        graph_name=graph_name,
        panel=panel,
        x_column=x_column,
        y_column=y_column,
        rows=list(selection.rows),
        row_ids=list(selection.row_ids),
        x_min=selection.x_min,
        x_max=selection.x_max,
        y_min=selection.y_min,
        y_max=selection.y_max,
        total=selection.total,
        x_label=selection_x_label(sheet, x_column),
        y_label=selection_y_label(sheet, y_column),
    )
    runtime._record_provenance(
        "selection",
        f"Selected {len(selection.rows)} rows on {graph_name or source} "
        f"({x_column} {selection.x_min:.3g}–{selection.x_max:.3g})",
    )
    return {
        "revision": runtime._bump(),
        "selection": selection_payload(runtime),
    }


def selection_x_label(sheet: Any, name: str) -> str:
    col = sheet.column(name) if sheet is not None and name else None
    if col is None:
        return name
    return f"{col.name} ({col.units})" if col.units else col.name


def selection_y_label(sheet: Any, name: str) -> str:
    return selection_x_label(sheet, name)


def selection_set_rows(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.selection import select_rows

    sheet, panel, source, x_column, y_column = _resolve_selection_target(
        runtime, params
    )
    start = int(params.get("row_start", params.get("start", 1)) or 1)
    end = int(params.get("row_end", params.get("end", start)) or start)
    graph_name = str(params.get("graph") or "") or (
        runtime.state.active_graph.name if runtime.state.active_graph else ""
    )
    selection = select_rows(
        sheet,
        start,
        end,
        source=source,
        x_column=x_column,
        y_column=y_column,
        graph=graph_name,
        panel=panel,
    )
    apply_selection_state(
        runtime,
        source=source,
        graph_name=graph_name,
        panel=panel,
        x_column=x_column,
        y_column=y_column,
        rows=list(selection.rows),
        row_ids=list(selection.row_ids),
        x_min=selection.x_min,
        x_max=selection.x_max,
        y_min=selection.y_min,
        y_max=selection.y_max,
        total=selection.total,
        x_label=selection_x_label(sheet, x_column),
        y_label=selection_y_label(sheet, y_column),
    )
    return {"revision": runtime._bump(), "selection": selection_payload(runtime)}


def selection_clear(
    runtime: Any, _params: dict[str, Any] | None = None
) -> dict[str, Any]:
    runtime.selection_state = selection_default()
    return {"revision": runtime._bump(), "selection": selection_payload(runtime)}


def _selection_from_state(runtime: Any) -> Any:
    from graphmatrix.core.selection import select_rows, select_x_range

    state = runtime.selection_state or {}
    if not state.get("active"):
        raise ValueError("no active selection")
    project = runtime.state.project
    sheet = project.sheet(state["source"])
    if sheet is None:
        raise ValueError(f"selection source sheet no longer exists: {state['source']}")
    x_column = state.get("x_column", "")
    y_column = state.get("y_column", "")
    # Rebuild exactly from the stored 0-based row indices to preserve gaps.
    rows = [int(r) for r in state.get("rows", [])]
    if state.get("row_ids"):
        mapped = [
            idx
            for rid in state.get("row_ids") or []
            if (idx := sheet.row_index(int(rid))) is not None
        ]
        if mapped:
            rows = mapped
    if rows:
        from graphmatrix.core.selection import Selection

        row_ids = [sheet.row_id(r) for r in rows if 0 <= r < sheet.num_rows]
        rows = [r for r in rows if 0 <= r < sheet.num_rows]
        x_vals = _column_values(sheet, x_column)
        y_vals = _column_values(sheet, y_column)
        xs = x_vals[rows] if rows and x_vals is not None else np.array([])
        ys = y_vals[rows] if rows and y_vals is not None else np.array([])
        mask = np.isfinite(xs) & np.isfinite(ys)
        finite_x = xs[mask]
        finite_y = ys[mask]
        return Selection(
            active=True,
            source=state["source"],
            row_ids=row_ids,
            rows=rows,
            row_start=rows[0] + 1 if rows else 0,
            row_end=rows[-1] + 1 if rows else 0,
            x_column=x_column,
            y_column=y_column,
            x_min=float(finite_x.min()) if finite_x.size else 0.0,
            x_max=float(finite_x.max()) if finite_x.size else 0.0,
            y_min=float(finite_y.min()) if finite_y.size else 0.0,
            y_max=float(finite_y.max()) if finite_y.size else 0.0,
            count=len(rows),
            total=sheet.num_rows,
            x_label=state.get("x_label", ""),
            y_label=state.get("y_label", ""),
            linked_views=list(state.get("linked_views") or []),
            graph=state.get("graph", ""),
            panel=int(state.get("panel", 0) or 0),
        )
    if x_column and state.get("x_min") is not None:
        return select_x_range(
            project,
            state["source"],
            x_column,
            y_column,
            float(state["x_min"]),
            float(state["x_max"]),
            graph=state.get("graph", ""),
            panel=int(state.get("panel", 0) or 0),
        )
    return select_rows(sheet, state.get("row_start", 1), state.get("row_end", 1))


def _column_values(sheet: Any, name: str) -> np.ndarray | None:
    col = sheet.column(name) if sheet is not None and name else None
    if col is None:
        return None
    try:
        return col.float_data()
    except (TypeError, ValueError):
        return None


def analysis_result_payload(
    runtime: Any, result: Any, tool: str = ""
) -> dict[str, Any]:
    """Serialize an AnalysisResult into the MCP/bridge payload shape."""
    payload = {
        "revision": runtime.revision,
        "tool": tool or getattr(result, "kind", ""),
        "kind": str(getattr(result, "kind", "analysis") or "analysis"),
        "title": str(getattr(result, "title", "Analysis") or "Analysis"),
        "summary": {
            str(k): (
                v
                if isinstance(v, str)
                else (
                    _json_number(v)
                    if isinstance(v, (int, float, np.number))
                    else str(v)
                )
            )
            for k, v in (getattr(result, "summary", {}) or {}).items()
        },
        "tables": copy.deepcopy(getattr(result, "tables", {}) or {}),
        "parameters": [
            {
                "name": getattr(p, "name", ""),
                "value": _json_number(getattr(p, "value", None)),
                "error": (
                    None
                    if getattr(p, "error", None) is None
                    else _json_number(getattr(p, "error", None))
                ),
                "ci95": (
                    None
                    if getattr(p, "ci95", None) is None
                    else _json_number(getattr(p, "ci95", None))
                ),
                "description": getattr(p, "description", ""),
            }
            for p in (getattr(result, "parameters", []) or [])
        ],
        "curves": {
            str(name): {
                "x": [_json_number(v) for v in np.asarray(xs).ravel()],
                "y": [_json_number(v) for v in np.asarray(ys).ravel()],
            }
            for name, (xs, ys) in (getattr(result, "curves", {}) or {}).items()
        },
        "surfaces": json_safe(getattr(result, "surfaces", {}) or {}),
        "notes": str(getattr(result, "notes", "") or ""),
    }
    return json_safe(payload)


def selection_action(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.selection import (
        apply_selection_result,
        selection_analysis,
    )

    action = str(params.get("action") or params.get("kind") or "fit").strip().lower()
    if action == "clear":
        return selection_clear(runtime, params)
    state = runtime.selection_state or {}
    if not state.get("active"):
        raise ValueError("no active selection — drag a range on the graph first")
    selection = _selection_from_state(runtime)
    if action == "copy":
        sheet = runtime.state.project.sheet(selection.source)
        xs = _column_values(sheet, selection.x_column)
        ys = _column_values(sheet, selection.y_column)
        rows = list(selection.rows)
        return {
            "revision": runtime.revision,
            "action": "copy",
            "applied": False,
            "rows": [r + 1 for r in rows],
            "x": [_json_number(xs[r]) for r in rows if xs is not None and r < xs.size],
            "y": [_json_number(ys[r]) for r in rows if ys is not None and r < ys.size],
        }
    kind = {"fit": "fit", "slope": "slope", "stats": "stats", "describe": "stats"}.get(
        action, action
    )
    if kind not in ("fit", "slope", "stats"):
        raise ValueError(f"unknown selection action: {action}")
    result = selection_analysis(runtime.state.project, selection, kind=kind, **params)
    payload = analysis_result_payload(runtime, result, tool=f"selection.{kind}")
    applied = False
    command_label = ""
    apply_flag = params.get("apply")
    if apply_flag is None:
        apply_flag = kind in ("fit", "slope")
    if apply_flag:
        api = runtime._api()
        command = apply_selection_result(
            api,
            selection,
            result,
            mode=str(params.get("mode", "both")),
        )
        applied = True
        command_label = getattr(command, "label", "Apply selection result")
        runtime.state.dirty = True
    runtime.last_analysis = payload
    runtime.analysis_history.append(payload)
    if len(runtime.analysis_history) > 50:
        del runtime.analysis_history[:-50]
    runtime._record_provenance(
        "analysis",
        f"{result.title} on selected range ({len(selection.rows)} rows)",
    )
    return {
        "revision": runtime._bump(),
        "action": kind,
        "applied": applied,
        "command": command_label,
        "selection": selection_payload(runtime),
        "result": payload,
    }


# ---------------------------------------------------------------------------
# Date axis / composition / insets helpers
# ---------------------------------------------------------------------------


def date_axis_default() -> dict[str, Any]:
    return {
        "active": False,
        "timezone": "",
        "timezone_label": "",
        "format": "",
        "locale": "",
        "locator": "auto",
        "tick_positions": [],
        "tick_labels": [],
        "missing_dates": [],
        "missing_count": 0,
        "gap_ranges": [],
        "epoch_range": [0.0, 1.0],
        "note": "",
        "range_min": 0.0,
        "range_max": 1.0,
        "range_min_text": "",
        "range_max_text": "",
    }


def date_axis_payload(runtime: Any, graph: Any) -> dict[str, Any]:
    out = date_axis_default()
    if graph is None or not getattr(graph, "layers", None):
        return out
    try:
        from graphmatrix.core.plotting import resolve_layer_date_axis
    except Exception:  # noqa: BLE001 - module not available yet
        resolve_layer_date_axis = None  # type: ignore[assignment]
    if resolve_layer_date_axis is not None:
        for layer in graph.layers:
            try:
                info = resolve_layer_date_axis(runtime.state.project, layer)
            except Exception:  # noqa: BLE001
                info = None
            if info:
                out.update(info)
                out["active"] = bool(out.get("active", True))
                break
    if out.get("active") and not out.get("format"):
        out["format"] = str(
            getattr(runtime, "prefs", {}).get("date_format", "") or "DD-MM-YYYY"
        )
    return json_safe(out)


def composition_payload(runtime: Any, graph: Any) -> dict[str, Any]:
    comp = dict(getattr(graph, "composition", {}) or {})
    layout = getattr(graph, "layout", {}) or {}
    insets = list(getattr(graph, "insets", []) or [])
    template = comp.get("template") or ("l-inset" if insets else "none")
    width = float(comp.get("width_mm", layout.get("width_mm", 100.0)) or 100.0)
    height = float(comp.get("height_mm", layout.get("height_mm", 75.0)) or 75.0)
    dpi = int(comp.get("dpi", layout.get("dpi", 300)) or 300)
    return {
        "template": str(template),
        "width_mm": width,
        "height_mm": height,
        "dpi": dpi,
        "snap_mm": float(comp.get("snap_mm", 1.0) or 1.0),
        "show_guides": bool(comp.get("show_guides", True)),
        "clip_inset": bool(comp.get("clip_inset", True)),
        "panel_count": len(getattr(graph, "layers", []) or []),
        "inset_count": len(insets),
    }


def _style_payload(runtime: Any, spec: Any, index: int) -> dict[str, Any]:
    from graphmatrix.core.plot_themes import series_color

    style = str(getattr(spec.style, "value", spec.style))
    color = str(getattr(spec, "color", "") or "").lstrip("#").upper()
    if not color:
        color = series_color(index).lstrip("#").upper()
    return {"style_kind": style, "color": color}


def _points_from_xy(xs: Any, ys: Any, limit: int = 600) -> list[list[float]]:
    x = np.asarray(xs, dtype=float).ravel()
    y = np.asarray(ys, dtype=float).ravel()
    n = min(x.size, y.size)
    x, y = x[:n], y[:n]
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    if x.size > limit:
        step = max(1, x.size // limit)
        x, y = x[::step], y[::step]
    return [[float(a), float(b)] for a, b in zip(x, y, strict=False)]


def inset_plots_payload(
    runtime: Any, inset: Inset, graph: Any
) -> tuple[list[dict[str, Any]], list[float], list[float]]:
    from graphmatrix.core.plotting import resolve_plot

    project = runtime.state.project
    source_graph = project.graph(inset.source_graph) if inset.source_graph else graph
    if source_graph is None:
        source_graph = graph
    if source_graph is not graph:
        panel_index = int(inset.source_panel)
    else:
        panel_index = (
            int(inset.linked_panel)
            if inset.linked_panel is not None
            else int(inset.source_panel)
        )
    layers = list(getattr(source_graph, "layers", []) or [])
    if not layers:
        return [], [0.0, 1.0], [-1.0, 1.0]
    layer = layers[max(0, min(panel_index, len(layers) - 1))]
    plots: list[dict[str, Any]] = []
    all_x: list[float] = []
    all_y: list[float] = []
    for index, spec in enumerate(layer.plots):
        try:
            data = resolve_plot(project, spec)
        except Exception:  # noqa: BLE001
            data = None
        if data is None:
            continue
        style = _style_payload(runtime, spec, index)
        grid_obj = getattr(data, "grid", None)
        grid_payload = None
        if grid_obj is not None:
            grid_payload = _grid_dict(grid_obj)
            all_x.extend(np.asarray(grid_obj.x, dtype=float).ravel().tolist())
            all_y.extend(np.asarray(grid_obj.y, dtype=float).ravel().tolist())
        points = _points_from_xy(data.x, data.y)
        if points:
            all_x.extend(p[0] for p in points)
            all_y.extend(p[1] for p in points)
        plots.append(
            {
                "name": str(getattr(spec, "legend", "") or getattr(spec, "y", "")),
                "style": style["style_kind"],
                "style_kind": style["style_kind"],
                "legend": str(getattr(spec, "legend", "") or getattr(spec, "y", "")),
                "color": style["color"],
                "symbol": str(getattr(spec, "symbol", "") or ""),
                "line_width": float(getattr(spec, "line_width", 2.0) or 2.0),
                "symbol_size": float(getattr(spec, "symbol_size", 7.0) or 7.0),
                "line_style": str(getattr(spec, "line_style", "solid") or "solid"),
                "fill": bool(getattr(spec, "fill", False)),
                "fill_opacity": float(getattr(spec, "fill_opacity", 0.15) or 0.15),
                "points": points,
                "grid": grid_payload,
                "grouped": json_safe(getattr(data, "grouped", None)),
                "y_axis": str(getattr(spec, "y_axis", "left") or "left"),
                "cmap": str(getattr(spec, "cmap", "viridis") or "viridis"),
                "z_label": str(getattr(layer, "z_label", "") or "Value"),
                "hidden": bool(getattr(spec, "hidden", False)),
            }
        )
    if all_x:
        x_range = [min(all_x), max(all_x)]
        if x_range[1] <= x_range[0]:
            x_range[1] = x_range[0] + 1.0
    else:
        x_range = [0.0, 1.0]
    if all_y:
        y_range = [min(all_y), max(all_y)]
        if y_range[1] <= y_range[0]:
            y_range[1] = y_range[0] + 1.0
    else:
        y_range = [-1.0, 1.0]
    if inset.x_min is not None:
        x_range[0] = float(inset.x_min)
    if inset.x_max is not None:
        x_range[1] = float(inset.x_max)
    if inset.y_min is not None:
        y_range[0] = float(inset.y_min)
    if inset.y_max is not None:
        y_range[1] = float(inset.y_max)
    return plots, x_range, y_range


def _grid_dict(grid_obj: Any) -> dict[str, Any]:
    x = np.asarray(grid_obj.x, dtype=float).ravel()
    y = np.asarray(grid_obj.y, dtype=float).ravel()
    z = np.asarray(grid_obj.z, dtype=float)
    if z.ndim == 1 and y.size and x.size and z.size == x.size * y.size:
        z = z.reshape(y.size, x.size)
    flat = [_json_number(value) if np.isfinite(value) else None for value in z.ravel()]
    return {
        "x": [float(v) for v in x],
        "y": [float(v) for v in y],
        "z": flat,
        "masked_count": int(getattr(grid_obj, "masked_count", 0) or 0),
        "x_label": str(getattr(grid_obj, "x_label", "") or ""),
        "y_label": str(getattr(grid_obj, "y_label", "") or ""),
        "z_label": str(getattr(grid_obj, "z_label", "") or ""),
        "metadata_rows": [
            str(row) for row in (getattr(grid_obj, "metadata_rows", []) or [])
        ],
    }


def insets_payload(
    runtime: Any, graph: Any, panels_payload: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for inset in getattr(graph, "insets", []) or []:
        plots, x_range, y_range = inset_plots_payload(runtime, inset, graph)
        # Shared scales follow the linked main panel when requested.
        if inset.linked_panel is not None and 0 <= int(inset.linked_panel) < len(
            panels_payload
        ):
            linked = panels_payload[int(inset.linked_panel)]
            if inset.share_x and inset.x_min is None and inset.x_max is None:
                x_range = list(linked.get("x_range", x_range))
            if inset.share_y and inset.y_min is None and inset.y_max is None:
                y_range = list(linked.get("y_range", y_range))
        out.append(
            {
                "id": inset.id,
                "name": inset.name,
                "title": inset.title,
                "source_graph": inset.source_graph,
                "source_panel": int(inset.source_panel),
                "x_mm": float(inset.x_mm),
                "y_mm": float(inset.y_mm),
                "w_mm": float(inset.w_mm),
                "h_mm": float(inset.h_mm),
                "x_range": [float(x_range[0]), float(x_range[1])],
                "y_range": [float(y_range[0]), float(y_range[1])],
                "linked_panel": inset.linked_panel,
                "share_x": bool(inset.share_x),
                "share_y": bool(inset.share_y),
                "clip": bool(inset.clip),
                "show_axes": bool(inset.show_axes),
                "show_legend": bool(inset.show_legend),
                "plots": plots,
            }
        )
    return json_safe(out)


def graph_add_inset(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.commands import AddInsetCommand

    graph_name = str(params.get("graph") or "")
    graph = runtime._graph(graph_name) if graph_name else runtime.state.active_graph
    if graph is None:
        raise ValueError("no active graph for inset")
    raw = dict(params.get("inset") or {})
    for key in (
        "name",
        "title",
        "source_graph",
        "source_panel",
        "x_mm",
        "y_mm",
        "w_mm",
        "h_mm",
        "x_min",
        "x_max",
        "y_min",
        "y_max",
        "linked_panel",
        "share_x",
        "share_y",
        "clip",
        "show_axes",
        "show_legend",
    ):
        if key in params and key not in raw:
            raw[key] = params[key]
    inset = Inset.from_dict(raw)
    if not inset.id:
        inset.id = f"inset-{len(graph.insets) + 1}"
    if not inset.name:
        inset.name = inset.title or f"Inset {len(graph.insets) + 1}"
    if not inset.source_graph and inset.linked_panel is None:
        inset.linked_panel = 0
    runtime.state.commands.push(AddInsetCommand(graph, inset))
    runtime.state.dirty = True
    runtime._record_provenance(
        "command", f"Added inset '{inset.name}' to '{graph.name}'"
    )
    return {"revision": runtime._bump(), "graph": graph.name, "inset": inset.to_dict()}


def graph_update_inset(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.commands import SetAttributesCommand

    graph = (
        runtime._graph(str(params.get("graph") or ""))
        if params.get("graph")
        else runtime.state.active_graph
    )
    if graph is None:
        raise ValueError("no active graph for inset update")
    inset = _find_inset(graph, params)
    fields = {
        k: v
        for k, v in params.items()
        if k
        in {
            "name",
            "title",
            "source_graph",
            "source_panel",
            "x_mm",
            "y_mm",
            "w_mm",
            "h_mm",
            "x_min",
            "x_max",
            "y_min",
            "y_max",
            "linked_panel",
            "share_x",
            "share_y",
            "clip",
            "show_axes",
            "show_legend",
        }
    }
    if fields:
        runtime.state.commands.push(SetAttributesCommand(inset, "Edit Inset", **fields))
        runtime.state.dirty = True
        runtime._bump()
    return {"revision": runtime.revision, "inset": inset.to_dict()}


def graph_remove_inset(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.commands import RemoveInsetCommand

    graph = (
        runtime._graph(str(params.get("graph") or ""))
        if params.get("graph")
        else runtime.state.active_graph
    )
    if graph is None:
        raise ValueError("no active graph for inset removal")
    inset = _find_inset(graph, params)
    runtime.state.commands.push(RemoveInsetCommand(graph, inset))
    runtime.state.dirty = True
    runtime._record_provenance("command", f"Removed inset '{inset.name}'")
    return {"revision": runtime._bump(), "removed": inset.id}


def _find_inset(graph: Any, params: dict[str, Any]) -> Inset:
    ref = params.get("inset", params.get("inset_id", params.get("id", "")))
    for inset in graph.insets:
        if inset.id == ref or inset.name == ref:
            return inset
    try:
        return graph.insets[int(ref)]
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError(f"unknown inset: {ref!r}") from exc


def graph_compose(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.commands import AddGraphCommand
    from graphmatrix.core.model import Graph

    project = runtime.state.project
    name = str(params.get("name") or project.unique_name("Figure"))
    sources = params.get("sources") or params.get("graphs") or []
    if isinstance(sources, str):
        sources = [sources]
    template = str(params.get("template") or "l-inset")
    graph = Graph(name, str(params.get("title") or name))
    source_layers = []
    for source_name in sources:
        source = project.graph(str(source_name))
        if source is None:
            raise ValueError(f"unknown source graph: {source_name}")
        for layer in source.layers:
            source_layers.append((source, layer))
    if not source_layers:
        # Compose from active graph when no explicit sources are passed.
        active = runtime.state.active_graph
        if active is None:
            raise ValueError("graph.compose requires source graphs")
        for layer in active.layers:
            source_layers.append((active, layer))
    if template in ("2x2", "1x2", "1x1", "l-inset"):
        # Copy layers (plots + labels) into the composition.
        for _source, layer in source_layers:
            target = (
                layer
                if not graph.layers[0].plots and len(graph.layers) == 1
                else graph.add_layer()
            )
            target.plots = [copy.deepcopy(spec) for spec in layer.plots]
            for attr in (
                "x_label",
                "y_label",
                "y2_label",
                "x_scale",
                "y_scale",
                "x_min",
                "x_max",
                "y_min",
                "y_max",
                "title",
                "subtitle",
                "x_timezone",
                "x_date_format",
                "x_date_locale",
                "x_tick_locator",
                "missing_date_policy",
            ):
                with contextlib_suppress():
                    setattr(target, attr, copy.deepcopy(getattr(layer, attr)))
        if template == "2x2":
            graph.graph_type = "grid"
            graph.layout_rows = max(1, (len(graph.layers) + 1) // 2)
            graph.layout_cols = 2
        elif template == "1x2":
            graph.graph_type = "x-twin"
        elif template == "l-inset":
            graph.graph_type = "grid" if len(graph.layers) > 1 else "simple"
            if len(graph.layers) > 1:
                graph.layout_rows = 2
                graph.layout_cols = 2
        graph.sync_layout()
    else:
        raise ValueError(f"unknown composition template: {template}")
    graph.show_panel_labels = bool(params.get("show_panel_labels", template != "1x1"))
    composition = {
        "template": template,
        "width_mm": float(params.get("width_mm", 180.0)),
        "height_mm": float(params.get("height_mm", 120.0)),
        "dpi": int(params.get("dpi", 300)),
        "snap_mm": float(params.get("snap_mm", 1.0)),
        "show_guides": bool(params.get("show_guides", True)),
        "clip_inset": bool(params.get("clip_inset", True)),
    }
    graph.composition = composition
    inset_fields = params.get("inset")
    if template == "l-inset" or inset_fields:
        raw = dict(inset_fields or {})
        raw.setdefault("id", "inset-1")
        raw.setdefault("name", "Inset")
        raw.setdefault("title", "Zoom · linked range")
        raw.setdefault("linked_panel", 0)
        raw.setdefault("source_graph", graph.name)
        raw.setdefault("x_mm", 92.0)
        raw.setdefault("y_mm", 16.0)
        raw.setdefault("w_mm", 74.0)
        raw.setdefault("h_mm", 48.0)
        raw.setdefault("share_x", True)
        graph.insets.append(Inset.from_dict(raw))
    runtime.state.commands.push(AddGraphCommand(project, graph))
    runtime.state.active_graph_name = graph.name
    runtime.state.dirty = True
    runtime._record_provenance(
        "command", f"Composed figure '{graph.name}' ({template})"
    )
    return {
        "revision": runtime._bump(),
        "graph": graph.name,
        "composition": composition,
        "insets": [inset.to_dict() for inset in graph.insets],
    }


class contextlib_suppress:
    """Tiny local context manager so optional attribute copies never fail."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: Any) -> bool:
        return True


# ---------------------------------------------------------------------------
# Formula / worksheet snapshot helpers
# ---------------------------------------------------------------------------


def _column_label(sheet: Any, name: str) -> str:
    for index, col in enumerate(sheet.columns):
        if col.name == name:
            return f"{column_letter(index)} · {col.name}"
    return name


def _missing_count(col: Any) -> int:
    try:
        values = col.float_data()
        return int(np.count_nonzero(~np.isfinite(values)))
    except (TypeError, ValueError):
        return int(sum(1 for v in col.data if str(v).strip() == ""))


def _used_in_count(runtime: Any, source: str, column_name: str) -> int:
    count = 0
    for graph in runtime.state.project.graphs:
        used = False
        for layer in graph.layers:
            for spec in layer.plots:
                if spec.source != source:
                    continue
                fields = (
                    spec.x,
                    spec.y,
                    spec.z,
                    spec.yerr,
                    spec.xerr,
                    spec.group,
                )
                if column_name in fields:
                    used = True
                    break
            if used:
                break
        if used:
            count += 1
    return count


def formula_columns_payload(
    runtime: Any, sheet: Any, source: str, active_column: str
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    deps_map = sheet.dependency_graph()
    reverse: dict[str, list[str]] = {}
    for name, deps in deps_map.items():
        for dep in deps:
            reverse.setdefault(dep, []).append(name)
    errors = getattr(sheet, "formula_errors", {}) or {}
    cycles = getattr(sheet, "formula_cycles", {}) or {}
    columns: dict[str, dict[str, Any]] = {}
    for col in sheet.columns:
        error = str(errors.get(col.name, "") or "")
        cycle = list(cycles.get(col.name, []) or [])
        if cycle:
            state = "cycle"
        elif error:
            state = "error"
        elif col.formula:
            state = "valid"
        else:
            state = ""
        columns[col.name] = {
            "formula_state": state,
            "formula_error": error,
            "formula_cycle": cycle,
            "dependencies": [
                _column_label(sheet, name) for name in deps_map.get(col.name, [])
            ],
            "dependents": [
                _column_label(sheet, name) for name in sorted(reverse.get(col.name, []))
            ],
            "used_in": _used_in_count(runtime, source, col.name),
            "missing_values": _missing_count(col),
            "auto_recalculate": bool(getattr(col, "formula_auto", True)),
            "missing_policy": str(
                getattr(col, "missing_policy", "propagate") or "propagate"
            ),
            "timezone": str(getattr(col, "timezone", "") or ""),
            "date_format": str(getattr(col, "date_format", "") or ""),
            "date_locale": str(getattr(col, "date_locale", "") or ""),
        }
    active = columns.get(active_column, {})
    ms = float(getattr(sheet, "formula_ms", 0.0) or 0.0)
    state = active.get("formula_state", "")
    if state == "valid":
        status_line = f"Valid · {ms:.1f} ms" if ms > 0 else "Valid"
    elif state == "cycle":
        status_line = "Cycle"
    elif state == "error":
        status_line = "Error"
    else:
        status_line = ""
    top = {
        "formula_state": state,
        "formula_error": active.get("formula_error", ""),
        "formula_cycle": active.get("formula_cycle", []),
        "formula_ms": ms,
        "dependencies": active.get("dependencies", []),
        "dependents": active.get("dependents", []),
        "used_in": int(active.get("used_in", 0) or 0),
        "missing_values": int(active.get("missing_values", 0) or 0),
        "auto_recalculate": bool(active.get("auto_recalculate", True)),
        "missing_policy": active.get("missing_policy", "propagate"),
        "formula_status_line": status_line,
    }
    return columns, top


def matrix_payload(sheet: Any) -> dict[str, Any] | None:
    matrix = getattr(sheet, "matrix", None)
    if matrix is None:
        return None
    metadata = {
        str(k): (v if isinstance(v, str) else str(v))
        for k, v in (matrix.metadata or {}).items()
    }
    return {
        "name": sheet.name,
        "rows": matrix.rows,
        "cols": matrix.cols,
        "x_name": matrix.x_name,
        "y_name": matrix.y_name,
        "value_name": matrix.value_name,
        "x_units": matrix.x_units,
        "y_units": matrix.y_units,
        "value_units": matrix.value_units,
        "masked_count": matrix.masked_count,
        "source": matrix.source,
        "source_var": matrix.source_var,
        "dims": list(matrix.dims),
        "slice": {str(k): int(v) for k, v in (matrix.slice or {}).items()},
        "metadata": metadata,
        "true_coords": bool(matrix.true_coords),
    }


# ---------------------------------------------------------------------------
# Reproducible recipe workflow
# ---------------------------------------------------------------------------


def _builtin_recipes() -> list[dict[str, Any]]:
    try:
        from graphmatrix.core.recipes import builtin_recipes
    except Exception:  # noqa: BLE001 - core module added concurrently
        return []
    try:
        return list(builtin_recipes())
    except Exception:  # noqa: BLE001
        return []


def _saved_recipes(runtime: Any) -> list[dict[str, Any]]:
    raw = getattr(runtime.state.project, "recipes", []) or []
    return [dict(item) for item in raw if isinstance(item, dict)]


def _all_recipe_docs(runtime: Any) -> list[tuple[dict[str, Any], bool, bool]]:
    """Return ``(doc, builtin, saved)`` triples, saved recipes winning by name."""
    saved = _saved_recipes(runtime)
    saved_names = {str(doc.get("name", "")) for doc in saved}
    docs: list[tuple[dict[str, Any], bool, bool]] = []
    for doc in saved:
        docs.append((doc, False, True))
    for doc in _builtin_recipes():
        name = str(doc.get("name", ""))
        if name in saved_names:
            continue
        docs.append((doc, True, False))
    return docs


def _recipe_summary(doc: dict[str, Any]) -> str:
    if doc.get("summary"):
        return str(doc["summary"])
    steps = doc.get("steps") or []
    labels = [str(s.get("label") or s.get("tool") or "step") for s in steps]
    return f"{len(steps)} steps · " + " + ".join(labels[:3])


def _recipe_validate(runtime: Any, doc: dict[str, Any]) -> dict[str, Any]:
    try:
        from graphmatrix.core.recipes import validate_recipe
    except Exception:  # noqa: BLE001
        return {"valid": True, "checks": [], "errors": [], "warnings": []}
    try:
        return validate_recipe(runtime.state.project, doc)
    except Exception as exc:  # noqa: BLE001
        return {
            "valid": False,
            "checks": [
                {"label": "Schema", "ok": False, "detail": str(exc)},
            ],
            "errors": [str(exc)],
            "warnings": [],
        }


def _step_list(doc: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for index, step in enumerate(doc.get("steps") or []):
        out.append(
            {
                "id": str(step.get("id") or f"step-{index + 1}"),
                "tool": str(step.get("tool") or step.get("operation") or ""),
                "label": str(
                    step.get("label") or step.get("tool") or f"Step {index + 1}"
                ),
                "params": copy.deepcopy(step.get("params") or {}),
                "state": str(step.get("state") or "idle"),
                "message": str(step.get("message") or ""),
                "elapsed_ms": float(step.get("elapsed_ms", 0.0) or 0.0),
            }
        )
    return out


def recipe_cards(runtime: Any, active_name: str = "") -> list[dict[str, Any]]:
    cards = []
    for doc, builtin, saved in _all_recipe_docs(runtime):
        name = str(doc.get("name", "") or "")
        validation = _recipe_validate(runtime, doc)
        cards.append(
            {
                "name": name,
                "summary": _recipe_summary(doc),
                "template": bool(doc.get("template", False)),
                "steps": [
                    {
                        "id": str(s.get("id") or f"step-{i + 1}"),
                        "tool": str(s.get("tool") or ""),
                        "label": str(s.get("label") or s.get("tool") or ""),
                    }
                    for i, s in enumerate(doc.get("steps") or [])
                ],
                "builtin": bool(builtin),
                "saved": bool(saved),
                "valid": bool(validation.get("valid", True)),
                "active": name == active_name,
            }
        )
    return cards


def _reproduce_command(runtime: Any, doc: dict[str, Any]) -> str:
    try:
        from graphmatrix.core.recipes import recipe_reproduce_command
    except Exception:  # noqa: BLE001
        recipe_reproduce_command = None  # type: ignore[assignment]
    if recipe_reproduce_command is not None:
        import contextlib

        with contextlib.suppress(Exception):
            return str(
                recipe_reproduce_command(
                    doc,
                    str(getattr(runtime.state, "project_path", "") or "project.rsproj"),
                )
            )
    name = "".join(
        ch if ch.isalnum() or ch in "-_" else "_"
        for ch in str(doc.get("name", "recipe")).lower()
    )
    return (
        f"graphmatrix pipeline run recipes/{name}.json "
        f"--project {getattr(runtime.state, 'project_path', None) or 'project.rsproj'}"
    )


def _active_recipe_state(runtime: Any) -> dict[str, Any] | None:
    return getattr(runtime, "recipe_state", None) or None


def active_recipe_payload(runtime: Any) -> dict[str, Any] | None:
    state = _active_recipe_state(runtime)
    if state and state.get("active"):
        doc = dict(state.get("doc") or {})
        validation = state.get("validation") or _recipe_validate(runtime, doc)
        steps = list(state.get("steps") or _step_list(doc))
        progress = float(state.get("progress", 0.0) or 0.0)
        percent = round(progress * 100)
        return json_safe(
            {
                "name": str(doc.get("name", state.get("name", ""))),
                "source": str(doc.get("source", state.get("source", "")) or ""),
                "x": str(doc.get("x", state.get("x", "")) or ""),
                "y": str(doc.get("y", state.get("y", "")) or ""),
                "range": dict(doc.get("range") or {"row_start": None, "row_end": None}),
                "status": str(state.get("status", "idle")),
                "progress": progress,
                "percent": percent,
                "step_index": int(state.get("step_index", 0) or 0),
                "step_count": len(steps) or int(state.get("step_count", 0) or 0),
                "elapsed_ms": float(state.get("elapsed_ms", 0.0) or 0.0),
                "steps": steps,
                "validation": validation,
                "outputs": list(state.get("outputs") or []),
                "results": state.get("results"),
                "batch": list(state.get("batch") or []),
                "provenance_note": str(
                    state.get("provenance_note")
                    or (
                        "Provenance persisted in project · same evaluator as console, CLI, and MCP."
                    )
                ),
                "reproduce_command": str(
                    state.get("reproduce_command") or _reproduce_command(runtime, doc)
                ),
            }
        )
    docs = _all_recipe_docs(runtime)
    if not docs:
        return None
    selected = str(getattr(runtime, "recipe_selected_name", "") or "")
    chosen = None
    for doc, builtin, saved in docs:
        if selected and str(doc.get("name", "")) == selected:
            chosen = (doc, builtin, saved)
            break
    if chosen is None:
        chosen = docs[0]
    doc, _builtin, _saved = chosen
    validation = _recipe_validate(runtime, doc)
    steps = _step_list(doc)
    status = "validated" if validation.get("valid", True) else "error"
    return json_safe(
        {
            "name": str(doc.get("name", "")),
            "source": str(doc.get("source", "") or runtime._default_sheet_label()),
            "x": str(doc.get("x", "")),
            "y": str(doc.get("y", "")),
            "range": dict(
                doc.get("range") or {"row_start": None, "row_end": None, "full": True}
            ),
            "status": status,
            "progress": 1.0 if status == "validated" else 0.0,
            "percent": 100 if status == "validated" else 0,
            "step_index": 0,
            "step_count": len(steps),
            "elapsed_ms": 0.0,
            "steps": steps,
            "validation": validation,
            "outputs": [],
            "results": None,
            "batch": [],
            "provenance_note": (
                "Schema + data checks passed. Run to produce results and outputs."
                if status == "validated"
                else "Fix validation errors before running."
            ),
            "reproduce_command": _reproduce_command(runtime, doc),
        }
    )


def recipes_snapshot(
    runtime: Any,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    active = active_recipe_payload(runtime)
    name = str(active.get("name", "")) if active else ""
    return recipe_cards(runtime, active_name=name), active


def _resolve_recipe_doc(
    runtime: Any, value: Any, params: dict[str, Any]
) -> tuple[dict[str, Any], bool, bool]:
    if isinstance(value, dict):
        doc = copy.deepcopy(value)
        return doc, False, False
    name = str(value or params.get("name") or "").strip()
    if not name:
        if params.get("recipe") is None and params.get("name") is None:
            active = active_recipe_payload(runtime)
            if active:
                for doc, builtin, saved in _all_recipe_docs(runtime):
                    if str(doc.get("name", "")) == active.get("name"):
                        return copy.deepcopy(doc), builtin, saved
        raise ValueError("recipe name or document is required")
    for doc, builtin, saved in _all_recipe_docs(runtime):
        if str(doc.get("name", "")) == name:
            return copy.deepcopy(doc), builtin, saved
    raise ValueError(f"unknown recipe: {name!r}")


def recipe_list(runtime: Any, _params: dict[str, Any]) -> dict[str, Any]:
    cards, active = recipes_snapshot(runtime)
    return {
        "revision": runtime.revision,
        "recipes": cards,
        "active": active,
    }


def recipe_save(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    recipe = params.get("recipe")
    if not isinstance(recipe, dict):
        raise ValueError("recipe.save requires a recipe object")
    doc = copy.deepcopy(recipe)
    name = str(doc.get("name") or "").strip()
    if not name:
        raise ValueError("recipe requires a name")
    project = runtime.state.project
    recipes = [
        dict(item)
        for item in (getattr(project, "recipes", []) or [])
        if str(item.get("name", "")) != name
    ]
    recipes.append(doc)
    project.recipes = recipes
    runtime.recipe_selected_name = name
    if (
        runtime.recipe_state.get("active")
        and runtime.recipe_state.get("doc", {}).get("name") == name
    ):
        pass
    runtime.state.dirty = True
    runtime._record_provenance("recipe", f"Saved recipe '{name}' in project")
    return {
        "revision": runtime._bump(),
        "saved": True,
        "name": name,
        "recipes": recipe_cards(runtime, active_name=name),
    }


def recipe_delete(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    name = str(params.get("name") or params.get("recipe") or "").strip()
    if not name:
        raise ValueError("recipe.delete requires a name")
    project = runtime.state.project
    before = len(getattr(project, "recipes", []) or [])
    project.recipes = [
        dict(item)
        for item in (getattr(project, "recipes", []) or [])
        if str(item.get("name", "")) != name
    ]
    removed = len(project.recipes) < before
    if removed:
        runtime.state.dirty = True
        if getattr(runtime, "recipe_selected_name", "") == name:
            runtime.recipe_selected_name = ""
        runtime._record_provenance("recipe", f"Deleted saved recipe '{name}'")
    return {"revision": runtime._bump(), "removed": removed, "name": name}


def recipe_validate(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    doc, builtin, saved = _resolve_recipe_doc(
        runtime, params.get("recipe", params.get("name")), params
    )
    validation = _recipe_validate(runtime, doc)
    runtime.recipe_selected_name = str(doc.get("name", ""))
    return {
        "revision": runtime.revision,
        "name": str(doc.get("name", "")),
        "builtin": builtin,
        "saved": saved,
        "validation": validation,
        "valid": bool(validation.get("valid", True)),
    }


def _apply_recipe_outputs(
    runtime: Any, doc: dict[str, Any], run: dict[str, Any]
) -> bool:
    """Add the last step's result curves as worksheet columns in one command."""
    from graphmatrix.core.commands import AddColumnCommand, MacroCommand
    from graphmatrix.core.model import Column, ColumnType

    results = run.get("results") or {}
    if not results:
        return False
    ordered = list(results.values()) if isinstance(results, dict) else list(results)
    result = None
    for candidate in reversed(ordered):
        if getattr(candidate, "curves", None):
            result = candidate
            break
    if result is None:
        return False
    curves = getattr(result, "curves", {}) or {}
    if not curves:
        return False
    project = runtime.state.project
    source = str(doc.get("source") or "") or runtime._default_sheet_label()
    sheet = project.sheet(source) or runtime._sheet()
    if sheet is None:
        return False
    commands = []
    for name, (xs, ys) in curves.items():
        cx = sheet.unique_column_name(f"{name}_X")
        cy = sheet.unique_column_name(f"{name}_Y")
        commands.append(
            AddColumnCommand(
                sheet,
                Column(cx, ColumnType.X, np.asarray(xs, dtype=float)),
                source=project.source_for(sheet) or source,
            )
        )
        commands.append(
            AddColumnCommand(
                sheet,
                Column(cy, ColumnType.Y, np.asarray(ys, dtype=float)),
                source=project.source_for(sheet) or source,
            )
        )
    if not commands:
        return False
    runtime.state.commands.push(
        MacroCommand(
            commands, label=f"Add recipe output columns ({doc.get('name', '')})"
        )
    )
    runtime.state.dirty = True
    return True


def recipe_run(runtime: Any, params: dict[str, Any]) -> dict[str, Any]:
    try:
        from graphmatrix.core.recipes import run_recipe_document
    except Exception as exc:
        raise ValueError(f"recipe runner unavailable: {exc}") from exc

    doc, _builtin, _saved = _resolve_recipe_doc(
        runtime, params.get("recipe", params.get("name")), params
    )
    for key in ("source", "x", "y"):
        if params.get(key) is not None:
            doc[key] = params[key]
    if params.get("range") is not None:
        doc["range"] = params["range"]
    validation = _recipe_validate(runtime, doc)
    if not validation.get("valid", True) and not params.get("force"):
        errors = validation.get("errors") or ["validation failed"]
        raise ValueError("recipe validation failed: " + "; ".join(map(str, errors)))
    steps = _step_list(doc)
    runtime.recipe_selected_name = str(doc.get("name", ""))
    runtime._recipe_cancel.clear()
    state: dict[str, Any] = {
        "active": True,
        "name": str(doc.get("name", "")),
        "doc": doc,
        "status": "running",
        "progress": 0.0,
        "step_index": 0,
        "step_count": len(steps),
        "steps": steps,
        "validation": validation,
        "outputs": [],
        "batch": [],
        "elapsed_ms": 0.0,
        "reproduce_command": _reproduce_command(runtime, doc),
    }
    runtime.recipe_state = state

    def progress_cb(fraction: float, message: str = "", stage: str = "running") -> None:
        fraction = max(0.0, min(1.0, float(fraction or 0.0)))
        state["progress"] = fraction
        state["step_index"] = min(
            len(steps), max(0, round(fraction * max(1, len(steps))))
        )
        for idx, step in enumerate(state["steps"]):
            if idx < state["step_index"]:
                step["state"] = "done"
            elif idx == state["step_index"] and fraction < 1.0:
                step["state"] = "running"
        with contextlib_suppress():
            runtime.task_progress(
                stage or "running", fraction, message or "Running recipe"
            )

    def cancel_cb() -> bool:
        return bool(runtime._recipe_cancel.is_set())

    started = time.perf_counter()
    all_sheets = bool(params.get("all_sheets") or params.get("batch"))
    try:
        if all_sheets:
            from graphmatrix.core.recipes import run_recipe_batch

            run = run_recipe_batch(
                runtime.state.project, doc, progress=progress_cb, cancel=cancel_cb
            )
            items = run.get("items") or []
            merged_results: dict[str, Any] = {}
            merged_prov: list[dict[str, Any]] = []
            merged_outputs: list[dict[str, Any]] = []
            for item in items:
                for key, result in (item.get("results") or {}).items():
                    merged_results[f"{item.get('sheet', '')}:{key}"] = result
                merged_prov.extend(item.get("provenance") or [])
                merged_outputs.extend(item.get("outputs") or [])
            run["results"] = merged_results
            run["provenance"] = merged_prov
            run["outputs"] = merged_outputs
        else:
            run = run_recipe_document(
                runtime.state.project, doc, progress=progress_cb, cancel=cancel_cb
            )
    except Exception as exc:
        state["status"] = "error"
        state["elapsed_ms"] = (time.perf_counter() - started) * 1000.0
        for step in state["steps"]:
            if step["state"] in ("running", "idle"):
                step["state"] = "error"
                step["message"] = str(exc)
                break
        raise ValueError(f"recipe run failed: {exc}") from exc
    elapsed_ms = float(run.get("elapsed_ms", 0.0) or 0.0) or (
        (time.perf_counter() - started) * 1000.0
    )
    status = str(run.get("status") or ("cancelled" if run.get("cancelled") else "done"))
    state["status"] = (
        status
        if status in ("done", "cancelled", "error", "validated")
        else ("error" if not run.get("ok", True) else "done")
    )
    state["progress"] = (
        1.0
        if state["status"] == "done"
        else float(run.get("progress", state.get("progress", 0.0)) or 0.0)
    )
    state["elapsed_ms"] = elapsed_ms
    state["steps"] = list(run.get("steps") or state["steps"])
    state["outputs"] = list(run.get("outputs") or [])
    state["batch"] = list(run.get("batch") or [])
    # Provenance from the run is appended to the project log.
    for entry in run.get("provenance") or []:
        runtime.provenance.append(
            {
                "kind": str(entry.get("kind", "analysis")),
                "text": str(entry.get("text", "Recipe step")),
                "detail": str(entry.get("detail", "") or ""),
                "time": time.strftime("%H:%M"),
            }
        )
    if len(runtime.provenance) > 1000:
        del runtime.provenance[:-1000]
    if run.get("sheet_runs"):
        state["batch"] = [
            {
                "sheet": str(item.get("sheet", "")),
                "status": str(item.get("status", "queued")),
                "progress": float(item.get("progress", 0.0) or 0.0),
                "detail": str(item.get("detail", "") or ""),
            }
            for item in run.get("sheet_runs") or []
        ]
    results = run.get("results") or {}
    last_result: Any = None
    if isinstance(results, dict) and results:
        last_result = list(results.values())[-1]
    elif isinstance(results, list) and results:
        last_result = results[-1]
    payload = None
    if last_result is not None and not isinstance(last_result, dict):
        payload = analysis_result_payload(runtime, last_result, tool="recipe")
    elif isinstance(last_result, dict):
        # run_recipe_document may already serialize results per step.
        payload = last_result
    state["results"] = payload
    state["provenance_note"] = (
        f"Provenance persisted in project · {len(run.get('provenance') or [])} entries"
    )
    runtime.state.project.provenance = [dict(entry) for entry in runtime.provenance]
    applied = False
    if params.get("apply"):
        applied = _apply_recipe_outputs(runtime, doc, run)
    runtime.last_recipe_run = run
    runtime._record_provenance(
        "analysis",
        f"Recipe '{doc.get('name', '')}' {state['status']} "
        f"({len(state['steps'])} steps, {elapsed_ms / 1000.0:.2f} s)",
    )
    return {
        "revision": runtime._bump(),
        "ok": bool(run.get("ok", state["status"] == "done")),
        "status": state["status"],
        "applied": applied,
        "recipe": active_recipe_payload(runtime),
        "result": payload,
        "outputs": state["outputs"],
    }


def recipe_cancel(runtime: Any, _params: dict[str, Any]) -> dict[str, Any]:
    runtime._recipe_cancel.set()
    state = runtime.recipe_state
    if state.get("active") and state.get("status") == "running":
        state["cancel_requested"] = True
    return {
        "revision": runtime.revision,
        "cancelled": True,
        "status": state.get("status", "idle"),
    }


# ---------------------------------------------------------------------------
# NetCDF preview / import helpers
# ---------------------------------------------------------------------------


def import_preview_netcdf(path: Path, params: dict[str, Any]) -> dict[str, Any]:
    from graphmatrix.core.matrix import inspect_netcdf

    info = inspect_netcdf(path)
    suggested = info.get("suggested") or {}
    variables = info.get("variables") or []
    columns = [str(v.get("name", "")) for v in variables[:12]]
    preview_rows: list[list[str]] = []
    variable = params.get("variable") or suggested.get("variable")
    x_name = params.get("x") or suggested.get("x")
    y_name = params.get("y") or suggested.get("y")
    rows = int(info.get("rows", info.get("matrix_size", 0)) or 0)
    if variable and x_name and y_name:
        try:
            from graphmatrix.core.matrix import import_netcdf

            matrix = import_netcdf(
                path,
                variable=variable,
                x=x_name,
                y=y_name,
                time_index=params.get("time_index", suggested.get("time_index")),
                missing_policy=params.get("missing_policy", "mask_nan"),
                as_matrix=True,
                preserve_metadata=True,
                fill_value=params.get("fill_value"),
            )
            rows = int(matrix.rows * matrix.cols)
            columns = [matrix.x_name, matrix.y_name, matrix.value_name]
            xs = matrix.x
            ys = matrix.y
            values = matrix.values_with_nan()
            preview_rows = []
            for row_idx in range(min(12, matrix.rows)):
                for col_idx in range(min(4, matrix.cols)):
                    preview_rows.append(
                        [
                            f"{float(xs[col_idx]):.6g}",
                            f"{float(ys[row_idx]):.6g}",
                            (
                                "NaN"
                                if not np.isfinite(values[row_idx, col_idx])
                                else f"{float(values[row_idx, col_idx]):.6g}"
                            ),
                        ]
                    )
                    if len(preview_rows) >= int(params.get("limit", 12)):
                        break
                if len(preview_rows) >= int(params.get("limit", 12)):
                    break
        except Exception:  # noqa: BLE001 - preview falls back to metadata
            preview_rows = []
    out: dict[str, Any] = {
        "path": str(path),
        "columns": columns,
        "rows": rows,
        "preview": preview_rows,
        "netcdf": json_safe(info),
        "revision": None,
    }
    # Flatten the metadata at the top level too so the native import dialog
    # and MCP clients can detect NetCDF without unwrapping ``netcdf``.
    for key, value in json_safe(info).items():
        if key not in out and key != "path":
            out[key] = value
    return out


def import_run_netcdf(
    runtime: Any, path: Path, params: dict[str, Any]
) -> dict[str, Any]:
    from graphmatrix.core.commands import (
        AddWorkbookCommand,
        AddWorksheetCommand,
        MacroCommand,
        RemoveWorksheetCommand,
    )
    from graphmatrix.core.matrix import load_netcdf_workbook
    from graphmatrix.core.model import Workbook

    options = {}
    for key in (
        "variable",
        "x",
        "y",
        "time_index",
        "missing_policy",
        "as_matrix",
        "preserve_metadata",
        "fill_value",
        "sheet",
    ):
        if params.get(key) is not None:
            options[key] = params[key]
    if "as_matrix" not in options and params.get("destination") is not None:
        options["as_matrix"] = "matrix" in str(params["destination"]).lower()
    sheet_name = str(params.get("sheet") or path.stem or "Sheet1")
    try:
        workbook = load_netcdf_workbook(path, **options)
    except Exception as exc:
        raise ValueError(f"NetCDF import failed: {exc}") from exc
    if not workbook.sheets:
        raise ValueError("NetCDF import produced no data")
    new_sheet = workbook.sheets[0]
    new_sheet.name = sheet_name
    project = runtime.state.project
    # Replace a pristine default Book1 sheet when it is untouched.
    pristine = None
    if not project.graphs and len(project.workbooks) == 1:
        candidate = project.workbooks[0]
        if candidate.name == "Book1" and len(candidate.sheets) == 1:
            default_sheet = candidate.sheets[0]
            if (
                default_sheet.name == "Sheet1"
                and default_sheet.column_names == ["X", "Y"]
                and not any(col.has_values for col in default_sheet.columns)
            ):
                pristine = candidate
    if pristine is not None:
        book = pristine
        commands = [
            RemoveWorksheetCommand(book, old)
            for old in list(book.sheets)
            if old is not new_sheet
        ]
        if new_sheet not in book.sheets:
            commands.append(AddWorksheetCommand(book, new_sheet))
        runtime.state.commands.push(
            MacroCommand(commands, label=f"Import NetCDF {path.name}")
        )
    else:
        book_name = str(params.get("book") or path.stem or "Imported")
        existing = project.workbook(book_name)
        if existing is not None:
            book = existing
            runtime.state.commands.push(AddWorksheetCommand(book, new_sheet))
        else:
            book = Workbook(book_name)
            book.add_sheet(new_sheet)
            runtime.state.commands.push(AddWorkbookCommand(project, book))
    runtime.state.active_sheet = f"{book.name}/{new_sheet.name}"
    runtime.state.dirty = True
    runtime._record_provenance("import", f"Imported NetCDF {path.name}")
    return {
        "revision": runtime._bump(),
        "book": book.name,
        "sheet": new_sheet.name,
        "rows": new_sheet.num_rows,
        "columns": new_sheet.num_columns,
        "matrix": matrix_payload(new_sheet),
    }


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


def diagnostics_memory(runtime: Any) -> dict[str, Any]:
    rss_kb = 0
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    rss_kb = int(line.split()[1])
                    break
    except OSError:
        try:
            import resource

            rss_kb = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        except Exception:  # noqa: BLE001
            rss_kb = 0
    return {
        "revision": runtime.revision,
        "rss_bytes": int(rss_kb * 1024),
        "rss_mb": round(rss_kb / 1024.0, 2),
        "snapshot_history": len(getattr(runtime, "_snapshot_history", {}) or {}),
        "analysis_history": len(getattr(runtime, "analysis_history", []) or []),
        "graphs": len(runtime.state.project.graphs),
        "sheets": sum(len(book.sheets) for book in runtime.state.project.workbooks),
    }


__all__ = [
    "active_recipe_payload",
    "analysis_result_payload",
    "composition_payload",
    "date_axis_payload",
    "diagnostics_memory",
    "formula_columns_payload",
    "graph_add_inset",
    "graph_compose",
    "graph_remove_inset",
    "graph_update_inset",
    "import_preview_netcdf",
    "import_run_netcdf",
    "insets_payload",
    "json_safe",
    "matrix_payload",
    "recipe_cancel",
    "recipe_cards",
    "recipe_delete",
    "recipe_list",
    "recipe_run",
    "recipe_save",
    "recipe_validate",
    "recipes_snapshot",
    "selection_action",
    "selection_clear",
    "selection_payload",
    "selection_set_range",
    "selection_set_rows",
]
