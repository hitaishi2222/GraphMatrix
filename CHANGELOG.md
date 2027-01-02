# Changelog

All notable changes to GraphMatrix are documented here. Versions follow
semantic versioning; pre-1.0 releases are alpha/beta.

## [0.2.0] — 2027-01-02

### Added
- **Canvas range selection and linked brushing**: a shared selection model
  (`selection.set_range`, `selection.set_rows`, `selection.clear`,
  `selection.action`) with stable `source_row` IDs; drag a range on a graph,
  highlight matching rows in the worksheet and linked graphs, and run fit,
  slope, statistics, or copy on exactly those rows. Applying result columns +
  annotation is one undoable command.
- **Auto-recalculating column formulas**: dependency graph, detection and
  reporting of formula cycles, deterministic missing-data policy
  (`propagate`/`zero`), relative/absolute A1 reference broadcasting from the
  entry row, last-valid-value revert, dependency/dependent/used-in/missing
  metadata, and one evaluator shared by GUI, API, CLI and MCP.
- **Reproducible analysis recipes**: ordered multi-step recipe documents with
  validation before run, progress/cancel callbacks, batch execution over
  sheets, built-in recipe library + templates, persisted project recipes, and
  provenance saved in the project. New CLI:
  `graphmatrix pipeline run RECIPE.json --project PROJECT`.
- **Grouped statistical plots**: grouped box and violin plots with individual
  points, n labels, 1.5×IQR whiskers, outliers, Welch t-tests with Holm
  adjustment, significance brackets, optional stats table, and publication
  export parity.
- **Figure composition and insets**: composed figures with panel-letter
  labels, nested linked inset axes (mm placement, shared/independent scales,
  clipping), 1×1/1×2/2×2/L+inset templates, guides and undoable inserts.
- **Matrix/raster data and NetCDF**: optional `xarray` extra (h5py/scipy
  fallback), NetCDF inspection/mapping preview, true-coordinate matrix sheets
  with `_FillValue` masking/counts and metadata round-trip, long-table
  import, matrix CSV export, and heatmap/contour/3D-surface plotting with
  colorbars and masked cells.
- **Date/time-aware axes and analysis**: durable ISO + IANA timezone column
  metadata, missing-date reporting, daily/weekly tick locators, wall-clock ↔
  epoch range selection, and timezone-stable export ticks.
- **3D surface fitting and parity**: Gaussian + plane surface fit with
  uncertainty/95% CI, residual coloring, orthographic camera parity across
  native preview, SVG and matplotlib export (fixture 3D-04).
- **Memory benchmarking and diagnostics**: `scripts/benchmark_memory.py`,
  published `contracts/memory_budgets.json`, `diagnostics.memory` bridge
  method, `live_memory_stats` MCP tool, lazy heavy imports, bounded snapshot
  history and long-loop memory regression tests.
- **Expanded live MCP tools**: `live_set_formula`, `live_set_formula_options`,
  `live_revert_formula`, `live_set_date_column`, `live_set_date_axis`,
  `live_import_netcdf`, `live_select_range`, `live_clear_selection`,
  `live_selection_action`, `live_add_stat_plot`, `live_add_inset`,
  `live_update_inset`, `live_remove_inset`, `live_compose_figures`,
  `live_list_recipes`, `live_save_recipe`, `live_validate_recipe`,
  `live_run_recipe`, `live_fit_surface`, `live_memory_stats`.

### Changed
- Project format bumped to **v4**; v1–v3 fixtures migrate and save as v4.
  v4 persists recipes, provenance, stable worksheet row IDs, matrix sheets,
  date/formula metadata, and composition/insets.
- Plot style catalog now includes `box` (Box + points) and `violin`; new plot
  fields cover grouped statistics, matrix rendering, and 3D fit overlays.
- Analysis tool catalog adds `surface_fit`; grouped statistics, surface fit,
  selection and recipe commands are exposed through the bridge and API.
- Native UI adds Range tool + selection inspector/floating bar, worksheet
  formula state/cycle banner/options, recipe workflow panel, grouped/matrix/
  composition/date-axis/3D-fit inspectors, and NetCDF mapping import UI.
- Memory budgets published from measured baselines; heavy optional imports
  (scipy/lmfit/matplotlib/xarray/h5py) load lazily per operation.

### Fixed
- Figure inspector Y range now uses adaptive precision instead of one decimal
  (0.0078/0.966 no longer displayed as 0.0/1.0).
- Date-typed X axes show formatted calendar dates in the X range fields (not
  raw epoch values); clicking opens a **Date range** dialog that parses dates
  using the axis format/timezone. Preferences adds a default **Date format**
  choice (`DD-MM-YYYY`, `YYYY-MM-DD`, `DD/MM/YYYY`, …), and auto date ranges
  snap to calendar-day boundaries.
- Column formula edits, row/column ops, renames and reorders recalculate
  dependents deterministically and restore formula state on undo.
- Linked selection highlights map through stable row IDs after row insertion,
  so selections stay pinned to the same data rows.
- Export bundle now includes persisted provenance, methods.md and recipes.

## [0.1.2] — 2027-01-01

### Added
- **Span grid layout**: panels can start at any grid cell and span multiple
  rows/columns; empty cells are allowed, rows/columns can be added or trimmed,
  and the Properties inspector provides a rounded-square spot grid with a
  P1…Pn plot picker to show and reassign each plot's rectangle.
- **Per-panel titles/subtitles, custom categorical tick labels, multiple
  annotations with wrapping/background boxes/leaders, and data-anchored
  drawings** (rectangles, ellipses, arrows, trendlines, lines, text) rendered by
  the native canvas, native SVG and matplotlib exporter.
- **Publication plot styling**: explicit bar width/offset, edge colour/width,
  hatch patterns, styled reference lines (colour/width/dash), multi-column
  legends, and custom legend anchors/positions.
- **Expanded live MCP tools**: panel-grid placement, grid conversion/trimming,
  annotations, drawings, reference lines, categorical ticks, plot updates and
  layer creation; graph properties now cover subtitles, sizing, typography,
  themes and legend controls.

### Changed
- Dense grids now enforce a **minimum panel plot size** by compacting gutters/
  headers and growing the paper while preserving aspect ratio; small panels use
  adaptive tick counts to avoid label collisions.
- `LAYERS & PLOTS` groups series under panel headers with placement badges and
  fallback names; P1…Pn chips wrap in a 6-column grid so more than six panels
  remain visible.

### Fixed
- `live_run(open_graphs=True)` no longer raises when no graph is created, and
  failed live scripts roll back pushed commands instead of leaving partial
  edits.
- Stack layouts respect explicit panel X limits.
- Legend auto-placement is anchored to the selected corner and no longer jumps
  when series visibility toggles; multi-panel legend drag positions persist.
- Native/export parity: export uses the native renderer when available;
  matplotlib fallback de-duplicates/filters legend entries, keeps subtitles out
  of plots, and honours per-panel titles, styles and bars.

## [0.1.1] — 2027-01-01

### Added
- **Maximize / Zen figure view**: `F11` / `Ctrl+Shift+M` (also toolbar, View
  menu, command palette, and `--zen`) hides the sidebar, inspector, tabs,
  toolbars, canvas grid and paper-frame labels, fits the paper to the window
  without distortion, and restores panels/zoom/pan on exit (`Esc` / exit
  control). Added a maximized grid screenshot and regression coverage.
- **Collision-aware figure layout**: multi-panel grids/stacks expand plots into
  previously wasted gutters and reserve gutters only between tiles; legends,
  annotations and reference-line labels are compactly auto-placed clear of
  curves, secondary ticks, legends and each other. The same rules apply to the
  native SVG renderer and the matplotlib exporter, which now honours each
  graph's custom paper width/height when export dimensions are omitted.
- **Preferences**: show/hide the Live feed card in the sidebar, a working
  workspace Canvas theme (classic dark/light), and a configurable Axis label
  gap with its own reset button plus Reset defaults.
- **Sidebar graphs**: default-named graphs (`Graph 1`, `Graph 2`, …) display
  their figure title; right-click opens Rename and Delete actions.

### Fixed
- **Issue #12 — export after removing a column**: surviving series keep their
  own data, style, colour and visibility when another column is missing or
  removed; export skips only the unresolved plot instead of shifting the
  series-to-spec pairing.
- **Issue #12 related cases**: bare unique worksheet names are canonicalised
  when creating plots; plot edit/remove validates panel and plot bounds instead
  of clamping to another panel; graph export resolves literal names before
  position/range syntax, preflights all graphs before writing, and disambiguates
  colliding output filenames; digitize validates its target panel before
  creating columns.
- **Origin `.opju` import**: loose datasets without a worksheet window recover
  X-column designations from graph curve references instead of importing every
  column as Y.
- **Figure labels**: X and Y axis labels are equally spaced from their ticks;
  the spacing tracks the widest Y tick label so extra digits or precision do
  not change the gap.

## [0.1.0] — 2026-12-31

### Added
- **Async bridge scheduler**: long-running analysis/import/export/open/save and
  snapshot requests can run through a bounded, cancellable Python scheduler
  (`bridge/scheduler.py`) with `task.progress`/`task.completed` events,
  per-task timeouts, backpressure (`-32005`), and cooperative cancellation
  (`analysis.cancel` / `task.cancel`). The Rust UI runs analysis, import,
  project open/save, and snapshot refresh asynchronously, shows progress, and
  cancels analysis with Escape.
- **Revisioned snapshot deltas**: `snapshot.delta` returns only changed
  top-level sections since a base revision, with bounded snapshot history and
  full-snapshot fallback. `worksheet.rows` remains the visible-block path.
- **Typed bridge contract**: canonical `contracts/bridge_schema.json` generated
  by `scripts/build_bridge_schema.py`, golden message fixtures in
  `contracts/golden_messages.json`, request/response validation, advertised
  mutation/async/read-only method metadata, and `schemas.get` for core-owned
  analysis, plot, journal, formula, and project-rule schemas (`core/schemas.py`).
- **Origin project export**: `write_origin` / `api.export_origin` /
  `export.origin` / `export_all(format="opj"|"opju")` write workbooks, sheets,
  columns (values, roles, units/comments), and graph windows/layers/plots for
  `.opj` and `.opju` round-trip with the importer.
- **Project compatibility and recovery**: explicit v1→v2→v3 migrations,
  committed format fixtures (`tests/fixtures/projects`), archive/manifest/array
  resource limits and validation, directory fsync on save, backup recovery
  (`project.recover_backup`), and interrupted-autosave recovery even when meta
  is corrupt.
- **Accessibility and inclusive design baseline**: high-contrast dark/light
  palettes and reduced-motion preference (disables blinking caret) in the Rust
  UI, colour-vision-safe `plot-colorblind` Okabe-Ito palette honored by the
  Python exporter, sidebar preferences persistence, and accessibility/tutorial/
  trust/compatibility/export documentation.
- **Distribution metadata**: `docs/COMPATIBILITY.md` published with releases,
  macOS builds required (no `continue-on-error`) for x86_64 and Apple Silicon,
  and both macOS architectures exercised in CI. Release job only publishes when
  all platform/smoke jobs pass.

### Changed
- Runtime helpers moved into cohesive bridge services
  (`bridge/services/{snapshots,timeline,analysis}.py`) with characterization
  tests; core analysis/plot schemas are now the single option source.
- Shared export parity fixture (`contracts/export_parity.json`) and tests on
  both Python/matplotlib and Rust native export; Python export now renders
  layout subtitles.
- Bridge capabilities advertise `async_requests`, `delta_snapshots`,
  `cancellation`, `typed_schemas`, `async_methods`, `mutation_methods`, and
  stable error codes.
- Version bumped to **0.1.0** across Python, Rust workspace, and packaging
  metadata; project README/docs/release checklist updated for 0.1.0.

### Fixed
- Issue audit regressions remain covered by the 29 fixed items from the
  2026-12-30 six-workspace audit; `ISSUES.md` was removed after verification.

## [0.0.5] — 2026-12-30

### Changed
- **Native trust baseline**: the Python sidecar's command history is now the
  single project-history authority. GUI undo/redo and timeline jumps call
  `editor.undo` / `editor.redo` / `timeline.goto`, which return the
  authoritative revision, snapshot, and branching timeline; Rust undo
  snapshots are reserved for explicit local demo mode only.
- **Truthful project mutations**: routine fire-and-forget `bridge_best_effort`
  edits were replaced with revision-checked mutations. Requests carry request
  IDs and base revisions, stale responses/snapshots are discarded, failed edits
  surface an error in the active workspace and trigger an authoritative resync,
  and success status is only shown after the sidecar acknowledges the edit.
- **Visible sidecar failure/recovery**: a missing or crashed sidecar leaves a
  persistent disconnected banner with Reconnect (and Recover autosave when
  available), disables project edits, and never silently substitutes demo data.
  Demo snapshots are reserved for explicit `--demo` / `GRAPHMATRIX_DEMO=1`
  mode. Project open/import/save/export-script failures no longer fall back to
  local fake success.
- **Sidecar supervision**: the Rust bridge client detects EOF, child exit,
  protocol mismatch, malformed/oversized frames, and request timeouts, shuts
  down/reaps the child cleanly, and Python enables Linux parent-death signaling.
  Autosave recovery files are written atomically under the state directory and
  cleared on explicit save.
- **Engineering gates**: Rust tree formatted and strict
  `cargo clippy --workspace --all-targets -- -D warnings` is clean; pinned
  `rust-toolchain.toml` (Rust 1.95.0), added macOS to required CI, completed the
  Python 3.10–3.13 Linux/Windows/macOS matrix, split fast CI checks, added
  Dependabot, scheduled pip-audit/cargo-audit/license/Action checks, CycloneDX
  SBOM and third-party notices generation, and vendored crate provenance docs.
- **Release verification**: release workflow now runs packaged sidecar/UI smoke
  tests (including paths with spaces/non-ASCII), verifies installer checksums,
  publishes checksums/SBOM/notices, labels unsigned artifacts, and includes a
  clean Linux artifact smoke job; `packaging/install.sh` and `install.ps1`
  enforce checksum verification.
- **Documentation and governance**: updated README/docs to the native
  GPUI + sidecar architecture (Origin import, native 3D, no Qt instructions),
  moved retired Qt/Python-host details to historical docs, and added
  `CONTRIBUTING.md`, `SECURITY.md`, issue/PR templates, `docs/development.md`,
  `docs/RELEASE_CHECKLIST.md`, and `scripts/bootstrap.sh`.

### Added
- **Regression tests**: Rust tests for the previously untested `gm-analysis`,
  `gm-console`, `gm-timeline`, `gm-ui`, and `gm-worksheet` crates, plus 26 SVG
  structural visual fixtures in `gm-figure` covering all 12 plot styles, six
  layouts, themes, log axes, annotations, reference lines, and 3D views.
- Python reliability tests for base revisions, authoritative undo/redo/branch
  timeline, autosave recovery, sidecar EOF/protocol handling, and a six-workspace
  end-to-end smoke scenario.
- Native headless `graphmatrix-gpui --smoke-test` mode for packaged-app checks.

### Fixed
- Graph layout edits are now a single undoable Python command; `graph.apply`
  groups multiple internal edits into one history step.
- Failed new/open/save/export operations no longer produce false success
  statuses or overwrite project state.

## [0.0.4] — 2026-12-30

### Added
- **Native Rust GPUI desktop UI is now the default frontend** and the only
  shipped GUI. `graphmatrix` launches the native `graphmatrix-gpui` binary.
- **Bundled release packaging**: Linux AppImage and tarball plus `install.sh`
  curl installer, Windows portable zip and Inno Setup `setup.exe` plus
  `install.ps1`, and macOS DMG bundles. The frozen Qt-free Python sidecar
  (`graphmatrix-bridge`) is discovered next to the UI executable.
- **Area fill controls**: same bordered fill toggle in Layers & Plots and
  Legend; right-click opens the plot color picker with an area-opacity slider.
- **Configurable area opacity** (per plot, default 15%) persisted through the
  bridge, project model, renders and exports.
- **OriginLab import** for `.opj`, `.opju`, `.ogw`, `.ogg` and `.ogm` projects.
- **Plot style picker** in the figure inspector and Graph menu for per-series
  styles (line, scatter, line+symbol, bar, area, step, errorbar, color-mapped
  scatter, heatmap, contour, 3D scatter, 3D surface).
- **Scrollable inspector and sidebar** panels in the GPUI UI.

### Changed
- **Removed the legacy Python Qt/PySide6 GUI and the retired Python
  `gpui-toolkit` UI modules** along with the `PySide6` and `pyqtgraph`
  runtime dependencies.
- Windows/macOS-aware config paths, sidecar discovery and bundled tool lookup.
- Python package and Rust workspace version bumped to **0.0.4**.

## [0.0.3] — 2026-12-25

### Added
- **Native Rust GPUI workbook/worksheet workflow**: explicit **Add New sheet**
  and **New book** controls in the worksheet panel and sidebar; workbook names
  (`BookN`) are real and switchable.
- **Worksheet formula fill**: column context menu → **Fill Column with
  Formula…** dialog asks for first number, last number (inclusive), step, and
  formula of `x` (e.g. `x**2`, `sin(x)`, `2*x+1`), generates values, extends
  rows, updates undo/bridge state, and supports `**` power in the local formula
  parser.
- **Worksheet keyboard navigation**: arrow keys move the active cell and
  auto-scroll the grid to keep it visible.
- **UI zoom preference**: whole-interface percentage zoom (50–200%) that scales
  chrome, widgets, text, figures, and workspaces while keeping pointer mapping
  aligned.
- **Autosave preferences**: status bar shows `Autosave on/off`; Preferences has
  an autosave interval field shown when autosave is enabled.
- **Opt-in area fill**: per-series **Area fill** toggle in Quick Settings and
  the Inspector legend row; demo Signal keeps its subtle fill while new/sample
  plots default to plain lines.
- **Native Import data file browser**: uses the desktop file picker (with a
  manual path fallback if the portal is unavailable).
- **Live MCP bridge for the Rust GPUI window**: the Python sidecar publishes
  `~/.local/state/graphmatrix/ipc-<pid>.json` + Unix socket, supports the
  standard live ops (`ping`, `summary`, `describe`, `run`, `open`, `save`,
  `export`, `screenshot`, `shortcuts`, `ui`), pushes live snapshots (including
  all graph figures) into the window, and adds the `live_ui` MCP tool to drive
  app actions, UI action ids, synthetic keys, sheets/graphs/cells, form fields,
  and read full UI state. Screenshots work on Hyprland via `hyprctl` + `grim`.

### Fixed
- New graphs open centered in the canvas at ~70% of available width with equal
  left/right margins; user pan/zoom is preserved and reset on graph switch.
- Data markers in figures no longer double-scale under UI zoom; markers stay
  aligned with lines and axes.
- Deleting a selected annotation now removes it (keyboard Delete/Backspace and
  inspector trash), and empty annotations no longer render an automatic
  selection box with handles.
- Worksheet wheel/trackpad scrolling works vertically and horizontally with
  fixed column headers.
- Clicking sheets in the left sidebar opens the Worksheet workspace and the
  selected sheet; bottom sheet tabs no longer drop Sheet1 after switching.
- Sheet tab list stays in sync with the project sheets across switches,
  new books, and new sheets.
- Figure markers, page fit, and canvas interaction stay aligned after UI zoom
  and page zoom changes.

### Changed
- Python package and Rust workspace version bumped to **0.0.3**.
- Worksheet cell selection, scrolling, and context menus now keep row/header
  state consistent with the active book/sheet.

## [0.0.2] — 2026-12-24

Alpha release baseline: live GUI/MCP sweep fixes, analysis/import/export
corrections, shortcut validation and editable keybindings, templates,
pipelines, figure-as-code, and docs site. See the GitHub release notes for
`v0.0.2` for details.
