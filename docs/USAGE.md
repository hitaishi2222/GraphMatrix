# Using GraphMatrix

This guide describes the native Rust/GPUI desktop application
(`graphmatrix-gpui`) and its Python scientific sidecar (`graphmatrix.bridge`).
For installation, see [Installation](installation.md) and
[Development](development.md). Qt/PySide6 and Python `gpui-toolkit` instructions
are historical only.

## Launch

```bash
graphmatrix                            # launch the native UI
graphmatrix run project.rsproj         # open a project through the CLI launcher
# or directly (accepts a project path):
./target/release/graphmatrix-gpui [project.rsproj]
```

The launcher searches `GRAPHMATRIX_GPUI`, `PATH`, `CARGO_TARGET_DIR`, and the
checkout's `target/release` / `target/debug`. At startup the Rust app starts the
Python sidecar, performs the protocol handshake, and either opens the requested
project, creates a new project, or shows a persistent disconnected banner if
the sidecar cannot be reached. Project mutations are disabled while
disconnected; use **Reconnect** or autosave recovery from the banner. `--demo`
(or `GRAPHMATRIX_DEMO=1`) opens the embedded demo snapshot explicitly for
screenshots or UI development and is not a project session.

The window has a menu bar (File, Edit, Data, Graph, Analyze, Export, View,
Tools, Help), a context toolbar, a left sidebar with six workspaces
(**Figure**, **Worksheet**, **Explorer**, **Analysis**, **Console**,
**Timeline**), a properties inspector where applicable, and a status bar that
reports the active object, selection, zoom, unsaved state, and sidecar
connection.

An empty project opens with a welcome page offering **Import Data…**, **Add
Sample Data**, **Add Graph**, **Open Project…**, **Command Palette…**, and a
recent-projects list.

## Workspaces and navigation

Switch workspaces from the sidebar, the **View** menu, `Ctrl+1`…`Ctrl+6`, or
the command palette. On macOS the platform modifier (Command) is used where
this guide says Ctrl.

- **Figure** — graph tabs, paper canvas, inspector/properties rail, plot style
  and graph type pickers, axes/ticks/legend/labels, annotations, reference
  lines, drawings, zoom/pan, 3D view controls, and export. **Maximize / Zen
  figure** (`F11`, `Ctrl+Shift+M`, the Zen toolbar button, the View menu, or
  the command palette) hides the sidebar, inspector, toolbars, canvas grid and
  paper-frame labels, scales the paper to the canvas, and restores the previous
  panels, zoom and pan when you leave with `Esc` or the exit control.
- **Worksheet** — grid, formula bar, sheet tabs, column inspector, row/column
  operations, and plot-selected-columns.
- **Explorer** — filterable project tree, object summary/metrics, quick
  actions, recent projects.
- **Analysis** — tool rail, form, results tables, preview curve, and
  add/plot/annotate/export actions.
- **Console** — scripts and macros, history, prompt, completions, output,
  variables, run timing, and Stop.
- **Timeline** — branching command history and named project versions.

## 1. Get data in

- **Data → Import data…** (the native file dialog) imports CSV/TSV/TXT/DAT,
  Excel (`.xlsx`/`.xlsm`), Parquet, HDF5/NetCDF when `h5py` is installed, and
  Origin projects (`.opj`, `.opju`, `.ogw`, `.ogg`, `.ogm`, and Unicode/window
  variants). The import preview shows columns and rows before import; the
  sidecar performs the import through the core importer.
- **Data → Sample data** adds generated sample values to the active sheet.
- **Tools → Batch import…** imports a comma/newline-separated list of CSV/TSV
  files.
- Origin import converts Origin worksheets, column labels/units/designations,
  and graph references into GraphMatrix workbooks and plottable graphs. It
  can also export `.opj`/`.opju` archives from the project model.
- Legacy `.xls` is rejected with a message to save as `.xlsx`. Empty, binary,
  and malformed files fail with a clear error instead of creating an empty
  sheet.

## 2. Edit the worksheet

- Select cells with click, Shift+click/arrows; type or press Enter/F2 to edit
  inline. Enter/Tab commits and Escape cancels. Arrow keys navigate; the grid
  auto-scrolls to keep the active cell visible.
- `Ctrl+C` / `Ctrl+X` / `Ctrl+V` copy, cut, and paste cell ranges as undoable
  steps; `Delete` clears the selection.
- The formula bar edits the active cell. Column inspector fields edit name,
  type/role (`X`, `Y`, `YErr`, `XErr`, `Z`, `Label`, `Group`, `Date`, `Text`,
  `Disregard`), units, comments, decimal places, and formula.
- Formulas reference columns by name and numpy functions, e.g. `sin(X1) + 2`,
  `Y1 * exp(-X1/3)`, `log(Y1)`. They run in a restricted AST environment; they
  are not arbitrary Python.
- **Fill column** generates a range with first/last values (inclusive) and step,
  optionally transformed by an expression of `x` (for example `x**2`, `sin(x)`,
  `x + Y1`). A fill is one undoable step.
- Row/column actions are in the **Data** menu, context menus, and toolbar:
  add row at end (`Ctrl+Alt+N`), add column at end (`Ctrl+Alt+C`), insert row
  above, insert row below, delete selected rows, delete selected columns,
  rename (`F2`), duplicate, delete. Only the add-at-end shortcuts are bound in
  the native key handler; the other operations use the menu/context menu/toolbar.
- **Plot selected columns** creates or extends a graph from the selected
  columns' roles. Linked brushing highlights matching figure points with rings
  and can select a worksheet row from a clicked point; brush state is view
  state only.

## 3. Graph it

- **Graph → Add graph** / welcome **Add Graph** creates a graph; **Graph →**
  the Graph menu and Figure toolbar provide **Add plot**, **Add layer**,
  **Annotate**, **H-line**, and **V-line**.
- The inspector/Properties panel edits plot style, line style
  (solid/dash/dot/dashdot/longdash), line width, colour, symbol/size, legend,
  Y axis (left/right), area fill/opacity, and graph/panel properties (title,
  axis labels, scales, limits, legend, Y-axis visibility, Y mode, minor ticks,
  tick direction, fonts/sizes/colours, graph type, layout rows/columns, panel
  gaps, Y delta, band pitch, plot theme, journal preset).
- **Plot styles:** line, scatter, line+symbol, bar, area, step, error bar,
  colour-mapped scatter, heatmap, contour, 3D scatter, and 3D surface. Z styles
  use the selected colour/Z column and colour map; scattered XYZ samples are
  gridded for heatmap/contour.
- **Graph layouts:** Simple (one panel), Stack (vertical panels sharing X;
  Y delta for waterfall offsets), Stacked line (one band per layer; band pitch;
  normalized/absolute Y modes), Double Y (right-hand secondary axis for plots
  marked Right), X-Twin (side-by-side sharing Y), and Grid (R×C panels with
  panel gaps).
- **Y mode:** per layer, *Absolute* draws raw values; *Normalized (0–1)* scales
  the layer's drawing to its own range without changing worksheet data. Log Y
  layers keep their log scale; flat series are handled without division by
  zero.
- **Native 3D:** 3D scatter and 3D surface are rendered by the Rust figure
  scene as interactive orthographic projections. Drag rotates, Shift/right-drag
  pans, and the wheel zooms; the view is saved with the graph (`view3d`) and
  used by exports. No PyVista scene or Qt canvas is used.
- **Annotations:** add text annotations, drag/resize/select them, edit inline
  with double-click or F2, nudge with arrows (Shift = 10 px), delete with
  Delete/Backspace. Text annotations use axes-fraction coordinates and appear in
  exports.
- **Reference lines:** horizontal/vertical lines with position, colour, width,
  dash style, and optional label; they belong to a layer, are undoable, and
  export with the figure. In tight multi-panel layouts legends, annotations
  and reference-line labels are auto-placed to stay clear of curves, panel
  edges and secondary axis ticks.
- **Drawings:** trend line, arrow, rectangle, ellipse, and text; data-anchored
  in `Graph.layout["drawings"]`, selectable and included in exports.
- **Zoom/pan:** Fit, zoom in/out (`Ctrl+0`, `Ctrl+=`, `Ctrl+-`), Space+drag pan,
  wheel zoom (optional preference). Exported figures honor view limits when
  preserve-zoom is enabled.
- **Journal presets:** Default, Nature single/double, Science single/double, APS
  single, IEEE single/double; set figure dimensions and typography and export on
  white paper.
- **Style templates:** save/apply a graph's visual style without changing data
  (`graphmatrix.core.templates`, `.gmtemplate`/JSON-compatible files).
- **Plot themes:** follow the app/core theme tables (Precision Instrument,
  publication/light/dark options supported by the core validation).

## 4. Analyze

The **Analysis** workspace groups tools on the left, shows the selected form in
the middle, and results/preview on the right. **Run analysis** sends the typed
request to the sidecar, which calls `graphmatrix.core.analysis`.

- **Descriptive statistics** — N, mean, standard deviation, quartiles, skew,
  kurtosis, confidence interval; multi-column/batch summaries.
- **Correlation & covariance** — Pearson/Spearman correlation and matrix.
- **Histogram & distribution** — configurable histogram.
- **Linear regression / Slope over range** — linear/polynomial fits with
  optional `x_min`/`x_max`; slope-between-range report with R² and Δy/Δx.
- **Nonlinear least squares** — lmfit models: Exponential Decay, Exponential
  Growth, Gaussian, Log-Normal, Lorentzian, Power Law, Pseudo-Voigt, Sigmoid,
  Sinusoid, Step; reports parameters ± standard errors, R², χ², AIC/BIC. Optional
  Y error column, initial parameters, and fit regions through the API.
- **Peak analysis** — prominence, distance, FWHM, optional per-peak area
  integration between prominence bases.
- **Peak deconvolution** — Gaussian or Lorentzian multi-peak fit with explicit
  or auto-detected centers and constant baseline.
- **Signal processing / Smoothing** — Savitzky-Golay, moving average, Butterworth
  low/high-pass filters, FFT spectrum, derivative, integrate, interpolate, and
  baseline correction (polynomial, linear, ALS, rolling ball, rubber band,
  median).
- **t-test & ANOVA** — independent, paired, one-sample t-tests and one-way
  ANOVA.
- **Batch statistics** — descriptive summary over every numeric column.

Result actions add curves back as worksheet columns (undoable), plot them on
the active graph, annotate the graph, or export the result table. Analysis
operations are recorded in the provenance log.

## 4b. Range selection, formulas, recipes, statistics, composition, matrix, dates and 3-D fit

- **Range selection:** choose the **Range** tool in the Figure toolbar and
  drag across a range on the plot (or select worksheet rows). The floating bar
  offers **Fit range**, **Slope**, **Stats**, **Copy**, **Clear**; the
  Selection inspector shows the source, stable `source_row` IDs, row/X/Y
  ranges and linked views. Fit/slope apply result columns and an annotation as
  one undoable step; linked graphs and the worksheet highlight the same rows.
- **Auto-recalculating formulas:** type `=A2*2` (anchor row 12 broadcasts A12
  relative to each row, `$A$12` pins row 12) in the formula bar or column
  inspector. Formula columns recalculate when inputs/rows/columns change;
  cycles show a Cycle chip, keep last valid values dimmed and offer **Revert to
  last valid**. Toggle **Auto-recalculate on edit** and **Missing data**
  (`NaN (propagate)` or `zero`) in Column properties.
- **Recipes:** open **Analysis → Reproducible recipes**, pick a built-in or
  saved recipe, edit ordered steps, click **Validate** then **Run**. Progress
  and **Cancel** are available; add outputs as columns, plot them, or annotate
  the active graph. Batch queue runs over all sheets. Provenance is persisted
  in the project and the reproduce command is shown.
- **Grouped statistical plots:** add a `box`/`violin`/`box + points` plot with
  Category (X), Value (Y), and optional Group by column. The inspector controls
  n labels, outliers, whiskers, missing groups, Welch t-test + Holm brackets,
  stats table, palette and fill opacity.
- **Composition and insets:** use graph compose (1×1/1×2/2×2/L + inset) or add
  an inset linked to a panel/range, then drag/resize in mm, set shared or
  independent scales, clip to bounds and save the template. Preview, SVG and
  matplotlib export use the same panel tree.
- **NetCDF/matrix import:** import `.nc`/`.nc4`; map X/Y/value variables, time
  slice, `_FillValue` and missing policy, choose matrix sheet or long table,
  and preview metadata before importing. Matrix sheets plot as heatmap,
  contour or 3-D surface with masked-cell counts, colorbar label/units and
  metadata round-trip.
- **Date/time axes:** set a column type to `Date`, edit timezone/display
  format/locale in Column properties, and configure axis timezone, tick
  locator and missing-date policy in the Date/time inspector. Missing dates
  are skipped and reported; range selection maps wall-clock to UTC epochs.
- **3-D surface fit:** run the `Surface fit` analysis tool on X/Y/Z columns,
  then enable Show fit surface, Show 95% CI band and Color by residual in the
  3-D surface inspector. **Verify parity** checks fixture 3D-04 across preview,
  native SVG and matplotlib export.

## 5. Digitize, live data, batch, macros

- **Tools → Digitize from image…**: enter an image path and the full-image
  X/Y bounds (X min/max, Y min/max); the sidecar digitizes the dark trace into
  data coordinates and the UI adds the `Digitized` curve to the active sheet and
  plots it for an overlay check. For anchor pixels, colour isolation,
  threshold/invert, X range, aggregation, or log axes use `api.digitize(...)`,
  MCP `digitize`/`live_digitize`, recipes, or a pipeline step.
- **Tools → Live data…**: enter a delimited source file, target sheet, rate, and
  batch row count. The sidecar reads the current file values into the target
  column and marks the feed running/session state; **Stop** clears it. Feeds are
  not serialized into `.rsproj`. Continuous background tailing is not yet
  implemented in the native sidecar; `graphmatrix.core.live.LiveFileSource`
  provides headless tailing.
- **Tools → Batch import…**: comma/newline-separated file list; imports each
  file and reports success/failure.
- **Tools → Batch analysis…**: comma-separated list of sheets plus a tool id;
  runs that analysis across each sheet and reports results/errors.
- **Tools → Record macro**, **Console → Save macro**, and **Run script** record
  and replay model commands. Scripts are stored under the user config directory
  (`~/.config/graphmatrix/scripts` on POSIX; see preferences/config section).

## 6. Undo, timeline, and versions

Every model change is a command on the Python `CommandStack`. `Ctrl+Z` /
`Ctrl+Shift+Z` / `Ctrl+Y` undo/redo. The **Timeline** workspace shows the
branching history tree: click a step to jump to it; making a new edit from an
earlier step creates a branch while the previous future remains available.

Named **project versions** (Timeline workspace) create, restore, compare, and
delete snapshots stored inside the project file. Unlike transient timeline
history, versions survive save/reopen and are included in project summaries.

## 7. Reproducibility and export

- **Provenance:** commands, imports, and analysis runs are recorded in plain
  language and shown in project history/methods output.
- **Export → Export Python script…** writes a runnable script rebuilding
  workbooks and graphs through the console API. A graph's custom paper size
  (width/height in mm) is used by the core/CLI/MCP exporter when no explicit
  export dimensions are supplied.
- **Export → Export analysis bundle…** writes a `project.py`/project manifest
  archive including `project.json` and a manifest (the core
  `export_analysis_bundle` API additionally writes CSV data, figures,
  `reproduce.py`, `methods.md`, and `provenance.json`).
- **Export → Export figure…** (or `Ctrl+E`) opens the native export dialog:
  PNG, PDF, SVG, EPS, TIFF, JPEG; width/height in mm, DPI, transparent/white
  print background, grid lines, preserve zoom, and match aspect. The native
  exporter writes SVG/PNG/JPEG/TIFF directly; PDF/EPS require `rsvg-convert`
  on `PATH` or `GRAPHMATRIX_RSVG`. Export all graphs writes to the configured
  export directory and reports failures per graph.
- **Export → Export worksheet CSV…** writes the active sheet through the
  sidecar.
- **CLI/MCP/pipeline export** uses the Python matplotlib exporter with the
  graph's theme, journal preset, annotations, and layout.

## 8. Console, scripts, and automation

**Console** exposes `api` (`GraphMatrixAPI`), `project`, `np`/`numpy`, `scipy`,
and `math`, plus model classes. Scripted changes use the same commands as the
UI, so they are undoable. Example:

```python
import numpy as np

api.add_workbook("Demo")
api.add_worksheet("Demo", "Sheet1")
x = np.linspace(0, 10, 300)
api.add_column("Demo/Sheet1", "X1", "X", data=x, units="s")
api.add_column("Demo/Sheet1", "Y1", "Y", data=3 * np.exp(-x / 2) + 0.1)
api.add_graph("Fit", "Demo/Sheet1", "X1", "Y1")
r = api.fit("Exponential Decay", "Demo/Sheet1", "X1", "Y1")
print(r.to_text())
api.save("demo.rsproj")
```

The sidecar runs Python console/script and MCP `run` code as your user with
full Python/filesystem/network access. Treat projects and scripts as trusted
code (see [SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md)).

## 9. MCP server and live window control

Install `pip install -e ".[mcp]"`. Client-launched stdio is recommended:

```bash
graphmatrix-mcp
graphmatrix-mcp --transport http --port 8765   # loopback by default
```

Client config:

```json
{ "mcpServers": { "graphmatrix": { "command": "graphmatrix-mcp" } } }
```

A running GraphMatrix window's sidecar publishes a same-user local endpoint and
its descriptor file (`~/.local/state/graphmatrix/ipc-<pid>.sock` / `.json` on
POSIX; a `127.0.0.1` loopback port described in `ipc-<pid>.json` on Windows).
Live tools act on the open project through the GUI command stack, so changes
appear immediately and are undoable. `live_ui` can inspect/drive UI action ids
for automation and tests. Start with `live_describe`, use `live_add_data`,
`live_create_graph`, `live_add_plot`, `live_set_property`, `live_save`/
`live_export`, or `live_run` for arbitrary Python against the live project.
Shortcut tools (`live_list_shortcuts`, `live_set_shortcut`,
`live_reset_shortcut`) edit supported menu bindings and persist them to
`shortcuts.json`; worksheet navigation shortcuts stay fixed.

Standalone session tools (`connect`, `summary`, `run`, `digitize`, `export`)
work wherever the MCP server runs, including Windows. See [MCP guide](mcp.md)
and [SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md).

## 10. Preferences and config

**File → Preferences…** (`Ctrl+,`) edits:

- export directory
- canvas theme preset and plot theme
- UI zoom (%) and UI refresh rate (Native / 30 / 60 / 90 Hz)
- autosave interval (minutes) and autosave toggle
- legend background opacity
- default date format for date axes and X-range editing (`DD-MM-YYYY`,
  `YYYY-MM-DD`, `DD/MM/YYYY`, `DD MMM YYYY`, and more)
- light/dark chrome, wheel zoom on canvas, warn before discarding changes,
  show data readout on hover

Date-typed X axes show their range as formatted dates in the Figure inspector;
clicking the range opens a **Date range** dialog that parses wall-clock dates in
the axis format/timezone into UTC epochs. Column/layer date formats override
the preference default.

Preferences, recent projects, and shortcut overrides live in the user config
directory (`$XDG_CONFIG_HOME/graphmatrix` or `~/.config/graphmatrix` on POSIX;
`%APPDATA%\graphmatrix` on Windows). Python state (logs, autosave recovery, IPC
endpoints) uses `$XDG_STATE_HOME/graphmatrix` or
`~/.local/state/graphmatrix` on POSIX.

## 11. Project files and safety

`.rsproj` is a zip archive containing `project.json` (format
`graphmatrix-project`, version 4; v1–v3 migrate) and `arrays/*.npy` numeric
payloads. It stores workbooks, typed columns, matrix grids, graphs, annotations,
reference lines, layout/drawings, composition/insets, date/formula metadata,
view3d, style settings, named versions, saved recipes, and provenance. Saving is
atomic: a temporary file
is written and the previous good copy is kept as `<name>.rsproj.bak`. Autosave
writes recovery files under the state directory for dirty saved projects and is
cleared on explicit save; the UI offers recovery when available. Opening a
newer format version or a foreign/corrupt archive fails with a clear error and
does not replace the current project. Origin `.opj`/`.opju` can be imported;
GraphMatrix can export its project model to `.opj`/`.opju` archives through
`api.export_origin(path)`, the bridge `export.origin` method, or
`export_all(format="opj")`; see [COMPATIBILITY](COMPATIBILITY.md) for the
supported subset.

## 12. Help and diagnostics

- **Help → Keyboard shortcuts** (`F1`): reference list of current shortcuts.
- **Help → Documentation**: brief in-app overview; repository docs are the full
  reference.
- **Help → Check for updates**: compares against the latest GitHub release; on Windows the installer can be downloaded and launched directly.
- **Help → About GraphMatrix**: app/bridge connection status and project name.
- **Help → Open Log Folder** is not present in the native Help menu; use the
  state directory path in [Troubleshooting](troubleshooting.md).
- `graphmatrix doctor` checks Python modules, the `graphmatrix-gpui` binary,
  display environment, and matplotlib's Agg backend.
- Logs rotate at 1 MB in `~/.local/state/graphmatrix/graphmatrix.log` (POSIX;
  overridden by `XDG_STATE_HOME`); set `GRAPHMATRIX_LOG_LEVEL=DEBUG` for detail.
- `QT_QPA_PLATFORM` and other Qt variables are ignored by the native UI.
