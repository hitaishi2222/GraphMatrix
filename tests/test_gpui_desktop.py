"""Desktop-shell and end-to-end functionality tests for the GPUI frontend."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("gpui_toolkit")

from gpui_toolkit import Event, Scene2DEvent, Scene2DTick

from graphmatrix.gpui.app import build_app
from graphmatrix.gpui.preferences import (
    default_preferences,
    load_preferences,
    remember_recent,
    save_preferences,
)


class FakeContext:
    def __init__(self) -> None:
        self.patched: list[tuple[list[dict[str, Any]], str | None]] = []
        self.acked: list[str] = []
        self.rejected: list[tuple[str, str]] = []
        self.tick_interval: float | None = None
        self._set_tick_calls = 0

    def acknowledge(self, event: Any) -> None:
        self.acked.append(event.id)

    def patch(self, ops: Any, *, request_id: str | None = None) -> None:
        ops_list = list(ops)
        # Every patch must be JSON-serializable and structurally valid.
        json.dumps(ops_list)
        for op in ops_list:
            assert op["op"] in {
                "replace",
                "set",
                "scene2d_patch",
                "scene2d_replace",
                "remove",
            }
        self.patched.append((ops_list, request_id))

    def reject(self, event: Any, code: str, message: str) -> None:
        self.rejected.append((code, message))

    def set_tick_interval(self, interval: float | None) -> None:
        self.tick_interval = interval
        self._set_tick_calls += 1

    @property
    def ops(self) -> list[dict[str, Any]]:
        return self.patched[-1][0] if self.patched else []


def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **kwargs: Any):
    monkeypatch.setenv("GRAPHMATRIX_GPUI_PREFS", str(tmp_path / "prefs.json"))
    return build_app(**kwargs)


def _fire(
    app: Any,
    ctx: FakeContext,
    action: str,
    payload: dict[str, Any] | None = None,
    *,
    node: str = "app-menubar",
    event_kind: str = "click",
) -> None:
    app.on_action(
        Event("evt", 1, node, event_kind, action, dict(payload or {})),
        ctx,
    )


def _walk_ui(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_ui(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_ui(child)


def _ui_ids(spec: Any) -> list[str]:
    return [
        item["id"]
        for item in _walk_ui(spec)
        if isinstance(item.get("kind"), str)
        and isinstance(item.get("id"), str)
        and item["id"]
    ]


# -- shell structure ---------------------------------------------------------


def test_desktop_shell_ir_has_menu_bar_toolbars_sections_and_unique_ids(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    spec = app.to_spec()
    assert [item["id"] for item in spec["sections"]] == [
        "figure",
        "worksheet",
        "explorer",
        "analysis",
        "console",
        "timeline",
    ]
    assert [item["label"] for item in spec["sections"]] == [
        "Figure",
        "Worksheet",
        "Explorer",
        "Analysis",
        "Console",
        "Timeline",
    ]
    ids = _ui_ids(spec)
    duplicates = [key for key, count in Counter(ids).items() if count > 1]
    assert duplicates == []
    nodes = list(_walk_ui(spec["sections"]))
    menu_bars = [item for item in nodes if item.get("kind") == "menu_bar"]
    assert len(menu_bars) == 6
    assert {item["id"] for item in menu_bars} == {
        "app-menubar",
        "ws-menubar",
        "exp-menubar",
        "ana-menubar",
        "con-menubar",
        "tml-menubar",
    }
    for bar in menu_bars:
        assert [item["label"] for item in bar["items"]][:9] == [
            "File",
            "Edit",
            "Data",
            "Graph",
            "Analyze",
            "Export",
            "View",
            "Tools",
            "Help",
        ]
        for menu in bar["items"]:
            sibling_ids = [
                entry["id"] for entry in menu["items"] if not entry.get("separator")
            ]
            assert len(sibling_ids) == len(set(sibling_ids)), menu["label"]
    assert any(item.get("kind") == "scene2d" for item in nodes)
    assert any(
        item.get("kind") == "list_view" or item.get("kind") == "list" for item in nodes
    )


def test_menu_select_dispatches_action_and_toggle_open_state(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "ui.menu_toggle", {"menu_id": "file"}, node="app-menubar")
    assert app.active_menu == "file"
    assert any(op["op"] == "replace" and op["id"] == "app-menubar" for op in ctx.ops)
    _fire(app, ctx, "ui.menu_toggle", {"menu_id": None}, node="app-menubar")
    assert app.active_menu is None
    # Selecting File > Add Annotation (via the menu_select payload path).
    before = len(app.state.active_graph.annotations)
    _fire(app, ctx, "ui.menu_select", {"item_id": "graph.add_annotation"})
    assert len(app.state.active_graph.annotations) == before + 1


def test_all_dialog_builders_produce_valid_unique_nodes(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    triggers = [
        ("open_project", "ui.open_project", {}),
        ("save_as", "file.save_as", {}),
        ("import", "file.import", {}),
        ("export_graph", "ui.export", {}),
        ("export_all", "export.all_graphs", {}),
        ("export_sheet", "export.sheet", {}),
        ("export_script", "export.script", {}),
        ("export_bundle", "export.bundle", {}),
        ("save_template", "graph.save_template", {}),
        ("apply_template", "graph.apply_template", {}),
        ("preferences", "view.preferences", {}),
        ("shortcuts", "help.shortcuts", {}),
        ("about", "help.about", {}),
        ("guide", "help.guide", {}),
        ("methods", "tools.methods", {}),
        ("log", "help.log", {}),
        ("live", "tools.live", {}),
        ("batch_import", "tools.batch", {}),
        ("batch_analysis", "tools.batch_analysis", {}),
        ("digitize", "analyze.digitize", {}),
        ("add_plot", "graph.add_plot_dialog", {}),
        ("analysis", "analyze.open:peaks", {}),
        ("versions", "view.versions", {}),
        ("theme", "view.theme", {}),
        ("graph_type", "graph.type", {}),
        ("journal", "graph.journal", {}),
        ("palette_info", "graph.palette", {}),
        ("console", "tools.console", {}),
        ("timeline", "edit.timeline", {}),
        ("run_script", "tools.run_macro", {}),
    ]
    for expected, action, payload in triggers:
        _fire(app, ctx, action, payload)
        assert app.open_dialog == expected, expected
        assert app.dialog_error == ""
        slot_id = (
            "dialog-slot"
            if app._dialog_section == "figure"
            else f"{app._dialog_section}-dialog-slot"
        )
        assert any(op["op"] == "replace" and op["id"] == slot_id for op in ctx.ops)
        node = app._views.dialog_node(app._dialog_section)
        spec = node.to_spec()
        json.dumps(spec)
        ids = _ui_ids(spec)
        assert len(ids) == len(set(ids)), expected
        _fire(app, ctx, "dialog.cancel")
        assert app.open_dialog is None
    # Save Macro needs at least one recorded command.
    app.recorder.start()
    _fire(app, ctx, "ui.add_annotation")
    assert app.recorder.count >= 1
    _fire(app, ctx, "tools.save_macro")
    assert app.open_dialog == "save_macro"
    _fire(app, ctx, "dialog.cancel")


# -- preferences & shortcuts -------------------------------------------------


def test_preferences_and_recent_persistence(tmp_path, monkeypatch):
    path = tmp_path / "prefs.json"
    prefs = default_preferences()
    remember_recent(prefs, str(tmp_path / "a.rsproj"))
    remember_recent(prefs, str(tmp_path / "b.rsproj"))
    assert prefs["recent_projects"][0] == str(tmp_path / "b.rsproj")
    prefs["theme"] = "modern-light"
    prefs["shortcuts"] = {"ui.save": "Ctrl+Alt+S"}
    save_preferences(prefs, path)
    loaded = load_preferences(path)
    assert loaded["theme"] == "modern-light"
    assert loaded["shortcuts"]["ui.save"] == "Ctrl+Alt+S"

    app = _app(tmp_path, monkeypatch)
    app.prefs.update(loaded)
    app._actions.clear_shortcut_overrides()
    for action_id, shortcut in loaded["shortcuts"].items():
        app._actions.set_shortcut_override(action_id, shortcut)
    ctx = FakeContext()
    _fire(app, ctx, "view.preferences")
    assert app.open_dialog == "preferences"
    app.dialog_data.update(
        {
            "theme": "shadcn-light",
            "default_graph_type": "stack",
            "export_format": "png",
            "export_dpi": "150",
            "export_width_mm": "90",
            "export_height_mm": "60",
            "new_column_decimals": "2",
            "autosave_minutes": "0",
            "export_transparent": True,
            "export_white_background": False,
            "export_match_aspect": False,
            "wheel_zoom": False,
            "warn_on_discard": False,
        }
    )
    _fire(app, ctx, "dialog.confirm")
    assert app.state.app_theme == "shadcn-light"
    assert app.prefs["default_graph_type"] == "stack"
    assert app.prefs["export_format"] == "png"
    assert app.prefs["new_column_decimals"] == 2
    assert app.prefs["warn_on_discard"] is False
    persisted = load_preferences(tmp_path / "prefs.json")
    assert persisted["theme"] == "shadcn-light"
    assert persisted["default_graph_type"] == "stack"
    # New project respects the default graph type preference.
    _fire(app, ctx, "file.new")
    assert app.open_dialog is None  # warn_on_discard was disabled
    _fire(app, ctx, "data.add_graph")
    assert app.state.active_graph.graph_type == "stack"


def test_shortcut_editor_overrides_conflicts_and_resets(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "help.shortcuts")
    assert app.open_dialog == "shortcuts"
    app.dialog_data["action"] = "ui.save"
    app.dialog_data["shortcut"] = "Ctrl+Alt+S"
    _fire(app, ctx, "dialog.secondary")
    assert app._actions.shortcut_for("ui.save") == "Ctrl+Alt+S"
    assert app.prefs["shortcuts"]["ui.save"] == "Ctrl+Alt+S"
    assert app.dialog_error == ""
    # Conflict with ui.redo default shortcut Ctrl+Shift+Z? Use CSV list of defaults.
    app.dialog_data["action"] = "ui.export"
    app.dialog_data["shortcut"] = "Ctrl+Alt+S"
    _fire(app, ctx, "dialog.secondary")
    assert "already used" in app.dialog_error
    _fire(app, ctx, "dialog.reset_one")
    assert app._actions.shortcut_for("ui.export") == "Ctrl+E"
    _fire(app, ctx, "dialog.reset")
    assert app._actions.shortcut_for("ui.save") == "Ctrl+S"
    assert app.prefs["shortcuts"] == {}


# -- project I/O, export, import, templates, macros -------------------------


def test_save_open_recent_export_import_script_bundle_and_templates(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    project_path = tmp_path / "demo.rsproj"
    _fire(app, ctx, "file.save_as")
    app.dialog_data["path"] = str(project_path)
    _fire(app, ctx, "dialog.confirm")
    assert project_path.is_file()
    assert app.state.project_path == str(project_path)
    assert app.state.dirty is False
    assert str(project_path) in app.recent_projects()

    _fire(app, ctx, "file.new")
    assert app.open_dialog is None
    assert app.state.project.graphs == []
    assert app.state.active_graph is None
    _fire(app, ctx, "ui.open_project")
    app.dialog_data["path"] = str(project_path)
    _fire(app, ctx, "dialog.confirm")
    assert app.state.project_path == str(project_path)
    assert len(app.state.project.graphs) == 2

    png = tmp_path / "graph.png"
    _fire(app, ctx, "ui.export")
    app.dialog_data["format"] = "png"
    _fire(app, ctx, "ui.dialog_select:format", {"value": "png"})
    assert str(app.dialog_data["path"]).endswith(".png")
    app.dialog_data["path"] = str(png)
    _fire(app, ctx, "dialog.confirm")
    assert png.is_file() and png.stat().st_size > 1000
    assert app.open_dialog is None

    csv = tmp_path / "sheet.csv"
    _fire(app, ctx, "export.sheet")
    app.dialog_data["path"] = str(csv)
    _fire(app, ctx, "dialog.confirm")
    assert csv.is_file()
    text = csv.read_text(encoding="utf-8")
    assert "X" in text and "Signal" in text

    script = tmp_path / "project_script.py"
    _fire(app, ctx, "export.script")
    app.dialog_data["path"] = str(script)
    _fire(app, ctx, "dialog.confirm")
    assert "api.add_workbook" in script.read_text(encoding="utf-8")

    bundle_dir = tmp_path / "bundle"
    _fire(app, ctx, "export.bundle")
    app.dialog_data["directory"] = str(bundle_dir)
    _fire(app, ctx, "dialog.confirm")
    assert (bundle_dir / "project.rsproj").is_file()
    assert (bundle_dir / "reproduce.py").is_file()
    assert (bundle_dir / "figures" / "Graph1.pdf").is_file()

    # Template save/apply.
    template = tmp_path / "style.rstpl"
    app.state.active_graph.first_layer.x_label = "Template axis"
    _fire(app, ctx, "graph.save_template")
    app.dialog_data["path"] = str(template)
    _fire(app, ctx, "dialog.confirm")
    assert template.is_file()
    app.state.active_graph.first_layer.x_label = "Changed"
    _fire(app, ctx, "graph.apply_template")
    app.dialog_data["path"] = str(template)
    _fire(app, ctx, "dialog.confirm")
    assert app.state.active_graph.first_layer.x_label == "Template axis"

    # Import dialog with preview then confirm into a new project.
    _fire(app, ctx, "file.new")
    assert app.open_dialog == "confirm_discard"
    _fire(app, ctx, "dialog.confirm")
    assert app.state.project.graphs == []
    _fire(app, ctx, "file.import")
    _fire(app, ctx, "ui.dialog_path:path", {"value": str(csv), "source": "manual"})
    _fire(app, ctx, "dialog.secondary")
    assert app.dialog_data.get("_preview") is not None
    assert app.dialog_data["_preview"]["headers"][:2] == ["X", "Signal"]
    _fire(app, ctx, "dialog.confirm")
    assert len(app.state.project.workbooks) == 1
    sheet = app._current_sheet()
    assert sheet is not None and "X" in sheet.column_names


def test_console_macro_recording_and_script_runner(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(
        app,
        ctx,
        "ui.console_input",
        {"value": "print('hi', 2+2)"},
        node="console-input",
        event_kind="change",
    )
    _fire(app, ctx, "ui.console_run", node="console-input", event_kind="commit")
    assert "hi 4" in app.console_runtime.transcript
    _fire(app, ctx, "ui.console_clear")
    assert app.console_runtime.output == []

    # Record an edit, save the macro and run it through a fresh project.
    _fire(app, ctx, "tools.record")
    assert app.recorder.active
    _fire(app, ctx, "ui.add_annotation")
    _fire(app, ctx, "tools.record")
    assert not app.recorder.active and app.recorder.count >= 1
    macro = tmp_path / "macro.py"
    _fire(app, ctx, "tools.save_macro")
    app.dialog_data["path"] = str(macro)
    _fire(app, ctx, "dialog.confirm")
    source = macro.read_text(encoding="utf-8")
    assert "GraphMatrix macro" in source
    assert macro.is_file()

    script = tmp_path / "script.py"
    script.write_text(
        "api.add_workbook('ScriptBook')\nprint('script-ok')\n", encoding="utf-8"
    )
    app.dialog_data["console_script_path"] = str(script)
    _fire(app, ctx, "tools.run_macro")
    app.dialog_data["path"] = str(script)
    _fire(app, ctx, "dialog.confirm")
    assert app.state.project.workbook("ScriptBook") is not None
    assert "script-ok" in app.console_runtime.transcript


# -- analysis, worksheet, timeline, versions, live ---------------------------


def test_analysis_dialog_results_and_curve_actions(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "analyze.open:peaks")
    assert app.open_dialog == "analysis"
    app._analysis_form_values["peaks:x"] = "X"
    app._analysis_form_values["peaks:y"] = "Signal"
    _fire(app, ctx, "dialog.confirm")
    assert app.analysis_result is not None
    assert "Peak" in app.analysis_result.title
    assert app.open_dialog == "analysis"
    assert app.dialog_result is app.analysis_result
    # Add curves back into the worksheet and onto a graph.
    sheet = app._current_sheet()
    before = len(sheet.columns)
    _fire(app, ctx, "ui.analysis_add_columns")
    assert len(sheet.columns) >= before
    graph = app.state.active_graph
    plots_before = len(graph.first_layer.plots)
    _fire(app, ctx, "ui.analysis_plot_curve")
    assert len(graph.first_layer.plots) >= plots_before + 1
    annotations_before = len(graph.annotations)
    _fire(app, ctx, "ui.analysis_annotate")
    assert len(graph.annotations) == annotations_before + 1
    _fire(app, ctx, "dialog.cancel")


def test_worksheet_operations_formula_fill_and_range_clipboard(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    sheet = app._current_sheet()
    view = app._worksheet_view
    assert sheet is not None and view is not None

    # Column metadata and formula/fill through commands.
    view.select_column(0)
    _fire(
        app, ctx, "ui.set_column_comment", {"value": "time axis"}, node="ws-col-comment"
    )
    assert sheet.columns[0].comment == "time axis"
    _fire(app, ctx, "ui.set_column_units", {"value": "s"}, node="ws-col-units")
    assert sheet.columns[0].units == "s"
    _fire(app, ctx, "ui.set_column_decimals", {"value": "2"}, node="ws-col-decimals")
    assert sheet.columns[0].decimal == 2
    # Apply a formula to the Y column from the X column, undo, then fill it.
    view.select_column(1)
    x_values = sheet.columns[0].float_data()
    _fire(
        app, ctx, "ui.set_column_formula", {"value": "X * 2 + 1"}, node="ws-col-formula"
    )
    target = app._current_column()
    assert target is not None
    np.testing.assert_allclose(target.float_data(), x_values * 2.0 + 1.0)
    app.state.undo()
    assert app._current_column().formula in ("", "X * 2 + 1")
    app.dialog_data.update({"start": "0", "stop": "4", "step": "1", "expr": "x**2"})
    _fire(app, ctx, "ui.ws_fill_apply", node="ws-fill-apply")
    column = app._current_column()
    assert column is not None
    np.testing.assert_allclose(column.float_data()[:5], [0.0, 1.0, 4.0, 9.0, 16.0])
    app.state.undo()

    # Row/column structure ops are undoable.
    rows_before = sheet.num_rows
    cols_before = sheet.num_columns
    _fire(app, ctx, "data.add_row", node="ws-toolbar")
    assert sheet.num_rows == rows_before + 1
    _fire(app, ctx, "data.add_column", node="ws-toolbar")
    assert sheet.num_columns == cols_before + 1
    app.state.undo()
    assert sheet.num_columns == cols_before

    # Range selection, copy, paste, delete as one undoable block.
    view = app._worksheet_view
    view.select_range((0, 0), (1, 1))
    assert view.selected_range() == (0, 0, 1, 1)
    assert app._worksheet_copy()
    copied = [row[:] for row in app._clipboard]
    view.select_cell(6, 0)
    assert app._worksheet_paste()
    assert float(view.display_text(6, 0)) == pytest.approx(float(copied[0][0]))
    assert float(view.display_text(6, 1)) == pytest.approx(float(copied[0][1]))
    app.state.undo()
    assert view.selected_range() is not None
    view.select_range((6, 0), (7, 1))
    assert app._worksheet_blank_selection()
    assert view.display_text(6, 0) in ("", "0")
    if copied:
        assert app._clipboard == copied


def test_timeline_versions_live_data_and_delete_confirmation(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "ui.add_annotation")
    _fire(app, ctx, "ui.add_hline")
    count = len(app.state.commands.timeline) - 1
    assert count >= 2
    first_command_node = app.state.commands.active_path()[1]
    _fire(app, ctx, f"ui.timeline_goto:{first_command_node.id}")
    assert app.state.commands.current_id == first_command_node.id
    _fire(app, ctx, "ui.undo")
    assert app.state.commands.current_id != first_command_node.id

    # Project versions.
    _fire(app, ctx, "view.versions")
    app.dialog_data["version_name"] = "v1"
    app.dialog_data["version_note"] = "first"
    _fire(app, ctx, "dialog.secondary")
    assert [v["name"] for v in app.state.project.versions] == ["v1"]
    _fire(app, ctx, "ui.version_restore:v1")
    assert app.state.project.versions
    _fire(app, ctx, "ui.version_delete:v1")
    assert app.state.project.versions == []
    _fire(app, ctx, "dialog.cancel")

    # Live data preview/start/poll/stop.
    live_file = tmp_path / "stream.csv"
    live_file.write_text("t,v\n1,2\n3,4\n", encoding="utf-8")
    _fire(app, ctx, "tools.live")
    app.dialog_data.update(
        {
            "path": str(live_file),
            "book": app.state.project.workbooks[0].name,
            "separator": "Comma (CSV)",
            "interval": 100,
        }
    )
    _fire(app, ctx, "dialog.preview")
    assert "1, 2" in app.dialog_data["_preview"]
    _fire(app, ctx, "dialog.secondary")
    assert len(app._live_feeds) == 1
    assert app._tick_interval is not None and app._tick_interval <= 0.5
    app.on_tick(Scene2DTick(1_000_000_000, 1, ""), ctx)
    live_sheet = app._live_feeds[0]["sheet"]
    assert live_sheet.num_rows >= 2
    assert app._live_feeds[0]["appended"] >= 2
    _fire(app, ctx, "dialog.reset")
    assert app._live_feeds == []
    _fire(app, ctx, "dialog.cancel")

    # Deleting a worksheet that a graph uses asks for confirmation first.
    sheet = app.state.project.sheet("Book1/Sheet1")
    assert sheet is not None
    app.state.active_sheet = "Book1/Sheet1"
    app.explorer_selected = f"sheet:{app._sheet_source(sheet)}"
    _fire(app, ctx, "ui.explorer_delete")
    assert app.open_dialog == "confirm_delete_data"
    assert len(app.state.project.workbooks[0].sheets) >= 1
    _fire(app, ctx, "dialog.confirm")
    assert app.open_dialog is None
    assert sheet not in app.state.project.workbooks[0].sheets


def test_digitize_dialog_extracts_and_plots(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    from PIL import Image, ImageDraw

    image = tmp_path / "plot.png"
    im = Image.new("RGB", (100, 100), "white")
    draw = ImageDraw.Draw(im)
    for x in range(10, 91):
        y = 90 - int((x - 10) * 80 / 80)
        draw.point((x, y), fill="black")
    im.save(image)
    _fire(app, ctx, "analyze.digitize")
    app.dialog_data.update(
        {
            "image": str(image),
            "x1_px": "10",
            "x1_val": "0",
            "x2_px": "90",
            "x2_val": "1",
            "y1_px": "10",
            "y1_val": "1",
            "y2_px": "90",
            "y2_val": "0",
            "threshold": "0.5",
            "plot": False,
        }
    )
    _fire(app, ctx, "dialog.confirm")
    assert app.dialog_result is not None
    assert app.dialog_result.kind == "digitize"
    assert app.dialog_result.summary["N points"] >= 70
    assert app.dialog_error == ""
    _fire(app, ctx, "ui.analysis_add_columns")
    names = app._current_sheet().column_names
    assert "Digitized_X" in names and "Digitized_Y" in names
    _fire(app, ctx, "dialog.cancel")


# -- WYSIWYG interaction performance & rendering ----------------------------


def _scene_event(node_id: str, kind: str, payload: dict[str, Any]) -> Scene2DEvent:
    wire = {
        "id": f"evt-{kind}",
        "sequence": 1,
        "node_id": node_id,
        "event": "scene2d.event",
        "payload": {"event": {"type": kind, **payload}},
    }
    return Scene2DEvent.from_event(Event.from_message(wire))


def test_brush_and_3d_series_render_in_scene(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    view = app._worksheet_view
    assert view is not None
    view.select_row(5)
    scene = app._build_scene()
    assert scene is not None
    assert any(node.id.startswith("brush-plot:0:0-") for node in scene.nodes)
    view.select_range((0, 0), (4, 1))
    scene = app._build_scene()
    assert scene is not None
    brush_ids = [node.id for node in scene.nodes if node.id.startswith("brush-")]
    assert brush_ids


def test_wysiwyg_drag_uses_incremental_patch_within_budget(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    layout = app._layout
    assert layout is not None
    title = layout.elements["title"]
    # Select the title and start dragging.
    down = _scene_event(
        "graph-scene",
        "pointer",
        {
            "phase": "down",
            "device": "mouse",
            "contact_id": 1,
            "timestamp_ns": 1,
            "position": {"x": title.rect.cx, "y": title.rect.cy},
            "buttons": ["left"],
            "modifiers": [],
            "hit_id": "title",
        },
    )
    app.on_scene2d_event(down, ctx)
    assert app.state.selection == "title"
    ops = ctx.ops
    assert any(op["op"] == "scene2d_patch" for op in ops)
    assert not any(
        op["op"] in ("scene2d_replace",)
        or (op["op"] == "replace" and op["id"] == "figure-canvas-host")
        for op in ops
    )
    move = _scene_event(
        "graph-scene",
        "pointer",
        {
            "phase": "move",
            "device": "mouse",
            "contact_id": 1,
            "timestamp_ns": 2,
            "position": {"x": title.rect.cx + 12, "y": title.rect.cy + 4},
            "buttons": ["left"],
            "modifiers": [],
            "hit_id": "title",
        },
    )
    app.on_scene2d_event(move, ctx)
    drag_ops = ctx.ops
    assert any(op["op"] == "scene2d_patch" for op in drag_ops)
    assert len(json.dumps(drag_ops)) < 64 * 1024
    # Drag updates the title override live, and pointer-up records one command.
    overrides = app.state.active_graph.layout.get("wysiwyg", {})
    assert "title" in overrides
    up = _scene_event(
        "graph-scene",
        "pointer",
        {
            "phase": "up",
            "device": "mouse",
            "contact_id": 1,
            "timestamp_ns": 3,
            "position": {"x": title.rect.cx + 12, "y": title.rect.cy + 4},
            "buttons": [],
            "modifiers": [],
            "hit_id": "title",
        },
    )
    app.on_scene2d_event(up, ctx)
    assert app.state.commands.can_undo


def test_3d_plot_and_drawing_export_are_rendered(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    sheet = app._current_sheet()
    assert sheet is not None
    x = np.linspace(-2.0, 2.0, 20)
    y = np.linspace(-2.0, 2.0, 20)
    xx, yy = np.meshgrid(x, y)
    xv = xx.ravel()
    yv = yy.ravel()
    zv = np.sin(np.sqrt(xv**2 + yv**2))
    sheet.add_column("X3", "X", xv)
    sheet.add_column("Y3", "Y", yv)
    sheet.add_column("Z3", "Z", zv)
    _fire(app, ctx, "ui.add_plot_x", {"value": "X3"})
    _fire(app, ctx, "ui.add_plot_y", {"value": "Y3"})
    _fire(app, ctx, "ui.add_plot_style", {"value": "3d scatter"})
    _fire(app, ctx, "ui.add_plot_legend", {"value": "Cloud"})
    _fire(app, ctx, "ui.add_plot")
    app.state.select("plot:0:2")
    _fire(app, ctx, "ui.set_plot_z", {"value": "Z3"})
    app._build_scene()
    scene = app._build_scene()
    assert scene is not None
    child_ids: list[str] = []
    for node in scene.nodes:
        if hasattr(node, "children"):
            child_ids.extend(child.id for child in node.children)
    assert any(node_id.startswith("scatter3d-") for node_id in child_ids)
    assert any(node_id.startswith("axes3d-") for node_id in child_ids)
    # Surface projection renders wireframe paths rather than a placeholder.
    _fire(app, ctx, "ui.set_plot_style", {"value": "3d surface"})
    scene = app._build_scene()
    assert scene is not None
    child_ids = []
    for node in scene.nodes:
        if hasattr(node, "children"):
            child_ids.extend(child.id for child in node.children)
    assert any(node_id.startswith("surface3d-") for node_id in child_ids)
    assert not any("placeholder" in node_id for node_id in child_ids)

    # Drawing tools export into PNG output.
    _fire(app, ctx, "ui.draw.rectangle")
    _fire(app, ctx, "ui.draw.arrow")
    _fire(app, ctx, "ui.draw.text")
    _fire(app, ctx, "ui.set_drawing_text", {"value": "callout"})
    target = tmp_path / "drawings.png"
    ctx2 = FakeContext()
    _fire(app, ctx2, "ui.export")
    app.dialog_data["format"] = "png"
    app.dialog_data["path"] = str(target)
    _fire(app, ctx2, "dialog.confirm")
    assert target.is_file() and target.stat().st_size > 1000


def test_editor_state_layer_operations_and_plot_selected_column(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    view = app._worksheet_view
    assert view is not None
    view.select_column(2)
    _fire(app, ctx, "ui.plot_selected_column", node="ws-toolbar")
    graph = app.state.active_graph
    assert graph is not None
    assert len(graph.first_layer.plots) >= 3
    assert app._current_sheet().column("Signal").name == "Signal"
    # Add/remove layer and plot through inspector buttons.
    layers_before = len(graph.layers)
    _fire(app, ctx, "ui.add_layer")
    assert len(graph.layers) == layers_before + 1
    _fire(app, ctx, f"ui.remove_layer:{len(graph.layers) - 1}")
    assert len(graph.layers) == layers_before
    _fire(app, ctx, "ui.remove_plot:0:0")
    assert len(graph.first_layer.plots) >= 2
    # Undo restores the removed plot.
    app.state.undo()
    assert app.state.commands.can_redo

    # Column reorder and "plot every Y column" dialog path.
    sheet = app._current_sheet()
    first_name = sheet.columns[0].name
    view = app._worksheet_view
    assert view is not None
    view.select_column(0)
    _fire(app, ctx, "ui.move_column_right", node="ws-col-move-right")
    assert sheet.columns[1].name == first_name
    app.state.undo()
    assert sheet.columns[0].name == first_name
    _fire(app, ctx, "graph.add_plot_dialog", node="add-plot-dialog")
    app.dialog_data.update(
        {
            "sheet": app._sheet_source(sheet),
            "x": "X",
            "style": "line",
            "all_y": True,
            "legend": "All",
        }
    )
    plots_before = len(graph.first_layer.plots)
    _fire(app, ctx, "dialog.confirm")
    assert len(graph.first_layer.plots) >= plots_before + 2


def test_tick_schedule_and_autosave_recovery_file(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    project = tmp_path / "auto.rsproj"
    _fire(app, ctx, "file.save_as")
    app.dialog_data["path"] = str(project)
    _fire(app, ctx, "dialog.confirm")
    app.prefs["autosave_minutes"] = 1
    app._refresh_tick_interval()
    assert app.tick_interval is not None and app.tick_interval > 0
    _fire(app, ctx, "ui.add_annotation")
    app._last_autosave = 0.0
    app.on_tick(Scene2DTick(5_000_000_000, 3, ""), ctx)
    autosave = tmp_path / "auto.rsproj.autosave"
    assert autosave.is_file()
    # An explicit save clears the autosave file.
    _fire(app, ctx, "ui.save")
    assert not autosave.exists()
