"""GPUI WYSIWYG layout overrides are honoured by publication export."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest
from PIL import Image

from graphmatrix.core.gpui_layout_export import (
    LayoutOverride,
    axes_fraction_delta,
    figure_delta,
    get_override,
    is_known_element_id,
    normalize_overrides,
    wysiwyg_overrides,
)
from graphmatrix.core.io.export import (
    _render_figure,
    _use_constrained_layout,
    export_graph,
)
from graphmatrix.core.model import (
    Annotation,
    ColumnType,
    Graph,
    Layer,
    PlotSpec,
    Project,
    ReferenceLine,
    Workbook,
    Worksheet,
)


def _make_project(
    *, dual: bool = False, layers: int = 1, title: str = "Damped response"
):
    project = Project("P")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    x = np.linspace(0.0, 10.0, 80)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, np.sin(x))
    sheet.add_column("Y2", ColumnType.Y, np.cos(x))
    graph = project.add_graph(Graph("G", title=title))
    layer = graph.first_layer
    layer.x_label = "Time (s)"
    layer.y_label = "Amplitude"
    layer.y2_label = "Phase"
    layer.plots.append(PlotSpec("B/S", "X", "Y", legend="sin"))
    if dual:
        layer.plots.append(PlotSpec("B/S", "X", "Y2", legend="cos", y_axis="right"))
    for index in range(1, layers):
        extra = Layer(f"Layer {index + 1}")
        extra.x_label = f"X{index}"
        extra.y_label = f"Y{index}"
        extra.plots.append(PlotSpec("B/S", "X", "Y", legend=f"sin{index}"))
        graph.layers.append(extra)
    graph.sync_layout()
    return project, graph


def _render(graph: Graph, project: Project, *, scale: float = 1.0):
    fig = plt.figure(figsize=(5.0, 4.0), dpi=100)
    _use_constrained_layout(fig, graph)
    rows = max(1, int(getattr(graph, "layout_rows", 1) or 1))
    cols = max(1, int(getattr(graph, "layout_cols", 1) or 1))
    if getattr(graph, "graph_type", "") == "stack-line":
        rows, cols = 1, 1
    if rows * cols > 1:
        grid = fig.subplots(rows, cols, squeeze=False)
        axes = [ax for row in grid for ax in row]
    else:
        axes = [fig.add_subplot(111)]
    _render_figure(
        fig,
        axes,
        graph,
        project,
        ("#ffffff", "#000000", 0.2),
        scale,
    )
    return fig, axes


def _pixels(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def _right_axis(fig, left_axis):
    for candidate in fig.axes:
        if candidate is not left_axis:
            return candidate
    raise AssertionError("expected a secondary right axis")


# -- pure helper module ------------------------------------------------------


def test_normalize_overrides_filters_invalid_and_unknown_entries():
    raw = {
        "title": {"dx": "0.1", "dy": "-0.2", "size": "18"},
        "label:0:x": {"dx": float("nan"), "dy": 0.05, "size": -3},
        "axis:1:y2": {"dx": 0.02, "dy": "inf"},
        "legend:0": {"dx": True, "dy": None, "size": "oops"},
        "unknown:0": {"dx": 0.4},
        "annotation:0": {"dx": 0.4},
        "refline:0:0": {"dx": 0.4},
        "label:bad:x": {"dx": 0.4},
        "label:0:z": {"dx": 0.4},
        "axis:0:x2": {"dx": 0.4},
        "title:extra": {"dx": 0.4},
        "title2": {"dx": 0.4},
    }
    overrides = normalize_overrides(raw)
    assert set(overrides) == {"title", "label:0:x", "axis:1:y2"}
    assert overrides["title"] == LayoutOverride(dx=0.1, dy=-0.2, size=18.0)
    assert overrides["label:0:x"] == LayoutOverride(dx=0.0, dy=0.05, size=None)
    assert overrides["axis:1:y2"] == LayoutOverride(dx=0.02, dy=0.0, size=None)

    assert normalize_overrides("not a mapping") == {}
    assert normalize_overrides({"title": "broken"}) == {}
    assert is_known_element_id("legend:12")
    assert not is_known_element_id("legend:-1")
    assert not is_known_element_id("annotation:0")

    graph = Graph("G")
    graph.layout = {"wysiwyg": raw}
    assert wysiwyg_overrides(graph) == overrides
    graph.layout = []
    assert wysiwyg_overrides(graph) == {}
    assert get_override(overrides, "missing") == LayoutOverride()


def test_geometry_helpers_convert_y_down_to_matplotlib_y_up():
    override = LayoutOverride(dx=0.1, dy=0.2)
    assert figure_delta(override) == pytest.approx((0.1, -0.2))
    assert figure_delta(override, fig_width=5.0, fig_height=4.0) == pytest.approx(
        (0.5, -0.8)
    )
    assert axes_fraction_delta(
        override,
        fig_width=1.0,
        fig_height=1.0,
        axes_width=0.5,
        axes_height=0.25,
    ) == pytest.approx((0.2, -0.8))
    assert axes_fraction_delta(
        override,
        fig_width=5.0,
        fig_height=4.0,
        axes_width=2.5,
        axes_height=1.0,
    ) == pytest.approx((0.2, -0.8))
    assert axes_fraction_delta(
        override,
        fig_width=0.0,
        fig_height=0.0,
        axes_width=0.0,
        axes_height=0.0,
    ) == (0.0, 0.0)


# -- empty / malformed layout: zero regressions ------------------------------


def test_absent_and_empty_wysiwyg_layout_export_identically(tmp_path):
    project, graph = _make_project(dual=True)
    base = export_graph(graph, project, tmp_path / "base.png", dpi=70)
    base_pixels = _pixels(base)

    graph.layout = {}
    empty = export_graph(graph, project, tmp_path / "empty.png", dpi=70)
    assert np.array_equal(_pixels(empty), base_pixels)

    graph.layout = {"wysiwyg": {}}
    empty_wysiwyg = export_graph(graph, project, tmp_path / "empty_w.png", dpi=70)
    assert np.array_equal(_pixels(empty_wysiwyg), base_pixels)


def test_malformed_overrides_are_ignored_safely(tmp_path):
    project, graph = _make_project(dual=True)
    base = export_graph(graph, project, tmp_path / "base.png", dpi=70)
    base_pixels = _pixels(base)

    graph.layout = {
        "wysiwyg": {
            "title": "not a mapping",
            "label:0:x": {
                "dx": "abc",
                "dy": None,
                "size": float("nan"),
            },
            "label:0:y": {"dx": [], "dy": {}, "size": -5},
            "legend:0": {"dx": float("inf"), "dy": "oops", "size": 0},
            "axis:0:x": {"dx": True, "dy": False},
            "axis:0:y2": {"dx": "nope", "size": -1},
            "unknown:0": {"dx": 0.5},
            "annotation:0": {"dx": 0.5},
        }
    }
    out = export_graph(graph, project, tmp_path / "bad.png", dpi=70)
    assert np.array_equal(_pixels(out), base_pixels)

    graph.layout = {"wysiwyg": []}
    out2 = export_graph(graph, project, tmp_path / "bad2.png", dpi=70)
    assert np.array_equal(_pixels(out2), base_pixels)


# -- title -------------------------------------------------------------------


def test_title_override_offsets_and_resizes_the_suptitle():
    project, graph = _make_project()
    fig, _axes = _render(graph, project)
    base_title = fig._suptitle
    base_pos = tuple(base_title.get_position())
    base_size = base_title.get_fontsize()
    plt.close(fig)

    graph.layout = {
        "wysiwyg": {
            "title": {"dx": 0.12, "dy": 0.08, "size": 22},
        }
    }
    fig, _axes = _render(graph, project)
    title = fig._suptitle
    assert title.get_position()[0] == pytest.approx(base_pos[0] + 0.12)
    # GPUI +dy is downward, so matplotlib y decreases.
    assert title.get_position()[1] == pytest.approx(base_pos[1] - 0.08)
    assert title.get_fontsize() == pytest.approx(22.0)
    assert base_size == pytest.approx(14.0)
    plt.close(fig)


def test_title_override_changes_pixels_and_keeps_title_visible(tmp_path):
    project, graph = _make_project()
    base = export_graph(graph, project, tmp_path / "base.png", dpi=60)
    graph.layout = {
        "wysiwyg": {"title": {"dx": 0.12, "dy": 0.04, "size": 18}},
    }
    moved = export_graph(graph, project, tmp_path / "moved.png", dpi=60)
    a = _pixels(base)
    b = _pixels(moved)
    assert a.shape == b.shape
    assert int((a != b).any(axis=2).sum()) > 100

    def title_ink(rgb):
        background = rgb[0, 0]
        mask = (rgb != background).any(axis=2)
        return int(mask[: max(1, rgb.shape[0] // 5), :].sum())

    assert title_ink(a) > 50
    assert title_ink(b) > 50


# -- axis labels -------------------------------------------------------------


def test_axis_label_overrides_shift_and_resize_all_three_labels():
    project, graph = _make_project(dual=True)
    fig, axes = _render(graph, project)
    ax_left = axes[0]
    ax_right = _right_axis(fig, ax_left)
    base_positions = {
        "x": tuple(ax_left.xaxis.label.get_position()),
        "y": tuple(ax_left.yaxis.label.get_position()),
        "y2": tuple(ax_right.yaxis.label.get_position()),
    }
    base_pads = {
        "x": ax_left.xaxis.labelpad,
        "y": ax_left.yaxis.labelpad,
        "y2": ax_right.yaxis.labelpad,
    }
    fig.canvas.draw()
    base_boxes = {
        "x": ax_left.xaxis.label.get_window_extent(),
        "y": ax_left.yaxis.label.get_window_extent(),
        "y2": ax_right.yaxis.label.get_window_extent(),
    }
    plt.close(fig)

    graph.layout = {
        "wysiwyg": {
            "label:0:x": {"dx": 0.04, "dy": 0.04, "size": 18},
            "label:0:y": {"dx": 0.02, "dy": 0.05, "size": 16},
            "label:0:y2": {"dx": 0.02, "dy": 0.05, "size": 15},
        }
    }
    fig, axes = _render(graph, project)
    ax_left = axes[0]
    ax_right = _right_axis(fig, ax_left)
    x_label = ax_left.xaxis.label
    y_label = ax_left.yaxis.label
    y2_label = ax_right.yaxis.label

    assert x_label.get_fontsize() == pytest.approx(18.0)
    assert y_label.get_fontsize() == pytest.approx(16.0)
    assert y2_label.get_fontsize() == pytest.approx(15.0)

    # The horizontal x label moves right via its axes x coordinate.
    assert x_label.get_position()[0] > base_positions["x"][0]
    # Increasing labelpad moves the x label farther below the ticks.
    assert ax_left.xaxis.labelpad > base_pads["x"]
    # The vertical y labels move down via their axes y coordinate.
    assert y_label.get_position()[1] < base_positions["y"][1]
    assert y2_label.get_position()[1] < base_positions["y2"][1]
    # Positive +dx moves the left y label toward its axis (smaller pad) and
    # the right y2 label away from its axis (larger pad).
    assert ax_left.yaxis.labelpad < base_pads["y"]
    assert ax_right.yaxis.labelpad > base_pads["y2"]

    fig.canvas.draw()
    for name, label, axis in (
        ("x", x_label, ax_left.xaxis),
        ("y", y_label, ax_left.yaxis),
        ("y2", y2_label, ax_right.yaxis),
    ):
        assert axis.label is label
        bbox = label.get_window_extent()
        assert bbox.width > 0 and bbox.height > 0
        assert not np.allclose(bbox.bounds, base_boxes[name].bounds)

    plt.close(fig)


# -- legend ------------------------------------------------------------------


def test_legend_override_shifts_and_scales_legend():
    project, graph = _make_project()
    fig, axes = _render(graph, project)
    base_legend = axes[0].get_legend()
    assert base_legend is not None
    fig.canvas.draw()
    base_bbox = base_legend.get_window_extent().transformed(fig.transFigure.inverted())
    base_fontsize = base_legend.get_texts()[0].get_fontsize()
    plt.close(fig)

    graph.layout = {"wysiwyg": {"legend:0": {"dx": 0.1, "dy": 0.08}}}
    fig, axes = _render(graph, project)
    legend = axes[0].get_legend()
    assert legend is not None
    fig.canvas.draw()
    bbox = legend.get_window_extent().transformed(fig.transFigure.inverted())
    assert bbox.x0 == pytest.approx(base_bbox.x0 + 0.1, abs=1e-4)
    assert bbox.x1 == pytest.approx(base_bbox.x1 + 0.1, abs=1e-4)
    # GPUI +dy is down, so the legend's matplotlib y decreases.
    assert bbox.y0 == pytest.approx(base_bbox.y0 - 0.08, abs=1e-4)
    assert bbox.y1 == pytest.approx(base_bbox.y1 - 0.08, abs=1e-4)
    plt.close(fig)

    graph.layout = {"wysiwyg": {"legend:0": {"size": 16}}}
    fig, axes = _render(graph, project)
    legend = axes[0].get_legend()
    assert legend is not None
    fig.canvas.draw()
    sized_bbox = legend.get_window_extent().transformed(fig.transFigure.inverted())
    assert all(
        text.get_fontsize() == pytest.approx(16.0) for text in legend.get_texts()
    )
    assert sized_bbox.width > base_bbox.width
    assert sized_bbox.height > base_bbox.height
    assert base_fontsize < 16.0
    plt.close(fig)


def test_legend_override_changes_export_pixels(tmp_path):
    project, graph = _make_project()
    base = export_graph(graph, project, tmp_path / "base.png", dpi=70)
    graph.layout = {
        "wysiwyg": {"legend:0": {"dx": -0.1, "dy": 0.1, "size": 13}},
    }
    moved = export_graph(graph, project, tmp_path / "moved.png", dpi=70)
    a = _pixels(base)
    b = _pixels(moved)
    assert a.shape == b.shape
    assert int((a != b).any(axis=2).sum()) > 100


# -- annotations / reference lines / axes ------------------------------------


def test_annotation_and_reference_line_still_honoured_with_layout_present():
    project, graph = _make_project()
    graph.annotations.append(Annotation("peak", x=0.25, y=0.75, size=13))
    graph.first_layer.ref_lines.append(ReferenceLine("h", 2.5, label="threshold"))
    graph.layout = {
        "wysiwyg": {
            "title": {"dx": 0.05},
            "legend:0": {"dx": 0.02},
        }
    }
    fig, axes = _render(graph, project)
    ax = axes[0]
    annotations = [text for text in ax.texts if text.get_text() == "peak"]
    assert len(annotations) == 1
    assert annotations[0].get_position() == pytest.approx((0.25, 0.75))
    assert annotations[0].get_fontsize() == pytest.approx(13.0)
    reference = [
        line
        for line in ax.lines
        if len(line.get_ydata()) == 2 and np.allclose(line.get_ydata(), [2.5, 2.5])
    ]
    assert reference
    assert fig._suptitle.get_position()[0] == pytest.approx(0.55)
    plt.close(fig)


def test_axis_spine_offsets_move_spines_and_export(tmp_path):
    project, graph = _make_project(dual=True)
    base = export_graph(graph, project, tmp_path / "axes_base.png", dpi=60)
    fig, axes = _render(graph, project)
    ax_left = axes[0]
    ax_right = _right_axis(fig, ax_left)
    assert ax_left.spines["bottom"].get_position()[1] == 0.0
    assert ax_left.spines["left"].get_position()[1] == 0.0
    assert ax_right.spines["right"].get_position()[1] == 0.0
    plt.close(fig)

    graph.layout = {
        "wysiwyg": {
            "axis:0:x": {"dy": 0.06, "dx": 0.5},
            "axis:0:y": {"dx": 0.03, "dy": 0.5},
            "axis:0:y2": {"dx": 0.02},
        }
    }
    fig, axes = _render(graph, project)
    ax_left = axes[0]
    ax_right = _right_axis(fig, ax_left)
    bottom_pos = ax_left.spines["bottom"].get_position()
    left_pos = ax_left.spines["left"].get_position()
    right_pos = ax_right.spines["right"].get_position()
    assert bottom_pos[0] == "axes" and bottom_pos[1] < 0.0
    assert left_pos[0] == "axes" and left_pos[1] > 0.0
    assert right_pos[0] == "axes" and right_pos[1] > 1.0
    fig.canvas.draw()
    assert ax_left.spines["bottom"].get_window_extent().width > 0
    plt.close(fig)

    out = export_graph(graph, project, tmp_path / "axes.png", dpi=60)
    a = _pixels(base)
    b = _pixels(out)
    assert a.shape == b.shape
    assert int((a != b).any(axis=2).sum()) > 100


# -- every layout type -------------------------------------------------------


@pytest.mark.parametrize(
    ("graph_type", "layers", "rows", "cols", "overrides"),
    [
        (
            "stack",
            2,
            2,
            1,
            {
                "title": {"dx": 0.05, "size": 16},
                "label:0:x": {"dx": 0.04, "size": 14},
                "label:1:x": {"dx": -0.04},
                "label:0:y": {"dx": 0.02},
                "legend:0": {"dx": 0.03},
                "legend:1": {"dy": 0.04, "size": 12},
                "axis:0:y": {"dx": 0.02},
                "axis:1:x": {"dy": 0.03},
            },
        ),
        (
            "stack-line",
            2,
            1,
            1,
            {
                "title": {"dx": 0.04},
                "label:0:x": {"dx": 0.03, "size": 15},
                "legend:0": {"dx": -0.05, "dy": 0.05, "size": 12},
                "axis:0:x": {"dy": 0.03},
                "axis:0:y": {"dx": 0.02},
            },
        ),
        (
            "x-twin",
            2,
            1,
            2,
            {
                "title": {"dy": 0.02},
                "label:0:x": {"dx": 0.02},
                "label:1:y": {"dx": 0.02},
                "legend:0": {"dx": 0.02},
                "legend:1": {"dx": -0.02, "size": 11},
                "axis:0:y": {"dx": 0.02},
                "axis:1:y": {"dx": 0.02},
            },
        ),
        (
            "grid",
            4,
            2,
            2,
            {
                "title": {"dx": 0.03, "size": 15},
                "label:0:x": {"dx": 0.02},
                "label:2:y": {"dx": 0.02, "size": 13},
                "legend:0": {"dx": 0.02},
                "legend:3": {"dy": -0.03, "size": 11},
                "axis:1:x": {"dy": 0.02},
                "axis:3:y": {"dx": 0.02},
            },
        ),
        (
            "double-y",
            1,
            1,
            1,
            {
                "title": {"dx": 0.03},
                "label:0:x": {"dx": 0.03},
                "label:0:y": {"dy": 0.03},
                "label:0:y2": {"dx": 0.02, "size": 14},
                "legend:0": {"dx": 0.02, "dy": 0.02},
                "axis:0:y2": {"dx": 0.02},
            },
        ),
    ],
)
def test_overrides_work_for_every_graph_layout(
    tmp_path, graph_type, layers, rows, cols, overrides
):
    project, graph = _make_project(dual=graph_type == "double-y", layers=layers)
    graph.graph_type = graph_type
    graph.layout_rows, graph.layout_cols = rows, cols
    graph.sync_layout()

    base = export_graph(graph, project, tmp_path / f"{graph_type}_base.png", dpi=60)
    graph.layout = {"wysiwyg": overrides}
    overridden = export_graph(
        graph, project, tmp_path / f"{graph_type}_over.png", dpi=60
    )
    assert overridden.exists() and overridden.stat().st_size > 0
    a = _pixels(base)
    b = _pixels(overridden)
    assert a.shape == b.shape
    assert int((a != b).any(axis=2).sum()) > 0


# -- scale factor ------------------------------------------------------------


def test_override_sizes_scale_with_the_export_scale_factor():
    project, graph = _make_project()
    graph.layout = {
        "wysiwyg": {
            "title": {"size": 20},
            "label:0:x": {"size": 16},
            "legend:0": {"size": 12},
        }
    }
    fig, axes = _render(graph, project, scale=0.5)
    assert fig._suptitle.get_fontsize() == pytest.approx(10.0)
    assert axes[0].xaxis.label.get_fontsize() == pytest.approx(8.0)
    legend = axes[0].get_legend()
    assert legend is not None
    assert legend.get_texts()[0].get_fontsize() == pytest.approx(6.0)
    plt.close(fig)
