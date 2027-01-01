"""Adapter from the pure-Python GPUI figure geometry to versioned DTOs.

Imports only ``graphmatrix.core`` and pure-Python layout modules (no Qt, no
``gpui_toolkit``). The Rust frontend can render hit-tested figures from this
layout while Python remains the geometry source of truth.
"""

from __future__ import annotations

from typing import Any

from .dto import rect_dict

LAYOUT_DTO_VERSION = 1


def _ticks(axis: Any, limit: int = 240) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for tick in getattr(axis, "ticks", [])[:limit]:
        out.append(
            {
                "value": float(tick.value),
                "position": [float(tick.position[0]), float(tick.position[1])],
                "label": str(tick.label),
                "align": str(getattr(tick, "align", "center")),
            }
        )
    return out


def _axis_dto(axis: Any) -> dict[str, Any]:
    return {
        "id": axis.id,
        "orientation": axis.orientation,
        "layer_index": int(axis.layer_index),
        "rect": rect_dict(axis.rect),
        "domain": [float(axis.domain[0]), float(axis.domain[1])],
        "log": bool(axis.log),
        "visible": bool(axis.visible),
        "ticks": _ticks(axis),
        "tick_direction": str(getattr(axis, "tick_direction", "out")),
        "color": str(getattr(axis, "color", "#000000")),
        "line_width": float(getattr(axis, "line_width", 1.2)),
        "show_labels": bool(getattr(axis, "show_labels", True)),
        "label_id": getattr(axis, "label_id", None),
    }


def _element_dto(element: Any) -> dict[str, Any]:
    return {
        "id": element.id,
        "kind": element.kind,
        "rect": rect_dict(element.rect),
        "text": str(getattr(element, "text", "")),
        "font_size": float(getattr(element, "font_size", 12.0)),
        "color": str(getattr(element, "color", "#000000")),
        "align": str(getattr(element, "align", "left")),
        "editable": bool(getattr(element, "editable", False)),
        "resizable": bool(getattr(element, "resizable", True)),
    }


def figure_layout_dto(
    project: Any,
    graph: Any,
    *,
    width: float = 1120.0,
    height: float = 740.0,
    app_theme: str = "classic-dark",
    selection: str | None = None,
    zoom: float = 1.0,
    pan: tuple[float, float] = (0.0, 0.0),
) -> dict[str, Any]:
    """Compute the pure geometry and serialize it into the layout contract.

    Every selectable object keeps its stable hit id (``title``,
    ``panel:<layer>``, ``axis:<layer>:x|y``, ``label:<layer>:text``,
    ``legend:<layer>``, ``annotation:<i>``, ``refline:<layer>:<i>``,
    ``plot:<layer>:<i>``, ``page``).
    """
    from graphmatrix.gpui.layout import compute_layout

    layout = compute_layout(
        project,
        graph,
        width=width,
        height=height,
        app_theme=app_theme,
        selection=selection,
        zoom=zoom,
        pan=pan,
    )
    panels: list[dict[str, Any]] = []
    for panel in layout.panels:
        layer = (
            graph.layers[panel.layer_index]
            if 0 <= int(panel.layer_index) < len(getattr(graph, "layers", []))
            else None
        )
        panels.append(
            {
                "index": int(panel.index),
                "layer_index": int(panel.layer_index),
                "rect": rect_dict(panel.rect),
                "plot_rect": rect_dict(panel.plot_rect),
                "title": str(getattr(layer, "title", "") or ""),
                "subtitle": str(getattr(layer, "subtitle", "") or ""),
                "grid_row": getattr(layer, "grid_row", None),
                "grid_col": getattr(layer, "grid_col", None),
                "row_span": int(
                    getattr(layer, "row_span", None)
                    or getattr(layer, "grid_row_span", 1)
                    or 1
                ),
                "col_span": int(
                    getattr(layer, "col_span", None)
                    or getattr(layer, "grid_col_span", 1)
                    or 1
                ),
                "x_tick_labels": list(getattr(layer, "x_tick_labels", []) or []),
                "y_tick_labels": list(getattr(layer, "y_tick_labels", []) or []),
                "legend_cols": int(getattr(layer, "legend_cols", 1) or 1),
                "legend_anchor": str(getattr(layer, "legend_anchor", "auto") or "auto"),
                "x_axis": _axis_dto(panel.x_axis),
                "y_axis": _axis_dto(panel.y_axis),
                "y2_axis": _axis_dto(panel.y2_axis)
                if getattr(panel, "y2_axis", None)
                else None,
                "legend": _element_dto(panel.legend)
                if getattr(panel, "legend", None)
                else None,
                "grid_visible": bool(getattr(panel, "grid_visible", False)),
                "series": [str(s.id) for s in getattr(panel, "series", [])],
            }
        )

    series: list[dict[str, Any]] = []
    for sid, s in layout.series.items():
        pts = getattr(s, "points", []) or []
        series.append(
            {
                "id": sid,
                "plot_index": int(s.plot_index),
                "layer_index": int(s.layer_index),
                "style": str(s.style),
                "color": str(s.color),
                "legend": str(s.legend),
                "visible": bool(getattr(s, "visible", True)),
                "points": [[float(x), float(y)] for x, y in list(pts)[:4000]],
            }
        )

    annotations = [
        _element_dto(e) for e in layout.elements.values() if e.kind == "annotation"
    ]
    reflines = [
        _element_dto(e) for e in layout.elements.values() if e.kind == "refline"
    ]
    drawings = []
    for did, drawing in getattr(layout, "drawings", {}).items():
        drawings.append(
            {
                "id": str(did),
                "kind": str(getattr(drawing, "kind", "")),
                "to_dict": drawing.to_dict() if hasattr(drawing, "to_dict") else {},
            }
        )

    element_dtos = [_element_dto(e) for e in layout.elements.values()]
    existing_ids = {e["id"] for e in element_dtos}
    for panel in layout.panels:
        pid = f"panel:{panel.layer_index}"
        if pid not in existing_ids:
            element_dtos.append(
                {
                    "id": pid,
                    "kind": "panel",
                    "rect": rect_dict(panel.rect),
                    "text": "",
                    "font_size": 0.0,
                    "color": layout.theme.border,
                    "align": "left",
                    "editable": False,
                    "resizable": False,
                }
            )

    return {
        "version": LAYOUT_DTO_VERSION,
        "graph": str(getattr(graph, "name", "")),
        "width": float(layout.width),
        "height": float(layout.height),
        "page_rect": rect_dict(layout.page_rect),
        "selection": layout.selection,
        "zoom": float(layout.zoom),
        "pan": [float(layout.pan[0]), float(layout.pan[1])],
        "theme": {
            "background": layout.theme.background,
            "foreground": layout.theme.foreground,
            "accent": layout.theme.accent,
        },
        "panels": panels,
        "series": series,
        "annotations": annotations,
        "reflines": reflines,
        "drawings": drawings,
        "elements": element_dtos,
    }


__all__ = ["LAYOUT_DTO_VERSION", "figure_layout_dto"]
