"""Worksheet row/column controls: header “+”, insert/delete, undo."""

from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QTableWidgetSelectionRange

from graphmatrix.core.commands import CommandStack
from graphmatrix.core.model import ColumnType, Worksheet
from graphmatrix.ui.actions import key_sequence


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make_view():
    from graphmatrix.ui.worksheet_view import WorksheetView

    sheet = Worksheet("Sheet1")
    sheet.add_column("X1", ColumnType.X, np.array([0, 1, 2]))
    sheet.add_column("Y1", ColumnType.Y, np.array([10.0, 20.0, 30.0]))
    commands = CommandStack()
    view = WorksheetView(sheet, commands, "Book1/Sheet1")
    return sheet, commands, view


# -- model: inserting blanks must not corrupt integer columns ----------------


def test_insert_blanks_promotes_integers_to_nan():
    sheet = Worksheet("S")
    sheet.add_column("X1", ColumnType.X, np.array([0, 1, 2]))
    sheet.add_column("T", ColumnType.TEXT, ["a", "b", "c"])

    sheet.insert_rows(1, 2)
    x = sheet.column("X1")
    assert x.dtype == np.float64
    assert np.isnan(x.data[1]) and np.isnan(x.data[2])
    assert sheet.column("T").values == ["a", "", "", "b", "c"]

    sheet.delete_rows(1, 2)
    assert sheet.column("X1").values == [0.0, 1.0, 2.0]
    assert sheet.column("T").values == ["a", "b", "c"]


def test_ensure_rows_uses_real_blanks():
    sheet = Worksheet("S")
    sheet.add_column("Y1", ColumnType.Y, np.array([1, 2]))
    sheet.ensure_rows(4)
    assert sheet.num_rows == 4
    assert np.isnan(sheet.column("Y1").data[2])
    assert np.isnan(sheet.column("Y1").data[3])


# -- header “+” --------------------------------------------------------------


def test_header_plus_appends_a_column(qapp):
    sheet, commands, view = make_view()
    assert view.add_column_button.text() == "+"
    assert "column" in view.add_column_button.toolTip().lower()

    view.add_column_button.click()
    assert sheet.column_names == ["X1", "Y1", "Y2"]
    commands.undo()
    assert sheet.column_names == ["X1", "Y1"]
    view.deleteLater()


def test_header_plus_visible_on_empty_sheet(qapp):
    # Regression: with no columns the horizontal header collapsed to height 0,
    # clipping the “+” button and leaving no visible way to add a first column.
    from graphmatrix.ui.worksheet_view import WorksheetView

    view = WorksheetView(Worksheet("Empty"), CommandStack(), "Book1/Empty")
    view.resize(700, 400)
    view.show()
    qapp.processEvents()
    header = view.table.horizontalHeader()
    assert header.height() >= view.add_column_button.height()
    assert view.add_column_button.isVisible()
    view.add_column_button.click()
    assert view.sheet.num_columns == 1
    assert view.sheet.columns[0].col_type == ColumnType.X  # first column is X
    assert view.sheet.num_rows == 50  # starts typeable, not a single row
    view.add_column_button.click()
    assert view.sheet.columns[1].col_type == ColumnType.Y  # later columns are Y
    view.close()
    view.deleteLater()


def test_header_plus_sits_after_the_last_header(qapp):
    _sheet, _commands, view = make_view()
    view.resize(700, 400)
    view.show()
    qapp.processEvents()
    view._position_add_column_button()
    first_x = view.add_column_button.x()
    assert first_x > 0
    assert view.add_column_button.isVisible()

    view.append_column()
    view.populate()
    qapp.processEvents()
    view._position_add_column_button()
    assert view.add_column_button.x() > first_x
    view.close()
    view.deleteLater()


# -- rows --------------------------------------------------------------------


def test_header_ctrl_shift_click_selects_multiple_columns(qapp):
    from PySide6.QtCore import Qt

    _sheet, _commands, view = make_view()
    view.append_column()  # X1, Y1, Y2
    view.populate()  # the main window does this on command execution
    view.show()
    qapp.processEvents()
    plain = Qt.KeyboardModifier.NoModifier
    view._on_header_clicked(0, plain)
    assert view._selected_column_indices() == [0]
    view._on_header_clicked(2, Qt.KeyboardModifier.ControlModifier)
    assert view._selected_column_indices() == [0, 2]
    view._on_header_clicked(2, Qt.KeyboardModifier.ControlModifier)  # toggle off
    assert view._selected_column_indices() == [0]
    view._on_header_clicked(2, Qt.KeyboardModifier.ShiftModifier)
    assert view._selected_column_indices() == [0, 1, 2]
    view.close()
    view.deleteLater()


def test_plot_columns_plots_only_y_columns(qapp):
    sheet, _commands, view = make_view()
    view.append_column()
    plotted: list[str] = []
    view.plot_column_requested.connect(plotted.append)
    view._plot_columns(sheet.columns)  # X1, Y1, Y2 -> plot the two Ys
    assert plotted == ["Y1", "Y2"]
    view.deleteLater()


def test_editing_last_row_extends_sheet(qapp):
    sheet, _commands, view = make_view()
    assert sheet.num_rows == 3
    view.table.item(2, 1).setText("99")  # last row -> grow by another block
    qapp.processEvents()
    assert sheet.num_rows >= 53
    assert sheet.column("Y1").float_data()[2] == 99.0
    view.close()
    view.deleteLater()


def test_row_append_insert_delete_and_undo(qapp):
    sheet, commands, view = make_view()

    view.append_row()
    assert sheet.num_rows == 4
    assert np.isnan(sheet.column("X1").data[3])
    commands.undo()
    assert sheet.num_rows == 3

    view.table.selectRow(1)
    view.insert_rows_below()
    assert sheet.num_rows == 4
    assert np.isnan(sheet.column("X1").data[2])
    commands.undo()
    assert sheet.num_rows == 3

    view.table.selectRow(1)
    view.delete_selected_rows()
    assert sheet.num_rows == 2
    commands.undo()
    assert sheet.num_rows == 3
    view.populate()
    assert view.table.rowCount() == 3
    view.deleteLater()


# -- columns -----------------------------------------------------------------


def test_main_window_sheet_actions_and_shortcuts(qapp):
    from graphmatrix.ui.main_window import MainWindow

    window = MainWindow()
    window.confirm_on_close = False
    try:
        window._action_sample_data()
        sheet = window.project.workbooks[0].sheets[0]
        window._open_sheet_tab(sheet)
        view = window._active_sheet_view()
        assert view is not None

        rows, columns = sheet.num_rows, sheet.num_columns
        window._action_add_row()
        assert sheet.num_rows == rows + 1
        window.commands.undo()

        window._action_add_column()
        assert sheet.num_columns == columns + 1
        window.commands.undo()

        view.table.selectRow(1)
        window._action_insert_row_above()
        assert sheet.num_rows == rows + 1
        window.commands.undo()

        view.table.selectRow(1)
        window._action_delete_rows()
        assert sheet.num_rows == rows - 1
        window.commands.undo()

        view.table.clearSelection()
        view.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 2, 1), True)
        window._action_delete_columns()
        assert sheet.num_columns == 0
        window.commands.undo()
        assert sheet.column_names == ["X1", "Y1"]

        assert window.registry.action("data.add_row").shortcut() == key_sequence(
            "Ctrl+Alt+N"
        )
        assert window.registry.action("data.delete_columns").shortcut() == key_sequence(
            "Ctrl+Alt+Shift+-"
        )
        menu = window._rows_cols_menu
        assert [a.text() for a in menu.actions()][:2] == [
            "Add Row at End",
            "Add Column at End",
        ]
    finally:
        window.close()


def test_column_insert_left_right_and_delete(qapp):
    sheet, commands, view = make_view()

    view.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 2, 0), True)
    view.insert_column_left()
    assert sheet.column_names == ["Y2", "X1", "Y1"]
    commands.undo()
    assert sheet.column_names == ["X1", "Y1"]

    view.table.clearSelection()
    view.table.setRangeSelected(QTableWidgetSelectionRange(0, 1, 2, 1), True)
    view.insert_column_right()
    assert sheet.column_names == ["X1", "Y1", "Y2"]
    commands.undo()
    assert sheet.column_names == ["X1", "Y1"]

    # Deleting two selected columns is one undoable step.
    view.table.clearSelection()
    view.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 2, 1), True)
    view.delete_selected_columns()
    assert sheet.column_names == []
    commands.undo()
    assert sheet.column_names == ["X1", "Y1"]
    view.deleteLater()


def test_fill_column_generates_a_range_with_an_expression(qapp, monkeypatch):
    """Range + expression fills a column and is one undoable step."""
    from graphmatrix.core.model import FormulaError, generate_values
    from graphmatrix.ui import worksheet_view

    # The generator itself: default expression is x, i.e. the range, stop included.
    np.testing.assert_allclose(generate_values(0, 4, 1), [0.0, 1.0, 2.0, 3.0, 4.0])
    np.testing.assert_allclose(
        generate_values(0, 4, 1, "x**2"), [0.0, 1.0, 4.0, 9.0, 16.0]
    )
    np.testing.assert_allclose(
        generate_values(0, 30, 10, "sin(x)"), np.sin([0, 10, 20, 30])
    )
    np.testing.assert_allclose(generate_values(0, 1, 0.1), np.linspace(0, 1, 11))
    np.testing.assert_allclose(generate_values(3, 0, -1), [3.0, 2.0, 1.0, 0.0])
    np.testing.assert_allclose(generate_values(5, 5, 1), [5.0])
    with pytest.raises(FormulaError, match="step must not be zero"):
        generate_values(0, 10, 0)
    with pytest.raises(FormulaError, match="is empty"):
        generate_values(0, 10, -1)
    with pytest.raises(FormulaError, match="unknown name"):
        generate_values(0, 4, 1, "bogus")

    # The dialog round-trips what it shows; the stop value is included.
    dialog = worksheet_view.GenerateValuesDialog("Y1")
    dialog.stop.setValue(3.0)
    dialog.expression.setText("2*x+1")
    assert dialog.values().tolist() == [1.0, 3.0, 5.0, 7.0]
    dialog.expression.setText("bogus")
    assert "unknown name" in dialog.preview.text()

    # The menu action fills the column through a single undoable command.
    sheet, commands, view = make_view()
    column = sheet.column("Y1")

    class Stub:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def exec(self) -> int:
            return 1

        def values(self) -> np.ndarray:
            return np.array([0.0, 1.0, 4.0])

    monkeypatch.setattr(worksheet_view, "GenerateValuesDialog", Stub)
    view._fill_column(column)
    assert column.float_data().tolist() == [0.0, 1.0, 4.0]
    assert len(sheet.column("X1")) == 3  # other columns untouched
    commands.undo()
    assert column.float_data().tolist() == [10.0, 20.0, 30.0]
    view.deleteLater()


def test_set_formula_dialog_shows_status_and_applies(qapp, monkeypatch):
    """Set Formula reports valid/invalid input live, like the fill dialog."""
    from graphmatrix.ui import worksheet_view

    sheet, commands, view = make_view()
    column = sheet.column("Y1")

    dialog = worksheet_view.FormulaDialog(sheet, column)
    dialog.expression.setText("2*X1+1")
    assert dialog.preview.text() == "3 value(s): 1, 3, 5"
    dialog.expression.setText("bogus")
    assert "⚠" in dialog.preview.text() and "unknown name" in dialog.preview.text()
    dialog.expression.setText("X1[99]")
    assert "⚠" in dialog.preview.text()
    dialog.expression.setText("3*X1")
    assert dialog.preview.text() == "3 value(s): 0, 3, 6"

    class Stub:
        def __init__(self, *_args, **_kwargs) -> None:
            class Expression:
                def text(self) -> str:
                    return "2*X1+1"

            self.expression = Expression()

        def exec(self) -> int:
            return 1

        def values(self) -> np.ndarray:
            return np.array([1.0, 3.0, 5.0])

    monkeypatch.setattr(worksheet_view, "FormulaDialog", Stub)
    view._set_formula(column)
    assert column.float_data().tolist() == [1.0, 3.0, 5.0]
    assert column.formula == "2*X1+1"
    commands.undo()
    assert column.float_data().tolist() == [10.0, 20.0, 30.0]
    assert column.formula == ""
    view.deleteLater()
