"""UI compatibility and polish coverage for the GPUI desktop shell."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("gpui_toolkit")

from gpui_toolkit import Event

from graphmatrix.gpui.app import build_app
from graphmatrix.gpui.preferences import (
    SHELL_THEMES,
    load_preferences,
    normalise_shell_theme,
)
from graphmatrix.gpui.views import INSPECTOR_DEFAULT_EXPANDED, INSPECTOR_WIDTH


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
        pass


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


def _ids(spec: Any) -> list[str]:
    return [
        item["id"]
        for item in _walk(spec)
        if isinstance(item.get("kind"), str)
        and isinstance(item.get("id"), str)
        and item["id"]
    ]


def _action_strings(spec: Any) -> list[str]:
    keys = (
        "action",
        "commit_action",
        "toggle_action",
        "select_action",
        "confirm_action",
        "close_action",
    )
    return [
        item[key]
        for item in _walk(spec)
        for key in keys
        if isinstance(item.get(key), str) and item[key]
    ]


_DIALOG_TRIGGERS = (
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
)


def _all_specs(app: Any) -> list[tuple[str, dict[str, Any]]]:
    specs = [("root", app.to_spec())]
    ctx = FakeContext()
    for name, action, payload in _DIALOG_TRIGGERS:
        _fire(app, ctx, action, payload)
        assert app.open_dialog == name
        specs.append(
            (
                f"dialog:{name}",
                app._views.dialog_node(app._dialog_section).to_spec(),
            )
        )
        _fire(app, ctx, "dialog.cancel")
    for name in ("rename", "formula", "fill_column", "save_macro", "error"):
        app._open_dialog(name)
        specs.append(
            (f"dialog:{name}", app._views.dialog_node(app._dialog_section).to_spec())
        )
        app._close_dialog()
    return specs


def test_every_ui_spec_is_host_compatible_and_has_unique_ids(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    known_kinds = {
        "accordion",
        "alert",
        "badge",
        "button",
        "card",
        "checkbox",
        "code",
        "color_picker",
        "confirm_dialog",
        "dialog",
        "divider",
        "empty_state",
        "grid",
        "heading",
        "hstack",
        "list",
        "markdown",
        "menu_bar",
        "metadata_list",
        "metric",
        "number_input",
        "path_input",
        "scene2d",
        "section_header",
        "select",
        "selectable_card",
        "spinner",
        "table",
        "text",
        "text_input",
        "toggle",
        "tooltip",
        "vstack",
        "wrap",
    }
    for label, spec in _all_specs(app):
        json.dumps(spec)
        ids = _ids(spec)
        assert len(ids) == len(set(ids)), (label, Counter(ids).most_common(3))
        for node in _walk(spec):
            kind = node.get("kind")
            if not isinstance(kind, str):
                continue
            assert kind in known_kinds, (label, kind)
            if kind == "button":
                assert node.get("label", "").strip()
                if node.get("action"):
                    assert node.get("id"), (label, node)
            elif kind == "number_input":
                minimum = node.get("min")
                maximum = node.get("max")
                if minimum is not None and maximum is not None:
                    assert minimum <= maximum, (label, node.get("id"))
                step = node.get("step")
                if step is not None:
                    assert step > 0, (label, node.get("id"))
            elif kind == "color_picker":
                value = str(node.get("value", ""))
                body = value[1:] if value.startswith("#") else value
                assert len(body) in (6, 8), (label, value)
                assert all(ch in "0123456789abcdefABCDEF" for ch in body)
            elif kind == "select":
                assert node.get("options"), (label, node.get("id"))
                values = [str(option.get("value")) for option in node["options"]]
                assert str(node.get("value")) in values, (label, node.get("id"))
            elif kind in {"selectable_card", "empty_state"}:
                assert str(node.get("title", "")).strip()
            elif kind == "dialog":
                assert node.get("size") in {"sm", "md", "lg", "xl", "full"}
            elif kind == "accordion":
                item_ids = [item.get("id") for item in node.get("items", [])]
                assert len(item_ids) == len(set(item_ids))
                assert set(node.get("expanded", [])) <= set(item_ids)
            elif kind == "list":
                assert node.get("items")
            elif kind == "tooltip":
                assert str(node.get("content", "")).strip()


def test_actions_in_ui_are_registered_or_handled(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    registry = app._actions
    app_source = Path("src/graphmatrix/gpui/app.py").read_text(encoding="utf-8")
    handled_prefixes = (
        "select:",
        "theme:",
        "dialog.",
        "ui.dialog_",
        "ui.draw.",
        "ui.select_",
        "ui.remove_",
        "ui.version_",
        "ui.timeline_goto",
        "ui.analysis_",
        "ui.set_",
        "ui.ws_",
        "ui.add_plot",
        "ui.explorer_",
        "ui.edit_color:",
        "file.open_recent:",
        "graph.type:",
        "graph.journal:",
        "graph.plot_theme:",
        "view.theme:",
        "analyze.open:",
        "analysis.run:",
    )
    for label, spec in _all_specs(app):
        for action in _action_strings(spec):
            if registry.get(action) is not None:
                continue
            if action.startswith(handled_prefixes):
                continue
            assert f'"{action}"' in app_source or f"'{action}'" in app_source, (
                label,
                action,
            )


def test_modern_ui_components_are_used_across_shell(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    spec = app.to_spec()
    kinds = {
        node.get("kind") for node in _walk(spec) if isinstance(node.get("kind"), str)
    }
    assert {
        "accordion",
        "badge",
        "empty_state",
        "metric",
        "number_input",
        "section_header",
        "select",
        "toggle",
        "tooltip",
    } <= kinds
    # Toolbar controls are self-describing through native tooltips.
    tooltips = [node for node in _walk(spec) if node.get("kind") == "tooltip"]
    assert len(tooltips) >= 20
    # Numeric figure fields are native number inputs and colours use the picker.
    by_id = {
        node["id"]: node
        for node in _walk(spec)
        if isinstance(node.get("kind"), str) and isinstance(node.get("id"), str)
    }
    assert by_id["figure-title-size"]["kind"] == "number_input"
    assert by_id["figure-title-color"]["kind"] == "text_input"
    assert by_id["figure-title-color-pick"]["action"] == "ui.edit_color:title"
    assert by_id["figure-legend"]["kind"] == "toggle"
    inspector = next(
        node for node in _walk(spec) if node.get("id") == "inspector-accordion"
    )
    assert inspector["kind"] == "accordion"
    assert inspector["multiple"] is True
    assert set(inspector["expanded"]) == set(INSPECTOR_DEFAULT_EXPANDED)

    # Dialogs use selectable cards, toggles, number inputs and colour pickers.
    ctx = FakeContext()
    _fire(app, ctx, "graph.type")
    graph_dialog = app._views.dialog_node(app._dialog_section).to_spec()
    assert any(node.get("kind") == "selectable_card" for node in _walk(graph_dialog))
    _fire(app, ctx, "dialog.cancel")
    _fire(app, ctx, "ui.edit_color:title")
    assert app.open_dialog == "color"
    color_dialog = app._views.dialog_node(app._dialog_section).to_spec()
    assert any(node.get("kind") == "color_picker" for node in _walk(color_dialog))
    _fire(app, ctx, "ui.color_dialog_value", {"value": "#336699"})
    _fire(app, ctx, "dialog.confirm")
    assert app.state.active_graph.title_color == "#336699"
    _fire(app, ctx, "view.preferences")
    prefs_dialog = app._views.dialog_node(app._dialog_section).to_spec()
    nodes = list(_walk(prefs_dialog))
    assert any(node.get("kind") == "toggle" for node in nodes)
    assert any(node.get("kind") == "number_input" for node in nodes)
    shell = next(
        node for node in nodes if node.get("id") == "dlg-preferences-shell_theme"
    )
    assert shell["action"] == "theme:ui.shell_theme"
    assert {
        value for value, _label in [(o["value"], o["label"]) for o in shell["options"]]
    } == {theme_id for theme_id, _label in SHELL_THEMES}
    _fire(app, ctx, "dialog.cancel")


def test_shell_theme_preview_apply_and_persistence(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    assert app.miniapp.initial_theme == "dark"
    _fire(app, ctx, "view.preferences")
    _fire(app, ctx, "theme:ui.shell_theme", {"value": "midnight"})
    assert app.dialog_data["shell_theme"] == "midnight"
    assert app.open_dialog == "preferences"
    _fire(app, ctx, "dialog.confirm")
    assert app.open_dialog is None
    assert app.prefs["shell_theme"] == "midnight"
    assert app.miniapp.initial_theme == "midnight"
    persisted = load_preferences(tmp_path / "prefs.json")
    assert persisted["shell_theme"] == "midnight"
    # Unknown saved values fall back safely to the default host theme.
    assert normalise_shell_theme("not-a-theme") == "dark"
    persisted["shell_theme"] = "bogus"
    (tmp_path / "prefs.json").write_text(json.dumps(persisted), encoding="utf-8")
    assert load_preferences(tmp_path / "prefs.json")["shell_theme"] == "dark"


def test_inspector_accordion_graph_type_and_timeline_actions(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(
        app,
        ctx,
        "ui.inspector_accordion",
        {"item_id": "objects", "expanded": True},
        event_kind="change",
    )
    assert "objects" in app._inspector_expanded
    _fire(
        app,
        ctx,
        "ui.inspector_accordion",
        {"item_id": "objects", "expanded": False},
        event_kind="change",
    )
    assert "objects" not in app._inspector_expanded
    assert any(
        op["op"] == "replace" and op["id"] == "inspector-content" for op in ctx.ops
    )
    # Selecting a selectable graph-type card in the dialog applies and re-renders.
    _fire(app, ctx, "graph.type")
    _fire(app, ctx, "ui.set_graph_type:grid")
    assert app.state.active_graph.graph_type == "grid"
    assert app.open_dialog == "graph_type"
    updated = app._views.dialog_node(app._dialog_section).to_spec()
    card = next(
        node
        for node in _walk(updated)
        if node.get("kind") == "selectable_card"
        and node.get("title") == "Grid (multi-panel)"
    )
    assert card["selected"] is True
    _fire(app, ctx, "dialog.cancel")
    # The timeline list view jumps using the semantic payload id.
    target = app.state.commands.timeline[1].id
    _fire(app, ctx, "ui.timeline_goto", {"id": str(target)})
    assert app.state.commands.current_id == target
    timeline = app._views.timeline_root().to_spec()
    list_node = next(
        node for node in _walk(timeline) if node.get("id") == "timeline-list"
    )
    assert list_node["kind"] == "list"
    assert list_node["selected"] == str(target)


def test_color_picker_number_and_plot_color_reset_actions(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    graph = app.state.active_graph
    _fire(
        app, ctx, "ui.set_graph_title_color", {"value": "#ff8800"}, event_kind="change"
    )
    assert graph.title_color == "#ff8800"
    _fire(app, ctx, "ui.set_graph_title_size", {"value": 18}, event_kind="change")
    assert graph.title_font_size == 18.0
    app.state.select("plot:0:0")
    _fire(app, ctx, "ui.set_plot_color", {"value": "#123456"}, event_kind="change")
    assert graph.first_layer.plots[0].color == "#123456"
    # Clicking the Auto palette button sends an empty value, restoring theming.
    _fire(app, ctx, "ui.set_plot_color", {}, node="plot-color-reset")
    assert graph.first_layer.plots[0].color == ""
    _fire(app, ctx, "ui.set_x_min", {"value": "2.5"}, event_kind="commit")
    assert graph.first_layer.x_min == 2.5
    _fire(app, ctx, "ui.set_x_min", {"value": ""}, event_kind="commit")
    assert graph.first_layer.x_min is None
    inspector = app._views.inspector_node().to_spec()
    inspector_nodes = list(_walk(inspector))
    assert any(
        node.get("kind") == "text_input" and node.get("id") == "plot-color"
        for node in inspector_nodes
    )
    _fire(app, ctx, "ui.edit_color:plot", node="plot-color-pick")
    assert app.open_dialog == "color"
    dialog = app._views.dialog_node(app._dialog_section).to_spec()
    assert any(
        node.get("kind") == "color_picker" and node.get("id") == "dlg-color-picker"
        for node in _walk(dialog)
    )
    _fire(app, ctx, "ui.color_dialog_value", {"value": "#abcdef"})
    _fire(app, ctx, "dialog.confirm")
    assert graph.first_layer.plots[0].color == "#abcdef"


def test_properties_panel_is_right_aligned_and_collapsible(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    figure_root = app._views.figure_root().to_spec()
    workspace = next(
        node for node in _walk(figure_root) if node.get("id") == "figure-workspace"
    )
    assert workspace["kind"] == "hstack"
    child_ids = [child.get("id") for child in workspace.get("children", [])]
    assert child_ids == ["figure-canvas-host", "inspector-content"]
    inspector = next(
        node for node in _walk(figure_root) if node.get("id") == "inspector-content"
    )
    assert inspector.get("width") == INSPECTOR_WIDTH
    assert any(node.get("id") == "inspector-hide" for node in _walk(inspector))
    assert app.inspector_visible is True

    _fire(app, ctx, "ui.toggle_inspector")
    assert app.inspector_visible is False
    assert any(
        op["op"] == "replace" and op["id"] == "inspector-content" for op in ctx.ops
    )
    assert any(op["op"] == "replace" and op["id"] == "figure-toolbar" for op in ctx.ops)
    collapsed = app._views.inspector_container().to_spec()
    assert collapsed["width"] < 200.0
    assert any(node.get("id") == "inspector-show" for node in _walk(collapsed))
    assert not any(node.get("id") == "inspector-accordion" for node in _walk(collapsed))
    _fire(app, ctx, "ui.toggle_inspector")
    assert app.inspector_visible is True
    expanded = app._views.inspector_container().to_spec()
    assert any(node.get("id") == "inspector-accordion" for node in _walk(expanded))


def test_menu_dropdown_renders_inline_above_toolbar_with_submenus(
    tmp_path, monkeypatch
):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    spec = app.to_spec()
    # The host menu bar must not own the absolute dropdown (it paints behind
    # following toolbar siblings); the shell renders the open menu panel.
    for node in _walk(spec):
        if node.get("kind") == "menu_bar":
            assert node.get("active_menu") is None
    empty_panel = next(node for node in _walk(spec) if node.get("id") == "active-menu")
    assert empty_panel.get("kind") == "text"

    _fire(app, ctx, "ui.menu_toggle", {"menu_id": "file"}, node="app-menubar")
    assert app.active_menu == "file"
    assert any(op["op"] == "replace" and op["id"] == "active-menu" for op in ctx.ops)
    # The menu panel sits between the menu bar and the toolbar in the layout,
    # so it is never painted underneath toolbar buttons.
    root_children = app._views.figure_root().to_spec()["children"]
    ids = [child.get("id") for child in root_children]
    assert ids.index("active-menu") < ids.index("figure-toolbar")
    _fire(
        app,
        ctx,
        "ui.menu_select",
        {"item_id": "graph.add_annotation"},
        node="active-menu-list",
    )
    assert app.active_menu is None


def test_nested_menu_children_are_flattened_into_panel(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx = FakeContext()
    _fire(app, ctx, "ui.menu_toggle", {"menu_id": "graph"}, node="app-menubar")
    panel = app._views.active_menu_panel("figure").to_spec()
    nodes = list(_walk(panel))
    menu_node = next(node for node in nodes if node.get("kind") == "menu")
    items = menu_node["items"]
    flat_ids = [item["id"] for item in items if not item.get("separator")]
    # Graph Type and Journal Preset submenu entries are exposed as headings
    # followed by selectable nested items.
    headings = [item for item in items if item.get("id", "").startswith("__heading__")]
    assert {item["id"] for item in headings} >= {
        "__heading__graph.type",
        "__heading__graph.journal",
    }
    assert "graph.type:grid" in flat_ids
    assert "graph.journal:Nature (single column)" in flat_ids
    # Nested action selection still routes through the menu_select handler.
    _fire(app, ctx, "ui.menu_select", {"item_id": "graph.type:grid"})
    assert app.state.active_graph.graph_type == "grid"


def test_worksheet_scene_follows_dark_and_light_app_theme(tmp_path, monkeypatch):
    from graphmatrix.core.plot_themes import resolve_theme
    from graphmatrix.gpui.worksheet_scene import worksheet_theme_for

    app = _app(tmp_path, monkeypatch)
    dark_bg = resolve_theme("", "classic-dark")[0]
    assert app._worksheet_scene is not None
    assert app._worksheet_view is not None
    assert app._worksheet_view.theme.bg == dark_bg != "#ffffff"
    dark_spec = app._worksheet_scene.scene_spec()
    dark_nodes = {node["id"]: node for node in dark_spec["nodes"]}
    dark_bg_color = dark_nodes["ws-bg"]["kind"]["fill"]["color"]
    assert 0.0 < dark_bg_color["r"] < 0.3
    assert worksheet_theme_for("classic-dark").bg == dark_bg
    assert worksheet_theme_for("classic-light").bg == "#ffffff"

    ctx = FakeContext()
    _fire(app, ctx, "ui.set_theme", {"value": "classic-light"})
    assert app.state.app_theme == "classic-light"
    assert app._worksheet_view is not None
    assert app._worksheet_view.theme.bg == "#ffffff"
    assert app._worksheet_scene is not None
    light_nodes = {
        node["id"]: node for node in app._worksheet_scene.scene_spec()["nodes"]
    }
    assert light_nodes["ws-bg"]["kind"]["fill"]["color"]["r"] == 1.0
