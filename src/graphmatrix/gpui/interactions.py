"""Pointer and keyboard reducer for the GPUI WYSIWYG figure canvas."""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass
from typing import Any

from .chart_ux import DataView, DrawingShape
from .document import DragState, EditorState, MultiAttributeCommand
from .geometry import clamp, format_tick, map_scale, unmap_scale
from .layout import Element, FigureLayout
from .scene import Crosshair, HoverInfo

_DRAGGABLE_KINDS = {
    "title",
    "label",
    "annotation",
    "legend",
    "axis",
    "refline",
    "drawing",
}
_RESIZABLE_KINDS = {"title", "label", "annotation", "legend"}
_DOUBLE_CLICK_SECONDS = 0.45


@dataclass
class InteractionOutcome:
    changed: bool = False
    action: str | None = None
    edit_requested: bool = False


class EditorController:
    """Turns raw GPUI Scene2D input into undoable editor mutations."""

    def __init__(self, state: EditorState) -> None:
        self.state = state
        self._last_down: tuple[str | None, float] | None = None
        self.last_hover: HoverInfo | None = None
        self.last_crosshair: Crosshair | None = None

    # -- helpers ------------------------------------------------------------
    def _layout(self, layout: FigureLayout | None) -> FigureLayout:
        if layout is not None:
            return layout
        return self.state.layout()

    def _resolve_hit(
        self, layout: FigureLayout, x: float, y: float, hit_id: str | None
    ) -> str | None:
        if hit_id is None:
            return self._fallback_hit(layout, x, y)
        if hit_id in ("page", "workspace"):
            return None
        if hit_id.startswith("handle:"):
            return hit_id
        if hit_id in layout.elements:
            return hit_id
        # Scene IDs prefixed by kind (e.g. tick/spine nodes use the element's hit_id)
        for element_id in layout.elements:
            if hit_id == element_id:
                return hit_id
        return None

    def _fallback_hit(self, layout: FigureLayout, x: float, y: float) -> str | None:
        candidates: list[Element] = []
        for element in layout.elements.values():
            if element.kind not in {
                "title",
                "label",
                "annotation",
                "legend",
                "refline",
                "axis",
            }:
                continue
            if element.rect.expanded(4.0).contains(x, y):
                candidates.append(element)
        if candidates:
            candidates.sort(key=lambda element: element.rect.area)
            return candidates[0].id
        best_series: tuple[float, str] | None = None
        for series_id, series in layout.series.items():
            hit = series.nearest(x, y, radius=9.0)
            if hit is None:
                continue
            _index, px, py = hit
            distance = (px - x) ** 2 + (py - y) ** 2
            if best_series is None or distance < best_series[0]:
                best_series = (distance, series_id)
        return best_series[1] if best_series is not None else None

    def _panel_for_element(self, layout: FigureLayout, element: Element):
        if element.layer_index is not None:
            panel = layout.panel_for_layer(element.layer_index)
            if panel is not None:
                return panel
        if element.kind == "annotation":
            return layout.panels[0] if layout.panels else None
        return layout.panels[0] if layout.panels else None

    # -- pointer ------------------------------------------------------------
    def on_pointer_down(
        self,
        x: float,
        y: float,
        hit_id: str | None,
        *,
        layout: FigureLayout | None = None,
        modifiers: tuple[str, ...] = (),
        timestamp: float | None = None,
        button: str = "left",
    ) -> InteractionOutcome:
        layout = self._layout(layout)
        now = time.monotonic() if timestamp is None else timestamp
        resolved = self._resolve_hit(layout, x, y, hit_id)

        # Commit any active inline edit when interacting elsewhere.
        if self.state.editing_id and resolved != self.state.editing_id:
            self.state.commit_edit()

        if resolved and resolved.startswith("handle:"):
            handle = resolved.split(":", 1)[1]
            if not self.state.selection:
                return InteractionOutcome()
            element = layout.element(self.state.selection)
            if element is None:
                return InteractionOutcome()
            self.state.drag = self._make_drag(element, handle, x, y, layout)
            return InteractionOutcome(changed=False)

        if resolved is None:
            is_double_empty = (
                self._last_down is not None
                and self._last_down[0] is None
                and now - self._last_down[1] <= _DOUBLE_CLICK_SECONDS
            )
            self._last_down = (None, now)
            changed = self.state.selection is not None
            if self.state.selection is not None:
                self.state.clear_selection()
            if is_double_empty and (
                self.state.zoom != 1.0 or self.state.pan != (0.0, 0.0)
            ):
                self.fit()
                changed = True
            return InteractionOutcome(changed=changed)

        element = layout.element(resolved)
        if element is None:
            if resolved in layout.elements:
                element = layout.elements[resolved]
            else:
                return InteractionOutcome()

        is_double = (
            self._last_down is not None
            and self._last_down[0] == resolved
            and now - self._last_down[1] <= _DOUBLE_CLICK_SECONDS
        )
        self._last_down = (resolved, now)
        if is_double and element.editable and self.state.begin_edit(resolved):
            self._last_down = (resolved, now)
            self.state.select(resolved)
            self.state.drag = None
            return InteractionOutcome(changed=True, edit_requested=True)

        changed = self.state.selection != resolved
        self.state.select(resolved)
        if element.kind in _DRAGGABLE_KINDS:
            self.state.drag = self._make_drag(element, None, x, y, layout)
        elif element.kind == "plot" and self.state.zoom != 1.0:
            self.state.drag = DragState(
                element_id=resolved,
                handle=None,
                start_x=x,
                start_y=y,
                snapshot={"kind": "pan", "pan": self.state.pan},
            )
        else:
            self.state.drag = None
        return InteractionOutcome(changed=changed or True)

    def _make_drag(
        self,
        element: Element,
        handle: str | None,
        x: float,
        y: float,
        layout: FigureLayout,
    ) -> DragState:
        state = self.state
        graph = state.active_graph
        snapshot: dict[str, Any] = {
            "kind": element.kind,
            "element_id": element.id,
            "handle": handle,
            "override": copy.deepcopy(state.override(element.id)),
            "old_layout": copy.deepcopy(graph.layout) if graph is not None else {},
            "font_size": element.font_size,
            "rect": element.rect,
            "panel_index": None,
        }
        panel = self._panel_for_element(layout, element)
        if panel is not None:
            snapshot["panel_index"] = panel.index
            snapshot["plot_rect"] = panel.plot_rect
            snapshot["x_domain"] = panel.x_axis.domain
            snapshot["y_domain"] = panel.y_axis.domain
            snapshot["x_log"] = panel.x_axis.log
            snapshot["y_log"] = panel.y_axis.log
            snapshot["view"] = DataView(
                panel.plot_rect,
                panel.x_axis.domain,
                panel.y_axis.domain,
                panel.x_axis.log,
                panel.y_axis.log,
            )
        if element.kind == "drawing":
            snapshot["shape_id"] = (
                element.meta.get("shape_id") or element.id.split(":", 1)[-1]
            )
            shape_id = snapshot["shape_id"]
            shape = state.drawing(str(shape_id)) if shape_id else None
            snapshot["shape_start"] = shape
        if element.kind == "annotation" and element.annotation_index is not None:
            annotation = state.annotation(element.annotation_index)
            if annotation is not None:
                snapshot["annotation_index"] = element.annotation_index
                snapshot["annotation_start"] = {
                    "x": annotation.x,
                    "y": annotation.y,
                    "size": annotation.size,
                }
        elif element.kind == "refline":
            snapshot["layer_index"] = element.layer_index
            snapshot["ref_index"] = element.ref_index
            found = (
                state.reference_line(element.layer_index, element.ref_index)
                if element.layer_index is not None and element.ref_index is not None
                else None
            )
            if found is not None:
                snapshot["ref_start"] = found[1].position
                snapshot["orientation"] = found[1].orientation
        return DragState(
            element_id=element.id,
            handle=handle,
            start_x=float(x),
            start_y=float(y),
            snapshot=snapshot,
            last_x=float(x),
            last_y=float(y),
        )

    def on_pointer_move(
        self,
        x: float,
        y: float,
        *,
        layout: FigureLayout | None = None,
        hit_id: str | None = None,
    ) -> InteractionOutcome:
        layout = self._layout(layout)
        drag = self.state.drag
        if drag is None:
            self.last_hover = self._hover_at(layout, x, y)
            self.last_crosshair = self._crosshair_at(layout, x, y)
            return InteractionOutcome(changed=False)
        self.last_crosshair = None

        dx_screen = float(x) - drag.start_x
        dy_screen = float(y) - drag.start_y
        if abs(dx_screen) < 0.5 and abs(dy_screen) < 0.5 and not drag.changed:
            return InteractionOutcome(changed=False)
        drag.last_x, drag.last_y = float(x), float(y)
        snapshot = drag.snapshot
        kind = snapshot.get("kind")
        page = layout.page_rect
        state = self.state

        if snapshot.get("kind") == "pan":
            old_pan = snapshot.get("pan", (0.0, 0.0))
            state.pan = (float(old_pan[0]) + dx_screen, float(old_pan[1]) + dy_screen)
            drag.changed = True
            state.mark_changed()
            return InteractionOutcome(changed=True)

        if drag.handle:
            if kind == "drawing":
                shape_start = snapshot.get("shape_start")
                view = snapshot.get("view")
                if not isinstance(shape_start, DrawingShape) or not isinstance(
                    view, DataView
                ):
                    return InteractionOutcome(changed=False)
                new_shape = shape_start.with_handle_at_view(drag.handle, x, y, view)
                state.replace_drawing(new_shape, live=True)
                drag.changed = True
                return InteractionOutcome(changed=True)
            if kind not in _RESIZABLE_KINDS:
                return InteractionOutcome(changed=False)
            delta = _resize_delta(drag.handle, dx_screen, dy_screen)
            start_size = float(snapshot.get("font_size", 12.0) or 12.0)
            new_size = clamp(start_size + delta, 5.0, 160.0)
            if abs(new_size - start_size) < 0.01 and not drag.changed:
                return InteractionOutcome(changed=False)
            if kind == "annotation":
                index = snapshot.get("annotation_index")
                if index is not None:
                    state.set_annotation_fields(
                        int(index), {"size": round(new_size, 2)}, live=True
                    )
            else:
                state.set_override(
                    drag.element_id,
                    {"size": round(new_size, 2)},
                    live=True,
                )
            drag.changed = True
            return InteractionOutcome(changed=True)

        if kind in ("title", "label", "legend", "axis"):
            start_override = snapshot.get("override", {})
            dx_norm = (
                float(start_override.get("dx", 0.0) or 0.0) + dx_screen / page.width
            )
            dy_norm = (
                float(start_override.get("dy", 0.0) or 0.0) + dy_screen / page.height
            )
            if kind == "axis":
                orientation = "x" if drag.element_id.endswith(":x") else "y"
                if orientation == "x":
                    dx_norm = float(start_override.get("dx", 0.0) or 0.0)
                else:
                    dy_norm = float(start_override.get("dy", 0.0) or 0.0)
            state.set_override(
                drag.element_id,
                {"dx": round(dx_norm, 6), "dy": round(dy_norm, 6)},
                live=True,
            )
            drag.changed = True
            return InteractionOutcome(changed=True)

        if kind == "annotation":
            index = snapshot.get("annotation_index")
            start = snapshot.get("annotation_start", {})
            plot_rect = snapshot.get("plot_rect")
            if index is None or plot_rect is None:
                return InteractionOutcome(changed=False)
            new_x = float(start.get("x", 0.05)) + dx_screen / max(1.0, plot_rect.width)
            new_y = float(start.get("y", 0.95)) - dy_screen / max(1.0, plot_rect.height)
            state.set_annotation_fields(
                int(index),
                {
                    "x": round(clamp(new_x, -0.5, 1.5), 5),
                    "y": round(clamp(new_y, -0.5, 1.5), 5),
                },
                live=True,
            )
            drag.changed = True
            return InteractionOutcome(changed=True)

        if kind == "refline":
            layer_index = snapshot.get("layer_index")
            ref_index = snapshot.get("ref_index")
            plot_rect = snapshot.get("plot_rect")
            if layer_index is None or ref_index is None or plot_rect is None:
                return InteractionOutcome(changed=False)
            orientation = snapshot.get("orientation", "h")
            start_pos = float(snapshot.get("ref_start", 0.5))
            if orientation == "h":
                domain = snapshot.get("y_domain", (0.0, 1.0))
                log = bool(snapshot.get("y_log", False))
                start_px = map_scale(
                    start_pos,
                    domain,
                    (plot_rect.y1, plot_rect.y0),
                    log=log,
                )
                position = unmap_scale(
                    start_px + dy_screen,
                    domain,
                    (plot_rect.y1, plot_rect.y0),
                    log=log,
                )
            else:
                domain = snapshot.get("x_domain", (0.0, 1.0))
                log = bool(snapshot.get("x_log", False))
                start_px = map_scale(
                    start_pos,
                    domain,
                    (plot_rect.x0, plot_rect.x1),
                    log=log,
                )
                position = unmap_scale(
                    start_px + dx_screen,
                    domain,
                    (plot_rect.x0, plot_rect.x1),
                    log=log,
                )
            if not _finite(position):
                return InteractionOutcome(changed=False)
            state.set_reference_line_position(
                int(layer_index), int(ref_index), float(position), live=True
            )
            drag.changed = True
            return InteractionOutcome(changed=True)

        if kind == "drawing":
            shape_start = snapshot.get("shape_start")
            view = snapshot.get("view")
            if not isinstance(shape_start, DrawingShape) or not isinstance(
                view, DataView
            ):
                return InteractionOutcome(changed=False)
            new_shape = shape_start.move_view(dx_screen, dy_screen, view)
            state.replace_drawing(new_shape, live=True)
            drag.changed = True
            return InteractionOutcome(changed=True)

        return InteractionOutcome(changed=False)

    def on_pointer_up(
        self,
        x: float,
        y: float,
        *,
        layout: FigureLayout | None = None,
        hit_id: str | None = None,
    ) -> InteractionOutcome:
        drag = self.state.drag
        if drag is None:
            return InteractionOutcome(changed=False)
        self.state.drag = None
        if not drag.changed:
            return InteractionOutcome(changed=False)
        self._record_drag(drag)
        self.state.mark_changed()
        return InteractionOutcome(changed=True)

    def cancel_drag(self) -> bool:
        drag = self.state.drag
        if drag is None:
            return False
        # Restore the snapshot for cancel (e.g. Escape / lifecycle focus loss).
        self._restore_drag(drag)
        self.state.drag = None
        self.state.mark_changed()
        return True

    def _restore_drag(self, drag: DragState) -> None:
        if not drag.changed:
            return
        snapshot = drag.snapshot
        kind = snapshot.get("kind")
        state = self.state
        if kind == "pan":
            state.pan = tuple(snapshot.get("pan", (0.0, 0.0)))
            return
        if kind == "annotation":
            index = snapshot.get("annotation_index")
            start = snapshot.get("annotation_start")
            if index is not None and start:
                state.set_annotation_fields(int(index), dict(start), live=True)
            return
        if kind == "refline":
            layer_index = snapshot.get("layer_index")
            ref_index = snapshot.get("ref_index")
            start_pos = snapshot.get("ref_start")
            if (
                layer_index is not None
                and ref_index is not None
                and start_pos is not None
            ):
                state.set_reference_line_position(
                    int(layer_index), int(ref_index), float(start_pos), live=True
                )
            return
        graph = state.active_graph
        old_layout = snapshot.get("old_layout")
        if graph is not None and isinstance(old_layout, dict):
            graph.layout = copy.deepcopy(old_layout)

    def _record_drag(self, drag: DragState) -> None:
        snapshot = drag.snapshot
        state = self.state
        graph = state.active_graph
        if graph is None:
            return
        kind = snapshot.get("kind")
        if kind == "pan":
            return
        if kind in ("title", "label", "legend", "axis", "drawing"):
            old_layout = snapshot.get("old_layout", {})
            new_layout = copy.deepcopy(graph.layout)
            if old_layout != new_layout:
                state.commands.push(
                    MultiAttributeCommand(
                        graph,
                        {"layout": new_layout},
                        label=_drag_label(kind),
                        old_fields={"layout": old_layout},
                        already_applied=True,
                    )
                )
            return
        if kind == "annotation":
            index = snapshot.get("annotation_index")
            start = snapshot.get("annotation_start", {})
            annotation = state.annotation(int(index)) if index is not None else None
            if annotation is None:
                return
            new_fields = {
                "x": annotation.x,
                "y": annotation.y,
                "size": annotation.size,
            }
            changed = any(new_fields[key] != start.get(key) for key in new_fields)
            if changed:
                state.commands.push(
                    MultiAttributeCommand(
                        annotation,
                        new_fields,
                        label="Move Annotation",
                        old_fields=dict(start),
                        already_applied=True,
                    )
                )
            return
        if kind == "refline":
            layer_index = snapshot.get("layer_index")
            ref_index = snapshot.get("ref_index")
            start_pos = snapshot.get("ref_start")
            if layer_index is None or ref_index is None or start_pos is None:
                return
            found = state.reference_line(int(layer_index), int(ref_index))
            if found is None:
                return
            line = found[1]
            if float(line.position) != float(start_pos):
                state.commands.push(
                    MultiAttributeCommand(
                        line,
                        {"position": float(line.position)},
                        label="Move Reference Line",
                        old_fields={"position": float(start_pos)},
                        already_applied=True,
                    )
                )

    def _crosshair_at(
        self, layout: FigureLayout, x: float, y: float
    ) -> Crosshair | None:
        for panel in layout.panels:
            plot = panel.plot_rect
            if not plot.contains(x, y):
                continue
            x_value = unmap_scale(
                x,
                panel.x_axis.domain,
                (plot.x0, plot.x1),
                log=panel.x_axis.log,
            )
            y_value = unmap_scale(
                y,
                panel.y_axis.domain,
                (plot.y1, plot.y0),
                log=panel.y_axis.log,
            )
            if not (_finite(x_value) and _finite(y_value)):
                return None
            return Crosshair(
                panel_index=panel.index,
                x=float(x),
                y=float(y),
                x_value=float(x_value),
                y_value=float(y_value),
                x_label=format_tick(float(x_value)),
                y_label=format_tick(float(y_value)),
            )
        return None

    def _hover_at(self, layout: FigureLayout, x: float, y: float) -> HoverInfo | None:
        if not layout.hover_enabled:
            return None
        best: tuple[float, int, float, float, str] | None = None
        for series_id, series in layout.series.items():
            if not series.points:
                continue
            hit = series.nearest(x, y, radius=22.0)
            if hit is None:
                continue
            index, px, py = hit
            distance = (px - x) ** 2 + (py - y) ** 2
            if best is None or distance < best[0]:
                best = (distance, index, px, py, series_id)
        if best is None:
            return None
        _distance, index, px, py, series_id = best
        series = layout.series[series_id]
        if index >= len(series.point_x) or index >= len(series.point_y):
            return None
        x_val = float(series.point_x[index])
        y_drawn = float(series.point_y[index])
        raw_y = None
        if series.point_y_raw is not None and index < len(series.point_y_raw):
            raw_y = float(series.point_y_raw[index])
        row = int(series.point_rows[index]) if index < len(series.point_rows) else index
        return HoverInfo(
            series_id=series_id,
            layer_index=series.layer_index,
            plot_index=series.plot_index,
            legend=series.legend,
            x=x_val,
            y=y_drawn,
            row=row,
            screen_x=px,
            screen_y=py,
            raw_y=raw_y,
        )

    # -- keyboard -----------------------------------------------------------
    def on_key(
        self,
        key: str,
        modifiers: tuple[str, ...] = (),
        *,
        layout: FigureLayout | None = None,
    ) -> InteractionOutcome:
        layout = self._layout(layout)
        mods = {str(item).lower() for item in modifiers}
        ctrl = bool({"ctrl", "control", "meta", "cmd", "command"} & mods)
        shift = "shift" in mods
        state = self.state

        if state.editing_id:
            return self._editing_key(key, mods, ctrl, shift, layout)

        if key in ("Escape",):
            if state.drag is not None:
                return InteractionOutcome(changed=self.cancel_drag())
            if state.selection is not None:
                state.clear_selection()
                return InteractionOutcome(changed=True)
            return InteractionOutcome()

        if ctrl and key.lower() == "z":
            changed = state.redo() if shift else state.undo()
            return InteractionOutcome(changed=changed)
        if ctrl and key.lower() == "y":
            return InteractionOutcome(changed=state.redo())
        if ctrl and key.lower() == "s":
            return InteractionOutcome(action="save")
        if ctrl and key.lower() == "o":
            return InteractionOutcome(action="open")
        if ctrl and key.lower() == "e":
            return InteractionOutcome(action="export")
        if ctrl and key in ("=", "+"):
            return InteractionOutcome(action="zoom_in")
        if ctrl and key in ("-", "_"):
            return InteractionOutcome(action="zoom_out")
        if ctrl and key in ("0", "Home"):
            return InteractionOutcome(action="fit")
        if ctrl and key.lower() == "p":
            return InteractionOutcome(action="command_palette")
        if ctrl and key.lower() == "n":
            return InteractionOutcome(action="new_annotation")
        if ctrl and key.lower() == "r":
            return InteractionOutcome(action="add_refline")
        if key in ("Delete", "Backspace") and state.selection:
            return InteractionOutcome(changed=state.delete_selection())
        if (
            key in ("Enter", "F2")
            and state.selection
            and state.begin_edit(state.selection)
        ):
            return InteractionOutcome(changed=True, edit_requested=True)
        if (
            key in ("ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown")
            and state.selection
        ):
            step = 10.0 if shift else 1.0
            dx = {"ArrowLeft": -step, "ArrowRight": step}.get(key, 0.0)
            dy = {"ArrowUp": -step, "ArrowDown": step}.get(key, 0.0)
            return InteractionOutcome(changed=self._nudge_selection(layout, dx, dy))
        if key == "Space" and state.selection:
            state.begin_edit(state.selection)
            return InteractionOutcome(changed=True, edit_requested=True)
        return InteractionOutcome()

    def _editing_key(
        self,
        key: str,
        mods: set[str],
        ctrl: bool,
        shift: bool,
        layout: FigureLayout,
    ) -> InteractionOutcome:
        state = self.state
        if key == "Escape":
            state.cancel_edit()
            return InteractionOutcome(changed=True)
        if key == "Enter":
            state.commit_edit()
            return InteractionOutcome(changed=True)
        if key == "Backspace":
            if state.edit_buffer:
                state.edit_buffer = state.edit_buffer[:-1]
            state.mark_changed()
            return InteractionOutcome(changed=True)
        if key == "Delete":
            if state.edit_buffer:
                state.edit_buffer = ""
            state.mark_changed()
            return InteractionOutcome(changed=True)
        if ctrl:
            return InteractionOutcome()
        if key == "Space" or key == " ":
            state.edit_buffer += " "
            state.mark_changed()
            return InteractionOutcome(changed=True)
        if len(key) == 1:
            state.edit_buffer += key
            state.mark_changed()
            return InteractionOutcome(changed=True)
        return InteractionOutcome()

    def _nudge_selection(self, layout: FigureLayout, dx: float, dy: float) -> bool:
        if not dx and not dy:
            return False
        state = self.state
        element = layout.element(state.selection or "")
        if element is None:
            return False
        graph = state.active_graph
        if graph is None:
            return False
        page = layout.page_rect
        if element.kind == "annotation":
            panel = layout.panels[0] if layout.panels else None
            if panel is None or element.annotation_index is None:
                return False
            annotation = state.annotation(element.annotation_index)
            if annotation is None:
                return False
            new_x = annotation.x + dx / max(1.0, panel.plot_rect.width)
            new_y = annotation.y - dy / max(1.0, panel.plot_rect.height)
            state.set_annotation_fields(
                element.annotation_index,
                {"x": round(new_x, 5), "y": round(new_y, 5)},
            )
            return True
        if element.kind == "refline":
            if element.layer_index is None or element.ref_index is None:
                return False
            panel = layout.panel_for_layer(element.layer_index)
            found = state.reference_line(element.layer_index, element.ref_index)
            if panel is None or found is None:
                return False
            line = found[1]
            if line.orientation == "h":
                new_pos = unmap_scale(
                    map_scale(
                        line.position,
                        panel.y_axis.domain,
                        (panel.plot_rect.y1, panel.plot_rect.y0),
                        log=panel.y_axis.log,
                    )
                    + dy,
                    panel.y_axis.domain,
                    (panel.plot_rect.y1, panel.plot_rect.y0),
                    log=panel.y_axis.log,
                )
            else:
                new_pos = unmap_scale(
                    map_scale(
                        line.position,
                        panel.x_axis.domain,
                        (panel.plot_rect.x0, panel.plot_rect.x1),
                        log=panel.x_axis.log,
                    )
                    + dx,
                    panel.x_axis.domain,
                    (panel.plot_rect.x0, panel.plot_rect.x1),
                    log=panel.x_axis.log,
                )
            if not _finite(new_pos):
                return False
            state.set_reference_line_position(
                element.layer_index, element.ref_index, float(new_pos)
            )
            return True
        if element.kind in ("title", "label", "legend", "axis"):
            current = state.override(element.id)
            state.set_override(
                element.id,
                {
                    "dx": round(
                        float(current.get("dx", 0.0) or 0.0) + dx / page.width, 6
                    ),
                    "dy": round(
                        float(current.get("dy", 0.0) or 0.0) + dy / page.height, 6
                    ),
                },
                label="Nudge Element",
            )
            return True
        if element.kind == "drawing":
            shape_id = element.meta.get("shape_id") or element.id.split(":", 1)[-1]
            shape = state.drawing(str(shape_id)) if shape_id else None
            if shape is None or not layout.panels:
                return False
            panel = layout.panels[0]
            view = DataView(
                panel.plot_rect,
                panel.x_axis.domain,
                panel.y_axis.domain,
                panel.x_axis.log,
                panel.y_axis.log,
            )
            moved = shape.move_view(dx, dy, view)
            return state.replace_drawing(moved, label="Nudge Drawing")
        if element.kind == "plot":
            state.pan = (state.pan[0] + dx, state.pan[1] + dy)
            state.mark_changed()
            return True
        return False

    # -- zoom helpers -------------------------------------------------------
    def zoom_in(self) -> bool:
        self.state.zoom = min(8.0, self.state.zoom * 1.25)
        self.state.mark_changed()
        return True

    def zoom_out(self) -> bool:
        self.state.zoom = max(0.25, self.state.zoom / 1.25)
        self.state.mark_changed()
        return True

    def fit(self) -> bool:
        self.state.zoom = 1.0
        self.state.pan = (0.0, 0.0)
        self.state.mark_changed()
        return True


def _resize_delta(handle: str, dx: float, dy: float) -> float:
    horizontal_edge = "e" in handle or "w" in handle
    vertical_edge = "n" in handle or "s" in handle
    sign_x = 1.0 if "e" in handle else (-1.0 if "w" in handle else 0.0)
    sign_y = 1.0 if "s" in handle else (-1.0 if "n" in handle else 0.0)
    delta = 0.0
    if vertical_edge:
        delta += sign_y * dy * 0.28
    if horizontal_edge:
        delta += sign_x * dx * (0.14 if vertical_edge else 0.20)
    return delta


def _finite(value: float) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number == number and abs(number) != float("inf")


def _drag_label(kind: str) -> str:
    return {
        "title": "Move Title",
        "label": "Move Axis Label",
        "legend": "Move Legend",
        "axis": "Move Axis",
        "drawing": "Move Drawing",
    }.get(kind, "Move Element")


__all__ = ["EditorController", "InteractionOutcome"]
