"""MCP server exposing GraphMatrix projects to AI assistants.

Run with: ``graphmatrix-mcp`` (stdio transport) or ``python -m graphmatrix.mcp_server``.
For a port-based server that the GUI can start and stop, use
``graphmatrix-mcp --transport http --port 8765``.
Install the optional dependency first: ``pip install graphmatrix[mcp]``.

Two families of tools are offered:

*session tools* (``connect``, ``summary``, ``run``, ``export``, ``digitize``) work on a
project opened in the server's own process;

*live tools* (``live_summary``, ``live_describe``, ``live_create_graph``,
``live_add_plot``, ``live_set_graph_type``, ``live_add_data``,
``live_set_property``, ``live_delete_graph``, ``live_save``, ``live_export``,
``live_run``, ``live_open``, ``live_screenshot``, ``live_digitize``,
``live_list_shortcuts``, ``live_set_shortcut``, ``live_reset_shortcut``) act on
the GraphMatrix window that is running on this machine. They are the intended path for an
assistant that should drive the application the user is looking at: changes
land in the open project, are undoable with Ctrl+Z, and are visible at once.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import uuid
from pathlib import Path
from typing import Any

try:
    from fastmcp import FastMCP
except ImportError:  # pragma: no cover - optional dependency
    FastMCP = None  # type: ignore[assignment]


def _make_mcp():
    if FastMCP is None:
        raise RuntimeError(
            "fastmcp is not installed; run `pip install graphmatrix[mcp]`"
        )
    return FastMCP("graphmatrix")


# In-memory project sessions: project_id -> (Project, CommandStack)
_SESSIONS: dict[str, tuple[Any, Any]] = {}


def _summary(project) -> dict[str, Any]:
    return {
        "name": project.name,
        "workbooks": [
            {
                "name": book.name,
                "sheets": [
                    {
                        "name": sheet.name,
                        "columns": sheet.column_names,
                        "rows": sheet.num_rows,
                    }
                    for sheet in book.sheets
                ],
            }
            for book in project.workbooks
        ],
        "graphs": [
            {
                "index": i + 1,
                "name": graph.name,
                "graph_type": getattr(graph, "graph_type", "simple"),
                "layout": [
                    getattr(graph, "layout_rows", 1),
                    getattr(graph, "layout_cols", 1),
                ],
                "layers": len(graph.layers),
                "plots": sum(len(layer.plots) for layer in graph.layers),
            }
            for i, graph in enumerate(project.graphs)
        ],
        "versions": [
            {
                "name": v.get("name", ""),
                "created": v.get("created", ""),
                "note": v.get("note", ""),
            }
            for v in getattr(project, "versions", [])
        ],
    }


def connect(path: str | None = None, include_summary: bool = True) -> dict[str, Any]:
    """Open an existing project file, or create a new in-memory project.

    Set ``include_summary=False`` when the caller only needs the session id
    (for example before a targeted export) to skip the full project map.
    """
    from graphmatrix.core.commands import CommandStack
    from graphmatrix.core.instance import get as get_instance
    from graphmatrix.core.model import Project

    running = get_instance()
    if path:
        target = Path(path)
        if not target.exists():
            raise FileNotFoundError(f"project file not found: {path}")
        project = Project.open(target)
    elif running and running.get("project") and Path(running["project"]).exists():
        project = Project.open(running["project"])
    else:
        project = Project("Untitled")
    pid = str(uuid.uuid4())
    _SESSIONS[pid] = (project, CommandStack())
    payload: dict[str, Any] = {"project_id": pid}
    if include_summary:
        payload["summary"] = _summary(project)
    payload["running_instance"] = running
    return payload


def summary(project_id: str) -> dict[str, Any]:
    """Return workbooks, sheets, columns, and graphs for a project."""
    if project_id not in _SESSIONS:
        raise ValueError("unknown project_id")
    project, _ = _SESSIONS[project_id]
    return _summary(project)


def run(project_id: str, code: str) -> dict[str, Any]:
    """Execute Python against the project using the GraphMatrix API.

    The namespace holds ``api`` (a :class:`GraphMatrixAPI`), ``project``,
    ``np``/``numpy``, ``scipy`` and ``math``. Intent-level helpers live on
    ``api`` too: ``api.create_graph(..., graph_type="stack")``,
    ``api.add_plot(...)``, ``api.set_graph_type(...)``,
    ``api.set_property(...)`` and ``api.describe_project()``.
    """
    if project_id not in _SESSIONS:
        raise ValueError("unknown project_id")
    project, commands = _SESSIONS[project_id]
    from graphmatrix.core.scripting.api import GraphMatrixAPI, make_namespace

    api = GraphMatrixAPI(project, commands)
    ns = make_namespace(api)
    buf = io.StringIO()
    err = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            exec(compile(code, "<mcp>", "exec"), ns)  # noqa: S102 - by design
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "stdout": buf.getvalue(),
            "stderr": err.getvalue() + f"{type(exc).__name__}: {exc}",
        }
    _SESSIONS[project_id] = (api.project, commands)
    return {"ok": True, "stdout": buf.getvalue(), "stderr": err.getvalue()}


def digitize(
    project_id: str,
    image_path: str,
    x_anchors: Any,
    y_anchors: Any,
    *,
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
    graph: str | None = None,
    panel: int = 1,
) -> dict[str, Any]:
    """Digitize a plotted curve from an image into the session project.

    ``x_anchors``/``y_anchors`` are ``[[pixel, value], [pixel, value]]`` (rows
    grow downward). ``color`` is an RGB list or ``'#rrggbb'`` used with
    ``tolerance`` to isolate one trace; otherwise ``threshold``/``invert``
    select dark/light ink. ``x_scale``/``y_scale`` may be ``'log'`` (anchors
    stay in data units). The recovered curve lands as columns in
    ``book``/``sheet`` and, when ``graph`` names a graph in the project, is
    plotted on ``panel`` (named ``'Digitized'``) for an overlay check.
    Returns the summary and the recovered points.
    """
    if project_id not in _SESSIONS:
        raise ValueError("unknown project_id")
    project, commands = _SESSIONS[project_id]
    from graphmatrix.core.scripting.graphs import digitize_into_project

    return digitize_into_project(
        project,
        commands,
        image_path=image_path,
        x_anchors=x_anchors,
        y_anchors=y_anchors,
        threshold=threshold,
        invert=invert,
        color=color,
        tolerance=tolerance,
        x_start=x_start,
        x_end=x_end,
        aggregate=aggregate,
        x_scale=x_scale,
        y_scale=y_scale,
        book=book,
        sheet=sheet,
        curve_name=curve_name,
        graph=graph or "",
        panel=panel,
    )


def _export_from_project(
    project,
    graphs: str | None,
    out_dir: str,
    format: str,
    dpi: int,
    width_mm: float,
    height_mm: float,
    transparent: bool,
) -> dict[str, Any]:
    from graphmatrix.core.scripting.graphs import GraphToolError, export_graphs

    if format.lower() in ("opj", "opju"):
        from graphmatrix.core.io.origin_io import write_origin

        directory = Path(out_dir)
        directory.mkdir(parents=True, exist_ok=True)
        stem = (
            "".join(
                ch if ch.isalnum() or ch in "-_." else "_"
                for ch in (project.name or "project")
            ).strip("_")
            or "project"
        )
        target = write_origin(project, directory / f"{stem}.{format.lower()}")
        return {"files": [str(target)]}
    if not project.graphs:
        raise ValueError("project has no graphs")
    try:
        return export_graphs(
            project,
            None,
            graphs,
            out_dir=out_dir,
            format=format,
            dpi=dpi,
            width_mm=width_mm,
            height_mm=height_mm,
            transparent=transparent,
        )
    except GraphToolError as exc:
        raise ValueError(str(exc)) from exc


def export(
    project_id: str,
    graphs: str | None = None,
    out_dir: str = ".",
    format: str = "pdf",
    dpi: int = 300,
    width_mm: float = 100.0,
    height_mm: float = 75.0,
    transparent: bool = False,
) -> dict[str, Any]:
    """Export selected graphs (default: all) to a directory.

    ``graphs`` accepts graph names, 1-based positions, and ranges like
    ``"1,3-4"`` (comma-separated).
    """
    if project_id not in _SESSIONS:
        raise ValueError("unknown project_id")
    project, _ = _SESSIONS[project_id]
    return _export_from_project(
        project, graphs, out_dir, format, dpi, width_mm, height_mm, transparent
    )


def export_project(
    path: str,
    graphs: str | None = None,
    out_dir: str = ".",
    format: str = "pdf",
    dpi: int = 300,
    width_mm: float = 100.0,
    height_mm: float = 75.0,
    transparent: bool = False,
) -> dict[str, Any]:
    """Export graphs from a saved project file in one call (no session).

    ``graphs`` accepts graph names, 1-based positions, and ranges like
    ``"1,3-4"``. Returns ``{"files": [...]}`` like :func:`export`.
    """
    from graphmatrix.core.model import Project

    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(f"project file not found: {path}")
    return _export_from_project(
        Project.open(target),
        graphs,
        out_dir,
        format,
        dpi,
        width_mm,
        height_mm,
        transparent,
    )


# -- live instance control (direct IPC to the running GUI) -------------------

#: Marker used to pick the JSON payload out of the GUI's stdout.
_JSON_MARKER = "<<<GRAPHMATRIX_JSON>>>"


class UnsupportedOp(RuntimeError):
    """The running GUI is older than this server and lacks the op."""


def _gui(op: str, **payload: Any) -> dict[str, Any]:
    """Send one op to the running GUI and return its answer."""
    from graphmatrix.core.ipc import request

    res = request(op, **payload)
    if not res.get("ok"):
        error = str(res.get("error", ""))
        if "unknown op" in error:
            raise UnsupportedOp(error)
        raise RuntimeError(error)
    return res


def _live_call(
    func: str, *, open_graphs: bool = False, **kwargs: Any
) -> dict[str, Any]:
    """Call a helper of :mod:`graphmatrix.core.scripting.graphs` in the GUI.

    The GUI may predate the helper module, but Python imports it on demand,
    and it is reloaded on every call so the toolkit in a long-running window
    never goes stale.
    """
    from graphmatrix.core.ipc import request

    code = (
        "import importlib, json\n"
        "from graphmatrix.core.scripting import graphs as G\n"
        "G = importlib.reload(G)\n"
        f"_gm_result = G.{func}(api.project, api.commands, **{kwargs!r})\n"
        f"print({_JSON_MARKER!r} + json.dumps(_gm_result, default=str))\n"
    )
    res = request("run", code=code, open_graphs=open_graphs)
    if not res.get("ok"):
        raise RuntimeError(str(res.get("error", "live call failed")))
    stdout = res.get("stdout", "")
    if _JSON_MARKER not in stdout:
        raise RuntimeError(f"live call {func!r} returned no result: {stdout[-500:]!r}")
    line = stdout.split(_JSON_MARKER, 1)[1].strip().splitlines()[0]
    return json.loads(line)


def _live_api(method: str, **kwargs: Any) -> Any:
    """Call a GraphMatrixAPI method in the live GUI and return its JSON result."""
    from graphmatrix.core.ipc import request

    payload = json.dumps(kwargs)
    code = (
        "import json\n"
        "def _conv(o):\n"
        "    if hasattr(o, 'to_dict'):\n"
        "        return o.to_dict()\n"
        "    if hasattr(o, 'summary') and hasattr(o, 'kind'):\n"
        "        return {\n"
        "            'kind': getattr(o, 'kind', 'analysis'),\n"
        "            'title': getattr(o, 'title', ''),\n"
        "            'summary': _conv(getattr(o, 'summary', {})),\n"
        "            'tables': _conv(getattr(o, 'tables', {})),\n"
        "            'parameters': [\n"
        "                {\n"
        "                    'name': getattr(p, 'name', ''),\n"
        "                    'value': getattr(p, 'value', None),\n"
        "                    'error': getattr(p, 'error', None),\n"
        "                    'ci95': getattr(p, 'ci95', None),\n"
        "                }\n"
        "                for p in (getattr(o, 'parameters', []) or [])\n"
        "            ],\n"
        "            'curves': _conv(getattr(o, 'curves', {})),\n"
        "            'surfaces': _conv(getattr(o, 'surfaces', {})),\n"
        "            'notes': getattr(o, 'notes', ''),\n"
        "        }\n"
        "    if hasattr(o, 'tolist'):\n"
        "        return o.tolist()\n"
        "    if isinstance(o, (list, tuple)):\n"
        "        return [_conv(v) for v in o]\n"
        "    if isinstance(o, dict):\n"
        "        return {str(k): _conv(v) for k, v in o.items()}\n"
        "    return o\n"
        f"_res = api.{method}(**json.loads({payload!r}))\n"
        f"print({_JSON_MARKER!r} + json.dumps(_conv(_res), default=str))\n"
    )
    res = request("run", code=code)
    if not res.get("ok"):
        raise RuntimeError(str(res.get("error", "live call failed")))
    stdout = res.get("stdout", "")
    if _JSON_MARKER not in stdout:
        raise RuntimeError(
            f"live call {method!r} returned no result: {stdout[-500:]!r}"
        )
    line = stdout.split(_JSON_MARKER, 1)[1].strip().splitlines()[0]
    return json.loads(line)


def live_summary() -> dict[str, Any]:
    """Summary of the project open in the running GraphMatrix window."""
    from graphmatrix.core.ipc import request

    return request("summary")["summary"]


def live_describe() -> dict[str, Any]:
    """Detailed map of the live project: data, columns, graphs, capabilities.

    Use this first: it lists every worksheet with its typed columns (and which
    X/Y pairs are ready to plot), every graph with its panels and series, and
    the graph templates and plot styles this build supports.
    """
    try:
        return _gui("describe")["description"]
    except UnsupportedOp:
        return _live_call("describe_project")


def live_create_graph(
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
    open: bool = True,
    symbol_size: float = 7.0,
    fill: bool = False,
    fill_opacity: float = 0.15,
    hidden: bool = False,
    bar_width: float | None = None,
    bar_offset: float = 0.0,
    edge_color: str = "",
    edge_width: float = 0.0,
    hatch: str = "",
) -> dict[str, Any]:
    """Create a graph in the running GUI and show it as a tab.

    ``graph_type`` is ``simple``, ``stack`` (panels share X), ``stack-line``
    (one panel, one band per curve), ``double-y`` (second Y axis on the
    right), ``x-twin`` (panels share Y) or ``grid`` (``rows`` x ``cols``
    panels). ``panels`` sets the panel count for stack, x-twin and
    stack-line. When ``source``/``x``/``y`` are given the series is drawn in
    every panel (set ``replicate=False`` to keep it in the first panel only).
    """
    return _live_call(
        "create_graph",
        open_graphs=bool(open),
        name=name,
        graph_type=graph_type,
        source=source,
        x=x,
        y=y,
        style=style,
        legend=legend,
        title=title,
        panels=panels,
        rows=rows,
        cols=cols,
        y_axis=y_axis,
        yerr=yerr,
        xerr=xerr,
        z=z,
        cmap=cmap,
        replicate=replicate,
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


def live_add_plot(
    graph: str,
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
    show_points: bool | None = None,
    show_n: bool | None = None,
    show_outliers: bool | None = None,
    whisker: float | None = None,
    missing_groups: str | None = None,
    stats_test: str | None = None,
    significance: bool | None = None,
    show_stats_table: bool | None = None,
    box_opacity: float | None = None,
    palette: str | None = None,
    interpolation: str | None = None,
    origin: str | None = None,
    equal_aspect: bool | None = None,
    show_colorbar: bool | None = None,
    mask_hatch: bool | None = None,
    fit_surface: bool | None = None,
    fit_model: str | None = None,
    show_ci: bool | None = None,
    residual_colors: bool | None = None,
    surface_opacity: float | None = None,
) -> dict[str, Any]:
    """Add one series to a panel of an existing graph in the running GUI.

    ``panel`` is 1-based; panels that do not exist yet are created, so a stack
    or grid can be filled panel by panel. ``y_axis="right"`` puts the series
    on the secondary axis of a double-Y graph. With ``replace`` the panel's
    current series are removed first. v0.2.0 options cover grouped box/violin
    plots (``style="box"`` / ``"violin"``, ``group``), matrix heatmaps
    (``z`` = matrix value variable, ``style="heatmap"``) and 3-D surface fits
    (``fit_surface=True``, ``fit_model="Gaussian + plane"``).
    """
    extras: dict[str, Any] = {}
    for key, value in (
        ("group", group or None),
        ("show_points", show_points),
        ("show_n", show_n),
        ("show_outliers", show_outliers),
        ("whisker", whisker),
        ("missing_groups", missing_groups),
        ("stats_test", stats_test),
        ("significance", significance),
        ("show_stats_table", show_stats_table),
        ("box_opacity", box_opacity),
        ("palette", palette),
        ("interpolation", interpolation),
        ("origin", origin),
        ("equal_aspect", equal_aspect),
        ("show_colorbar", show_colorbar),
        ("mask_hatch", mask_hatch),
        ("fit_surface", fit_surface),
        ("fit_model", fit_model),
        ("show_ci", show_ci),
        ("residual_colors", residual_colors),
        ("surface_opacity", surface_opacity),
    ):
        if value is not None:
            extras[key] = value
    return _live_call(
        "add_plot",
        graph_name=graph,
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
        symbol_size=symbol_size,
        fill=fill,
        fill_opacity=fill_opacity,
        hidden=hidden,
        bar_width=bar_width,
        bar_offset=bar_offset,
        edge_color=edge_color,
        edge_width=edge_width,
        hatch=hatch,
        **extras,
    )


def live_set_graph_type(
    graph: str,
    graph_type: str,
    panels: int | None = None,
    rows: int | None = None,
    cols: int | None = None,
) -> dict[str, Any]:
    """Switch a graph's template (and optionally its panel count)."""
    return _live_call(
        "set_graph_type",
        graph_name=graph,
        graph_type=graph_type,
        panels=panels,
        rows=rows,
        cols=cols,
    )


def live_add_data(
    book: str = "Book",
    sheet: str = "Sheet1",
    columns: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a worksheet in the live project and fill it with columns.

    Each column is a dict: ``{"name": "X", "type": "X", "values": [0, 1, 2]}``
    or ``{"name": "Y", "type": "Y", "generate": {"kind": "sin", "count": 50}}``.
    Generator kinds: ``linspace`` (start, stop, count), ``arange`` (start, stop,
    step), ``sin``/``cos`` (count, amp, freq, phase), ``random`` (count, seed,
    scale), ``ramp`` (count).
    """
    if not columns:
        raise ValueError("columns must not be empty")
    return _live_call("add_data", book=book, sheet=sheet, columns=columns)


def live_set_property(
    graph: str,
    key: str,
    value: Any,
    panel: int = 1,
) -> dict[str, Any]:
    """Set a graph or panel property in the running GUI.

    Graph properties: ``title``, ``panel_gap_x``, ``panel_gap_y``,
    ``y_delta``, ``stack_offset``, ``layout_rows``, ``layout_cols``,
    ``plot_theme``, ``journal_preset``, ``title_font_size``, ``title_color``.
    Panel properties: ``x_label``, ``y_label``, ``y2_label``, ``z_label``,
    ``x_scale``, ``y_scale``, ``x_min``, ``x_max``, ``y_min``, ``y_max``,
    ``show_legend``, ``show_y_axis``, ``y_mode`` (``absolute`` or
    ``normalized``), ``minor_ticks``, ``tick_direction``,
    ``label_font_size``, ``label_font_family``, ``label_color``.
    """
    if isinstance(value, str) and key in (
        "x_tick_labels",
        "y_tick_labels",
        "x_tick_positions",
        "y_tick_positions",
        "legend_order",
    ):
        stripped = value.strip()
        if stripped.startswith("["):
            with contextlib.suppress(ValueError):
                value = json.loads(stripped)
        elif key in ("x_tick_labels", "y_tick_labels", "legend_order"):
            value = [part.strip() for part in stripped.split(",") if part.strip()]
        else:
            with contextlib.suppress(ValueError):
                value = [float(part) for part in stripped.split(",") if part]
    return _live_call(
        "set_property", graph_name=graph, key=key, value=value, panel=panel
    )


def live_delete_graph(graph: str) -> dict[str, Any]:
    """Remove a graph from the live project (undoable in the GUI)."""
    return _live_call("delete_graph", graph_name=graph)


def live_save(path: str = "") -> dict[str, Any]:
    """Save the live project. Without a path the current file is reused."""
    if path:
        try:
            return _gui("save", path=path)
        except UnsupportedOp:
            pass
    from graphmatrix.core.ipc import request

    code = (
        "try:\n"
        "    from graphmatrix.core.ipc import current_window\n"
        "except Exception:\n"
        "    current_window = lambda: None\n"
        "from pathlib import Path\n"
        f"p = Path({path!r}) if {path!r} else None\n"
        "if p is None:\n"
        "    win = current_window()\n"
        "    p = getattr(win, '_path', None)\n"
        "if p is None:\n"
        "    raise RuntimeError('no path given and the project was never saved')\n"
        "api.save(str(p))\n"
        "try:\n"
        "    win = current_window()\n"
        "    if win is not None:\n"
        "        win._path = p\n"
        "        win._set_dirty(False)\n"
        "        win._update_title()\n"
        "except Exception:\n"
        "    pass\n"
        "print('SAVED ' + str(p))\n"
    )
    res = request("run", code=code)
    if not res.get("ok"):
        raise RuntimeError(str(res.get("error", "save failed")))
    return {"saved": res.get("stdout", "").strip().removeprefix("SAVED ")}


def live_export(
    graphs: str | list[str] | None = None,
    out_dir: str = ".",
    format: str = "pdf",
    dpi: int = 300,
    width_mm: float | None = None,
    height_mm: float | None = None,
    transparent: bool = False,
    match_screen: bool = True,
    white_background: bool = False,
) -> dict[str, Any]:
    """Export graphs of the live project (default: all) to a directory.

    ``graphs`` is a selection like ``"1,3-4"`` (1-based positions in the live
    project) or ``""`` for every graph. The export follows the theme of the
    running window and, with ``match_screen``, keeps the on-screen paper
    proportions of the graph, so the file looks like the preview. With
    ``white_background`` the figure is drawn on white paper with black ink
    (print-safe) whatever the window's theme is. Pass ``width_mm``/``height_mm``
    to override the graph's paper size explicitly.
    """
    names = None
    if isinstance(graphs, (list, tuple)):
        names = [str(n).strip() for n in graphs if str(n).strip()]
    elif graphs:
        names = [n.strip() for n in str(graphs).split(",") if n.strip()]
    payload = {
        "graphs": names,
        "out_dir": out_dir,
        "format": format,
        "dpi": dpi,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "transparent": transparent,
        "match_screen": bool(match_screen),
        "white_background": bool(white_background),
    }
    try:
        return _gui("export", **payload)
    except UnsupportedOp:
        return _live_call(
            "export_graphs",
            graphs=names,
            out_dir=out_dir,
            format=format,
            dpi=dpi,
            width_mm=width_mm,
            height_mm=height_mm,
            transparent=transparent,
            white_background=bool(white_background),
        )


def live_run(code: str, open_graphs: bool = False) -> dict[str, Any]:
    """Execute Python against the live GUI's project (instant, undoable).

    With ``open_graphs`` true, graphs created by the executed code are opened
    as tabs in the GUI right away.
    """
    from graphmatrix.core.ipc import request

    return request("run", code=code, open_graphs=open_graphs)


def live_digitize(
    image_path: str,
    x_anchors: Any,
    y_anchors: Any,
    *,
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
    """Digitize a curve from an image into the live GUI project (undoable).

    Same arguments as :func:`digitize` minus ``project_id``
    (``x_anchors``/``y_anchors`` are ``[[pixel, value], [pixel, value]]``,
    rows grow downward; ``color`` is an RGB list or ``'#rrggbb'``).
    With ``graph`` set, the ``'Digitized'`` curve is also plotted on that
    graph's ``panel`` and the graph is opened, for an overlay check.
    """
    return _live_call(
        "digitize_into_project",
        open_graphs=bool(graph),
        image_path=image_path,
        x_anchors=x_anchors,
        y_anchors=y_anchors,
        threshold=threshold,
        invert=invert,
        color=color,
        tolerance=tolerance,
        x_start=x_start,
        x_end=x_end,
        aggregate=aggregate,
        x_scale=x_scale,
        y_scale=y_scale,
        book=book,
        sheet=sheet,
        curve_name=curve_name,
        graph=graph,
        panel=panel,
    )


def live_open(path: str, force: bool = False) -> dict[str, Any]:
    """Open a project file in the running GUI window.

    Raises when the window refuses the open (missing/invalid file, unsaved
    changes without ``force``) instead of returning an ``{"ok": false}`` dict
    as if it had succeeded.
    """
    return _gui("open", path=path, force=force)


def live_screenshot(path: str) -> dict[str, Any]:
    """Capture a screenshot of the running GUI window to ``path``."""
    from graphmatrix.core.ipc import request

    return request("screenshot", path=path)


def live_ui(
    action: str = "state", params: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Inspect or drive the running Rust GPUI window (buttons, keys, forms).

    Actions:
    - ``state``: returns workspace, modal, menus, selection, status, project
      summary and the list of known ``act`` names.
    - ``act``: invoke an app action such as ``"new_graph"``, ``"add_sheet"``,
      ``"add_sample_data"``, ``"toggle_legend"``, ``"workspace:worksheet"``,
      ``"menu:graph"``. Params: ``{"name": ...}``.
    - ``click``: click a UI action id (e.g. ``"ws.add_sheet"``,
      ``"fig.field:title"``, ``"prefs.toggle:2"``, ``"modal.submit"``).
      Params: ``{"id": ...}``.
    - ``key`` / ``key_up``: synthesize a key press. Params: ``{"key":
      "left"|"enter"|"escape"|"tab"|"space"|"delete"|"a"...}``, optional
      ``mods`` like ``"ctrl+shift"``, optional ``char`` or ``text: true``.
    - ``workspace``: switch workspace; params ``{"name": "worksheet"}``.
    - ``select_sheet`` / ``select_graph``: ``{"index": 0}``.
    - ``select_cell``: ``{"row": 1, "col": 0}``.
    - ``set_form_field``: set a form/preferences field by index (params
      ``index``, ``value``); ``submit_modal``, ``close_modal``.
    - ``set_toggle``: toggle a preferences switch by index (params ``index``,
      ``on``).
    - ``submit_text``: put ``value`` into the active modal/editor and submit.
    """
    payload = dict(params or {})
    res = _gui("ui", action=action, **payload)
    return res.get("result", {})


def live_list_shortcuts(query: str = "") -> dict[str, Any]:
    """List the live window's keybindings, optionally filtered by ``query``.

    Requires a running GraphMatrix window; there is no standalone fallback.
    Each editable entry has ``action_id``, ``label``, ``menu``, current
    ``shortcuts``, ``defaults`` and ``customized``. Worksheet-only shortcuts
    are returned separately under ``fixed`` and cannot be rebound.
    """
    data = _gui("shortcuts")
    text = query.strip().lower()
    if not text:
        return data

    def matches(entry: dict[str, Any]) -> bool:
        haystack = " ".join(
            [
                str(entry.get("action_id", "")),
                str(entry.get("label", "")),
                str(entry.get("menu", "")),
                *[str(item) for item in entry.get("shortcuts", [])],
            ]
        ).lower()
        return text in haystack

    return {
        "shortcuts": [entry for entry in data["shortcuts"] if matches(entry)],
        "fixed": [entry for entry in data["fixed"] if matches(entry)],
    }


def live_set_shortcut(action_id: str, shortcut: str) -> dict[str, Any]:
    """Rebind a menu/toolbar action in the running GUI.

    ``action_id`` comes from :func:`live_list_shortcuts` (e.g.
    ``export.graph``); ``shortcut`` is a portable combo like ``Ctrl+Alt+E``
    (empty string clears the binding). Conflicts with another action are
    refused. Requires a running GraphMatrix window; the change applies
    immediately there and is saved for the next launch.
    """
    return _gui("set_shortcut", action_id=action_id, shortcut=shortcut)


def live_reset_shortcut(action_id: str = "") -> dict[str, Any]:
    """Restore one action's default shortcut, or all bindings if omitted.

    Requires a running GraphMatrix window.
    """
    return _gui("reset_shortcut", action_id=action_id)


def live_set_panel_grid(
    graph: str,
    panel: int = 1,
    row: int | None = None,
    col: int | None = None,
    row_span: int = 1,
    col_span: int = 1,
    spots: list[int] | None = None,
    convert: bool = False,
) -> dict[str, Any]:
    """Place a panel using 1-based row/col/span or row-major spot numbers.

    Examples on a 3x3 grid: ``spots=[1,2,4,5]`` -> 2x2 at row 1 col 1;
    ``spots=[3,6]`` -> 2x1 at row 1 col 3.  Non-rectangular spot sets error.
    """
    return _live_call(
        "set_panel_grid",
        graph_name=graph,
        panel=panel,
        row=row,
        col=col,
        row_span=row_span,
        col_span=col_span,
        spots=spots,
        convert=convert,
    )


def live_convert_to_grid(graph: str) -> dict[str, Any]:
    """Convert stack/x-twin panels to pinned positions on a grid."""
    return _live_call("convert_to_grid", graph_name=graph)


def live_trim_grid(graph: str) -> dict[str, Any]:
    """Trim empty outer rows/columns from a grid graph."""
    return _live_call("trim_empty_grid", graph_name=graph)


def live_set_axis_ticks(
    graph: str,
    axis: str = "x",
    positions: list[float] | None = None,
    labels: list[str] | None = None,
    panel: int = 1,
) -> dict[str, Any]:
    """Set custom categorical tick positions/labels on a panel axis."""
    return _live_call(
        "set_axis_ticks",
        graph_name=graph,
        axis=axis,
        positions=positions,
        labels=labels,
        panel=panel,
    )


def live_add_annotation(
    graph: str,
    text: str,
    panel: int = 0,
    x: float = 0.05,
    y: float = 0.95,
    color: str = "#000000",
    size: float = 11.0,
    bold: bool = False,
    leader: bool = False,
    leader_x: float | None = None,
    leader_y: float | None = None,
    background: str = "",
    wrap: bool = True,
    align: str = "left",
    replace: bool = False,
    index: int | None = None,
) -> dict[str, Any]:
    """Add a (multi-line, optionally boxed) annotation on a panel."""
    kwargs: dict[str, Any] = {
        "graph_name": graph,
        "text": text,
        "panel": panel,
        "x": x,
        "y": y,
        "color": color,
        "size": size,
        "bold": bold,
        "leader": leader,
        "leader_x": leader_x,
        "leader_y": leader_y,
        "background": background,
        "wrap": wrap,
        "align": align,
    }
    if index is not None:
        kwargs["index"] = index
    if replace:
        kwargs["replace"] = True
    res = _live_api("add_annotation", **kwargs)
    # The API returns an Annotation object converted by _live_api; also report
    # the stored index so callers can update/remove it later in one step.
    try:
        notes = _live_api("list_annotations", graph_name=graph)
        if isinstance(notes, list):
            res = dict(res) if isinstance(res, dict) else {"annotation": res}
            res["index"] = max(0, len(notes) - 1)
            res["count"] = len(notes)
    except Exception:  # noqa: BLE001, S110 - optional metadata only
        pass
    return res


def live_list_annotations(graph: str) -> dict[str, Any]:
    """List all annotations on a graph in draw order."""
    return {"annotations": _live_api("list_annotations", graph_name=graph)}


def live_update_annotation(
    graph: str,
    index: int,
    text: str | None = None,
    panel: int | None = None,
    x: float | None = None,
    y: float | None = None,
    color: str | None = None,
    size: float | None = None,
    bold: bool | None = None,
    leader: bool | None = None,
    leader_x: float | None = None,
    leader_y: float | None = None,
    background: str | None = None,
    wrap: bool | None = None,
    align: str | None = None,
) -> dict[str, Any]:
    """Update fields of annotation ``index`` (text/panel/x/y/color/...)."""
    fields: dict[str, Any] = {}
    for key, value in (
        ("text", text),
        ("panel", panel),
        ("x", x),
        ("y", y),
        ("color", color),
        ("size", size),
        ("bold", bold),
        ("leader", leader),
        ("leader_x", leader_x),
        ("leader_y", leader_y),
        ("background", background),
        ("wrap", wrap),
        ("align", align),
    ):
        if value is not None:
            fields[key] = value
    res = _live_api("update_annotation", graph_name=graph, index=index, **fields)
    return res if isinstance(res, dict) else {"annotation": res}


def live_remove_annotation(graph: str, index: int) -> dict[str, Any]:
    """Remove annotation ``index`` from a graph."""
    return _live_api("remove_annotation", graph_name=graph, index=index)


def live_add_reference_line(
    graph: str,
    orientation: str = "h",
    position: float = 0.0,
    label: str = "",
    color: str = "#888888",
    width: float = 1.5,
    line_style: str = "dash",
    panel: int = 1,
) -> dict[str, Any]:
    """Add a styled horizontal (h) or vertical (v) reference line."""
    return _live_api(
        "add_reference_line",
        graph_name=graph,
        orientation=orientation,
        position=position,
        label=label,
        color=color,
        width=width,
        line_style=line_style,
        panel=panel,
    )


def live_update_reference_line(
    graph: str,
    index: int,
    panel: int = 1,
    position: float | None = None,
    label: str | None = None,
    orientation: str | None = None,
    color: str | None = None,
    width: float | None = None,
    line_style: str | None = None,
) -> dict[str, Any]:
    """Update a reference line's position/label/orientation/style."""
    fields: dict[str, Any] = {}
    for key, value in (
        ("position", position),
        ("label", label),
        ("orientation", orientation),
        ("color", color),
        ("width", width),
        ("line_style", line_style),
    ):
        if value is not None:
            fields[key] = value
    res = _live_api(
        "update_reference_line",
        graph_name=graph,
        index=index,
        panel=panel,
        **fields,
    )
    return res if isinstance(res, dict) else {"reference_line": res}


def live_remove_reference_line(
    graph: str, index: int, panel: int = 1
) -> dict[str, Any]:
    """Remove reference line ``index`` from a panel."""
    return _live_api(
        "remove_reference_line", graph_name=graph, index=index, panel=panel
    )


def live_add_drawing(
    graph: str,
    kind: str = "rectangle",
    id: str | None = None,
    x1: float = 0.0,
    y1: float = 0.0,
    x2: float | None = None,
    y2: float | None = None,
    text: str = "",
    font_size: float = 12.0,
    color: str = "#4c8dff",
    fill: str | None = None,
    fill_opacity: float = 0.25,
    line_width: float = 1.5,
    visible: bool = True,
    locked: bool = False,
    panel: int = 0,
    hatch: str = "",
) -> dict[str, Any]:
    """Add a drawing shape (rectangle/ellipse/arrow/text/hline/vline/...)."""
    fields: dict[str, Any] = {
        "x1": x1,
        "y1": y1,
        "x2": x1 if x2 is None else x2,
        "y2": y1 if y2 is None else y2,
        "text": text,
        "font_size": font_size,
        "color": color,
        "fill": fill,
        "fill_opacity": fill_opacity,
        "line_width": line_width,
        "visible": visible,
        "locked": locked,
        "panel": panel,
        "hatch": hatch,
    }
    if id:
        fields["id"] = id
    res = _live_api("add_drawing", graph_name=graph, kind=kind, **fields)
    return res if isinstance(res, dict) else {"drawing": res}


def live_update_drawing(
    graph: str,
    shape_id: str,
    x1: float | None = None,
    y1: float | None = None,
    x2: float | None = None,
    y2: float | None = None,
    text: str | None = None,
    font_size: float | None = None,
    color: str | None = None,
    fill: str | None = None,
    fill_opacity: float | None = None,
    line_width: float | None = None,
    visible: bool | None = None,
    locked: bool | None = None,
    panel: int | None = None,
    hatch: str | None = None,
) -> dict[str, Any]:
    """Update a drawing shape by id."""
    fields: dict[str, Any] = {}
    for key, value in (
        ("x1", x1),
        ("y1", y1),
        ("x2", x2),
        ("y2", y2),
        ("text", text),
        ("font_size", font_size),
        ("color", color),
        ("fill", fill),
        ("fill_opacity", fill_opacity),
        ("line_width", line_width),
        ("visible", visible),
        ("locked", locked),
        ("panel", panel),
        ("hatch", hatch),
    ):
        if value is not None:
            fields[key] = value
    res = _live_api("update_drawing", graph_name=graph, shape_id=shape_id, **fields)
    return res if isinstance(res, dict) else {"drawing": res}


def live_remove_drawing(graph: str, shape_id: str) -> dict[str, Any]:
    """Remove a drawing shape by id."""
    res = _live_api("remove_drawing", graph_name=graph, shape_id=shape_id)
    return res if isinstance(res, dict) else {"removed": shape_id}


def live_list_drawings(graph: str) -> dict[str, Any]:
    """List drawing shapes on a graph."""
    return {"drawings": _live_api("list_drawings", graph_name=graph)}


def live_update_plot(
    graph: str,
    panel: int = 1,
    index: int = 0,
    legend: str | None = None,
    color: str | None = None,
    symbol: str | None = None,
    style: str | None = None,
    line_style: str | None = None,
    line_width: float | None = None,
    symbol_size: float | None = None,
    fill: bool | None = None,
    fill_opacity: float | None = None,
    hidden: bool | None = None,
    bar_width: float | None = None,
    bar_offset: float | None = None,
    edge_color: str | None = None,
    edge_width: float | None = None,
    hatch: str | None = None,
    group: str | None = None,
    show_points: bool | None = None,
    show_n: bool | None = None,
    show_outliers: bool | None = None,
    whisker: float | None = None,
    missing_groups: str | None = None,
    stats_test: str | None = None,
    significance: bool | None = None,
    show_stats_table: bool | None = None,
    box_opacity: float | None = None,
    palette: str | None = None,
    interpolation: str | None = None,
    origin: str | None = None,
    equal_aspect: bool | None = None,
    show_colorbar: bool | None = None,
    mask_hatch: bool | None = None,
    fit_surface: bool | None = None,
    fit_model: str | None = None,
    show_ci: bool | None = None,
    residual_colors: bool | None = None,
    surface_opacity: float | None = None,
) -> dict[str, Any]:
    """Update plot fields (symbol_size/fill/bar_width/edge_color/hatch/...)."""
    fields: dict[str, Any] = {}
    for key, value in (
        ("legend", legend),
        ("color", color),
        ("symbol", symbol),
        ("style", style),
        ("line_style", line_style),
        ("line_width", line_width),
        ("symbol_size", symbol_size),
        ("fill", fill),
        ("fill_opacity", fill_opacity),
        ("hidden", hidden),
        ("bar_width", bar_width),
        ("bar_offset", bar_offset),
        ("edge_color", edge_color),
        ("edge_width", edge_width),
        ("hatch", hatch),
        ("group", group),
        ("show_points", show_points),
        ("show_n", show_n),
        ("show_outliers", show_outliers),
        ("whisker", whisker),
        ("missing_groups", missing_groups),
        ("stats_test", stats_test),
        ("significance", significance),
        ("show_stats_table", show_stats_table),
        ("box_opacity", box_opacity),
        ("palette", palette),
        ("interpolation", interpolation),
        ("origin", origin),
        ("equal_aspect", equal_aspect),
        ("show_colorbar", show_colorbar),
        ("mask_hatch", mask_hatch),
        ("fit_surface", fit_surface),
        ("fit_model", fit_model),
        ("show_ci", show_ci),
        ("residual_colors", residual_colors),
        ("surface_opacity", surface_opacity),
    ):
        if value is not None:
            fields[key] = value
    res = _live_api(
        "update_plot",
        graph_name=graph,
        panel=panel,
        index=index,
        **fields,
    )
    return res if isinstance(res, dict) else {"plot": res}


def live_add_layer(graph: str, name: str | None = None) -> dict[str, Any]:
    """Add a panel/layer (auto-placed in the first free grid cell)."""
    res = _live_api("add_layer", graph_name=graph, name=name)
    return res if isinstance(res, dict) else {"layer": res}


# -- v0.2.0 live tools -------------------------------------------------------


def live_set_formula(
    sheet: str = "",
    column: str = "",
    expression: str = "",
    anchor_row: int | None = None,
    auto_recalculate: bool = True,
    missing_policy: str = "propagate",
) -> dict[str, Any]:
    """Set an auto-recalculating column formula (anchored at a row for A1 refs)."""
    return _live_api(
        "set_column_formula",
        source=sheet,
        column=column,
        expression=expression,
        anchor_row=anchor_row,
        auto_recalculate=auto_recalculate,
        missing_policy=missing_policy,
    )


def live_set_formula_options(
    sheet: str = "",
    column: str = "",
    auto_recalculate: bool | None = None,
    missing_policy: str | None = None,
) -> dict[str, Any]:
    """Toggle Auto-recalculate / missing-data policy for a formula column."""
    kwargs: dict[str, Any] = {}
    if auto_recalculate is not None:
        kwargs["auto_recalculate"] = auto_recalculate
    if missing_policy is not None:
        kwargs["missing_policy"] = missing_policy
    return _live_api("set_formula_options", source=sheet, column=column, **kwargs)


def live_revert_formula(sheet: str = "", column: str = "") -> dict[str, Any]:
    """Revert a cycle/error formula to its last valid expression."""
    return _live_api("revert_formula", source=sheet, column=column)


def live_set_date_column(
    sheet: str = "",
    column: str = "",
    timezone: str = "",
    date_format: str = "",
    date_locale: str = "",
) -> dict[str, Any]:
    """Set durable timezone/format metadata on a Date column."""
    return _live_api(
        "set_date_column",
        source=sheet,
        column=column,
        timezone=timezone,
        date_format=date_format,
        date_locale=date_locale,
    )


def live_set_date_axis(
    graph: str,
    panel: int = 1,
    timezone: str = "",
    date_format: str = "",
    date_locale: str = "",
    tick_locator: str = "auto",
    missing_date_policy: str = "skip_report",
) -> dict[str, Any]:
    """Configure date/time axis timezone, ticks and missing-date policy."""
    return _live_api(
        "set_date_axis",
        graph_name=graph,
        panel=max(0, int(panel) - 1),
        timezone=timezone,
        date_format=date_format,
        date_locale=date_locale,
        tick_locator=tick_locator,
        missing_date_policy=missing_date_policy,
    )


def live_import_netcdf(
    path: str,
    variable: str = "",
    x: str = "",
    y: str = "",
    time_index: int | None = None,
    missing_policy: str = "mask_nan",
    as_matrix: bool = True,
    preserve_metadata: bool = True,
    sheet: str = "",
    book: str = "",
) -> dict[str, Any]:
    """Import a NetCDF matrix/raster file into the live project (undoable)."""
    return _live_api(
        "import_netcdf",
        path=path,
        variable=variable or None,
        x=x or None,
        y=y or None,
        time_index=time_index,
        missing_policy=missing_policy,
        as_matrix=as_matrix,
        preserve_metadata=preserve_metadata,
        book=book or None,
        sheet=sheet or None,
    )


def live_select_range(
    graph: str = "",
    panel: int = 1,
    x_min: float | None = None,
    x_max: float | None = None,
    sheet: str = "",
    x: str = "",
    y: str = "",
    row_start: int | None = None,
    row_end: int | None = None,
) -> dict[str, Any]:
    """Select a shared range on a graph (by X range) or worksheet rows."""
    kwargs: dict[str, Any] = {
        "graph_name": graph or None,
        "panel": max(0, int(panel) - 1),
    }
    if sheet:
        kwargs["sheet"] = sheet
    if x:
        kwargs["x"] = x
    if y:
        kwargs["y"] = y
    if row_start is not None or row_end is not None:
        kwargs["row_start"] = row_start
        kwargs["row_end"] = row_end
    else:
        kwargs["x_min"] = x_min
        kwargs["x_max"] = x_max
    return _live_api("select_range", **kwargs)


def live_clear_selection() -> dict[str, Any]:
    """Clear the shared graph/worksheet range selection."""
    return _live_api("clear_selection")


def live_selection_action(
    action: str = "fit", apply: bool | None = None, mode: str = "both"
) -> dict[str, Any]:
    """Run fit/slope/stats/copy on the selected rows (fit/slope apply undoably)."""
    kwargs: dict[str, Any] = {"kind": action, "mode": mode}
    if apply is not None:
        kwargs["apply"] = apply
    return _live_api("selection_result", **kwargs)


def live_add_stat_plot(
    graph: str,
    source: str,
    x: str,
    y: str,
    group: str = "",
    style: str = "box",
    panel: int = 1,
    legend: str = "",
    show_points: bool | None = None,
    show_n: bool | None = None,
    show_outliers: bool | None = None,
    whisker: float | None = None,
    missing_groups: str | None = None,
    stats_test: str | None = None,
    significance: bool | None = None,
    show_stats_table: bool | None = None,
    box_opacity: float | None = None,
    palette: str | None = None,
) -> dict[str, Any]:
    """Add a grouped box/violin plot on a panel of a live graph."""
    return live_add_plot(
        graph=graph,
        source=source,
        x=x,
        y=y,
        style=style,
        legend=legend,
        panel=panel,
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
    )


def live_add_inset(
    graph: str,
    source_graph: str = "",
    linked_panel: int | None = 1,
    x_mm: float = 0.0,
    y_mm: float = 0.0,
    w_mm: float = 40.0,
    h_mm: float = 30.0,
    x_min: float | None = None,
    x_max: float | None = None,
    y_min: float | None = None,
    y_max: float | None = None,
    title: str = "",
    name: str = "",
    share_x: bool = True,
    share_y: bool = False,
    clip: bool = True,
    show_axes: bool = True,
) -> dict[str, Any]:
    """Add a linked inset axes view to a composed figure."""
    fields: dict[str, Any] = {
        "source_graph": source_graph,
        "x_mm": x_mm,
        "y_mm": y_mm,
        "w_mm": w_mm,
        "h_mm": h_mm,
        "x_min": x_min,
        "x_max": x_max,
        "y_min": y_min,
        "y_max": y_max,
        "title": title,
        "name": name,
        "share_x": share_x,
        "share_y": share_y,
        "clip": clip,
        "show_axes": show_axes,
    }
    if linked_panel is not None:
        fields["linked_panel"] = max(0, int(linked_panel) - 1)
    return _live_api("add_inset", graph_name=graph, **fields)


def live_update_inset(
    graph: str,
    inset: str,
    name: str | None = None,
    title: str | None = None,
    source_graph: str | None = None,
    source_panel: int | None = None,
    x_mm: float | None = None,
    y_mm: float | None = None,
    w_mm: float | None = None,
    h_mm: float | None = None,
    x_min: float | None = None,
    x_max: float | None = None,
    y_min: float | None = None,
    y_max: float | None = None,
    linked_panel: int | None = None,
    share_x: bool | None = None,
    share_y: bool | None = None,
    clip: bool | None = None,
    show_axes: bool | None = None,
    show_legend: bool | None = None,
) -> dict[str, Any]:
    """Update position/size/link/scale fields of an inset."""
    fields: dict[str, Any] = {}
    for key, value in (
        ("name", name),
        ("title", title),
        ("source_graph", source_graph),
        ("source_panel", source_panel),
        ("x_mm", x_mm),
        ("y_mm", y_mm),
        ("w_mm", w_mm),
        ("h_mm", h_mm),
        ("x_min", x_min),
        ("x_max", x_max),
        ("y_min", y_min),
        ("y_max", y_max),
        ("share_x", share_x),
        ("share_y", share_y),
        ("clip", clip),
        ("show_axes", show_axes),
        ("show_legend", show_legend),
    ):
        if value is not None:
            fields[key] = value
    if linked_panel is not None:
        fields["linked_panel"] = max(0, linked_panel - 1)
    return _live_api("update_inset", graph_name=graph, inset_id=inset, **fields)


def live_remove_inset(graph: str, inset: str) -> dict[str, Any]:
    """Remove an inset from a figure."""
    return _live_api("remove_inset", graph_name=graph, inset_id=inset)


def live_compose_figures(
    name: str,
    sources: list[str] | None = None,
    template: str = "l-inset",
    width_mm: float = 180.0,
    height_mm: float = 120.0,
    dpi: int = 300,
) -> dict[str, Any]:
    """Compose existing graphs into a multi-panel figure with optional inset."""
    return _live_api(
        "compose_figures",
        name=name,
        sources=sources or [],
        template=template,
        width_mm=width_mm,
        height_mm=height_mm,
        dpi=dpi,
    )


def live_list_recipes() -> dict[str, Any]:
    """List built-in and saved recipes in the live project."""
    return {"recipes": _live_api("list_recipes")}


def live_save_recipe(recipe: dict[str, Any], persist: bool = True) -> dict[str, Any]:
    """Save (or upsert) an ordered multi-step recipe in the project."""
    return _live_api("save_recipe", recipe=recipe, persist=persist)


def live_validate_recipe(recipe: dict[str, Any] | str) -> dict[str, Any]:
    """Validate a recipe against the live project's data before running."""
    return _live_api("validate_recipe", recipe=recipe)


def live_run_recipe(
    recipe: dict[str, Any] | str,
    apply: bool = False,
) -> dict[str, Any]:
    """Run a validated recipe (fit/peaks/stats/surface...) on the live project."""
    return _live_api("run_recipe", recipe=recipe, apply=apply)


def live_fit_surface(
    sheet: str,
    x: str,
    y: str,
    z: str,
    model: str = "Gaussian + plane",
) -> dict[str, Any]:
    """Fit a 3-D surface (Gaussian + plane) with uncertainty reporting."""
    return _live_api("fit_surface", source=sheet, x=x, y=y, z=z, model=model)


def live_memory_stats() -> dict[str, Any]:
    """Current GUI/sidecar RSS and cache counts for memory diagnostics."""
    try:
        return _gui("memory")
    except UnsupportedOp:
        return _live_call("memory_stats")


mcp = _make_mcp() if FastMCP is not None else None

if mcp is not None:
    mcp.tool(connect)
    mcp.tool(summary)
    mcp.tool(run)
    mcp.tool(digitize)
    mcp.tool(export)
    mcp.tool(export_project)
    mcp.tool(live_summary)
    mcp.tool(live_describe)
    mcp.tool(live_create_graph)
    mcp.tool(live_add_plot)
    mcp.tool(live_set_graph_type)
    mcp.tool(live_add_data)
    mcp.tool(live_set_property)
    mcp.tool(live_delete_graph)
    mcp.tool(live_save)
    mcp.tool(live_export)
    mcp.tool(live_run)
    mcp.tool(live_open)
    mcp.tool(live_digitize)
    mcp.tool(live_screenshot)
    mcp.tool(live_ui)
    mcp.tool(live_list_shortcuts)
    mcp.tool(live_set_shortcut)
    mcp.tool(live_reset_shortcut)
    mcp.tool(live_set_panel_grid)
    mcp.tool(live_convert_to_grid)
    mcp.tool(live_trim_grid)
    mcp.tool(live_set_axis_ticks)
    mcp.tool(live_add_annotation)
    mcp.tool(live_list_annotations)
    mcp.tool(live_update_annotation)
    mcp.tool(live_remove_annotation)
    mcp.tool(live_add_reference_line)
    mcp.tool(live_update_reference_line)
    mcp.tool(live_remove_reference_line)
    mcp.tool(live_add_drawing)
    mcp.tool(live_update_drawing)
    mcp.tool(live_remove_drawing)
    mcp.tool(live_list_drawings)
    mcp.tool(live_update_plot)
    mcp.tool(live_add_layer)
    mcp.tool(live_set_formula)
    mcp.tool(live_set_formula_options)
    mcp.tool(live_revert_formula)
    mcp.tool(live_set_date_column)
    mcp.tool(live_set_date_axis)
    mcp.tool(live_import_netcdf)
    mcp.tool(live_select_range)
    mcp.tool(live_clear_selection)
    mcp.tool(live_selection_action)
    mcp.tool(live_add_stat_plot)
    mcp.tool(live_add_inset)
    mcp.tool(live_update_inset)
    mcp.tool(live_remove_inset)
    mcp.tool(live_compose_figures)
    mcp.tool(live_list_recipes)
    mcp.tool(live_save_recipe)
    mcp.tool(live_validate_recipe)
    mcp.tool(live_run_recipe)
    mcp.tool(live_fit_surface)
    mcp.tool(live_memory_stats)


def build_parser() -> argparse.ArgumentParser:
    """Command-line options for the standalone MCP server entry point."""
    parser = argparse.ArgumentParser(
        prog="graphmatrix-mcp",
        description="Expose GraphMatrix projects to AI assistants over MCP.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "http", "streamable-http", "sse"),
        default="stdio",
        help="stdio for editor-launched clients (default); http/sse to listen on a port.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind address for http/sse transport (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="TCP port for http/sse transport (default: 8765).",
    )
    parser.add_argument(
        "--no-banner",
        action="store_true",
        help="Suppress the FastMCP startup banner (useful for log capture).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    from graphmatrix.log import configure

    configure()
    args = build_parser().parse_args(argv)
    if mcp is None:
        print(
            "fastmcp is not installed; run `pip install graphmatrix[mcp]`",
            file=sys.stderr,
        )
        return 1
    kwargs: dict[str, Any] = {}
    if args.transport != "stdio":
        kwargs = {"host": args.host, "port": args.port}
    if args.no_banner:
        kwargs["show_banner"] = False
    mcp.run(transport=args.transport, **kwargs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
