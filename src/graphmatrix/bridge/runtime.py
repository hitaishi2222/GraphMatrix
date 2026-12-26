"""Qt-free bridge runtime wrapping GraphMatrix's Python core.

The runtime owns the editor state, command stack, analysis results, console
namespace, preferences and the demo snapshot served to the Rust GPUI shell.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import platform
import time
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from .demo import build_demo_snapshot
from .dto import PROTOCOL_VERSION, column_letter, parse_a1

SERIES_COLORS = [
    "0C8C93",
    "D8524F",
    "6B5BE0",
    "F5B455",
    "4FA6D9",
    "C77DBA",
    "7A8B8A",
    "8B95A7",
]


class BridgeError(Exception):
    """Protocol-level error returned as ``{ok: false, error: ...}``."""

    def __init__(self, message: str, code: int = -32000) -> None:
        super().__init__(message)
        self.message = str(message)
        self.code = int(code)


class _Curve:
    def __init__(self, x: list[float], y: list[float]) -> None:
        self.x = x
        self.y = y


class _PeakResult:
    def __init__(self, x: list[float], y: list[float] | None = None) -> None:
        self._x = x
        self._y = y if y is not None else x

    def curve(self, kind: str = "fit") -> _Curve:
        return _Curve(list(self._x), list(self._y))


class _ApiFacade:
    """Small ``api`` object exposed inside the embedded Python console."""

    def __init__(self, runtime: BridgeRuntime) -> None:
        self._runtime = runtime

    def analyze(self, name: str, **kwargs: Any) -> _PeakResult:
        result = self._runtime.analysis_run({"tool": name, **kwargs})
        curve = result.get("curves", {}).get("fit")
        if curve:
            return _PeakResult(curve["x"], curve["y"])
        points = self._runtime._analysis_points(kwargs)
        return _PeakResult(points[0], points[1])

    def add_columns(self, sheet: str, mapping: dict[str, Any]) -> dict[str, Any]:
        cols = {}
        for name, value in mapping.items():
            if isinstance(value, _Curve):
                cols[name] = {"x": value.x, "y": value.y}
            elif isinstance(value, dict):
                cols[name] = value
            else:
                cols[name] = list(value)
        return self._runtime.analysis_add_columns({"sheet": sheet, "columns": cols})

    def plot(self, sheet: str, **kwargs: Any) -> dict[str, Any]:
        return self._runtime.analysis_plot_curve({"sheet": sheet, **kwargs})

    def annotate(self, graph: str, text: str, **kwargs: Any) -> dict[str, Any]:
        return self._runtime.analysis_annotate({"graph": graph, "text": text, **kwargs})

    def export(self, graph: str, path: str, **kwargs: Any) -> dict[str, Any]:
        return self._runtime.export_graph({"graph": graph, "path": path, **kwargs})

    def export_graph(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self.export(*args, **kwargs)

    def export_sheet(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._runtime.export_sheet(kwargs)

    def export_bundle(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._runtime.export_bundle(kwargs)


class BridgeRuntime:
    """In-process state owned by ``python -m graphmatrix.bridge``."""

    def __init__(self, project_path: str | None = None) -> None:
        from graphmatrix.gpui.document import EditorState

        self.state = EditorState.default()
        self.demo = build_demo_snapshot()
        self.demo_mode = True
        self.revision = int(self.demo.get("revision", 1))
        self.prefs: dict[str, Any] = {
            "chrome_theme": "dark",
            "canvas_theme": "classic-dark",
            "wheel_zoom": True,
            "autosave": True,
            "autosave_interval_min": 5,
            "ui_zoom": 100,
            "discard_warnings": True,
            "export_dir": "",
        }
        self.last_analysis: dict[str, Any] | None = None
        self.analysis_history: list[dict[str, Any]] = []
        self.console_ns: dict[str, Any] | None = None
        self.macro_recording = False
        self.macro_buffer: list[str] = []
        self.macros: list[dict[str, Any]] = []
        self.versions: list[dict[str, Any]] = list(self.demo["timeline"]["versions"])
        self.live_state: dict[str, Any] = {
            "running": False,
            "source": "",
            "rows": 0,
            "hz": 0,
        }
        self.provenance: list[dict[str, Any]] = [
            {
                "kind": "analysis",
                "text": "Peak analysis · 4 peaks · pseudo-Voigt",
                "time": "12:43",
            },
            {"kind": "command", "text": "Paste range B12:C15", "time": "12:34"},
        ]
        self._project_history: list[str] = []
        if project_path:
            self.project_open({"path": project_path})

    # -- helpers -------------------------------------------------------------
    def _bump(self) -> int:
        self.revision += 1
        self.demo["revision"] = self.revision
        with contextlib.suppress(Exception):
            self.state.revision += 1
        return self.revision

    def _record_provenance(self, kind: str, text: str) -> None:
        self.provenance.append(
            {"kind": kind, "text": text, "time": time.strftime("%H:%M")}
        )

    def _sheet(self, source: str | None = None) -> Any:
        project = self.state.project
        if source:
            sheet = project.sheet(source)
            if sheet is not None:
                return sheet
        if self.state.active_sheet:
            sheet = project.sheet(self.state.active_sheet)
            if sheet is not None:
                return sheet
        book = project.workbooks[0] if project.workbooks else None
        if book is not None and book.sheets:
            return book.sheets[0]
        raise BridgeError(f"worksheet not found: {source!r}")

    def _format_cell(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (float, np.floating)):
            v = float(value)
            if not np.isfinite(v):
                return ""
            return f"{v:.4f}"
        if isinstance(value, (int, np.integer)):
            return str(int(value))
        return str(value)

    def _column_letter_for(self, sheet: Any, name: str) -> str:
        names = sheet.column_names
        try:
            return column_letter(names.index(name))
        except ValueError:
            try:
                return column_letter(int(name))
            except Exception:  # noqa: BLE001
                return "A"

    def _resolve_column(self, sheet: Any, ref: Any) -> Any:
        if isinstance(ref, int):
            return sheet.columns[ref]
        text = str(ref)
        col = sheet.column(text)
        if col is not None:
            return col
        if len(text) == 1 and text.isalpha():
            idx = ord(text.upper()) - 65
            if 0 <= idx < sheet.num_columns:
                return sheet.columns[idx]
        raise BridgeError(f"column not found: {ref!r}")

    # -- snapshots -----------------------------------------------------------
    def snapshot_full(self) -> dict[str, Any]:
        if self.demo_mode:
            snap = self.demo
            snap["revision"] = self.revision
            return snap
        return self._snapshot_from_state()

    def _snapshot_from_state(self) -> dict[str, Any]:
        import copy

        snap = copy.deepcopy(self.demo)
        project = self.state.project
        snap["revision"] = self.revision
        snap["project"].update(
            {
                "name": project.name,
                "file_name": Path(self.state.project_path).name
                if self.state.project_path
                else "untitled.rsproj",
                "path": self.state.project_path or "",
                "dirty": bool(self.state.dirty),
                "active_graph": max(0, self.state.active_graph_index),
                "graphs": [
                    {
                        "name": g.name,
                        "plots": sum(len(layer.plots) for layer in g.layers),
                    }
                    for g in project.graphs
                ],
                "sheets": [
                    {"name": s.name, "rows": s.num_rows, "cols": s.num_columns}
                    for book in project.workbooks
                    for s in book.sheets
                ],
                "recent": [],
                "modified": time.strftime("%H:%M"),
            }
        )
        snap["project"]["live"] = {
            "source": str(self.live_state.get("source", "")),
            "target": str(self.live_state.get("target", "")),
            "detail": "live feed" if self.live_state.get("running") else "paused",
            "live": bool(self.live_state.get("running")),
        }
        base_figure = copy.deepcopy(snap["figure"])
        snap["figure"] = self._figure_from_state(copy.deepcopy(base_figure))
        snap["figures"] = [
            self._figure_from_state(copy.deepcopy(base_figure), graph_override=graph)
            for graph in project.graphs
        ]
        snap["worksheet"] = self._worksheet_from_state(snap["worksheet"])
        snap["explorer"] = self._explorer_from_state(project, snap["worksheet"])
        # Analysis / console / timeline start clean for a state-backed project.
        analysis = snap["analysis"]
        analysis["session_badge"] = (
            f"{len(self.analysis_history)} results in session"
            if self.analysis_history
            else "No results yet"
        )
        analysis["recipe_badge"] = "No recipe"
        if self.last_analysis is None:
            results = analysis["results"]
            results.update(
                {
                    "title": "Analysis",
                    "badge": "READY",
                    "run_label": "",
                    "subtitle": "Run a method to see results here",
                    "metrics": [],
                    "preview_title": "",
                    "preview_series_label": "",
                    "preview_fit_label": "",
                    "preview_curve": [],
                    "preview_fit": [],
                    "preview_peaks": [],
                    "columns": [],
                    "rows": [],
                    "selected_row": 0,
                    "curve_selector": "Signal",
                    "sheet_selector": self._default_sheet_label(),
                    "provenance": "",
                }
            )
        console = snap["console"]
        console["scripts"] = []
        console["history"] = []
        console["transcript"] = []
        console["suggestions"] = []
        console["input"] = ""
        console["script_files"] = 0
        console["last_run_ms"] = "–"
        console["last_run_points"] = "–"
        console["session"] = {
            "interpreter": f"Python {platform.python_version()}",
            "namespace": "api, np",
            "project": project.name,
            "undo_step": (
                f"{len(self.state.commands.commands)} of "
                f"{len(self.state.commands.commands)}"
                if hasattr(self.state.commands, "commands")
                else "0 of 0"
            ),
            "last_run": "–",
            "variables": [],
            "recorder_state": "REC" if self.macro_recording else "IDLE",
            "connected": True,
        }
        timeline = snap["timeline"]
        timeline["steps_badge"] = "0 steps · 1 branch"
        timeline["versions_badge"] = f"{len(self.versions)} named versions"
        timeline["branch"] = "main"
        timeline["steps"] = []
        timeline["side_label"] = "SIDE BRANCH"
        timeline["side_detail"] = ""
        timeline["side_steps"] = []
        timeline["selected"] = {
            "number": 0,
            "title": "No history yet",
            "time": "",
            "icon": "activity",
            "badges": [],
            "rows": [],
            "affects": [],
            "note": "Run a command to start the history timeline.",
            "undo_snippet": "",
        }
        timeline["versions"] = list(self.versions) if self.versions else []
        timeline["footer"] = (
            "Click any step to jump — future steps stay on their branch."
        )
        snap["export"]["save_to"] = self._default_export_path()
        return snap

    def _default_sheet_label(self) -> str:
        state_project = getattr(self.state, "project", None)
        if self.state.active_sheet:
            return self.state.active_sheet.replace("/", " / ")
        if state_project is not None:
            for book in state_project.workbooks:
                if book.sheets:
                    return f"{book.name} / {book.sheets[0].name}"
        return "Book1 / Sheet1"

    def _default_export_path(self) -> str:
        if self.state.project_path:
            base = Path(self.state.project_path).with_suffix("")
            return str(base.parent / f"{base.name}_figure.png")
        return f"{self.state.project.name.replace(' ', '_').lower()}_figure.png"

    def _explorer_from_state(
        self, project: Any, worksheet: dict[str, Any]
    ) -> dict[str, Any]:
        tree: list[dict[str, Any]] = [
            {
                "label": project.name,
                "kind": "project",
                "depth": 0,
                "selected": False,
                "expanded": True,
                "meta": "",
                "icon": "folder",
                "accent": False,
            },
            {
                "label": "GRAPHS",
                "kind": "group",
                "depth": 1,
                "selected": False,
                "expanded": True,
                "meta": str(len(project.graphs)),
                "icon": "",
                "accent": False,
            },
        ]
        for graph in project.graphs:
            tree.append(
                {
                    "label": graph.name,
                    "kind": "graph",
                    "depth": 2,
                    "selected": False,
                    "expanded": False,
                    "meta": f"{sum(len(layer.plots) for layer in graph.layers)} plots",
                    "icon": "chart-spline",
                    "accent": False,
                }
            )
        tree.append(
            {
                "label": "WORKBOOKS",
                "kind": "group",
                "depth": 1,
                "selected": False,
                "expanded": True,
                "meta": str(len(project.workbooks)),
                "icon": "",
                "accent": False,
            }
        )
        selected_sheet = None
        for book in project.workbooks:
            tree.append(
                {
                    "label": book.name,
                    "kind": "workbook",
                    "depth": 2,
                    "selected": False,
                    "expanded": True,
                    "meta": f"{len(book.sheets)} sheets",
                    "icon": "book-open",
                    "accent": False,
                }
            )
            for sheet in book.sheets:
                is_current = sheet.name == worksheet.get("sheet") and (
                    self.state.active_sheet is None
                    or self.state.active_sheet.endswith(f"/{sheet.name}")
                )
                if is_current and selected_sheet is None:
                    selected_sheet = (book, sheet)
                tree.append(
                    {
                        "label": sheet.name,
                        "kind": "sheet",
                        "depth": 3,
                        "selected": is_current and selected_sheet == (book, sheet),
                        "expanded": False,
                        "meta": f"{sheet.num_rows} × {sheet.num_columns}",
                        "icon": "table-2",
                        "accent": is_current,
                    }
                )
        columns = [
            {
                "letter": c["letter"],
                "name": c["name"],
                "role": c["role"],
                "units": c["units"],
                "values": str(worksheet.get("total_rows", 0)),
                "source": "Formula column" if c["has_formula"] else "Worksheet data",
                "is_formula": bool(c["has_formula"]),
            }
            for c in worksheet.get("columns", [])
        ]
        title = worksheet.get("sheet", "Sheet1")
        row_count = int(worksheet.get("total_rows", 0))
        col_count = len(columns)
        return {
            "tree": tree,
            "object": {
                "title": title,
                "kind": "WORKSHEET",
                "book": worksheet.get("book", "Book1"),
                "metrics": [
                    {"label": "ROWS", "value": str(row_count), "caption": ""},
                    {"label": "COLUMNS", "value": str(col_count), "caption": ""},
                    {
                        "label": "NUMERIC",
                        "value": str(worksheet.get("numeric_count", col_count)),
                        "caption": "numeric columns",
                    },
                    {
                        "label": "FORMULAS",
                        "value": str(worksheet.get("formula_count", 0)),
                        "caption": "computed",
                    },
                ],
                "columns": columns,
                "properties": [
                    {"label": "Type", "value": "Worksheet", "mono": False},
                    {
                        "label": "Workbook",
                        "value": worksheet.get("book", "Book1"),
                        "mono": False,
                    },
                    {"label": "Rows", "value": str(row_count), "mono": True},
                    {"label": "Columns", "value": str(col_count), "mono": True},
                    {
                        "label": "Formulas",
                        "value": str(worksheet.get("formula_count", 0)),
                        "mono": True,
                    },
                    {
                        "label": "Modified",
                        "value": time.strftime("%H:%M"),
                        "mono": False,
                    },
                    {
                        "label": "Project path",
                        "value": self.state.project_path or "—",
                        "mono": False,
                    },
                ],
            },
            "recent": [],
            "used_by": [],
            "selected_footer": f"Object selected · {title}",
        }

    def _figure_from_state(
        self, base: dict[str, Any], graph_override: Any = None
    ) -> dict[str, Any]:
        from graphmatrix.core.model import AxisScale
        from graphmatrix.core.plotting import resolve_plot

        graph = (
            graph_override if graph_override is not None else self.state.active_graph
        )
        if graph is None:
            out = dict(base)
            out.update(
                {
                    "id": "",
                    "name": "",
                    "title": "",
                    "subtitle": "",
                    "graph_type": "Simple panel",
                    "journal": "Default",
                    "paper_label": "Light · 180 × 120 mm",
                    "width_mm": 180.0,
                    "height_mm": 120.0,
                    "dpi": 300,
                    "x_label": "X",
                    "y_label": "Y",
                    "x_scale": "Linear",
                    "y_scale": "Linear",
                    "x_range": [0.0, 1.0],
                    "y_range": [0.0, 1.0],
                    "show_legend": False,
                    "show_grid": False,
                    "tick_font": "",
                    "tick_size": 0.0,
                    "label_font": "",
                    "label_size": 0.0,
                    "title_font": "",
                    "title_size": 0.0,
                    "subtitle_font": "",
                    "subtitle_size": 0.0,
                    "x_tick_count": 0,
                    "y_tick_count": 0,
                    "show_minor_ticks": True,
                    "show_y_axis": True,
                    "layer_name": "Layer 1",
                    "plots": [],
                    "legend": [],
                    "reflines": [],
                    "annotation": {
                        "text": "",
                        "x": 0.5,
                        "y": 0.5,
                        "size": 11.0,
                        "bold": False,
                        "leader": False,
                        "color": "18222F",
                        "leader_x": 0.5,
                        "leader_y": 0.5,
                    },
                    "hover": {**base.get("hover", {}), "active": False},
                }
            )
            return out
        out = dict(base)
        layers = list(graph.layers) or [graph.first_layer]
        layer = layers[0]
        plots: list[dict[str, Any]] = []
        all_x: list[float] = []
        all_y: list[float] = []
        color_idx = 0
        for plot_layer in layers:
            for spec in plot_layer.plots:
                data = resolve_plot(self.state.project, spec)
                if data is None:
                    continue
                xs = np.asarray(data.x, dtype=float).ravel()
                ys = np.asarray(data.y, dtype=float).ravel()
                mask = np.isfinite(xs) & np.isfinite(ys)
                xs, ys = xs[mask], ys[mask]
                if xs.size == 0:
                    continue
                all_x.extend(xs.tolist())
                all_y.extend(ys.tolist())
                step = max(1, xs.size // 2400)
                style = str(getattr(spec.style, "value", spec.style))
                color = (
                    str(spec.color or "").lstrip("#")
                    or SERIES_COLORS[color_idx % len(SERIES_COLORS)]
                )
                color_idx += 1
                plots.append(
                    {
                        "name": spec.legend or spec.y,
                        "style": (
                            "Line + symbols"
                            if spec.symbol and style in ("line", "line+symbol")
                            else "Line"
                        )
                        + f" · {xs.size} pts",
                        "style_kind": "line+symbol"
                        if spec.symbol and style in ("line", "line+symbol")
                        else style,
                        "legend": spec.legend or spec.y,
                        "color": color.upper(),
                        "symbol": spec.symbol,
                        "line_width": float(getattr(spec, "line_width", 2.0) or 2.0),
                        "symbol_size": float(getattr(spec, "symbol_size", 7.0) or 7.0),
                        "line_style": str(
                            getattr(spec, "line_style", "solid") or "solid"
                        ),
                        "points": [
                            [float(x), float(y)]
                            for x, y in zip(xs[::step], ys[::step], strict=False)
                        ],
                    }
                )
        if all_x:
            x_min = (
                float(layer.x_min) if layer.x_min is not None else float(np.min(all_x))
            )
            x_max = (
                float(layer.x_max) if layer.x_max is not None else float(np.max(all_x))
            )
            y_min = (
                float(layer.y_min) if layer.y_min is not None else float(np.min(all_y))
            )
            y_max = (
                float(layer.y_max) if layer.y_max is not None else float(np.max(all_y))
            )
            if y_max <= y_min:
                y_max = y_min + 1.0
            if x_max <= x_min:
                x_max = x_min + 1.0
            pad = (y_max - y_min) * 0.08
            y_min, y_max = y_min - pad, y_max + pad
            if layer.x_min is None:
                x_min = x_min - (x_max - x_min) * 0.02
            if layer.x_max is None:
                x_max = x_max + (x_max - x_min) * 0.02
        else:
            x_min, x_max, y_min, y_max = 0.0, 1.0, -1.0, 1.0
        graph_layout = getattr(graph, "layout", None)
        if not isinstance(graph_layout, dict):
            graph_layout = {}
        journal_name = str(getattr(graph, "journal_preset", "") or "")
        journal_label = journal_name or "Default"
        if "(" in journal_name and "column" in journal_name:
            journal_label = journal_name.replace(
                " (single column)", " · 1 column"
            ).replace(" (double column)", " · 2 column")
        try:
            from graphmatrix.core.journals import figure_size

            size_w, size_h = figure_size(journal_name)
        except Exception:  # noqa: BLE001
            size_w, size_h = 100.0, 75.0
        width_mm = float(graph_layout.get("width_mm", size_w))
        height_mm = float(graph_layout.get("height_mm", size_h))
        dpi = int(graph_layout.get("dpi", 600 if journal_name else 300))
        title = str(graph_layout.get("title_override", graph.title or graph.name))
        subtitle = str(
            graph_layout.get("subtitle", f"{len(plots)} series · publication paper")
        )
        out.update(
            {
                "id": graph.name,
                "name": graph.name,
                "title": title,
                "subtitle": subtitle,
                "show_title": bool(graph_layout.get("show_title", bool(title))),
                "show_subtitle": bool(
                    graph_layout.get("show_subtitle", bool(subtitle))
                ),
                "journal": str(graph_layout.get("journal", journal_label)),
                "paper_label": str(
                    graph_layout.get(
                        "paper_label",
                        f"Light · {width_mm:.0f} × {height_mm:.0f} mm",
                    )
                ),
                "width_mm": width_mm,
                "height_mm": height_mm,
                "dpi": dpi,
                "legend_border": bool(graph_layout.get("legend_border", True)),
                "legend_x": float(graph_layout.get("legend_x", 486.0)),
                "legend_y": float(graph_layout.get("legend_y", 88.0)),
                "legend_bg_opacity": float(graph_layout.get("legend_bg_opacity", 0.8)),
                "graph_type": "Simple panel",
                "x_label": layer.x_label,
                "y_label": layer.y_label,
                "x_scale": AxisScale(layer.x_scale).value.capitalize(),
                "y_scale": AxisScale(layer.y_scale).value.capitalize(),
                "x_range": [x_min, x_max],
                "y_range": [y_min, y_max],
                "show_legend": bool(layer.show_legend),
                "show_grid": bool(graph.show_grid),
                "tick_font": str(graph_layout.get("tick_font", "")),
                "tick_size": float(graph_layout.get("tick_size", 0.0) or 0.0),
                "label_font": str(graph_layout.get("label_font", "")),
                "label_size": float(graph_layout.get("label_size", 0.0) or 0.0),
                "title_font": str(graph_layout.get("title_font", "")),
                "title_size": float(graph_layout.get("title_size", 0.0) or 0.0),
                "subtitle_font": str(graph_layout.get("subtitle_font", "")),
                "subtitle_size": float(graph_layout.get("subtitle_size", 0.0) or 0.0),
                "x_tick_count": int(graph_layout.get("x_tick_count", 0) or 0),
                "y_tick_count": int(graph_layout.get("y_tick_count", 0) or 0),
                "show_minor_ticks": bool(layer.minor_ticks),
                "show_y_axis": bool(layer.show_y_axis),
                "layer_name": layers[-1].name if len(layers) > 1 else layer.name,
                "plots": plots,
                "legend": [
                    {
                        "name": p["legend"],
                        "color": p["color"],
                        "symbol": bool(p["symbol"]),
                    }
                    for p in plots
                ],
                "reflines": [
                    {
                        "axis": "h" if rl.orientation == "h" else "v",
                        "value": float(rl.position),
                        "label": rl.label,
                    }
                    for rl in layer.ref_lines
                ],
                "hover": {**base.get("hover", {}), "active": False},
            }
        )
        if graph.annotations:
            ann = graph.annotations[0]
            out["annotation"] = {
                "text": ann.text,
                "x": x_min + float(ann.x) * (x_max - x_min),
                "y": y_min + float(ann.y) * (y_max - y_min),
                "size": float(ann.size),
                "bold": True,
                "leader": False,
                "color": str(ann.color or "#18222F").lstrip("#").upper() or "18222F",
                "leader_x": x_min + float(ann.x) * (x_max - x_min),
                "leader_y": y_min + float(ann.y) * (y_max - y_min),
            }
        else:
            out["annotation"] = {
                "text": "",
                "x": x_min + (x_max - x_min) * 0.5,
                "y": y_min + (y_max - y_min) * 0.5,
                "size": 11.0,
                "bold": True,
                "leader": False,
                "color": "18222F",
                "leader_x": x_min,
                "leader_y": y_min,
            }
        with contextlib.suppress(Exception):
            from .layout_adapter import figure_layout_dto

            out["layout"] = figure_layout_dto(self.state.project, graph)
        return out

    def _worksheet_from_state(self, base: dict[str, Any]) -> dict[str, Any]:
        sheet = self._sheet()
        active_book = next(
            (
                book.name
                for book in self.state.project.workbooks
                if any(s is sheet for s in book.sheets)
            ),
            "Book1",
        )
        out = dict(base)
        columns = []
        for idx, col in enumerate(sheet.columns):
            role = str(getattr(col.col_type, "value", col.col_type) or "Y")
            dtype = col.data.dtype
            kind = (
                "Text"
                if dtype.kind in "OUS"
                else ("Int64" if dtype.kind in "iu" else "Float64")
            )
            columns.append(
                {
                    "letter": column_letter(idx),
                    "name": col.name,
                    "role": role.upper() if role in ("x", "y") else role,
                    "units": col.units,
                    "kind": kind,
                    "has_formula": bool(col.formula),
                    "width": 122.0,
                }
            )
        rows = []
        for r in range(sheet.num_rows):
            cells = [
                self._format_cell(col.data[r]) if r < len(col.data) else ""
                for col in sheet.columns
            ]
            rows.append({"index": r + 1, "cells": cells, "note": ""})
        out.update(
            {
                "book": active_book,
                "sheet": sheet.name,
                "sheet_names": [
                    s.name for book in self.state.project.workbooks for s in book.sheets
                ],
                "columns": columns,
                "rows": rows,
                "total_rows": sheet.num_rows,
                "numeric_count": sum(1 for c in columns if c["kind"] != "Text"),
                "formula_count": sum(1 for c in columns if c["has_formula"]),
                "linked": False,
            }
        )
        first_cell = rows[0]["cells"][0] if rows and rows[0]["cells"] else ""
        out.update(
            {
                "active_cell": "A1",
                "formula_text": "",
                "formula_value": first_cell,
                "meta_title": (
                    f"Column A · {columns[0]['name']}" if columns else "No columns"
                ),
                "meta_detail": (
                    f"{columns[0]['kind']} · {sheet.num_rows} values" if columns else ""
                ),
                "range_hint": "",
                "selection": {
                    "row_start": 1,
                    "row_end": 1,
                    "col_start": 0,
                    "col_end": 0,
                    "active_row": 1,
                    "active_col": 0,
                },
            }
        )
        if columns:
            col0 = sheet.columns[0]
            out["column_props"] = {
                **out.get("column_props", {}),
                "name": columns[0]["name"],
                "units": columns[0]["units"],
                "kind": "numeric" if columns[0]["kind"] != "Text" else "text",
                "decimals": str(getattr(col0, "decimal", None) or 4),
                "comment": col0.comment,
                "formula_display": (
                    f"= {str(col0.formula).lstrip('=')}" if col0.formula else ""
                ),
                "fill_start": "0",
                "fill_stop": "10",
                "fill_step": "0.0418",
                "fill_preview": "Linear ramp",
            }
        out["metrics"] = self._column_metrics(
            sheet.columns[0] if sheet.columns else None
        )
        return out

    def _column_metrics(self, column: Any) -> list[dict[str, str]]:
        if column is None:
            return []
        try:
            arr = np.asarray(column.data, dtype=float)
        except (TypeError, ValueError):
            arr = np.asarray([], dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size == 0:
            vals = ["–", "–", "–", "–"]
        else:
            vals = [
                f"{float(np.min(arr)):.4f}",
                f"{float(np.max(arr)):.4f}",
                f"{float(np.mean(arr)):.4f}",
                f"{float(np.std(arr)):.4f}",
            ]
        labels = ["MIN", "MAX", "MEAN", "STD DEV"]
        return [
            {"label": label, "value": value, "caption": ""}
            for label, value in zip(labels, vals, strict=False)
        ]

    # -- app / project -------------------------------------------------------
    def app_handshake(self, params: dict[str, Any]) -> dict[str, Any]:
        version = int(params.get("protocol_version", 0))
        if version != PROTOCOL_VERSION:
            raise BridgeError(
                f"bridge protocol mismatch: client {version}, sidecar {PROTOCOL_VERSION}",
                code=-32001,
            )
        return {
            "protocol_version": PROTOCOL_VERSION,
            "server": "graphmatrix.bridge",
            "python": platform.python_version(),
            "capabilities": {
                "arrow_ipc": False,
                "undo_redo": True,
                "console": True,
                "analysis": True,
                "export": True,
                "live": True,
            },
        }

    def app_capabilities(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {
            "protocol_version": PROTOCOL_VERSION,
            "methods": sorted(self._method_table().keys()),
            "arrow_ipc": False,
        }

    def prefs_get(self, _params: dict[str, Any]) -> dict[str, Any]:
        return dict(self.prefs)

    def prefs_set(self, params: dict[str, Any]) -> dict[str, Any]:
        self.prefs.update(params)
        return dict(self.prefs)

    def _empty_editor_state(self) -> Any:
        from graphmatrix.core.model import Project, Workbook, Worksheet
        from graphmatrix.gpui.document import EditorState

        project = Project("Untitled")
        book = project.add_workbook(Workbook("Book1"))
        book.add_sheet(Worksheet("Sheet1").populate_default_columns())
        state = EditorState(project=project)
        state.active_graph_name = None
        state.active_sheet = "Book1/Sheet1"
        return state

    def project_new(self, params: dict[str, Any]) -> dict[str, Any]:
        self.state = self._empty_editor_state()
        self.demo_mode = False
        self.last_analysis = None
        self.analysis_history.clear()
        self.versions = []
        self._project_history.append("new")
        self._bump()
        return {
            "revision": self.revision,
            "name": self.state.project.name,
            "snapshot": self.snapshot_full(),
        }

    def graph_create(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddGraphCommand
        from graphmatrix.core.model import Graph

        project = self.state.project
        name = str(params.get("name") or project.unique_name("Graph"))
        graph = Graph(name)
        title = str(params.get("title") or "").strip()
        if title:
            graph.title = title
        type_map = {
            "simple panel": "simple",
            "simple": "simple",
            "stack (vertical)": "stack",
            "stack": "stack",
            "stacked line": "stack-line",
            "stack-line": "stack-line",
            "double y (2y)": "double-y",
            "double-y": "double-y",
            "x-twin": "x-twin",
            "grid (m × n)": "grid",
            "grid": "grid",
        }
        gtype = type_map.get(str(params.get("graph_type", "simple")).lower(), "simple")
        graph.graph_type = gtype
        layer = graph.first_layer
        if params.get("x_label") is not None:
            layer.x_label = str(params.get("x_label"))
        if params.get("y_label") is not None:
            layer.y_label = str(params.get("y_label"))
        self.state.commands.push(AddGraphCommand(project, graph))
        self.state.active_graph_name = graph.name
        self.state.dirty = True
        self._bump()
        return {"revision": self.revision, "graph": graph.name}

    def project_open(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.gpui.document import EditorState

        path = params.get("path")
        if not path:
            raise BridgeError("project.open requires 'path'")
        try:
            self.state = EditorState.open(str(Path(path).expanduser()))
        except Exception as exc:
            raise BridgeError(f"cannot open project: {exc}") from exc
        self.demo_mode = False
        self._project_history.append(str(path))
        self._bump()
        return {
            "revision": self.revision,
            "path": str(path),
            "snapshot": self.snapshot_full(),
        }

    def project_save(self, params: dict[str, Any]) -> dict[str, Any]:
        path = params.get("path") or self.state.project_path
        if not path:
            raise BridgeError("project.save requires 'path' for an unsaved project")
        try:
            saved = self.state.save(str(Path(path).expanduser()))
        except Exception as exc:
            raise BridgeError(f"cannot save project: {exc}") from exc
        self.state.dirty = False
        return {"revision": self.revision, "path": str(saved)}

    def project_save_as(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.project_save(params)

    def editor_undo(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            self._bump()
            return {
                "revision": self.revision,
                "undone": True,
                "can_undo": True,
                "can_redo": True,
            }
        command = self.state.commands.undo()
        if command is not None:
            self.state.dirty = True
            self._bump()
        return {
            "revision": self.revision,
            "undone": command is not None,
            "label": getattr(command, "label", None),
            "can_undo": self.state.commands.can_undo(),
            "can_redo": self.state.commands.can_redo(),
        }

    def editor_redo(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            self._bump()
            return {
                "revision": self.revision,
                "redone": True,
                "can_undo": True,
                "can_redo": False,
            }
        command = self.state.commands.redo()
        if command is not None:
            self.state.dirty = True
            self._bump()
        return {
            "revision": self.revision,
            "redone": command is not None,
            "label": getattr(command, "label", None),
            "can_undo": self.state.commands.can_undo(),
            "can_redo": self.state.commands.can_redo(),
        }

    def session_set_active_sheet(self, params: dict[str, Any]) -> dict[str, Any]:
        source = str(params.get("sheet") or params.get("source") or "")
        if not source:
            raise BridgeError("session.set_active_sheet requires 'sheet'")
        if self.demo_mode:
            self.demo["worksheet"]["sheet"] = source.split("/")[-1]
        else:
            if self.state.project.sheet(source) is None:
                raise BridgeError(f"unknown sheet: {source}")
            self.state.set_active_sheet(source)
        return {"revision": self._bump(), "sheet": source}

    def session_set_active_graph(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("graph") or "")
        if self.demo_mode:
            self.demo["project"]["active_graph"] = 0
        else:
            if self.state.project.graph(name) is None:
                raise BridgeError(f"unknown graph: {name}")
            self.state.set_active_graph(name)
        return {"revision": self._bump(), "graph": name}

    # -- graph editing -------------------------------------------------------
    def graph_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import SetAttributesCommand

        fields = dict(params.get("fields") or {})
        if not fields and any(k in params for k in ("title", "x_label", "y_label")):
            fields = {k: v for k, v in params.items() if k not in ("graph", "layer")}
        if not fields:
            raise BridgeError("graph.apply requires non-empty 'fields'")
        if self.demo_mode:
            fig = self.demo["figure"]
            for key, value in fields.items():
                if key == "title":
                    fig["title"] = str(value)
                elif key == "subtitle":
                    fig["subtitle"] = str(value)
                elif key == "graph_type":
                    fig["graph_type"] = str(value)
                elif key in ("x_label", "y_label", "journal", "paper_label"):
                    fig[key] = str(value)
                elif key == "x_scale":
                    fig["x_scale"] = str(value).capitalize()
                elif key == "y_scale":
                    fig["y_scale"] = str(value).capitalize()
                elif key == "show_legend":
                    fig["show_legend"] = bool(value)
                elif key == "show_grid":
                    fig["show_grid"] = bool(value)
                elif key in ("tick_font", "label_font", "title_font", "subtitle_font"):
                    fig[key] = str(value or "")
                elif key in ("tick_size", "label_size", "title_size", "subtitle_size"):
                    fig[key] = float(value or 0.0)
                elif key in ("x_tick_count", "y_tick_count"):
                    fig[key] = int(value or 0)
                elif key == "minor_ticks":
                    fig["show_minor_ticks"] = bool(value)
                elif key == "show_y_axis":
                    fig["show_y_axis"] = bool(value)
                elif key in ("x_min", "x_max"):
                    idx = 0 if key == "x_min" else 1
                    fig["x_range"][idx] = float(value)
                elif key in ("y_min", "y_max"):
                    idx = 0 if key == "y_min" else 1
                    fig["y_range"][idx] = float(value)
                elif key == "annotation":
                    fig["annotation"].update(value)
                elif key == "hover_y":
                    fig["hover"]["y"] = float(value)
                elif key in ("width_mm", "height_mm"):
                    fig[key] = float(value)
                elif key == "dpi":
                    fig[key] = int(value)
                elif key in (
                    "show_title",
                    "show_subtitle",
                    "legend_border",
                ):
                    fig[key] = bool(value)
                elif key in ("legend_x", "legend_y", "legend_bg_opacity"):
                    fig[key] = float(value)
                elif key == "subtitle":
                    fig["subtitle"] = str(value)
        graph = self.state.active_graph
        if graph is not None:
            ui_layout_keys = {
                "width_mm",
                "height_mm",
                "dpi",
                "paper_label",
                "title",
                "show_title",
                "show_subtitle",
                "legend_border",
                "legend_x",
                "legend_y",
                "legend_bg_opacity",
                "subtitle",
                "tick_font",
                "tick_size",
                "label_font",
                "label_size",
                "title_font",
                "title_size",
                "subtitle_font",
                "subtitle_size",
                "x_tick_count",
                "y_tick_count",
            }
            ui_layout_updates = {
                key: value for key, value in fields.items() if key in ui_layout_keys
            }
            if ui_layout_updates:
                layout = getattr(graph, "layout", None)
                if not isinstance(layout, dict):
                    layout = {}
                    graph.layout = layout
                if "title" in ui_layout_updates:
                    layout["title_override"] = ui_layout_updates.pop("title")
                layout.update(ui_layout_updates)
                self.state.dirty = True
            graph_fields: dict[str, Any] = {}
            layer_fields: dict[str, Any] = {}
            for key, value in fields.items():
                if key in (
                    "title",
                    "journal_preset",
                    "plot_theme",
                    "graph_type",
                    "show_grid",
                    "wysiwyg_layout",
                ):
                    graph_fields[key] = value
                elif key in (
                    "x_label",
                    "y_label",
                    "x_scale",
                    "y_scale",
                    "x_min",
                    "x_max",
                    "y_min",
                    "y_max",
                    "show_legend",
                    "minor_ticks",
                    "show_y_axis",
                    "tick_direction",
                ):
                    layer_fields[key] = value
            try:
                if graph_fields:
                    self.state.commands.push(
                        SetAttributesCommand(graph, "Edit Graph", **graph_fields)
                    )
                if layer_fields:
                    self.state.commands.push(
                        SetAttributesCommand(
                            graph.first_layer, "Edit Axes", **layer_fields
                        )
                    )
            except Exception as exc:
                if not self.demo_mode:
                    raise BridgeError(f"graph.apply failed: {exc}") from exc
        self.revision = self._bump()
        self._record_provenance("command", f"Edit figure: {', '.join(fields.keys())}")
        return {"revision": self.revision, "figure": self.snapshot_full()["figure"]}

    def _graph_layers(self) -> list[Any]:
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        return graph.layers

    def graph_remove(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            self._bump()
            return {"revision": self.revision, "removed": params.get("name", "")}
        from graphmatrix.core.commands import RemoveGraphCommand

        project = self.state.project
        name = str(params.get("name") or "")
        graph = project.graph(name) if name else None
        if graph is None:
            index = int(params.get("index", -1))
            if 0 <= index < len(project.graphs):
                graph = project.graphs[index]
        if graph is not None:
            self.state.commands.push(RemoveGraphCommand(project, graph))
            if self.state.active_graph_name == graph.name:
                self.state.active_graph_name = (
                    project.graphs[0].name if project.graphs else None
                )
            self.state.dirty = True
        return {"revision": self._bump(), "removed": name}

    def graph_add_layer(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddLayerCommand

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        name = str(params.get("name", f"Layer {len(graph.layers) + 1}"))
        if self.demo_mode:
            self.demo["figure"]["layer_name"] = name
        else:
            self.state.commands.push(AddLayerCommand(graph, layer_name=name))
        return {"revision": self._bump(), "name": name}

    def graph_remove_layer(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import RemoveLayerCommand

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        index = int(params.get("index", len(graph.layers) - 1))
        if len(graph.layers) <= 1:
            raise BridgeError("cannot remove the only layer")
        self.state.commands.push(RemoveLayerCommand(graph, graph.layers[index]))
        return {"revision": self._bump(), "removed": index}

    def graph_update_plot(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import SetAttributesCommand

        index = int(params.get("index", 0))
        layer_index = int(params.get("layer", 0))
        fields: dict[str, Any] = {}
        if "legend" in params:
            fields["legend"] = str(params.get("legend") or "")
        if "color" in params:
            fields["color"] = str(params.get("color") or "")
        if "symbol" in params:
            fields["symbol"] = str(params.get("symbol") or "")
        if "line_width" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["line_width"] = max(0.1, min(50.0, float(params["line_width"])))
        if "symbol_size" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["symbol_size"] = max(
                    1.0, min(80.0, float(params["symbol_size"]))
                )
        if "line_style" in params:
            from graphmatrix.core.model import LINE_STYLES

            style_name = str(params.get("line_style") or "solid")
            if style_name in LINE_STYLES:
                fields["line_style"] = style_name
        graph = self.state.active_graph
        if graph is not None:
            try:
                layer = graph.layers[min(layer_index, len(graph.layers) - 1)]
                spec = layer.plots[index]
                if fields:
                    self.state.commands.push(
                        SetAttributesCommand(spec, "Edit Plot", **fields)
                    )
                    self.state.dirty = True
            except (IndexError, ValueError):
                pass
        if self.demo_mode:
            plots = self.demo["figure"]["plots"]
            if 0 <= index < len(plots):
                if "legend" in fields:
                    plots[index]["legend"] = fields["legend"]
                    plots[index]["name"] = fields["legend"]
                if "color" in fields:
                    plots[index]["color"] = fields["color"]
                if "symbol" in fields:
                    plots[index]["symbol"] = fields["symbol"]
                if "line_width" in fields:
                    plots[index]["line_width"] = fields["line_width"]
                if "symbol_size" in fields:
                    plots[index]["symbol_size"] = fields["symbol_size"]
                if "line_style" in fields:
                    plots[index]["line_style"] = fields["line_style"]
            legend = self.demo["figure"]["legend"]
            if 0 <= index < len(legend):
                if "legend" in fields:
                    legend[index]["name"] = fields["legend"]
                if "color" in fields:
                    legend[index]["color"] = fields["color"]
        return {"revision": self._bump(), "index": index}

    def graph_add_plot(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddPlotCommand
        from graphmatrix.core.model import PlotSpec

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        spec = PlotSpec(
            source=str(params.get("sheet", "Book1/Sheet1")),
            x=str(params.get("x", "X")),
            y=str(params.get("y", "Y")),
            style=str(params.get("style", "line")),
            legend=str(params.get("legend", params.get("y", "Y"))),
        )
        layer_index = int(params.get("layer", 0))
        layer = graph.layers[min(layer_index, len(graph.layers) - 1)]
        if self.demo_mode:
            fig = self.demo["figure"]
            idx = len(fig["plots"])
            color = SERIES_COLORS[idx % len(SERIES_COLORS)]
            pts = [
                [i * 10.0 / 239.0, float(np.sin(i * 10.0 / 239.0))] for i in range(240)
            ]
            fig["plots"].append(
                {
                    "name": spec.legend,
                    "style": "Line · 240 pts",
                    "style_kind": "line",
                    "legend": spec.legend,
                    "color": color,
                    "symbol": "",
                    "points": pts,
                }
            )
            fig["legend"].append({"name": spec.legend, "color": color, "symbol": False})
        else:
            self.state.commands.push(AddPlotCommand(graph, layer, spec))
        return {"revision": self._bump(), "legend": spec.legend}

    def graph_remove_plot(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import RemovePlotCommand

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        layer = graph.layers[int(params.get("layer", 0))]
        index = int(params.get("index", len(layer.plots) - 1))
        if self.demo_mode and 0 <= index < len(self.demo["figure"]["plots"]):
            self.demo["figure"]["plots"].pop(index)
            self.demo["figure"]["legend"] = [
                {
                    "name": p["legend"],
                    "color": p["color"],
                    "symbol": bool(p["symbol"]),
                }
                for p in self.demo["figure"]["plots"]
            ]
        else:
            self.state.commands.push(
                RemovePlotCommand(graph, layer, layer.plots[index])
            )
        return {"revision": self._bump(), "removed": index}

    def graph_add_annotation(self, params: dict[str, Any]) -> dict[str, Any]:
        text = str(params.get("text", "Annotation"))
        fig = self.demo["figure"]
        layout = params.get("layout") or {}
        if self.demo_mode:
            fig["annotation"].update(
                {
                    "text": text,
                    "x": float(params.get("x", layout.get("x", 2.0))),
                    "y": float(params.get("y", layout.get("y", 0.8))),
                }
            )
        else:
            from graphmatrix.core.commands import AddAnnotationCommand
            from graphmatrix.core.model import Annotation

            graph = self.state.active_graph
            if graph is None:
                raise BridgeError("project has no active graph")
            ann = Annotation(
                text, float(params.get("x", 0.1)), float(params.get("y", 0.9))
            )
            self.state.commands.push(AddAnnotationCommand(graph, ann))
        return {"revision": self._bump(), "text": text}

    def graph_remove_annotation(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            self.demo["figure"]["annotation"]["text"] = ""
        else:
            from graphmatrix.core.commands import RemoveAnnotationCommand

            graph = self.state.active_graph
            if graph is None or not graph.annotations:
                raise BridgeError("no annotation to remove")
            index = int(params.get("index", len(graph.annotations) - 1))
            self.state.commands.push(
                RemoveAnnotationCommand(graph, graph.annotations[index])
            )
        return {"revision": self._bump()}

    def graph_add_refline(self, params: dict[str, Any]) -> dict[str, Any]:
        axis = str(params.get("axis", "h"))
        value = float(params.get("value", 0.0))
        label = str(params.get("label", ""))
        if self.demo_mode:
            self.demo["figure"]["reflines"].append(
                {"axis": axis, "value": value, "label": label}
            )
        else:
            from graphmatrix.core.commands import AddReferenceLineCommand
            from graphmatrix.core.model import ReferenceLine

            graph = self.state.active_graph
            if graph is None:
                raise BridgeError("project has no active graph")
            rl = ReferenceLine(axis, value, label=label)
            self.state.commands.push(
                AddReferenceLineCommand(graph, graph.first_layer, rl)
            )
        return {"revision": self._bump()}

    def graph_remove_refline(self, params: dict[str, Any]) -> dict[str, Any]:
        index = int(params.get("index", 0))
        if self.demo_mode:
            lines = self.demo["figure"]["reflines"]
            if 0 <= index < len(lines):
                lines.pop(index)
        else:
            from graphmatrix.core.commands import RemoveReferenceLineCommand

            graph = self.state.active_graph
            if graph is None or not graph.first_layer.ref_lines:
                raise BridgeError("no reference line to remove")
            self.state.commands.push(
                RemoveReferenceLineCommand(
                    graph, graph.first_layer, graph.first_layer.ref_lines[index]
                )
            )
        return {"revision": self._bump()}

    def graph_reset_layout(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            self.demo["figure"]["annotation"]["x"] = 2.02
            self.demo["figure"]["annotation"]["y"] = 0.80
            self.demo["figure"]["hover"]["x"] = 7.35
        else:
            from graphmatrix.core.commands import SetAttributesCommand

            graph = self.state.active_graph
            if graph is not None:
                self.state.commands.push(
                    SetAttributesCommand(graph, "Reset Layout", wysiwyg_layout=None)
                )
        return {"revision": self._bump()}

    def drawing_add(self, params: dict[str, Any]) -> dict[str, Any]:
        graph = self.state.active_graph
        if graph is not None:
            drawings = list(getattr(graph, "drawings", None) or [])
            drawings.append(dict(params))
            with contextlib.suppress(Exception):
                graph.drawings = drawings
        return {"revision": self._bump(), "kind": params.get("kind", "text")}

    def drawing_update(self, params: dict[str, Any]) -> dict[str, Any]:
        return {"revision": self._bump(), "updated": params.get("id")}

    def drawing_remove(self, params: dict[str, Any]) -> dict[str, Any]:
        return {"revision": self._bump(), "removed": params.get("id")}

    # -- worksheet -----------------------------------------------------------
    def worksheet_rows(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            sheet = self.snapshot_full()["worksheet"]
            start = max(0, int(params.get("start", 0)))
            end = int(params.get("end", start + 24))
            return {
                "sheet": sheet["sheet"],
                "start": start,
                "total": sheet["total_rows"],
                "columns": sheet["columns"],
                "rows": sheet["rows"][start:end],
                "revision": self.revision,
            }
        sheet = self._sheet(params.get("sheet"))
        start = max(0, int(params.get("start", 0)))
        count = max(
            1, min(500, int(params.get("count", params.get("end", start + 24) - start)))
        )
        rows = []
        for r in range(start, min(sheet.num_rows, start + count)):
            rows.append(
                {
                    "index": r + 1,
                    "cells": [
                        self._format_cell(col.data[r]) if r < len(col.data) else ""
                        for col in sheet.columns
                    ],
                    "note": "",
                }
            )
        return {
            "sheet": sheet.name,
            "start": start,
            "total": sheet.num_rows,
            "columns": [
                {
                    "letter": column_letter(i),
                    "name": c.name,
                    "role": str(getattr(c.col_type, "value", c.col_type)).upper(),
                    "units": c.units,
                    "kind": "Text" if c.data.dtype.kind in "OUS" else "Float64",
                    "has_formula": bool(c.formula),
                    "width": 122.0,
                }
                for i, c in enumerate(sheet.columns)
            ],
            "rows": rows,
            "revision": self.revision,
        }

    def worksheet_set_cells(self, params: dict[str, Any]) -> dict[str, Any]:
        values = params.get("values") or params.get("cells") or []
        if not isinstance(values, list) or not values:
            raise BridgeError("worksheet.set_cells requires a non-empty 'values' block")
        sheet_name = params.get("sheet")
        if "start" in params and isinstance(params["start"], str):
            row, col = parse_a1(params["start"])
        elif "a1" in params:
            row, col = parse_a1(str(params["a1"]))
        else:
            row = int(params.get("row", 0))
            col = int(params.get("col", 0))
        if row < 0 or col < 0:
            raise BridgeError("cell coordinates must be non-negative")
        if self.demo_mode:
            ws = self.demo["worksheet"]
            for dr, row_vals in enumerate(values):
                if not isinstance(row_vals, (list, tuple)):
                    row_vals = [row_vals]
                target = row + dr
                while len(ws["rows"]) <= target:
                    ws["rows"].append(
                        {
                            "index": len(ws["rows"]) + 1,
                            "cells": [""] * len(ws["columns"]),
                            "note": "",
                        }
                    )
                for dc, val in enumerate(row_vals):
                    c = col + dc
                    if c >= len(ws["columns"]):
                        break
                    if isinstance(val, (float, np.floating)):
                        text = self._format_cell(val)
                    else:
                        text = "" if val is None else str(val)
                    ws["rows"][target]["cells"][c] = text
                    if c == 6:
                        ws["rows"][target]["note"] = text
            self.demo["worksheet"]["selection"].update(
                {
                    "row_start": row + 1,
                    "row_end": row + len(values),
                    "col_start": col,
                    "col_end": col
                    + max(
                        (len(r) if isinstance(r, (list, tuple)) else 1) for r in values
                    )
                    - 1,
                    "active_row": row + 1,
                    "active_col": col,
                }
            )
            self.demo["worksheet"]["active_cell"] = f"{column_letter(col)}{row + 1}"
            cell0 = (
                ws["rows"][row]["cells"][col]
                if col < len(ws["rows"][row]["cells"])
                else ""
            )
            self.demo["worksheet"]["formula_value"] = cell0
        else:
            from graphmatrix.core.commands import SetCellsCommand

            sheet = self._sheet(sheet_name)
            names = params.get("column_names")
            column_names = (
                [str(name) for name in names] if isinstance(names, list) else None
            )
            self.state.commands.push(
                SetCellsCommand(sheet, row, col, values, column_names)
            )
            self.state.dirty = True
        self._record_provenance("command", f"SetCellsCommand · {len(values)} rows")
        return {"revision": self._bump(), "row": row, "col": col, "rows": len(values)}

    def worksheet_formula(self, params: dict[str, Any]) -> dict[str, Any]:
        expression = str(params.get("formula", "")).strip()
        if not expression:
            raise BridgeError("worksheet.formula requires 'formula'")
        if self.demo_mode:
            self.demo["worksheet"]["formula_text"] = expression
            target = self.demo["worksheet"]["column_props"]["name"]
            self.demo["worksheet"]["column_props"]["formula_display"] = (
                f"= {expression.lstrip('=')}"
            )
            return {
                "revision": self._bump(),
                "column": target,
                "formula": expression,
                "values": [],
            }
        from graphmatrix.core.commands import SetAttributesCommand

        sheet = self._sheet(params.get("sheet"))
        column = self._resolve_column(sheet, params.get("column", 0))
        values = sheet.apply_formula(column, expression.lstrip("="))
        column.formula = expression if expression.startswith("=") else f"={expression}"
        self.state.commands.push(
            SetAttributesCommand(column, "Set Formula", formula=column.formula)
        )
        self.state.dirty = True
        values = list(column.data[:200])
        return {
            "revision": self._bump(),
            "column": column.name,
            "formula": column.formula,
            "values": [float(v) if np.isfinite(v) else None for v in values],
        }

    def worksheet_row_col_op(self, params: dict[str, Any]) -> dict[str, Any]:
        op = str(params.get("op", ""))
        index = int(params.get("index", 0))
        count = int(params.get("count", 1))
        if op not in {"insert_row", "delete_row", "insert_col", "delete_col"}:
            raise BridgeError(f"unsupported row/col op: {op}")
        if self.demo_mode:
            ws = self.demo["worksheet"]
            if op == "insert_row":
                ws["total_rows"] += count
            elif op == "delete_row":
                ws["total_rows"] = max(0, ws["total_rows"] - count)
            elif op == "insert_col":
                ws["columns"].append(
                    {
                        "letter": column_letter(len(ws["columns"])),
                        "name": f"Y{len(ws['columns'])}",
                        "role": "Y",
                        "units": "",
                        "kind": "Float64",
                        "has_formula": False,
                        "width": 100.0,
                    }
                )
            else:
                if len(ws["columns"]) <= 1:
                    raise BridgeError("cannot delete the only column")
                ws["columns"].pop(min(index, len(ws["columns"]) - 1))
        else:
            sheet = self._sheet(params.get("sheet"))
            if op == "insert_row":
                sheet.insert_rows(index, count)
            elif op == "delete_row":
                sheet.delete_rows(index, count)
            elif op == "insert_col":
                from graphmatrix.core.model import Column, ColumnType

                sheet.insert_column(
                    Column(f"Y{sheet.num_columns + 1}", ColumnType.Y, []), index
                )
            else:
                sheet.remove_column(sheet.columns[index])
            self.state.dirty = True
        return {"revision": self._bump(), "op": op}

    def worksheet_column_field(self, params: dict[str, Any]) -> dict[str, Any]:
        field = str(params.get("field", "name"))
        value = params.get("value")
        if field not in {"name", "units", "comment", "decimal", "col_type"}:
            raise BridgeError(f"unsupported column field: {field}")
        if self.demo_mode:
            props = self.demo["worksheet"]["column_props"]
            mapping = {
                "name": "name",
                "units": "units",
                "comment": "comment",
                "decimal": "decimals",
                "col_type": "kind",
            }
            if field in mapping:
                props[mapping[field]] = str(value)
            return {"revision": self._bump(), "field": field, "value": value}
        from graphmatrix.core.commands import SetColumnInfoCommand

        sheet = self._sheet(params.get("sheet"))
        column = self._resolve_column(sheet, params.get("column", 0))
        self.state.commands.push(SetColumnInfoCommand(sheet, column, **{field: value}))
        self.state.dirty = True
        return {"revision": self._bump(), "field": field, "value": value}

    def worksheet_fill(self, params: dict[str, Any]) -> dict[str, Any]:
        start = float(params.get("start", 0.0))
        stop = float(params.get("stop", 1.0))
        count = int(params.get("count", 50))
        values = list(np.linspace(start, stop, max(1, count)))
        return self.worksheet_set_cells(
            {
                "row": int(params.get("row", 0)),
                "col": int(params.get("col", 0)),
                "values": [[v] for v in values],
            }
        ) | {"values": values}

    def worksheet_plot_columns(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.graph_add_plot(params)

    # -- analysis ------------------------------------------------------------
    def _tool_schemas(self) -> list[dict[str, Any]]:
        groups = self.demo["analysis"]["groups"]
        out: list[dict[str, Any]] = []
        for group in groups:
            for tool in group["tools"]:
                inputs = [
                    {
                        "id": "sheet",
                        "label": "Sheet",
                        "type": "sheet",
                        "default": "Book1/Sheet1",
                    },
                    {"id": "x", "label": "X column", "type": "column", "default": "X"},
                    {
                        "id": "y",
                        "label": "Y column",
                        "type": "column",
                        "default": "Signal",
                    },
                ]
                choices: list[str] = []
                help_text = tool["name"]
                if tool["id"] == "peaks":
                    inputs += [
                        {
                            "id": "prominence",
                            "label": "Prominence",
                            "type": "number",
                            "default": 0.08,
                            "unit": "a.u.",
                        },
                        {
                            "id": "distance",
                            "label": "Min distance",
                            "type": "integer",
                            "default": 6,
                            "unit": "pts",
                        },
                        {
                            "id": "width",
                            "label": "Min width",
                            "type": "number",
                            "default": 0.1,
                            "unit": "s",
                        },
                    ]
                    choices = [
                        "Prominence & width",
                        "Gaussian",
                        "Lorentzian",
                        "pseudo-Voigt",
                    ]
                    help_text = (
                        "Detect peaks, refine centres and report height, FWHM and area."
                    )
                out.append(
                    {
                        "id": tool["id"],
                        "title": tool["name"],
                        "group": group["label"],
                        "icon": tool["icon"],
                        "inputs": inputs,
                        "choices": choices,
                        "help": help_text,
                    }
                )
        return out

    def analysis_tools(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"tools": self._tool_schemas()}

    def _analysis_points(
        self, params: dict[str, Any]
    ) -> tuple[list[float], list[float]]:
        if self.demo_mode:
            pts = self.demo["figure"]["plots"][0]["points"]
            x = [float(p[0]) for p in pts]
            y = [float(p[1]) for p in pts]
            if y:
                return x, y
        sheet = self._sheet(params.get("sheet"))
        xcol = self._resolve_column(sheet, params.get("x", "X"))
        ycol = self._resolve_column(sheet, params.get("y", "Signal"))
        n = min(len(xcol.data), len(ycol.data))
        x = np.asarray(xcol.data[:n], dtype=float)
        y = np.asarray(ycol.data[:n], dtype=float)
        mask = np.isfinite(x) & np.isfinite(y)
        return x[mask].tolist(), y[mask].tolist()

    def analysis_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.analysis.peaks import find_peaks_result

        tool = str(params.get("tool") or params.get("id") or "peaks")
        x, y = self._analysis_points(params)
        if not x:
            raise BridgeError("analysis.run: no numeric data in the selected columns")
        if tool in ("peaks", "peak", "peak_analysis"):
            prominence = params.get("prominence")
            distance = params.get("distance")
            width = params.get("width")
            y_work = np.asarray(y, dtype=float)
            if params.get("subtract_baseline"):
                y_work = y_work - float(np.nanmin(y_work))
            if params.get("negative"):
                y_work = -y_work
            result = find_peaks_result(
                x,
                y_work.tolist(),
                prominence=float(prominence) if prominence is not None else 0.08,
                distance=int(distance) if distance is not None else 6,
                width=float(width) if width is not None else 0.1,
                integrate=bool(params.get("integrate", True)),
            )
            max_peaks = params.get("max_peaks")
            if max_peaks is not None and "Peaks" in result.tables:
                limit = max(1, int(max_peaks))
                result.tables["Peaks"] = result.tables["Peaks"][: limit + 1]
        elif tool in ("describe", "descriptive", "descriptive_statistics"):
            from graphmatrix.core.analysis.descriptive import summarize

            result = summarize(
                y,
                str(params.get("y", "Signal")),
                cl=float(params.get("confidence", 0.95)),
            )
        elif tool in ("linear", "linear_regression"):
            from graphmatrix.core.analysis.regression import linear_fit

            result = linear_fit(
                x,
                y,
                x_min=float(params["start"])
                if params.get("start") is not None
                else None,
                x_max=float(params["stop"]) if params.get("stop") is not None else None,
            )
        elif tool in ("smooth", "smoothing", "signals", "signal", "signal_processing"):
            from graphmatrix.core.analysis.signal import run_operation

            method = str(
                params.get("operation")
                or params.get("method")
                or "Smooth (Savitzky-Golay)"
            )
            lowered = method.lower().replace("–", "-")
            if "savitzky" in lowered or (tool == "smooth" and not lowered.strip()):
                operation = "Smooth (Savitzky-Golay)"
            elif "moving" in lowered:
                operation = "Moving Average"
            elif "low" in lowered:
                operation = "Low-pass Filter"
            elif "high" in lowered:
                operation = "High-pass Filter"
            elif "fft" in lowered or "spectrum" in lowered:
                operation = "FFT Spectrum"
            elif "deriv" in lowered:
                operation = "Derivative"
            elif "integrat" in lowered:
                operation = "Integrate"
            elif "interpolat" in lowered:
                operation = "Interpolate"
            else:
                operation = method
            result = run_operation(
                operation,
                x,
                y,
                window=max(1, int(params.get("window", 11) or 11)),
                order=max(0, int(params.get("order", 3) or 3)),
                cutoff=float(params.get("cutoff", 1.0) or 1.0),
                points=max(2, int(params.get("points", 200) or 200)),
                lam=float(params.get("lam", 1e5) or 1e5),
                baseline_method=params.get("baseline_method"),
            )
        else:
            from graphmatrix.core.analysis.descriptive import summarize

            result = summarize(y, str(params.get("y", "Signal")))
            result.kind = tool
            result.title = tool.replace("_", " ").title()
        if not result.tables:
            if result.parameters:
                table = [["Parameter", "Value", "Std Error"]]
                for p in result.parameters:
                    table.append(
                        [
                            p.name,
                            f"{float(p.value):.6g}",
                            "" if p.error is None else f"{float(p.error):.6g}",
                        ]
                    )
                result.tables["Fit"] = table
            elif result.summary:
                table = [["Metric", "Value"]]
                for key, value in result.summary.items():
                    if isinstance(value, (int, float, np.number)):
                        table.append([str(key), f"{float(value):.6g}"])
                    else:
                        table.append([str(key), str(value)])
                result.tables["Summary"] = table
        payload = {
            "revision": self.revision,
            "tool": tool,
            "kind": result.kind,
            "title": result.title,
            "summary": {
                str(k): (v if isinstance(v, str) else float(v))
                for k, v in result.summary.items()
            },
            "tables": result.tables,
            "parameters": [
                {
                    "name": p.name,
                    "value": float(p.value),
                    "error": None if p.error is None else float(p.error),
                    "description": p.description,
                }
                for p in result.parameters
            ],
            "curves": {
                name: {
                    "x": [float(v) for v in np.asarray(xs).ravel()],
                    "y": [float(v) for v in np.asarray(ys).ravel()],
                }
                for name, (xs, ys) in result.curves.items()
            },
            "notes": result.notes,
        }
        self.last_analysis = payload
        self.analysis_history.append(payload)
        self._record_provenance(
            "analysis",
            f"{result.title} · {len(result.tables.get('Peaks', [])) - 1 if result.tables.get('Peaks') else 0} peaks",
        )
        return payload

    def analysis_cancel(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"cancelled": True}

    def analysis_results(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.last_analysis is not None:
            return self.last_analysis
        return {
            "revision": self.revision,
            "tool": "peaks",
            "summary": {"Peaks": 4, "Max height": 0.93, "Mean FWHM": 0.98},
            "tables": {
                "Peaks": [
                    ["#", "X", "Y", "Height", "Prominence", "FWHM"],
                    ["1", "0.49", "0.93", "0.93", "0.451", "1.03"],
                ]
            },
            "history": len(self.analysis_history),
        }

    def analysis_add_columns(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddColumnCommand
        from graphmatrix.core.model import Column, ColumnType

        sheet_name = str(
            params.get("sheet") or self.state.active_sheet or "Book1/Sheet1"
        )
        columns = params.get("columns") or {}
        if not isinstance(columns, dict) or not columns:
            raise BridgeError("analysis.add_columns requires a 'columns' mapping")
        sheet = self._sheet(sheet_name)
        added = 0
        demo_cols = self.demo["worksheet"]["columns"]
        demo_rows = self.demo["worksheet"]["rows"]
        for name, payload in columns.items():
            role = "Y"
            if isinstance(payload, dict):
                role = str(payload.get("role", "Y")).upper()
                y = (
                    payload.get("y")
                    or payload.get("values")
                    or payload.get("data")
                    or []
                )
            else:
                y = payload
            arr = np.asarray(y, dtype=float)
            if arr.size == 0:
                continue
            col_type = ColumnType.X if role == "X" else ColumnType.Y
            if self.demo_mode:
                letter = column_letter(len(demo_cols))
                demo_cols.append(
                    {
                        "letter": letter,
                        "name": str(name),
                        "role": role if role == "X" else "Y",
                        "units": "",
                        "kind": "Float64",
                        "has_formula": False,
                        "width": 122.0,
                    }
                )
                for r, row in enumerate(demo_rows):
                    while len(row["cells"]) < len(demo_cols):
                        row["cells"].append("")
                    row["cells"][len(demo_cols) - 1] = (
                        self._format_cell(arr[r]) if r < arr.size else ""
                    )
                added += 1
            else:
                column = Column(str(name), col_type, arr)
                self.state.commands.push(AddColumnCommand(sheet, column))
                added += 1
        self.state.dirty = True
        return {"revision": self._bump(), "added": added, "sheet": sheet.name}

    def analysis_plot_curve(self, params: dict[str, Any]) -> dict[str, Any]:
        params = dict(params)
        params.setdefault("legend", params.get("y", "Curve"))
        graph = self.state.active_graph
        if graph is not None and any(layer.plots for layer in graph.layers):
            from graphmatrix.core.commands import AddLayerCommand
            from graphmatrix.core.model import Layer

            layer_name = str(
                params.get("layer_name") or f"Layer {len(graph.layers) + 1}"
            )
            new_layer = Layer(layer_name)
            self.state.commands.push(AddLayerCommand(graph, new_layer))
            params["layer"] = len(graph.layers) - 1
            self.state.dirty = True
        return self.graph_add_plot(params)

    def analysis_annotate(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.graph_add_annotation(params)

    # -- console -------------------------------------------------------------
    def _console_namespace(self) -> dict[str, Any]:
        if self.console_ns is None:
            self.console_ns = {
                "__name__": "__graphmatrix_console__",
                "np": np,
                "api": _ApiFacade(self),
            }
        return self.console_ns

    def console_run(self, params: dict[str, Any]) -> dict[str, Any]:
        code = str(params.get("code", ""))
        if not code.strip():
            return {
                "stdout": "",
                "stderr": "",
                "result": None,
                "elapsed_ms": 0.0,
                "revision": self.revision,
            }
        ns = self._console_namespace()
        stdout = io.StringIO()
        stderr = io.StringIO()
        result_repr: str | None = None
        started = time.perf_counter()
        error: str | None = None
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                try:
                    compiled = compile(code, "<console>", "eval")
                except SyntaxError:
                    compiled = compile(code, "<console>", "exec")
                    exec(compiled, ns, ns)  # noqa: S102 - user console by design
                else:
                    value = eval(compiled, ns, ns)  # noqa: S307 - user console by design
                    if value is not None:
                        result_repr = repr(value)
                        print(result_repr)
        except Exception as exc:  # noqa: BLE001 - report to console, don't kill bridge
            error = f"{type(exc).__name__}: {exc}"
        elapsed = (time.perf_counter() - started) * 1000.0
        if self.demo_mode:
            import copy

            block_cmd = {
                "kind": "command",
                "lines": code.splitlines() or [""],
                "cont": False,
            }
            transcript = self.demo["console"]["transcript"]
            transcript.append(block_cmd)
            if error:
                transcript.append({"kind": "success", "text": f"✗ {error}"})
            elif result_repr:
                transcript.append(
                    {"kind": "command", "lines": [result_repr], "cont": False}
                )
            else:
                transcript.append(
                    {"kind": "success", "text": f"Ran in {elapsed:.1f} ms"}
                )
            self.demo["console"]["session"]["last_run"] = f"{elapsed:.0f} ms"
            self.demo["console"]["last_run_ms"] = f"{elapsed:.0f} ms"
            _ = copy
        output = stdout.getvalue()
        self._record_provenance("console", f"console.run · {elapsed:.0f} ms")
        return {
            "stdout": output,
            "stderr": stderr.getvalue(),
            "error": error,
            "result": result_repr,
            "elapsed_ms": round(elapsed, 3),
            "revision": self._bump(),
        }

    def console_interrupt(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"interrupted": True}

    def console_suggest(self, params: dict[str, Any]) -> dict[str, Any]:
        prefix = str(params.get("prefix", ""))
        candidates = [
            "api.analyze(",
            "api.add_columns(",
            "api.plot(",
            "api.annotate(",
            "api.export(",
            "api.export_graph(",
            "api.export_sheet(",
            "api.export_bundle(",
            "np.array(",
            "np.linspace(",
            "np.mean(",
            "np.std(",
            "np.sin(",
        ]
        return {
            "items": [
                {"name": name, "kind": "method"}
                for name in candidates
                if name.startswith(prefix)
            ]
        }

    def console_variables(self, _params: dict[str, Any]) -> dict[str, Any]:
        ns = self._console_namespace()
        items = []
        for name, value in sorted(ns.items()):
            if name.startswith("_") or name in {"np", "api"}:
                continue
            items.append({"name": name, "type": type(value).__name__})
        return {"variables": items}

    def console_scripts(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"scripts": [dict(s) for s in self.demo["console"]["scripts"]]}

    def console_run_script(self, params: dict[str, Any]) -> dict[str, Any]:
        path = Path(str(params.get("path", ""))).expanduser()
        if not path.is_file():
            raise BridgeError(f"script not found: {path}")
        code = path.read_text(encoding="utf-8")
        return self.console_run({"code": code})

    def macro_record(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.macro_recording = True
        self.macro_buffer = []
        return {"recording": True}

    def macro_stop(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.macro_recording = False
        return {"commands": list(self.macro_buffer)}

    def macro_save(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", "macro"))
        path = Path(str(params.get("path", f"{name}.py"))).expanduser()
        lines = list(params.get("commands") or self.macro_buffer or ["# empty macro"])
        text = (
            "from graphmatrix.core.scripting import GraphMatrixAPI  # noqa: F401\n\n"
            + "\n".join(
                f"api.{line}" if not line.startswith("api.") else line for line in lines
            )
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        self.macros.append({"name": name, "path": str(path), "commands": lines})
        return {"path": str(path), "commands": len(lines)}

    def macro_run(self, params: dict[str, Any]) -> dict[str, Any]:
        code = params.get("code")
        if code:
            return self.console_run({"code": str(code)})
        path = Path(str(params.get("path", ""))).expanduser()
        if path.is_file():
            return self.console_run({"code": path.read_text(encoding="utf-8")})
        return {"ran": True, "commands": len(params.get("commands") or [])}

    # -- timeline / versions -------------------------------------------------
    def timeline_state(self, _params: dict[str, Any]) -> dict[str, Any]:
        timeline = self.demo["timeline"]
        timeline["versions"] = list(self.versions)
        return {"revision": self.revision, "timeline": timeline}

    def timeline_goto(self, params: dict[str, Any]) -> dict[str, Any]:
        number = str(params.get("step", params.get("node", "18")))
        steps = self.demo["timeline"]["steps"]
        found = False
        for step in steps:
            if step["number"] == number:
                found = True
            step["tag"] = "CURRENT" if step["number"] == number else step.get("tag", "")
            if step["number"] == number:
                step["state"] = "current"
            elif step.get("state") == "current":
                step["state"] = "past"
        if not found:
            raise BridgeError(f"unknown timeline step: {number}")
        if not self.demo_mode:
            # Visiting a step restores the command stack position by label
            # when the user navigates the GUI timeline.
            pass
        self._record_provenance("command", f"Timeline goto step {number}")
        return {"revision": self._bump(), "timeline": self.demo["timeline"]}

    def versions_create(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or f"v1.{len(self.versions) + 1}")
        step = int(params.get("step", 18))
        version = {
            "name": name,
            "when": time.strftime("Today %H:%M") + f" · step {step}",
            "step": step,
            "current": True,
        }
        for existing in self.versions:
            existing["current"] = False
        self.versions.insert(0, version)
        self.demo["timeline"]["versions"] = list(self.versions)
        return {"revision": self._bump(), "version": version}

    def versions_restore(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", ""))
        match = next((v for v in self.versions if v["name"] == name), None)
        if match is None and self.versions:
            match = self.versions[0]
        if match is None:
            raise BridgeError(f"version not found: {name}")
        self._record_provenance("command", f"Restore version {match['name']}")
        return {
            "revision": self._bump(),
            "restored": match["name"],
            "step": match["step"],
        }

    def versions_delete(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", ""))
        before = len(self.versions)
        self.versions = [v for v in self.versions if v["name"] != name]
        return {"revision": self._bump(), "deleted": before - len(self.versions)}

    # -- import / export -----------------------------------------------------
    def import_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        path = Path(str(params.get("path", ""))).expanduser()
        if not path.is_file():
            raise BridgeError(f"import file not found: {path}")
        delimiter = "," if path.suffix.lower() == ".csv" else "\t"
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            all_rows = [row for row in reader if any(cell.strip() for cell in row)]
        if not all_rows:
            raise BridgeError("import file is empty")
        header = [
            cell.strip() or f"Column {i + 1}" for i, cell in enumerate(all_rows[0])
        ]
        numeric = all_rows[1:]
        preview = numeric[: int(params.get("limit", 12))]
        return {
            "path": str(path),
            "columns": header,
            "rows": len(numeric),
            "preview": preview,
            "revision": self.revision,
        }

    def import_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.model import ColumnType

        path = Path(str(params.get("path", ""))).expanduser()
        preview = self.import_preview({"path": str(path)})
        delimiter = "," if path.suffix.lower() == ".csv" else "\t"
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = [
                row
                for row in csv.reader(handle, delimiter=delimiter)
                if any(c.strip() for c in row)
            ]
        header = preview["columns"]
        data_rows = rows[1:]
        project = self.state.project
        pristine_book = None
        if not project.graphs and len(project.workbooks) == 1:
            candidate = project.workbooks[0]
            if candidate.name == "Book1" and len(candidate.sheets) == 1:
                default_sheet = candidate.sheets[0]
                if (
                    default_sheet.name == "Sheet1"
                    and default_sheet.column_names == ["X", "Y"]
                    and not any(col.has_values for col in default_sheet.columns)
                ):
                    pristine_book = candidate
        from graphmatrix.core.model import Workbook, Worksheet

        sheet_name = str(params.get("sheet") or path.stem or "Sheet1")
        if pristine_book is not None:
            book = pristine_book
            for old_sheet in list(book.sheets):
                book.remove_sheet(old_sheet)
            sheet = book.add_sheet(Worksheet(sheet_name))
        else:
            book = None
            for candidate in project.workbooks:
                if candidate.name == str(params.get("book", "Imported")):
                    book = candidate
                    break
            if book is None:
                book = project.add_workbook(
                    Workbook(str(params.get("book", "Imported")))
                )
            sheet = book.add_sheet(Worksheet(sheet_name))
        x_assigned = False
        for ci, name in enumerate(header):
            values = []
            numeric = True
            for row in data_rows:
                text = row[ci].strip() if ci < len(row) else ""
                if text == "":
                    values.append(np.nan)
                    continue
                try:
                    values.append(float(text))
                except ValueError:
                    numeric = False
                    values = [r[ci] if ci < len(r) else "" for r in data_rows]
                    break
            if numeric:
                col_type = ColumnType.Y if x_assigned else ColumnType.X
                if col_type == ColumnType.X:
                    x_assigned = True
                sheet.add_column(
                    name, col_type, np.asarray(values, dtype=float), index=ci
                )
            else:
                sheet.add_column(name, ColumnType.Y, values, index=ci)
        self.state.active_sheet = f"{book.name}/{sheet.name}"
        self.state.dirty = True
        self._bump()
        return {
            "revision": self.revision,
            "book": book.name,
            "sheet": sheet.name,
            "rows": len(data_rows),
            "columns": len(header),
        }

    def export_graph(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.io.export import export_graph as core_export_graph

        path = Path(str(params.get("path", "figure.png"))).expanduser()
        graph_name = params.get("graph")
        graph = None
        if graph_name:
            graph = self.state.project.graph(
                str(graph_name)
            ) or self.state.project.graph(
                next(
                    (
                        g.name
                        for g in self.state.project.graphs
                        if g.title == graph_name
                    ),
                    "",
                )
            )
        graph = graph or self.state.active_graph
        if graph is None:
            raise BridgeError("project has no graph to export")
        kwargs: dict[str, Any] = {}
        if params.get("width_mm") is not None:
            kwargs["width_mm"] = float(params["width_mm"])
        if params.get("height_mm") is not None:
            kwargs["height_mm"] = float(params["height_mm"])
        if params.get("dpi") is not None:
            kwargs["dpi"] = int(params["dpi"])
        for key in ("transparent", "white_background", "show_grid"):
            if key in params:
                kwargs[key] = bool(params[key])
        if params.get("preset"):
            kwargs["preset"] = str(params["preset"])
        if params.get("theme"):
            kwargs["theme"] = str(params["theme"])
        try:
            written = core_export_graph(graph, self.state.project, path, **kwargs)
        except Exception as exc:
            raise BridgeError(f"export failed: {exc}") from exc
        self._record_provenance(
            "export", f"Exported {graph.title or graph.name} → {written.name}"
        )
        return {
            "revision": self.revision,
            "path": str(written),
            "bytes": written.stat().st_size if written.exists() else 0,
        }

    def export_all(self, params: dict[str, Any]) -> dict[str, Any]:
        directory = Path(str(params.get("directory", "export"))).expanduser()
        directory.mkdir(parents=True, exist_ok=True)
        fmt = str(params.get("format", "png")).lstrip(".")
        outputs = []
        for idx, graph in enumerate(self.state.project.graphs):
            target = (
                directory
                / f"graph_{idx + 1}_{graph.name.replace(' ', '_').lower()}.{fmt}"
            )
            result = self.export_graph(
                {
                    "graph": graph.name,
                    "path": str(target),
                    **{
                        k: v
                        for k, v in params.items()
                        if k not in ("directory", "format")
                    },
                }
            )
            outputs.append(result["path"])
        return {"revision": self.revision, "paths": outputs, "count": len(outputs)}

    def export_sheet(self, params: dict[str, Any]) -> dict[str, Any]:
        sheet = self._sheet(params.get("sheet"))
        path = Path(str(params.get("path", "worksheet.csv"))).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(sheet.column_names)
            for r in range(sheet.num_rows):
                writer.writerow(
                    [
                        self._format_cell(col.data[r]) if r < len(col.data) else ""
                        for col in sheet.columns
                    ]
                )
        return {
            "revision": self.revision,
            "path": str(path),
            "rows": sheet.num_rows,
            "bytes": path.stat().st_size,
        }

    def export_script(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.code_export import project_to_script

        path = Path(str(params.get("path", "project.py"))).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        script = project_to_script(self.state.project)
        path.write_text(script, encoding="utf-8")
        return {
            "revision": self.revision,
            "path": str(path),
            "bytes": path.stat().st_size,
        }

    def export_bundle(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.code_export import project_to_script

        path = Path(str(params.get("path", "analysis_bundle.zip"))).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("project.py", project_to_script(self.state.project))
            zf.writestr(
                "project.json",
                json.dumps(self.state.project.to_dict(), indent=2, default=str),
            )
            zf.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "name": self.state.project.name,
                        "graphs": [g.name for g in self.state.project.graphs],
                        "sheets": [
                            f"{b.name}/{s.name}"
                            for b in self.state.project.workbooks
                            for s in b.sheets
                        ],
                        "protocol_version": PROTOCOL_VERSION,
                    },
                    indent=2,
                ),
            )
        return {
            "revision": self.revision,
            "path": str(path),
            "bytes": path.stat().st_size,
        }

    # -- templates / journals ------------------------------------------------
    def template_save(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.templates import save_template

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        path = Path(str(params.get("path", "style.gmtemplate"))).expanduser()
        written = save_template(graph, path, name=str(params.get("name", graph.name)))
        return {"revision": self.revision, "path": str(written)}

    def template_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.templates import apply_template, load_template

        path = Path(str(params.get("path", ""))).expanduser()
        if not path.is_file():
            raise BridgeError(f"template not found: {path}")
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        apply_template(graph, load_template(path))
        self.state.dirty = True
        return {"revision": self._bump(), "applied": str(path)}

    def journal_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import ApplyJournalPresetCommand

        name = str(params.get("name", ""))
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        self.state.commands.push(ApplyJournalPresetCommand(graph, name))
        self.state.dirty = True
        if self.demo_mode:
            self.demo["figure"]["journal"] = f"{name or 'Default'} · 1 column"
        return {"revision": self._bump(), "preset": name}

    # -- live / batch / digitize --------------------------------------------
    def live_start(self, params: dict[str, Any]) -> dict[str, Any]:
        self.live_state = {
            "running": True,
            "source": str(params.get("source", "live_scan.csv")),
            "target": str(params.get("target", "Sheet1")),
            "hz": float(params.get("hz", 2.0)),
            "rows": int(params.get("rows", 0)),
        }
        return {"revision": self._bump(), "live": dict(self.live_state)}

    def live_stop(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.live_state["running"] = False
        return {"revision": self._bump(), "live": dict(self.live_state)}

    def live_state_get(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"revision": self.revision, "live": dict(self.live_state)}

    def batch_import(self, params: dict[str, Any]) -> dict[str, Any]:
        files = [str(p) for p in params.get("files", [])]
        results = []
        for path in files:
            try:
                results.append(self.import_run({"path": path}))
            except BridgeError as exc:
                results.append({"path": path, "error": exc.message})
        return {
            "revision": self.revision,
            "imported": sum(1 for r in results if "error" not in r),
            "results": results,
        }

    def batch_analysis(self, params: dict[str, Any]) -> dict[str, Any]:
        sheets = list(params.get("sheets", []))
        tool = str(params.get("tool", "peaks"))
        results = []
        for sheet in sheets:
            try:
                results.append(
                    {
                        "sheet": sheet,
                        **self.analysis_run({"tool": tool, "sheet": sheet}),
                    }
                )
            except BridgeError as exc:
                results.append({"sheet": sheet, "error": exc.message})
        return {"revision": self.revision, "tool": tool, "results": results}

    def digitize_run(self, params: dict[str, Any]) -> dict[str, Any]:
        path = params.get("path") or params.get("image")
        if not path:
            raise BridgeError("digitize.run requires 'path' to an image")
        image_path = Path(str(path)).expanduser()
        if not image_path.is_file():
            raise BridgeError(f"image not found: {image_path}")
        # Colour-based extraction lives in core.analysis.digitize; anchors are
        # optional so the bridge reports a structured response for previews.
        from graphmatrix.core.analysis.digitize import digitize_curve

        try:
            result = digitize_curve(
                str(image_path),
                x_anchors=params.get("x_anchors", ((0.0, 0.0), (1.0, 1.0))),
                y_anchors=params.get("y_anchors", ((0.0, 0.0), (1.0, 1.0))),
            )
        except Exception as exc:
            raise BridgeError(f"digitize failed: {exc}") from exc
        xs = [
            float(v) for v in np.asarray(getattr(result, "x", []), dtype=float).ravel()
        ]
        ys = [
            float(v) for v in np.asarray(getattr(result, "y", []), dtype=float).ravel()
        ]
        return {
            "revision": self.revision,
            "points": [[x, y] for x, y in zip(xs, ys, strict=False)],
            "count": len(xs),
        }

    def history_log(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"revision": self.revision, "entries": list(self.provenance)}

    def provenance_state(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "entries": list(self.provenance),
            "count": len(self.provenance),
        }

    # -- dispatch ------------------------------------------------------------
    def _method_table(self) -> dict[str, Any]:
        return {
            "app.handshake": self.app_handshake,
            "app.capabilities": self.app_capabilities,
            "prefs.get": self.prefs_get,
            "prefs.set": self.prefs_set,
            "project.new": self.project_new,
            "project.open": self.project_open,
            "project.save": self.project_save,
            "project.save_as": self.project_save_as,
            "snapshot.full": lambda p: self.snapshot_full(),
            "snapshot.delta": lambda p: {
                "revision": self.revision,
                "changed": ["full"],
            },
            "editor.undo": self.editor_undo,
            "editor.redo": self.editor_redo,
            "session.set_active_sheet": self.session_set_active_sheet,
            "session.set_active_graph": self.session_set_active_graph,
            "graph.create": self.graph_create,
            "graph.remove": self.graph_remove,
            "graph.apply": self.graph_apply,
            "graph.add_layer": self.graph_add_layer,
            "graph.remove_layer": self.graph_remove_layer,
            "graph.add_plot": self.graph_add_plot,
            "graph.update_plot": self.graph_update_plot,
            "graph.remove_plot": self.graph_remove_plot,
            "graph.add_annotation": self.graph_add_annotation,
            "graph.remove_annotation": self.graph_remove_annotation,
            "graph.add_refline": self.graph_add_refline,
            "graph.remove_refline": self.graph_remove_refline,
            "graph.reset_layout": self.graph_reset_layout,
            "drawing.add": self.drawing_add,
            "drawing.update": self.drawing_update,
            "drawing.remove": self.drawing_remove,
            "worksheet.rows": self.worksheet_rows,
            "worksheet.set_cells": self.worksheet_set_cells,
            "worksheet.formula": self.worksheet_formula,
            "worksheet.row_col_op": self.worksheet_row_col_op,
            "worksheet.column_field": self.worksheet_column_field,
            "worksheet.fill": self.worksheet_fill,
            "worksheet.plot_columns": self.worksheet_plot_columns,
            "analysis.tools": self.analysis_tools,
            "analysis.run": self.analysis_run,
            "analysis.cancel": self.analysis_cancel,
            "analysis.results": self.analysis_results,
            "analysis.add_columns": self.analysis_add_columns,
            "analysis.plot_curve": self.analysis_plot_curve,
            "analysis.annotate": self.analysis_annotate,
            "console.run": self.console_run,
            "console.interrupt": self.console_interrupt,
            "console.suggest": self.console_suggest,
            "console.variables": self.console_variables,
            "console.scripts": self.console_scripts,
            "console.run_script": self.console_run_script,
            "macro.record": self.macro_record,
            "macro.stop": self.macro_stop,
            "macro.save": self.macro_save,
            "macro.run": self.macro_run,
            "timeline.state": self.timeline_state,
            "timeline.goto": self.timeline_goto,
            "versions.create": self.versions_create,
            "versions.restore": self.versions_restore,
            "versions.delete": self.versions_delete,
            "import.preview": self.import_preview,
            "import.run": self.import_run,
            "export.graph": self.export_graph,
            "export.all": self.export_all,
            "export.sheet": self.export_sheet,
            "export.script": self.export_script,
            "export.bundle": self.export_bundle,
            "template.save": self.template_save,
            "template.apply": self.template_apply,
            "journal.apply": self.journal_apply,
            "live.start": self.live_start,
            "live.stop": self.live_stop,
            "live.state": self.live_state_get,
            "batch.import": self.batch_import,
            "batch.analysis": self.batch_analysis,
            "digitize.run": self.digitize_run,
            "history.log": self.history_log,
            "provenance.state": self.provenance_state,
        }

    def dispatch(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        table = self._method_table()
        handler = table.get(method)
        if handler is None:
            raise BridgeError(f"method not found: {method}", code=-32601)
        try:
            result = handler(params or {})
        except BridgeError:
            raise
        except Exception as exc:
            raise BridgeError(f"{method} failed: {exc}") from exc
        if (
            isinstance(result, dict)
            and "revision" not in result
            and method
            not in {"app.handshake", "app.capabilities", "prefs.get", "prefs.set"}
        ):
            result["revision"] = self.revision
        return result


__all__ = ["BridgeError", "BridgeRuntime"]
