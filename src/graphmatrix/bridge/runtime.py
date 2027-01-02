"""Qt-free bridge runtime wrapping GraphMatrix's Python core.

The runtime owns the editor state, command stack, analysis results, console
namespace, preferences and the demo snapshot served to the Rust GPUI shell.
"""

from __future__ import annotations

import contextlib
import copy
import csv
import ctypes
import hashlib
import io
import json
import os
import platform
import sys
import threading
import time
import zipfile
from collections import OrderedDict
from pathlib import Path
from typing import Any, ClassVar

import numpy as np

from graphmatrix.core.commands import (
    AddAnnotationCommand,
    AddColumnCommand,
    AddGraphCommand,
    AddLayerCommand,
    AddPlotCommand,
    AddReferenceLineCommand,
    AddWorkbookCommand,
    AddWorksheetCommand,
    ApplyJournalPresetCommand,
    DeleteRowsCommand,
    InsertRowsCommand,
    MoveLayerCommand,
    RemoveAnnotationCommand,
    RemoveColumnCommand,
    RemoveGraphCommand,
    RemoveLayerCommand,
    RemovePlotCommand,
    RemoveReferenceLineCommand,
    RemoveWorkbookCommand,
    RemoveWorksheetCommand,
    RenameColumnCommand,
    RenameWorkbookCommand,
    RenameWorksheetCommand,
    ReorderColumnsCommand,
    SetAttributesCommand,
    SetCellsCommand,
    SetCellValueCommand,
    SetColumnDataCommand,
    SetColumnInfoCommand,
    SetGraphTypeCommand,
    SetReferenceLineFieldsCommand,
)
from graphmatrix.core.scripting.api import GraphMatrixAPI, make_namespace

from .demo import build_demo_snapshot
from .dto import PROTOCOL_VERSION, column_letter, parse_a1
from .schema import ASYNC_METHODS, ERROR_CODES, is_mutation
from .services import v020 as _v020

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


class _ConsoleInterrupted(BaseException):
    """Raised inside console code when the user presses Stop."""


class _Curve:
    def __init__(self, x: list[float], y: list[float]) -> None:
        self.x = list(x)
        self.y = list(y)

    def __len__(self) -> int:
        return min(len(self.x), len(self.y))

    def __iter__(self):
        return iter(zip(self.x, self.y, strict=False))

    def __repr__(self) -> str:
        return f"Curve({len(self)} pts)"


class _PeakResult:
    """Analysis result actor returned by ``api.analyze(...)``.

    Exposes tabular/summary data and curve access with the documented
    ``.curve(kind="fit")`` API (case-insensitive curve names, so both
    ``"Fit"`` and ``"fit"`` work), plus ``.x`` / ``.y`` shortcuts.
    """

    def __init__(
        self,
        x: list[float],
        y: list[float] | None = None,
        *,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self._fallback = _Curve(list(x), list(y if y is not None else x))
        self._payload = payload or {}
        self.title = str(self._payload.get("title", "Analysis"))
        self.kind = str(self._payload.get("kind", "result"))
        self.summary = dict(self._payload.get("summary") or {})
        self.tables = dict(self._payload.get("tables") or {})
        self.notes = str(self._payload.get("notes", ""))
        self._curves: dict[str, _Curve] = {}
        for name, curve in (self._payload.get("curves") or {}).items():
            if isinstance(curve, dict):
                xs = curve.get("x") or []
                ys = curve.get("y") or []
            else:
                xs, ys = curve
            self._curves[str(name)] = _Curve(
                [float(v) for v in xs], [float(v) for v in ys]
            )

    @property
    def curve_names(self) -> list[str]:
        return list(self._curves)

    def curve(self, kind: str | None = "fit") -> _Curve:
        """Return a named curve (case-insensitive). Falls back to input data."""
        target = str(kind or "fit").strip().lower()
        if target in ("", "fit", "fitted", "model", "curve", "default"):
            preferred = [
                "fit",
                "smoothed",
                "filtered",
                "composite",
                "spectrum",
                "histogram",
                "interpolated",
                "baseline",
                "derivative",
                "cumulative",
                "signal",
            ]
            lowered = {name.lower(): name for name in self._curves}
            for candidate in preferred:
                if candidate in lowered:
                    return self._curves[lowered[candidate]]
        for name, curve in self._curves.items():
            if name.lower() == target:
                return curve
        if not self._curves and target == "fit":
            return self._fallback
        if target in ("", "fit", "fitted", "model", "curve", "default"):
            return self._fallback
        for name, curve in self._curves.items():
            if target in name.lower():
                return curve
        return self._fallback

    @property
    def x(self) -> list[float]:
        return self.curve().x

    @property
    def y(self) -> list[float]:
        return self.curve().y

    def __len__(self) -> int:
        return len(self.curve())


class _ConsoleAPI(GraphMatrixAPI):
    """Console ``api`` object: full GraphMatrixAPI plus bridge conveniences."""

    def __init__(self, runtime: BridgeRuntime) -> None:
        self._runtime = runtime
        # GraphMatrixAPI reads self.project / self.commands; expose live
        # properties so reopening or replacing a project never leaves the
        # console bound to a stale model or command stack.
        with contextlib.suppress(Exception):
            runtime.state.project._commands = runtime.state.commands

    @property
    def project(self):
        return self._runtime.state.project

    @property
    def commands(self):
        return self._runtime.state.commands

    def analyze(self, name: str, **kwargs: Any) -> _PeakResult:
        result = self._runtime.analysis_run({"tool": name, **kwargs})
        fallback = self._runtime._analysis_points(kwargs)
        return _PeakResult(fallback[0], fallback[1], payload=result)

    def add_columns(self, sheet: str, mapping: dict[str, Any]) -> dict[str, Any]:
        cols = {}
        for name, value in mapping.items():
            if isinstance(value, (_Curve, _PeakResult)):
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
        params = dict(kwargs)
        if args:
            if len(args) >= 1:
                params.setdefault("graph", args[0])
            if len(args) >= 2:
                params.setdefault("path", args[1])
        return self._runtime.export_graph(params)

    def export_sheet(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        params = dict(kwargs)
        if args:
            if len(args) >= 2:
                params.setdefault("sheet", args[0])
                params.setdefault("path", args[1])
            elif len(args) == 1:
                value = args[0]
                if "sheet" in params or str(value).lower().endswith(
                    (".csv", ".tsv", ".txt")
                ):
                    params.setdefault("path", value)
                else:
                    params.setdefault("sheet", value)
        return self._runtime.export_sheet(params)

    def export_bundle(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        params = dict(kwargs)
        if args and len(args) >= 1:
            params.setdefault("path", args[0])
        return self._runtime.export_bundle(params)

    def undo_to(self, step: int) -> dict[str, Any]:
        result = super().undo_to(step)
        with contextlib.suppress(Exception):
            self._runtime.state.dirty = True
            self._runtime._bump()
        return result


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
            "plot_theme": "Precision Instrument",
            "axis_label_gap": 8.0,
            "ui_refresh_rate_hz": 0,
            "high_contrast": False,
            "reduced_motion": False,
            "color_vision_safe": False,
            "show_live_feed": True,
            "date_format": "DD-MM-YYYY",
        }
        self.last_analysis: dict[str, Any] | None = None
        self.analysis_history: list[dict[str, Any]] = []
        self.analysis_tool_id: str = "peaks"
        self.analysis_selected_tool_snapshot: dict[str, Any] | None = None
        self.analysis_form_snapshot: list[dict[str, Any]] | None = None
        self.analysis_toggles_snapshot: list[dict[str, Any]] | None = None
        self.console_ns: dict[str, Any] | None = None
        self.console_history: list[dict[str, Any]] = []
        self.console_transcript: list[dict[str, Any]] = []
        self.console_suggestions: list[dict[str, Any]] = []
        self.console_input: str = ""
        self.console_cursor_line: int = 1
        self.console_cursor_col: int = 0
        self.console_last_ms: str = "–"
        self.console_last_points: str = "–"
        self.macro_recording = False
        self.macro_buffer: list[str] = []
        self.macro_entries: list[dict[str, Any]] = []
        self.macros: list[dict[str, Any]] = []
        self._recorded_stack: Any = None
        self._macro_unsubscribe: Any = None
        self._console_cancel = threading.Event()
        self._console_started = threading.Event()
        self._console_running = False
        self._console_worker_id: int | None = None
        self._console_exec_lock = threading.Lock()
        self.scheduler: Any = None
        self._task_local = threading.local()
        self._analysis_cancel = threading.Event()
        self._snapshot_history: OrderedDict[int, dict[str, Any]] = OrderedDict()
        self._snapshot_history_limit = 8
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
        self._last_autosave = 0.0
        self._autosave_interval = 1.0
        # UI selection and per-column fill/props preserved across snapshot re-syncs.
        self.ws_ui: dict[str, Any] = self._default_ws_ui()
        self.export_options: dict[str, Any] = {}
        # v0.2.0: shared range-selection and reproducible-recipe view state.
        self.selection_state: dict[str, Any] = self._default_selection()
        self.recipe_state: dict[str, Any] = {}
        self.recipe_selected_name: str = ""
        self._recipe_cancel = threading.Event()
        self.last_recipe_run: dict[str, Any] | None = None
        self._install_command_recorder()
        if project_path:
            self.project_open({"path": project_path})

    @staticmethod
    def _default_selection() -> dict[str, Any]:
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

    def _default_ws_ui(self) -> dict[str, Any]:
        return {
            "selection": {
                "row_start": 1,
                "row_end": 1,
                "col_start": 0,
                "col_end": 0,
                "active_row": 1,
                "active_col": 0,
                "column_selection": False,
                "selected_columns": [],
            },
            "formula_text": "",
            "fills": {},
            "linked": False,
        }

    # -- command recording ---------------------------------------------------
    def _install_command_recorder(self) -> None:
        stack = self.state.commands
        if self._recorded_stack is stack:
            with contextlib.suppress(Exception):
                self.state.project._commands = stack
            return
        if self._macro_unsubscribe is not None:
            with contextlib.suppress(Exception):
                self._macro_unsubscribe()
        self._recorded_stack = stack
        self._macro_unsubscribe = stack.subscribe_push(self._on_command_pushed)
        with contextlib.suppress(Exception):
            self.state.project._commands = stack

    def _on_command_pushed(self, command: Any) -> None:
        if not self.macro_recording:
            return
        label = str(getattr(command, "label", type(command).__name__))
        try:
            snippet = self._command_to_script(command)
        except Exception as exc:  # noqa: BLE001 - recording must never break editing
            snippet = f"# (not recordable) {label}: {type(exc).__name__}: {exc}"
        if snippet is None:
            snippet = f"# (not recordable) {label}"
        self.macro_entries.append(
            {
                "label": label,
                "command": type(command).__name__,
                "script": snippet,
            }
        )
        self.macro_buffer.append(snippet)

    def _py_literal(self, value: Any) -> str:
        import enum

        if isinstance(value, enum.Enum):
            value = value.value
        if isinstance(value, np.generic):
            value = value.item()
        if isinstance(value, np.ndarray):
            value = value.tolist()
        if isinstance(value, float):
            if np.isnan(value):
                return "float('nan')"
            if np.isposinf(value):
                return "float('inf')"
            if np.isneginf(value):
                return "float('-inf')"
            return repr(value)
        if isinstance(value, (bool, int, str)) or value is None:
            return repr(value)
        if isinstance(value, dict):
            items = ", ".join(
                f"{self._py_literal(k)}: {self._py_literal(v)}"
                for k, v in value.items()
            )
            return "{" + items + "}"
        if isinstance(value, (list, tuple)):
            return "[" + ", ".join(self._py_literal(v) for v in value) + "]"
        return repr(value)

    def _source_of_sheet(self, sheet: Any) -> str:
        with contextlib.suppress(Exception):
            return self.state.project.source_for(sheet)
        return str(getattr(sheet, "name", ""))

    def _column_call(
        self, source: str, column: Any, *, index: int | None = None
    ) -> str:
        col_type = getattr(getattr(column, "col_type", "Y"), "value", "Y")
        parts = [
            self._py_literal(source),
            self._py_literal(getattr(column, "name", "")),
            self._py_literal(col_type),
        ]
        if len(getattr(column, "data", [])):
            parts.append(f"data={self._py_literal(getattr(column, 'data', []))}")
        if getattr(column, "units", ""):
            parts.append(f"units={self._py_literal(column.units)}")
        if getattr(column, "comment", ""):
            parts.append(f"comment={self._py_literal(column.comment)}")
        if getattr(column, "formula", ""):
            parts.append(f"formula={self._py_literal(column.formula)}")
        if getattr(column, "decimal", None) is not None:
            parts.append(f"decimal={self._py_literal(column.decimal)}")
        if index is not None:
            parts.append(f"index={int(index)}")
        return f"api.add_column({', '.join(parts)})"

    def _sheet_call_lines(self, source: str, sheet: Any) -> list[str]:
        lines = []
        for index, column in enumerate(getattr(sheet, "columns", [])):
            lines.append(self._column_call(source, column, index=index))
        return lines

    def _command_to_script(self, command: Any) -> str | None:
        project = self.state.project
        if isinstance(command, AddWorkbookCommand):
            book = command._workbook
            lines = [f"api.add_workbook({self._py_literal(book.name)})"]
            for sheet in book.sheets:
                source = f"{book.name}/{sheet.name}"
                lines.append(
                    f"api.add_worksheet({self._py_literal(book.name)}, "
                    f"{self._py_literal(sheet.name)})"
                )
                lines.extend(self._sheet_call_lines(source, sheet))
            return "\n".join(lines)
        if isinstance(command, AddWorksheetCommand):
            book = command._workbook
            sheet = command._sheet
            source = f"{book.name}/{sheet.name}"
            lines = [
                f"api.add_worksheet({self._py_literal(book.name)}, "
                f"{self._py_literal(sheet.name)})"
            ]
            lines.extend(self._sheet_call_lines(source, sheet))
            return "\n".join(lines)
        if isinstance(command, RemoveWorksheetCommand):
            book = command._workbook
            sheet = command._sheet
            return (
                f"api.remove_worksheet({self._py_literal(f'{book.name}/{sheet.name}')})"
            )
        if isinstance(command, RemoveWorkbookCommand):
            return f"api.remove_workbook({self._py_literal(command._workbook.name)})"
        if isinstance(command, AddColumnCommand):
            sheet = command._sheet
            return self._column_call(
                self._source_of_sheet(sheet),
                command._column,
                index=getattr(command, "_index", None),
            )
        if isinstance(command, RemoveColumnCommand):
            sheet = command._sheet
            return (
                f"api.remove_column({self._py_literal(self._source_of_sheet(sheet))}, "
                f"{self._py_literal(command._column.name)})"
            )
        if isinstance(command, RenameColumnCommand):
            sheet = command._sheet
            return (
                f"api.rename_column({self._py_literal(self._source_of_sheet(sheet))}, "
                f"{self._py_literal(command._old)}, {self._py_literal(command._new)})"
            )
        if isinstance(command, SetColumnInfoCommand):
            sheet = command._sheet
            fields = {
                key: (value.value if hasattr(value, "value") else value)
                for key, value in command._fields.items()
            }
            field_args = ", ".join(
                f"{key}={self._py_literal(value)}" for key, value in fields.items()
            )
            base = (
                f"api.set_column_info({self._py_literal(self._source_of_sheet(sheet))}, "
                f"{self._py_literal(command._column.name)}"
            )
            return base + (f", {field_args})" if field_args else ")")
        if isinstance(command, SetColumnDataCommand):
            sheet = None
            for book in project.workbooks:
                for candidate in book.sheets:
                    if command._column in candidate.columns:
                        sheet = candidate
                        break
                if sheet is not None:
                    break
            source = self._source_of_sheet(sheet) if sheet is not None else ""
            return (
                f"api.set_column_data({self._py_literal(source)}, "
                f"{self._py_literal(command._column.name)}, "
                f"{self._py_literal(command._new)})"
            )
        if isinstance(command, SetCellsCommand):
            source = self._source_of_sheet(command._sheet)
            return (
                f"api.set_cells({self._py_literal(source)}, {int(command._row)}, "
                f"{int(command._column)}, {self._py_literal(command._values)}"
                + (
                    f", column_names={self._py_literal(command._column_names)}"
                    if command._column_names
                    else ""
                )
                + ")"
            )
        if isinstance(command, SetCellValueCommand):
            source = self._source_of_sheet(command._sheet)
            return (
                f"api.set_cell({self._py_literal(source)}, {int(command._row)}, "
                f"{int(command._column_index)}, {self._py_literal(command._value)})"
            )
        if isinstance(command, ReorderColumnsCommand):
            sheet = command._sheet
            names = [col.name for col in getattr(sheet, "columns", [])]
            return (
                f"api.reorder_columns({self._py_literal(self._source_of_sheet(sheet))}, "
                f"{self._py_literal(names)})"
            )
        if isinstance(command, InsertRowsCommand):
            return (
                f"api.insert_rows("
                f"{self._py_literal(self._source_of_sheet(command._sheet))}, "
                f"{int(command._index)}, {int(command._count)})"
            )
        if isinstance(command, DeleteRowsCommand):
            return (
                f"api.delete_rows("
                f"{self._py_literal(self._source_of_sheet(command._sheet))}, "
                f"{int(command._index)}, {int(command._count)})"
            )
        if isinstance(command, RenameWorkbookCommand):
            return (
                f"api.rename_workbook({self._py_literal(command._old)}, "
                f"{self._py_literal(command._new)})"
            )
        if isinstance(command, RenameWorksheetCommand):
            return (
                f"api.rename_worksheet({self._py_literal(command._workbook.name)}, "
                f"{self._py_literal(command._old)}, {self._py_literal(command._new)})"
            )
        if isinstance(command, AddGraphCommand):
            return (
                f"api.add_graph_from_dict({self._py_literal(command._graph.to_dict())})"
            )
        if isinstance(command, RemoveGraphCommand):
            return f"api.remove_graph({self._py_literal(command._graph.name)})"
        if isinstance(command, AddLayerCommand):
            return (
                f"api.add_layer({self._py_literal(command._graph.name)}, "
                f"{self._py_literal(command._layer.name)})"
            )
        if isinstance(command, RemoveLayerCommand):
            graph = command._graph
            index = getattr(command, "_index", None)
            if index is None:
                index = 0
            return f"api.remove_layer({self._py_literal(graph.name)}, {int(index)})"
        if isinstance(command, MoveLayerCommand):
            return (
                f"api.move_layer({self._py_literal(command._graph.name)}, "
                f"{int(command._from)}, {int(command._to)})"
            )
        if isinstance(command, SetGraphTypeCommand):
            graph = command._graph
            args = [
                self._py_literal(graph.name),
                self._py_literal(command._new),
            ]
            if command._new == "grid":
                args.append(f"rows={int(getattr(graph, 'layout_rows', 1) or 1)}")
                args.append(f"cols={int(getattr(graph, 'layout_cols', 1) or 1)}")
            return f"api.set_graph_type({', '.join(args)})"
        if isinstance(command, AddPlotCommand):
            graph = command._graph
            layer = command._layer
            try:
                panel = graph.layers.index(layer) + 1
            except ValueError:
                panel = 1
            spec = command._spec
            style = getattr(getattr(spec, "style", "line+symbol"), "value", spec.style)
            call = (
                f"api.add_plot({self._py_literal(graph.name)}, "
                f"{self._py_literal(spec.source)}, {self._py_literal(spec.x)}, "
                f"{self._py_literal(spec.y)}, panel={panel}, "
                f"style={self._py_literal(style)}, "
                f"legend={self._py_literal(spec.legend)}, "
                f"z={self._py_literal(getattr(spec, 'z', ''))}, "
                f"cmap={self._py_literal(getattr(spec, 'cmap', 'viridis'))}, "
                f"y_axis={self._py_literal(getattr(spec, 'y_axis', 'left'))}, "
                f"yerr={self._py_literal(getattr(spec, 'yerr', '') or '')}, "
                f"xerr={self._py_literal(getattr(spec, 'xerr', '') or '')}, "
                f"color={self._py_literal(getattr(spec, 'color', ''))}, "
                f"symbol={self._py_literal(getattr(spec, 'symbol', 'o'))}, "
                f"line_style={self._py_literal(getattr(spec, 'line_style', 'solid'))}, "
                f"line_width={float(getattr(spec, 'line_width', 2.0))})"
            )
            extra = {}
            for key in ("symbol_size", "fill", "fill_opacity", "hidden"):
                value = getattr(spec, key, None)
                if value is not None:
                    extra[key] = value
            if extra:
                try:
                    index = layer.plots.index(spec)
                except ValueError:
                    index = max(0, len(layer.plots) - 1)
                extra_args = ", ".join(
                    f"{key}={self._py_literal(value)}" for key, value in extra.items()
                )
                call += (
                    f"\napi.update_plot({self._py_literal(graph.name)}, "
                    f"{panel}, {index}, {extra_args})"
                )
            return call
        if isinstance(command, RemovePlotCommand):
            graph = command._graph
            layer = command._layer
            try:
                panel = graph.layers.index(layer) + 1
            except ValueError:
                panel = 1
            index = getattr(command, "_index", None)
            if index is None:
                index = 0
            return (
                f"api.remove_plot({self._py_literal(graph.name)}, {panel}, "
                f"{int(index)})"
            )
        if isinstance(command, AddAnnotationCommand):
            ann = command._annotation
            graph = command._graph
            args = [
                self._py_literal(graph.name),
                self._py_literal(ann.text),
                f"x={float(ann.x)}",
                f"y={float(ann.y)}",
                f"color={self._py_literal(ann.color)}",
                f"size={float(ann.size)}",
                f"bold={self._py_literal(bool(ann.bold))}",
                f"leader={self._py_literal(bool(ann.leader))}",
            ]
            if ann.leader_x is not None:
                args.append(f"leader_x={float(ann.leader_x)}")
            if ann.leader_y is not None:
                args.append(f"leader_y={float(ann.leader_y)}")
            return f"api.add_annotation({', '.join(args)})"
        if isinstance(command, RemoveAnnotationCommand):
            graph = command._graph
            index = getattr(command, "_index", None)
            if index is None:
                index = 0
            return (
                f"api.remove_annotation({self._py_literal(graph.name)}, {int(index)})"
            )
        if isinstance(command, AddReferenceLineCommand):
            layer = command._layer
            line = command._line
            graph = None
            panel = 1
            for candidate in project.graphs:
                for idx, candidate_layer in enumerate(candidate.layers):
                    if candidate_layer is layer:
                        graph = candidate
                        panel = idx + 1
                        break
                if graph is not None:
                    break
            if graph is None:
                return None
            return (
                f"api.add_reference_line({self._py_literal(graph.name)}, "
                f"{self._py_literal(line.orientation)}, {float(line.position)}, "
                f"label={self._py_literal(line.label)}, "
                f"color={self._py_literal(line.color)}, width={float(line.width)}, "
                f"line_style={self._py_literal(line.line_style)}, panel={panel})"
            )
        if isinstance(command, RemoveReferenceLineCommand):
            layer = command._layer
            index = getattr(command, "_index", None)
            if index is None:
                index = 0
            graph = None
            panel = 1
            for candidate in project.graphs:
                for idx, candidate_layer in enumerate(candidate.layers):
                    if candidate_layer is layer:
                        graph = candidate
                        panel = idx + 1
                        break
                if graph is not None:
                    break
            if graph is None:
                return None
            return (
                f"api.remove_reference_line({self._py_literal(graph.name)}, "
                f"{int(index)}, panel={panel})"
            )
        if isinstance(command, SetReferenceLineFieldsCommand):
            line = command._line
            graph = None
            panel = 1
            ref_index = 0
            for candidate in project.graphs:
                for lidx, candidate_layer in enumerate(candidate.layers):
                    for ridx, candidate_line in enumerate(candidate_layer.ref_lines):
                        if candidate_line is line:
                            graph = candidate
                            panel = lidx + 1
                            ref_index = ridx
                            break
                    if graph is not None:
                        break
                if graph is not None:
                    break
            if graph is None:
                return None
            fields = ", ".join(
                f"{key}={self._py_literal(value)}"
                for key, value in getattr(command, "_new", {}).items()
            )
            return (
                f"api.update_reference_line({self._py_literal(graph.name)}, "
                f"{ref_index}, panel={panel}" + (f", {fields}" if fields else "") + ")"
            )
        if isinstance(command, ApplyJournalPresetCommand):
            return (
                f"api.set_property({self._py_literal(command._graph.name)}, "
                f"'journal_preset', {self._py_literal(command._name)})"
            )
        if isinstance(command, SetAttributesCommand):
            target = command._target
            fields = dict(command._fields)
            label = getattr(command, "label", "Edit")
            from graphmatrix.core.model import (
                Annotation,
                Column,
                Graph,
                Layer,
                PlotSpec,
                ReferenceLine,
            )

            if isinstance(target, Graph):
                return (
                    f"api.set_attributes('graph', {self._py_literal(target.name)}, "
                    f"{self._py_literal(fields)}, label={self._py_literal(label)})"
                )
            if isinstance(target, Layer):
                for graph in project.graphs:
                    if target in graph.layers:
                        index = graph.layers.index(target)
                        return (
                            f"api.set_attributes('layer', "
                            f"[{self._py_literal(graph.name)}, {index}], "
                            f"{self._py_literal(fields)}, "
                            f"label={self._py_literal(label)})"
                        )
            if isinstance(target, PlotSpec):
                for graph in project.graphs:
                    for lidx, layer in enumerate(graph.layers):
                        if target in layer.plots:
                            pidx = layer.plots.index(target)
                            return (
                                f"api.set_attributes('plot', "
                                f"[{self._py_literal(graph.name)}, {lidx}, {pidx}], "
                                f"{self._py_literal(fields)}, "
                                f"label={self._py_literal(label)})"
                            )
            if isinstance(target, Annotation):
                for graph in project.graphs:
                    if target in graph.annotations:
                        index = graph.annotations.index(target)
                        return (
                            f"api.set_attributes('annotation', "
                            f"[{self._py_literal(graph.name)}, {index}], "
                            f"{self._py_literal(fields)}, "
                            f"label={self._py_literal(label)})"
                        )
            if isinstance(target, Column):
                for book in project.workbooks:
                    for sheet in book.sheets:
                        if target in sheet.columns:
                            return (
                                f"api.set_attributes('column', "
                                f"[{self._py_literal(self._source_of_sheet(sheet))}, "
                                f"{self._py_literal(target.name)}], "
                                f"{self._py_literal(fields)}, "
                                f"label={self._py_literal(label)})"
                            )
            if isinstance(target, ReferenceLine):
                for graph in project.graphs:
                    for lidx, layer in enumerate(graph.layers):
                        if target in layer.ref_lines:
                            ridx = layer.ref_lines.index(target)
                            return (
                                f"api.set_attributes('refline', "
                                f"[{self._py_literal(graph.name)}, {lidx}, {ridx}], "
                                f"{self._py_literal(fields)}, "
                                f"label={self._py_literal(label)})"
                            )
            return None
        if type(command).__name__ == "MacroCommand":
            parts = [
                self._command_to_script(child)
                for child in getattr(command, "_commands", [])
            ]
            if any(part is None for part in parts):
                return None
            return "\n".join(part for part in parts if part)
        if type(command).__name__ == "RenameCommand":
            target = getattr(command, "_target", None)
            if target is project:
                return None
        script = (
            command.to_script()
            if callable(getattr(command, "to_script", None))
            else None
        )
        return script

    # -- helpers -------------------------------------------------------------
    def _bump(self) -> int:
        self.revision += 1
        self.demo["revision"] = self.revision
        with contextlib.suppress(Exception):
            self.state.revision += 1
        self._autosave_if_enabled()
        return self.revision

    # -- scheduled request context ------------------------------------------
    @contextlib.contextmanager
    def task_context(self, cancel_event: threading.Event, progress_cb: Any):
        """Bind a worker task's cancellation/progress hooks to this thread."""
        previous_cancel = getattr(self._task_local, "cancel_event", None)
        previous_progress = getattr(self._task_local, "progress_cb", None)
        self._task_local.cancel_event = cancel_event
        self._task_local.progress_cb = progress_cb
        try:
            yield
        finally:
            if previous_cancel is None:
                with contextlib.suppress(AttributeError):
                    del self._task_local.cancel_event
            else:
                self._task_local.cancel_event = previous_cancel
            if previous_progress is None:
                with contextlib.suppress(AttributeError):
                    del self._task_local.progress_cb
            else:
                self._task_local.progress_cb = previous_progress

    def task_progress(self, stage: str, fraction: float, message: str = "") -> None:
        callback = getattr(self._task_local, "progress_cb", None)
        if callable(callback):
            with contextlib.suppress(Exception):
                callback(stage, float(fraction), str(message))

    def task_check_cancelled(self) -> None:
        event = getattr(self._task_local, "cancel_event", None)
        if event is not None and event.is_set():
            raise BridgeError("request cancelled", code=ERROR_CODES["cancelled"])

    def _analysis_check_cancelled(self) -> None:
        self.task_check_cancelled()
        if self._analysis_cancel.is_set():
            raise BridgeError("analysis cancelled", code=ERROR_CODES["cancelled"])

    # -- snapshot history / deltas ------------------------------------------
    def _remember_snapshot(self, snapshot: dict[str, Any]) -> None:
        revision = snapshot.get("revision")
        if not isinstance(revision, int):
            return
        with contextlib.suppress(Exception):
            self._snapshot_history[revision] = copy.deepcopy(snapshot)
            self._snapshot_history.move_to_end(revision)
            while len(self._snapshot_history) > self._snapshot_history_limit:
                self._snapshot_history.popitem(last=False)

    def snapshot_delta(self, params: dict[str, Any]) -> dict[str, Any]:
        """Return the sections changed since ``base_revision``.

        When the base snapshot is unavailable (older than the bounded history,
        or never delivered as a full snapshot) the response falls back to a
        full snapshot with ``full: true`` so a client can always recover.
        """
        from .services import snapshots

        raw = params.get(
            "base_revision", params.get("since_revision", params.get("since"))
        )
        current = self.snapshot_full()
        revision = int(current.get("revision", self.revision))
        if raw is None:
            return snapshots.full_delta(current, None)
        try:
            base = int(raw)
        except (TypeError, ValueError) as exc:
            raise BridgeError(
                f"invalid base_revision: {raw!r}", code=ERROR_CODES["invalid_params"]
            ) from exc
        if base == revision:
            return snapshots.unchanged_delta(revision, base)
        previous = self._snapshot_history.get(base)
        if previous is None or base > revision:
            return snapshots.full_delta(current, base)
        return snapshots.diff_delta(previous, current, base)

    # -- autosave / recovery -------------------------------------------------
    @staticmethod
    def _state_dir() -> Path:
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
        return base / "graphmatrix"

    def _recovery_paths(self, project_path: str | None = None) -> tuple[Path, Path]:
        raw = str(
            project_path
            if project_path is not None
            else (self.state.project_path or "")
        )
        key = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        folder = self._state_dir() / "autosave"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{key}.rsproj", folder / f"{key}.json"

    def _autosave_if_enabled(self) -> None:
        if not bool(self.prefs.get("autosave", True)):
            return
        if not bool(getattr(self.state, "dirty", False)):
            return
        path = self.state.project_path
        if not path:
            return
        now = time.monotonic()
        interval = max(0.1, float(self.prefs.get("autosave_interval_min", 1) or 1))
        # The preference is in minutes; use a bounded cadence for recovery
        # writes so a crash cannot lose more than a few seconds of work.
        cadence = min(self._autosave_interval, max(0.25, interval * 60.0))
        if now - self._last_autosave < cadence:
            return
        self._last_autosave = now
        with contextlib.suppress(Exception):
            recovery, meta_path = self._recovery_paths(path)
            self.state.project.save(recovery)
            meta = {
                "path": str(path),
                "revision": int(self.revision),
                "saved_at": time.time(),
                "name": self.state.project.name,
            }
            tmp = meta_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(meta), encoding="utf-8")
            os.replace(tmp, meta_path)

    def _clear_recovery(self, project_path: str | None = None) -> None:
        with contextlib.suppress(Exception):
            recovery, meta = self._recovery_paths(project_path)
            recovery.unlink(missing_ok=True)
            meta.unlink(missing_ok=True)

    def project_recovery_info(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.model import Project

        path = params.get("path") or self.state.project_path or ""
        if not path:
            return {"available": False, "backup_available": False}
        backup = Project.backup_path(path)
        recovery, meta_path = self._recovery_paths(str(path))
        meta: dict[str, Any] = {}
        meta_ok = False
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
                    meta_ok = True
            except (OSError, ValueError):
                meta = {}
        available = recovery.is_file()
        if not available:
            return {
                "available": False,
                "backup_available": backup.is_file(),
                "backup": str(backup),
            }
        saved_at = meta.get("saved_at", 0) if meta_ok else 0
        revision = meta.get("revision", 0) if meta_ok else 0
        if not saved_at:
            with contextlib.suppress(OSError):
                saved_at = recovery.stat().st_mtime
        return {
            "available": True,
            "path": meta.get("path", str(path)),
            "recovery_revision": revision,
            "saved_at": saved_at,
            "recovery": str(recovery),
            "meta_ok": meta_ok,
            "backup_available": backup.is_file(),
            "backup": str(backup),
        }

    def _adopt_recovered_state(self, state: Any, path: str) -> None:
        state.project_path = str(path)
        state.dirty = True
        self.state = state
        self.demo_mode = False
        self.last_analysis = None
        self.analysis_history.clear()
        self.analysis_selected_tool_snapshot = None
        self.analysis_form_snapshot = None
        self.analysis_toggles_snapshot = None
        self.live_state = {"running": False, "source": "", "rows": 0}
        self.ws_ui = self._default_ws_ui()
        self._install_command_recorder()
        self._bump()

    def project_recover_autosave(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.gpui.document import EditorState

        path = params.get("path") or self.state.project_path or ""
        recovery, meta_path = self._recovery_paths(str(path))
        if not recovery.is_file():
            raise BridgeError("no autosave recovery is available for this project")
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            with contextlib.suppress(OSError, ValueError):
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
        try:
            state = EditorState.open(recovery)
        except Exception as exc:
            raise BridgeError(f"cannot recover autosave: {exc}") from exc
        self._adopt_recovered_state(state, str(meta.get("path") or path))
        return {
            "revision": self.revision,
            "path": self.state.project_path,
            "recovered": True,
            "meta_ok": bool(meta),
            "snapshot": self.snapshot_full(),
        }

    def project_recover_backup(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.model import Project
        from graphmatrix.gpui.document import EditorState

        path = params.get("path") or self.state.project_path or ""
        if not path:
            raise BridgeError("project.recover_backup requires a project path")
        backup = Project.backup_path(path)
        if not backup.is_file():
            raise BridgeError(f"no backup found for {path}")
        try:
            state = EditorState.open(backup)
        except Exception as exc:
            raise BridgeError(f"cannot recover backup: {exc}") from exc
        self._adopt_recovered_state(state, str(path))
        return {
            "revision": self.revision,
            "path": self.state.project_path,
            "recovered": True,
            "source": "backup",
            "snapshot": self.snapshot_full(),
        }

    def _record_provenance(self, kind: str, text: str) -> None:
        self.provenance.append(
            {"kind": kind, "text": text, "time": time.strftime("%H:%M")}
        )
        if len(self.provenance) > 1000:
            del self.provenance[:-1000]

    def _graph(self, name: str | None = None) -> Any:
        """Resolve a graph name (or the active graph) or raise BridgeError."""
        if not name:
            graph = self.state.active_graph
            if graph is None:
                raise BridgeError("project has no active graph")
            return graph
        graph = self.state.project.graph(str(name))
        if graph is None:
            raise BridgeError(f"unknown graph: {name}")
        return graph

    def _sheet(self, source: str | None = None) -> Any:
        project = self.state.project
        if source:
            raw = str(source).strip()
            if " / " in raw:
                raw = raw.replace(" / ", "/")
            sheet = project.sheet(raw)
            if sheet is not None:
                return sheet
            for book in project.workbooks:
                sheet = book.sheet(raw)
                if sheet is not None:
                    return sheet
        if self.state.active_sheet:
            sheet = project.sheet(self.state.active_sheet)
            if sheet is not None:
                return sheet
        for book in project.workbooks:
            if book.sheets:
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
            self._remember_snapshot(snap)
            return snap
        snap = self._snapshot_from_state()
        self._remember_snapshot(snap)
        return snap

    def _snapshot_from_state(self) -> dict[str, Any]:
        import copy

        snap = copy.deepcopy(self.demo)
        project = self.state.project
        snap["revision"] = self.revision
        recents = self._recent_entries()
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
                    {
                        "book": book.name,
                        "name": s.name,
                        "rows": s.num_rows,
                        "cols": s.num_columns,
                    }
                    for book in project.workbooks
                    for s in book.sheets
                ],
                "recent": recents,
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
        try:
            from .services import v020 as _v020

            recipe_cards, active_recipe = _v020.recipes_snapshot(self)
        except Exception:  # noqa: BLE001 - recipes are additive
            recipe_cards, active_recipe = [], None
        analysis["recipes"] = recipe_cards
        analysis["active_recipe"] = active_recipe
        analysis["recipe_badge"] = (
            "Saved in project"
            if getattr(project, "recipes", None)
            else ("Built-in recipes" if recipe_cards else "No recipe")
        )
        if self.analysis_selected_tool_snapshot:
            analysis["selected_tool"] = dict(self.analysis_selected_tool_snapshot)
        analysis["selected_tool"] = analysis.get("selected_tool") or {
            "title": "Peak analysis",
            "subtitle": "Peaks · schema-driven setup",
            "badge": "PEAKS",
            "icon": "waves",
        }
        if self.analysis_form_snapshot is not None:
            analysis["form"] = [dict(item) for item in self.analysis_form_snapshot]
        if self.analysis_toggles_snapshot is not None:
            analysis["toggles"] = [
                dict(item) for item in self.analysis_toggles_snapshot
            ]
        # Keep the form in step with the active project's real columns.
        with contextlib.suppress(Exception):
            x_name, y_name = "X", "Y"
            sheet = self._sheet()
            if sheet.columns:
                x_col = next(
                    (c for c in sheet.columns if c.col_type.value == "X"),
                    sheet.columns[0],
                )
                y_col = next(
                    (
                        c
                        for c in sheet.columns
                        if c is not x_col and c.col_type.value == "Y"
                    ),
                    sheet.columns[1] if len(sheet.columns) > 1 else x_col,
                )
                x_name, y_name = x_col.name, y_col.name
            sheet_label = self._default_sheet_label()
            existing_form = analysis.get("form") or []
            new_form = []
            for item in existing_form:
                entry = dict(item)
                if entry.get("label") == "Sheet":
                    entry["value"] = sheet_label.replace("/", " / ")
                elif entry.get("label") == "X column":
                    entry["value"] = x_name
                elif entry.get("label") == "Y column":
                    entry["value"] = y_name
                new_form.append(entry)
            if new_form:
                analysis["form"] = new_form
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
                    "curve_selector": "",
                    "sheet_selector": self._default_sheet_label(),
                    "provenance": "",
                }
            )
        else:
            analysis["results"] = self._analysis_results_snapshot(
                self.last_analysis, analysis, analysis.get("results", {})
            )
        console = snap["console"]
        script_dir = self._script_dir()
        console["scripts"] = self._console_script_cards()
        console["history"] = list(self.console_history)
        console["transcript"] = list(self.console_transcript)
        console["suggestions"] = list(self.console_suggestions)
        console["input"] = str(self.console_input)
        console["cursor_line"] = int(self.console_cursor_line)
        console["cursor_col"] = int(self.console_cursor_col)
        console["script_folder"] = str(script_dir)
        console["script_files"] = (
            len(list(script_dir.glob("*.py"))) if script_dir.is_dir() else 0
        )
        console["last_run_ms"] = self.console_last_ms
        console["last_run_points"] = self.console_last_points
        console["macro_note"] = (
            f"Recording · {len(self.macro_buffer)} commands"
            if self.macro_recording
            else self.demo["console"].get("macro_note", "")
        )
        try:
            variables = self.console_variables({})["variables"]
        except Exception:  # noqa: BLE001
            variables = []
        console["session"] = {
            "interpreter": f"Python {platform.python_version()}",
            "namespace": "api, np",
            "project": project.name,
            "undo_step": (
                f"{self.state.commands.current_id} of "
                f"{len(self.state.commands.timeline) - 1}"
            ),
            "last_run": self.console_last_ms if self.console_last_ms != "–" else "–",
            "variables": variables,
            "recorder_state": "REC" if self.macro_recording else "IDLE",
            "connected": True,
        }
        snap["timeline"] = self._timeline_from_state(base=snap["timeline"])
        snap["export"]["save_to"] = self._default_export_path()
        return snap

    def _recent_entries(self) -> list[dict[str, Any]]:
        paths: list[str] = []
        config = Path.home() / ".config" / "graphmatrix" / "recent.json"
        with contextlib.suppress(Exception):
            raw = json.loads(config.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, str):
                        paths.append(item)
                    elif isinstance(item, dict):
                        p = item.get("path")
                        if p:
                            paths.append(str(p))
        current = self.state.project_path or ""
        if current and current not in paths:
            paths.insert(0, current)
        # Keep existing files plus the currently open project.
        paths = [p for p in paths if p == current or Path(p).expanduser().exists()]
        out = []
        seen = set()
        for p in paths[:8]:
            if p in seen:
                continue
            seen.add(p)
            out.append(
                {
                    "name": Path(p).stem or p,
                    "path": p,
                    "when": "Recent",
                    "open": bool(current and p == current),
                    "icon": "chart-spline",
                }
            )
        return out

    @staticmethod
    def _timeline_icon(label: str) -> str:
        low = label.lower()
        if any(k in low for k in ("graph", "plot", "figure", "annotat")):
            return "chart-spline"
        if any(
            k in low for k in ("cell", "column", "row", "sheet", "workbook", "edit")
        ):
            return "table-2"
        if any(k in low for k in ("analysis", "peak", "fit")):
            return "flask-conical"
        if any(k in low for k in ("console", "script")):
            return "square-terminal"
        return "activity"

    def _brushed_rows(self) -> list[int]:
        """1-based rows currently selected for linked brushing (may be empty)."""
        sel_state = getattr(self, "selection_state", None) or {}
        if sel_state.get("active"):
            # Prefer stable row IDs when the source sheet is available.
            try:
                src_sheet = self.state.project.sheet(sel_state.get("source", ""))
            except Exception:  # noqa: BLE001
                src_sheet = None
            if src_sheet is not None and sel_state.get("row_ids"):
                mapped = [
                    idx
                    for rid in sel_state.get("row_ids") or []
                    if (idx := src_sheet.row_index(int(rid))) is not None
                ]
                if mapped:
                    return [idx + 1 for idx in mapped]
            rows = [int(r) + 1 for r in (sel_state.get("rows") or []) if int(r) >= 0]
            if rows:
                return rows
        if not bool(self.ws_ui.get("linked", False)):
            return []
        try:
            sheet = self._sheet()
        except Exception:  # noqa: BLE001 - no worksheet available
            return []
        sel = self.ws_ui.get("selection") or {}
        try:
            start = int(sel.get("row_start", sel.get("active_row", 1)) or 1)
            end = int(sel.get("row_end", sel.get("active_row", start)) or start)
        except (TypeError, ValueError):
            return []
        if end < start:
            start, end = end, start
        lo = max(1, start)
        hi = min(int(sheet.num_rows), end)
        if hi < lo:
            return []
        return list(range(lo, hi + 1))

    def _timeline_from_state(self, base: dict[str, Any]) -> dict[str, Any]:
        from .services.timeline import build_timeline

        return build_timeline(self, base)

    @staticmethod
    def snapshot_current_title(node: Any) -> str:
        if node is None:
            return "No history yet"
        if getattr(node, "is_root", False):
            return "Start"
        return str(getattr(node, "label", "Step"))

    def _version_dtos(self) -> list[dict[str, Any]]:
        project = getattr(self.state, "project", None)
        raw = getattr(project, "versions", None) if project is not None else None
        source = raw if isinstance(raw, list) and raw else self.versions
        out = []
        for idx, item in enumerate(source):
            if not isinstance(item, dict):
                continue
            when = str(item.get("when") or "")
            if not when:
                created = str(item.get("created") or "")
                when = created.replace("T", " ")[:16] if created else "Saved"
                if "step" in item:
                    when = f"{when} · step {item.get('step')}"
            out.append(
                {
                    "name": str(item.get("name", f"v{idx}")),
                    "when": when,
                    "step": int(item.get("step", 0) or 0),
                    "current": bool(item.get("current", idx == 0))
                    if len(source) > 1
                    else True,
                }
            )
        return out

    def _analysis_results_snapshot(
        self, payload: dict[str, Any], analysis: dict[str, Any], base: dict[str, Any]
    ) -> dict[str, Any]:
        out = dict(base)
        title = str(payload.get("title", "Analysis"))
        kind = str(payload.get("kind", "result")).upper()
        summary = dict(payload.get("summary") or {})
        tables = dict(payload.get("tables") or {})
        curves = dict(payload.get("curves") or {})
        metrics = []
        for key, value in list(summary.items())[:4]:
            if isinstance(value, (int, float, np.number)):
                f = float(value)
                text = f"{f:.0f}" if f.is_integer() else f"{f:.3f}"
            else:
                text = str(value)
            metrics.append({"label": str(key).upper(), "value": text, "caption": ""})
        if not metrics:
            metrics = [
                {
                    "label": "STATUS",
                    "value": "OK",
                    "caption": "analysis complete",
                }
            ]
        table: list[Any] = []
        if tables:
            table = list(next(iter(tables.values())) or [])
        header: list[str] = []
        if table and isinstance(table[0], list):
            header = [str(v) for v in table[0]]
        indexed = bool(header) and header[0].strip() == "#"
        rows = []
        for i, row in enumerate(table[1:] if table else []):
            if not isinstance(row, list):
                continue
            if indexed:
                try:
                    n = int(float(row[0])) if row else i + 1
                except (TypeError, ValueError):
                    n = i + 1
                values = [str(v) for v in row[1:]]
            else:
                n = i + 1
                values = [str(v) for v in row]
            rows.append({"n": n, "values": values})
        if not header:
            header = ["#", "X", "Y", "Height"]
        curve_names = sorted(curves.keys())

        def pts(name: str) -> list[list[float]]:
            curve = curves.get(name) or {}
            xs = curve.get("x") or []
            ys = curve.get("y") or []
            return [
                [float(x), float(y)]
                for x, y in zip(xs, ys, strict=False)
                if x is not None and y is not None
            ]

        preferred = next(
            (name for name in curve_names if len(pts(name)) >= 2),
            curve_names[0] if curve_names else "",
        )
        preview_curve = pts(preferred) if preferred else []
        others = [name for name in curve_names if name != preferred]
        preview_fit = pts(others[0]) if others else list(preview_curve)
        peaks = []
        for row in rows:
            if len(row["values"]) >= 2:
                with contextlib.suppress(ValueError):
                    peaks.append([float(row["values"][0]), float(row["values"][1])])
        xs = [p[0] for p in preview_curve]
        ys = [p[1] for p in preview_curve]
        out.update(
            {
                "title": title,
                "badge": kind,
                "run_label": "RUN NOW",
                "subtitle": (
                    f"{len(rows)} results · "
                    f"{self._default_sheet_label()} · {len(preview_curve)} points"
                ),
                "metrics": metrics,
                "preview_title": f"{title} · {self._default_sheet_label()}",
                "preview_series_label": self._default_sheet_label(),
                "preview_fit_label": "Fit",
                "preview_x_label": "",
                "preview_x_max": max(xs) if xs else 1.0,
                "preview_y_min": min(ys) if ys else -1.0,
                "preview_y_max": max(ys) if ys else 1.0,
                "preview_curve": preview_curve,
                "preview_fit": preview_fit,
                "preview_peaks": peaks,
                "columns": header,
                "rows": rows,
                "selected_row": 0,
                "curve_selector": preferred,
                "sheet_selector": self._default_sheet_label(),
                "provenance": "Provenance log updated · just now",
            }
        )
        return out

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
        # Count actual populated values per column (ragged columns allowed).
        sheet_obj = None
        with contextlib.suppress(Exception):
            sheet_obj = self._sheet(
                f"{worksheet.get('book', 'Book1')}/{worksheet.get('sheet', 'Sheet1')}"
            )
        columns = []
        for idx, c in enumerate(worksheet.get("columns", [])):
            count = int(worksheet.get("total_rows", 0))
            if sheet_obj is not None and idx < len(sheet_obj.columns):
                col_obj = sheet_obj.columns[idx]
                try:
                    arr = col_obj.data
                    if arr.dtype.kind in "fiub":
                        count = int(np.isfinite(np.asarray(arr, dtype=float)).sum())
                    else:
                        count = int(sum(1 for v in arr if str(v).strip()))
                except Exception:  # noqa: BLE001
                    count = len(col_obj)
            columns.append(
                {
                    "letter": c["letter"],
                    "name": c["name"],
                    "role": c["role"],
                    "units": c["units"],
                    "values": str(count),
                    "source": "Formula column"
                    if c["has_formula"]
                    else "Worksheet data",
                    "is_formula": bool(c["has_formula"]),
                }
            )
        title = worksheet.get("sheet", "Sheet1")
        row_count = int(worksheet.get("total_rows", 0))
        col_count = len(columns)
        # Which graphs/layers reference the selected worksheet?
        used_by: list[dict[str, Any]] = []
        source_label = f"{worksheet.get('book', 'Book1')}/{title}"
        for graph in project.graphs:
            for layer in graph.layers:
                for spec in layer.plots:
                    if spec.source == source_label:
                        used_by.append(
                            {
                                "title": graph.name,
                                "subtitle": f"{spec.y} vs {spec.x}",
                                "icon": "chart-spline",
                                "tone": "accent",
                            }
                        )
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
            "recent": self._recent_entries(),
            "used_by": used_by,
            "selected_footer": (
                f"{title} · {row_count} rows · {col_count} columns"
                if title
                else "No object selected"
            ),
        }

    @staticmethod
    def _ordered_legend(
        plots: list[dict[str, Any]], graph_layout: dict[str, Any]
    ) -> list[dict[str, Any]]:
        legend = BridgeRuntime._unique_legend(plots)
        order = graph_layout.get("legend_order")
        if isinstance(order, list):
            positions = {str(name): idx for idx, name in enumerate(order)}
            legend.sort(
                key=lambda entry: positions.get(str(entry.get("name")), len(positions))
            )
        return legend

    @staticmethod
    def _unique_legend(plots: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[str, str]] = set()
        legend: list[dict[str, Any]] = []
        for p in plots:
            key = (str(p["legend"]), str(p["color"]))
            if key in seen:
                continue
            seen.add(key)
            legend.append(
                {
                    "name": p["legend"],
                    "color": p["color"],
                    "symbol": bool(p["symbol"]),
                }
            )
        return legend

    def _figure_from_state(
        self, base: dict[str, Any], graph_override: Any = None
    ) -> dict[str, Any]:
        from graphmatrix.core.bands import (
            band_baselines,
            layer_band_transform,
        )
        from graphmatrix.core.model import AxisScale
        from graphmatrix.core.plot_themes import series_color
        from graphmatrix.core.plotting import grid_xyz, resolve_plot

        from .services import v020 as _v020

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
                    "graph_type": "simple",
                    "layout_rows": 1,
                    "layout_cols": 1,
                    "panel_gap_x": 12.0,
                    "panel_gap_y": 12.0,
                    "y_delta": 0.0,
                    "stack_offset": 1.2,
                    "y_mode": "absolute",
                    "y_modes": [],
                    "panels": [],
                    "journal": "Default",
                    "plot_theme": "",
                    "view3d": {
                        "azimuth": -60.0,
                        "elevation": 30.0,
                        "zoom": 1.0,
                        "pan_x": 0.0,
                        "pan_y": 0.0,
                    },
                    "paper_label": "Light · 180 × 120 mm",
                    "width_mm": 180.0,
                    "height_mm": 120.0,
                    "dpi": 300,
                    "x_label": "X",
                    "y_label": "Y",
                    "y2_label": "",
                    "x_scale": "Linear",
                    "y_scale": "Linear",
                    "x_range": [0.0, 1.0],
                    "y_range": [0.0, 1.0],
                    "show_legend": False,
                    "show_grid": False,
                    "tick_direction": "out",
                    "axis_style": "l",
                    "axis_color": "",
                    "axis_width": 1.4,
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
                    "x_minor_tick_count": 4,
                    "y_minor_tick_count": 4,
                    "show_minor_ticks": True,
                    "show_x_axis": True,
                    "show_y_axis": True,
                    "layer_name": "Layer 1",
                    "layer_count": 1,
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
                    "annotations": [],
                    "drawings": [],
                    "selection": _v020.selection_payload(self),
                    "date_axis": _v020.date_axis_default(),
                    "insets": [],
                    "composition": _v020.composition_payload(self, None)
                    if False
                    else {
                        "template": "none",
                        "width_mm": 180.0,
                        "height_mm": 120.0,
                        "dpi": 300,
                        "snap_mm": 1.0,
                        "show_guides": True,
                        "clip_inset": True,
                        "panel_count": 0,
                        "inset_count": 0,
                    },
                    "show_panel_labels": False,
                    "hover": {**base.get("hover", {}), "active": False},
                }
            )
            return out
        out = dict(base)
        layers = list(graph.layers) or [graph.first_layer]
        layer = layers[0]
        graph_type = str(getattr(graph, "graph_type", "simple") or "simple")
        layout_rows = max(1, int(getattr(graph, "layout_rows", 1) or 1))
        layout_cols = max(1, int(getattr(graph, "layout_cols", 1) or 1))
        stack_line = graph_type == "stack-line"
        from graphmatrix.core.grid import PanelPlacement, resolve_grid

        try:
            eff_rows, eff_cols, grid_placements = resolve_grid(graph, strict=False)
            if graph_type == "grid":
                layout_rows, layout_cols = eff_rows, eff_cols
        except Exception:  # noqa: BLE001 - malformed legacy grid stays readable
            grid_placements = [PanelPlacement(0, 0, 1, 1) for _ in range(len(layers))]
        while len(grid_placements) < len(layers):
            grid_placements.append(PanelPlacement(0, 0, 1, 1))
        multi_panel = (graph_type == "grid" and layout_rows * layout_cols > 1) or (
            len(layers) > 1
            and layout_rows * layout_cols > 1
            and graph_type in ("stack", "x-twin")
        )
        y_delta = float(getattr(graph, "y_delta", 0.0) or 0.0)
        panel_gap_x = float(getattr(graph, "panel_gap_x", 12.0) or 0.0)
        panel_gap_y = float(getattr(graph, "panel_gap_y", 12.0) or 0.0)
        stack_offset = getattr(graph, "stack_offset", 1.2)
        stack_offset = 1.2 if stack_offset is None else float(stack_offset)
        y_modes = [
            str(getattr(plot_layer, "y_mode", "absolute") or "absolute")
            for plot_layer in layers
        ]
        brushed_rows = self._brushed_rows()
        active_source = ""
        sel_state = getattr(self, "selection_state", None) or {}
        if brushed_rows and sel_state.get("active"):
            active_source = str(sel_state.get("source", "") or "")
        elif brushed_rows:
            with contextlib.suppress(Exception):
                active_sheet = self._sheet()
                active_source = self.state.project.source_for(active_sheet)
        offset_panels = graph_type in ("stack", "x-twin")

        # Resolve every layer/plot first, then apply the same normalized-band
        # transforms the exporter uses so band locations agree with export.
        resolved_layers: list[list[tuple[Any, Any]]] = []
        for plot_layer in layers:
            resolved: list[tuple[Any, Any]] = []
            for spec in plot_layer.plots:
                data = resolve_plot(self.state.project, spec)
                if data is not None:
                    resolved.append((spec, data))
            resolved_layers.append(resolved)

        transforms: dict[int, Any] = {}
        err_factors: dict[int, float] = {}
        band_bases: dict[int, float] = {}
        if stack_line:
            heights: list[float] = []
            entries_tmp: dict[int, tuple[Any, float]] = {}
            for idx, (plot_layer, resolved) in enumerate(
                zip(layers, resolved_layers, strict=False)
            ):
                values = (
                    np.concatenate(
                        [np.asarray(data.y, dtype=float) for _spec, data in resolved]
                    )
                    if resolved
                    else np.array([], dtype=float)
                )
                transform, height, factor = layer_band_transform(
                    values,
                    mode=str(getattr(plot_layer, "y_mode", "absolute") or "absolute"),
                    log=AxisScale(plot_layer.y_scale) == AxisScale.LOG,
                )
                entries_tmp[idx] = (transform, factor)
                heights.append(height)
            pitch = stack_offset if stack_offset > 0 else 1.2
            for idx, base_y in enumerate(band_baselines(heights, pitch)):
                transforms[idx] = entries_tmp[idx][0]
                err_factors[idx] = entries_tmp[idx][1]
                band_bases[idx] = base_y
        else:
            for idx, (plot_layer, resolved) in enumerate(
                zip(layers, resolved_layers, strict=False)
            ):
                if (
                    str(getattr(plot_layer, "y_mode", "absolute") or "absolute")
                    != "normalized"
                ):
                    continue
                if AxisScale(plot_layer.y_scale) == AxisScale.LOG:
                    continue
                values = (
                    np.concatenate(
                        [np.asarray(data.y, dtype=float) for _spec, data in resolved]
                    )
                    if resolved
                    else np.array([], dtype=float)
                )
                transform, _height, factor = layer_band_transform(
                    values, mode="normalized", log=False
                )
                transforms[idx] = transform
                err_factors[idx] = factor

        plots: list[dict[str, Any]] = []
        layer_data: list[dict[str, Any]] = []
        style_labels = {
            "line": "Line",
            "scatter": "Scatter",
            "line+symbol": "Line + symbols",
            "bar": "Bar",
            "area": "Area",
            "step": "Step",
            "errorbar": "Errorbar",
            "color-mapped scatter": "Color scatter",
            "heatmap": "Heatmap",
            "contour": "Contour",
            "3d scatter": "3D scatter",
            "3d surface": "3D surface",
            "box": "Box",
            "violin": "Violin",
        }
        marker_styles = {
            "scatter",
            "line+symbol",
            "errorbar",
            "color-mapped scatter",
            "3d scatter",
        }
        z_styles = {
            "color-mapped scatter",
            "heatmap",
            "contour",
            "3d scatter",
            "3d surface",
        }

        def _decimated(arr: Any, mask: Any, step: int) -> list[float]:
            if arr is None:
                return []
            vals = np.asarray(arr, dtype=float)[mask][::step]
            return [float(v) if np.isfinite(v) else 0.0 for v in vals]

        def _spec_plot_fields(spec: Any) -> dict[str, Any]:
            return {
                "group": str(getattr(spec, "group", "") or ""),
                "show_points": bool(getattr(spec, "show_points", True)),
                "show_n": bool(getattr(spec, "show_n", True)),
                "show_outliers": bool(getattr(spec, "show_outliers", False)),
                "whisker": float(getattr(spec, "whisker", 1.5) or 1.5),
                "missing_groups": str(
                    getattr(spec, "missing_groups", "omit_report") or "omit_report"
                ),
                "stats_test": str(
                    getattr(spec, "stats_test", "welch_holm") or "welch_holm"
                ),
                "significance": bool(getattr(spec, "significance", True)),
                "show_stats_table": bool(getattr(spec, "show_stats_table", False)),
                "box_opacity": float(getattr(spec, "box_opacity", 0.22) or 0.22),
                "palette": str(
                    getattr(spec, "palette", "colorblind-8") or "colorblind-8"
                ),
                "interpolation": str(getattr(spec, "interpolation", "none") or "none"),
                "origin": str(getattr(spec, "origin", "lower") or "lower"),
                "equal_aspect": bool(getattr(spec, "equal_aspect", True)),
                "show_colorbar": bool(getattr(spec, "show_colorbar", True)),
                "mask_hatch": bool(getattr(spec, "mask_hatch", True)),
                "fit_surface": bool(getattr(spec, "fit_surface", False)),
                "fit_model": str(getattr(spec, "fit_model", "") or ""),
                "show_ci": bool(getattr(spec, "show_ci", False)),
                "residual_colors": bool(getattr(spec, "residual_colors", False)),
                "surface_opacity": float(
                    getattr(spec, "surface_opacity", 0.85) or 0.85
                ),
            }

        def _fit_meta_payload(spec: Any, data: Any) -> dict[str, Any] | None:
            fit = getattr(data, "fit_surface", None)
            if not isinstance(fit, dict):
                return None
            fx = [float(v) for v in np.asarray(fit.get("x", []), dtype=float).ravel()]
            fy = [float(v) for v in np.asarray(fit.get("y", []), dtype=float).ravel()]

            def _flat(values: Any) -> list[float | None]:
                arr = np.asarray(values, dtype=float).ravel()
                return [_v020._json_number(v) for v in arr]

            residuals = [
                float(v)
                for v in np.asarray(fit.get("residuals", []), dtype=float).ravel()
            ]
            summary = fit.get("summary") or {}
            return {
                "model": str(
                    fit.get("model")
                    or getattr(spec, "fit_model", "")
                    or "Gaussian + plane"
                ),
                "r2": float(
                    fit.get(
                        "r2",
                        fit.get("r_squared", summary.get("R²", 0.0)),
                    )
                    or 0.0
                ),
                "rmse": float(fit.get("rmse", summary.get("RMSE", 0.0)) or 0.0),
                "ci": float(fit.get("ci", summary.get("CI95", 0.0)) or 0.0),
                "n": int(fit.get("n", len(residuals)) or len(residuals)),
                "fit_grid": {"x": fx, "y": fy, "z": _flat(fit.get("z_fit", []))},
                "ci_grid": {"x": fx, "y": fy, "z": _flat(fit.get("z_ci", []))},
                "residual_colors": residuals,
                "residual_signs": [
                    float(v)
                    for v in np.asarray(
                        fit.get("residual_signs", []), dtype=float
                    ).ravel()
                ],
            }

        def _plot_payload(
            *,
            spec: Any,
            plot_layer: Any,
            data: Any,
            style: str,
            color: str,
            symbol: str,
            y_axis: str,
            panel_index: int,
            points: list[list[float]],
            brushed_points: list[list[float]],
            grid_payload: dict[str, Any] | None,
            z_out: list[float],
            yerr_out: list[float],
            xerr_out: list[float],
            count_label: str,
        ) -> dict[str, Any]:
            grid_core = None
            grid_siblings: dict[str, Any] = {
                "masked_count": 0,
                "x_label": "",
                "y_label": "",
                "z_label": str(
                    getattr(plot_layer, "z_label", "")
                    or getattr(data, "z_label", "")
                    or "Value"
                ),
                "metadata_rows": [],
            }
            if isinstance(grid_payload, dict):
                grid_core = {
                    "x": grid_payload.get("x", []),
                    "y": grid_payload.get("y", []),
                    "z": grid_payload.get("z", []),
                }
                grid_siblings = {
                    "masked_count": int(grid_payload.get("masked_count", 0) or 0),
                    "x_label": str(grid_payload.get("x_label", "") or ""),
                    "y_label": str(grid_payload.get("y_label", "") or ""),
                    "z_label": str(
                        grid_payload.get("z_label", "") or grid_siblings["z_label"]
                    ),
                    "metadata_rows": list(grid_payload.get("metadata_rows", []) or []),
                }
            payload = {
                "name": spec.legend or spec.y,
                "style": (style_labels.get(style, style) + f" · {count_label}"),
                "style_kind": style,
                "legend": spec.legend or spec.y,
                "color": color,
                "symbol": symbol,
                "y_axis": y_axis,
                "cmap": str(getattr(spec, "cmap", "viridis") or "viridis"),
                "z_label": grid_siblings["z_label"],
                "z": z_out,
                "yerr": yerr_out,
                "xerr": xerr_out,
                "grid": grid_core,
                "line_width": float(getattr(spec, "line_width", 2.0) or 2.0),
                "symbol_size": float(getattr(spec, "symbol_size", 7.0) or 7.0),
                "line_style": str(getattr(spec, "line_style", "solid") or "solid"),
                "hidden": bool(getattr(spec, "hidden", False)),
                "fill": bool(getattr(spec, "fill", False)),
                "fill_opacity": float(getattr(spec, "fill_opacity", 0.15)),
                "bar_width": getattr(spec, "bar_width", None),
                "bar_offset": float(getattr(spec, "bar_offset", 0.0) or 0.0),
                "edge_color": str(getattr(spec, "edge_color", "") or ""),
                "edge_width": float(getattr(spec, "edge_width", 0.0) or 0.0),
                "hatch": str(getattr(spec, "hatch", "") or ""),
                "panel": panel_index,
                "points": points,
                "brushed_points": brushed_points,
                "grouped": _v020.json_safe(getattr(data, "grouped", None)),
                "fit_meta": _fit_meta_payload(spec, data),
                **grid_siblings,
                **_spec_plot_fields(spec),
            }
            return payload

        for panel_index, (plot_layer, resolved) in enumerate(
            zip(layers, resolved_layers, strict=False)
        ):
            layer_x: list[float] = []
            layer_left_y: list[float] = []
            layer_right_y: list[float] = []
            x_fallback = ""
            y_fallback = ""
            transform = transforms.get(panel_index)
            err_factor = err_factors.get(panel_index, 1.0)
            offset = panel_index * y_delta if offset_panels else 0.0
            base_y = band_bases.get(panel_index, 0.0)
            for plot_index, (spec, data) in enumerate(resolved):
                grid_obj = getattr(data, "grid", None)
                if grid_obj is not None:
                    style = str(getattr(spec.style, "value", spec.style))
                    explicit_color = str(spec.color or "").lstrip("#").upper()
                    default_index = (panel_index if stack_line else 0) + plot_index
                    fallback_color = series_color(default_index).lstrip("#").upper()
                    color = explicit_color or fallback_color
                    gx = np.asarray(grid_obj.x, dtype=float).ravel()
                    gy = np.asarray(grid_obj.y, dtype=float).ravel()
                    if not x_fallback:
                        x_fallback = str(getattr(data, "x_label", "") or "")
                    if not y_fallback:
                        y_fallback = str(getattr(data, "y_label", "") or "")
                    if gx.size:
                        layer_x.extend(gx.tolist())
                    if gy.size:
                        layer_left_y.extend(gy.tolist())
                    grid_payload = _v020._grid_dict(grid_obj)
                    plot_payload = _plot_payload(
                        spec=spec,
                        plot_layer=plot_layer,
                        data=data,
                        style=style,
                        color=color,
                        symbol="",
                        y_axis=(
                            "right"
                            if str(getattr(spec, "y_axis", "left") or "left") == "right"
                            and not stack_line
                            else "left"
                        ),
                        panel_index=panel_index,
                        points=[],
                        brushed_points=[],
                        grid_payload=grid_payload,
                        z_out=[],
                        yerr_out=[],
                        xerr_out=[],
                        count_label=f"{gy.size} × {gx.size}",
                    )
                    plots.append(plot_payload)
                    continue
                raw_x = np.asarray(data.x, dtype=float).ravel()
                raw_y = np.asarray(data.y, dtype=float).ravel()
                n = min(raw_x.size, raw_y.size)
                raw_x, raw_y = raw_x[:n], raw_y[:n]
                if n == 0:
                    continue
                y_drawn = np.asarray(
                    transform(raw_y) if transform is not None else raw_y,
                    dtype=float,
                )
                if offset or base_y:
                    y_drawn = y_drawn + offset + base_y
                yerr_arr = (
                    np.asarray(data.yerr, dtype=float).ravel()[:n] * err_factor
                    if data.yerr is not None
                    else None
                )
                xerr_arr = (
                    np.asarray(data.xerr, dtype=float).ravel()[:n]
                    if data.xerr is not None
                    else None
                )
                z_arr = (
                    np.asarray(data.z, dtype=float).ravel()[:n]
                    if data.z is not None
                    else None
                )
                mask = np.isfinite(raw_x) & np.isfinite(y_drawn)
                xs = raw_x[mask]
                ys = y_drawn[mask]
                if xs.size == 0:
                    continue
                plot_brushed_points: list[list[float]] = []
                if brushed_rows and active_source and spec.source == active_source:
                    for row_number in brushed_rows:
                        idx = int(row_number) - 1
                        if 0 <= idx < n and bool(mask[idx]):
                            plot_brushed_points.append(
                                [float(raw_x[idx]), float(y_drawn[idx])]
                            )
                if not x_fallback:
                    x_fallback = str(getattr(data, "x_label", "") or "")
                if not y_fallback:
                    y_fallback = str(getattr(data, "y_label", "") or "")
                style = str(getattr(spec.style, "value", spec.style))
                if style not in style_labels:
                    style = str(getattr(spec.style, "value", spec.style) or "line")
                explicit_color = str(spec.color or "").lstrip("#").upper()
                default_index = (panel_index if stack_line else 0) + plot_index
                fallback_color = series_color(default_index).lstrip("#").upper()
                color = explicit_color or fallback_color
                raw_symbol = str(getattr(spec, "symbol", "") or "").strip()
                if style in marker_styles:
                    effective_symbol = (
                        "none"
                        if raw_symbol.lower() in ("", "none", " ")
                        else raw_symbol
                    )
                else:
                    effective_symbol = ""
                y_axis = (
                    "right"
                    if str(getattr(spec, "y_axis", "left") or "left") == "right"
                    and not stack_line
                    else "left"
                )
                if y_axis == "right":
                    layer_right_y.extend(ys.tolist())
                else:
                    layer_left_y.extend(ys.tolist())
                layer_x.extend(xs.tolist())

                step = max(1, xs.size // 2400)
                grid_payload = None
                if style in z_styles and z_arr is not None:
                    zmask = mask & np.isfinite(z_arr)
                    if zmask.any():
                        gx_vals = raw_x[zmask]
                        gy_vals = y_drawn[zmask]
                        gz_vals = z_arr[zmask]
                        try:
                            gx, gy, grid = grid_xyz(
                                gx_vals, gy_vals, gz_vals, nx=80, ny=80
                            )
                            flat: list[float | None] = []
                            for value in np.asarray(grid, dtype=float).ravel():
                                flat.append(
                                    float(value) if np.isfinite(value) else None
                                )
                            grid_payload = {
                                "x": [float(v) for v in gx],
                                "y": [float(v) for v in gy],
                                "z": flat,
                            }
                        except Exception:  # noqa: BLE001 - grid is a preview aid
                            grid_payload = None

                yerr_out = _decimated(yerr_arr, mask, step)
                xerr_out = _decimated(xerr_arr, mask, step)
                z_out = _decimated(z_arr, mask, step) if style in z_styles else []
                plot_payload = _plot_payload(
                    spec=spec,
                    plot_layer=plot_layer,
                    data=data,
                    style=style,
                    color=color,
                    symbol=effective_symbol,
                    y_axis=y_axis,
                    panel_index=panel_index,
                    points=[
                        [float(x), float(y)]
                        for x, y in zip(xs[::step], ys[::step], strict=False)
                    ],
                    brushed_points=plot_brushed_points,
                    grid_payload=grid_payload,
                    z_out=z_out,
                    yerr_out=yerr_out,
                    xerr_out=xerr_out,
                    count_label=f"{xs.size} pts",
                )
                plots.append(plot_payload)
            layer_data.append(
                {
                    "layer": plot_layer,
                    "x": layer_x,
                    "left_y": layer_left_y,
                    "right_y": layer_right_y,
                    "x_label": str(plot_layer.x_label or x_fallback),
                    "y_label": (
                        ""
                        if stack_line
                        else (
                            ""
                            if graph_type == "x-twin" and panel_index > 0
                            else str(plot_layer.y_label or y_fallback)
                        )
                    ),
                }
            )

        def _padded_range(
            values: list[float],
            fallback: tuple[float, float],
            *,
            pad_y: float = 0.08,
            pad_edges: tuple[float, float] | None = None,
        ) -> list[float]:
            if not values:
                return [float(fallback[0]), float(fallback[1])]
            lo = float(np.min(values))
            hi = float(np.max(values))
            if hi <= lo:
                hi = lo + 1.0
            if pad_y:
                pad = (hi - lo) * pad_y
                lo, hi = lo - pad, hi + pad
            if pad_edges is not None:
                span = hi - lo
                if pad_edges[0]:
                    lo -= span * 0.02
                if pad_edges[1]:
                    hi += span * 0.02
            return [lo, hi]

        all_x_vals = [v for entry in layer_data for v in entry["x"]]
        if multi_panel:
            # Each panel gets its own ranges below.
            x_min, x_max = 0.0, 1.0
            y_min, y_max = -1.0, 1.0
        else:
            left_vals = [v for entry in layer_data for v in entry["left_y"]]
            right_vals = [v for entry in layer_data for v in entry["right_y"]]
            x_range = _padded_range(
                all_x_vals,
                (0.0, 1.0),
                pad_y=0.0,
                pad_edges=(
                    layer.x_min is None,
                    layer.x_max is None,
                ),
            )
            # Explicit layer limits override auto range for the single panel.
            if layer.x_min is not None:
                x_range[0] = float(layer.x_min)
            if layer.x_max is not None:
                x_range[1] = float(layer.x_max)
            y_range = _padded_range(left_vals, (-1.0, 1.0), pad_y=0.08)
            if layer.y_min is not None:
                y_range[0] = float(layer.y_min)
            if layer.y_max is not None:
                y_range[1] = float(layer.y_max)
            x_min, x_max = x_range
            y_min, y_max = y_range
            left_global = [x_min, x_max, y_min, y_max]
            y2_range_global = _padded_range(right_vals, (y_min, y_max), pad_y=0.08)
        y2_range_global = locals().get("y2_range_global") or [y_min, y_max]

        # Shared Y range for an X-Twin layout.
        if graph_type == "x-twin" and multi_panel:
            twin_vals = [v for entry in layer_data for v in entry["left_y"]]
            shared_y = _padded_range(twin_vals, (-1.0, 1.0), pad_y=0.08)
        else:
            shared_y = None

        def _layer_range(
            entry: dict[str, Any],
            panel_index: int,
        ) -> tuple[list[float], list[float], list[float]]:
            lx = entry["x"]
            ly = entry["left_y"]
            ry = entry["right_y"]
            plot_layer = entry["layer"]
            if multi_panel:
                rx = _padded_range(
                    lx,
                    (0.0, 1.0),
                    pad_y=0.0,
                    pad_edges=(plot_layer.x_min is None, plot_layer.x_max is None),
                )
                if plot_layer.x_min is not None:
                    rx[0] = float(plot_layer.x_min)
                if plot_layer.x_max is not None:
                    rx[1] = float(plot_layer.x_max)
                ry_range = _padded_range(ly, (-1.0, 1.0), pad_y=0.08)
                if plot_layer.y_min is not None:
                    ry_range[0] = float(plot_layer.y_min)
                if plot_layer.y_max is not None:
                    ry_range[1] = float(plot_layer.y_max)
                if graph_type == "stack" and (
                    plot_layer.x_min is None and plot_layer.x_max is None
                ):
                    # Stack shares the global X range unless a panel explicitly
                    # pins its own limits.
                    rx = _padded_range(
                        all_x_vals,
                        (0.0, 1.0),
                        pad_y=0.0,
                        pad_edges=(True, True),
                    )
                if graph_type == "x-twin" and shared_y is not None:
                    ry_range = list(shared_y)
                right_range = _padded_range(ry, ry_range, pad_y=0.08)
                return rx, ry_range, right_range
            # Single visual panel: every layer is overlaid in one panel.
            if not lx and not ly:
                return [x_min, x_max], [y_min, y_max], y2_range_global
            return (
                _padded_range(
                    all_x_vals,
                    (0.0, 1.0),
                    pad_y=0.0,
                    pad_edges=(True, True),
                ),
                [y_min, y_max],
                y2_range_global,
            )

        panels_payload: list[dict[str, Any]] = []
        for panel_index, entry in enumerate(layer_data):
            plot_layer = entry["layer"]
            rx, ry, y2r = _layer_range(entry, panel_index)
            has_y2 = bool(entry["right_y"])
            placement = (
                grid_placements[panel_index]
                if panel_index < len(grid_placements)
                else PanelPlacement(0, 0, 1, 1)
            )
            layer_show_x = bool(getattr(plot_layer, "show_x_axis", True))
            if multi_panel:
                if graph_type == "stack":
                    show_x_axis = layer_show_x and (panel_index == len(layer_data) - 1)
                else:
                    show_x_axis = layer_show_x
            else:
                show_x_axis = layer_show_x
            panels_payload.append(
                {
                    "name": plot_layer.name,
                    "title": str(getattr(plot_layer, "title", "") or ""),
                    "subtitle": str(getattr(plot_layer, "subtitle", "") or ""),
                    "panel_label": chr(65 + panel_index)
                    if panel_index < 26
                    else str(panel_index + 1),
                    "x_datetime": False,
                    "x_timezone": str(getattr(plot_layer, "x_timezone", "") or ""),
                    "x_date_format": str(
                        getattr(plot_layer, "x_date_format", "") or ""
                    ),
                    "x_tick_locator": str(
                        getattr(plot_layer, "x_tick_locator", "auto") or "auto"
                    ),
                    "missing_date_policy": str(
                        getattr(plot_layer, "missing_date_policy", "skip_report")
                        or "skip_report"
                    ),
                    "grid_row": int(placement.row),
                    "grid_col": int(placement.col),
                    "row_span": int(placement.row_span),
                    "col_span": int(placement.col_span),
                    "x_tick_labels": list(
                        getattr(plot_layer, "x_tick_labels", []) or []
                    ),
                    "y_tick_labels": list(
                        getattr(plot_layer, "y_tick_labels", []) or []
                    ),
                    "x_tick_positions": [
                        float(v)
                        for v in (getattr(plot_layer, "x_tick_positions", []) or [])
                    ],
                    "y_tick_positions": [
                        float(v)
                        for v in (getattr(plot_layer, "y_tick_positions", []) or [])
                    ],
                    "legend_cols": max(
                        1, int(getattr(plot_layer, "legend_cols", 1) or 1)
                    ),
                    "legend_anchor": str(
                        getattr(plot_layer, "legend_anchor", "auto") or "auto"
                    ),
                    "legend_x": getattr(plot_layer, "legend_x", None),
                    "legend_y": getattr(plot_layer, "legend_y", None),
                    "x_label": entry["x_label"],
                    "y_label": entry["y_label"],
                    "y2_label": str(getattr(plot_layer, "y2_label", "") or ""),
                    "x_scale": AxisScale(plot_layer.x_scale).value.capitalize(),
                    "y_scale": AxisScale(plot_layer.y_scale).value.capitalize(),
                    "y2_scale": AxisScale(plot_layer.y_scale).value.capitalize(),
                    "y_mode": str(
                        getattr(plot_layer, "y_mode", "absolute") or "absolute"
                    ),
                    "x_range": rx,
                    "y_range": ry,
                    "y2_range": y2r,
                    "has_y2": has_y2,
                    "show_y_axis": bool(plot_layer.show_y_axis),
                    "show_x_axis": show_x_axis,
                    "show_legend": bool(plot_layer.show_legend),
                    "tick_direction": str(
                        getattr(plot_layer, "tick_direction", "out") or "out"
                    ),
                    "axis_style": str(getattr(plot_layer, "axis_style", "l") or "l"),
                    "axis_color": str(
                        getattr(plot_layer, "axis_color", "") or ""
                    ).lstrip("#"),
                    "axis_width": float(getattr(plot_layer, "axis_width", 1.4) or 1.4),
                    "show_minor_ticks": bool(plot_layer.minor_ticks),
                    "reflines": [
                        {
                            "axis": "h" if rl.orientation == "h" else "v",
                            "value": float(rl.position),
                            "label": rl.label,
                            "color": str(getattr(rl, "color", "") or ""),
                            "width": float(getattr(rl, "width", 1.5) or 1.5),
                            "line_style": str(
                                getattr(rl, "line_style", "dash") or "dash"
                            ),
                        }
                        for rl in plot_layer.ref_lines
                    ],
                }
            )
        # Date/time axis payload (first date-aware layer) + panel tick injection.
        date_axis = _v020.date_axis_payload(self, graph)
        if panels_payload:
            for pidx, panel_dto in enumerate(panels_payload):
                layer_i = layers[min(pidx, len(layers) - 1)]
                has_date = False
                for spec_i in layer_i.plots:
                    try:
                        sh = self.state.project.sheet(spec_i.source)
                        c = sh.column(spec_i.x) if sh is not None else None
                    except Exception:  # noqa: BLE001
                        c = None
                    if c is not None and (
                        str(getattr(c.col_type, "value", c.col_type)) == "Date"
                        or getattr(c.data.dtype, "kind", "") == "M"
                    ):
                        has_date = True
                        break
                panel_dto["x_datetime"] = bool(has_date)
                if has_date and date_axis.get("active"):
                    if not panel_dto.get("x_timezone"):
                        panel_dto["x_timezone"] = str(
                            date_axis.get("timezone", "") or ""
                        )
                    if not panel_dto.get("x_tick_labels") and date_axis.get(
                        "tick_positions"
                    ):
                        panel_dto["x_tick_positions"] = [
                            float(v) for v in date_axis.get("tick_positions", [])
                        ]
                        panel_dto["x_tick_labels"] = [
                            str(v) for v in date_axis.get("tick_labels", [])
                        ]
        top_x_range = panels_payload[0]["x_range"] if multi_panel else [x_min, x_max]
        top_y_range = panels_payload[0]["y_range"] if multi_panel else [y_min, y_max]
        if multi_panel and panels_payload:
            x_min, x_max = top_x_range
            y_min, y_max = top_y_range
        graph_layout = getattr(graph, "layout", None)
        if not isinstance(graph_layout, dict):
            graph_layout = {}

        def _axis_override(key: str, fallback: Any) -> Any:
            if key in graph_layout:
                return graph_layout[key]
            return fallback

        if "x_min" in graph_layout and "x_max" in graph_layout:
            top_x_range = [
                float(graph_layout["x_min"]),
                float(graph_layout["x_max"]),
            ]
        if "y_min" in graph_layout and "y_max" in graph_layout:
            top_y_range = [
                float(graph_layout["y_min"]),
                float(graph_layout["y_max"]),
            ]
        if date_axis.get("active"):
            with contextlib.suppress(Exception):
                from datetime import datetime, timedelta
                from datetime import time as dt_time

                from graphmatrix.core import dates as _dates

                # Keep auto date ranges on calendar-day boundaries so the
                # inspector shows real dates rather than a 2% padded prior day.
                explicit_x = (
                    layer.x_min is not None
                    or layer.x_max is not None
                    or "x_min" in graph_layout
                    or "x_max" in graph_layout
                )
                if not explicit_x and date_axis.get("epoch_range"):
                    _tz_obj = _dates.resolve_timezone(date_axis.get("timezone") or None)
                    _lo, _hi = [float(v) for v in date_axis["epoch_range"][:2]]
                    _start_dt = _dates.epoch_to_wall_clock(_lo, _tz_obj)
                    _end_dt = _dates.epoch_to_wall_clock(_hi, _tz_obj)
                    _start = datetime.combine(
                        _start_dt.date(), dt_time.min, tzinfo=_tz_obj
                    ).timestamp()
                    _end = datetime.combine(
                        _end_dt.date(), dt_time.min, tzinfo=_tz_obj
                    ).timestamp()
                    if _end_dt.time() != dt_time.min:
                        _end = (
                            datetime.combine(
                                _end_dt.date(), dt_time.min, tzinfo=_tz_obj
                            )
                            + timedelta(days=1)
                        ).timestamp()
                    if _end <= _start:
                        _end = (
                            datetime.fromtimestamp(_start, _tz_obj) + timedelta(days=1)
                        ).timestamp()
                    top_x_range = [float(_start), float(_end)]
                    if panels_payload:
                        panels_payload[0]["x_range"] = list(top_x_range)
                _fmt = str(
                    date_axis.get("format", "")
                    or self.prefs.get("date_format", "DD-MM-YYYY")
                    or ""
                )
                _tz = str(date_axis.get("timezone", "") or "") or None
                _loc = str(date_axis.get("locale", "") or "")
                _locator = str(date_axis.get("locator", "auto") or "auto")
                date_axis["format"] = _fmt
                date_axis["range_min"] = float(top_x_range[0])
                date_axis["range_max"] = float(top_x_range[1])
                date_axis["range_min_text"] = _dates.format_epoch(
                    top_x_range[0],
                    timezone=_tz,
                    date_format=_fmt,
                    locale=_loc,
                    locator=_locator,
                )
                date_axis["range_max_text"] = _dates.format_epoch(
                    top_x_range[1],
                    timezone=_tz,
                    date_format=_fmt,
                    locale=_loc,
                    locator=_locator,
                )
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
        composition_meta = getattr(graph, "composition", None)
        if not isinstance(composition_meta, dict):
            composition_meta = {}
        width_mm = float(
            graph_layout.get("width_mm", composition_meta.get("width_mm", size_w))
        )
        height_mm = float(
            graph_layout.get("height_mm", composition_meta.get("height_mm", size_h))
        )
        dpi = int(
            graph_layout.get(
                "dpi", composition_meta.get("dpi", 600 if journal_name else 300)
            )
        )
        title = str(
            graph_layout.get(
                "title_override", graph.title if graph.title is not None else ""
            )
        )
        subtitle = str(
            graph_layout.get("subtitle", getattr(graph, "subtitle", "") or "") or ""
        )
        first_x_label = layer_data[0]["x_label"] if layer_data else layer.x_label
        first_y_label = layer_data[0]["y_label"] if layer_data else layer.y_label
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
                "plot_theme": str(getattr(graph, "plot_theme", "") or ""),
                "view3d": {
                    "azimuth": float(
                        (graph_layout.get("view3d") or {}).get("azimuth", -60.0)
                    )
                    if isinstance(graph_layout.get("view3d"), dict)
                    else -60.0,
                    "elevation": float(
                        (graph_layout.get("view3d") or {}).get("elevation", 30.0)
                    )
                    if isinstance(graph_layout.get("view3d"), dict)
                    else 30.0,
                    "zoom": float((graph_layout.get("view3d") or {}).get("zoom", 1.0))
                    if isinstance(graph_layout.get("view3d"), dict)
                    else 1.0,
                    "pan_x": float((graph_layout.get("view3d") or {}).get("pan_x", 0.0))
                    if isinstance(graph_layout.get("view3d"), dict)
                    else 0.0,
                    "pan_y": float((graph_layout.get("view3d") or {}).get("pan_y", 0.0))
                    if isinstance(graph_layout.get("view3d"), dict)
                    else 0.0,
                },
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
                "graph_type": graph_type,
                "layout_rows": layout_rows,
                "layout_cols": layout_cols,
                "panel_gap_x": panel_gap_x,
                "panel_gap_y": panel_gap_y,
                "y_delta": y_delta,
                "stack_offset": stack_offset,
                "y_mode": y_modes[0] if y_modes else "absolute",
                "y_modes": y_modes,
                "panels": panels_payload,
                "x_label": str(_axis_override("x_label", first_x_label)),
                "y_label": str(
                    _axis_override("y_label", "" if stack_line else first_y_label)
                ),
                "y2_label": str(getattr(layer, "y2_label", "") or ""),
                "x_scale": AxisScale(
                    str(_axis_override("x_scale", layer.x_scale)).lower()
                ).value.capitalize(),
                "y_scale": AxisScale(
                    str(_axis_override("y_scale", layer.y_scale)).lower()
                ).value.capitalize(),
                "x_range": top_x_range,
                "y_range": top_y_range,
                "show_legend": bool(_axis_override("show_legend", layer.show_legend)),
                "show_grid": bool(graph.show_grid),
                "tick_direction": str(
                    _axis_override(
                        "tick_direction",
                        getattr(layer, "tick_direction", "out") or "out",
                    )
                ),
                "axis_style": str(
                    _axis_override(
                        "axis_style", getattr(layer, "axis_style", "l") or "l"
                    )
                ),
                "axis_color": str(
                    _axis_override("axis_color", getattr(layer, "axis_color", "") or "")
                    or ""
                ).lstrip("#"),
                "axis_width": float(
                    _axis_override(
                        "axis_width", getattr(layer, "axis_width", 1.4) or 1.4
                    )
                ),
                "tick_font": str(graph_layout.get("tick_font", "")),
                "tick_size": float(graph_layout.get("tick_size", 0.0) or 0.0),
                "label_font": str(graph_layout.get("label_font", "")),
                "label_size": float(graph_layout.get("label_size", 0.0) or 0.0),
                "title_font": str(
                    graph_layout.get(
                        "title_font",
                        getattr(graph, "title_font_family", "") or "",
                    )
                ),
                "title_size": float(
                    graph_layout.get(
                        "title_size",
                        getattr(graph, "title_font_size", 0.0) or 0.0,
                    )
                    or 0.0
                ),
                "subtitle_font": str(graph_layout.get("subtitle_font", "")),
                "subtitle_size": float(graph_layout.get("subtitle_size", 0.0) or 0.0),
                "x_tick_count": int(graph_layout.get("x_tick_count", 0) or 0),
                "y_tick_count": int(graph_layout.get("y_tick_count", 0) or 0),
                "x_minor_tick_count": int(
                    graph_layout.get("x_minor_tick_count", 4) or 4
                ),
                "y_minor_tick_count": int(
                    graph_layout.get("y_minor_tick_count", 4) or 4
                ),
                "show_minor_ticks": bool(
                    _axis_override("minor_ticks", layer.minor_ticks)
                ),
                "show_x_axis": bool(
                    panels_payload[0]["show_x_axis"] if panels_payload else True
                ),
                "show_y_axis": bool(_axis_override("show_y_axis", layer.show_y_axis)),
                "layer_name": layers[-1].name if len(layers) > 1 else layer.name,
                "layer_count": len(layers),
                "plots": plots,
                "legend": self._ordered_legend(plots, graph_layout),
                "selection": _v020.selection_payload(self, graph),
                "date_axis": date_axis,
                "insets": _v020.insets_payload(self, graph, panels_payload),
                "composition": _v020.composition_payload(self, graph),
                "show_panel_labels": bool(getattr(graph, "show_panel_labels", False)),
                "reflines": [
                    {
                        "axis": "h" if rl.orientation == "h" else "v",
                        "value": float(rl.position),
                        "label": rl.label,
                        "color": str(getattr(rl, "color", "") or ""),
                        "width": float(getattr(rl, "width", 1.5) or 1.5),
                        "line_style": str(getattr(rl, "line_style", "dash") or "dash"),
                    }
                    for rl in layer.ref_lines
                ],
                "hover": {**base.get("hover", {}), "active": False},
            }
        )

        def _fx(v: float) -> float:
            return x_min + float(v) * (x_max - x_min)

        def _fy(v: float) -> float:
            return y_min + float(v) * (y_max - y_min)

        panel_ranges: list[tuple[list[float], list[float]]] = [
            (p.get("x_range", [x_min, x_max]), p.get("y_range", [y_min, y_max]))
            for p in panels_payload
        ]
        if not panel_ranges:
            panel_ranges = [([x_min, x_max], [y_min, y_max])]

        def _annotation_payload(ann: Any) -> dict[str, Any]:
            try:
                pidx = int(getattr(ann, "panel", 0) or 0)
            except (TypeError, ValueError):
                pidx = 0
            pidx = max(0, min(pidx, len(panel_ranges) - 1))
            xr, yr = panel_ranges[pidx]

            def _map_x(v: Any) -> float:
                return float(xr[0]) + float(v) * (float(xr[1]) - float(xr[0]))

            def _map_y(v: Any) -> float:
                return float(yr[0]) + float(v) * (float(yr[1]) - float(yr[0]))

            lx = ann.leader_x if getattr(ann, "leader_x", None) is not None else ann.x
            ly = ann.leader_y if getattr(ann, "leader_y", None) is not None else ann.y
            return {
                "text": ann.text,
                "x": _map_x(ann.x),
                "y": _map_y(ann.y),
                "size": float(ann.size),
                "bold": bool(getattr(ann, "bold", False)),
                "leader": bool(getattr(ann, "leader", False)),
                "color": str(ann.color or "#18222F").lstrip("#").upper() or "18222F",
                "leader_x": _map_x(lx),
                "leader_y": _map_y(ly),
                "panel": pidx,
                "background": str(getattr(ann, "background", "") or ""),
                "wrap": bool(getattr(ann, "wrap", True)),
                "align": str(getattr(ann, "align", "left") or "left"),
            }

        annotations_payload = [_annotation_payload(ann) for ann in graph.annotations]
        out["annotations"] = annotations_payload
        if annotations_payload:
            out["annotation"] = annotations_payload[0]
        else:
            out["annotation"] = {
                "text": "",
                "x": _fx(0.5),
                "y": _fy(0.5),
                "size": 11.0,
                "bold": False,
                "leader": False,
                "color": "18222F",
                "leader_x": x_min,
                "leader_y": y_min,
                "panel": 0,
                "background": "",
                "wrap": True,
                "align": "left",
            }
        raw_drawings = (
            graph_layout.get("drawings") if isinstance(graph_layout, dict) else None
        )
        drawings_payload: list[dict[str, Any]] = []
        if isinstance(raw_drawings, list):
            for raw in raw_drawings:
                if not isinstance(raw, dict):
                    continue
                try:
                    entry = {
                        "id": str(
                            raw.get("id", "") or f"drawing-{len(drawings_payload) + 1}"
                        ),
                        "kind": str(
                            raw.get("kind", "rectangle") or "rectangle"
                        ).lower(),
                        "x1": float(raw.get("x1", 0.0)),
                        "y1": float(raw.get("y1", 0.0)),
                        "x2": float(raw.get("x2", raw.get("x1", 0.0))),
                        "y2": float(raw.get("y2", raw.get("y1", 0.0))),
                        "text": str(raw.get("text", "") or ""),
                        "font_size": float(raw.get("font_size", 12.0) or 12.0),
                        "color": str(raw.get("color", "#4c8dff") or "#4c8dff"),
                        "fill": (
                            None if raw.get("fill") is None else str(raw.get("fill"))
                        ),
                        "fill_opacity": float(raw.get("fill_opacity", 0.25) or 0.0),
                        "line_width": float(raw.get("line_width", 1.5) or 1.5),
                        "visible": bool(raw.get("visible", True)),
                        "locked": bool(raw.get("locked", False)),
                        "panel": int(raw.get("panel", 0) or 0),
                        "hatch": str(raw.get("hatch", "") or ""),
                    }
                except (TypeError, ValueError):
                    continue
                drawings_payload.append(entry)
        out["drawings"] = drawings_payload
        with contextlib.suppress(Exception):
            from .layout_adapter import figure_layout_dto

            out["layout"] = figure_layout_dto(self.state.project, graph)
        return out

    def _worksheet_from_state(self, base: dict[str, Any]) -> dict[str, Any]:
        from .services import v020 as _v020

        sheet = self._sheet()
        active_book = next(
            (
                book.name
                for book in self.state.project.workbooks
                if any(s is sheet for s in book.sheets)
            ),
            "Book1",
        )
        sheet_source = self.state.project.source_for(sheet)
        out = dict(base)
        columns = []
        for idx, col in enumerate(sheet.columns):
            raw_role = str(getattr(col.col_type, "value", col.col_type) or "Y")
            role = "-" if raw_role == "Disregard" else raw_role
            dtype = col.data.dtype
            if raw_role == "Date" or dtype.kind == "M":
                kind = "Date"
            elif dtype.kind in "OUS":
                kind = "Text"
            else:
                kind = "Int64" if dtype.kind in "iu" else "Float64"
            fill_props = self._fill_props(sheet, idx, col)
            decimals = getattr(col, "decimal", None)
            columns.append(
                {
                    "letter": column_letter(idx),
                    "name": col.name,
                    "role": role,
                    "units": col.units,
                    "kind": kind,
                    "has_formula": bool(col.formula),
                    "width": 122.0,
                    "decimals": str(decimals if decimals is not None else 4),
                    "comment": str(getattr(col, "comment", "") or ""),
                    "fill_start": fill_props["fill_start"],
                    "fill_stop": fill_props["fill_stop"],
                    "fill_step": fill_props["fill_step"],
                    "formula": str(col.formula or ""),
                    "formula_state": "",
                    "formula_error": "",
                    "formula_cycle": [],
                    "dependencies": [],
                    "dependents": [],
                    "used_in": 0,
                    "missing_values": 0,
                    "auto_recalculate": bool(getattr(col, "formula_auto", True)),
                    "missing_policy": str(
                        getattr(col, "missing_policy", "propagate") or "propagate"
                    ),
                    "timezone": str(getattr(col, "timezone", "") or ""),
                    "date_format": str(getattr(col, "date_format", "") or ""),
                    "date_locale": str(getattr(col, "date_locale", "") or ""),
                }
            )
        rows = []
        for r in range(sheet.num_rows):
            cells = [
                self._format_cell(col.data[r]) if r < len(col.data) else ""
                for col in sheet.columns
            ]
            rows.append({"index": r + 1, "cells": cells, "note": ""})
        ui = self.ws_ui
        sel = dict(ui.get("selection") or {})
        if columns:
            active_col = max(
                0, min(int(sel.get("active_col", 0) or 0), len(columns) - 1)
            )
            active_row = max(1, int(sel.get("active_row", 1) or 1))
            row_start = max(1, int(sel.get("row_start", active_row) or 1))
            row_end = max(row_start, int(sel.get("row_end", active_row) or active_row))
            col_start = max(
                0, min(int(sel.get("col_start", active_col) or 0), len(columns) - 1)
            )
            col_end = max(
                col_start,
                min(
                    int(sel.get("col_end", active_col) or active_col), len(columns) - 1
                ),
            )
            selection = {
                "row_start": row_start,
                "row_end": row_end,
                "col_start": col_start,
                "col_end": col_end,
                "active_row": active_row,
                "active_col": active_col,
                "column_selection": bool(sel.get("column_selection", False)),
                "selected_columns": list(sel.get("selected_columns") or []),
            }
            active_cell = f"{column_letter(active_col)}{active_row}"
            formula_value = ""
            if 0 < active_row <= len(rows):
                cells = rows[active_row - 1]["cells"]
                if active_col < len(cells):
                    formula_value = cells[active_col]
            formula_text = str(ui.get("formula_text", "") or "")
            if not formula_text:
                cell_formula = sheet.cell_formulas.get(active_cell, "")
                active_column_formula = (
                    sheet.columns[active_col].formula
                    if active_col < len(sheet.columns)
                    else ""
                )
                formula_text = cell_formula or active_column_formula or formula_value
        else:
            active_col = 0
            selection = {
                "row_start": 1,
                "row_end": 1,
                "col_start": 0,
                "col_end": 0,
                "active_row": 1,
                "active_col": 0,
                "column_selection": False,
                "selected_columns": [],
            }
            active_cell = "A1"
            formula_text = ""
            formula_value = ""
        sel_state = getattr(self, "selection_state", None) or {}
        selection_here = bool(
            sel_state.get("active") and sel_state.get("source") == sheet_source
        )
        linked = bool(self.ws_ui.get("linked", False)) or selection_here
        brushed_rows_raw: list[int] = []
        if selection_here:
            mapped_rows = [
                idx
                for rid in (sel_state.get("row_ids") or [])
                if (idx := sheet.row_index(int(rid))) is not None
            ]
            if not mapped_rows:
                mapped_rows = [
                    int(r)
                    for r in (sel_state.get("rows") or [])
                    if 0 <= int(r) < sheet.num_rows
                ]
            brushed_rows_raw = sorted({idx + 1 for idx in mapped_rows})
        elif linked:
            lo = max(1, int(selection.get("row_start", 1) or 1))
            hi = min(
                int(sheet.num_rows),
                max(lo, int(selection.get("row_end", lo) or lo)),
            )
            if hi >= lo:
                brushed_rows_raw = list(range(lo, hi + 1))
        # v0.2.0 formula status per column + active cell summary.
        active_column_name = (
            columns[active_col]["name"] if columns and active_col < len(columns) else ""
        )
        try:
            formula_by_col, formula_top = _v020.formula_columns_payload(
                self, sheet, sheet_source, active_column_name
            )
        except Exception:  # noqa: BLE001 - additive status
            formula_by_col, formula_top = {}, {}
        for column_payload in columns:
            extra = formula_by_col.get(column_payload["name"])
            if extra:
                column_payload.update(extra)
        matrix_info = _v020.matrix_payload(sheet)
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
                "numeric_count": sum(
                    1 for c in columns if c["kind"] not in ("Text", "Date")
                ),
                "formula_count": sum(1 for c in columns if c["has_formula"]),
                "linked": linked,
                "brushed_rows": brushed_rows_raw,
                "active_cell": active_cell,
                "formula_text": formula_text,
                "formula_value": formula_value,
                "range_hint": "",
                "selection": selection,
                "matrix": matrix_info,
                **formula_top,
            }
        )
        if columns:
            col = sheet.columns[active_col]
            col_meta = columns[active_col]
            decimals = getattr(col, "decimal", None)
            decimals_text = str(decimals if decimals is not None else 4)
            out["meta_title"] = f"Column {col_meta['letter']} · {col_meta['name']}"
            detail_parts = [col_meta["kind"]]
            if col_meta.get("units"):
                detail_parts.append(str(col_meta["units"]))
            detail_parts.extend(
                [f"{decimals_text} decimals", f"{sheet.num_rows} values"]
            )
            out["meta_detail"] = " · ".join(detail_parts)
            out["column_props"] = {
                **out.get("column_props", {}),
                "name": col_meta["name"],
                "role": col_meta["role"],
                "kind": "numeric" if col_meta["kind"] != "Text" else "text",
                "units": col_meta["units"],
                "decimals": decimals_text,
                "comment": str(getattr(col, "comment", "") or ""),
                "formula_display": (
                    f"= {str(col.formula).lstrip('=')}" if col.formula else ""
                ),
                **self._fill_props(sheet, active_col, col),
            }
            out["metrics"] = self._column_metrics(col)
        else:
            out["meta_title"] = "No columns"
            out["meta_detail"] = ""
            out["column_props"] = {
                **out.get("column_props", {}),
                "name": "",
                "role": "",
                "kind": "numeric",
                "units": "",
                "decimals": "4",
                "comment": "",
                "formula_display": "",
                "fill_start": "0",
                "fill_stop": "10",
                "fill_step": "1",
                "fill_preview": "Linear ramp",
            }
            out["metrics"] = []
        return out

    def _fill_props(self, sheet: Any, col_idx: int, col: Any) -> dict[str, str]:
        key = f"{sheet.name}:{col.name}"
        stored = self.ws_ui.get("fills", {}).get(key)
        if isinstance(stored, dict):
            return {
                "fill_start": str(stored.get("start", "")),
                "fill_stop": str(stored.get("stop", "")),
                "fill_step": str(stored.get("step", "")),
                "fill_preview": str(stored.get("preview", "Linear ramp")),
            }
        try:
            arr = np.asarray(col.data, dtype=float)
        except (TypeError, ValueError):
            arr = np.asarray([], dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size:
            start = float(np.min(arr))
            stop = float(np.max(arr))
            if arr.size > 1 and stop > start:
                step = (stop - start) / (arr.size - 1)
            else:
                step = 1.0
            preview = (
                f"Linear ramp · {arr.size} values · preview {start:.4g} → {stop:.4g}"
            )
            return {
                "fill_start": f"{start:g}",
                "fill_stop": f"{stop:g}",
                "fill_step": f"{step:g}",
                "fill_preview": preview,
            }
        return {
            "fill_start": "0",
            "fill_stop": "10",
            "fill_step": "1",
            "fill_preview": "Linear ramp",
        }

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
                "async_requests": True,
                "delta_snapshots": True,
                "cancellation": True,
                "typed_schemas": True,
                "selection": True,
                "formulas": True,
                "recipes": True,
                "grouped_plots": True,
                "composition": True,
                "matrix": True,
                "netcdf": True,
                "date_axis": True,
                "surface_fit": True,
            },
        }

    def app_capabilities(self, _params: dict[str, Any]) -> dict[str, Any]:
        methods = sorted(self._method_table().keys())
        return {
            "protocol_version": PROTOCOL_VERSION,
            "methods": methods,
            "arrow_ipc": False,
            "async_requests": True,
            "async_methods": sorted(m for m in ASYNC_METHODS if m in methods),
            "mutation_methods": sorted(m for m in methods if is_mutation(m)),
            "delta_snapshots": True,
            "cancellation": True,
            "error_codes": dict(ERROR_CODES),
            "schema_version": 1,
            "features": [
                "selection",
                "formulas",
                "recipes",
                "grouped_plots",
                "composition",
                "matrix",
                "netcdf",
                "date_axis",
                "surface_fit",
            ],
        }

    def schemas_get(self, _params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.schemas import core_schemas

        return {"schemas": core_schemas(), "revision": self.revision}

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
        self.ws_ui = self._default_ws_ui()
        self.demo_mode = False
        self.last_analysis = None
        self.analysis_history.clear()
        self.analysis_tool_id = "peaks"
        self.analysis_selected_tool_snapshot = None
        self.analysis_form_snapshot = None
        self.analysis_toggles_snapshot = None
        self.versions = []
        self.provenance = []
        self.selection_state = self._default_selection()
        self.recipe_state = {}
        self.recipe_selected_name = ""
        self.last_recipe_run = None
        self._recipe_cancel.clear()
        self.macro_buffer = []
        self.macro_entries = []
        self.macro_recording = False
        self._install_command_recorder()
        self.console_ns = None
        self.console_history = []
        self.console_transcript = []
        self.console_suggestions = []
        self.console_input = ""
        self.console_last_ms = "–"
        self.console_last_points = "–"
        self.live_state = {"running": False, "source": "", "rows": 0}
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
        gtype = self._normalize_graph_type(params.get("graph_type", "simple"))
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
        self.task_progress("opening", 0.1, "Reading project archive")
        self.task_check_cancelled()
        try:
            new_state = EditorState.open(str(Path(path).expanduser()))
            new_ws_ui = self._default_ws_ui()
        except Exception as exc:
            from graphmatrix.core.model import Project

            hint = ""
            backup = Project.backup_path(str(Path(path).expanduser()))
            if backup.is_file():
                hint = f"; a backup is available at {backup}"
            raise BridgeError(f"cannot open project: {exc}{hint}") from exc
        old_state = self.state
        old_demo_mode = self.demo_mode
        old_ws_ui = self.ws_ui
        old_last_analysis = self.last_analysis
        old_history = list(self.analysis_history)
        old_tool_id = self.analysis_tool_id
        old_selected = self.analysis_selected_tool_snapshot
        old_form = self.analysis_form_snapshot
        old_toggles = self.analysis_toggles_snapshot
        old_live = dict(self.live_state)
        old_revision = self.revision
        old_demo_revision = self.demo.get("revision")
        old_path = self.state.project_path
        self.state = new_state
        self.demo_mode = False
        self.ws_ui = new_ws_ui
        self.last_analysis = None
        self.analysis_history.clear()
        self.analysis_tool_id = "peaks"
        self.analysis_selected_tool_snapshot = None
        self.analysis_form_snapshot = None
        self.analysis_toggles_snapshot = None
        self.live_state = {"running": False, "source": "", "rows": 0}
        self.selection_state = self._default_selection()
        self.recipe_state = {}
        self.recipe_selected_name = ""
        self.last_recipe_run = None
        self._recipe_cancel.clear()
        self.provenance = list(getattr(self.state.project, "provenance", []) or [])
        self._install_command_recorder()
        try:
            self._bump()
            self.task_progress("opening", 0.8, "Building project snapshot")
            self.task_check_cancelled()
            snapshot = self.snapshot_full()
        except Exception as exc:
            # Roll back completely so a bad/malformed project cannot leave the
            # bridge out of sync with the window.
            self.state = old_state
            self.demo_mode = old_demo_mode
            self.ws_ui = old_ws_ui
            self.last_analysis = old_last_analysis
            self.analysis_history = old_history
            self.analysis_tool_id = old_tool_id
            self.analysis_selected_tool_snapshot = old_selected
            self.analysis_form_snapshot = old_form
            self.analysis_toggles_snapshot = old_toggles
            self.live_state = old_live
            self.revision = old_revision
            if old_demo_revision is not None:
                self.demo["revision"] = old_demo_revision
            self._recorded_stack = None
            self._install_command_recorder()
            with contextlib.suppress(Exception):
                self.state.project_path = old_path
            raise BridgeError(f"cannot open project: {exc}") from exc
        self._project_history.append(str(path))
        return {
            "revision": self.revision,
            "path": str(path),
            "snapshot": snapshot,
        }

    def project_save(self, params: dict[str, Any]) -> dict[str, Any]:
        path = params.get("path") or self.state.project_path
        if not path:
            raise BridgeError("project.save requires 'path' for an unsaved project")
        self.task_progress("saving", 0.2, "Writing project archive")
        self.task_check_cancelled()
        # Persist the v0.2.0 provenance log alongside saved recipes.
        self.state.project.provenance = [dict(entry) for entry in self.provenance]
        try:
            saved = self.state.save(str(Path(path).expanduser()))
        except Exception as exc:
            raise BridgeError(f"cannot save project: {exc}") from exc
        self.state.dirty = False
        self._clear_recovery(self.state.project_path)
        self._bump()
        return {"revision": self.revision, "path": str(saved), "saved": True}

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
                "timeline": self.demo["timeline"],
                "snapshot": self.snapshot_full(),
            }
        command = self.state.commands.undo()
        if command is not None:
            self.state.dirty = True
            self._bump()
        return {
            "revision": self.revision,
            "undone": command is not None,
            "label": getattr(command, "label", None),
            "can_undo": self.state.commands.can_undo,
            "can_redo": self.state.commands.can_redo,
            "timeline": self._timeline_from_state(self.demo["timeline"]),
            "snapshot": self.snapshot_full(),
        }

    def editor_redo(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            self._bump()
            return {
                "revision": self.revision,
                "redone": True,
                "can_undo": True,
                "can_redo": False,
                "timeline": self.demo["timeline"],
                "snapshot": self.snapshot_full(),
            }
        command = self.state.commands.redo()
        if command is not None:
            self.state.dirty = True
            self._bump()
        return {
            "revision": self.revision,
            "redone": command is not None,
            "label": getattr(command, "label", None),
            "can_undo": self.state.commands.can_undo,
            "can_redo": self.state.commands.can_redo,
            "timeline": self._timeline_from_state(self.demo["timeline"]),
            "snapshot": self.snapshot_full(),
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
    _GRAPH_TYPE_ALIASES: ClassVar[dict[str, str]] = {
        "simple panel": "simple",
        "simple": "simple",
        "stack (vertical)": "stack",
        "stack (vertical panels)": "stack",
        "stack": "stack",
        "stacked line": "stack-line",
        "stacked line (bands)": "stack-line",
        "stack-line": "stack-line",
        "double y (2y)": "double-y",
        "double y": "double-y",
        "double-y": "double-y",
        "x-twin": "x-twin",
        "x-twin (side-by-side panels)": "x-twin",
        "x twin": "x-twin",
        "grid (m × n)": "grid",
        "grid (m x n)": "grid",
        "grid (multi-panel)": "grid",
        "grid": "grid",
    }

    _PALETTES: ClassVar[dict[str, list[str]]] = {
        "precision instrument": [
            "0C8C93",
            "D8524F",
            "6B5BE0",
            "F5B455",
            "4FA6D9",
            "C77DBA",
            "7AB87A",
            "8B95A7",
        ],
        "classic": [
            "1F77B4",
            "D62728",
            "2CA02C",
            "9467BD",
            "FF7F0E",
            "17BECF",
            "8C564B",
            "E377C2",
        ],
        "colorblind-safe": [
            "0072B2",
            "D55E00",
            "009E73",
            "CC79A7",
            "E69F00",
            "56B4E9",
            "F0E442",
            "000000",
        ],
        "colorblind": [
            "0072B2",
            "D55E00",
            "009E73",
            "CC79A7",
            "E69F00",
            "56B4E9",
            "F0E442",
            "000000",
        ],
        "monochrome": [
            "18222F",
            "4C5B6D",
            "7A899D",
            "A6B3C3",
            "273447",
            "607289",
            "8B95A7",
            "3F5065",
        ],
        "solarized": [
            "268BD2",
            "DC322F",
            "859900",
            "B58900",
            "6C71C4",
            "2AA198",
            "D33682",
            "CB4B16",
        ],
        "vivid": [
            "E63946",
            "F4A261",
            "2A9D8F",
            "457B9D",
            "8338EC",
            "FF006E",
            "3A86FF",
            "FB5607",
        ],
    }

    @classmethod
    def _normalize_graph_type(cls, value: Any) -> str:
        key = str(value or "simple").strip().lower()
        return cls._GRAPH_TYPE_ALIASES.get(
            key,
            key
            if key in {"simple", "stack", "stack-line", "double-y", "x-twin", "grid"}
            else "simple",
        )

    @staticmethod
    def _normalize_axis_scale(value: Any) -> str:
        text = str(value or "linear").strip().lower()
        return "log" if text.startswith("log") else "linear"

    @staticmethod
    def _normalize_symbol(value: Any) -> str:
        from graphmatrix.core.model import LINE_STYLES, SYMBOLS

        raw = str(value or "").strip()
        if not raw:
            return ""
        aliases = {
            "circle": "o",
            "square": "s",
            "triangle": "^",
            "diamond": "D",
            "none": "",
        }
        mapped = aliases.get(raw.lower(), raw)
        if mapped in SYMBOLS or mapped in LINE_STYLES:
            return mapped
        for token in SYMBOLS:
            if token.lower() == mapped.lower():
                return token
        return mapped

    @classmethod
    def _normalize_plot_style(cls, value: Any) -> str:
        from graphmatrix.core.model import PlotStyle

        raw = str(value or "line+symbol").strip().lower()
        if raw in ("box + points", "box+points", "box-points", "box plot", "boxplot"):
            return PlotStyle.BOX.value
        if raw in ("violin plot", "violinplot"):
            return PlotStyle.VIOLIN.value
        if raw.startswith(("line + symbol", "line+symbol")):
            return PlotStyle.LINE_SYMBOL.value
        if raw.startswith("line") and "symbol" in raw:
            return PlotStyle.LINE_SYMBOL.value
        if raw.startswith("line"):
            return PlotStyle.LINE.value
        if raw in {s.value for s in PlotStyle}:
            return raw
        if raw in ("scatter plot", "points"):
            return PlotStyle.SCATTER.value
        if raw == "area fill":
            return PlotStyle.AREA.value
        if raw in ("3d surface plot", "surface", "surface plot"):
            return PlotStyle.SURFACE3D.value
        if raw in ("3d scatter plot",):
            return PlotStyle.SCATTER3D.value
        if raw in ("color-mapped", "color map"):
            return PlotStyle.COLOR_SCATTER.value
        return PlotStyle.LINE.value

    @staticmethod
    def _plot_extra_fields(params: dict[str, Any]) -> dict[str, Any]:
        """Parse the v0.2.0 PlotSpec options from request params."""
        out: dict[str, Any] = {}
        if "group" in params:
            out["group"] = str(params.get("group") or "")
        for key in (
            "show_points",
            "show_n",
            "show_outliers",
            "significance",
            "show_stats_table",
            "equal_aspect",
            "show_colorbar",
            "mask_hatch",
            "fit_surface",
            "show_ci",
            "residual_colors",
            "fill",
            "hidden",
        ):
            if key in params:
                out[key] = bool(params[key])
        for key in (
            "whisker",
            "box_opacity",
            "surface_opacity",
            "fill_opacity",
            "bar_offset",
            "edge_width",
        ):
            if key in params:
                with contextlib.suppress(TypeError, ValueError):
                    out[key] = float(params[key])
        if "bar_width" in params:
            with contextlib.suppress(TypeError, ValueError):
                out["bar_width"] = (
                    None
                    if params.get("bar_width") in (None, "")
                    else float(params["bar_width"])
                )
        if "line_width" in params:
            with contextlib.suppress(TypeError, ValueError):
                out["line_width"] = max(0.1, min(50.0, float(params["line_width"])))
        if "symbol_size" in params:
            with contextlib.suppress(TypeError, ValueError):
                out["symbol_size"] = max(1.0, min(80.0, float(params["symbol_size"])))
        for key in (
            "missing_groups",
            "stats_test",
            "palette",
            "interpolation",
            "origin",
            "fit_model",
            "cmap",
            "line_style",
            "y_axis",
            "hatch",
            "edge_color",
        ):
            if key in params and params.get(key) is not None:
                out[key] = str(params[key])
        if "edge_color" in out:
            raw = out["edge_color"].strip().lstrip("#").upper()
            out["edge_color"] = f"#{raw}" if raw else ""
        return out

    def _figure_bounds(self, graph: Any) -> tuple[float, float, float, float]:
        from graphmatrix.core.plotting import resolve_plot

        layers = list(graph.layers) or [graph.first_layer]
        layer = layers[0]
        all_x: list[float] = []
        all_y: list[float] = []
        for plot_layer in layers:
            for spec in plot_layer.plots:
                data = resolve_plot(self.state.project, spec)
                if data is None:
                    continue
                xs = np.asarray(data.x, dtype=float).ravel()
                ys = np.asarray(data.y, dtype=float).ravel()
                mask = np.isfinite(xs) & np.isfinite(ys)
                xs, ys = xs[mask], ys[mask]
                if xs.size:
                    all_x.extend(xs.tolist())
                    all_y.extend(ys.tolist())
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
        return x_min, x_max, y_min, y_max

    def _panel_bounds(
        self, graph: Any, panel: int = 0
    ) -> tuple[float, float, float, float]:
        layers = list(graph.layers) or [graph.first_layer]
        layer = layers[max(0, min(int(panel), len(layers) - 1))]
        from graphmatrix.core.plotting import resolve_plot

        all_x: list[float] = []
        all_y: list[float] = []
        for spec in layer.plots:
            data = resolve_plot(self.state.project, spec)
            if data is None:
                continue
            xs = np.asarray(data.x, dtype=float).ravel()
            ys = np.asarray(data.y, dtype=float).ravel()
            n = min(xs.size, ys.size)
            xs, ys = xs[:n], ys[:n]
            mask = np.isfinite(xs) & np.isfinite(ys)
            if mask.any():
                all_x.extend(xs[mask].tolist())
                all_y.extend(ys[mask].tolist())
        if not all_x:
            return 0.0, 1.0, -1.0, 1.0
        x_min = float(layer.x_min) if layer.x_min is not None else float(np.min(all_x))
        x_max = float(layer.x_max) if layer.x_max is not None else float(np.max(all_x))
        y_min = float(layer.y_min) if layer.y_min is not None else float(np.min(all_y))
        y_max = float(layer.y_max) if layer.y_max is not None else float(np.max(all_y))
        if y_max <= y_min:
            y_max = y_min + 1.0
        if x_max <= x_min:
            x_max = x_min + 1.0
        if layer.y_min is None and layer.y_max is None:
            pad = (y_max - y_min) * 0.08
            y_min, y_max = y_min - pad, y_max + pad
        if layer.x_min is None and layer.x_max is None:
            x_min = x_min - (x_max - x_min) * 0.02
            x_max = x_max + (x_max - x_min) * 0.02
        return x_min, x_max, y_min, y_max

    def _data_to_axes_fraction(
        self, graph: Any, x: float, y: float, panel: int | None = None
    ) -> tuple[float, float]:
        if panel is None:
            x_min, x_max, y_min, y_max = self._figure_bounds(graph)
        else:
            x_min, x_max, y_min, y_max = self._panel_bounds(graph, panel)
        fx = (float(x) - x_min) / (x_max - x_min) if x_max > x_min else 0.5
        fy = (float(y) - y_min) / (y_max - y_min) if y_max > y_min else 0.5
        return fx, fy

    def graph_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import (
            AddAnnotationCommand,
            MacroCommand,
            SetAttributesCommand,
            SetGraphTypeCommand,
        )
        from graphmatrix.core.model import Annotation

        fields_raw = dict(params.get("fields") or {})
        if not fields_raw and any(
            k not in ("graph", "layer", "fields") for k in params
        ):
            fields_raw = {
                k: v for k, v in params.items() if k not in ("graph", "layer", "fields")
            }
        layer_target: int | None = None
        if params.get("layer") is not None:
            with contextlib.suppress(TypeError, ValueError):
                layer_target = int(params.get("layer"))
        if not fields_raw:
            raise BridgeError("graph.apply requires non-empty 'fields'")
        fields: dict[str, Any] = {}
        graph_type_value: str | None = None
        annotation_update: dict[str, Any] | None = None
        plot_theme_value: str | None = None
        journal_value: str | None = None
        y_mode_value: Any = None
        for key, value in fields_raw.items():
            if key in ("graph_type", "graph type", "type"):
                graph_type_value = self._normalize_graph_type(value)
                fields["graph_type"] = graph_type_value
            elif key in ("panel_gap_x", "panel_gap_y", "y_delta", "stack_offset"):
                try:
                    fields[key] = float(value)
                except (TypeError, ValueError) as exc:
                    raise BridgeError(f"{key} must be a number") from exc
                if key in ("panel_gap_x", "panel_gap_y") and fields[key] < 0:
                    raise BridgeError(f"{key} must be >= 0")
                if key == "stack_offset" and fields[key] <= 0:
                    raise BridgeError("stack_offset must be > 0")
            elif key in ("layout_rows", "layout_cols"):
                try:
                    fields[key] = max(1, int(float(value)))
                except (TypeError, ValueError) as exc:
                    raise BridgeError(f"{key} must be a positive integer") from exc
            elif key in ("y_mode", "layer_y_mode", "y mode"):
                y_mode_value = value
            elif key in ("journal", "journal_preset", "journal preset"):
                from graphmatrix.core.journals import canonical_preset_name

                canonical = canonical_preset_name(value)
                if canonical is None:
                    raise BridgeError(f"unknown journal preset: {value!r}")
                journal_value = canonical
                fields["journal_preset"] = canonical
            elif key in ("border_style", "axis_border", "border"):
                fields["axis_style"] = value
            elif key in ("axis_colour", "axis_color"):
                raw = str(value or "").strip().lstrip("#").upper()
                fields["axis_color"] = f"#{raw}" if raw else ""
            elif key in ("axis_thickness", "axis_width"):
                with contextlib.suppress(TypeError, ValueError):
                    fields["axis_width"] = float(value)
            elif key in ("tick_direction", "ticks"):
                raw = str(value or "out").strip().lower()
                if raw in ("both", "in-out", "in_out", "middle", "mid", "center"):
                    raw = "inout"
                elif raw in ("inward", "inside"):
                    raw = "in"
                elif raw in ("outward", "outside"):
                    raw = "out"
                fields["tick_direction"] = raw
            elif key in ("x_scale", "y_scale"):
                fields[key] = self._normalize_axis_scale(value)
            elif key == "annotation":
                annotation_update = dict(value or {})
                fields["annotation"] = annotation_update
            elif key == "plot_theme":
                plot_theme_value = str(value or "")
                fields["plot_theme"] = plot_theme_value
            elif key == "view3d":
                if isinstance(value, dict):
                    with contextlib.suppress(TypeError, ValueError):
                        fields["view3d"] = {
                            "azimuth": float(value.get("azimuth", -60.0)),
                            "elevation": max(
                                -89.0, min(89.0, float(value.get("elevation", 30.0)))
                            ),
                            "zoom": max(
                                0.15, min(20.0, float(value.get("zoom", 1.0) or 1.0))
                            ),
                            "pan_x": max(
                                -3.0, min(3.0, float(value.get("pan_x", 0.0)))
                            ),
                            "pan_y": max(
                                -3.0, min(3.0, float(value.get("pan_y", 0.0)))
                            ),
                        }
            elif key in ("graph_type_label",):
                graph_type_value = self._normalize_graph_type(value)
                fields["graph_type"] = graph_type_value
            elif key == "subtitle":
                fields["subtitle"] = str(value)
            else:
                fields[key] = value
        if self.demo_mode:
            fig = self.demo["figure"]
            for key, value in fields.items():
                if key == "title":
                    fig["title"] = str(value)
                elif key == "subtitle":
                    fig["subtitle"] = str(value)
                elif key == "graph_type":
                    fig["graph_type"] = str(value)
                elif key in (
                    "x_label",
                    "y_label",
                    "journal",
                    "paper_label",
                    "tick_direction",
                    "axis_style",
                    "axis_color",
                    "plot_theme",
                ):
                    fig[key] = (
                        str(value).lstrip("#") if key == "axis_color" else str(value)
                    )
                elif key == "axis_width":
                    fig[key] = float(value or 1.4)
                elif key in (
                    "panel_gap_x",
                    "panel_gap_y",
                    "y_delta",
                    "stack_offset",
                ):
                    fig[key] = float(value)
                elif key in ("layout_rows", "layout_cols"):
                    fig[key] = int(value)
                elif key == "y_mode":
                    fig["y_mode"] = str(value)
                elif key == "journal_preset":
                    fig["journal"] = str(value)
                elif key == "x_scale":
                    fig["x_scale"] = self._normalize_axis_scale(value).capitalize()
                elif key == "y_scale":
                    fig["y_scale"] = self._normalize_axis_scale(value).capitalize()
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
                elif key in ("x_minor_tick_count", "y_minor_tick_count"):
                    fig[key] = max(1, min(12, int(value or 4)))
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
                elif key in ("show_title", "show_subtitle", "legend_border"):
                    fig[key] = bool(value)
                elif key in ("legend_x", "legend_y", "legend_bg_opacity"):
                    fig[key] = float(value)
            if y_mode_value is not None and not isinstance(y_mode_value, (list, tuple)):
                fig["y_mode"] = str(y_mode_value).lower()
                layer_count = max(1, int(fig.get("layer_count") or 1))
                fig["y_modes"] = [fig["y_mode"]] * layer_count
            elif isinstance(y_mode_value, (list, tuple)) and y_mode_value:
                fig["y_modes"] = [str(mode).lower() for mode in y_mode_value]
                fig["y_mode"] = fig["y_modes"][0]
            if journal_value is not None:
                from graphmatrix.core.journals import preset as _journal_preset

                settings = _journal_preset(journal_value)
                fig["journal"] = journal_value.replace(
                    " (single column)", " · 1 column"
                ).replace(" (double column)", " · 2 column")
                fig["width_mm"] = float(settings["width_mm"])
                fig["height_mm"] = float(settings["height_mm"])
                fig["dpi"] = int(settings["dpi"])
        graph = self.state.active_graph
        _pending_commands: list[Any] = []
        if graph is not None:
            if graph_type_value is not None:
                try:
                    _pending_commands.append(
                        SetGraphTypeCommand(graph, graph_type_value)
                    )
                except Exception:  # noqa: BLE001
                    graph.graph_type = graph_type_value
                    graph.sync_layout()
            if journal_value is not None:
                _pending_commands.append(
                    ApplyJournalPresetCommand(graph, journal_value)
                )
            if annotation_update is not None and graph.annotations:
                ann = graph.annotations[0]
                ann_fields: dict[str, Any] = {}
                if "text" in annotation_update:
                    ann_fields["text"] = str(annotation_update["text"])
                if "size" in annotation_update:
                    with contextlib.suppress(TypeError, ValueError):
                        ann_fields["size"] = float(annotation_update["size"])
                if "bold" in annotation_update:
                    ann_fields["bold"] = bool(annotation_update["bold"])
                if "leader" in annotation_update:
                    ann_fields["leader"] = bool(annotation_update["leader"])
                if "color" in annotation_update:
                    raw = str(annotation_update["color"] or "#000000")
                    ann_fields["color"] = raw if raw.startswith("#") else f"#{raw}"
                if "x" in annotation_update or "y" in annotation_update:
                    try:
                        x = float(annotation_update.get("x", ann.x))
                        y = float(annotation_update.get("y", ann.y))
                        # UI coordinates are in data space; the core stores
                        # axes fractions.
                        if "x" in annotation_update and "y" in annotation_update:
                            fx, fy = self._data_to_axes_fraction(graph, x, y)
                            ann_fields["x"] = fx
                            ann_fields["y"] = fy
                            if not ann_fields.get("leader"):
                                ann_fields["leader_x"] = fx
                                ann_fields["leader_y"] = fy
                        elif "x" in annotation_update:
                            x_min, x_max, _, _ = self._figure_bounds(graph)
                            ann_fields["x"] = (
                                (x - x_min) / (x_max - x_min) if x_max > x_min else 0.5
                            )
                        elif "y" in annotation_update:
                            _, _, y_min, y_max = self._figure_bounds(graph)
                            ann_fields["y"] = (
                                (y - y_min) / (y_max - y_min) if y_max > y_min else 0.5
                            )
                    except (TypeError, ValueError):
                        pass
                if "leader_x" in annotation_update and "leader_y" in annotation_update:
                    try:
                        lx, ly = self._data_to_axes_fraction(
                            graph,
                            float(annotation_update["leader_x"]),
                            float(annotation_update["leader_y"]),
                        )
                        ann_fields["leader_x"] = lx
                        ann_fields["leader_y"] = ly
                    except (TypeError, ValueError):
                        pass
                if ann_fields:
                    _pending_commands.append(
                        SetAttributesCommand(ann, "Edit Annotation", **ann_fields)
                    )
                    self.state.dirty = True
            ui_layout_keys = {
                "width_mm",
                "height_mm",
                "dpi",
                "paper_label",
                "show_title",
                "show_subtitle",
                "legend_border",
                "legend_x",
                "legend_y",
                "legend_bg_opacity",
                "subtitle",
                "panel_gap_x",
                "panel_gap_y",
                "y_delta",
                "stack_offset",
                "layout_rows",
                "layout_cols",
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
                "x_minor_tick_count",
                "y_minor_tick_count",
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
                "axis_style",
                "axis_color",
                "axis_width",
                "view3d",
            }
            layer_bound_keys = {
                "x_label",
                "y_label",
                "title",
                "subtitle",
                "x_scale",
                "y_scale",
                "x_min",
                "x_max",
                "y_min",
                "y_max",
                "show_legend",
                "show_x_axis",
                "minor_ticks",
                "show_y_axis",
                "tick_direction",
                "axis_style",
                "axis_color",
                "axis_width",
                "grid_row",
                "grid_col",
                "grid_row_span",
                "grid_col_span",
                "row_span",
                "col_span",
                "legend_cols",
                "legend_anchor",
                "legend_x",
                "legend_y",
                "x_tick_labels",
                "y_tick_labels",
                "x_tick_positions",
                "y_tick_positions",
            }
            if layer_target is not None:
                ui_layout_keys -= layer_bound_keys
            ui_layout_updates = {
                key: value for key, value in fields.items() if key in ui_layout_keys
            }
            if ui_layout_updates:
                import copy as _copy

                layout = getattr(graph, "layout", None)
                old_layout = (
                    _copy.deepcopy(layout) if isinstance(layout, dict) else None
                )
                if not isinstance(layout, dict):
                    layout = {}
                    graph.layout = layout
                if "subtitle" in ui_layout_updates:
                    layout["subtitle"] = ui_layout_updates.pop("subtitle")
                if "show_title" in ui_layout_updates:
                    layout["show_title"] = bool(ui_layout_updates.pop("show_title"))
                if "show_subtitle" in ui_layout_updates:
                    layout["show_subtitle"] = bool(
                        ui_layout_updates.pop("show_subtitle")
                    )
                layout.update(ui_layout_updates)
                from graphmatrix.gpui.document import MultiAttributeCommand

                cmd_fields: dict[str, Any] = {"layout": _copy.deepcopy(layout)}
                cmd_old: dict[str, Any] = {"layout": old_layout}
                comp_old = _copy.deepcopy(getattr(graph, "composition", {}) or {})
                comp_new = _copy.deepcopy(comp_old)
                if comp_new:
                    for ckey in ("width_mm", "height_mm", "dpi"):
                        if ckey in ui_layout_updates:
                            comp_new[ckey] = ui_layout_updates[ckey]
                    if comp_new != comp_old:
                        cmd_fields["composition"] = comp_new
                        cmd_old["composition"] = comp_old
                _pending_commands.append(
                    MultiAttributeCommand(
                        graph,
                        cmd_fields,
                        label="Edit Layout",
                        old_fields=cmd_old,
                        already_applied=True,
                    )
                )
                self.state.dirty = True
            if "title" in fields and isinstance(getattr(graph, "layout", None), dict):
                graph.layout.pop("title_override", None)
            layer_fields: dict[str, Any] = {}
            graph_fields: dict[str, Any] = {}
            for key, value in fields.items():
                if key in (
                    "x_label",
                    "y_label",
                    "y2_label",
                    "x_scale",
                    "y_scale",
                ) or (layer_target is not None and key in ("title", "subtitle")):
                    layer_fields[key] = value
                elif key in ("x_min", "x_max", "y_min", "y_max"):
                    numeric: float | None = None
                    with contextlib.suppress(TypeError, ValueError):
                        numeric = float(value)
                    if numeric is None and key in ("x_min", "x_max"):
                        from graphmatrix.core import dates as _dates

                        target_layers = list(getattr(graph, "layers", []) or [])
                        target_index = (
                            0
                            if layer_target is None
                            else max(0, min(int(layer_target), len(target_layers) - 1))
                        )
                        target_layer = (
                            target_layers[target_index] if target_layers else None
                        )
                        tz = str(
                            fields_raw.get("x_timezone")
                            or getattr(target_layer, "x_timezone", "")
                            or ""
                        )
                        fmt = str(
                            fields_raw.get("x_date_format")
                            or getattr(target_layer, "x_date_format", "")
                            or ""
                        )
                        if target_layer is not None and not fmt:
                            for spec in target_layer.plots:
                                try:
                                    sh = self.state.project.sheet(spec.source)
                                    col = sh.column(spec.x) if sh is not None else None
                                except Exception:  # noqa: BLE001
                                    col = None
                                if col is not None and (
                                    str(getattr(col.col_type, "value", col.col_type))
                                    == "Date"
                                    or getattr(col.data.dtype, "kind", "") == "M"
                                ):
                                    fmt = str(getattr(col, "date_format", "") or "")
                                    tz = tz or str(getattr(col, "timezone", "") or "")
                                    break
                        if not fmt:
                            fmt = str(self.prefs.get("date_format", "") or "")
                        try:
                            numeric = _dates.parse_date_text(
                                str(value), timezone=tz or None, date_format=fmt
                            )
                        except ValueError as exc:
                            raise BridgeError(str(exc)) from exc
                    if numeric is not None:
                        layer_fields[key] = numeric
                elif key in (
                    "show_legend",
                    "show_x_axis",
                    "minor_ticks",
                    "show_y_axis",
                    "tick_direction",
                    "axis_style",
                    "axis_color",
                    "axis_width",
                    "grid_row",
                    "grid_col",
                    "grid_row_span",
                    "grid_col_span",
                    "row_span",
                    "col_span",
                    "legend_cols",
                    "legend_anchor",
                    "legend_x",
                    "legend_y",
                    "x_tick_labels",
                    "y_tick_labels",
                    "x_tick_positions",
                    "y_tick_positions",
                    "x_timezone",
                    "x_date_format",
                    "x_date_locale",
                    "x_tick_locator",
                    "missing_date_policy",
                ):
                    layer_fields[key] = value
                elif key in (
                    "show_grid",
                    "plot_theme",
                    "composition",
                    "show_panel_labels",
                ):
                    graph_fields[key] = value
                elif key == "title":
                    graph_fields["title"] = str(value)
                elif key == "subtitle":
                    graph_fields["subtitle"] = str(value)
                elif key in (
                    "panel_gap_x",
                    "panel_gap_y",
                    "y_delta",
                    "stack_offset",
                    "layout_rows",
                    "layout_cols",
                ):
                    graph_fields[key] = value
            try:
                if graph_fields and (
                    "layout_rows" in graph_fields or "layout_cols" in graph_fields
                ):
                    from graphmatrix.core.grid import (
                        GridError,
                        validate_prospective_grid,
                    )

                    new_rows = int(
                        graph_fields.get("layout_rows", graph.layout_rows) or 1
                    )
                    new_cols = int(
                        graph_fields.get("layout_cols", graph.layout_cols) or 1
                    )
                    if str(graph.graph_type) == "grid":
                        try:
                            validate_prospective_grid(
                                graph, rows=new_rows, cols=new_cols
                            )
                        except GridError as exc:
                            raise BridgeError(str(exc)) from exc
                if graph_fields:
                    _pending_commands.append(
                        SetAttributesCommand(graph, "Edit Graph", **graph_fields)
                    )
                targets = graph.layers
                if layer_target is not None:
                    targets = [
                        graph.layers[max(0, min(layer_target, len(graph.layers) - 1))]
                    ]
                if y_mode_value is not None:
                    if isinstance(y_mode_value, (list, tuple)):
                        for idx, target_layer in enumerate(graph.layers):
                            if idx < len(y_mode_value):
                                mode = str(y_mode_value[idx] or "absolute").lower()
                                if mode not in ("absolute", "normalized"):
                                    raise BridgeError(
                                        f"invalid y_mode: {y_mode_value[idx]!r}"
                                    )
                                layer_fields_for = dict(layer_fields)
                                layer_fields_for["y_mode"] = mode
                                _pending_commands.append(
                                    SetAttributesCommand(
                                        target_layer,
                                        "Edit Layer Y Mode",
                                        **layer_fields_for,
                                    )
                                )
                        layer_fields = {}
                    else:
                        mode = str(y_mode_value or "absolute").lower()
                        if mode in ("normalised", "normalize"):
                            mode = "normalized"
                        if mode not in ("absolute", "normalized"):
                            raise BridgeError(f"invalid y_mode: {y_mode_value!r}")
                        layer_fields["y_mode"] = mode
                if layer_fields:
                    grid_keys = {
                        "grid_row",
                        "grid_col",
                        "grid_row_span",
                        "grid_col_span",
                        "row_span",
                        "col_span",
                    }
                    if grid_keys.intersection(layer_fields):
                        from graphmatrix.core.grid import (
                            GridError,
                            PanelPlacement,
                            validate_prospective_grid,
                        )

                        if layer_target is None:
                            raise BridgeError(
                                "grid placement requires targeting one layer/panel"
                            )
                        probe = copy.deepcopy(graph)
                        probe_layer = probe.layers[
                            max(0, min(layer_target, len(probe.layers) - 1))
                        ]
                        row = (
                            layer_fields.get("grid_row", probe_layer.grid_row)
                            if "grid_row" in layer_fields
                            else probe_layer.grid_row
                        )
                        col = (
                            layer_fields.get("grid_col", probe_layer.grid_col)
                            if "grid_col" in layer_fields
                            else probe_layer.grid_col
                        )
                        rs = int(
                            layer_fields.get(
                                "row_span",
                                layer_fields.get(
                                    "grid_row_span", probe_layer.grid_row_span
                                ),
                            )
                            or 1
                        )
                        cs = int(
                            layer_fields.get(
                                "col_span",
                                layer_fields.get(
                                    "grid_col_span", probe_layer.grid_col_span
                                ),
                            )
                            or 1
                        )
                        try:
                            if row is None and col is None:
                                placement = None
                            elif row is None or col is None:
                                raise GridError(
                                    "grid_row and grid_col must both be set or cleared"
                                )
                            else:
                                placement = PanelPlacement(int(row), int(col), rs, cs)
                            validate_prospective_grid(
                                probe, override=(layer_target, placement)
                            )
                        except (GridError, TypeError, ValueError) as exc:
                            raise BridgeError(str(exc)) from exc
                        # Normalise aliases before applying.
                        if "row_span" in layer_fields:
                            layer_fields["grid_row_span"] = layer_fields.pop("row_span")
                        if "col_span" in layer_fields:
                            layer_fields["grid_col_span"] = layer_fields.pop("col_span")
                        if placement is None:
                            layer_fields.setdefault("grid_row", None)
                            layer_fields.setdefault("grid_col", None)
                        else:
                            layer_fields["grid_row"] = placement.row
                            layer_fields["grid_col"] = placement.col
                            layer_fields["grid_row_span"] = placement.row_span
                            layer_fields["grid_col_span"] = placement.col_span
                    for target_layer in targets:
                        _pending_commands.append(
                            SetAttributesCommand(
                                target_layer, "Edit Axes", **layer_fields
                            )
                        )
                if plot_theme_value:
                    palette = self._PALETTES.get(plot_theme_value.strip().lower())
                    if palette is None:
                        from graphmatrix.core.plot_themes import get as get_plot_theme

                        theme = get_plot_theme(plot_theme_value)
                        palette = (
                            [c.upper() for c in theme.palette]
                            if theme is not None
                            else None
                        )
                    if palette:
                        color_idx = 0
                        for layer in graph.layers:
                            for spec in layer.plots:
                                raw = palette[color_idx % len(palette)].lstrip("#")
                                spec.color = f"#{raw}"
                                color_idx += 1
                if annotation_update is not None and not graph.annotations:
                    ann = Annotation(
                        text=str(annotation_update.get("text", "Annotation")),
                        color=str(annotation_update.get("color", "#000000")),
                        size=float(annotation_update.get("size", 11.0) or 11.0),
                    )
                    if "x" in annotation_update and "y" in annotation_update:
                        fx, fy = self._data_to_axes_fraction(
                            graph,
                            float(annotation_update["x"]),
                            float(annotation_update["y"]),
                        )
                        ann.x, ann.y = fx, fy
                    ann.bold = bool(annotation_update.get("bold", False))
                    ann.leader = bool(annotation_update.get("leader", False))
                    _pending_commands.append(AddAnnotationCommand(graph, ann))
                self.state.dirty = True
            except Exception as exc:
                if not self.demo_mode:
                    raise BridgeError(f"graph.apply failed: {exc}") from exc
            if _pending_commands:
                if len(_pending_commands) == 1:
                    self.state.commands.push(_pending_commands[0])
                else:
                    self.state.commands.push(
                        MacroCommand(_pending_commands, label="Edit Figure")
                    )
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
        removed = name
        if graph is not None:
            removed = graph.name
            self.state.commands.push(RemoveGraphCommand(project, graph))
            if self.state.active_graph_name == graph.name:
                self.state.active_graph_name = (
                    project.graphs[0].name if project.graphs else None
                )
            self.state.dirty = True
        return {"revision": self._bump(), "removed": removed}

    def graph_add_layer(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddLayerCommand

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        name = str(params.get("name", f"Layer {len(graph.layers) + 1}"))
        if self.demo_mode:
            self.demo["figure"]["layer_name"] = name
        else:
            from graphmatrix.core.model import Layer

            self.state.commands.push(AddLayerCommand(graph, Layer(name)))
            self.state.dirty = True
        return {"revision": self._bump(), "name": name}

    def graph_move_layer(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import MoveLayerCommand

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        count = len(graph.layers)
        if count <= 1:
            raise BridgeError("cannot reorder a single-layer graph")
        try:
            from_index = int(params.get("from", 0))
            to_index = int(params.get("to", 0))
        except (TypeError, ValueError) as exc:
            raise BridgeError("layer indices must be integers") from exc
        from_index = max(0, min(count - 1, from_index))
        to_index = max(0, min(count - 1, to_index))
        if from_index != to_index:
            if not self.demo_mode:
                import copy

                try:
                    current = self._figure_from_state(
                        copy.deepcopy(self.demo["figure"]), graph_override=graph
                    )
                    layout = getattr(graph, "layout", None)
                    if not isinstance(layout, dict):
                        layout = {}
                        graph.layout = layout
                    for key in (
                        "x_label",
                        "y_label",
                        "x_scale",
                        "y_scale",
                        "show_legend",
                        "minor_ticks",
                        "show_y_axis",
                        "tick_direction",
                        "axis_style",
                        "axis_color",
                        "axis_width",
                        "x_minor_tick_count",
                        "y_minor_tick_count",
                    ):
                        if key in current:
                            value = current[key]
                            if key in ("x_scale", "y_scale"):
                                value = str(value).lower()
                            layout.setdefault(key, value)
                    x_range = current.get("x_range") or []
                    y_range = current.get("y_range") or []
                    if len(x_range) == 2:
                        layout.setdefault("x_min", float(x_range[0]))
                        layout.setdefault("x_max", float(x_range[1]))
                    if len(y_range) == 2:
                        layout.setdefault("y_min", float(y_range[0]))
                        layout.setdefault("y_max", float(y_range[1]))
                    layout.setdefault(
                        "legend_order",
                        [
                            str(entry.get("name", ""))
                            for entry in current.get("legend", [])
                        ],
                    )
                    self.state.dirty = True
                except Exception:  # noqa: BLE001, S110
                    pass
                self.state.commands.push(MoveLayerCommand(graph, from_index, to_index))
                self.state.dirty = True
            else:
                layer = graph.layers.pop(from_index)
                graph.layers.insert(to_index, layer)
        return {
            "revision": self._bump(),
            "from": from_index,
            "to": to_index,
        }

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
            raw = str(params.get("color") or "").strip().lstrip("#").upper()
            fields["color"] = f"#{raw}" if raw else ""
        if "symbol" in params:
            fields["symbol"] = self._normalize_symbol(params.get("symbol") or "")
        if "style" in params:
            mapped = self._normalize_plot_style(params.get("style"))
            fields["style"] = mapped
            if "symbol" not in params:
                fields["symbol"] = "o" if mapped == "line+symbol" else ""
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
        if "fill" in params:
            fields["fill"] = bool(params.get("fill"))
        if "fill_opacity" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["fill_opacity"] = max(
                    0.0, min(1.0, float(params["fill_opacity"]))
                )
        if "hidden" in params:
            fields["hidden"] = bool(params.get("hidden"))
        if "bar_width" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["bar_width"] = (
                    None
                    if params.get("bar_width") in (None, "")
                    else max(0.0, float(params["bar_width"]))
                )
        if "bar_offset" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["bar_offset"] = float(params["bar_offset"])
        if "edge_color" in params:
            raw = str(params.get("edge_color") or "").strip().lstrip("#").upper()
            fields["edge_color"] = f"#{raw}" if raw else ""
        if "edge_width" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["edge_width"] = max(0.0, float(params["edge_width"]))
        if "hatch" in params:
            fields["hatch"] = str(params.get("hatch") or "")
        fields.update(self._plot_extra_fields(params))
        if "style" in params and "show_points" not in params:
            raw_style = str(params.get("style") or "").lower()
            if "point" in raw_style:
                fields["show_points"] = True
        graph = (
            self._graph(str(params.get("graph") or ""))
            if params.get("graph")
            else self.state.active_graph
        )
        if graph is not None and not self.demo_mode:
            try:
                layer = graph.layers[min(layer_index, len(graph.layers) - 1)]
                spec = layer.plots[index]
                if fields:
                    if "legend" in fields:
                        layout = getattr(graph, "layout", None)
                        if isinstance(layout, dict) and isinstance(
                            layout.get("legend_order"), list
                        ):
                            old_legend = spec.legend
                            layout["legend_order"] = [
                                fields["legend"]
                                if str(name) == str(old_legend)
                                else name
                                for name in layout["legend_order"]
                            ]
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
                    plots[index]["color"] = fields["color"].lstrip("#")
                if "symbol" in fields:
                    plots[index]["symbol"] = fields["symbol"]
                if "line_width" in fields:
                    plots[index]["line_width"] = fields["line_width"]
                if "symbol_size" in fields:
                    plots[index]["symbol_size"] = fields["symbol_size"]
                if "line_style" in fields:
                    plots[index]["line_style"] = fields["line_style"]
                if "fill" in fields:
                    plots[index]["fill"] = fields["fill"]
                if "fill_opacity" in fields:
                    plots[index]["fill_opacity"] = fields["fill_opacity"]
                if "hidden" in fields:
                    plots[index]["hidden"] = fields["hidden"]
                if "style" in fields:
                    plots[index]["style_kind"] = fields["style"]
            legend = self.demo["figure"]["legend"]
            if 0 <= index < len(legend):
                if "legend" in fields:
                    legend[index]["name"] = fields["legend"]
                if "color" in fields:
                    legend[index]["color"] = fields["color"]
        return {"revision": self._bump(), "index": index}

    def graph_add_plot(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddPlotCommand
        from graphmatrix.core.model import PlotSpec, PlotStyle

        graph = (
            self._graph(str(params.get("graph") or ""))
            if params.get("graph")
            else self.state.active_graph
        )
        if graph is None:
            raise BridgeError("project has no active graph")
        style_value = self._normalize_plot_style(
            params.get("style", params.get("style_kind", "line+symbol"))
        )
        symbol_provided = "symbol" in params
        symbol = self._normalize_symbol(params.get("symbol") or "")
        if not symbol_provided:
            symbol = "o" if style_value == PlotStyle.LINE_SYMBOL.value else ""
        extra_fields = self._plot_extra_fields(params)
        if (
            "point" in str(params.get("style", "")).lower()
            and "show_points" not in params
        ):
            extra_fields["show_points"] = True
        existing_count = sum(len(layer.plots) for layer in graph.layers)
        raw_color = str(params.get("color") or "").strip().lstrip("#").upper()
        if not raw_color:
            from graphmatrix.core.plot_themes import series_color

            raw_color = series_color(existing_count).lstrip("#").upper()
        color = f"#{raw_color}"
        line_width = float(params.get("line_width", 2.0) or 2.0)
        symbol_size = float(params.get("symbol_size", 7.0) or 7.0)
        line_style = str(params.get("line_style", "solid") or "solid")
        yerr_name = str(params.get("yerr") or "").strip() or None
        xerr_name = str(params.get("xerr") or "").strip() or None
        if style_value == PlotStyle.ERRORBAR.value:
            sheet = self.state.project.sheet(str(params.get("sheet", "")))
            if sheet is not None:
                from graphmatrix.core.model import ColumnType

                if yerr_name is None:
                    auto = next(
                        (
                            c.name
                            for c in sheet.columns
                            if c.col_type == ColumnType.YERR
                        ),
                        None,
                    )
                    yerr_name = auto
                if xerr_name is None:
                    auto = next(
                        (
                            c.name
                            for c in sheet.columns
                            if c.col_type == ColumnType.XERR
                        ),
                        None,
                    )
                    xerr_name = auto
        spec = PlotSpec(
            source=str(params.get("sheet", "Book1/Sheet1")),
            x=str(params.get("x", "X")),
            y=str(params.get("y", "Y")),
            yerr=yerr_name,
            xerr=xerr_name,
            style=style_value,
            color=color,
            legend=str(params.get("legend", params.get("y", "Y"))),
            symbol=symbol,
            symbol_size=symbol_size,
            line_width=line_width,
            line_style=line_style,
            y_axis=str(params.get("y_axis", "left") or "left"),
            z=str(params.get("z", "") or ""),
            cmap=str(params.get("cmap", "viridis") or "viridis"),
            fill=bool(params.get("fill", False)),
            hidden=bool(params.get("hidden", False)),
            **extra_fields,
        )
        layer_index = int(params.get("layer", 0))
        layer = graph.layers[min(layer_index, len(graph.layers) - 1)]
        # Axis labels are auto-derived from the plotted columns when empty;
        # never overwrite a user's custom labels when adding another plot.
        if params.get("x_label") and not layer.x_label:
            layer.x_label = str(params.get("x_label") or "")
        if params.get("y_label") and not layer.y_label:
            layer.y_label = str(params.get("y_label") or "")
        if self.demo_mode:
            fig = self.demo["figure"]
            pts = [
                [i * 10.0 / 239.0, float(np.sin(i * 10.0 / 239.0))] for i in range(240)
            ]
            fig["plots"].append(
                {
                    "name": spec.legend,
                    "style": ("Line + symbols" if spec.symbol else "Line")
                    + " · 240 pts",
                    "style_kind": style_value,
                    "legend": spec.legend,
                    "color": color.lstrip("#"),
                    "symbol": spec.symbol,
                    "points": pts,
                    "line_width": line_width,
                    "symbol_size": symbol_size,
                    "line_style": line_style,
                    "fill": bool(params.get("fill", False)),
                    "hidden": bool(params.get("hidden", False)),
                }
            )
            fig["legend"].append(
                {
                    "name": spec.legend,
                    "color": color.lstrip("#"),
                    "symbol": bool(spec.symbol),
                }
            )
        else:
            self.state.commands.push(AddPlotCommand(graph, layer, spec))
            self.state.dirty = True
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
                    "size": float(params.get("size", 11.0) or 11.0),
                    "bold": bool(params.get("bold", False)),
                    "leader": bool(params.get("leader", False)),
                    "color": str(params.get("color", "18222F")).lstrip("#").upper(),
                }
            )
        else:
            from graphmatrix.core.commands import (
                AddAnnotationCommand,
                SetAttributesCommand,
            )
            from graphmatrix.core.model import Annotation

            graph = (
                self.state.project.graph(str(params["graph"]))
                if params.get("graph")
                else None
            )
            if graph is None:
                graph = self.state.active_graph
            if graph is None:
                raise BridgeError("project has no active graph")
            try:
                panel_index = int(params.get("panel", 0) or 0)
            except (TypeError, ValueError):
                panel_index = 0
            panel_index = max(0, min(panel_index, len(graph.layers) - 1))
            layout_data = params.get("layout") or {}
            raw_x = params.get("x", layout_data.get("x", 0.5))
            raw_y = params.get("y", layout_data.get("y", 0.8))
            # UI click coordinates are data space; API-supplied fractions may
            # be passed with "fraction": true.
            if bool(params.get("fraction", False)):
                fx, fy = float(raw_x), float(raw_y)
            else:
                fx, fy = self._data_to_axes_fraction(
                    graph, float(raw_x), float(raw_y), panel=panel_index
                )
            color = str(params.get("color", "#000000") or "#000000")
            if not color.startswith("#"):
                color = f"#{color}"
            common = {
                "text": text,
                "x": fx,
                "y": fy,
                "size": float(params.get("size", 11.0) or 11.0),
                "bold": bool(params.get("bold", False)),
                "leader": bool(params.get("leader", False)),
                "color": color,
                "leader_x": fx,
                "leader_y": fy,
                "panel": panel_index,
                "background": str(params.get("background", "") or ""),
                "wrap": bool(params.get("wrap", True)),
                "align": str(params.get("align", "left") or "left"),
            }
            edit_index = params.get("index")
            replace_first = bool(params.get("replace", False))
            if edit_index is None and replace_first and graph.annotations:
                edit_index = 0
            if edit_index is not None:
                try:
                    idx = int(edit_index)
                    ann = graph.annotations[idx]
                except (IndexError, TypeError, ValueError) as exc:
                    raise BridgeError(f"no annotation at index {edit_index!r}") from exc
                self.state.commands.push(
                    SetAttributesCommand(ann, "Edit Annotation", **common)
                )
            else:
                ann = Annotation(**common)
                self.state.commands.push(AddAnnotationCommand(graph, ann))
            self.state.dirty = True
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
        color = str(params.get("color", "#888888") or "#888888")
        if not color.startswith("#"):
            color = f"#{color}"
        width = float(params.get("width", 1.5) or 1.5)
        line_style = str(params.get("line_style", "dash") or "dash")
        try:
            panel = int(params.get("panel", 0) or 0)
        except (TypeError, ValueError):
            panel = 0
        if self.demo_mode:
            self.demo["figure"]["reflines"].append(
                {
                    "axis": axis,
                    "value": value,
                    "label": label,
                    "color": color.lstrip("#"),
                    "width": width,
                    "line_style": line_style,
                }
            )
        else:
            from graphmatrix.core.commands import AddReferenceLineCommand
            from graphmatrix.core.model import ReferenceLine

            graph = self.state.active_graph
            if graph is None:
                raise BridgeError("project has no active graph")
            layer_id = max(0, min(panel, len(graph.layers) - 1))
            rl = ReferenceLine(
                "h" if axis.startswith("h") else "v",
                value,
                color=color,
                width=width,
                line_style=line_style,
                label=label,
            )
            self.state.commands.push(
                AddReferenceLineCommand(graph.layers[layer_id], rl)
            )
            self.state.dirty = True
        return {"revision": self._bump()}

    def graph_remove_refline(self, params: dict[str, Any]) -> dict[str, Any]:
        index = int(params.get("index", 0))
        try:
            panel = int(params.get("panel", 0) or 0)
        except (TypeError, ValueError):
            panel = 0
        if self.demo_mode:
            lines = self.demo["figure"]["reflines"]
            if 0 <= index < len(lines):
                lines.pop(index)
        else:
            from graphmatrix.core.commands import RemoveReferenceLineCommand

            graph = self.state.active_graph
            if graph is None:
                raise BridgeError("project has no active graph")
            layer = graph.layers[max(0, min(panel, len(graph.layers) - 1))]
            if not layer.ref_lines:
                raise BridgeError("no reference line to remove")
            self.state.commands.push(
                RemoveReferenceLineCommand(layer, layer.ref_lines[index])
            )
            self.state.dirty = True
        return {"revision": self._bump()}

    def graph_update_refline(self, params: dict[str, Any]) -> dict[str, Any]:
        index = int(params.get("index", 0))
        try:
            panel = int(params.get("panel", 0) or 0)
        except (TypeError, ValueError):
            panel = 0
        if self.demo_mode:
            lines = self.demo["figure"]["reflines"]
            if 0 <= index < len(lines):
                if "value" in params:
                    lines[index]["value"] = float(params["value"])
                if "label" in params:
                    lines[index]["label"] = str(params["label"])
                if "axis" in params:
                    lines[index]["axis"] = (
                        "h" if str(params["axis"]).startswith("h") else "v"
                    )
            return {"revision": self._bump(), "index": index}
        from graphmatrix.core.commands import SetReferenceLineFieldsCommand

        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        layer = graph.layers[max(0, min(panel, len(graph.layers) - 1))]
        if not 0 <= index < len(layer.ref_lines):
            raise BridgeError(f"reference line index out of range: {index}")
        line = layer.ref_lines[index]
        fields: dict[str, Any] = {}
        if "value" in params:
            fields["position"] = float(params["value"])
        if "label" in params:
            fields["label"] = str(params["label"])
        if "axis" in params:
            fields["orientation"] = "h" if str(params["axis"]).startswith("h") else "v"
        if "color" in params:
            raw = str(params.get("color") or "#888888").strip()
            fields["color"] = raw if raw.startswith("#") else f"#{raw}"
        if "width" in params:
            with contextlib.suppress(TypeError, ValueError):
                fields["width"] = max(0.1, float(params["width"]))
        if "line_style" in params:
            fields["line_style"] = str(params.get("line_style") or "dash")
        if fields:
            self.state.commands.push(SetReferenceLineFieldsCommand(line, **fields))
            self.state.dirty = True
        return {"revision": self._bump(), "index": index}

    def graph_trim_grid(self, _params: dict[str, Any]) -> dict[str, Any]:
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        if str(graph.graph_type) != "grid":
            raise BridgeError("trim grid requires the grid layout")
        from graphmatrix.core.scripting.graphs import trim_empty_grid

        trim_empty_grid(self.state.project, self.state.commands, graph.name)
        self.state.dirty = True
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

    def _drawings_list(self, graph: Any) -> list[dict[str, Any]]:
        layout = getattr(graph, "layout", None)
        if not isinstance(layout, dict):
            return []
        raw = layout.get("drawings")
        if not isinstance(raw, list):
            return []
        return [dict(item) for item in raw if isinstance(item, dict)]

    def _set_drawings(
        self, graph: Any, entries: list[dict[str, Any]], label: str
    ) -> None:
        import copy as _copy

        layout = _copy.deepcopy(getattr(graph, "layout", {}) or {})
        layout["drawings"] = entries
        self.state.commands.push(SetAttributesCommand(graph, label, layout=layout))
        self.state.dirty = True

    def drawing_add(self, params: dict[str, Any]) -> dict[str, Any]:
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        entries = self._drawings_list(graph)
        existing = {str(e.get("id", "")) for e in entries}
        shape_id = str(params.get("id") or "").strip()
        if not shape_id:
            index = len(entries) + 1
            while f"drawing-{index}" in existing:
                index += 1
            shape_id = f"drawing-{index}"
        kind = str(params.get("kind", "rectangle") or "rectangle").lower()
        x1 = float(params.get("x1", 0.0))
        y1 = float(params.get("y1", 0.0))
        x2 = float(params.get("x2", x1))
        y2 = float(params.get("y2", y1))
        if kind in ("hline", "vline", "text"):
            x2, y2 = x1, y1
        entry = {
            "id": shape_id,
            "kind": kind,
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
            "text": str(params.get("text", "") or ""),
            "font_size": float(params.get("font_size", 12.0) or 12.0),
            "color": str(params.get("color", "#4c8dff") or "#4c8dff"),
            "fill": None if params.get("fill") is None else str(params.get("fill")),
            "fill_opacity": float(params.get("fill_opacity", 0.25) or 0.25),
            "line_width": float(params.get("line_width", 1.5) or 1.5),
            "visible": bool(params.get("visible", True)),
            "locked": bool(params.get("locked", False)),
            "panel": int(params.get("panel", 0) or 0),
            "hatch": str(params.get("hatch", "") or ""),
        }
        entries.append(entry)
        self._set_drawings(graph, entries, "Add drawing")
        return {"revision": self._bump(), "id": shape_id, "kind": kind}

    def drawing_update(self, params: dict[str, Any]) -> dict[str, Any]:
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        shape_id = str(params.get("id", ""))
        entries = self._drawings_list(graph)
        target = None
        for entry in entries:
            if str(entry.get("id")) == shape_id:
                target = entry
                break
        if target is None:
            raise BridgeError(f"no drawing {shape_id!r}")
        for key in (
            "x1",
            "y1",
            "x2",
            "y2",
            "font_size",
            "line_width",
            "fill_opacity",
        ):
            if key in params:
                with contextlib.suppress(TypeError, ValueError):
                    target[key] = float(params[key])
        for key in ("visible", "locked"):
            if key in params:
                target[key] = bool(params[key])
        for key in ("text", "color", "fill", "kind", "hatch"):
            if key in params:
                target[key] = None if params[key] is None else str(params[key])
        if "panel" in params:
            with contextlib.suppress(TypeError, ValueError):
                target["panel"] = int(params["panel"])
        self._set_drawings(graph, entries, "Edit drawing")
        return {"revision": self._bump(), "id": shape_id}

    def drawing_remove(self, params: dict[str, Any]) -> dict[str, Any]:
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        shape_id = str(params.get("id", ""))
        entries = self._drawings_list(graph)
        kept = [entry for entry in entries if str(entry.get("id")) != shape_id]
        if len(kept) == len(entries):
            raise BridgeError(f"no drawing {shape_id!r}")
        self._set_drawings(graph, kept, "Remove drawing")
        return {"revision": self._bump(), "removed": shape_id}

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
                    "role": (
                        "-"
                        if str(getattr(c.col_type, "value", c.col_type)) == "Disregard"
                        else str(getattr(c.col_type, "value", c.col_type))
                    ),
                    "units": c.units,
                    "kind": "Text" if c.data.dtype.kind in "OUS" else "Float64",
                    "has_formula": bool(c.formula),
                    "width": 122.0,
                    "decimals": str(
                        getattr(c, "decimal", None)
                        if getattr(c, "decimal", None) is not None
                        else 4
                    ),
                    "comment": str(getattr(c, "comment", "") or ""),
                    "fill_start": self._fill_props(sheet, i, c)["fill_start"],
                    "fill_stop": self._fill_props(sheet, i, c)["fill_stop"],
                    "fill_step": self._fill_props(sheet, i, c)["fill_step"],
                    "formula": str(c.formula or ""),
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
            if isinstance(getattr(sheet, "cell_formulas", None), dict):
                for dr, row_vals in enumerate(values):
                    width = len(row_vals) if isinstance(row_vals, (list, tuple)) else 1
                    for dc in range(max(1, width)):
                        key = f"{column_letter(col + dc)}{row + dr + 1}"
                        sheet.cell_formulas.pop(key, None)
            self.state.dirty = True
        width = max((len(r) if isinstance(r, (list, tuple)) else 1) for r in values)
        height = len(values)
        if not self.demo_mode:
            self.ws_ui["selection"] = {
                "row_start": row + 1,
                "row_end": row + height,
                "col_start": col,
                "col_end": col + max(0, width - 1),
                "active_row": row + 1,
                "active_col": col,
                "column_selection": False,
                "selected_columns": [],
            }
            self.ws_ui["active_cell"] = f"{column_letter(col)}{row + 1}"
            first = values[0]
            first_cell = (
                first[0]
                if isinstance(first, (list, tuple)) and first
                else (first if not isinstance(first, (list, tuple)) else "")
            )
            first_text = "" if first_cell is None else str(first_cell)
            self.ws_ui["formula_text"] = first_text
            self.ws_ui["formula_value"] = first_text
        self._record_provenance("command", f"SetCellsCommand · {len(values)} rows")
        return {"revision": self._bump(), "row": row, "col": col, "rows": len(values)}

    def _formula_response(
        self, sheet: Any, column: Any, result: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        from .services import v020 as _v020

        source = self.state.project.source_for(sheet)
        by_col, top = _v020.formula_columns_payload(self, sheet, source, column.name)
        extra = by_col.get(column.name, {})
        result = result or {}
        values_arr = column.float_data()[:200]
        return {
            "revision": self._bump(),
            "column": column.name,
            "formula": str(column.formula or ""),
            "values": [_v020._json_number(v) for v in values_arr],
            "state": result.get("state", extra.get("formula_state", "")),
            "error": result.get("error", extra.get("formula_error", "")),
            "cycle": list(result.get("cycle", extra.get("formula_cycle", [])) or []),
            "ms": float(result.get("ms", top.get("formula_ms", 0.0)) or 0.0),
            "dependencies": list(extra.get("dependencies", [])),
            "dependents": list(extra.get("dependents", [])),
            "used_in": int(extra.get("used_in", 0) or 0),
            "missing_values": int(extra.get("missing_values", 0) or 0),
            "auto_recalculate": bool(extra.get("auto_recalculate", True)),
            "missing_policy": str(extra.get("missing_policy", "propagate")),
            "formula_status_line": str(top.get("formula_status_line", "")),
        }

    def worksheet_formula(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import SetColumnFormulaCommand

        expression = str(params.get("formula", "")).strip()
        if not expression:
            raise BridgeError("worksheet.formula requires 'formula'")
        expression = expression if expression.startswith("=") else f"={expression}"
        if self.demo_mode:
            ws = self.demo["worksheet"]
            ws["formula_text"] = expression
            target = ws["column_props"]["name"]
            ws["column_props"]["formula_display"] = f"= {expression.lstrip('=')}"
            ws.update(
                {
                    "formula_state": "valid",
                    "formula_error": "",
                    "formula_cycle": [],
                    "formula_ms": 0.4,
                    "formula_status_line": "Valid · 0.4 ms",
                    "dependencies": [],
                    "dependents": [],
                    "used_in": 3,
                    "missing_values": 1,
                    "auto_recalculate": True,
                    "missing_policy": "propagate",
                }
            )
            self.ws_ui["formula_text"] = expression
            return {
                "revision": self._bump(),
                "column": target,
                "formula": expression,
                "values": [],
                "state": "valid",
                "error": "",
                "cycle": [],
                "ms": 0.4,
            }
        sheet = self._sheet(params.get("sheet"))
        column_ref = params.get("column", params.get("col", 0))
        column = self._resolve_column(sheet, column_ref)
        col_idx = sheet.columns.index(column)
        cell_mode = (
            params.get("row") is not None
            or params.get("a1") is not None
            or params.get("cell") is not None
        )
        row_idx: int | None = None
        a1 = ""
        if cell_mode:
            raw_row = params.get("row")
            if raw_row is not None:
                row_idx = int(raw_row or 0)
            else:
                ref = params.get("a1") or params.get("cell")
                with contextlib.suppress(Exception):
                    row_idx, col_from_ref = parse_a1(str(ref))
                    if 0 <= col_from_ref < len(sheet.columns):
                        col_idx = col_from_ref
                        column = sheet.columns[col_idx]
            row_idx = max(0, int(row_idx or 0))
            a1 = f"{column_letter(col_idx)}{row_idx + 1}"
        anchor_row = params.get("anchor_row")
        if anchor_row is None:
            if row_idx is not None:
                anchor_row = row_idx + 1
            else:
                active_row = int(
                    (self.ws_ui.get("selection") or {}).get("active_row", 1) or 1
                )
                anchor_row = max(1, active_row)
        auto = params.get("auto_recalculate", params.get("auto"))
        if auto is None:
            auto = bool(getattr(column, "formula_auto", True))
        missing = params.get("missing_policy")
        command = SetColumnFormulaCommand(
            sheet,
            column,
            expression,
            anchor_row=int(anchor_row or 1),
            auto_recalculate=bool(auto),
            missing_policy=missing,
        )
        self.state.commands.push(command)
        self.state.dirty = True
        result = command.result or {}
        self.ws_ui["formula_text"] = expression
        if cell_mode:
            self.ws_ui["selection"] = {
                **self.ws_ui.get("selection", {}),
                "active_row": int(row_idx or 0) + 1,
                "active_col": col_idx,
                "row_start": int(row_idx or 0) + 1,
                "row_end": int(row_idx or 0) + 1,
                "col_start": col_idx,
                "col_end": col_idx,
            }
        payload = self._formula_response(sheet, column, result)
        if cell_mode:
            payload["cell"] = a1
        self._record_provenance(
            "command",
            f"Set formula {a1 or column.name} {expression}",
        )
        return payload

    def worksheet_formula_options(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import SetFormulaOptionsCommand

        if self.demo_mode:
            ws = self.demo["worksheet"]
            if params.get("auto_recalculate") is not None:
                ws["auto_recalculate"] = bool(params["auto_recalculate"])
            if params.get("missing_policy") is not None:
                ws["missing_policy"] = str(params["missing_policy"])
            return {
                "revision": self._bump(),
                "auto_recalculate": ws.get("auto_recalculate", True),
                "missing_policy": ws.get("missing_policy", "propagate"),
            }
        sheet = self._sheet(params.get("sheet"))
        column_ref = params.get("column", params.get("col", 0))
        column = self._resolve_column(sheet, column_ref)
        command = SetFormulaOptionsCommand(
            sheet,
            column,
            auto_recalculate=params.get("auto_recalculate", params.get("auto")),
            missing_policy=params.get("missing_policy"),
        )
        self.state.commands.push(command)
        self.state.dirty = True
        return self._formula_response(sheet, column)

    def worksheet_revert_formula(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import SetColumnFormulaCommand

        if self.demo_mode:
            return {
                "revision": self._bump(),
                "reverted": False,
                "state": "idle",
            }
        sheet = self._sheet(params.get("sheet"))
        column_ref = params.get("column", params.get("col", 0))
        column = self._resolve_column(sheet, column_ref)
        last = str(getattr(column, "formula_last_valid", "") or "").strip()
        if not last:
            raise BridgeError("no last valid formula available to revert to")
        command = SetColumnFormulaCommand(
            sheet,
            column,
            last,
            anchor_row=int(getattr(column, "formula_anchor_row", 1) or 1),
            auto_recalculate=bool(getattr(column, "formula_auto", True)),
            missing_policy=str(getattr(column, "missing_policy", "propagate")),
        )
        self.state.commands.push(command)
        self.state.dirty = True
        self._record_provenance("command", f"Reverted formula on {column.name}")
        payload = self._formula_response(sheet, column, command.result or {})
        payload["reverted"] = True
        return payload

    def worksheet_recalculate(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            return {"revision": self._bump(), "changed": []}
        sheet = self._sheet(params.get("sheet"))
        changed = sheet.recalculate_formulas()
        if changed:
            self.state.dirty = True
        self._bump()
        return {
            "revision": self.revision,
            "changed": changed,
            "formula_ms": float(getattr(sheet, "formula_ms", 0.0) or 0.0),
            "errors": dict(getattr(sheet, "formula_errors", {}) or {}),
            "cycles": {
                k: list(v)
                for k, v in (getattr(sheet, "formula_cycles", {}) or {}).items()
            },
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
            from graphmatrix.core.commands import (
                AddColumnCommand,
                DeleteRowsCommand,
                InsertRowsCommand,
                RemoveColumnCommand,
            )
            from graphmatrix.core.model import Column, ColumnType

            sheet = self._sheet(params.get("sheet"))
            if op == "insert_row":
                self.state.commands.push(InsertRowsCommand(sheet, index, count))
            elif op == "delete_row":
                if sheet.num_rows - count < 1:
                    raise BridgeError("cannot delete all rows — leave at least one")
                self.state.commands.push(DeleteRowsCommand(sheet, index, count))
            elif op == "insert_col":
                if index < 0 or index > sheet.num_columns:
                    index = max(0, min(index, sheet.num_columns))
                raw_name = params.get("name")
                if raw_name is None or str(raw_name).strip() == "":
                    used = set(sheet.column_names)
                    n = sheet.num_columns + 1
                    while f"Y{n}" in used:
                        n += 1
                    name = f"Y{n}"
                else:
                    name = str(raw_name)
                raw_role = params.get("role", params.get("col_type", "Y"))
                ct = str(raw_role or "Y").strip().lower()
                role = {
                    "x": ColumnType.X,
                    "y": ColumnType.Y,
                    "z": ColumnType.Z,
                    "text": ColumnType.TEXT,
                    "label": ColumnType.LABEL,
                    "-": ColumnType.DISREGARD,
                    "disregard": ColumnType.DISREGARD,
                    "date": ColumnType.DATE,
                    "group": ColumnType.GROUP,
                    "yerr": ColumnType.YERR,
                    "xerr": ColumnType.XERR,
                }.get(ct, ColumnType.Y)
                column = Column(
                    name, role, [], units=str(params.get("units", "") or "")
                )
                self.state.commands.push(AddColumnCommand(sheet, column, index=index))
            else:
                if sheet.num_columns <= 1:
                    raise BridgeError("cannot delete the only column")
                idx = max(0, min(index, sheet.num_columns - 1))
                self.state.commands.push(RemoveColumnCommand(sheet, sheet.columns[idx]))
                if idx <= int(
                    self.ws_ui.get("selection", {}).get("active_col", 0) or 0
                ):
                    sel = self.ws_ui.setdefault("selection", {})
                    new_col = max(0, min(idx, sheet.num_columns - 2))
                    sel["active_col"] = new_col
                    sel["col_start"] = new_col
                    sel["col_end"] = new_col
            self.state.dirty = True
        return {"revision": self._bump(), "op": op}

    def worksheet_column_field(self, params: dict[str, Any]) -> dict[str, Any]:
        field = str(params.get("field", "name"))
        value = params.get("value")
        aliases = {
            "decimals": "decimal",
            "unit": "units",
            "type": "col_type",
            "role": "col_type",
        }
        field = aliases.get(field, field)
        if field not in {
            "name",
            "units",
            "comment",
            "decimal",
            "col_type",
            "timezone",
            "date_format",
            "date_locale",
            "formula_auto",
            "missing_policy",
        }:
            raise BridgeError(f"unsupported column field: {field}")
        if field == "col_type":
            from graphmatrix.core.model import ColumnType

            raw = str(value or "Y").strip()
            lookup = {
                "x": "X",
                "y": "Y",
                "z": "Z",
                "text": "Text",
                "label": "Label",
                "-": "Disregard",
                "disregard": "Disregard",
                "date": "Date",
                "group": "Group",
                "yerr": "YErr",
                "xerr": "XErr",
            }
            normalized = lookup.get(raw.lower(), raw)
            try:
                value = ColumnType(normalized)
            except ValueError as exc:
                raise BridgeError(f"invalid column type: {raw!r}") from exc
        elif field == "decimal":
            if value is None or str(value).strip() == "":
                value = None
            else:
                try:
                    value = int(str(value))
                except ValueError as exc:
                    raise BridgeError(f"invalid decimal places: {value!r}") from exc
            if value is not None and not 0 <= value <= 12:
                raise BridgeError("decimal places must be between 0 and 12")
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
        sheet = self._sheet(params.get("sheet"))
        column = self._resolve_column(sheet, params.get("column", 0))
        if field == "name":
            new_name = "" if value is None else str(value).strip()
            if not new_name:
                raise BridgeError("column name must not be empty")
            if new_name != column.name:
                existing = sheet.column(new_name)
                if existing is not None and existing is not column:
                    raise BridgeError(f"column already exists: {new_name}")
                self.state.commands.push(
                    RenameColumnCommand(self.state.project, sheet, column, new_name)
                )
                self.state.dirty = True
            value = new_name
        elif field in ("formula_auto", "missing_policy"):
            from graphmatrix.core.commands import SetFormulaOptionsCommand

            kwargs = (
                {"auto_recalculate": bool(value)}
                if field == "formula_auto"
                else {"missing_policy": str(value or "propagate")}
            )
            self.state.commands.push(SetFormulaOptionsCommand(sheet, column, **kwargs))
            self.state.dirty = True
        else:
            if field in ("timezone", "date_format", "date_locale"):
                value = str(value or "")
            self.state.commands.push(
                SetColumnInfoCommand(sheet, column, **{field: value})
            )
            self.state.dirty = True
        return {
            "revision": self._bump(),
            "field": field,
            "value": str(getattr(value, "value", value)) if value is not None else None,
        }

    def worksheet_fill(self, params: dict[str, Any]) -> dict[str, Any]:
        start = float(params.get("start", 0.0))
        stop = float(params.get("stop", 1.0))
        row = int(params.get("row", 0))
        col = int(params.get("col", 0))
        step_raw = params.get("step")
        count = params.get("count")
        if step_raw is not None and str(step_raw).strip() != "":
            step = float(step_raw)
            if step == 0:
                raise BridgeError("fill step must not be zero")
            span = (stop - start) / step
            if span < -1e-9:
                raise BridgeError("fill step moves away from stop")
            n_values = int(np.floor(span + 1e-9)) + 1
            values_arr = start + step * np.arange(max(1, n_values), dtype=float)
        else:
            n_values = max(1, int(count if count is not None else 50))
            values_arr = np.linspace(start, stop, n_values)
            step = (stop - start) / (n_values - 1) if n_values > 1 else 0.0
        values = list(values_arr)
        result = self.worksheet_set_cells(
            {
                "row": row,
                "col": col,
                "values": [[float(v)] for v in values],
                "sheet": params.get("sheet"),
            }
        )
        if not self.demo_mode:
            sheet = self._sheet(params.get("sheet"))
            if 0 <= col < len(sheet.columns):
                col_name = sheet.columns[col].name
                self.ws_ui.setdefault("fills", {})[f"{sheet.name}:{col_name}"] = {
                    "start": start,
                    "stop": stop,
                    "step": step,
                    "preview": (
                        f"Linear ramp · {len(values)} values · preview "
                        f"{start:g} → {stop:g} step {step:g}"
                    ),
                }
        return result | {
            "values": values,
            "count": len(values),
            "step": step,
            "preview": (
                f"Linear ramp · {len(values)} values · preview "
                f"{start:g} → {stop:g} step {step:g}"
            ),
        }

    def worksheet_plot_columns(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.graph_add_plot(params)

    def _sync_demo_linked(self) -> None:
        """Keep the demo fixture's linked-brushing preview fields current."""
        worksheet = self.demo.get("worksheet")
        if not isinstance(worksheet, dict):
            return
        linked = bool(self.ws_ui.get("linked", False))
        worksheet["linked"] = linked
        sel = self.ws_ui.get("selection") or {}
        rows: list[int] = []
        if linked:
            try:
                total = int(worksheet.get("total_rows", 0) or 0)
                start = int(sel.get("row_start", sel.get("active_row", 1)) or 1)
                end = int(sel.get("row_end", sel.get("active_row", start)) or start)
                if end < start:
                    start, end = end, start
                lo, hi = max(1, start), min(total, end)
                if hi >= lo:
                    rows = list(range(lo, hi + 1))
            except (TypeError, ValueError):
                rows = []
        worksheet["brushed_rows"] = rows
        for plot in self.demo.get("figure", {}).get("plots", []):
            points = plot.get("points") or []
            if rows and points:
                plot["brushed_points"] = [
                    points[row - 1] for row in rows if 0 <= row - 1 < len(points)
                ]
            elif "brushed_points" in plot or rows:
                plot["brushed_points"] = []

    def worksheet_set_linked(self, params: dict[str, Any]) -> dict[str, Any]:
        """Toggle/persist linked brushing for the active worksheet."""

        def _truth(value: Any) -> bool:
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "on", "yes")
            return bool(value)

        if any(key in params for key in ("linked", "value", "on", "enabled")):
            raw = next(
                params[key]
                for key in ("linked", "value", "on", "enabled")
                if key in params
            )
            linked = _truth(raw)
        else:
            linked = not bool(self.ws_ui.get("linked", False))
        self.ws_ui["linked"] = linked
        row_start = int((self.ws_ui.get("selection") or {}).get("row_start", 1) or 1)
        row_end = int(
            (self.ws_ui.get("selection") or {}).get("row_end", row_start) or row_start
        )
        brushed_rows: list[int] = []
        if linked:
            try:
                sheet = self._sheet()
                lo = max(1, min(row_start, row_end))
                hi = min(int(sheet.num_rows), max(row_start, row_end))
                if hi >= lo:
                    brushed_rows = list(range(lo, hi + 1))
            except BridgeError:
                brushed_rows = []
        if self.demo_mode:
            self._sync_demo_linked()
        return {
            "revision": self.revision,
            "linked": linked,
            "brushed_rows": brushed_rows,
        }

    def worksheet_select(self, params: dict[str, Any]) -> dict[str, Any]:
        sel = dict(self.ws_ui.get("selection") or {})
        old_active_row = int(sel.get("active_row", 1) or 1)
        old_active_col = int(sel.get("active_col", 0) or 0)
        for key in (
            "row_start",
            "row_end",
            "col_start",
            "col_end",
            "active_row",
            "active_col",
        ):
            if key in params and params[key] is not None:
                sel[key] = int(params[key])
        active_row = int(sel.get("active_row", 1) or 1)
        active_col = int(sel.get("active_col", 0) or 0)
        if active_row != old_active_row and "row_start" not in params:
            sel["row_start"] = active_row
            sel["row_end"] = active_row
        if active_col != old_active_col and "col_start" not in params:
            sel["col_start"] = active_col
            sel["col_end"] = active_col
        if "column_selection" in params:
            sel["column_selection"] = bool(params["column_selection"])
        elif active_col != old_active_col:
            sel["column_selection"] = False
            sel["selected_columns"] = []
        if "selected_columns" in params and isinstance(
            params["selected_columns"], list
        ):
            sel["selected_columns"] = [int(v) for v in params["selected_columns"]]
        old_sel = self.ws_ui.get("selection") or {}
        changed_cell = int(old_sel.get("active_row", 1) or 1) != int(
            sel.get("active_row", 1) or 1
        ) or int(old_sel.get("active_col", 0) or 0) != int(
            sel.get("active_col", 0) or 0
        )
        if sel:
            self.ws_ui["selection"] = sel
        if "formula_text" in params and params["formula_text"] is not None:
            self.ws_ui["formula_text"] = str(params["formula_text"])
        elif changed_cell:
            self.ws_ui["formula_text"] = ""
        if "formula_value" in params and params["formula_value"] is not None:
            self.ws_ui["formula_value"] = str(params["formula_value"])
        if "linked" in params:
            self.ws_ui["linked"] = bool(params["linked"])
        if self.demo_mode:
            self._sync_demo_linked()
        return {
            "revision": self.revision,
            "selection": sel,
            "linked": bool(self.ws_ui.get("linked", False)),
            "brushed_rows": self._brushed_rows(),
        }

    def worksheet_move_column(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import ReorderColumnsCommand

        sheet = self._sheet(params.get("sheet"))
        if sheet.num_columns <= 1:
            return {"revision": self.revision, "order": sheet.column_names}
        if "to" in params:
            to = int(params["to"])
        elif "direction" in params:
            delta = -1 if str(params["direction"]).startswith("left") else 1
            to = int(params.get("from", params.get("index", 0))) + delta
        else:
            to = int(params.get("to", params.get("index", 0)))
        frm = int(params.get("from", params.get("index", 0)))
        frm = max(0, min(frm, sheet.num_columns - 1))
        to = max(0, min(to, sheet.num_columns - 1))
        if frm != to:
            order = list(sheet.columns)
            column = order.pop(frm)
            order.insert(to, column)
            self.state.commands.push(ReorderColumnsCommand(sheet, order))
            self.state.dirty = True
            sel = self.ws_ui.setdefault("selection", {})
            if int(sel.get("active_col", 0) or 0) == frm:
                sel["active_col"] = to
                sel["col_start"] = to
                sel["col_end"] = to
                sel["selected_columns"] = [to]
        return {
            "revision": self._bump(),
            "order": sheet.column_names,
            "from": frm,
            "to": to,
        }

    def _find_sheet_context(
        self,
        source: str | None = None,
        name: str | None = None,
        book: str | None = None,
    ) -> tuple[Any, Any]:
        project = self.state.project
        raw = source or name
        if raw and "/" in str(raw):
            book_name, sheet_name = str(raw).split("/", 1)
            wb = project.workbook(book_name)
            if wb is not None:
                sheet = wb.sheet(sheet_name)
                if sheet is not None:
                    return wb, sheet
        if raw:
            for wb in project.workbooks:
                sheet = wb.sheet(str(raw))
                if sheet is not None:
                    return wb, sheet
        if book:
            wb = project.workbook(str(book))
            if wb is not None:
                return wb, wb.sheets[0] if wb.sheets else None
        if project.workbooks:
            wb = project.workbooks[0]
            if self.state.active_sheet and "/" in self.state.active_sheet:
                sheet = project.sheet(self.state.active_sheet)
                if sheet is not None:
                    return wb, sheet
            if wb.sheets:
                return wb, wb.sheets[0]
        raise BridgeError("worksheet not found")

    def worksheet_add(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddWorksheetCommand
        from graphmatrix.core.model import Worksheet

        project = self.state.project
        if not project.workbooks:
            raise BridgeError("project has no workbook")
        wb = None
        if params.get("book"):
            wb = project.workbook(str(params["book"]))
        if wb is None:
            wb, _ = self._find_sheet_context(book=None)
        raw_name = str(params.get("name") or "").strip()
        if not raw_name:
            existing = {s.name for b in project.workbooks for s in b.sheets}
            n = 1
            while f"Sheet{n}" in existing:
                n += 1
            raw_name = f"Sheet{n}"
        if wb.sheet(raw_name) is not None:
            raise BridgeError(f"sheet already exists: {raw_name}")
        sheet = Worksheet(raw_name).populate_default_columns()
        self.state.commands.push(AddWorksheetCommand(wb, sheet))
        self.state.active_sheet = f"{wb.name}/{raw_name}"
        self.state.dirty = True
        self.ws_ui = self._default_ws_ui()
        return {
            "revision": self._bump(),
            "name": raw_name,
            "book": wb.name,
            "sheet": f"{wb.name}/{raw_name}",
        }

    def worksheet_remove(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import RemoveWorksheetCommand

        project = self.state.project
        total_sheets = sum(len(b.sheets) for b in project.workbooks)
        if total_sheets <= 1:
            raise BridgeError("cannot delete the only worksheet")
        wb, sheet = self._find_sheet_context(
            params.get("sheet")
            or params.get("source")
            or params.get("name")
            or params.get("old_name"),
            None,
            params.get("book"),
        )
        removed_name = sheet.name
        idx = wb.sheets.index(sheet)
        self.state.commands.push(RemoveWorksheetCommand(wb, sheet))
        self.state.dirty = True
        # Pick the next sheet across the project.
        if wb.sheets:
            next_sheet = wb.sheets[min(idx, len(wb.sheets) - 1)]
            self.state.active_sheet = f"{wb.name}/{next_sheet.name}"
        else:
            next_book = next((b for b in project.workbooks if b.sheets), None)
            if next_book is not None:
                self.state.active_sheet = f"{next_book.name}/{next_book.sheets[0].name}"
            else:
                self.state.active_sheet = None
        return {
            "revision": self._bump(),
            "removed": removed_name,
            "active_sheet": self.state.active_sheet or "",
        }

    def worksheet_rename(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import RenameWorksheetCommand

        wb, sheet = self._find_sheet_context(
            params.get("sheet") or params.get("source") or params.get("old_name"),
            params.get("name") if "new_name" in params else None,
            params.get("book"),
        )
        new_name = str(params.get("new_name") or params.get("name") or "").strip()
        if not new_name:
            raise BridgeError("worksheet.rename requires 'new_name'")
        if new_name == sheet.name:
            return {"revision": self.revision, "name": new_name}
        if wb.sheet(new_name) is not None:
            raise BridgeError(f"sheet already exists: {new_name}")
        old_source = f"{wb.name}/{sheet.name}"
        self.state.commands.push(
            RenameWorksheetCommand(self.state.project, wb, sheet, new_name)
        )
        self.state.dirty = True
        if self.state.active_sheet in (old_source, sheet.name):
            self.state.active_sheet = f"{wb.name}/{new_name}"
        return {
            "revision": self._bump(),
            "name": new_name,
            "sheet": f"{wb.name}/{new_name}",
        }

    def worksheet_duplicate(self, params: dict[str, Any]) -> dict[str, Any]:
        import copy

        from graphmatrix.core.commands import AddWorksheetCommand

        wb, sheet = self._find_sheet_context(
            params.get("sheet") or params.get("source"),
            params.get("name"),
            params.get("book"),
        )
        base = str(params.get("new_name") or f"{sheet.name} copy").strip()
        name = base
        n = 2
        while wb.sheet(name) is not None:
            name = f"{base} {n}"
            n += 1
        clone = copy.deepcopy(sheet)
        clone.name = name
        self.state.commands.push(AddWorksheetCommand(wb, clone))
        self.state.active_sheet = f"{wb.name}/{name}"
        self.state.dirty = True
        return {
            "revision": self._bump(),
            "name": name,
            "sheet": f"{wb.name}/{name}",
        }

    def workbook_add(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import AddWorkbookCommand
        from graphmatrix.core.model import Workbook, Worksheet

        project = self.state.project
        raw = str(params.get("name") or "").strip()
        if not raw:
            n = len(project.workbooks) + 1
            while project.workbook(f"Book{n}") is not None:
                n += 1
            raw = f"Book{n}"
        if project.workbook(raw) is not None:
            raise BridgeError(f"workbook already exists: {raw}")
        sheet_name = str(params.get("sheet") or "").strip()
        if not sheet_name:
            existing = {s.name for b in project.workbooks for s in b.sheets}
            n = len(existing) + 1
            while f"Sheet{n}" in existing:
                n += 1
            sheet_name = f"Sheet{n}"
        wb = Workbook(raw)
        wb.add_sheet(Worksheet(sheet_name).populate_default_columns())
        if params.get("sheet"):
            pass
        self.state.commands.push(AddWorkbookCommand(project, wb))
        self.state.active_sheet = f"{raw}/{sheet_name}"
        self.state.dirty = True
        self.ws_ui = self._default_ws_ui()
        return {
            "revision": self._bump(),
            "name": raw,
            "workbook": raw,
            "sheet": sheet_name,
            "active_sheet": f"{raw}/{sheet_name}",
        }

    def workbook_remove(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import RemoveWorkbookCommand

        project = self.state.project
        name = str(params.get("workbook") or params.get("name") or "")
        wb = project.workbook(name)
        if wb is None:
            raise BridgeError(f"workbook not found: {name}")
        if len(project.workbooks) <= 1 and len(wb.sheets) <= 1:
            raise BridgeError("cannot delete the only worksheet")
        self.state.commands.push(RemoveWorkbookCommand(project, wb))
        self.state.dirty = True
        next_book = next((b for b in project.workbooks if b.sheets), None)
        self.state.active_sheet = (
            f"{next_book.name}/{next_book.sheets[0].name}"
            if next_book is not None
            else None
        )
        return {"revision": self._bump(), "removed": name}

    def workbook_rename(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.commands import RenameWorkbookCommand

        project = self.state.project
        old_name = str(params.get("workbook") or params.get("old_name") or "")
        new_name = str(params.get("new_name") or params.get("name") or "").strip()
        wb = project.workbook(old_name)
        if wb is None:
            raise BridgeError(f"workbook not found: {old_name}")
        if not new_name:
            raise BridgeError("workbook.rename requires 'new_name'")
        if new_name != old_name and project.workbook(new_name) is not None:
            raise BridgeError(f"workbook already exists: {new_name}")
        self.state.commands.push(RenameWorkbookCommand(project, wb, new_name))
        self.state.dirty = True
        if self.state.active_sheet and self.state.active_sheet.startswith(
            f"{old_name}/"
        ):
            suffix = self.state.active_sheet[len(old_name) + 1 :]
            self.state.active_sheet = f"{new_name}/{suffix}"
        return {
            "revision": self._bump(),
            "workbook": new_name,
            "old": old_name,
        }

    def graph_rename(self, params: dict[str, Any]) -> dict[str, Any]:
        project = self.state.project
        old = str(params.get("graph") or params.get("old_name") or "")
        graph = project.graph(old) if old else self.state.active_graph
        if graph is None:
            raise BridgeError(f"graph not found: {old}")
        new_name = str(params.get("new_name") or params.get("name") or "").strip()
        if not new_name:
            raise BridgeError("graph.rename requires 'new_name'")
        if new_name != graph.name and project.graph(new_name) is not None:
            raise BridgeError(f"graph already exists: {new_name}")
        old_name = graph.name
        graph.name = new_name
        if self.state.active_graph_name == old_name:
            self.state.active_graph_name = new_name
        self.state.dirty = True
        return {"revision": self._bump(), "graph": new_name, "old": old_name}

    def graph_duplicate(self, params: dict[str, Any]) -> dict[str, Any]:
        import copy

        from graphmatrix.core.commands import AddGraphCommand

        project = self.state.project
        old = str(params.get("graph") or params.get("name") or "")
        source = project.graph(old) if old else self.state.active_graph
        if source is None:
            raise BridgeError(f"graph not found: {old}")
        clone = copy.deepcopy(source)
        base = str(params.get("new_name") or f"{source.name} copy").strip()
        name = base
        n = 2
        while project.graph(name) is not None:
            name = f"{base} {n}"
            n += 1
        clone.name = name
        self.state.commands.push(AddGraphCommand(project, clone))
        self.state.active_graph_name = name
        self.state.dirty = True
        return {
            "revision": self._bump(),
            "graph": name,
            "old": source.name,
        }

    # -- analysis ------------------------------------------------------------
    def _tool_schemas(self) -> list[dict[str, Any]]:
        from .services.analysis import analysis_tool_schemas

        return analysis_tool_schemas(self)

    def analysis_tools(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"tools": self._tool_schemas()}

    def analysis_select_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        self.analysis_tool_id = str(params.get("id") or "peaks")
        for key, attr in (
            ("selected_tool", "analysis_selected_tool_snapshot"),
            ("form", "analysis_form_snapshot"),
            ("toggles", "analysis_toggles_snapshot"),
        ):
            value = params.get(key)
            if isinstance(value, dict):
                setattr(self, attr, dict(value))
            elif isinstance(value, list):
                setattr(
                    self, attr, [dict(item) for item in value if isinstance(item, dict)]
                )
        return {"revision": self.revision, "tool": self.analysis_tool_id}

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
        try:
            xcol = self._resolve_column(sheet, params.get("x", "X"))
        except BridgeError:
            numeric = [c for c in sheet.columns if c.data.dtype.kind in "fiub"]
            if not numeric:
                raise
            xcol = numeric[0]
        try:
            ycol = self._resolve_column(sheet, params.get("y", "Y"))
        except BridgeError:
            numeric = [
                c
                for c in sheet.columns
                if c.data.dtype.kind in "fiub" and c is not xcol
            ]
            if not numeric:
                raise
            ycol = numeric[0]
        if ycol is xcol:
            numeric = [
                c
                for c in sheet.columns
                if c.data.dtype.kind in "fiub" and c is not xcol
            ]
            if numeric:
                ycol = numeric[0]
        n = min(len(xcol.data), len(ycol.data))
        x = np.asarray(xcol.data[:n], dtype=float)
        y = np.asarray(ycol.data[:n], dtype=float)
        mask = np.isfinite(x) & np.isfinite(y)
        return x[mask].tolist(), y[mask].tolist()

    def analysis_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.analysis import peaks as peaks_module
        from graphmatrix.core.analysis import statistics as stats_module

        tool = str(params.get("tool") or params.get("id") or "peaks").strip().lower()
        self.task_progress("loading", 0.05, f"Loading data for {tool}")
        self._analysis_cancel.clear()
        self._analysis_check_cancelled()
        x, y = self._analysis_points(params)
        if not x:
            raise BridgeError("analysis.run: no numeric data in the selected columns")
        x_arr = np.asarray(x, dtype=float)
        y_arr = np.asarray(y, dtype=float)
        self.task_progress("computing", 0.25, f"Running {tool}")
        self._analysis_check_cancelled()

        def _opt_float(*names: str) -> float | None:
            for name in names:
                if params.get(name) is not None:
                    try:
                        return float(params[name])
                    except (TypeError, ValueError):
                        return None
            return None

        def _opt_int(*names: str) -> int | None:
            val = _opt_float(*names)
            return int(val) if val is not None else None

        def _window() -> tuple[float | None, float | None]:
            return _opt_float("start", "x_min", "x0"), _opt_float("stop", "x_max", "x1")

        if tool in ("peaks", "peak", "peak_analysis"):
            prominence = params.get("prominence")
            distance = params.get("distance")
            width = params.get("width")
            y_work = y_arr.copy()
            # Optional smoothing of the working trace before peak finding.
            smoothing = str(
                params.get("smoothing") or params.get("smooth") or "None"
            ).strip()
            if smoothing and smoothing.lower() not in ("none", "off"):
                from graphmatrix.core.analysis.signal import (
                    smooth_moving_average,
                    smooth_savgol,
                )

                if "moving" in smoothing.lower():
                    sm = smooth_moving_average(x, y_work, window=5)
                else:
                    sm = smooth_savgol(
                        x,
                        y_work,
                        window=_opt_int("window") or 11,
                        order=_opt_int("order") or 3,
                    )
                if "Smoothed" in sm.curves:
                    y_work = np.asarray(sm.curves["Smoothed"][1], dtype=float)
            baseline = str(
                params.get("baseline") or params.get("baseline_method") or "None"
            ).strip()
            if baseline and baseline.lower() not in ("none", "off"):
                from graphmatrix.core.analysis.signal import baseline_correction

                method = "Polynomial"
                low = baseline.lower()
                if "snip" in low or "rubber" in low:
                    method = "Rubber band"
                elif "linear" in low:
                    method = "Linear"
                elif "als" in low:
                    method = "ALS"
                elif "rolling" in low:
                    method = "Rolling ball"
                elif "median" in low:
                    method = "Median"
                with contextlib.suppress(Exception):
                    bl = baseline_correction(x, y_work, method=method)
                    base_curve = bl.curves.get("Baseline")
                    if base_curve is not None:
                        base_y = np.asarray(base_curve[1], dtype=float)
                        if base_y.size == y_work.size:
                            y_work = y_work - base_y
            if params.get("subtract_baseline"):
                y_work = y_work - float(np.nanmin(y_work))
            if params.get("negative"):
                y_work = -y_work
            result = peaks_module.find_peaks_result(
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
            # Keep the analysed trace available so peaks can always be
            # overlaid/plotted even when only one peak was detected.
            result.curves["Signal"] = (x_arr, y_arr)
            if result.parameters == [] and params.get("detect"):
                result.notes = (
                    f"{result.notes} Detect: {params.get('detect')}."
                ).strip()
        elif tool in ("describe", "descriptive", "descriptive_statistics"):
            from graphmatrix.core.analysis.descriptive import summarize

            confidence = _opt_float("confidence", "cl")
            quantiles = params.get(
                "quantiles", params.get("quantile_count", params.get("quantile"))
            )
            if isinstance(quantiles, str):
                text = quantiles.strip()
                try:
                    quantiles = int(float(text))
                except ValueError:
                    quantiles = [
                        float(part)
                        for part in text.replace(";", ",").split(",")
                        if part.strip()
                    ]
            elif isinstance(quantiles, float) and quantiles.is_integer():
                quantiles = int(quantiles)
            result = summarize(
                y,
                str(params.get("y", "Y")),
                cl=0.95 if confidence is None else confidence,
                quantiles=quantiles,
            )
        elif tool in ("linear", "linear_regression"):
            from graphmatrix.core.analysis.regression import linear_fit

            x_min, x_max = _window()
            confidence = _opt_float("confidence", "cl")
            fit_raw = str(params.get("fit") or "").strip().lower()
            result = linear_fit(
                x,
                y,
                x_min=x_min,
                x_max=x_max,
                confidence=0.95 if confidence is None else confidence,
                through_origin=("origin" in fit_raw),
            )
        elif tool in ("correlate", "correlation"):
            method_raw = str(
                params.get("method") or params.get("correlate") or "pearson"
            ).lower()
            method = (
                "spearman"
                if "spearman" in method_raw or "rank" in method_raw
                else "pearson"
            )
            result = stats_module.correlation(x, y, method=method)
            threshold = _opt_float("threshold", "alpha")
            if threshold is not None and result.summary.get("p-value") is not None:
                p_value = float(result.summary["p-value"])
                significant = p_value < threshold
                result.summary["Threshold"] = float(threshold)
                result.summary["Significant"] = 1.0 if significant else 0.0
                detail = "significant" if significant else "not significant"
                result.notes = (
                    f"{result.notes + ' · ' if result.notes else ''}"
                    f"{detail} at significance threshold {threshold:g} "
                    f"(p = {p_value:.4g})"
                )
            elif threshold is not None:
                result.notes = (
                    f"{result.notes + ' · ' if result.notes else ''}"
                    f"significance threshold {threshold:g}"
                )
        elif tool in ("histogram", "hist"):
            bins = 20
            mode_raw = None
            for key in ("bins_mode", "bin_mode", "bin_selector", "bins_select"):
                if params.get(key) is not None:
                    mode_raw = str(params[key])
                    break
            bins_param = params.get("bins")
            if mode_raw is None and isinstance(bins_param, str):
                text = bins_param.strip()
                try:
                    float(text)
                except ValueError:
                    mode_raw = text
            count_raw = None
            for key in ("bin_count", "bins_count", "num_bins", "bin count"):
                if params.get(key) is not None:
                    count_raw = params.get(key)
                    break
            if count_raw is None and bins_param is not None:
                if isinstance(bins_param, (int, float)) and not isinstance(
                    bins_param, bool
                ):
                    count_raw = bins_param
                elif isinstance(bins_param, str):
                    with contextlib.suppress(ValueError):
                        count_raw = int(float(bins_param.strip()))
            mode_key = " ".join(
                str(mode_raw or "").strip().lower().replace("–", "-").split()
            )
            if mode_key in ("manual", "bin count", "custom", "manual / bin count"):
                try:
                    bins = max(
                        1, int(float(count_raw if count_raw is not None else 20))
                    )
                except (TypeError, ValueError):
                    bins = 20
            elif mode_key in ("sturges", "scott", "fd", "freedman-diaconis"):
                mode = "fd" if "fd" in mode_key or "freedman" in mode_key else mode_key
                bins = mode
            elif mode_key in ("auto", "sqrt", "rice", "doane", "stone"):
                bins = mode_key
            elif count_raw is not None:
                try:
                    bins = max(1, int(float(count_raw)))
                except (TypeError, ValueError):
                    bins = 20
            elif mode_raw:
                try:
                    bins = max(1, int(float(mode_raw)))
                except (TypeError, ValueError):
                    bins = "sturges"
            else:
                bins = "sturges"
            result = stats_module.histogram(y, bins=bins)
        elif tool in ("surface_fit", "3d_fit", "3d_surface_fit", "surface"):
            from graphmatrix.core.analysis.surface import fit_surface

            z_name = params.get("z") or params.get("z_column")
            sheet_obj = self._sheet(params.get("sheet"))
            if z_name is None and sheet_obj is not None:
                zcol_guess = next(
                    (
                        c
                        for c in sheet_obj.columns
                        if c.col_type.value == "Z"
                        and c.name not in (params.get("x"), params.get("y"))
                    ),
                    None,
                )
                z_name = zcol_guess.name if zcol_guess is not None else None
                if z_name is None and sheet_obj.columns:
                    z_name = sheet_obj.columns[-1].name
            zcol = self._resolve_column(sheet_obj, z_name)
            z_values = zcol.float_data()
            n = min(x_arr.size, y_arr.size, z_values.size)
            if n < 4:
                raise BridgeError("surface_fit needs at least 4 X/Y/Z points")
            result = fit_surface(
                x_arr[:n],
                y_arr[:n],
                z_values[:n],
                model=str(params.get("model") or "Gaussian + plane"),
                grid_n=max(3, int(params.get("grid_n", 21) or 21)),
            )
        elif tool in ("nls", "nonlinear", "fit", "nonlinear_fit"):
            from graphmatrix.core.analysis.fitting import available_models, fit_model

            model_raw = str(
                params.get("model") or params.get("method") or "Gaussian"
            ).strip()
            lookup = {
                "".join(ch for ch in name.lower() if ch.isalnum()): name
                for name in available_models()
            }
            key = "".join(ch for ch in model_raw.lower() if ch.isalnum())
            aliases = {
                "pseudovoigt": "Pseudo-Voigt",
                "pseudovoigtprofile": "Pseudo-Voigt",
                "voigt": "Pseudo-Voigt",
            }
            if key in aliases:
                model_name = aliases[key]
            elif key in lookup:
                model_name = lookup[key]
            else:
                model_name = next(
                    (name for k, name in lookup.items() if key and key in k),
                    model_raw or "Gaussian",
                )
            loss = str(params.get("loss") or "linear").strip()
            max_iterations = _opt_int(
                "max_iterations", "max_iter", "max_nfev", "maxiter"
            )
            x_min, x_max = _window()
            result = fit_model(
                model_name,
                x,
                y,
                x_min=x_min,
                x_max=x_max,
                loss=loss,
                max_nfev=max_iterations,
            )
            result.summary.setdefault("Model", model_name)
        elif tool in ("slope", "slope_between", "range_slope"):
            from graphmatrix.core.analysis.ranged import slope_between

            window_mode = str(params.get("window") or "").strip().lower()
            if "full" in window_mode or "entire" in window_mode:
                x_min, x_max = None, None
            else:
                x_min, x_max = _window()
            result = slope_between(x, y, x_min, x_max)
        elif tool in ("deconv", "deconvolution"):
            from graphmatrix.core.analysis.deconvolution import deconvolve_auto

            detect = str(
                params.get("detect")
                or params.get("kind")
                or params.get("model")
                or "gaussian"
            ).lower()
            kind = "lorentzian" if "lorentz" in detect else "gaussian"
            max_peaks = _opt_int("max_peaks", "peaks") or 4
            prominence = _opt_float("prominence")
            distance = _opt_int("distance")
            width = _opt_float("width")
            result = deconvolve_auto(
                x,
                y,
                max_peaks=max(1, max_peaks),
                kind=kind,
                prominence=prominence,
                distance=distance,
                width=width,
            )
        elif tool in ("anova", "anova_oneway", "ttest", "t_test"):
            groups = params.get("groups")
            test_name = str(
                params.get("test") or params.get("method") or "one-way anova"
            ).lower()
            if isinstance(groups, list) and groups:
                arrays = [np.asarray(g, dtype=float) for g in groups]
            else:
                split = len(y_arr) // 2
                arrays = [y_arr[:split], y_arr[split:]] if split >= 2 else [y_arr]
            if "paired" in test_name and len(arrays) >= 2:
                result = stats_module.ttest_rel(arrays[0], arrays[1])
            elif (
                "one-sample" in test_name
                or "1-sample" in test_name
                or "one sample" in test_name
            ):
                popmean = _opt_float("popmean", "mu") or 0.0
                result = stats_module.ttest_1samp(y_arr, popmean)
            elif "t-test" in test_name or "ttest" in test_name or "t test" in test_name:
                if len(arrays) < 2:
                    split = len(y_arr) // 2
                    arrays = [y_arr[:split], y_arr[split:]]
                result = stats_module.ttest_ind(arrays[0], arrays[1])
            else:
                result = stats_module.anova_oneway(arrays)
            alpha = _opt_float("alpha")
            if alpha is not None and result.summary.get("p-value") is not None:
                result.notes = (
                    f"Significant at {alpha:g}"
                    if result.summary["p-value"] < alpha
                    else f"Not significant at {alpha:g}"
                )
        elif tool in ("batch", "batch_analysis", "batch_stats"):
            from graphmatrix.core.analysis.descriptive import batch_summary

            scope = str(params.get("scope") or "All sheets").strip().lower()
            max_rows = _opt_int("max_rows")
            selected_sheets = None
            if "active" in scope or "current" in scope or "this sheet" in scope:
                selected_sheets = [self._sheet(params.get("sheet"))]
            elif "workbook" in scope:
                active_sheet = self._sheet(params.get("sheet"))
                for book in self.state.project.workbooks:
                    if any(sheet is active_sheet for sheet in book.sheets):
                        selected_sheets = list(book.sheets)
                        break
            result = batch_summary(
                self.state.project,
                sheets=selected_sheets,
                max_rows=max_rows,
            )
        elif tool in ("smooth", "smoothing", "signals", "signal", "signal_processing"):
            from graphmatrix.core.analysis.signal import operations, run_operation

            method = str(
                params.get("operation")
                or params.get("method")
                or "Smooth (Savitzky-Golay)"
            )
            normalized = (
                method.strip()
                .lower()
                .replace("–", "-")
                .replace("—", "-")
                .replace("−", "-")
                .replace("_", "-")
            )
            normalized = " ".join(normalized.split())
            alias_map = {
                "savitzky-golay": "Smooth (Savitzky-Golay)",
                "savitzky golay": "Smooth (Savitzky-Golay)",
                "savgol": "Smooth (Savitzky-Golay)",
                "smooth": "Smooth (Savitzky-Golay)",
                "smoothing": "Smooth (Savitzky-Golay)",
                "smooth (savitzky-golay)": "Smooth (Savitzky-Golay)",
                "moving average": "Moving Average",
                "movingaverage": "Moving Average",
                "moving": "Moving Average",
                "low-pass filter": "Low-pass Filter",
                "low pass filter": "Low-pass Filter",
                "low-pass": "Low-pass Filter",
                "lowpass": "Low-pass Filter",
                "high-pass filter": "High-pass Filter",
                "high pass filter": "High-pass Filter",
                "high-pass": "High-pass Filter",
                "highpass": "High-pass Filter",
                "fft spectrum": "FFT Spectrum",
                "fft": "FFT Spectrum",
                "spectrum": "FFT Spectrum",
                "derivative": "Derivative",
                "differentiate": "Derivative",
                "integrate": "Integrate",
                "integration": "Integrate",
                "interpolate": "Interpolate",
                "interpolation": "Interpolate",
                "baseline (polynomial)": "Baseline (polynomial)",
                "baseline polynomial": "Baseline (polynomial)",
                "polynomial baseline": "Baseline (polynomial)",
                "baseline (linear)": "Baseline (linear)",
                "baseline linear": "Baseline (linear)",
                "linear baseline": "Baseline (linear)",
                "baseline (als)": "Baseline (ALS)",
                "baseline als": "Baseline (ALS)",
                "als": "Baseline (ALS)",
                "baseline (rolling ball)": "Baseline (rolling ball)",
                "baseline rolling ball": "Baseline (rolling ball)",
                "rolling ball": "Baseline (rolling ball)",
                "baseline (rubber band)": "Baseline (rubber band)",
                "baseline rubber band": "Baseline (rubber band)",
                "rubber band": "Baseline (rubber band)",
                "baseline (median)": "Baseline (median)",
                "baseline median": "Baseline (median)",
                "median": "Baseline (median)",
            }
            canonical_operations = {op.lower(): op for op in operations()}
            operation = (
                alias_map.get(normalized)
                or canonical_operations.get(normalized)
                or method
            )
            if normalized in ("baseline", "baseline correction"):
                operation = "Baseline"
            baseline_method = params.get("baseline_method")
            if operation == "Baseline" and not baseline_method:
                baseline_method = "Polynomial"
            result = run_operation(
                operation,
                x,
                y,
                window=max(1, _opt_int("window") or 11),
                order=max(0, _opt_int("order") if _opt_int("order") is not None else 3),
                cutoff=float(params.get("cutoff", 1.0) or 1.0),
                points=max(2, _opt_int("points") or 200),
                lam=float(params.get("lam", 1e5) or 1e5),
                baseline_method=baseline_method,
            )
        else:
            result = (
                stats_module.correlation(x, y, method="pearson")
                if tool
                else stats_module.correlation(x, y)
            )
        self.task_progress("formatting", 0.85, "Building result tables")
        self._analysis_check_cancelled()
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

        def _json_number(value: Any) -> float | None:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return number if np.isfinite(number) else None

        payload = {
            "revision": self.revision,
            "tool": tool,
            "kind": result.kind,
            "title": result.title,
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
                for k, v in result.summary.items()
            },
            "tables": result.tables,
            "parameters": [
                {
                    "name": p.name,
                    "value": _json_number(p.value),
                    "error": None if p.error is None else _json_number(p.error),
                    "ci95": (
                        None
                        if getattr(p, "ci95", None) is None
                        else _json_number(p.ci95)
                    ),
                    "description": p.description,
                }
                for p in result.parameters
            ],
            "curves": {
                name: {
                    "x": [_json_number(v) for v in np.asarray(xs).ravel()],
                    "y": [_json_number(v) for v in np.asarray(ys).ravel()],
                }
                for name, (xs, ys) in result.curves.items()
            },
            "surfaces": _v020.json_safe(getattr(result, "surfaces", {}) or {}),
            "notes": result.notes,
        }
        self.last_analysis = payload
        self.analysis_history.append(payload)
        if len(self.analysis_history) > 50:
            del self.analysis_history[:-50]
        self._record_provenance(
            "analysis",
            f"{result.title} · {len(result.tables.get('Peaks', [])) - 1 if result.tables.get('Peaks') else 0} peaks",
        )
        return payload

    def analysis_cancel(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._analysis_cancel.set()
        cancelled: list[int] = []
        scheduler = self.scheduler
        if scheduler is not None:
            with contextlib.suppress(Exception):
                result = scheduler.cancel_methods({"analysis.run"})
                cancelled = list(result.get("task_ids", []))
                return {
                    "cancelled": bool(result.get("cancelled")),
                    "task_ids": cancelled,
                    "running": bool(result.get("cancelled")),
                    "revision": self.revision,
                }
        return {
            "cancelled": False,
            "task_ids": [],
            "running": False,
            "revision": self.revision,
        }

    def task_status(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.scheduler is None:
            raise BridgeError("request scheduler is unavailable")
        return dict(self.scheduler.status(int(params.get("task_id", 0))))

    def task_cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.scheduler is None:
            raise BridgeError("request scheduler is unavailable")
        raw = params.get("task_id")
        task_id = None if raw is None else int(raw)
        return dict(self.scheduler.cancel(task_id))

    def task_list(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.scheduler is None:
            return {"tasks": [], "pending": 0, "revision": self.revision}
        return dict(self.scheduler.list_tasks())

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
    def _script_dir(self) -> Path:
        return Path.home() / ".config" / "graphmatrix" / "scripts"

    def _console_script_cards(self) -> list[dict[str, Any]]:
        directory = self._script_dir()
        cards: list[dict[str, Any]] = []
        macro_names = {m.get("name") for m in self.macros if isinstance(m, dict)}
        if directory.is_dir():
            for path in sorted(directory.glob("*.py")):
                try:
                    text = path.read_text(encoding="utf-8")
                except OSError:
                    continue
                is_macro = "GraphMatrix macro" in text
                kind = "macro" if is_macro else "script"
                cards.append(
                    {
                        "name": path.name,
                        "meta": f"{kind} · {path.stat().st_size} B",
                        "kind": kind,
                        "active": False,
                        "playable": True,
                    }
                )
        for macro in self.macros:
            name = str(macro.get("name", ""))
            path = Path(str(macro.get("path", "")))
            if name and not any(c["name"] == name for c in cards):
                cards.append(
                    {
                        "name": name,
                        "meta": f"macro · {path}",
                        "kind": "macro",
                        "active": False,
                        "playable": path.is_file(),
                    }
                )
        _ = macro_names
        return cards

    def console_script_create(self, params: dict[str, Any]) -> dict[str, Any]:
        directory = self._script_dir()
        directory.mkdir(parents=True, exist_ok=True)
        raw = str(params.get("name") or "").strip()
        if not raw:
            n = 1
            while (directory / f"script_{n}.py").exists():
                n += 1
            raw = f"script_{n}.py"
        if not raw.endswith(".py"):
            raw += ".py"
        path = directory / raw
        code = str(
            params.get("code")
            or "# GraphMatrix script\n# Use api.* and np in the console namespace.\n"
        )
        path.write_text(code, encoding="utf-8")
        return {
            "revision": self._bump(),
            "name": path.name,
            "path": str(path),
            "folder": str(directory),
        }

    def console_script_save(self, params: dict[str, Any]) -> dict[str, Any]:
        directory = self._script_dir()
        directory.mkdir(parents=True, exist_ok=True)
        name = str(params.get("name") or "script.py")
        if not name.endswith(".py"):
            name += ".py"
        path = Path(str(params.get("path") or (directory / name))).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(params.get("code") or ""), encoding="utf-8")
        return {"revision": self._bump(), "name": path.name, "path": str(path)}

    def console_script_delete(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or params.get("path") or "")
        path = Path(name).expanduser()
        if not path.is_absolute():
            path = self._script_dir() / path
        if path.is_file():
            path.unlink()
            return {"revision": self._bump(), "removed": path.name}
        raise BridgeError(f"script not found: {path}")

    def _console_namespace(self) -> dict[str, Any]:
        if self.console_ns is None:
            api = _ConsoleAPI(self)
            self.console_ns = make_namespace(api)
            self.console_ns["__name__"] = "__graphmatrix_console__"
        else:
            # Keep the namespace aliases bound to the live project/stack.
            api = self.console_ns.get("api")
            if isinstance(api, _ConsoleAPI):
                self.console_ns["project"] = self.state.project
                with contextlib.suppress(Exception):
                    self.state.project._commands = self.state.commands
        return self.console_ns

    @staticmethod
    def _async_raise(thread_id: int | None, exc_type: type[BaseException]) -> None:
        if thread_id is None:
            return
        try:
            result = ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_ulong(thread_id), ctypes.py_object(exc_type)
            )
            if result > 1:
                ctypes.pythonapi.PyThreadState_SetAsyncExc(
                    ctypes.c_ulong(thread_id), None
                )
        except Exception:  # noqa: BLE001, S110 - best effort (PyPy etc.)
            pass

    def console_run(self, params: dict[str, Any]) -> dict[str, Any]:
        code = str(params.get("code", ""))
        if not code.strip():
            self._console_started.set()
            revision = self._bump()
            result = {
                "stdout": "",
                "stderr": "",
                "error": None,
                "result": None,
                "elapsed_ms": 0.0,
                "points": "–",
                "revision": revision,
                "interrupted": False,
            }
            result["snapshot"] = self.snapshot_full()
            return result
        ns = self._console_namespace()
        stdout = io.StringIO()
        stderr = io.StringIO()
        result_box: dict[str, Any] = {}
        done = threading.Event()
        self._console_cancel.clear()
        self._console_started.clear()
        started = time.perf_counter()
        real_sleep = time.sleep

        def cancellable_sleep(seconds: float) -> None:
            try:
                duration = float(seconds)
            except (TypeError, ValueError):
                duration = 0.0
            if duration <= 0:
                return
            deadline = time.monotonic() + duration
            while True:
                if self._console_cancel.is_set():
                    raise _ConsoleInterrupted()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                real_sleep(min(remaining, 0.02))

        def worker() -> None:
            self._console_worker_id = threading.get_ident()
            self._console_running = True
            self._console_started.set()

            def trace(frame: Any, event: str, arg: Any):
                if self._console_cancel.is_set():
                    raise _ConsoleInterrupted()
                return trace

            sys.settrace(trace)
            try:
                with (
                    contextlib.redirect_stdout(stdout),
                    contextlib.redirect_stderr(stderr),
                ):
                    try:
                        compiled = compile(code, "<console>", "eval")
                    except SyntaxError:
                        compiled = compile(code, "<console>", "exec")
                        exec(compiled, ns, ns)  # noqa: S102 - user console by design
                    else:
                        value = eval(compiled, ns, ns)  # noqa: S307 - user console by design
                        result_box["value"] = value
                        if value is not None:
                            result_box["result"] = repr(value)
            except _ConsoleInterrupted:
                result_box["interrupted"] = True
            except BaseException as exc:  # noqa: BLE001 - report, don't kill bridge
                result_box["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                sys.settrace(None)
                self._console_running = False
                self._console_worker_id = None
                done.set()

        time.sleep = cancellable_sleep  # type: ignore[assignment]
        worker_thread = threading.Thread(
            target=worker, name="gm-console-exec", daemon=True
        )
        try:
            worker_thread.start()
            interrupted = False
            while not done.wait(0.01):
                if self._console_cancel.is_set():
                    interrupted = True
                    break
            if interrupted:
                self._async_raise(worker_thread.ident, _ConsoleInterrupted)
                done.wait(0.25)
            if result_box.get("interrupted"):
                interrupted = True
        finally:
            time.sleep = real_sleep  # type: ignore[assignment]
        elapsed = (time.perf_counter() - started) * 1000.0
        output = stdout.getvalue()
        error: str | None = result_box.get("error")
        value_for_points = result_box.get("value")
        result_repr: str | None = result_box.get("result")
        if interrupted:
            error = "ConsoleInterrupted: execution interrupted"
            result_repr = None
            value_for_points = None
        elif result_box.get("interrupted") and error is None:
            error = "ConsoleInterrupted: execution interrupted"
        self.console_last_ms = f"{elapsed:.0f} ms"
        points_text = "–"
        if value_for_points is not None:
            try:
                length = len(value_for_points)
            except TypeError:
                length = 1
            points_text = f"{length} pts"
        self.console_last_points = points_text
        blocks = self.console_transcript
        blocks.append(
            {
                "kind": "command",
                "lines": code.splitlines() or [""],
                "cont": False,
            }
        )
        if error is not None:
            blocks.append({"kind": "error", "text": f"✗ {error}"})
        elif result_repr is not None:
            blocks.append({"kind": "command", "lines": [result_repr], "cont": False})
        if output.strip():
            blocks.append(
                {
                    "kind": "command",
                    "lines": output.rstrip("\n").splitlines(),
                    "cont": False,
                }
            )
        if error is None and result_repr is None and not output.strip():
            blocks.append({"kind": "success", "text": f"Ran in {elapsed:.1f} ms"})
        self.console_history.insert(0, {"command": code})
        del self.console_history[24:]
        if self.demo_mode:
            transcript = self.demo["console"]["transcript"]
            block_cmd = {
                "kind": "command",
                "lines": code.splitlines() or [""],
                "cont": False,
            }
            transcript.append(block_cmd)
            if error:
                transcript.append({"kind": "error", "text": f"✗ {error}"})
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
        self._record_provenance("console", f"console.run · {elapsed:.0f} ms")
        revision = self._bump()
        response = {
            "stdout": output,
            "stderr": stderr.getvalue(),
            "error": error,
            "result": result_repr,
            "elapsed_ms": round(elapsed, 3),
            "points": points_text,
            "revision": revision,
            "interrupted": bool(interrupted),
        }
        response["snapshot"] = self.snapshot_full()
        return response

    def console_clear(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.console_transcript = []
        self.console_history = []
        self.console_suggestions = []
        self.console_input = ""
        self.console_cursor_line = 1
        self.console_cursor_col = 0
        if self.demo_mode:
            self.demo["console"]["transcript"] = []
            self.demo["console"]["history"] = []
            self.demo["console"]["suggestions"] = []
            self.demo["console"]["input"] = ""
        return {"revision": self._bump(), "cleared": True}

    def console_interrupt(self, _params: dict[str, Any]) -> dict[str, Any]:
        was_running = bool(self._console_running)
        self._console_cancel.set()
        return {"interrupted": True, "running": was_running}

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
        items = [
            {"name": name, "kind": "method"}
            for name in candidates
            if name.startswith(prefix)
        ]
        self.console_suggestions = items
        return {"items": items}

    def console_variables(self, _params: dict[str, Any]) -> dict[str, Any]:
        # Do not create the console namespace (and import scipy) until the
        # console is actually used; snapshots only need the variable list.
        if not self.demo_mode and self.console_ns is None:
            return {"variables": []}
        ns = self._console_namespace()
        reserved = {
            "np",
            "numpy",
            "api",
            "project",
            "scipy",
            "math",
            "Project",
            "Workbook",
            "Worksheet",
            "Column",
            "ColumnType",
            "Graph",
            "PlotSpec",
            "PlotStyle",
            "Layer",
            "AxisScale",
            "ReferenceLine",
            "Annotation",
            "LINE_STYLES",
        }
        items = []
        for name, value in sorted(ns.items()):
            if name.startswith("_") or name in reserved:
                continue
            items.append({"name": name, "type": type(value).__name__})
        return {"variables": items}

    def console_scripts(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            return {"scripts": [dict(s) for s in self.demo["console"]["scripts"]]}
        return {
            "scripts": self._console_script_cards(),
            "folder": str(self._script_dir()),
        }

    def console_run_script(self, params: dict[str, Any]) -> dict[str, Any]:
        path = Path(str(params.get("path", ""))).expanduser()
        if not path.is_file():
            raise BridgeError(f"script not found: {path}")
        code = path.read_text(encoding="utf-8")
        return self.console_run({"code": code})

    def macro_record(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._install_command_recorder()
        self.macro_recording = True
        self.macro_buffer = []
        self.macro_entries = []
        return {"recording": True}

    def macro_stop(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.macro_recording = False
        return {
            "commands": list(self.macro_buffer),
            "entries": [dict(entry) for entry in self.macro_entries],
            "count": len(self.macro_buffer),
        }

    def macro_save(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", "macro"))
        raw_path = str(params.get("path", f"{name}.py"))
        if not raw_path.endswith(".py"):
            raw_path += ".py"
        path = Path(raw_path).expanduser()
        raw_commands = params.get("commands")
        if isinstance(raw_commands, list) and raw_commands:
            lines = [str(line) for line in raw_commands]
        else:
            lines = list(self.macro_buffer)
        body = "\n\n".join(lines).strip("\n")
        if not body:
            body = "# empty macro"
        text = (
            "from graphmatrix.core.scripting import GraphMatrixAPI  # noqa: F401\n"
            "import numpy as np\n"
            f"# GraphMatrix macro: {name}\n\n" + body
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        source = text + "\n"
        try:
            compile(source, str(path), "exec")
        except SyntaxError as exc:
            raise BridgeError(f"macro is not valid Python: {exc}") from exc
        path.write_text(source, encoding="utf-8")
        self.macros = [m for m in self.macros if m.get("name") != name]
        self.macros.append(
            {
                "name": name,
                "path": str(path),
                "commands": lines,
                "entries": [dict(entry) for entry in self.macro_entries],
            }
        )
        return {"path": str(path), "commands": len(lines), "count": len(lines)}

    def macro_run(self, params: dict[str, Any]) -> dict[str, Any]:
        code = params.get("code")
        if code:
            result = self.console_run({"code": str(code)})
            result["ran"] = True
            return result
        path = Path(str(params.get("path", ""))).expanduser()
        if not path.is_file():
            raise BridgeError(f"macro script not found: {path}")
        result = self.console_run({"code": path.read_text(encoding="utf-8")})
        result["ran"] = True
        result["path"] = str(path)
        return result

    # -- timeline / versions -------------------------------------------------
    def timeline_state(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode:
            timeline = self.demo["timeline"]
            timeline["versions"] = list(self.versions)
            return {"revision": self.revision, "timeline": timeline}
        timeline = self._timeline_from_state(self.demo["timeline"])
        return {"revision": self.revision, "timeline": timeline}

    def timeline_goto(self, params: dict[str, Any]) -> dict[str, Any]:
        raw = params.get("step", params.get("node", params.get("id")))
        if self.demo_mode:
            number = str(raw if raw is not None else "18")
            steps = self.demo["timeline"]["steps"]
            found = False
            for step in steps:
                if step["number"] == number:
                    found = True
                step["tag"] = (
                    "CURRENT" if step["number"] == number else step.get("tag", "")
                )
                if step["number"] == number:
                    step["state"] = "current"
                elif step.get("state") == "current":
                    step["state"] = "past"
            if not found:
                raise BridgeError(f"unknown timeline step: {number}")
            self._record_provenance("command", f"Timeline goto step {number}")
            revision = self._bump()
            return {
                "revision": revision,
                "timeline": self.demo["timeline"],
                "snapshot": self.snapshot_full(),
            }
        stack = self.state.commands
        try:
            node_id = int(raw if raw is not None else stack.current_id)
        except (TypeError, ValueError) as exc:
            raise BridgeError(f"invalid timeline step: {raw!r}") from exc
        try:
            stack.goto(node_id)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc
        self.state.dirty = True
        self._record_provenance("command", f"Timeline goto step {node_id}")
        self._bump()
        timeline = self._timeline_from_state(self.demo["timeline"])
        timeline["selected"]["number"] = node_id
        return {
            "revision": self.revision,
            "timeline": timeline,
            "snapshot": self.snapshot_full(),
        }

    def versions_create(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or f"v1.{len(self.versions) + 1}")
        project = self.state.project
        stack = self.state.commands
        default_step = int(getattr(stack.current, "id", 0) or 0)
        step = int(params.get("step", default_step) or default_step)
        when = time.strftime("Today %H:%M") + f" · step {step}"
        if self.demo_mode:
            version = {
                "name": name,
                "when": when,
                "step": step,
                "current": True,
            }
            for existing in self.versions:
                existing["current"] = False
            self.versions.insert(0, version)
            self.demo["timeline"]["versions"] = list(self.versions)
            return {"revision": self._bump(), "version": version}
        if any(v.get("name") == name for v in project.versions):
            raise BridgeError(f"version {name!r} already exists")
        version = project.create_version(name)
        version["step"] = step
        version["when"] = when
        for existing in project.versions:
            existing["current"] = existing.get("name") == name
        self.state.dirty = True
        self.versions = list(project.versions)
        return {
            "revision": self._bump(),
            "version": {
                "name": name,
                "when": when,
                "step": step,
                "current": True,
            },
        }

    def versions_restore(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", ""))
        if self.demo_mode:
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
        project = self.state.project
        try:
            project.restore_version(name)
        except KeyError as exc:
            raise BridgeError(f"version not found: {name}") from exc
        # Keep editor pointers valid after rewinding the project.
        if project.graphs:
            if project.graph(project.graphs[0].name) is None or (
                self.state.active_graph_name
                and project.graph(self.state.active_graph_name) is None
            ):
                self.state.active_graph_name = project.graphs[0].name
        else:
            self.state.active_graph_name = None
        sheets = [f"{b.name}/{s.name}" for b in project.workbooks for s in b.sheets]
        if self.state.active_sheet not in sheets:
            self.state.active_sheet = sheets[0] if sheets else None
        self.ws_ui = self._default_ws_ui()
        self.state.dirty = True
        for existing in project.versions:
            existing["current"] = existing.get("name") == name
        self.versions = list(project.versions)
        self._record_provenance("command", f"Restore version {name}")
        match = next((v for v in project.versions if v.get("name") == name), {})
        return {
            "revision": self._bump(),
            "restored": name,
            "step": int(match.get("step", 0) or 0),
        }

    def versions_delete(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", ""))
        before = len(self.versions)
        if self.demo_mode:
            self.versions = [v for v in self.versions if v["name"] != name]
            return {"revision": self._bump(), "deleted": before - len(self.versions)}
        project = self.state.project
        before = len(project.versions)
        project.delete_version(name)
        self.versions = list(project.versions)
        if before != len(project.versions):
            self.state.dirty = True
        return {"revision": self._bump(), "deleted": before - len(project.versions)}

    # -- import / export -----------------------------------------------------
    def import_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.io.origin_io import ORIGIN_EXTENSIONS, read_origin

        path = Path(str(params.get("path", ""))).expanduser()
        if not path.is_file():
            raise BridgeError(f"import file not found: {path}")
        if path.suffix.lower() in {".nc", ".nc4", ".cdf", ".netcdf"}:
            from .services import v020

            try:
                preview = v020.import_preview_netcdf(path, params)
            except Exception as exc:
                raise BridgeError(f"cannot preview NetCDF file: {exc}") from exc
            preview["revision"] = self.revision
            return preview
        if path.suffix.lower() in ORIGIN_EXTENSIONS:
            result = read_origin(path)
            if not result.workbooks or not result.workbooks[0].sheets:
                return {
                    "path": str(path),
                    "columns": [],
                    "rows": 0,
                    "preview": [],
                    "graphs": len(result.graphs),
                    "revision": self.revision,
                }
            sheet = result.workbooks[0].sheets[0]
            columns = sheet.column_names[:12]
            preview_rows = []
            for row in range(min(sheet.num_rows, int(params.get("limit", 12)))):
                preview_rows.append(
                    [
                        self._format_cell(col.get(row))
                        for col in sheet.columns[: len(columns)]
                    ]
                )
            return {
                "path": str(path),
                "columns": columns,
                "rows": sheet.num_rows,
                "preview": preview_rows,
                "graphs": len(result.graphs),
                "revision": self.revision,
            }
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
        from graphmatrix.core.io.origin_io import (
            ORIGIN_EXTENSIONS,
            import_origin_into,
        )
        from graphmatrix.core.model import ColumnType

        path = Path(str(params.get("path", ""))).expanduser()
        self.task_progress("importing", 0.1, f"Importing {path.name}")
        self.task_check_cancelled()
        if path.suffix.lower() in {".nc", ".nc4", ".cdf", ".netcdf"}:
            from .services import v020

            try:
                return v020.import_run_netcdf(self, path, params)
            except Exception as exc:
                raise BridgeError(f"NetCDF import failed: {exc}") from exc
        if path.suffix.lower() in ORIGIN_EXTENSIONS:
            project = self.state.project
            if not project.graphs and len(project.workbooks) == 1:
                candidate = project.workbooks[0]
                if candidate.name == "Book1" and len(candidate.sheets) == 1:
                    default_sheet = candidate.sheets[0]
                    if (
                        default_sheet.name == "Sheet1"
                        and default_sheet.column_names == ["X", "Y"]
                        and not any(col.has_values for col in default_sheet.columns)
                    ):
                        project.remove_workbook(candidate)
            books, graphs = import_origin_into(self.state.project, None, path)
            book = books[0] if books else None
            sheet = book.sheets[0] if book is not None and book.sheets else None
            if book is not None and sheet is not None:
                self.state.active_sheet = f"{book.name}/{sheet.name}"
            self.state.dirty = True
            return {
                "revision": self._bump(),
                "book": book.name if book is not None else "",
                "sheet": sheet.name if sheet is not None else "",
                "rows": sheet.num_rows if sheet is not None else 0,
                "columns": sheet.num_columns if sheet is not None else 0,
                "workbooks": len(books),
                "graphs": len(graphs),
            }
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
        self.task_progress("exporting", 0.3, f"Rendering {graph.name}")
        self.task_check_cancelled()
        try:
            from graphmatrix.core.io.gpui_headless import try_export_graph_native

            if path.suffix.lower() in {
                ".svg",
                ".png",
                ".jpg",
                ".jpeg",
                ".tif",
                ".tiff",
                ".pdf",
                ".eps",
                ".ps",
            } and try_export_graph_native(
                graph,
                self.state.project,
                path,
                dpi=int(kwargs.get("dpi", 300) or 300),
                white_background=bool(kwargs.get("white_background", False)),
                width_mm=kwargs.get("width_mm"),
                height_mm=kwargs.get("height_mm"),
                transparent=bool(kwargs.get("transparent", False)),
            ):
                written = path
            else:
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
        if fmt in ("opj", "opju"):
            target = (
                directory / f"{self.state.project.name.replace(' ', '_').lower()}.{fmt}"
            )
            exported = self.export_origin({"path": str(target)})
            return {"revision": self.revision, "paths": [exported["path"]], "count": 1}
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
        matrix = getattr(sheet, "matrix", None)
        if matrix is not None:
            values = matrix.values_with_nan()
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow([matrix.x_name, matrix.y_name, matrix.value_name])
                for row_idx in range(matrix.rows):
                    for col_idx in range(matrix.cols):
                        value = float(values[row_idx, col_idx])
                        writer.writerow(
                            [
                                f"{float(matrix.x[col_idx]):.10g}",
                                f"{float(matrix.y[row_idx]):.10g}",
                                "" if not np.isfinite(value) else f"{value:.10g}",
                            ]
                        )
            return {
                "revision": self.revision,
                "path": str(path),
                "rows": matrix.rows * matrix.cols,
                "format": "matrix_long_csv",
                "masked_count": matrix.masked_count,
                "bytes": path.stat().st_size,
            }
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

    def export_origin(self, params: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.io.origin_io import write_origin

        path = Path(str(params.get("path", "project.opj"))).expanduser()
        self.task_progress("exporting", 0.2, f"Writing Origin archive {path.name}")
        self.task_check_cancelled()
        try:
            written = write_origin(self.state.project, path)
        except Exception as exc:
            raise BridgeError(f"Origin export failed: {exc}") from exc
        self._record_provenance("export", f"Exported Origin project → {written.name}")
        return {
            "revision": self.revision,
            "path": str(written),
            "bytes": written.stat().st_size if written.exists() else 0,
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
                "provenance.json",
                json.dumps({"entries": list(self.provenance)}, indent=2, default=str),
            )
            methods_lines = ["# Methods", ""]
            for entry in self.provenance:
                methods_lines.append(
                    f"- [{entry.get('kind', 'note')}] {entry.get('text', '')}"
                    + (f" — {entry.get('detail')}" if entry.get("detail") else "")
                )
            zf.writestr("methods.md", "\n".join(methods_lines) + "\n")
            for recipe in getattr(self.state.project, "recipes", []) or []:
                safe = "".join(
                    ch if ch.isalnum() or ch in "-_" else "_"
                    for ch in str(recipe.get("name", "recipe")).lower()
                )
                zf.writestr(
                    f"recipes/{safe or 'recipe'}.json",
                    json.dumps(recipe, indent=2, default=str),
                )
            zf.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "name": self.state.project.name,
                        "graphs": [g.name for g in self.state.project.graphs],
                        "recipes": [
                            r.get("name", "")
                            for r in (getattr(self.state.project, "recipes", []) or [])
                        ],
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
        from graphmatrix.core.journals import (
            canonical_preset_name,
            journal_names,
        )
        from graphmatrix.core.journals import (
            preset as journal_preset,
        )

        raw_name = params.get("name", params.get("preset", ""))
        canonical = canonical_preset_name(raw_name)
        if canonical is None:
            raise BridgeError(
                f"unknown journal preset: {raw_name!r} "
                f"(available: {', '.join(journal_names())})"
            )
        graph = self.state.active_graph
        if graph is None:
            raise BridgeError("project has no active graph")
        self.state.commands.push(ApplyJournalPresetCommand(graph, canonical))
        self.state.dirty = True
        settings = journal_preset(canonical)
        if self.demo_mode:
            fig = self.demo["figure"]
            fig["journal"] = canonical.replace(
                " (single column)", " · 1 column"
            ).replace(" (double column)", " · 2 column")
            fig["width_mm"] = float(settings["width_mm"])
            fig["height_mm"] = float(settings["height_mm"])
            fig["dpi"] = int(settings["dpi"])
        return {
            "revision": self._bump(),
            "preset": canonical,
            "name": canonical,
            "width_mm": float(settings["width_mm"]),
            "height_mm": float(settings["height_mm"]),
            "dpi": int(settings["dpi"]),
        }

    # -- live / batch / digitize --------------------------------------------
    def live_start(self, params: dict[str, Any]) -> dict[str, Any]:
        source_raw = str(params.get("source", "") or "").strip()
        if not source_raw:
            raise BridgeError("live.start requires a 'source' path")
        source = Path(source_raw).expanduser()
        if not source.is_file():
            raise BridgeError(f"live source not found: {source}")
        delimiter = "," if source.suffix.lower() == ".csv" else "\t"
        try:
            with source.open(newline="", encoding="utf-8-sig") as handle:
                rows = [
                    row
                    for row in csv.reader(handle, delimiter=delimiter)
                    if any(cell.strip() for cell in row)
                ]
        except OSError as exc:
            raise BridgeError(f"cannot read live source: {exc}") from exc
        if not rows:
            raise BridgeError("live source is empty")
        # Strip a header row when it is not numeric.
        header = rows[0]
        numeric_rows = rows[1:] if rows else []
        try:
            float(header[-1])
        except (ValueError, IndexError):
            pass
        else:
            numeric_rows = rows
        limit = int(params.get("rows", 0) or 0)
        if limit > 0:
            numeric_rows = numeric_rows[:limit]
        target_raw = str(params.get("target", "Book1/Sheet1") or "").strip()
        pieces = [p for p in target_raw.replace(" ", "").split("/") if p]
        book_name = pieces[0] if pieces else None
        sheet_name = pieces[1] if len(pieces) > 1 else None
        col_hint = pieces[2] if len(pieces) > 2 else None
        sheet = None
        with contextlib.suppress(Exception):
            if sheet_name:
                sheet = self._sheet(
                    f"{book_name}/{sheet_name}" if book_name else sheet_name
                )
            else:
                sheet = self._sheet()
        if sheet is None:
            sheet = self._sheet()
        values: list[list[Any]] = []
        for row in numeric_rows:
            cell = row[-1] if row else ""
            if cell.strip() == "":
                continue
            values.append([cell])
        if not values:
            raise BridgeError("live source has no numeric rows")
        col_idx = 0
        if col_hint:
            if col_hint.isdigit():
                col_idx = int(col_hint)
            elif len(col_hint) == 1 and col_hint.isalpha():
                col_idx = ord(col_hint.upper()) - 65
            elif sheet.column(col_hint) is not None:
                col_idx = sheet.column_index(sheet.column(col_hint))
        if not self.demo_mode:
            self.worksheet_set_cells(
                {
                    "row": 0,
                    "col": col_idx,
                    "values": values,
                    "sheet": self.state.project.source_for(sheet),
                }
            )
        self.live_state = {
            "running": True,
            "source": str(source),
            "target": target_raw,
            "hz": float(params.get("hz", 2.0)),
            "rows": len(values),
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
        from graphmatrix.core.analysis.digitize import digitize_curve

        width = height = 0
        with contextlib.suppress(Exception):
            from PIL import Image

            with Image.open(image_path) as img:
                width, height = img.size
        x_anchors = params.get("x_anchors")
        y_anchors = params.get("y_anchors")
        if not x_anchors:
            x_a = params.get("x_min")
            x_b = params.get("x_max")
            x_lo = 0.0 if x_a is None else float(x_a)
            x_hi = 1.0 if x_b is None else float(x_b)
            x_anchors = (
                (0.0, x_lo),
                (max(1.0, float(width - 1)), x_hi),
            )
        if not y_anchors:
            y_a = params.get("y_min")
            y_b = params.get("y_max")
            y_lo = 0.0 if y_a is None else float(y_a)
            y_hi = 1.0 if y_b is None else float(y_b)
            # Pixel rows grow downward, data Y grows upward.
            y_anchors = (
                (max(1.0, float(height - 1)), y_lo),
                (0.0, y_hi),
            )
        kwargs: dict[str, Any] = {
            "x_anchors": x_anchors,
            "y_anchors": y_anchors,
        }
        for key in ("threshold", "tolerance", "aggregate", "x_scale", "y_scale"):
            if params.get(key) is not None:
                kwargs[key] = params[key]
        if params.get("invert") is not None:
            kwargs["invert"] = bool(params["invert"])
        if params.get("color") is not None:
            kwargs["color"] = params["color"]
        if params.get("x_start") is not None:
            kwargs["x_start"] = float(params["x_start"])
        if params.get("x_end") is not None:
            kwargs["x_end"] = float(params["x_end"])
        try:
            result = digitize_curve(str(image_path), **kwargs)
        except Exception as exc:
            message = str(exc)
            if message.lower().startswith("digitize failed"):
                raise BridgeError(message) from exc
            raise BridgeError(f"digitize failed: {message}") from exc
        curve = getattr(result, "curves", {}).get("Digitized")
        if curve is not None:
            xs_arr, ys_arr = curve
        else:
            xs_arr = getattr(result, "x", [])
            ys_arr = getattr(result, "y", [])
        xs = [float(v) for v in np.asarray(xs_arr, dtype=float).ravel()]
        ys = [float(v) for v in np.asarray(ys_arr, dtype=float).ravel()]
        return {
            "revision": self.revision,
            "points": [[x, y] for x, y in zip(xs, ys, strict=False)],
            "count": len(xs),
            "summary": {
                str(k): (v if isinstance(v, str) else float(v))
                for k, v in getattr(result, "summary", {}).items()
            },
        }

    def _api(self) -> GraphMatrixAPI:
        api = getattr(self, "_bridge_api", None)
        if (
            api is None
            or api.project is not self.state.project
            or api.commands is not self.state.commands
        ):
            api = GraphMatrixAPI(self.state.project, self.state.commands)
            self._bridge_api = api
        return api

    # -- v0.2.0: selection / recipes / composition / matrix / diagnostics -----
    def selection_set_range(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.selection_set_range(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def selection_set_rows(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.selection_set_rows(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def selection_clear(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        return v020.selection_clear(self, params)

    def selection_action(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.selection_action(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def recipe_list(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        return v020.recipe_list(self, params)

    def recipe_save(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.recipe_save(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def recipe_delete(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.recipe_delete(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def recipe_validate(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.recipe_validate(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def recipe_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.recipe_run(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def recipe_cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        return v020.recipe_cancel(self, params)

    def graph_add_inset(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.graph_add_inset(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def graph_update_inset(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.graph_update_inset(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def graph_remove_inset(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.graph_remove_inset(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def graph_compose(self, params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        try:
            return v020.graph_compose(self, params)
        except ValueError as exc:
            raise BridgeError(str(exc)) from exc

    def diagnostics_memory(self, _params: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        return v020.diagnostics_memory(self)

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
            "schemas.get": self.schemas_get,
            "prefs.get": self.prefs_get,
            "prefs.set": self.prefs_set,
            "project.new": self.project_new,
            "project.open": self.project_open,
            "project.save": self.project_save,
            "project.save_as": self.project_save_as,
            "project.recovery_info": self.project_recovery_info,
            "project.recover_autosave": self.project_recover_autosave,
            "project.recover_backup": self.project_recover_backup,
            "snapshot.full": lambda p: self.snapshot_full(),
            "snapshot.delta": self.snapshot_delta,
            "editor.undo": self.editor_undo,
            "editor.redo": self.editor_redo,
            "session.set_active_sheet": self.session_set_active_sheet,
            "session.set_active_graph": self.session_set_active_graph,
            "graph.create": self.graph_create,
            "graph.remove": self.graph_remove,
            "graph.apply": self.graph_apply,
            "graph.rename": self.graph_rename,
            "graph.duplicate": self.graph_duplicate,
            "graph.add_layer": self.graph_add_layer,
            "graph.remove_layer": self.graph_remove_layer,
            "graph.move_layer": self.graph_move_layer,
            "graph.add_plot": self.graph_add_plot,
            "graph.update_plot": self.graph_update_plot,
            "graph.remove_plot": self.graph_remove_plot,
            "graph.add_annotation": self.graph_add_annotation,
            "graph.remove_annotation": self.graph_remove_annotation,
            "graph.add_refline": self.graph_add_refline,
            "graph.remove_refline": self.graph_remove_refline,
            "graph.update_refline": self.graph_update_refline,
            "graph.reset_layout": self.graph_reset_layout,
            "graph.trim_grid": self.graph_trim_grid,
            "graph.add_inset": self.graph_add_inset,
            "graph.update_inset": self.graph_update_inset,
            "graph.remove_inset": self.graph_remove_inset,
            "graph.compose": self.graph_compose,
            "selection.set_range": self.selection_set_range,
            "selection.set_rows": self.selection_set_rows,
            "selection.clear": self.selection_clear,
            "selection.action": self.selection_action,
            "recipe.list": self.recipe_list,
            "recipe.save": self.recipe_save,
            "recipe.delete": self.recipe_delete,
            "recipe.validate": self.recipe_validate,
            "recipe.run": self.recipe_run,
            "recipe.cancel": self.recipe_cancel,
            "diagnostics.memory": self.diagnostics_memory,
            "drawing.add": self.drawing_add,
            "drawing.update": self.drawing_update,
            "drawing.remove": self.drawing_remove,
            "worksheet.rows": self.worksheet_rows,
            "worksheet.set_cells": self.worksheet_set_cells,
            "worksheet.formula": self.worksheet_formula,
            "worksheet.formula_options": self.worksheet_formula_options,
            "worksheet.revert_formula": self.worksheet_revert_formula,
            "worksheet.recalculate": self.worksheet_recalculate,
            "worksheet.row_col_op": self.worksheet_row_col_op,
            "worksheet.column_field": self.worksheet_column_field,
            "worksheet.fill": self.worksheet_fill,
            "worksheet.plot_columns": self.worksheet_plot_columns,
            "worksheet.select": self.worksheet_select,
            "worksheet.set_linked": self.worksheet_set_linked,
            "worksheet.move_column": self.worksheet_move_column,
            "worksheet.add": self.worksheet_add,
            "worksheet.remove": self.worksheet_remove,
            "worksheet.rename": self.worksheet_rename,
            "worksheet.duplicate": self.worksheet_duplicate,
            "workbook.add": self.workbook_add,
            "workbook.remove": self.workbook_remove,
            "workbook.rename": self.workbook_rename,
            "analysis.tools": self.analysis_tools,
            "analysis.select_tool": self.analysis_select_tool,
            "analysis.run": self.analysis_run,
            "analysis.cancel": self.analysis_cancel,
            "analysis.results": self.analysis_results,
            "analysis.add_columns": self.analysis_add_columns,
            "analysis.plot_curve": self.analysis_plot_curve,
            "analysis.annotate": self.analysis_annotate,
            "console.run": self.console_run,
            "console.clear": self.console_clear,
            "console.interrupt": self.console_interrupt,
            "console.suggest": self.console_suggest,
            "console.variables": self.console_variables,
            "console.scripts": self.console_scripts,
            "console.run_script": self.console_run_script,
            "console.script.create": self.console_script_create,
            "console.script.save": self.console_script_save,
            "console.script.delete": self.console_script_delete,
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
            "export.origin": self.export_origin,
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
            "task.status": self.task_status,
            "task.cancel": self.task_cancel,
            "task.list": self.task_list,
        }

    def dispatch(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        table = self._method_table()
        handler = table.get(method)
        if handler is None:
            raise BridgeError(f"method not found: {method}", code=-32601)
        params = params or {}
        if "base_revision" in params and params.get("base_revision") is not None:
            try:
                expected = int(params["base_revision"])
            except (TypeError, ValueError) as exc:
                raise BridgeError(
                    f"invalid base_revision: {params.get('base_revision')!r}",
                    code=-32602,
                ) from exc
            if expected != self.revision:
                raise BridgeError(
                    f"stale revision: base {expected}, current {self.revision}",
                    code=-32002,
                )
        try:
            result = handler(params)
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
        if isinstance(result, dict) and "request_id" in params:
            result["request_id"] = params.get("request_id")
        return result


__all__ = ["BridgeError", "BridgeRuntime"]
