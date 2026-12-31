"""Editor state and undoable mutations for the GPUI frontend.

The state owns the project, the active graph, selection, inline-edit buffer,
drag snapshots and view transform. All persistent edits go through the core
`CommandStack`; drags mutate live for responsiveness and record one command on
release.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from graphmatrix.core.commands import (
    Command,
    CommandStack,
    RemoveAnnotationCommand,
    RemoveLayerCommand,
    RemovePlotCommand,
    RemoveReferenceLineCommand,
    SetAttributesCommand,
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
from graphmatrix.core.model.graph import next_annotation_position

from .chart_ux import DrawingShape, ShapeKind
from .layout import FigureLayout, compute_layout


class MultiAttributeCommand(Command):
    """Set several attributes on one object in a single undoable step."""

    def __init__(
        self,
        target: Any,
        fields: dict[str, Any],
        *,
        label: str = "Edit",
        old_fields: dict[str, Any] | None = None,
        already_applied: bool = False,
    ) -> None:
        self._target = target
        self._new = copy.deepcopy(fields)
        self._already_applied = already_applied
        if old_fields is None:
            self._old = {key: copy.deepcopy(getattr(target, key)) for key in fields}
        else:
            self._old = copy.deepcopy(old_fields)
        self.label = label

    def execute(self) -> None:
        if self._already_applied:
            self._already_applied = False
            return
        for key, value in self._new.items():
            setattr(self._target, key, copy.deepcopy(value))

    def undo(self) -> None:
        for key, value in self._old.items():
            setattr(self._target, key, copy.deepcopy(value))


@dataclass
class DragState:
    element_id: str
    handle: str | None
    start_x: float
    start_y: float
    snapshot: dict[str, Any] = field(default_factory=dict)
    changed: bool = False
    last_x: float = 0.0
    last_y: float = 0.0


@dataclass
class EditorState:
    project: Project
    project_path: str | None = None
    commands: CommandStack = field(default_factory=CommandStack)
    active_graph_name: str | None = None
    selection: str | None = None
    hover: Any = None
    editing_id: str | None = None
    edit_buffer: str = ""
    drag: DragState | None = None
    zoom: float = 1.0
    pan: tuple[float, float] = (0.0, 0.0)
    app_theme: str = "classic-dark"
    hover_enabled: bool = True
    dirty: bool = False
    revision: int = 0
    active_sheet: str | None = None

    # -- construction --------------------------------------------------------
    @classmethod
    def default(cls) -> EditorState:
        project = _sample_project()
        state = cls(project=project)
        if project.graphs:
            state.active_graph_name = project.graphs[0].name
        state.active_sheet = _first_sheet_source(project)
        return state

    @classmethod
    def open(cls, path: str | Path) -> EditorState:
        path = Path(path)
        project = Project.open(path)
        state = cls(project=project, project_path=str(path))
        if project.graphs:
            state.active_graph_name = project.graphs[0].name
        state.active_sheet = _first_sheet_source(project)
        return state

    # -- change notification ------------------------------------------------
    def mark_changed(self) -> None:
        self.revision += 1

    # -- project / graph navigation ----------------------------------------
    @property
    def active_graph(self) -> Graph | None:
        if not self.project.graphs:
            return None
        if self.active_graph_name:
            found = self.project.graph(self.active_graph_name)
            if found is not None:
                return found
        return self.project.graphs[0]

    @property
    def active_graph_index(self) -> int:
        graph = self.active_graph
        if graph is None:
            return -1
        try:
            return self.project.graphs.index(graph)
        except ValueError:
            return 0

    @property
    def graph_names(self) -> list[str]:
        return [graph.name for graph in self.project.graphs]

    def set_active_graph(self, name: str) -> None:
        if self.project.graph(name) is None:
            raise ValueError(f"no graph {name!r}")
        self.active_graph_name = name
        self.selection = None
        self.editing_id = None
        self.drag = None
        self.zoom = 1.0
        self.pan = (0.0, 0.0)
        self.mark_changed()

    def set_active_sheet(self, source: str) -> None:
        self.active_sheet = source
        self.mark_changed()

    def save(self, path: str | Path | None = None) -> Path:
        target = path or self.project_path
        if not target:
            raise ValueError("no project path to save to")
        saved = self.project.save(target)
        self.project_path = str(saved)
        self.dirty = False
        return saved

    # -- layout / selection -------------------------------------------------
    def layout(
        self, *, width: float | None = None, height: float | None = None
    ) -> FigureLayout:
        graph = self.active_graph
        if graph is None:
            raise ValueError("project has no graph")
        from .layout import DEFAULT_HEIGHT, DEFAULT_WIDTH

        return compute_layout(
            self.project,
            graph,
            width=DEFAULT_WIDTH if width is None else float(width),
            height=DEFAULT_HEIGHT if height is None else float(height),
            app_theme=self.app_theme,
            selection=self.selection,
            zoom=self.zoom,
            pan=self.pan,
            hover_enabled=self.hover_enabled,
        )

    def select(self, element_id: str | None) -> None:
        if element_id == "":
            element_id = None
        if element_id == self.selection:
            return
        self.selection = element_id
        if self.editing_id and self.editing_id != element_id:
            self.cancel_edit()
        self.mark_changed()

    def clear_selection(self) -> None:
        self.select(None)

    def selected_element_id(self) -> str | None:
        return self.selection

    def selection_kind(self) -> str | None:
        if not self.selection or self.active_graph is None:
            return None
        try:
            layout = self.layout()
        except Exception:  # noqa: BLE001 - empty/malformed project
            return None
        element = layout.element(self.selection)
        return element.kind if element is not None else None

    def selected_layer_index(self) -> int:
        if not self.selection:
            return 0
        parts = self.selection.split(":")
        if len(parts) >= 2 and parts[1].isdigit():
            return int(parts[1])
        graph = self.active_graph
        if graph is not None and self.selection == "title":
            return 0
        return 0

    # -- overrides ----------------------------------------------------------
    def _override_dict(self) -> dict[str, dict[str, Any]]:
        graph = self.active_graph
        if graph is None:
            return {}
        layout = getattr(graph, "layout", None)
        if not isinstance(layout, dict):
            graph.layout = {}
            layout = graph.layout
        wysiwyg = layout.get("wysiwyg")
        if not isinstance(wysiwyg, dict):
            wysiwyg = {}
            layout["wysiwyg"] = wysiwyg
        return wysiwyg

    def override(self, element_id: str) -> dict[str, Any]:
        value = self._override_dict().get(element_id)
        return dict(value) if isinstance(value, dict) else {}

    def set_override(
        self,
        element_id: str,
        fields: dict[str, Any] | None,
        *,
        live: bool = False,
        label: str = "Move Element",
    ) -> None:
        graph = self.active_graph
        if graph is None:
            return
        wysiwyg = self._override_dict()
        old_layout = copy.deepcopy(graph.layout)
        current = wysiwyg.get(element_id)
        merged = dict(current) if isinstance(current, dict) else {}
        if fields:
            for key, value in fields.items():
                if value is None:
                    merged.pop(key, None)
                else:
                    merged[key] = value
        if merged:
            wysiwyg[element_id] = merged
        else:
            wysiwyg.pop(element_id, None)
        new_layout = copy.deepcopy(graph.layout)
        self.dirty = True
        if live:
            self.mark_changed()
            return
        if new_layout == old_layout:
            return
        self.commands.push(
            MultiAttributeCommand(
                graph,
                {"layout": new_layout},
                label=label,
                old_fields={"layout": old_layout},
            )
        )
        self.mark_changed()

    # -- annotations / reference lines --------------------------------------
    def annotation(self, index: int) -> Annotation | None:
        graph = self.active_graph
        if graph is None or not 0 <= index < len(graph.annotations):
            return None
        return graph.annotations[index]

    def reference_line(
        self, layer_index: int, ref_index: int
    ) -> tuple[Layer, ReferenceLine] | None:
        graph = self.active_graph
        if graph is None or not 0 <= layer_index < len(graph.layers):
            return None
        layer = graph.layers[layer_index]
        if not 0 <= ref_index < len(layer.ref_lines):
            return None
        return layer, layer.ref_lines[ref_index]

    def set_annotation_fields(
        self,
        index: int,
        fields: dict[str, Any],
        *,
        live: bool = False,
        label: str = "Edit Annotation",
        old_fields: dict[str, Any] | None = None,
    ) -> None:
        annotation = self.annotation(index)
        if annotation is None:
            return
        self.dirty = True
        if live:
            for key, value in fields.items():
                setattr(annotation, key, value)
            self.mark_changed()
            return
        if old_fields is not None:
            self.commands.push(
                MultiAttributeCommand(
                    annotation,
                    fields,
                    label=label,
                    old_fields=old_fields,
                    already_applied=True,
                )
            )
            self.mark_changed()
            return
        changed = {
            key: value
            for key, value in fields.items()
            if getattr(annotation, key) != value
        }
        if changed:
            self.commands.push(MultiAttributeCommand(annotation, changed, label=label))
            self.mark_changed()

    def set_reference_line_position(
        self,
        layer_index: int,
        ref_index: int,
        position: float,
        *,
        live: bool = False,
        old_position: float | None = None,
    ) -> None:
        found = self.reference_line(layer_index, ref_index)
        if found is None:
            return
        _layer, line = found
        self.dirty = True
        if live:
            line.position = float(position)
            self.mark_changed()
            return
        if old_position is not None:
            if float(old_position) == float(position):
                return
            self.commands.push(
                MultiAttributeCommand(
                    line,
                    {"position": float(position)},
                    label="Move Reference Line",
                    old_fields={"position": float(old_position)},
                    already_applied=True,
                )
            )
            self.mark_changed()
        elif line.position != position:
            self.commands.push(
                MultiAttributeCommand(
                    line, {"position": float(position)}, label="Move Reference Line"
                )
            )
            self.mark_changed()

    # -- inline text editing ------------------------------------------------
    def editable_target(self, element_id: str) -> tuple[Any, str, str] | None:
        """Return ``(model_object, attribute, current_text)`` for editable text."""
        graph = self.active_graph
        if graph is None:
            return None
        parts = element_id.split(":")
        if element_id == "title":
            return graph, "title", str(graph.title or "")
        if parts[0] == "annotation" and len(parts) == 2 and parts[1].isdigit():
            annotation = self.annotation(int(parts[1]))
            if annotation is None:
                return None
            return annotation, "text", str(annotation.text or "")
        if parts[0] == "label" and len(parts) == 3 and parts[1].isdigit():
            layer_index = int(parts[1])
            if not 0 <= layer_index < len(graph.layers):
                return None
            layer = graph.layers[layer_index]
            axis = parts[2]
            attribute = {"x": "x_label", "y": "y_label", "y2": "y2_label"}.get(axis)
            if attribute is None:
                return None
            return layer, attribute, str(getattr(layer, attribute) or "")
        return None

    def begin_edit(self, element_id: str | None = None) -> bool:
        element_id = element_id or self.selection
        if not element_id:
            return False
        target = self.editable_target(element_id)
        if target is None:
            return False
        _obj, _attr, current = target
        self.editing_id = element_id
        self.edit_buffer = current
        self.selection = element_id
        self.mark_changed()
        return True

    def edit_text(self) -> str:
        if not self.editing_id:
            return ""
        return self.edit_buffer

    def cancel_edit(self) -> None:
        if self.editing_id is None:
            return
        self.editing_id = None
        self.edit_buffer = ""
        self.mark_changed()

    def commit_edit(self) -> None:
        if self.editing_id is None:
            return
        element_id = self.editing_id
        text = self.edit_buffer
        self.editing_id = None
        self.edit_buffer = ""
        target = self.editable_target(element_id)
        if target is None:
            self.mark_changed()
            return
        obj, attr, current = target
        if text == current:
            self.mark_changed()
            return
        if attr == "text" and isinstance(obj, Annotation):
            old_len = len(obj.text)
            text = text.replace("\n", " ").replace("\r", " ")
            if not text and old_len:
                text = obj.text
        elif not text and attr in ("title", "x_label", "y_label", "y2_label"):
            # Allow clearing labels/title intentionally; Scene2D handles empty.
            pass
        self.commands.push(SetAttributesCommand(obj, "Edit Text", **{attr: text}))
        self.dirty = True
        self.mark_changed()

    # -- undo / redo --------------------------------------------------------
    def undo(self) -> bool:
        command = self.commands.undo()
        if command is None:
            return False
        self.dirty = True
        self.editing_id = None
        if self.selection and self.active_graph is not None:
            layout = self.layout()
            if layout.element(self.selection) is None:
                self.selection = None
        self.mark_changed()
        return True

    def redo(self) -> bool:
        command = self.commands.redo()
        if command is None:
            return False
        self.dirty = True
        self.editing_id = None
        if self.selection and self.active_graph is not None:
            layout = self.layout()
            if layout.element(self.selection) is None:
                self.selection = None
        self.mark_changed()
        return True

    # -- drawings (data-anchored shapes stored in Graph.layout["drawings"]) ---
    def drawings(self) -> list[DrawingShape]:
        graph = self.active_graph
        if graph is None:
            return []
        raw = getattr(graph, "layout", None)
        if not isinstance(raw, dict):
            return []
        entries = raw.get("drawings")
        if not isinstance(entries, list):
            return []
        shapes: list[DrawingShape] = []
        for entry in entries:
            try:
                shapes.append(DrawingShape.from_dict(entry))
            except (TypeError, ValueError, KeyError):
                continue
        return shapes

    def drawing(self, shape_id: str) -> DrawingShape | None:
        for shape in self.drawings():
            if shape.id == shape_id:
                return shape
        return None

    def _layout_with_drawings(self, shapes: list[DrawingShape]) -> dict[str, Any]:
        graph = self.active_graph
        layout = copy.deepcopy(graph.layout) if graph is not None else {}
        layout["drawings"] = [shape.to_dict() for shape in shapes]
        return layout

    def add_drawing(self, kind: str | ShapeKind) -> DrawingShape | None:
        graph = self.active_graph
        if graph is None:
            return None
        try:
            shape_kind = ShapeKind(kind)
        except ValueError:
            return None
        try:
            layout = self.layout()
            panel = layout.panels[0] if layout.panels else None
        except Exception:  # noqa: BLE001
            panel = None
        x_low, x_high = panel.x_axis.domain if panel is not None else (0.0, 10.0)
        y_low, y_high = panel.y_axis.domain if panel is not None else (0.0, 10.0)
        x_span = x_high - x_low or 1.0
        y_span = y_high - y_low or 1.0
        existing = {shape.id for shape in self.drawings()}
        index = 1
        while f"drawing-{index}" in existing:
            index += 1
        shape_id = f"drawing-{index}"
        if shape_kind in (ShapeKind.HLINE, ShapeKind.VLINE):
            shape = DrawingShape(
                id=shape_id,
                kind=shape_kind,
                x1=x_low + 0.5 * x_span,
                y1=y_low + 0.5 * y_span,
            )
        elif shape_kind is ShapeKind.TEXT:
            shape = DrawingShape(
                id=shape_id,
                kind=shape_kind,
                x1=x_low + 0.15 * x_span,
                y1=y_low + 0.85 * y_span,
                text="Text",
                color="#4c8dff",
            )
        elif shape_kind in (ShapeKind.RECTANGLE, ShapeKind.ELLIPSE):
            shape = DrawingShape(
                id=shape_id,
                kind=shape_kind,
                x1=x_low + 0.25 * x_span,
                y1=y_low + 0.7 * y_span,
                x2=x_low + 0.7 * x_span,
                y2=y_low + 0.3 * y_span,
                color="#4c8dff",
                fill=None,
            )
        else:
            shape = DrawingShape(
                id=shape_id,
                kind=shape_kind,
                x1=x_low + 0.25 * x_span,
                y1=y_low + 0.75 * y_span,
                x2=x_low + 0.7 * x_span,
                y2=y_low + 0.3 * y_span,
                color="#4c8dff",
            )
        shapes = [*self.drawings(), shape]
        old_layout = copy.deepcopy(graph.layout)
        new_layout = self._layout_with_drawings(shapes)
        self.commands.push(
            MultiAttributeCommand(
                graph,
                {"layout": new_layout},
                label=f"Add {shape_kind.value.title()}",
                old_fields={"layout": old_layout},
            )
        )
        self.dirty = True
        self.selection = f"drawing:{shape.id}"
        self.mark_changed()
        return shape

    def replace_drawing(
        self,
        shape: DrawingShape,
        *,
        live: bool = False,
        old_layout: dict[str, Any] | None = None,
        label: str = "Edit Drawing",
    ) -> bool:
        graph = self.active_graph
        if graph is None:
            return False
        shapes = []
        replaced = False
        for existing in self.drawings():
            if existing.id == shape.id:
                shapes.append(shape)
                replaced = True
            else:
                shapes.append(existing)
        if not replaced:
            return False
        new_layout = self._layout_with_drawings(shapes)
        self.dirty = True
        if live:
            graph.layout = new_layout
            self.mark_changed()
            return True
        before = (
            copy.deepcopy(old_layout)
            if old_layout is not None
            else copy.deepcopy(graph.layout)
        )
        self.commands.push(
            MultiAttributeCommand(
                graph,
                {"layout": new_layout},
                label=label,
                old_fields={"layout": before},
                already_applied=old_layout is not None,
            )
        )
        self.mark_changed()
        return True

    def remove_drawing(self, shape_id: str) -> bool:
        graph = self.active_graph
        if graph is None:
            return False
        shapes = [shape for shape in self.drawings() if shape.id != shape_id]
        if len(shapes) == len(self.drawings()):
            return False
        old_layout = copy.deepcopy(graph.layout)
        new_layout = self._layout_with_drawings(shapes)
        self.commands.push(
            MultiAttributeCommand(
                graph,
                {"layout": new_layout},
                label="Delete Drawing",
                old_fields={"layout": old_layout},
            )
        )
        self.dirty = True
        self.mark_changed()
        return True

    # -- structural actions -------------------------------------------------
    def add_annotation(self, text: str = "New text") -> Annotation | None:
        graph = self.active_graph
        if graph is None:
            return None
        x, y = next_annotation_position(graph)
        annotation = Annotation(text=text, x=x, y=y)
        from graphmatrix.core.commands import AddAnnotationCommand

        self.commands.push(AddAnnotationCommand(graph, annotation))
        self.selection = f"annotation:{len(graph.annotations) - 1}"
        self.dirty = True
        self.mark_changed()
        return annotation

    def add_reference_line(self, orientation: str = "h") -> ReferenceLine | None:
        graph = self.active_graph
        if graph is None or not graph.layers:
            return None
        layer = graph.layers[
            max(0, min(self.selected_layer_index(), len(graph.layers) - 1))
        ]
        try:
            layout = self.layout()
            panel = layout.panel_for_layer(graph.layers.index(layer))
            if panel is not None:
                domain = (
                    panel.y_axis.domain if orientation == "h" else panel.x_axis.domain
                )
                position = float((domain[0] + domain[1]) / 2.0)
            else:
                position = 0.0
        except Exception:  # noqa: BLE001
            position = 0.0
        line = ReferenceLine(
            orientation="h" if orientation == "h" else "v",
            position=position,
            label="limit",
        )
        from graphmatrix.core.commands import AddReferenceLineCommand

        self.commands.push(AddReferenceLineCommand(layer, line))
        layer_index = graph.layers.index(layer)
        self.selection = f"refline:{layer_index}:{len(layer.ref_lines) - 1}"
        self.dirty = True
        self.mark_changed()
        return line

    def delete_selection(self) -> bool:
        graph = self.active_graph
        if graph is None or not self.selection:
            return False
        element_id = self.selection
        parts = element_id.split(":")
        command: Command | None = None
        if element_id == "title":
            if graph.title:
                command = SetAttributesCommand(graph, "Clear Title", title="")
        elif parts[0] == "drawing" and len(parts) >= 2:
            shape_id = element_id.split(":", 1)[1]
            if self.remove_drawing(shape_id):
                self.selection = None
                return True
            return False
        elif parts[0] == "annotation" and len(parts) == 2 and parts[1].isdigit():
            annotation = self.annotation(int(parts[1]))
            if annotation is not None:
                command = RemoveAnnotationCommand(graph, annotation)
        elif (
            parts[0] == "refline"
            and len(parts) == 3
            and parts[1].isdigit()
            and parts[2].isdigit()
        ):
            found = self.reference_line(int(parts[1]), int(parts[2]))
            if found is not None:
                _layer, line = found
                command = RemoveReferenceLineCommand(_layer, line)
        elif (
            parts[0] == "plot"
            and len(parts) == 3
            and parts[1].isdigit()
            and parts[2].isdigit()
        ):
            layer_index, plot_index = int(parts[1]), int(parts[2])
            if 0 <= layer_index < len(graph.layers):
                layer = graph.layers[layer_index]
                if 0 <= plot_index < len(layer.plots):
                    command = RemovePlotCommand(graph, layer, layer.plots[plot_index])
        elif parts[0] == "label" and len(parts) == 3 and parts[1].isdigit():
            layer_index = int(parts[1])
            if 0 <= layer_index < len(graph.layers):
                attr = {"x": "x_label", "y": "y_label", "y2": "y2_label"}.get(parts[2])
                if attr:
                    command = SetAttributesCommand(
                        graph.layers[layer_index], "Clear Label", **{attr: ""}
                    )
        elif parts[0] in ("axis", "panel") and len(parts) >= 2 and parts[1].isdigit():
            layer_index = int(parts[1])
            if len(graph.layers) > 1 and 0 <= layer_index < len(graph.layers):
                command = RemoveLayerCommand(graph, graph.layers[layer_index])
        if command is None:
            return False
        self.commands.push(command)
        self.selection = None
        self.dirty = True
        self.mark_changed()
        return True


def _first_sheet_source(project: Project) -> str | None:
    """First ``Book/Sheet`` source in a project, skipping empty workbooks."""
    for book in project.workbooks:
        if book.sheets:
            return f"{book.name}/{book.sheets[0].name}"
    return None


def _sample_project() -> Project:
    """A small, useful starter project for the GPUI frontend.

    Mirrors the Precision Instrument demo: a damped time response with a peak
    annotation and threshold line, a 48-row peak-calibration sheet backing a
    second figure, and a 1024-point frequency spectrum for worksheet browsing.
    """
    project = Project("Damped response")
    workbook = project.add_workbook(Workbook("Book1"))
    sheet = workbook.add_sheet(Worksheet("Sheet1"))
    x = np.linspace(0.0, 10.0, 240)
    y1 = np.sin(x) * np.exp(-x / 7.0) + 0.05 * np.cos(9.0 * x)
    y2 = 0.65 * np.cos(1.7 * x) * np.exp(-x / 9.0) + 0.12 * np.sin(4.0 * x)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Signal", ColumnType.Y, y1, units="a.u.")
    sheet.add_column("Reference", ColumnType.Y, y2, units="a.u.")

    # Peak calibration standards: a linear height/area response with small
    # deterministic variation and a gently widening FWHM.
    peaks = workbook.add_sheet(Worksheet("Peaks"))
    peak_x = np.linspace(0.0, 10.0, 48)
    height = 1.1 + 0.85 * peak_x + 0.06 * np.sin(1.3 * peak_x)
    fwhm = 0.22 + 0.018 * peak_x + 0.006 * np.cos(1.9 * peak_x)
    area = (
        np.sqrt(np.pi / (4.0 * np.log(2.0)))
        * height
        * fwhm
        * (1.0 + 0.01 * np.sin(2.4 * peak_x))
    )
    peaks.add_column("X", ColumnType.X, peak_x)
    peaks.add_column("Height", ColumnType.Y, height, units="mV")
    peaks.add_column("FWHM", ColumnType.Y, fwhm, units="s")
    peaks.add_column("Area", ColumnType.Y, area, units="mV*s")

    # High-resolution spectrum with four narrow Gaussian resonances.
    spectrum_book = project.add_workbook(Workbook("Book2"))
    spectrum = spectrum_book.add_sheet(Worksheet("Spectrum"))
    frequency = np.linspace(0.0, 50.0, 1024)
    amplitude = (
        0.025
        + 0.004 * np.sin(0.37 * frequency)
        + 0.003 * np.cos(0.91 * frequency)
        + 0.002 * np.sin(4.7 * frequency)
    )
    for center, width, height_scale in (
        (7.8, 0.35, 0.85),
        (16.4, 0.55, 1.35),
        (27.9, 0.28, 0.65),
        (39.2, 0.85, 1.05),
    ):
        amplitude = amplitude + height_scale * np.exp(
            -0.5 * ((frequency - center) / width) ** 2
        )
    spectrum.add_column("Frequency", ColumnType.X, frequency, units="Hz")
    spectrum.add_column("Amplitude", ColumnType.Y, amplitude, units="a.u.")

    graph = project.add_graph(Graph("Graph1", title="Damped response"))
    graph.first_layer.x_label = "Time (s)"
    graph.first_layer.y_label = "Amplitude (a.u.)"
    graph.first_layer.add_plot(
        PlotSpec("Book1/Sheet1", "X", "Signal", style="line", legend="Signal")
    )
    graph.first_layer.add_plot(
        PlotSpec("Book1/Sheet1", "X", "Reference", style="line", legend="Reference")
    )
    graph.first_layer.add_ref_line(ReferenceLine("h", 0.5, label="threshold 0.5"))
    graph.annotations.append(Annotation("Peak A", x=0.12, y=0.82, size=12.0))

    calibration = project.add_graph(
        Graph("Calibration curve", title="Calibration curve")
    )
    calibration.graph_type = "simple"
    calibration_layer = calibration.first_layer
    calibration_layer.x_label = "Concentration (a.u.)"
    calibration_layer.y_label = "Response"
    for column, legend, symbol in (
        ("Height", "Height", "o"),
        ("FWHM", "FWHM", "s"),
        ("Area", "Area", "^"),
    ):
        calibration_layer.add_plot(
            PlotSpec(
                "Book1/Peaks",
                "X",
                column,
                style="line+symbol",
                symbol=symbol,
                legend=legend,
            )
        )
    return project


__all__ = [
    "DragState",
    "EditorState",
    "MultiAttributeCommand",
    "_sample_project",
]
