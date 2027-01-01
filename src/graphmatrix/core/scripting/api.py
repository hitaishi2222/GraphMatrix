"""Programmatic API — the namespace the console, macros, and batch jobs use.

This is GraphMatrix's answer to LabTalk, except it is just Python: the API mutates the
project through the same Commands the GUI uses, so scripted changes are undoable
and recordable.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ..commands import (
    AddAnnotationCommand,
    AddColumnCommand,
    AddGraphCommand,
    AddLayerCommand,
    AddReferenceLineCommand,
    AddWorkbookCommand,
    AddWorksheetCommand,
    Command,
    CommandStack,
    DeleteRowsCommand,
    InsertRowsCommand,
    MoveLayerCommand,
    RemoveAnnotationCommand,
    RemoveColumnCommand,
    RemoveGraphCommand,
    RemoveLayerCommand,
    RemovePlotCommand,
    RemoveReferenceLineCommand,
    RemoveWorkbookCommand,
    RemoveWorksheetCommand,
    RenameColumnCommand,
    RenameWorkbookCommand,
    RenameWorksheetCommand,
    ReorderColumnsCommand,
    SetAttributesCommand,
    SetCellsCommand,
    SetCellValueCommand,
    SetColumnDataCommand,
    SetColumnInfoCommand,
    SetReferenceLineFieldsCommand,
)
from ..io.importer import import_file
from ..model import (
    LINE_STYLES,
    Annotation,
    AxisScale,
    Column,
    ColumnType,
    Graph,
    Layer,
    PlotSpec,
    PlotStyle,
    Project,
    ReferenceLine,
    Workbook,
    Worksheet,
)


class GraphMatrixAPI:
    """A thin, name-resolving facade over a :class:`Project`."""

    def __init__(self, project: Project, commands: CommandStack | None = None) -> None:
        self.project = project
        self.commands = commands
        if commands is not None:
            with contextlib.suppress(Exception):
                project._commands = commands

    # -- infrastructure ------------------------------------------------------
    def _push(self, command: Command) -> Command:
        if self.commands is not None:
            return self.commands.push(command)
        command.execute()
        return command

    def undo(self, steps: int = 1) -> int:
        """Undo ``steps`` commands on the command stack; returns how many."""
        if self.commands is None:
            return 0
        done = 0
        for _ in range(max(0, int(steps))):
            if self.commands.undo() is None:
                break
            done += 1
        return done

    def redo(self, steps: int = 1) -> int:
        """Redo ``steps`` commands on the command stack; returns how many."""
        if self.commands is None:
            return 0
        done = 0
        for _ in range(max(0, int(steps))):
            if self.commands.redo() is None:
                break
            done += 1
        return done

    def undo_to(self, step: int) -> dict[str, Any]:
        """Jump the command timeline to the node with id ``step``."""
        if self.commands is None:
            raise RuntimeError("this API has no command history")
        node = self.commands.goto(int(step))
        return {"step": node.id, "label": node.label}

    def sheet(self, source: str) -> Worksheet:
        """Resolve "Book/Sheet" (or a unique sheet name) to a Worksheet."""
        if "/" in source:
            found = self.project.sheet(source)
            if found is not None:
                return found
        for book in self.project.workbooks:
            found = book.sheet(source)
            if found is not None:
                return found
        raise KeyError(f"no worksheet {source!r}")

    def graph(self, name: str) -> Graph:
        graph = self.project.graph(name)
        if graph is None:
            raise KeyError(f"no graph {name!r}")
        return graph

    # -- construction --------------------------------------------------------
    def new_project(self, name: str = "Untitled") -> Project:
        """Reset the current project in place.

        Mutating the existing object keeps every alias in the console/MCP
        namespace (``project``) pointing at the new state instead of leaving it
        on the replaced object.
        """
        fresh = Project(name)
        self.project.name = fresh.name
        self.project.workbooks = fresh.workbooks
        self.project.graphs = fresh.graphs
        self.project.versions = fresh.versions
        return self.project

    def add_workbook(self, name: str = "Book") -> Workbook:
        book = Workbook(self.project.unique_name(name))
        self._push(AddWorkbookCommand(self.project, book))
        return book

    def add_worksheet(self, book_name: str, sheet_name: str | None = None) -> Worksheet:
        book = self.project.workbook(book_name)
        if book is None:
            book = self.add_workbook(book_name)
        sheet = Worksheet(sheet_name or book.next_sheet_name())
        self._push(AddWorksheetCommand(book, sheet))
        return sheet

    def remove_workbook(self, name: str) -> dict[str, Any]:
        book = self.project.workbook(name)
        if book is None:
            raise KeyError(f"no workbook {name!r}")
        self._push(RemoveWorkbookCommand(self.project, book))
        return {"removed": name}

    def remove_worksheet(self, source: str) -> dict[str, Any]:
        book, sheet = self._book_and_sheet(source)
        self._push(RemoveWorksheetCommand(book, sheet))
        return {"removed": sheet.name}

    def remove_graph(self, name: str) -> dict[str, Any]:
        graph = self.graph(name)
        self._push(RemoveGraphCommand(self.project, graph))
        return {"removed": name}

    def _book_and_sheet(self, source: str):
        if "/" in source:
            book_name, sheet_name = source.split("/", 1)
            book = self.project.workbook(book_name)
            if book is not None:
                sheet = book.sheet(sheet_name)
                if sheet is not None:
                    return book, sheet
        for book in self.project.workbooks:
            sheet = book.sheet(source)
            if sheet is not None:
                return book, sheet
        raise KeyError(f"no worksheet {source!r}")

    def qualified_source(self, source: str) -> str:
        """Canonical ``Book/Sheet`` source string for a sheet reference."""
        _book, sheet = self._book_and_sheet(source)
        return self.project.source_for(sheet)

    def add_column(
        self,
        source: str,
        name: str,
        col_type: str = "Y",
        data: Sequence[Any] | None = None,
        *,
        units: str = "",
        comment: str = "",
        mask: Sequence[bool] | None = None,
        formula: str = "",
        decimal: int | None = None,
        index: int | None = None,
    ) -> Column:
        sheet = self.sheet(source)
        column = Column(
            name,
            ColumnType(col_type),
            data,
            units=units,
            comment=comment,
            formula=formula,
            decimal=decimal,
            mask=mask,
        )
        self._push(
            AddColumnCommand(
                sheet,
                column,
                index=index,
                source=self.project.source_for(sheet) or source,
            )
        )
        return column

    def add_graph(
        self,
        name: str = "Graph",
        source: str | None = None,
        x: str | None = None,
        y: str | None = None,
        *,
        style: str = "line+symbol",
        legend: str = "",
        graph_type: str = "simple",
        title: str = "",
        panels: int | None = None,
        rows: int | None = None,
        cols: int | None = None,
        strict: bool = False,
    ) -> Graph:
        """Create a graph, optionally with its first plot.

        ``graph_type`` selects the figure template: ``simple``, ``stack``,
        ``stack-line``, ``double-y``, ``x-twin`` or ``grid`` (see
        :mod:`graphmatrix.core.scripting.graphs`). Pass ``strict=True`` to
        reject missing data columns.
        """
        from .graphs import create_graph

        result = create_graph(
            self.project,
            self.commands,
            name=name,
            graph_type=graph_type,
            source=source or "",
            x=x or "",
            y=y or "",
            style=style,
            legend=legend,
            title=title,
            panels=panels,
            rows=rows,
            cols=cols,
            strict=strict,
        )
        return self.graph(result["graph"])

    def create_graph(self, name: str = "Graph", **kwargs: Any) -> Graph:
        """Create a graph of any template; keyword arguments mirror
        :func:`graphmatrix.core.scripting.graphs.create_graph`.

        Pass ``strict=True`` to reject missing data columns; the default
        preserves the lenient API behavior.
        """
        from .graphs import create_graph as _create

        payload = dict(kwargs)
        payload.setdefault("name", name)
        payload.setdefault("strict", False)
        result = _create(self.project, self.commands, **payload)
        return self.graph(result["graph"])

    def describe_project(self) -> dict[str, Any]:
        """A detailed, model-friendly map of the project (data + graphs)."""
        from .graphs import describe_project

        return describe_project(self.project)

    def set_graph_type(
        self,
        graph_name: str,
        graph_type: str,
        *,
        panels: int | None = None,
        rows: int | None = None,
        cols: int | None = None,
    ) -> Graph:
        """Switch a graph's template (and optionally its panel count)."""
        from .graphs import set_graph_type as _set

        _set(
            self.project,
            self.commands,
            graph_name,
            graph_type,
            panels=panels,
            rows=rows,
            cols=cols,
        )
        return self.graph(graph_name)

    def set_property(
        self, graph_name: str, key: str, value: Any, *, panel: int = 1
    ) -> Graph:
        """Set one graph or panel property (labels, axis scale, legend, …)."""
        from .graphs import set_property as _set

        _set(self.project, self.commands, graph_name, key, value, panel=panel)
        return self.graph(graph_name)

    def set_axis_ticks(
        self,
        graph_name: str,
        axis: str = "x",
        *,
        positions=None,
        labels=None,
        panel: int = 1,
    ):
        """Set custom tick positions/labels on a panel axis."""
        from .graphs import set_axis_ticks as _set

        return _set(
            self.project,
            self.commands,
            graph_name,
            panel=panel,
            axis=axis,
            positions=positions,
            labels=labels,
        )

    def set_panel_grid(
        self,
        graph_name: str,
        panel: int = 1,
        *,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
        spots=None,
        convert: bool = False,
    ):
        """Place a panel on the span grid (1-based row/col or spot numbers)."""
        from .graphs import set_panel_grid as _set

        return _set(
            self.project,
            self.commands,
            graph_name,
            panel=panel,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
            spots=spots,
            convert=convert,
        )

    def convert_to_grid(self, graph_name: str) -> dict[str, Any]:
        from .graphs import convert_to_grid as _convert

        return _convert(self.project, self.commands, graph_name)

    def trim_grid(self, graph_name: str) -> dict[str, Any]:
        from .graphs import trim_empty_grid as _trim

        return _trim(self.project, self.commands, graph_name)

    # -- drawings (data-anchored shapes stored in graph.layout["drawings"]) --
    def list_drawings(self, graph_name: str) -> list[dict[str, Any]]:
        graph = self.graph(graph_name)
        raw = (getattr(graph, "layout", {}) or {}).get("drawings")
        return [dict(item) for item in raw] if isinstance(raw, list) else []

    def add_drawing(
        self,
        graph_name: str,
        kind: str = "rectangle",
        **fields: Any,
    ) -> dict[str, Any]:
        """Add a data-anchored drawing shape (rectangle/ellipse/arrow/text/...)."""
        graph = self.graph(graph_name)
        layout = dict(getattr(graph, "layout", {}) or {})
        entries = list(layout.get("drawings") or [])
        kind_value = str(kind or "rectangle").strip().lower()
        allowed = {
            "trendline",
            "ray",
            "hline",
            "vline",
            "rectangle",
            "ellipse",
            "text",
            "arrow",
        }
        if kind_value not in allowed:
            raise ValueError(
                f"unknown drawing kind {kind!r} (have: {', '.join(sorted(allowed))})"
            )
        existing = {str(e.get("id")) for e in entries if isinstance(e, dict)}
        shape_id = str(fields.get("id") or "")
        if not shape_id:
            index = 1
            while f"drawing-{index}" in existing:
                index += 1
            shape_id = f"drawing-{index}"
        x1 = float(fields.get("x1", 0.0))
        y1 = float(fields.get("y1", 0.0))
        x2 = float(fields.get("x2", x1))
        y2 = float(fields.get("y2", y1))
        if kind_value in ("hline", "vline", "text"):
            x2, y2 = x1, y1
        entry = {
            "id": shape_id,
            "kind": kind_value,
            "x1": x1,
            "y1": y1,
            "x2": x2,
            "y2": y2,
            "text": str(fields.get("text", "")),
            "font_size": float(fields.get("font_size", 12.0) or 12.0),
            "color": str(fields.get("color", "#4c8dff") or "#4c8dff"),
            "fill": fields.get("fill"),
            "fill_opacity": float(fields.get("fill_opacity", 0.25) or 0.25),
            "line_width": max(0.0, float(fields.get("line_width", 1.5) or 1.5)),
            "visible": bool(fields.get("visible", True)),
            "locked": bool(fields.get("locked", False)),
            "panel": int(fields.get("panel", 0) or 0),
            "hatch": str(fields.get("hatch", "") or ""),
        }
        entries.append(entry)
        layout["drawings"] = entries
        self._push(SetAttributesCommand(graph, "Add drawing", layout=layout))
        return entry

    def update_drawing(
        self, graph_name: str, shape_id: str, **fields: Any
    ) -> dict[str, Any]:
        graph = self.graph(graph_name)
        layout = dict(getattr(graph, "layout", {}) or {})
        entries = [
            dict(e) for e in (layout.get("drawings") or []) if isinstance(e, dict)
        ]
        target = None
        for entry in entries:
            if str(entry.get("id")) == str(shape_id):
                target = entry
                break
        if target is None:
            raise KeyError(f"no drawing {shape_id!r} on {graph_name!r}")
        for key, value in fields.items():
            if key in (
                "x1",
                "y1",
                "x2",
                "y2",
                "font_size",
                "line_width",
                "fill_opacity",
            ):
                target[key] = float(value)
            elif key in ("visible", "locked"):
                target[key] = bool(value)
            elif key in ("text", "color", "fill", "kind", "hatch", "id"):
                target[key] = value if value is None else str(value)
            elif key == "panel":
                target[key] = int(value)
        layout["drawings"] = entries
        self._push(SetAttributesCommand(graph, "Edit drawing", layout=layout))
        return target

    def remove_drawing(self, graph_name: str, shape_id: str) -> dict[str, Any]:
        graph = self.graph(graph_name)
        layout = dict(getattr(graph, "layout", {}) or {})
        entries = [
            dict(e) for e in (layout.get("drawings") or []) if isinstance(e, dict)
        ]
        kept = [e for e in entries if str(e.get("id")) != str(shape_id)]
        if len(kept) == len(entries):
            raise KeyError(f"no drawing {shape_id!r} on {graph_name!r}")
        layout["drawings"] = kept
        self._push(SetAttributesCommand(graph, "Remove drawing", layout=layout))
        return {"removed": shape_id}

    def add_plot(
        self,
        graph_name: str,
        source: str,
        x: str,
        y: str,
        *,
        style: str = "line+symbol",
        legend: str = "",
        z: str = "",
        cmap: str = "viridis",
        panel: int = 1,
        y_axis: str = "left",
        yerr: str = "",
        xerr: str = "",
        color: str = "",
        symbol: str = "o",
        line_style: str = "solid",
        line_width: float = 2.0,
        replace: bool = False,
        strict: bool = False,
        symbol_size: float = 7.0,
        fill: bool = False,
        fill_opacity: float = 0.15,
        hidden: bool = False,
        bar_width: float | None = None,
        bar_offset: float = 0.0,
        edge_color: str = "",
        edge_width: float = 0.0,
        hatch: str = "",
    ) -> PlotSpec:
        """Add a series to a graph; ``panel`` is 1-based.

        Pass ``strict=True`` to reject missing data or error columns before
        the graph is changed; the default preserves the lenient API behavior.
        """
        from .graphs import add_plot as _add

        _add(
            self.project,
            self.commands,
            graph_name,
            source=source,
            x=x,
            y=y,
            style=style,
            legend=legend,
            panel=panel,
            y_axis=y_axis,
            yerr=yerr,
            xerr=xerr,
            z=z,
            cmap=cmap,
            color=color,
            symbol=symbol,
            line_style=line_style,
            line_width=line_width,
            replace=replace,
            strict=strict,
            symbol_size=symbol_size,
            fill=fill,
            fill_opacity=fill_opacity,
            hidden=hidden,
            bar_width=bar_width,
            bar_offset=bar_offset,
            edge_color=edge_color,
            edge_width=edge_width,
            hatch=hatch,
        )
        graph = self.graph(graph_name)
        layer = graph.layers[min(panel, len(graph.layers)) - 1]
        return layer.plots[-1]

    # -- low-level editing helpers (used by recorded macros) ----------------
    def add_graph_from_dict(self, payload: dict[str, Any]) -> Graph:
        graph = Graph.from_dict(payload)
        self._push(AddGraphCommand(self.project, graph))
        return graph

    def add_layer(
        self, graph_name: str, name: str | None = None, *, index: int | None = None
    ) -> Layer:
        graph = self.graph(graph_name)
        layer = Layer(name or f"Layer {len(graph.layers) + 1}")
        self._push(AddLayerCommand(graph, layer))
        if index is not None:
            current = graph.layers.index(layer)
            target = max(0, min(int(index), len(graph.layers) - 1))
            if target != current:
                self._push(MoveLayerCommand(graph, current, target))
        return layer

    def remove_layer(self, graph_name: str, index: int) -> dict[str, Any]:
        graph = self.graph(graph_name)
        idx = max(0, min(int(index), len(graph.layers) - 1))
        self._push(RemoveLayerCommand(graph, graph.layers[idx]))
        return {"removed": idx}

    def move_layer(
        self, graph_name: str, from_index: int, to_index: int
    ) -> dict[str, Any]:
        graph = self.graph(graph_name)
        self._push(MoveLayerCommand(graph, int(from_index), int(to_index)))
        return {"from": int(from_index), "to": int(to_index)}

    def rename_column(self, source: str, old: str, new: str) -> Column:
        _book, sheet = self._book_and_sheet(source)
        column = sheet.column(old)
        if column is None:
            raise KeyError(f"no column {old!r} in {source!r}")
        self._push(RenameColumnCommand(self.project, sheet, column, new))
        return column

    def set_column_info(self, source: str, column: str, **fields: Any) -> Column:
        _book, sheet = self._book_and_sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        if "name" in fields and fields["name"] != col.name:
            new_name = str(fields.pop("name"))
            self._push(RenameColumnCommand(self.project, sheet, col, new_name))
        if fields:
            coerced = dict(fields)
            if "col_type" in coerced:
                coerced["col_type"] = ColumnType(coerced["col_type"])
            self._push(SetColumnInfoCommand(sheet, col, **coerced))
        return col

    def set_column_data(self, source: str, column: str, data: Sequence[Any]) -> Column:
        _book, sheet = self._book_and_sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        self._push(SetColumnDataCommand(col, data))
        return col

    def remove_column(self, source: str, column: str) -> dict[str, Any]:
        _book, sheet = self._book_and_sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        self._push(RemoveColumnCommand(sheet, col))
        return {"removed": column}

    def rename_workbook(self, old: str, new: str) -> Workbook:
        book = self.project.workbook(old)
        if book is None:
            raise KeyError(f"no workbook {old!r}")
        self._push(RenameWorkbookCommand(self.project, book, new))
        return book

    def rename_worksheet(self, *args: Any) -> Worksheet:
        if len(args) == 3:
            book_name, old, new = (str(a) for a in args)
            book = self.project.workbook(book_name)
            if book is None:
                raise KeyError(f"no workbook {book_name!r}")
            sheet = book.sheet(old)
            if sheet is None:
                raise KeyError(f"no worksheet {book_name}/{old}")
        elif len(args) == 2:
            source, new = str(args[0]), str(args[1])
            book, sheet = self._book_and_sheet(source)
        else:
            raise TypeError(
                "rename_worksheet expects (book, old, new) or (source, new)"
            )
        self._push(RenameWorksheetCommand(self.project, book, sheet, new))
        return sheet

    def reorder_columns(self, source: str, order: Sequence[str]) -> list[str]:
        _book, sheet = self._book_and_sheet(source)
        columns = []
        for name in order:
            col = sheet.column(name)
            if col is None:
                raise KeyError(f"no column {name!r} in {source!r}")
            columns.append(col)
        if len(columns) == sheet.num_columns:
            self._push(ReorderColumnsCommand(sheet, columns))
        return sheet.column_names

    def set_cells(
        self,
        source: str,
        row: int,
        col: int,
        values: Sequence[Sequence[Any]],
        column_names: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        _book, sheet = self._book_and_sheet(source)
        self._push(SetCellsCommand(sheet, int(row), int(col), values, column_names))
        return {"row": int(row), "col": int(col), "rows": len(values)}

    def set_cell(self, source: str, row: int, col: int, value: Any) -> dict[str, Any]:
        _book, sheet = self._book_and_sheet(source)
        self._push(SetCellValueCommand(sheet, int(row), int(col), value))
        return {"row": int(row), "col": int(col)}

    def insert_rows(self, source: str, index: int, count: int = 1) -> dict[str, Any]:
        _book, sheet = self._book_and_sheet(source)
        self._push(InsertRowsCommand(sheet, int(index), int(count)))
        return {"index": int(index), "count": int(count)}

    def delete_rows(self, source: str, index: int, count: int = 1) -> dict[str, Any]:
        _book, sheet = self._book_and_sheet(source)
        self._push(DeleteRowsCommand(sheet, int(index), int(count)))
        return {"index": int(index), "count": int(count)}

    def _plot_at(self, graph_name: str, panel: int, index: int):
        from .graphs import GraphToolError

        graph = self.graph(graph_name)
        panel_index = int(panel) - 1
        if panel_index < 0 or panel_index >= len(graph.layers):
            raise GraphToolError(
                f"panel {panel} does not exist on {graph_name!r} "
                f"({len(graph.layers)} panels)"
            )
        layer = graph.layers[panel_index]
        plot_index = int(index)
        if plot_index < 0 or plot_index >= len(layer.plots):
            raise GraphToolError(
                f"plot index {index} out of range on {graph_name!r} panel {panel} "
                f"({len(layer.plots)} plots)"
            )
        return graph, layer, layer.plots[plot_index]

    def update_plot(
        self, graph_name: str, panel: int, index: int, **fields: Any
    ) -> PlotSpec:
        _graph, _layer, spec = self._plot_at(graph_name, panel, index)
        label = str(fields.pop("_label", "Edit Plot"))
        if fields:
            self._push(SetAttributesCommand(spec, label, **fields))
        return spec

    def remove_plot(self, graph_name: str, panel: int, index: int) -> dict[str, Any]:
        graph, layer, spec = self._plot_at(graph_name, panel, index)
        self._push(RemovePlotCommand(graph, layer, spec))
        return {"removed": int(index)}

    def add_annotation(
        self, graph_name: str, text: str = "", **fields: Any
    ) -> Annotation:
        graph = self.graph(graph_name)
        annotation = Annotation(
            text=text,
            x=float(fields.get("x", 0.05)),
            y=float(fields.get("y", 0.95)),
            color=str(fields.get("color", "#000000")),
            size=float(fields.get("size", 11.0)),
            bold=bool(fields.get("bold", False)),
            leader=bool(fields.get("leader", False)),
            leader_x=fields.get("leader_x"),
            leader_y=fields.get("leader_y"),
            panel=int(fields.get("panel", 0) or 0),
            background=str(fields.get("background", "") or ""),
            wrap=bool(fields.get("wrap", True)),
            align=str(fields.get("align", "left") or "left"),
        )
        self._push(AddAnnotationCommand(graph, annotation))
        return annotation

    def list_annotations(self, graph_name: str) -> list[dict[str, Any]]:
        """Return every annotation on a graph in draw order."""
        graph = self.graph(graph_name)
        out = []
        for idx, ann in enumerate(graph.annotations):
            item = ann.to_dict()
            item["index"] = idx
            out.append(item)
        return out

    def update_annotation(
        self, graph_name: str, index: int, **fields: Any
    ) -> dict[str, Any]:
        """Update fields on one annotation."""
        graph = self.graph(graph_name)
        try:
            ann = graph.annotations[int(index)]
        except (IndexError, TypeError, ValueError) as exc:
            raise KeyError(f"no annotation at index {index!r}") from exc
        coerced = dict(fields)
        for key in ("x", "y", "size", "leader_x", "leader_y"):
            if key in coerced and coerced[key] is not None:
                coerced[key] = float(coerced[key])
        for key in ("bold", "leader", "wrap"):
            if key in coerced:
                coerced[key] = bool(coerced[key])
        if "panel" in coerced:
            coerced["panel"] = int(coerced["panel"])
        if coerced:
            self._push(SetAttributesCommand(ann, "Edit Annotation", **coerced))
        out = ann.to_dict()
        out["index"] = int(index)
        return out

    def remove_annotation(self, graph_name: str, index: int) -> dict[str, Any]:
        graph = self.graph(graph_name)
        annotation = graph.annotations[int(index)]
        self._push(RemoveAnnotationCommand(graph, annotation))
        return {"removed": int(index)}

    def add_reference_line(
        self,
        graph_name: str,
        orientation: str = "h",
        position: float = 0.0,
        *,
        label: str = "",
        color: str = "#888888",
        width: float = 1.5,
        line_style: str = "dash",
        panel: int = 1,
    ) -> ReferenceLine:
        graph = self.graph(graph_name)
        layer = graph.layers[max(0, min(int(panel) - 1, len(graph.layers) - 1))]
        line = ReferenceLine(
            orientation=orientation,
            position=float(position),
            color=color,
            width=float(width),
            line_style=line_style,
            label=label,
        )
        self._push(AddReferenceLineCommand(layer, line))
        return line

    def remove_reference_line(
        self, graph_name: str, index: int, panel: int = 1
    ) -> dict[str, Any]:
        graph = self.graph(graph_name)
        layer = graph.layers[max(0, min(int(panel) - 1, len(graph.layers) - 1))]
        line = layer.ref_lines[int(index)]
        self._push(RemoveReferenceLineCommand(layer, line))
        return {"removed": int(index)}

    def update_reference_line(
        self, graph_name: str, index: int, panel: int = 1, **fields: Any
    ) -> ReferenceLine:
        graph = self.graph(graph_name)
        layer = graph.layers[max(0, min(int(panel) - 1, len(graph.layers) - 1))]
        line = layer.ref_lines[int(index)]
        fields.pop("_label", None)
        core = {
            k: fields[k] for k in ("position", "orientation", "label") if k in fields
        }
        extra = {k: fields[k] for k in ("color", "width", "line_style") if k in fields}
        if core:
            self._push(SetReferenceLineFieldsCommand(line, **core))
        if extra:
            if "width" in extra:
                extra["width"] = float(extra["width"])
            self._push(SetAttributesCommand(line, "Edit Reference Line Style", **extra))
        return line

    def set_attributes(
        self, kind: str, ref: Any, fields: dict[str, Any], *, label: str = "Edit"
    ) -> Any:
        """Set attributes on a model object identified by ``ref``.

        ``kind`` is one of ``graph``, ``layer``, ``plot``, ``annotation``,
        ``column`` or ``refline``; ``ref`` is resolved against the live project.
        """
        kind = kind.strip().lower()
        if kind == "graph":
            target = self.graph(str(ref))
        elif kind == "layer":
            graph = self.graph(str(ref[0]))
            target = graph.layers[int(ref[1])]
        elif kind == "plot":
            graph = self.graph(str(ref[0]))
            target = graph.layers[int(ref[1])].plots[int(ref[2])]
        elif kind == "annotation":
            graph = self.graph(str(ref[0]))
            target = graph.annotations[int(ref[1])]
        elif kind == "column":
            _book, sheet = self._book_and_sheet(str(ref[0]))
            target = sheet.column(str(ref[1]))
            if target is None:
                raise KeyError(f"no column {ref[1]!r} in {ref[0]!r}")
        elif kind == "refline":
            graph = self.graph(str(ref[0]))
            target = graph.layers[int(ref[1])].ref_lines[int(ref[2])]
        else:
            raise ValueError(f"unknown attribute target kind {kind!r}")
        coerced = dict(fields)
        if "col_type" in coerced:
            coerced["col_type"] = ColumnType(coerced["col_type"])
        if kind == "column" and "name" in coerced:
            new_name = str(coerced.pop("name"))
            _book, sheet = self._book_and_sheet(str(ref[0]))
            self._push(RenameColumnCommand(self.project, sheet, target, new_name))
        if coerced:
            self._push(SetAttributesCommand(target, label, **coerced))
        return target

    # -- data ----------------------------------------------------------------
    def export_origin(self, path: str, *, graph: str | None = None) -> Path:
        """Write the project as an Origin ``.opj``/``.opju`` archive."""
        from ..io.origin_io import write_origin

        return write_origin(self.project, path)

    def import_data(self, path: str, *, book_name: str | None = None) -> Workbook:
        from ..io.origin_io import ORIGIN_EXTENSIONS, import_origin_into

        if Path(path).suffix.lower() in ORIGIN_EXTENSIONS:
            books, _graphs = import_origin_into(
                self.project, self.commands, path, book_name=book_name
            )
            return books[0] if books else Workbook(Path(path).stem)
        book = import_file(path)
        if book_name:
            book.name = self.project.unique_name(book_name)
        else:
            book.name = self.project.unique_name(book.name)
        self._push(AddWorkbookCommand(self.project, book))
        return book

    def column(self, source: str, name: str) -> Column:
        column = self.sheet(source).column(name)
        if column is None:
            raise KeyError(f"no column {name!r} in {source!r}")
        return column

    # -- analysis (thin delegates) ------------------------------------------
    def describe(self, source: str, name: str):
        from ..analysis import descriptive

        return descriptive.summarize(self.column(source, name).float_data(), name)

    def fit(
        self,
        model: str,
        source: str,
        x: str,
        y: str,
        *,
        yerr: str | None = None,
        p0: dict[str, float] | None = None,
        x_min: float | None = None,
        x_max: float | None = None,
    ):
        from ..analysis import fitting

        sheet = self.sheet(source)
        yerr_data = sheet.column(yerr).float_data() if yerr else None
        return fitting.fit_model(
            model,
            sheet.column(x).float_data(),
            sheet.column(y).float_data(),
            yerr=yerr_data,
            p0=p0,
            x_min=x_min,
            x_max=x_max,
        )

    def linear_fit(
        self,
        source: str,
        x: str,
        y: str,
        *,
        x_min: float | None = None,
        x_max: float | None = None,
    ):
        from ..analysis import regression

        sheet = self.sheet(source)
        return regression.linear_fit(
            sheet.column(x).float_data(),
            sheet.column(y).float_data(),
            x_min=x_min,
            x_max=x_max,
        )

    def polynomial_fit(
        self,
        source: str,
        x: str,
        y: str,
        degree: int = 2,
        *,
        x_min: float | None = None,
        x_max: float | None = None,
    ):
        from ..analysis import regression

        sheet = self.sheet(source)
        return regression.polynomial_fit(
            sheet.column(x).float_data(),
            sheet.column(y).float_data(),
            degree,
            x_min=x_min,
            x_max=x_max,
        )

    def find_peaks(self, source: str, x: str, y: str, **kwargs):
        from ..analysis import peaks

        sheet = self.sheet(source)
        return peaks.find_peaks_result(
            sheet.column(x).float_data(), sheet.column(y).float_data(), **kwargs
        )

    def digitize(
        self, image_path: str, x_anchors, y_anchors, **kwargs: Any
    ) -> dict[str, Any]:
        """Digitize a curve from an image into the project (see
        :func:`graphmatrix.core.scripting.graphs.digitize_into_project`).

        ``x_anchors``/``y_anchors`` are ``[[pixel, value], [pixel, value]]``;
        keyword arguments (``threshold``, ``color``, ``tolerance``, ``x_start``,
        ``x_end``, ``aggregate``, ``x_scale``, ``y_scale``, ``book``, ``sheet``,
        ``curve_name``, ``graph``, ``panel``) mirror that helper. Returns the
        summary and recovered points.
        """
        from .graphs import digitize_into_project

        return digitize_into_project(
            self.project,
            self.commands,
            image_path=image_path,
            x_anchors=x_anchors,
            y_anchors=y_anchors,
            **kwargs,
        )

    def batch_stats(self):
        """Descriptive statistics over every numeric column in the project (M10)."""
        from ..analysis import descriptive

        return descriptive.batch_summary(self.project)

    # -- persistence ---------------------------------------------------------
    def save(self, path: str) -> Path:
        return self.project.save(path)

    def load(self, path: str) -> Project:
        loaded = Project.open(path)
        self.project.name = loaded.name
        self.project.workbooks = loaded.workbooks
        self.project.graphs = loaded.graphs
        self.project.versions = loaded.versions
        return self.project


def make_namespace(api: GraphMatrixAPI) -> dict[str, Any]:
    """The globals available in the console / macros."""
    import math

    import scipy

    return {
        "api": api,
        "project": api.project,
        "np": np,
        "numpy": np,
        "scipy": scipy,
        "math": math,
        "Project": Project,
        "Workbook": Workbook,
        "Worksheet": Worksheet,
        "Column": Column,
        "ColumnType": ColumnType,
        "Graph": Graph,
        "PlotSpec": PlotSpec,
        "PlotStyle": PlotStyle,
        "Layer": Layer,
        "AxisScale": AxisScale,
        "ReferenceLine": ReferenceLine,
        "Annotation": Annotation,
        "LINE_STYLES": LINE_STYLES,
    }


__all__ = ["GraphMatrixAPI", "make_namespace"]
