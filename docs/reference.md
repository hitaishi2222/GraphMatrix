# Feature reference

Use this page as a lookup for the native GPUI UI's menus, shortcuts, graph and
plot types, analysis operations, formats, preferences, and environment. Usage
walkthroughs are in [Using GraphMatrix](USAGE.md); API details are in
[scripting and plugins](scripting.md); MCP tools are in the [MCP guide](mcp.md);
architecture and limits are in [GPUI](GPUI.md).

## Menus and commands

The native menu bar contains File, Edit, Data, Graph, Analyze, Export, View,
Tools, and Help. The Graph menu provides Add plot, Add layer, New graph from
data, Graph type, Plot style, Journal preset, Plot theme, view/zoom controls,
style templates, and the plot colour palette; annotations/reference lines and
common actions are also in the Figure toolbar, inspector, and command palette.

### File

- **New project…** (`Ctrl+N`)
- **Open project…** (`Ctrl+O`)
- **Save** (`Ctrl+S`)
- **Save as…** (`Ctrl+Shift+S`)
- **Export figure…** (`Ctrl+E`)
- **Preferences…** (`Ctrl+,`)

### Edit

- **Undo** (`Ctrl+Z`) / **Redo** (`Ctrl+Shift+Z`, `Ctrl+Y`)
- **Cut** / **Copy** / **Paste** (`Ctrl+X` / `Ctrl+C` / `Ctrl+V`)
- **Rename…** (`F2`)
- **Delete** (`Delete` / `Backspace`)

### Data

- **Add workbook**, **Add worksheet**
- **Import data…**
- **Export worksheet CSV…**
- **Sample data**
- **Add Row at End** (`Ctrl+Alt+N`), **Add Column at End** (`Ctrl+Alt+C`)
- **Insert Row Above**, **Insert Row Below**
- **Delete Selected Rows**, **Delete Selected Columns**

Row/column insert/delete operations are available from the menu, context menus,
and toolbar; the shortcut labels shown in the menu for insert/delete are not
bound in the native key handler yet (add-at-end row/column keys are bound).

### Analyze

- **Peak analysis**
- **Descriptive statistics**
- **Linear regression**
- **Nonlinear least squares**
- **Smoothing**
- Additional tools are available in the Analysis workspace: correlation &
  covariance, histogram & distribution, slope over range, peak deconvolution,
  signal processing, t-test & ANOVA, batch statistics, digitize from image.

### Export

- **Export figure…** (`Ctrl+E`)
- **Export all graphs…**
- **Export worksheet CSV…**
- **Export Python script…**
- **Export analysis bundle…**

### View

- **Figure workspace** (`Ctrl+1`), **Worksheet workspace** (`Ctrl+2`),
  **Explorer** (`Ctrl+3`), **Analysis** (`Ctrl+4`), **Console** (`Ctrl+5`),
  **Timeline** (`Ctrl+6`)
- **Dark chrome** / **Light chrome**
- **Properties panel**, **Data readout**, **Plot grid**, **Background grid**
- **Welcome**

### Tools

- **Digitize from image…**
- **Live data…**
- **Batch import…**
- **Batch analysis…**
- **Record macro**
- **Command palette…** (`Ctrl+K`, also `Ctrl+Shift+P`)

### Help

- **Keyboard shortcuts** (`F1`)
- **Documentation**
- **Check for updates** (queries GitHub Releases; on Windows can download and launch the installer)
- **About GraphMatrix**

The Help menu does not include a Qt-era log-folder item or an editable shortcut
dialog; use the live MCP shortcut tools for supported rebinding. Fonts, icons,
and the Precision Instrument token set are bundled with `gm-ui`.

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| New / Open / Save / Save As | Ctrl+N / Ctrl+O / Ctrl+S / Ctrl+Shift+S |
| Export figure | Ctrl+E |
| Undo / Redo | Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y |
| Cut / Copy / Paste / Delete | Ctrl+X / Ctrl+C / Ctrl+V / Delete |
| Command palette | Ctrl+K (also Ctrl+Shift+P) |
| Preferences | Ctrl+, |
| Keyboard shortcuts | F1 |
| Rename / edit selected item | F2 |
| Switch workspace Figure…Timeline | Ctrl+1 … Ctrl+6 |
| Zoom in / out / fit | Ctrl+= / Ctrl+- / Ctrl+0 |
| Add row / column at end | Ctrl+Alt+N / Ctrl+Alt+C (worksheet workspace) |
| Worksheet cell/range copy/cut/paste | Ctrl+C / Ctrl+X / Ctrl+V |
| Edit annotation or cell | Enter / F2 |
| Cancel edit/dialog | Escape |
| Pan / zoom figure | Space+drag / wheel (wheel zoom configurable) |

On macOS the platform modifier (Command) replaces Ctrl; `F1` is the help-key
shortcut. Worksheet navigation keys and workspace switching are fixed; supported
menu/toolbar bindings (save, open, undo, redo, command palette, preferences,
export figure) can be consulted/rebound through the live MCP shortcuts tools and
persist in `shortcuts.json`.

## Graph types and plot styles

Graph types:

| Type | Behavior |
| --- | --- |
| Simple | One panel. |
| Stack | Vertical panels sharing X; optional Y delta waterfall offsets. |
| Stacked line | One panel with one band per layer; band pitch and normalized/absolute Y modes. |
| Double Y | One panel with a right-hand Y axis for plots marked Right. |
| X-Twin | Side-by-side panels sharing Y. |
| Grid | R×C panels with configurable rows, columns, and X/Y gaps. |

Plot styles:

| Family | Styles |
| --- | --- |
| 2D | line, scatter, line+symbol, bar, area, step, errorbar |
| Statistical | box (rendered as Box + points; `box + points` alias accepted), violin |
| Z/colour | color-mapped scatter, heatmap, contour |
| 3D (native Rust Scene2D projection and export; no PyVista UI) | 3d scatter, 3d surface |

Grouped statistical plot fields: `group` (grouping column), `show_points`,
`show_n`, `show_outliers`, `whisker` (default 1.5×IQR), `missing_groups`
(`omit_report`/`include`), `stats_test` (`welch_holm`), `significance`,
`show_stats_table`, `box_opacity`, `palette` (`colorblind-8`).

Matrix/render fields on plots: `interpolation` (`none`/`nearest`/`bilinear`),
`origin` (`lower`/`upper`), `equal_aspect`, `show_colorbar`, `mask_hatch`.
3-D fit overlay fields: `fit_surface`, `fit_model` (`Gaussian + plane`),
`show_ci`, `residual_colors`, `surface_opacity`.

Date axis fields on a layer/panel: `x_timezone`, `x_date_format`,
`x_date_locale`, `x_tick_locator` (`auto`/`days`/`weeks`/`months`),
`missing_date_policy` (`skip_report`/`gap`/`zero`).

Composition/insets on a graph: `composition` (`template` = `1x1`/`1x2`/`2x2`/
`l-inset`, `width_mm`, `height_mm`, `dpi`, `snap_mm`, `show_guides`,
`clip_inset`), `insets[]` (`id`, `name`, `title`, `source_graph`,
`source_panel`, `linked_panel`, `x_mm`/`y_mm`/`w_mm`/`h_mm`, `x_min`/`x_max`/
`y_min`/`y_max`, `share_x`/`share_y`, `clip`, `show_axes`, `show_legend`),
`show_panel_labels`.

Line styles: solid, dash, dot, dashdot, longdash. Marker symbols include common
marker shapes with a symbol-size field. Plot properties include style, line
style, colour, colour/Z column, line width, symbol, symbol size, legend label,
area fill/opacity, Y axis side, and error columns.

Panel properties include title, X/Y/Y2/Z labels, label/title font family,
size/color, X/Y scale (linear/log), limits, legend visibility, Y-axis
visibility, Y mode (`absolute`/`normalized`), minor ticks, tick direction
(out/in/inout), plot theme, graph type, grid rows/columns, panel gaps, Y delta,
and band pitch. Figure layout overrides and drawings live in
`Graph.layout["wysiwyg"]` / `Graph.layout["drawings"]`; 3D views live in
`Graph.layout["view3d"]`.

## Analysis operations

| Area | Operations |
| --- | --- |
| Descriptive | N, mean, standard deviation, quartiles, skew, kurtosis, confidence interval, batch column summary |
| Correlation / histogram | Pearson/Spearman correlation, correlation matrix, configurable histogram |
| Regression | Linear, polynomial (degree 2–10), multiple regression via API; optional X fit region |
| Nonlinear fit | Exponential Decay, Exponential Growth, Gaussian, Log-Normal, Lorentzian, Power Law, Pseudo-Voigt, Sigmoid, Sinusoid, Step; optional Y error column, initial parameters via API, X fit region |
| Peaks | Position, height, prominence, distance, FWHM, optional area integration between prominence bases |
| Deconvolution | Gaussian or Lorentzian multi-peak fit; explicit or auto-detected centers; constant baseline |
| Slope / range | Linear slope between X bounds, intercept, R², slope standard error, Δy/Δx; annotate on graph |
| Signal | Savitzky-Golay, moving average, Butterworth low/high-pass, FFT spectrum, derivative, integrate, interpolate |
| Baselines | Polynomial, linear, ALS, rolling ball, rubber band, median |
| Statistics | Independent t-test, paired t-test, one-sample t-test, one-way ANOVA, Pearson/Spearman correlation, correlation matrix, histogram |
| Digitizing | Native form uses image and X/Y bounds; API/MCP add anchors, darkness threshold or colour isolation, tolerance, inversion, X range, aggregation, linear/log axes |
| Surface fit | Gaussian + plane 3-D surface fit with parameter error/CI95, R², RMSE, residual signs, fit grid and CI grid (`surface_fit` tool) |
| Grouped statistics | Per-group n/mean/median/quartiles/whiskers/outliers; Welch t-tests with Holm step-down p-values and significance brackets |
| Recipes v2 | Ordered multi-step recipe documents + built-in library/templates; validation, progress/cancel, batch over sheets; legacy single-operation recipes still supported |
| Batch | Batch import, batch statistics, batch tool over sheets; headless batch recipe/report helpers via core API |

Analysis results can add curves back as columns or plot them on the active
graph; reports can annotate graphs and export tables. Provenance records
analysis entries.

## Range selection, formulas and composition

- **Shared selection** (`core.selection`): `select_rows(sheet, start, end)`,
  `select_x_range(project, source, x, y, x_min, x_max)`, `selection_analysis`,
  `apply_selection_result`. Selection carries stable `row_ids` from the
  worksheet (`source_row`) plus X/Y bounds and linked views. Bridge methods:
  `selection.set_range`, `selection.set_rows`, `selection.clear`,
  `selection.action` (`fit`/`slope`/`stats`/`copy`, `apply` optional).
- **Formula evaluator** (`core.model.formula`): column names, positional `C1`
  aliases and spreadsheet letters; relative `A12` references broadcast from
  `Column.formula_anchor_row`, `$A$12` pins a row; missing policies `propagate`
  and `zero`; cycle/error state stored on the worksheet
  (`formula_errors`, `formula_cycles`, `formula_ms`). Bridge methods:
  `worksheet.formula` (accepts `anchor_row`, `auto_recalculate`,
  `missing_policy`), `worksheet.formula_options`, `worksheet.revert_formula`,
  `worksheet.recalculate`.
- **Composition:** bridge methods `graph.add_inset`, `graph.update_inset`,
  `graph.remove_inset`, `graph.compose`; export uses the same panel/inset tree
  in native SVG and matplotlib.

## Import and export formats

| Direction | Formats |
| --- | --- |
| Import workbooks/sheets | `.csv`, `.tsv`, `.txt`, `.dat`, `.xlsx`, `.xlsm`, `.parquet`, `.h5`, `.hdf5`, `.nc`, `.opj`, `.opju`, `.ogw`, `.ogg`, `.ogm` (and Unicode/window variants `.ogwu`, `.oggu`, `.ogmu`); custom formats through `register_importer` |
| Export worksheets | CSV |
| Export graphs (native UI) | SVG, PNG, JPG/JPEG, TIF/TIFF directly; PDF, EPS (and PS) through `rsvg-convert` |
| Export graphs (Python core / CLI / MCP) | PDF, SVG, EPS, PNG, TIF/TIFF, JPG/JPEG via matplotlib |
| Project files | `.rsproj` (zip with `project.json` and `arrays/*.npy`, format version 3); backup `.rsproj.bak`; autosave recovery under state directory |
| Style templates | `.rstpl`/`.gmtemplate` or JSON-compatible template (`graphmatrix-graph-template`) |
| Recipes | JSON (`graphmatrix-recipe` format) |
| Analysis bundles | bridge UI export writes zip with `project.py`, `project.json`, `manifest.json`; core `export_analysis_bundle` writes project, CSV data, figures, `reproduce.py`, `methods.md`, `provenance.json` |

Delimited import handles UTF-8 with Latin-1 fallback, delimiter/header
detection, skipped preamble rows for supported paths, missing values, ragged
rows, duplicate headers, `Name (units)` headers, and empty/binary file
rejection. Legacy `.xls` is rejected with instructions to save as `.xlsx`.
Origin import converts workbooks, column metadata/designations, and graphs.
Custom importers register through `graphmatrix.core.io.importer.register_importer`.

## Preferences

Preferences are stored in `<config>/graphmatrix/preferences.json`; recent
projects in `recent.json`; shortcut overrides in `shortcuts.json` (POSIX
`$XDG_CONFIG_HOME` or `~/.config`; Windows `%APPDATA%` where applicable).

| Preference | Default | Location |
| --- | --- | --- |
| Export directory | empty (`export` fallback) | Preferences |
| Canvas theme | `classic-dark` | Preferences |
| UI zoom (%) | `100` (clamped 50–200) | Preferences |
| UI refresh rate | Native (0 = display refresh; 30/60/90 selectable) | Preferences |
| Autosave | on; interval 5 minutes | Preferences |
| Legend background opacity | 80% | Preferences |
| Axis label gap | `8` px (0–40) | Preferences |
| Light chrome | off (dark) | Preferences / View |
| Wheel zoom zooms canvas | on | Preferences |
| Warn before discarding changes | on | Preferences |
| Show data readout on hover | off | Preferences |
| Plot theme | `Precision Instrument` | Preferences/core tables |

Sidecar preferences (`prefs.get`/`prefs.set`) overlap these keys and are kept in
the bridge runtime/session.

## Live data, brushing, versions, plugins

- **Live data** reads a delimited source into the target worksheet and marks the
  feed running/session state; it is not persisted in `.rsproj`. Continuous
  polling/tailing is not yet implemented in the native sidecar;
  `graphmatrix.core.live.LiveFileSource` provides headless tail logic.
- **Linked brushing** shares row selection between sheets and figures: row tint
  in worksheets, ring overlay on plotted points, click a point to select its
  row; view state only, not serialized/undoable.
- **Project versions** are stored in the project file. Restore replaces current
  data and graphs; delete removes a named snapshot; MCP summaries include
  versions.
- **Plugins** are Python modules under `graphmatrix.plugins` exposing
  `register(context)`; the loader reports failures without stopping headless
  code. The native GPUI UI does not currently expose a Plugins menu; custom
  importers are registered through `register_importer`. See
  [scripting](scripting.md).

## Environment and state

| Variable | Purpose |
| --- | --- |
| `GRAPHMATRIX_GPUI` | Explicit path to the `graphmatrix-gpui` binary used by the Python launcher. |
| `GRAPHMATRIX_PYTHON` | Interpreter to use when the Rust app spawns the Python sidecar from a source checkout. |
| `GRAPHMATRIX_BRIDGE` | Explicit path to a bundled `graphmatrix-bridge` sidecar executable. |
| `GRAPHMATRIX_RESOURCE_DIR` | Directory searched for a bundled sidecar executable. |
| `GRAPHMATRIX_NO_BRIDGE` | Set `1`/`true` to disable the sidecar for UI development (mutations unavailable; shows disconnected state unless `--demo`). |
| `GRAPHMATRIX_DEMO` | Set `1`/`true` for explicit demo/screenshot snapshot mode (equivalent to `--demo`). |
| `GRAPHMATRIX_RSVG` | Explicit path to `rsvg-convert` for native PDF/EPS export. |
| `GRAPHMATRIX_LOG_LEVEL` | Python logging level, e.g. `DEBUG`; logs to state-dir file and stderr warnings. |
| `GRAPHMATRIX_SIDECAR_IPC` | Set `0` to disable the sidecar's live IPC endpoint. |
| `XDG_STATE_HOME` | POSIX base for `graphmatrix/` logs, autosave recovery, and `ipc-*` socket/endpoint files (default `~/.local/state`). |
| `XDG_CONFIG_HOME` | POSIX base for `graphmatrix/` preferences, recent projects, shortcuts, and scripts (default `~/.config`). |
| `CARGO_TARGET_DIR` | Cargo target directory searched by the launcher for `graphmatrix-gpui`. |
| `QT_QPA_PLATFORM` | Legacy Qt variable printed by `graphmatrix doctor` output; **ignored** by the native UI. Do not set it as an app instruction. |

State/config paths:

- POSIX state: `<state>/graphmatrix/` with `graphmatrix.log`, autosave recovery
  files, and `ipc-<pid>.sock` / `ipc-<pid>.json` endpoint files for the sidecar
  live bridge. On Windows the endpoint is `ipc-<pid>.json` describing a
  token-protected `127.0.0.1` loopback port.
- POSIX config: `<config>/graphmatrix/` with `preferences.json`, `recent.json`,
  `shortcuts.json`, and `scripts/`.
- Windows: Rust config uses `%APPDATA%\graphmatrix`; Python state/log paths use
  `Path.home()` conventions (`~/.local/state/graphmatrix` unless overridden).

## Known limitations

See [Diagnostics and limitations](troubleshooting.md) and
[GPUI limitations](GPUI.md#current-limitations) for the canonical list. In
short: the sidecar includes a cancellable async scheduler and `snapshot.delta`
for long operations, while the Rust UI still applies full snapshot sections for
some refreshes; full JSON snapshots have a 64 MiB frame limit; native vs
matplotlib export differs in typography/features and PDF/EPS require
`rsvg-convert` from the native UI; 3D uses an orthographic projection; live IPC uses a
Unix socket on POSIX and a token-protected loopback port on Windows; no plugin
menu, continuous live tailing, CMYK output, or graph insets; NumPy-backed columns; and signing/notarization work for installers.
Origin `.opj`/`.opju` import and model-subset export are supported (see
[COMPATIBILITY](COMPATIBILITY.md) and [EXPORT](EXPORT.md)).
