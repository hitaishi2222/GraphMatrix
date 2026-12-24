"""Headless tests for the GPUI WYSIWYG layout, editor state and input reducer."""

from __future__ import annotations

import numpy as np
import pytest

from graphmatrix.core.model import (
    Annotation,
    ColumnType,
    Graph,
    PlotSpec,
    Project,
    ReferenceLine,
    Workbook,
    Worksheet,
)
from graphmatrix.gpui.document import EditorState
from graphmatrix.gpui.geometry import (
    Rect,
    format_tick,
    map_scale,
    nice_ticks,
    unmap_scale,
)
from graphmatrix.gpui.interactions import EditorController
from graphmatrix.gpui.layout import compute_layout


def _project(*, layers: int = 1) -> tuple[Project, Graph]:
    project = Project("GPUI")
    book = project.add_workbook(Workbook("Book1"))
    sheet = book.add_sheet(Worksheet("Sheet1"))
    x = np.linspace(0.0, 10.0, 100)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Signal", ColumnType.Y, np.sin(x))
    sheet.add_column("Second", ColumnType.Y, np.cos(x))
    graph = project.add_graph(Graph("Graph1", title="Test figure"))
    for index in range(layers):
        layer = graph.first_layer if index == 0 else graph.add_layer()
        layer.add_plot(
            PlotSpec(
                "Book1/Sheet1",
                "X",
                "Signal" if index == 0 else "Second",
                legend=f"S{index + 1}",
            )
        )
        layer.x_label = "Time (s)"
        layer.y_label = "Amplitude (a.u.)"
    graph.annotations.append(Annotation("note", x=0.2, y=0.8, size=12.0))
    graph.first_layer.ref_lines.append(ReferenceLine("h", 0.5, label="limit"))
    return project, graph


# -- geometry ---------------------------------------------------------------


def test_geometry_helpers_are_finite_and_roundtrip():
    rect = Rect(10, 20, 100, 50)
    assert rect.x1 == 110 and rect.y1 == 70 and rect.cx == 60 and rect.cy == 45
    assert rect.contains(10, 20) and not rect.contains(111, 20)
    assert rect.expanded(5).contains(5, 15)
    assert rect.intersection(Rect(100, 60, 50, 50)) == Rect(100, 60, 10, 10)
    assert rect.intersection(Rect(200, 200, 10, 10)) is None
    ticks = nice_ticks(0.0, 10.0, target=5)
    assert ticks[0] == 0.0 and ticks[-1] == 10.0 and len(ticks) >= 4
    assert format_tick(-0.0) == "0"
    assert nice_ticks(1.0, 100.0, log=True) == [1.0, 10.0, 100.0]
    for value in (0.0, 2.5, 10.0):
        position = map_scale(value, (0.0, 10.0), (50.0, 250.0))
        assert unmap_scale(position, (0.0, 10.0), (50.0, 250.0)) == pytest.approx(value)
    mapped = map_scale(10.0, (1.0, 100.0), (0.0, 200.0), log=True)
    assert unmap_scale(mapped, (1.0, 100.0), (0.0, 200.0), log=True) == pytest.approx(
        10.0
    )


# -- layout -----------------------------------------------------------------


def test_layout_builds_selectable_vector_elements_and_fits_the_scene():
    project, graph = _project()
    layout = compute_layout(project, graph, width=700.0, height=500.0)
    assert layout.width == 700 and layout.height == 500
    assert len(layout.panels) == 1
    panel = layout.panels[0]
    for element_id in (
        "title",
        "annotation:0",
        "refline:0:0",
        "legend:0",
        "axis:0:x",
        "axis:0:y",
        "label:0:x",
        "label:0:y",
        "plot:0:0",
    ):
        assert element_id in layout.elements, element_id
    assert layout.elements["title"].rect.x0 >= 0
    assert layout.elements["title"].rect.x1 <= 700
    assert layout.elements["label:0:y"].rect.x0 >= 0
    assert layout.elements["label:0:x"].rect.y1 <= 500
    assert layout.elements["legend:0"].rect.x0 >= layout.page_rect.x0
    assert layout.elements["annotation:0"].rect.x0 >= panel.plot_rect.x0
    series = layout.series["plot:0:0"]
    assert len(series.points) > 20
    for px, py in series.points:
        assert panel.plot_rect.x0 - 1 <= px <= panel.plot_rect.x1 + 1
        assert panel.plot_rect.y0 - 1 <= py <= panel.plot_rect.y1 + 1
    ticks = panel.x_axis.ticks
    assert ticks and all("e" not in tick.label.lower() for tick in ticks)
    assert panel.x_axis.minor_ticks


def test_layout_honours_explicit_limits_and_log_scale():
    project, graph = _project()
    layer = graph.first_layer
    layer.x_min, layer.x_max = 2.0, 8.0
    layer.y_min, layer.y_max = -1.0, 1.0
    layout = compute_layout(project, graph)
    panel = layout.panels[0]
    assert panel.x_axis.domain == (2.0, 8.0)
    assert panel.y_axis.domain == (-1.0, 1.0)
    layer.x_scale = "log"
    layer.y_scale = "log"
    layer.x_min = layer.x_max = layer.y_min = layer.y_max = None
    layout = compute_layout(project, graph)
    panel = layout.panels[0]
    assert panel.x_axis.log and panel.y_axis.log
    assert all(
        px >= panel.plot_rect.x0 - 1 for px, _py in layout.series["plot:0:0"].points
    )


def test_stack_and_grid_layouts_create_a_panel_per_slot():
    project, graph = _project(layers=2)
    graph.graph_type = "stack"
    graph.sync_layout()
    layout = compute_layout(project, graph, width=800, height=600)
    assert len(layout.panels) == 2
    first, second = layout.panels
    assert not first.x_axis.visible and second.x_axis.visible
    assert first.plot_rect.y1 <= second.plot_rect.y0
    assert len(first.series) == 1 and len(second.series) == 1

    project2, graph2 = _project(layers=1)
    graph2.graph_type = "grid"
    graph2.layout_rows, graph2.layout_cols = 2, 2
    layout2 = compute_layout(project2, graph2, width=800, height=600)
    assert len(layout2.panels) == 4
    assert len(layout2.panels[0].series) == 1
    assert all(not panel.series for panel in layout2.panels[1:])
    # Panels occupy distinct non-overlapping rectangles.
    rects = [panel.rect for panel in layout2.panels]
    for index, rect in enumerate(rects):
        for other in rects[index + 1 :]:
            assert rect.intersection(other) is None


def test_stack_line_bands_do_not_overlap_and_share_one_panel():
    project, graph = _project(layers=2)
    graph.graph_type = "stack-line"
    graph.sync_layout()
    for layer in graph.layers:
        layer.y_mode = "normalized"
    layout = compute_layout(project, graph, width=800, height=600)
    assert len(layout.panels) == 1
    panel = layout.panels[0]
    assert len(panel.series) == 2
    y1 = [py for _px, py in panel.series[0].points]
    y2 = [py for _px, py in panel.series[1].points]
    assert max(y2) < min(y1)  # screen Y decreases upward: band 2 is above band 1
    assert not panel.y_axis.show_labels


def test_x_twin_panels_share_y_domain_and_ticks():
    project, graph = _project(layers=2)
    graph.graph_type = "x-twin"
    graph.sync_layout()
    graph.layers[1].plots[0].y = "Second"
    layout = compute_layout(project, graph, width=800, height=600)
    assert len(layout.panels) == 2
    domains = [panel.y_axis.domain for panel in layout.panels]
    assert domains[0] == domains[1]
    tick_ys0 = [tick.position[1] for tick in layout.panels[0].y_axis.ticks]
    tick_ys1 = [tick.position[1] for tick in layout.panels[1].y_axis.ticks]
    assert [round(v, 5) for v in tick_ys0] == [round(v, 5) for v in tick_ys1]


# -- editor state and interaction reducer -----------------------------------


def test_drag_title_creates_one_undoable_layout_command():
    state = EditorState(project=_project()[0])
    state.active_graph_name = "Graph1"
    controller = EditorController(state)
    layout = state.layout(width=700.0, height=500.0)
    page = layout.page_rect
    controller.on_pointer_down(0, 0, "title", layout=layout, timestamp=0.0)
    controller.on_pointer_move(40, 25, layout=layout)
    controller.on_pointer_move(80, 50, layout=layout)
    controller.on_pointer_up(80, 50, layout=layout)
    override = state.override("title")
    assert override["dx"] == pytest.approx(80 / page.width, rel=1e-3)
    assert override["dy"] == pytest.approx(50 / page.height, rel=1e-3)
    assert state.commands.can_undo
    assert state.undo()
    assert state.override("title") == {}
    assert not state.commands.can_undo
    assert state.redo()
    assert state.override("title")["dx"] == override["dx"]


def test_annotation_double_click_inline_edit_and_undo():
    state = EditorState(project=_project()[0])
    state.active_graph_name = "Graph1"
    controller = EditorController(state)
    layout = state.layout()
    controller.on_pointer_down(0, 0, "annotation:0", layout=layout, timestamp=1.0)
    controller.on_pointer_up(0, 0, layout=layout)
    outcome = controller.on_pointer_down(
        0, 0, "annotation:0", layout=layout, timestamp=1.2
    )
    assert outcome.edit_requested
    assert state.editing_id == "annotation:0"
    assert state.edit_buffer == "note"
    for char in "!":
        controller.on_key(char, layout=layout)
    controller.on_key("Backspace", layout=layout)
    controller.on_key("s", layout=layout)
    controller.on_key("Enter", layout=layout)
    assert state.editing_id is None
    assert state.active_graph.annotations[0].text == "notes"
    state.undo()
    assert state.active_graph.annotations[0].text == "note"


def test_annotation_drag_resize_and_nudge_are_undoable():
    state = EditorState(project=_project()[0])
    state.active_graph_name = "Graph1"
    controller = EditorController(state)
    layout = state.layout()
    panel = layout.panels[0]
    annotation = state.active_graph.annotations[0]

    controller.on_pointer_down(0, 0, "annotation:0", layout=layout, timestamp=0.0)
    controller.on_pointer_move(50, -25, layout=layout)
    controller.on_pointer_up(50, -25, layout=layout)
    assert annotation.x == pytest.approx(0.2 + 50 / panel.plot_rect.width, abs=1e-4)
    assert annotation.y == pytest.approx(0.8 + 25 / panel.plot_rect.height, abs=1e-4)
    state.undo()
    assert annotation.x == pytest.approx(0.2)
    assert annotation.y == pytest.approx(0.8)

    state.select("annotation:0")
    layout = state.layout()
    from graphmatrix.gpui.scene import handle_positions

    element = layout.element("annotation:0")
    assert element is not None
    handle = handle_positions(element.rect)["se"]
    controller.on_pointer_down(
        handle[0], handle[1], "handle:se", layout=layout, timestamp=2.0
    )
    controller.on_pointer_move(handle[0] + 10, handle[1] + 20, layout=layout)
    controller.on_pointer_up(handle[0] + 10, handle[1] + 20, layout=layout)
    assert annotation.size > 12.0
    state.undo()
    assert annotation.size == pytest.approx(12.0)

    state.select("annotation:0")
    layout = state.layout()
    controller.on_key("ArrowRight", layout=layout)
    assert annotation.x == pytest.approx(0.2 + 1 / panel.plot_rect.width, abs=1e-5)
    state.undo()
    assert annotation.x == pytest.approx(0.2)


def test_reference_line_drag_axis_drag_and_delete_undo():
    state = EditorState(project=_project()[0])
    state.active_graph_name = "Graph1"
    controller = EditorController(state)
    layout = state.layout()
    layout.panels[0]
    line = state.active_graph.first_layer.ref_lines[0]

    controller.on_pointer_down(0, 0, "refline:0:0", layout=layout, timestamp=0.0)
    controller.on_pointer_move(0, 40, layout=layout)
    controller.on_pointer_up(0, 40, layout=layout)
    assert line.position < 0.5
    state.undo()
    assert line.position == pytest.approx(0.5)

    state.select("axis:0:x")
    layout = state.layout(width=700.0, height=500.0)
    page = layout.page_rect
    controller.on_pointer_down(0, 0, "axis:0:x", layout=layout, timestamp=1.0)
    controller.on_pointer_move(0, 18, layout=layout)
    controller.on_pointer_up(0, 18, layout=layout)
    assert state.override("axis:0:x")["dy"] == pytest.approx(18 / page.height, rel=1e-3)
    moved_layout = state.layout(width=700.0, height=500.0)
    assert moved_layout.panel_for_layer(0).x_axis.meta["offset_y"] == pytest.approx(
        18.0, abs=0.01
    )
    state.undo()

    state.select("annotation:0")
    layout = state.layout()
    assert controller.on_key("Delete", layout=layout).changed
    assert len(state.active_graph.annotations) == 0
    state.undo()
    assert len(state.active_graph.annotations) == 1


def test_keyboard_shortcuts_and_missing_hit_fallback():
    state = EditorState(project=_project()[0])
    state.active_graph_name = "Graph1"
    controller = EditorController(state)
    layout = state.layout()
    outcome = controller.on_key("z", ("ctrl",), layout=layout)
    assert outcome.changed is False  # nothing to undo yet
    # Clicking a plotted point's vicinity selects that series via fallback.
    series = layout.series["plot:0:0"]
    px, py = series.points[len(series.points) // 2]
    controller.on_pointer_down(px, py, None, layout=layout, timestamp=0.0)
    assert state.selection == "plot:0:0"
    controller.on_pointer_up(px, py, layout=layout)
    controller.on_key("Escape", layout=layout)
    assert state.selection is None
    ctrl_s = controller.on_key("s", ("ctrl",), layout=layout)
    assert ctrl_s.action == "save"
    ctrl_a = controller.on_key("a", ("ctrl",), layout=layout)
    assert ctrl_a.action is None


# -- persistence ------------------------------------------------------------


def test_wysiwyg_layout_persists_in_project_and_figure_script(tmp_path):
    project, graph = _project()
    graph.layout = {"wysiwyg": {"title": {"dx": 0.1, "dy": -0.05}}}
    path = tmp_path / "layout.rsproj"
    project.save(path)
    reopened = Project.open(path)
    assert reopened.graph("Graph1").layout == graph.layout

    from graphmatrix.core.code_export import project_to_script

    script = project_to_script(project)
    assert "g.layout = " in script
    from graphmatrix.core.commands import CommandStack
    from graphmatrix.core.scripting.api import GraphMatrixAPI, make_namespace

    fresh = Project()
    api = GraphMatrixAPI(fresh, CommandStack())
    namespace = make_namespace(api)
    exec(compile(script, "<gpui-layout>", "exec"), namespace)
    assert graph.layout == fresh.graph("Graph1").layout


def test_scene_layout_patch_is_valid_when_gpui_is_installed():
    pytest.importorskip("gpui_toolkit")
    from graphmatrix.gpui.interactions import EditorController
    from graphmatrix.gpui.scene import build_scene

    state = EditorState(project=_project()[0])
    state.active_graph_name = "Graph1"
    layout = state.layout()
    scene1 = build_scene(layout, revision=1)
    spec = scene1.to_spec()
    assert spec["kind"] == "scene2d"
    node_ids = [node["id"] for node in spec["scene"]["nodes"]]
    assert len(node_ids) == len(set(node_ids))
    assert "title" in {node.get("hit_id") for node in spec["scene"]["nodes"]}
    controller = EditorController(state)
    controller.on_pointer_down(0, 0, "title", layout=layout, timestamp=0.0)
    controller.on_pointer_move(20, 10, layout=layout)
    controller.on_pointer_up(20, 10, layout=layout)
    layout2 = state.layout()
    scene2 = build_scene(layout2, revision=2)
    from gpui_toolkit import patch_op

    op = patch_op(scene1, scene2)
    assert op["op"] == "scene2d_patch"
    assert op["patch"]["base_revision"] == 1
    assert op["patch"]["revision"] == 2


# -- app shell --------------------------------------------------------------


def test_gpui_app_ir_actions_and_patch_publication():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import Event

    from graphmatrix.gpui.app import build_app

    class FakeContext:
        def __init__(self) -> None:
            self.patched: list[tuple[list[dict], str | None]] = []

        def acknowledge(self, event) -> None:
            self.acknowledged = [*getattr(self, "acknowledged", []), event.id]

        def patch(self, ops, *, request_id=None) -> None:
            self.patched.append((list(ops), request_id))

    app = build_app()
    ir = app.to_spec()
    assert [section["id"] for section in ir["sections"]] == [
        "figure",
        "analysis",
        "worksheet",
    ]
    json_text = __import__("json").dumps(ir)
    assert "graph-scene" in json_text and "figure-status" in json_text
    context = FakeContext()
    event = Event("e1", 1, "toolbar-annotate", "click", "ui.add_annotation", {})
    app.on_action(event, context)
    assert len(app.state.active_graph.annotations) == 2
    assert context.patched
    ops, request_id = context.patched[-1]
    assert request_id == "e1"
    assert any(op["op"] == "scene2d_patch" for op in ops)
    assert any(op["op"] == "replace" and op["id"] == "inspector-content" for op in ops)
    assert any(op["op"] == "set" and op["id"] == "figure-status" for op in ops)

    # Run a real core analysis through the GPUI action loop.
    app._analysis_form_values["peaks:x"] = "X"
    app._analysis_form_values["peaks:y"] = "Signal"
    run_event = Event("e2", 2, "analysis-run-peaks", "click", "analysis.run:peaks", {})
    app.on_action(run_event, context)
    assert app.analysis_result is not None
    assert "Peak" in app.analysis_result.title


def test_app_scene_pointer_and_worksheet_events_publish_scene_patches():
    pytest.importorskip("gpui_toolkit")
    from gpui_toolkit import Event, Scene2DEvent

    from graphmatrix.gpui.app import build_app

    class FakeContext:
        def __init__(self) -> None:
            self.patched: list[tuple[list[dict], str | None]] = []
            self.acked: list[str] = []

        def acknowledge(self, event) -> None:
            self.acked.append(event.id)

        def patch(self, ops, *, request_id=None) -> None:
            self.patched.append((list(ops), request_id))

        def reject(self, event, code, message) -> None:
            raise AssertionError((code, message))

    app = build_app()
    context = FakeContext()
    title = app._layout.elements["title"]
    x = title.rect.cx
    y = title.rect.cy
    wire = {
        "id": "pe1",
        "sequence": 1,
        "node_id": "graph-scene",
        "event": "scene2d.event",
        "payload": {
            "event": {
                "type": "pointer",
                "phase": "down",
                "device": "mouse",
                "contact_id": 1,
                "timestamp_ns": 1,
                "position": {"x": x, "y": y},
                "buttons": ["left"],
                "modifiers": [],
                "hit_id": "title",
            }
        },
    }
    scene_event = Scene2DEvent.from_event(Event.from_message(wire))
    app.on_scene2d_event(scene_event, context)
    assert app.state.selection == "title"
    assert context.acked == ["pe1"]
    ops, request_id = context.patched[-1]
    assert request_id == "pe1"
    assert any(op["op"] == "scene2d_patch" for op in ops)

    # Worksheet surface events are dispatched to the worksheet scene state.
    ws_wire = {
        "id": "pe2",
        "sequence": 2,
        "node_id": "worksheet-scene",
        "event": "scene2d.event",
        "payload": {
            "event": {
                "type": "pointer",
                "phase": "down",
                "device": "mouse",
                "contact_id": 2,
                "timestamp_ns": 2,
                "position": {"x": 200, "y": 80},
                "buttons": ["left"],
                "modifiers": [],
                "hit_id": "cell:0:1",
            }
        },
    }
    ws_event = Scene2DEvent.from_event(Event.from_message(ws_wire))
    app.on_scene2d_event(ws_event, context)
    assert app._worksheet_view.selected_cell == (0, 1)
    ws_ops, ws_request_id = context.patched[-1]
    assert ws_request_id == "pe2"
    assert any(op["op"] == "scene2d_patch" for op in ws_ops)
    assert any(op["op"] == "set" and op["id"] == "worksheet-status" for op in ws_ops)


def test_app_worksheet_section_builds_when_gpui_installed():
    pytest.importorskip("gpui_toolkit")
    from graphmatrix.gpui.app import build_app

    app = build_app()
    node = app._worksheet_content_node()
    spec = node.to_spec()
    assert spec["id"] == "worksheet-content"
    assert "Worksheet" in __import__("json").dumps(spec)
