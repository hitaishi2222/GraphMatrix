# Using GraphMatrix

## Launch

```bash
PYTHONPATH=src python -m graphmatrix
```

The window has a **Project Explorer** (left), a **Properties** inspector (below it),
a tabbed workspace (center), the **Graph Editor** (right, it appears with the first
graph you open), and a **Python Console** (bottom, hidden by default). The status bar
names the open object on its right.

An empty project opens on the **Welcome** page: import or drop a data file, add the
sample dataset, add an empty graph, or pick a **recent project** — the last five
projects you opened or saved are listed there and under **File → Open Recent**, and
entries whose file disappeared are dropped automatically.

To **rename** the project, a workbook, a worksheet, or a graph, right-click it in the
Project Explorer → **Rename…**, or select it and press **F2** (the Properties
inspector's **Name** field is editable too). Renaming a workbook or worksheet
rewrites the data references used by any graph built on it, so existing plots keep
working; every rename is a single undoable step. Renaming a **column** also updates
the plots that use it. **Edit → Delete Selected Object** (or `Del` in the Project
Explorer) deletes a graph, workbook, sheet or column; if a graph reads that data you
are asked first.

## The workflow

### 1. Get data in

- **File → Import Data…** (Ctrl+I): CSV/TSV/TXT/DAT, Excel (.xlsx), Parquet, HDF5/NetCDF.
  Text files open an **import preview** where the encoding, delimiter, header row and
  skipped preamble rows can be corrected before the data enters the project.
- **Drag and drop** data files (or a `.rsproj`) onto the window.
- **Data → Add Sample Data**: drops a sine wave into the selected worksheet.
- **Tools → Batch Import…**: import many files at once (one undoable step).

Columns are typed (`X`, `Y`, `YErr`, `Z`, `Label`, `Group`, `Date`, `Text`). Importers
infer types; first numeric column becomes X, the rest Y. A header written as
`Name (units)` round-trips through CSV.

### 2. Edit the worksheet

Double-click a cell to edit (the change is undoable). Click the **+** button just to
the right of the last column header to append a column. Right-click a **column
header** for rename / units / comment / type / decimal places / **formula** / fill with
values / insert / delete. Right-click a **row number** for insert/delete rows, or
right-click a **cell**
for the same row/column actions plus **copy / cut / paste** cell blocks
(Ctrl+C / Ctrl+X / Ctrl+V; a paste is a single undo step). Drag a column header to
**reorder** columns.

Row and column shortcuts (also in **Data → Rows and Columns**):

- `Ctrl+Alt+N` — add a row at the end
- `Ctrl+Alt+C` — add a column at the end
- `Ctrl+Alt+=` — insert row(s) above the selection
- `Ctrl+Alt+-` — delete the selected row(s)
- `Ctrl+Alt+Shift+-` — delete the selected column(s)
- `F2` — rename the selected column

Formulas reference columns by name and use numpy functions, e.g. `sin(X1) + 2`,
`Y1 * exp(-X1/3)`, `log(Y1)`. They are sandboxed — no arbitrary code execution.

**Fill Column with Values…** (column header menu) generates a column instead of
typing it: `start`, `stop` (**included**) and `step` make a range — 0, 1, …, 10 for
`0 / 10 / 1` — and an expression of **x** transforms it: `x` is the default, so the
column is filled with the range itself, while `x**2`, `2*x+1` or `sin(x)` fill it
with the transformed values. Other columns can appear in the expression too (`x + Y1`). A live preview
shows the count, the first values and any error; one **Fill** is a single undo step.

### 3. Graph it

- **Data → Add Graph** creates a graph and auto-plots the first X/Y pair.
- **Graph → Add Plot to Active Graph…** chooses source sheet, X, Y, Y error, style.
  Tick **Plot every Y column** to add all Y columns of the sheet in one step. The
  **Plots** list's right-click menu renames, moves or removes a layer; **Add Layer** on
  a Simple graph switches it to a Stack so the new panel is visible.
- **Drag a column** from the Project Explorer onto a graph to plot it (an X column
  pairs with the sheet's first Y; a Y column with the first X).
- **Right-click a column header**, or select a whole column in the grid and
  right-click it → **Plot “Column”**, to graph it against its partner X/Y. If no
  graph is open, one is created for you.
- The graph sidebar edits plot style/**line style (solid/dash/dot/dashdot/longdash)**/
  color/symbol/**Y axis (left/right)** and axis scale/labels/limits/**Y2 label**/legend.
  Its **Plots**, **Plot Properties** and **Reference Lines** sections fold away when
  you click their header, so the one you are working in can take the whole dock.
- **Graph → Add Annotation…** places a text label; **Graph → Save/Apply Style
  Template…** copies a graph's whole look onto another graph.
- **Reference lines** — **Graph → Add Reference Line…** (or the sidebar's **Add H-line**
  / **Add V-line**) draws a horizontal or vertical guide at a chosen value with its own
  color, width, dash style, and optional label. Lines belong to a layer and are
  undoable; they appear in exports too.
- **Data readout** — **Graph → Data Readout (Hover)** (or the canvas toggle) shows a
  crosshair plus the nearest data point's series, `x`, and `y` under the mouse. The
  readout is drawn in the corner of the figure by the canvas overlay, so it is
  interface, not figure content: it never appears in exported figures.
- **Canvas tools** — a small floating toolbar in the top-right corner of every graph
  offers **zoom in**, **zoom out**, **fit** (reset the panel to the data's limits),
  a **grid** switch and the **data readout** switch. The grid is off by default; the
  switch is saved with the graph, and the export dialog has its own **Grid lines**
  checkbox (off by default). The strip fades out when the pointer leaves the figure.
  Like the readout, it is a widget and never reaches an exported file.
- **Panel marker** — in a grid, a stack or an X-twin, the panel you are editing is
  framed in the figure and named in the corner ("Panel 2 / 4"). Selecting a series in
  the **Plots** list jumps the marker to that series' panel, so the sidebar and the
  figure always agree.
- Styles: line, scatter, line+symbol, bar, area, step, error bar. Multi-layer and
  **dual Y axis** supported. Large series are downsampled automatically while panning.
- **Journal presets** — **Graph → Journal Preset** applies a publisher's figure size
  and typography (Nature, Science, APS, IEEE — single & double column) to the active
  graph: it restyles the plots' line widths and marker sizes and records the preset so
  the exporter uses the matching font sizes and default dimensions. Undoable.
- **Plot theme** — the **Plot theme** combo in the graph sidebar sets the canvas
  colours of that graph (Follow app theme, Classic light/dark, Seaborn, Earth,
  Monochrome, Publication). The export follows the same theme, so the file looks like
  the preview. A journal preset always exports on white paper.
- **Export — what you see is what you get.** The exporter reuses the canvas
  renderer: same background, foreground, grid, title, legend and axis labels. The
  exported file is exactly the requested size in millimetres (no hidden cropping), and
  exporting from the window keeps the on-screen proportions of the figure.

#### Graph layout types

Use **Graph → Graph Type**, the graph-type button on the toolbar (the icon
shows the current template), the right-click
menu on a graph in the Project Explorer, or the **Properties** inspector to switch
between:

- **Simple** — one plot frame.
- **Stack** — layers stacked vertically, sharing X. New stack graphs start with two
  panels; **Graph → Add Layer** adds more. **Y delta** shifts each successive panel's
  data (waterfall-style).
- **Stacked line** — one frame with one *band* per layer: the curves share the X
  axis and each is drawn in its own band, one above the other. Use it when the
  curves have the same X but wildly different magnitudes, and you want to read the
  trends rather than the absolute values. **Band pitch** sets the distance between
  two bands.
- **Double Y (2Y)** — one frame with a secondary right axis; set a plot's **Y axis**
  to *Right* in the plot sidebar.
- **X-Twin** — layers side by side, sharing Y.
- **Grid** — an R×C grid of panels; set **Grid rows/columns** and **Panel gap X/Y**.

The sidebar's **Axes → Layout** tab and the Properties inspector only enable the
fields that apply to the current type. Type changes are undoable and never delete
layers or plots; the Project Explorer labels each graph with its type, e.g.
`Graph1  [Stack (vertical panels)]`.

**Axes → Ticks → Y axis → Hide** removes a panel's Y axis line, ticks, and labels.
It is handy for stacks where the traces should read as clean waveforms; legends
are drawn per panel after the plots. All changes are undoable.

#### Y mode: the trend instead of the absolute value

**Axes → Scales/Range → Y mode** decides how a layer's Y values are drawn:

- **Absolute** — the values are drawn as they are.
- **Normalized (0-1)** — the layer is scaled to 0–1 over its own range, so the
  *shape* of the curve can be read whatever the absolute values are. The
  worksheet data is never changed; only the drawing is.

A layer with a **log** Y scale always keeps its own values (the log scale is the
point of such a layer), so it is drawn on a log-transformed vertical scale and its
band is as tall as the data's log range. A flat series (no range at all) is drawn
flat at the bottom of its band instead of dividing by zero, and missing values are
left as gaps.

In a **Stacked line** figure the Y mode decides the band: a normalized layer fills
its band from 0 to 1, an absolute layer is drawn at its own values. The Y axis of
such a figure keeps its line and its ticks but drops the numbers, because the
bands are relative — hovering a point still reports the real worksheet value.

The mode is per layer, so a figure can mix a normalized curve with an absolute
one. It is undoable, saved with the project, and can be set through the scripting
API (`y_mode`) and the MCP tools (`live_set_property`).

### 4. Analyze

Everything is under **Analyze**:

- **Descriptive Statistics** — N, mean, std, quartiles, skew, kurtosis, CI.
- **Regression** — linear and polynomial.
- **Nonlinear Fit** — 9 built-in models (Gaussian, Lorentzian, exponential decay/growth,
  sinusoid, power law, sigmoid, step, log-normal) via lmfit, reporting parameters ±
  standard error, R², χ², AIC/BIC.
- **Peak Analysis** — peak positions, heights, prominence, FWHM.
- **Peak Deconvolution** — fit a sum of overlapping Gaussian or Lorentzian peaks
  (give approximate centres, or leave blank to auto-detect) with a constant baseline.
- **Slope / Range Fit** — linear fit of a series between two X values, reporting slope,
  intercept, R², the slope's standard error, and Δy/Δx over the window. The report can
  **Annotate on graph**, writing `slope = … (R² = …)` as an undoable text label.
- **Signal Processing** — FFT, Savitzky–Golay / moving-average smoothing, Butterworth
  filters, derivative, integration, interpolation, and **baseline correction**
  (polynomial, linear, ALS, rolling-ball, rubber-band, median). Baseline results return
  both the fitted `Baseline` and the `Corrected` signal.
- **Statistics** — t-tests, one-way ANOVA, Pearson/Spearman correlation, histogram.
- **Digitize Curve from Image** — recover `(x, y)` points from a picture of a plot.
  Load a PNG/JPEG/TIFF, click the four calibration anchors in order (X1, X2, Y1, Y2 —
  two points per axis, each mapping a pixel coordinate to a data value; the pixel
  spinboxes let you nudge them), then **Extract**. Choose a darkness threshold, flip it
  for light-on-dark traces, restrict the X range, or tick **Isolate colour** and give a
  hex colour + tolerance to pull one trace out of a busy figure. The result adds to the
  project like any other analysis curve. Set **X/Y axis scale** to `log` for a log axis
  (anchors stay in data units; log anchors must be positive). Both anchor pixels _and_
  values must differ, and extracting with no curve ink inside the calibrated span is an
  error naming the span and threshold/colour tried — never a silent empty result.

Every report can push its **curves back into the project**: "Add as columns" (undoable)
or "Plot on active graph" (adds the curve as columns and a plot).

### 4b. Reproducibility

- **Tools → Analysis Methods…** shows a plain-language methods write-up: data imports,
  analysis runs (with their summaries), and notable operations, in order.
- **Export → Export Project as Python Script…** writes a script that rebuilds every
  workbook and graph through the console API.
- **Export → Export Analysis Bundle…** writes a folder containing the project,
  `data/*.csv`, `figures/*`, `reproduce.py`, `methods.md`, and `provenance.json` — the
  whole piece of work, reproducible and documented.

### 5. Export

- **Export** on the toolbar (next to **Import**, Ctrl+E) exports the active graph with
the same settings as the menu item below; it is greyed out until a graph is open.
- **Export → Export Active Graph…** — PDF/SVG/EPS (vector, font-embedded) or
  PNG/TIFF (raster) at a chosen size in mm and DPI. Dual-axis and annotations included.
- **Export → Export All Graphs…** — batch export every graph in the project to a folder.
- **Export → Export Worksheet as CSV…**
- **"Match on-screen proportions"** (in the export dialog, on by default) makes the
  file look exactly like the preview: it takes the shape of the figure on screen and
  scales the typography, line widths and markers with the page, so nothing is
  re-proportioned. Turn it off for print-sized figures with standard point-sized
  typography (or pick a journal preset, which always uses its own sizes).

### 6. Automate

- **Tools → Command Palette…** (`Ctrl+Shift+P`) — fuzzy-search every action and run it.
- **Tools → Python Console**: a live Python REPL scoped to your project.
- **Tools → Record Macro** → make edits → **Save Recorded Macro…** writes a runnable
  script. **Tools → Run Script…** replays it.
- **Tools → Batch Analysis (Recipe)…**: pick a recipe (JSON) and many data files; each
  file is imported, analyzed, and gets a text report + a figure in the output folder.

## MCP server

Install the optional extra (`pip install "graphmatrix[mcp]"`). The server is
started by the *client* (Pi, Claude Desktop, …), so GraphMatrix itself has no
server UI to configure:

```bash
graphmatrix-mcp                                   # stdio (the usual setup)
graphmatrix-mcp --transport http --port 8765     # a shared, persistent endpoint
```

Client config:

```json
{ "mcpServers": { "graphmatrix": { "command": "graphmatrix-mcp" } } }
```

```json
{ "mcpServers": { "graphmatrix-live": { "url": "http://127.0.0.1:8765/mcp" } } }
```

#### The live bridge

Every running window listens on a local Unix socket
(`~/.local/state/graphmatrix/ipc-<pid>.sock`). That bridge is what the *live*
tools use to edit the open project — it is part of the application, independent
of the MCP server, and it needs no configuration. The window also registers
itself in `~/.local/state/graphmatrix/instance.json` at startup so assistants
can find it.

#### Driving the open window from an assistant

When GraphMatrix is already running, an assistant should use the *live* tools
instead of `run`: they act on the project in the window, so results are visible
immediately and remain undoable.

1. `live_describe` — find the data. It lists every worksheet with its typed
   columns, the plottable X/Y pairs, every graph with its panels and series,
   and the graph templates (`simple`, `stack`, `stack-line`, `double-y`,
   `x-twin`, `grid`) and plot styles this build supports.
2. `live_add_data` — when no data exists yet, create a sheet directly:
   `columns=[{"name": "X", "type": "X", "generate": {"kind": "linspace", "start": 0, "stop": 10, "count": 41}}, {"name": "Y", "type": "Y", "generate": {"kind": "sin", "count": 41}}]`.
3. `live_create_graph` — make the figure:
   `name="Stacked", graph_type="stack", panels=2, source="Measurements/Run1", x="X", y="Oscillation", style="line"`.
   The graph opens as a tab straight away.
4. `live_add_plot` — fill the remaining panels:
   `graph="Stacked", source="Measurements/Run1", x="X", y="Counts", panel=2, replace=True`.
   `panel` is 1-based, `replace=True` clears the panel first, and
   `y_axis="right"` puts the series on a double-Y graph's second axis.
5. `live_set_property` — label it: `graph="Stacked", key="x_label", value="time (s)"`.
6. `live_export` / `live_save` — write the figure out or persist the project.

`live_run` is still there for anything the high-level tools do not cover: it
executes Python against the same live project through the same command stack.

Digitizing is available headlessly too, without clicking anchors: the MCP tools
`digitize` (session project) and `live_digitize` (open window) take
`image_path`, `x_anchors`/`y_anchors` as `[[pixel, value], [pixel, value]]`
(rows grow downward), plus optional `threshold`/`invert`, `color` (RGB list or
`'#rrggbb'`) + `tolerance`, `x_start`/`x_end`, `aggregate`, and `x_scale`/`y_scale`
(`'linear'` or `'log'`). They return the summary and recovered points, store the
curve as columns, and — with `graph=` — plot it as `Digitized` on that graph for
an overlay check. The same arguments work through `api.digitize(...)`, a
`digitize` recipe, and a pipeline step (`graphmatrix run pipeline.yaml`):

```yaml
steps:
  - digitize:
      image: panel.png
      x_anchors: [[102, 0.1], [880, 10]]
      y_anchors: [[640, 0.001], [80, 1]]
      y_scale: log
      graph: BTDF            # optional overlay
```

#### Analysis recipes

A recipe records _what_ to compute (not the data), so it can be re-run anywhere:

```python
from graphmatrix.core.recipes import Recipe, run_recipe, save_recipe

recipe = Recipe("fit", {"model": "Exponential Decay"}, label="exp decay")
r = run_recipe(recipe, x, y)  # x, y from anywhere
save_recipe(recipe, "exp.json")  # batch it via Tools → Batch Analysis
```

Supported operations: `descriptive`, `regression`, `fit`, `peaks`, `deconvolution`,
`signal`, `slope`, `digitize` (params name the image and anchors instead of taking
x/y; see the headless digitizing note above). A `signal` recipe can name a baseline, e.g.
`Recipe("signal", {"operation": "Baseline (ALS)", "lam": 1e6})`, and a `slope` recipe
takes optional `x0`/`x1` bounds.

## Scripting examples

The console exposes `api` (a `GraphMatrixAPI`), `project`, `np`, `numpy`, `scipy`, plus the
model classes. Scripted changes go through the same commands as the GUI, so they are
undoable.

```python
# Build a workbook and plot it
api.add_workbook("Demo")
api.add_worksheet("Demo", "Sheet1")
x = np.linspace(0, 10, 300)
api.add_column("Demo/Sheet1", "X1", "X", data=x, units="s")
api.add_column("Demo/Sheet1", "Y1", "Y", data=3 * np.exp(-x / 2) + 0.1)
api.add_graph("Fit", "Demo/Sheet1", "X1", "Y1")

# Fit and inspect
r = api.fit("Exponential Decay", "Demo/Sheet1", "X1", "Y1")
print(r.to_text())

# Add the fitted curve back as columns
fitx, fity = r.curves["Fit"]
api.add_column("Demo/Sheet1", "Fit_X", "X", data=fitx)
api.add_column("Demo/Sheet1", "Fit_Y", "Y", data=fity)

# Persist
api.save("demo.rsproj")
```

Figure-as-code and reproducible bundles are one call each:

```python
from graphmatrix.core.code_export import project_to_script
from graphmatrix.core.report import export_analysis_bundle

print(project_to_script(project))  # a script that rebuilds the project
export_analysis_bundle(
    project, None, "bundle"
)  # data/ + figures/ + reproduce.py + methods.md
```

The digitizer is also importable (pixel anchors → data values):

```python
from graphmatrix.core.analysis.digitize import digitize_curve

result = digitize_curve(
    "scan.png",
    x_anchors=((60, 0.0), (740, 10.0)),  # (pixel, value) × 2 for the x axis
    y_anchors=((560, 0.0), (60, 5.0)),  # (pixel, value) × 2 for the y axis
)
x, y = result.curves["Digitized"]
```

Pass `x_scale="log"` / `y_scale="log"` for a log axis (anchors stay in data units
and must be positive). Both anchor pixels and values must differ, and finding no
curve ink inside the calibrated span raises a `ValueError` naming the span and the
threshold/colour tried — it never returns a silent empty curve.

## Appearance / themes

**View → Theme** (or the **Theme** dropdown on the toolbar) switches between six
presets. The choice is remembered between runs.

| Preset                     | Colour scheme | Design                                              |
| -------------------------- | ------------- | --------------------------------------------------- |
| **Classic Dark** (default) | dark          | neutral, square-ish                                 |
| **Classic Light**          | light         | neutral, square-ish                                 |
| **Modern Dark**            | dark          | deeper surfaces, indigo accent, rounded and compact |
| **Modern Light**           | light         | airy surfaces, indigo accent, rounded and compact   |
| **shadcn Dark**            | dark          | flat neutral surfaces, near-white primary, 10px radii |
| **shadcn Light**           | light         | flat neutral surfaces, near-black primary, 10px radii |

The design language ("classic", "modern", or "shadcn") and the colour scheme are
independent, so the plot canvas, axes, legends, and annotations are recoloured to
match whichever preset is active. The shadcn presets are the shadcn/ui token set
(`background`/`foreground`/`muted`/`border`/`primary`) and stay monochrome — the
selected series keeps a legible ring in the canvas instead of a colour.

## Keyboard shortcuts

| Action                     | Shortcut                 |
| -------------------------- | ------------------------ |
| New project                | Ctrl+N                   |
| Open project               | Ctrl+O                   |
| Save project               | Ctrl+S                   |
| Save project as            | Ctrl+Shift+S             |
| Import data                | Ctrl+I                   |
| Close tab                  | Ctrl+W                   |
| Next / previous tab        | Ctrl+Tab / Ctrl+Shift+Tab |
| Copy / Cut / Paste (cells) | Ctrl+C / Ctrl+X / Ctrl+V |
| Undo / Redo                | Ctrl+Z / Ctrl+Shift+Z    |
| Rename selected item       | F2                       |
| Export active graph        | Ctrl+E                   |
| Command palette            | Ctrl+Shift+P             |
| Preferences                | Ctrl+,                   |
| All keyboard shortcuts     | F1                       |
| Zoom in / out / fit panel  | Ctrl+= / Ctrl+- / Ctrl+0 |
| Quit                       | Ctrl+Q                   |

**Help → Keyboard Shortcuts…** (F1) lists every command with its key, and the list
can be filtered as you type. On macOS the `Ctrl` keys are the Command key and
`F1` is the platform's help key.

## Preferences

**View → Preferences…** (Ctrl+,) holds the settings that are yours to choose:

| Tab         | Setting                                                     |
| ----------- | ----------------------------------------------------------- |
| Appearance  | Theme (the same six presets as View → Theme)                 |
| Worksheet   | Decimals of newly created columns                            |
| Canvas      | `Ctrl` + wheel zoom, and the renderer (matplotlib or pyqtgraph) |
| Graph       | Layout template used by Data → Add Graph                     |
| Export      | Default file format, resolution (DPI) and size in millimetres |
| General     | Unsaved-change prompt and autosave interval                  |

The values are stored with the theme preset and are remembered between runs.
**Restore Defaults** puts every setting back to its original value. The window size,
dock arrangement and expanded folders are saved when the window closes;
**View → Reset Layout** puts them back to their defaults.

## Zooming a graph

Every graph panel has a small tool strip above the figure with **zoom in**,
**zoom out**, **fit**, the **grid** switch and the **data readout** switch. The
percentage next to
them shows how much of the data the panel shows (100 % is the full range);
clicking it fits the data again. The same three commands are on the keyboard
(`Ctrl+=`, `Ctrl+-`, `Ctrl+0`) and act on the panel that is being edited, so a
stack or a grid zooms one panel at a time. `Ctrl` + mouse wheel zooms around
the pointer.

## Project files

`.rsproj` is a zip archive: `project.json` (manifest) plus `arrays/*.npy` for numeric
column data. It is inspectable and versioned, and does **not** try to read Origin's
`.opj`/`.opju` format. Saving is atomic: a temporary file is written first and the
previous good copy is kept as `<name>.rsproj.bak`; if the project cannot be opened,
GraphMatrix offers that backup. Autosave writes `<name>.rsproj.autosave` while there
are unsaved changes and offers to recover it on the next open.
