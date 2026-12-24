"""Tests for undoable inline editing of the GPUI worksheet scene."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from graphmatrix.core.commands import CommandStack, SetCellValueCommand
from graphmatrix.core.model import ColumnType, Worksheet
from graphmatrix.gpui.worksheet_editor import WorksheetEditor
from graphmatrix.gpui.worksheet_scene import WorksheetScene


def _sheet() -> Worksheet:
    sheet = Worksheet("Data")
    sheet.add_column("X", ColumnType.X, [1.0, 2.0, 3.0])
    sheet.add_column("Y", ColumnType.Y, [10.0, math.nan, 30.0])
    sheet.add_column("Label", ColumnType.TEXT, ["alpha", "beta", "gamma"])
    sheet.add_column("Count", ColumnType.Y, [1, 2, 3])
    return sheet


def _editor(
    *, with_commands: bool = False
) -> tuple[Worksheet, WorksheetScene, CommandStack | None, WorksheetEditor]:
    sheet = _sheet()
    scene = WorksheetScene(sheet)
    stack = CommandStack() if with_commands else None
    return sheet, scene, stack, WorksheetEditor(scene, stack)


def test_f2_starts_edit_with_display_text_and_escape_cancels():
    sheet, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(0, 0)
    assert editor.edit_active is False
    assert editor.edit_cell is None
    assert editor.edit_buffer == ""
    assert editor.editing_display() == ""
    assert editor.status_text() == "Selected R1C1: 1"

    assert editor.on_key("F2") == "edit_started"
    assert editor.edit_active is True
    assert editor.edit_cell == (0, 0)
    assert editor.edit_buffer == "1"
    assert editor.editing_display() == "1|"
    assert editor.status_text() == "Editing R1C1: 1|"

    assert editor.on_key("Escape") == "cancel"
    assert editor.edit_active is False
    assert editor.edit_cell is None
    assert editor.edit_buffer == ""
    assert not stack.can_undo
    assert sheet.columns[0].get(0) == 1.0

    assert editor.cancel() is False
    assert editor.commit() is False
    assert editor.on_key("F2") == "edit_started"
    assert editor.cancel() is True
    assert editor.edit_active is False


def test_typing_space_backspace_and_escape_leave_model_unchanged():
    sheet, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(0, 2)
    assert editor.on_key("z") == "edit_started"
    assert editor.edit_cell == (0, 2)
    assert editor.edit_buffer == "z"  # typing replaces, does not append to old text
    assert editor.on_key("q") == "edit_changed"
    assert editor.on_key(" ") == "edit_changed"
    assert editor.edit_buffer == "zq "
    assert editor.on_key("Backspace") == "edit_changed"
    assert editor.edit_buffer == "zq"
    assert editor.on_key("Backspace") == "edit_changed"
    assert editor.edit_buffer == "z"
    assert editor.on_key("Backspace") == "edit_changed"
    assert editor.edit_buffer == ""
    assert editor.on_key("Backspace") is None
    assert editor.on_key("Space") == "edit_changed"
    assert editor.edit_buffer == " "
    assert editor.on_key("x") == "edit_changed"
    assert editor.edit_buffer == " x"

    assert editor.on_key("Escape") == "cancel"
    assert editor.edit_active is False
    assert sheet.columns[2].get(0) == "alpha"
    assert not stack.can_undo


def test_enter_commits_undoable_and_moves_down():
    sheet, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(0, 0)
    assert editor.begin_edit(initial="2.5") is True
    assert editor.on_key("Enter") == "commit"
    assert editor.edit_active is False
    assert sheet.columns[0].get(0) == 2.5
    assert isinstance(sheet.columns[0].get(0), float)
    assert scene.selected_cell == (1, 0)
    assert stack.can_undo
    assert isinstance(stack.last_command, SetCellValueCommand)
    assert stack.last_command.row == 0
    assert stack.last_command.column_index == 0

    assert stack.undo() is not None
    assert sheet.columns[0].get(0) == 1
    assert stack.redo() is not None
    assert sheet.columns[0].get(0) == 2.5

    # Shift+Enter commits and moves up.
    assert editor.begin_edit((2, 0), "4.5")
    assert editor.on_key("Enter", ("shift",)) == "commit"
    assert scene.selected_cell == (1, 0)
    assert sheet.columns[0].get(2) == 4.5


def test_tab_commits_and_moves_right():
    sheet, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(1, 2)
    assert editor.begin_edit(initial="delta")
    assert editor.on_key("Tab") == "commit"
    assert sheet.columns[2].get(1) == "delta"
    assert scene.selected_cell == (1, 3)
    assert stack.can_undo

    scene.select_cell(1, 2)
    assert editor.begin_edit(initial="omega")
    assert editor.on_key("Tab", ("shift",)) == "commit"
    assert sheet.columns[2].get(1) == "omega"
    assert scene.selected_cell == (1, 1)


def test_noop_commit_skips_command():
    _sheet_obj, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(0, 0)
    node_id = stack.current_id
    assert editor.on_key("F2") == "edit_started"
    assert editor.edit_buffer == "1"
    assert editor.on_key("Enter") == "commit"
    assert editor.edit_active is False
    assert stack.current_id == node_id
    assert not stack.can_undo
    assert scene.selected_cell == (1, 0)

    # Same typed value as stored also skips the command.
    assert editor.begin_edit((0, 2), "alpha")
    assert editor.commit() is True
    assert stack.current_id == node_id
    assert not stack.can_undo


def test_numeric_types_blanks_and_promotions_follow_set_value():
    sheet, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(0, 0)
    assert editor.on_key("5") == "edit_started"
    assert editor.edit_buffer == "5"
    assert editor.on_key(".") == "edit_changed"
    assert editor.on_key("5") == "edit_changed"
    assert editor.edit_buffer == "5.5"
    assert editor.commit() is True
    assert sheet.columns[0].get(0) == 5.5

    # Blank input in a numeric column stores NaN.
    scene.select_cell(0, 1)
    assert editor.begin_edit(initial="   ")
    assert editor.commit() is True
    assert math.isnan(sheet.columns[1].get(0))
    assert scene.display_text(0, 1) == ""

    # Numeric parse errors keep editing active and leave the model unchanged.
    scene.select_cell(1, 0)
    assert editor.begin_edit(initial="not a number")
    assert editor.commit() is False
    assert editor.edit_active is True
    assert editor.on_key("Enter") is None
    assert editor.edit_active is True
    assert sheet.columns[0].get(1) == 2.0
    assert editor.on_key("Escape") == "cancel"

    # Blank input in a text column stores an empty string.
    scene.select_cell(1, 2)
    assert editor.begin_edit(initial="  ")
    assert editor.commit() is True
    assert sheet.columns[2].get(1) == "  "

    # Integer-backed numeric columns promote to float for fractional edits.
    assert sheet.columns[3].dtype.kind == "i"
    scene.select_cell(0, 3)
    assert editor.begin_edit(initial="2.5")
    assert editor.commit() is True
    assert sheet.columns[3].get(0) == 2.5
    assert sheet.columns[3].dtype.kind == "f"
    stack.undo()
    assert sheet.columns[3].get(0) == 1

    # Fixed-width text columns promote so longer edits are not truncated.
    fixed_sheet = _sheet()
    fixed_scene = WorksheetScene(fixed_sheet)
    fixed_stack = CommandStack()
    fixed_editor = WorksheetEditor(fixed_scene, fixed_stack)
    assert fixed_sheet.columns[2].dtype.kind in ("U", "S")
    fixed_scene.select_cell(0, 2)
    assert fixed_editor.begin_edit(initial="a much longer label")
    assert fixed_editor.commit() is True
    assert fixed_sheet.columns[2].get(0) == "a much longer label"
    assert fixed_stack.can_undo
    fixed_stack.undo()
    assert fixed_sheet.columns[2].get(0) == "alpha"


def test_commit_without_commands_uses_scene_set_value():
    sheet, scene, _stack, editor = _editor()
    scene.select_cell(0, 0)
    assert editor.begin_edit(initial="7")
    assert editor.commit() is True
    assert sheet.columns[0].get(0) == 7.0
    assert editor.edit_active is False

    scene.select_cell(1, 1)
    assert editor.begin_edit(initial="bad")
    assert editor.commit() is False
    assert editor.edit_active is True
    editor.cancel()


def test_begin_edit_clamps_and_rejects_empty_sheet():
    empty = WorksheetScene(Worksheet("Empty"))
    empty_editor = WorksheetEditor(empty)
    assert empty_editor.begin_edit() is False
    assert empty_editor.on_key("F2") is None
    assert empty_editor.on_key("x") is None
    assert empty_editor.status_text() == ""

    _sheet_obj, scene, _stack, editor = _editor()
    assert editor.begin_edit((99, 99)) is True
    assert editor.edit_cell == (2, 3)
    assert scene.selected_cell == (2, 3)
    assert editor.begin_edit((-4, -1)) is True
    assert editor.edit_cell == (0, 0)
    assert editor.begin_edit(("bad", 0)) is False


@dataclass
class _FakeKey:
    phase: str
    key: str
    modifiers: tuple[str, ...] = ()


@dataclass
class _FakePointer:
    phase: str
    x: float
    y: float
    hit_id: str | None = None


def test_duck_typed_keys_ignore_shortcuts_while_editing():
    sheet, scene, stack, editor = _editor(with_commands=True)
    scene.select_cell(0, 0)
    assert editor.on_key(_FakeKey("up", "F2")) is None
    assert editor.on_key(_FakeKey("down", "F2")) == "edit_started"
    assert editor.edit_buffer == "1"
    assert editor.on_key(_FakeKey("down", "2", ("shift",))) == "edit_changed"
    assert editor.edit_buffer == "12"
    assert editor.on_key(_FakeKey("down", "z", ("ctrl",))) is None
    assert editor.on_key(_FakeKey("down", "a", ("meta",))) is None
    assert editor.edit_buffer == "12"
    assert editor.on_key(_FakeKey("up", "3")) is None
    assert editor.handle_scene_key(_FakeKey("down", "3")) == "edit_changed"
    assert editor.edit_buffer == "123"
    assert editor.on_key(_FakeKey("down", "Return")) == "commit"
    assert sheet.columns[0].get(0) == 123.0
    assert scene.selected_cell == (1, 0)
    assert stack.can_undo

    # Navigation keys delegate to the scene when not editing.
    scene.select_cell(0, 0)
    assert editor.on_key(_FakeKey("down", "ArrowRight")) == "move"
    assert scene.selected_cell == (0, 1)
    assert editor.on_key("ArrowDown") == "move"
    assert scene.selected_cell == (1, 1)
    assert editor.on_key("Escape") == "clear"
    assert scene.selected_cell is None


def test_pointer_double_click_starts_edit_and_pointer_commits():
    sheet, scene, stack, editor = _editor(with_commands=True)
    x, y, width, height = scene.cell_rect(1, 2)
    cx, cy = x + width / 2.0, y + height / 2.0

    assert editor.on_pointer("down", cx, cy, timestamp=10.0) == "select_cell"
    assert scene.selected_cell == (1, 2)
    assert editor.on_pointer("up", cx, cy, timestamp=10.05) == "select_cell"
    assert editor.on_pointer("down", cx, cy, timestamp=10.2) == "edit_started"
    assert editor.edit_cell == (1, 2)
    assert editor.edit_buffer == "beta"

    # A slow second click only selects; it does not enter edit mode.
    assert editor.on_key("Escape") == "cancel"
    assert editor.on_pointer("down", cx, cy, timestamp=20.0) == "select_cell"
    assert editor.on_pointer("down", cx, cy, timestamp=21.0) == "select_cell"
    assert editor.edit_active is False

    # A pointer press elsewhere commits an active edit, then selects.
    scene.select_cell(0, 0)
    assert editor.begin_edit(initial="9")
    x2, y2, width2, height2 = scene.cell_rect(2, 0)
    cx2, cy2 = x2 + width2 / 2.0, y2 + height2 / 2.0
    assert editor.on_pointer("down", cx2, cy2, timestamp=30.0) == "select_cell"
    assert editor.edit_active is False
    assert sheet.columns[0].get(0) == 9.0
    assert scene.selected_cell == (2, 0)
    assert stack.can_undo

    # Invalid numeric input keeps the edit active when clicking away.
    assert editor.begin_edit((0, 0), "bogus")
    assert editor.on_pointer("down", cx2, cy2, timestamp=31.0) is None
    assert editor.edit_active is True
    assert scene.selected_cell == (0, 0)
    editor.cancel()

    # Duck-typed pointer events use the same selection/edit flow.
    x3, y3, width3, height3 = scene.cell_rect(0, 1)
    cx3, cy3 = x3 + width3 / 2.0, y3 + height3 / 2.0
    assert editor.on_pointer(_FakePointer("move", cx3, cy3)) is None
    assert editor.on_pointer(_FakePointer("down", cx3, cy3)) == "select_cell"
    assert scene.selected_cell == (0, 1)


def test_editing_overlay_geometry_and_nodes():
    sheet, scene, _stack, editor = _editor()
    assert editor.editing_cell_rect() is None
    assert editor.editing_overlay_nodes() == []

    scene.select_cell(1, 2)
    assert editor.begin_edit()
    assert editor.editing_cell_rect() == scene.cell_rect(1, 2)
    assert editor.editing_display() == "beta|"
    assert editor.status_text() == "Editing R2C3: beta|"

    pytest.importorskip("gpui_toolkit")
    nodes = editor.editing_overlay_nodes()
    assert [node.id for node in nodes] == ["ws-edit-cell", "ws-edit-text"]
    assert nodes[0].hit_id == "cell:1:2"
    assert nodes[1].hit_id == "cell:1:2"
    assert nodes[1].content == "beta|"
    assert sheet.columns[2].get(1) == "beta"
