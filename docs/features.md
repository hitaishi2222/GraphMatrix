# Features

This page is the complete feature map grouped by workflow area. Detailed steps
live in the [usage guide](USAGE.md), the exhaustive lookup tables live in the
[feature reference](reference.md), API details live in
[scripting and plugins](scripting.md), and runnable figures live in the
[gallery](gallery.md).

## Data and worksheets

- Workbook, worksheet, graph, and column tree with undoable create, rename,
  delete, insert, and reorder operations.
- Typed columns: `X`, `Y`, `YErr`, `Z`, `Label`, `Group`, `Date`, and `Text`.
- Column metadata: units, comments, display type, decimal places, formula, and
  mask. `Name (units)` headers round-trip through CSV.
- Formula evaluation references columns by name and numpy functions, e.g.
  `sin(X1) + 2`, `Y1 * exp(-X1/3)`, `log(Y1)`. Formulas run in a restricted AST
  environment and reject arbitrary code.
- **Set Formula…** dialog shows a live preview count or an error while typing,
  applies the formula as one undoable step, and stores the formula with the
  column. An empty formula clears it.
- **Fill Column with Values…** generates a range with `start`, `stop` (included),
  and `step`, then applies an expression of `x`; live status shows value count or
  error. Works with other columns in the expression too.
- Edit cells in the grid; editing the last row extends the sheet. Column headers
  support multi-selection with Ctrl/Shift click and plotting only the selected Y
  columns.
- Copy, cut, and paste cell blocks as one undoable step. Drag column headers to
  reorder them. Right-click menus cover rows, columns, and cells.
- Row operations: append, insert above/below, delete. Column operations: append,
  insert left/right, delete, insert with name.
- Undo/redo stack for every model change, with a 500-step default limit.
- Linked brushing: selecting worksheet rows highlights matching points on open
  graphs; clicking a point on a graph selects its worksheet row. One sheet is
  brushed at a time; orange overlay is view state only and is not saved or
  undoable.

## Import and export

- Import CSV, TSV, TXT, and DAT with a live preview for encoding, delimiter,
  header row, and skipped preamble rows.
- Import Excel (`.xlsx`, `.xlsm`), Parquet, HDF5, and NetCDF (`.h5`, `.hdf5`,
  `.nc`) when the corresponding modules are installed. Legacy `.xls` shows a
  clear message to save as `.xlsx`.
- Text import detects delimiters and headers, falls back to Latin-1 when UTF-8
  fails, removes duplicate header names, tolerates ragged rows, turns missing or
  non-numeric fields into gaps/NaN, rejects binary and empty files, and supports
  custom extensions through `register_importer`.
- Drag and drop data files or `.rsproj` project files onto the window. Batch
  import many files in one undoable step.
- Export worksheets to CSV.
- Export graphs to PDF, SVG, EPS, PNG, TIFF, and JPEG. Options: width/height in
  millimetres, DPI, transparent background, print-safe white background, grid
  lines, "Match on-screen proportions", and ratio presets (1:1, 4:3, 3:2, 16:9,
  golden).
- Export every graph in a project in one batch with overwrite confirmation and a
  per-file failure summary. Exports preserve layout, theme, journal preset,
  annotations, reference lines, legend, title, and axis labels.
- Export a project as a runnable Python script and export an analysis bundle
  (project, CSV data, figures, `reproduce.py`, `methods.md`, `provenance.json`).

## Graphs

- Multi-layer 2D graphs with line, scatter, line+symbol, bar, area, step, and
  error-bar styles; dashed/dotted/dash-dot/long-dash line styles; marker symbols
  with size control; per-plot color, line width, legend label, and Y-axis side.
- Z/colour plot styles: color-mapped scatter, heatmap, and contour using a Z
  column and colour map. Scattered XYZ samples are gridded for heatmap/contour.
- Interactive 3D scatter and surface plots with PyVista when the `plot3d` extra is
  installed. 3D figures export through the matplotlib renderer.
- Graph templates: **Simple**, **Stack** (vertical panels sharing X),
  **Stacked line** (one band per layer; band pitch and normalized/absolute layer
  Y modes), **Double Y** (secondary right axis), **X-Twin** (side-by-side panels
  sharing Y), and **Grid** (R×C panels).
- Per-panel properties: title, X/Y/Y2/Z labels, linear or log scales, limits,
  legend visibility, Y-axis visibility, Y mode (`absolute` or `normalized`),
  minor ticks, tick direction, label font family/size/color, title size/color,
  plot theme, and layout fields (rows, columns, panel gaps, Y delta, band pitch).
- Reference lines (horizontal and vertical) with orientation, position, color,
  width, dash style, and optional label. Lines belong to a layer, are undoable,
  and are included in exports.
- Text annotations placed on the graph, drawn in exports. Graph style templates
  save and apply the look of a graph without changing its data.
- Journal presets: Default, Nature single/double, Science single/double, APS
  single, IEEE single/double. Presets set figure size and typography and restore
  them on export.
- Plot themes: Follow app theme, Classic light/dark, Seaborn, Earth, Monochrome,
  Publication. The export follows the graph's theme or the app theme.
- Canvas tools: zoom in, zoom out, fit, grid switch, and data readout switch. The
  grid setting is saved with the graph. Canvas overlay widgets never appear in
  exported figures.
- Hover data readout shows a crosshair and nearest point's series, X, and Y. The
  readout is interface only.
- Panel marker names and frames the edited panel in grid, stack, and X-twin
  layouts; selecting a plot jumps to its panel.
- Empty-graph overlay explains how to add data or reports missing data when the
  source column or sheet was renamed or deleted.
- Plot list supports add/remove plot, add/remove layer, rename, move up/down, and
  remove; drag a column from the Project Explorer onto a graph to plot it.
- View limits on screen are preserved on export, so a zoomed or panned figure
  exports what you see.

## Analysis

- Descriptive statistics: N, mean, standard deviation, quartiles, skew, kurtosis,
  confidence interval; single-column and multi-column summaries.
- Linear and polynomial regression (degree 2–10), multiple regression via the
  Python API, and optional X fit regions (`x_min`/`x_max`) for regression and
  nonlinear fits.
- Nonlinear fitting through `lmfit`: Exponential Decay, Exponential Growth,
  Gaussian, Log-Normal, Lorentzian, Power Law, Sigmoid, Sinusoid, and Step.
  Reports parameters with standard errors, R², χ², AIC/BIC; optional Y-error
  column, initial parameters, and fit region.
- Peak finding with prominence and distance controls, FWHM, and optional area
  integration between prominence bases.
- Multi-peak Gaussian/Lorentzian deconvolution with approximate centers or
  automatic detection and a constant baseline.
- Slope over an X range with intercept, R², slope standard error, Δy/Δx, and
  annotate-on-graph.
- Signal processing: FFT spectrum, Savitzky-Golay smoothing, moving average,
  Butterworth low-pass/high-pass filters, derivative, integration, interpolation,
  and baseline correction (polynomial, linear, ALS, rolling ball, rubber band,
  median). Baseline results return the baseline and corrected curves.
- Statistics: independent, paired, and one-sample t-tests; one-way ANOVA; Pearson
  and Spearman correlation; correlation matrix; histogram.
- Batch statistics table over every numeric column in the project.
- Recipes save an operation and parameters as JSON and re-run on another series
  or batch over files. Supported recipes: descriptive, regression, fit, peaks,
  deconvolution, signal, slope, digitize.
- Every report can add curves back as columns or plot them on the active graph;
  slope and summary reports can annotate the graph. Reports with curves include
  undoable commands.

## Reproducibility and projects

- Command history with undo/redo, a branching undo **Timeline** (**Edit → Timeline** / **View → Timeline**): jump to any earlier step, and edit from there to branch off while the old future branch stays available; macro recording to a runnable script.
- Provenance log that records imports and analysis results in plain language.
- **Tools → Analysis Methods…** shows the methods write-up; **Export Analysis
  Bundle…** writes project, CSV data, figures, `reproduce.py`, `methods.md`, and
  `provenance.json`.
- Project versions via the toolbar **Version** menu or **View → Project
  Versions**: create named snapshots with notes, restore one, or delete one.
  Versions are stored inside the project file and included in MCP summaries.
- Project files are atomic `.rsproj` zip archives with `project.json` and
  `arrays/*.npy`; saving keeps `<name>.rsproj.bak`; autosave writes
  `<name>.rsproj.autosave` and offers recovery. Newer format versions and foreign
  files are refused with clear errors.
- External file changes reload clean projects; unsaved changes are kept and
  reported instead.
- Recent projects list (last five, missing files pruned) on the Welcome page and
  **File → Open Recent**.

## Digitizing

- Recover an `(x, y)` curve from a PNG/JPEG/TIFF plot image with four
  calibration anchors (X1, X2, Y1, Y2); pixel values can be nudged.
- Extract by darkness threshold or colour isolation with tolerance, inversion,
  X range restriction, aggregate mode, and linear or log axes. Invalid anchors
  and empty spans raise descriptive errors.
- Available from the GUI dialog, `api.digitize(...)`, MCP `digitize` and
  `live_digitize`, a recipe, and a YAML pipeline step. Optionally plot the
  recovered curve on an existing graph for an overlay check.

## Live data

- **Tools → Live Data…** tails a delimited text file (CSV, TSV, TXT, DAT, or
  custom separator) into a new or existing worksheet in a chosen workbook.
- Poll interval setting, Start, Stop All, and preview-first-rows actions.
- Polled rows append as undoable commands, so grids and graphs refresh live.
- Numeric values convert to floats; non-numeric or ragged fields become NaN;
  header lines are skipped; truncated files restart from the beginning; blank
  lines are ignored.
- Live feeds are session state and are not serialized into the project file.
- `graphmatrix.core.live.LiveFileSource` exposes the same tail logic headlessly.

## Automation and scripting

- Embedded Python console and script runner with the project, commands, numpy,
  scipy, math, model classes, and `GraphMatrixAPI`.
- Macro recording captures model commands and writes a runnable Python script.
- Batch import (one undoable step) and batch analysis recipes over many files
  with report and figure output.
- YAML pipelines with `import`, `column`, `graph`, `plot`, `fit`, `analyze`
  (peaks/describe), `digitize`, `export`, `save`, and `code` steps.
- Command-line interface: bare `graphmatrix` opens the GUI; `run`, `export`,
  `list`, `doctor`, and pipeline execution; see the [CLI reference](cli.md).
- MCP server with standalone session tools and live window tools (data, graphs,
  properties, export, digitizing, screenshots, shortcuts). See the
  [MCP guide](mcp.md).
- Plugin system discovers modules under `graphmatrix.plugins` with
  `register(context)` and adds actions to the **Plugins** menu. Failures are
  reported without preventing startup. Custom importers are registered through
  `register_importer`. See [scripting and plugins](scripting.md).

## Interface and discoverability

- Project Explorer, Properties inspector (editable Name and graph layout
  fields), tabbed workspace with per-tab close buttons, Graph Editor dock with
  collapsible Plots/Plot Properties/Reference Lines sections, and Python Console.
- Welcome page with recent projects, quick-start actions, and keybinding chips.
- Six appearance themes: Classic Dark/Light, Modern Dark/Light, shadcn Dark/Light.
  Theme colors also drive the plot canvas; each graph can override with a plot
  theme.
- Preferences: theme, new-column decimals, Ctrl+wheel zoom, default canvas
  renderer, default graph type, export defaults, autosave interval, and
  discard-change warnings.
- Command palette (`Ctrl+Shift+P`) fuzzy-searches and runs registered actions
  with their shortcuts.
- Searchable keyboard shortcuts dialog (`F1` / `Ctrl+Shift+K`): filter commands,
  select a menu/toolbar action, set a new shortcut, reject conflicts, restore one
  or all defaults, and persist overrides. Worksheet-only shortcuts are read-only.
- MCP keybinding tools (`live_list_shortcuts`, `live_set_shortcut`,
  `live_reset_shortcut`) work only against a running live window.
- Help menu: User Guide, Open Log Folder, Keyboard Shortcuts, About GraphMatrix.
- Logging to `~/.local/state/graphmatrix/graphmatrix.log` (rotating) with
  `GRAPHMATRIX_LOG_LEVEL=DEBUG` for detailed output.
- Single-instance endpoint and IPC bridge files allow live MCP clients to find
  and drive the running window on POSIX sockets or loopback TCP.

## Project layout and packaging

- Core/UI separation keeps `core/` free of PySide6 imports for headless analysis
  and tests.
- PyInstaller spec and build script produce per-platform bundles; CI runs tests
  on Linux, macOS, and Windows and builds bundles on version tags. See
  [Packaging](PACKAGING.md).
- Documentation site builds from this repository with Sphinx, MyST,
  sphinx-gallery, and marimo notebooks.
