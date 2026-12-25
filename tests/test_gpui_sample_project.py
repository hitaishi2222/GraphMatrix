"""Structure of the enriched default GPUI sample project."""

from __future__ import annotations

import numpy as np
import pytest

from graphmatrix.core.model import ColumnType
from graphmatrix.gpui.document import EditorState, _sample_project


def _assert_numeric_finite(column, rows: int) -> np.ndarray:
    assert len(column) == rows
    assert column.formula == ""
    assert column.dtype.kind in "fiu"
    values = np.asarray(column.data, dtype=float)
    assert values.shape == (rows,)
    assert np.all(np.isfinite(values))
    return values


def test_book1_sheet1_remains_the_stable_damped_response_sheet():
    project = _sample_project()
    assert [book.name for book in project.workbooks] == ["Book1", "Book2"]
    book = project.workbooks[0]
    assert [sheet.name for sheet in book.sheets] == ["Sheet1", "Peaks"]

    sheet = project.sheet("Book1/Sheet1")
    assert sheet is not None
    assert sheet is book.sheets[0]
    assert sheet.num_rows == 240
    assert sheet.column_names == ["X", "Signal", "Reference"]

    columns = {column.name: column for column in sheet.columns}
    assert columns["X"].col_type is ColumnType.X
    assert columns["X"].units == ""
    for name in ("Signal", "Reference"):
        assert columns[name].col_type is ColumnType.Y
        assert columns[name].units == "a.u."

    x = _assert_numeric_finite(columns["X"], 240)
    signal = _assert_numeric_finite(columns["Signal"], 240)
    reference = _assert_numeric_finite(columns["Reference"], 240)
    np.testing.assert_allclose(x, np.linspace(0.0, 10.0, 240))
    # A damped oscillation: non-constant, crosses zero and loses amplitude.
    assert np.ptp(signal) > 0.5
    assert np.any(signal > 0.0) and np.any(signal < 0.0)
    assert np.max(np.abs(signal[:60])) > np.max(np.abs(signal[-60:]))
    assert np.ptp(reference) > 0.5
    assert np.any(reference > 0.0) and np.any(reference < 0.0)


def test_peaks_sheet_has_48_calibration_rows_and_four_columns():
    project = _sample_project()
    peaks = project.sheet("Book1/Peaks")
    assert peaks is not None
    assert peaks.num_rows == 48
    assert peaks.column_names == ["X", "Height", "FWHM", "Area"]
    assert peaks.column("X").col_type is ColumnType.X
    for name in ("Height", "FWHM", "Area"):
        assert peaks.column(name).col_type is ColumnType.Y

    data = {column.name: _assert_numeric_finite(column, 48) for column in peaks.columns}
    assert np.all(np.diff(data["X"]) > 0.0)
    for name in ("Height", "FWHM", "Area"):
        assert np.all(data[name] > 0.0)
    # Area is derived from the peak height and width, so it must also vary.
    assert np.ptp(data["Area"]) > 1.0


def test_book2_spectrum_has_1024_points_and_gaussian_peaks():
    project = _sample_project()
    book = project.workbook("Book2")
    assert book is not None
    assert [sheet.name for sheet in book.sheets] == ["Spectrum"]
    spectrum = project.sheet("Book2/Spectrum")
    assert spectrum is not None
    assert spectrum.num_rows == 1024
    assert spectrum.column_names == ["Frequency", "Amplitude"]
    assert spectrum.column("Frequency").col_type is ColumnType.X
    assert spectrum.column("Amplitude").col_type is ColumnType.Y

    frequency = _assert_numeric_finite(spectrum.column("Frequency"), 1024)
    amplitude = _assert_numeric_finite(spectrum.column("Amplitude"), 1024)
    assert np.all(np.diff(frequency) > 0.0)
    # Four isolated resonances rise clearly above the baseline ripple.
    local_peaks = np.count_nonzero(
        (amplitude[1:-1] > amplitude[:-2])
        & (amplitude[1:-1] > amplitude[2:])
        & (amplitude[1:-1] > 0.5)
    )
    assert local_peaks >= 3
    assert np.max(amplitude) > 1.0


def test_sample_graphs_keep_graph1_and_add_calibration_curve():
    project = _sample_project()
    assert [graph.name for graph in project.graphs] == ["Graph1", "Calibration curve"]

    graph1 = project.graphs[0]
    assert graph1.name == "Graph1"
    assert graph1.title == "Damped response"
    assert graph1.graph_type == "simple"
    assert len(graph1.layers) == 1
    assert len(graph1.annotations) == 1
    annotation = graph1.annotations[0]
    assert annotation.text == "Peak A"
    assert annotation.x == pytest.approx(0.12)
    assert annotation.y == pytest.approx(0.82)
    assert annotation.size == pytest.approx(12.0)

    layer = graph1.first_layer
    assert len(layer.plots) == 2
    first, second = layer.plots
    assert (first.source, first.x, first.y) == ("Book1/Sheet1", "X", "Signal")
    assert first.y_axis == "left"
    assert (second.source, second.x, second.y) == (
        "Book1/Sheet1",
        "X",
        "Reference",
    )
    assert len(layer.ref_lines) == 1
    reference_line = layer.ref_lines[0]
    assert reference_line.orientation == "h"
    assert reference_line.position == pytest.approx(0.5)
    assert reference_line.label == "threshold 0.5"

    calibration = project.graphs[1]
    assert calibration.name == "Calibration curve"
    assert calibration.title == "Calibration curve"
    assert calibration.graph_type == "simple"
    assert len(calibration.layers) == 1
    plots = calibration.first_layer.plots
    assert 3 <= len(plots) <= 4
    assert all(plot.source == "Book1/Peaks" and plot.x == "X" for plot in plots)
    assert {plot.y for plot in plots} >= {"Height", "FWHM", "Area"}
    assert all(plot.legend for plot in plots)

    state = EditorState.default()
    assert state.active_graph is not None
    assert state.active_graph.name == "Graph1"
    assert state.active_graph.title == "Damped response"
    assert state.active_graph_name == "Graph1"


def test_sample_project_roundtrip_preserves_default_sheets_and_graphs(tmp_path):
    project = _sample_project()
    path = project.save(tmp_path / "sample.rsproj")
    state = EditorState.open(path)
    assert state.active_graph_name == "Graph1"
    assert state.active_graph is not None and state.active_graph.name == "Graph1"
    assert state.active_sheet == "Book1/Sheet1"
    assert [book.name for book in state.project.workbooks] == ["Book1", "Book2"]
    assert [graph.name for graph in state.project.graphs] == [
        "Graph1",
        "Calibration curve",
    ]
    assert state.project.sheet("Book1/Peaks").num_rows == 48
    assert state.project.sheet("Book2/Spectrum").num_rows == 1024
