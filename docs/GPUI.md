# Native GPUI frontend

GraphMatrix's desktop application is the native Rust/GPUI binary
`graphmatrix-gpui`. It is the default and only shipped GUI. The scientific
engine remains Python and runs in a child process: the **frozen sidecar**
`graphmatrix.bridge` (`graphmatrix-bridge` in release bundles).

There is no Qt/PySide6 frontend and no Python `gpui-toolkit` host. Retired
implementation details live in
[`historical/qt-python-host.md`](historical/qt-python-host.md).

## Process model

```text
graphmatrix-gpui  ──stdin/stdout framed JSON RPC──►  graphmatrix.bridge sidecar
  gm-app shell, workspaces, dialogs, native export      runtime + handlers
  gm-ui tokens/widgets · gm-figure Scene2D/layout       graphmatrix.core
  gm-worksheet · gm-analysis · gm-console · gm-timeline  model, commands,
  gm-bridge DTOs, sidecar supervisor, JSON client        analysis, I/O, export
        ▲                                                      ▲
        │ snapshot/UI events                         same-user local socket
        └────────────────────────────────────────────── MCP live tools / agents
```

- **Startup:** `graphmatrix-gpui [project.rsproj]` starts the sidecar, performs
  `app.handshake`, then asks for `project.open`, `project.new`, or
  `snapshot.full` (with `--demo`). The UI applies returned snapshots and polls
  sidecar events.
- **Sidecar discovery:** `gm-bridge` checks `GRAPHMATRIX_BRIDGE` and
  executable-relative locations (same directory, `resources/`, `resources/bin/`,
  `bridge/`, macOS `../Resources/`, and `../lib/graphmatrix/`) for a bundled
  `graphmatrix-bridge` executable, then `GRAPHMATRIX_RESOURCE_DIR`. If none is
  present it spawns a Python interpreter (`GRAPHMATRIX_PYTHON`, then
  `python3`/`python`, source-tree `.venv`, and pyenv candidates that can import
  `numpy` and `matplotlib`) with `-m graphmatrix.bridge` and the checkout's
  `src/` on `PYTHONPATH`.
- **Protocol:** 4-byte little-endian length followed by UTF-8 JSON; decoded
  payloads are request/response objects with `id`, `method`, `params`, `ok`,
  `result`/`error`, and `code`. Maximum frame is 64 MiB. Protocol version is
  `PROTOCOL_VERSION = 1`; a handshake mismatch disconnects with a clear error.
  Only one writer exists per side. Sidecar logs go to **stderr**; stdout is a
  clean protocol channel. Synchronous requests time out after 15 seconds.
  Console execution is dispatched asynchronously so Stop/interrupt works while
  code is running.
- **Failure behavior:** a missing or crashed sidecar produces an explicit
  disconnected state. Project mutations are disabled until the sidecar is
  reconnected; the UI can request autosave recovery. Demo data is used only
  when `--demo` (or `GRAPHMATRIX_DEMO=1`) is requested explicitly; it is never
  substituted silently for a failed project open.
- **Mutation safety:** mutation requests carry the request id and can carry a
  `base_revision`; the sidecar rejects stale revisions with code `-32002`.
  Successful responses include the new project revision. Python
  `CommandStack` history is the project-history authority; Rust keeps only
  ephemeral view state and resynchronizes from sidecar snapshots.
- **Live API:** the sidecar publishes a same-user local endpoint and descriptor
  JSON (`ipc-<pid>.json`) when `GRAPHMATRIX_SIDECAR_IPC` is not `0`: a
  Unix-domain socket (`ipc-<pid>.sock`, mode `0600`) on POSIX and a
  token-protected `127.0.0.1` loopback TCP port on Windows. MCP live tools use
  this endpoint to read or mutate the open project through the GUI command
  stack and to send UI actions to the Rust window (`live_ui`).

## 0.2.0 workspace additions

- **Figure:** Range tool in the toolbar, drag-to-select range with a floating
  `Fit range / Slope / Stats / Copy / Clear` bar, selection range band and
  linked brushed points, Selection inspector (source, stable `source_row`,
  highlight rows, X/Y ranges, linked views, actions). Plot inspector sections
  for grouped box/violin statistics, matrix heatmap/color scale, composition
  and inset placement, date/time axes, and 3-D surface fit (fit/CI/residual
  colors/camera parity). Panel letter labels and nested inset rendering use
  the same DTO geometry as SVG export.
- **Worksheet:** formula bar state chip (Valid/Cycle/Error), cycle banner with
  `Edit formula` and `Revert to last valid`, Auto-recalculate toggle,
  Missing data policy, dependency/dependent/used-in/missing-value metadata,
  date column timezone/format fields, and a matrix sheet summary/inspector.
- **Analysis:** recipe library/sidebar, ordered step editor, validation
  checks, progress/percent + Cancel, result outputs (add columns / plot /
  annotate), batch queue over sheets, provenance note and reproduce command;
  `surface_fit` tool form.
- **Import dialog:** NetCDF variable/dimension mapping, time slice,
  `_FillValue`/missing policy, matrix vs long-table destination, metadata
  preview and Import as matrix action.
- **Live memory diagnostics:** sidecar RSS/cache counts exposed via
  `diagnostics.memory` and the live IPC `memory` op (MCP `live_memory_stats`).

## Build, run, and test

```bash
cargo build --release -p graphmatrix-gpui
./target/release/graphmatrix-gpui [project.rsproj]
# or through the Python launcher:
graphmatrix run [project.rsproj]
```

Development commands: `cargo run -p graphmatrix-gpui`,
`cargo test --workspace --exclude graphmatrix-gpui`,
`cargo fmt --all -- --check`,
`cargo clippy --workspace --all-targets -- -D warnings`.
Full environment setup and system libraries are in
[`development.md`](development.md).

### Binary flags

| Flag | Purpose |
| --- | --- |
| `PROJECT` (positional) | Open a `.rsproj` project; also retried by Reconnect. |
| `--workspace figure\|worksheet\|explorer\|analysis\|console\|timeline` / `-w` | Start in a workspace (screenshot/demo use). |
| `--theme light\|dark`, `--light`, `--dark` | Window chrome theme. |
| `--demo` / `GRAPHMATRIX_DEMO=1` | Explicit demo/screenshot mode using the embedded golden snapshot. Never used as a silent fallback. |
| `--smoke-test` | Headless smoke check: connect sidecar, handshake, open/new project, full snapshot round-trip; exits 0/1 with a status line. |
| `--collapsed` / `--no-inspector` | Collapse the Properties inspector rail. |
| `--menu file\|edit\|data\|graph\|analyze\|export\|view\|tools\|help`, `--menu-graph` | Open a menu for screenshot/bridge automation. |
| `--export` / `--export-dialog`, `--format N` | Open the export dialog with a format index. |
| `--tab N` | Select graph tab N. |
| `--no-readout`, `--zoom N`, `--pan X,Y`, `--page-zoom N`, `--page-pan X,Y` | View/readout overrides for screenshots and layout tests. |
| `--zen` | Start a figure in Maximize / Zen view (`F11` / `Ctrl+Shift+M` toggles it; `Esc` exits). |

`GRAPHMATRIX_NO_BRIDGE=1` disables the sidecar for UI development; mutations
are then unavailable and the window shows the disconnected state unless
`--demo` is also passed.

## Rust workspace layout

```text
crates/graphmatrix-gpui/  binary, flag parsing, startup/smoke bridge connection
crates/gm-app/            shell, menus, toolbars, workspaces, dialogs, actions,
                          preferences/recent/shortcuts stores, native export
crates/gm-ui/             Precision Instrument tokens, icons, widgets, UI zoom,
                          text outlines
crates/gm-figure/         deterministic layout, Scene2D marks, hit geometry,
                          M4 LOD sampling, 3D projection, SVG export
crates/gm-worksheet/      virtualized grid, formula bar, column inspector
crates/gm-analysis/       tool rail, schema-driven form, results table, preview
crates/gm-console/        scripts/macros, transcript, prompt, completions
crates/gm-timeline/       branching history tree, step details, versions
crates/gm-bridge/         serde DTOs, sidecar supervisor, framed JSON client,
                          embedded golden snapshot fixture
```

## Desktop shell and workspaces

The shell opens a 1440 × 900 window using the **Precision Instrument** design
tokens (graphite surfaces, photon-teal accent, amber attention, violet analysis,
paper-coloured figures). Light/dark chrome and UI zoom (50–200%) are
preferences.

- **Figure** — GPU Scene2D paper with tabs, inspectable layers/plots, direct
  selection/drag/resize of annotations/reference lines/axes, inline text edit,
  zoom/pan/fit, grid/readout toggles, legend and plot properties, graph type and
  plot style pickers, journal presets, drawings, linked brushing rings, and
  interactive 3D rotation/pan/zoom. Maximize / Zen view (`F11` /
  `Ctrl+Shift+M` / toolbar / View menu / command palette) hides chrome and grid,
  fits the paper to the window, and restores panels, zoom and pan on exit.
  Multi-panel layouts reserve label gutters only between tiles and auto-place
  legends, annotations and reference-line labels clear of data and secondary
  ticks; the SVG export uses the same layout.
- **Worksheet** — virtualized grid with inline editing, arrow/Tab/Enter
  navigation, range selection and clipboard (`Ctrl+C/X/V`, Delete), formula bar,
  sheet tabs, column metadata/formula/fill/type controls, row/column operations,
  and plot-selected-columns actions.
- **Explorer** — filterable project tree (workbooks, sheets, columns, graphs,
  scripts), object summary/metrics, quick actions (plot, rename, duplicate,
  delete), property inspector, and recent projects.
- **Analysis** — grouped tools: Descriptive statistics, Correlation &
  covariance, Histogram & distribution, Linear regression, Nonlinear least
  squares, Slope over range, Peak analysis, Peak deconvolution, Signal
  processing, Smoothing, t-test & ANOVA, Batch statistics. Results render
  metrics, a Scene2D curve preview, parameter/result tables, and actions to add
  curves as columns, plot them, annotate, or export the table.
- **Console** — script/macro list, runnable history, multi-line input,
  completions, variable namespace, output cards, run timing, Record Macro, Stop
  for interruptible execution, and script save/run actions.
- **Timeline** — branching command history with step details and named project
  versions (`Create version`, restore, delete, compare feedback).

Menus: **File** (New, Open, Save, Save As, Export figure, Preferences), **Edit**
(Undo, Redo, Cut/Copy/Paste, Rename, Delete), **Data** (New workbook/worksheet,
Import data, Export worksheet CSV, sample data, row/column operations),
**Graph**, **Analyze**, **Export** (figure, all graphs, CSV, Python script,
analysis bundle), **View** (workspaces, light/dark chrome, properties panel,
readout, plot/background grid, Welcome), **Tools** (digitize, live data, batch
import/analysis, record macro, command palette), **Help** (keyboard shortcuts,
documentation, About). The command palette (`Ctrl+K`, also `Ctrl+Shift+P`) runs
the actions in `actions::palette_items()`.

The in-app keyboard shortcuts dialog is a read-only reference. Supported
menu/toolbar shortcut overrides can be changed through the live MCP shortcut
tools (`live_list_shortcuts`, `live_set_shortcut`, `live_reset_shortcut`) and
are stored in `<config>/graphmatrix/shortcuts.json`.

## Figure rendering, export, and 3D

`gm-figure` computes deterministic layout geometry and Scene2D marks from the
current snapshot and view state. Series are decimated with pixel-column
min/max (M4) so narrow spikes survive zoomed-out views. Native figure export
generates an SVG from the same figure model and:

- writes SVG directly;
- rasterizes PNG/JPEG/TIFF with `resvg`/`tiny-skia` and the bundled Inter and
  JetBrains Mono fonts;
- converts PDF/EPS/PS with `rsvg-convert` (`GRAPHMATRIX_RSVG` or executable/
  resources/PATH lookup).

The Python core also has a matplotlib exporter used by the CLI, MCP, analysis
bundles, and bridge `export.*` methods. The two paths are intentionally
separate for now and still need shared parity fixtures; if a figure must match
the CLI/bundle rendering exactly, export through the Python core. PDF/EPS
export from the native UI fails with an actionable message when
`rsvg-convert` is unavailable.

3D scatter and 3D surface styles are rendered by Rust as **interactive
orthographic projections** into Scene2D: drag rotates, Shift/right-drag pans,
and the wheel zooms; the view (`azimuth`, `elevation`, `zoom`, `pan_x`, `pan_y`)
is stored in `Graph.layout["view3d"]`. The Python matplotlib exporter consumes
azimuth/elevation for 3D output. PyVista is not used by the native UI; the
optional `plot3d` extra remains a legacy core/headless dependency only.

## Python sidecar contract

`src/graphmatrix/bridge/runtime.py` owns `EditorState` (project, active
sheet/graph, selection, undo stack), snapshots, preferences, console/scripts,
analysis runs, timeline/versions, import/export, templates/journals, live
data, batch operations, digitization, and provenance. `handlers.py` advertises
method groups and validates required parameters and `base_revision`.

Snapshot top-level keys (also in `contracts/demo_snapshot.json`):
`revision`, `project`, `figure`, `worksheet`, `explorer`, `analysis`, `console`,
`timeline`, `export` (plus `figures` in the full Rust DTO). The golden snapshot
is regenerated from Python with
`python scripts/build_demo_snapshot.py` and checked by both test suites.

Python support modules under `src/graphmatrix/gpui/` (`layout.py`,
`geometry.py`, `chart_ux.py`, `design.py`, `document.py`) are pure Python and
shared through the bridge/layout adapter and contract tests. They are not a
runtime UI.

## Current limitations

- **Async bridge and snapshots:** 0.1.0 adds a cancellable sidecar scheduler
  (`analysis.run`, import/export, open/save, snapshots), progress events,
  timeouts/backpressure, and `snapshot.delta`. The Rust UI runs analysis,
  import, project open/save, and snapshot refresh asynchronously; quick edits
  still use revision-checked synchronous requests. Delta patching in Rust and
  more aggressive refresh coalescing remain incremental work.
- **Full JSON snapshots:** full snapshots still materialize worksheet rows and
  figures as JSON (64 MiB frame limit); `worksheet.rows` is the visible-block
  path and revisioned deltas exist for clients that opt in.
- **Export parity:** native Rust export and Python matplotlib export share the
  semantic fixture `contracts/export_parity.json` and documented roles in
  [EXPORT](EXPORT.md); typography/3D specifics differ intentionally. PDF/EPS
  from the native UI require `rsvg-convert`.
- **3D projection:** native 3D is an orthographic Scene2D projection, not a
  full GPU 3D camera; 3D surface fits and full camera parity remain roadmap
  items.
- **Live screenshots:** `live_screenshot` uses Hyprland (`hyprctl` + `grim`) on
  Linux and Win32 GDI capture on Windows; both briefly focus the window.
  Screenshots on other/non-Hyprland compositors are not implemented.
- **Workflow surfaces:** the native UI does not expose a plugin menu, live
  dynamic recipe-file picker, or continuous background live-file tailing yet.
  The Live data form reads the current file into the sheet and marks session
  state; advanced digitizer anchors/colour controls are available via
  API/MCP/headless tools.
- **Display/drag-and-drop:** file import uses the native file dialog; native
  drag-and-drop of files onto the window is not implemented. Clipboard
  integration is through the app's own copy/paste actions.
- **Packaging/signing:** installers are built for Linux/Windows/macOS; signing
  and notarization depend on credentials and are tracked in the release gates.
  See [`PACKAGING.md`](PACKAGING.md).
- **Data storage:** worksheet columns are NumPy-backed; Parquet uses PyArrow
  but columns are not memory-mapped Arrow arrays.
- **Session state:** linked brushing and live-feed status are view/session
  state, not persisted in `.rsproj`; project versions and timeline history are
  bounded by the core command stack rules.
