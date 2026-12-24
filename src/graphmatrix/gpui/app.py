"""Experimental GPUI application shell for GraphMatrix.

Entry point for the WYSIWYG frontend: a native GPUI window with a sidebar
(Figure / Analysis / Worksheet), a GPU-rendered Scene2D figure canvas, an
inspector backed by the core model and command stack, and correction-free
revisioned scene patching while dragging.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from gpui_toolkit import App, Scene2DEvent, section, ui
from gpui_toolkit.events import (
    Scene2DActivateInput,
    Scene2DKeyInput,
    Scene2DLifecycleInput,
    Scene2DPointerInput,
)
from gpui_toolkit.miniapp import MiniAppConfig

from graphmatrix.core.commands import (
    AddLayerCommand,
    AddPlotCommand,
    SetAttributesCommand,
    SetCellValueCommand,
    SetGraphTypeCommand,
)
from graphmatrix.core.io.export import export_graph
from graphmatrix.core.model import (
    AxisScale,
    Graph,
    Layer,
    PlotSpec,
    PlotStyle,
)
from graphmatrix.core.plot_themes import APP_CANVAS_THEMES

from .actions import ActionRegistry, default_registry
from .analysis_ui import ANALYSIS_TOOLS
from .chart_ux import ShapeKind
from .command_palette import CommandPaletteState
from .document import EditorState
from .interactions import EditorController, InteractionOutcome
from .layout import FigureLayout
from .scene import build_scene

SCENE_WIDTH = 700.0
SCENE_HEIGHT = 500.0
INSPECTOR_WIDTH = 300.0


def _initial_state(project_path: str | None) -> EditorState:
    if project_path:
        return EditorState.open(project_path)
    return EditorState.default()


@dataclass
class GraphMatrixGPUIApp(App):
    state: EditorState = field(default_factory=EditorState.default)
    app_theme: str = "classic-dark"
    export_path: str = ""
    status_message: str = "Ready"
    analysis_tool: str = "peaks"
    analysis_result: Any = None
    _controller: EditorController | None = field(init=False, repr=False, default=None)
    _scene: Any = field(init=False, repr=False, default=None)
    _layout: FigureLayout | None = field(init=False, repr=False, default=None)
    _last_hover_key: tuple[Any, ...] | None = field(init=False, default=None)
    _last_published_revision: int = field(init=False, default=0)
    _analysis_form_values: dict[str, Any] = field(
        init=False, default_factory=dict, repr=False
    )
    _worksheet_view: Any = field(init=False, repr=False, default=None)
    _worksheet_editor: Any = field(init=False, repr=False, default=None)
    _worksheet_scene: Any = field(init=False, repr=False, default=None)
    _worksheet_dirty: bool = field(init=False, default=False)
    _worksheet_message: str = field(init=False, default="")
    _actions: ActionRegistry | None = field(init=False, repr=False, default=None)
    _palette: CommandPaletteState | None = field(init=False, repr=False, default=None)

    def __post_init__(self) -> None:
        self.state.app_theme = self.app_theme
        self._controller = EditorController(self.state)
        self._actions = default_registry()
        self._palette = CommandPaletteState(self._actions)
        self.title = "GraphMatrix — GPUI"
        self.sidebar_title = "GraphMatrix"
        self.sidebar_subtitle = "GPUI WYSIWYG experiment"
        self.miniapp = MiniAppConfig(
            title="GraphMatrix — GPUI",
            width=1420.0,
            height=910.0,
            with_theme=True,
            initial_theme="dark",
        )
        self.required_capabilities = (
            "scene2d",
            "scene2d_pointer_input",
            "scene2d_keyboard_input",
        )
        self.serial_reducer = True
        self._build_scene()
        self._ensure_worksheet_scene()
        self.sections = self._build_sections()

    # -- section construction ----------------------------------------------
    def _build_sections(self) -> list[Any]:
        return [
            section("figure", "Figure", self._figure_root_node()),
            section("analysis", "Analysis", self._analysis_root_node()),
            section("worksheet", "Worksheet", self._worksheet_root_node()),
        ]

    def _figure_root_node(self) -> Any:
        return ui.vstack(
            [
                ui.section_header(
                    "WYSIWYG Figure",
                    "Click to select · drag to move · handles resize · "
                    "double-click or Enter/F2 edits text · arrows nudge · "
                    "Delete removes · Ctrl+Z/Y undo/redo",
                ),
                self._toolbar_node(),
                ui.text(self.status_message, id="figure-status", tone="secondary"),
                self._palette_container_node(),
                ui.wrap(
                    [
                        self._canvas_node(),
                        self._inspector_container_node(),
                    ],
                    id="figure-workspace",
                    gap=14.0,
                ),
            ],
            gap=10.0,
        )

    def _toolbar_node(self) -> Any:
        graph = self.state.active_graph
        return ui.wrap(
            [
                ui.button("Undo", id="toolbar-undo", action="ui.undo"),
                ui.button("Redo", id="toolbar-redo", action="ui.redo"),
                ui.button("−", id="toolbar-zoom-out", action="ui.zoom_out"),
                ui.button("Fit", id="toolbar-fit", action="ui.fit"),
                ui.button("+", id="toolbar-zoom-in", action="ui.zoom_in"),
                ui.button(
                    "Grid",
                    id="toolbar-grid",
                    action="ui.toggle_grid",
                    selected=bool(getattr(graph, "show_grid", False)),
                ),
                ui.button(
                    "Hover",
                    id="toolbar-hover",
                    action="ui.toggle_hover",
                    selected=bool(self.state.hover_enabled),
                ),
                ui.button(
                    "Annotate", id="toolbar-annotate", action="ui.add_annotation"
                ),
                ui.button("H-line", id="toolbar-hline", action="ui.add_hline"),
                ui.button("V-line", id="toolbar-vline", action="ui.add_vline"),
                ui.button("Trend", id="toolbar-draw-trend", action="ui.draw.trendline"),
                ui.button("Box", id="toolbar-draw-box", action="ui.draw.rectangle"),
                ui.button(
                    "Ellipse", id="toolbar-draw-ellipse", action="ui.draw.ellipse"
                ),
                ui.button("Text", id="toolbar-draw-text", action="ui.draw.text"),
                ui.button("Arrow", id="toolbar-draw-arrow", action="ui.draw.arrow"),
                ui.button(
                    "Commands",
                    id="toolbar-palette",
                    action="ui.command_palette",
                    selected=bool(self._palette and self._palette.is_open),
                ),
                ui.button("Save", id="toolbar-save", action="ui.save"),
                ui.button("Export", id="toolbar-export", action="ui.export"),
            ],
            gap=6.0,
        )

    def _palette_container_node(self) -> Any:
        palette = self._palette
        if palette is None or not palette.is_open:
            return ui.text("", id="palette-content")
        results: list[Any] = []
        for index, spec in enumerate(palette.results[:10]):
            shortcut = palette.registry.shortcut_for(spec.id)
            label = f"{spec.label} ({shortcut})" if shortcut else spec.label
            if index == palette.selected_index:
                label = "▶ " + label
            results.append(
                ui.button(
                    label,
                    id=f"palette-result-{spec.id}",
                    action="ui.palette_run",
                    selected=index == palette.selected_index,
                    disabled=not spec.enabled,
                )
            )
        if not results:
            results.append(ui.text("No matching commands.", tone="secondary"))
        return ui.vstack(
            [
                ui.card(
                    [
                        ui.text_input(
                            id="palette-query",
                            label="Command",
                            value=palette.query,
                            placeholder="Type a command…",
                            action="ui.palette_query",
                            commit_action="ui.palette_confirm",
                            help=(
                                "Type to filter; Enter runs the selected result; "
                                "click a result below."
                            ),
                        ),
                        ui.vstack(results, id="palette-results", gap=4.0),
                        ui.button(
                            "Close", id="palette-close", action="ui.palette_close"
                        ),
                    ],
                    title="Command Palette",
                )
            ],
            id="palette-content",
            gap=4.0,
        )

    def _palette_results_node(self) -> Any:
        palette = self._palette
        results: list[Any] = []
        if palette is not None:
            for index, spec in enumerate(palette.results[:10]):
                shortcut = palette.registry.shortcut_for(spec.id)
                label = f"{spec.label} ({shortcut})" if shortcut else spec.label
                if index == palette.selected_index:
                    label = "▶ " + label
                results.append(
                    ui.button(
                        label,
                        id=f"palette-result-{spec.id}",
                        action="ui.palette_run",
                        selected=index == palette.selected_index,
                        disabled=not spec.enabled,
                    )
                )
        if not results:
            results.append(ui.text("No matching commands.", tone="secondary"))
        return ui.vstack(results, id="palette-results", gap=4.0)

    def _canvas_node(self) -> Any:
        if self._scene is not None:
            return self._scene
        return ui.card(
            [
                ui.text(
                    "No graph to display. Add a graph to the project to start "
                    "editing on the canvas.",
                    tone="secondary",
                )
            ],
            title="Empty canvas",
        )

    def _inspector_container_node(self) -> Any:
        return ui.vstack(
            [self._inspector_node()],
            id="inspector-content",
            gap=10.0,
            width=INSPECTOR_WIDTH,
        )

    def _analysis_root_node(self) -> Any:
        return self._analysis_content_node()

    def _worksheet_root_node(self) -> Any:
        return self._worksheet_content_node()

    # -- canvas state -------------------------------------------------------
    def _current_layout(self) -> FigureLayout | None:
        try:
            return self.state.layout(width=SCENE_WIDTH, height=SCENE_HEIGHT)
        except Exception:  # noqa: BLE001 - empty/broken projects render an empty canvas
            return None

    def _build_scene(self) -> Any:
        layout = self._current_layout()
        self._layout = layout
        if layout is None:
            return None
        revision = 1 if self._scene is None else int(self._scene.revision) + 1
        hover = None
        if self.state.hover_enabled and self._controller is not None:
            hover = self._controller.last_hover
        crosshair = None
        if self.state.hover_enabled and self._controller is not None:
            crosshair = self._controller.last_crosshair
        editing = None
        if self.state.editing_id:
            editing = {"id": self.state.editing_id, "text": self.state.edit_buffer}
        scene = build_scene(
            layout,
            revision=revision,
            hover=hover,
            crosshair=crosshair,
            editing=editing,
            selection=self.state.selection,
        )
        self._scene = scene
        return scene

    # -- inspector ----------------------------------------------------------
    def _inspector_node(self) -> Any:
        graph = self.state.active_graph
        if graph is None:
            return ui.card([ui.text("No graph selected.")], title="Inspector")
        return ui.vstack(
            [
                self._project_card(graph),
                self._figure_card(graph),
                self._selection_card(graph),
                self._layers_card(graph),
            ],
            gap=10.0,
        )

    def _project_card(self, graph: Graph) -> Any:
        return ui.card(
            [
                ui.select(
                    id="graph-select",
                    label="Graph",
                    value=graph.name,
                    options=[(name, name) for name in self.state.graph_names],
                    action="ui.select_graph",
                ),
                ui.text_input(
                    id="project-path",
                    label="Project (.rsproj)",
                    value=self.state.project_path or "",
                    placeholder="path/to/project.rsproj",
                    commit_action="ui.open_project",
                    help="Press Enter to open a project path.",
                ),
                ui.text_input(
                    id="export-path",
                    label="Export file (png/pdf/svg)",
                    value=self.export_path,
                    placeholder="blank = ./Graph1.png",
                    commit_action="ui.set_export_path",
                ),
                ui.select(
                    id="app-theme",
                    label="Theme",
                    value=self.state.app_theme,
                    options=[
                        (preset_id, preset_id.replace("-", " ").title())
                        for preset_id in sorted(APP_CANVAS_THEMES)
                    ],
                    action="ui.set_theme",
                ),
                ui.hstack(
                    [
                        ui.button("Save", id="project-save", action="ui.save"),
                        ui.button("Export", id="project-export", action="ui.export"),
                    ],
                    gap=6.0,
                ),
            ],
            title="Project",
        )

    def _figure_card(self, graph: Graph) -> Any:
        layer = self._selected_layer() or graph.first_layer
        layer_number = graph.layers.index(layer) + 1 if layer in graph.layers else 1
        return ui.card(
            [
                ui.text_input(
                    id="figure-title",
                    label="Title",
                    value=str(graph.title or ""),
                    commit_action="ui.set_graph_title",
                ),
                ui.select(
                    id="figure-type",
                    label="Graph type",
                    value=str(graph.graph_type),
                    options=[
                        ("simple", "Simple"),
                        ("stack", "Stack (vertical panels)"),
                        ("stack-line", "Stacked line (bands)"),
                        ("double-y", "Double Y (2Y)"),
                        ("x-twin", "X-Twin (side-by-side panels)"),
                        ("grid", "Grid (multi-panel)"),
                    ],
                    action="ui.set_graph_type",
                ),
                ui.text_input(
                    id="figure-xlabel",
                    label=f"X label (layer {layer_number})",
                    value=str(layer.x_label or ""),
                    commit_action="ui.set_x_label",
                ),
                ui.text_input(
                    id="figure-ylabel",
                    label=f"Y label (layer {layer_number})",
                    value=str(layer.y_label or ""),
                    commit_action="ui.set_y_label",
                ),
                ui.text_input(
                    id="figure-y2label",
                    label=f"Y2 label (layer {layer_number})",
                    value=str(layer.y2_label or ""),
                    commit_action="ui.set_y2_label",
                ),
                ui.text_input(
                    id="figure-xmin",
                    label="X min (blank = auto)",
                    value="" if layer.x_min is None else str(layer.x_min),
                    commit_action="ui.set_x_min",
                ),
                ui.text_input(
                    id="figure-xmax",
                    label="X max (blank = auto)",
                    value="" if layer.x_max is None else str(layer.x_max),
                    commit_action="ui.set_x_max",
                ),
                ui.text_input(
                    id="figure-ymin",
                    label="Y min (blank = auto)",
                    value="" if layer.y_min is None else str(layer.y_min),
                    commit_action="ui.set_y_min",
                ),
                ui.text_input(
                    id="figure-ymax",
                    label="Y max (blank = auto)",
                    value="" if layer.y_max is None else str(layer.y_max),
                    commit_action="ui.set_y_max",
                ),
                ui.select(
                    id="figure-xscale",
                    label=f"X scale (layer {layer_number})",
                    value=str(AxisScale(layer.x_scale).value),
                    options=[("linear", "Linear"), ("log", "Log")],
                    action="ui.set_x_scale",
                ),
                ui.select(
                    id="figure-yscale",
                    label=f"Y scale (layer {layer_number})",
                    value=str(AxisScale(layer.y_scale).value),
                    options=[("linear", "Linear"), ("log", "Log")],
                    action="ui.set_y_scale",
                ),
                ui.checkbox(
                    id="figure-legend",
                    label="Show legend",
                    value=bool(getattr(layer, "show_legend", True)),
                    action="ui.set_show_legend",
                ),
            ],
            title="Figure",
        )

    def _selection_card(self, graph: Graph) -> Any:
        selection = self.state.selection
        if not selection:
            return ui.card(
                [
                    ui.text(
                        "Click any object on the canvas to select it. "
                        "Text objects can also be edited inline with a "
                        "double-click or Enter.",
                        tone="secondary",
                    )
                ],
                title="Selection",
            )
        layout = self._layout
        element = layout.element(selection) if layout is not None else None
        kind = element.kind if element is not None else selection.split(":", 1)[0]
        children: list[Any] = [
            ui.text(f"Selected: {selection}", id="selection-name"),
            ui.text(f"Kind: {kind}", tone="secondary", id="selection-kind"),
        ]
        target = self.state.editable_target(selection)
        if target is not None:
            _obj, _attr, text = target
            children.append(
                ui.text_input(
                    id="selection-text",
                    label="Text",
                    value=text,
                    commit_action="ui.set_selection_text",
                    help="Press Enter to commit; canvas double-click edits inline.",
                )
            )
        if (
            kind == "annotation"
            and element is not None
            and element.annotation_index is not None
        ):
            annotation = self.state.annotation(element.annotation_index)
            if annotation is not None:
                children.extend(
                    [
                        ui.text_input(
                            id="annotation-x",
                            label="X (axes fraction)",
                            value=f"{annotation.x:.4f}",
                            commit_action="ui.set_annotation_x",
                        ),
                        ui.text_input(
                            id="annotation-y",
                            label="Y (axes fraction)",
                            value=f"{annotation.y:.4f}",
                            commit_action="ui.set_annotation_y",
                        ),
                        ui.text_input(
                            id="annotation-size",
                            label="Font size",
                            value=f"{annotation.size:.1f}",
                            commit_action="ui.set_annotation_size",
                        ),
                    ]
                )
        elif (
            kind == "plot"
            and element is not None
            and element.layer_index is not None
            and element.plot_index is not None
        ):
            layer = graph.layers[element.layer_index]
            if 0 <= element.plot_index < len(layer.plots):
                spec = layer.plots[element.plot_index]
                children.extend(
                    [
                        ui.select(
                            id="plot-style",
                            label="Plot style",
                            value=str(PlotStyle(spec.style).value),
                            options=[
                                ("line", "Line"),
                                ("scatter", "Scatter"),
                                ("line+symbol", "Line + symbol"),
                                ("bar", "Bar"),
                                ("area", "Area"),
                                ("step", "Step"),
                                ("errorbar", "Error bar"),
                                ("color-mapped scatter", "Colour-mapped scatter"),
                                ("heatmap", "Heatmap"),
                                ("contour", "Contour"),
                            ],
                            action="ui.set_plot_style",
                        ),
                        ui.select(
                            id="plot-line-style",
                            label="Line style",
                            value=str(spec.line_style),
                            options=[
                                ("solid", "Solid"),
                                ("dash", "Dash"),
                                ("dot", "Dot"),
                                ("dashdot", "Dash-dot"),
                                ("longdash", "Long dash"),
                            ],
                            action="ui.set_plot_line_style",
                        ),
                        ui.text_input(
                            id="plot-legend",
                            label="Legend",
                            value=str(spec.legend or ""),
                            commit_action="ui.set_plot_legend",
                        ),
                        ui.text_input(
                            id="plot-color",
                            label="Colour (hex; blank = palette)",
                            value=str(spec.color or ""),
                            commit_action="ui.set_plot_color",
                        ),
                        ui.text_input(
                            id="plot-width",
                            label="Line width",
                            value=str(spec.line_width),
                            commit_action="ui.set_plot_width",
                        ),
                        ui.select(
                            id="plot-symbol",
                            label="Symbol",
                            value=str(spec.symbol or ""),
                            options=[
                                ("o", "Circle"),
                                ("s", "Square"),
                                ("^", "Triangle up"),
                                ("v", "Triangle down"),
                                ("d", "Diamond"),
                                ("+", "Plus"),
                                ("x", "Cross"),
                                ("", "None"),
                            ],
                            action="ui.set_plot_symbol",
                        ),
                        ui.select(
                            id="plot-yaxis",
                            label="Y axis",
                            value=str(getattr(spec, "y_axis", "left") or "left"),
                            options=[
                                ("left", "Left"),
                                ("right", "Right (secondary)"),
                            ],
                            action="ui.set_plot_yaxis",
                        ),
                    ]
                )
        elif kind == "drawing" and element is not None:
            shape_id = element.meta.get("shape_id") or element.id.split(":", 1)[-1]
            shape = self.state.drawing(str(shape_id)) if shape_id else None
            if shape is not None:
                children.append(
                    ui.text(f"Drawing: {shape.kind.value}", id="drawing-kind")
                )
                if shape.kind is ShapeKind.TEXT:
                    children.append(
                        ui.text_input(
                            id="drawing-text",
                            label="Text",
                            value=shape.text,
                            commit_action="ui.set_drawing_text",
                        )
                    )
                children.extend(
                    [
                        ui.text_input(
                            id="drawing-color",
                            label="Colour (hex)",
                            value=shape.color,
                            commit_action="ui.set_drawing_color",
                        ),
                        ui.text_input(
                            id="drawing-width",
                            label="Line width",
                            value=str(shape.line_width),
                            commit_action="ui.set_drawing_width",
                        ),
                    ]
                )
        elif kind == "axis" and element is not None and element.layer_index is not None:
            orientation = element.meta.get("orientation", "x")
            layer = graph.layers[element.layer_index]
            scale_value = (
                str(AxisScale(layer.y_scale).value)
                if orientation in ("y", "y2")
                else str(AxisScale(layer.x_scale).value)
            )
            children.append(
                ui.select(
                    id="axis-scale",
                    label="Axis scale",
                    value=scale_value,
                    options=[("linear", "Linear"), ("log", "Log")],
                    action=(
                        "ui.set_y_scale"
                        if orientation in ("y", "y2")
                        else "ui.set_x_scale"
                    ),
                )
            )
        if kind in {
            "annotation",
            "refline",
            "title",
            "label",
            "plot",
            "axis",
            "drawing",
        }:
            children.append(
                ui.button("Delete", id="inspector-delete", action="ui.delete")
            )
        if target is not None:
            children.append(
                ui.button("Edit inline", id="inspector-edit", action="ui.edit_inline")
            )
        return ui.card(children, title="Selection")

    def _layers_card(self, graph: Graph) -> Any:
        children: list[Any] = []
        for layer_index, layer in enumerate(graph.layers):
            children.append(
                ui.hstack(
                    [
                        ui.text(f"Layer {layer_index + 1}: {layer.name}"),
                        ui.button(
                            "Select",
                            id=f"layer-btn-{layer_index}",
                            action="ui.select_layer",
                        ),
                    ],
                    gap=6.0,
                )
            )
            for plot_index, spec in enumerate(layer.plots):
                selected = self.state.selection == f"plot:{layer_index}:{plot_index}"
                label = (
                    f"  • {spec.legend or spec.y} vs {spec.x} "
                    f"({PlotStyle(spec.style).value})"
                )
                children.append(
                    ui.hstack(
                        [
                            ui.text(label, tone="secondary"),
                            ui.button(
                                "Select",
                                id=f"plot-btn-{layer_index}-{plot_index}",
                                action="ui.select_plot",
                                selected=selected,
                            ),
                        ],
                        gap=6.0,
                    )
                )
        sheet_source = self.state.active_sheet or self._first_sheet_source()
        columns = self._columns_for(sheet_source)
        x_default = next(
            (name for name in columns if name.upper().startswith("X")),
            columns[0] if columns else "",
        )
        y_default = next(
            (
                name
                for name in columns
                if name != x_default and name.upper().startswith("Y")
            ),
            columns[1] if len(columns) > 1 else (columns[0] if columns else ""),
        )
        children.extend(
            [
                ui.hstack(
                    [
                        ui.button("Add plot", id="add-plot", action="ui.add_plot"),
                        ui.button("Add layer", id="add-layer", action="ui.add_layer"),
                    ],
                    gap=6.0,
                ),
                ui.text_input(
                    id="add-plot-x",
                    label="New plot X column",
                    value=self._pending_plot_x or x_default,
                    commit_action="ui.add_plot_x",
                ),
                ui.text_input(
                    id="add-plot-y",
                    label="New plot Y column",
                    value=self._pending_plot_y or y_default,
                    commit_action="ui.add_plot_y",
                ),
            ]
        )
        return ui.card(children, title="Layers and Plots")

    # -- analysis / worksheet ----------------------------------------------
    def _analysis_content_node(self) -> Any:
        spec = ANALYSIS_TOOLS.get(self.analysis_tool) or next(
            iter(ANALYSIS_TOOLS.values())
        )
        tool = spec.id
        sheet_source = self.state.active_sheet or self._first_sheet_source()
        columns = self._columns_for(sheet_source)
        options = self._sheet_options()
        values = self._analysis_values(tool, sheet_source, columns)
        column_options = {
            "x": [(name, name) for name in columns],
            "y": [(name, name) for name in columns],
            "yerr": [("", "(none)"), *[(name, name) for name in columns]],
            "a": [(name, name) for name in columns],
            "b": [("", "(none)"), *[(name, name) for name in columns]],
        }
        try:
            fields = spec.to_nodes(
                values=values,
                sheet_options=options,
                column_options=column_options,
            )
        except Exception as exc:  # noqa: BLE001
            fields = [ui.text(f"Could not build analysis form: {exc}")]
        children: list[Any] = [
            ui.section_header(
                "Analysis",
                "Run the core analysis toolkit from the GPUI shell.",
            ),
            ui.hstack(
                [
                    ui.select(
                        id="analysis-tool",
                        label="Tool",
                        value=tool,
                        options=[
                            (tool_id, tool_spec.label)
                            for tool_id, tool_spec in ANALYSIS_TOOLS.items()
                        ],
                        action="ui.analysis_tool",
                    ),
                    ui.button(
                        spec.submit_label,
                        id=f"analysis-run-{tool}",
                        action=spec.run_action,
                    ),
                ],
                gap=10.0,
            ),
            ui.text(spec.description, tone="secondary"),
            ui.card(fields, title=spec.label),
        ]
        if self.analysis_result is not None:
            children.append(self._result_node(self.analysis_result))
        else:
            children.append(
                ui.text(
                    "Choose a tool and run it. Results appear here.",
                    tone="secondary",
                    id="analysis-result-placeholder",
                )
            )
        return ui.vstack(
            children,
            id="analysis-content",
            gap=12.0,
        )

    def _analysis_values(
        self, tool: str, sheet_source: str, columns: list[str]
    ) -> dict[str, Any]:
        values: dict[str, Any] = {}
        spec = ANALYSIS_TOOLS.get(tool)
        if spec is None:
            return values
        x_default = next(
            (name for name in columns if name.upper().startswith("X")),
            columns[0] if columns else "",
        )
        y_candidates = [name for name in columns if name != x_default]
        y_default = next(
            (name for name in y_candidates if name.upper().startswith("Y")),
            y_candidates[0] if y_candidates else "",
        )
        second_y = next(
            (name for name in y_candidates if name not in (y_default,)),
            "",
        )
        defaults = {
            "sheet": sheet_source,
            "x": x_default,
            "y": y_default,
            "yerr": "",
            "a": y_default,
            "b": second_y,
        }
        for fld in spec.fields:
            key = f"{tool}:{fld.name}"
            if key in self._analysis_form_values:
                values[fld.name] = self._analysis_form_values[key]
            elif fld.name in defaults and defaults[fld.name] != "":
                values[fld.name] = defaults[fld.name]
        return values

    def _result_node(self, result: Any) -> Any:
        title = getattr(result, "title", "Analysis result")
        summary = getattr(result, "summary", {}) or {}
        tables = getattr(result, "tables", {}) or {}
        children: list[Any] = [ui.heading(str(title), level=3)]
        if summary:
            children.append(
                ui.wrap(
                    [ui.metric(str(key), str(value)) for key, value in summary.items()],
                    gap=8.0,
                )
            )
        for table_index, (table_name, rows) in enumerate(tables.items()):
            if not rows:
                continue
            headers = [str(cell) for cell in rows[0]]
            body = [[str(cell) for cell in row] for row in rows[1:]]
            children.append(ui.heading(str(table_name), level=4))
            children.append(
                ui.table(
                    headers=headers,
                    rows=body,
                    id=f"analysis-table-{table_index}",
                )
            )
        return ui.card(children, title="Result")

    def _build_worksheet_scene(self) -> Any:
        from .worksheet_scene import build_scene as build_worksheet_scene

        view = self._worksheet_view
        if view is None:
            return None
        scene = build_worksheet_scene(view, width=SCENE_WIDTH, height=SCENE_HEIGHT)
        editor = self._worksheet_editor
        if editor is not None and editor.edit_active:
            overlay = editor.editing_overlay_nodes()
            if overlay:
                scene = replace(scene, nodes=(*scene.nodes, *overlay))
        return scene

    def _ensure_worksheet_scene(self) -> Any:
        try:
            from .worksheet_editor import WorksheetEditor
            from .worksheet_scene import WorksheetScene
        except Exception:  # noqa: BLE001
            self._worksheet_view = None
            self._worksheet_editor = None
            self._worksheet_scene = None
            return None
        sheet = self._current_sheet()
        if sheet is None:
            self._worksheet_view = None
            self._worksheet_editor = None
            self._worksheet_scene = None
            return None
        if self._worksheet_view is not None and self._worksheet_view.worksheet is sheet:
            if self._worksheet_editor is None:
                self._worksheet_editor = WorksheetEditor(
                    self._worksheet_view, self.state.commands
                )
            if self._worksheet_scene is None:
                self._worksheet_scene = self._build_worksheet_scene()
            return self._worksheet_scene
        self._worksheet_view = WorksheetScene(
            sheet, width=SCENE_WIDTH, height=SCENE_HEIGHT
        )
        self._worksheet_editor = WorksheetEditor(
            self._worksheet_view, self.state.commands
        )
        self._worksheet_scene = self._build_worksheet_scene()
        self._worksheet_dirty = False
        return self._worksheet_scene

    def _worksheet_status_text(self) -> str:
        parts: list[str] = []
        editor = self._worksheet_editor
        if editor is not None:
            text = editor.status_text()
            if text:
                parts.append(text)
        if not parts:
            parts.append(
                "Click a cell, header or row number; arrows/Tab/Enter navigate; "
                "F2 or typing edits."
            )
        if self._worksheet_message:
            parts.append(self._worksheet_message)
        return " · ".join(parts)

    def _worksheet_content_node(self) -> Any:
        scene = self._ensure_worksheet_scene()
        header = ui.section_header(
            "Worksheet",
            "Virtualized GPU worksheet grid (GPUI Scene2D). Click cells; "
            "arrows/Tab/Enter navigate; F2, typing or double-click edits "
            "inline (Enter commits, Esc cancels).",
        )
        if scene is None:
            return ui.vstack(
                [header, ui.text("No worksheet in this project.", tone="secondary")],
                id="worksheet-content",
                gap=10.0,
            )
        return ui.vstack(
            [
                header,
                ui.text(
                    self._worksheet_status_text(),
                    tone="secondary",
                    id="worksheet-status",
                ),
                scene,
            ],
            id="worksheet-content",
            gap=10.0,
        )

    # -- lookups ------------------------------------------------------------
    def _current_sheet(self):
        source = self.state.active_sheet
        if source:
            sheet = self.state.project.sheet(source)
            if sheet is not None:
                return sheet
        for book in self.state.project.workbooks:
            for sheet in book.sheets:
                return sheet
        return None

    def _first_sheet_source(self) -> str:
        for book in self.state.project.workbooks:
            for sheet in book.sheets:
                return f"{book.name}/{sheet.name}"
        return ""

    def _sheet_options(self) -> list[str | tuple[str, str]]:
        options: list[tuple[str, str]] = []
        for book in self.state.project.workbooks:
            for sheet in book.sheets:
                source = f"{book.name}/{sheet.name}"
                options.append((source, source))
        return options or [("", "No worksheet")]

    def _columns_for(self, source: str) -> list[str]:
        sheet = self.state.project.sheet(source)
        if sheet is None:
            return []
        return [column.name for column in sheet.columns]

    def _selected_plot_spec(self) -> PlotSpec | None:
        graph = self.state.active_graph
        selection = self.state.selection or ""
        parts = selection.split(":")
        if graph is None or len(parts) != 3 or parts[0] != "plot":
            return None
        try:
            layer_index, plot_index = int(parts[1]), int(parts[2])
        except ValueError:
            return None
        if not 0 <= layer_index < len(graph.layers):
            return None
        layer = graph.layers[layer_index]
        if not 0 <= plot_index < len(layer.plots):
            return None
        return layer.plots[plot_index]

    def _selected_layer(self) -> Layer | None:
        graph = self.state.active_graph
        selection = self.state.selection or ""
        parts = selection.split(":")
        if graph is None or len(parts) < 2 or not parts[1].isdigit():
            return None
        index = int(parts[1])
        if 0 <= index < len(graph.layers):
            return graph.layers[index]
        return None

    # -- event entry points -------------------------------------------------
    def on_scene2d_event(self, event: Scene2DEvent, context: Any) -> None:
        if event.node_id == "worksheet-scene":
            self._handle_worksheet_scene_event(event, context)
            return
        controller = self._controller
        if controller is None:
            context.acknowledge(event)
            return
        user_input = event.input
        outcome = InteractionOutcome()
        if isinstance(user_input, Scene2DLifecycleInput):
            if user_input.reason in {
                "section_changed",
                "suspended",
                "disconnected",
                "focus_lost",
                "window_inactive",
            }:
                controller.cancel_drag()
            context.acknowledge(event)
            self._publish(context, request_id=event.id)
            return
        try:
            if isinstance(user_input, Scene2DPointerInput):
                x, y = user_input.x, user_input.y
                if user_input.phase == "down":
                    outcome = controller.on_pointer_down(
                        x,
                        y,
                        user_input.hit_id,
                        modifiers=user_input.modifiers,
                    )
                elif user_input.phase == "move":
                    outcome = controller.on_pointer_move(x, y, hit_id=user_input.hit_id)
                elif user_input.phase == "up":
                    outcome = controller.on_pointer_up(x, y, hit_id=user_input.hit_id)
                elif user_input.phase == "cancel":
                    changed = controller.cancel_drag()
                    outcome = InteractionOutcome(changed=changed)
            elif isinstance(user_input, Scene2DKeyInput):
                if user_input.phase == "down":
                    outcome = controller.on_key(user_input.key, user_input.modifiers)
            elif isinstance(user_input, Scene2DActivateInput):
                # Accessibility activation behaves like a click on the hit target.
                outcome = controller.on_pointer_down(
                    0.0, 0.0, user_input.hit_id or user_input.id
                )
        except Exception as exc:  # noqa: BLE001
            context.reject(event, "gpui_input_failed", str(exc))
            return

        context.acknowledge(event)
        if outcome.action:
            self._dispatch_action(outcome.action, event)
            self._publish(context, request_id=event.id)
            return
        if outcome.changed or self.state.revision != self._last_published_revision:
            self._publish(context, request_id=event.id)
            return
        if self._hover_key() != self._last_hover_key:
            self._publish(context, request_id=event.id)

    def _clear_worksheet_cell(self) -> bool:
        view = self._worksheet_view
        editor = self._worksheet_editor
        if view is None or editor is None or view.selected_cell is None:
            return False
        row, col = view.selected_cell
        column = view.worksheet.columns[col] if 0 <= col < view.num_columns else None
        if column is None or row >= len(column):
            return False
        try:
            blank = view.coerce_value(col, "")
        except ValueError:
            return False
        current = column.get(row)
        if isinstance(current, float) and math.isnan(current):
            if isinstance(blank, float) and math.isnan(blank):
                return False
        elif current == blank:
            return False
        view.prepare_column_for_write(col)
        self.state.commands.push(SetCellValueCommand(view.worksheet, row, col, blank))
        view.selected_cell = (row, col)
        self.state.dirty = True
        self.state.mark_changed()
        return True

    def _handle_worksheet_scene_event(self, event: Scene2DEvent, context: Any) -> None:
        user_input = event.input
        if self._worksheet_view is None:
            self._ensure_worksheet_scene()
        editor = self._worksheet_editor
        view = self._worksheet_view
        if editor is None or view is None:
            context.acknowledge(event)
            return
        action: str | None = None
        message = ""
        was_editing = bool(editor.edit_active)
        try:
            if isinstance(user_input, Scene2DPointerInput):
                timestamp = None
                if user_input.timestamp_ns:
                    timestamp = user_input.timestamp_ns / 1_000_000_000.0
                action = editor.on_pointer(
                    user_input.phase,
                    user_input.x,
                    user_input.y,
                    user_input.hit_id,
                    timestamp=timestamp,
                )
            elif isinstance(user_input, Scene2DKeyInput):
                if user_input.phase == "down":
                    mods = {str(item).lower() for item in user_input.modifiers}
                    primary = bool({"ctrl", "control", "meta", "cmd", "command"} & mods)
                    shift = "shift" in mods
                    key_name = str(user_input.key).lower()
                    if not editor.edit_active and primary and key_name == "z":
                        undone = self.state.redo() if shift else self.state.undo()
                        action = "commit" if undone else None
                        if not undone:
                            message = (
                                "Nothing to undo." if not shift else "Nothing to redo."
                            )
                    elif not editor.edit_active and primary and key_name == "y":
                        redone = self.state.redo()
                        action = "commit" if redone else None
                        if not redone:
                            message = "Nothing to redo."
                    else:
                        action = editor.on_key(user_input.key, user_input.modifiers)
                    if (
                        action is None
                        and was_editing
                        and editor.edit_active
                        and user_input.key in ("Enter", "Tab", "Return")
                    ):
                        message = "Invalid number — edit is still active."
                    if action == "delete":
                        if self._clear_worksheet_cell():
                            action = "commit"
                        else:
                            message = "Select a cell to clear its value."
            elif isinstance(user_input, Scene2DLifecycleInput):
                if editor.edit_active:
                    editor.cancel()
                context.acknowledge(event)
                return
        except Exception as exc:  # noqa: BLE001
            context.reject(event, "gpui_worksheet_input_failed", str(exc))
            return
        context.acknowledge(event)
        if action is None and not message:
            return
        self._worksheet_message = message
        if action == "commit":
            self.state.dirty = True
            self.state.mark_changed()
        from gpui_toolkit import patch_op

        old_scene = self._worksheet_scene
        new_scene = self._build_worksheet_scene()
        self._worksheet_scene = new_scene
        ops: list[dict[str, Any]] = []
        if old_scene is not None and new_scene is not None:
            ops.append(patch_op(old_scene, new_scene))
        ops.append(
            {
                "op": "set",
                "id": "worksheet-status",
                "property": "text",
                "value": self._worksheet_status_text(),
            }
        )
        self._worksheet_dirty = False
        self.sections = self._build_sections()
        context.patch(ops, request_id=event.id)

    def on_action(self, event: Any, context: Any) -> None:
        action = event.action or ""
        payload = dict(getattr(event, "payload", None) or {})
        if action == "ui.palette_query":
            context.acknowledge(event)
            if self._palette is not None:
                self._palette.set_query(str(_payload_value(payload, "value") or ""))
            context.patch(
                [
                    {
                        "op": "replace",
                        "id": "palette-results",
                        "node": self._palette_results_node().to_spec(),
                    }
                ],
                request_id=getattr(event, "id", None),
            )
            return
        context.acknowledge(event)
        publish = self._dispatch_action(action, event)
        if publish:
            self._publish(context, request_id=event.id)

    def _dispatch_action(self, action: str, event: Any) -> bool:
        payload = dict(getattr(event, "payload", None) or {})
        node_id = str(getattr(event, "node_id", "") or "")
        state = self.state
        graph = state.active_graph

        if action == "ui.undo":
            return state.undo()
        if action == "ui.redo":
            return state.redo()
        if action == "ui.zoom_in":
            return self._controller.zoom_in() if self._controller else False
        if action == "ui.zoom_out":
            return self._controller.zoom_out() if self._controller else False
        if action == "ui.fit":
            return self._controller.fit() if self._controller else False
        if action == "ui.toggle_grid" and graph is not None:
            state.commands.push(
                SetAttributesCommand(
                    graph, "Toggle Grid", show_grid=not bool(graph.show_grid)
                )
            )
            state.dirty = True
            state.mark_changed()
            return True
        if action == "ui.toggle_hover":
            state.hover_enabled = not state.hover_enabled
            if not state.hover_enabled and self._controller is not None:
                self._controller.last_hover = None
            state.mark_changed()
            return True
        if action == "ui.add_annotation":
            added = state.add_annotation("New text")
            if added is not None:
                self.status_message = "Double-click the annotation to edit its text"
                return True
            return False
        if action == "ui.add_hline":
            return state.add_reference_line("h") is not None
        if action == "ui.add_vline":
            return state.add_reference_line("v") is not None
        if action.startswith("ui.draw."):
            kind = action.split("ui.draw.", 1)[1]
            added = state.add_drawing(kind)
            if added is not None:
                self.status_message = f"Added {added.kind.value} drawing"
                return True
            return False
        if action in {
            "ui.set_drawing_text",
            "ui.set_drawing_color",
            "ui.set_drawing_width",
        }:
            element_id = state.selection or ""
            if not element_id.startswith("drawing:"):
                return False
            shape = state.drawing(element_id.split(":", 1)[1])
            if shape is None:
                return False
            if action == "ui.set_drawing_text":
                value = str(_payload_value(payload, "value") or "")
                updated = replace(shape, text=value)
            elif action == "ui.set_drawing_color":
                value = str(_payload_value(payload, "value") or "").strip()
                if not value:
                    return False
                updated = replace(shape, color=value)
            else:
                try:
                    width = max(
                        0.5, min(50.0, float(_payload_value(payload, "value", 1.5)))
                    )
                except (TypeError, ValueError):
                    return False
                updated = replace(shape, line_width=width)
            return state.replace_drawing(updated)
        if action == "ui.delete":
            return state.delete_selection()
        if action == "ui.edit_inline":
            return state.begin_edit()
        if action == "ui.select_graph":
            value = _payload_value(payload, "value")
            if value and state.project.graph(str(value)) is not None:
                state.set_active_graph(str(value))
                return True
            return False
        if action == "ui.select_layer" and node_id.startswith("layer-btn-"):
            try:
                index = int(node_id.rsplit("-", 1)[1])
            except ValueError:
                index = 0
            if graph is not None and 0 <= index < len(graph.layers):
                layer = graph.layers[index]
                state.select(f"plot:{index}:0" if layer.plots else f"axis:{index}:x")
                return True
            return False
        if action == "ui.select_plot" and node_id.startswith("plot-btn-"):
            try:
                _a, _b, layer_text, plot_text = node_id.split("-", 3)
                state.select(f"plot:{int(layer_text)}:{int(plot_text)}")
                return True
            except (ValueError, IndexError):
                return False
        if action == "ui.set_graph_title" and graph is not None:
            value = str(_payload_value(payload, "value") or "")
            if graph.title != value:
                state.commands.push(
                    SetAttributesCommand(graph, "Edit Figure Title", title=value)
                )
                state.dirty = True
                state.mark_changed()
            return True
        if (
            action in {"ui.set_x_label", "ui.set_y_label", "ui.set_y2_label"}
            and graph is not None
        ):
            value = str(_payload_value(payload, "value") or "")
            attr = {
                "ui.set_x_label": "x_label",
                "ui.set_y_label": "y_label",
                "ui.set_y2_label": "y2_label",
            }[action]
            layer = self._selected_layer() or graph.first_layer
            if getattr(layer, attr) != value:
                state.commands.push(
                    SetAttributesCommand(layer, "Edit Axis Label", **{attr: value})
                )
                state.dirty = True
                state.mark_changed()
            return True
        if (
            action
            in {
                "ui.set_x_min",
                "ui.set_x_max",
                "ui.set_y_min",
                "ui.set_y_max",
            }
            and graph is not None
        ):
            layer = self._selected_layer() or graph.first_layer
            attr = {
                "ui.set_x_min": "x_min",
                "ui.set_x_max": "x_max",
                "ui.set_y_min": "y_min",
                "ui.set_y_max": "y_max",
            }[action]
            raw = str(_payload_value(payload, "value") or "").strip()
            if raw:
                try:
                    value: float | None = float(raw)
                except ValueError:
                    return True
                if not math.isfinite(value):
                    return True
            else:
                value = None
            if getattr(layer, attr) != value:
                state.commands.push(
                    SetAttributesCommand(layer, "Edit Axis Limits", **{attr: value})
                )
                state.dirty = True
                state.mark_changed()
            return True
        if action == "ui.set_graph_type" and graph is not None:
            value = str(_payload_value(payload, "value") or "")
            if value and value != str(graph.graph_type):
                try:
                    state.commands.push(SetGraphTypeCommand(graph, value))
                except ValueError:
                    return False
                state.dirty = True
                state.mark_changed()
            return True
        if action == "ui.set_selection_text":
            target = state.editable_target(state.selection or "")
            value = str(_payload_value(payload, "value") or "")
            if target is not None:
                obj, attr, current = target
                if current != value:
                    state.commands.push(
                        SetAttributesCommand(obj, "Edit Text", **{attr: value})
                    )
                    state.dirty = True
                    state.mark_changed()
            return True
        if action in {
            "ui.set_annotation_x",
            "ui.set_annotation_y",
            "ui.set_annotation_size",
        }:
            if (
                graph is not None
                and state.selection
                and state.selection.startswith("annotation:")
            ):
                try:
                    index = int(state.selection.split(":", 1)[1])
                    value = float(_payload_value(payload, "value"))
                except (ValueError, TypeError):
                    return False
                field = {
                    "ui.set_annotation_x": "x",
                    "ui.set_annotation_y": "y",
                    "ui.set_annotation_size": "size",
                }[action]
                if field == "size":
                    value = max(4.0, min(200.0, value))
                state.set_annotation_fields(index, {field: value})
            return True
        if action in {"ui.set_plot_style", "ui.set_plot_line_style"}:
            spec = self._selected_plot_spec()
            value = str(_payload_value(payload, "value") or "")
            if spec is None or not value:
                return False
            if action == "ui.set_plot_style":
                try:
                    attrs = {"style": PlotStyle(value)}
                except ValueError:
                    return False
                label = "Edit Plot Style"
            else:
                attrs = {"line_style": value}
                label = "Edit Line Style"
            state.commands.push(SetAttributesCommand(spec, label, **attrs))
            state.dirty = True
            state.mark_changed()
            return True
        if action in {"ui.set_plot_legend", "ui.set_plot_color", "ui.set_plot_width"}:
            spec = self._selected_plot_spec()
            if spec is None:
                return False
            if action == "ui.set_plot_legend":
                value = str(_payload_value(payload, "value") or "")
                if spec.legend != value:
                    state.commands.push(
                        SetAttributesCommand(spec, "Edit Legend", legend=value)
                    )
            elif action == "ui.set_plot_color":
                value = str(_payload_value(payload, "value") or "").strip()
                if spec.color != value:
                    state.commands.push(
                        SetAttributesCommand(spec, "Edit Plot Colour", color=value)
                    )
            else:
                try:
                    value = max(0.1, float(_payload_value(payload, "value", 2.0)))
                except (TypeError, ValueError):
                    return False
                if float(spec.line_width) != value:
                    state.commands.push(
                        SetAttributesCommand(spec, "Edit Line Width", line_width=value)
                    )
            state.dirty = True
            state.mark_changed()
            return True
        if action in {"ui.set_x_scale", "ui.set_y_scale"}:
            layer = self._selected_layer() or (graph.first_layer if graph else None)
            if layer is None:
                return False
            value = str(_payload_value(payload, "value") or "")
            if value not in ("linear", "log"):
                return False
            attr = "x_scale" if action == "ui.set_x_scale" else "y_scale"
            state.commands.push(
                SetAttributesCommand(layer, "Edit Axis Scale", **{attr: value})
            )
            state.dirty = True
            state.mark_changed()
            return True
        if action == "ui.set_theme":
            value = str(_payload_value(payload, "value") or "")
            if value in APP_CANVAS_THEMES and value != state.app_theme:
                state.app_theme = value
                state.mark_changed()
                return True
            return False
        if action == "ui.set_plot_symbol":
            spec = self._selected_plot_spec()
            value = str(_payload_value(payload, "value"))
            if spec is None or spec.symbol == value:
                return False
            state.commands.push(
                SetAttributesCommand(spec, "Edit Plot Symbol", symbol=value)
            )
            state.dirty = True
            state.mark_changed()
            return True
        if action == "ui.set_plot_yaxis":
            spec = self._selected_plot_spec()
            value = str(_payload_value(payload, "value") or "left")
            if spec is None or value not in ("left", "right") or spec.y_axis == value:
                return False
            state.commands.push(
                SetAttributesCommand(spec, "Edit Plot Y Axis", y_axis=value)
            )
            state.dirty = True
            state.mark_changed()
            return True
        if action == "ui.set_show_legend" and graph is not None:
            value = bool(_payload_value(payload, "value", True))
            layer = self._selected_layer() or graph.first_layer
            if bool(layer.show_legend) != value:
                state.commands.push(
                    SetAttributesCommand(layer, "Toggle Legend", show_legend=value)
                )
                state.dirty = True
                state.mark_changed()
            return True
        if action == "ui.add_plot":
            return self._add_plot_with_columns()
        if action == "ui.add_plot_x":
            self._pending_plot_x = str(
                _payload_value(payload, "value", "X") or ""
            ).strip()
            return False
        if action == "ui.add_plot_y":
            self._pending_plot_y = str(
                _payload_value(payload, "value", "Y") or ""
            ).strip()
            return False
        if action == "ui.add_layer" and graph is not None:
            layer_name = f"Layer {len(graph.layers) + 1}"
            state.commands.push(AddLayerCommand(graph, Layer(layer_name)))
            state.dirty = True
            state.mark_changed()
            return True
        if action == "ui.analysis_tool":
            value = str(_payload_value(payload, "value") or "")
            if value in ANALYSIS_TOOLS:
                self.analysis_tool = value
                self.analysis_result = None
                return True
            return False
        if action.startswith("ui.analysis_field:"):
            try:
                _prefix, tool, field = action.split(":", 2)
            except ValueError:
                return False
            value = _payload_value(payload, "value")
            self._analysis_form_values[f"{tool}:{field}"] = value
            return False
        if action.startswith("analysis.run:"):
            tool_id = action.split(":", 1)[1]
            self.analysis_tool = tool_id
            return self._run_analysis(tool_id)
        if action == "ui.save":
            return self._save_project()
        if action == "ui.export":
            return self._export_current_graph()
        if action == "ui.set_export_path":
            self.export_path = str(_payload_value(payload, "value") or "").strip()
            return False
        if action == "ui.open_project":
            path = str(_payload_value(payload, "value") or "").strip()
            if path:
                return self._open_project(path)
            return False
        # Keyboard-originated action names from InteractionOutcome.
        if action == "save":
            return self._save_project()
        if action == "export":
            return self._export_current_graph()
        if action == "zoom_in" and self._controller is not None:
            return self._controller.zoom_in()
        if action == "zoom_out" and self._controller is not None:
            return self._controller.zoom_out()
        if action == "fit" and self._controller is not None:
            return self._controller.fit()
        if action == "new_annotation":
            return self._dispatch_action("ui.add_annotation", event)
        if action == "add_refline":
            return self._dispatch_action("ui.add_hline", event)
        if action == "open":
            return False
        if action in {"ui.command_palette", "command_palette", "tools.palette"}:
            if self._palette is not None:
                if self._palette.is_open:
                    self._palette.close()
                else:
                    self._palette.open("")
            return True
        if action == "ui.palette_close":
            if self._palette is not None:
                self._palette.close()
            return True
        if action == "ui.palette_run" and self._palette is not None:
            prefix = "palette-result-"
            if node_id.startswith(prefix):
                action_id = node_id[len(prefix) :]
                spec = (
                    self._actions.get(action_id) if self._actions is not None else None
                )
                if spec is not None:
                    self._palette.close()
                    self._dispatch_action(spec.action, event)
            return True
        if action == "ui.palette_confirm" and self._palette is not None:
            value = payload.get("value") if "value" in payload else None
            if value not in (None, ""):
                self._palette.set_query(str(value))
            spec = self._palette.confirm()
            if spec is None:
                return False
            self._palette.close()
            self._dispatch_action(spec.action, event)
            return True
        if action.startswith("miniapp_"):
            return False
        return False

    # -- action helpers -----------------------------------------------------
    _pending_plot_x: str = ""
    _pending_plot_y: str = ""

    def _add_plot_with_columns(self) -> bool:
        graph = self.state.active_graph
        if graph is None:
            return False
        source = self.state.active_sheet or self._first_sheet_source()
        sheet = self.state.project.sheet(source)
        if sheet is None:
            self.status_message = "No worksheet available"
            return True
        columns = [column.name for column in sheet.columns]
        if not columns:
            self.status_message = "The active worksheet has no columns"
            return True
        x_default = next(
            (name for name in columns if name.upper().startswith("X")),
            columns[0],
        )
        y_default = next(
            (
                name
                for name in columns
                if name != x_default and name.upper().startswith("Y")
            ),
            columns[1] if len(columns) > 1 else columns[0],
        )
        x_name = self._pending_plot_x or x_default
        y_name = self._pending_plot_y or y_default
        if sheet.column(x_name) is None:
            x_name = x_default
        if sheet.column(y_name) is None:
            y_name = y_default
        spec = PlotSpec(
            source=source,
            x=x_name,
            y=y_name,
            style=PlotStyle.LINE_SYMBOL,
            legend=y_name,
        )
        self.state.commands.push(AddPlotCommand(graph, graph.first_layer, spec))
        self.state.selection = f"plot:0:{len(graph.first_layer.plots) - 1}"
        self.state.dirty = True
        self.state.mark_changed()
        self.status_message = f"Added plot {y_name} vs {x_name}"
        return True

    def _run_analysis(self, tool_id: str) -> bool:
        spec = ANALYSIS_TOOLS.get(tool_id)
        if spec is None:
            self.status_message = f"Unknown analysis tool {tool_id!r}"
            return True
        sheet_source = self.state.active_sheet or self._first_sheet_source()
        columns = self._columns_for(sheet_source)
        values = self._analysis_values(tool_id, sheet_source, columns)
        params: dict[str, Any] = {}
        for fld in spec.fields:
            key = f"{tool_id}:{fld.name}"
            raw = self._analysis_form_values.get(key, values.get(fld.name, fld.default))
            if fld.kind == "number":
                if raw in (None, ""):
                    params[fld.name] = None
                else:
                    try:
                        params[fld.name] = float(raw)
                    except (TypeError, ValueError):
                        params[fld.name] = fld.default
            else:
                params[fld.name] = raw
        params["sheet"] = sheet_source
        try:
            result = run_analysis_action(spec.run_action, self.state.project, params)
            self.analysis_result = result
            self.status_message = f"{spec.label}: done"
        except Exception as exc:  # noqa: BLE001
            self.analysis_result = None
            self.status_message = f"{spec.label} failed: {exc}"
        return True

    def _save_project(self) -> bool:
        try:
            if not self.state.project_path:
                self.state.project_path = str(Path.cwd() / "untitled.rsproj")
            saved = self.state.save()
            self.status_message = f"Saved {saved}"
        except Exception as exc:  # noqa: BLE001
            self.status_message = f"Save failed: {exc}"
        return True

    def _export_current_graph(self) -> bool:
        graph = self.state.active_graph
        if graph is None:
            self.status_message = "No graph to export"
            return True
        target = self.export_path.strip()
        if not target:
            target = str(Path.cwd() / f"{_safe_filename(graph.name)}.png")
        target_path = Path(target)
        if target_path.suffix.lower() not in {
            ".png",
            ".pdf",
            ".svg",
            ".eps",
            ".tif",
            ".tiff",
            ".jpg",
            ".jpeg",
        }:
            target_path = target_path.with_suffix(".png")
        try:
            written = export_graph(
                graph,
                self.state.project,
                target_path,
                dpi=200,
                theme=self.state.app_theme,
            )
            self.status_message = f"Exported {written}"
        except Exception as exc:  # noqa: BLE001
            self.status_message = f"Export failed: {exc}"
        return True

    def _open_project(self, path: str) -> bool:
        try:
            state = EditorState.open(path)
        except Exception as exc:  # noqa: BLE001
            self.status_message = f"Open failed: {exc}"
            return True
        state.app_theme = self.app_theme
        self.state = state
        self._controller = EditorController(state)
        self.analysis_result = None
        self._analysis_form_values.clear()
        self._pending_plot_x = ""
        self._pending_plot_y = ""
        self._scene = None
        self._force_scene_replace = True
        self._worksheet_view = None
        self._worksheet_editor = None
        self._worksheet_scene = None
        self._worksheet_dirty = True
        self._worksheet_message = ""
        self._build_scene()
        self.status_message = f"Opened {path}"
        return True

    # -- revisioned publication --------------------------------------------
    def _hover_key(self) -> tuple[Any, ...]:
        hover = self._controller.last_hover if self._controller is not None else None
        crosshair = (
            self._controller.last_crosshair if self._controller is not None else None
        )
        return (
            None
            if hover is None
            else (hover.series_id, hover.row, round(hover.x, 6), round(hover.y, 6)),
            None
            if crosshair is None
            else (
                crosshair.panel_index,
                round(crosshair.x, 2),
                round(crosshair.y, 2),
            ),
        )

    def _publish(self, context: Any, *, request_id: str | None = None) -> None:
        from gpui_toolkit import patch_op, replace_op

        old_scene = self._scene
        new_scene = self._build_scene()
        force_replace = bool(getattr(self, "_force_scene_replace", False))
        self._force_scene_replace = False
        ops: list[dict[str, Any]] = []
        if old_scene is not None and new_scene is not None and not force_replace:
            ops.append(patch_op(old_scene, new_scene))
        elif new_scene is not None:
            if old_scene is not None or force_replace:
                ops.append(replace_op(new_scene))
            else:
                ops.append(
                    {
                        "op": "replace",
                        "id": "figure-workspace",
                        "node": ui.wrap(
                            [self._canvas_node(), self._inspector_container_node()],
                            id="figure-workspace",
                            gap=14.0,
                        ).to_spec(),
                    }
                )
        ops.append(
            {
                "op": "replace",
                "id": "inspector-content",
                "node": self._inspector_container_node().to_spec(),
            }
        )
        ops.append(
            {
                "op": "replace",
                "id": "analysis-content",
                "node": self._analysis_content_node().to_spec(),
            }
        )
        if self._worksheet_dirty:
            ops.append(
                {
                    "op": "replace",
                    "id": "worksheet-content",
                    "node": self._worksheet_content_node().to_spec(),
                }
            )
            self._worksheet_dirty = False
        ops.append(
            {
                "op": "replace",
                "id": "palette-content",
                "node": self._palette_container_node().to_spec(),
            }
        )
        ops.append(
            {
                "op": "set",
                "id": "figure-status",
                "property": "text",
                "value": self.status_message,
            }
        )
        ops.append(
            {
                "op": "set",
                "id": "toolbar-palette",
                "property": "selected",
                "value": bool(self._palette and self._palette.is_open),
            }
        )
        graph = self.state.active_graph
        ops.append(
            {
                "op": "set",
                "id": "toolbar-grid",
                "property": "selected",
                "value": bool(getattr(graph, "show_grid", False)),
            }
        )
        ops.append(
            {
                "op": "set",
                "id": "toolbar-hover",
                "property": "selected",
                "value": bool(self.state.hover_enabled),
            }
        )
        self._last_hover_key = self._hover_key()
        self._last_published_revision = self.state.revision
        self.sections = self._build_sections()
        context.patch(ops, request_id=request_id)

    def on_session_shutdown(self, context: Any) -> None:
        return None


def _payload_value(payload: dict[str, Any], key: str, default: Any = None) -> Any:
    if key in payload:
        return payload[key]
    if "value" in payload:
        return payload["value"]
    return default


def _safe_filename(name: str) -> str:
    cleaned = "".join(
        ch if ch.isalnum() or ch in "-_." else "_" for ch in str(name)
    ).strip("._")
    return cleaned or "graph"


def build_app(
    *,
    project_path: str | None = None,
    app_theme: str = "classic-dark",
    export_path: str | None = None,
) -> GraphMatrixGPUIApp:
    state = _initial_state(project_path)
    state.app_theme = app_theme
    app = GraphMatrixGPUIApp(
        state=state,
        app_theme=app_theme,
        export_path=export_path or "",
    )
    return app


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json

    args_list = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="graphmatrix-gpui",
        description="GraphMatrix experimental GPUI WYSIWYG frontend",
    )
    parser.add_argument(
        "project",
        nargs="?",
        default=os.environ.get("GRAPHMATRIX_GPUI_PROJECT") or None,
        help="optional .rsproj to open",
    )
    parser.add_argument(
        "--theme",
        default=os.environ.get("GRAPHMATRIX_GPUI_THEME", "classic-dark"),
        help="application theme preset (default: classic-dark)",
    )
    parser.add_argument(
        "--export",
        default=os.environ.get("GRAPHMATRIX_GPUI_EXPORT", ""),
        help="default export path",
    )
    parser.add_argument(
        "--dump-ir",
        action="store_true",
        help="print the GPUI IR JSON and exit (headless validation)",
    )
    ns = parser.parse_args(args_list)
    if ns.project:
        os.environ["GRAPHMATRIX_GPUI_PROJECT"] = str(ns.project)
    os.environ["GRAPHMATRIX_GPUI_THEME"] = str(ns.theme)
    if ns.export:
        os.environ["GRAPHMATRIX_GPUI_EXPORT"] = str(ns.export)
    os.environ.setdefault("GPUI_PYTHON", sys.executable)
    app = build_app(
        project_path=ns.project,
        app_theme=ns.theme,
        export_path=ns.export or None,
    )
    if ns.dump_ir or os.environ.get("GPUI_TOOLKIT_DUMP_IR") == "1":
        print(json.dumps(app.to_spec(), indent=2))
        return 0
    app.run()
    return 0


# Local import kept after class definition to avoid circular imports during
# module initialisation in tests that import specific helpers.
from .analysis_ui import run_analysis_action  # noqa: E402

__all__ = ["SCENE_HEIGHT", "SCENE_WIDTH", "GraphMatrixGPUIApp", "build_app", "main"]
