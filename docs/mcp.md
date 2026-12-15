# MCP server

GraphMatrix ships an MCP server for AI assistants. Install the optional extra:

```bash
pip install "graphmatrix[mcp]"
```

## Run modes

### Client-launched stdio

Point the MCP client at `graphmatrix-mcp`. The client starts and stops the server
process.

```json
{ "mcpServers": { "graphmatrix": { "command": "graphmatrix-mcp" } } }
```

### Port-based server

Run the server yourself when several clients should share one endpoint.

```bash
graphmatrix-mcp                                   # stdio
graphmatrix-mcp --transport http --port 8765     # HTTP
```

```json
{ "mcpServers": { "graphmatrix-live": { "url": "http://127.0.0.1:8765/mcp" } } }
```

## Standalone session tools

These tools work on a project loaded inside the MCP server process. They do not
need a running GUI.

| Tool | Purpose |
| --- | --- |
| `connect` | Open a project file or create an in-memory project and return its `project_id`. |
| `summary` | Return workbooks, sheets, columns, graphs, layout types, and versions. |
| `run` | Execute Python against the session project through `GraphMatrixAPI`. |
| `digitize` | Recover a curve from an image into the session project. |
| `export` | Export selected graphs from the session project. |

## Live bridge

A running GraphMatrix window listens on a local socket and publishes an endpoint
file in the state directory. Live tools use that bridge to edit the open project.
Changes appear immediately in the window and use the GUI command stack, so undo
works as usual.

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
| `live_save` / `live_export` | Save the project or export graphs using the current theme and proportions. |
| `live_digitize` | Digitize a curve into the open project, optionally plotting it on a graph. |
| `live_run` | Execute Python against the live project. |
| `live_open` | Open a project file in the running window. |
| `live_screenshot` | Capture the window to an image file. |
| `live_list_shortcuts` | List editable menu/toolbar actions and fixed worksheet shortcuts. |
| `live_set_shortcut` | Rebind one menu/toolbar action; conflicting bindings are refused. |
| `live_reset_shortcut` | Restore one action's default binding, or all bindings if omitted. |

Live project edits go through the GUI command stack and remain undoable. The live
bridge is part of the GraphMatrix process and needs no server configuration.

## Driving the open window

1. Call `live_describe` to find worksheets, columns, graphs, and supported graph
   types and plot styles.
2. Call `live_add_data` when the project needs data. Column generators include
   `linspace`, `arange`, `sin`, `cos`, `random`, and `ramp`.
3. Call `live_create_graph` to create a figure and open its tab.
4. Call `live_add_plot` for additional panels or series.
5. Call `live_set_property` for labels, scales, limits, or themes.
6. Use `live_export` or `live_save` to persist output.

Use `live_run` for workflows that the high-level tools do not cover.

## Keybinding tools

Keybinding tools are **live-only**. They require a running GraphMatrix window and
there is no standalone fallback that edits preference files offline.

1. Call `live_list_shortcuts` with an optional `query` to find an `action_id`.
   Example entries include `export.graph` and `tools.palette`.
2. Call `live_set_shortcut` with `action_id` and a portable shortcut string such
   as `"Ctrl+Alt+E"`. Pass an empty string to clear the binding. A conflict with
   another action returns an error and leaves both bindings unchanged.
3. Call `live_reset_shortcut` with an `action_id` to restore that action, or call
   it without an `action_id` to restore every default.

The change applies to the running window immediately and is saved to application
settings for the next launch. Worksheet-local shortcuts such as cell copy and
paste are listed under `fixed` and cannot be rebound through MCP.

## Digitizing through MCP

Both `digitize` (session project) and `live_digitize` (open window) accept:

- `image_path`
- `x_anchors` and `y_anchors` as `[[pixel, value], [pixel, value]]`
- `threshold` and `invert`, or `color` as an RGB list or `#rrggbb` with `tolerance`
- `x_start`, `x_end`, `aggregate`
- `x_scale` and `y_scale` as `linear` or `log`
- optional `graph` and `panel` for an overlay check

The same extraction is available through `api.digitize(...)`, a `digitize` recipe,
and a YAML pipeline step.

## Related files

- `src/graphmatrix/mcp_server.py`: tool definitions and registration.
- `src/graphmatrix/core/ipc.py`: live bridge operations.
- `.agents/skills/graphmatrix-mcp/SKILL.md`: agent workflow instructions.
- `examples/mcp_live_demo.py`: end-to-end live workflow.

See the [usage guide](USAGE.md#mcp-server) for session examples.
