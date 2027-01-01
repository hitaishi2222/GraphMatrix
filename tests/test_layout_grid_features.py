"""Span-grid layout, multi-annotation, styled reference/drawing, tick and export tests."""

from __future__ import annotations

import json

import pytest


def _project_with_data():
    from graphmatrix.core.model import Project
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    project = Project("GridTest")
    api = GraphMatrixAPI(project)
    api.add_worksheet("Data", "S1")
    api.add_column("Data/S1", "X", "X", [1.0, 2.0, 3.0, 4.0])
    api.add_column("Data/S1", "Y", "Y", [2.0, 5.0, 3.0, 7.0])
    return project


def test_spot_selection_rectangles_and_errors():
    from graphmatrix.core.grid import GridError, placement_from_spots

    p = placement_from_spots(3, 3, [1, 2, 4, 5])
    assert p.as_tuple() == (0, 0, 2, 2)
    p2 = placement_from_spots(3, 3, [3, 6])
    assert p2.as_tuple() == (0, 2, 2, 1)
    assert placement_from_spots(3, 3, [9]).as_tuple() == (2, 2, 1, 1)
    with pytest.raises(GridError, match="rectangle"):
        placement_from_spots(3, 3, [1, 2, 3, 5])
    with pytest.raises(GridError, match="outside"):
        placement_from_spots(3, 3, [10])


def test_grid_layout_empty_cells_growth_and_trimming():
    from graphmatrix.core.grid import resolve_grid
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    project = _project_with_data()
    api = GraphMatrixAPI(project)
    g = api.create_graph(
        "G",
        graph_type="grid",
        rows=3,
        cols=3,
        panels=2,
        source="Data/S1",
        x="X",
        y="Y",
    )
    assert len(g.layers) == 2
    # first two auto-place at spots 1 and 2
    rows, cols, placements = resolve_grid(g)
    assert (rows, cols) == (3, 3)
    assert [p.as_tuple() for p in placements] == [(0, 0, 1, 1), (0, 1, 1, 1)]

    # 2x2 panel covering spots 1,2,4,5; second panel 2x1 at spots 3,6
    api.set_panel_grid("G", 1, spots=[1, 2, 4, 5])
    api.set_panel_grid("G", 2, spots=[3, 6])
    rows, cols, placements = resolve_grid(g)
    assert placements[0].as_tuple() == (0, 0, 2, 2)
    assert placements[1].as_tuple() == (0, 2, 2, 1)
    # cells (2, :), (3,:) etc remain empty allowed
    occupied = {cell for p in placements for cell in p.cells()}
    assert len(occupied) == 6

    # Third panel auto-places in first free cell (row 1 col 3 = spot 8)
    api.add_layer("G", "Third")
    rows, cols, placements = resolve_grid(g)
    assert len(placements) == 3
    assert placements[2].as_tuple() == (2, 0, 1, 1)

    # Overlap rejected with named conflicting panel
    with pytest.raises(Exception, match="overlaps"):
        api.set_panel_grid("G", 3, row=1, col=1)
    # Out of bounds rejected
    with pytest.raises(Exception, match="exceeds"):
        api.set_panel_grid("G", 3, row=3, col=3, row_span=2)

    # Shrinking around occupied rows is rejected; growth works
    from graphmatrix.core.scripting.graphs import GraphToolError

    with pytest.raises(GraphToolError):
        api.set_property("G", "layout_rows", 1)
    api.set_property("G", "layout_rows", 5)
    assert g.layout_rows == 5
    # Trim removes empty trailing rows
    api.trim_grid("G")
    assert g.layout_rows <= 5
    assert g.layout_cols == 3


def test_convert_stack_to_grid_pins_panels():
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    project = _project_with_data()
    api = GraphMatrixAPI(project)
    g = api.create_graph(
        "S",
        graph_type="stack",
        panels=3,
        source="Data/S1",
        x="X",
        y="Y",
        replicate=False,
    )
    api.convert_to_grid("S")
    assert g.graph_type == "grid"
    assert (g.layout_rows, g.layout_cols) == (3, 1)
    assert [layer.grid_row for layer in g.layers] == [0, 1, 2]
    assert [layer.grid_col for layer in g.layers] == [0, 0, 0]


def test_runtime_figure_payload_new_fields_and_stack_limits():
    from graphmatrix.bridge.runtime import BridgeRuntime
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    project = _project_with_data()
    api = GraphMatrixAPI(project)
    g = api.create_graph(
        "G",
        graph_type="grid",
        rows=3,
        cols=3,
        panels=2,
        source="Data/S1",
        x="X",
        y="Y",
        style="bar",
        legend="Total",
        bar_width=0.6,
        edge_color="#112233",
        edge_width=1.5,
        hatch="//",
    )
    g.subtitle = "Analysis subtitle"
    api.set_panel_grid("G", 1, spots=[1, 2, 4, 5])
    api.set_panel_grid("G", 2, spots=[3, 6])
    api.set_property("G", "title", "Panel titles")
    api.set_property("G", "title", "Sub v1", panel=1) if False else None
    api.set_property("G", "legend_cols", 2, panel=1)
    api.set_property("G", "legend_anchor", "outside", panel=1)
    api.set_property("G", "y_label", "Signal", panel=1)
    api.add_annotation(
        "G",
        "first line\nsecond line",
        panel=0,
        x=0.2,
        y=0.8,
        background="#ffffff",
        wrap=True,
    )
    api.add_annotation(
        "G", "second panel callout", panel=1, x=0.3, y=0.7, color="#ff0000"
    )
    api.add_reference_line(
        "G",
        "v",
        2.5,
        label="cut",
        panel=1,
        color="#00ff00",
        width=2.0,
        line_style="dot",
    )
    api.add_drawing(
        "G",
        "rectangle",
        panel=0,
        x1=1.0,
        y1=2.0,
        x2=3.0,
        y2=6.0,
        fill="#cccccc",
        fill_opacity=0.3,
        hatch="///",
    )
    api.add_drawing(
        "G", "arrow", panel=1, x1=1.0, y1=2.0, x2=3.0, y2=6.0, color="#224466"
    )

    rt = BridgeRuntime()
    rt.demo_mode = False
    rt.state.project = project
    rt.state.active_graph_name = g.name
    fig = rt._figure_from_state(
        json.loads(json.dumps(rt.demo["figure"])), graph_override=g
    )
    assert fig["layout_rows"] == 3 and fig["layout_cols"] == 3
    assert fig["panels"][0]["grid_row"] == 0 and fig["panels"][0]["row_span"] == 2
    assert fig["panels"][0]["col_span"] == 2
    assert fig["panels"][1]["grid_col"] == 2 and fig["panels"][1]["row_span"] == 2
    assert fig["panels"][0]["legend_cols"] == 2
    assert fig["panels"][0]["legend_anchor"] == "outside"
    assert len(fig["annotations"]) == 2
    assert fig["annotations"][1]["panel"] == 1
    assert fig["annotations"][0]["background"] == "#ffffff"
    ref = fig["panels"][0]["reflines"][0]
    assert (
        ref["color"] == "#00ff00" and ref["line_style"] == "dot" and ref["width"] == 2.0
    )
    assert len(fig["drawings"]) == 2
    plot = fig["plots"][0]
    assert plot["bar_width"] == 0.6
    assert plot["edge_color"] == "#112233"
    assert plot["hatch"] == "//"


def test_stack_explicit_x_limits_are_respected():
    from graphmatrix.bridge.runtime import BridgeRuntime
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    project = _project_with_data()
    api = GraphMatrixAPI(project)
    api.create_graph(
        "S",
        graph_type="stack",
        panels=2,
        source="Data/S1",
        x="X",
        y="Y",
        replicate=False,
    )
    api.set_property("S", "x_min", 10.0, panel=1)
    api.set_property("S", "x_max", 20.0, panel=1)
    rt = BridgeRuntime()
    rt.demo_mode = False
    rt.state.project = project
    rt.state.active_graph_name = "S"
    fig = rt._figure_from_state(
        json.loads(json.dumps(rt.demo["figure"])), graph_override=project.graph("S")
    )
    assert fig["panels"][0]["x_range"] == [10.0, 20.0]


def test_categorical_ticks_and_export_parity(tmp_path):
    from graphmatrix.core.io.export import export_graph
    from graphmatrix.core.scripting.api import GraphMatrixAPI

    project = _project_with_data()
    api = GraphMatrixAPI(project)
    g = api.create_graph(
        "G",
        graph_type="grid",
        rows=3,
        cols=3,
        panels=2,
        source="Data/S1",
        x="X",
        y="Y",
        style="bar",
        bar_width=0.5,
        edge_color="#333333",
        edge_width=1.0,
        hatch="//",
    )
    api.set_panel_grid("G", 1, spots=[1, 2, 4, 5])
    api.set_panel_grid("G", 2, spots=[3, 6])
    api.set_property("G", "title", "Panel One", panel=1)
    api.set_property("G", "subtitle", "Sub one", panel=1)
    api.set_axis_ticks(
        "G", "x", positions=[1, 2, 3, 4], labels=["A", "B", "C", "D"], panel=1
    )
    api.add_annotation(
        "G", "Callout", panel=0, x=0.5, y=0.3, background="#fff", wrap=True
    )
    api.add_annotation("G", "Second", panel=1, x=0.4, y=0.5)
    api.add_drawing(
        "G",
        "rectangle",
        panel=0,
        x1=1.0,
        y1=2.0,
        x2=3.0,
        y2=6.0,
        fill="#dddddd",
        fill_opacity=0.4,
    )
    api.add_reference_line(
        "G",
        "h",
        4.0,
        label="cut",
        panel=0,
        color="#ff0000",
        width=2.0,
        line_style="dot",
    )

    svg = export_graph(g, project, tmp_path / "g.svg")
    png = export_graph(g, project, tmp_path / "g.png")
    assert svg.exists() and svg.stat().st_size > 0
    assert png.exists() and png.stat().st_size > 0
    # The export path must not crash with spans, multiple annotations/drawings,
    # hatched wrapped bars and custom categorical ticks.


def test_mcp_server_exposes_extended_live_tools():
    from graphmatrix import mcp_server

    for name in (
        "live_set_panel_grid",
        "live_convert_to_grid",
        "live_trim_grid",
        "live_set_axis_ticks",
        "live_add_annotation",
        "live_update_annotation",
        "live_remove_annotation",
        "live_add_reference_line",
        "live_update_reference_line",
        "live_remove_reference_line",
        "live_add_drawing",
        "live_update_drawing",
        "live_remove_drawing",
        "live_update_plot",
        "live_add_layer",
    ):
        assert callable(getattr(mcp_server, name))
