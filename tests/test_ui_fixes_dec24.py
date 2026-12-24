"""Regression tests for the 2026-12-24 live/UI sweep."""

from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from graphmatrix.core.model import (
    ColumnType,
    Graph,
    PlotSpec,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.ui.actions import key_sequence


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _project_with_blank_and_data() -> tuple[Project, Worksheet]:
    project = Project("Shielding")
    blank = project.add_workbook(Workbook("Book1"))
    blank.add_sheet(Worksheet("Sheet1").populate_default_columns(rows=50))
    book = project.add_workbook(Workbook("Shielding"))
    sheet = book.add_sheet(Worksheet("PMo-MX"))
    x = np.linspace(8.0, 12.0, 201)
    y = (
        10.0 * np.exp(-((x - 9.5) ** 2) / 0.05)
        + 4.0 * np.exp(-((x - 10.8) ** 2) / 0.09)
        + 2.0 * np.exp(-((x - 11.5) ** 2) / 0.04)
    )
    sheet.add_column("freq_GHz", ColumnType.X, x)
    sheet.add_column("SE_total_dB", ColumnType.Y, y)
    return project, sheet


# -- tab switching / closing must never create orphan panels -----------------


def test_tab_switching_and_closing_leave_no_orphan_panels(qapp):
    from graphmatrix.ui.main_window import MainWindow

    window = MainWindow()
    window.confirm_on_close = False
    try:
        window._action_sample_data()
        window._action_add_graph()
        window._action_add_graph()
        QApplication.processEvents()
        panels = []
        for view in window._views.values():
            if hasattr(view, "plot_panel"):
                panels.extend([view.plot_panel, view.group_axis])
        assert panels

        for _ in range(2):
            for index in range(window.tabs.count()):
                window.tabs.setCurrentIndex(index)
                QApplication.processEvents()
                for panel in panels:
                    # Only the active graph's panels may be visible; detached
                    # ones must be hidden, never popped out as windows.
                    if panel.isWindow():
                        assert not panel.isVisible()

        window._close_all_tabs()
        QApplication.processEvents()
        assert not any(panel.isVisible() for panel in panels)
        orphans = [
            w
            for w in QApplication.topLevelWidgets()
            if w is not window and w.isVisible() and w in panels
        ]
        assert orphans == []
    finally:
        window.close()


# -- analysis dialogs default to real data / active graph --------------------


def test_analysis_dialogs_skip_blank_default_sheet(qapp):
    from graphmatrix.ui.analysis_dialogs import (
        DeconvolutionDialog,
        DescriptiveDialog,
        FitDialog,
        PeaksDialog,
        RegressionDialog,
        SignalDialog,
        SlopeDialog,
        StatisticsDialog,
    )

    project, sheet = _project_with_blank_and_data()
    for cls in (
        DescriptiveDialog,
        RegressionDialog,
        FitDialog,
        PeaksDialog,
        DeconvolutionDialog,
        SignalDialog,
        SlopeDialog,
        StatisticsDialog,
    ):
        dialog = cls(project)
        try:
            assert dialog.sheet() is sheet, cls.__name__
        finally:
            dialog.close()

    peaks = PeaksDialog(project)
    try:
        assert peaks.x_combo.currentData() == "freq_GHz"
        assert peaks.y_combo.currentData() == "SE_total_dB"
        result = peaks.run()
        assert result.summary["Peaks"] >= 2
        assert all(np.isfinite(float(row[4])) for row in result.tables["Peaks"][1:])
    finally:
        peaks.close()

    signal = SignalDialog(project)
    try:
        result = signal.run()
        assert result.title == "Savitzky-Golay Smoothing"
        assert "Smoothed" in result.curves
    finally:
        signal.close()


def test_analysis_preferences_use_active_graph_sheet_and_columns(qapp):
    from graphmatrix.ui.analysis_dialogs import PeaksDialog
    from graphmatrix.ui.main_window import MainWindow

    window = MainWindow()
    window.confirm_on_close = False
    try:
        _project, sheet = _project_with_blank_and_data()
        # Replace the seeded demo project content with our shielding-like one.
        window._set_project(_project, path=None)
        graph = Graph("PMo-MX SE")
        graph.first_layer.add_plot(
            PlotSpec("Shielding/PMo-MX", "freq_GHz", "SE_total_dB")
        )
        window.project.add_graph(graph)
        window.project_panel.set_project(window.project)
        window._open_graph_tab(graph)
        prefs = window._analysis_preferences()
        assert prefs["preferred_sheet"] is sheet
        assert prefs["preferred_x"] == "freq_GHz"
        assert prefs["preferred_y"] == "SE_total_dB"
        dialog = PeaksDialog(window.project, window, **prefs)
        try:
            assert dialog.sheet() is sheet
            assert dialog.x_combo.currentData() == "freq_GHz"
            assert dialog.y_combo.currentData() == "SE_total_dB"
        finally:
            dialog.close()
    finally:
        window.close()


def test_signal_dialog_baseline_operation_and_controls_agree(qapp):
    from graphmatrix.ui.analysis_dialogs import SignalDialog

    project, _sheet = _project_with_blank_and_data()
    dialog = SignalDialog(project)
    try:
        dialog.operation.setCurrentText("Baseline (ALS)")
        assert dialog.baseline_method.currentText() == "ALS"
        assert dialog.lam.isEnabled() is True
        result = dialog.run()
        assert "ALS" in result.title

        dialog.operation.setCurrentText("Baseline (linear)")
        assert dialog.baseline_method.currentText() == "Linear"
        assert dialog.lam.isEnabled() is False
        result = dialog.run()
        assert result.title == "Linear Baseline"

        # Changing the method control updates the operation rather than
        # leaving the two controls disagreeing.
        dialog.baseline_method.setCurrentText("Median")
        assert dialog.operation.currentText() == "Baseline (median)"
        assert dialog.run().title == "Baseline (median)"
    finally:
        dialog.close()


def test_fit_dialog_with_yerr_and_region_does_not_raise(qapp):
    from graphmatrix.ui.analysis_dialogs import FitDialog

    project = Project("FitProject")
    blank = project.add_workbook(Workbook("Book1"))
    blank.add_sheet(Worksheet("Sheet1").populate_default_columns())
    book = project.add_workbook(Workbook("Data"))
    sheet = book.add_sheet(Worksheet("S"))
    x = np.linspace(0, 10, 100)
    y = 2.0 * np.exp(-x / 2.0) + 1.0
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, y)
    sheet.add_column("YErr", ColumnType.YERR, np.full_like(x, 0.05))

    dialog = FitDialog(project)
    try:
        assert dialog.sheet() is sheet
        dialog.model_combo.setCurrentText("Exponential Decay")
        dialog.yerr_combo.setCurrentIndex(dialog.yerr_combo.findData("YErr"))
        dialog.x_min_edit.setText("2")
        dialog.x_max_edit.setText("8")
        result = dialog.run()
        assert result.summary["R²"] > 0.999
        assert "Fit region" in result.summary
        assert result.summary["N"] == 60.0
    finally:
        dialog.close()


# -- annotations are editable/removable / save-reload ------------------------


def test_annotations_offset_on_repeat_and_remove_through_editor_ui(qapp, tmp_path):
    from graphmatrix.core.commands import ApplyJournalPresetCommand  # noqa: F401
    from graphmatrix.ui.main_window import MainWindow
    from graphmatrix.ui.widgets import CollapsibleSection

    window = MainWindow()
    window.confirm_on_close = False
    try:
        window._action_sample_data()
        window._action_add_graph()
        view = window._active_graph_view
        graph = view.graph
        assert isinstance(view.group_ann, CollapsibleSection)

        window._add_annotation_to_active_graph("first")
        window._add_annotation_to_active_graph("second")
        assert len(graph.annotations) == 2
        positions = [(a.x, a.y) for a in graph.annotations]
        assert positions[0] != positions[1]
        assert view.ann_list.count() == 2

        view.ann_list.setCurrentRow(0)
        selected = view._selected_annotation()
        assert selected is graph.annotations[0]
        assert view.remove_ann_button.isEnabled()
        view.remove_annotation()
        assert len(graph.annotations) == 1
        assert graph.annotations[0].text == "second"
        window.commands.undo()
        assert len(graph.annotations) == 2
        # Remove again for the save/reload check.
        view.ann_list.setCurrentRow(1)
        view.remove_annotation()
        assert [a.text for a in graph.annotations] == ["first"]

        path = tmp_path / "annotated.rsproj"
        window.project.save(path)
        restored = Project.open(path)
        restored_graph = restored.graph(graph.name)
        assert [a.text for a in restored_graph.annotations] == ["first"]
    finally:
        window.close()


# -- IPC: invalid shortcut / failed open ------------------------------------


def test_ipc_set_shortcut_rejects_invalid_sequences(qapp):
    from graphmatrix.core.ipc import IpcBridge
    from graphmatrix.ui.main_window import MainWindow

    window = MainWindow()
    window.confirm_on_close = False
    bridge = IpcBridge(window)
    try:
        registry = window.registry
        default = registry.action("export.graph").shortcut()
        for bad in ("NotAKey", "Ctrl+NotAKey", "Ctrl+Shift", "Ctrl+", "Foo+Bar"):
            with pytest.raises(ValueError):
                bridge._op_set_shortcut({"action_id": "export.graph", "shortcut": bad})
            assert registry.action("export.graph").shortcut() == default
            assert registry.shortcut_list("export.graph") == [
                key_sequence("Ctrl+E").toString(
                    __import__(
                        "PySide6.QtGui", fromlist=["QKeySequence"]
                    ).QKeySequence.SequenceFormat.NativeText
                )
            ]

        res = bridge._op_set_shortcut(
            {"action_id": "export.graph", "shortcut": "Ctrl+Alt+E"}
        )
        assert res["action"]["shortcuts"] == [
            key_sequence("Ctrl+Alt+E").toString(
                __import__(
                    "PySide6.QtGui", fromlist=["QKeySequence"]
                ).QKeySequence.SequenceFormat.NativeText
            )
        ]
        with pytest.raises(ValueError, match="already used"):
            bridge._op_set_shortcut(
                {"action_id": "export.graph", "shortcut": "Ctrl+Shift+P"}
            )
        cleared = bridge._op_set_shortcut({"action_id": "export.graph", "shortcut": ""})
        assert cleared["action"]["shortcuts"] == []
        bridge._op_reset_shortcut({"action_id": "export.graph"})
        assert registry.action("export.graph").shortcut() == default
    finally:
        bridge.close()
        registry.reset_all_shortcuts()
        window.close()


def test_ipc_failed_open_keeps_old_project_and_tabs_and_clean_success(qapp, tmp_path):
    from graphmatrix.core.ipc import IpcBridge
    from graphmatrix.ui.main_window import MainWindow

    window = MainWindow()
    window.confirm_on_close = False
    bridge = IpcBridge(window)
    try:
        window._action_sample_data()
        window._action_add_graph()
        QApplication.processEvents()
        old_project = window.project
        old_path = window._path
        graph_tabs_before = [
            window.tabs.widget(i).__class__.__name__ for i in range(window.tabs.count())
        ]
        assert "GraphView" in graph_tabs_before

        bad = tmp_path / "bad.rsproj"
        bad.write_text("not a zip project", encoding="utf-8")
        with pytest.raises(ValueError):
            bridge._op_open({"path": str(bad), "force": True})
        assert window.project is old_project
        assert window._path == old_path
        assert [
            window.tabs.widget(i).__class__.__name__ for i in range(window.tabs.count())
        ] == graph_tabs_before

        with pytest.raises(FileNotFoundError):
            bridge._op_open({"path": str(tmp_path / "missing.rsproj"), "force": True})
        assert window.project is old_project

        other = Project("Other")
        other.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
        other_path = tmp_path / "other.rsproj"
        other.save(other_path)
        result = bridge._op_open({"path": str(other_path), "force": True})
        assert result["opened"] == str(other_path)
        assert window.project.name == "Other"
        assert not any(
            w.isVisible()
            for w in QApplication.topLevelWidgets()
            if w is not window and w.__class__.__name__ == "QWidget"
        )
    finally:
        bridge.close()
        window.close()
