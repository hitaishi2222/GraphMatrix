"""Shared semantic export fixture: Python/matplotlib side."""

from __future__ import annotations

import json
from pathlib import Path

from graphmatrix.core.io.export import export_graph
from graphmatrix.core.model import (
    Annotation,
    ColumnType,
    Graph,
    PlotSpec,
    PlotStyle,
    Project,
    ReferenceLine,
    Workbook,
    Worksheet,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "contracts" / "export_parity.json").read_text())


def _project_from_fixture() -> tuple[Project, Graph]:
    spec = FIXTURE
    project = Project("Parity")
    sheet = project.add_workbook(Workbook("Book1")).add_sheet(Worksheet("Data"))
    xs = [point[0] for point in spec["plots"][0]["points"]]
    sheet.add_column("X", ColumnType.X, xs)
    for index, plot in enumerate(spec["plots"]):
        sheet.add_column(
            f"Y{index + 1}",
            ColumnType.Y,
            [point[1] for point in plot["points"]],
        )
    graph = project.add_graph(Graph("Parity", spec["title"]))
    graph.layout = {
        "subtitle": spec["subtitle"],
        "show_title": spec["show_title"],
        "show_subtitle": spec["show_subtitle"],
    }
    graph.width_mm = spec["width_mm"]
    graph.height_mm = spec["height_mm"]
    graph.dpi = spec["dpi"]
    layer = graph.first_layer
    layer.x_label = spec["x_label"]
    layer.y_label = spec["y_label"]
    layer.show_legend = spec["show_legend"]
    layer.x_min, layer.x_max = spec["x_range"]
    layer.y_min, layer.y_max = spec["y_range"]
    for index, plot in enumerate(spec["plots"]):
        style = PlotStyle(plot["style_kind"])
        layer.plots.append(
            PlotSpec(
                source="Book1/Data",
                x="X",
                y=f"Y{index + 1}",
                style=style,
                legend=plot["legend"],
                color=plot["color"],
                line_width=plot["line_width"],
                line_style=plot["line_style"],
                symbol=plot.get("symbol", ""),
            )
        )
    ann = spec["annotation"]
    graph.annotations.append(
        Annotation(
            text=ann["text"],
            x=ann["x"],
            y=ann["y"],
            size=ann["size"],
            bold=ann["bold"],
            leader=ann["leader"],
            color=ann["color"],
        )
    )
    for ref in spec["reflines"]:
        layer.ref_lines.append(
            ReferenceLine(
                orientation="h" if ref["axis"] == "y" else "v",
                position=ref["value"],
                label=ref["label"],
                color="#888888",
            )
        )
    return project, graph


def test_export_parity_fixture_is_semantically_present_in_python_svg(tmp_path):
    project, graph = _project_from_fixture()
    out = export_graph(
        graph,
        project,
        tmp_path / "parity.svg",
        width_mm=FIXTURE["width_mm"],
        height_mm=FIXTURE["height_mm"],
        white_background=True,
        theme="plot-colorblind",
    )
    svg = out.read_text(encoding="utf-8")
    for token in (
        "Parity Fixture",
        "Shared semantic fixture",
        "Time (s)",
        "Amplitude",
        "Sin",
        "Cos",
        "Parity note",
        "Zero",
    ):
        assert token in svg, f"missing {token!r} in matplotlib SVG"
    assert "<svg" in svg and "path" in svg
    # The file is non-trivial vector output.
    assert out.stat().st_size > 1000
