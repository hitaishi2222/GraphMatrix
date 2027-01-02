# MCP server

GraphMatrix ships an MCP server for AI assistants. Install the optional extra:

```bash
pip install -e ".[mcp]"
```

The server has two families of tools: **standalone session tools** that work on
a project inside the MCP server process, and **live tools** that control a
running native GraphMatrix window through its Python sidecar's same-user local
IPC bridge.

## Run modes

### Client-launched stdio

Point the MCP client at `graphmatrix-mcp`. The client starts and stops the
server process.

```json
{ "mcpServers": { "graphmatrix": { "command": "graphmatrix-mcp" } } }
```

### Loopback HTTP/SSE

Run the server yourself when several clients should share one endpoint. The
default host is `127.0.0.1`.

```bash
graphmatrix-mcp                                   # stdio
graphmatrix-mcp --transport http --port 8765     # HTTP (127.0.0.1)
graphmatrix-mcp --transport sse --host 127.0.0.1 --port 8765
```

```json
{ "mcpServers": { "graphmatrix-live": { "url": "http://127.0.0.1:8765/mcp" } } }
```

The server has no built-in authentication or TLS. Keep HTTP/SSE bound to
loopback and do not expose it to other machines without your own access control.
`--no-banner` suppresses the FastMCP startup banner. See
[SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md).

## Standalone session tools

These tools work on a project loaded inside the MCP server process. They do not
need a running GUI.

| Tool | Purpose |
| --- | --- |
| `connect` | Open a project file or create an in-memory project and return its `project_id` (pass `include_summary=false` to omit the full project map). |
| `summary` | Return workbooks, sheets, columns, graphs, layout types, and versions. |
| `run` | Execute Python against the session project through `GraphMatrixAPI`. |
| `digitize` | Recover a curve from an image into the session project. |
| `export` | Export selected graphs from the session project (Python matplotlib exporter); selections accept names, positions, and ranges. |
| `export_project` | Export graphs from a saved project file in one call without creating a session. |

For a saved project where you already know the graph name, `export_project`
skips `connect` and the project summary entirely:

```json
{"path": "paper.rsproj", "graphs": "Signal", "out_dir": "out", "format": "svg"}
```

It returns `{"files": ["out/Signal.svg"]}`, the same shape as `export`.

`run` executes arbitrary Python in the server process with your user
privileges; only connect/run trusted projects and code.

## Live bridge

A running native GraphMatrix window's Python sidecar publishes a same-user local
endpoint and descriptor JSON (`ipc-<pid>.json`): a Unix-domain socket
(`ipc-<pid>.sock`, mode `0600`) on POSIX, and a `127.0.0.1` loopback TCP port on
Windows; the endpoint file also contains the per-process token that Windows
clients must send. `GRAPHMATRIX_SIDECAR_IPC=0` disables it. Live tools read the
endpoint, send operations to the sidecar, and receive snapshot events that the
Rust window applies. Project edits use the GUI command stack, so changes appear immediately
and are undoable.

| Tool | Purpose |
| --- | --- |
| `live_summary` | Map of the open project. |
| `live_describe` | Detailed map of worksheets, plottable pairs, graphs, panels, series, and supported styles. |
| `live_add_data` | Create a worksheet with literal columns or generated data. |
| `live_create_graph` | Create a graph of any template and open it as a tab. |
| `live_add_plot` | Add a series to a panel, optionally replacing the panel first; supports a secondary Y axis. |
| `live_set_graph_type` | Switch a graph template or resize its panel grid. |
| `live_set_property` | Set graph and panel properties such as labels, scales, limits, legend, and themes. |
| `live_delete_graph` | Remove a graph. |
| `live_save` / `live_export` | Save the project or export graphs using the Python core exporter. |
| `live_digitize` | Digitize a curve into the open project, optionally plotting it on a graph. |
| `live_run` | Execute Python against the live project. |
| `live_open` | Open a project file in the running window. |
| `live_screenshot` | Capture the window (Hyprland via `hyprctl` + `grim` on Linux, Win32 GDI on Windows; briefly focuses the window). |
| `live_ui` | Inspect or drive the native window: state, app actions, UI action ids, synthetic keys, workspace/sheet/graph/cell selection, forms, toggles, modals. |
| `live_list_shortcuts` | List editable menu/toolbar actions and fixed worksheet shortcuts. |
| `live_set_shortcut` | Rebind one menu/toolbar action; conflicting bindings are refused. |
| `live_reset_shortcut` | Restore one action's default binding, or all bindings if omitted. |

Live project edits go through the Python `CommandStack` and remain undoable.
The live bridge is part of the sidecar process and needs no MCP server
configuration in the app.

## Driving the open window

1. Call `live_describe` to find worksheets, columns, graphs, and supported graph
   types and plot styles.
2. Call `live_add_data` when the project needs data. Column generators include
   `linspace`, `arange`, `sin`, `cos`, `random`, and `ramp`.
3. Call `live_create_graph` to create a figure and open its tab.
4. Call `live_add_plot` for additional panels or series (`replace: true` clears
   a replicated series; `panel` is 1-based).
5. Call `live_set_property` for labels, scales, limits, or themes.
6. Use `live_export` or `live_save` to persist output.
7. Use `live_ui` for UI-only actions or inspection (for example `action="state"`
   or an app action/action id from the listed `act` names).

Use `live_run` for workflows that the high-level tools do not cover.

## 0.2.0 live tools

- **Formulas:** `live_set_formula(sheet, column, expression, anchor_row=None,
  auto_recalculate=True, missing_policy="propagate")`,
  `live_set_formula_options`, `live_revert_formula`.
- **Dates:** `live_set_date_column(sheet, column, timezone, date_format,
  date_locale)`, `live_set_date_axis(graph, panel, timezone, date_format,
  date_locale, tick_locator, missing_date_policy)`.
- **Matrix/NetCDF:** `live_import_netcdf(path, variable, x, y, time_index,
  missing_policy, as_matrix, preserve_metadata, sheet, book)`.
- **Range selection:** `live_select_range(graph, panel, x_min, x_max, sheet, x,
  y, row_start, row_end)`, `live_clear_selection`, `live_selection_action(
  action="fit"|"slope"|"stats"|"copy", apply=None, mode="both")`.
- **Grouped plots:** `live_add_stat_plot(graph, source, x, y, group, style,
  panel, legend, ...options)`; `live_add_plot`/`live_update_plot` also accept
  `group`, `show_points`, `show_n`, `show_outliers`, `whisker`,
  `missing_groups`, `stats_test`, `significance`, `show_stats_table`,
  `box_opacity`, `palette`.
- **Composition:** `live_add_inset`, `live_update_inset`, `live_remove_inset`,
  `live_compose_figures(name, sources, template, width_mm, height_mm, dpi)`.
- **Recipes:** `live_list_recipes`, `live_save_recipe`, `live_validate_recipe`,
  `live_run_recipe(recipe, apply=False)`.
- **3-D fit and diagnostics:** `live_fit_surface(sheet, x, y, z, model)`,
  `live_memory_stats()`.

## Keybinding tools

Keybinding tools are **live-only**. They require a running GraphMatrix window
and there is no standalone fallback that edits preference files offline.

1. Call `live_list_shortcuts` with an optional `query` to find an `action_id`.
   Editable entries include save/open/undo/redo, command palette, preferences,
   and export figure.
2. Call `live_set_shortcut` with `action_id` and a portable shortcut string such
   as `"Ctrl+Alt+E"`. Pass an empty string to clear the binding (save/open/redo
   defaults remain usable where fixed). A conflict with another action returns
   an error and leaves both bindings unchanged.
3. Call `live_reset_shortcut` with an `action_id` to restore that action, or call
   it without an `action_id` to restore every default.

The change applies to the running window immediately and is saved to
`shortcuts.json` in the config directory for the next launch. Worksheet-local
shortcuts such as cell navigation, delete, and workspace switching are listed
under `fixed` and cannot be rebound through MCP. The in-app shortcuts dialog is
read-only.

## Digitizing through MCP

Both `digitize` (session project) and `live_digitize` (open window) accept:

- `image_path`
- `x_anchors` and `y_anchors` as `[[pixel, value], [pixel, value]]` (rows grow
  downward)
- `threshold` and `invert`, or `color` as an RGB list or `#rrggbb` with
  `tolerance`
- `x_start`, `x_end`, `aggregate`
- `x_scale` and `y_scale` as `linear` or `log`
- optional `graph` and `panel` for an overlay check

The same extraction is available through `api.digitize(...)`, a `digitize`
recipe, and a YAML pipeline step. Examples and a headless workflow live in
[USAGE](USAGE.md#9-mcp-server-and-live-window-control).

## Related files

- `src/graphmatrix/mcp_server.py`: tool definitions and registration.
- `src/graphmatrix/bridge/ipc_server.py`: sidecar live endpoint and UI action
  bridge.
- `src/graphmatrix/core/ipc.py`: endpoint discovery and client helpers.
- `.agents/skills/graphmatrix-mcp/SKILL.md`: agent workflow instructions.
- `examples/mcp_live_demo.py`: end-to-end live workflow example.
- [SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md): trust model for MCP, live IPC, and code execution.
