# Features

This page maps GraphMatrix's current capabilities by workflow area. Detailed
steps live in the [usage guide](USAGE.md), exhaustive lookup tables in the
[feature reference](reference.md), API details in
[scripting and plugins](scripting.md), and runnable figures in the
[gallery](gallery.md).

Architecture: the **native Rust/GPUI application** (`graphmatrix-gpui`) renders
the interface and edits figures; the **Python sidecar** (`graphmatrix.bridge`)
owns the scientific/project model in `graphmatrix.core`. See [GPUI](GPUI.md).

## Workspaces and interface

- Six workspaces: **Figure**, **Worksheet**, **Explorer**, **Analysis**,
  **Console**, and **Timeline**.
- Native menus for File, Edit, Data, Graph, Analyze, Export, View, Tools, and
  Help; contextual toolbars; welcome page with recent projects; command palette
  (`Ctrl+K` or `Ctrl+Shift+P`); preferences dialog; keyboard shortcuts dialog
  (`F1`); About dialog showing bridge connection state.
- Precision Instrument design tokens with light/dark chrome, UI zoom
  (50–200%), configurable UI refresh rate, and paper/plot themes.
- Status bar shows operation/selection messages, workspace context, zoom,
  unsaved state, and sidecar connection errors. A disconnected sidecar surfaces
  a persistent banner with reconnect/recovery actions instead of silently
  substituting demo data.
- Native figure export dialog (format, width/height in mm, DPI, transparency,
  print-safe white background, grid lines, preserve zoom, match aspect).

## Data and worksheets

- Workbook/worksheet/column/graph tree with add, rename, duplicate, delete, and
  plot actions in the Explorer.
- Typed columns: `X`, `Y`, `YErr`, `XErr`, `Z`, `Label`, `Group`, `Date`,
  `Text`, and `Disregard`; metadata includes units, comments, decimal
  formatting, formula, and mask.
- Formula evaluation references columns by name and numpy functions, e.g.
  `sin(X1) + 2`, `Y1 * exp(-X1/3)`, `log(Y1)`. Formulas run in a restricted AST
  environment and reject arbitrary code. Column formulas auto-recalculate in
  dependency order on edits/renames/reorders, detect cycles and keep last valid
  values until fixed or reverted, broadcast relative A1 references from the
  entry row (`A12` at anchor row 12) with `$A$12` absolute refs, and support
  `propagate`/`zero` missing-data policies.
- **Fill column** generates ranges/series from first/last/step and an expression
  of `x`; column inspector edits name, type/role, units, comment, decimals, and
  formula.
- Grid editing with inline typing/F2/Enter, keyboard navigation, range select
  (`Shift`+arrows), copy/cut/paste as one undoable step, delete/clear, row and
  column insert/delete/append, and column operations (`Ctrl+Alt+N` / `Ctrl+Alt+C`
  add row/column at end; other row/column actions are menu/context-menu/toolbar
  actions in the native UI).
- **Linked brushing**: selecting worksheet rows highlights matching figure
  points with rings; selecting a point can select its worksheet row. Brush state
  is view state and is not saved or undoable.

## Import and export

- Import CSV/TSV/TXT/DAT with delimiter and header detection, encoding/Latin-1
  fallback, duplicate-header handling, ragged rows, missing/non-numeric values
  as NaN, and binary/empty-file rejection. The native UI import dialog shows a
  preview and uses the sidecar importer.
- Import Excel (`.xlsx`, `.xlsm`), Parquet, HDF5 (`.h5`, `.hdf5`), **NetCDF**
  (`.nc`, `.nc4`; optional `xarray` extra with h5py/scipy fallback: variables,
  dimensions, time slices, `_FillValue` → NaN masking/counts, matrix or
  long-table destination, metadata preview), and **Origin** projects (`.opj`,
  `.opju`, `.ogw`, `.ogg`, `.ogm`, plus Unicode/window variants `.ogwu`,
  `.oggu`, `.ogmu`). Origin import converts worksheets, column
  labels/units/designations, and graph series into GraphMatrix workbooks and
  plottable graphs. Legacy `.xls` is rejected with a message to save as `.xlsx`.
- Custom importers can be registered headlessly with `register_importer`.
- Export worksheets to CSV.
- Native figure export: SVG, PNG, JPEG, TIFF directly; PDF/EPS with
  `rsvg-convert` (`GRAPHMATRIX_RSVG`, resources, or `PATH`). Options cover size
  in millimetres, DPI, transparent/print-white background, grid, aspect, and
  zoom preservation. Export all graphs uses the same native path and reports
  per-file failures.
- Python-core export (CLI, MCP, pipeline, analysis bundle) uses matplotlib and
  supports PDF, SVG, EPS, PNG, TIFF, and JPEG.
- Export a project as a runnable Python script and export an analysis bundle
  (`project.rsproj`, CSV data, figures, `reproduce.py`, `methods.md`,
  `provenance.json`).
- Export the project model as an Origin-style `.opj`/`.opju` archive (workbooks,
  sheets, columns, graph windows/layers/plots) for GraphMatrix round-trip;
  it is not validated with OriginPro (use CSV/XLSX for OriginPro exchange).
  Unsupported Origin-only features are documented in
  [COMPATIBILITY](COMPATIBILITY.md).

## Graphs and 3D

- **Plot styles (14):** line, scatter, line+symbol, bar, area, step, error bar,
  colour-mapped scatter, heatmap, contour, 3D scatter, 3D surface, grouped
  box (+ points) and violin.
- **Grouped statistics:** category/group columns, individual points, n labels,
  1.5×IQR whiskers, outliers, Welch t-tests with Holm adjustment, significance
  brackets, optional stats table, colorblind-safe palettes.
- **Composition and insets:** compose graphs into 1×1/1×2/2×2 or L-shape +
  linked inset templates; nested inset axes are positioned in mm, share or
  override scales, clip to bounds, and render identically in preview, SVG and
  matplotlib export.
- **Matrix/raster plotting:** heatmap/contour/3D surface read matrix sheets with
  true coordinates, masked cells counted/hatched, colorbars with units, equal
  aspect, interpolation and origin controls.
- **Date/time axes:** durable ISO + IANA timezone column metadata, timezone
  label, daily/weekly/monthly tick locators, missing-date reporting, and
  timezone-stable export ticks.
- **Line styles:** solid, dash, dot, dashdot, longdash. Markers/symbol sizes,
  per-plot colour, line width, area fill/opacity, legend label, Y-axis side,
  and error columns.
- **Graph layouts (6):** Simple, Stack, Stacked line (bands with pitch and
  normalized/absolute Y modes), Double Y, X-Twin, and Grid (R×C).
- **Panel/graph properties:** titles, X/Y/Y2/Z labels, fonts/sizes/colors, log
  or linear scales, limits, legends, Y-axis visibility, normalized Y mode,
  minor ticks, tick direction, plot theme, journal presets, panel gaps, Y delta,
  and band pitch.
- **Annotations and reference lines:** text annotations, horizontal/vertical
  reference lines with label/dash/width/color; WYSIWYG layout overrides and
  drawings (trend line, arrow, rectangle, ellipse, text) are stored in graph
  layout; drawings are included in exports.
- **Native 3D:** 3D scatter/surface render in the Rust Scene2D figure renderer
  as interactive orthographic projections. Drag rotates, Shift/right-drag pans,
  and the wheel zooms; the stored `view3d` is saved in the graph layout and used
  by exports. PyVista is not required by the native UI; `plot3d` remains a
  legacy core/headless extra.
- **Interactive figure canvas:** hit testing, select/drag/resize annotations and
  axes, inline text editing, arrow-key nudge, delete, zoom/pan/fit, hover
  crosshair/readout, grid toggle, linked-brushing rings, M4 pixel-column
  decimation, and plot style picker. **Maximize / Zen view** (`F11`,
  `Ctrl+Shift+M`, toolbar/View menu/palette) hides chrome and canvas grid, fits
  the paper to the window without distortion, and restores panels/zoom/pan.
  Tight multi-panel grids and stacks auto-place legends, annotations and
  reference-line labels clear of curves and secondary ticks (native canvas,
  SVG export, and matplotlib export).
- **Templates and presets:** graph style templates save/apply via
  `graphmatrix.core.templates`; journal presets (Default, Nature, Science, APS,
  IEEE) set figure dimensions and typography for export. Plot themes follow the
  shared core theme tables.

## Analysis

- **Descriptive statistics:** N, mean, standard deviation, quartiles, skew,
  kurtosis, confidence interval; single-column and multi-column summaries.
- **Correlation & covariance / histogram:** Pearson/Spearman correlation,
  correlation matrix, configurable histogram bins.
- **Regression:** linear and polynomial (degree 2–10) regression with optional
  X fit regions (`x_min`/`x_max`); multiple regression is available through the
  Python API.
- **Nonlinear fitting:** lmfit models Exponential Decay, Exponential Growth,
  Gaussian, Log-Normal, Lorentzian, Power Law, Pseudo-Voigt, Sigmoid, Sinusoid,
  and Step. Reports parameter values ± standard errors, R², χ², AIC/BIC;
  supports optional Y errors, initial parameters (API), and fit regions.
- **Peak analysis:** position, height, prominence, distance, FWHM, and optional
  per-peak area integration between prominence bases.
- **Peak deconvolution:** Gaussian or Lorentzian multi-peak fits with explicit
  or auto-detected centers and constant baseline.
- **Slope over range:** slope, intercept, R², slope standard error, Δy/Δx for an
  X window, with annotate-on-graph support.
- **Signal processing:** Savitzky-Golay smoothing, moving average, Butterworth
  low/high-pass filters, FFT spectrum, derivative, integrate, interpolate, and
  baseline correction (polynomial, linear, ALS, rolling ball, rubber band,
  median).
- **Statistics:** independent, paired, and one-sample t-tests; one-way ANOVA;
  Pearson/Spearman correlation; correlation matrix; histogram; batch statistics
  over numeric columns.
- Result tables can add curves back as worksheet columns (undoable), plot them
  on the active graph, annotate the graph, or export the table. Provenance
  records analysis operations.

## Digitizing and live data

- **Digitize from image:** native UI form takes an image path and full-image
  X/Y bounds, runs the sidecar digitizer (image pixels to data coordinates),
  and adds the recovered curve to the active sheet/graph. Advanced options
  (four anchors, threshold/invert, colour isolation/tolerance, X range,
  aggregation, linear/log axes) are available through `api.digitize(...)`, MCP
  `digitize`/`live_digitize`, recipes, and pipeline steps.
- **Live data:** the Tools form configures a delimited file source, target
  sheet, rate, and row count; the sidecar samples rows into the target sheet
  and marks the feed running/session state (`Stop` clears it). Continuous
  background tailing is not yet implemented in the native sidecar;
  `graphmatrix.core.live.LiveFileSource` and MCP `run` provide headless
  tailing helpers.

## 0.2.0 scientific workflow depth

- **Canvas range selection:** Range tool on figures and worksheet row selection
  share one model with stable `source_row` IDs. Linked graphs and the worksheet
  highlight the same rows; fit, slope, statistics, copy and clear run on exactly
  those rows, and applying result columns + annotation is one undoable step.
- **Auto-recalculating formulas:** dependency graph, cycle detection with last
  valid values and Revert, missing-data policy, formula/dependency/used-in
  metadata, and one evaluator shared by GUI/API/CLI/MCP.
- **Reproducible recipes:** ordered multi-step recipe documents validated before
  run, progress/cancel, batch over sheets, built-in library + templates,
  persisted project recipes and provenance. Run with
  `graphmatrix pipeline run RECIPE.json --project PROJECT`.
- **3-D surface fit:** Gaussian + plane fit with parameter uncertainty / 95% CI,
  residual coloring and orthographic camera parity across native preview, SVG
  and matplotlib export (fixture 3D-04).
- **Memory budgets:** lazy heavy imports, bounded snapshot history,
  `scripts/benchmark_memory.py`, `contracts/memory_budgets.json`, RSS diagnostics
  (`diagnostics.memory`, `live_memory_stats`) and long-loop regression tests.

## Reproducibility and projects

- Branching command history in the **Timeline** workspace (click a step to jump;
  future branches remain available). Python `CommandStack` is the authority for
  project undo/redo/timeline; Rust keeps ephemeral view state.
- **Named project versions** create/restore/delete snapshots stored inside the
  project file and reported by MCP/session summaries.
- **Provenance/methods:** commands and analysis records describe what happened;
  provenance and recipes persist in the v4 project and are included in
  `export_analysis_bundle` (`methods.md`, `provenance.json`, `recipes/*.json`).
- **Project files:** `.rsproj` zip archive with `project.json` and
  `arrays/*.npy` (format version 4; v1–v3 migrate). v4 persists recipes,
  provenance, stable row IDs, matrix sheets, date/formula metadata and
  composition/insets. Atomic save keeps `.rsproj.bak`; autosave recovery files
  are written under the state directory and cleared on explicit save; newer
  format versions and foreign archives are rejected with clear errors. Recent
  projects list the last five existing projects in the native UI config
  directory.

## Automation and scripting

- Embedded Python **Console** backed by `GraphMatrixAPI` with script/macro
  list, runnable history, completions, variable namespace, console output
  cards, Stop/interrupt, Record Macro, and script save/run.
- **Recipes:** ordered multi-step recipe documents (validation, progress,
  cancel, batch, provenance, built-in library/templates) plus legacy
  single-operation JSON recipes (`descriptive`, `regression`, `fit`, `peaks`,
  `deconvolution`, `signal`, `slope`, `surface_fit`, `digitize`).
- **YAML pipelines:** `import`, `column`, `graph`, `plot`, `fit`, `analyze`,
  `digitize`, `export`, `save`, and `code` steps; run headlessly with
  `graphmatrix run pipeline.yaml`.
- **Batch:** native batch import (comma/newline list), batch analysis form
  (tool across listed sheets), and headless batch/report helpers in
  `graphmatrix.core.batch`.
- **CLI:** `graphmatrix` (launch GUI), `run`, `export`, `list`, `pipeline run`,
  `doctor`; see the [CLI reference](cli.md).
- **MCP server:** standalone session tools (`connect`, `summary`, `run`,
  `digitize`, `export`) and live tools for a running window (data, graphs,
  properties, export, digitizing, formulas, date axes, NetCDF, range
  selection, grouped plots, composition/insets, recipes, surface fit, UI
  state/actions, screenshots, shortcuts, memory diagnostics) over the
  sidecar's same-user local socket on POSIX and Windows. See
  [MCP guide](mcp.md).
- **Python extension APIs:** custom importers via `register_importer`, plugin
  loader in `graphmatrix.plugins` (headless/core API; the native UI does not
  currently have a plugin menu).

## Packaging and documentation

- Native Rust binary plus frozen PyInstaller Python sidecar; release artifacts
  for Linux, Windows, and macOS with `install.sh`, `install.ps1`, and
  `SHA256SUMS`. See [Packaging](PACKAGING.md).
- Sphinx/MyST documentation site, sphinx-gallery plot examples, and marimo
  notebooks; build with `python docs/build_docs.py` after installing the `docs`
  extra.
- Python core stays free of Qt/UI dependencies; Rust owns GPUI rendering and
  interaction; the sidecar IPC contract lives in `crates/gm-bridge` and
  `src/graphmatrix/bridge`.
