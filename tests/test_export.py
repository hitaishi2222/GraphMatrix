"""Publication export tests (M4)."""

from __future__ import annotations

import json

import numpy as np
import pytest
from click.testing import CliRunner

from graphmatrix.cli import cli
from graphmatrix.core.io.export import export_graph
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


def _project_with_graph():
    project = Project("T")
    book = project.add_workbook(Workbook("Book1"))
    sheet = book.add_sheet(Worksheet("Sheet1"))
    x = np.linspace(0, 2 * np.pi, 100)
    sheet.add_column("X1", ColumnType.X, x, units="rad")
    sheet.add_column("Y1", ColumnType.Y, np.sin(x), units="V")
    graph = project.add_graph(Graph("Graph1", title="Sine"))
    graph.first_layer.add_plot(
        PlotSpec("Book1/Sheet1", "X1", "Y1", style=PlotStyle.LINE_SYMBOL, legend="sin")
    )
    return project, graph


def test_cli_export_json_and_default_output(tmp_path):
    project, _ = _project_with_graph()
    project.add_graph(Graph("Graph 2"))
    path = project.save(tmp_path / "demo.rsproj")
    out = tmp_path / "out"
    args = ["export", str(path), "--format", "svg", "--out", str(out)]
    runner = CliRunner()

    result = runner.invoke(cli, [*args, "-g", "2,1", "--json"])
    assert result.exit_code == 0, result.output
    first = out / "Graph1.svg"
    files = [out / "Graph_2.svg", first]
    assert json.loads(result.stdout) == {"files": [str(f) for f in files]}
    assert all(f.is_file() for f in files)

    result = runner.invoke(cli, [*args, "-g", "1"])
    assert result.exit_code == 0, result.output
    assert result.stdout == f"exported: {first}\ndone: 1 graph(s) -> {out}\n"


def test_export_vector_and_raster(tmp_path):
    project, graph = _project_with_graph()
    for ext in ("pdf", "svg", "eps", "png"):
        out = export_graph(graph, project, tmp_path / f"fig.{ext}")
        assert out.exists() and out.stat().st_size > 0


def test_export_all_styles(tmp_path):
    project, graph = _project_with_graph()
    layer = graph.first_layer
    for style in PlotStyle:
        layer.plots[0].style = style
        out = export_graph(graph, project, tmp_path / f"fig_{style.name}.png")
        assert out.exists() and out.stat().st_size > 0


def test_export_dual_axis_and_annotation(tmp_path):
    project = Project("T")
    book = project.add_workbook(Workbook("Book1"))
    sheet = book.add_sheet(Worksheet("Sheet1"))
    x = np.linspace(0, 10, 120)
    sheet.add_column("X1", ColumnType.X, x)
    sheet.add_column("Y1", ColumnType.Y, np.sin(x))
    sheet.add_column("Y2", ColumnType.Y, 100 * np.cos(x))
    graph = project.add_graph(Graph("Graph1", title="Dual"))
    layer = graph.first_layer
    layer.y2_label = "Second"
    layer.plots.append(PlotSpec("Book1/Sheet1", "X1", "Y1", legend="sin"))
    layer.plots.append(
        PlotSpec("Book1/Sheet1", "X1", "Y2", legend="cos", y_axis="right")
    )
    graph.annotations.append(Annotation("peak", x=0.6, y=0.2))

    out = export_graph(graph, project, tmp_path / "dual.pdf")
    assert out.exists() and out.stat().st_size > 0


def test_export_grid_and_stack_layouts(tmp_path):
    from graphmatrix.core.model import Layer

    project, graph = _project_with_graph()
    second = Layer("Layer 2")
    second.plots.append(PlotSpec("Book1/Sheet1", "X1", "Y1", legend="sin2"))
    graph.layers.append(second)

    graph.graph_type = "grid"
    graph.layout_rows, graph.layout_cols = 2, 2
    graph.sync_layout()
    grid_out = export_graph(graph, project, tmp_path / "grid.png")
    assert grid_out.exists() and grid_out.stat().st_size > 0

    graph.graph_type = "stack"
    graph.y_delta = 1.0
    graph.sync_layout()
    stack_out = export_graph(graph, project, tmp_path / "stack.pdf")
    assert stack_out.exists() and stack_out.stat().st_size > 0


def test_unsupported_format_raises_a_clear_error(tmp_path):
    project, graph = _project_with_graph()
    with pytest.raises(ValueError, match="Unsupported export format"):
        export_graph(graph, project, tmp_path / "fig.bmp")


def test_jpeg_suffix_maps_to_jpg(tmp_path):
    project, graph = _project_with_graph()
    out = export_graph(graph, project, tmp_path / "fig.jpeg")
    assert out.exists() and out.stat().st_size > 0


# -- WYSIWYG: the export must look like the preview -------------------------


def _corner_colour(path):
    from PIL import Image

    with Image.open(path) as im:
        return im.convert("RGB").getpixel((1, 1))


def test_export_follows_the_requested_theme(tmp_path):
    project, graph = _project_with_graph()
    dark = export_graph(
        graph, project, tmp_path / "dark.png", dpi=60, theme="classic-dark"
    )
    light = export_graph(
        graph, project, tmp_path / "light.png", dpi=60, theme="plot-publication"
    )
    assert _corner_colour(dark) == (25, 26, 29)  # classic-dark background
    assert _corner_colour(light) == (255, 255, 255)  # publication background


def test_graph_plot_theme_wins_over_the_application_theme(tmp_path):
    project, graph = _project_with_graph()
    graph.plot_theme = "plot-earth"
    out = export_graph(
        graph, project, tmp_path / "earth.png", dpi=60, theme="classic-dark"
    )
    assert _corner_colour(out) == (246, 241, 231)  # plot-earth background


def test_journal_preset_exports_on_white_paper(tmp_path):
    project, graph = _project_with_graph()
    graph.journal_preset = "nature"
    out = export_graph(
        graph, project, tmp_path / "journal.png", dpi=60, theme="classic-dark"
    )
    assert _corner_colour(out) == (255, 255, 255)


def test_apply_theme_paints_background_grid_and_legend():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import to_rgba

    from graphmatrix.core.io.export import _apply_theme

    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1], label="s")
    ax.legend()
    _apply_theme(fig, "#101112", "#f0f0f0", 0.3)

    assert fig.patch.get_facecolor() == to_rgba("#101112")
    assert ax.get_facecolor() == to_rgba("#101112")
    # No grid lines unless they are asked for: that is the default.
    assert not any(line.get_visible() for line in ax.get_xgridlines())
    assert ax.get_legend().get_texts()[0].get_color() == "#f0f0f0"
    plt.close(fig)


def test_apply_theme_paints_the_grid_when_it_is_asked_for():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from graphmatrix.core.io.export import _apply_theme

    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    _apply_theme(fig, "#101112", "#f0f0f0", 0.3, show_grid=True)

    grid = ax.get_xgridlines()
    assert grid and grid[0].get_visible()
    assert grid[0].get_color() == "#f0f0f0"
    plt.close(fig)


def test_export_keeps_the_screen_aspect_ratio(tmp_path):
    project, graph = _project_with_graph()
    out = export_graph(
        graph, project, tmp_path / "wide.png", width_mm=100, dpi=60, aspect=2.0
    )
    from PIL import Image

    with Image.open(out) as im:
        width, height = im.size
    assert width / height == pytest.approx(2.0, rel=0.05)


def test_export_uses_graph_paper_size_when_dimensions_are_omitted(tmp_path):
    from PIL import Image

    project, graph = _project_with_graph()
    graph.layout = {"width_mm": 240.0, "height_mm": 120.0}
    out = export_graph(graph, project, tmp_path / "custom_paper.png", dpi=60)
    with Image.open(out) as im:
        width, height = im.size
    assert width / height == pytest.approx(2.0, rel=0.04)


def test_export_reference_labels_avoid_each_other_and_legends(tmp_path):
    import matplotlib.pyplot as plt

    from graphmatrix.core.io.export import (
        _layout_export_labels,
        _render_figure,
    )
    from graphmatrix.core.model import Layer, ReferenceLine

    project, graph = _project_with_graph()
    graph.graph_type = "grid"
    graph.layout_rows, graph.layout_cols = 2, 2
    second = Layer("Layer 2")
    second.plots.append(PlotSpec("Book1/Sheet1", "X1", "Y1", legend="cos"))
    second.ref_lines.append(ReferenceLine("h", 0.5, label="peak 2"))
    second.ref_lines.append(ReferenceLine("v", 3.0, label="center"))
    graph.layers.append(second)
    graph.sync_layout()
    graph.layout = {"width_mm": 240.0, "height_mm": 120.0}
    fig = plt.figure(figsize=(240 / 25.4, 120 / 25.4), dpi=80)
    fig.set_layout_engine("constrained")
    grid = fig.subplots(1, 2, squeeze=False)
    axes = [ax for row in grid for ax in row]
    _render_figure(fig, axes, graph, project, ("#FCFCF8", "#18222F", 0.12))
    _layout_export_labels(fig, axes, graph, 1.0)
    renderer = fig.canvas.get_renderer()
    labels = [t for t in axes[1].texts if t.get_text() in ("peak 2", "center")]
    assert len(labels) == 2
    boxes = [t.get_window_extent(renderer) for t in labels]
    assert not boxes[0].overlaps(boxes[1])
    plt.close(fig)


def test_scaled_rcparams_shrink_the_typography():
    from graphmatrix.core.io.export import _scaled_rcparams

    assert _scaled_rcparams(1.0) == {}
    scaled = _scaled_rcparams(0.5)
    assert scaled["font.size"] == 5.0
    assert scaled["lines.linewidth"] == pytest.approx(0.75)
    assert scaled["lines.markersize"] == pytest.approx(3.0)


def test_a_scaled_export_draws_smaller_type(tmp_path):
    """A small page must show the same proportions as a big canvas."""
    import numpy as np

    project, graph = _project_with_graph()

    def title_ink(path):
        from PIL import Image

        with Image.open(path) as im:
            rgb = np.asarray(im.convert("RGB"))
        background = rgb[1, 1]
        mask = (rgb != background).any(axis=2)
        # The title is the first block of inked rows at the top of the figure.
        rows = np.where(mask.any(axis=1))[0]
        if rows.size == 0:
            return 0
        first = int(rows[0])
        last = first
        for row in rows[1:]:
            if int(row) != last + 1:
                break
            last = int(row)
        return int(mask[first : last + 1, :].sum())

    big = export_graph(
        graph, project, tmp_path / "big.png", width_mm=100, dpi=100, scale=1.0
    )
    small = export_graph(
        graph, project, tmp_path / "small.png", width_mm=100, dpi=100, scale=0.4
    )
    # The title is drawn smaller, so the band that holds it carries less ink.
    assert title_ink(small) < title_ink(big) * 0.6


def _issue12_project(*, hide_y1: bool = False):
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    api = GraphMatrixAPI(Project("Demo"))
    api.add_workbook("Data")
    api.add_worksheet("Data", "S")
    api.add_column("Data/S", "X", "X", data=[0, 1, 2])
    api.add_column("Data/S", "Y1", "Y", data=[0, 2, 1])
    api.add_column("Data/S", "Y2", "Y", data=[1, 0, 2])
    api.create_graph("G")
    for y, color in [("Y1", "#ff0000"), ("Y2", "#0000ff")]:
        api.add_plot("G", "Data/S", "X", y, style="scatter", color=color, strict=True)
    if hide_y1:
        api.update_plot("G", 1, 0, hidden=True)
    api.remove_column("Data/S", "Y1")
    return api


@pytest.mark.parametrize("hide_y1", [False, True])
def test_export_after_removed_column_keeps_surviving_series(tmp_path, hide_y1):
    api = _issue12_project(hide_y1=hide_y1)
    graph = api.project.graph("G")
    out = export_graph(graph, api.project, tmp_path / "g.svg")
    svg = out.read_text(encoding="utf-8")
    assert "0000ff" in svg
    assert "ff0000" not in svg


def test_add_plot_canonicalizes_unique_bare_sheet_source():
    from graphmatrix.core.plotting import resolve_plot
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    api = GraphMatrixAPI(Project("Demo"))
    api.add_workbook("Data")
    api.add_worksheet("Data", "S")
    api.add_column("Data/S", "X", "X", data=[0, 1, 2])
    api.add_column("Data/S", "Y", "Y", data=[3, 4, 5])
    api.create_graph("G")
    spec = api.add_plot("G", "S", "X", "Y", strict=True)
    assert spec.source == "Data/S"
    resolved = resolve_plot(api.project, spec)
    assert resolved is not None and list(resolved.y) == [3.0, 4.0, 5.0]


def test_plot_edit_and_remove_reject_bad_panel_or_index():
    from graphmatrix.core.scripting.api import GraphMatrixAPI
    from graphmatrix.core.scripting.graphs import GraphToolError

    api = GraphMatrixAPI(Project("Demo"))
    api.add_workbook("Data")
    api.add_worksheet("Data", "S")
    api.add_column("Data/S", "X", "X", data=[0, 1])
    api.add_column("Data/S", "Y", "Y", data=[0, 1])
    api.create_graph("G")
    api.add_plot("G", "Data/S", "X", "Y")
    with pytest.raises(GraphToolError, match="panel 99"):
        api.update_plot("G", 99, 0, legend="nope")
    with pytest.raises(GraphToolError, match="panel 99"):
        api.remove_plot("G", 99, 0)
    with pytest.raises(GraphToolError, match="plot index 5"):
        api.remove_plot("G", 1, 5)
    layer = api.project.graph("G").first_layer
    assert len(layer.plots) == 1
    assert layer.plots[0].legend != "nope"


def test_export_preflights_missing_graphs_and_key_names_and_collisions(tmp_path):
    from pathlib import Path

    from graphmatrix.core.scripting.api import GraphMatrixAPI
    from graphmatrix.core.scripting.graphs import GraphToolError, export_graphs

    api = GraphMatrixAPI(Project("Demo"))
    api.add_workbook("Data")
    api.add_worksheet("Data", "S")
    api.add_column("Data/S", "X", "X", data=[0, 1])
    api.add_column("Data/S", "Y", "Y", data=[0, 1])
    for name in ("A B", "A_B", "1"):
        api.create_graph(name)
        api.add_plot(name, "Data/S", "X", "Y")

    out = tmp_path / "out"
    result = export_graphs(api.project, None, None, out_dir=str(out), format="svg")
    names = sorted(Path(p).name for p in result["files"])
    assert names == ["1.svg", "A_B.svg", "A_B_2.svg"]

    literal = export_graphs(api.project, None, ["1"], out_dir=str(out), format="svg")
    assert [Path(p).name for p in literal["files"]] == ["1.svg"]

    missing_dir = tmp_path / "missing"
    with pytest.raises(GraphToolError, match="no graph named"):
        export_graphs(
            api.project,
            None,
            ["A B", "does-not-exist"],
            out_dir=str(missing_dir),
            format="svg",
        )
    assert not missing_dir.exists()


def test_digitize_invalid_panel_fails_before_creating_columns():
    from graphmatrix.core.commands import CommandStack
    from graphmatrix.core.scripting.api import GraphMatrixAPI
    from graphmatrix.core.scripting.graphs import GraphToolError, digitize_into_project

    api = GraphMatrixAPI(Project("Demo"), CommandStack())
    api.add_workbook("Data")
    api.add_worksheet("Data", "S")
    api.add_column("Data/S", "X", "X", data=[0, 1])
    api.add_column("Data/S", "Y", "Y", data=[0, 1])
    api.create_graph("G")
    api.add_plot("G", "Data/S", "X", "Y")
    before = [b.name for b in api.project.workbooks]
    with pytest.raises(GraphToolError, match="panel must be >= 1"):
        digitize_into_project(
            api.project,
            api.commands,
            image_path="missing.png",
            x_anchors=[[0, 0], [10, 1]],
            y_anchors=[[0, 0], [10, 1]],
            graph="G",
            panel=0,
        )
    assert [b.name for b in api.project.workbooks] == before


def test_headless_export_prefers_gpui_renderer_when_binary_available(tmp_path):
    from pathlib import Path

    from PIL import Image

    from graphmatrix.core.io.gpui_headless import try_export_graph_native
    from graphmatrix.core.scripting.graphs import export_graphs
    from graphmatrix.launcher import find_gpui_binary

    if find_gpui_binary() is None:
        pytest.skip("graphmatrix-gpui binary is not available")
    project, graph = _project_with_graph()
    graph.layout = {"paper_label": "Dark · 100 × 75 mm"}
    out = tmp_path / "headless"
    result = export_graphs(
        project,
        None,
        graphs=[graph.name],
        out_dir=str(out),
        format="png",
        dpi=60,
        width_mm=100,
        height_mm=75,
    )
    target = Path(result["files"][0])
    assert target.is_file()
    # GPUI's dark paper (#1B232E) is only applied by the native renderer;
    # matplotlib fallback would use its light publication canvas.
    with Image.open(target) as image:
        assert image.convert("RGB").getpixel((1, 1)) == (27, 35, 46)
    svg = tmp_path / "native.svg"
    assert try_export_graph_native(
        graph, project, svg, width_mm=100, height_mm=75, dpi=60
    )
    assert svg.is_file() and "<svg" in svg.read_text(encoding="utf-8")
