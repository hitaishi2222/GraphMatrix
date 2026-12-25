# GPUI frontend

GraphMatrix ships a Qt/PySide6 frontend, which remains the production UI. The
GPUI frontend is a native desktop shell developed on the isolated `gpui`
branch. It targets direct-manipulation WYSIWYG figure editing and high
refresh-rate GPU-rendered interaction, and mirrors the Qt feature set: project
management, worksheets, analysis, export, scripting, live data, digitizing,
timeline history, templates, journal presets and preferences.

The data model, analysis maths, project format, and CLI/MCP contracts are
unchanged. `graphmatrix.core` remains the single source of truth and stays
Qt-free.

## Install

The runtime is the Python host from `gpui-toolkit`, installed through an
optional extra:

```bash
pip install -e ".[dev,gpui]"
```

The extra pins `gpui-toolkit>=0.11.1,<0.12`. `gpui_toolkit` is imported lazily
inside the GPUI app and entry point only, so core tests and the Qt app never
need it.

## Run

Open the GPUI desktop application with a project, or without one to start with
the sample figure:

```bash
python -m graphmatrix.gpui [project.rsproj]
graphmatrix-gpui [project.rsproj]
```

The `graphmatrix-gpui` console script maps to
`graphmatrix.gpui.__main__:main`. Use `--theme classic-light` to start with a
specific canvas theme, `--export out.png` to set a default export path, and
`--dump-ir` to print the UI IR as JSON without opening a window.

## Desktop shell

The window is a native GPUI desktop application built from the same `ui.*`
widgets the toolkit provides:

- **Menu bar** with File, Edit, Data, Graph, Analyze, Export, View, Tools and
  Help menus. Every menu item is wired to a real action, including recent
  projects, themes, graph layouts, journal presets, and the command palette.
- **Context toolbar** for each workspace (file, undo/redo, zoom/fit, grid,
  readout, plot/layer tools, worksheet row/column tools, analysis tools,
  console tools, command palette). The Figure toolbar can show/hide the
  right-hand **Properties** panel, which is also collapsed from its own Hide
  button.
- **Workspace sections** in the sidebar:
  - **Figure** — GPU Scene2D canvas with a collapsible Properties panel on the
    right, contextual inspector, selection properties, layers/plots list, Add
    Plot form and dialog, annotations, reference lines and drawing tools.
  - **Worksheet** — virtualized GPUI worksheet grid with inline cell editing,
    formula bar, sheet selector, column metadata/formula/fill editor, row and
    column operations, and clipboard buttons. The grid follows the active
    dark/light canvas theme.
  - **Explorer** — project tree of workbooks, sheets, columns and graphs,
    selected-object properties, rename/delete, quick-start actions and recent
    projects.
  - **Analysis** — all core analysis tools with forms, result tables,
    parameters, and result actions (add curves as columns, plot on the active
    graph, annotate the graph).
  - **Console** — embedded Python console backed by `GraphMatrixAPI`, plus
    script/macro runner.
  - **Timeline** — branching undo history with click-to-jump steps.
- **Native dialogs** using the GPUI dialog component: open/save project,
  import with preview, graph export options, export all graphs, export
  worksheet CSV, Python script export, analysis bundle, style templates,
  preferences, searchable keyboard shortcuts, live data, batch import, batch
  analysis recipes, digitizer, project versions, analysis results, rename,
  discard-changes confirmation, and delete-data confirmation.
- **Status bar** on every workspace showing the current operation, active
  graph/sheet, selection, zoom, live-feed spinner and unsaved state.
- **Native controls and layout**: numeric properties use `ui.number_input`
  (units, precision, bounds and stepping), colour fields open the native
  `ui.color_picker` in a compact dialog, boolean display/preferences use
  `ui.toggle`, toolbar actions have native tooltips, the figure inspector uses
  collapsible `accordion` sections, the Explorer shows metric tiles,
  graph-type/journal pickers use `selectable_card`, and dialogs/workspaces use
  `section_header`, `empty_state`, `badge` and `metric` components throughout.
- **Menu dropdowns** open in a panel directly between the menu bar and toolbar
  (instead of an overlay underneath following controls), and nested submenus
  (recent projects, graph types, journal presets, themes) are flattened into
  the panel with headings so every entry is reachable.

## Precision Instrument design system

The desktop shell follows the `ui_plan.fig` **Precision Instrument** language
(design system v0.1): graphite ink surfaces, one photon-teal accent, amber for
attention/live/peaks, violet for analysis output and paper-coloured figures.

- **Tokens** live in `src/graphmatrix/gpui/design.py` (dark and light chrome
  tables, publication paper/ink roles, series palette, typography scale,
  4 px spacing rhythm, radii, layout metrics and the Explore → Figure →
  Worksheet → Analyze → Apply → Ship working loop). Raw palette values are
  confined to this token module; UI builders use semantic roles.
- **Native host theme**: the `dark` and `light` window-chrome presets activate
  a generated `precision-dark` / `precision-light` community theme bundle via
  `themes.community_activate` on session ready, so GPUI Kit widgets inherit the
  graphite surfaces and photon-teal accent instead of the default blue theme.
  Other shell presets (midnight, forest, Carbon variants) remain native host
  themes, and the Preferences dialog previews/applies the switch live.
- **Figure canvas** renders a light publication paper (`#FCFCF8`, ink
  `#18222F`) on a blueprinted workspace with a subtle 24 px grid. Default
  series colours follow the design palette (signal teal, reference red, fit
  violet, peak amber); selection, resize handles, crosshair guides and hover
  readout use the photon-teal popover treatment. Linked-brushing rings use
  signal amber.
- **Window** opens at the design frame size 1440 × 900; the default sample
  project mirrors the design's demo: `Damped response` (`Graph1`, 2 plots,
  `Peak A` annotation, threshold line), `Calibration curve`, `Book1/Sheet1`
  (240 × 3), `Book1/Peaks` (48 × 4) and `Book2/Spectrum` (1024 × 2).
- **Figure workspace** has graph tabs (`Damped response`, `Calibration curve`,
  `+`), paper metadata (`FIGURE 1 · PAPER`, mm × DPI), canvas shortcut hints,
  mode tools (Select, Pan, Text), compact zoom cluster, grid/readout/properties
  toggles and the four primary inspector accordions (Figure, Axes, Selection,
  Layers & Plots; advanced fields and layout stay available in collapsed
  sections). The inspector collapses to a 42 px rail. Annotation selection
  includes Bold and Leader line styling in addition to text, size, colour and
  position; leader lines are drawn on the canvas and bold text is double-struck.
- **Worksheet workspace** shows breadcrumb/summary chips (sheet, numeric and
  formula counts, rows, linked-brushing state), an `fx` formula bar with cell
  reference and computed value, formula-bar sheet tabs, a status hint row,
  and a column inspector with metadata, formula/fill controls, column actions
  and live summary metrics (MIN, MAX, MEAN, STD DEV).
- **Explorer** has a filterable project tree, an object summary with metric
  tiles and a columns/plots/sheets table, quick actions (open, plot, rename,
  duplicate, delete), an object-properties inspector with USED BY references
  and recent projects with OPEN state and Clear.
- **Analysis** presents grouped tool navigation, the selected tool form, and a
  result pane with summary metrics, a dark Scene2D curve/peak preview
  (`analysis_preview.py`), parameter and result tables, curve/sheet pickers and
  Add as columns / Plot on active graph / Annotate on graph actions.
- **Console** shows scripts/macros and runnable history, embedded output,
  multi-line/statement execution, API completion suggestions, history
  navigation, live session runtime metadata, namespace variables (user
  variables first), macro recorder state, last-run metrics and API quick
  references. `ConsoleRuntime` records elapsed ms, command counts and result
  reprs.
- **Timeline** shows branch history steps with current/past/future markers and
  a Step details inspector (command type, target fields, branch metadata,
  named versions with Restore, Create version and Copy undo snippet) plus
  Compare feedback.
- **Export figure dialog** uses a preview/paper summary, selectable format
  cards (PNG, PDF, SVG, EPS, TIFF, JPEG), width/height/resolution inputs,
  preserve zoom/pan and background/grid/aspect options, save destination and
  pinned Cancel / Export <format> footer. Export presets default to the
  design's 180 × 120 mm at 300 DPI.
- **Status bar** shows a Ready indicator, operation/selection message, live
  feed state, Autosaved/Saved clock, contextual graph/layer/zoom or
  sheet/cell info, and an unsaved-changes badge.

## WYSIWYG interaction model

The canvas is a retained vector scene in which figures are edited directly:

- **Single click** selects the topmost hit target (handles first, then objects).
  Clicking empty canvas clears the selection; clicking a series selects and
  highlights that plot.
- **Drag** moves the title, axis labels, legend, annotations, reference lines,
  or the selected axis (changing its offset). Dragging a panel or plot pans its
  data view; point dragging is reserved for point-edit mode later.
- **Resize handles** appear around text-like objects. Side handles resize font
  size live, with a minimum font size.
- **Double-click** enters inline text editing with the caret drawn in the
  scene. Enter commits, Escape cancels, and edits go through undoable commands.
- **Keyboard** shortcuts include arrow-key nudge (1 screen px; Shift = 10 px),
  Delete for the selected annotation, reference line, plot, or layer, undo/redo
  (Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z or Ctrl+Y), F2/Enter to edit text, Escape to
  deselect/cancel, and fit/zoom controls (Ctrl/Cmd+0, Ctrl/Cmd+=, Ctrl/Cmd+-).
- **Hover** shows a nearest data point readout and a trading-chart-style
  crosshair with dotted guides and axis value badges in data coordinates.
- **Scene updates** send incremental Scene2D patches between revisions while
  dragging, with full replacement on graph switch or project load.
- **Zoom/pan** (mouse drag on a zoomed plot, Fit/+/− buttons, Ctrl/Cmd+0/=/−)
  transforms visible domains; series are clipped to their panel's plot rect.
- **Themes** can be switched from View → Theme or Preferences; the canvas,
  grid and badges follow the shared core theme tables. The Preferences dialog
  also exposes a separate Window chrome selector with every host-supported
  GPUI shell theme (dark, light, midnight, forest, high-contrast mono, onyx and
  Carbon variants); it previews live and is persisted in preferences. The
  dark and light shell presets activate the `ui_plan.fig` Precision Instrument
  community palette (graphite surfaces, photon-teal accent, signal amber and
  analysis violet) through the GPUI host theme command; the remaining presets
  stay native host themes.
- **Plot styles**: line, scatter, line+symbol, bar, area, step, error bar,
  colour-mapped scatter, heatmap, contour, 3D scatter and 3D surface. 3D
  styles render as orthographic interactive projections on the 2D scene.
- **Graph layouts**: simple, stack, stacked-line bands, double-Y, X-twin and
  grid, with panel gaps, Y delta, band pitch, log scales, limits, minor ticks,
  tick direction, Y-axis visibility, Y mode (absolute/normalized), plot theme
  and journal presets.
- **Drawings** (trend line, arrow, rectangle, ellipse, text) are data-anchored,
  selectable, draggable, resizable, undoable, stored in
  `Graph.layout["drawings"]`, and included in matplotlib exports.
- **Linked brushing**: selecting a worksheet row (or a multi-row range)
  highlights the corresponding points on the active graph with orange rings.
- **Line decimation** uses pixel-column min/max (M4) rather than uniform stride
  so narrow peaks survive zoomed-out rendering.

Layout overrides from drags and resizes are stored as fractional coordinates
in `Graph.layout["wysiwyg"]`; annotation moves mutate `Annotation.x/y` through
a command. All other moves use undoable commands through `CommandStack`.

## Worksheets

- Click cells to select; type or press F2/Enter to edit inline; Enter/Tab
  commits, Escape cancels. Double-click also starts editing.
- Arrow/Tab/Enter/Home/End/PageUp/PageDown navigate; ensure-visible scrolling
  follows selection.
- Shift-click extends a rectangular cell range; Ctrl/Cmd+A selects the sheet.
  Ctrl/Cmd+C, X and V copy, cut and paste blocks as one undoable step; Delete
  clears the selected cell or block.
- The formula bar edits the active cell; `fx` commits through
  `SetCellValueCommand`.
- The side panel edits column name, type, units, comments, decimal places and
  formula (sandboxed numpy formula, live preview in the Set Formula dialog),
  Fill Column with Values (start/stop/step/expression with preview), column
  move/insert/delete, and row insert/append/delete.
- Plot Selected creates or extends a graph from the selected column against its
  partner X/Y column.

## Analysis, export and automation

- **Analysis** forms cover descriptive statistics, regression, nonlinear fit,
  peak analysis, peak deconvolution, signal processing, slope over range,
  statistics/t-tests/ANOVA/correlation/histogram, and batch statistics.
  Results render summary metrics, parameter tables and data tables; curves can
  be added as worksheet columns, plotted on the active graph, or summarized as
  graph annotations.
- **Import** supports CSV/TSV/TXT/DAT with encoding, delimiter, header and
  skip-rows options plus a 15-row preview, Excel, Parquet and HDF5/NetCDF.
  Batch import imports a folder or explicit list in one undoable step.
- **Export** supports graph PNG/PDF/SVG/EPS/TIFF/JPEG with width/height in mm,
  DPI, transparency, print-safe white background, grid lines and match-screen
  proportions; export-all; worksheet CSV; runnable Python script; and a full
  analysis bundle (`project.rsproj`, data CSVs, figures, `reproduce.py`,
  `methods.md`, `provenance.json`). Export honors WYSIWYG layout overrides and
  drawing shapes. Exports preserve the on-screen zoom/pan limits.
- **Console** executes Python against the live project and `api` namespace,
  keeps history, and runs scripts/macros. **Record Macro** captures pushed
  commands; **Save Recorded Macro** writes a runnable script; **Run Script**
  replays it. **Batch Analysis (Recipe)** runs a saved recipe over a data
  folder with optional report/figure output.
- **Digitizer** extracts `(x, y)` curves from plot images with configurable
  anchors, threshold/inversion, colour isolation, X range, aggregation and
  linear/log scales; the result can be added to the worksheet or plotted.
- **Live data** tails a delimited file into a new/existing worksheet on a
  configurable interval, appends rows as undoable commands, supports preview
  and stop-all, and is session state only.
- **Project versions** create/restore/delete named snapshots stored in the
  project file. **Timeline** browses the branching undo tree and can jump to
  any step. **Autosave** writes `<project>.rsproj.autosave` periodically when
  enabled in Preferences and removes it after an explicit save.
- **Style templates** save and apply a graph's visual style without touching
  data. **Journal presets** apply publisher figure sizes and typography.
- **Preferences** persist canvas theme, window chrome theme, default graph
  type, export defaults, new column decimals, autosave interval, wheel-zoom
  and discard warnings in a JSON file under the user config directory.
  Keyboard shortcuts can be rebound with conflict detection and restored
  individually or all at once.

## Architecture

```text
graphmatrix.core (unchanged, Qt-free)
        ▲ commands / model / resolve_plot / export
        │
graphmatrix.gpui.document      EditorState: project, active graph, selection,
        │                      edit buffer, pan/zoom, layout overrides
        ├── layout.py          Graph -> FigureLayout (pure geometry, no GPUI)
        ├── scene.py           FigureLayout + selection -> GPUI Scene2D nodes
        ├── interactions.py    pointer/key reducer -> selection/drag/edit ops
        ├── views.py           desktop shell, inspectors, dialogs, sections
        ├── design.py          Precision Instrument tokens and layout metrics
        ├── analysis_preview.py Scene2D curve/peak preview for results
        ├── preferences.py     persisted preferences / recent projects
        ├── console_runtime.py embedded Python console runtime
        ├── worksheet_scene.py virtualized worksheet Scene2D grid
        ├── worksheet_editor.py inline cell edit reducer
        └── app.py             GPUI App: dispatch, dialogs, incremental publish
```

`layout.py`, `views.py`, `document.py`, `preferences.py`, and the reducers are
pure Python and headless-testable. `gpui_toolkit` is required only at runtime;
Python code in `graphmatrix.gpui` does not import Qt, except the existing IPC
bridge wrapper.

## Milestone status

- **M0 — Plan + skeleton:** complete on the `gpui` branch. Plan, optional extra,
  entry points, pure-Python layout/document/reducer modules and headless tests
  are in place; `--dump-ir` validates the UI tree without opening a window.
- **M1 — WYSIWYG figure MVP:** implemented and tested. Canvas renders real
  project graphs; hit testing, drag move, resizing, inline editing, nudge,
  delete, undo/redo, zoom/fit, hover, grid, selection chrome, revisioned
  patches and patch-budget tests are in place.
- **M2 — Full figure editor parity:** implemented: multi-panel layouts, plot
  styles including 3D Scene2D preview, ticks/minor ticks/direction, axis
  visibility, log scales, legends, panel gaps, plot/journal themes, template
  save/apply, drawings, linked brushing, hover readout, zoom/pan and copy style
  through templates.
- **M3 — Shell parity:** implemented: desktop menu bar, contextual toolbars,
  project explorer tree, worksheet grid and editing with range clipboards,
  properties inspector, preferences, shortcuts editor, theme switching,
  welcome/recent projects, save/open/new, versions, timeline, console, command
  palette, native dialogs. The Qt live MCP/IPC bridge is not yet exposed from
  the GPUI shell.
- **M4 — Analysis + export parity:** implemented: all core analysis forms and
  result actions, digitizer dialog, live data, batch import, batch analysis
  recipes, macros and scripts, export settings/all-graphs/CSV/script/bundle,
  WYSIWYG overrides and drawings in matplotlib export.
- **M5 — Packaging + CI + migration gate:** partial. Tests run headlessly
  without a display; PyInstaller/CI packaging for the GPUI host is future work,
  as is a real-display performance report.

## Limitations

- The GPUI frontend is experimental. Qt remains the shipping UI, and feature
  parity is required before any merge to `main`.
- The digitizer uses numeric anchor fields and extraction preview text; clicking
  anchors directly on a rendered image is not implemented yet.
- The GPUI runtime does not expose native drag-and-drop file events or mouse
  wheel events to Scene2D, so window drops and wheel scrolling are future work.
- The Qt live MCP/IPC bridge (`core.ipc.IpcBridge`) depends on Qt and is not
  enabled inside the GPUI host; the GPUI state exposes equivalent editor
  operations through its action dispatcher for future bridge adapters.
- The optional extra is pinned to `gpui-toolkit>=0.11.1,<0.12` because the
  toolkit is pre-1.0. Rendering is kept behind GraphMatrix's own
  `FigureLayout`/Scene2D builder so the backend can be swapped later.
- Scene2D does not expose text measurement to Python; hit boxes and the caret
  use a conservative width estimate that must be checked on a real display.
- Large datasets are decimated to a canvas pixel budget (LOD) before building
  Scene2D; raw points are never sent to the host.
- 3D styles are rendered as interactive orthographic projections into Scene2D
  rather than a full GPU 3D camera; publication export still uses matplotlib's
  3D axes.
