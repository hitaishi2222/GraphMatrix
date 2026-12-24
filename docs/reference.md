# Feature reference

Use this page as a checklist of menus, shortcuts, formats, settings, and limits.
Workflow steps live in the [usage guide](USAGE.md); API details live in
[scripting and plugins](scripting.md); MCP tools live in the [MCP guide](mcp.md).

## Menus and commands

### File

- **New Project** (`Ctrl+N`)
- **Open Project…** (`Ctrl+O`)
- **Open Recent** submenu
- **Save Project** (`Ctrl+S`)
- **Save Project As…** (`Ctrl+Shift+S`)
- **Import Data…** (`Ctrl+I`)
- **Close Tab** (`Ctrl+W`)
- **Exit** (`Ctrl+Q`)

### Edit

- **Undo** (`Ctrl+Z`) / **Redo** (`Ctrl+Shift+Z`)
- **Timeline** (opens the branching undo tree; select any step → **Go to / Branch Here**)
- **Rename…** (`F2`)
- **Delete Selected Object** (`Delete`)

### Data

- **Add Workbook**, **Add Worksheet**, **Add Graph**, **Add Sample Data**
- **Rows and Columns** submenu:
  - Add Row at End (`Ctrl+Alt+N`)
  - Add Column at End (`Ctrl+Alt+C`)
  - Insert Row Above Selection (`Ctrl+Alt+=`)
  - Insert Row Below Selection
  - Delete Selected Rows (`Ctrl+Alt+-`)
  - Delete Selected Columns (`Ctrl+Alt+Shift+-`)

### Graph

- **Graph Type** submenu: Simple, Stack, Stacked line, Double Y, X-Twin, Grid
- **Journal Preset** submenu: Default, Nature single/double, Science
  single/double, APS single, IEEE single/double
- **Add Plot to Active Graph…**, **Add Layer**, **New Graph From Data**
- **Add Reference Line…**, **Add Annotation…**
- The Graph Editor **Annotations** section lists annotations for editing (text,
  position, colour, size) and removal; Delete removes the selected annotation.
- **Data Readout (Hover)** toggle
- **Save Style Template…**, **Apply Style Template…**
- **Export Active Graph…**
- **Zoom In** (`Ctrl+=`), **Zoom Out** (`Ctrl+-`),
  **Fit Data to Panel** (`Ctrl+0`)

### Analyze

- Descriptive Statistics
- Regression
- Nonlinear Fit
- Slope / Range Fit
- Peak Analysis
- Peak Deconvolution
- Signal Processing
- Smooth Curve… (Signal Processing preset to Savitzky-Golay smoothing)
- Statistics / t-test / ANOVA
- Batch Statistics
- Digitize Curve from Image…

### Export

- Export Active Graph… (`Ctrl+E`)
- Export All Graphs…
- Export Worksheet as CSV…
- Export Project as Python Script…
- Export Analysis Bundle…

### Tools

- Command Palette… (`Ctrl+Shift+P`)
- Analysis Methods…
- Python Console
- Record Macro, Save Recorded Macro…, Run Script…
- Batch Import…, Batch Analysis (Recipe)…
- Live Data…

### View

- Theme submenu: Classic Dark/Light, Modern Dark/Light, shadcn Dark/Light
- Next Tab (`Ctrl+Tab`) / Previous Tab (`Ctrl+Shift+Tab`)
- Preferences… (`Ctrl+,`)
- Reset Layout
- Project Versions submenu (restore, New Version…, Delete Version)
- Project Explorer, Properties, Graph Editor, Timeline, and Python Console dock toggles

### Help and Plugins

- User Guide, Open Log Folder, Keyboard Shortcuts… (`F1` / `Ctrl+Shift+K`),
  About GraphMatrix
- Plugins menu contains actions contributed by discovered plugins, including the
  bundled **Say Hello** example

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| New / Open / Save / Save As | Ctrl+N / Ctrl+O / Ctrl+S / Ctrl+Shift+S |
| Import data | Ctrl+I |
| Close tab / Exit | Ctrl+W / Ctrl+Q |
| Undo / Redo | Ctrl+Z / Ctrl+Shift+Z |
| Rename / Delete selected object | F2 / Delete |
| Next / previous tab | Ctrl+Tab / Ctrl+Shift+Tab |
| Add row / column at end | Ctrl+Alt+N / Ctrl+Alt+C |
| Insert row above selection | Ctrl+Alt+= |
| Delete selected rows / columns | Ctrl+Alt+- / Ctrl+Alt+Shift+- |
| Export active graph | Ctrl+E |
| Command palette | Ctrl+Shift+P |
| Preferences | Ctrl+, |
| Keyboard shortcuts dialog | F1 / Ctrl+Shift+K |
| Zoom in / out / fit panel | Ctrl+= / Ctrl+- / Ctrl+0 |
| Worksheet copy / cut / paste | Ctrl+C / Ctrl+X / Ctrl+V |
| Worksheet rename column | F2 |
| Delete plot in Plots list | Delete |

Menu and toolbar shortcuts can be rebound in the Keyboard Shortcuts dialog.
Worksheet-local shortcuts stay fixed. On macOS Ctrl maps to Command and F1 maps
to the platform help key. On Linux, right-click menus also show the header
column operations; shortcuts work while a worksheet is focused.

## Graph types and plot styles

Graph types:

| Type | Behavior |
| --- | --- |
| Simple | One panel. |
| Stack | Vertical panels sharing X with optional Y delta waterfall offsets. |
| Stacked line | One panel with one band per layer; band pitch and normalized/absolute Y modes. |
| Double Y | One panel with a right-hand Y axis for plots marked Right. |
| X-Twin | Side-by-side panels sharing Y. |
| Grid | R×C panels with configurable rows, columns, and X/Y gaps. |

Plot styles:

| Family | Styles |
| --- | --- |
| 2D | line, scatter, line+symbol, bar, area, step, errorbar |
| Z/colour | color-mapped scatter, heatmap, contour |
| 3D (PyVista live, matplotlib export) | 3d scatter, 3d surface |

Line styles: solid, dash, dot, dashdot, longdash. Symbols include the common
marker shapes with a symbol-size field and an icon menu. Plot properties include
style, line style, color, colour/Z column, line width, symbol, symbol size,
legend label, and Y axis side.

Panel properties include title, X/Y/Y2/Z labels, label font family/size/color,
title font size/color, X/Y scale (linear/log), limits, legend show/hide, Y-axis
show/hide, Y mode, minor ticks on/off, tick direction (out/in/inout), plot theme,
graph type, grid rows/columns, panel gaps, Y delta, and band pitch.

## Analysis operations

| Area | Operations |
| --- | --- |
| Descriptive | N, mean, standard deviation, quartiles, skew, kurtosis, confidence interval, batch column summary |
| Regression | Linear, polynomial (degree 2–10), multiple regression via API; optional X fit region |
| Nonlinear fit | Exponential Decay, Exponential Growth, Gaussian, Log-Normal, Lorentzian, Power Law, Sigmoid, Sinusoid, Step; optional Y error column, initial parameters via API, X fit region |
| Peaks | Position, height, prominence, distance, FWHM, optional area integration between prominence bases |
| Deconvolution | Gaussian or Lorentzian multi-peak fit; approximate centers or auto-detect; constant baseline |
| Slope / range | Linear slope between X bounds, intercept, R², slope standard error, Δy/Δx; annotate on graph |
| Signal | Savitzky-Golay, moving average, Butterworth low-pass/high-pass, FFT spectrum, derivative, integrate, interpolate |
| Baselines | Polynomial, linear, ALS, rolling ball, rubber band, median |
| Statistics | Independent t-test, paired t-test, one-sample t-test, one-way ANOVA, Pearson/Spearman correlation, correlation matrix, histogram |
| Digitizing | Darkness threshold or colour isolation, tolerance, inversion, X range, median/mean/other aggregation, linear/log axes; GUI, API, recipe, pipeline, MCP |
| Recipes | descriptive, regression, fit, peaks, deconvolution, signal, slope, digitize |
| Batch | Batch import, batch statistics, batch recipe over files, batch digitize over images |

Analysis results can add curves back as columns or plot them on the active graph.
Reports and dialogs include text summaries; provenance records analysis entries.

## Import and export formats

| Direction | Formats |
| --- | --- |
| Import workbooks/sheets | `.csv`, `.tsv`, `.txt`, `.dat`, `.xlsx`, `.xlsm`, `.parquet`, `.h5`, `.hdf5`, `.nc`; custom formats through `register_importer` |
| Export worksheets | CSV |
| Export graphs | PDF, SVG, EPS, PNG, TIF/TIFF, JPG/JPEG |
| Project files | `.rsproj` (zip with `project.json` and `arrays/*.npy`); backup `.rsproj.bak`; autosave `.rsproj.autosave` |
| Style templates | `.rstpl` or JSON |
| Recipes | JSON (`graphmatrix-recipe` format) |
| Analysis bundles | project file, CSV data, `reproduce.py`, PDF/PNG figures, `methods.md`, `provenance.json` |

Delimited import handles UTF-8 (with Latin-1 fallback), delimiter detection,
header detection, skipped preamble rows, missing values, ragged rows, duplicate
headers, empty/binary file rejection, and `Name (units)` headers. Legacy `.xls`
is rejected with instructions to save as `.xlsx`.

## Preferences

| Key | Default | UI location |
| --- | --- | --- |
| `export/format` | `pdf` | Export tab |
| `export/dpi` | `300` | Export tab |
| `export/width_mm` | `100.0` | Export tab |
| `export/height_mm` | `75.0` | Export tab |
| `worksheet/new_column_decimals` | `-1` (general) | Worksheet tab |
| `canvas/wheel_zoom` | `true` | Canvas tab |
| `canvas/backend` | `matplotlib` (`matplotlib` or `pyqtgraph`) | Canvas tab |
| `graph/default_type` | `simple` | Graph tab |
| `general/warn_on_discard` | `true` | General tab |
| `general/autosave_minutes` | `5` | General tab |

Theme preset is stored under `appearance/preset`; shortcut overrides are stored
under `shortcuts/<action_id>`. **Restore Defaults** in Preferences resets the
preference keys.

## Live data, brushing, versions, plugins

- **Live Data…** tails a delimited file into a worksheet with selected delimiter,
  target workbook, and poll interval. Rows append as undoable commands; graphs
  update live; truncation restarts from the start; non-numeric fields become NaN.
  Live feeds are session state.
- **Linked brushing** shares row selection between sheets and graph points:
  orange row tint in worksheets, ring overlay on plotted points, click a point
  selects its worksheet row, and one sheet is brushed at a time. Brush state is
  not serialized or undoable.
- **Project versions** are stored in the project file. Restore replaces current
  data and graphs; delete removes a named snapshot; MCP summaries include
  versions.
- **Plugins** are modules in `graphmatrix.plugins` exposing `register(context)`;
  failures are reported without preventing startup. The bundled `hello` plugin
  adds **Say Hello**.

## Environment and state

| Variable | Purpose |
| --- | --- |
| `GRAPHMATRIX_LOG_LEVEL` | Log level, e.g. `DEBUG` |
| `XDG_STATE_HOME` | Base directory for logs, instance, and IPC files |
| `QT_QPA_PLATFORM` | Qt platform; tests use `offscreen` |
| `GRAPHMATRIX_IPC_TRANSPORT` | Set `tcp` to force loopback TCP for the live bridge |

State directory: `<state>/graphmatrix/`, containing `graphmatrix.log`,
`instance.json`, and `ipc-*` socket/endpoint files.

## Known limitations

See [Diagnostics and limitations](troubleshooting.md) for logging, file safety,
headless setup, and the current feature limits (`.rsproj` only, RGB output only,
no graph insets, default 3D export camera, PySide6 GUI dependency, external
signing for installers, NumPy-backed columns, session-only live feeds/brushing).
