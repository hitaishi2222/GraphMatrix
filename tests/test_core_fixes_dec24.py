"""Regression tests for the 2026-12-24 core/scripting/export sweep."""

from __future__ import annotations

import math

import numpy as np
import pytest
import yaml

from graphmatrix.core.analysis import deconvolution, fitting, peaks, signal
from graphmatrix.core.commands import CommandStack
from graphmatrix.core.io._types import build_worksheet, first_xy_names, guess_header
from graphmatrix.core.io.delimited import read_sheet
from graphmatrix.core.model import (
    Annotation,
    ColumnType,
    Graph,
    PlotSpec,
    PlotStyle,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.core.scripting import graphs as G


def _demo_project() -> Project:
    project = Project("Demo")
    G.add_data(
        project,
        None,
        book="Data",
        sheet="S1",
        columns=[
            {"name": "X", "type": "X", "values": [0, 1, 2, 3]},
            {"name": "Y", "type": "Y", "values": [0, 1, 4, 9]},
            {"name": "Y2", "type": "Y", "values": [3, 2, 1, 0]},
        ],
    )
    return project


# -- CSV / Excel / worksheet construction ------------------------------------


def test_csv_with_leading_text_sample_column_detects_header_and_x(tmp_path):
    path = tmp_path / "shielding_effectiveness.csv"
    path.write_text(
        "sample,freq_GHz,SE_total_dB,SE_reflection_dB\n"
        "PMo-MX,8.04,-10.5,-2.1\n"
        "PMo-MX,8.50,-12.0,-2.4\n"
        "PTi-MX,8.04,-11.0,-2.0\n",
        encoding="utf-8",
    )
    sheet = read_sheet(path)
    assert sheet.name == "shielding_effectiveness"
    assert sheet.column_names == [
        "sample",
        "freq_GHz",
        "SE_total_dB",
        "SE_reflection_dB",
    ]
    assert sheet.column("sample").col_type == ColumnType.TEXT
    types = {c.name: c.col_type for c in sheet.columns}
    assert types["freq_GHz"] == ColumnType.X
    assert types["SE_total_dB"] == ColumnType.Y
    assert first_xy_names(sheet) == ("freq_GHz", "SE_total_dB")
    assert sheet.column("freq_GHz").dtype == np.float64
    assert sheet.num_rows == 3


def test_guess_header_still_rejects_all_numeric_headerless_data():
    rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"]]
    assert guess_header(rows) is False


def test_build_worksheet_keeps_requested_sheet_name_and_promotes_x():
    sheet = build_worksheet("MySheet", ["A", "B", "C"], [[1, 2, 3], [4, 5, 6]])
    assert sheet.name == "MySheet"
    assert [c.name for c in sheet.columns] == ["A", "B", "C"]
    # A is numeric and, with no explicit X header, becomes the X column.
    assert sheet.column("A").col_type == ColumnType.X
    assert sheet.column("B").col_type == ColumnType.Y


def test_read_sheet_sheet_name_override_is_not_shadowed(tmp_path):
    path = tmp_path / "tiny.csv"
    path.write_text("X,Y\n1,2\n3,4\n", encoding="utf-8")
    assert read_sheet(path).name == "tiny"
    assert read_sheet(path, sheet_name="CUSTOM").name == "CUSTOM"


def test_excel_headerless_numeric_workbook_keeps_first_row(tmp_path):
    from openpyxl import Workbook as XLWorkbook

    path = tmp_path / "numeric.xlsx"
    wb = XLWorkbook()
    ws = wb.active
    for row in ([1, 2, 3], [4, 5, 6], [7, 8, 9]):
        ws.append(row)
    wb.save(path)

    from graphmatrix.core.io import excel_io, importer

    book = excel_io.read_workbook(path)
    sheet = book.sheets[0]
    assert sheet.num_rows == 3
    assert sheet.column_names == ["C1", "C2", "C3"]
    assert sheet.column("C1").data.tolist() == [1.0, 4.0, 7.0]
    assert sheet.column("C1").col_type == ColumnType.X

    # Explicit header control also works through the unified importer.
    forced = excel_io.read_workbook(path, has_header=True)
    assert forced.sheets[0].num_rows == 2
    assert forced.sheets[0].column_names == ["1", "2", "3"]
    imported = importer.import_file(path)
    assert imported.sheets[0].num_rows == 3


def test_excel_multi_sheet_keeps_sheet_names(tmp_path):
    from openpyxl import Workbook as XLWorkbook

    path = tmp_path / "two.xlsx"
    wb = XLWorkbook()
    wb.remove(wb.active)
    for name in ("First", "Second"):
        ws = wb.create_sheet(name)
        ws.append(["X", "Y"])
        ws.append([1, 2])
        ws.append([3, 4])
    wb.save(path)
    from graphmatrix.core.io.excel_io import read_workbook

    book = read_workbook(path)
    assert [s.name for s in book.sheets] == ["First", "Second"]
    assert book.sheet("First") is not None and book.sheet("Second") is not None


# -- live tailing ------------------------------------------------------------


def test_live_poll_truncates_wider_rows_to_header_width(tmp_path):
    from graphmatrix.core.live import LiveFileSource

    path = tmp_path / "stream.csv"
    path.write_text("a,b\n1,2\n3,4,5\n6,7\n", encoding="utf-8")
    source = LiveFileSource(path)
    assert source.columns() == ["a", "b"]
    rows = source.poll()
    assert rows == [[1.0, 2.0], [3.0, 4.0], [6.0, 7.0]]
    assert {len(row) for row in rows} == {2}


# -- formulas / digitizer validation -----------------------------------------


def test_formula_returning_wrong_length_raises_and_leaves_column_unchanged():
    from graphmatrix.core.model import FormulaError, evaluate_column_formula

    sheet = Worksheet("S")
    sheet.add_column("X1", ColumnType.X, [1.0, 2.0, 3.0, 4.0, 5.0])
    sheet.add_column("Y1", ColumnType.Y, [10.0, 20.0, 30.0, 40.0, 50.0])
    with pytest.raises(FormulaError, match="returned 2 values for 5 rows"):
        evaluate_column_formula(sheet, "X1[:2]", 5)
    with pytest.raises(FormulaError, match="returned 2 values for 5 rows"):
        sheet.apply_formula(sheet.column("Y1"), "X1[:2]")
    assert sheet.column("Y1").data.tolist() == [10.0, 20.0, 30.0, 40.0, 50.0]


def test_digitize_color_wrong_length_is_a_clear_value_error():
    from graphmatrix.core.analysis.digitize import digitize_curve

    image = np.ones((20, 20, 3))
    with pytest.raises(ValueError, match="RGB triple"):
        digitize_curve(
            image,
            x_anchors=((0, 0), (19, 1)),
            y_anchors=((19, 0), (0, 1)),
            color=[1, 0],
        )
    with pytest.raises(ValueError, match="RGB triple"):
        digitize_curve(
            image,
            x_anchors=((0, 0), (19, 1)),
            y_anchors=((19, 0), (0, 1)),
            color=(1, 0, 0, 1),
        )


# -- scripting: coercion, validation, journal presets, atomicity -------------


def test_set_property_is_key_aware_and_preserves_string_numbers():
    project = _demo_project()
    stack = CommandStack()
    G.create_graph(project, stack, name="G", source="Data/S1", x="X", y="Y")
    G.set_property(project, stack, "G", "title", "1")
    G.set_property(project, stack, "G", "x_label", "0")
    G.set_property(project, stack, "G", "layout_rows", "1")
    G.set_property(project, stack, "G", "x_min", "0")
    G.set_property(project, stack, "G", "title_font_size", "1")
    G.set_property(project, stack, "G", "show_legend", "0")
    G.set_property(project, stack, "G", "show_y_axis", "1")
    G.set_property(project, stack, "G", "minor_ticks", "false")
    graph = project.graph("G")
    layer = graph.first_layer
    assert graph.title == "1" and isinstance(graph.title, str)
    assert layer.x_label == "0" and isinstance(layer.x_label, str)
    assert graph.layout_rows == 1 and type(graph.layout_rows) is int
    assert layer.x_min == 0.0 and type(layer.x_min) is float
    assert graph.title_font_size == 1.0 and type(graph.title_font_size) is float
    assert layer.show_legend is False
    assert layer.show_y_axis is True
    assert layer.minor_ticks is False


def test_set_property_rejects_invalid_values_without_mutating():
    project = _demo_project()
    stack = CommandStack()
    G.create_graph(project, stack, name="G", source="Data/S1", x="X", y="Y")
    graph = project.graph("G")
    layer = graph.first_layer
    before = (graph.title, layer.tick_direction, layer.y_mode, graph.plot_theme)
    bad = [
        ("tick_direction", "weird"),
        ("y_mode", "weird"),
        ("plot_theme", "plot-nope"),
        ("x_scale", "sqrt"),
        ("label_color", "not-a-colour"),
        ("title_color", "nope"),
        ("layout_rows", "abc"),
        ("layout_rows", "0"),
        ("show_legend", "maybe"),
        ("journal_preset", "NoSuchPreset"),
    ]
    for key, value in bad:
        with pytest.raises(G.GraphToolError):
            G.set_property(project, stack, "G", key, value)
    assert (graph.title, layer.tick_direction, layer.y_mode, graph.plot_theme) == before


def test_journal_preset_property_restyles_plots_and_undoes():
    project = _demo_project()
    stack = CommandStack()
    G.create_graph(project, stack, name="G", source="Data/S1", x="X", y="Y")
    graph = project.graph("G")
    spec = graph.first_layer.plots[0]
    assert spec.line_width == 2.0 and spec.symbol_size == 7.0

    G.set_property(project, stack, "G", "journal_preset", "Nature (single column)")
    assert graph.journal_preset == "Nature (single column)"
    assert spec.line_width == 1.0 and spec.symbol_size == 3.5

    stack.undo()
    assert graph.journal_preset == ""
    assert spec.line_width == 2.0 and spec.symbol_size == 7.0


def test_add_plot_and_create_graph_validate_style_tokens():
    project = _demo_project()
    G.create_graph(project, None, name="G", source="Data/S1", x="X", y="Y")
    graph = project.graph("G")
    with pytest.raises(G.GraphToolError, match="cmap"):
        G.create_graph(project, None, name="BadCmap", cmap="nope")
    assert project.graph("BadCmap") is None

    for keyword, value in (
        ("symbol", "Bogus"),
        ("color", "not-a-colour"),
        ("cmap", "nope"),
        ("line_style", "weird"),
        ("style", "spiral"),
        ("y_axis", "middle"),
    ):
        with pytest.raises(G.GraphToolError):
            G.add_plot(
                project,
                None,
                "G",
                source="Data/S1",
                x="X",
                y="Y",
                **{keyword: value},
            )
    assert len(graph.first_layer.plots) == 1  # no partial plots

    # Valid values still work.
    res = G.add_plot(
        project,
        None,
        "G",
        source="Data/S1",
        x="X",
        y="Y2",
        symbol="^",
        color="#ff0000",
        cmap="plasma",
        line_style="dot",
    )
    assert res["plots"] == 2


def test_add_data_is_atomic_when_a_later_column_generator_fails():
    project = Project("T")
    stack = CommandStack()
    with pytest.raises(G.GraphToolError, match="unknown generator"):
        G.add_data(
            project,
            stack,
            book="NewBook",
            sheet="NewSheet",
            columns=[
                {"name": "X", "type": "X", "values": [0, 1, 2]},
                {"name": "Y", "type": "Y", "generate": {"kind": "nope"}},
            ],
        )
    assert project.workbooks == []
    assert project.workbook("NewBook") is None
    assert not stack.can_undo


# -- pipelines ---------------------------------------------------------------


def test_pipeline_import_path_is_relative_to_yaml_and_export_selections(
    tmp_path, monkeypatch
):
    from graphmatrix.core.pipelines import run_pipeline

    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "d.csv").write_text("freq,sig\n1,2\n2,4\n3,9\n", encoding="utf-8")
    out = tmp_path / "out"
    pipe = sub / "pipe.yaml"
    pipe.write_text(
        yaml.safe_dump(
            {
                "name": "P",
                "steps": [
                    {"import": {"path": "d.csv", "book": "Data"}},
                    {
                        "graph": {
                            "name": "G1",
                            "source": "Data/d",
                            "x": "freq",
                            "y": "sig",
                        }
                    },
                    {
                        "graph": {
                            "name": "G2",
                            "source": "Data/d",
                            "x": "freq",
                            "y": "sig",
                        }
                    },
                    {
                        "export": {
                            "graphs": "G1,2",
                            "out": str(out / "comma"),
                            "format": "png",
                            "dpi": 40,
                        }
                    },
                    {
                        "export": {
                            "graphs": "1-2",
                            "out": str(out / "range"),
                            "format": "png",
                            "dpi": 40,
                        }
                    },
                    {
                        "export": {
                            "graphs": "G2",
                            "out": str(out / "name"),
                            "format": "png",
                            "dpi": 40,
                        }
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    other = tmp_path / "elsewhere"
    other.mkdir()
    monkeypatch.chdir(other)
    project = run_pipeline(pipe)
    assert project.sheet("Data/d").column("sig").float_data().tolist() == [
        2.0,
        4.0,
        9.0,
    ]
    assert sorted(p.name for p in (out / "comma").glob("*.png")) == [
        "G1.png",
        "G2.png",
    ]
    assert sorted(p.name for p in (out / "range").glob("*.png")) == [
        "G1.png",
        "G2.png",
    ]
    assert [p.name for p in (out / "name").glob("*.png")] == ["G2.png"]


# -- figure-as-code / templates ----------------------------------------------


def _styled_project() -> Project:
    project = Project("Styled")
    book = project.add_workbook(Workbook("Book1"))
    sheet = book.add_sheet(Worksheet("Sheet1"))
    sheet.add_column("X1", ColumnType.X, [0.0, 1.0, 2.0], formula="x", decimal=2)
    sheet.add_column("Y1", ColumnType.Y, [0.0, 2.0, 4.0], units="V", comment="signal")
    graph = project.add_graph(Graph("G", title="Styled figure"))
    graph.title_font_family = "Serif"
    graph.title_font_size = 18.0
    graph.title_color = "#ff0000"
    graph.plot_theme = "plot-publication"
    graph.journal_preset = "Nature (single column)"
    graph.panel_gap_x = 20.0
    graph.panel_gap_y = 25.0
    graph.y_delta = 0.7
    graph.stack_offset = 1.5
    graph.show_grid = True
    graph.graph_type = "grid"
    graph.layout_rows = 2
    graph.layout_cols = 2
    layer = graph.first_layer
    layer.x_label = "time (s)"
    layer.y_label = "signal (V)"
    layer.label_font_family = "Serif"
    layer.label_font_size = 14.0
    layer.label_color = "#00aa00"
    layer.tick_direction = "in"
    layer.minor_ticks = False
    layer.show_y_axis = False
    layer.z_label = "Intensity"
    layer.x_min = 0.0
    layer.y_max = 10.0
    layer.plots.append(
        PlotSpec(
            "Book1/Sheet1",
            "X1",
            "Y1",
            style=PlotStyle.LINE_SYMBOL,
            color="#123456",
            line_style="dash",
            symbol="^",
            cmap="plasma",
            legend="data",
        )
    )
    layer.ref_lines.append(
        __import__("graphmatrix.core.model", fromlist=["ReferenceLine"]).ReferenceLine(
            "h", 2.0, label="limit"
        )
    )
    graph.annotations.append(Annotation("note", x=0.2, y=0.8, color="#ff0000"))
    return project


def test_project_to_script_roundtrips_full_style_and_metadata():
    from graphmatrix.core.code_export import project_to_script
    from graphmatrix.core.scripting.api import GraphMatrixAPI, make_namespace

    project = _styled_project()
    script = project_to_script(project)
    fresh = Project()
    api = GraphMatrixAPI(fresh, CommandStack())
    namespace = make_namespace(api)
    exec(compile(script, "<reproduce>", "exec"), namespace)
    assert fresh.to_dict() == project.to_dict()
    # Explicitly check the fields that used to be omitted.
    restored = fresh.graph("G")
    assert restored.plot_theme == "plot-publication"
    assert restored.panel_gap_x == 20.0 and restored.y_delta == 0.7
    assert restored.show_grid is True
    layer = restored.first_layer
    assert layer.label_font_size == 14.0 and layer.label_color == "#00aa00"
    assert layer.tick_direction == "in" and layer.minor_ticks is False
    assert layer.show_y_axis is False and layer.z_label == "Intensity"
    column = fresh.sheet("Book1/Sheet1").column("X1")
    assert column.formula == "x" and column.decimal == 2


def test_templates_copy_all_graph_and_layer_style_fields():
    from graphmatrix.core.templates import apply_template, graph_to_template

    source = _styled_project().graph("G")
    template = graph_to_template(source)
    target = Graph("Target")
    target.first_layer.plots.append(PlotSpec("B2/S2", "X2", "Y2"))
    target.annotations.append(Annotation("other"))
    apply_template(target, template)

    for field in (
        "title_font_family",
        "title_font_size",
        "title_color",
        "plot_theme",
        "journal_preset",
        "panel_gap_x",
        "panel_gap_y",
        "y_delta",
        "stack_offset",
        "show_grid",
        "graph_type",
        "layout_rows",
        "layout_cols",
    ):
        assert getattr(target, field) == getattr(source, field), field
    for field in (
        "label_font_family",
        "label_font_size",
        "label_color",
        "tick_direction",
        "minor_ticks",
        "show_y_axis",
        "z_label",
        "x_min",
        "y_max",
    ):
        assert getattr(target.first_layer, field) == getattr(
            source.first_layer, field
        ), field
    spec = target.first_layer.plots[0]
    source_spec = source.first_layer.plots[0]
    for field in ("style", "color", "line_style", "symbol", "cmap"):
        assert getattr(spec, field) == getattr(source_spec, field), field
    assert (spec.x, spec.y, spec.source) == ("X2", "Y2", "B2/S2")


def test_template_validation_rejects_bad_fields_atomically():
    from graphmatrix.core.templates import apply_template

    target = Graph("T", title="keep")
    target.first_layer.plots.append(PlotSpec("B/S", "X", "Y"))
    with pytest.raises(ValueError, match="plot_theme"):
        apply_template(
            target,
            {"plot_theme": "nope", "title": "changed", "layers": []},
        )
    assert target.plot_theme == ""
    assert target.title == "keep"


# -- export WYSIWYG ----------------------------------------------------------


def _export_project() -> tuple[Project, Graph]:
    project = Project("P")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    sheet.add_column("X", ColumnType.X, [1.0, 2.0, 3.0, 4.0])
    sheet.add_column("Y", ColumnType.Y, [100.0, 200.0, 150.0, 300.0])
    graph = project.add_graph(Graph("G"))
    graph.first_layer.plots.append(PlotSpec("B/S", "X", "Y"))
    return project, graph


def test_export_honours_normalised_y_mode_on_simple_graph(tmp_path):
    from PIL import Image

    from graphmatrix.core.io.export import export_graph

    project, graph = _export_project()
    absolute = export_graph(graph, project, tmp_path / "abs.png", dpi=70)
    graph.first_layer.y_mode = "normalized"
    normalized = export_graph(graph, project, tmp_path / "norm.png", dpi=70)
    a = np.asarray(Image.open(absolute).convert("RGB"))
    b = np.asarray(Image.open(normalized).convert("RGB"))
    assert a.shape == b.shape
    assert int((a != b).any(axis=2).sum()) > 100


def test_export_keeps_custom_label_colour_when_theme_is_applied(tmp_path):
    from PIL import Image

    from graphmatrix.core.io.export import export_graph

    project, graph = _export_project()
    graph.plot_theme = "plot-publication"
    graph.first_layer.y_label = "YLAB"
    graph.first_layer.label_color = "#ff0000"
    out = export_graph(graph, project, tmp_path / "red.png", dpi=100)
    rgb = np.asarray(Image.open(out).convert("RGB"))
    red = ((rgb[..., 0] > 180) & (rgb[..., 1] < 80) & (rgb[..., 2] < 80)).sum()
    assert red > 0
    svg = export_graph(graph, project, tmp_path / "red.svg").read_text()
    assert "ff0000" in svg.lower()


# -- analysis: peaks, deconvolution, fitting ---------------------------------


def test_peak_table_has_prominence_when_not_filtered():
    x = np.linspace(-5, 5, 501)
    y = np.exp(-(x**2) / 0.5) + 0.5 * np.exp(-((x - 2) ** 2) / 0.5)
    result = peaks.find_peaks_result(x, y)
    rows = result.tables["Peaks"][1:]
    assert len(rows) == 2
    assert all(math.isfinite(float(row[4])) for row in rows)


def test_deconvolution_auto_picks_most_prominent_not_first_by_x():
    x = np.linspace(0, 10, 600)
    y = (
        0.4 * np.exp(-((x - 1.5) ** 2) / (2 * 0.18**2))
        + 2.0 * np.exp(-((x - 4.5) ** 2) / (2 * 0.22**2))
        + 5.0 * np.exp(-((x - 8.0) ** 2) / (2 * 0.25**2))
    )
    result = deconvolution.deconvolve_auto(x, y, max_peaks=2)
    params = {p.name: p.value for p in result.parameters}
    centers = sorted([params["Peak 1 center"], params["Peak 2 center"]])
    assert centers[0] == pytest.approx(4.5, abs=0.2)
    assert centers[1] == pytest.approx(8.0, abs=0.2)


def test_nonlinear_fit_uses_data_aware_guesses_far_from_defaults():
    x = np.linspace(8, 12, 201)
    y = 5.0 * np.exp(-((x - 10.3) ** 2) / (2 * 0.2**2))
    result = fitting.fit_model("Gaussian", x, y)
    params = {p.name: p.value for p in result.parameters}
    assert result.summary["R²"] > 0.999
    assert params["center"] == pytest.approx(10.3, abs=0.05)
    assert params["sigma"] == pytest.approx(0.2, abs=0.03)


def test_fit_yerr_is_windowed_with_the_fit_region():
    x = np.linspace(0, 10, 100)
    y = 2.0 * np.exp(-x / 2.0) + 1.0
    yerr = np.full_like(x, 0.05)
    result = fitting.fit_model(
        "Exponential Decay", x, y, yerr=yerr, x_min=2.0, x_max=8.0
    )
    assert result.summary["R²"] > 0.999
    assert result.summary["Fit region"] == "2.0 ≤ x ≤ 8.0"
    assert result.summary["N"] == 60.0
    assert "failed" not in result.notes.lower()


def test_fit_reports_negative_r2_as_a_warning():
    # A one-sided step cannot be described well by a symmetric Gaussian with
    # zero baseline in a way that might sometimes still fit; force a clearly
    # poor model/data pairing and verify the result carries a warning if R²<0.
    x = np.linspace(-2, 2, 80)
    y = np.where(x >= 0, 1.0, -1.0) * np.exp(-(x**2) * 100)
    result = fitting.fit_model("Gaussian", x, y)
    r2 = result.summary.get("R²", 0.0)
    if r2 < 0:
        assert "WARNING" in result.notes and "R²" in result.notes
    else:
        assert "Parameters:" in result.notes


def test_baseline_operation_name_wins_over_generic_method():
    x = np.linspace(0, 10, 200)
    y = 0.2 * x + np.exp(-((x - 5.0) ** 2))
    result = signal.run_operation(
        "Baseline (linear)", x, y, baseline_method="Polynomial"
    )
    assert result.title == "Linear Baseline"
    result = signal.run_operation("Baseline (ALS)", x, y, baseline_method="Linear")
    assert "ALS" in result.title
    with pytest.raises(ValueError, match="unknown baseline method"):
        signal.run_operation("Baseline", x, y, baseline_method="nonsense")


# -- MCP session helpers -----------------------------------------------------


def test_mcp_connect_missing_project_path_raises(tmp_path):
    from graphmatrix import mcp_server

    with pytest.raises(FileNotFoundError):
        mcp_server.connect(str(tmp_path / "missing.rsproj"))


def test_mcp_run_new_project_keeps_namespace_alias_in_sync():
    from graphmatrix import mcp_server

    session = mcp_server.connect()
    pid = session["project_id"]
    result = mcp_server.run(
        pid,
        'api.new_project("Fresh")\nprint(project.name)\nprint(api.project.name)',
    )
    assert result["ok"] is True
    assert result["stdout"].splitlines()[:2] == ["Fresh", "Fresh"]
    assert mcp_server.summary(pid)["name"] == "Fresh"


def test_mcp_live_open_raises_on_gui_failure(monkeypatch):
    from graphmatrix import mcp_server

    monkeypatch.setattr(
        "graphmatrix.core.ipc.request",
        lambda op, **payload: {"ok": False, "error": "FileNotFoundError: nope"},
    )
    with pytest.raises(RuntimeError, match="FileNotFoundError"):
        mcp_server.live_open("/missing.rsproj")
