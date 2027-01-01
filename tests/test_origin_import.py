"""OriginLab project import (pure-Python OPJU reader)."""

from __future__ import annotations

from pathlib import Path

import pytest

from graphmatrix.core.io import importer
from graphmatrix.core.io.origin_io import OriginReadError, read_origin
from graphmatrix.core.model import ColumnType, Project
from graphmatrix.core.plotting import resolve_plot
from graphmatrix.core.scripting.api import GraphMatrixAPI

SAMPLES = Path("/home/hiti/Research/solve/haze_mei/data/origin_extracted")
SAMPLE = (
    SAMPLES
    / "paper_figure1"
    / "fig3_obj19_direct_transmittance_spectra"
    / "fig3_obj19_direct_transmittance_spectra.opju"
)
LOOSE_SAMPLE = SAMPLES / "haze_qtz_pva" / "qtz_pva_obj2_haze" / "qtz_pva_obj2_haze.opju"


def _skip_if_missing() -> None:
    if not SAMPLE.is_file():
        pytest.skip("Origin sample corpus not available")


def test_opju_is_a_supported_import_extension():
    exts = importer.supported_extensions()
    for ext in (".opj", ".opju", ".ogw", ".ogg", ".ogm"):
        assert ext in exts


def test_read_origin_workbooks_and_graphs():
    _skip_if_missing()
    data = read_origin(SAMPLE)
    assert [book.name for book in data.workbooks] == ["Book2", "Book1"]
    assert [sheet.name for sheet in data.workbooks[0].sheets] == ["All"]
    sheet = data.workbooks[0].sheets[0]
    assert sheet.column_names == [
        "A",
        "Film1_dir",
        "Film2_dir",
        "Film3_dir",
        "Film4_dir",
    ]
    assert sheet.num_rows == 1448
    x = sheet.column("A").float_data()
    y = sheet.column("Film1_dir").float_data()
    assert x[0] == pytest.approx(900.0)
    assert y[0] == pytest.approx(88.3567)
    assert len(data.graphs) == 1
    graph = data.graphs[0]
    assert graph.name == "Graph4"
    assert len(graph.first_layer.plots) == 4
    assert graph.first_layer.plots[0].style.value == "line"


def test_import_file_flattens_origin_workbooks():
    _skip_if_missing()
    book = importer.import_file(SAMPLE)
    assert book.num_sheets == 2
    assert {sheet.name for sheet in book.sheets} == {"All", "Sheet1"}


def test_api_import_adds_every_workbook_and_graph_undoably():
    _skip_if_missing()
    project = Project("Origin")
    from graphmatrix.core.commands import CommandStack

    api = GraphMatrixAPI(project, CommandStack())
    api.import_data(str(SAMPLE))
    assert [book.name for book in project.workbooks] == ["Book2", "Book1"]
    assert [graph.name for graph in project.graphs] == ["Graph4"]
    for graph in project.graphs:
        for layer in graph.layers:
            for spec in layer.plots:
                resolved = resolve_plot(project, spec)
                assert resolved is not None
                assert resolved.x.size == resolved.y.size > 100
    while api.commands.can_undo:
        api.commands.undo()
    assert not project.workbooks and not project.graphs


def test_import_rewrites_graph_sources_when_workbooks_are_renamed():
    _skip_if_missing()
    from graphmatrix.core.commands import CommandStack
    from graphmatrix.core.model import Workbook

    project = Project("Rename")
    project.add_workbook(Workbook("Book2"))
    api = GraphMatrixAPI(project, CommandStack())
    api.import_data(str(SAMPLE))
    assert [book.name for book in project.workbooks] == ["Book2", "Book21", "Book1"]
    graph = project.graphs[0]
    assert graph.first_layer.plots[0].source == "Book21/All"
    assert all(
        resolve_plot(project, spec) is not None for spec in graph.first_layer.plots
    )


def test_corrupt_file_raises_clear_error(tmp_path):
    bad = tmp_path / "bad.opju"
    bad.write_bytes(b"not an origin file\n")
    with pytest.raises(OriginReadError):
        read_origin(bad)


def test_bridge_import_preview_and_run_origin(tmp_path):
    _skip_if_missing()
    from graphmatrix.bridge.runtime import BridgeRuntime

    runtime = BridgeRuntime()
    runtime.project_new({})
    preview = runtime.import_preview({"path": str(SAMPLE)})
    assert preview["columns"][:2] == ["A", "Film1_dir"]
    assert preview["rows"] == 1448
    result = runtime.import_run({"path": str(SAMPLE)})
    assert result["workbooks"] == 2
    assert result["graphs"] == 1
    assert len(runtime.state.project.graphs) == 1


def test_loose_datasets_infer_x_designation_from_graph_references():
    if not LOOSE_SAMPLE.is_file():
        pytest.skip("Origin sample corpus not available")
    data = read_origin(LOOSE_SAMPLE)
    for book in data.workbooks:
        sheet = book.sheets[0]
        assert sheet.column("A").col_type == ColumnType.X
        assert all(
            column.col_type == ColumnType.Y
            for column in sheet.columns
            if column.name != "A"
        )
