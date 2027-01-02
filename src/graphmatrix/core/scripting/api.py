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
    AddInsetCommand,
    AddLayerCommand,
    AddReferenceLineCommand,
    AddWorkbookCommand,
    AddWorksheetCommand,
    Command,
    CommandStack,
    DeleteRowsCommand,
    InsertRowsCommand,
    MacroCommand,
    MoveLayerCommand,
    RemoveAnnotationCommand,
    RemoveColumnCommand,
    RemoveGraphCommand,
    RemoveInsetCommand,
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
    SetColumnFormulaCommand,
    SetColumnInfoCommand,
    SetFormulaOptionsCommand,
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
    Inset,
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
        timezone: str = "",
        date_format: str = "",
        date_locale: str = "",
        formula_auto: bool = True,
        formula_anchor_row: int = 1,
        missing_policy: str = "propagate",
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
            timezone=timezone,
            date_format=date_format,
            date_locale=date_locale,
            formula_auto=formula_auto,
            formula_anchor_row=formula_anchor_row,
            missing_policy=missing_policy,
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
        **kwargs: Any,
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
            **kwargs,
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
        group: str = "",
        show_points: bool = True,
        show_n: bool = True,
        show_outliers: bool = False,
        whisker: float = 1.5,
        missing_groups: str = "omit_report",
        stats_test: str = "welch_holm",
        significance: bool = True,
        show_stats_table: bool = False,
        box_opacity: float = 0.22,
        palette: str = "colorblind-8",
        interpolation: str = "none",
        origin: str = "lower",
        equal_aspect: bool = True,
        show_colorbar: bool = True,
        mask_hatch: bool = True,
        fit_surface: bool = False,
        fit_model: str = "",
        show_ci: bool = False,
        residual_colors: bool = False,
        surface_opacity: float = 0.85,
        **plot_options: Any,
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
            group=group,
            show_points=show_points,
            show_n=show_n,
            show_outliers=show_outliers,
            whisker=whisker,
            missing_groups=missing_groups,
            stats_test=stats_test,
            significance=significance,
            show_stats_table=show_stats_table,
            box_opacity=box_opacity,
            palette=palette,
            interpolation=interpolation,
            origin=origin,
            equal_aspect=equal_aspect,
            show_colorbar=show_colorbar,
            mask_hatch=mask_hatch,
            fit_surface=fit_surface,
            fit_model=fit_model,
            show_ci=show_ci,
            residual_colors=residual_colors,
            surface_opacity=surface_opacity,
            **plot_options,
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

    # -- v0.2.0 formulas / dates --------------------------------------------
    def set_column_formula(
        self,
        source: str,
        column: str,
        expression: str,
        *,
        anchor_row: int | None = None,
        auto_recalculate: bool = True,
        missing_policy: str = "propagate",
    ) -> dict[str, Any]:
        """Assign a column formula (undoable) and auto-recalculate dependents."""
        sheet = self.sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        command = SetColumnFormulaCommand(
            sheet,
            col,
            expression,
            anchor_row=anchor_row,
            auto_recalculate=auto_recalculate,
            missing_policy=missing_policy,
        )
        self._push(command)
        return dict(command.result)

    def recalculate_formulas(self, source: str) -> dict[str, Any]:
        """Recalculate every formula column on ``source``."""
        sheet = self.sheet(source)
        changed = sheet.recalculate_formulas()
        return {
            "changed": list(changed),
            "errors": dict(getattr(sheet, "formula_errors", {}) or {}),
            "cycles": dict(getattr(sheet, "formula_cycles", {}) or {}),
            "ms": float(getattr(sheet, "formula_ms", 0.0) or 0.0),
            "state": (
                "cycle"
                if getattr(sheet, "formula_cycles", None)
                else ("error" if getattr(sheet, "formula_errors", None) else "valid")
            ),
        }

    def set_formula_options(
        self,
        source: str,
        column: str,
        *,
        auto_recalculate: bool | None = None,
        missing_policy: str | None = None,
    ) -> dict[str, Any]:
        """Toggle auto-recalculation / missing-data policy (undoable)."""
        sheet = self.sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        self._push(
            SetFormulaOptionsCommand(
                sheet,
                col,
                auto_recalculate=auto_recalculate,
                missing_policy=missing_policy,
            )
        )
        return {
            "auto_recalculate": bool(col.formula_auto),
            "missing_policy": str(col.missing_policy),
            "formula": str(col.formula),
            "state": (
                "cycle"
                if col.name in (getattr(sheet, "formula_cycles", {}) or {})
                else (
                    "error"
                    if col.name in (getattr(sheet, "formula_errors", {}) or {})
                    else ("valid" if col.formula else "")
                )
            ),
        }

    def revert_formula(self, source: str, column: str) -> dict[str, Any]:
        """Revert a failed formula to its last valid expression (undoable)."""
        sheet = self.sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        last = str(getattr(col, "formula_last_valid", "") or "").strip()
        if not last:
            return {"reverted": False, "formula": col.formula, "state": "unchanged"}
        command = SetColumnFormulaCommand(
            sheet,
            col,
            last,
            anchor_row=col.formula_anchor_row,
            auto_recalculate=col.formula_auto,
            missing_policy=col.missing_policy,
        )
        self._push(command)
        return {
            "reverted": True,
            "formula": col.formula,
            "state": command.result.get("state", ""),
        }

    def set_date_column(
        self,
        source: str,
        column: str,
        *,
        timezone: str = "",
        date_format: str = "",
        date_locale: str = "",
    ) -> Column:
        """Set date/time metadata (and Date column type) on a column."""
        from .. import dates

        if timezone:
            dates.resolve_timezone(timezone)
        sheet = self.sheet(source)
        col = sheet.column(column)
        if col is None:
            raise KeyError(f"no column {column!r} in {source!r}")
        self._push(
            SetAttributesCommand(
                col,
                "Set date column",
                col_type=ColumnType.DATE,
                timezone=str(timezone or ""),
                date_format=str(date_format or ""),
                date_locale=str(date_locale or ""),
            )
        )
        return col

    def set_date_axis(
        self,
        graph_name: str,
        *,
        panel: int = 0,
        timezone: str = "",
        date_format: str = "",
        date_locale: str = "",
        tick_locator: str = "auto",
        missing_date_policy: str = "skip_report",
    ) -> dict[str, Any]:
        """Configure date/time axis options on a panel."""
        from .. import dates

        if timezone:
            dates.resolve_timezone(timezone)
        if tick_locator not in dates.DATE_TICK_LOCATORS:
            raise ValueError(
                f"unknown tick locator {tick_locator!r} "
                f"(have: {', '.join(dates.DATE_TICK_LOCATORS)})"
            )
        if missing_date_policy not in dates.MISSING_DATE_POLICIES:
            raise ValueError(
                f"unknown missing date policy {missing_date_policy!r} "
                f"(have: {', '.join(dates.MISSING_DATE_POLICIES)})"
            )
        graph = self.graph(graph_name)
        if panel <= 0:
            index = max(0, min(int(panel), len(graph.layers) - 1))
        else:
            index = max(0, min(int(panel) - 1, len(graph.layers) - 1))
        layer = graph.layers[index]
        self._push(
            SetAttributesCommand(
                layer,
                "Set date axis",
                x_timezone=str(timezone or ""),
                x_date_format=str(date_format or ""),
                x_date_locale=str(date_locale or ""),
                x_tick_locator=str(tick_locator or "auto"),
                missing_date_policy=str(missing_date_policy or "skip_report"),
            )
        )
        return {
            "graph": graph.name,
            "panel": index + 1,
            "timezone": layer.x_timezone,
            "timezone_label": (
                dates.timezone_label(layer.x_timezone) if layer.x_timezone else ""
            ),
            "date_format": layer.x_date_format,
            "date_locale": layer.x_date_locale,
            "tick_locator": layer.x_tick_locator,
            "missing_date_policy": layer.missing_date_policy,
        }

    # -- v0.2.0 composition / insets ----------------------------------------
    def _inset_coerce(self, fields: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        float_keys = {
            "x_mm",
            "y_mm",
            "w_mm",
            "h_mm",
            "x_min",
            "x_max",
            "y_min",
            "y_max",
        }
        bool_keys = {"share_x", "share_y", "clip", "show_axes", "show_legend"}
        int_keys = {"source_panel", "linked_panel"}
        text_keys = {"id", "name", "source_graph", "title"}
        for key, value in fields.items():
            if key in text_keys:
                out[key] = "" if value is None else str(value)
            elif key in bool_keys:
                out[key] = bool(value)
            elif key in int_keys:
                out[key] = None if value is None else int(value)
            elif key in float_keys:
                out[key] = None if value is None else float(value)
        return out

    def add_inset(self, graph_name: str, **fields: Any) -> Inset:
        graph = self.graph(graph_name)
        nested = fields.pop("inset", None)
        if isinstance(nested, dict):
            fields = {**nested, **fields}
        inset = Inset.from_dict(self._inset_coerce(fields))
        if not inset.id:
            inset.id = f"inset-{len(graph.insets) + 1}"
        if not inset.name:
            inset.name = inset.title or f"Inset {len(graph.insets) + 1}"
        if not inset.source_graph and inset.linked_panel is None:
            inset.linked_panel = 0
        self._push(AddInsetCommand(graph, inset))
        return inset

    def update_inset(self, graph_name: str, inset_id: str, **fields: Any) -> Inset:
        graph = self.graph(graph_name)
        target = None
        for inset in graph.insets:
            if inset.id == inset_id or inset.name == inset_id:
                target = inset
                break
        if target is None:
            try:
                target = graph.insets[int(inset_id)]
            except (TypeError, ValueError, IndexError) as exc:
                raise KeyError(f"no inset {inset_id!r} on {graph_name!r}") from exc
        coerced = self._inset_coerce(fields)
        if coerced:
            self._push(SetAttributesCommand(target, "Edit Inset", **coerced))
        return target

    def remove_inset(self, graph_name: str, inset_id: str) -> dict[str, Any]:
        graph = self.graph(graph_name)
        target = None
        for inset in graph.insets:
            if inset.id == inset_id or inset.name == inset_id:
                target = inset
                break
        if target is None:
            try:
                target = graph.insets[int(inset_id)]
            except (TypeError, ValueError, IndexError) as exc:
                raise KeyError(f"no inset {inset_id!r} on {graph_name!r}") from exc
        self._push(RemoveInsetCommand(graph, target))
        return {"removed": target.id}

    def compose_figures(
        self,
        name: str,
        sources: Sequence[str] | str = (),
        template: str = "l-inset",
        width_mm: float = 180.0,
        height_mm: float = 120.0,
        dpi: int = 300,
        **fields: Any,
    ) -> Graph:
        """Compose existing graphs into a new page-layout figure."""
        import copy as _copy

        from ..model import Graph as _Graph
        from ..model import Layer as _Layer

        source_items = (
            [sources]
            if isinstance(sources, str) or hasattr(sources, "layers")
            else list(sources)
        )
        if not source_items:
            raise ValueError("compose_figures requires at least one source graph")
        source_layers = []
        for source_item in source_items:
            if hasattr(source_item, "layers"):
                source = source_item
            else:
                source = self.project.graph(str(source_item))
            if source is None:
                raise KeyError(f"no graph {source_item!r}")
            for layer in source.layers:
                source_layers.append(layer)
        graph = _Graph(self.project.unique_name(name), str(fields.get("title") or name))
        for position, layer in enumerate(source_layers):
            target = (
                graph.layers[0] if position == 0 else _Layer(f"Layer {position + 1}")
            )
            target.plots = [_copy.deepcopy(spec) for spec in layer.plots]
            for attr in (
                "x_label",
                "y_label",
                "y2_label",
                "x_scale",
                "y_scale",
                "x_min",
                "x_max",
                "y_min",
                "y_max",
                "title",
                "subtitle",
                "x_timezone",
                "x_date_format",
                "x_date_locale",
                "x_tick_locator",
                "missing_date_policy",
            ):
                if hasattr(layer, attr):
                    setattr(target, attr, _copy.deepcopy(getattr(layer, attr)))
            if position > 0:
                graph.layers.append(target)
        if template == "2x2":
            graph.graph_type = "grid"
            graph.layout_rows = max(1, (len(graph.layers) + 1) // 2)
            graph.layout_cols = 2
        elif template == "1x2":
            graph.graph_type = "x-twin"
            graph.layout_rows = 1
            graph.layout_cols = max(1, len(graph.layers))
        elif template == "1x1":
            graph.graph_type = "simple"
        elif template == "l-inset":
            graph.graph_type = "grid" if len(graph.layers) > 1 else "simple"
            if len(graph.layers) > 1:
                graph.layout_rows = 2
                graph.layout_cols = 2
        else:
            raise ValueError(f"unknown composition template {template!r}")
        graph.sync_layout()
        graph.show_panel_labels = bool(
            fields.get("show_panel_labels", template != "1x1")
        )
        graph.composition = {
            "template": str(template),
            "width_mm": float(width_mm),
            "height_mm": float(height_mm),
            "dpi": int(dpi),
            "snap_mm": float(fields.get("snap_mm", 1.0)),
            "show_guides": bool(fields.get("show_guides", True)),
            "clip_inset": bool(fields.get("clip_inset", True)),
        }
        inset_fields = fields.get("inset")
        if template == "l-inset" or inset_fields:
            raw = dict(inset_fields or {})
            raw.setdefault("id", "inset-1")
            raw.setdefault("name", "Inset")
            raw.setdefault("title", "Zoom · linked range")
            raw.setdefault("linked_panel", 0)
            raw.setdefault("source_graph", graph.name)
            raw.setdefault("x_mm", 92.0)
            raw.setdefault("y_mm", 16.0)
            raw.setdefault("w_mm", 74.0)
            raw.setdefault("h_mm", 48.0)
            raw.setdefault("share_x", True)
            graph.insets.append(Inset.from_dict(self._inset_coerce(raw)))
        self._push(AddGraphCommand(self.project, graph))
        return graph

    def set_composition(self, graph_name: str, **fields: Any) -> dict[str, Any]:
        graph = self.graph(graph_name)
        composition = dict(getattr(graph, "composition", {}) or {})
        if "template" in fields:
            composition["template"] = str(fields["template"])
        for key in ("width_mm", "height_mm", "snap_mm"):
            if key in fields and fields[key] is not None:
                composition[key] = float(fields[key])
        if "dpi" in fields and fields["dpi"] is not None:
            composition["dpi"] = int(fields["dpi"])
        for key in ("show_guides", "clip_inset"):
            if key in fields:
                composition[key] = bool(fields[key])
        self._push(
            SetAttributesCommand(graph, "Set composition", composition=composition)
        )
        return dict(composition)

    def add_stat_plot(
        self,
        graph_name: str,
        source: str,
        x: str,
        y: str,
        *,
        group: str | None = None,
        style: str = "box",
        panel: int = 1,
        **opts: Any,
    ) -> PlotSpec:
        """Add a grouped box/violin plot on ``graph_name``."""
        return self.add_plot(
            graph_name,
            source,
            x,
            y,
            style=style,
            panel=panel,
            group=group or "",
            **opts,
        )

    # -- v0.2.0 matrix import / selection / recipes / surface fit ------------
    def import_netcdf(
        self,
        path: str,
        *,
        variable: str | None = None,
        x: str | None = None,
        y: str | None = None,
        time_index: int | None = None,
        missing_policy: str = "mask_nan",
        as_matrix: bool = True,
        preserve_metadata: bool = True,
        book: str | None = None,
        sheet: str | None = None,
    ) -> Workbook:
        """Import a NetCDF dataset as a matrix (or long table) workbook."""
        from ..matrix import load_netcdf_workbook

        options: dict[str, Any] = {
            "variable": variable,
            "x": x,
            "y": y,
            "time_index": time_index,
            "missing_policy": missing_policy,
            "as_matrix": as_matrix,
            "preserve_metadata": preserve_metadata,
        }
        workbook = load_netcdf_workbook(path, options)
        if sheet and workbook.sheets:
            workbook.sheets[0].name = str(sheet)
        if book:
            workbook.name = self.project.unique_name(str(book))
        else:
            workbook.name = self.project.unique_name(workbook.name)
        self._push(AddWorkbookCommand(self.project, workbook))
        return workbook

    def _selection_state(self) -> Any:
        selection = getattr(self, "_selection", None)
        if selection is None:
            from ..selection import Selection

            selection = Selection()
            self._selection = selection
        return selection

    def select_range(
        self,
        graph_name: str | None = None,
        panel: int = 0,
        x_min: float | None = None,
        x_max: float | None = None,
        sheet: str | None = None,
        x: str | None = None,
        y: str | None = None,
        row_start: int | None = None,
        row_end: int | None = None,
    ) -> Any:
        """Select rows by X range or inclusive 1-based row range."""
        from .. import selection as selection_mod

        source = str(sheet or "")
        x_column = str(x or "")
        y_column = str(y or "")
        graph_name_value = str(graph_name or "")
        if graph_name_value or (not source and self.project.graphs):
            if not graph_name_value and self.project.graphs:
                graph_name_value = self.project.graphs[0].name
            graph = self.graph(graph_name_value)
            layers = list(graph.layers) or [graph.first_layer]
            layer = layers[max(0, min(int(panel), len(layers) - 1))]
            if layer.plots:
                spec = layer.plots[0]
                source = source or spec.source
                x_column = x_column or spec.x
                y_column = y_column or spec.y
        if not source and self.project.workbooks:
            first_book = self.project.workbooks[0]
            if first_book.sheets:
                source = f"{first_book.name}/{first_book.sheets[0].name}"
        if not source:
            raise ValueError("select_range requires a sheet or a graph with data")
        sheet_obj = self.sheet(source)
        source = self.project.source_for(sheet_obj)
        if not x_column:
            xcol = next(
                (c for c in sheet_obj.columns if c.col_type == ColumnType.X),
                sheet_obj.columns[0] if sheet_obj.columns else None,
            )
            x_column = xcol.name if xcol is not None else ""
        if not y_column:
            ycol = next(
                (
                    c
                    for c in sheet_obj.columns
                    if c.col_type == ColumnType.Y and c.name != x_column
                ),
                next(
                    (c for c in sheet_obj.columns if c.name != x_column),
                    None,
                ),
            )
            y_column = ycol.name if ycol is not None else x_column
        if row_start is not None or row_end is not None:
            sel = selection_mod.select_rows(
                sheet_obj,
                int(row_start if row_start is not None else row_end or 1),
                int(row_end if row_end is not None else row_start or 1),
                source=source,
                x_column=x_column,
                y_column=y_column,
                graph=graph_name_value,
                panel=int(panel),
                project=self.project,
            )
        else:
            sel = selection_mod.select_x_range(
                self.project,
                source,
                x_column,
                y_column,
                x_min,
                x_max,
                graph=graph_name_value,
                panel=int(panel),
            )
        self._selection = sel
        return sel

    def clear_selection(self) -> dict[str, Any]:
        from ..selection import Selection

        self._selection = Selection()
        return self._selection.to_dict()

    def selection_result(
        self,
        kind: str = "fit",
        apply: bool | None = None,
        mode: str = "both",
        **params: Any,
    ):
        from .. import selection as selection_mod

        sel = self._selection_state()
        if not sel.active:
            raise ValueError("no active selection")
        action = str(kind or "fit").strip().lower()
        if action == "copy":
            arrays = selection_mod.selection_arrays(self.project, sel)
            return {
                "kind": "copy",
                "rows": [int(r) + 1 for r in sel.rows],
                "row_ids": list(sel.row_ids),
                "x": [float(v) for v in arrays["x"].tolist()],
                "y": [float(v) for v in arrays["y"].tolist()],
            }
        result = selection_mod.selection_analysis(
            self.project, sel, kind=action, **params
        )
        if apply is None:
            apply = action in ("fit", "slope")
        if apply:
            applied = self.apply_selection_result(result, mode=mode)
            result.applied = True  # type: ignore[attr-defined]
            result.applied_columns = list(applied.get("columns", []))  # type: ignore[attr-defined]
            result.command_label = str(applied.get("label", ""))  # type: ignore[attr-defined]
        else:
            result.applied = False  # type: ignore[attr-defined]
            result.applied_columns = []  # type: ignore[attr-defined]
            result.command_label = ""  # type: ignore[attr-defined]
        return result

    def apply_selection_result(self, result: Any, mode: str = "both") -> dict[str, Any]:
        from .. import selection as selection_mod

        sel = self._selection_state()
        if not sel.active:
            raise ValueError("no active selection")
        macro = selection_mod.apply_selection_result(self, sel, result, mode=mode)
        return {
            "columns": list(getattr(macro, "columns", []) or []),
            "annotation": str(getattr(macro, "annotation", "") or ""),
            "graph": str(getattr(macro, "graph", "") or ""),
            "label": macro.label,
        }

    def selection_fit(self, **params: Any):
        params.setdefault("apply", False)
        return self.selection_result("fit", **params)

    def selection_slope(self, **params: Any):
        params.setdefault("apply", False)
        return self.selection_result("slope", **params)

    def selection_stats(self, **params: Any):
        params.setdefault("apply", False)
        return self.selection_result("stats", **params)

    def fit_surface(
        self,
        source: str,
        x: str,
        y: str,
        z: str,
        model: str = "Gaussian + plane",
        **options: Any,
    ):
        """Fit a Gaussian + plane surface to three columns."""
        from ..analysis import surface

        sheet = self.sheet(source)
        for name in (x, y, z):
            if sheet.column(name) is None:
                raise KeyError(f"no column {name!r} in {source!r}")
        return surface.fit_surface(
            sheet.column(x).float_data(),
            sheet.column(y).float_data(),
            sheet.column(z).float_data(),
            model=model,
            **options,
        )

    # -- v0.2.0 reproducible recipes ----------------------------------------
    def recipe_library(self) -> list[dict[str, Any]]:
        """The built-in recipe cards and templates."""
        from ..recipes import builtin_recipes

        return builtin_recipes()

    def list_recipes(self) -> list[dict[str, Any]]:
        """Saved + built-in recipes with validation state."""
        from ..recipes import builtin_recipes, validate_recipe

        saved = [
            dict(item)
            for item in (getattr(self.project, "recipes", []) or [])
            if isinstance(item, dict)
        ]
        saved_names = {str(item.get("name", "")) for item in saved}
        docs: list[tuple[dict[str, Any], bool, bool]] = [
            (doc, False, True) for doc in saved
        ] + [
            (dict(doc), True, False)
            for doc in builtin_recipes()
            if str(doc.get("name", "")) not in saved_names
        ]
        cards: list[dict[str, Any]] = []
        for doc, builtin, is_saved in docs:
            validation = validate_recipe(self.project, doc)
            steps = list(doc.get("steps", []) or [])
            cards.append(
                {
                    "name": str(doc.get("name", "")),
                    "summary": str(
                        doc.get("summary")
                        or f"{len(steps)} steps · "
                        + " + ".join(
                            str(s.get("label") or s.get("tool") or "step")
                            for s in steps[:3]
                        )
                    ),
                    "steps": [
                        {
                            "id": str(s.get("id") or f"step-{i + 1}"),
                            "tool": str(s.get("tool") or ""),
                            "label": str(s.get("label") or s.get("tool") or ""),
                        }
                        for i, s in enumerate(steps)
                    ],
                    "builtin": bool(builtin),
                    "saved": bool(is_saved),
                    "valid": bool(validation.get("valid", True)),
                    "active": False,
                    "doc": doc,
                }
            )
        return cards

    def save_recipe(self, recipe: Any, persist: bool = True) -> dict[str, Any]:
        """Normalize and optionally persist a recipe document in the project."""
        from ..recipes import Recipe, RecipeDocument, _coerce_document

        if isinstance(recipe, RecipeDocument):
            doc = recipe.to_dict()
        elif isinstance(recipe, Recipe):
            doc = RecipeDocument.from_dict(recipe.to_dict()).to_dict()
        elif isinstance(recipe, dict):
            doc = RecipeDocument.from_dict(recipe).to_dict()
        elif isinstance(recipe, str):
            # Treat a bare string as a built-in/saved recipe name to save.
            existing = next(
                (item for item in self.list_recipes() if item["name"] == recipe),
                None,
            )
            if existing is None:
                raise KeyError(f"no recipe named {recipe!r}")
            doc = dict(existing["doc"])
        else:
            doc = _coerce_document(recipe).to_dict()
        name = str(doc.get("name") or "").strip()
        if not name:
            raise ValueError("recipe requires a name")
        if persist:
            recipes = [
                dict(item)
                for item in (getattr(self.project, "recipes", []) or [])
                if str(item.get("name", "")) != name
            ]
            recipes.append(doc)
            self._push(
                SetAttributesCommand(self.project, "Save recipe", recipes=recipes)
            )
        return doc

    def validate_recipe(self, recipe: Any) -> dict[str, Any]:
        from ..recipes import validate_recipe as _validate

        if isinstance(recipe, str):
            entry = next(
                (item for item in self.list_recipes() if item.get("name") == recipe),
                None,
            )
            if entry is None:
                raise KeyError(f"no recipe named {recipe!r}")
            recipe = entry["doc"]
        return _validate(self.project, recipe)

    def run_recipe(
        self,
        recipe: Any,
        *,
        apply: bool = False,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        """Validate and run a recipe; optionally add output curves as columns."""
        from ..recipes import RecipeDocument, run_recipe_document

        doc: RecipeDocument
        if isinstance(recipe, str):
            entry = next(
                (item for item in self.list_recipes() if item["name"] == recipe),
                None,
            )
            if entry is None:
                raise KeyError(f"no recipe named {recipe!r}")
            doc = RecipeDocument.from_dict(entry["doc"])
        elif isinstance(recipe, RecipeDocument):
            doc = recipe
        elif isinstance(recipe, dict):
            doc = RecipeDocument.from_dict(recipe)
        else:
            doc = RecipeDocument.from_dict(recipe.to_dict())
        # Fill missing source/x/y defaults for convenient CLI/API runs.
        if not doc.source:
            for book in self.project.workbooks:
                if book.sheets:
                    doc.source = self.project.source_for(book.sheets[0])
                    break
        sheet = self.project.sheet(doc.source) if doc.source else None
        if sheet is not None:
            if not doc.x:
                xcol = next(
                    (
                        c
                        for c in sheet.columns
                        if c.col_type == ColumnType.X
                        and getattr(c.dtype, "kind", "") in "fiubM"
                    ),
                    next(
                        (c for c in sheet.columns if c.is_numeric),
                        None,
                    ),
                )
                doc.x = xcol.name if xcol is not None else ""
            if not doc.y:
                ycol = next(
                    (
                        c
                        for c in sheet.columns
                        if c.col_type == ColumnType.Y
                        and c.name != doc.x
                        and getattr(c.dtype, "kind", "") in "fiub"
                    ),
                    next(
                        (c for c in sheet.columns if c.is_numeric and c.name != doc.x),
                        None,
                    ),
                )
                doc.y = ycol.name if ycol is not None else ""
            if not doc.z:
                zcol = next(
                    (c for c in sheet.columns if c.col_type == ColumnType.Z),
                    None,
                )
                if zcol is not None:
                    doc.z = zcol.name
        run = run_recipe_document(self.project, doc, progress=progress, cancel=cancel)
        if not run.get("ok"):
            return run
        if apply:
            results = run.get("results") or {}
            commands: list[Any] = []
            added: list[str] = []
            if sheet is not None:
                source = self.project.source_for(sheet)
                for result in results.values():
                    for name, (xs, ys) in (result.curves or {}).items():
                        cx = sheet.unique_column_name(f"{name}_X")
                        cy = sheet.unique_column_name(f"{name}_Y")
                        commands.append(
                            AddColumnCommand(
                                sheet,
                                Column(cx, ColumnType.X, np.asarray(xs, dtype=float)),
                                source=source,
                            )
                        )
                        commands.append(
                            AddColumnCommand(
                                sheet,
                                Column(cy, ColumnType.Y, np.asarray(ys, dtype=float)),
                                source=source,
                            )
                        )
                        added.extend([cx, cy])
            if commands:
                self._push(
                    MacroCommand(
                        commands,
                        label=f"Add recipe output columns ({doc.name})",
                    )
                )
            run["columns"] = added
        return run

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
