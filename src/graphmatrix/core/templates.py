"""Graph style templates.

A template captures the *look* of a graph (plot styles, axis configuration,
fonts/colours, layout spacing, annotation styling) without any data references,
so it can be saved to a file and re-applied to a different graph. Plot/annotation
counts are matched by position; extra entries in the graph are left untouched.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from . import validation
from .model import (
    AxisScale,
    Graph,
    GraphType,
    PlotStyle,
)

TEMPLATE_FORMAT = "graphmatrix-graph-template"
TEMPLATE_VERSION = 1

_PLOT_FIELDS = (
    "style",
    "color",
    "line_width",
    "symbol",
    "symbol_size",
    "y_axis",
    "line_style",
    "cmap",
)
_LAYER_FIELDS = (
    "x_scale",
    "y_scale",
    "x_label",
    "y_label",
    "y2_label",
    "z_label",
    "x_min",
    "x_max",
    "y_min",
    "y_max",
    "show_legend",
    "y_mode",
    "minor_ticks",
    "tick_direction",
    "show_y_axis",
    "label_font_family",
    "label_font_size",
    "label_color",
)
_GRAPH_FIELDS = (
    "title_font_family",
    "title_font_size",
    "title_color",
    "panel_gap_x",
    "panel_gap_y",
    "y_delta",
    "stack_offset",
    "show_grid",
    "plot_theme",
    "journal_preset",
    "graph_type",
    "layout_rows",
    "layout_cols",
)


def _bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "on"):
        return True
    if text in ("false", "0", "no", "off"):
        return False
    raise ValueError(f"{field} must be a boolean, got {value!r}")


def _number(value: Any, field: str, *, positive: bool = False) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a number, got {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite, got {value!r}")
    if positive and number <= 0:
        raise ValueError(f"{field} must be > 0, got {value!r}")
    return number


def _index(value: Any, field: str) -> int:
    number = _number(value, field)
    if not number.is_integer() or number < 1:
        raise ValueError(f"{field} must be a positive integer, got {value!r}")
    return int(number)


def _plot_style(spec) -> dict[str, Any]:
    data: dict[str, Any] = {f: getattr(spec, f) for f in _PLOT_FIELDS}
    data["style"] = PlotStyle(spec.style).value
    return data


def _layer_style(layer) -> dict[str, Any]:
    data: dict[str, Any] = {f: getattr(layer, f) for f in _LAYER_FIELDS}
    data["x_scale"] = AxisScale(layer.x_scale).value
    data["y_scale"] = AxisScale(layer.y_scale).value
    return data


def graph_to_template(graph: Graph, *, name: str = "") -> dict[str, Any]:
    payload: dict[str, Any] = {
        "format": TEMPLATE_FORMAT,
        "version": TEMPLATE_VERSION,
        "name": name or graph.name,
        "title": graph.title,
        "annotation_style": [
            {"color": a.color, "size": a.size} for a in graph.annotations
        ],
        "layers": [
            {**_layer_style(layer), "plots": [_plot_style(p) for p in layer.plots]}
            for layer in graph.layers
        ],
    }
    for field in _GRAPH_FIELDS:
        payload[field] = getattr(graph, field)
    return payload


def _parse_graph_field(field: str, value: Any) -> Any:
    if field == "title_font_family":
        return str(value or "")
    if field == "title_font_size":
        return _number(value, field, positive=True)
    if field == "title_color":
        return validation.color(value, field=field)
    if field in ("panel_gap_x", "panel_gap_y"):
        number = _number(value, field)
        if number < 0:
            raise ValueError(f"{field} must be >= 0, got {value!r}")
        return number
    if field == "y_delta":
        return _number(value, field)
    if field == "stack_offset":
        return _number(value, field, positive=True)
    if field == "show_grid":
        return _bool(value, field)
    if field == "plot_theme":
        return validation.plot_theme(value)
    if field == "journal_preset":
        return validation.journal_preset(value, allow_empty=True)
    if field == "graph_type":
        try:
            return GraphType(str(value)).value
        except ValueError as exc:
            raise ValueError(f"unknown graph_type {value!r}") from exc
    if field in ("layout_rows", "layout_cols"):
        return _index(value, field)
    return value


def _parse_layer_field(field: str, value: Any) -> Any:
    if field in ("x_scale", "y_scale"):
        return validation.axis_scale(value, field=field)
    if field == "y_mode":
        return validation.y_mode(value)
    if field == "tick_direction":
        return validation.tick_direction(value)
    if field in ("show_legend", "minor_ticks", "show_y_axis"):
        return _bool(value, field)
    if field == "label_font_size":
        return _number(value, field, positive=True)
    if field in ("x_min", "x_max", "y_min", "y_max"):
        if value is None or value == "":
            return None
        return _number(value, field)
    if field == "label_color":
        return validation.color(value, field=field)
    if field in (
        "x_label",
        "y_label",
        "y2_label",
        "z_label",
        "label_font_family",
    ):
        return str(value or "")
    return value


def _parse_plot_field(field: str, value: Any) -> Any:
    if field == "style":
        try:
            return PlotStyle(value)
        except ValueError as exc:
            raise ValueError(f"unknown plot style {value!r}") from exc
    if field == "color":
        return validation.color(value, field=field)
    if field in ("line_width", "symbol_size"):
        return _number(value, field, positive=True)
    if field == "symbol":
        return validation.symbol(value)
    if field == "line_style":
        return validation.line_style(value)
    if field == "y_axis":
        text = str(value).strip().lower()
        if text not in ("left", "right"):
            raise ValueError(f"y_axis must be 'left' or 'right', got {value!r}")
        return text
    if field == "cmap":
        return validation.colormap(value)
    return value


def _apply_layer_field(layer, field: str, value: Any) -> None:
    if field in ("x_scale", "y_scale"):
        setattr(layer, field, AxisScale(value))
    else:
        setattr(layer, field, value)


def _apply_plot_field(spec, field: str, value: Any) -> None:
    if field == "style":
        setattr(spec, field, PlotStyle(value))
    else:
        setattr(spec, field, value)


def apply_template(graph: Graph, template: dict[str, Any]) -> None:
    """Apply ``template``'s style fields to ``graph`` (data refs untouched).

    Every field is validated before any mutation, so a corrupt/outdated template
    cannot leave the target graph half-restyled.
    """
    graph_updates: dict[str, Any] = {}
    for field in _GRAPH_FIELDS:
        if field in template:
            graph_updates[field] = _parse_graph_field(field, template[field])

    layer_updates: list[tuple[Any, dict[str, Any], list[dict[str, Any]]]] = []
    for layer_index, layer_style in enumerate(template.get("layers", [])):
        if layer_index >= len(graph.layers):
            break
        layer = graph.layers[layer_index]
        fields: dict[str, Any] = {}
        for field in _LAYER_FIELDS:
            if field in layer_style:
                fields[field] = _parse_layer_field(field, layer_style[field])
        plots: list[dict[str, Any]] = []
        for plot_index, plot_style in enumerate(layer_style.get("plots", [])):
            if plot_index >= len(layer.plots):
                break
            spec = layer.plots[plot_index]
            plot_fields = {
                field: _parse_plot_field(field, plot_style[field])
                for field in _PLOT_FIELDS
                if field in plot_style
            }
            plots.append(
                {"spec": spec, "plot_index": plot_index, "fields": plot_fields}
            )
        layer_updates.append((layer, fields, plots))

    annotation_updates: list[tuple[Any, dict[str, Any]]] = []
    for index, ann_style in enumerate(template.get("annotation_style", [])):
        if index >= len(graph.annotations):
            break
        values: dict[str, Any] = {}
        if "color" in ann_style:
            values["color"] = validation.color(ann_style["color"], field="color")
        if "size" in ann_style:
            values["size"] = _number(ann_style["size"], "size", positive=True)
        annotation_updates.append((graph.annotations[index], values))

    # Validation passed: mutate now.
    for field, value in graph_updates.items():
        setattr(graph, field, value)
    for layer, fields, plots in layer_updates:
        for field, value in fields.items():
            _apply_layer_field(layer, field, value)
        for item in plots:
            for field, value in item["fields"].items():
                _apply_plot_field(item["spec"], field, value)
    for annotation, values in annotation_updates:
        for field, value in values.items():
            setattr(annotation, field, value)

    if template.get("title") and not graph.title:
        graph.title = template["title"]


def save_template(graph: Graph, path: str | Path, *, name: str = "") -> Path:
    path = Path(path)
    path.write_text(
        json.dumps(graph_to_template(graph, name=name), indent=2), encoding="utf-8"
    )
    return path


def load_template(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("format") != TEMPLATE_FORMAT:
        raise ValueError(
            f"not a GraphMatrix graph template (format={payload.get('format')!r})"
        )
    return payload


__all__ = [
    "TEMPLATE_FORMAT",
    "TEMPLATE_VERSION",
    "apply_template",
    "graph_to_template",
    "load_template",
    "save_template",
]
