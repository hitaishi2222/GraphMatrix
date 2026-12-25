"""Precision Instrument design-shell coverage for the GPUI frontend."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("gpui_toolkit")

from gpui_toolkit import Event

from graphmatrix.gpui import design
from graphmatrix.gpui.app import build_app


class FakeContext:
    def __init__(self) -> None:
        self.ops: list[dict[str, Any]] = []
        self.patched: list[list[dict[str, Any]]] = []

    def acknowledge(self, event: Any) -> None:
        pass

    def patch(self, ops: Any, *, request_id: str | None = None) -> None:
        self.ops = list(ops)
        self.patched.append(self.ops)
        json.dumps(self.ops)

    def reject(self, event: Any, code: str, message: str) -> None:
        raise AssertionError((code, message))


def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GRAPHMATRIX_GPUI_PREFS", str(tmp_path / "prefs.json"))
    return build_app()


def _fire(
    app: Any,
    ctx: FakeContext,
    action: str,
    payload: dict[str, Any] | None = None,
    *,
    node: str = "node",
    event_kind: str = "click",
) -> None:
    app.on_action(
        Event("evt", 1, node, event_kind, action, dict(payload or {})),
        ctx,
    )


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _nodes_by_id(spec: Any) -> dict[str, dict[str, Any]]:
    return {
        node["id"]: node
        for node in _walk(spec)
        if isinstance(node.get("kind"), str) and isinstance(node.get("id"), str)
    }


def test_design_tokens_match_precision_instrument_system():
    assert design.token("bg.base", "classic-dark") == "#080B10"
    assert design.token("accent.photon", "classic-dark") == "#46DCC7"
    assert design.token("bg.base", "classic-light") == "#E8EDF3"
    assert design.PAPER["paper"] == "#FCFCF8"
    assert design.PAPER["data.signal"] == "#0C8C93"
    assert design.SIZES["nav"] == 216.0
    assert design.SIZES["inspector"] == 308.0
    assert design.SIZES["inspector_rail"] == 42.0
    assert design.SIZES["figure_width_mm"] == 180.0
    assert design.SIZES["figure_height_mm"] == 120.0
    assert design.WORKSPACE_ORDER == (
        "figure",
        "worksheet",
        "explorer",
        "analysis",
        "console",
        "timeline",
    )
    assert [step for step, _ in design.WORKING_LOOP] == [
        "Explore",
        "Figure",
        "Worksheet",
        "Analyze",
        "Apply",
        "Ship",
    ]


def test_figure_shell_has_graph_tabs_paper_meta_and_annotation_style_controls(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    spec = app.to_spec()
    nodes = _nodes_by_id(spec)
    assert app.miniapp.width == 1440.0
    assert app.miniapp.height == 900.0
    assert "figure-canvas-tabs" in nodes
    assert "figure-graph-tab-0" in nodes and "figure-graph-tab-1" in nodes
    assert nodes["figure-graph-tab-0"].get("selected") is True
    assert nodes["figure-zoom-badge"]["label"] == "100% zoom"
    assert "figure-canvas-hints" in nodes

    # Font/paper preview metadata appears in the figure tab bar.
    figure = app._views.figure_root().to_spec()
    figure_ids = _nodes_by_id(figure)
    assert "figure-paper-meta" in figure_ids
    assert "figure-toolbar" in figure_ids

    # Switching graph tabs changes the active graph.
    _fire(app, ctx, "ui.select_graph_tab:Calibration curve")
    assert app.state.active_graph.name == "Calibration curve"
    assert app._views.figure_root().to_spec() is not None
    _fire(app, ctx, "ui.select_graph_tab:Graph1")
    assert app.state.active_graph.name == "Graph1"

    # Selection inspector exposes annotation bold and leader-line toggles.
    app.state.select("annotation:0")
    inspector = _nodes_by_id(app._views.inspector_node().to_spec())
    assert inspector["annotation-bold"]["kind"] == "toggle"
    assert inspector["annotation-leader"]["kind"] == "toggle"
    _fire(app, ctx, "ui.set_annotation_bold", {"value": True})
    _fire(app, ctx, "ui.set_annotation_leader", {"value": True})
    assert app.state.override("annotation:0")["bold"] is True
    assert app.state.override("annotation:0")["leader"] is True
    assert app._layout.elements["annotation:0"].meta["leader"] is True


def test_text_and_pan_tool_modes_work_on_pointer_events(tmp_path, monkeypatch):
    from gpui_toolkit import Event, Scene2DEvent

    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "ui.tool_text")
    assert app.tool_mode == "text"
    before = len(app.state.active_graph.annotations)
    layout = app._layout
    plot = layout.panels[0].plot_rect
    wire = {
        "id": "pe-text",
        "sequence": 1,
        "node_id": "graph-scene",
        "event": "scene2d.event",
        "payload": {
            "event": {
                "type": "pointer",
                "phase": "down",
                "device": "mouse",
                "contact_id": 1,
                "timestamp_ns": 1,
                "position": {
                    "x": plot.x0 + plot.width * 0.4,
                    "y": plot.y0 + plot.height * 0.6,
                },
                "buttons": ["left"],
                "modifiers": [],
                "hit_id": None,
            }
        },
    }
    pointer = Scene2DEvent.from_event(Event.from_message(wire))
    app.on_scene2d_event(pointer, ctx)
    assert len(app.state.active_graph.annotations) == before + 1
    assert app.state.selection.startswith("annotation:")
    assert app.tool_mode == "select"

    _fire(app, ctx, "ui.tool_pan")
    assert app.tool_mode == "pan"
    assert app._views.figure_root().to_spec() is not None
    _fire(app, ctx, "ui.tool_select")
    assert app.tool_mode == "select"


def test_worksheet_has_context_badges_sheet_tabs_formula_bar_and_summary(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    root = app._views.worksheet_root().to_spec()
    nodes = _nodes_by_id(root)
    assert "ws-context-bar" in nodes
    assert "ws-sheet-tabs" in nodes
    assert "ws-sheet-tab-Book1-Sheet1" in nodes
    assert "ws-sheet-tab-Book1-Peaks" in nodes
    assert "ws-cell-ref" in nodes and "ws-formula" in nodes
    assert "ws-formula-value" in nodes
    side = nodes["worksheet-side"]
    side_ids = _nodes_by_id(side)
    assert "ws-col-badge" in side_ids
    assert "ws-formula-preview" in side_ids
    assert "ws-fill-start" in side_ids
    assert any(node.get("kind") == "metric" for node in _walk(side))
    # Sheet tab switching works.
    _fire(app, ctx, "ui.select_sheet_tab:Book1/Peaks")
    assert app.state.active_sheet == "Book1/Peaks"
    assert app._current_sheet().name == "Peaks"
    _fire(app, ctx, "ui.select_sheet_tab:Book1/Sheet1")
    assert app.state.active_sheet == "Book1/Sheet1"


def test_explorer_filter_object_summary_columns_table_and_recent_projects(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    app.explorer_selected = "sheet:Book1/Sheet1"
    root = app._views.explorer_root().to_spec()
    nodes = _nodes_by_id(root)
    assert "explorer-filter" in nodes
    assert "explorer-columns-table" in nodes
    assert "explorer-tree" in nodes
    table = nodes["explorer-columns-table"]
    assert table["kind"] == "table"
    assert table["headers"][:3] == ["#", "NAME", "ROLE"]
    assert len(table["rows"]) == 3
    # Filtering narrows the tree list and clearing restores it.
    _fire(app, ctx, "ui.explorer_filter", {"value": "Peaks"}, event_kind="change")
    filtered = _nodes_by_id(app._views.explorer_root().to_spec())
    labels = [item["label"] for item in filtered["explorer-tree"]["items"]]
    assert any("Peaks" in label for label in labels)
    assert not any("Sheet1" in label for label in labels)
    _fire(app, ctx, "ui.explorer_filter_clear")
    assert app.explorer_filter == ""
    # Rename dialog opens with the selected object's current name.
    _fire(app, ctx, "ui.explorer_rename_dialog")
    assert app.open_dialog == "rename"
    _fire(app, ctx, "dialog.cancel")
    # Duplicate sheet creates an undoable copy and selects it.
    _fire(app, ctx, "ui.explorer_duplicate")
    assert any(
        sheet.name.startswith("Sheet1_copy")
        for sheet in app.state.project.workbooks[0].sheets
    )
    _fire(app, ctx, "ui.undo")


def test_analysis_workspace_has_grouped_tools_form_and_result_preview(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    root = app._views.analysis_root().to_spec()
    nodes = _nodes_by_id(root)
    assert "analysis-tool-descriptive" in nodes
    assert "analysis-tool-peaks" in nodes
    assert nodes["analysis-tool-peaks"]["selected"] is True
    assert "ana-title" in nodes
    # Run peak analysis directly through the GPUI action.
    _fire(app, ctx, "analysis.run:peaks")
    assert app.analysis_result is not None
    root2 = app._views.analysis_root().to_spec()
    nodes2 = _nodes_by_id(root2)
    assert nodes2["ana-title"]["text"].lower().find("peak") >= 0
    assert "ana-result-table" in nodes2
    assert any(
        node.get("kind") == "scene2d" and node.get("id") == "analysis-preview-scene"
        for node in _walk(root2)
    )
    assert "ana-add-columns" in nodes2 and "ana-plot-curve" in nodes2
    _fire(app, ctx, "ui.analysis_tool:descriptive")
    assert app.analysis_tool == "descriptive"
    assert app.analysis_result is None
    _fire(app, ctx, "ui.analysis_reset")
    assert not any(key.startswith("descriptive:") for key in app._analysis_form_values)


def test_console_session_variables_suggestions_and_history_navigation(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(
        app,
        ctx,
        "ui.console_run",
        {"value": "x = 41\nprint(x + 1)"},
        node="console-input",
        event_kind="commit",
    )
    assert "42" in app.console_runtime.transcript
    assert app.console_runtime.run_count >= 1
    assert app.console_runtime.last_run_ms > 0
    root = app._views.console_root().to_spec()
    nodes = _nodes_by_id(root)
    assert "console-workspace" in nodes
    assert "console-output" in nodes
    assert "con-runtime" in nodes and "con-variables" in nodes
    assert any(entry["label"] == "x" for entry in nodes["con-variables"]["entries"])
    _fire(app, ctx, "ui.set_console_input:api.export_graph(", node="console-input")
    assert app.console_input == "api.export_graph("
    root2 = app._views.console_root().to_spec()
    assert any(
        node.get("kind") == "button"
        and str(node.get("action", "")).startswith("ui.set_console_input:api.export")
        for node in _walk(root2)
    )
    _fire(app, ctx, "ui.set_console_prev")
    assert app.console_input  # history recall populated the field
    _fire(app, ctx, "ui.set_console_next")


def test_timeline_details_versions_copy_and_compare_actions(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    # Build some history and a named version.
    _fire(app, ctx, "ui.add_annotation")
    _fire(app, ctx, "ui.toggle_grid")
    _fire(app, ctx, "view.versions")
    app.dialog_data["version_name"] = "v1.0 · baseline"
    app.dialog_data["version_note"] = "Design baseline"
    _fire(app, ctx, "dialog.secondary")
    _fire(app, ctx, "dialog.cancel")
    assert app.state.project.versions
    target = app.state.commands.timeline[1].id
    _fire(app, ctx, "ui.timeline_goto", {"id": str(target)})
    assert app.state.commands.current_id == target
    root = app._views.timeline_root().to_spec()
    nodes = _nodes_by_id(root)
    assert nodes["timeline-list"]["kind"] == "list"
    assert nodes["timeline-list"]["selected"] == str(target)
    assert "timeline-step-metadata" in nodes
    assert "timeline-create-version" in nodes
    assert "timeline-copy-snippet" in nodes
    assert any(key.startswith("timeline-restore-") for key in nodes)
    _fire(app, ctx, "ui.timeline_copy")
    assert app.copied_snippet
    _fire(app, ctx, "ui.timeline_compare")
    assert app.timeline_compare_id == target
    _fire(app, ctx, "ui.timeline_create_version")
    assert app.open_dialog == "versions"
    _fire(app, ctx, "dialog.cancel")
    _fire(app, ctx, "ui.timeline_select", {"id": str(target)})
    assert app.timeline_selected_id == target


def test_export_dialog_has_preview_format_cards_dimensions_options_and_footer(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "ui.export")
    assert app.open_dialog == "export_graph"
    dialog = app._views.dialog_node(app._dialog_section).to_spec()
    nodes = _nodes_by_id(dialog)
    cards = [
        node
        for node in _walk(dialog)
        if node.get("kind") == "selectable_card"
        and node.get("id", "").startswith("dlg-export_graph-format-")
    ]
    assert {card["title"] for card in cards} == {
        "PDF",
        "SVG",
        "EPS",
        "PNG",
        "TIFF",
        "JPEG",
    }
    assert next(card for card in cards if card["title"] == "PDF")["selected"] is True
    assert "dlg-export_graph-width_mm" in nodes
    assert "dlg-export_graph-height_mm" in nodes
    assert "dlg-export_graph-dpi" in nodes
    assert "dlg-export_graph-preserve_view" in nodes
    assert "dlg-export_graph-transparent" in nodes
    assert "dlg-export_graph-white_background" in nodes
    assert "dlg-export_graph-show_grid" in nodes
    assert "dlg-export_graph-match_aspect" in nodes
    assert "dlg-export_graph-path" in nodes
    _fire(app, ctx, "ui.dialog_format:png")
    assert app.dialog_data["format"] == "png"
    assert str(app.dialog_data["path"]).endswith(".png")
    dialog2 = app._views.dialog_node(app._dialog_section).to_spec()
    png = next(
        node
        for node in _walk(dialog2)
        if node.get("kind") == "selectable_card"
        and node.get("id") == "dlg-export_graph-format-png"
    )
    assert png["selected"] is True
    assert any(
        node.get("kind") == "button" and node.get("label") == "Export PNG"
        for node in _walk(dialog2)
    )
    _fire(app, ctx, "dialog.cancel")


def test_status_bar_autosave_context_and_unsaved_badge(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    app._last_autosave_at = 1_700_000_000.0
    app.state.dirty = True
    bar = app._views.status_bar("figure").to_spec()
    labels = [
        node.get("label", "") for node in _walk(bar) if node.get("kind") == "badge"
    ]
    assert any(label.startswith("Autosaved ") for label in labels)
    assert "Unsaved changes" in labels
    assert app._views.status_bar("figure").to_spec() is not None


def test_session_ready_activates_precision_instrument_host_theme(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    calls: list[tuple[str, str, dict[str, Any]]] = []

    class ThemeContext:
        def command(self, request_id: str, command: str, **arguments: Any) -> None:
            calls.append((request_id, command, arguments))

    context = ThemeContext()
    app.on_session_ready(context)
    assert len(calls) == 1
    request_id, command, arguments = calls[0]
    assert request_id.startswith("graphmatrix-theme-")
    assert command == "themes.community_activate"
    bundle = json.loads(arguments["input"])
    assert bundle["manifest"]["id"] == "precision-dark"
    assert bundle["theme"]["accent"] == {"r": 70, "g": 220, "b": 199, "a": 255}
    assert app.miniapp.initial_theme == "dark"
    # Re-sending ready does not duplicate an unchanged host theme.
    app.on_session_ready(context)
    assert len(calls) == 1

    # Switching to a native host preset drops the community override.
    app._apply_shell_theme_config("midnight")
    app._flush_host_theme(context)
    assert len(calls) == 1
    assert app.miniapp.initial_theme == "midnight"
    assert app.miniapp.with_theme is True

    # Switching back to the light design preset activates the light bundle.
    app._apply_shell_theme_config("light")
    app._flush_host_theme(context)
    assert len(calls) == 2
    assert json.loads(calls[1][2]["input"])["manifest"]["id"] == "precision-light"
    assert app.miniapp.with_theme is False
