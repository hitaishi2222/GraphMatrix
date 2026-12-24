"""Tests for declarative GPUI analysis panels and core dispatch."""

from __future__ import annotations

import json

import numpy as np
import pytest

from graphmatrix.core.analysis.result import AnalysisResult
from graphmatrix.core.model import ColumnType, Project, Workbook, Worksheet
from graphmatrix.gpui import analysis_ui

EXPECTED_TOOLS = {
    "descriptive",
    "regression",
    "fit",
    "peaks",
    "deconvolution",
    "signal",
    "slope",
    "statistics",
    "batch_stats",
}


def _project() -> Project:
    project = Project("Test")
    book = project.add_workbook(Workbook("Book1"))
    sheet = book.add_sheet(Worksheet("Sheet1"))
    x = np.linspace(0.0, 10.0, 101)
    y = 2.5 * x + 1.0
    gaussians = np.exp(-((x - 2.0) ** 2) / 0.5) + np.exp(-((x - 7.0) ** 2) / 0.5)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, y)
    sheet.add_column("Y2", ColumnType.Y, y + 0.5)
    sheet.add_column("Peaks", ColumnType.Y, gaussians)
    sheet.add_column("Gauss", ColumnType.Y, np.exp(-((x - 5.0) ** 2) / (2.0 * 1.0**2)))
    return project


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def test_tools_exist_and_have_unique_ids():
    assert set(analysis_ui.ANALYSIS_TOOLS) >= EXPECTED_TOOLS
    ids = [spec.id for spec in analysis_ui.ANALYSIS_TOOLS.values()]
    assert len(ids) == len(set(ids))
    for key, spec in analysis_ui.ANALYSIS_TOOLS.items():
        assert key == spec.id
        assert spec.label and spec.description
        assert spec.action == "analysis.run"
        assert spec.submit_label
        assert spec.run_action == f"analysis.run:{spec.id}"


def test_fields_are_well_formed():
    for spec in analysis_ui.ANALYSIS_TOOLS.values():
        names = [fld.name for fld in spec.fields]
        assert len(names) == len(set(names))
        for fld in spec.fields:
            assert fld.kind in analysis_ui.FIELD_KINDS
            assert fld.label
            assert spec.field_node_id(fld.name) == f"analysis-{spec.id}-{fld.name}"
            if fld.kind == "select":
                assert fld.options
                assert str(fld.default) in {value for value, _ in fld.options}
            if fld.kind == "number" and fld.minimum is not None:
                assert fld.default is None or fld.default >= fld.minimum


def test_common_fields_and_options():
    regression = analysis_ui.get_tool("regression")
    by_name = {fld.name: fld for fld in regression.fields}
    assert by_name["mode"].options == (
        ("linear", "Linear"),
        ("polynomial", "Polynomial"),
    )
    assert by_name["degree"].default == 2
    assert {fld.kind for fld in regression.fields} == {
        "sheet",
        "select",
        "number",
        "column",
    }
    peaks = analysis_ui.get_tool("peaks")
    peak_fields = {fld.name for fld in peaks.fields}
    assert {"sheet", "x", "y", "prominence", "distance", "integrate"} <= peak_fields
    assert analysis_ui.get_tool("batch_stats").fields == []


def test_specs_are_json_serializable():
    for spec in analysis_ui.ANALYSIS_TOOLS.values():
        payload = json.loads(json.dumps(spec.to_dict()))
        assert payload["id"] == spec.id
        assert payload["action"] == "analysis.run"
        assert payload["result_node_id"] == f"analysis-result-{spec.id}"
        assert len(payload["fields"]) == len(spec.fields)
        for field_payload in payload["fields"]:
            json.dumps(field_payload)


def test_parse_analysis_action():
    assert analysis_ui.parse_analysis_action("analysis.run:peaks") == ("peaks", {})
    assert analysis_ui.parse_analysis_action(
        "analysis.run:descriptive?sheet=Book1/Sheet1&columns=X"
    ) == ("descriptive", {"sheet": "Book1/Sheet1", "columns": "X"})
    for bad in (
        "",
        "file.new",
        "analysis.run",
        "analysis.run:",
        "analysis.runner:peaks",
    ):
        with pytest.raises(ValueError):
            analysis_ui.parse_analysis_action(bad)


def test_tool_for_action():
    assert analysis_ui.tool_for_action("analysis.run:slope").id == "slope"
    assert analysis_ui.tool_for_action("batch_stats").id == "batch_stats"
    with pytest.raises(KeyError):
        analysis_ui.tool_for_action("analysis.run:does-not-exist")


def test_dispatch_descriptive():
    project = _project()
    result = analysis_ui.run_analysis_action(
        "analysis.run:descriptive",
        project,
        {"sheet": "Book1/Sheet1", "columns": ["Y"]},
    )
    assert isinstance(result, AnalysisResult)
    assert result.kind == "descriptive"
    assert result.tables["Summary"][0] == [
        "Column",
        "N",
        "Mean",
        "Std Dev",
        "Min",
        "Max",
    ]
    assert result.tables["Summary"][1][0] == "Y"
    # Blank columns falls back to every column in the sheet.
    all_columns = analysis_ui.run_analysis_action(
        "analysis.run:descriptive?sheet=Book1/Sheet1", project
    )
    assert len(all_columns.tables["Summary"]) == 6


def test_dispatch_regression_linear_and_polynomial():
    project = _project()
    linear = analysis_ui.run_analysis_action(
        "analysis.run:regression",
        project,
        {"sheet": "Sheet1", "mode": "linear", "x": "X", "y": "Y"},
    )
    assert linear.kind == "regression"
    assert linear.parameters[0].value == pytest.approx(2.5)
    assert linear.summary["R²"] == pytest.approx(1.0)
    poly = analysis_ui.run_analysis_action(
        "analysis.run:regression",
        project,
        {
            "sheet": "Book1/Sheet1",
            "mode": "polynomial",
            "degree": 2,
            "x": "X",
            "y": "Y",
            "x_min": 1.0,
            "x_max": 9.0,
        },
    )
    assert poly.kind == "regression"
    assert poly.summary["Degree"] == 2.0
    assert "Fit region" in poly.summary
    assert "Fit" in poly.curves


def test_dispatch_peaks():
    project = _project()
    result = analysis_ui.run_analysis_action(
        "analysis.run:peaks",
        project,
        {
            "sheet": "Book1/Sheet1",
            "x": "X",
            "y": "Peaks",
            "prominence": 0.1,
            "integrate": True,
        },
    )
    assert result.kind == "peaks"
    assert result.summary["Peaks"] == 2.0
    assert result.tables["Peaks"][0][-1] == "Area"
    assert len(result.tables["Peaks"]) == 3


def test_dispatch_slope_signal_statistics_and_batch():
    project = _project()
    slope = analysis_ui.run_analysis_action(
        "analysis.run:slope",
        project,
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "x0": 2, "x1": 8},
    )
    assert slope.kind == "slope"
    assert slope.summary["Slope"] == pytest.approx(2.5)
    assert slope.summary["N points"] == 61.0

    spectrum = analysis_ui.run_analysis_action(
        "analysis.run:signal",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "FFT Spectrum",
            "x": "X",
            "y": "Y",
        },
    )
    assert spectrum.kind == "fft"
    assert "Spectrum" in spectrum.curves

    smooth = analysis_ui.run_analysis_action(
        "analysis.run:signal",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "Smooth (Savitzky-Golay)",
            "x": "X",
            "y": "Y",
            "window": 9,
            "order": 3,
        },
    )
    assert smooth.kind == "smooth"

    ttest = analysis_ui.run_analysis_action(
        "analysis.run:statistics",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "Independent t-test",
            "a": "Y",
            "b": "Y2",
        },
    )
    assert ttest.kind == "ttest"
    assert ttest.summary["N A"] == 101.0

    anova = analysis_ui.run_analysis_action(
        "analysis.run:statistics",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "One-way ANOVA",
            "columns": "Y,Y2",
        },
    )
    assert anova.kind == "anova"
    assert anova.summary["Groups"] == 2.0

    corr = analysis_ui.run_analysis_action(
        "analysis.run:statistics",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "Correlation (Pearson)",
            "a": "X",
            "b": "Y",
        },
    )
    assert corr.summary["r"] == pytest.approx(1.0)

    matrix = analysis_ui.run_analysis_action(
        "analysis.run:statistics",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "Correlation matrix",
            "columns": ["Y", "Y2"],
        },
    )
    assert matrix.kind == "correlation"
    assert "Matrix" in matrix.tables

    hist = analysis_ui.run_analysis_action(
        "analysis.run:statistics",
        project,
        {
            "sheet": "Book1/Sheet1",
            "operation": "Histogram",
            "a": "Y",
            "bins": 5,
        },
    )
    assert hist.kind == "histogram"
    assert "Histogram" in hist.curves

    batch = analysis_ui.run_analysis_action("analysis.run:batch_stats", project)
    assert batch.kind == "batch-stats"
    assert batch.summary["Sheets"] == 1.0
    assert batch.tables["Columns"][0][0] == "Sheet"


def test_dispatch_deconvolution():
    project = _project()
    result = analysis_ui.run_analysis_action(
        "analysis.run:deconvolution",
        project,
        {
            "sheet": "Book1/Sheet1",
            "kind": "gaussian",
            "centers": "2, 7",
            "x": "X",
            "y": "Peaks",
        },
    )
    assert result.kind == "deconvolution"
    assert result.summary["Peaks"] == 2.0
    assert result.summary["R²"] > 0.99


def test_dispatch_nonlinear_fit():
    project = _project()
    result = analysis_ui.run_analysis_action(
        "analysis.run:fit",
        project,
        {
            "sheet": "Book1/Sheet1",
            "model": "Gaussian",
            "x": "X",
            "y": "Gauss",
            "x_min": 2.0,
            "x_max": 8.0,
        },
    )
    assert result.kind == "fit"
    params = {param.name: param.value for param in result.parameters}
    assert params["center"] == pytest.approx(5.0, abs=1e-3)
    assert result.summary["R²"] > 0.999


def test_dispatch_validation_errors():
    project = _project()
    with pytest.raises(ValueError, match="unknown parameter"):
        analysis_ui.run_analysis_action(
            "analysis.run:peaks",
            project,
            {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "bogus": 1},
        )
    with pytest.raises(ValueError, match="must be one of"):
        analysis_ui.run_analysis_action(
            "analysis.run:regression",
            project,
            {"sheet": "Book1/Sheet1", "mode": "cubic", "x": "X", "y": "Y"},
        )
    with pytest.raises(ValueError, match="worksheet"):
        analysis_ui.run_analysis_action(
            "analysis.run:slope",
            project,
            {"sheet": "Missing/Sheet", "x": "X", "y": "Y"},
        )
    with pytest.raises(ValueError, match="column"):
        analysis_ui.run_analysis_action(
            "analysis.run:slope",
            project,
            {"sheet": "Book1/Sheet1", "x": "Nope", "y": "Y"},
        )
    with pytest.raises(ValueError, match="invalid peak centre"):
        analysis_ui.run_analysis_action(
            "analysis.run:deconvolution",
            project,
            {
                "sheet": "Book1/Sheet1",
                "centers": "1,abc",
                "x": "X",
                "y": "Peaks",
            },
        )
    with pytest.raises(ValueError, match="analysis action"):
        analysis_ui.run_analysis_action("file.new", project)


def test_panel_builder_ir():
    pytest.importorskip("gpui_toolkit")
    for tool_id, spec in analysis_ui.ANALYSIS_TOOLS.items():
        node = analysis_ui.build_analysis_panel(tool_id)
        ir = node.to_spec()
        json.dumps(ir)
        nodes = list(_walk(ir))
        ids = {item["id"] for item in nodes if "id" in item}
        actions = {item.get("action") for item in nodes if item.get("action")}
        kinds = {item.get("kind") for item in nodes if "kind" in item}
        assert f"analysis-{tool_id}-run" in ids
        assert f"analysis-{tool_id}-panel" in ids
        assert f"analysis-{tool_id}-card" in ids
        assert f"analysis-result-{tool_id}" in ids
        assert f"analysis.run:{tool_id}" in actions
        assert "card" in kinds
        assert "vstack" in kinds
        for fld in spec.fields:
            assert f"analysis-{tool_id}-{fld.name}" in ids
        alias = analysis_ui.build_analysis_panel_spec(tool_id)
        assert alias.to_spec() == ir


def test_panel_builder_values_and_options():
    pytest.importorskip("gpui_toolkit")
    node = analysis_ui.build_analysis_panel(
        "regression",
        values={"mode": "polynomial", "degree": 3},
        sheet_options=[("Book1/Sheet1", "Book1/Sheet1")],
        column_options={"x": [("X", "X")], "y": [("Y", "Y")]},
    )
    ir = node.to_spec()
    json.dumps(ir)
    by_id = {item["id"]: item for item in _walk(ir) if "id" in item}
    assert by_id["analysis-regression-mode"]["value"] == "polynomial"
    assert by_id["analysis-regression-degree"]["value"] == 3
    assert by_id["analysis-regression-sheet"]["options"] == [
        {"value": "Book1/Sheet1", "label": "Book1/Sheet1"}
    ]
    assert by_id["analysis-regression-x"]["options"] == [{"value": "X", "label": "X"}]
    assert by_id["analysis-regression-y"]["options"] == [{"value": "Y", "label": "Y"}]


def test_result_panel_ir():
    pytest.importorskip("gpui_toolkit")
    node = analysis_ui.build_result_panel(
        "Peak Analysis",
        ["#", "X", "Y"],
        [[1, 1.5, 2.0], [2, 4.0, 3.0]],
        notes="Areas subtract the local baseline.",
    )
    ir = node.to_spec()
    json.dumps(ir)
    assert ir["kind"] == "vstack"
    nodes = list(_walk(ir))
    tables = [item for item in nodes if item.get("kind") == "table"]
    assert len(tables) == 1
    assert tables[0]["id"] == "analysis-result-table"
    assert tables[0]["headers"] == ["#", "X", "Y"]
    assert tables[0]["rows"] == [["1", "1.5", "2.0"], ["2", "4.0", "3.0"]]
    texts = [item.get("text") for item in nodes if item.get("kind") == "text"]
    assert "Areas subtract the local baseline." in texts


def test_result_panel_empty_and_plain_rows():
    pytest.importorskip("gpui_toolkit")
    empty = analysis_ui.build_result_panel("Empty", [], []).to_spec()
    json.dumps(empty)
    texts = [item.get("text") for item in _walk(empty) if item.get("kind") == "text"]
    assert "No result data." in texts
    plain = analysis_ui.build_result_panel("Plain", [], [[1, 2]]).to_spec()
    tables = [item for item in _walk(plain) if item.get("kind") == "table"]
    assert tables[0]["headers"] == ["Column 1", "Column 2"]
    assert tables[0]["rows"] == [["1", "2"]]
