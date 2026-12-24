"""Tests for the headless GPUI worksheet scene model and Scene2D builder."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

import pytest

from graphmatrix.core.model import ColumnType, Worksheet
from graphmatrix.gpui.worksheet_scene import (
    DEFAULT_CELL_PADDING,
    DEFAULT_FONT_SIZE,
    DEFAULT_HEADER_HEIGHT,
    DEFAULT_ROW_HEADER_WIDTH,
    DEFAULT_ROW_HEIGHT,
    WorksheetScene,
    WorksheetTheme,
    build_scene,
    format_value,
)


def _sheet(rows: int = 50, cols: int = 2) -> Worksheet:
    sheet = Worksheet("Data")
    for col in range(cols):
        name = f"{'X' if col % 2 == 0 else 'Y'}{col + 1}"
        col_type = ColumnType.X if col % 2 == 0 else ColumnType.Y
        values = [float(row) + col * 0.25 for row in range(rows)]
        sheet.add_column(name, col_type, values)
    return sheet


def _node_map(scene) -> dict[str, dict]:
    spec = scene.to_spec()
    nodes: dict[str, dict] = {}

    def visit(items):
        for node in items:
            nodes[node["id"]] = node
            kind = node["kind"]
            if kind["type"] == "group":
                visit(kind["children"])

    visit(spec["scene"]["nodes"])
    return nodes


def _all_node_ids(scene) -> list[str]:
    ids: list[str] = []

    def visit(items):
        for node in items:
            ids.append(node["id"])
            kind = node["kind"]
            if kind["type"] == "group":
                visit(kind["children"])

    visit(scene.to_spec()["scene"]["nodes"])
    return ids


# -- pure model/reducer tests (no gpui_toolkit required) --------------------


def test_initial_state_and_theme():
    scene = WorksheetScene(_sheet(5, 3), viewport_width=640, viewport_height=480)
    assert scene.selected_cell == (0, 0)
    assert scene.selected_column is None
    assert scene.selected_row is None
    assert scene.cursor_row == 0
    assert scene.cursor_col == 0
    assert scene.row_height == DEFAULT_ROW_HEIGHT
    assert scene.header_height == DEFAULT_HEADER_HEIGHT
    assert scene.row_header_width == DEFAULT_ROW_HEADER_WIDTH
    assert scene.cell_padding == DEFAULT_CELL_PADDING
    assert scene.font_size == DEFAULT_FONT_SIZE
    assert scene.width == 640 and scene.viewport_width == 640
    assert scene.height == 480 and scene.viewport_height == 480
    assert set(scene.col_widths) == {0, 1, 2}
    assert all(width > 0 for width in scene.col_widths.values())
    assert scene.header_text(0) == "X1 (X)"
    assert scene.theme.bg == "#ffffff"
    assert scene.theme.header_bg != scene.theme.bg
    assert scene.theme.selected != scene.theme.accent

    custom = WorksheetTheme(
        bg="#111111",
        header_bg="#222222",
        grid="#333333",
        text="#eeeeee",
        selected="#444444",
        accent="#ff8800",
    )
    themed = WorksheetScene(_sheet(2, 2), theme=custom)
    assert themed.theme is custom
    sized = WorksheetScene(_sheet(2, 2), width=400, height=250)
    assert sized.width == 400 and sized.height == 250
    assert sized.sheet is sized.worksheet


def test_empty_sheet_state_and_errors():
    scene = WorksheetScene(Worksheet("Empty"))
    assert scene.num_rows == 0
    assert scene.num_columns == 0
    assert scene.selected_cell is None
    assert scene.visible_row_range() == range(0)
    assert scene.visible_col_range() == range(0)
    assert scene.hit_targets() == {}
    assert scene.hit_test(10, 10) is None
    assert scene.on_key("ArrowDown") is None
    assert scene.on_pointer("down", 10, 10) is None
    assert scene.selection_bounds() is None
    with pytest.raises(IndexError):
        scene.cell_rect(0, 0)
    with pytest.raises(IndexError):
        scene.set_value(0, 0, 1.0)


def test_column_widths_auto_and_override():
    sheet = Worksheet("Widths")
    sheet.add_column("A", ColumnType.TEXT, ["a"])
    sheet.add_column("A much longer header", ColumnType.TEXT, ["x" * 40])
    scene = WorksheetScene(sheet)
    short_width = scene.col_width(0)
    long_width = scene.col_width(1)
    assert long_width > short_width
    assert scene.col_width(1) == scene.max_col_width

    scene.col_widths[0] = 123.0
    assert scene.col_width(0) == 123.0
    assert scene.column_width(0) == 123.0
    assert scene.set_col_width(0, 1.0) == scene.min_col_width
    assert scene.set_col_width(0, 9999.0) == scene.max_col_width
    with pytest.raises(IndexError):
        scene.set_col_width(9, 100.0)

    scene.refresh_col_widths()
    assert scene.col_width(0) == short_width
    assert scene.col_width(1) == long_width


def test_visible_ranges_and_scroll_clamping():
    sheet = _sheet(rows=500, cols=30)
    widths = dict.fromkeys(range(30), 100.0)
    scene = WorksheetScene(
        sheet,
        viewport_width=448.0,
        viewport_height=308.0,
        col_widths=widths,
    )
    # Content area is 400x280: exactly four columns and ten rows.
    assert scene.content_width == 400.0
    assert scene.content_height == 280.0
    assert list(scene.visible_row_range()) == list(range(10))
    assert list(scene.visible_col_range()) == list(range(4))
    assert scene.visible_rows() == scene.visible_row_range()
    assert scene.visible_cols() == scene.visible_col_range()

    scene.scroll_row = 100
    scene.scroll_col = 25
    assert list(scene.visible_row_range()) == list(range(100, 110))
    assert list(scene.visible_col_range()) == list(range(25, 29))

    scene.scroll_row = 9999
    scene.scroll_col = 9999
    assert list(scene.visible_row_range()) == [499]
    assert list(scene.visible_col_range()) == [29]
    scene.scroll_row = -20
    scene.scroll_col = -3
    assert list(scene.visible_row_range()) == list(range(10))
    assert list(scene.visible_col_range()) == list(range(4))

    partial = WorksheetScene(
        sheet,
        viewport_width=348.0,  # 300px content: three 100px columns fit
        viewport_height=148.0,  # 120px content: four rows + partial fifth
        col_widths=widths,
    )
    assert list(partial.visible_col_range()) == list(range(3))
    assert len(partial.visible_row_range()) == 5  # ceil(120 / 28)


def test_selection_movement_keys_and_visibility():
    sheet = _sheet(rows=100, cols=4)
    widths = dict.fromkeys(range(4), 100.0)
    scene = WorksheetScene(
        sheet,
        viewport_width=448.0,
        viewport_height=200.0,
        col_widths=widths,
    )
    # Content height 172px -> floor(172/28) = 6 fully visible rows.
    assert scene.on_key("ArrowRight") == "move"
    assert scene.selected_cell == (0, 1)
    assert scene.on_key("ArrowDown") == "move"
    assert scene.selected_cell == (1, 1)
    assert scene.on_key("Home") == "move"
    assert scene.selected_cell == (1, 0)
    assert scene.on_key("End") == "move"
    assert scene.selected_cell == (1, 3)
    assert scene.on_key("Home", ("ctrl",)) == "move"
    assert scene.selected_cell == (0, 0)
    assert scene.on_key("End", ("meta",)) == "move"
    assert scene.selected_cell == (99, 3)
    assert 99 in scene.visible_row_range()
    assert scene.scroll_row == 94  # 99 - 6 + 1

    assert scene.on_key("PageUp") == "move"
    assert scene.selected_cell == (93, 3)
    assert scene.on_key("PageDown") == "move"
    assert scene.selected_cell == (99, 3)

    assert scene.on_key("Tab") == "move"
    assert scene.selected_cell == (99, 0)
    assert scene.on_key("Tab", ("shift",)) == "move"
    assert scene.selected_cell == (98, 3)
    assert scene.on_key("Enter") == "move"
    assert scene.selected_cell == (99, 3)  # clamped at bottom
    scene.select_cell(5, 1)
    assert scene.on_key("Enter") == "move"
    assert scene.selected_cell == (6, 1)
    assert scene.on_key("Enter", ("shift",)) == "move"
    assert scene.selected_cell == (5, 1)

    scene.select_cell(0, 0)
    assert scene.on_key("ArrowUp") == "move"
    assert scene.selected_cell == (0, 0)
    assert scene.on_key("ArrowLeft") == "move"
    assert scene.selected_cell == (0, 0)

    assert scene.on_key("Escape") == "clear"
    assert scene.selected_cell is None
    assert scene.selection_bounds() is None

    # Horizontal visibility: col 10 must scroll into view.
    wide_sheet = _sheet(rows=20, cols=20)
    wide = WorksheetScene(
        wide_sheet,
        viewport_width=448.0,
        viewport_height=300.0,
        col_widths=dict.fromkeys(range(20), 100.0),
    )
    wide.select_cell(2, 10)
    assert 10 in wide.visible_col_range()
    assert wide.scroll_col > 0
    x, _, width, _ = wide.cell_rect(2, 10)
    assert wide.row_header_width <= x
    assert x + width <= wide.viewport_width


def test_pointer_reducer_and_hit_maps():
    sheet = _sheet(rows=10, cols=3)
    widths = dict.fromkeys(range(3), 100.0)
    scene = WorksheetScene(
        sheet,
        viewport_width=400.0,
        viewport_height=400.0,
        col_widths=widths,
    )
    # Header row is y in [0, 28), row gutter x in [0, 48).
    assert scene.hit_test(10, 10) is None
    assert scene.hit_test(60, 10) == "col:0"
    assert scene.hit_test(160, 10) == "col:1"
    assert scene.hit_test(260, 10) == "col:2"
    assert scene.hit_test(10, 30) == "row:0"
    assert scene.hit_test(10, 90) == "row:2"
    assert scene.hit_test(60, 40) == "cell:0:0"
    assert scene.hit_test(170, 100) == "cell:2:1"
    assert scene.hit_test(-1, 40) is None
    assert scene.hit_test(60, 400) is None  # outside viewport
    assert scene.hit_test(400, 40) is None
    assert scene.hit_test(60, 350) is None  # row beyond populated data

    targets = scene.hit_targets()
    assert targets["cell:0:0"] == (0, 0)
    assert targets["cell:9:2"] == (9, 2)
    assert targets["col:1"] == (None, 1)
    assert targets["row:3"] == (3, None)
    assert len([key for key in targets if key.startswith("cell:")]) == 30
    assert "cell:10:0" not in targets

    assert WorksheetScene.parse_hit_id("cell:2:1") == ("cell", 2, 1)
    assert WorksheetScene.parse_hit_id("col:3") == ("col", None, 3)
    assert WorksheetScene.parse_hit_id("row:4") == ("row", 4, None)
    assert WorksheetScene.parse_hit_id("bogus") is None
    assert WorksheetScene.parse_hit_id("cell:-1:0") is None
    assert WorksheetScene.parse_hit_id(None) is None

    assert scene.on_pointer("move", 170, 100) is None
    assert scene.on_pointer("down", 170, 100) == "select_cell"
    assert scene.selected_cell == (2, 1)
    assert scene.on_pointer("up", 60, 40) == "select_cell"
    assert scene.selected_cell == (0, 0)
    assert scene.on_pointer("down", 0, 0, "cell:3:2") == "select_cell"
    assert scene.selected_cell == (3, 2)

    assert scene.on_pointer("down", 260, 10) == "select_column"
    assert scene.selected_column == 2
    assert scene.selected_cell is None
    assert scene.selection_hit_id() == "col:2"
    assert scene.selection_bounds()[:2] == (248.0, 28.0)

    assert scene.on_pointer("down", 10, 95) == "select_row"
    assert scene.selected_row == 2
    assert scene.selected_column is None
    assert scene.selection_hit_id() == "row:2"
    bounds = scene.selection_bounds()
    assert bounds is not None
    assert bounds[0] == 48.0
    assert bounds[1] == 28.0 + 2 * 28.0
    assert bounds[2] == 352.0
    assert bounds[3] == 28.0

    assert scene.on_pointer("down", 60, 350) == "clear"
    assert scene.selection_hit_id() is None

    # Invalid hit IDs fall back to coordinates.
    assert scene.on_pointer("down", 60, 40, "nonsense") == "select_cell"
    assert scene.selected_cell == (0, 0)

    # Resize handles are ignored by the selection reducer.
    assert scene.on_pointer("down", 60, 10, "resize:col:0") is None
    assert scene.selected_cell == (0, 0)


def test_duck_typed_pointer_and_key_events():
    @dataclass
    class FakePointer:
        phase: str
        x: float
        y: float
        hit_id: str | None = None

    @dataclass
    class FakeKey:
        phase: str
        key: str
        modifiers: tuple[str, ...] = ()

    scene = WorksheetScene(_sheet(rows=8, cols=3))
    assert scene.on_pointer(FakePointer("down", 100, 60)) == "select_cell"
    assert scene.selected_cell == (1, 0)
    assert scene.on_pointer(FakePointer("up", 100, 60, "cell:4:1")) == "select_cell"
    assert scene.selected_cell == (4, 1)

    assert scene.on_key(FakeKey("down", "ArrowRight")) == "move"
    assert scene.selected_cell == (4, 2)
    assert scene.on_key(FakeKey("up", "ArrowLeft")) is None
    assert scene.selected_cell == (4, 2)
    assert scene.on_key(FakeKey("down", "Tab", ("shift",))) == "move"
    assert scene.selected_cell == (4, 1)
    assert scene.on_key(FakeKey("down", "x")) == "edit"
    assert scene.on_key(FakeKey("down", "F2")) == "edit"
    assert scene.on_key(FakeKey("down", "Delete")) == "delete"


def test_set_value_types_formatting_and_row_growth():
    sheet = Worksheet("Types")
    sheet.add_column("Y1", ColumnType.Y, [1, 2, 3])
    sheet.add_column("Label", ColumnType.TEXT, ["a", "b"])
    sheet.add_column(
        "Y2",
        ColumnType.Y,
        [3.14159, math.nan, 2.0],
        mask=[False, True, False],
    )
    sheet.columns[2].decimal = 3
    scene = WorksheetScene(sheet)

    assert str(sheet.columns[0].dtype).startswith("int")
    scene.set_value(1, 0, "2.5")
    assert sheet.columns[0].values[:3] == [1.0, 2.5, 3.0]
    assert scene.cell_value(1, 0) == 2.5
    scene.set_value(0, 0, 7)
    assert scene.cell_value(0, 0) == 7.0
    scene.set_value(2, 0, "   ")
    assert math.isnan(scene.cell_value(2, 0))
    with pytest.raises(ValueError):
        scene.set_value(1, 0, "not a number")
    assert scene.cell_value(1, 0) == 2.5

    # Fixed-width unicode columns must not truncate longer edits.
    assert sheet.columns[1].dtype.kind == "U"
    scene.set_value(0, 1, "longer text value")
    assert scene.cell_value(0, 1) == "longer text value"
    scene.set_value(1, 1, 123)
    assert scene.cell_value(1, 1) == "123"
    scene.set_value(1, 1, None)
    assert scene.cell_value(1, 1) == ""
    scene.set_value(0, 1, "line1\nline2\ttab")
    assert scene.cell_value(0, 1) == "line1\nline2\ttab"
    assert scene.display_text(0, 1) == "line1 line2 tab"
    assert "\n" not in scene.display_text(0, 1)

    # Decimal formatting, blanks and masks.
    assert scene.display_text(0, 2) == "3.142"
    assert scene.display_text(1, 2) == ""  # masked
    assert scene.display_text(2, 2) == "2.000"

    # Writing past the last row grows the sheet.
    scene.set_value(5, 0, "9")
    assert scene.num_rows == 6
    assert scene.cell_value(5, 0) == 9.0
    assert math.isnan(scene.cell_value(4, 0))
    assert scene.cell_value(5, 1) == ""

    assert format_value(None) == ""
    assert format_value(float("nan")) == ""
    assert format_value(1.23456789) == "1.23457"
    assert format_value(3.14159, decimal=2) == "3.14"
    assert format_value(True) == "True"
    assert format_value("a\nb") == "a b"
    with pytest.raises(IndexError):
        scene.set_value(0, 9, "x")
    with pytest.raises(IndexError):
        scene.set_value(-1, 0, "x")

    # Empty and numeric-backed TEXT columns still accept strings.
    empty = Worksheet("EmptyTypes")
    empty.add_column("Note", ColumnType.TEXT)
    empty.add_column("X", ColumnType.X)
    empty_scene = WorksheetScene(empty)
    empty_scene.set_value(0, 0, "hello")
    assert empty_scene.cell_value(0, 0) == "hello"
    assert empty_scene.display_text(0, 0) == "hello"
    empty_scene.set_value(1, 1, "2.5")
    assert empty_scene.cell_value(1, 1) == 2.5

    numeric_text = Worksheet("NumericText")
    numeric_text.add_column("Label", ColumnType.TEXT, [1, 2])
    numeric_scene = WorksheetScene(numeric_text)
    numeric_scene.set_value(0, 0, "hello")
    assert numeric_scene.cell_value(0, 0) == "hello"
    assert numeric_scene.cell_value(1, 0) == "2"


def test_coerce_value_and_prepare_column_for_write():
    sheet = Worksheet("Helpers")
    sheet.add_column("Y", ColumnType.Y, [1, 2])
    sheet.add_column("Note", ColumnType.TEXT, ["a", "b"])
    scene = WorksheetScene(sheet)

    assert scene.coerce_value(0, "2.5") == 2.5
    assert math.isnan(scene.coerce_value(0, "   "))
    assert scene.coerce_value(1, 123) == "123"
    with pytest.raises(ValueError):
        scene.coerce_value(0, "not a number")
    with pytest.raises(IndexError):
        scene.coerce_value(9, "1")
    with pytest.raises(IndexError):
        scene.prepare_column_for_write(9)

    assert sheet.columns[0].dtype.kind == "i"
    assert sheet.columns[1].dtype.kind in ("U", "S")
    scene.prepare_column_for_write(0)
    scene.prepare_column_for_write(1)
    assert sheet.columns[0].dtype.kind == "f"
    assert sheet.columns[1].dtype.kind == "O"
    # Already-promoted columns are left unchanged.
    scene.prepare_column_for_write(0)
    scene.prepare_column_for_write(1)
    assert sheet.columns[0].get(0) == 1.0
    assert sheet.columns[1].get(0) == "a"


def test_cell_rects_bounds_and_scroll_offsets():
    sheet = _sheet(rows=10, cols=3)
    scene = WorksheetScene(
        sheet,
        viewport_width=800.0,
        viewport_height=700.0,
        col_widths={0: 100.0, 1: 120.0, 2: 80.0},
    )
    assert scene.cell_rect(0, 0) == (48.0, 28.0, 100.0, 28.0)
    assert scene.cell_rect(2, 1) == (148.0, 84.0, 120.0, 28.0)
    assert scene.cell_bounds(2, 1) == scene.cell_rect(2, 1)
    assert scene.content_rect() == (48.0, 28.0, 752.0, 672.0)
    assert scene.selected_cell_rect() == scene.cell_rect(0, 0)
    assert scene.selection_bounds() == scene.cell_rect(0, 0)

    scene.select_cell(2, 1)
    assert scene.selected_cell_rect() == (148.0, 84.0, 120.0, 28.0)
    assert scene.selection_bounds() == scene.selected_cell_rect()

    scene.scroll_row = 3
    scene.scroll_col = 1
    assert scene.row_y(3) == 28.0
    assert scene.row_y(4) == 56.0
    assert scene.column_x(1) == 48.0
    assert scene.column_x(2) == 168.0
    assert scene.column_x(0) == -52.0
    assert scene.cell_rect(3, 1) == (48.0, 28.0, 120.0, 28.0)

    scene.select_column(2)
    bounds = scene.selection_bounds()
    assert bounds == (168.0, 28.0, 80.0, 672.0)
    scene.select_row(4)
    bounds = scene.selection_bounds()
    assert bounds == (48.0, 56.0, 752.0, 28.0)

    scene.clear_selection()
    assert scene.selection_bounds() is None
    assert scene.selected_cell_rect() is None
    assert scene.selection_hit_id() is None

    with pytest.raises(IndexError):
        scene.cell_rect(10, 0)
    with pytest.raises(IndexError):
        scene.cell_rect(0, 3)


# -- Scene2D builder tests (skipped when gpui_toolkit is absent) ------------


def test_build_scene_spec_valid_and_revisioned():
    gpui = pytest.importorskip("gpui_toolkit")
    sheet = _sheet(rows=10, cols=3)
    scene = WorksheetScene(sheet, viewport_width=800.0, viewport_height=600.0)
    scene.select_cell(2, 1)

    first = build_scene(scene, width=800, height=600)
    assert isinstance(first, gpui.Scene2D)
    assert first.id == "worksheet-scene"
    assert first.revision == 1
    spec = first.to_spec()
    json.dumps(spec)
    assert spec["kind"] == "scene2d"
    assert spec["scene"]["view_box"] == {
        "x": 0.0,
        "y": 0.0,
        "width": 800.0,
        "height": 600.0,
    }
    nodes = _node_map(first)
    assert len(_all_node_ids(first)) == len(set(_all_node_ids(first)))
    assert "ws-bg" in nodes
    assert "ws-col-0" in nodes
    assert "ws-col-text-0" in nodes
    assert nodes["ws-col-text-0"]["kind"]["type"] == "text"
    assert "X1 (X)" in nodes["ws-col-text-0"]["kind"]["content"]
    assert "ws-row-text-0" in nodes
    assert nodes["ws-row-text-0"]["kind"]["type"] == "text"
    assert nodes["ws-row-text-0"]["kind"]["content"] == "1"
    assert nodes["ws-sel"]["hit_id"] == "cell:2:1"
    assert nodes["ws-cell-2-1"]["hit_id"] == "cell:2:1"
    assert nodes["ws-col-1"]["hit_id"] == "col:1"
    assert nodes["ws-row-0"]["hit_id"] == "row:0"
    hit_ids = {
        node["hit_id"] for node in nodes.values() if isinstance(node.get("hit_id"), str)
    }
    assert {"cell:2:1", "col:0", "row:0"} <= hit_ids

    for node in nodes.values():
        kind = node["kind"]
        if kind["type"] == "text":
            assert "\n" not in kind["content"]
            assert "\r" not in kind["content"]

    second = build_scene(scene, width=800, height=600)
    assert second.revision == 2

    # Selection changes between consecutive revisions patch cleanly.
    scene.select_cell(5, 0)
    changed = build_scene(scene, width=800, height=600)
    assert changed.revision == 3
    patch = gpui.Scene2DPatch.between(second, changed)
    op = patch.to_op()
    assert op["op"] == "scene2d_patch"
    assert any(node["id"] == "ws-sel" for node in op["patch"]["upsert"])

    explicit = build_scene(scene, width=800, height=600, revision=10)
    assert explicit.revision == 10
    assert build_scene(scene, width=800, height=600).revision == 11
    with pytest.raises(ValueError):
        build_scene(scene, width=800, height=600, revision=0)
    with pytest.raises(ValueError):
        build_scene(scene, width=800, height=600, revision=True)

    # Raw worksheets get an incrementing implicit revision per scene id.
    raw_sheet = _sheet(rows=6, cols=2)
    raw_a = build_scene(raw_sheet, width=400, height=300)
    raw_b = build_scene(raw_sheet, width=400, height=300)
    assert raw_b.revision == raw_a.revision + 1

    # Dimensions are clamped into Scene2D's legal positive range.
    tiny = build_scene(WorksheetScene(_sheet(rows=2, cols=2)), width=0, height=-5)
    assert tiny.width == 1.0
    assert tiny.height == 1.0
    with pytest.raises(ValueError):
        build_scene(scene, width=float("nan"), height=300)


def test_build_scene_virtualizes_large_sheet():
    pytest.importorskip("gpui_toolkit")
    sheet = _sheet(rows=500, cols=2)
    scene = WorksheetScene(sheet, viewport_width=800.0, viewport_height=600.0)
    first = build_scene(scene, width=800, height=600)
    spec = first.to_spec()
    json.dumps(spec)
    nodes = _node_map(first)
    assert len(_all_node_ids(first)) == len(set(_all_node_ids(first)))
    assert len(spec["scene"]["nodes"]) < 300
    assert "ws-cell-0-0" in nodes
    assert "ws-cell-0-1" in nodes
    assert "ws-cell-499-0" not in nodes
    assert "ws-row-text-499" not in nodes
    assert "ws-sel" in nodes

    scene.select_cell(480, 1)
    scrolled = build_scene(scene, width=800, height=600)
    scrolled_nodes = _node_map(scrolled)
    assert "ws-cell-480-1" in scrolled_nodes
    assert "ws-cell-0-0" not in scrolled_nodes
    assert "ws-row-text-480" in scrolled_nodes
    assert scrolled_nodes["ws-sel"]["hit_id"] == "cell:480:1"
    assert len(scrolled.to_spec()["scene"]["nodes"]) < 300
    json.dumps(scrolled.to_spec())


def test_build_scene_selection_states_and_options():
    pytest.importorskip("gpui_toolkit")
    sheet = Worksheet("Data")
    sheet.add_column(
        "Label",
        ColumnType.TEXT,
        ["line1\nline2", *[f"row {index}" for index in range(1, 8)]],
    )
    sheet.add_column("X1", ColumnType.X, [float(i) for i in range(8)])
    sheet.add_column("Y1", ColumnType.Y, [float(i) for i in range(8)])
    scene = WorksheetScene(sheet, viewport_width=800.0, viewport_height=600.0)
    scene.select_cell(0, 0)

    scene_spec = build_scene(scene, width=800, height=600)
    nodes = _node_map(scene_spec)
    assert nodes["ws-cell-text-0-0"]["kind"]["content"] == "line1 line2"
    assert "\n" not in nodes["ws-cell-text-0-0"]["kind"]["content"]
    assert nodes["ws-sel"]["hit_id"] == "cell:0:0"
    assert nodes["ws-sel"]["kind"]["stroke"]["width"] == 2.0

    scene.select_column(1)
    col_nodes = _node_map(build_scene(scene, width=800, height=600))
    assert col_nodes["ws-col-1"]["hit_id"] == "col:1"
    assert (
        col_nodes["ws-col-1"]["kind"]["fill"] != col_nodes["ws-col-0"]["kind"]["fill"]
    )
    assert "ws-sel-col" in col_nodes
    assert "ws-sel" not in col_nodes
    assert "ws-sel-row" not in col_nodes

    scene.select_row(2)
    row_nodes = _node_map(build_scene(scene, width=800, height=600))
    assert row_nodes["ws-row-2"]["hit_id"] == "row:2"
    assert (
        row_nodes["ws-row-2"]["kind"]["fill"] != row_nodes["ws-row-0"]["kind"]["fill"]
    )
    assert "ws-sel-row" in row_nodes
    assert "ws-sel" not in row_nodes

    scene.clear_selection()
    cleared = _node_map(build_scene(scene, width=800, height=600))
    assert "ws-sel" not in cleared
    assert "ws-sel-col" not in cleared
    assert "ws-sel-row" not in cleared
    assert cleared["ws-cell-0-0"]["hit_id"] == "cell:0:0"

    no_grid = _node_map(build_scene(scene, width=800, height=600, show_grid=False))
    assert not any(node_id.startswith("ws-grid-") for node_id in no_grid)

    resized = _node_map(build_scene(scene, width=800, height=600, show_resizers=True))
    assert resized["ws-col-resize-0"]["hit_id"] == "resize:col:0"
    assert resized["ws-col-resize-0"]["kind"]["type"] == "rect"
