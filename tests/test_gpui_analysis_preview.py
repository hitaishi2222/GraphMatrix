"""Tests for the dark GPUI analysis-result preview chart builder."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from graphmatrix.core.analysis.result import AnalysisResult
from graphmatrix.gpui.analysis_preview import (
    build_analysis_preview,
    peak_markers_from_result,
)
from graphmatrix.gpui.design import PAPER


def _synthetic_peak_result() -> AnalysisResult:
    x = np.linspace(0.0, 4.0 * np.pi, 400)
    signal = np.sin(x)
    fit = 0.86 * np.sin(x - 0.08) + 0.05
    table = [
        ["#", "Peak Centre", "Height"],
        ["1", f"{math.pi / 2:.6f}", "1.0"],
        ["2", f"{5.0 * math.pi / 2:.6f}", "0.92"],
    ]
    return AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        curves={"Signal": (x, signal), "Fit": (x, fit)},
        tables={"Peaks": table},
    )


def _walk_nodes(nodes):
    for node in nodes:
        yield node
        children = getattr(node, "children", None)
        if children:
            yield from _walk_nodes(children)


def _walk_spec_nodes(nodes):
    for node in nodes:
        yield node
        kind = node.get("kind", {})
        if kind.get("type") == "group":
            yield from _walk_spec_nodes(kind.get("children", []))


def _scene_nodes(scene) -> list:
    return list(_walk_nodes(scene.nodes))


def test_peak_markers_from_table_headers_and_limits():
    result = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        tables={
            "Peaks": [
                ["#", "peak centre", "HEIGHT"],
                ["1", "2.5", "3.0"],
                ["2", "1.25", "0.75"],
                ["3", "nan", "9.0"],
                ["4", "4.0", "inf"],
                ["bad", "oops", "1.0"],
            ]
        },
    )
    markers = peak_markers_from_result(result)
    assert markers == pytest.approx([(1.25, 0.75), (2.5, 3.0)])
    assert peak_markers_from_result(result, max_points=1) == pytest.approx([(2.5, 3.0)])
    assert peak_markers_from_result(result, max_points=0) == []

    wide = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        tables={
            "Peaks": [["Centre", "Height"]]
            + [[str(i), str(float(i))] for i in range(1, 21)]
        },
    )
    limited = peak_markers_from_result(wide, max_points=5)
    assert len(limited) == 5
    assert [x for x, _y in limited] == [16.0, 17.0, 18.0, 19.0, 20.0]


def test_peak_markers_detected_from_signal_maxima():
    x = np.linspace(0.0, 4.0 * np.pi, 400)
    result = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        curves={"Signal": (x, np.sin(x))},
    )
    markers = peak_markers_from_result(result)
    assert len(markers) == 2
    assert markers[0][0] == pytest.approx(math.pi / 2, abs=0.05)
    assert markers[1][0] == pytest.approx(5.0 * math.pi / 2, abs=0.05)
    assert all(y == pytest.approx(1.0, abs=0.01) for _x, y in markers)

    # Explicit Peaks curve is used when no table is present.
    peaks_result = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        curves={"Peaks": (np.array([2.0, 5.0]), np.array([0.4, 0.9]))},
    )
    assert peak_markers_from_result(peaks_result) == [(2.0, 0.4), (5.0, 0.9)]


def test_peak_markers_empty_and_none():
    assert peak_markers_from_result(None) == []
    assert peak_markers_from_result(AnalysisResult(kind="x", title="Empty")) == []
    assert (
        peak_markers_from_result(
            AnalysisResult(
                kind="peaks",
                title="Peak Analysis",
                curves={"Signal": (np.array([]), np.array([]))},
                tables={"Peaks": [["Centre", "Height"], ["bad", "row"]]},
            )
        )
        == []
    )


def test_build_analysis_preview_none_and_empty():
    assert build_analysis_preview(None) is None
    assert (
        build_analysis_preview(AnalysisResult(kind="custom", title="Nothing")) is None
    )
    nonfinite = AnalysisResult(
        kind="custom",
        title="Nonfinite",
        curves={
            "Signal": (
                np.array([0.0, np.nan, np.inf]),
                np.array([np.nan, np.inf, -np.inf]),
            )
        },
    )
    assert build_analysis_preview(nonfinite) is None
    nonnumeric = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        tables={"Peaks": [["Centre", "Height"], ["a", "b"]]},
    )
    assert build_analysis_preview(nonnumeric) is None


def test_build_analysis_preview_scene_contents():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import scene2d as sdk

    result = _synthetic_peak_result()
    scene = build_analysis_preview(result)
    assert isinstance(scene, sdk.Scene2D)
    assert scene.id == "analysis-preview-scene"
    assert scene.width == pytest.approx(560.0)
    assert scene.height == pytest.approx(220.0)
    assert scene.revision == 1
    assert scene.background == "#0F1620"

    spec = scene.to_spec()
    assert spec["kind"] == "scene2d"
    json.dumps(spec, allow_nan=False)
    spec_nodes = list(_walk_spec_nodes(spec["scene"]["nodes"]))
    node_ids = [node["id"] for node in spec_nodes]
    assert len(node_ids) == len(set(node_ids))

    nodes = _scene_nodes(scene)
    assert len([node.id for node in nodes]) == len({node.id for node in nodes})
    assert any(
        isinstance(node, sdk.SceneRect) and node.fill == "#0F1620" for node in nodes
    )
    # Grid runs in both directions with the dark panel grid token.
    assert any(node.id.startswith("analysis-preview-grid-x-") for node in nodes)
    assert any(node.id.startswith("analysis-preview-grid-y-") for node in nodes)
    grid_colors = {
        node.stroke.color
        for node in nodes
        if isinstance(node, sdk.SceneLine)
        and node.id.startswith("analysis-preview-grid-")
    }
    assert grid_colors == {"#1C2837"}

    path_strokes = {
        node.stroke.color
        for node in nodes
        if isinstance(node, sdk.ScenePath) and node.stroke is not None
    }
    assert PAPER["data.signal"] in path_strokes
    assert PAPER["data.fit"] in path_strokes
    fit_paths = [
        node
        for node in nodes
        if isinstance(node, sdk.ScenePath)
        and node.stroke is not None
        and node.stroke.color == PAPER["data.fit"]
    ]
    assert len(fit_paths) >= 2

    peak_markers = [
        node
        for node in nodes
        if isinstance(node, sdk.SceneCircle)
        and node.id.startswith("analysis-preview-peak-marker-")
    ]
    assert len(peak_markers) == 2
    assert all(node.fill == PAPER["data.peak"] for node in peak_markers)

    texts = [node.content for node in nodes if isinstance(node, sdk.SceneText)]
    assert texts[0] == "Detected peaks · Signal"
    assert "Signal" in texts
    assert "Fit" in texts
    assert "Peaks" in texts
    assert "1" in texts and "2" in texts
    assert any(text.lstrip("-").replace(".", "", 1).isdigit() for text in texts[1:])

    text_colors = {node.color for node in nodes if isinstance(node, sdk.SceneText)}
    assert "#E9EFF6" in text_colors
    assert "#95A5B9" in text_colors


def test_build_analysis_preview_table_fallback_bars_and_markers():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import scene2d as sdk

    result = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        tables={
            "Peaks": [
                ["Centre", "Height"],
                ["1.5", "0.8"],
                ["4.5", "1.4"],
            ]
        },
    )
    scene = build_analysis_preview(result)
    assert scene is not None
    nodes = _scene_nodes(scene)
    bars = [
        node
        for node in nodes
        if isinstance(node, sdk.SceneRect)
        and node.id.startswith("analysis-preview-series-")
    ]
    assert len(bars) == 2
    assert all(node.stroke is not None for node in bars)
    assert all(node.stroke.color == PAPER["data.signal"] for node in bars)
    markers = [
        node
        for node in nodes
        if isinstance(node, sdk.SceneCircle)
        and node.id.startswith("analysis-preview-peak-marker-")
    ]
    assert len(markers) == 2
    assert all(node.fill == PAPER["data.peak"] for node in markers)
    texts = [node.content for node in nodes if isinstance(node, sdk.SceneText)]
    assert "Detected peaks · Signal" in texts


def test_build_analysis_preview_handles_nonfinite_points_and_options():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import scene2d as sdk

    x = np.linspace(0.0, 1.0, 40)
    y = np.sin(x)
    y[4] = np.nan
    y[8] = np.inf
    x[12] = np.nan
    result = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        curves={"Signal": (x, y)},
    )
    scene = build_analysis_preview(
        result,
        width=400.0,
        height=160.0,
        revision=7,
        scene_id="custom-preview",
    )
    assert scene is not None
    assert isinstance(scene, sdk.Scene2D)
    assert scene.id == "custom-preview"
    assert scene.width == pytest.approx(400.0)
    assert scene.height == pytest.approx(160.0)
    assert scene.revision == 7
    spec = scene.to_spec()
    json.dumps(spec, allow_nan=False)
    assert spec["scene"]["view_box"]["width"] == pytest.approx(400.0)
    assert all(
        math.isfinite(node.x) and math.isfinite(node.y)
        for node in scene.nodes
        if isinstance(node, (sdk.SceneRect, sdk.SceneText, sdk.SceneCircle))
    )


def test_build_analysis_preview_dashed_fit_only():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import scene2d as sdk

    x = np.linspace(0.0, 1.0, 80)
    result = AnalysisResult(
        kind="regression",
        title="Regression",
        curves={"Fit": (x, 2.0 * x + 1.0)},
    )
    scene = build_analysis_preview(result)
    assert scene is not None
    nodes = _scene_nodes(scene)
    fit_paths = [
        node
        for node in nodes
        if isinstance(node, sdk.ScenePath)
        and node.stroke is not None
        and node.stroke.color == PAPER["data.fit"]
    ]
    assert len(fit_paths) >= 2
    texts = [node.content for node in nodes if isinstance(node, sdk.SceneText)]
    assert any(text == "Regression · Fit" for text in texts)


def test_build_analysis_preview_decimates_large_series_preserving_peak():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import scene2d as sdk

    x = np.linspace(0.0, 100.0, 6000)
    y = np.sin(x)
    y[3000] = 5.0
    result = AnalysisResult(
        kind="peaks",
        title="Peak Analysis",
        curves={"Signal": (x, y)},
    )
    markers = peak_markers_from_result(result)
    assert any(y_value > 4.0 for _x, y_value in markers)

    scene = build_analysis_preview(result)
    assert scene is not None
    nodes = _scene_nodes(scene)
    signal_paths = [
        node
        for node in nodes
        if isinstance(node, sdk.ScenePath)
        and node.stroke is not None
        and node.stroke.color == PAPER["data.signal"]
    ]
    assert signal_paths
    assert max(len(node.commands) for node in signal_paths) <= 325
    markers_in_scene = [
        node
        for node in nodes
        if isinstance(node, sdk.SceneCircle)
        and node.id.startswith("analysis-preview-peak-marker-")
    ]
    assert 1 <= len(markers_in_scene) <= 12


def test_build_analysis_preview_real_peaks_result():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import scene2d as sdk

    from graphmatrix.gpui import analysis_ui
    from graphmatrix.gpui.document import _sample_project

    project = _sample_project()
    result = analysis_ui.run_analysis_action(
        "analysis.run:peaks",
        project,
        {
            "sheet": "Book1/Sheet1",
            "x": "X",
            "y": "Signal",
            "prominence": 0.05,
        },
    )
    assert result.kind == "peaks"
    assert result.summary["Peaks"] >= 2.0
    table = result.tables["Peaks"]
    assert table[0][0] == "#"
    assert len(table) >= 3

    markers = peak_markers_from_result(result)
    assert len(markers) == len(table) - 1

    scene = build_analysis_preview(result)
    assert scene is not None
    assert isinstance(scene, sdk.Scene2D)
    spec = scene.to_spec()
    assert spec["kind"] == "scene2d"
    ids = [node["id"] for node in _walk_spec_nodes(spec["scene"]["nodes"])]
    assert len(ids) == len(set(ids))

    nodes = _scene_nodes(scene)
    texts = [node.content for node in nodes if isinstance(node, sdk.SceneText)]
    assert "Detected peaks · Signal" in texts
    assert "Peaks" in texts
    peak_markers = [
        node
        for node in nodes
        if isinstance(node, sdk.SceneCircle)
        and node.id.startswith("analysis-preview-peak-marker-")
    ]
    assert len(peak_markers) == len(markers)
    assert all(node.fill == PAPER["data.peak"] for node in peak_markers)
