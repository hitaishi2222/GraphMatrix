"""Intent-level graph building blocks for agents (MCP) and scripts.

GraphMatrix is scriptable at two levels:

* the object level — :class:`graphmatrix.core.scripting.api.GraphMatrixAPI`
  exposes every model object, which is powerful but demands that the caller
  already knows the object model (layers, panels, plot specs, …);
* the intent level — this module. Each helper answers one plain-language
  request ("make me a 2x2 grid of these two columns", "put this series on the
  right-hand Y axis") and returns a plain, JSON-friendly dictionary so an MCP
  client can hand the result straight back to a model.

Everything here is Qt-free, works on a bare :class:`Project`, and pushes
:class:`~graphmatrix.core.commands.Command` objects, so edits made through the
MCP tools are undoable in the GUI like any other edit.

The functions take ``(project, commands, ...)`` so they can be called both
from the in-app console (``api.project``, ``api.commands``) and from the MCP
server, which reaches the live GUI over the IPC bridge.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Sequence
from typing import Any

from .. import validation
from ..bands import Y_MODES
from ..commands import (
    AddColumnCommand,
    AddGraphCommand,
    AddLayerCommand,
    AddPlotCommand,
    AddWorkbookCommand,
    AddWorksheetCommand,
    ApplyJournalPresetCommand,
    Command,
    CommandStack,
    RemoveGraphCommand,
    RemovePlotCommand,
    SetAttributesCommand,
    SetGraphTypeCommand,
)
from ..journals import journal_names
from ..model import (
    LINE_STYLES,
    SYMBOLS,
    TICK_DIRECTIONS,
    Column,
    ColumnType,
    Graph,
    GraphType,
    Layer,
    PlotSpec,
    PlotStyle,
    Project,
    Workbook,
    Worksheet,
)

#: Human-readable description of every graph template, with the number of
#: panels it shows. Used by the MCP tools so a model can pick a type without
#: guessing.
GRAPH_TYPE_HELP: dict[str, str] = {
    "simple": "One panel, one X/Y pair.",
    "stack": "Panels stacked vertically, sharing the X axis.",
    "stack-line": (
        "One panel with one band per layer: the curves share the X axis and "
        "each is drawn in its own band."
    ),
    "double-y": "One panel with a second (right-hand) Y axis.",
    "x-twin": "Panels side by side, sharing the Y axis.",
    "grid": "An R x C grid of panels.",
}

#: Plot styles the backends understand.
PLOT_STYLES: tuple[str, ...] = tuple(style.value for style in PlotStyle)

#: Column types a worksheet can hold.
COLUMN_TYPES: tuple[str, ...] = tuple(ct.value for ct in ColumnType)


class GraphToolError(RuntimeError):
    """Raised for bad requests (unknown graph, wrong panel, unknown style)."""


# ---------------------------------------------------------------- utilities


def _push(commands: CommandStack | None, command: Command) -> Command:
    """Execute a command through the stack (undoable) or straight away."""
    if commands is not None:
        return commands.push(command)
    command.execute()
    return command


def _checked(func, *args, **kwargs):
    """Run a core validator and turn ValueError into GraphToolError."""
    try:
        return func(*args, **kwargs)
    except ValueError as exc:
        raise GraphToolError(str(exc)) from exc


def _positive_float(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise GraphToolError(f"{name} must be a number, got {value!r}") from exc
    if not math.isfinite(number) or number <= 0:
        raise GraphToolError(f"{name} must be > 0, got {value!r}")
    return number


def _graph(project: Project, name: str) -> Graph:
    graph = project.graph(name)
    if graph is None:
        known = ", ".join(g.name for g in project.graphs) or "none"
        raise GraphToolError(f"no graph named {name!r} (have: {known})")
    return graph


def _canonical_source(
    project: Project, source: str, *, strict: bool
) -> tuple[str, Worksheet | None]:
    try:
        _book, sheet = _sheet(project, source)
    except GraphToolError:
        if strict:
            raise
        return source, None
    return project.source_for(sheet), sheet


def _sheet(project: Project, source: str) -> tuple[Workbook, Worksheet]:
    """Resolve ``"Book/Sheet"`` (or a unique sheet name) to a worksheet."""
    if "/" in source:
        book_name, _, sheet_name = source.partition("/")
        book = project.workbook(book_name)
        if book is not None:
            sheet = book.sheet(sheet_name)
            if sheet is not None:
                return book, sheet
    for book in project.workbooks:
        sheet = book.sheet(source)
        if sheet is not None:
            return book, sheet
    known = (
        ", ".join(f"{b.name}/{s.name}" for b in project.workbooks for s in b.sheets)
        or "none"
    )
    raise GraphToolError(f"no worksheet {source!r} (have: {known})")


def _column_type(value: str | ColumnType) -> ColumnType:
    try:
        return ColumnType(value)
    except ValueError as exc:
        raise GraphToolError(
            f"unknown column type {value!r} (have: {', '.join(COLUMN_TYPES)})"
        ) from exc


def _plot_style(value: str | PlotStyle) -> PlotStyle:
    try:
        return PlotStyle(value)
    except ValueError as exc:
        raise GraphToolError(
            f"unknown plot style {value!r} (have: {', '.join(PLOT_STYLES)})"
        ) from exc


def _graph_type(value: str | GraphType) -> GraphType:
    try:
        return GraphType(value)
    except ValueError as exc:
        raise GraphToolError(
            f"unknown graph type {value!r} (have: {', '.join(GRAPH_TYPE_HELP)})"
        ) from exc


def _panel_count(
    graph_type: GraphType, panels: int | None, rows: int | None, cols: int | None
) -> int:
    """How many panels a graph of this type should have."""
    if graph_type == GraphType.GRID:
        r = max(1, int(rows or 2))
        c = max(1, int(cols or 2))
        return r * c
    if graph_type in (GraphType.STACK, GraphType.X_TWIN, GraphType.STACK_LINE):
        return max(1, int(panels or 2))
    return 1


# ------------------------------------------------------------- description


def describe_project(
    project: Project, commands: CommandStack | None = None
) -> dict[str, Any]:
    """A detailed, model-friendly map of the project.

    Tells an agent what data exists, which columns can be plotted, and what
    every graph currently shows — the three things needed before making a
    sensible new graph.
    """
    workbooks = []
    for book in project.workbooks:
        sheets = []
        for sheet in book.sheets:
            columns = [
                {
                    "name": col.name,
                    "type": col.col_type.value,
                    "rows": len(col),
                    "units": col.units,
                    "comment": col.comment,
                }
                for col in sheet.columns
            ]
            x_cols = [c["name"] for c in columns if c["type"] == "X"]
            y_cols = [c["name"] for c in columns if c["type"] == "Y"]
            sheets.append(
                {
                    "name": sheet.name,
                    "label": f"{book.name}/{sheet.name}",
                    "rows": sheet.num_rows,
                    "columns": columns,
                    "x_columns": x_cols,
                    "y_columns": y_cols,
                    "plottable_pairs": [
                        {"x": x, "y": y} for x in x_cols for y in y_cols
                    ],
                }
            )
        workbooks.append({"name": book.name, "sheets": sheets})

    graphs = []
    for graph in project.graphs:
        graphs.append(
            {
                "name": graph.name,
                "title": graph.title,
                "graph_type": graph.graph_type,
                "layout": [graph.layout_rows, graph.layout_cols],
                "panels": [
                    {
                        "panel": index + 1,
                        "layer": layer.name,
                        "x_label": layer.x_label,
                        "y_label": layer.y_label,
                        "y2_label": layer.y2_label,
                        "show_y_axis": layer.show_y_axis,
                        "show_legend": layer.show_legend,
                        "plots": [
                            {
                                "source": spec.source,
                                "x": spec.x,
                                "y": spec.y,
                                "style": PlotStyle(spec.style).value,
                                "legend": spec.legend,
                                "y_axis": spec.y_axis,
                                "z": spec.z,
                                "cmap": spec.cmap,
                            }
                            for spec in layer.plots
                        ],
                    }
                    for index, layer in enumerate(graph.layers)
                ],
            }
        )

    return {
        "name": project.name,
        "workbooks": workbooks,
        "graphs": graphs,
        "capabilities": {
            "graph_types": GRAPH_TYPE_HELP,
            "plot_styles": list(PLOT_STYLES),
            "column_types": list(COLUMN_TYPES),
            "symbols": list(SYMBOLS),
            "line_styles": list(LINE_STYLES),
            "y_modes": list(Y_MODES),
            "tick_directions": list(TICK_DIRECTIONS),
            "journal_presets": journal_names(),
            "digitize": (
                "digitize_into_project / live_digitize: image_path plus "
                "x_anchors/y_anchors as [[pixel, value], [pixel, value]] "
                "(rows grow downward); optional threshold/invert, color "
                "(RGB list or '#rrggbb') + tolerance, x_start/x_end, "
                "aggregate, x_scale/y_scale ('linear'|'log'); graph= plots "
                "the recovered 'Digitized' curve on an existing graph."
            ),
        },
    }


# ------------------------------------------------------------ graph making


def create_graph(
    project: Project,
    commands: CommandStack | None,
    *,
    name: str = "Graph",
    graph_type: str = "simple",
    source: str = "",
    x: str = "",
    y: str = "",
    style: str = "line+symbol",
    legend: str = "",
    title: str = "",
    panels: int | None = None,
    rows: int | None = None,
    cols: int | None = None,
    y_axis: str = "left",
    yerr: str = "",
    xerr: str = "",
    z: str = "",
    cmap: str = "viridis",
    replicate: bool = True,
    strict: bool = True,
) -> dict[str, Any]:
    """Create a graph of any template, optionally with its first plot.

    ``graph_type`` is one of ``simple``, ``stack``, ``stack-line``,
    ``double-y``, ``x-twin`` or ``grid``. ``panels`` (stack/x-twin/stack-line)
    and ``rows``/``cols`` (grid) control how many panels the figure has. When
    a data source is given, the same series is drawn in every panel unless
    ``replicate`` is false — the usual way to get a readable multi-panel
    figure before the panels are filled individually with :func:`add_plot`.
    """
    gtype = _graph_type(graph_type)
    plot_style = _plot_style(style)
    cmap = _checked(validation.colormap, cmap)
    if y_axis not in ("left", "right"):
        raise GraphToolError("y_axis must be 'left' or 'right'")
    count = _panel_count(gtype, panels, rows, cols)

    graph = Graph(project.unique_name(name or "Graph"))
    graph.graph_type = gtype.value
    graph.title = title
    if gtype == GraphType.GRID:
        graph.layout_rows = max(1, int(rows or 2))
        graph.layout_cols = max(1, int(cols or 2))
    while len(graph.layers) < count:
        graph.add_layer(Layer(f"Layer {len(graph.layers) + 1}"))
    graph.sync_layout()
    if gtype == GraphType.STACK_LINE:
        # A stacked-line figure is read as a set of shapes: its layers start
        # normalized (0..1) so the trends are comparable.
        for layer in graph.layers:
            layer.y_mode = "normalized"

    if source and x and y:
        resolved_source, resolved_sheet = _canonical_source(
            project, source, strict=strict
        )
        if strict:
            sheet = resolved_sheet
            if sheet is None:
                raise GraphToolError(f"no worksheet {source!r}")
            if sheet.column(x) is None:
                raise GraphToolError(f"no column {x!r} in {source!r}")
            if sheet.column(y) is None:
                raise GraphToolError(f"no column {y!r} in {source!r}")
        yerr_name = yerr.strip() or None
        xerr_name = xerr.strip() or None
        if strict and plot_style is PlotStyle.ERRORBAR:
            sheet = resolved_sheet
            if sheet is None:
                raise GraphToolError(f"no worksheet {source!r}")
            from ..model import ColumnType

            if yerr_name is None:
                yerr_name = next(
                    (c.name for c in sheet.columns if c.col_type == ColumnType.YERR),
                    None,
                )
            if xerr_name is None:
                xerr_name = next(
                    (c.name for c in sheet.columns if c.col_type == ColumnType.XERR),
                    None,
                )
            if yerr_name is not None and sheet.column(yerr_name) is None:
                raise GraphToolError(f"no error column {yerr_name!r} in {source!r}")
            if xerr_name is not None and sheet.column(xerr_name) is None:
                raise GraphToolError(f"no error column {xerr_name!r} in {source!r}")
        spec = PlotSpec(
            source=resolved_source,
            x=x,
            y=y,
            yerr=yerr_name,
            xerr=xerr_name,
            style=plot_style,
            legend=legend or y,
            y_axis=y_axis,
            z=z,
            cmap=cmap,
        )
        targets = graph.layers if replicate else graph.layers[:1]
        for layer in targets:
            layer.add_plot(copy.deepcopy(spec))

    _push(commands, AddGraphCommand(project, graph))
    return {
        "graph": graph.name,
        "graph_type": graph.graph_type,
        "layout": [graph.layout_rows, graph.layout_cols],
        "panels": len(graph.layers),
        "plots": sum(len(layer.plots) for layer in graph.layers),
    }


def add_plot(
    project: Project,
    commands: CommandStack | None,
    graph_name: str,
    *,
    source: str,
    x: str,
    y: str,
    style: str = "line+symbol",
    legend: str = "",
    panel: int = 1,
    y_axis: str = "left",
    yerr: str = "",
    xerr: str = "",
    z: str = "",
    cmap: str = "viridis",
    color: str = "",
    symbol: str = "o",
    line_style: str = "solid",
    line_width: float = 2.0,
    replace: bool = False,
    strict: bool = True,
) -> dict[str, Any]:
    """Add one series to a panel of an existing graph.

    ``panel`` is 1-based. Panels that do not exist yet are created, so a stack
    or grid can be filled panel by panel. With ``replace`` the panel's
    existing series are removed first — handy when a new graph replicated its
    first series into every panel and one panel should show something else.
    """
    graph = _graph(project, graph_name)
    if panel < 1:
        raise GraphToolError(f"panel must be >= 1 (1-based), got {panel}")
    plot_style = _plot_style(style)
    if y_axis not in ("left", "right"):
        raise GraphToolError("y_axis must be 'left' or 'right'")
    symbol = _checked(validation.symbol, symbol)
    line_style = _checked(validation.line_style, line_style)
    color = _checked(validation.color, color)
    cmap = _checked(validation.colormap, cmap)
    line_width = _positive_float(line_width, "line_width")
    yerr_name = yerr.strip() or None
    xerr_name = xerr.strip() or None
    resolved_source, resolved_sheet = _canonical_source(project, source, strict=strict)
    # Validate every source column before mutating panels or replacing plots,
    # so a failed call leaves the graph and undo history untouched.
    if strict:
        sheet = resolved_sheet
        if sheet is None:
            raise GraphToolError(f"no worksheet {source!r}")
        if sheet.column(x) is None:
            raise GraphToolError(f"no column {x!r} in {source!r}")
        if sheet.column(y) is None:
            raise GraphToolError(f"no column {y!r} in {source!r}")
        if plot_style is PlotStyle.ERRORBAR:
            from ..model import ColumnType

            if yerr_name is None:
                yerr_name = next(
                    (c.name for c in sheet.columns if c.col_type == ColumnType.YERR),
                    None,
                )
            if xerr_name is None:
                xerr_name = next(
                    (c.name for c in sheet.columns if c.col_type == ColumnType.XERR),
                    None,
                )
            if yerr_name is not None and sheet.column(yerr_name) is None:
                raise GraphToolError(f"no error column {yerr_name!r} in {source!r}")
            if xerr_name is not None and sheet.column(xerr_name) is None:
                raise GraphToolError(f"no error column {xerr_name!r} in {source!r}")

    while len(graph.layers) < panel:
        layer = Layer(f"Layer {len(graph.layers) + 1}")
        if graph.graph_type == GraphType.STACK_LINE.value:
            # A new band of a stacked-line figure is normalized like the rest.
            layer.y_mode = "normalized"
        _push(commands, AddLayerCommand(graph, layer))
    layer = graph.layers[panel - 1]
    if replace:
        for existing in list(layer.plots):
            _push(commands, RemovePlotCommand(graph, layer, existing))

    spec = PlotSpec(
        source=resolved_source,
        x=x,
        y=y,
        yerr=yerr_name,
        xerr=xerr_name,
        style=plot_style,
        legend=legend or y,
        y_axis=y_axis,
        z=z,
        cmap=cmap,
        color=color,
        symbol=symbol,
        line_style=line_style,
        line_width=line_width,
    )
    _push(commands, AddPlotCommand(graph, layer, spec))
    graph.sync_layout()
    if graph.graph_type == GraphType.GRID:
        graph.layout_rows = max(1, math.ceil(len(graph.layers) / graph.layout_cols))
    return {
        "graph": graph.name,
        "panel": panel,
        "plots": len(layer.plots),
        "series": f"{y} vs {x} ({source})",
    }


def set_graph_type(
    project: Project,
    commands: CommandStack | None,
    graph_name: str,
    graph_type: str,
    *,
    panels: int | None = None,
    rows: int | None = None,
    cols: int | None = None,
) -> dict[str, Any]:
    """Switch a graph's template and, if asked, resize its panels."""
    graph = _graph(project, graph_name)
    gtype = _graph_type(graph_type)
    _push(commands, SetGraphTypeCommand(graph, gtype.value))

    target = _panel_count(gtype, panels, rows, cols)
    while len(graph.layers) < target:
        layer = Layer(f"Layer {len(graph.layers) + 1}")
        if gtype == GraphType.STACK_LINE:
            # A new band of a stacked-line figure is normalized like the rest.
            layer.y_mode = "normalized"
        _push(commands, AddLayerCommand(graph, layer))
    if gtype == GraphType.GRID:
        graph.layout_rows = max(1, int(rows or graph.layout_rows or 2))
        graph.layout_cols = max(1, int(cols or graph.layout_cols or 2))
    graph.sync_layout()
    if gtype == GraphType.GRID:
        graph.layout_rows = max(1, math.ceil(len(graph.layers) / graph.layout_cols))
    return {
        "graph": graph.name,
        "graph_type": graph.graph_type,
        "layout": [graph.layout_rows, graph.layout_cols],
        "panels": len(graph.layers),
    }


def delete_graph(
    project: Project, commands: CommandStack | None, graph_name: str
) -> dict[str, Any]:
    """Remove a graph from the project (undoable)."""
    graph = _graph(project, graph_name)
    _push(commands, RemoveGraphCommand(project, graph))
    return {"deleted": graph.name, "graphs": len(project.graphs)}


# ------------------------------------------------------------------- data


def add_data(
    project: Project,
    commands: CommandStack | None,
    *,
    book: str = "Book",
    sheet: str = "Sheet1",
    columns: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a worksheet and fill it with columns.

    Each column is a dict::

        {"name": "X", "type": "X", "values": [0, 1, 2]}
        {"name": "Y", "type": "Y", "generate": {"kind": "sin", "count": 50}}

    ``values`` takes a literal list; ``generate`` builds a series without
    shipping numbers over the wire. Generator kinds: ``linspace`` (start,
    stop, count), ``arange`` (start, stop, step), ``sin``/``cos`` (count, and
    optionally ``amp``, ``freq``, ``phase``), ``random`` (count, ``seed``,
    ``scale``), ``ramp`` (count).
    """
    specs = list(columns) if columns is not None else []
    if not specs:
        raise GraphToolError("columns must not be empty")

    workbook = project.workbook(book)
    target = workbook.sheet(sheet) if workbook is not None else None
    used = set(target.column_names) if target is not None else set()
    prepared: list[Column] = []
    # Validate/build every column (including generators) before touching the
    # project, so a failure in column 2 leaves column 1 uncreated.
    for spec in specs:
        if not isinstance(spec, dict):
            raise GraphToolError(
                f"every column must be a mapping, got {type(spec).__name__}"
            )
        raw_name = str(spec.get("name") or "").strip()
        if not raw_name:
            raise GraphToolError("every column needs a name")
        name, suffix = raw_name, 1
        while name in used:
            name = f"{raw_name}{suffix}"
            suffix += 1
        used.add(name)
        col_type = _column_type(spec.get("type", "Y"))
        values = spec.get("values")
        if values is None and spec.get("generate"):
            values = _generate(spec["generate"])
        prepared.append(
            Column(
                name,
                col_type,
                values,
                units=str(spec.get("units", "")),
                comment=str(spec.get("comment", "")),
            )
        )

    if workbook is None:
        workbook = Workbook(project.unique_name(book))
        _push(commands, AddWorkbookCommand(project, workbook))
    if target is None:
        target = Worksheet(sheet)
        _push(commands, AddWorksheetCommand(workbook, target))

    created = []
    for column in prepared:
        _push(
            commands,
            AddColumnCommand(target, column, source=f"{workbook.name}/{target.name}"),
        )
        created.append(
            {
                "name": column.name,
                "type": column.col_type.value,
                "rows": len(column),
            }
        )

    return {
        "book": workbook.name,
        "sheet": target.name,
        "source": f"{workbook.name}/{target.name}",
        "columns": created,
        "rows": target.num_rows,
    }


def _anchor_pair(
    value: Any, name: str
) -> tuple[tuple[float, float], tuple[float, float]]:
    try:
        (p_a, v_a), (p_b, v_b) = value
    except (TypeError, ValueError) as exc:
        raise GraphToolError(
            f"{name} must be [[pixel, value], [pixel, value]], got {value!r}"
        ) from exc
    return ((float(p_a), float(v_a)), (float(p_b), float(v_b)))


def digitize_into_project(
    project: Project,
    commands: CommandStack | None,
    *,
    image_path: str,
    x_anchors: Any,
    y_anchors: Any,
    threshold: float = 0.5,
    invert: bool = False,
    color: Any = None,
    tolerance: float = 0.12,
    x_start: float | None = None,
    x_end: float | None = None,
    aggregate: str = "median",
    x_scale: str = "linear",
    y_scale: str = "linear",
    book: str = "Digitized",
    sheet: str = "Sheet1",
    curve_name: str = "Digitized",
    graph: str = "",
    panel: int = 1,
) -> dict[str, Any]:
    """Digitize an image into the project as columns, optionally plotted.

    Runs :func:`graphmatrix.core.analysis.digitize.digitize_curve` on
    ``image_path`` (anchors are ``[[pixel, value], [pixel, value]]`` per axis,
    rows grow downward; ``color`` is an RGB list or ``'#rrggbb'``), stores the
    recovered ``X``/``curve_name`` columns in ``book``/``sheet`` (undoable), and
    when ``graph`` names an existing graph, plots the curve on ``panel`` so it
    can be overlaid on the source figure for a visual check. Returns the
    summary plus the recovered points as plain lists.
    """
    from ..analysis.digitize import digitize_curve

    if graph:
        _graph(project, graph)  # fail before adding any columns (atomicity)
        if int(panel) < 1:
            raise GraphToolError(f"panel must be >= 1 (1-based), got {panel}")
    result = digitize_curve(
        image_path,
        x_anchors=_anchor_pair(x_anchors, "x_anchors"),
        y_anchors=_anchor_pair(y_anchors, "y_anchors"),
        threshold=threshold,
        invert=invert,
        color=color,
        tolerance=tolerance,
        x_start=x_start,
        x_end=x_end,
        aggregate=aggregate,
        x_scale=x_scale,
        y_scale=y_scale,
    )
    x_values, y_values = result.curves["Digitized"]

    x_name, y_name = "X", curve_name
    existing_book = project.workbook(book)
    existing_sheet = existing_book.sheet(sheet) if existing_book is not None else None
    if existing_sheet is not None:
        x_name = existing_sheet.unique_column_name("X")
        y_name = existing_sheet.unique_column_name(curve_name)
    added = add_data(
        project,
        commands,
        book=book,
        sheet=sheet,
        columns=[
            {"name": x_name, "type": "X", "values": x_values.tolist()},
            {"name": y_name, "type": "Y", "values": y_values.tolist()},
        ],
    )
    payload: dict[str, Any] = {
        "book": added["book"],
        "sheet": added["sheet"],
        "source": added["source"],
        "x_column": x_name,
        "y_column": y_name,
        "curve": "Digitized",
        "summary": result.summary,
        "notes": result.notes,
        "points": {"x": x_values.tolist(), "y": y_values.tolist()},
    }
    if graph:
        payload["graph"] = add_plot(
            project,
            commands,
            graph,
            source=added["source"],
            x=x_name,
            y=y_name,
            style="line",
            legend=y_name,
            panel=panel,
        )
    return payload


def _generate(spec: dict[str, Any]) -> list[float]:
    """Build a numeric series from a small generator description."""
    import numpy as np

    kind = str(spec.get("kind", "linspace")).lower()
    count = int(spec.get("count", 50) or 50)
    if kind == "linspace":
        return list(
            np.linspace(
                float(spec.get("start", 0.0)),
                float(spec.get("stop", 1.0)),
                count,
            )
        )
    if kind == "arange":
        return list(
            np.arange(
                float(spec.get("start", 0.0)),
                float(spec.get("stop", float(count))),
                float(spec.get("step", 1.0)),
            )
        )
    if kind in ("sin", "cos"):
        x = np.linspace(0.0, 1.0, count)
        amp = float(spec.get("amp", 1.0))
        freq = float(spec.get("freq", 1.0))
        phase = float(spec.get("phase", 0.0))
        wave = (
            np.sin(2 * np.pi * freq * x + phase)
            if kind == "sin"
            else np.cos(2 * np.pi * freq * x + phase)
        )
        return list(amp * wave)
    if kind == "random":
        rng = np.random.default_rng(int(spec.get("seed", 0)))
        scale = float(spec.get("scale", 1.0))
        return list(rng.normal(0.0, scale, count))
    if kind == "ramp":
        return list(np.arange(count, dtype=float))
    raise GraphToolError(
        f"unknown generator {kind!r} (have: linspace, arange, sin, cos, random, ramp)"
    )


# --------------------------------------------------------------- properties


#: Properties that belong to the graph itself.
GRAPH_PROPERTIES = (
    "title",
    "title_font_family",
    "title_font_size",
    "title_color",
    "panel_gap_x",
    "panel_gap_y",
    "y_delta",
    "stack_offset",
    "layout_rows",
    "layout_cols",
    "plot_theme",
    "journal_preset",
)

#: Properties that belong to a panel (layer).
PANEL_PROPERTIES = (
    "x_label",
    "y_label",
    "y2_label",
    "z_label",
    "x_scale",
    "y_scale",
    "x_min",
    "x_max",
    "y_min",
    "y_max",
    "show_legend",
    "show_y_axis",
    "y_mode",
    "minor_ticks",
    "tick_direction",
    "label_font_family",
    "label_font_size",
    "label_color",
)

_BOOLS = {
    "true": True,
    "yes": True,
    "on": True,
    "1": True,
    "false": False,
    "no": False,
    "off": False,
    "0": False,
}


_BOOL_KEYS = {"show_legend", "show_y_axis", "minor_ticks"}
_INT_KEYS = {"layout_rows", "layout_cols"}
_FLOAT_KEYS = {
    "panel_gap_x",
    "panel_gap_y",
    "y_delta",
    "stack_offset",
    "title_font_size",
    "label_font_size",
    "x_min",
    "x_max",
    "y_min",
    "y_max",
}
_TEXT_KEYS = {
    "title",
    "title_font_family",
    "x_label",
    "y_label",
    "y2_label",
    "z_label",
    "label_font_family",
}
_COLOR_KEYS = {"title_color", "label_color"}


def _as_bool(key: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in _BOOLS:
        return _BOOLS[value.strip().lower()]
    raise GraphToolError(
        f"{key} must be a boolean (true/false/yes/no/on/off/1/0), got {value!r}"
    )


def _as_int(key: str, value: Any) -> int:
    if isinstance(value, bool):
        raise GraphToolError(f"{key} must be an integer, got {value!r}")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise GraphToolError(f"{key} must be an integer, got {value!r}") from exc
    if not math.isfinite(number) or not number.is_integer():
        raise GraphToolError(f"{key} must be an integer, got {value!r}")
    result = int(number)
    if key in ("layout_rows", "layout_cols") and result < 1:
        raise GraphToolError(f"{key} must be >= 1, got {value!r}")
    return result


def _as_float(key: str, value: Any) -> float:
    if isinstance(value, bool):
        raise GraphToolError(f"{key} must be a number, got {value!r}")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise GraphToolError(f"{key} must be a number, got {value!r}") from exc
    if not math.isfinite(number):
        raise GraphToolError(f"{key} must be finite, got {value!r}")
    if key in ("panel_gap_x", "panel_gap_y") and number < 0:
        raise GraphToolError(f"{key} must be >= 0, got {value!r}")
    if key == "stack_offset" and number <= 0:
        raise GraphToolError(f"{key} must be > 0, got {value!r}")
    if key in ("title_font_size", "label_font_size") and number <= 0:
        raise GraphToolError(f"{key} must be > 0, got {value!r}")
    return number


def _coerce(key: str, value: Any) -> Any:
    if key in _BOOL_KEYS:
        return _as_bool(key, value)
    if key in _INT_KEYS:
        return _as_int(key, value)
    if key in _FLOAT_KEYS:
        return _as_float(key, value)
    if key in ("x_scale", "y_scale"):
        return _checked(validation.axis_scale, value, field=key)
    if key == "y_mode":
        return _checked(validation.y_mode, value)
    if key == "tick_direction":
        return _checked(validation.tick_direction, value)
    if key == "plot_theme":
        return _checked(validation.plot_theme, value)
    if key == "journal_preset":
        return _checked(validation.journal_preset, value, allow_empty=True)
    if key in _COLOR_KEYS:
        return _checked(validation.color, value, field=key)
    if key in _TEXT_KEYS:
        return "" if value is None else str(value)
    return value


def set_property(
    project: Project,
    commands: CommandStack | None,
    graph_name: str,
    key: str,
    value: Any,
    *,
    panel: int = 1,
) -> dict[str, Any]:
    """Set one property of a graph or of one of its panels.

    Graph properties: ``title``, ``panel_gap_x``, ``panel_gap_y``,
    ``y_delta``, ``stack_offset``, ``layout_rows``, ``layout_cols``,
    ``plot_theme``, ``journal_preset``, ``title_font_size``, ``title_color``.
    Panel properties: ``x_label``, ``y_label``, ``y2_label``, ``z_label``,
    ``x_scale``, ``y_scale``, ``x_min``, ``x_max``, ``y_min``, ``y_max``,
    ``show_legend``, ``show_y_axis``, ``y_mode`` (``absolute`` or
    ``normalized``), ``minor_ticks``, ``tick_direction``,
    ``label_font_size``, ``label_font_family``, ``label_color``.
    """
    graph = _graph(project, graph_name)
    key = key.strip()
    if key in GRAPH_PROPERTIES:
        target: Any = graph
    elif key in PANEL_PROPERTIES:
        if panel < 1 or panel > len(graph.layers):
            raise GraphToolError(
                f"panel {panel} does not exist on {graph_name!r} "
                f"({len(graph.layers)} panels)"
            )
        target = graph.layers[panel - 1]
    else:
        raise GraphToolError(
            f"unknown property {key!r} "
            f"(graph: {', '.join(GRAPH_PROPERTIES)}; "
            f"panel: {', '.join(PANEL_PROPERTIES)})"
        )
    coerced = _coerce(key, value)
    if key == "journal_preset":
        _push(commands, ApplyJournalPresetCommand(graph, coerced))
    else:
        _push(
            commands,
            SetAttributesCommand(target, f"Set {key}", **{key: coerced}),
        )
    return {"graph": graph.name, "property": key, "value": coerced}


# ------------------------------------------------------------------ export


def _resolve_graphs(project: Project, selection: Sequence[str] | None) -> list[str]:
    """Turn a selection into graph names.

    Accepts names (``"Damped"``), 1-based positions (``"2"``) and ranges
    (``"2-4"``), separated by commas — the same syntax the session ``export``
    tool uses.
    """
    if not selection:
        return [g.name for g in project.graphs]
    if isinstance(selection, (str, int)):
        selection = [str(selection)]
    text = ",".join(str(s) for s in selection).strip().strip("()").strip("[]")
    names: list[str] = []
    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        # Literal graph names win over position/range syntax (e.g. a graph
        # named "1" or "2-4").
        if project.graph(chunk) is not None:
            names.append(chunk)
            continue
        if "-" in chunk and all(part.strip().isdigit() for part in chunk.split("-", 1)):
            low, high = (int(p) for p in chunk.split("-", 1))
            low, high = min(low, high), max(low, high)
            for position in range(low, high + 1):
                names.append(_graph_at(project, position))
            continue
        if chunk.isdigit():
            names.append(_graph_at(project, int(chunk)))
            continue
        _graph(project, chunk)
    # De-duplicate while preserving the requested order.
    return list(dict.fromkeys(names))


def _graph_at(project: Project, position: int) -> str:
    if position < 1 or position > len(project.graphs):
        raise GraphToolError(
            f"graph position {position} out of range (1..{len(project.graphs)})"
        )
    return project.graphs[position - 1].name


def export_graphs(
    project: Project,
    commands: CommandStack | None = None,
    graphs: Sequence[str] | None = None,
    *,
    out_dir: str = ".",
    format: str = "pdf",
    dpi: int = 300,
    width_mm: float | None = None,
    height_mm: float | None = None,
    transparent: bool = False,
    theme: str = "",
    aspect: float | None = None,
    scale: float = 1.0,
    white_background: bool = False,
) -> dict[str, Any]:
    """Export graphs to files and return the list of written paths.

    ``theme`` is the application theme the canvas follows, so the files look
    like the preview; ``aspect`` keeps the on-screen proportions and ``scale``
    shrinks the typography so a small page shows the same proportions.
    ``white_background`` forces the print-safe palette (white paper, black
    ink) whatever the application theme looks like.
    """
    from pathlib import Path

    from ..io.export import export_graph

    targets = _resolve_graphs(project, graphs)
    if not targets:
        raise GraphToolError("project has no graphs to export")
    # Resolve every graph and output path before writing anything, so a
    # missing graph or filename collision cannot leave a partial export.
    jobs: list[tuple[Graph, Path]] = []
    used_stems: set[str] = set()
    out_path = Path(out_dir)
    for name in targets:
        graph = _graph(project, name)
        base = (
            "".join(c if c.isalnum() or c in "-_." else "_" for c in graph.name).strip(
                "_"
            )
            or "graph"
        )
        stem = base
        suffix = 2
        while stem.lower() in used_stems:
            stem = f"{base}_{suffix}"
            suffix += 1
        used_stems.add(stem.lower())
        jobs.append((graph, out_path / f"{stem}.{format.lower()}"))
    out_path.mkdir(parents=True, exist_ok=True)
    from ..io.gpui_headless import try_export_graph_native

    written: list[str] = []
    for graph, target in jobs:
        if not try_export_graph_native(
            graph,
            project,
            target,
            width_mm=width_mm,
            height_mm=height_mm,
            dpi=dpi,
            transparent=transparent,
            white_background=white_background,
            theme=theme,
            aspect=aspect,
            scale=scale,
        ):
            export_graph(
                graph,
                project,
                target,
                width_mm=width_mm,
                height_mm=height_mm,
                dpi=dpi,
                transparent=transparent,
                theme=theme,
                aspect=aspect,
                scale=scale,
                white_background=white_background,
            )
        written.append(str(target))
    return {"files": written}


__all__ = [
    "COLUMN_TYPES",
    "GRAPH_PROPERTIES",
    "GRAPH_TYPE_HELP",
    "PANEL_PROPERTIES",
    "PLOT_STYLES",
    "GraphToolError",
    "add_data",
    "add_plot",
    "create_graph",
    "delete_graph",
    "describe_project",
    "digitize_into_project",
    "export_graphs",
    "set_graph_type",
    "set_property",
]
