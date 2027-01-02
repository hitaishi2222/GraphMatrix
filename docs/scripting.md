# Scripting and plugin API

GraphMatrix exposes a Qt-free Python core. The native GPUI **Console**, macros,
headless pipelines, CLI, MCP sessions, and the sidecar bridge all use the same
objects and commands in `graphmatrix.core`.

The Python core is the scientific/project-model authority; Rust owns the GPUI
UI. Scripted changes go through `GraphMatrixAPI` and the `CommandStack`, so
they are undoable and recorded in the timeline/provenance. See
[SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md) before running scripts from untrusted sources:
console/script/MCP execution is arbitrary Python with your user privileges.

## Console namespace

**Console** workspace and **Tools → Record macro** provide:

| Name | Value |
| --- | --- |
| `api` | `GraphMatrixAPI` bound to the open project and command stack |
| `project` | current `Project` |
| `np`, `numpy`, `scipy`, `math` | scientific libraries |
| `Project`, `Workbook`, `Worksheet`, `Column`, `ColumnType` | model classes |
| `Graph`, `Layer`, `PlotSpec`, `PlotStyle`, `AxisScale` | graph model classes |
| `ReferenceLine`, `Annotation`, `LINE_STYLES` | graph style helpers |

Console execution is dispatched off the sidecar's main RPC lock so **Stop** can
interrupt. Long-running output is returned to the UI transcript. Console
scripts are saved under `<config>/graphmatrix/scripts/`.

## GraphMatrixAPI

| Method | Purpose |
| --- | --- |
| `new_project(name)` | Replace the current project contents in place. |
| `add_workbook(name)` / `add_worksheet(book, name)` | Create workbooks and sheets. |
| `add_column(source, name, type, data, units, comment, mask)` | Add a typed column. |
| `import_data(path, book_name=None)` | Import a workbook from disk (including Origin files). |
| `add_graph(name, source, x, y, ...)` | Create a graph and optional first plot; `strict=True` rejects missing data columns. |
| `create_graph(name, **kwargs)` | Create any graph template with full keyword options (`graph_type`, `panels`, `rows`, `cols`, `source`, `x`, `y`, `style`, `legend`, `yerr`, `xerr`, `z`, `cmap`, ...); `strict=True` rejects missing columns. |
| `set_graph_type(graph, type, panels, rows, cols)` | Change a graph template. |
| `set_property(graph, key, value, panel=1)` | Set a graph or panel property (validated keys; see `core.scripting.graphs`). |
| `add_plot(graph, source, x, y, style, legend, z, cmap, panel, y_axis, ...)` | Add a series to a panel; `strict=True` validates source/error columns before changing the graph. |
| `update_plot` / `remove_plot` / `add_layer` / `remove_layer` / `move_layer` | Edit graph structure. |
| `sheet(source)` / `graph(name)` / `column(source, name)` | Resolve objects by name. |
| `describe_project()` | Machine-readable map of data, graphs, and capabilities. |
| `describe(source, column)` | Descriptive statistics for one column. |
| `fit(model, source, x, y, yerr, p0, x_min, x_max)` | Nonlinear fit with lmfit. |
| `linear_fit` / `polynomial_fit` | Regression with optional X window. |
| `find_peaks(source, x, y, **kwargs)` | Peak detection with optional integration. |
| `batch_stats()` | Summary statistics for every numeric column. |
| `digitize(image_path, x_anchors, y_anchors, **kwargs)` | Digitize a curve into columns. |
| `save(path)` / `load(path)` | Save or replace the current project. |
| `undo` / `redo` / `undo_to(step)` | Command-stack history control. |

Example:

```python
import numpy as np

api.add_workbook("Demo")
api.add_worksheet("Demo", "Sheet1")
x = np.linspace(0, 2 * np.pi, 200)
api.add_column("Demo/Sheet1", "X", "X", data=x, units="rad")
api.add_column("Demo/Sheet1", "Y", "Y", data=np.sin(x))
api.add_graph("Signal", source="Demo/Sheet1", x="X", y="Y", style="line")
api.set_property("Signal", "y_label", "amplitude")
```

`set_property` graph keys: `title`, `panel_gap_x`, `panel_gap_y`, `y_delta`,
`stack_offset`, `layout_rows`, `layout_cols`, `plot_theme`, `journal_preset`,
`title_font_size`, `title_color`. Panel keys: `x_label`, `y_label`, `y2_label`,
`z_label`, `x_scale`, `y_scale`, `x_min`, `x_max`, `y_min`, `y_max`,
`show_legend`, `show_y_axis`, `y_mode` (`absolute` or `normalized`),
`minor_ticks`, `tick_direction`, `label_font_size`, `label_font_family`,
`label_color`.

## Project model and versions

`Project` stores workbooks, graphs, and named versions. Version methods:

- `create_version(name, note="")` stores a snapshot without nested versions.
- `restore_version(name)` replaces current project content with the snapshot.
- `delete_version(name)` removes a snapshot.
- `rename_version(old, new)` validates and renames a snapshot.

`Project.save(path)` writes the atomic `.rsproj` archive (format version 3) and
`Project.open(path)` validates format version and archive structure.
`Project` also exposes `unique_name(name)`, workbook/graph lookup methods, and
`to_dict`/`from_dict` serialization used by the file format and reports.

## Graph templates and styles

`GraphType`, `PlotStyle`, and `LINE_STYLES` mirror the native UI:

- Graph types: `simple`, `stack`, `stack-line`, `double-y`, `x-twin`, `grid`
- Plot styles: `line`, `scatter`, `line+symbol`, `bar`, `area`, `step`,
  `errorbar`, `color-mapped scatter`, `heatmap`, `contour`, `3d scatter`,
  `3d surface`
- Line styles: `solid`, `dash`, `dot`, `dashdot`, `longdash`

`PlotSpec` also accepts `yerr`, `xerr`, `color`, `line_width`, `symbol`,
`symbol_size`, `legend`, `y_axis`, `z`, and `cmap`. Annotations use
axes-fraction coordinates (`x`, `y`, `color`, `size`). Reference lines store
orientation (`h`/`v`), position, color, width, line style, and label. 3D styles
store `view3d` in `Graph.layout`; the native UI renders them as interactive
orthographic projections without PyVista.

## Core analysis modules

| Module | Functions |
| --- | --- |
| `analysis.descriptive` | `summarize`, `summarize_columns`, `batch_summary` |
| `analysis.regression` | `linear_fit`, `polynomial_fit`, `multiple_regression` with `x_min`/`x_max` |
| `analysis.fitting` | `fit_model`, `fit_custom`, `available_models`; models: Exponential Decay, Exponential Growth, Gaussian, Log-Normal, Lorentzian, Power Law, Pseudo-Voigt, Sigmoid, Sinusoid, Step |
| `analysis.peaks` | `find_peaks_result` with prominence, distance, optional integration |
| `analysis.deconvolution` | `deconvolve`, `deconvolve_auto` for Gaussian or Lorentzian peaks |
| `analysis.ranged` | `slope_between` with optional X bounds |
| `analysis.signal` | Savitzky-Golay, moving average, Butterworth low/high-pass, FFT spectrum, derivative, integrate, interpolate; baseline correction: polynomial, linear, ALS, rolling ball, rubber band, median |
| `analysis.statistics` | independent, paired, and one-sample t-tests; one-way ANOVA; Pearson and Spearman correlation; correlation matrix; histogram |
| `analysis.digitize` | `digitize_curve`, `anchor_pairs` with linear or log axes, colour isolation, X range restriction |

`AnalysisResult` carries `tables`, `parameters`, `summary`, `curves`, `notes`,
and text output. The native UI can add curves back as columns or plot them on
the active graph, annotate the graph, or export result tables. The core
`export_origin(path)` writes `.opj`/`.opju` (workbooks, sheets, columns,
graphs). `export_graph` uses matplotlib; native UI export uses the Rust figure
exporter.

## Recipes

Recipes are reproducible ordered analysis workflows. The legacy single-operation
`Recipe` API (`descriptive`, `regression`, `fit`, `peaks`, `deconvolution`,
`signal`, `slope`, `digitize`) remains supported, and v0.2.0 adds
`RecipeDocument` v2:

```python
from graphmatrix.core.recipes import RecipeDocument, run_recipe_document

doc = {
    "name": "Damped response fit",
    "source": "Book1/Sheet1",
    "x": "X",
    "y": "Signal",
    "range": {"row_start": 42, "row_end": 118},
    "steps": [
        {"id": "fit", "tool": "fit", "label": "Peak fit",
         "params": {"model": "Pseudo-Voigt"}},
        {"id": "peaks", "tool": "peaks", "label": "Peak analysis",
         "params": {"prominence": 0.08, "distance": 6, "width": 0.1}},
        {"id": "stats", "tool": "descriptive", "label": "Statistics", "params": {}},
    ],
}

api.save_recipe(doc, persist=True)           # upsert in project.recipes
api.validate_recipe(doc)                     # schema + data validation
run = api.run_recipe(doc, apply=True)        # progress/cancel + provenance
```

`run_recipe_document(project, doc, progress=..., cancel=...)` returns step
states, `AnalysisResult`s, outputs, provenance entries and timing. Steps support
`linear`/`regression`, `fit`, `peaks`, `descriptive`, `slope`, `surface_fit`,
`signal` and `deconvolution`. `builtin_recipes()` provides the library and
templates; `run_recipe_batch` runs a recipe over multiple sheets. Saved recipes
and provenance persist in v4 projects and appear in exported bundles. Run from
the CLI with `graphmatrix pipeline run RECIPE.json --project PROJECT`.

`graphmatrix.core.batch.process_files` runs a callback over imported files.
`run_recipe_over_files` imports each file, runs a recipe, and writes a text
report and figure. Headless batch helpers do not require the GUI.

## 0.2.0 API additions

- **Formulas:** `set_column_formula(source, column, expression, anchor_row=...,
  auto_recalculate=True, missing_policy="propagate")`, `recalculate_formulas`,
  `set_formula_options`, `revert_formula`.
- **Dates:** `set_date_column(source, column, timezone=..., date_format=...,
  date_locale=...)`, `set_date_axis(graph_name, panel=0, timezone=...,
  tick_locator=..., missing_date_policy=...)`.
- **Selection:** `select_range(graph_name=..., panel=0, x_min=..., x_max=...` or
  `row_start`/`row_end`), `clear_selection()`, `selection_result(kind="fit"|
  "slope"|"stats"|"copy", apply=..., mode="both")`, `selection_fit/slope/stats`.
- **Grouped plots:** `add_plot(..., style="box"/"violin", group=...,
  show_points=..., show_n=..., show_outliers=..., significance=...,
  stats_test="welch_holm")` and `update_plot` with the same fields.
- **Composition:** `add_inset`, `update_inset`, `remove_inset`,
  `compose_figures(name, sources, template="l-inset", width_mm=...,
  height_mm=..., dpi=...)`, `set_composition`.
- **Matrix/NetCDF:** `import_netcdf(path, variable=..., x=..., y=...,
  time_index=..., missing_policy="mask_nan", as_matrix=True,
  preserve_metadata=True)`; matrix sheets plot with `add_plot(...,
  style="heatmap"/"contour"/"3d surface", x=coord_x, y=coord_y, z=value_var)`.
- **3-D fit:** `fit_surface(source, x, y, z, model="Gaussian + plane")`; plots
  enable the overlay with `fit_surface=True`, `show_ci=True`,
  `residual_colors=True`.
- **Recipes:** `save_recipe`, `list_recipes`, `recipe_library`,
  `validate_recipe`, `run_recipe`.

## Provenance and reports

- `ProvenanceLog` subscribes to commands, records analysis results and notes, and
  writes `methods.md` and JSON.
- `graphmatrix.core.code_export.project_to_script(project)` generates a script
  that rebuilds workbooks and graphs through the API.
- `graphmatrix.core.report.export_analysis_bundle(project, provenance, out_dir)`
  writes `project.rsproj`, CSV data under `data/`, `figures/`, `reproduce.py`,
  and optional `methods.md` and `provenance.json`.
- The native UI's **Export analysis bundle…** action writes a zip containing
  `project.py`, `project.json`, and `manifest.json` through the sidecar; use
  the core API/CLI for the full reproducibility folder if you need data/figures.

## Graph style templates

`graphmatrix.core.templates` provides:

- `graph_to_template(graph)`
- `apply_template(graph, template)` (changes style, not data or source)
- `save_template(graph, path, name=...)` and `load_template(path)` for
  `.rstpl`/`.gmtemplate`/JSON-compatible files

## Custom importers

Plugins can register a sheet reader for one or more extensions:

```python
from graphmatrix.core.io.importer import register_importer

register_importer([".xy"], my_reader)  # my_reader(path) -> Worksheet
```

Built-in extensions: `.csv`, `.tsv`, `.txt`, `.dat`, `.xlsx`, `.xlsm`,
`.parquet`, `.h5`, `.hdf5`, `.nc`, `.opj`, `.opju`, `.ogw`, `.ogwu`,
`.ogg`, `.oggu`, `.ogm`, `.ogmu` (the canonical Origin list is
`ORIGIN_EXTENSIONS` in `core.io.origin_io`). Legacy `.xls` returns a message
asking for `.xlsx`. Importers support encoding choice, delimiter/header/
skip-row options for text files, `Name (units)` headers, duplicate header
uniquifying, and Latin-1 fallback when UTF-8 fails.

The native UI imports Origin projects through the sidecar and adds all imported
workbooks/graphs; text imports go through the same importer registry.

## Plugins

The Python package includes a headless plugin loader:

- Modules under `graphmatrix.plugins` exposing `register(context)` are
  discovered by `graphmatrix.plugins.loader.load_plugins`.
- `PluginContext` has `window`, `registry`, `commands`, and `plugins_menu`
  attributes for compatibility with core-era callers; **the native GPUI UI does
  not currently have a plugin menu or call this loader for UI actions.**
- Failures while importing/registering are reported and do not stop headless
  code. Module names starting with `_` and the loader itself are skipped.

For current extensibility, use `GraphMatrixAPI`, custom importers via
`register_importer`, recipes/pipelines, or the MCP server. A versioned,
capability-scoped plugin platform for the native app is a later roadmap item
(see [ROADMAP](https://github.com/hitaishi2222/GraphMatrix/blob/main/ROADMAP.md) §8).

## Macros and command stack

- **Record macro** in the Console/Tools toolbar records model commands.
- **Save macro** writes a runnable Python script; **Run script** executes it
  against the active project.
- `graphmatrix.core.scripting.record.MacroRecorder` exposes the same mechanism
  programmatically.
- `CommandStack` supports `push`, `undo`, `redo`, change listeners, and limit
  configuration. It keeps the branching timeline: `stack.timeline` lists every
  node, `stack.current` / `stack.active_path()` describe the present state, and
  `stack.goto(node_id)` (alias `checkout`) moves to any step or branch.
  Pushing from an earlier node creates a new branch while keeping the old
  future. `stack.timeline_dict()` returns a JSON-friendly snapshot.
- In the sidecar, Python command history is the project-history authority;
  timeline/undo/redo RPCs return the authoritative revision and snapshot.

## MCP and headless access

The MCP `run` tool and `GraphMatrixAPI` session tools use the same API in a
standalone process. Live tools use a running native window's sidecar IPC
endpoint (same-user Unix socket on POSIX, token-protected loopback port on
Windows). See the [MCP guide](mcp.md) and
[CLI reference](cli.md). Qt/PySide6 and Python `gpui-toolkit` APIs described in
older docs are retired; see
[historical/qt-python-host.md](historical/qt-python-host.md).
