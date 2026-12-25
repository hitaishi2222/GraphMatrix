"""Desktop GPUI application shell for GraphMatrix.

A native GPUI window with a menu bar, toolbars, project explorer, worksheet,
analysis workspace, embedded console, branching timeline, WYSIWYG figure
canvas, inspector and native dialogs. All edits go through ``graphmatrix.core``
commands and the canvas renders through the retained ``Scene2D`` scene.
"""

from __future__ import annotations

import contextlib
import copy
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
from gpui_toolkit import App, Scene2DEvent, ui
from gpui_toolkit.events import (
    Scene2DActivateInput,
    Scene2DKeyInput,
    Scene2DLifecycleInput,
    Scene2DPointerInput,
)
from gpui_toolkit.miniapp import MiniAppConfig

from graphmatrix.core.analysis.digitize import digitize_curve
from graphmatrix.core.analysis.result import AnalysisResult
from graphmatrix.core.batch import run_recipe_over_files
from graphmatrix.core.code_export import project_to_script
from graphmatrix.core.commands import (
    AddAnnotationCommand,
    AddColumnCommand,
    AddGraphCommand,
    AddLayerCommand,
    AddPlotCommand,
    AddWorkbookCommand,
    AddWorksheetCommand,
    ApplyJournalPresetCommand,
    DeleteRowsCommand,
    InsertRowsCommand,
    MacroCommand,
    RemoveColumnCommand,
    RemoveGraphCommand,
    RemoveLayerCommand,
    RemovePlotCommand,
    RemoveWorkbookCommand,
    RemoveWorksheetCommand,
    RenameColumnCommand,
    RenameCommand,
    RenameWorkbookCommand,
    RenameWorksheetCommand,
    ReorderColumnsCommand,
    SetAttributesCommand,
    SetCellsCommand,
    SetCellValueCommand,
    SetColumnDataCommand,
    SetColumnInfoCommand,
    SetGraphTypeCommand,
)
from graphmatrix.core.io.delimited import read_sheet
from graphmatrix.core.io.export import SUPPORTED_FORMATS, export_graph
from graphmatrix.core.io.importer import (
    export_delimited,
    import_file,
    supported_extensions,
)
from graphmatrix.core.journals import journal_names
from graphmatrix.core.live import DELIMITERS, LiveFileSource
from graphmatrix.core.model import (
    GRAPH_TYPES,
    LINE_STYLES,
    SYMBOLS,
    TICK_DIRECTIONS,
    Annotation,
    AxisScale,
    Column,
    ColumnType,
    Graph,
    GraphType,
    Layer,
    PlotSpec,
    PlotStyle,
    Project,
    Workbook,
    Worksheet,
    graph_type_label,
)
from graphmatrix.core.model.formula import (
    FormulaError,
    evaluate_column_formula,
    generate_values,
)
from graphmatrix.core.model.graph import next_annotation_position
from graphmatrix.core.plot_themes import (
    APP_CANVAS_THEMES,
    PLOT_THEMES,
    resolve_theme,
    series_color,
)
from graphmatrix.core.plotting import make_default_graph, make_plot_for_column
from graphmatrix.core.provenance import ProvenanceLog
from graphmatrix.core.recipes import load_recipe
from graphmatrix.core.report import export_analysis_bundle
from graphmatrix.core.scripting.record import MacroRecorder
from graphmatrix.core.templates import apply_template, load_template, save_template

from .actions import ActionRegistry, default_registry
from .analysis_ui import ANALYSIS_TOOLS, run_analysis_action
from .command_palette import CommandPaletteState
from .console_runtime import ConsoleRuntime
from .design import host_theme_bundle
from .document import DragState, EditorState, MultiAttributeCommand
from .interactions import EditorController, InteractionOutcome
from .layout import FigureLayout
from .preferences import (
    EXPORT_FORMATS,
    default_preferences,
    load_preferences,
    normalise_shell_theme,
    preferences_path,
    prune_recent,
    remember_recent,
    save_preferences,
)
from .scene import build_scene
from .views import (
    INSPECTOR_DEFAULT_EXPANDED,
    INSPECTOR_SECTION_IDS,
    INSPECTOR_WIDTH,
    SCENE_HEIGHT,
    SCENE_WIDTH,
    SECTION_IDS,
    SECTION_MENU_ID,
    SECTION_MENUBAR_ID,
    SECTION_PREFIX,
    SECTION_STATUS_ID,
    SECTION_TOOLBAR_ID,
    WORKSHEET_HEIGHT,
    WORKSHEET_WIDTH,
    DesktopViews,
)

_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_DATA_SUFFIXES = {
    ".csv",
    ".tsv",
    ".txt",
    ".dat",
    ".xlsx",
    ".xlsm",
    ".parquet",
    ".h5",
    ".hdf5",
    ".nc",
}


def _payload_value(payload: dict[str, Any], key: str, default: Any = None) -> Any:
    if key in payload:
        return payload[key]
    if "value" in payload:
        return payload["value"]
    return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off", ""):
            return False
    if value is None:
        return default
    return bool(value)


def _parse_float(value: Any) -> float:
    number = float(str(value).strip())
    if not math.isfinite(number):
        raise ValueError("value must be finite")
    return number


def _safe_filename(name: str) -> str:
    cleaned = "".join(
        ch if ch.isalnum() or ch in "-_." else "_" for ch in str(name)
    ).strip("._")
    return cleaned or "graph"


def _single_line(text: Any) -> str:
    return str(text).replace("\r", " ").replace("\n", " ")


def sheet_source_column_exists(project: Project, source: str, name: str) -> bool:
    sheet = project.sheet(source)
    return sheet is not None and sheet.column(name) is not None


@dataclass
class GraphMatrixGPUIApp(App):
    state: EditorState = field(default_factory=EditorState.default)
    prefs: dict[str, Any] = field(default_factory=default_preferences)
    app_theme: str = "classic-dark"
    export_path: str = ""
    status_message: str = "Ready"
    analysis_tool: str = "peaks"
    analysis_result: Any = None
    explorer_selected: str = "project"
    explorer_filter: str = ""
    tool_mode: str = "select"
    timeline_selected_id: int | None = None
    timeline_compare_id: int | None = None
    copied_snippet: str = ""
    active_menu: str | None = None
    open_dialog: str | None = None
    dialog_data: dict[str, Any] = field(default_factory=dict)
    dialog_error: str = ""
    dialog_message: str = ""
    dialog_result: Any = None
    console_input: str = ""
    console_runtime: Any = field(init=False, default=None, repr=False)
    recorder: Any = field(init=False, default=None, repr=False)
    provenance: Any = field(init=False, default=None, repr=False)
    _controller: EditorController | None = field(init=False, repr=False, default=None)
    _scene: Any = field(init=False, repr=False, default=None)
    _layout: FigureLayout | None = field(init=False, repr=False, default=None)
    _last_hover_key: tuple[Any, ...] | None = field(init=False, default=None)
    _last_published_revision: int = field(init=False, default=0)
    _analysis_form_values: dict[str, Any] = field(
        init=False, default_factory=dict, repr=False
    )
    _worksheet_view: Any = field(init=False, repr=False, default=None)
    _worksheet_editor: Any = field(init=False, repr=False, default=None)
    _worksheet_scene: Any = field(init=False, repr=False, default=None)
    _worksheet_dirty: bool = field(init=False, default=False)
    _worksheet_message: str = field(init=False, default="")
    _worksheet_scene_sheet: Any = field(init=False, repr=False, default=None)
    _worksheet_scene_force_replace: bool = field(init=False, default=False)
    _worksheet_scene_revision: int = field(init=False, default=0)
    _graph_scene_revision: int = field(init=False, default=0)
    _actions: ActionRegistry | None = field(init=False, repr=False, default=None)
    _palette: CommandPaletteState | None = field(init=False, repr=False, default=None)
    _views: DesktopViews | None = field(init=False, repr=False, default=None)
    _active_section: str = field(init=False, default="figure")
    _dialog_section: str = field(init=False, default="figure")
    _dialog_version: int = field(init=False, default=0)
    _ui_version: int = field(init=False, default=0)
    _analysis_result_token: int = field(init=False, default=0)
    _console_version: int = field(init=False, default=0)
    _analysis_curve: str = field(init=False, default="")
    _analysis_sheet: str = field(init=False, default="")
    _add_plot_state: dict[str, Any] = field(init=False, default_factory=dict)
    _force_scene_replace: bool = field(init=False, default=False)
    _pending_delete: Any = field(init=False, default=None, repr=False)
    _pending_select_column: str | None = field(init=False, default=None, repr=False)
    _published_fps: dict[str, Any] = field(init=False, default_factory=dict, repr=False)
    _published_status: dict[str, str] = field(
        init=False, default_factory=dict, repr=False
    )
    _published_formula: str | None = field(init=False, default=None, repr=False)
    _published_palette_open: bool = field(init=False, default=False)
    _published_palette_results: Any = field(init=False, default=None, repr=False)
    _published_dialog_section: str | None = field(init=False, default=None)
    _live_feeds: list[dict[str, Any]] = field(
        init=False, default_factory=list, repr=False
    )
    _tick_interval: float | None = field(init=False, default=None)
    _sent_tick_interval: float | None = field(init=False, default=None)
    _clipboard: Any = field(init=False, default=None, repr=False)
    _host_has_scene: bool = field(init=False, default=False)
    _host_has_worksheet_scene: bool = field(init=False, default=False)
    _last_autosave: float = field(init=False, default=0.0)
    _last_autosave_at: float | None = field(init=False, default=None)
    _last_save_at: float | None = field(init=False, default=None)
    _brush_source: str | None = field(init=False, default=None)
    _brush_rows: frozenset[int] = field(init=False, default_factory=frozenset)
    _inspector_expanded: set[str] = field(
        init=False, repr=False, default_factory=lambda: set(INSPECTOR_DEFAULT_EXPANDED)
    )
    inspector_visible: bool = True
    _pending_host_theme: str | None = field(init=False, default=None, repr=False)
    _sent_host_theme: str | None = field(init=False, default=None, repr=False)
    _theme_request_seq: int = field(init=False, default=0, repr=False)

    # -- construction -------------------------------------------------------
    def __post_init__(self) -> None:
        self.app_theme = str(
            self.app_theme or self.prefs.get("theme") or "classic-dark"
        )
        self.state.app_theme = self.app_theme
        if self.state.active_sheet is None:
            self.state.active_sheet = self._first_sheet_source() or None
        self._controller = EditorController(self.state)
        self._actions = default_registry()
        for action_id, shortcut in dict(self.prefs.get("shortcuts", {})).items():
            try:
                self._actions.set_shortcut_override(action_id, shortcut)
            except KeyError:
                continue
        self._palette = CommandPaletteState(self._actions)
        if self.explorer_selected == "project" and self.state.project.workbooks:
            first_book = self.state.project.workbooks[0]
            if first_book.sheets:
                self.explorer_selected = (
                    f"sheet:{first_book.name}/{first_book.sheets[0].name}"
                )
        self._views = DesktopViews(self)
        self.recorder = MacroRecorder(self.state.commands)
        self.provenance = ProvenanceLog()
        self.provenance.attach(self.state.commands)
        self.console_runtime = ConsoleRuntime(self.state.project, self.state.commands)
        if self.state.project_path:
            remember_recent(self.prefs, self.state.project_path)
        self.title = "GraphMatrix"
        self.sidebar_title = "GraphMatrix"
        self.sidebar_subtitle = "Scientific data analysis and graphing"
        shell_theme = normalise_shell_theme(self.prefs.get("shell_theme", "dark"))
        self.prefs["shell_theme"] = shell_theme
        precision_theme = host_theme_bundle(shell_theme) is not None
        self._pending_host_theme = shell_theme if precision_theme else None
        self.miniapp = MiniAppConfig(
            title="GraphMatrix",
            width=1440.0,
            height=900.0,
            with_theme=not precision_theme,
            initial_theme=shell_theme,
            scrollable=True,
        )
        self.required_capabilities = (
            "scene2d",
            "scene2d_pointer_input",
            "scene2d_keyboard_input",
            "scene2d_tick_schedule",
        )
        self.serial_reducer = True
        self.tick_interval = self._desired_tick_interval()
        self._init_workspace_scenes()
        self._reset_add_plot_state()
        self.sections = self._views.build_sections()
        self._host_has_scene = self._scene is not None
        self._host_has_worksheet_scene = self._worksheet_scene is not None
        self._published_fps = self._fingerprints()
        self._published_palette_open = bool(self._palette.is_open)
        self._published_palette_results = self._palette_results_sig()
        self._published_formula = self._worksheet_formula_text()
        self._published_status = {
            SECTION_STATUS_ID[sec]: self._status_text_for(sec) for sec in SECTION_IDS
        }
        for sec in SECTION_IDS:
            prefix = SECTION_PREFIX[sec]
            self._published_status[f"{prefix}status-info"] = self._status_info_for(sec)

    # -- small state helpers ------------------------------------------------
    def _touch_ui(self) -> None:
        self._ui_version += 1

    def _desired_tick_interval(self) -> float | None:
        if self._live_feeds:
            intervals = [
                float(task.get("interval", 500)) / 1000.0 for task in self._live_feeds
            ]
            return max(0.05, min(5.0, min(intervals)))
        try:
            minutes = int(self.prefs.get("autosave_minutes", 5) or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes > 0:
            return 5.0
        return None

    def _refresh_tick_interval(self) -> None:
        self._tick_interval = self._desired_tick_interval()
        self.tick_interval = self._tick_interval

    def _autosave_path(self) -> Path | None:
        raw = self.state.project_path
        if not raw:
            return None
        path = Path(raw)
        return path.with_name(path.name + ".autosave")

    def _maybe_autosave(self) -> bool:
        if not self.state.dirty or not self.state.project_path:
            return False
        try:
            minutes = int(self.prefs.get("autosave_minutes", 5) or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            return False
        now = time.monotonic()
        interval = max(0.1, minutes * 60.0)
        if self._last_autosave and now - self._last_autosave < interval:
            return False
        target = self._autosave_path()
        if target is None:
            return False
        try:
            self.state.project.save(target)
            self._last_autosave = now
            self._last_autosave_at = time.time()
            return True
        except Exception:  # noqa: BLE001 - autosave must never crash the app
            return False

    def _set_status(self, message: str) -> None:
        self.status_message = str(message)

    def _apply_shell_theme_config(self, theme_id: Any) -> str:
        """Persist and configure the native window chrome theme."""
        theme = normalise_shell_theme(theme_id)
        self.prefs["shell_theme"] = theme
        precision_theme = host_theme_bundle(theme) is not None
        if self.miniapp is not None:
            self.miniapp = replace(
                self.miniapp,
                initial_theme=theme,
                with_theme=not precision_theme,
            )
        self._pending_host_theme = theme if precision_theme else None
        if not precision_theme:
            self._sent_host_theme = None
        return theme

    def _flush_host_theme(self, context: Any) -> None:
        """Send the Precision Instrument community theme to the native host."""
        theme = self._pending_host_theme
        if theme is None or theme == self._sent_host_theme:
            return
        bundle = host_theme_bundle(theme)
        sender = getattr(context, "command", None)
        if bundle is None or not callable(sender):
            return
        self._theme_request_seq += 1
        sender(
            f"graphmatrix-theme-{self._theme_request_seq}",
            "themes.community_activate",
            input=json.dumps(bundle, separators=(",", ":")),
        )
        self._sent_host_theme = theme

    def on_session_ready(self, context: Any) -> None:
        super().on_session_ready(context)
        self._flush_host_theme(context)

    def _push(self, command: Any, *, worksheet: bool = True) -> bool:
        self.state.commands.push(command)
        self.state.dirty = True
        self.state.mark_changed()
        if worksheet:
            self._worksheet_dirty = True
        self._touch_ui()
        return True

    def _project(self) -> Project:
        return self.state.project

    def _recent_label(self, path: str) -> str:
        location = Path(path)
        return f"{location.name}  -  {location.parent}"

    def recent_paths(self) -> list[str]:
        return prune_recent(self.prefs)

    def recent_projects(self) -> list[str]:
        return self.recent_paths()

    def _theme_ids(self) -> list[str]:
        return list(APP_CANVAS_THEMES)

    # -- workspace / sheet / graph lookups ---------------------------------
    def _current_sheet(self) -> Worksheet | None:
        source = self.state.active_sheet
        if source:
            sheet = self.state.project.sheet(source)
            if sheet is not None:
                return sheet
        for book in self.state.project.workbooks:
            for sheet in book.sheets:
                return sheet
        return None

    def _first_sheet_source(self) -> str:
        for book in self.state.project.workbooks:
            for sheet in book.sheets:
                return f"{book.name}/{sheet.name}"
        return ""

    def _sheet_source(self, sheet: Worksheet | None) -> str:
        return self.state.project.source_for(sheet) if sheet is not None else ""

    def _sheet_options(self) -> list[tuple[str, str]]:
        options: list[tuple[str, str]] = []
        for book in self.state.project.workbooks:
            for sheet in book.sheets:
                source = f"{book.name}/{sheet.name}"
                options.append((source, source))
        return options or [("", "No worksheet")]

    def _columns_for(self, source: str) -> list[str]:
        sheet = self.state.project.sheet(source)
        if sheet is None:
            return []
        return [column.name for column in sheet.columns]

    def _all_column_pairs(self) -> list[str]:
        sheet = self._current_sheet()
        if sheet is not None:
            return [column.name for column in sheet.columns]
        for book in self.state.project.workbooks:
            for candidate in book.sheets:
                return [column.name for column in candidate.columns]
        return []

    def _selected_layer(self) -> Layer | None:
        graph = self.state.active_graph
        selection = self.state.selection or ""
        parts = selection.split(":")
        if graph is None or len(parts) < 2 or not parts[1].isdigit():
            return None
        index = int(parts[1])
        if 0 <= index < len(graph.layers):
            return graph.layers[index]
        return None

    def _selected_plot_spec(self) -> PlotSpec | None:
        graph = self.state.active_graph
        selection = self.state.selection or ""
        parts = selection.split(":")
        if graph is None or len(parts) != 3 or parts[0] != "plot":
            return None
        try:
            layer_index, plot_index = int(parts[1]), int(parts[2])
        except ValueError:
            return None
        if not 0 <= layer_index < len(graph.layers):
            return None
        layer = graph.layers[layer_index]
        if not 0 <= plot_index < len(layer.plots):
            return None
        return layer.plots[plot_index]

    def _selected_column_index(self) -> int | None:
        view = self._worksheet_view
        if view is None:
            return None
        sheet = self._current_sheet()
        if sheet is None:
            return None
        if view.worksheet is not sheet:
            return None
        if view.selected_column is not None:
            return int(view.selected_column)
        cell = view.selected_cell
        if cell is not None:
            return int(cell[1])
        return None

    def _reset_add_plot_state(self) -> None:
        self._add_plot_state = {}

    def _add_plot_fields(self) -> dict[str, Any]:
        graph = self.state.active_graph
        if graph is None:
            return {}
        fields = self._add_plot_state
        options = [source for source, _label in self._sheet_options() if source]
        sheet_source = str(fields.get("sheet") or "")
        if not sheet_source or (options and sheet_source not in options):
            sheet_source = self.state.active_sheet or (options[0] if options else "")
            fields["sheet"] = sheet_source
        columns = self._columns_for(sheet_source) or self._all_column_pairs()
        if columns:
            if not fields.get("x") or fields.get("x") not in columns:
                fields["x"] = next(
                    (c for c in columns if c.upper().startswith("X")), columns[0]
                )
            y_candidates = [c for c in columns if c != fields.get("x")]
            if not fields.get("y") or fields.get("y") not in columns:
                fields["y"] = next(
                    (c for c in y_candidates if c.upper().startswith("Y")),
                    y_candidates[0] if y_candidates else columns[0],
                )
        fields.setdefault("style", PlotStyle.LINE_SYMBOL.value)
        fields.setdefault("legend", "")
        return fields

    # -- scenes -------------------------------------------------------------
    def _current_layout(self) -> FigureLayout | None:
        try:
            return self.state.layout(width=SCENE_WIDTH, height=SCENE_HEIGHT)
        except Exception:  # noqa: BLE001 - empty/broken projects render an empty canvas
            return None

    def _build_scene(self) -> Any:
        layout = self._current_layout()
        self._layout = layout
        if layout is None:
            self._scene = None
            return None
        self._graph_scene_revision = max(1, self._graph_scene_revision + 1)
        hover = None
        crosshair = None
        if self.state.hover_enabled and self._controller is not None:
            hover = self._controller.last_hover
            crosshair = self._controller.last_crosshair
        editing = None
        if self.state.editing_id:
            editing = {"id": self.state.editing_id, "text": self.state.edit_buffer}
        brush = self._current_brush()
        scene = build_scene(
            layout,
            revision=self._graph_scene_revision,
            hover=hover,
            crosshair=crosshair,
            editing=editing,
            selection=self.state.selection,
            brush=brush,
        )
        self._scene = scene
        return scene

    def _current_brush(self) -> tuple[str, tuple[int, ...]] | None:
        view = self._worksheet_view
        sheet = self._current_sheet()
        if view is None or sheet is None or view.worksheet is not sheet:
            return None
        rows: set[int] = set()
        if view.selected_row is not None:
            rows.add(int(view.selected_row))
        elif view.range_anchor is not None and view.range_end is not None:
            r0 = min(int(view.range_anchor[0]), int(view.range_end[0]))
            r1 = max(int(view.range_anchor[0]), int(view.range_end[0]))
            if r1 > r0:
                rows.update(range(r0, r1 + 1))
        if not rows:
            return None
        source = self._sheet_source(sheet)
        if not source:
            return None
        return source, tuple(sorted(rows))

    def _build_worksheet_scene(self) -> Any:
        from .worksheet_scene import build_scene as build_worksheet_scene
        from .worksheet_scene import worksheet_theme_for

        view = self._worksheet_view
        if view is None:
            self._worksheet_scene = None
            return None
        view.theme = worksheet_theme_for(self.app_theme)
        self._worksheet_scene_revision = max(1, self._worksheet_scene_revision + 1)
        scene = build_worksheet_scene(
            view,
            width=WORKSHEET_WIDTH,
            height=WORKSHEET_HEIGHT,
            revision=self._worksheet_scene_revision,
        )
        editor = self._worksheet_editor
        if editor is not None and editor.edit_active:
            overlay = editor.editing_overlay_nodes()
            if overlay:
                scene = replace(scene, nodes=(*scene.nodes, *overlay))
        self._worksheet_scene = scene
        self._worksheet_scene_sheet = view.worksheet
        return scene

    def _sync_worksheet_view(self) -> Worksheet | None:
        try:
            from .worksheet_editor import WorksheetEditor
            from .worksheet_scene import WorksheetScene, worksheet_theme_for
        except Exception:  # noqa: BLE001
            return None
        sheet = self._current_sheet()
        if sheet is None:
            return None
        theme = worksheet_theme_for(self.app_theme)
        if self._worksheet_view is None or self._worksheet_view.worksheet is not sheet:
            self._worksheet_view = WorksheetScene(
                sheet,
                width=WORKSHEET_WIDTH,
                height=WORKSHEET_HEIGHT,
                theme=theme,
            )
            self._worksheet_editor = WorksheetEditor(
                self._worksheet_view, self.state.commands
            )
            self._worksheet_scene_force_replace = True
            self._worksheet_dirty = True
        elif (
            self._worksheet_editor is None
            or self._worksheet_editor.commands is not self.state.commands
        ):
            self._worksheet_editor = WorksheetEditor(
                self._worksheet_view, self.state.commands
            )
            self._worksheet_dirty = True
        if self._worksheet_view.theme != theme:
            self._worksheet_view.theme = theme
            self._worksheet_dirty = True
        return sheet

    def _ensure_worksheet_scene(self) -> Any:
        sheet = self._sync_worksheet_view()
        if sheet is None:
            self._worksheet_view = None
            self._worksheet_editor = None
            self._worksheet_scene = None
            self._worksheet_scene_sheet = None
            return None
        if self._worksheet_scene is None or self._worksheet_scene_sheet is not sheet:
            self._build_worksheet_scene()
        return self._worksheet_scene

    def _init_workspace_scenes(self) -> None:
        self._build_scene()
        self._ensure_worksheet_scene()
        self._apply_pending_column_selection()
        self._worksheet_dirty = False
        self._worksheet_scene_force_replace = False

    def _apply_pending_column_selection(self) -> None:
        pending = self._pending_select_column
        if not pending or self._worksheet_view is None:
            return
        sheet = self._current_sheet()
        if sheet is None or self._sheet_source(sheet) != self.state.active_sheet:
            return
        column = sheet.column(pending)
        if column is None:
            self._pending_select_column = None
            return
        index = sheet.columns.index(column)
        self._worksheet_view.select_column(index)
        self._pending_select_column = None
        self._worksheet_dirty = True

    # -- menu / palette / dialog section tracking --------------------------
    def _note_active_section(self, node_id: str) -> None:
        if not node_id:
            return
        if node_id.startswith(("worksheet", "ws-")):
            self._active_section = "worksheet"
        elif node_id.startswith(("explorer", "exp-")):
            self._active_section = "explorer"
        elif node_id.startswith(("analysis", "ana-")):
            self._active_section = "analysis"
        elif node_id.startswith(("console", "con-")):
            self._active_section = "console"
        elif node_id.startswith(("timeline", "tml-")):
            self._active_section = "timeline"
        elif node_id == "dialogue" or node_id.startswith("dlg-"):
            self._active_section = self._dialog_section
        else:
            self._active_section = "figure"

    # -- status text --------------------------------------------------------
    def _worksheet_status_text(self) -> str:
        parts: list[str] = []
        editor = self._worksheet_editor
        if editor is not None:
            text = editor.status_text()
            if text:
                parts.append(text)
        if not parts:
            parts.append(
                "Click a cell, header or row number; arrows/Tab/Enter navigate; "
                "F2 or typing edits."
            )
        if self._worksheet_message:
            parts.append(self._worksheet_message)
        return " · ".join(parts)

    def _worksheet_formula_text(self) -> str:
        view = self._worksheet_view
        editor = self._worksheet_editor
        if view is None:
            return ""
        if editor is not None and editor.edit_active and editor.edit_cell is not None:
            return editor.edit_buffer
        cell = view.selected_cell
        if cell is None:
            return ""
        row, col = cell
        try:
            return view.display_text(int(row), int(col))
        except Exception:  # noqa: BLE001
            return ""

    def _status_text_for(self, sec: str) -> str:
        if sec == "worksheet":
            return self._worksheet_status_text()
        return self.status_message

    def _status_info_for(self, sec: str) -> str:
        state = self.state
        dirty = " · unsaved" if state.dirty else ""
        if sec == "figure":
            graph = state.active_graph
            name = graph.name if graph is not None else "No graph"
            selection = f" · {state.selection}" if state.selection else ""
            return f"{name} · zoom {state.zoom:.2f}x{selection}{dirty}"
        if sec == "worksheet":
            sheet = self._current_sheet()
            source = self._sheet_source(sheet) if sheet is not None else "No sheet"
            sel = ""
            view = self._worksheet_view
            if view is not None and view.selected_cell is not None:
                row, col = view.selected_cell
                sel = f" · R{row + 1}C{col + 1}"
            return f"{source}{sel}{dirty}"
        if sec == "explorer":
            return f"{state.project.name}{dirty}"
        if sec == "analysis":
            return f"Tool: {self.analysis_tool}{dirty}"
        if sec == "console":
            return f"Python console{dirty}"
        if sec == "timeline":
            try:
                return f"Step {state.commands.current_id} of {len(state.commands.timeline) - 1}{dirty}"
            except Exception:  # noqa: BLE001
                return ""
        return ""

    def _status_autosave_text(self) -> str:
        minutes = 0
        try:
            minutes = int(self.prefs.get("autosave_minutes", 5) or 0)
        except (TypeError, ValueError):
            minutes = 0
        if self._last_autosave_at is not None:
            return "Autosaved " + time.strftime(
                "%H:%M", time.localtime(self._last_autosave_at)
            )
        if self._last_save_at is not None:
            return "Saved " + time.strftime("%H:%M", time.localtime(self._last_save_at))
        if self.state.project_path and not self.state.dirty:
            return "Saved"
        if minutes > 0:
            return "Autosave on"
        return ""

    def _status_context_text(self, sec: str) -> str:
        state = self.state
        if sec == "figure":
            graph = state.active_graph
            if graph is None:
                return "No graph"
            layer = self._selected_layer() or graph.first_layer
            layer_index = graph.layers.index(layer) + 1 if layer in graph.layers else 1
            return f"{graph.name} · Layer {layer_index} · Zoom {state.zoom:.0%}"
        if sec == "worksheet":
            sheet = self._current_sheet()
            if sheet is None:
                return "No sheet"
            view = self._worksheet_view
            cell = ""
            if view is not None and view.selected_cell is not None:
                row, col = view.selected_cell
                cell = f" · R{row + 1}C{col + 1}"
            return f"{self._sheet_source(sheet)}{cell} · {sheet.num_rows} rows"
        if sec == "explorer":
            return f"{state.project.name} · {len(state.project.graphs)} graphs"
        if sec == "analysis":
            result = self._active_result()
            return f"Analysis · {getattr(result, 'title', 'No result')}"
        if sec == "console":
            runtime = self.console_runtime
            if runtime is not None and hasattr(runtime, "last_run_ms"):
                return f"Python · last run {runtime.last_run_ms:g} ms"
            return "Python console"
        if sec == "timeline":
            try:
                commands = state.commands
                return (
                    f"Step {commands.current_id} of {len(commands.timeline) - 1} · "
                    f"{len(state.project.versions)} versions"
                )
            except Exception:  # noqa: BLE001
                return ""
        return ""

    def _live_status_text(self) -> str:
        if not self._live_feeds:
            return "No live feeds running."
        parts = [
            f"{task['source'].path.name} -> {task['sheet'].name} ({task['appended']} rows)"
            for task in self._live_feeds
        ]
        return "Live: " + "; ".join(parts)

    # -- explorer helpers ---------------------------------------------------
    def _explorer_items(self) -> list[dict[str, Any]]:
        project = self.state.project
        items: list[dict[str, Any]] = [
            {
                "id": "project",
                "label": f"Project · {project.name}",
                "description": str(self.state.project_path or "unsaved"),
                "disabled": False,
            }
        ]
        for index, graph in enumerate(project.graphs):
            active = graph is self.state.active_graph
            plots = sum(len(layer.plots) for layer in graph.layers)
            items.append(
                {
                    "id": f"graph:{index}",
                    "label": f"{'● ' if active else ''}{graph.name}",
                    "description": f"{plots} plots · {graph_type_label(graph.graph_type)}",
                    "disabled": False,
                }
            )
        for book in project.workbooks:
            items.append(
                {
                    "id": f"workbook:{book.name}",
                    "label": f"{book.name}",
                    "description": f"{book.num_sheets} sheet(s)",
                    "disabled": False,
                }
            )
            for sheet in book.sheets:
                source = f"{book.name}/{sheet.name}"
                active_sheet = source == self.state.active_sheet
                items.append(
                    {
                        "id": f"sheet:{source}",
                        "label": f"{'● ' if active_sheet else ''}  {sheet.name}",
                        "description": f"{sheet.num_rows} × {sheet.num_columns}",
                        "disabled": False,
                    }
                )
                for column in sheet.columns:
                    items.append(
                        {
                            "id": f"column:{source}::{column.name}",
                            "label": f"    {column.name}",
                            "description": (
                                f"{column.col_type.value} · {len(column)} values"
                                + (f" · {column.units}" if column.units else "")
                            ),
                            "disabled": False,
                        }
                    )
        return items

    def _explorer_selection_object(self) -> tuple[str, Any, dict[str, Any]]:
        selected = self.explorer_selected or "project"
        project = self.state.project
        if selected == "project":
            return "project", project, {}
        if selected.startswith("graph:"):
            index = int(selected.split(":", 1)[1])
            if 0 <= index < len(project.graphs):
                return "graph", project.graphs[index], {"index": index}
        elif selected.startswith("workbook:"):
            name = selected.split(":", 1)[1]
            book = project.workbook(name)
            if book is not None:
                return "workbook", book, {"name": name}
        elif selected.startswith("sheet:"):
            source = selected.split(":", 1)[1]
            sheet = project.sheet(source)
            if sheet is not None:
                book_name = source.split("/", 1)[0]
                return (
                    "sheet",
                    sheet,
                    {
                        "source": source,
                        "book": project.workbook(book_name),
                    },
                )
        elif selected.startswith("column:"):
            rest = selected.split(":", 1)[1]
            if "::" in rest:
                source, column_name = rest.split("::", 1)
                sheet = project.sheet(source)
                column = sheet.column(column_name) if sheet is not None else None
                if sheet is not None and column is not None:
                    book_name = source.split("/", 1)[0]
                    return (
                        "column",
                        column,
                        {
                            "source": source,
                            "sheet": sheet,
                            "book": project.workbook(book_name),
                        },
                    )
        return "project", project, {}

    def _explorer_property_nodes(self) -> list[Any]:
        kind, obj, meta = self._explorer_selection_object()
        if obj is None:
            return [ui.text("Select an object in the project tree.", tone="secondary")]
        name = getattr(obj, "name", self.state.project.name)
        entries = [{"label": "Type", "value": kind.title()}]
        try:
            entries.append({"label": "Name", "value": str(name)})
            if kind == "project":
                entries.extend(
                    [
                        {"label": "Workbooks", "value": str(len(obj.workbooks))},
                        {"label": "Graphs", "value": str(len(obj.graphs))},
                        {
                            "label": "Sheets",
                            "value": str(
                                sum(len(book.sheets) for book in obj.workbooks)
                            ),
                        },
                        {
                            "label": "Path",
                            "value": str(self.state.project_path or "(unsaved)"),
                        },
                    ]
                )
            elif kind == "workbook":
                entries.extend(
                    [
                        {"label": "Worksheets", "value": str(obj.num_sheets)},
                        {
                            "label": "Rows",
                            "value": str(sum(sheet.num_rows for sheet in obj.sheets)),
                        },
                        {
                            "label": "Columns",
                            "value": str(
                                sum(sheet.num_columns for sheet in obj.sheets)
                            ),
                        },
                    ]
                )
            elif kind == "sheet":
                source = str(meta.get("source", ""))
                book_name = source.split("/", 1)[0] if "/" in source else ""
                entries.extend(
                    [
                        {"label": "Sheet id", "value": source},
                        {"label": "Type", "value": "Worksheet"},
                        {"label": "Workbook", "value": book_name},
                        {"label": "Rows", "value": str(obj.num_rows)},
                        {"label": "Columns", "value": str(obj.num_columns)},
                        {
                            "label": "Formulas",
                            "value": str(sum(1 for c in obj.columns if c.formula)),
                        },
                        {
                            "label": "Modified",
                            "value": "Unsaved session" if self.state.dirty else "Saved",
                        },
                    ]
                )
            elif kind == "graph":
                entries.extend(
                    [
                        {
                            "label": "Graph type",
                            "value": graph_type_label(obj.graph_type),
                        },
                        {"label": "Title", "value": obj.title or "(none)"},
                        {"label": "Layers", "value": str(obj.num_layers)},
                        {
                            "label": "Plots",
                            "value": str(sum(len(layer.plots) for layer in obj.layers)),
                        },
                        {
                            "label": "Journal",
                            "value": str(obj.journal_preset or "Default"),
                        },
                    ]
                )
            elif kind == "column":
                source = str(meta.get("source", ""))
                entries.extend(
                    [
                        {"label": "Column type", "value": obj.col_type.value},
                        {"label": "Units", "value": obj.units or "(none)"},
                        {"label": "Values", "value": str(len(obj))},
                        {
                            "label": "Decimals",
                            "value": "auto"
                            if obj.decimal is None
                            else str(obj.decimal),
                        },
                        {"label": "Formula", "value": obj.formula or "(none)"},
                        {"label": "Comment", "value": obj.comment or "(none)"},
                        {"label": "Source", "value": source},
                    ]
                )
        except Exception:  # noqa: BLE001
            entries = [{"label": "Name", "value": str(name)}]
        children: list[Any] = [
            ui.text_input(
                id="explorer-name",
                label="Name",
                value=str(name),
                commit_action="ui.explorer_rename",
            ),
            ui.metadata_list(entries=entries, id="explorer-metadata"),
            ui.text("QUICK ACTIONS", tone="secondary"),
            ui.wrap(
                [
                    ui.button(
                        "Open sheet",
                        id="explorer-open-worksheet",
                        action="select:worksheet",
                        disabled=self._current_sheet() is None,
                        selected=kind in ("sheet", "column"),
                    ),
                    ui.button(
                        "Plot column",
                        id="explorer-plot-column",
                        action="ui.plot_selected_column",
                        disabled=self._current_column() is None,
                    ),
                    ui.button(
                        "Open in Figure",
                        id="explorer-open-figure",
                        action="select:figure",
                        disabled=self.state.active_graph is None,
                    ),
                    ui.button(
                        "Rename",
                        id="explorer-open-rename",
                        action="ui.explorer_rename_dialog",
                        disabled=kind == "project",
                    ),
                    ui.button(
                        "Duplicate",
                        id="explorer-duplicate",
                        action="ui.explorer_duplicate",
                        disabled=kind == "column",
                    ),
                    ui.button(
                        "Delete…",
                        id="explorer-delete",
                        action="ui.explorer_delete",
                        disabled=kind == "project",
                    ),
                ],
                gap=6.0,
            ),
            ui.text("USED BY", tone="secondary"),
        ]
        try:
            users = self._graphs_using(obj)
        except Exception:  # noqa: BLE001
            users = []
        if users:
            children.extend(ui.badge(name, tone="info") for name in users)
        else:
            children.append(
                ui.text("No figures reference this object.", tone="secondary")
            )
        children.extend(
            [
                ui.divider(),
                ui.wrap(
                    [
                        ui.button(
                            "Add Workbook",
                            id="explorer-add-workbook",
                            action="data.add_workbook",
                        ),
                        ui.button(
                            "Add Worksheet",
                            id="explorer-add-sheet",
                            action="data.add_worksheet",
                        ),
                        ui.button(
                            "Add Graph",
                            id="explorer-add-graph",
                            action="data.add_graph",
                        ),
                        ui.button(
                            "Sample Data", id="explorer-sample", action="data.sample"
                        ),
                    ],
                    gap=6.0,
                ),
            ]
        )
        return children

    # -- analysis helpers ---------------------------------------------------
    def _analysis_values(
        self, tool: str, sheet_source: str, columns: list[str]
    ) -> dict[str, Any]:
        values: dict[str, Any] = {}
        spec = ANALYSIS_TOOLS.get(tool)
        if spec is None:
            return values
        x_default = next(
            (name for name in columns if name.upper().startswith("X")),
            columns[0] if columns else "",
        )
        y_candidates = [name for name in columns if name != x_default]
        y_default = next(
            (name for name in y_candidates if name.upper().startswith("Y")),
            y_candidates[0] if y_candidates else "",
        )
        second_y = next((name for name in y_candidates if name not in (y_default,)), "")
        defaults = {
            "sheet": sheet_source,
            "x": x_default,
            "y": y_default,
            "yerr": "",
            "a": y_default,
            "b": second_y,
        }
        for fld in spec.fields:
            key = f"{tool}:{fld.name}"
            if key in self._analysis_form_values:
                values[fld.name] = self._analysis_form_values[key]
            elif fld.name in defaults and defaults[fld.name] != "":
                values[fld.name] = defaults[fld.name]
        return values

    def _result_nodes(self, result: Any, *, prefix: str = "ana") -> list[Any]:
        if result is None:
            return [
                ui.empty_state(
                    "No analysis result yet",
                    description="Choose a tool, set its inputs and run it. Results appear here.",
                    id=f"{prefix}-placeholder",
                )
            ]
        title = getattr(result, "title", "Analysis result")
        summary = getattr(result, "summary", {}) or {}
        tables = getattr(result, "tables", {}) or {}
        parameters = getattr(result, "parameters", []) or []
        curves = getattr(result, "curves", {}) or {}
        children: list[Any] = [ui.heading(str(title), level=3, id=f"{prefix}-title")]
        if summary:
            children.append(
                ui.wrap(
                    [ui.metric(str(key), str(value)) for key, value in summary.items()],
                    gap=8.0,
                )
            )
        if parameters:
            children.append(ui.heading("Parameters", level=4))
            rows = [["Parameter", "Value", "Std err", "Description"]]
            for param in parameters:
                rows.append(
                    [
                        param.name,
                        f"{param.value:.6g}",
                        "" if param.error is None else f"{param.error:.3g}",
                        param.description,
                    ]
                )
            children.append(
                ui.table(
                    headers=rows[0],
                    rows=rows[1:],
                    id=f"{prefix}-parameters-table",
                )
            )
        for table_index, (table_name, rows) in enumerate(tables.items()):
            if not rows:
                continue
            headers = [str(cell) for cell in rows[0]]
            body = [[str(cell) for cell in row] for row in rows[1:]]
            children.append(ui.heading(str(table_name), level=4))
            children.append(
                ui.table(
                    headers=headers,
                    rows=body,
                    id=f"{prefix}-table-{table_index}",
                )
            )
        notes = getattr(result, "notes", "")
        if notes:
            children.append(ui.text(str(notes), tone="secondary"))
        if curves:
            names = list(curves.keys())
            selected_curve = (
                self._analysis_curve if self._analysis_curve in curves else names[0]
            )
            selected_sheet = self._analysis_sheet or (
                self.state.active_sheet or self._first_sheet_source()
            )
            children.append(ui.divider())
            children.append(
                ui.grid(
                    [
                        ui.select(
                            id=f"{prefix}-result-curve",
                            label="Curve",
                            value=selected_curve,
                            options=[(name, name) for name in names],
                            action="ui.analysis_result_curve",
                        ),
                        ui.select(
                            id=f"{prefix}-result-sheet",
                            label="Target worksheet",
                            value=selected_sheet,
                            options=self._sheet_options(),
                            action="ui.analysis_result_sheet",
                        ),
                    ],
                    columns=2,
                    gap=8.0,
                )
            )
            children.append(
                ui.wrap(
                    [
                        ui.button(
                            "Add as columns",
                            id=f"{prefix}-add-columns",
                            action="ui.analysis_add_columns",
                        ),
                        ui.button(
                            "Plot on active graph",
                            id=f"{prefix}-plot-curve",
                            action="ui.analysis_plot_curve",
                        ),
                    ],
                    gap=6.0,
                )
            )
        if summary or parameters:
            children.append(
                ui.button(
                    "Annotate on graph",
                    id=f"{prefix}-annotate",
                    action="ui.analysis_annotate",
                )
            )
        return children

    def _result_node(self, result: Any) -> Any:
        return ui.card(self._result_nodes(result, prefix="ana"), title="Result")

    # -- fingerprints for incremental publication ---------------------------
    def _palette_results_sig(self) -> Any:
        palette = self._palette
        if palette is None or not palette.is_open:
            return None
        return (
            palette.query,
            palette.selected_index,
            tuple(spec.id for spec in palette.results[:12]),
        )

    def _fingerprints(self) -> dict[str, Any]:
        state = self.state
        graph = state.active_graph
        layer = self._selected_layer() or (
            graph.first_layer if graph is not None else None
        )
        palette = self._palette
        return {
            "menu": (
                self.active_menu,
                state.app_theme,
                graph.graph_type if graph is not None else None,
                graph.journal_preset if graph is not None else None,
                graph.plot_theme if graph is not None else None,
                bool(graph.show_grid) if graph is not None else False,
                bool(state.hover_enabled),
                bool(self.recorder.active),
                bool(self.open_dialog == "console"),
                tuple(self.recent_projects()),
                state.active_graph_name,
                bool(state.commands.can_undo),
                bool(state.commands.can_redo),
            ),
            "toolbar": (
                graph.name if graph is not None else None,
                bool(graph.show_grid) if graph is not None else False,
                bool(state.hover_enabled),
                bool(palette.is_open) if palette is not None else False,
                bool(self.recorder.active),
                state.selection,
                self._current_sheet() is not None,
                bool(state.commands.can_undo),
                bool(state.commands.can_redo),
                bool(self.inspector_visible),
            ),
            "inspector": (
                self._ui_version,
                state.selection,
                state.app_theme,
                graph.name if graph is not None else None,
                state.active_graph_index,
                tuple(sorted(self._add_plot_state.items())),
                self.export_path,
                len(graph.annotations) if graph is not None else 0,
                sum(len(layer.ref_lines) for layer in graph.layers)
                if graph is not None
                else 0,
                len(state.drawings()),
                tuple(layer.plots) if layer is not None else (),
            ),
            "explorer": (
                self._ui_version,
                self.explorer_selected,
                state.active_graph_name,
                state.active_sheet,
                state.project_path,
            ),
            "analysis": (
                self._ui_version,
                self.analysis_tool,
                self._analysis_result_token,
                state.active_sheet,
                id(state.project),
            ),
            "console": (
                self._console_version,
                self._ui_version,
                self.console_input,
                str(self.dialog_data.get("console_script_path", "")),
                bool(self.recorder.active) if self.recorder is not None else False,
                self.recorder.count if self.recorder is not None else 0,
            ),
            "timeline": (
                state.commands.current_id,
                len(state.commands.timeline),
                state.commands.last_change,
            ),
            "dialog": (
                self.open_dialog,
                self._dialog_section,
                self._dialog_version,
                self.dialog_error,
                self.dialog_message,
            ),
            "worksheet_side": (
                self._ui_version,
                state.active_sheet,
                self._current_sheet() is not None,
                self._selected_column_index(),
                tuple(
                    (c.name, c.col_type.value, c.units, c.comment, c.decimal, c.formula)
                    for c in (
                        self._current_sheet().columns
                        if self._current_sheet() is not None
                        else []
                    )
                ),
            ),
            "worksheet_bar": (
                self._ui_version,
                state.active_sheet,
                tuple(self._current_sheet().column_names)
                if self._current_sheet() is not None
                else (),
            ),
        }

    # -- lifecycle hooks (lazy views) --------------------------------------
    def _build_sections(self) -> list[Any]:
        if self._views is None:
            self._views = DesktopViews(self)
        return self._views.build_sections()

    def _figure_root_node(self) -> Any:
        return self._views.figure_root()

    def _canvas_node(self) -> Any:
        return self._views.canvas_host()

    def _inspector_container_node(self) -> Any:
        return self._views.inspector_container()

    def _palette_container_node(self, sec: str = "figure") -> Any:
        return self._views.palette_container(sec)

    def _palette_results_node(self, sec: str = "figure") -> Any:
        return self._views.palette_results(sec)

    def _analysis_content_node(self) -> Any:
        return self._views.analysis_root()

    def _worksheet_content_node(self) -> Any:
        return self._views.worksheet_root()

    # -- state replacement on new/open -------------------------------------
    def _replace_state(self, state: EditorState) -> None:
        if self.recorder is not None:
            with contextlib.suppress(Exception):
                self.recorder.stop()
        if self.provenance is not None:
            self.provenance.detach()
        state.app_theme = self.app_theme
        if state.active_sheet is None:
            state.active_sheet = (
                f"{state.project.workbooks[0].name}/{state.project.workbooks[0].sheets[0].name}"
                if state.project.workbooks and state.project.workbooks[0].sheets
                else None
            )
        self.state = state
        self._controller = EditorController(state)
        self.recorder = MacroRecorder(state.commands)
        self.provenance = ProvenanceLog()
        self.provenance.attach(state.commands)
        self.console_runtime = ConsoleRuntime(state.project, state.commands)
        self.analysis_result = None
        self.dialog_result = None
        self._analysis_form_values.clear()
        self._analysis_curve = ""
        self._analysis_sheet = ""
        self._analysis_result_token += 1
        self._reset_add_plot_state()
        self.explorer_selected = "project"
        self.explorer_filter = ""
        self.tool_mode = "select"
        self.timeline_selected_id = None
        self.timeline_compare_id = None
        self.copied_snippet = ""
        self.console_input = ""
        self._scene = None
        self._worksheet_view = None
        self._worksheet_editor = None
        self._worksheet_scene = None
        self._worksheet_scene_sheet = None
        self._worksheet_scene_force_replace = True
        self._worksheet_dirty = True
        self._worksheet_message = ""
        self._pending_select_column = None
        self._force_scene_replace = True
        self._live_feeds.clear()
        self._tick_interval = None
        self._refresh_tick_interval()
        self._last_autosave = 0.0
        self._last_autosave_at = None
        self._last_save_at = None
        self.open_dialog = None
        self.dialog_data = {}
        self.dialog_error = ""
        self.dialog_message = ""
        self._dialog_version += 1
        self._console_version += 1
        self._ui_version += 1
        self._last_autosave = 0.0
        self._init_workspace_scenes()
        self._worksheet_dirty = True
        self._worksheet_scene_force_replace = True
        self._refresh_tick_interval()
        self._brush_source = None
        self._brush_rows = frozenset()

    # -- live data helpers --------------------------------------------------
    def _start_live_feed(self) -> bool:
        data = self.dialog_data
        raw_path = str(data.get("path", "")).strip()
        if not raw_path:
            self.dialog_error = "Choose a file first."
            return False
        separator_label = str(data.get("separator", "Comma (CSV)"))
        delimiter = DELIMITERS.get(separator_label, separator_label[:1] or ",")
        source = LiveFileSource(Path(raw_path), delimiter=delimiter)
        book_name = str(data.get("book", "")).strip()
        book = self.state.project.workbook(book_name)
        if book is None:
            self.dialog_error = "Create or select a workbook first."
            return False
        sheet_name = f"Live {_safe_filename(source.path.stem)}"
        sheet = book.sheet(sheet_name)
        if sheet is None:
            sheet = Worksheet(sheet_name)
            if self._push(AddWorksheetCommand(book, sheet)):
                pass
        try:
            interval = max(50, int(float(str(data.get("interval", 500)))))
        except (TypeError, ValueError):
            interval = 500
        self._live_feeds.append(
            {"source": source, "sheet": sheet, "appended": 0, "interval": interval}
        )
        self._tick_interval = None
        self._refresh_tick_interval()
        self.state.active_sheet = f"{book.name}/{sheet.name}"
        self._worksheet_view = None
        self._worksheet_dirty = True
        self.dialog_error = ""
        self._set_status(f"Tailing {source.path.name} -> {sheet.name}")
        return True

    def _stop_live_feeds(self) -> bool:
        self._live_feeds.clear()
        self._refresh_tick_interval()
        self._set_status("Live feeds stopped.")
        return True

    def _poll_live_feeds(self) -> bool:
        changed = False
        for task in list(self._live_feeds):
            source: LiveFileSource = task["source"]
            sheet: Worksheet = task["sheet"]
            rows = source.poll()
            if not rows:
                continue
            if sheet.num_columns == 0:
                names = source.columns() or [f"C{i + 1}" for i in range(len(rows[0]))]
                commands: list[Any] = []
                for index, name in enumerate(names):
                    commands.append(
                        AddColumnCommand(
                            sheet,
                            Column(
                                name,
                                ColumnType.X if index == 0 else ColumnType.Y,
                            ),
                        )
                    )
                if commands:
                    self._push(MacroCommand(commands, "Live Columns"))
            width = min(len(rows[0]), sheet.num_columns)
            trimmed = [row[:width] for row in rows]
            self._push(SetCellsCommand(sheet, sheet.num_rows, 0, trimmed))
            task["appended"] = int(task.get("appended", 0)) + len(trimmed)
            changed = True
        return changed

    # -- action dispatch ----------------------------------------------------
    def _dispatch_action(self, action: str, event: Any) -> bool:
        payload = dict(getattr(event, "payload", None) or {})
        node_id = str(getattr(event, "node_id", "") or "")
        self._note_active_section(node_id)
        if self._actions is not None:
            spec = self._actions.get(action)
            if spec is not None and spec.action and spec.action != action:
                action = spec.action
        if action.startswith("theme:"):
            action = action.split(":", 1)[1]
        state = self.state
        graph = state.active_graph
        sheet = self._current_sheet()

        # ---- dialog field/select/toggle/path actions ---------------------
        if action.startswith("ui.dialog_field:"):
            field = action.split(":", 1)[1]
            value = _payload_value(payload, "value", "")
            self.dialog_data[field] = value
            if self.open_dialog == "formula" and field == "formula":
                self._update_formula_preview(str(value))
                self._dialog_version += 1
                return True
            if self.open_dialog == "shortcuts" and field == "filter":
                self._dialog_version += 1
                return True
            if self.open_dialog == "fill_column" and field in {
                "start",
                "stop",
                "step",
                "expression",
            }:
                self._update_fill_preview()
                self._dialog_version += 1
                return True
            if self.open_dialog == "import" and field == "skip_rows":
                self.dialog_data["skip_rows"] = str(value)
            return False
        if action.startswith("ui.dialog_select:"):
            field = action.split(":", 1)[1]
            value = _payload_value(payload, "value", "")
            self.dialog_data[field] = value
            if self.open_dialog == "add_plot" and field == "sheet":
                self._reset_dialog_plot_columns()
            if (
                self.open_dialog in ("export_graph",)
                and field == "format"
                and str(value).lower() in SUPPORTED_FORMATS
            ):
                current = str(self.dialog_data.get("path", "") or "")
                if current:
                    self.dialog_data["path"] = str(
                        Path(current).with_suffix(f".{str(value).lower()}")
                    )
            self._dialog_version += 1
            return True
        if action.startswith("ui.dialog_format:"):
            value = action.split(":", 1)[1].lower()
            if value in SUPPORTED_FORMATS:
                self.dialog_data["format"] = value
                current = str(self.dialog_data.get("path", "") or "")
                if current:
                    self.dialog_data["path"] = str(
                        Path(current).with_suffix(f".{value}")
                    )
                self._dialog_version += 1
                return True
            return False
        if action.startswith("ui.dialog_toggle:"):
            field = action.split(":", 1)[1]
            self.dialog_data[field] = _as_bool(_payload_value(payload, "value", False))
            self._dialog_version += 1
            return True
        if action.startswith("ui.dialog_path:"):
            field = action.split(":", 1)[1]
            value = str(_payload_value(payload, "value", "") or "")
            self.dialog_data[field] = value
            source_kind = str(payload.get("source", "manual"))
            event_kind = str(getattr(event, "event", "") or "")
            if event_kind == "change" and source_kind == "manual":
                return False
            self._dialog_version += 1
            return True
        if action.startswith("ui.dialog_add_plot_"):
            field = action.rsplit("_", 1)[1]
            if field == "sheet":
                value = str(_payload_value(payload, "value", "") or "")
                self.dialog_data["sheet"] = value
                columns = self._columns_for(value)
                self.dialog_data["x"] = next(
                    (c for c in columns if c.upper().startswith("X")),
                    columns[0] if columns else "",
                )
                self.dialog_data["y"] = next(
                    (c for c in columns if c.upper().startswith("Y")),
                    columns[1] if len(columns) > 1 else (columns[0] if columns else ""),
                )
            elif field in ("x", "y", "style"):
                self.dialog_data[field] = _payload_value(payload, "value", "")
            self._dialog_version += 1
            return True
        if action.startswith("dialog."):
            return self._handle_dialog_action(action.split(".", 1)[1], payload, node_id)

        # ---- palette ----------------------------------------------------
        if action == "ui.palette_query":
            if self._palette is not None:
                self._palette.set_query(str(_payload_value(payload, "value", "") or ""))
            return True
        if action == "ui.palette_confirm":
            if self._palette is not None:
                value = payload.get("value")
                if value not in (None, ""):
                    self._palette.set_query(str(value))
                spec = self._palette.confirm()
                if spec is None:
                    return True
                self._palette.close()
                return self._dispatch_action(spec.action or spec.id, event)
            return False
        if action in {
            "ui.command_palette",
            "command_palette",
            "tools.palette",
            "ui.palette_open",
        }:
            if self._palette is not None:
                if self._palette.is_open:
                    self._palette.close()
                else:
                    self._palette.open("")
            return True
        if action == "ui.palette_close":
            if self._palette is not None:
                self._palette.close()
            return True
        if action == "ui.palette_run":
            marker = "palette-result-"
            if marker in node_id and self._palette is not None:
                action_id = node_id.split(marker, 1)[1]
                spec = (
                    self._actions.get(action_id) if self._actions is not None else None
                )
                self._palette.close()
                if spec is not None:
                    return self._dispatch_action(spec.action or spec.id, event)
            return True

        # ---- file -------------------------------------------------------
        if action == "file.new":
            if self.state.dirty and bool(self.prefs.get("warn_on_discard", True)):
                self._open_dialog("confirm_discard", action="new")
            else:
                self._new_project()
            return True
        if action == "ui.open_project":
            path = str(_payload_value(payload, "value", "") or "").strip()
            if path:
                return self._open_project_path(path)
            self._open_dialog("open_project")
            return True
        if action.startswith("file.open_recent:"):
            try:
                index = int(action.rsplit(":", 1)[1])
            except ValueError:
                return False
            recent = self.recent_projects()
            if 0 <= index < len(recent):
                return self._open_project_path(recent[index])
            return True
        if action == "ui.save":
            return self._save_project()
        if action == "file.save_as":
            self._open_dialog(
                "save_as",
                path=self.state.project_path
                or str(
                    Path.cwd() / f"{_safe_filename(self.state.project.name)}.rsproj"
                ),
            )
            return True
        if action == "file.import":
            self._open_dialog("import")
            return True
        if action == "file.close":
            if self.open_dialog:
                self._close_dialog()
                return True
            self._set_status("Use File > Exit or close the window to exit.")
            return True
        if action == "file.exit":
            self._set_status("Close the window to exit GraphMatrix.")
            return True

        # ---- edit -------------------------------------------------------
        if action == "ui.undo":
            return self._undo()
        if action == "ui.redo":
            return self._redo()
        if action == "ui.edit_inline":
            if state.selection and state.begin_edit(state.selection):
                return True
            self._set_status("Select a title, label, annotation or legend to edit.")
            return True
        if action == "ui.delete":
            ok = state.delete_selection()
            if ok:
                self.state.dirty = True
                self.state.mark_changed()
                self._touch_ui()
                self._worksheet_dirty = True
            return ok
        if action == "edit.timeline":
            self._open_dialog("timeline")
            return True

        # ---- view -------------------------------------------------------
        if action == "ui.shell_theme":
            theme = normalise_shell_theme(_payload_value(payload, "value", ""))
            self.dialog_data["shell_theme"] = theme
            if self.open_dialog != "preferences":
                self._apply_shell_theme_config(theme)
                self._save_prefs()
            self._dialog_version += 1
            self._touch_ui()
            return True
        if action == "ui.inspector_accordion":
            item_id = str(payload.get("item_id") or "")
            expanded = _as_bool(payload.get("expanded"), False)
            if item_id not in INSPECTOR_SECTION_IDS:
                return False
            if expanded:
                self._inspector_expanded.add(item_id)
            else:
                self._inspector_expanded.discard(item_id)
            self._touch_ui()
            return True
        if action in {"ui.tool_select", "ui.tool_pan", "ui.tool_text"}:
            mode = action.rsplit("_", 1)[1]
            self.tool_mode = mode if mode in ("select", "pan", "text") else "select"
            if state.drag is not None and self._controller is not None:
                self._controller.cancel_drag()
            if mode == "pan":
                self._set_status("Pan tool: drag the canvas to pan the view")
            elif mode == "text":
                self._set_status("Text tool: click the canvas to place an annotation")
            else:
                self._set_status("Select tool: click or drag objects on the canvas")
            self._touch_ui()
            return True
        if action == "ui.explorer_filter":
            self.explorer_filter = str(_payload_value(payload, "value", "") or "")
            self._touch_ui()
            return True
        if action == "ui.explorer_filter_clear":
            self.explorer_filter = ""
            self._touch_ui()
            return True
        if action == "ui.explorer_rename_dialog":
            kind, obj, _meta = self._explorer_selection_object()
            if obj is None or kind == "project":
                return True
            name = str(getattr(obj, "name", ""))
            self._open_dialog("rename", name=name, current=name)
            return True
        if action == "ui.explorer_duplicate":
            return self._explorer_duplicate()
        if action == "ui.explorer_clear_recent":
            self.prefs["recent_projects"] = []
            self._save_prefs()
            self._touch_ui()
            self._set_status("Cleared recent projects")
            return True
        if action == "ui.toggle_inspector":
            self.inspector_visible = not self.inspector_visible
            self._touch_ui()
            self._set_status(
                "Properties panel shown"
                if self.inspector_visible
                else "Properties panel hidden"
            )
            return True
        if action.startswith("ui.edit_color:"):
            target = action.split(":", 1)[1]
            info = self._color_dialog_info(target)
            if info is None:
                return True
            label, value, apply_action = info
            self._open_dialog(
                "color",
                target=target,
                label=label,
                value=value,
                apply_action=apply_action,
            )
            return True
        if action == "ui.color_dialog_value":
            color = self._valid_color(
                _payload_value(payload, "value", ""), allow_blank=False
            )
            if color is None:
                return False
            self.dialog_data["value"] = color
            self._dialog_version += 1
            return True
        if action == "ui.set_theme":
            return self._apply_theme(str(_payload_value(payload, "value", "") or ""))
        if action.startswith("view.theme:"):
            return self._apply_theme(action.split(":", 1)[1])
        if action == "view.theme":
            self._open_dialog("theme")
            return True
        if action == "view.preferences":
            self._open_dialog("preferences", **copy.deepcopy(self.prefs))
            return True
        if action == "view.reset_layout":
            state.zoom = 1.0
            state.pan = (0.0, 0.0)
            state.selection = None
            self._inspector_expanded = set(INSPECTOR_DEFAULT_EXPANDED)
            self.inspector_visible = True
            state.mark_changed()
            self._touch_ui()
            self._set_status("Workspace layout reset.")
            return True
        if action in ("view.next_tab", "view.prev_tab"):
            graphs = self.state.project.graphs
            if not graphs:
                return False
            current = state.active_graph
            index = graphs.index(current) if current in graphs else 0
            step = 1 if action == "view.next_tab" else -1
            state.set_active_graph(graphs[(index + step) % len(graphs)].name)
            state.dirty = False
            self._reset_add_plot_state()
            self._set_status(
                f"Active graph: {state.active_graph.name if state.active_graph else ''}"
            )
            return True
        if action == "ui.zoom_in":
            return self._controller.zoom_in() if self._controller else False
        if action == "ui.zoom_out":
            return self._controller.zoom_out() if self._controller else False
        if action == "ui.fit":
            return self._controller.fit() if self._controller else False
        if action == "ui.toggle_grid" and graph is not None:
            self._push(
                SetAttributesCommand(
                    graph,
                    "Toggle Grid",
                    show_grid=not bool(graph.show_grid),
                ),
                worksheet=False,
            )
            return True
        if action == "ui.toggle_hover":
            state.hover_enabled = not state.hover_enabled
            if not state.hover_enabled and self._controller is not None:
                self._controller.last_hover = None
                self._controller.last_crosshair = None
            state.mark_changed()
            self._touch_ui()
            return True

        # ---- project / graph selection ----------------------------------
        if action == "ui.select_graph" or action.startswith(
            ("ui.select_graph_tab:", "ui.graph_tab:")
        ):
            value = str(_payload_value(payload, "value", "") or "")
            if ":" in action and not value:
                value = action.split(":", 1)[1]
            if value and state.project.graph(value) is not None:
                state.set_active_graph(value)
                state.dirty = False
                self.tool_mode = "select"
                self._reset_add_plot_state()
                self._set_status(f"Active graph: {value}")
                return True
            return False
        if action == "ui.select_sheet" or action.startswith(
            ("ui.select_sheet_tab:", "ui.ws_sheet:")
        ):
            value = str(_payload_value(payload, "value", "") or "")
            if ":" in action and not value:
                value = action.split(":", 1)[1]
            if value and state.project.sheet(value) is not None:
                state.set_active_sheet(value)
                self._worksheet_view = None
                self._worksheet_dirty = True
                self.timeline_selected_id = None
                self._set_status(f"Active worksheet: {value}")
                return True
            return False
        if action.startswith("ui.select_layer"):
            index: int | None = None
            if ":" in action:
                try:
                    index = int(action.rsplit(":", 1)[1])
                except ValueError:
                    index = None
            if index is None and "layer-btn-" in node_id:
                try:
                    index = int(node_id.rsplit("-", 1)[1])
                except ValueError:
                    index = None
            if (
                graph is not None
                and index is not None
                and 0 <= index < len(graph.layers)
            ):
                layer = graph.layers[index]
                state.select(f"plot:{index}:0" if layer.plots else f"axis:{index}:x")
                return True
            return False
        if action.startswith("ui.select_plot"):
            layer_index = plot_index = None
            if ":" in action:
                try:
                    _p, ltxt, ptxt = action.split(":", 2)
                    layer_index, plot_index = int(ltxt), int(ptxt)
                except (ValueError, IndexError):
                    pass
            if layer_index is None and "plot-btn-" in node_id:
                try:
                    _a, _b, ltxt, ptxt = node_id.split("-", 3)
                    layer_index, plot_index = int(ltxt), int(ptxt)
                except (ValueError, IndexError):
                    pass
            if layer_index is not None and plot_index is not None:
                state.select(f"plot:{layer_index}:{plot_index}")
                return True
            return False
        if action.startswith("ui.select_element:"):
            target = action.split(":", 1)[1]
            state.select(target)
            return True
        if action == "ui.explorer_select":
            item_id = str(payload.get("id") or payload.get("item_id") or "")
            if item_id:
                self.explorer_selected = item_id
                self._select_explorer_target(item_id)
                self._touch_ui()
                state.mark_changed()
            return True

        # ---- graph / inspector fields -----------------------------------
        handled, result = self._handle_graph_field_action(
            action, payload, node_id, graph
        )
        if handled:
            return result

        # ---- data / structure -------------------------------------------
        if action == "data.add_workbook":
            return self._add_workbook()
        if action == "data.add_worksheet":
            return self._add_worksheet()
        if action == "data.add_graph" or action == "graph.new_from_data":
            return self._add_graph()
        if action == "data.sample":
            return self._add_sample_data()
        if action in {
            "ui.add_plot_sheet",
            "ui.add_plot_style",
            "ui.add_plot_x",
            "ui.add_plot_y",
            "ui.add_plot_legend",
        }:
            fields = self._add_plot_fields()
            if graph is None:
                return False
            if action == "ui.add_plot_sheet":
                source = str(_payload_value(payload, "value", "") or "")
                fields["sheet"] = source
                columns = self._columns_for(source) or self._all_column_pairs()
                fields["x"] = next(
                    (c for c in columns if c.upper().startswith("X")),
                    columns[0] if columns else "",
                )
                fields["y"] = next(
                    (c for c in columns if c.upper().startswith("Y")),
                    columns[1] if len(columns) > 1 else (columns[0] if columns else ""),
                )
            elif action == "ui.add_plot_style":
                fields["style"] = str(
                    _payload_value(payload, "value", "") or PlotStyle.LINE_SYMBOL.value
                )
            elif action == "ui.add_plot_x":
                fields["x"] = str(_payload_value(payload, "value", "") or "")
            elif action == "ui.add_plot_y":
                fields["y"] = str(_payload_value(payload, "value", "") or "")
            else:
                fields["legend"] = str(_payload_value(payload, "value", "") or "")
            self._touch_ui()
            return True
        if action == "ui.add_plot":
            return self._add_plot_from_fields()
        if action == "graph.add_plot_dialog" or action in {"ui.add_plot_dialog"}:
            self._open_dialog("add_plot", **self._add_plot_fields())
            return True
        if action == "ui.add_layer":
            return self._add_layer()
        if action.startswith("ui.remove_layer:"):
            return self._remove_layer(int(action.rsplit(":", 1)[1]))
        if action.startswith("ui.remove_plot:"):
            parts = action.split(":")
            return self._remove_plot(int(parts[1]), int(parts[2]))
        if action == "ui.add_annotation" or action == "new_annotation":
            added = state.add_annotation("New text")
            if added is not None:
                self.state.dirty = True
                self._touch_ui()
                self._set_status("Double-click the annotation to edit its text")
                return True
            self._set_status("Create or open a graph first.")
            return True
        if action == "ui.add_hline" or action == "add_refline":
            added = state.add_reference_line("h")
            if added is not None:
                self.state.dirty = True
                self._touch_ui()
                self._set_status("Reference line added")
                return True
            return False
        if action == "ui.add_vline":
            added = state.add_reference_line("v")
            if added is not None:
                self.state.dirty = True
                self._touch_ui()
                self._set_status("Vertical reference line added")
                return True
            return False
        if action.startswith("ui.draw."):
            kind = action.split("ui.draw.", 1)[1]
            added = state.add_drawing(kind)
            if added is not None:
                self.state.dirty = True
                self._touch_ui()
                self._set_status(f"Added {added.kind.value} drawing")
                return True
            return False
        if action == "ui.plot_selected_column":
            return self._plot_selected_column()
        if action in {
            "data.add_row",
            "data.add_column",
            "data.insert_row",
            "data.insert_row_below",
            "data.delete_rows",
            "data.delete_columns",
            "data.insert_column_left",
            "data.insert_column_right",
            "ui.move_column_left",
            "ui.move_column_right",
        }:
            return self._worksheet_structure_action(action)
        if action == "ui.ws_copy":
            return self._worksheet_copy()
        if action == "ui.ws_cut":
            return self._worksheet_cut()
        if action == "ui.ws_paste":
            return self._worksheet_paste()
        if action == "ui.ws_clear":
            return self._worksheet_blank_selection()
        if action == "ui.ws_formula_commit":
            return self._worksheet_formula_commit(
                str(_payload_value(payload, "value", "") or "")
            )
        if action.startswith("ui.ws_fill_field:"):
            field = action.rsplit(":", 1)[1]
            self.dialog_data[field] = str(_payload_value(payload, "value", "") or "")
            self._touch_ui()
            return True
        if action == "ui.ws_fill_apply":
            return self._apply_fill_column_from_side()
        if action == "ui.ws_formula_dialog":
            column = self._current_column()
            if column is None:
                return False
            self._open_dialog("formula", formula=column.formula)
            self._update_formula_preview(column.formula)
            self._dialog_version += 1
            return True
        if action == "ui.ws_fill_dialog":
            column = self._current_column()
            if column is None:
                return False
            self._open_dialog(
                "fill_column",
                start=str(self.dialog_data.get("start", "0")),
                stop=str(self.dialog_data.get("stop", "10")),
                step=str(self.dialog_data.get("step", "1")),
                expression=str(self.dialog_data.get("expr", "x")),
            )
            self._update_fill_preview()
            self._dialog_version += 1
            return True
        if action in {
            "ui.set_column_name",
            "ui.set_column_type",
            "ui.set_column_units",
            "ui.set_column_comment",
            "ui.set_column_decimals",
            "ui.set_column_formula",
        }:
            return self._apply_column_field_action(action, payload)

        # ---- graph menu actions -----------------------------------------
        if action.startswith("graph.type:"):
            value = action.split(":", 1)[1]
            return self._apply_graph_type(value)
        if action == "graph.type":
            self._open_dialog("graph_type")
            return True
        if action.startswith("graph.journal:"):
            name = action.split(":", 1)[1]
            return self._apply_journal(name)
        if action == "graph.journal":
            self._open_dialog("journal")
            return True
        if action == "graph.plot_theme_menu":
            return False
        if action.startswith("graph.plot_theme:"):
            value = action.split(":", 1)[1]
            if value == "__app__":
                value = ""
            return self._set_plot_theme(value)
        if action == "graph.hover":
            return self._dispatch_action("ui.toggle_hover", event)
        if action == "graph.palette":
            self._open_dialog("palette_info")
            return True
        if action == "graph.save_template":
            graph = state.active_graph
            if graph is None:
                self._set_status("Open a graph first")
                return True
            self._open_dialog(
                "save_template",
                path=str(Path.cwd() / f"{_safe_filename(graph.name)}.rstpl"),
            )
            return True
        if action == "graph.apply_template":
            if graph is None:
                self._set_status("Open a graph first")
                return True
            self._open_dialog("apply_template")
            return True

        # ---- analysis ---------------------------------------------------
        if action == "ui.analysis_tool" or action.startswith("ui.analysis_tool:"):
            value = str(_payload_value(payload, "value", "") or "")
            if action.startswith("ui.analysis_tool:"):
                value = action.split(":", 1)[1]
            if value in ANALYSIS_TOOLS:
                self.analysis_tool = value
                self.analysis_result = None
                self._analysis_result_token += 1
                self._dialog_data_tool = value
                self._touch_ui()
                return True
            return False
        if action == "ui.analysis_reset":
            tool = self.analysis_tool
            for key in [
                key for key in self._analysis_form_values if key.startswith(f"{tool}:")
            ]:
                self._analysis_form_values.pop(key, None)
            self.analysis_result = None
            self._analysis_result_token += 1
            self._touch_ui()
            self._set_status(f"Reset {tool} inputs")
            return True
        if action.startswith("ui.analysis_field:"):
            parts = action.split(":")
            if len(parts) >= 3:
                tool, field = parts[1], ":".join(parts[2:])
                value = _payload_value(payload, "value")
                self._analysis_form_values[f"{tool}:{field}"] = value
                if field == "sheet":
                    spec = ANALYSIS_TOOLS.get(tool)
                    if spec is not None:
                        for fld in spec.fields:
                            if fld.kind == "column":
                                self._analysis_form_values.pop(
                                    f"{tool}:{fld.name}", None
                                )
                    if self.open_dialog == "analysis":
                        self.dialog_data["sheet"] = str(value or "")
                        self.dialog_data["x"] = ""
                        self.dialog_data["y"] = ""
                        self.dialog_data["yerr"] = ""
                        self._dialog_version += 1
                    else:
                        self._touch_ui()
                    return True
                if self.open_dialog == "analysis":
                    spec = ANALYSIS_TOOLS.get(tool)
                    fld = spec.field(field) if spec is not None else None
                    event_kind = str(getattr(event, "event", "") or "")
                    if (
                        fld is not None and fld.kind in ("select", "sheet", "column")
                    ) or event_kind == "commit":
                        self._dialog_version += 1
                        return True
                    return False
            return False
        if action.startswith("analyze.open:"):
            tool_id = action.split(":", 1)[1]
            if tool_id in ANALYSIS_TOOLS:
                self.analysis_tool = tool_id
                self.dialog_result = None
                self._open_dialog("analysis", tool=tool_id)
                return True
            return False
        if action == "analyze.digitize":
            self.dialog_result = None
            self._open_dialog("digitize")
            return True
        if action == "analyze.smooth":
            self.analysis_tool = "signal"
            self._analysis_form_values["signal:operation"] = "Moving Average"
            self.dialog_result = None
            self._open_dialog("analysis", tool="signal")
            return True
        if action.startswith("analysis.run:"):
            tool_id = action.split(":", 1)[1].split("?", 1)[0]
            return self._run_analysis(tool_id)
        if action == "ui.analysis_result_curve":
            self._analysis_curve = str(_payload_value(payload, "value", "") or "")
            self._touch_ui()
            return True
        if action == "ui.analysis_result_sheet":
            self._analysis_sheet = str(_payload_value(payload, "value", "") or "")
            self._touch_ui()
            return True
        if action == "ui.analysis_add_columns":
            return self._result_add_columns()
        if action == "ui.analysis_plot_curve":
            return self._result_plot_curve()
        if action == "ui.analysis_annotate":
            return self._result_annotate()

        # ---- export -----------------------------------------------------
        if (
            action == "ui.export"
            or action == "export.graph"
            or action == "graph.export"
        ):
            path = str(_payload_value(payload, "value", "") or "").strip()
            if path:
                return self._export_to_path(path)
            if graph is None:
                self._set_status("Open a graph to export.")
                return True
            fmt = self.prefs.get("export_format", "pdf")
            self._open_dialog(
                "export_graph",
                path=self.export_path
                or str(Path.cwd() / f"{_safe_filename(graph.name)}.{fmt}"),
                format=fmt,
                width_mm=self.prefs.get("export_width_mm", 180.0),
                height_mm=self.prefs.get("export_height_mm", 120.0),
                dpi=self.prefs.get("export_dpi", 300),
                transparent=self.prefs.get("export_transparent", False),
                white_background=self.prefs.get("export_white_background", False),
                match_aspect=self.prefs.get("export_match_aspect", True),
                show_grid=self.prefs.get("export_show_grid", False),
                preserve_view=bool(state.zoom != 1.0 or state.pan != (0.0, 0.0)),
            )
            return True
        if action == "export.all_graphs":
            self._open_dialog(
                "export_all",
                directory=str(Path.cwd()),
                format=self.prefs.get("export_format", "pdf"),
                width_mm=self.prefs.get("export_width_mm", 180.0),
                height_mm=self.prefs.get("export_height_mm", 120.0),
                dpi=self.prefs.get("export_dpi", 300),
                transparent=self.prefs.get("export_transparent", False),
                white_background=self.prefs.get("export_white_background", False),
                match_aspect=self.prefs.get("export_match_aspect", True),
                show_grid=self.prefs.get("export_show_grid", False),
            )
            return True
        if action == "export.sheet":
            if sheet is None:
                self._set_status("No worksheet to export.")
                return True
            self._open_dialog(
                "export_sheet",
                path=str(Path.cwd() / f"{_safe_filename(sheet.name)}.csv"),
            )
            return True
        if action == "export.script":
            self._open_dialog(
                "export_script",
                path=str(Path.cwd() / f"{_safe_filename(self.state.project.name)}.py"),
            )
            return True
        if action == "export.bundle":
            self._open_dialog(
                "export_bundle",
                directory=str(
                    Path.cwd() / f"{_safe_filename(self.state.project.name)}-bundle"
                ),
            )
            return True

        # ---- tools ------------------------------------------------------
        if action == "tools.console":
            if self.open_dialog == "console":
                self._close_dialog()
            else:
                self._open_dialog("console")
            return True
        if action == "ui.console_input":
            self.console_input = str(_payload_value(payload, "value", "") or "")
            return False
        if action == "ui.console_run":
            text = str(_payload_value(payload, "value", "") or "").strip()
            if not text:
                text = self.console_input
            return self._console_run(text)
        if action == "ui.console_clear":
            if self.console_runtime is not None:
                self.console_runtime.clear()
            self._console_version += 1
            self._dialog_version += 1
            self._touch_ui()
            return True
        if action == "ui.console_script_path":
            self.dialog_data["console_script_path"] = str(
                _payload_value(payload, "value", "") or ""
            )
            source_kind = str(payload.get("source", "manual"))
            event_kind = str(getattr(event, "event", "") or "")
            return not (event_kind == "change" and source_kind == "manual")
        if action.startswith("ui.set_console_input:"):
            self.console_input = action.split(":", 1)[1]
            self._touch_ui()
            return True
        if action.startswith("ui.set_console_run:"):
            if self.console_runtime is not None:
                try:
                    index = int(action.rsplit(":", 1)[1])
                except ValueError:
                    return False
                if 0 <= index < len(self.console_runtime.history):
                    self._touch_ui()
                    return self._console_run(self.console_runtime.history[index])
            return True
        if action == "ui.set_console_prev":
            if self.console_runtime is not None:
                value = self.console_runtime.history_prev(self.console_input)
                if value is not None:
                    self.console_input = value
                    self._touch_ui()
            return True
        if action == "ui.set_console_next":
            if self.console_runtime is not None:
                value = self.console_runtime.history_next()
                if value is not None:
                    self.console_input = value
                    self._touch_ui()
            return True
        if action == "ui.console_complete":
            if self.console_runtime is not None:
                text = str(_payload_value(payload, "value", "") or self.console_input)
                completed = self.console_runtime.complete(text)
                if completed is not None:
                    self.console_input = completed
                    self._touch_ui()
            return True
        if action.startswith("ui.console_accept:"):
            self.console_input = action.split(":", 1)[1]
            self._touch_ui()
            return True
        if action == "ui.console_history_prev":
            if self.console_runtime is not None:
                value = self.console_runtime.history_prev(self.console_input)
                if value is not None:
                    self.console_input = value
                    self._touch_ui()
            return True
        if action == "ui.console_history_next":
            if self.console_runtime is not None:
                value = self.console_runtime.history_next()
                if value is not None:
                    self.console_input = value
                    self._touch_ui()
            return True
        if action.startswith("ui.console_history_run:"):
            if self.console_runtime is not None:
                try:
                    index = int(action.rsplit(":", 1)[1])
                except ValueError:
                    return False
                if 0 <= index < len(self.console_runtime.history):
                    return self._console_run(self.console_runtime.history[index])
            return True
        if action == "tools.run_macro":
            self._open_dialog(
                "run_script",
                path=str(self.dialog_data.get("console_script_path", "")),
            )
            return True
        if action == "tools.record":
            if self.recorder.active:
                steps = self.recorder.count
                self.recorder.stop()
                self._set_status(f"Stopped recording ({steps} steps)")
            else:
                self.recorder.start()
                self._set_status("Recording macro...")
            self._touch_ui()
            return True
        if action == "tools.save_macro":
            if self.recorder.count == 0:
                self._set_status(
                    "Nothing recorded. Enable Record Macro, make edits, then save."
                )
                return True
            self._open_dialog("save_macro")
            return True
        if action == "tools.methods":
            self._open_dialog("methods")
            return True
        if action == "tools.batch":
            self._open_dialog("batch_import")
            return True
        if action == "tools.batch_analysis":
            self._open_dialog("batch_analysis")
            return True
        if action == "tools.live":
            books = [book.name for book in self.state.project.workbooks]
            self._open_dialog(
                "live",
                book=books[0] if books else "",
                interval=500,
                separator="Comma (CSV)",
            )
            return True
        if action == "tools.palette":
            return self._dispatch_action("ui.command_palette", event)

        # ---- help -------------------------------------------------------
        if action == "help.guide":
            self._open_dialog("guide")
            return True
        if action == "help.log":
            self._open_dialog("log")
            return True
        if action == "help.shortcuts":
            self._open_dialog("shortcuts", action="ui.save", filter="")
            return True
        if action == "help.about":
            self._open_dialog("about")
            return True
        if action == "view.versions":
            self._open_dialog("versions", version_name="", version_note="")
            return True

        # ---- explorer rename/delete ------------------------------------
        if action == "ui.explorer_rename":
            return self._explorer_rename(
                str(_payload_value(payload, "value", "") or "")
            )
        if action == "ui.explorer_delete":
            return self._explorer_delete()
        if action == "ui.version_restore" or action.startswith("ui.version_restore:"):
            name = (
                action.split(":", 1)[1]
                if ":" in action
                else str(payload.get("name", ""))
            )
            return self._restore_version(name)
        if action.startswith("ui.version_delete:"):
            return self._delete_version(action.split(":", 1)[1])
        if action in ("ui.timeline_select", "ui.timeline_inspect"):
            raw = payload.get("id") or payload.get("item_id") or node_id
            if isinstance(raw, str) and raw.startswith("ui.timeline_select:"):
                raw = raw.split(":", 1)[1]
            try:
                selected_id = int(str(raw))
            except (TypeError, ValueError):
                return False
            try:
                state.commands.node(selected_id)
            except Exception:  # noqa: BLE001
                return False
            self.timeline_selected_id = selected_id
            self._touch_ui()
            self._set_status(f"Inspecting timeline step {selected_id}")
            return True
        if action == "ui.timeline_restore":
            target = self.timeline_selected_id
            if target is None:
                target = state.commands.current_id
            try:
                current_node = state.commands.current
                if current_node.parent is not None:
                    parent_id = current_node.parent.id
                else:
                    parent_id = current_node.id
            except Exception:  # noqa: BLE001
                parent_id = target
            return self._timeline_goto(parent_id if parent_id != target else target)
        if action == "ui.timeline_create_version":
            next_number = len(state.project.versions) + 1
            self._open_dialog(
                "versions",
                version_name=f"v{next_number}",
                version_note="",
            )
            return True
        if action == "ui.timeline_copy":
            target = self.timeline_selected_id or state.commands.current_id
            try:
                node = state.commands.node(target)
            except Exception:  # noqa: BLE001
                return True
            command = getattr(node, "command", None)
            snippet = ""
            if command is not None:
                label = getattr(command, "label", "") or type(command).__name__
                snippet = (
                    f"# timeline step {node.id}: {label}\n"
                    f"# command: {type(command).__name__}\n"
                    f"api.project.commands.goto({node.id})"
                )
            self.copied_snippet = snippet
            self._set_status(
                f"Copied undo snippet for step {target}"
                if snippet
                else "No command at this step"
            )
            self._touch_ui()
            return True
        if action == "ui.timeline_compare":
            target = self.timeline_selected_id or state.commands.current_id
            self.timeline_compare_id = target
            try:
                current_id = state.commands.current_id
                distance = abs(
                    len(state.commands.path_to(target))
                    - len(state.commands.path_to(current_id))
                )
            except Exception:  # noqa: BLE001
                distance = 0
            self._set_status(
                f"Comparing step {target} with step {state.commands.current_id} · {distance} step(s) apart"
            )
            self._touch_ui()
            return True
        if action == "ui.timeline_goto":
            raw_id = payload.get("id") or payload.get("item_id") or node_id
            try:
                node_id_int = int(str(raw_id))
            except (TypeError, ValueError):
                return False
            return self._timeline_goto(node_id_int)
        if action.startswith("ui.timeline_goto:"):
            try:
                node_id_int = int(action.split(":", 1)[1])
            except ValueError:
                return False
            return self._timeline_goto(node_id_int)

        # ---- path / shortcut helpers ------------------------------------
        if action == "ui.set_export_path":
            self.export_path = str(_payload_value(payload, "value", "") or "")
            self._touch_ui()
            return True
        if action == "ui.shortcuts_select":
            item_id = str(payload.get("id") or payload.get("item_id") or "")
            if item_id and item_id != "__none__":
                self.dialog_data["action"] = item_id
                self.dialog_data["shortcut"] = (
                    self._actions.shortcut_for(item_id) if self._actions else ""
                ) or ""
                self._dialog_version += 1
                return True
            return False
        if action.startswith("miniapp_"):
            return False
        return False

    # -- dialog field/confirm handlers -------------------------------------
    def _reset_dialog_plot_columns(self) -> None:
        sheet_source = str(self.dialog_data.get("sheet", ""))
        columns = self._columns_for(sheet_source)
        self.dialog_data["x"] = next(
            (c for c in columns if c.upper().startswith("X")),
            columns[0] if columns else "",
        )
        self.dialog_data["y"] = next(
            (c for c in columns if c.upper().startswith("Y")),
            columns[1] if len(columns) > 1 else (columns[0] if columns else ""),
        )

    def _update_formula_preview(self, expression: str) -> None:
        sheet = self._current_sheet()
        column = self._current_column()
        if sheet is None or column is None:
            self.dialog_data["_preview"] = ""
            return
        expr = str(expression or "").strip()
        if not expr:
            self.dialog_data["_preview"] = "Formula cleared: values are left unchanged."
            return
        try:
            n = len(column) or sheet.num_rows or 1
            values = evaluate_column_formula(sheet, expr, n)
            self.dialog_data["_preview"] = f"OK: {len(values)} values generated."
        except Exception as exc:  # noqa: BLE001
            self.dialog_data["_preview"] = f"Error: {exc}"

    def _update_fill_preview(self) -> None:
        data = self.dialog_data
        sheet = self._current_sheet()
        try:
            start = _parse_float(data.get("start", 0))
            stop = _parse_float(data.get("stop", 10))
            step = _parse_float(data.get("step", 1))
            expression = str(data.get("expression", "x") or "x")
            values = generate_values(start, stop, step, expression, sheet)
            preview = ", ".join(f"{v:g}" for v in values[:5])
            suffix = " ..." if len(values) > 5 else ""
            self.dialog_data["_preview"] = (
                f"OK: {len(values)} values: {preview}{suffix}"
            )
        except Exception as exc:  # noqa: BLE001
            self.dialog_data["_preview"] = f"Error: {exc}"

    def _handle_dialog_action(
        self, subaction: str, payload: dict[str, Any], node_id: str
    ) -> bool:
        if subaction == "cancel":
            self._close_dialog()
            return True
        name = self.open_dialog or ""
        if subaction == "preview":
            if name == "import":
                return self._preview_import()
            if name == "live":
                return self._preview_live()
            return False
        if subaction == "reset":
            if name == "preferences":
                self.dialog_data.update(default_preferences())
                self._dialog_version += 1
                return True
            if name == "live":
                return self._stop_live_feeds()
            if name == "shortcuts":
                if self._actions is not None:
                    self._actions.clear_shortcut_overrides()
                self.prefs["shortcuts"] = {}
                self._save_prefs()
                self._dialog_version += 1
                return True
            return False
        if subaction == "reset_one":
            if name == "shortcuts":
                selected = str(self.dialog_data.get("action", ""))
                if selected and self._actions is not None:
                    self._actions.set_shortcut_override(selected, None)
                    self.prefs["shortcuts"] = self._actions.shortcut_overrides()
                    self._save_prefs()
                    self.dialog_data["shortcut"] = (
                        self._actions.shortcut_for(selected) or ""
                    )
                    self._dialog_version += 1
                return True
            return False
        if subaction == "secondary":
            if name == "import":
                return self._preview_import()
            if name == "live":
                ok = self._start_live_feed()
                self._dialog_version += 1
                return ok or True
            if name == "shortcuts":
                return self._set_shortcut_from_dialog()
            if name == "versions":
                return self._create_version_from_dialog()
            if name == "digitize":
                return self._run_digitize()
            return False
        if subaction == "confirm":
            if name == "open_project":
                path = str(self.dialog_data.get("path", "")).strip()
                if not path:
                    self.dialog_error = "Choose a project file."
                    self._dialog_version += 1
                    return True
                if self.state.dirty and bool(self.prefs.get("warn_on_discard", True)):
                    self._open_dialog("confirm_discard", action="open", path=path)
                    return True
                return self._open_project_path(path)
            if name == "save_as":
                path = str(self.dialog_data.get("path", "")).strip()
                if not path:
                    self.dialog_error = "Choose a project path."
                    self._dialog_version += 1
                    return True
                if not path.lower().endswith(".rsproj"):
                    path += ".rsproj"
                try:
                    saved = self.state.save(path)
                except Exception as exc:  # noqa: BLE001
                    self.dialog_error = f"Save failed: {exc}"
                    self._dialog_version += 1
                    return True
                self.state.dirty = False
                self._last_save_at = time.time()
                remember_recent(self.prefs, str(saved))
                self._save_prefs()
                self._close_dialog()
                self._set_status(f"Saved {saved}")
                return True
            if name == "import":
                return self._import_from_dialog()
            if name == "export_graph":
                return self._export_from_dialog()
            if name == "export_all":
                return self._export_all_from_dialog()
            if name == "export_sheet":
                return self._export_sheet_from_dialog()
            if name == "export_script":
                return self._export_script_from_dialog()
            if name == "export_bundle":
                return self._export_bundle_from_dialog()
            if name == "save_template":
                return self._save_template_from_dialog()
            if name == "apply_template":
                return self._apply_template_from_dialog()
            if name == "preferences":
                return self._apply_preferences_from_dialog()
            if name == "shortcuts":
                return self._set_shortcut_from_dialog()
            if name == "theme":
                theme_id = str(self.dialog_data.get("theme", ""))
                ok = self._apply_theme(theme_id)
                if ok:
                    self.prefs["theme"] = self.state.app_theme
                    self._save_prefs()
                    self._close_dialog()
                return True
            if name == "graph_type":
                return True
            if name == "journal":
                return True
            if name == "add_plot":
                return self._add_plot_from_dialog()
            if name == "analysis":
                tool = str(self.dialog_data.get("tool") or self.analysis_tool)
                self.analysis_tool = tool
                return self._run_analysis(tool, keep_dialog=True)
            if name == "rename":
                new_name = str(self.dialog_data.get("name", "")).strip()
                ok = self._explorer_rename(new_name)
                if ok:
                    self._close_dialog()
                return ok or True
            if name == "confirm_delete_data":
                obj = self._pending_delete
                self._pending_delete = None
                self._close_dialog()
                if obj is not None:
                    return self._delete_object(obj)
                return True
            if name == "confirm_discard":
                target = str(self.dialog_data.get("action", "new"))
                path = str(self.dialog_data.get("path", ""))
                self._close_dialog()
                if target == "open" and path:
                    return self._open_project_path(path)
                self._new_project()
                return True
            if name == "live":
                return True
            if name == "batch_import":
                return self._batch_import_from_dialog()
            if name == "batch_analysis":
                return self._batch_analysis_from_dialog()
            if name == "digitize":
                return self._run_digitize()
            if name == "save_macro":
                return self._save_macro_from_dialog()
            if name == "run_script":
                return self._run_script_from_dialog()
            if name == "formula":
                return self._apply_formula_from_dialog()
            if name == "fill_column":
                return self._apply_fill_from_dialog()
            if name == "color":
                color = self._valid_color(
                    self.dialog_data.get("value"), allow_blank=False
                )
                if color is None:
                    self.dialog_error = "Choose a valid colour."
                    self._dialog_version += 1
                    return True
                apply_action = str(self.dialog_data.get("apply_action") or "")
                self._close_dialog()
                if apply_action:
                    handled, result = self._handle_graph_field_action(
                        apply_action,
                        {"value": color},
                        "",
                        self.state.active_graph,
                    )
                    if handled:
                        return result
                return True
            if name == "versions":
                return self._create_version_from_dialog()
            if (
                name == "palette_info"
                or name == "about"
                or name == "guide"
                or name == "methods"
                or name == "log"
                or name == "console"
                or name == "error"
            ):
                self._close_dialog()
                return True
            return False
        return False

    # -- graph field dispatch ----------------------------------------------
    def _color_dialog_info(self, target: str) -> tuple[str, str, str] | None:
        state = self.state
        graph = state.active_graph
        if graph is None:
            return None
        foreground = resolve_theme(
            str(getattr(graph, "plot_theme", "") or ""), self.state.app_theme
        )[1]
        layer = self._selected_layer() or graph.first_layer
        selection = state.selection or ""
        layout = self._layout
        element = (
            layout.element(selection) if layout is not None and selection else None
        )

        if target == "title":
            return (
                "Title colour",
                graph.title_color or foreground,
                "ui.set_graph_title_color",
            )
        if target == "label":
            return (
                "Label colour",
                layer.label_color or foreground,
                "ui.set_layer_font_color",
            )
        if target == "selection":
            parts = selection.split(":")
            if parts[0] == "annotation" and len(parts) == 2:
                try:
                    ann = state.annotation(int(parts[1]))
                except ValueError:
                    ann = None
                if ann is not None:
                    return (
                        "Annotation colour",
                        ann.color,
                        "ui.set_annotation_color",
                    )
            if parts[0] == "plot" and len(parts) == 3:
                spec = self._selected_plot_spec()
                if spec is not None:
                    return self._plot_colour_info(spec, selection, layout)
            if parts[0] == "refline" and len(parts) == 3:
                found = self._selected_reference_line()
                if found is not None:
                    return (
                        "Reference line colour",
                        found.color,
                        "ui.set_refline_color",
                    )
            if parts[0] == "drawing" and len(parts) == 2:
                shape = state.drawing(parts[1])
                if shape is not None:
                    return (
                        "Drawing colour",
                        shape.color,
                        "ui.set_drawing_color",
                    )
            kind = element.kind if element is not None else parts[0]
            if kind == "title":
                return (
                    "Title colour",
                    graph.title_color or foreground,
                    "ui.set_selection_color",
                )
            if kind == "label" and element is not None:
                layer_index = element.layer_index
                target_layer = (
                    graph.layers[layer_index]
                    if layer_index is not None
                    and 0 <= int(layer_index) < len(graph.layers)
                    else layer
                )
                return (
                    "Label colour",
                    target_layer.label_color or foreground,
                    "ui.set_selection_color",
                )
            return None
        if target == "annotation":
            parts = selection.split(":")
            if parts[0] == "annotation" and len(parts) == 2:
                try:
                    ann = state.annotation(int(parts[1]))
                except ValueError:
                    ann = None
                if ann is not None:
                    return (
                        "Annotation colour",
                        ann.color,
                        "ui.set_annotation_color",
                    )
            return None
        if target == "plot":
            spec = self._selected_plot_spec()
            if spec is None:
                return None
            return self._plot_colour_info(spec, selection, layout)
        if target == "refline":
            ref = self._selected_reference_line()
            if ref is None:
                return None
            return ("Reference line colour", ref.color, "ui.set_refline_color")
        if target == "drawing":
            parts = selection.split(":")
            if parts[0] == "drawing" and len(parts) == 2:
                shape = state.drawing(parts[1])
                if shape is not None:
                    return (
                        "Drawing colour",
                        shape.color,
                        "ui.set_drawing_color",
                    )
            return None
        return None

    def _plot_colour_info(
        self, spec: PlotSpec, selection: str, layout: FigureLayout | None
    ) -> tuple[str, str, str]:
        color = str(getattr(spec, "color", "") or "")
        if not color and layout is not None:
            series = layout.series.get(selection)
            if series is not None:
                color = str(series.color or "")
        if not color:
            parts = selection.split(":")
            try:
                plot_index = int(parts[2]) if len(parts) == 3 else 0
            except ValueError:
                plot_index = 0
            color = series_color(plot_index)
        return ("Plot colour", color, "ui.set_plot_color")

    def _selected_reference_line(self) -> Any:
        selection = self.state.selection or ""
        parts = selection.split(":")
        if parts[0] != "refline" or len(parts) != 3:
            return None
        try:
            layer_index, ref_index = int(parts[1]), int(parts[2])
        except ValueError:
            return None
        found = self.state.reference_line(layer_index, ref_index)
        return found[1] if found is not None else None

    def _handle_graph_field_action(
        self, action: str, payload: dict[str, Any], node_id: str, graph: Graph | None
    ) -> tuple[bool, bool]:
        state = self.state
        value = _payload_value(payload, "value", "")
        layer = self._selected_layer() or (
            graph.first_layer if graph is not None else None
        )
        spec = self._selected_plot_spec()

        if action == "ui.set_graph_title" and graph is not None:
            text = str(value or "")
            if graph.title != text:
                self._push(
                    SetAttributesCommand(graph, "Edit Figure Title", title=text),
                    worksheet=False,
                )
            return True, True
        if (
            action in {"ui.set_x_label", "ui.set_y_label", "ui.set_y2_label"}
            and layer is not None
        ):
            attr = {
                "ui.set_x_label": "x_label",
                "ui.set_y_label": "y_label",
                "ui.set_y2_label": "y2_label",
            }[action]
            text = str(value or "")
            if getattr(layer, attr) != text:
                self._push(
                    SetAttributesCommand(layer, "Edit Axis Label", **{attr: text}),
                    worksheet=False,
                )
            return True, True
        if (
            action in {"ui.set_x_min", "ui.set_x_max", "ui.set_y_min", "ui.set_y_max"}
            and layer is not None
        ):
            attr = {
                "ui.set_x_min": "x_min",
                "ui.set_x_max": "x_max",
                "ui.set_y_min": "y_min",
                "ui.set_y_max": "y_max",
            }[action]
            raw = str(value or "").strip()
            parsed: float | None
            if raw:
                try:
                    parsed = _parse_float(raw)
                except (TypeError, ValueError):
                    self._set_status("Axis limit must be a finite number.")
                    return True, True
            else:
                parsed = None
            if getattr(layer, attr) != parsed:
                self._push(
                    SetAttributesCommand(layer, "Edit Axis Limits", **{attr: parsed}),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_graph_title_size" and graph is not None:
            try:
                number = max(4.0, min(200.0, _parse_float(value)))
            except (TypeError, ValueError):
                return True, False
            if float(graph.title_font_size) != number:
                self._push(
                    SetAttributesCommand(
                        graph, "Edit Title Size", title_font_size=number
                    ),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_graph_title_color" and graph is not None:
            color = self._valid_color(value, allow_blank=True)
            if color is None:
                return True, False
            if graph.title_color != color:
                self._push(
                    SetAttributesCommand(graph, "Edit Title Colour", title_color=color),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_name" and layer is not None:
            name = str(value or "").strip()
            if name and layer.name != name:
                self._push(
                    SetAttributesCommand(layer, "Edit Layer Name", name=name),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_font_size" and layer is not None:
            try:
                number = max(4.0, min(120.0, _parse_float(value)))
            except (TypeError, ValueError):
                return True, False
            if float(layer.label_font_size) != number:
                self._push(
                    SetAttributesCommand(
                        layer, "Edit Label Size", label_font_size=number
                    ),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_font_family" and layer is not None:
            family = str(value or "").strip()
            if layer.label_font_family != family:
                self._push(
                    SetAttributesCommand(
                        layer, "Edit Label Font", label_font_family=family
                    ),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_font_color" and layer is not None:
            color = self._valid_color(value, allow_blank=True)
            if color is None:
                return True, False
            if layer.label_color != color:
                self._push(
                    SetAttributesCommand(layer, "Edit Label Colour", label_color=color),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_z_label" and layer is not None:
            text = str(value or "")
            if layer.z_label != text:
                self._push(
                    SetAttributesCommand(layer, "Edit Z Label", z_label=text),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_show_y_axis" and layer is not None:
            new_value = _as_bool(value, bool(layer.show_y_axis))
            if bool(layer.show_y_axis) != new_value:
                self._push(
                    SetAttributesCommand(layer, "Toggle Y Axis", show_y_axis=new_value),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_minor_ticks" and layer is not None:
            new_value = _as_bool(value, bool(layer.minor_ticks))
            if bool(layer.minor_ticks) != new_value:
                self._push(
                    SetAttributesCommand(
                        layer, "Toggle Minor Ticks", minor_ticks=new_value
                    ),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_y_mode" and layer is not None:
            mode = str(value or "absolute")
            if mode not in ("absolute", "normalized"):
                return True, False
            if layer.y_mode != mode:
                self._push(
                    SetAttributesCommand(layer, "Edit Y Mode", y_mode=mode),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_layer_tick_direction" and layer is not None:
            direction = str(value or "out")
            if direction not in TICK_DIRECTIONS:
                return True, False
            if layer.tick_direction != direction:
                self._push(
                    SetAttributesCommand(
                        layer, "Edit Tick Direction", tick_direction=direction
                    ),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_graph_type" or action.startswith("ui.set_graph_type:"):
            if graph is None:
                return True, False
            if ":" in action:
                value = action.split(":", 1)[1]
            return True, self._apply_graph_type(str(value or ""))
        if action == "ui.set_graph_grid_rows" and graph is not None:
            try:
                number = max(1, min(12, int(float(str(value)))))
            except (TypeError, ValueError):
                return True, False
            if graph.layout_rows != number:
                self._push(
                    SetAttributesCommand(graph, "Edit Grid Rows", layout_rows=number),
                    worksheet=False,
                )
                graph.sync_layout()
            return True, True
        if action == "ui.set_graph_grid_cols" and graph is not None:
            try:
                number = max(1, min(12, int(float(str(value)))))
            except (TypeError, ValueError):
                return True, False
            if graph.layout_cols != number:
                self._push(
                    SetAttributesCommand(graph, "Edit Grid Cols", layout_cols=number),
                    worksheet=False,
                )
                graph.sync_layout()
            return True, True
        if (
            action in {"ui.set_graph_panel_gap_x", "ui.set_graph_panel_gap_y"}
            and graph is not None
        ):
            try:
                number = max(0.0, min(80.0, _parse_float(value)))
            except (TypeError, ValueError):
                return True, False
            attr = "panel_gap_x" if action.endswith("_x") else "panel_gap_y"
            if float(getattr(graph, attr)) != number:
                self._push(
                    SetAttributesCommand(graph, "Edit Panel Gap", **{attr: number}),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_graph_y_delta" and graph is not None:
            try:
                number = max(-1e6, min(1e6, _parse_float(value)))
            except (TypeError, ValueError):
                return True, False
            if float(graph.y_delta) != number:
                self._push(
                    SetAttributesCommand(graph, "Edit Y Delta", y_delta=number),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_graph_stack_offset" and graph is not None:
            try:
                number = max(0.1, min(100.0, _parse_float(value)))
            except (TypeError, ValueError):
                return True, False
            if float(graph.stack_offset) != number:
                self._push(
                    SetAttributesCommand(graph, "Edit Band Pitch", stack_offset=number),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_plot_theme" and graph is not None:
            return True, self._set_plot_theme(str(value or ""))
        if action == "ui.set_graph_journal":
            return True, self._apply_journal(str(value or "Default"))
        if action in {"ui.set_x_scale", "ui.set_y_scale"} and layer is not None:
            scale = str(value or "")
            if scale not in ("linear", "log"):
                return True, False
            attr = "x_scale" if action == "ui.set_x_scale" else "y_scale"
            if AxisScale(getattr(layer, attr)).value != scale:
                self._push(
                    SetAttributesCommand(layer, "Edit Axis Scale", **{attr: scale}),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_show_legend" and layer is not None:
            new_value = _as_bool(value, bool(layer.show_legend))
            if bool(layer.show_legend) != new_value:
                self._push(
                    SetAttributesCommand(layer, "Toggle Legend", show_legend=new_value),
                    worksheet=False,
                )
            return True, True
        if action == "ui.set_selection_text":
            target = state.editable_target(state.selection or "")
            if target is not None:
                obj, attr, current = target
                text = str(value or "")
                if current != text:
                    self._push(
                        SetAttributesCommand(obj, "Edit Text", **{attr: text}),
                        worksheet=False,
                    )
            return True, True
        if action in {"ui.set_selection_size"}:
            return True, self._set_selection_property("size", value)
        if action in {"ui.set_selection_color"}:
            return True, self._set_selection_property("color", value)
        if action in {"ui.set_annotation_bold", "ui.set_annotation_leader"}:
            if (
                graph is not None
                and state.selection
                and state.selection.startswith("annotation:")
            ):
                key = "bold" if action.endswith("bold") else "leader"
                current = state.override(state.selection).get(key, False)
                enabled = _as_bool(value, not bool(current))
                state.set_override(
                    state.selection,
                    {key: bool(enabled)},
                    label="Edit Annotation Style",
                )
                self._touch_ui()
                return True, True
            return True, False
        if action in {
            "ui.set_annotation_x",
            "ui.set_annotation_y",
            "ui.set_annotation_size",
        }:
            if (
                graph is not None
                and state.selection
                and state.selection.startswith("annotation:")
            ):
                try:
                    index = int(state.selection.split(":", 1)[1])
                    number = _parse_float(value)
                except (ValueError, TypeError):
                    return True, False
                field = {
                    "ui.set_annotation_x": "x",
                    "ui.set_annotation_y": "y",
                    "ui.set_annotation_size": "size",
                }[action]
                if field == "size":
                    number = max(4.0, min(200.0, number))
                state.set_annotation_fields(index, {field: number})
                state.dirty = True
                self._touch_ui()
                self._worksheet_dirty = False
                return True, True
            return True, False
        if action == "ui.set_annotation_color":
            if (
                graph is not None
                and state.selection
                and state.selection.startswith("annotation:")
            ):
                color = self._valid_color(value, allow_blank=False)
                if color is None:
                    return True, False
                try:
                    index = int(state.selection.split(":", 1)[1])
                except ValueError:
                    return True, False
                annotation = state.annotation(index)
                if annotation is not None and annotation.color != color:
                    self._push(
                        SetAttributesCommand(
                            annotation, "Edit Annotation Colour", color=color
                        ),
                        worksheet=False,
                    )
                return True, True
            return True, False
        if action in {
            "ui.set_plot_style",
            "ui.set_plot_line_style",
            "ui.set_plot_legend",
            "ui.set_plot_color",
            "ui.set_plot_width",
            "ui.set_plot_symbol",
            "ui.set_plot_yaxis",
            "ui.set_plot_symbol_size",
            "ui.set_plot_z",
            "ui.set_plot_cmap",
            "ui.set_plot_yerr",
        }:
            return True, self._set_plot_field(action, value, spec)
        if action in {
            "ui.set_drawing_text",
            "ui.set_drawing_color",
            "ui.set_drawing_width",
        }:
            element_id = state.selection or ""
            if not element_id.startswith("drawing:"):
                return True, False
            shape = state.drawing(element_id.split(":", 1)[1])
            if shape is None:
                return True, False
            if action == "ui.set_drawing_text":
                updated = replace(shape, text=str(value or ""))
            elif action == "ui.set_drawing_color":
                color = self._valid_color(value, allow_blank=False)
                if color is None:
                    return True, False
                updated = replace(shape, color=color)
            else:
                try:
                    width = max(0.5, min(50.0, _parse_float(value)))
                except (TypeError, ValueError):
                    return True, False
                updated = replace(shape, line_width=width)
            return True, state.replace_drawing(updated)
        if action in {
            "ui.set_refline_orientation",
            "ui.set_refline_position",
            "ui.set_refline_color",
            "ui.set_refline_width",
            "ui.set_refline_style",
            "ui.set_refline_label",
        }:
            return True, self._set_refline_field(action, value)
        return False, False

    def _valid_color(self, value: Any, *, allow_blank: bool) -> str | None:
        text = str(value or "").strip()
        if not text:
            if allow_blank:
                return ""
            return None
        if not _HEX_COLOR.match(text):
            self._set_status("Colour must be a hex value like #1f77b4.")
            return None
        if len(text) == 9:
            text = text[:7]
        return text

    def _set_selection_property(self, field: str, value: Any) -> bool:
        state = self.state
        graph = state.active_graph
        selection = state.selection or ""
        if graph is None or not selection:
            return False
        layout = self._layout
        element = layout.element(selection) if layout is not None else None
        kind = element.kind if element is not None else selection.split(":", 1)[0]
        if field == "size":
            try:
                size = max(4.0, min(200.0, _parse_float(value)))
            except (TypeError, ValueError):
                return False
            if kind == "annotation":
                try:
                    index = int(selection.split(":", 1)[1])
                except ValueError:
                    return False
                state.set_annotation_fields(index, {"size": size})
                state.dirty = True
                self._touch_ui()
                return True
            if kind == "title":
                self._push(
                    SetAttributesCommand(
                        graph, "Edit Title Size", title_font_size=size
                    ),
                    worksheet=False,
                )
                return True
            if (
                kind == "label"
                and element is not None
                and element.layer_index is not None
            ):
                layer = graph.layers[element.layer_index]
                self._push(
                    SetAttributesCommand(
                        layer, "Edit Label Size", label_font_size=size
                    ),
                    worksheet=False,
                )
                return True
            if kind == "legend":
                state.set_override(selection, {"size": size})
                state.dirty = True
                state.mark_changed()
                self._touch_ui()
                return True
            return False
        if field == "color":
            color = self._valid_color(value, allow_blank=True)
            if color is None:
                return False
            if kind == "title":
                self._push(
                    SetAttributesCommand(graph, "Edit Title Colour", title_color=color),
                    worksheet=False,
                )
                return True
            if (
                kind == "label"
                and element is not None
                and element.layer_index is not None
            ):
                layer = graph.layers[element.layer_index]
                self._push(
                    SetAttributesCommand(layer, "Edit Label Colour", label_color=color),
                    worksheet=False,
                )
                return True
            if kind == "annotation":
                try:
                    index = int(selection.split(":", 1)[1])
                except ValueError:
                    return False
                annotation = state.annotation(index)
                if annotation is not None:
                    self._push(
                        SetAttributesCommand(
                            annotation, "Edit Annotation Colour", color=color
                        ),
                        worksheet=False,
                    )
                    return True
            return False
        return False

    def _set_plot_field(self, action: str, value: Any, spec: PlotSpec | None) -> bool:
        if spec is None:
            return False
        if action == "ui.set_plot_style":
            try:
                parsed = PlotStyle(str(value)).value
            except ValueError:
                return False
            if PlotStyle(spec.style).value != parsed:
                self._push(
                    SetAttributesCommand(spec, "Edit Plot Style", style=parsed),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_line_style":
            text = str(value or "solid")
            if text not in LINE_STYLES:
                return False
            if spec.line_style != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Line Style", line_style=text),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_legend":
            text = str(value or "")
            if spec.legend != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Legend", legend=text),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_color":
            text = str(value or "").strip()
            if text:
                color = self._valid_color(text, allow_blank=False)
                if color is None:
                    return False
                text = color
            if spec.color != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Plot Colour", color=text),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_width":
            try:
                number = max(0.1, min(50.0, _parse_float(value)))
            except (TypeError, ValueError):
                return False
            if float(spec.line_width) != number:
                self._push(
                    SetAttributesCommand(spec, "Edit Line Width", line_width=number),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_symbol":
            text = str(value or "")
            if text not in SYMBOLS:
                return False
            if spec.symbol != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Plot Symbol", symbol=text),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_yaxis":
            text = str(value or "left")
            if text not in ("left", "right"):
                return False
            if spec.y_axis != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Plot Y Axis", y_axis=text),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_symbol_size":
            try:
                number = max(1.0, min(80.0, _parse_float(value)))
            except (TypeError, ValueError):
                return False
            if float(spec.symbol_size) != number:
                self._push(
                    SetAttributesCommand(spec, "Edit Symbol Size", symbol_size=number),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_z":
            text = str(value or "").strip()
            if spec.z != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Z Column", z=text), worksheet=False
                )
            return True
        if action == "ui.set_plot_cmap":
            text = str(value or "viridis")
            if spec.cmap != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Colormap", cmap=text),
                    worksheet=False,
                )
            return True
        if action == "ui.set_plot_yerr":
            text = str(value or "").strip() or None
            if spec.yerr != text:
                self._push(
                    SetAttributesCommand(spec, "Edit Y Error Column", yerr=text),
                    worksheet=False,
                )
            return True
        return False

    def _set_refline_field(self, action: str, value: Any) -> bool:
        state = self.state
        graph = state.active_graph
        selection = state.selection or ""
        parts = selection.split(":")
        if graph is None or len(parts) != 3 or parts[0] != "refline":
            return False
        try:
            layer_index, ref_index = int(parts[1]), int(parts[2])
        except ValueError:
            return False
        found = state.reference_line(layer_index, ref_index)
        if found is None:
            return False
        _layer, ref = found
        if action == "ui.set_refline_position":
            try:
                position = _parse_float(value)
            except (TypeError, ValueError):
                return False
            state.set_reference_line_position(layer_index, ref_index, position)
            state.dirty = True
            self._touch_ui()
            return True
        if action == "ui.set_refline_orientation":
            orientation = str(value or "")
            if orientation not in ("h", "v") or ref.orientation == orientation:
                return False
            self._push(
                SetAttributesCommand(
                    ref, "Edit Reference Line", orientation=orientation
                ),
                worksheet=False,
            )
            return True
        if action == "ui.set_refline_color":
            color = self._valid_color(value, allow_blank=False)
            if color is None or ref.color == color:
                return color is not None
            self._push(
                SetAttributesCommand(ref, "Edit Reference Line", color=color),
                worksheet=False,
            )
            return True
        if action == "ui.set_refline_width":
            try:
                width = max(0.5, min(50.0, _parse_float(value)))
            except (TypeError, ValueError):
                return False
            if float(ref.width) != width:
                self._push(
                    SetAttributesCommand(ref, "Edit Reference Line", width=width),
                    worksheet=False,
                )
            return True
        if action == "ui.set_refline_style":
            style = str(value or "dash")
            if style not in LINE_STYLES:
                return False
            if ref.line_style != style:
                self._push(
                    SetAttributesCommand(ref, "Edit Reference Line", line_style=style),
                    worksheet=False,
                )
            return True
        if action == "ui.set_refline_label":
            text = str(value or "")
            if ref.label != text:
                self._push(
                    MultiAttributeCommand(
                        ref, {"label": text}, label="Edit Reference Line"
                    ),
                    worksheet=False,
                )
            return True
        return False

    def _apply_graph_type(self, value: str) -> bool:
        graph = self.state.active_graph
        if graph is None or not value:
            return False
        if value == graph.graph_type:
            return True
        try:
            self._push(SetGraphTypeCommand(graph, value), worksheet=False)
        except ValueError:
            self._set_status(f"Unknown graph type {value!r}.")
            return True
        if self.open_dialog == "graph_type":
            self._dialog_version += 1
        self._set_status(f"Graph type: {graph_type_label(value)}")
        return True

    def _apply_journal(self, name: str) -> bool:
        graph = self.state.active_graph
        if graph is None:
            return False
        if name not in journal_names():
            self._set_status(f"Unknown journal preset {name!r}.")
            return True
        self._push(ApplyJournalPresetCommand(graph, name), worksheet=False)
        if self.open_dialog == "journal":
            self._dialog_version += 1
        self._set_status(f"Applied journal preset: {name}")
        return True

    def _set_plot_theme(self, value: str) -> bool:
        graph = self.state.active_graph
        if graph is None:
            return False
        if value and value not in PLOT_THEMES:
            return False
        if graph.plot_theme != value:
            self._push(
                SetAttributesCommand(graph, "Edit Plot Theme", plot_theme=value),
                worksheet=False,
            )
        return True

    def _apply_theme(self, theme_id: str) -> bool:
        theme_id = str(theme_id or "")
        if not theme_id:
            return False
        if theme_id not in APP_CANVAS_THEMES:
            self._set_status(f"Unknown theme {theme_id!r}.")
            return True
        if self.state.app_theme == theme_id and self.app_theme == theme_id:
            return True
        self.state.app_theme = theme_id
        self.app_theme = theme_id
        self.prefs["theme"] = theme_id
        self._save_prefs()
        self.state.mark_changed()
        self._worksheet_dirty = True
        self._touch_ui()
        self._set_status(f"Theme: {theme_id.replace('-', ' ').title()}")
        return True

    def _set_shortcut_from_dialog(self) -> bool:
        if self._actions is None:
            return False
        selected = str(self.dialog_data.get("action", ""))
        shortcut = str(self.dialog_data.get("shortcut", "") or "").strip()
        spec = self._actions.get(selected)
        if spec is None:
            return False
        if shortcut:
            conflicts = self._actions.shortcut_conflicts(shortcut, ignore=spec.id)
            if conflicts:
                names = ", ".join(
                    (self._actions.get(c).label if self._actions.get(c) else c)
                    for c in conflicts[:4]
                )
                self.dialog_error = f"Shortcut {shortcut} is already used by: {names}."
                self._dialog_version += 1
                return True
            # Basic portability/validity check for shortcut syntax.
            if "+" not in shortcut and len(shortcut) > 1:
                key = shortcut.split("+")[-1]
                if len(key) > 1 and not (
                    key.upper().startswith("F") and key[1:].isdigit()
                ):
                    self.dialog_error = "Shortcut must be a key with optional modifiers, e.g. Ctrl+Alt+E."
                    self._dialog_version += 1
                    return True
        self._actions.set_shortcut_override(spec.id, shortcut or None)
        self.prefs["shortcuts"] = self._actions.shortcut_overrides()
        self._save_prefs()
        self.dialog_error = ""
        self.dialog_message = (
            f"Set {spec.label} to {shortcut}" if shortcut else f"Unbound {spec.label}"
        )
        self.dialog_data["shortcut"] = shortcut
        self._dialog_version += 1
        self._touch_ui()
        return True

    # -- data operations ---------------------------------------------------
    def _current_column(self) -> Column | None:
        sheet = self._current_sheet()
        index = self._selected_column_index()
        if sheet is None or index is None or not 0 <= index < len(sheet.columns):
            return None
        return sheet.columns[index]

    def _apply_column_field_action(self, action: str, payload: dict[str, Any]) -> bool:
        sheet = self._current_sheet()
        column = self._current_column()
        if sheet is None or column is None:
            return False
        value = _payload_value(payload, "value", "")
        if action == "ui.set_column_name":
            new_name = str(value or "").strip()
            if not new_name or new_name == column.name:
                return True
            if sheet.column(new_name) is not None:
                self._set_status(f"Column {new_name!r} already exists.")
                return True
            self._push(RenameColumnCommand(self.state.project, sheet, column, new_name))
            return True
        if action == "ui.set_column_type":
            try:
                col_type = ColumnType(str(value))
            except ValueError:
                return False
            if column.col_type != col_type:
                self._push(SetColumnInfoCommand(sheet, column, col_type=col_type))
            return True
        if action == "ui.set_column_units":
            units = str(value or "")
            if column.units != units:
                self._push(SetColumnInfoCommand(sheet, column, units=units))
            return True
        if action == "ui.set_column_comment":
            comment = str(value or "")
            if column.comment != comment:
                self._push(SetColumnInfoCommand(sheet, column, comment=comment))
            return True
        if action == "ui.set_column_decimals":
            raw = str(value or "").strip()
            if raw:
                try:
                    decimals: int | None = max(0, min(12, int(float(raw))))
                except ValueError:
                    return False
            else:
                decimals = None
            if column.decimal != decimals:
                self._push(SetColumnInfoCommand(sheet, column, decimal=decimals))
            return True
        if action == "ui.set_column_formula":
            expression = str(value or "").strip()
            return self._apply_formula_to_column(sheet, column, expression)
        return False

    def _apply_formula_to_column(
        self, sheet: Worksheet, column: Column, expression: str
    ) -> bool:
        expression = str(expression or "").strip()
        if not expression:
            if column.formula:
                self._push(SetAttributesCommand(column, "Clear Formula", formula=""))
            return True
        try:
            n = len(column) or sheet.num_rows or 1
            values = evaluate_column_formula(sheet, expression, n)
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Formula error: {exc}")
            return True
        commands: list[Any] = [
            SetAttributesCommand(column, "Set Formula", formula=expression),
            SetColumnDataCommand(column, values, "Set Formula"),
        ]
        self._push(MacroCommand(commands, "Set Formula"))
        self._set_status(f"Formula applied: {expression}")
        return True

    def _apply_formula_from_dialog(self) -> bool:
        sheet = self._current_sheet()
        column = self._current_column()
        if sheet is None or column is None:
            self._close_dialog()
            return True
        expression = str(self.dialog_data.get("formula", "")).strip()
        if expression:
            try:
                n = len(column) or sheet.num_rows or 1
                evaluate_column_formula(sheet, expression, n)
            except Exception as exc:  # noqa: BLE001
                self.dialog_error = f"Formula error: {exc}"
                self._dialog_version += 1
                return True
        self._apply_formula_to_column(sheet, column, expression)
        self._update_column_view()
        self._close_dialog()
        return True

    def _apply_fill_column_from_side(self) -> bool:
        data = {
            "start": self.dialog_data.get("start", "0"),
            "stop": self.dialog_data.get("stop", "10"),
            "step": self.dialog_data.get("step", "1"),
            "expression": self.dialog_data.get("expr", "x"),
        }
        return self._fill_column_with(data)

    def _fill_column_with(self, data: dict[str, Any]) -> bool:
        sheet = self._current_sheet()
        column = self._current_column()
        if sheet is None or column is None:
            self._set_status("Select a column to fill.")
            return True
        try:
            values = generate_values(
                _parse_float(data.get("start", 0)),
                _parse_float(data.get("stop", 10)),
                _parse_float(data.get("step", 1)),
                str(data.get("expression", "x") or "x"),
                sheet,
            )
        except (ValueError, FormulaError) as exc:
            self._set_status(f"Fill error: {exc}")
            return True
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Fill error: {exc}")
            return True
        self._push(SetColumnDataCommand(column, values, "Fill Column"))
        self._update_column_view()
        self._set_status(f"Filled {column.name}: {len(values)} values")
        return True

    def _apply_fill_from_dialog(self) -> bool:
        data = dict(self.dialog_data)
        try:
            generate_values(
                _parse_float(data.get("start", 0)),
                _parse_float(data.get("stop", 10)),
                _parse_float(data.get("step", 1)),
                str(data.get("expression", "x") or "x"),
                self._current_sheet(),
            )
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Fill error: {exc}"
            self._dialog_version += 1
            return True
        self._fill_column_with(data)
        self._close_dialog()
        return True

    def _update_column_view(self) -> None:
        if self._worksheet_view is not None:
            self._worksheet_view.refresh_col_widths()
        self._worksheet_dirty = True
        self._touch_ui()

    def _worksheet_formula_commit(self, value: str) -> bool:
        view = self._worksheet_view
        editor = self._worksheet_editor
        if view is None or editor is None or view.selected_cell is None:
            return False
        row, col = view.selected_cell
        try:
            parsed = view.coerce_value(col, value)
        except ValueError as exc:
            self._worksheet_message = str(exc)
            self._touch_ui()
            return True
        column = view.worksheet.columns[col]
        current = column.get(row) if row < len(column) else float("nan")
        if row < len(column) and current == parsed:
            return True
        view.prepare_column_for_write(col)
        self._push(SetCellValueCommand(view.worksheet, row, col, parsed))
        self._worksheet_message = (
            f"R{row + 1}C{col + 1} = {view.display_text(row, col)}"
        )
        self._worksheet_dirty = True
        return True

    def _worksheet_structure_action(self, action: str) -> bool:
        sheet = self._current_sheet()
        view = self._worksheet_view
        if sheet is None:
            return False
        cell = view.selected_cell if view is not None else None
        selected_row = (
            view.selected_row
            if view is not None and view.selected_row is not None
            else (cell[0] if cell is not None else max(0, sheet.num_rows - 1))
        )
        selected_col = (
            view.selected_column
            if view is not None and view.selected_column is not None
            else (cell[1] if cell is not None else max(0, sheet.num_columns - 1))
        )
        if action == "data.add_row":
            self._push(InsertRowsCommand(sheet, sheet.num_rows, 1))
            self._set_status(f"Added row {sheet.num_rows}")
        elif action == "data.add_column":
            col_type = ColumnType.Y
            name = sheet.next_column_name(col_type)
            decimal = self.prefs.get("new_column_decimals", -1)
            decimals = None if int(decimal) < 0 else int(decimal)
            data = [float("nan")] * sheet.num_rows if sheet.num_rows else None
            column = Column(name, col_type, data, decimal=decimals)
            self._push(
                AddColumnCommand(sheet, column, source=self._sheet_source(sheet))
            )
            self._set_status(f"Added column {name}")
        elif action == "data.insert_row":
            self._push(InsertRowsCommand(sheet, max(0, selected_row), 1))
            self._set_status("Inserted row above selection")
        elif action == "data.insert_row_below":
            self._push(
                InsertRowsCommand(sheet, min(sheet.num_rows, selected_row + 1), 1)
            )
            self._set_status("Inserted row below selection")
        elif action == "data.delete_rows":
            if sheet.num_rows <= 0:
                return True
            self._push(
                DeleteRowsCommand(
                    sheet, max(0, min(selected_row, sheet.num_rows - 1)), 1
                )
            )
            self._set_status("Deleted row")
        elif action == "data.delete_columns":
            if sheet.num_columns <= 0:
                return True
            index = max(0, min(selected_col, sheet.num_columns - 1))
            column = sheet.columns[index]
            self._push(RemoveColumnCommand(sheet, column))
            self._set_status(f"Deleted column {column.name}")
        elif action in ("data.insert_column_left", "data.insert_column_right"):
            index = max(0, min(selected_col, max(0, sheet.num_columns - 1)))
            if action == "data.insert_column_right":
                index = min(sheet.num_columns, index + 1)
            col_type = ColumnType.Y
            name = sheet.next_column_name(col_type)
            data = [float("nan")] * sheet.num_rows if sheet.num_rows else None
            column = Column(name, col_type, data)
            self._push(
                AddColumnCommand(
                    sheet, column, index=index, source=self._sheet_source(sheet)
                )
            )
            self._set_status(f"Inserted column {name}")
        elif action in ("ui.move_column_left", "ui.move_column_right"):
            if sheet.num_columns < 2:
                return True
            current = max(0, min(selected_col, sheet.num_columns - 1))
            target = current - 1 if action == "ui.move_column_left" else current + 1
            if not 0 <= target < sheet.num_columns:
                self._set_status("Column is already at the edge.")
                return True
            order = list(sheet.columns)
            moving = order.pop(current)
            order.insert(target, moving)
            self._push(ReorderColumnsCommand(sheet, order))
            if view is not None:
                view.refresh_col_widths()
                if action in ("ui.move_column_left", "ui.move_column_right"):
                    view.select_column(target)
            self._set_status(f"Moved column {moving.name}")
        if view is not None:
            view.clamp_scroll()
            view.refresh_col_widths()
        self._worksheet_dirty = True
        return True

    def _plot_selected_column(self) -> bool:
        sheet = self._current_sheet()
        column = self._current_column()
        if sheet is None or column is None:
            self._set_status("Select a worksheet column to plot.")
            return True
        source = self._sheet_source(sheet)
        spec = make_plot_for_column(self.state.project, source, column.name)
        if spec is None:
            self._set_status(
                f"Column {column.name!r} needs a matching X and Y column to plot against."
            )
            return True
        graph = self.state.active_graph
        commands: list[Any] = []
        if graph is None:
            graph = Graph(self.state.project.unique_name("Graph"))
            commands.append(AddGraphCommand(self.state.project, graph))
        commands.append(
            AddPlotCommand(
                graph,
                graph.first_layer,
                spec,
            )
        )
        self._push(MacroCommand(commands, f"Plot {column.name}"))
        self.state.active_graph_name = graph.name
        self.state.selection = f"plot:0:{len(graph.first_layer.plots) - 1}"
        self.state.mark_changed()
        self._set_status(f"Plotted {column.name!r} vs {spec.x!r}")
        return True

    # -- explorer operations ----------------------------------------------
    def _select_explorer_target(self, item_id: str) -> None:
        state = self.state
        if item_id.startswith("graph:"):
            try:
                index = int(item_id.split(":", 1)[1])
            except ValueError:
                return
            if 0 <= index < len(state.project.graphs):
                graph = state.project.graphs[index]
                state.set_active_graph(graph.name)
                self._reset_add_plot_state()
        elif item_id.startswith("workbook:"):
            name = item_id.split(":", 1)[1]
            book = state.project.workbook(name)
            if book is not None and book.sheets:
                state.set_active_sheet(f"{book.name}/{book.sheets[0].name}")
                self._worksheet_view = None
                self._worksheet_dirty = True
        elif item_id.startswith("sheet:"):
            source = item_id.split(":", 1)[1]
            if state.project.sheet(source) is not None:
                state.set_active_sheet(source)
                self._worksheet_view = None
                self._worksheet_dirty = True
        elif item_id.startswith("column:"):
            rest = item_id.split(":", 1)[1]
            if "::" in rest:
                source, column_name = rest.split("::", 1)
                if state.project.sheet(source) is not None:
                    state.set_active_sheet(source)
                    self._worksheet_view = None
                    self._pending_select_column = column_name
                    self._worksheet_dirty = True

    def _graphs_using(self, obj: Any) -> list[str]:
        if isinstance(obj, Column):
            sheet = None
            for book in self.state.project.workbooks:
                for candidate in book.sheets:
                    if obj in candidate.columns:
                        sheet = candidate
                        break
            if sheet is None:
                return []
            source = self._sheet_source(sheet)
            column_name = obj.name
        elif isinstance(obj, Worksheet):
            source = self._sheet_source(obj)
            column_name = None
        elif isinstance(obj, Workbook):
            source = None
            column_name = None
        else:
            return []

        def touches(spec: PlotSpec) -> bool:
            if column_name is None:
                if source is None:
                    return spec.source.startswith(f"{obj.name}/")
                return spec.source == source
            if spec.source != source:
                return False
            return column_name in {
                spec.x,
                spec.y,
                spec.yerr,
                spec.xerr,
                getattr(spec, "z", ""),
            }

        return [
            graph.name
            for graph in self.state.project.graphs
            if any(touches(spec) for layer in graph.layers for spec in layer.plots)
        ]

    def _explorer_duplicate(self) -> bool:
        kind, obj, meta = self._explorer_selection_object()
        project = self.state.project
        if obj is None or kind == "project":
            return True
        commands: list[Any] = []
        if kind == "sheet":
            source = str(meta.get("source", ""))
            book_name = source.split("/", 1)[0] if "/" in source else ""
            book = project.workbook(book_name)
            if book is None:
                return True
            existing = {sheet.name for sheet in book.sheets}
            base = f"{obj.name}_copy"
            name = base
            number = 2
            while name in existing:
                name = f"{base}{number}"
                number += 1
            new_sheet = Worksheet(name)
            commands.append(AddWorksheetCommand(book, new_sheet))
            for column in obj.columns:
                commands.append(
                    AddColumnCommand(
                        new_sheet,
                        copy.deepcopy(column),
                        source=f"{book.name}/{new_sheet.name}",
                    )
                )
            self._push(MacroCommand(commands, f"Duplicate {obj.name}"))
            self.state.active_sheet = f"{book.name}/{new_sheet.name}"
            self._worksheet_view = None
            self._worksheet_dirty = True
            self.explorer_selected = f"sheet:{book.name}/{new_sheet.name}"
            self._set_status(f"Duplicated worksheet {obj.name} -> {new_sheet.name}")
            return True
        if kind == "graph":
            clone = copy.deepcopy(obj)
            existing = {graph.name for graph in project.graphs}
            base = f"{obj.name} copy"
            name = base
            number = 2
            while name in existing:
                name = f"{base} {number}"
                number += 1
            clone.name = name
            clone.title = f"{clone.title} copy" if clone.title else name
            self._push(AddGraphCommand(project, clone))
            self.state.set_active_graph(clone.name)
            self.explorer_selected = f"graph:{project.graphs.index(clone)}"
            self._set_status(f"Duplicated graph {obj.name} -> {clone.name}")
            return True
        if kind == "workbook":
            clone = copy.deepcopy(obj)
            existing = {book.name for book in project.workbooks}
            base = f"{obj.name} copy"
            name = base
            number = 2
            while name in existing:
                name = f"{base} {number}"
                number += 1
            clone.name = name
            self._push(AddWorkbookCommand(project, clone))
            self.explorer_selected = f"workbook:{clone.name}"
            self._set_status(f"Duplicated workbook {obj.name} -> {clone.name}")
            return True
        return True

    def _explorer_rename(self, new_name: str) -> bool:
        kind, obj, meta = self._explorer_selection_object()
        if obj is None:
            return False
        new_name = str(new_name or "").strip()
        old_name = str(getattr(obj, "name", "") or "")
        if not new_name or new_name == old_name:
            return True
        project = self.state.project
        command: Any = None
        if kind == "project":
            command = RenameCommand(project, new_name)
        elif kind == "graph":
            if any(g is not obj and g.name == new_name for g in project.graphs):
                self._set_status(f"Name {new_name!r} is already used.")
                return True
            command = RenameCommand(obj, new_name)
        elif kind == "workbook":
            if any(b is not obj and b.name == new_name for b in project.workbooks):
                self._set_status(f"Name {new_name!r} is already used.")
                return True
            command = RenameWorkbookCommand(project, obj, new_name)
        elif kind == "sheet":
            book = meta.get("book")
            if book is None:
                return False
            if any(s is not obj and s.name == new_name for s in book.sheets):
                self._set_status(f"Name {new_name!r} is already used.")
                return True
            command = RenameWorksheetCommand(project, book, obj, new_name)
        elif kind == "column":
            sheet = meta.get("sheet")
            if sheet is None:
                return False
            if sheet.column(new_name) is not None:
                self._set_status(f"Column {new_name!r} already exists.")
                return True
            command = RenameColumnCommand(project, sheet, obj, new_name)
        if command is None:
            return False
        was_active_graph = self.state.active_graph
        was_active_sheet = self.state.active_sheet
        self._push(command)
        if kind == "graph":
            if obj is was_active_graph:
                self.state.active_graph_name = obj.name
            try:
                index = project.graphs.index(obj)
                self.explorer_selected = f"graph:{index}"
            except ValueError:
                pass
        elif kind == "sheet":
            if was_active_sheet == meta.get("source"):
                self.state.active_sheet = self._sheet_source(obj)
                self._worksheet_view = None
            self.explorer_selected = f"sheet:{self._sheet_source(obj)}"
        elif kind == "column":
            source = meta.get("source")
            if self.state.active_sheet == source:
                self._worksheet_view = None
            self.explorer_selected = f"column:{source}::{new_name}"
        elif kind == "workbook":
            self.explorer_selected = f"workbook:{new_name}"
        self._set_status(f"Renamed to {new_name!r}")
        return True

    def _explorer_delete(self) -> bool:
        kind, obj, _meta = self._explorer_selection_object()
        if obj is None or kind == "project":
            return True
        if kind in ("workbook", "sheet", "column"):
            users = self._graphs_using(obj)
            if users:
                self._pending_delete = obj
                self._open_dialog(
                    "confirm_delete_data",
                    label=getattr(obj, "name", "this data"),
                    users=users,
                )
                return True
        return self._delete_object(obj)

    def _delete_object(self, obj: Any) -> bool:
        project = self.state.project
        if isinstance(obj, Graph):
            if obj is self.state.active_graph:
                self.state.active_graph_name = None
            self._push(RemoveGraphCommand(project, obj))
            self.explorer_selected = "project"
            if self.state.project.graphs:
                self.state.set_active_graph(self.state.project.graphs[0].name)
            self._set_status(f"Deleted graph {obj.name!r}")
        elif isinstance(obj, Workbook):
            if self.state.active_sheet and self.state.active_sheet.startswith(
                f"{obj.name}/"
            ):
                self.state.active_sheet = None
                self._worksheet_view = None
            self._push(RemoveWorkbookCommand(project, obj))
            self.explorer_selected = "project"
            self._set_status(f"Deleted workbook {obj.name!r}")
        elif isinstance(obj, Worksheet):
            book = None
            for candidate in project.workbooks:
                if obj in candidate.sheets:
                    book = candidate
                    break
            if book is None:
                return False
            source = f"{book.name}/{obj.name}"
            if self.state.active_sheet == source:
                self.state.active_sheet = None
                self._worksheet_view = None
            self._push(RemoveWorksheetCommand(book, obj))
            self.explorer_selected = f"workbook:{book.name}"
            self._set_status(f"Deleted worksheet {obj.name!r}")
        elif isinstance(obj, Column):
            sheet = None
            for book in project.workbooks:
                for candidate in book.sheets:
                    if obj in candidate.columns:
                        sheet = candidate
                        break
            if sheet is None:
                return False
            self._push(RemoveColumnCommand(sheet, obj))
            self.explorer_selected = f"sheet:{self._sheet_source(sheet)}"
            self._worksheet_view = None
            self._set_status(f"Deleted column {obj.name!r}")
        else:
            return False
        self.state.dirty = True
        self.state.mark_changed()
        self._worksheet_dirty = True
        return True

    # -- add / model commands ---------------------------------------------
    def _add_workbook(self) -> bool:
        name = self.state.project.unique_name("Book")
        book = Workbook(name)
        self._push(AddWorkbookCommand(self.state.project, book))
        self._set_status(f"Added workbook {name}")
        return True

    def _add_worksheet(self) -> bool:
        project = self.state.project
        commands: list[Any] = []
        book = project.workbooks[-1] if project.workbooks else None
        if book is None:
            book = Workbook(project.unique_name("Book"))
            commands.append(AddWorkbookCommand(project, book))
        sheet = Worksheet(book.next_sheet_name())
        sheet.populate_default_columns()
        decimal = self.prefs.get("new_column_decimals", -1)
        if int(decimal) >= 0:
            for column in sheet.columns:
                column.decimal = int(decimal)
        commands.append(AddWorksheetCommand(book, sheet))
        self._push(MacroCommand(commands, "Add Worksheet"))
        source = f"{book.name}/{sheet.name}"
        self.state.active_sheet = source
        self._worksheet_view = None
        self._worksheet_dirty = True
        self.explorer_selected = f"sheet:{source}"
        self._set_status(f"Added worksheet {source}")
        return True

    def _add_graph(self) -> bool:
        project = self.state.project
        name = project.unique_name("Graph")
        graph = make_default_graph(project, name)
        if graph is None:
            graph = Graph(name)
        graph_type = str(self.prefs.get("default_graph_type", "simple") or "simple")
        if graph_type != GraphType.SIMPLE.value:
            try:
                gtype = GraphType(graph_type)
            except ValueError:
                gtype = GraphType.SIMPLE
            graph.graph_type = gtype.value
            if (
                gtype in (GraphType.STACK, GraphType.X_TWIN, GraphType.STACK_LINE)
                and graph.layers
            ):
                source = graph.first_layer
                if source.plots:
                    extra = Layer("Layer 2")
                    extra.plots = [copy.deepcopy(spec) for spec in source.plots]
                    graph.layers.append(extra)
            if gtype == GraphType.STACK_LINE:
                for layer in graph.layers:
                    layer.y_mode = "normalized"
            graph.sync_layout()
        self._push(AddGraphCommand(project, graph))
        self.state.set_active_graph(graph.name)
        self._reset_add_plot_state()
        self._set_status(f"Added graph {graph.name}")
        return True

    def _add_sample_data(self) -> bool:
        project = self.state.project
        commands: list[Any] = []
        sheet = self._current_sheet()
        if sheet is None:
            book = Workbook(project.unique_name("Book"))
            commands.append(AddWorkbookCommand(project, book))
            sheet = Worksheet(book.next_sheet_name())
            commands.append(AddWorksheetCommand(book, sheet))
        if [c.name for c in sheet.columns] == ["X", "Y"] and all(
            len(c) == 0 or np.isnan(c.float_data()).all() for c in sheet.columns
        ):
            for column in list(sheet.columns):
                commands.append(RemoveColumnCommand(sheet, column))
        source = self._sheet_source(sheet)
        x = np.linspace(0.0, 2.0 * np.pi, 200)
        commands.append(
            AddColumnCommand(
                sheet,
                Column(
                    sheet.next_column_name(ColumnType.X), ColumnType.X, x, units="rad"
                ),
                source=source,
            )
        )
        commands.append(
            AddColumnCommand(
                sheet,
                Column(
                    sheet.next_column_name(ColumnType.Y),
                    ColumnType.Y,
                    np.sin(x),
                    comment="sin(x)",
                ),
                source=source,
            )
        )
        self._push(MacroCommand(commands, "Add Sample Data"))
        if sheet is not None:
            self.state.active_sheet = self._sheet_source(sheet)
            self._worksheet_view = None
        if self.state.active_graph is None and project.graphs:
            self.state.active_graph_name = project.graphs[0].name
        self._set_status("Added sample sine data")
        return True

    def _add_layer(self) -> bool:
        graph = self.state.active_graph
        if graph is None:
            return False
        layer = Layer(f"Layer {len(graph.layers) + 1}")
        self._push(AddLayerCommand(graph, layer), worksheet=False)
        if graph.graph_type == GraphType.SIMPLE.value and len(graph.layers) > 1:
            self._push(
                SetAttributesCommand(
                    graph,
                    "Show Stack Layout",
                    graph_type=GraphType.STACK.value,
                    layout_rows=len(graph.layers),
                    layout_cols=1,
                ),
                worksheet=False,
            )
        self._set_status(f"Added {layer.name}")
        return True

    def _remove_layer(self, index: int) -> bool:
        graph = self.state.active_graph
        if graph is None or not 0 <= index < len(graph.layers):
            return False
        if len(graph.layers) <= 1:
            self._set_status("A graph needs at least one layer.")
            return True
        layer = graph.layers[index]
        self._push(RemoveLayerCommand(graph, layer), worksheet=False)
        self.state.selection = None
        self.state.mark_changed()
        self._set_status(f"Removed {layer.name}")
        return True

    def _remove_plot(self, layer_index: int, plot_index: int) -> bool:
        graph = self.state.active_graph
        if graph is None or not 0 <= layer_index < len(graph.layers):
            return False
        layer = graph.layers[layer_index]
        if not 0 <= plot_index < len(layer.plots):
            return False
        spec = layer.plots[plot_index]
        self._push(RemovePlotCommand(graph, layer, spec), worksheet=False)
        self.state.selection = None
        self.state.mark_changed()
        self._set_status("Removed plot")
        return True

    def _add_plot_from_fields(self) -> bool:
        graph = self.state.active_graph
        if graph is None:
            self._set_status("Open or create a graph first.")
            return True
        fields = self._add_plot_fields()
        source = str(fields.get("sheet", ""))
        sheet = self.state.project.sheet(source)
        if sheet is None:
            self._set_status("Choose a worksheet source for the plot.")
            return True
        x_name = str(fields.get("x", ""))
        y_name = str(fields.get("y", ""))
        if sheet.column(x_name) is None or sheet.column(y_name) is None:
            self._set_status("Choose valid X and Y columns.")
            return True
        try:
            style = PlotStyle(str(fields.get("style", PlotStyle.LINE_SYMBOL.value)))
        except ValueError:
            style = PlotStyle.LINE_SYMBOL
        legend = str(fields.get("legend", "") or "").strip() or y_name
        spec = PlotSpec(
            source=source,
            x=x_name,
            y=y_name,
            style=style,
            legend=legend,
        )
        layer = self._selected_layer() or graph.first_layer
        layer_index = graph.layers.index(layer)
        self._push(AddPlotCommand(graph, layer, spec), worksheet=False)
        self.state.selection = f"plot:{layer_index}:{len(layer.plots) - 1}"
        self.state.mark_changed()
        self._set_status(f"Added plot {legend} ({y_name} vs {x_name})")
        return True

    def _add_plot_from_dialog(self) -> bool:
        graph = self.state.active_graph
        if graph is None:
            self._close_dialog()
            return True
        data = self.dialog_data
        source = str(data.get("sheet", ""))
        sheet = self.state.project.sheet(source)
        x_name = str(data.get("x", ""))
        y_name = str(data.get("y", ""))
        if (
            sheet is None
            or sheet.column(x_name) is None
            or sheet.column(y_name) is None
        ):
            self.dialog_error = "Choose a worksheet and valid X/Y columns."
            self._dialog_version += 1
            return True
        try:
            style = PlotStyle(str(data.get("style", PlotStyle.LINE_SYMBOL.value)))
        except ValueError:
            style = PlotStyle.LINE_SYMBOL
        try:
            width = max(0.1, min(50.0, _parse_float(data.get("width", 2.0))))
        except (TypeError, ValueError):
            width = 2.0
        y_targets = [y_name]
        if _as_bool(data.get("all_y", False)):
            y_targets = [
                column.name
                for column in sheet.columns
                if column.name != x_name
                and column.col_type == ColumnType.Y
                and column.is_numeric
            ] or [y_name]
        layer = self._selected_layer() or graph.first_layer
        layer_index = graph.layers.index(layer)
        commands: list[Any] = []
        last_legend = y_name
        for target_y in y_targets:
            legend = str(data.get("legend", "") or "").strip() or target_y
            if len(y_targets) > 1 and str(data.get("legend", "") or "").strip():
                legend = f"{data.get('legend')} ({target_y})"
            last_legend = legend
            spec = PlotSpec(
                source=source,
                x=x_name,
                y=target_y,
                style=style,
                legend=legend,
                y_axis=str(data.get("y_axis", "left") or "left"),
                yerr=str(data.get("yerr", "") or "").strip() or None,
                z=str(data.get("z", "") or "").strip(),
                line_width=width,
            )
            commands.append(AddPlotCommand(graph, layer, spec))
        self._push(
            commands[0] if len(commands) == 1 else MacroCommand(commands, "Add Plots")
        )
        self.state.selection = f"plot:{layer_index}:{len(layer.plots) - 1}"
        self.state.mark_changed()
        self._close_dialog()
        self._set_status(f"Added {len(commands)} plot(s): {last_legend}")
        return True

    # -- analysis execution ------------------------------------------------
    def _run_analysis(self, tool_id: str, *, keep_dialog: bool = False) -> bool:
        spec = ANALYSIS_TOOLS.get(tool_id)
        if spec is None:
            self._set_status(f"Unknown analysis tool {tool_id!r}")
            return True
        sheet_source = str(
            self._analysis_form_values.get(f"{tool_id}:sheet")
            or (
                self.dialog_data.get("sheet")
                if keep_dialog and self.dialog_data.get("sheet")
                else ""
            )
            or self.state.active_sheet
            or self._first_sheet_source()
        )
        columns = self._columns_for(sheet_source)
        values = self._analysis_values(tool_id, sheet_source, columns)
        params: dict[str, Any] = {}
        for fld in spec.fields:
            key = f"{tool_id}:{fld.name}"
            raw = self._analysis_form_values.get(key, values.get(fld.name, fld.default))
            if fld.kind == "number":
                if raw in (None, ""):
                    params[fld.name] = None
                else:
                    try:
                        params[fld.name] = float(raw)
                    except (TypeError, ValueError):
                        params[fld.name] = fld.default
            elif fld.kind == "column":
                raw_text = "" if raw is None else str(raw)
                params[fld.name] = (
                    raw_text
                    if (
                        not raw_text
                        or sheet_source_column_exists(
                            self.state.project, sheet_source, raw_text
                        )
                    )
                    else ""
                )
            else:
                params[fld.name] = raw
        params["sheet"] = sheet_source
        try:
            result = run_analysis_action(spec.run_action, self.state.project, params)
            self.analysis_result = result
            self.dialog_result = result if keep_dialog else self.dialog_result
            self._analysis_result_token += 1
            self._analysis_curve = next(iter(result.curves), "")
            self._analysis_sheet = sheet_source
            self.provenance.record_analysis(result, source=sheet_source)
            self._set_status(f"{spec.label}: done")
            if keep_dialog:
                self.dialog_error = ""
                self._dialog_version += 1
        except Exception as exc:  # noqa: BLE001
            self.analysis_result = None
            self._analysis_result_token += 1
            message = f"{spec.label} failed: {exc}"
            if keep_dialog:
                self.dialog_error = message
                self._dialog_version += 1
            self._set_status(message)
        self._touch_ui()
        return True

    def _active_result(self) -> AnalysisResult | None:
        if (
            self.open_dialog in ("analysis", "digitize")
            and self.dialog_result is not None
        ):
            return self.dialog_result
        return self.analysis_result

    def _result_curve(
        self, result: AnalysisResult
    ) -> tuple[str, np.ndarray, np.ndarray] | None:
        curves = result.curves or {}
        if not curves:
            return None
        name = (
            self._analysis_curve
            if self._analysis_curve in curves
            else next(iter(curves))
        )
        x, y = curves[name]
        return name, np.asarray(x), np.asarray(y)

    def _result_target_sheet(self) -> tuple[Worksheet | None, str]:
        project = self.state.project
        source = (
            self._analysis_sheet
            or self.state.active_sheet
            or self._first_sheet_source()
        )
        if source:
            sheet = project.sheet(source)
            if sheet is not None:
                return sheet, source
        sheet = self._current_sheet()
        if sheet is not None:
            return sheet, self._sheet_source(sheet)
        return None, ""

    def _result_add_columns(self) -> bool:
        result = self._active_result()
        if result is None:
            return False
        curve = self._result_curve(result)
        if curve is None:
            return False
        sheet, source = self._result_target_sheet()
        if sheet is None:
            book = Workbook(self.state.project.unique_name("Analysis"))
            sheet = Worksheet("Sheet1")
            commands = [
                AddWorkbookCommand(self.state.project, book),
                AddWorksheetCommand(book, sheet),
            ]
            source = f"{book.name}/{sheet.name}"
        else:
            commands = []
        name, x, y = curve
        x_name = sheet.unique_column_name(f"{name}_X")
        y_name = sheet.unique_column_name(f"{name}_Y")
        commands.append(
            AddColumnCommand(sheet, Column(x_name, ColumnType.X, x), source=source)
        )
        commands.append(
            AddColumnCommand(sheet, Column(y_name, ColumnType.Y, y), source=source)
        )
        self._push(MacroCommand(commands, f"Add {name} columns"))
        self.state.active_sheet = source
        self._worksheet_view = None
        self._set_status(f"Added {name} as columns {x_name}, {y_name}")
        return True

    def _result_plot_curve(self) -> bool:
        result = self._active_result()
        if result is None:
            return False
        curve = self._result_curve(result)
        if curve is None:
            return False
        sheet, source = self._result_target_sheet()
        if sheet is None:
            return self._result_add_columns()
        name, x, y = curve
        x_name = sheet.unique_column_name(f"{name}_X")
        y_name = sheet.unique_column_name(f"{name}_Y")
        graph = self.state.active_graph
        commands: list[Any] = [
            AddColumnCommand(sheet, Column(x_name, ColumnType.X, x), source=source),
            AddColumnCommand(sheet, Column(y_name, ColumnType.Y, y), source=source),
        ]
        if graph is None:
            graph = Graph(self.state.project.unique_name("Graph"))
            commands.insert(0, AddGraphCommand(self.state.project, graph))
        spec = PlotSpec(source=source, x=x_name, y=y_name, legend=name)
        commands.append(AddPlotCommand(graph, graph.first_layer, spec))
        self._push(MacroCommand(commands, f"Plot {name}"))
        self.state.active_graph_name = graph.name
        self.state.active_sheet = source
        self.state.selection = f"plot:0:{len(graph.first_layer.plots) - 1}"
        self.state.mark_changed()
        self._worksheet_view = None
        self._set_status(f"Plotted {name} on {graph.name}")
        return True

    def _result_annotation_text(self, result: AnalysisResult) -> str:
        summary = result.summary or {}
        if result.kind == "slope" and "Slope" in summary:
            slope = summary.get("Slope", float("nan"))
            err = summary.get("Slope std err", float("nan"))
            r2 = summary.get("R²", float("nan"))
            text = f"slope = {slope:.4g}"
            if err == err:
                text += f" ± {err:.2g}"
            return f"{text}\nR² = {r2:.4f}"
        parts: list[str] = []
        for key, value in list(summary.items())[:3]:
            try:
                parts.append(f"{key} = {float(value):.4g}")
            except (TypeError, ValueError):
                parts.append(f"{key} = {value}")
        return "\n".join(parts) if parts else result.title

    def _result_annotate(self) -> bool:
        result = self._active_result()
        graph = self.state.active_graph
        if result is None or graph is None:
            self._set_status("Open a graph to annotate with the result.")
            return True
        x, y = next_annotation_position(graph)
        annotation = Annotation(self._result_annotation_text(result), x=x, y=y)
        self._push(AddAnnotationCommand(graph, annotation), worksheet=False)
        self.state.selection = f"annotation:{len(graph.annotations) - 1}"
        self.state.mark_changed()
        self._set_status("Annotated graph with analysis summary")
        return True

    # -- console / macros / live / batch ----------------------------------
    def _console_run(self, text: str) -> bool:
        runtime = self.console_runtime
        if runtime is None:
            return False
        raw = str(text or "")
        if raw.strip():
            runtime.execute(raw)
        else:
            runtime.execute("")
        self.console_input = ""
        self._console_version += 1
        self._ui_version += 1
        self._dialog_version += 1
        if self.state.active_sheet is None:
            self.state.active_sheet = self._first_sheet_source() or None
        self.state.dirty = True
        self.state.mark_changed()
        self._worksheet_dirty = True
        return True

    def _preview_live(self) -> bool:
        raw_path = str(self.dialog_data.get("path", "")).strip()
        if not raw_path:
            self.dialog_error = "Choose a file first."
            self._dialog_version += 1
            return True
        separator_label = str(self.dialog_data.get("separator", "Comma (CSV)"))
        delimiter = DELIMITERS.get(separator_label, separator_label[:1] or ",")
        source = LiveFileSource(Path(raw_path), delimiter=delimiter)
        try:
            columns = source.columns() or ["(empty file)"]
            rows = source.poll()
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Could not read live file: {exc}"
            self._dialog_version += 1
            return True
        lines = [", ".join(columns)]
        for row in rows[:5]:
            lines.append(", ".join(f"{value:g}" for value in row))
        if not rows:
            lines.append("(no numeric rows yet)")
        self.dialog_data["_preview"] = "\n".join(lines)
        self.dialog_error = ""
        self._dialog_version += 1
        return True

    def _batch_analysis_from_dialog(self) -> bool:
        data = self.dialog_data
        recipe_path = str(data.get("recipe", "")).strip()
        directory = str(data.get("directory", "")).strip()
        output_dir = str(data.get("output_dir", "")).strip()
        if not recipe_path or not directory:
            self.dialog_error = "Choose a recipe and an input folder."
            self._dialog_version += 1
            return True
        try:
            recipe = load_recipe(recipe_path)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Recipe failed: {exc}"
            self._dialog_version += 1
            return True
        folder = Path(directory)
        if not folder.is_dir():
            self.dialog_error = f"Input folder not found: {directory}"
            self._dialog_version += 1
            return True
        supported = set(supported_extensions()) | _DATA_SUFFIXES
        if recipe.operation == "digitize":
            supported = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
        paths = sorted(
            path
            for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() in supported
        )
        if not paths:
            self.dialog_error = "No matching input files in the folder."
            self._dialog_version += 1
            return True
        out = Path(output_dir) if output_dir else None
        items = run_recipe_over_files(
            paths,
            recipe,
            report_dir=out,
            export_dir=out,
        )
        ok = sum(1 for item in items if item.ok)
        failures = [item for item in items if not item.ok]
        message = f"Batch analysis: {ok}/{len(items)} succeeded"
        if failures:
            detail = "\n".join(
                f"{item.path.name}: {item.error}" for item in failures[:8]
            )
            self.dialog_error = message + "\n" + detail
            self._dialog_version += 1
            self._set_status(message)
            return True
        self._close_dialog()
        self._set_status(message)
        return True

    # -- open / save / import / export ------------------------------------
    def _new_project(self) -> bool:
        self._replace_state(EditorState(project=Project("Untitled")))
        self._published_fps = {}
        self._set_status("New project")
        return True

    def _open_project_path(self, path: str) -> bool:
        try:
            new_state = EditorState.open(path)
        except Exception as exc:  # noqa: BLE001
            message = f"Open failed: {exc}"
            if self.open_dialog:
                self.dialog_error = message
                self._dialog_version += 1
            self._set_status(message)
            return True
        new_state.app_theme = self.app_theme
        self._replace_state(new_state)
        remember_recent(self.prefs, path)
        self._save_prefs()
        self._close_dialog()
        self._published_fps = {}
        self._set_status(f"Opened {path}")
        return True

    def _save_project(self) -> bool:
        if not self.state.project_path:
            self._open_dialog(
                "save_as",
                path=str(
                    Path.cwd() / f"{_safe_filename(self.state.project.name)}.rsproj"
                ),
            )
            return True
        try:
            saved = self.state.save()
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Save failed: {exc}")
            return True
        remember_recent(self.prefs, str(saved))
        self._save_prefs()
        auto = self._autosave_path()
        if auto is not None:
            with contextlib.suppress(OSError):
                auto.unlink(missing_ok=True)
        self._last_autosave = 0.0
        self._last_autosave_at = None
        self._last_save_at = time.time()
        self._set_status(f"Saved {saved}")
        return True

    def _save_prefs(self) -> None:
        with contextlib.suppress(Exception):
            save_preferences(self.prefs, preferences_path())

    def _import_options_from_data(self) -> dict[str, Any]:
        data = self.dialog_data
        encoding = str(data.get("encoding", "Auto-detect") or "Auto-detect")
        delimiter = str(data.get("delimiter", "Auto-detect") or "Auto-detect")
        header = str(data.get("header", "Auto-detect") or "Auto-detect")
        try:
            skip_rows = max(0, int(float(str(data.get("skip_rows", 0) or 0))))
        except ValueError:
            skip_rows = 0
        return {
            "encoding": None if encoding == "Auto-detect" else encoding,
            "delimiter": None
            if delimiter == "Auto-detect"
            else ("\t" if delimiter == "\\t" else delimiter),
            "has_header": None if header == "Auto-detect" else (header == "true"),
            "skip_rows": skip_rows,
        }

    def _preview_import(self) -> bool:
        path = str(self.dialog_data.get("path", "")).strip()
        if not path:
            self.dialog_error = "Choose a data file first."
            self._dialog_version += 1
            return True
        if Path(path).suffix.lower() not in {".csv", ".tsv", ".txt", ".dat"}:
            self.dialog_data["_preview"] = None
            self.dialog_data["_preview_note"] = "Options are automatic for this format."
            self.dialog_error = ""
            self._dialog_version += 1
            return True
        options = self._import_options_from_data()
        try:
            sheet = read_sheet(path, max_rows=16, **options)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Cannot read this file: {exc}"
            self.dialog_data["_preview"] = None
            self._dialog_version += 1
            return True
        headers = sheet.column_names[:12]
        rows: list[list[str]] = []
        for row in range(min(sheet.num_rows, 15)):
            rows.append(
                [
                    sheet.columns[col].get(row) if row < len(sheet.columns[col]) else ""
                    for col in range(len(headers))
                ]
            )
        self.dialog_data["_preview"] = {"headers": headers, "rows": rows}
        self.dialog_error = ""
        self._dialog_version += 1
        return True

    def _import_from_dialog(self) -> bool:
        path = str(self.dialog_data.get("path", "")).strip()
        if not path:
            self.dialog_error = "Choose a data file first."
            self._dialog_version += 1
            return True
        options = self._import_options_from_data()
        ok = self._import_files([path], options=options)
        if ok:
            self._close_dialog()
        else:
            self._dialog_version += 1
        return True

    def _import_files(
        self, paths: list[str], *, options: dict[str, Any] | None = None
    ) -> bool:
        commands: list[Any] = []
        failures: list[tuple[str, str]] = []
        first_book: Workbook | None = None
        for path in paths:
            try:
                kwargs = dict(options or {}) if len(paths) == 1 else {}
                book = import_file(path, **kwargs)
                book.name = self.state.project.unique_name(book.name)
                commands.append(AddWorkbookCommand(self.state.project, book))
                self.provenance.record_import(path, book.name)
                if first_book is None:
                    first_book = book
            except Exception as exc:  # noqa: BLE001
                failures.append((Path(path).name, str(exc)))
        if not commands:
            message = "Import failed: " + (failures[0][1] if failures else "no files")
            if self.open_dialog:
                self.dialog_error = message
            self._set_status(message)
            return False
        if len(commands) == 1:
            self._push(commands[0])
        else:
            self._push(MacroCommand(commands, f"Import ({len(commands)} files)"))
        if first_book is not None and first_book.sheets:
            source = f"{first_book.name}/{first_book.sheets[0].name}"
            self.state.active_sheet = source
            self._worksheet_view = None
            self._worksheet_dirty = True
        skipped = f" ({len(failures)} skipped)" if failures else ""
        self._set_status(f"Imported {len(commands)} file(s){skipped}")
        if failures:
            self.dialog_error = "\n".join(
                f"{name}: {error}" for name, error in failures[:8]
            )
        return True

    def _batch_import_from_dialog(self) -> bool:
        data = self.dialog_data
        paths: list[str] = []
        directory = str(data.get("directory", "")).strip()
        if directory:
            folder = Path(directory)
            if folder.is_dir():
                paths.extend(
                    str(path)
                    for path in sorted(folder.iterdir())
                    if path.is_file()
                    and path.suffix.lower()
                    in (set(supported_extensions()) | _DATA_SUFFIXES)
                )
        extra = str(data.get("files", "") or "").strip()
        if extra:
            for part in re.split(r"[\n,;]", extra):
                text = part.strip()
                if text:
                    paths.append(text)
        if not paths:
            self.dialog_error = "Choose a folder or enter file paths."
            self._dialog_version += 1
            return True
        ok = self._import_files(paths)
        if ok:
            failures = self.dialog_error
            if failures:
                self._dialog_version += 1
                return True
            self._close_dialog()
        else:
            self._dialog_version += 1
        return True

    def _export_options_from_dialog(self) -> dict[str, Any]:
        data = self.dialog_data
        try:
            width = max(1.0, _parse_float(data.get("width_mm", 180.0)))
        except (TypeError, ValueError):
            width = 180.0
        try:
            height = max(1.0, _parse_float(data.get("height_mm", 120.0)))
        except (TypeError, ValueError):
            height = 120.0
        try:
            dpi = max(36, int(float(str(data.get("dpi", 300)))))
        except (TypeError, ValueError):
            dpi = 300
        match_aspect = _as_bool(data.get("match_aspect", True), True)
        aspect = None
        scale = 1.0
        if match_aspect:
            aspect = SCENE_WIDTH / SCENE_HEIGHT
            height = round(width / aspect, 2)
            scale = max(
                0.05,
                min(4.0, (width / 25.4) / (SCENE_WIDTH / 96.0)),
            )
        return {
            "width_mm": width,
            "height_mm": height,
            "dpi": dpi,
            "transparent": _as_bool(data.get("transparent", False)),
            "white_background": _as_bool(data.get("white_background", False)),
            "show_grid": _as_bool(data.get("show_grid", False)),
            "aspect": aspect,
            "scale": scale,
            "theme": self.state.app_theme,
        }

    def _normalize_export_path(self, raw: str, fmt: str) -> Path:
        fmt = str(fmt or "pdf").lower()
        if fmt == "tiff":
            fmt = "tif"
        if fmt == "jpeg":
            fmt = "jpg"
        path = Path(raw)
        if path.suffix.lower() not in {
            ".pdf",
            ".svg",
            ".eps",
            ".png",
            ".tif",
            ".tiff",
            ".jpg",
            ".jpeg",
        }:
            path = path.with_suffix(f".{fmt}")
        return path

    def _export_from_dialog(self) -> bool:
        graph = self.state.active_graph
        if graph is None:
            self._close_dialog()
            return True
        fmt = str(self.dialog_data.get("format", "pdf"))
        raw = str(self.dialog_data.get("path", "")).strip()
        if not raw:
            raw = f"{graph.name}.{fmt}"
        target = self._normalize_export_path(raw, fmt)
        try:
            options = self._export_options_from_dialog()
            view_limits = None
            if _as_bool(self.dialog_data.get("preserve_view", False)) and (
                self.state.zoom != 1.0 or self.state.pan != (0.0, 0.0)
            ):
                layout = self._layout or self._current_layout()
                if layout is not None and layout.panels:
                    view_limits = {
                        panel.index: (
                            panel.x_axis.domain[0],
                            panel.x_axis.domain[1],
                            panel.y_axis.domain[0],
                            panel.y_axis.domain[1],
                        )
                        for panel in layout.panels
                    }
            written = export_graph(
                graph,
                self.state.project,
                target,
                view_limits=view_limits,
                **options,
            )
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Export failed: {exc}"
            self._dialog_version += 1
            return True
        self.export_path = str(written)
        self._close_dialog()
        self._set_status(f"Exported {written}")
        return True

    def _export_to_path(self, path: str) -> bool:
        graph = self.state.active_graph
        if graph is None:
            self._set_status("No graph to export")
            return True
        suffix = Path(path).suffix.lstrip(".").lower() or "png"
        target = self._normalize_export_path(path, suffix)
        try:
            written = export_graph(
                graph,
                self.state.project,
                target,
                dpi=200,
                theme=self.state.app_theme,
            )
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Export failed: {exc}")
            return True
        self._set_status(f"Exported {written}")
        return True

    def _export_all_from_dialog(self) -> bool:
        graphs = self.state.project.graphs
        if not graphs:
            self._close_dialog()
            return True
        directory = str(self.dialog_data.get("directory", "")).strip()
        if not directory:
            self.dialog_error = "Choose an output folder."
            self._dialog_version += 1
            return True
        fmt = str(self.dialog_data.get("format", "pdf"))
        try:
            options = self._export_options_from_dialog()
            written: list[str] = []
            failures: list[str] = []
            out = Path(directory)
            out.mkdir(parents=True, exist_ok=True)
            for graph in graphs:
                target = out / f"{_safe_filename(graph.name)}.{fmt}"
                try:
                    export_graph(graph, self.state.project, target, **options)
                    written.append(str(target))
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"{graph.name}: {exc}")
            if failures:
                self.dialog_error = (
                    f"Exported {len(written)} graph(s); failures:\n"
                    + "\n".join(failures[:8])
                )
                self._dialog_version += 1
                self._set_status(
                    f"Batch export: {len(written)}/{len(graphs)} succeeded"
                )
                return True
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Export failed: {exc}"
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Exported {len(written)} graph(s) to {directory}")
        return True

    def _export_sheet_from_dialog(self) -> bool:
        sheet = self._current_sheet()
        if sheet is None:
            self._close_dialog()
            return True
        path = str(self.dialog_data.get("path", "")).strip()
        if not path:
            self.dialog_error = "Choose an output CSV file."
            self._dialog_version += 1
            return True
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            written = export_delimited(sheet, path)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Export failed: {exc}"
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Exported {written}")
        return True

    def _export_script_from_dialog(self) -> bool:
        path = str(self.dialog_data.get("path", "")).strip()
        if not path:
            self.dialog_error = "Choose an output Python file."
            self._dialog_version += 1
            return True
        if not path.lower().endswith(".py"):
            path += ".py"
        try:
            script = project_to_script(self.state.project)
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(script, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Export failed: {exc}"
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Exported script {target}")
        return True

    def _export_bundle_from_dialog(self) -> bool:
        directory = str(self.dialog_data.get("directory", "")).strip()
        if not directory:
            self.dialog_error = "Choose an output folder."
            self._dialog_version += 1
            return True
        try:
            bundle = export_analysis_bundle(
                self.state.project, self.provenance, directory
            )
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Bundle failed: {exc}"
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Exported analysis bundle to {bundle.root}")
        return True

    def _save_template_from_dialog(self) -> bool:
        graph = self.state.active_graph
        path = str(self.dialog_data.get("path", "")).strip()
        if graph is None or not path:
            return True
        if not path.lower().endswith((".rstpl", ".json")):
            path += ".rstpl"
        try:
            save_template(graph, path)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Save template failed: {exc}"
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Saved template {path}")
        return True

    def _apply_template_from_dialog(self) -> bool:
        graph = self.state.active_graph
        path = str(self.dialog_data.get("path", "")).strip()
        if graph is None or not path:
            return True
        try:
            template = load_template(path)
            apply_template(graph, template)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Template failed: {exc}"
            self._dialog_version += 1
            return True
        self.state.dirty = True
        self.state.mark_changed()
        self._touch_ui()
        self._close_dialog()
        self._set_status(f"Applied template {path}")
        return True

    def _apply_preferences_from_dialog(self) -> bool:
        data = self.dialog_data
        prefs = self.prefs
        theme_id = str(data.get("theme", prefs.get("theme", "classic-dark")))
        if theme_id in APP_CANVAS_THEMES:
            prefs["theme"] = theme_id
            self.state.app_theme = theme_id
            self.app_theme = theme_id
        self._apply_shell_theme_config(
            data.get("shell_theme", prefs.get("shell_theme", "dark"))
        )
        default_graph_type = str(data.get("default_graph_type", "simple"))
        if default_graph_type not in {g.value for g in GRAPH_TYPES}:
            default_graph_type = "simple"
        prefs["default_graph_type"] = default_graph_type
        export_format = str(data.get("export_format", "pdf"))
        prefs["export_format"] = (
            export_format if export_format in EXPORT_FORMATS else "pdf"
        )
        try:
            prefs["export_dpi"] = max(36, int(float(str(data.get("export_dpi", 300)))))
        except ValueError:
            prefs["export_dpi"] = 300
        try:
            prefs["export_width_mm"] = max(
                1.0, _parse_float(data.get("export_width_mm", 100.0))
            )
        except ValueError:
            prefs["export_width_mm"] = 100.0
        try:
            prefs["export_height_mm"] = max(
                1.0, _parse_float(data.get("export_height_mm", 75.0))
            )
        except ValueError:
            prefs["export_height_mm"] = 75.0
        try:
            prefs["new_column_decimals"] = max(
                -1, min(12, int(float(str(data.get("new_column_decimals", -1)))))
            )
        except ValueError:
            prefs["new_column_decimals"] = -1
        try:
            prefs["autosave_minutes"] = max(
                0, min(240, int(float(str(data.get("autosave_minutes", 5)))))
            )
        except ValueError:
            prefs["autosave_minutes"] = 5
        prefs["export_transparent"] = _as_bool(data.get("export_transparent", False))
        prefs["export_white_background"] = _as_bool(
            data.get("export_white_background", False)
        )
        prefs["export_match_aspect"] = _as_bool(data.get("export_match_aspect", True))
        prefs["wheel_zoom"] = _as_bool(data.get("wheel_zoom", True))
        prefs["warn_on_discard"] = _as_bool(data.get("warn_on_discard", True))
        self._save_prefs()
        self._refresh_tick_interval()
        self.state.mark_changed()
        self._worksheet_dirty = True
        self._touch_ui()
        self._close_dialog()
        self._set_status("Preferences applied")
        return True

    # -- digitizer ---------------------------------------------------------
    def _run_digitize(self) -> bool:
        data = self.dialog_data
        image = str(data.get("image", "")).strip()
        if not image:
            self.dialog_error = "Choose an image file first."
            self._dialog_version += 1
            return True
        try:
            x1 = (
                _parse_float(data.get("x1_px", 0)),
                _parse_float(data.get("x1_val", 0)),
            )
            x2 = (
                _parse_float(data.get("x2_px", 100)),
                _parse_float(data.get("x2_val", 1)),
            )
            y1 = (
                _parse_float(data.get("y1_px", 0)),
                _parse_float(data.get("y1_val", 1)),
            )
            y2 = (
                _parse_float(data.get("y2_px", 100)),
                _parse_float(data.get("y2_val", 0)),
            )
            threshold = _parse_float(data.get("threshold", 0.5))
            tolerance = _parse_float(data.get("tolerance", 0.12))
            x_start = (
                _parse_float(data.get("x_start"))
                if str(data.get("x_start", "")).strip()
                else None
            )
            x_end = (
                _parse_float(data.get("x_end"))
                if str(data.get("x_end", "")).strip()
                else None
            )
        except (TypeError, ValueError) as exc:
            self.dialog_error = f"Invalid numeric value: {exc}"
            self._dialog_version += 1
            return True
        color = str(data.get("color", "")).strip() or None
        result = digitize_curve(
            image,
            x_anchors=(x1, x2),
            y_anchors=(y1, y2),
            threshold=threshold,
            invert=_as_bool(data.get("invert", False)),
            color=color,
            tolerance=tolerance,
            x_start=x_start,
            x_end=x_end,
            aggregate=str(data.get("aggregate", "median") or "median"),
            x_scale=str(data.get("x_scale", "linear") or "linear"),
            y_scale=str(data.get("y_scale", "linear") or "linear"),
        )
        self.dialog_result = result
        self.analysis_result = result
        self._analysis_result_token += 1
        self._analysis_curve = next(iter(result.curves), "")
        self._analysis_sheet = self.state.active_sheet or self._first_sheet_source()
        self.dialog_error = ""
        self.dialog_message = "Extracted curve; use the result buttons to add it."
        self._dialog_version += 1
        self.provenance.record_analysis(result, source=image)
        if _as_bool(data.get("plot", True)) and self.state.active_graph is not None:
            self._result_plot_curve()
        self._set_status(f"Digitized {int(result.summary.get('N points', 0))} points")
        return True

    # -- macro / script / timeline / versions -----------------------------
    def _save_macro_from_dialog(self) -> bool:
        path = str(self.dialog_data.get("path", "")).strip()
        if not path:
            self.dialog_error = "Choose a Python file."
            self._dialog_version += 1
            return True
        if not path.lower().endswith(".py"):
            path += ".py"
        try:
            script = self.recorder.script()
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(script, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Save macro failed: {exc}"
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Saved macro {target}")
        return True

    def _run_script_from_dialog(self) -> bool:
        path = str(self.dialog_data.get("path", "")).strip()
        if not path:
            self.dialog_error = "Choose a script file."
            self._dialog_version += 1
            return True
        try:
            source = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            self.dialog_error = f"Could not read {path}: {exc}"
            self._dialog_version += 1
            return True
        if self.console_runtime is None:
            self.console_runtime = ConsoleRuntime(
                self.state.project, self.state.commands
            )
        else:
            self.console_runtime.set_project(self.state.project, self.state.commands)
        ok = self.console_runtime.run_script(source)
        self._console_version += 1
        self._ui_version += 1
        self.state.dirty = True
        self.state.mark_changed()
        self._worksheet_dirty = True
        if not ok:
            self.dialog_error = "Script failed; see the Console section for details."
            self._dialog_version += 1
            return True
        self._close_dialog()
        self._set_status(f"Ran script {path}")
        return True

    def _timeline_goto(self, node_id: int) -> bool:
        try:
            self.state.commands.goto(node_id)
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Timeline jump failed: {exc}")
            return True
        self.state.dirty = True
        self.state.mark_changed()
        self._worksheet_dirty = True
        self._worksheet_view = None
        if self.open_dialog == "timeline":
            self._dialog_version += 1
        self._ui_version += 1
        self._set_status(f"Moved timeline to step {node_id}")
        return True

    def _create_version_from_dialog(self) -> bool:
        name = str(self.dialog_data.get("version_name", "")).strip()
        note = str(self.dialog_data.get("version_note", "")).strip()
        if not name:
            self.dialog_error = "Version name is required."
            self._dialog_version += 1
            return True
        try:
            self.state.project.create_version(name, note)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Could not create version: {exc}"
            self._dialog_version += 1
            return True
        self.state.dirty = True
        self.dialog_error = ""
        self.dialog_message = f"Created version {name}"
        self.dialog_data["version_name"] = ""
        self.dialog_data["version_note"] = ""
        self._dialog_version += 1
        self._touch_ui()
        self._set_status(f"Created project version {name!r}")
        return True

    def _restore_version(self, name: str) -> bool:
        try:
            self.state.project.restore_version(name)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Restore failed: {exc}"
            self._dialog_version += 1
            return True
        self.state.dirty = True
        self.state.commands.clear()
        self.state.active_graph_name = (
            self.state.project.graphs[0].name if self.state.project.graphs else None
        )
        self.state.active_sheet = self._first_sheet_source() or None
        self.state.selection = None
        self.state.mark_changed()
        self._worksheet_view = None
        self._worksheet_dirty = True
        self._force_scene_replace = True
        self._analysis_result_token += 1
        self._dialog_version += 1
        self._ui_version += 1
        self._set_status(f"Restored project version {name!r}")
        return True

    def _delete_version(self, name: str) -> bool:
        try:
            self.state.project.delete_version(name)
        except Exception as exc:  # noqa: BLE001
            self.dialog_error = f"Delete version failed: {exc}"
            self._dialog_version += 1
            return True
        self.state.dirty = True
        self._dialog_version += 1
        self.state.mark_changed()
        self._set_status(f"Deleted project version {name!r}")
        return True

    # -- open/close dialogs ------------------------------------------------
    def _open_dialog(self, name: str, /, **data: Any) -> None:
        self.open_dialog = name
        self._dialog_section = self._active_section or "figure"
        self.dialog_data = dict(data)
        self.dialog_error = ""
        self.dialog_message = ""
        if name not in ("analysis",):
            self.dialog_result = None
        self._dialog_version += 1
        self._touch_ui()

    def _close_dialog(self) -> None:
        self.open_dialog = None
        self.dialog_data = {}
        self.dialog_error = ""
        self.dialog_message = ""
        self.dialog_result = None
        self._pending_delete = None
        self._dialog_version += 1
        self._touch_ui()

    # -- undo / redo --------------------------------------------------------
    def _undo(self) -> bool:
        ok = self.state.undo()
        if ok:
            self._worksheet_dirty = True
            self._worksheet_view = None
            if self.open_dialog == "timeline":
                self._dialog_version += 1
            self._touch_ui()
            self._set_status("Undo")
        return ok

    def _redo(self) -> bool:
        ok = self.state.redo()
        if ok:
            self._worksheet_dirty = True
            self._worksheet_view = None
            if self.open_dialog == "timeline":
                self._dialog_version += 1
            self._touch_ui()
            self._set_status("Redo")
        return ok

    # -- event entry points -------------------------------------------------
    def on_scene2d_event(self, event: Scene2DEvent, context: Any) -> None:
        if event.node_id == "worksheet-scene":
            self._active_section = "worksheet"
            self._handle_worksheet_scene_event(event, context)
            return
        self._active_section = "figure"
        controller = self._controller
        if controller is None:
            context.acknowledge(event)
            return
        user_input = event.input
        state = self.state
        graph = state.active_graph
        outcome = InteractionOutcome()
        if isinstance(user_input, Scene2DLifecycleInput):
            if user_input.reason in {
                "section_changed",
                "suspended",
                "disconnected",
                "focus_lost",
                "window_inactive",
            }:
                controller.cancel_drag()
            context.acknowledge(event)
            self._publish(context, request_id=event.id)
            return
        try:
            if isinstance(user_input, Scene2DPointerInput):
                x, y = user_input.x, user_input.y
                if user_input.phase == "down":
                    if self.tool_mode == "pan":
                        state.drag = DragState(
                            element_id="canvas",
                            handle=None,
                            start_x=float(x),
                            start_y=float(y),
                            snapshot={
                                "kind": "pan",
                                "pan": state.pan,
                                "old_layout": {},
                            },
                            changed=False,
                            last_x=float(x),
                            last_y=float(y),
                        )
                        outcome = InteractionOutcome(changed=False)
                    elif self.tool_mode == "text":
                        layout = self._layout or self._current_layout()
                        panels = layout.panels if layout is not None else []
                        panel = next(
                            (item for item in panels if item.plot_rect.contains(x, y)),
                            panels[0] if panels else None,
                        )
                        if panel is not None and graph is not None:
                            plot = panel.plot_rect
                            x_frac = (float(x) - plot.x0) / max(1.0, plot.width)
                            y_frac = 1.0 - (float(y) - plot.y0) / max(1.0, plot.height)
                            annotation = Annotation(
                                "Text",
                                x=round(max(0.0, min(1.0, x_frac)), 4),
                                y=round(max(0.0, min(1.0, y_frac)), 4),
                            )
                            self._push(
                                AddAnnotationCommand(graph, annotation),
                                worksheet=False,
                            )
                            state.selection = f"annotation:{len(graph.annotations) - 1}"
                            state.mark_changed()
                            self.tool_mode = "select"
                            self._set_status(
                                "Annotation placed — double-click to edit its text"
                            )
                            outcome = InteractionOutcome(changed=True)
                        else:
                            outcome = InteractionOutcome(changed=False)
                    else:
                        outcome = controller.on_pointer_down(
                            x, y, user_input.hit_id, modifiers=user_input.modifiers
                        )
                elif user_input.phase == "move":
                    outcome = controller.on_pointer_move(x, y, hit_id=user_input.hit_id)
                elif user_input.phase == "up":
                    outcome = controller.on_pointer_up(x, y, hit_id=user_input.hit_id)
                elif user_input.phase == "cancel":
                    changed = controller.cancel_drag()
                    outcome = InteractionOutcome(changed=changed)
            elif isinstance(user_input, Scene2DKeyInput):
                if user_input.phase == "down":
                    outcome = controller.on_key(user_input.key, user_input.modifiers)
            elif isinstance(user_input, Scene2DActivateInput):
                outcome = controller.on_pointer_down(
                    0.0, 0.0, user_input.hit_id or user_input.id
                )
        except Exception as exc:  # noqa: BLE001
            context.reject(event, "gpui_input_failed", str(exc))
            return

        context.acknowledge(event)
        if outcome.action:
            self._dispatch_action(outcome.action, event)
            self._publish(context, request_id=event.id)
            return
        if outcome.changed or self.state.revision != self._last_published_revision:
            self._publish(context, request_id=event.id)
            return
        if self._hover_key() != self._last_hover_key:
            self._publish(context, request_id=event.id)

    def _clear_worksheet_cell(self) -> bool:
        view = self._worksheet_view
        if view is None or view.selected_cell is None:
            return False
        row, col = view.selected_cell
        column = view.worksheet.columns[col] if 0 <= col < view.num_columns else None
        if column is None or row >= len(column):
            return False
        try:
            blank = view.coerce_value(col, "")
        except ValueError:
            return False
        current = column.get(row)
        if isinstance(current, float) and math.isnan(current):
            if isinstance(blank, float) and math.isnan(blank):
                return False
        elif current == blank:
            return False
        view.prepare_column_for_write(col)
        self._push(SetCellValueCommand(view.worksheet, row, col, blank))
        view.selected_cell = (row, col)
        return True

    def _worksheet_copy(self) -> bool:
        view = self._worksheet_view
        if view is None:
            return False
        selected = view.selected_range()
        if selected is None:
            return False
        r0, c0, r1, c1 = selected
        values: list[list[Any]] = []
        for row in range(r0, r1 + 1):
            row_values: list[Any] = []
            for col in range(c0, c1 + 1):
                value = view.cell_value(row, col)
                row_values.append("" if value is None else value)
            values.append(row_values)
        self._clipboard = values
        self._worksheet_message = (
            "Copied 1 cell."
            if len(values) == 1 and len(values[0]) == 1
            else f"Copied {len(values)}x{len(values[0])} block."
        )
        self._touch_ui()
        return True

    def _worksheet_paste(self) -> bool:
        view = self._worksheet_view
        if view is None or self._clipboard is None or view.num_columns <= 0:
            return False
        start = view.selected_cell
        if start is None:
            base = view._base_cursor()
            if base is None:
                return False
            start = base
        row, col = int(start[0]), int(start[1])
        values = self._clipboard
        if not isinstance(values, list) or not values:
            return False
        width = min(len(values[0]), max(0, view.num_columns - col))
        if width <= 0:
            return False
        rows: list[list[Any]] = []
        for source_row in values:
            coerced: list[Any] = []
            for dc in range(width):
                target_col = col + dc
                raw = source_row[dc] if dc < len(source_row) else ""
                coerced.append(
                    view.coerce_value(target_col, "" if raw is None else raw)
                )
            rows.append(coerced)
        for col_index in range(col, col + width):
            view.prepare_column_for_write(col_index)
        self._push(SetCellsCommand(view.worksheet, row, col, rows))
        view.select_range((row, col), (row + len(rows) - 1, col + width - 1))
        self._worksheet_message = f"Pasted {len(rows)}x{width} block."
        return True

    def _worksheet_blank_selection(self) -> bool:
        view = self._worksheet_view
        if view is None:
            return False
        selected = view.selected_range()
        if selected is None:
            return False
        r0, c0, r1, c1 = selected
        rows: list[list[Any]] = []
        width = c1 - c0 + 1
        for col in range(c0, c1 + 1):
            view.prepare_column_for_write(col)
        blank_row = [view.coerce_value(col, "") for col in range(c0, c1 + 1)]
        rows = [list(blank_row) for _ in range(r1 - r0 + 1)]
        if r0 == r1 and c0 == c1:
            column = view.worksheet.columns[c0]
            current = column.get(r0) if r0 < len(column) else None
            blank = rows[0][0]
            if isinstance(current, float) and isinstance(blank, float):
                if math.isnan(current) and math.isnan(blank):
                    return False
            elif current == blank:
                return False
        self._push(SetCellsCommand(view.worksheet, r0, c0, rows))
        self._worksheet_message = (
            "Cleared cell."
            if len(rows) == 1 and width == 1
            else f"Cleared {len(rows)}x{width} block."
        )
        return True

    def _worksheet_cut(self) -> bool:
        if not self._worksheet_copy():
            return False
        before = self._worksheet_message
        cleared = self._worksheet_blank_selection()
        self._worksheet_message = before.replace("Copied", "Cut") if cleared else before
        self._touch_ui()
        return cleared

    def _handle_worksheet_scene_event(self, event: Scene2DEvent, context: Any) -> None:
        user_input = event.input
        if self._worksheet_view is None:
            self._ensure_worksheet_scene()
        editor = self._worksheet_editor
        view = self._worksheet_view
        if editor is None or view is None:
            context.acknowledge(event)
            return
        action: str | None = None
        message = ""
        was_editing = bool(editor.edit_active)
        changed = False
        try:
            if isinstance(user_input, Scene2DPointerInput):
                mods = {str(item).lower() for item in user_input.modifiers}
                hit_id = user_input.hit_id
                if (
                    user_input.phase == "down"
                    and "shift" in mods
                    and not editor.edit_active
                    and isinstance(hit_id, str)
                    and hit_id.startswith("cell:")
                ):
                    parsed = view.parse_hit_id(hit_id)
                    if parsed is not None and parsed[0] == "cell":
                        r, c = parsed[1], parsed[2]
                        if r is not None and c is not None:
                            if view.select_cell(int(r), int(c), extend=True):
                                action = "range"
                                changed = True
                            else:
                                action = None
                    else:
                        action = None
                else:
                    timestamp = None
                    if user_input.timestamp_ns:
                        timestamp = user_input.timestamp_ns / 1_000_000_000.0
                    action = editor.on_pointer(
                        user_input.phase,
                        user_input.x,
                        user_input.y,
                        user_input.hit_id,
                        timestamp=timestamp,
                    )
                    changed = action is not None
            elif isinstance(user_input, Scene2DKeyInput):
                if user_input.phase == "down":
                    mods = {str(item).lower() for item in user_input.modifiers}
                    primary = bool({"ctrl", "control", "meta", "cmd", "command"} & mods)
                    shift = "shift" in mods
                    key_name = str(user_input.key).lower()
                    if not editor.edit_active and primary and key_name == "z":
                        undone = self.state.redo() if shift else self.state.undo()
                        action = "commit" if undone else None
                        changed = bool(undone)
                        if not undone:
                            message = (
                                "Nothing to undo." if not shift else "Nothing to redo."
                            )
                    elif not editor.edit_active and primary and key_name == "y":
                        redone = self.state.redo()
                        action = "commit" if redone else None
                        changed = bool(redone)
                        if not redone:
                            message = "Nothing to redo."
                    elif not editor.edit_active and primary and key_name == "c":
                        changed = self._worksheet_copy()
                    elif not editor.edit_active and primary and key_name == "v":
                        changed = self._worksheet_paste()
                    elif not editor.edit_active and primary and key_name == "x":
                        changed = self._worksheet_cut()
                    elif (
                        not editor.edit_active
                        and primary
                        and key_name == "a"
                        and view.num_rows > 0
                        and view.num_columns > 0
                    ):
                        view.select_range(
                            (0, 0), (view.num_rows - 1, view.num_columns - 1)
                        )
                        changed = True
                        action = "range"
                    else:
                        action = editor.on_key(user_input.key, user_input.modifiers)
                        changed = action is not None
                    if (
                        action is None
                        and was_editing
                        and editor.edit_active
                        and user_input.key in ("Enter", "Tab", "Return")
                    ):
                        message = "Invalid value - edit is still active."
                    if action == "delete":
                        if self._worksheet_blank_selection():
                            action = "commit"
                            changed = True
                        else:
                            message = "Select a cell to clear its value."
            elif isinstance(user_input, Scene2DLifecycleInput):
                if editor.edit_active:
                    editor.cancel()
                context.acknowledge(event)
                return
        except Exception as exc:  # noqa: BLE001
            context.reject(event, "gpui_worksheet_input_failed", str(exc))
            return
        context.acknowledge(event)
        self._worksheet_message = message
        if action == "commit" or changed:
            self._worksheet_dirty = True
        if action in ("commit", "clear", "move", "range") or changed:
            self._worksheet_dirty = True
        if action == "commit":
            self.state.dirty = True
        if action in ("commit", "clear") or changed:
            self.state.mark_changed()
        self._touch_ui()
        self._publish(context, request_id=event.id)

    def on_action(self, event: Any, context: Any) -> None:
        action = event.action or ""
        payload = dict(getattr(event, "payload", None) or {})
        node_id = str(getattr(event, "node_id", "") or "")
        self._note_active_section(node_id)
        if action == "ui.menu_toggle":
            self.active_menu = payload.get("menu_id") or None
            context.acknowledge(event)
            self._publish(context, request_id=event.id)
            return
        if action == "ui.menu_select":
            item_id = str(payload.get("item_id") or "")
            self.active_menu = None
            context.acknowledge(event)
            if item_id:
                self._dispatch_action(item_id, event)
            self._flush_host_theme(context)
            self._publish(context, request_id=event.id)
            return
        if action == "ui.palette_query":
            context.acknowledge(event)
            if self._palette is not None:
                self._palette.set_query(str(payload.get("value") or ""))
            ops: list[dict[str, Any]] = []
            for sec in SECTION_IDS:
                node = self._palette_results_node(sec)
                ops.append(
                    {"op": "replace", "id": node.props["id"], "node": node.to_spec()}
                )
            self._published_palette_results = self._palette_results_sig()
            self._touch_ui()
            context.patch(ops, request_id=getattr(event, "id", None))
            return
        context.acknowledge(event)
        publish = self._dispatch_action(action, event)
        self._flush_host_theme(context)
        if publish:
            self._publish(context, request_id=event.id)

    def on_tick(self, tick: Any, context: Any) -> None:
        changed = False
        if self._live_feeds and self._poll_live_feeds():
            self._ui_version += 1
            self._worksheet_dirty = True
            self._set_status(self._live_status_text())
            changed = True
        if changed:
            self._publish(context, request_id=None)
        if self._maybe_autosave():
            self._set_status(f"Autosaved {self._autosave_path()}")
            self._publish(context, request_id=None)

    # -- revisioned publication --------------------------------------------
    def _hover_key(self) -> tuple[Any, ...]:
        hover = self._controller.last_hover if self._controller is not None else None
        crosshair = (
            self._controller.last_crosshair if self._controller is not None else None
        )
        return (
            None
            if hover is None
            else (hover.series_id, hover.row, round(hover.x, 6), round(hover.y, 6)),
            None
            if crosshair is None
            else (
                crosshair.panel_index,
                round(crosshair.x, 2),
                round(crosshair.y, 2),
            ),
        )

    def _replace_op(self, node_id: str, node: Any) -> dict[str, Any]:
        return {"op": "replace", "id": node_id, "node": node.to_spec()}

    def _set_text_op(self, node_id: str, text: str) -> dict[str, Any]:
        return {"op": "set", "id": node_id, "property": "text", "value": str(text)}

    def _publish(self, context: Any, *, request_id: str | None = None) -> None:
        from gpui_toolkit import patch_op, replace_op

        ops: list[dict[str, Any]] = []
        force_replace = self._force_scene_replace
        self._force_scene_replace = False

        # 1. Figure scene (incremental patch while dragging).
        old_scene = self._scene
        new_scene = self._build_scene()
        if new_scene is not None:
            if not self._host_has_scene or old_scene is None:
                ops.append(
                    self._replace_op("figure-canvas-host", self._views.canvas_host())
                )
                self._host_has_scene = True
            elif force_replace:
                ops.append(replace_op(new_scene))
            else:
                ops.append(patch_op(old_scene, new_scene))
        elif self._host_has_scene:
            ops.append(
                self._replace_op("figure-canvas-host", self._views.canvas_host())
            )
            self._host_has_scene = False

        # 2. Worksheet: refresh the sheet view when data/structure changed.
        ws_old = self._worksheet_scene
        ws_old_sheet = self._worksheet_scene_sheet
        sheet = self._sync_worksheet_view()
        if sheet is None:
            self._worksheet_dirty = False
            if self._host_has_worksheet_scene:
                ops.append(
                    self._replace_op(
                        "worksheet-canvas-host", self._views.worksheet_canvas_host()
                    )
                )
                self._host_has_worksheet_scene = False
            self._worksheet_scene = None
            self._worksheet_scene_sheet = None
        elif self._worksheet_dirty or self._worksheet_scene is None:
            self._apply_pending_column_selection()
            if self._worksheet_view is not None:
                self._worksheet_view.clamp_scroll()
            new_ws = self._build_worksheet_scene()
            self._worksheet_dirty = False
            if not self._host_has_worksheet_scene or ws_old is None:
                ops.append(
                    self._replace_op(
                        "worksheet-canvas-host", self._views.worksheet_canvas_host()
                    )
                )
                self._host_has_worksheet_scene = True
            elif self._worksheet_scene_force_replace or ws_old_sheet is not sheet:
                ops.append(replace_op(new_ws))
            else:
                ops.append(patch_op(ws_old, new_ws))
            self._worksheet_scene_force_replace = False

        # 3. Status bars (always refresh status text; right info when changed).
        for sec in SECTION_IDS:
            status_id = SECTION_STATUS_ID[sec]
            text = self._status_text_for(sec)
            ops.append(self._set_text_op(status_id, text))
            self._published_status[status_id] = text
            info_id = f"{SECTION_PREFIX[sec]}status-info"
            info = self._status_info_for(sec)
            if self._published_status.get(info_id) != info:
                ops.append(self._set_text_op(info_id, info))
                self._published_status[info_id] = info

        # 4. Worksheet chrome (formula bar, sheet selector, side panel).
        fps = self._fingerprints()
        old_fps = self._published_fps
        if sheet is not None:
            formula = self._worksheet_formula_text()
            if self._published_formula != formula:
                ops.append(self._replace_op("ws-formula", self._views.formula_input()))
                self._published_formula = formula
            if old_fps.get("worksheet_side") != fps["worksheet_side"]:
                ops.append(
                    self._replace_op("worksheet-side", self._views.worksheet_side())
                )
            if old_fps.get("worksheet_bar") != fps["worksheet_bar"]:
                root = self._views.worksheet_root()
                sheet_bar = next(
                    (
                        child
                        for child in (root.children or [])
                        if getattr(child, "props", {}).get("id") == "ws-sheet-bar"
                    ),
                    None,
                )
                if sheet_bar is not None:
                    ops.append(self._replace_op("ws-sheet-bar", sheet_bar))

        # 5. Fingerprinted panels and chrome.
        if old_fps.get("dialog") != fps["dialog"]:
            new_sec = self._dialog_section if self.open_dialog else None
            for sec in SECTION_IDS:
                node = self._views.dialog_slot(sec)
                prefix = SECTION_PREFIX[sec]
                slot_id = "dialog-slot" if sec == "figure" else f"{prefix}dialog-slot"
                if (self.open_dialog and sec == new_sec) or (
                    self._published_dialog_section == sec
                ):
                    ops.append(self._replace_op(slot_id, node))
            self._published_dialog_section = new_sec

        if old_fps.get("inspector") != fps["inspector"]:
            ops.append(
                self._replace_op("inspector-content", self._views.inspector_container())
            )
        if old_fps.get("explorer") != fps["explorer"]:
            ops.append(
                self._replace_op("explorer-content", self._views.explorer_root())
            )
        if old_fps.get("analysis") != fps["analysis"]:
            ops.append(
                self._replace_op("analysis-content", self._views.analysis_root())
            )
        if old_fps.get("console") != fps["console"]:
            ops.append(self._replace_op("console-content", self._views.console_root()))
        if old_fps.get("timeline") != fps["timeline"]:
            ops.append(
                self._replace_op("timeline-content", self._views.timeline_root())
            )
        if old_fps.get("menu") != fps["menu"]:
            for sec in SECTION_IDS:
                ops.append(
                    self._replace_op(SECTION_MENUBAR_ID[sec], self._views.menubar(sec))
                )
                ops.append(
                    self._replace_op(
                        SECTION_MENU_ID[sec], self._views.active_menu_panel(sec)
                    )
                )
        if old_fps.get("toolbar") != fps["toolbar"]:
            for sec in SECTION_IDS:
                ops.append(
                    self._replace_op(SECTION_TOOLBAR_ID[sec], self._views.toolbar(sec))
                )

        # 6. Palette open/close and result updates.
        palette_open = bool(self._palette is not None and self._palette.is_open)
        if palette_open != self._published_palette_open:
            for sec in SECTION_IDS:
                prefix = SECTION_PREFIX[sec]
                container_id = (
                    "palette-content" if sec == "figure" else f"{prefix}palette-content"
                )
                ops.append(
                    self._replace_op(container_id, self._views.palette_container(sec))
                )
            self._published_palette_open = palette_open
            self._published_palette_results = self._palette_results_sig()
        elif palette_open:
            sig = self._palette_results_sig()
            if sig != self._published_palette_results:
                for sec in SECTION_IDS:
                    prefix = SECTION_PREFIX[sec]
                    results_id = (
                        "palette-results"
                        if sec == "figure"
                        else f"{prefix}palette-results"
                    )
                    ops.append(
                        self._replace_op(results_id, self._views.palette_results(sec))
                    )
                self._published_palette_results = sig

        # 7. Keep context tick interval in sync for live feeds.
        if self._sent_tick_interval != self._tick_interval:
            setter = getattr(context, "set_tick_interval", None)
            if callable(setter):
                with contextlib.suppress(Exception):
                    setter(self._tick_interval)
                    self._sent_tick_interval = self._tick_interval

        if ops:
            context.patch(ops, request_id=request_id)
        self._published_fps = fps
        self._last_hover_key = self._hover_key()
        self._last_published_revision = self.state.revision

    # -- shutdown -----------------------------------------------------------
    def on_session_shutdown(self, context: Any) -> None:
        self._save_prefs()
        return None


def build_app(
    *,
    project_path: str | None = None,
    app_theme: str | None = None,
    export_path: str | None = None,
) -> GraphMatrixGPUIApp:
    prefs = load_preferences()
    prefs["recent_projects"] = prune_recent(prefs)
    theme = str(app_theme or prefs.get("theme") or "classic-dark")
    if theme not in APP_CANVAS_THEMES:
        theme = "classic-dark"
    if project_path:
        try:
            state = EditorState.open(project_path)
        except Exception:  # noqa: BLE001 - bad path opens the default sample
            state = EditorState.default()
    else:
        state = EditorState.default()
    state.app_theme = theme
    if project_path and state.project_path:
        remember_recent(prefs, state.project_path)
    return GraphMatrixGPUIApp(
        state=state,
        prefs=prefs,
        app_theme=theme,
        export_path=export_path or "",
    )


def main(argv: list[str] | None = None) -> int:
    import argparse

    args_list = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="graphmatrix-gpui",
        description="GraphMatrix desktop GPUI frontend",
    )
    parser.add_argument(
        "project",
        nargs="?",
        default=os.environ.get("GRAPHMATRIX_GPUI_PROJECT") or None,
        help="optional .rsproj to open",
    )
    parser.add_argument(
        "--theme",
        default=os.environ.get("GRAPHMATRIX_GPUI_THEME") or None,
        help="application theme preset (default: saved preference or classic-dark)",
    )
    parser.add_argument(
        "--export",
        default=os.environ.get("GRAPHMATRIX_GPUI_EXPORT", ""),
        help="default export path",
    )
    parser.add_argument(
        "--dump-ir",
        action="store_true",
        help="print the GPUI IR JSON and exit (headless validation)",
    )
    ns = parser.parse_args(args_list)
    if ns.project:
        os.environ["GRAPHMATRIX_GPUI_PROJECT"] = str(ns.project)
    if ns.theme:
        os.environ["GRAPHMATRIX_GPUI_THEME"] = str(ns.theme)
    if ns.export:
        os.environ["GRAPHMATRIX_GPUI_EXPORT"] = str(ns.export)
    os.environ.setdefault("GPUI_PYTHON", sys.executable)
    app = build_app(
        project_path=ns.project,
        app_theme=ns.theme,
        export_path=ns.export or None,
    )
    if ns.dump_ir or os.environ.get("GPUI_TOOLKIT_DUMP_IR") == "1":
        print(json.dumps(app.to_spec(), indent=2))
        return 0
    app.run()
    return 0


__all__ = [
    "INSPECTOR_WIDTH",
    "SCENE_HEIGHT",
    "SCENE_WIDTH",
    "GraphMatrixGPUIApp",
    "build_app",
    "main",
]
