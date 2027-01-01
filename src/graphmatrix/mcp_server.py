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
) -> dict[str, Any]:
    """Add one series to a panel of an existing graph in the running GUI.

    ``panel`` is 1-based; panels that do not exist yet are created, so a stack
    or grid can be filled panel by panel. ``y_axis="right"`` puts the series
    on the secondary axis of a double-Y graph. With ``replace`` the panel's
    current series are removed first.
    """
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
    value: str,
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
    graphs: str | None = None,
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
    if graphs:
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
