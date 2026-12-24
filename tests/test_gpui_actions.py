"""Tests for the pure-Python GPUI action registry and command palette."""

from __future__ import annotations

import json

import pytest

from graphmatrix.gpui.actions import (
    DEFAULT_ACTIONS,
    ActionRegistry,
    ActionSpec,
    default_registry,
)
from graphmatrix.gpui.command_palette import (
    CommandPaletteState,
    build_palette_node,
)


def test_default_registry_has_unique_ids_and_core_actions():
    registry = default_registry()
    ids = [spec.id for spec in registry.specs()]
    assert len(ids) == len(set(ids)) == len(DEFAULT_ACTIONS)
    assert len(registry) == len(DEFAULT_ACTIONS)

    expected = {
        "file.new",
        "ui.open_project",
        "ui.save",
        "ui.export",
        "ui.undo",
        "ui.redo",
        "ui.delete",
        "ui.edit_inline",
        "ui.zoom_in",
        "ui.zoom_out",
        "ui.fit",
        "ui.toggle_grid",
        "ui.toggle_hover",
        "view.theme",
        "view.preferences",
        "ui.add_plot",
        "ui.add_layer",
        "ui.add_annotation",
        "ui.add_hline",
        "ui.add_vline",
        "analysis.run:peaks",
        "analysis.run:descriptive",
        "analysis.run:batch_stats",
        "tools.palette",
        "help.shortcuts",
        "help.about",
    }
    for action_id in expected:
        spec = registry.get(action_id)
        assert spec is not None, action_id
        assert spec.action, action_id

    # Every literal wire action currently handled by app._dispatch_action.
    app_wire_ids = (
        "ui.add_annotation",
        "ui.add_hline",
        "ui.add_layer",
        "ui.add_plot",
        "ui.add_plot_x",
        "ui.add_plot_y",
        "ui.add_vline",
        "ui.analysis_tool",
        "ui.delete",
        "ui.edit_inline",
        "ui.export",
        "ui.fit",
        "ui.open_project",
        "ui.redo",
        "ui.save",
        "ui.select_graph",
        "ui.select_layer",
        "ui.select_plot",
        "ui.set_annotation_size",
        "ui.set_annotation_x",
        "ui.set_annotation_y",
        "ui.set_export_path",
        "ui.set_graph_title",
        "ui.set_graph_type",
        "ui.set_plot_color",
        "ui.set_plot_legend",
        "ui.set_plot_line_style",
        "ui.set_plot_style",
        "ui.set_plot_symbol",
        "ui.set_plot_width",
        "ui.set_plot_yaxis",
        "ui.set_selection_text",
        "ui.set_show_legend",
        "ui.set_theme",
        "ui.set_x_label",
        "ui.set_x_max",
        "ui.set_x_min",
        "ui.set_x_scale",
        "ui.set_y2_label",
        "ui.set_y_label",
        "ui.set_y_max",
        "ui.set_y_min",
        "ui.set_y_scale",
        "ui.toggle_grid",
        "ui.toggle_hover",
        "ui.undo",
        "ui.zoom_in",
        "ui.zoom_out",
        "ui.analysis_field",
    )
    for action_id in app_wire_ids:
        assert registry.get(action_id) is not None, action_id
    for action_id in (
        "save",
        "export",
        "open",
        "zoom_in",
        "zoom_out",
        "fit",
        "new_annotation",
        "add_refline",
        "command_palette",
    ):
        assert registry.get(action_id) is not None, action_id

    categories = set(registry.by_category())
    assert {
        "File",
        "Edit",
        "View",
        "Data",
        "Graph",
        "Analyze",
        "Export",
        "Tools",
        "Help",
    } <= categories


def test_registry_aliases_and_custom_registration():
    registry = default_registry()
    for alias, target in {
        "file.open": "ui.open_project",
        "file.save": "ui.save",
        "export.graph": "ui.export",
        "graph.export": "ui.export",
        "edit.undo": "ui.undo",
        "edit.rename": "ui.edit_inline",
        "analyze.peaks": "analysis.run:peaks",
        "analysis.peaks": "analysis.run:peaks",
        "command_palette": "tools.palette",
    }.items():
        assert registry.get(alias) is registry.get(target)
    assert registry.get("does.not.exist") is None
    assert registry.shortcut_for("file.save") == "Ctrl+S"

    spec = ActionSpec("custom.one", "Custom One", "Tools", keywords=("a", "b"))
    assert spec.action == spec.id
    assert spec.enabled is True
    assert spec.shortcut is None
    assert isinstance(spec.keywords, tuple)

    custom = ActionRegistry()
    custom.register(spec, aliases=("custom.alias",))
    assert custom.get("custom.one") is spec
    assert custom.get("custom.alias") is spec
    assert "custom.one" in custom
    with pytest.raises(ValueError):
        custom.register(spec)
    with pytest.raises(ValueError):
        custom.register(
            ActionSpec("custom.two", "Two", "Tools"), aliases=["custom.one"]
        )
    with pytest.raises(ValueError):
        custom.register_alias("custom.alias", "custom.one")


def test_search_is_fuzzy_and_ranks_export_graph_first():
    registry = default_registry()
    for query in ("exg", "expo", "export graph"):
        results = registry.search(query)
        assert results, query
        top = results[0]
        assert top.id == "ui.export", (query, [spec.id for spec in results[:3]])
        assert "export" in top.label.casefold()
        assert "graph" in top.label.casefold()
    assert registry.search("") == registry.specs()
    assert registry.search("exg", include_disabled=False) == registry.search("exg")

    custom = ActionRegistry(
        [
            ActionSpec("autosave", "Autosave", "File"),
            ActionSpec("save", "Save Project", "File"),
        ]
    )
    assert custom.search("save")[0].id == "save"
    assert custom.search("auto")[0].id == "autosave"

    word_start = ActionRegistry(
        [
            ActionSpec("apply.template", "Apply Template", "Tools"),
            ActionSpec("add.plot", "Add Plot", "Tools"),
        ]
    )
    assert word_start.search("plot")[0].id == "add.plot"

    keyword_match = ActionRegistry(
        [
            ActionSpec("other", "Other", "Tools"),
            ActionSpec("chart.one", "Chart One", "Graph", keywords=("exg",)),
        ]
    )
    assert [spec.id for spec in keyword_match.search("exg")] == ["chart.one"]


def test_shortcut_lookup_is_portable_and_normalises_keys():
    registry = default_registry()
    assert registry.shortcut_for("ui.save") == "Ctrl+S"
    assert registry.shortcut_for("missing") is None

    # Ctrl / Meta / Cmd are interchangeable, in any modifier order.
    for mods in (("ctrl",), ("meta",), ("cmd",), ("command",)):
        found = registry.action_for_shortcut("s", mods)
        assert found is not None and found.id == "ui.save"
    for mods in (
        ("ctrl", "shift"),
        ("shift", "ctrl"),
        ("shift", "meta"),
        ("cmd", "shift"),
        ("shift", "command"),
    ):
        found = registry.action_for_shortcut("z", mods)
        assert found is not None and found.id == "ui.redo"
    undo = registry.action_for_shortcut("z", ("ctrl",))
    assert undo is not None and undo.id == "ui.undo"
    redo_alt = registry.action_for_shortcut("y", ("meta",))
    assert redo_alt is not None and redo_alt.id == "ui.redo"

    # Zoom aliases: plus/equals, minus/underscore and zero/home.
    for key, mods, expected in (
        ("=", ("ctrl",), "ui.zoom_in"),
        ("+", ("ctrl",), "ui.zoom_in"),
        ("+", ("ctrl", "shift"), "ui.zoom_in"),
        ("-", ("ctrl",), "ui.zoom_out"),
        ("_", ("ctrl", "shift"), "ui.zoom_out"),
        ("0", ("meta",), "ui.fit"),
        ("Home", ("ctrl",), "ui.fit"),
        ("n", ("ctrl", "alt"), "data.add_row"),
        ("=", ("ctrl", "alt"), "data.insert_row"),
    ):
        found = registry.action_for_shortcut(key, mods)
        assert found is not None and found.id == expected, (key, mods)

    assert registry.action_for_shortcut("s", ("alt",)) is None
    assert registry.action_for_shortcut("a", ("ctrl",)) is None

    custom = ActionRegistry(
        [
            ActionSpec("move.left", "Move Left", "Edit", shortcut="Alt+ArrowLeft"),
            ActionSpec(
                "disabled.hit", "Disabled Hit", "Edit", shortcut="Ctrl+K", enabled=False
            ),
        ]
    )
    for key, mods in (
        ("ArrowLeft", ("alt",)),
        ("arrowleft", ("option",)),
        ("Left", ("alt",)),
    ):
        found = custom.action_for_shortcut(key, mods)
        assert found is not None and found.id == "move.left"
    assert custom.action_for_shortcut("k", ("ctrl",)) is None


def test_default_shortcuts_have_no_duplicate_bindings():
    registry = default_registry()
    owners: dict[str, str] = {}
    for spec in registry.specs():
        if not spec.enabled:
            continue
        for shortcut in (spec.shortcut, *spec.extra_shortcuts):
            if shortcut is None:
                continue
            key = shortcut.casefold()
            assert key not in owners, (shortcut, owners.get(key), spec.id)
            owners[key] = spec.id


def test_command_palette_open_query_selection_and_confirm():
    registry = default_registry()
    palette = CommandPaletteState(registry)
    assert not palette.is_open
    assert not palette.open

    palette.open()
    assert palette.is_open
    assert palette.open
    assert palette.open == True  # noqa: E712 - bool-like open flag
    assert palette.query == ""
    assert palette.results
    first = palette.selected()
    assert first is not None and first == palette.results[0]

    palette.set_query("save")
    assert palette.query == "save"
    assert palette.selected_index == 0
    selected = palette.selected()
    assert selected is not None and selected.id == "ui.save"
    assert palette.confirm() is selected

    palette.move(1)
    moved = palette.selected()
    assert moved is not None and moved.id != selected.id
    palette.move(-1)
    assert palette.selected() is selected

    palette.set_query("export graph")
    outcome = palette.on_key("Enter", ())
    assert outcome == "confirmed"
    assert not palette.is_open
    assert palette.confirm() is not None
    assert palette.confirm().id == "ui.export"


def test_command_palette_keyboard_editing_arrows_escape_and_empty_results():
    registry = default_registry()
    palette = CommandPaletteState(registry)
    assert palette.on_key("s", ()) is None  # closed palette ignores keys

    palette.open()
    assert palette.on_key("s", ()) == "changed"
    assert palette.query == "s"
    assert palette.on_key("Backspace", ()) == "changed"
    assert palette.query == ""
    assert palette.on_key("Backspace", ()) is None

    # Ctrl/Meta chords must not insert text.
    before = palette.query
    assert palette.on_key("a", ("ctrl",)) is None
    assert palette.query == before

    palette.set_query("export")
    assert palette.results
    start_id = palette.selected().id
    assert palette.on_key("ArrowDown", ()) == "changed"
    assert palette.selected().id != start_id or len(palette.results) == 1
    assert palette.on_key("ArrowUp", ()) == "changed"
    assert palette.selected().id == start_id

    palette.move(-1)
    assert palette.selected_index == len(palette.results) - 1
    palette.move(1)
    assert palette.selected_index == 0

    assert palette.on_key("Escape", ()) == "closed"
    assert not palette.is_open
    assert palette.on_key("s", ()) is None

    palette.open()
    palette.set_query("no-such-command-xyz")
    assert palette.results == []
    assert palette.selected() is None
    assert palette.confirm() is None
    assert palette.on_key("Enter", ()) is None
    assert palette.is_open


def test_command_palette_filters_disabled_actions_and_resets_on_open():
    registry = ActionRegistry(
        [
            ActionSpec("one", "Alpha", "Tools", keywords=("alpha",)),
            ActionSpec("two", "Hidden", "Tools", keywords=("hidden",), enabled=False),
        ]
    )
    palette = CommandPaletteState(registry)
    palette.open()
    assert [spec.id for spec in palette.results] == ["one"]
    palette.set_query("hidden")
    assert palette.results == []
    palette.on_key("Escape", ())

    palette.set_query("alpha")
    palette.open()
    assert palette.query == ""
    assert [spec.id for spec in palette.results] == ["one"]

    # The flag also supports direct boolean assignment and query-aware open.
    palette.open = False
    assert not palette.is_open
    palette.open = True
    assert palette.is_open
    palette.close()
    assert not palette.is_open
    palette.open("alpha")
    assert palette.query == "alpha"
    assert palette.selected() is not None and palette.selected().id == "one"


def test_build_palette_node_is_lazy_and_serialises_results():
    pytest.importorskip("gpui_toolkit")
    registry = default_registry()
    palette = CommandPaletteState(registry)
    palette.open()
    palette.set_query("export")

    node = build_palette_node(palette)
    spec = node.to_spec()
    assert spec["id"] == "command-palette"
    assert spec["kind"] == "vstack"
    card = spec["children"][0]
    assert card["kind"] == "card"
    assert card["id"] == "command-palette-card"
    query_node, list_node = card["children"]
    assert query_node["kind"] == "text_input"
    assert query_node["id"] == "command-palette-query"
    assert query_node["value"] == "export"
    assert list_node["kind"] == "list"
    assert list_node["id"] == "command-palette-results"
    assert list_node["selected"] == "ui.export"
    assert list_node["select_action"] == "ui.palette_select"
    item_ids = [item["id"] for item in list_node["items"]]
    assert "ui.export" in item_ids
    assert json.dumps(spec)

    custom = build_palette_node(palette, id="pal", action="ui.custom_select").to_spec()
    assert custom["id"] == "pal"
    custom_card = custom["children"][0]
    custom_query, custom_list = custom_card["children"]
    assert custom_query["id"] == "pal-query"
    assert custom_query["action"] == "ui.custom_select"
    assert custom_list["id"] == "pal-results"
    assert custom_list["select_action"] == "ui.custom_select"
