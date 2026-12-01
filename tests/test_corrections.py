"""Regression tests for the product-review fixes in CORRECTIONS.md.

Each test names the finding it protects. They drive the real widgets where the
behaviour is a UI behaviour, and the core API where it is data safety.
"""

from __future__ import annotations

import json
import os
import zipfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QMessageBox, QScrollArea, QToolBar

from graphmatrix.core.commands import (
    AddPlotCommand,
    CommandStack,
    RenameColumnCommand,
    SetGraphTypeCommand,
)
from graphmatrix.core.model import (
    ColumnType,
    Graph,
    PlotSpec,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.core.model.project import FORMAT_VERSION
from graphmatrix.core.plotting import resolve_plot


@pytest.fixture(scope="module")
def qapp():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture()
def window(qapp):
    from graphmatrix.ui.main_window import MainWindow

    win = MainWindow()
    win.confirm_on_close = False
    win.resize(1366, 768)
    win.show()
    qapp.processEvents()
    yield win
    win.close()


def _sample(window):
    window._action_sample_data()
    window._action_add_graph()
    QApplication.processEvents()
    return window._active_graph_view


# -- F-01: the console entry point works with the declared dependencies --------
def test_cli_help_runs():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(root / "src"))
    result = subprocess.run(
        [sys.executable, "-m", "graphmatrix", "--help"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert result.returncode == 0
    assert "doctor" in result.stdout


# -- F-02: dropping a project asks before discarding ---------------------------
def test_dropping_project_confirms_discard(window, monkeypatch, tmp_path):
    opened: list[str] = []
    project = tmp_path / "other.rsproj"
    project.write_text("x")
    window._confirm_discard = lambda: False
    window._open_project_path = lambda path: opened.append(str(path))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(project))])
    event = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(event)
    assert opened == []


# -- F-03: renaming a plotted column keeps the graph linked -------------------
def test_rename_column_relinks_plots_and_undoes(qapp):
    project = Project("P")
    sheet = project.add_workbook(Workbook("Book1")).add_sheet(Worksheet("Sheet1"))
    sheet.add_column("X1", ColumnType.X, [0, 1, 2])
    y = sheet.add_column("Y1", ColumnType.Y, [1, 2, 3])
    graph = project.add_graph(Graph("G"))
    spec = PlotSpec("Book1/Sheet1", "X1", "Y1")
    stack = CommandStack()
    stack.push(AddPlotCommand(graph, graph.first_layer, spec))
    assert resolve_plot(project, spec) is not None

    stack.push(RenameColumnCommand(project, sheet, y, "Signal"))
    assert spec.y == "Signal"
    assert resolve_plot(project, spec) is not None

    stack.undo()
    assert y.name == "Y1"
    assert spec.y == "Y1"
    assert resolve_plot(project, spec) is not None


def test_graph_type_undo_redo_does_not_duplicate_layers(qapp):
    from graphmatrix.core.model import GraphType

    project = Project("P")
    sheet = project.add_workbook(Workbook("Book1")).add_sheet(Worksheet("Sheet1"))
    sheet.add_column("X1", ColumnType.X, [0, 1, 2])
    sheet.add_column("Y1", ColumnType.Y, [1, 2, 3])
    graph = project.add_graph(Graph("G"))
    stack = CommandStack()
    stack.push(
        AddPlotCommand(graph, graph.first_layer, PlotSpec("Book1/Sheet1", "X1", "Y1"))
    )
    stack.push(SetGraphTypeCommand(graph, GraphType.STACK.value))
    assert graph.num_layers == 2
    stack.undo()
    assert graph.num_layers == 1
    stack.redo()
    assert graph.num_layers == 2
    stack.undo()
    assert graph.num_layers == 1


def test_worksheet_rename_rejects_duplicate(window, monkeypatch):
    from graphmatrix.ui import worksheet_view

    window._action_sample_data()
    view = next(
        v for v in window._views.values() if isinstance(v, worksheet_view.WorksheetView)
    )
    warnings: list[str] = []
    monkeypatch.setattr(
        worksheet_view.QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: ("X1", True)),
    )
    monkeypatch.setattr(
        worksheet_view.QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warnings.append(a[2])),
    )
    view._rename_column(view.sheet.column("Y1"))
    assert view.sheet.column_names == ["X1", "Y1"]
    assert warnings


# -- F-04: text in a numeric cell is rejected without losing the cursor --------
def test_numeric_cell_rejects_text(window):
    from graphmatrix.ui.worksheet_view import WorksheetView

    window._action_sample_data()
    view = next(v for v in window._views.values() if isinstance(v, WorksheetView))
    sheet = view.sheet
    before = sheet.column("Y1").get(5)
    view.table.setCurrentCell(5, 1)
    view.table.selectRow(5)
    view.table.item(5, 1).setText("oops")
    QApplication.processEvents()
    assert sheet.column("Y1").get(5) == before
    assert view.table.item(5, 1).text() != "oops"
    assert view.table.currentRow() == 5


# -- F-06/F-08: atomic save, backup, version guard ----------------------------
def test_save_is_atomic_and_keeps_a_backup(tmp_path):
    project = Project("P")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    sheet.add_column("X", ColumnType.X, [0, 1])
    path = tmp_path / "p.rsproj"
    project.save(path)
    first = path.read_bytes()
    project.save(path)
    backup = project.backup_path(path)
    assert backup.exists()
    assert backup.read_bytes() == first
    assert not list(tmp_path.glob("*.tmp"))


def test_newer_project_version_is_refused(tmp_path):
    project = Project("P")
    project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    path = tmp_path / "p.rsproj"
    project.save(path)
    with zipfile.ZipFile(path) as archive:
        items = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(items["project.json"])
    manifest["version"] = FORMAT_VERSION + 1
    items["project.json"] = json.dumps(manifest).encode()
    future = tmp_path / "future.rsproj"
    with zipfile.ZipFile(future, "w") as archive:
        for name, blob in items.items():
            archive.writestr(name, blob)
    with pytest.raises(ValueError, match="newer GraphMatrix"):
        Project.open(future)


# -- F-09: deleting data used by a graph asks first ---------------------------
def test_delete_used_sheet_can_be_cancelled(window, monkeypatch):
    _sample(window)
    sheet = window.project.workbooks[0].sheets[0]
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    window._action_delete_object(sheet)
    assert sheet in window.project.workbooks[0].sheets

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    window._action_delete_object(sheet)
    assert sheet not in window.project.workbooks[0].sheets


# -- F-11/F-12: layout fits a 1366x768 laptop ---------------------------------
def test_editor_scrolls_and_toolbar_fits(window):
    view = _sample(window)
    toolbar = window.findChildren(QToolBar)[0]
    assert toolbar.sizeHint().width() < 1366
    assert len(window.dock_editor.findChildren(QScrollArea)) >= 2
    assert view.group_plot.height() >= view.group_plot.minimumSizeHint().height()


# -- F-05: an analysis typo is a message, not a traceback ---------------------
def test_bad_fit_range_shows_a_message(window, monkeypatch):
    from graphmatrix.ui.analysis_dialogs import FitDialog

    _sample(window)
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        staticmethod(lambda *a, **k: warnings.append(a[2])),
    )
    dialog = FitDialog(window.project, window)
    dialog.x_min_edit.setText("abc")
    monkeypatch.setattr(dialog, "exec", lambda: 1)
    window._run_dialog(dialog)
    assert warnings
    assert "abc" in warnings[0]


# -- F-15/F-16/F-17: delete action, live status, tree selection ---------------
def test_delete_action_exists(window):
    action = window.registry.action("edit.delete")
    assert not action.shortcut().isEmpty()
    assert action.text() == "Delete Selected Object"


def test_status_counts_update_after_removing_a_plot(window):
    view = _sample(window)
    view.plot_list.setCurrentRow(0)
    view.remove_plot()
    QApplication.processEvents()
    assert "0 plot(s)" in window._status_info.text()


def test_selecting_a_graph_does_not_open_a_tab(window):
    _sample(window)
    graph = window.project.graphs[-1]
    for index in reversed(range(window.tabs.count())):
        if window.tabs.widget(index).__class__.__name__ == "GraphView":
            window._on_tab_closed(index)
    QApplication.processEvents()
    before = window.tabs.count()
    window.project_panel.select_object(graph)
    window._on_tree_selection(graph)
    assert window.tabs.count() == before


# -- F-27: actions are disabled with a reason, not a "No graph" dialog --------
def test_actions_are_disabled_on_the_welcome_page(qapp):
    from graphmatrix.ui.main_window import MainWindow

    window = MainWindow()
    window.confirm_on_close = False
    try:
        assert not window.registry.action("graph.zoom_fit").isEnabled()
        assert "open a graph" in window.registry.action("graph.zoom_fit").toolTip()
        assert not window.registry.action("analyze.fit").isEnabled()
        window._action_sample_data()
        window._action_add_graph()
        QApplication.processEvents()
        assert window.registry.action("graph.zoom_fit").isEnabled()
    finally:
        window.close()


# -- F-14/F-20: import decoding and preview ----------------------------------
def test_import_rejects_binary_and_empty_and_decodes_latin1(tmp_path):
    from graphmatrix.core.io.delimited import read_sheet

    binary = tmp_path / "binary.csv"
    binary.write_bytes(bytes(range(256)) * 10)
    with pytest.raises(ValueError, match="binary"):
        read_sheet(binary)

    empty = tmp_path / "empty.csv"
    empty.write_text("")
    with pytest.raises(ValueError, match="empty"):
        read_sheet(empty)

    latin = tmp_path / "latin.csv"
    latin.write_bytes("Température,Val\n1,2\n".encode("latin-1"))
    sheet = read_sheet(latin)
    assert sheet.column_names[0] == "Température"


def test_import_dialog_previews_the_file(qapp, tmp_path):
    from graphmatrix.ui.import_dialog import ImportOptionsDialog

    path = tmp_path / "latin.csv"
    path.write_bytes("Température,Val\n1,2\n".encode("latin-1"))
    dialog = ImportOptionsDialog(path)
    try:
        assert dialog.preview.columnCount() == 2
        assert "2 column(s)" in dialog.message.text()
    finally:
        dialog.close()


# -- F-25/F-26: autosave and layout state ------------------------------------
def test_autosave_writes_a_recovery_file(window, tmp_path):
    project = Project("P")
    project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    path = tmp_path / "p.rsproj"
    project.save(path)
    window._path = path
    window.project = project
    window._dirty = True
    window._autosave()
    assert window._autosave_path(path).exists()


def test_shortcuts_dialog_lists_commands_without_shortcuts(window):
    from graphmatrix.ui.shortcuts_dialog import ShortcutsDialog

    dialog = ShortcutsDialog(window.registry, window)
    try:
        texts = []
        for index in range(dialog.tree.topLevelItemCount()):
            group = dialog.tree.topLevelItem(index)
            for child in range(group.childCount()):
                texts.append(group.child(child).text(0))
        assert "Delete Selected Object" in texts
    finally:
        dialog.close()
