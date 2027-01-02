# GraphMatrix

![GraphMatrix banner](assets/banner-exploded.svg)

<p>
  <img src="https://github.com/hitaishi2222/GraphMatrix/actions/workflows/ci.yml/badge.svg" alt="CI"/>
  <img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square"/>
  <img src="https://img.shields.io/badge/python-3.10+-3776AB?style=flat-square&logo=python&logoColor=3776AB"/>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey?style=flat-square"/>
</p>

A cross-platform scientific data analysis and graphing desktop application.

GraphMatrix pairs a **native Rust/GPUI desktop UI** (`graphmatrix-gpui`) with a
**frozen Python scientific sidecar** (`graphmatrix.bridge`). The Python core
owns the project model, analysis, project I/O, and publication export; the Rust
application owns rendering, direct-manipulation figure editing, and per-frame
interaction. There is no Qt/PySide6 frontend.

> **Status:** 0.2.0 beta ("Scientific workflow depth"). Release 0.2.0 adds shared
> canvas range selection, auto-recalculating column formulas, reproducible
> multi-step recipes, grouped statistical plots, figure composition/insets,
> matrix/NetCDF data, date/time-aware axes and 3-D surface fitting, with lower
> idle memory and published memory budgets. Interfaces, project files, and UI
> behavior may still change. Back up important projects and report issues with
> the details requested in the issue templates.

## What's new in 0.2.0

- **Canvas range selection** — drag a range on a graph (Range tool) or select
  worksheet rows; linked graphs and the worksheet highlight the exact same
  stable source rows (`source_row` IDs). Fit, slope, and descriptive statistics
  run on those rows and commit as one undoable operation.
- **Auto-recalculating column formulas** — dependency graph + cycle detection
  (keeps last valid values dimmed with Revert), deterministic missing-data
  policy, relative/absolute A1 references broadcast from the entry row, and one
  evaluator shared by GUI, Python API, CLI, and MCP.
- **Reproducible recipes** — ordered multi-step recipe editor/runner with
  validation before run, batch over sheets, progress/cancel, and provenance
  persisted in the project. Run with
  `graphmatrix pipeline run recipes/damped_fit.json --project project.rsproj`.
- **Grouped statistical plots** — box and violin plots grouped by a column with
  individual points, n per group, outliers, Welch t-tests with Holm correction,
  significance brackets, optional stats table, and publication export.
- **Figure composition and insets** — compose existing graphs into 1×1/1×2/2×2
  or L-shape + linked inset templates; nested axes views are draggable/resizable
  in mm, share or override scales, and render identically in preview, SVG and
  matplotlib export.
- **Matrix/raster data and NetCDF** — optional `xarray` extra (with h5py/scipy
  fallback) imports true-coordinate matrices with `_FillValue` masking, counts
  masked cells, preserves metadata and coordinates, and feeds heatmap, contour,
  and 3-D surface plots with colorbars.
- **Date/time-aware axes** — Date columns carry durable ISO + IANA timezone
  metadata, missing-date reporting, weekly/daily tick locators, and
  wall-clock ↔ epoch range selection; exports remain timezone-stable.
- **3-D surface fit and parity** — Gaussian + plane surface fitting with
  parameter uncertainty / 95% CI, residual coloring, orthographic camera parity
  across native preview, native SVG, and matplotlib export (fixture 3D-04).
- **Memory and diagnostics** — lazy heavy imports, bounded snapshot history,
  repeatable memory benchmark (`scripts/benchmark_memory.py`), published
  budgets (`contracts/memory_budgets.json`), and RSS diagnostics via
  `diagnostics.memory` / `live_memory_stats`.

## Screenshots

Complex figures rendered by GraphMatrix: layout templates, multi-panel grids,
shared-X stacks with hidden Y axes, dual axes, and side-by-side twins.

<table>
  <tr>
    <td width="50%"><img src="assets/screenshots/graph-grid.png" alt="2x2 grid graph"><br><sub><b>Grid (2×2)</b> — error bars, a damped oscillation, peaks with a fit and reference line, and a colour-mapped Z panel.</sub></td>
    <td width="50%"><img src="assets/screenshots/graph-stack-no-y.png" alt="Stack graph with hidden Y axes"><br><sub><b>Stack</b> — three traces share X while the Y axes are hidden for a clean stack.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="assets/screenshots/graph-dual-y.png" alt="Double Y graph"><br><sub><b>Double Y</b> — voltage on the left, detector counts on the right, with an area fill and a reference line.</sub></td>
    <td width="50%"><img src="assets/screenshots/graph-x-twin.png" alt="X-Twin graph"><br><sub><b>X-Twin</b> — signal and residual side by side, sharing Y.</sub></td>
  </tr>
</table>

<p align="center">
  <img src="assets/screenshots/graph-grid-maximized.png" alt="Maximized Zen figure view of a 2x2 grid"><br>
  <sub><b>Maximize / Zen figure</b> — <code>F11</code>, <code>Ctrl+Shift+M</code>, the toolbar <b>Zen</b> button, or <b>View → Maximize figure (Zen)</b> hides chrome and background grid, fits the paper to the window, and auto-places legends, annotations and reference-line labels clear of curves. <code>Esc</code> or the corner control restores panels, zoom and pan.</sub>
</p>

## Architecture

```text
graphmatrix-gpui (Rust/GPUI desktop UI)
  gm-app, gm-ui, gm-figure, gm-worksheet,
  gm-analysis, gm-console, gm-timeline, gm-bridge
                  │
                  │ length-prefixed JSON RPC (protocol v1, max 64 MiB frame)
                  ▼
graphmatrix.bridge (Python sidecar; frozen as graphmatrix-bridge in releases)
  graphmatrix.bridge.runtime ──► graphmatrix.core
  model · commands · analysis · project I/O · export · recipes · provenance
```

- `graphmatrix-gpui` launches the Python sidecar, performs the protocol
  handshake, and exchanges snapshots and typed mutation commands. Sidecar
  stderr is logging; stdout is reserved for framed protocol messages.
- `graphmatrix.core` is the scientific and project-model authority: column
  formulas, analysis, `.rsproj` I/O, recipes, provenance, and the matplotlib
  publication exporter. It has no Qt dependency.
- `graphmatrix.bridge` is the sidecar runtime, protocol validation, and live
  IPC endpoint. The optional MCP server (`graphmatrix-mcp`) provides standalone
  session tools and live control of a running window.
- `src/graphmatrix/gpui/` contains pure headless layout/design helpers and
  contract fixtures; it is not a frontend.

See [`docs/GPUI.md`](docs/GPUI.md) for the desktop architecture and
[`docs/historical/qt-python-host.md`](docs/historical/qt-python-host.md) for the
retired Qt/PySide6 and Python `gpui-toolkit` implementations (historical only,
not current instructions).

## Installation

### From source (recommended for now)

```bash
git clone https://github.com/hitaishi2222/GraphMatrix.git
cd GraphMatrix
./scripts/bootstrap.sh      # POSIX: creates .venv, installs -e ".[dev]", checks Rust/system libs, builds UI
source .venv/bin/activate
graphmatrix
```

Or manually:

```bash
python -m venv .venv
source .venv/bin/activate              # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cargo build --release -p graphmatrix-gpui
graphmatrix                           # launcher finds target/release/graphmatrix-gpui
# or run the binary directly:
./target/release/graphmatrix-gpui
```

The `graphmatrix` command is a small launcher: it finds the native binary via
`GRAPHMATRIX_GPUI`, `PATH`, `CARGO_TARGET_DIR`, or the source tree's
`target/{release,debug}` and then execs it. `python -m graphmatrix` uses the
same launcher.

### Requirements

- **Python 3.10+** with NumPy, SciPy, matplotlib, lmfit, openpyxl, pyarrow,
  click, PyYAML, and Pillow (installed from `pyproject.toml`).
- **Rust 1.95.0+** to build the native UI; `rust-toolchain.toml` pins Rust 1.95.0
  (MSRV 1.95.0) with rustfmt and Clippy (workspace edition 2024).
- System build/runtime libraries per OS. See
  [`docs/development.md`](docs/development.md#system-libraries) for exact
  Ubuntu/Debian, Fedora, macOS, and Windows instructions.
- Optional: `h5py` (HDF5/NetCDF import), `fastmcp` (MCP server), `rsvg-convert`
  (PDF/EPS export from the native UI).

Optional extras:

```bash
pip install -e ".[mcp]"     # standalone and live MCP server
pip install -e ".[hdf5]"    # HDF5/NetCDF import
pip install -e ".[docs]"    # Sphinx documentation site
```

The legacy `plot3d` extra (`pyvista`, `pyvistaqt`) remains only for old
core/headless API compatibility. The native UI does not use PyVista.

### Prebuilt installers

Download the latest Linux tarball/AppImage, Windows portable zip/installer, or
macOS DMG from [GitHub Releases](https://github.com/hitaishi2222/GraphMatrix/releases).
Release bundles include `SHA256SUMS`, `sbom.cdx.json`, and
`THIRD_PARTY_NOTICES.md`; the installers refuse to proceed without a matching
checksum. Verify checksums before running any artifact; builds are currently
unsigned (see the release notes / `UNSIGNED_BUILDS.md`).

```bash
# Linux / macOS
curl -fsSL https://github.com/hitaishi2222/GraphMatrix/releases/latest/download/install.sh | sh

# Windows PowerShell
irm https://github.com/hitaishi2222/GraphMatrix/releases/latest/download/install.ps1 | iex
```

Prebuilt bundles include the Rust UI and frozen Python sidecar, so they do not
require a system Python scientific stack. Building from source requires the
requirements above.

## Quick start

```bash
./scripts/bootstrap.sh
source .venv/bin/activate
graphmatrix
```

1. Open or import data with **File → Open project…** or **Data → Import data…**
   (CSV/TSV/TXT/DAT, Excel, Parquet, HDF5/NetCDF, and Origin `.opj`, `.opju`,
   `.ogw`, `.ogg`, `.ogm` projects and window variants).
2. Edit worksheets, add graphs, fit and analyze data, then export figures from
   the native figure exporter.
3. Save `.rsproj` projects with **File → Save**. Projects use a versioned zip
   archive (format version 4; v1–v3 open and migrate) with `project.json` and
   `arrays/*.npy` binary column/matrix data.

## Layout

```text
crates/         Native Rust/GPUI UI
  graphmatrix-gpui/  desktop binary and CLI flags
  gm-app/            shell, menus, workspaces, dialogs, actions, native export
  gm-ui/             tokens, icons, widgets, text rendering
  gm-figure/         figure layout, Scene2D marks, 3D projection, SVG export
  gm-worksheet/      virtualized worksheet grid and inspector
  gm-analysis/       analysis tools, forms, results, previews
  gm-console/        embedded Python console and scripts
  gm-timeline/       branching history and named versions
  gm-bridge/         protocol DTOs, sidecar supervisor, framed JSON client
src/graphmatrix/
  core/            Python scientific engine (Qt-free): model, commands, I/O, analysis
  bridge/          Python sidecar runtime, server, DTOs, live IPC endpoint
  gpui/            pure layout/design helpers shared with bridge tests
  mcp_server.py    MCP server (standalone session + live tools)
  cli.py           `graphmatrix` CLI (run/list/export/doctor/pipelines)
  launcher.py      locates and launches `graphmatrix-gpui`
tests/           Python core, bridge, export, analysis, MCP, and contract tests
docs/            User/developer docs, gallery, notebooks, historical notes
packaging/       Frozen-sidecar PyInstaller spec and platform installers
scripts/         Developer bootstrap and fixture generation
contracts/       Golden UI snapshot contract (`demo_snapshot.json`)
vendor/          Patched upstream `gpui` and `xattr` sources (see provenance notes)
```

The golden rule: **Python `core/` stays the scientific authority.** Rust owns
the GPUI UI; it must not fork scientific behavior or silently discard sidecar
errors. All mutations go through the bridge contract and project revisions.

## Capabilities

- **Worksheets** — typed columns (`X`, `Y`, `YErr`, `XErr`, `Z`, `Label`,
  `Group`, `Date`, `Text`, `Disregard`), units, comments, masks, decimal
  formatting, auto-recalculating formulas (restricted numpy evaluator,
  dependency graph, cycle detection, missing-data policy, relative A1
  broadcasting), stable source-row IDs, fill with values, inline editing,
  keyboard navigation, cell-range copy/cut/paste, column reorder, row/column
  insert/delete, linked brushing and shared range selection, and matrix/raster
  sheets (true coordinates, missing mask, metadata).
- **Range selection** — Range tool on figures + worksheet selection share one
  selection model: linked highlights, X/Y range summary, exact-row fit, slope,
  statistics, copy, and one-step undoable result application.
- **Import/export** — CSV/TSV/TXT/DAT with preview options, Excel
  (`.xlsx`/`.xlsm`), Parquet, HDF5, NetCDF (`.nc`/`.nc4` via optional
  `xarray` extra or h5py/scipy fallback: variables, dimensions, slices,
  `_FillValue` masking, matrix or long-table destination, metadata preview),
  and Origin projects (`.opj`, `.opju`, `.ogw`, `.ogg`, `.ogm`, plus
  Unicode/window variants). Worksheets and matrix sheets export to CSV.
- **Graphs** — 14 plot styles: line, scatter, line+symbol, bar, area, step,
  error bar, colour-mapped scatter, heatmap, contour, 3D scatter, 3D surface,
  grouped box (+ points) and violin; dashed/dotted line styles, markers,
  reference lines, annotations, drawings, legends, dual Y axes, log scales,
  limits, minor ticks, tick direction, axis visibility, normalized Y mode, plot
  themes, and journal presets.
- **Grouped statistics** — box/violin groups by category and optional group
  column, individual points, n labels, 1.5×IQR whiskers, outliers, Welch
  t-tests with Holm adjustment, significance brackets, optional stats table,
  colorblind-safe palettes.
- **Graph layouts and composition** — Simple, Stack, Stacked line, Double Y,
  X-Twin, Grid, plus composed figures with panels and nested linked inset axes
  (mm placement, shared/independent scales, templates, guides, clipping).
- **Matrix/figure export** — heatmap/contour/3D surface read true-coordinate
  matrices with masked cells, colorbars with units, equal aspect, and
  interpolation/origin controls. Date-aware axes render timezone-stable ticks
  and report skipped dates.
- **Native 3D** — 3D scatter/surface are rendered by the Rust figure renderer
  as interactive orthographic Scene2D projections (drag to rotate,
  Shift/right-drag to pan, scroll to zoom). 3D surface plots can include a
  Gaussian + plane fit, 95% CI band and residual-colored observations with
  camera parity across preview, SVG and matplotlib. The view (`view3d`) is
  stored in the graph layout and is used by exports. This is not the retired
  PyVista Qt canvas.
- **Analysis** — descriptive statistics, correlation/covariance, histogram,
  linear regression, nonlinear least squares via lmfit (Exponential
  Decay/Growth, Gaussian, Log-Normal, Lorentzian, Power Law, Pseudo-Voigt,
  Sigmoid, Sinusoid, Step), 3D surface fitting (Gaussian + plane with
  uncertainty/CI), slope over range, peak analysis with optional integration,
  Gaussian/Lorentzian peak deconvolution, signal processing (Savitzky-Golay,
  moving average, Butterworth filters, FFT, derivative, integrate, interpolate),
  baseline correction (polynomial, linear, ALS, rolling ball, rubber band,
  median), t-tests/ANOVA, grouped statistics, batch statistics, and curve
  digitization.
- **Reproducibility** — branching command timeline, named project versions,
  plain-language methods/provenance log, ordered multi-step recipes validated
  before run with progress/cancel, batch runs over sheets, provenance persisted
  in the project, and project-to-Python script export. The native **Export
  analysis bundle…** action writes a zip containing `project.py`,
  `project.json`, `provenance.json`, `methods.md`, `recipes/*.json`, and
  `manifest.json`; the core `export_analysis_bundle` API writes the full
  folder (`project.rsproj`, CSV data, figures, `reproduce.py`,
  `methods.md`, `provenance.json`).
- **Export** — the native UI exports figures to SVG, PNG, JPEG, and TIFF
  directly; PDF/EPS require `rsvg-convert`. The CLI, MCP tools, and analysis
  bundles use the Python matplotlib exporter. Worksheet CSV, Python script,
  and analysis bundle export go through the sidecar.
- **Interface** — six workspaces (Figure, Worksheet, Explorer, Analysis,
  Console, Timeline), Precision Instrument design tokens, light/dark chrome,
  command palette (`Ctrl+K`), preferences, UI zoom, autosave/recovery, and
  native menus/dialogs.
- **Automation** — embedded Python console and script/macro runner, command
  palette, YAML pipelines, batch import/analysis, live data, digitizer, CLI,
  and MCP server with standalone sessions and live window tools.

## Command-line interface

```bash
graphmatrix --help
graphmatrix                           # launch the native GUI
graphmatrix run project.rsproj        # open a project in the GUI
graphmatrix run pipeline.yaml         # run a headless YAML pipeline
graphmatrix list project.rsproj       # list graphs (1-based indices)
graphmatrix export project.rsproj -g 1,3-5 --format pdf --out ./out
graphmatrix pipeline run recipes/damped_fit.json --project project.rsproj --apply
graphmatrix doctor                    # check dependencies, native binary, and environment
```

`graphmatrix` starts the native UI when invoked without a subcommand. `run`
opens projects or runs YAML pipelines; `export` uses the Python core exporter.
See [`docs/cli.md`](docs/cli.md) for flags and pipeline steps.

## MCP server

Install the optional extra:

```bash
pip install -e ".[mcp]"
```

- **Client-launched stdio (recommended):** point your MCP client at
  `graphmatrix-mcp`.
- **Loopback HTTP/SSE:** `graphmatrix-mcp --transport http --port 8765` binds
  `127.0.0.1` by default. The server has no built-in authentication; do not
  expose it beyond loopback without your own access control.

```json
{ "mcpServers": { "graphmatrix": { "command": "graphmatrix-mcp" } } }
```

The **live tools** edit the project open in a running GraphMatrix window. The
Python sidecar publishes a same-user local endpoint and descriptor file
(a Unix-domain socket + `.sock`/`.json` on POSIX; a token-protected `127.0.0.1`
loopback port + `.json` on Windows) and wraps live operations in the project
command stack, so changes are visible and undoable. See
[`docs/mcp.md`](docs/mcp.md).

MCP tools include standalone session tools (`connect`, `summary`, `run`,
`digitize`, `export`) and live tools (`live_summary`, `live_describe`,
`live_add_data`, `live_create_graph`, `live_add_plot`, `live_set_graph_type`,
`live_set_property`, `live_delete_graph`, `live_run`, `live_open`, `live_save`,
`live_export`, `live_digitize`, `live_screenshot`, `live_ui`, and shortcut
tools) plus 0.2.0 tools: `live_set_formula`, `live_set_formula_options`,
`live_revert_formula`, `live_set_date_column`, `live_set_date_axis`,
`live_import_netcdf`, `live_select_range`, `live_clear_selection`,
`live_selection_action`, `live_add_stat_plot`, `live_add_inset`,
`live_update_inset`, `live_remove_inset`, `live_compose_figures`,
`live_list_recipes`, `live_save_recipe`, `live_validate_recipe`,
`live_run_recipe`, `live_fit_surface`, and `live_memory_stats`. `live_run`
executes arbitrary Python against the open project. See
[`SECURITY.md`](SECURITY.md) for the trust model.

## Supported formats

- **Import:** CSV/TSV/TXT/DAT, Excel (`.xlsx`/`.xlsm`), Parquet, HDF5, NetCDF
  (`.nc`/`.nc4`, optional `xarray` extra with h5py/scipy fallback), Origin
  (`.opj`, `.opju`, `.ogw`, `.ogg`, `.ogm`, and variants).
- **Export:** figures to SVG, PNG, JPEG, TIFF (native UI); PDF/EPS (native UI
  with `rsvg-convert`; Python core exporter always supports PDF/SVG/EPS/PNG/
  TIFF/JPEG); worksheets to CSV; projects to runnable Python scripts and
  analysis bundles.
- **Project file:** `.rsproj` zip archive (format v4; v1–v3 migrate) with
  `project.json` and `arrays/*.npy` entries for columns and matrix grids;
  atomic save with `.rsproj.bak` backup; autosave recovery files under the
  state directory.
- **3D:** native Rust Scene2D projection, no PyVista dependency. Project files
  containing 3D styles can be read by the core; exports use matplotlib 3D via
  the core or the Rust figure exporter.

## Keyboard shortcuts

`Ctrl` is shown below; on macOS the platform modifier (Command) is used.

- `Ctrl+N` New project · `Ctrl+O` Open · `Ctrl+S` Save · `Ctrl+Shift+S` Save as
- `Ctrl+Z` / `Ctrl+Shift+Z` / `Ctrl+Y` Undo / Redo
- `Ctrl+K` or `Ctrl+Shift+P` Command palette
- `Ctrl+1`…`Ctrl+6` Switch workspace (Figure, Worksheet, Explorer, Analysis, Console, Timeline)
- `Ctrl+E` Export figure · `Ctrl+,` Preferences
- `F1` Keyboard shortcuts · `F2` Rename (Explorer) / edit column name (Worksheet)
- `Ctrl+C` / `Ctrl+X` / `Ctrl+V` / `Delete` Worksheet cell/range operations
- `Ctrl+=` / `Ctrl+-` / `Ctrl+0` Zoom in / out / fit figure
- `Ctrl+Alt+N` / `Ctrl+Alt+C` Add row / column at end (worksheet workspace)
- `Space` + drag pans the figure; mouse wheel zooms.
- Row/column insert-below and delete operations are available from the Data
  menu, worksheet context menus, and toolbar; only add-at-end row/column keys
  are currently bound in the keyboard handler.

Menu bindings can be changed through the live MCP shortcut tools
(`live_list_shortcuts`, `live_set_shortcut`, `live_reset_shortcut`), which
persist to `shortcuts.json`; the in-app shortcuts dialog is currently
read-only. See [`docs/reference.md`](docs/reference.md) for the full menu map.

## Troubleshooting

- Run `graphmatrix doctor` to check Python modules, the native UI binary, and
  display environment.
- Logs: `~/.local/state/graphmatrix/graphmatrix.log` (rotating; POSIX
  `XDG_STATE_HOME` override); set `GRAPHMATRIX_LOG_LEVEL=DEBUG` for verbose
  logs. Native preferences/recent/shortcut files live under
  `~/.config/graphmatrix` (POSIX `XDG_CONFIG_HOME`) or `%APPDATA%\graphmatrix`
  on Windows.
- If the sidecar cannot start, the window shows a persistent disconnected state
  instead of substituting demo data. Check `GRAPHMATRIX_PYTHON`,
  `GRAPHMATRIX_BRIDGE`, and the Python environment, then reconnect or recover
  from autosave. `--demo` is an explicit screenshot/demo mode and is not a
  project session.
- The native UI ignores `QT_QPA_PLATFORM` and other Qt variables. Legacy
  test scripts or `doctor` output may still mention `QT_QPA_PLATFORM`; it has no
  effect on the native application.
- PDF/EPS export from the native UI needs `rsvg-convert` on `PATH` or
  `GRAPHMATRIX_RSVG`; PNG/SVG/JPEG/TIFF export has no external requirement.

See [`docs/troubleshooting.md`](docs/troubleshooting.md) and
[`docs/development.md`](docs/development.md).

## Contributing

Contributions are welcome. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md) and
the clean-checkout guide in [`docs/development.md`](docs/development.md).

```bash
./scripts/bootstrap.sh
source .venv/bin/activate
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace --exclude graphmatrix-gpui
cargo build --release -p graphmatrix-gpui
```

`scripts/bootstrap.sh` installs `-e ".[dev]"`, checks the Rust toolchain and
system libraries, runs the Python checks, and builds the release UI when the
environment is ready. CI runs Python and Rust checks on Linux, Windows, and
macOS. Do not add Qt/PySide6 imports or UI code to `core/`; report security
issues privately as described in [`SECURITY.md`](SECURITY.md).

## License

MIT. See [`LICENSE`](LICENSE).

## Documentation

- [`PLAN.md`](PLAN.md) — current architecture, decisions, data model, and risks.
- [`ROADMAP.md`](ROADMAP.md) — forward releases and release gates.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — setup, boundaries, and PR checklist.
- [`SECURITY.md`](SECURITY.md) — supported versions, reporting, and trust model.
- [`docs/development.md`](docs/development.md) — bootstrap, system libraries, tests, MCP/live smoke, clean-checkout verification.
- [`docs/GPUI.md`](docs/GPUI.md) — native GPUI UI, sidecar protocol, and limitations.
- [`docs/USAGE.md`](docs/USAGE.md) — how to use the application, with scripting examples.
- [`docs/features.md`](docs/features.md) — feature map by workflow area.
- [`docs/reference.md`](docs/reference.md) — menus, shortcuts, formats, preferences, environment, and limits.
- [`docs/cli.md`](docs/cli.md) — CLI commands, flags, and pipeline steps.
- [`docs/scripting.md`](docs/scripting.md) — GraphMatrixAPI, recipes, reports, plugins, and importers.
- [`docs/mcp.md`](docs/mcp.md) — standalone and live MCP tools.
- [`docs/troubleshooting.md`](docs/troubleshooting.md) — logs, state files, recovery, and known limits.
- [`docs/PACKAGING.md`](docs/PACKAGING.md) — release artifacts, checksums, SBOM, and smoke verification.
- [`docs/installation.md`](docs/installation.md) — installation details and optional extras.
- [`docs/historical/qt-python-host.md`](docs/historical/qt-python-host.md) — retired Qt/Python-host history.

Build the documentation site with `pip install -e ".[docs]"` and
`python docs/build_docs.py`; output lands in `docs/_build/html/`.
