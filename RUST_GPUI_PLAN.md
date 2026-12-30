# GraphMatrix Rust GPUI UI Rewrite Plan

> **Historical planning document (0.0.x baseline).**
> The native Rust/GPUI UI and Python sidecar described here shipped and are the
> current architecture; this page records the original rewrite plan and is not
> the current reference. Some earlier details were deferred or changed (for
> example Arrow IPC/binary transport was not adopted for protocol v1; the Qt UI
> is no longer shipping; `src/graphmatrix/gpui/` retains only pure Python
> layout/design helpers, not a frontend). For current architecture, contracts,
> and limits use [`docs/GPUI.md`](docs/GPUI.md), [`PLAN.md`](PLAN.md), and
> [`ROADMAP.md`](ROADMAP.md).

Status: **historical plan — implemented in principle; superseded by current docs**
(originally superseded the `gpui-toolkit` Python-host UI direction in
`GPUI_PLAN.md`; `gpui_toolkit` was retired with the Qt UI in 0.0.4).

Goal: a native Rust desktop UI built directly on **GPUI**, matching the
`ui_plan.fig` **Precision Instrument** design system, while keeping
`graphmatrix.core` and all scientific work in Python.

## 1. Decisions

- **UI: Rust + GPUI from scratch.** Own window, sidebar, menus, toolbars,
  widgets, figure canvas, worksheet grid, dialogs and themes. No declarative
  Python-host IR.
- **Scientific core: unchanged Python.** Project model, commands/undo, analysis
  (numpy/scipy/lmfit), import/export (matplotlib), scripting/console, MCP/IPC,
  recipes, templates, journal presets and provenance stay in
  `src/graphmatrix/core`.
- **Boundary: Python sidecar process, not PyO3 in-process (v1).**
  A Qt-free `graphmatrix.bridge` Python process owns the core and undo stack;
  Rust spawns it and talks over stdin/stdout with framed JSON plus binary
  Arrow IPC for numeric arrays. Rationale: no CPython linking/bundling
  problems, reuses the existing PyInstaller toolchain, isolates console code
  and analysis crashes, and keeps the UI thread GIL-free. A `CoreBridge` trait
  leaves room for an in-process PyO3 backend later if profiling shows IPC is a
  bottleneck.
- **Interaction stays in Rust.** Hover, selection, drag/resize previews, zoom,
  pan, crosshair, linked-brushing rings, inline-edit caret and layout/resize
  gestures never call Python per frame. Python is called on commits and
  structural changes.
- **Layout source of truth remains Python initially.** The bridge sends a
  revisioned `FigureLayout` DTO built by the existing pure-Python layout code
  (`core.plotting` / `gpui.layout` logic); Rust renders and hit-tests from it.
  Rust applies optimistic local transforms during a drag and sends one
  undoable command on release; Python recomputes the layout and returns the
  next snapshot.
- **No core rewrite. No Qt change.** Qt remains the shipping UI until the Rust
  GPUI app passes its parity gates.

## 2. Target UX

Match `ui_plan.fig` at **1440 × 900**, dark-first with a light companion:

- 216 px custom sidebar: brand, project card, numbered workspaces (Figure,
  Worksheet, Explorer, Analysis, Console, Timeline), project graphs/sheets,
  live-feed card.
- 40 px window/menu bar, 46 px context toolbar, 26 px status bar, 308 px
  inspector (42 px collapsed rail), 36 px canvas tabs, 32 px sheet tabs.
- Graphite surfaces, photon-teal accent, signal amber, analysis violet and a
  paper/ink figure canvas (`#FCFCF8` / `#18222F`).
- Inter for chrome, JetBrains Mono for data/code, tabular numerals, uppercase
  tracked micro-labels.
- All nine design frames implemented: Figure dark/light, graph menu open,
  Worksheet, Explorer, Analysis, Console, Timeline, Export dialog.

## 3. Architecture

```text
┌────────────────────────────── graphmatrix-gpui (Rust) ──────────────────────────────┐
│ gm-app        shell, sidebar, menubar, toolbar, workspace tabs, command palette,    │
│               dialogs, preferences, shortcuts, status bar, notifications            │
│ gm-ui         design tokens, typography, icons, widgets (button, input, select,     │
│               toggle, card, accordion, table, list, dialog, toast, tooltip)         │
│ gm-figure     paper scene renderer, axes/ticks/labels/legend/series, drawings,      │
│               hit-testing, handles, drag/resize, inline edit, hover/crosshair       │
│ gm-worksheet  virtualized grid, cell/range editing, formula bar, column inspector   │
│ gm-analysis   tool browser, schema-driven forms, result tables, Scene2D-style      │
│               preview panel, add-columns/plot/annotate actions                      │
│ gm-console    transcript, completions, history, runtime/session/recorder panels     │
│ gm-timeline   branching tree view, step details, named versions, compare            │
│ gm-bridge     protocol types, JSON+Arrow client, sidecar supervisor, request cache  │
└───────────────────────────────────────┬─────────────────────────────────────────────┘
                                        │ framed JSON / Arrow IPC over stdio
┌───────────────────────────────────────▼─────────────────────────────────────────────┐
│ python -m graphmatrix.bridge (Qt-free)                                              │
│  server.py / handlers.py / dto.py / runtime.py                                      │
│  reuses graphmatrix.core: Project, CommandStack, resolve_plot, analysis, export,    │
│  scripting API, importer, templates, recipes, live, provenance, timeline            │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

### Rust workspace layout

```text
Cargo.toml                       workspace
crates/
  graphmatrix-gpui/              binary entry point, app bootstrap, assets
  gm-app/                        shell + all workspaces + actions
  gm-ui/                         design tokens, widgets, icons, focus/a11y
  gm-figure/                     figure scene + WYSIWYG interaction
  gm-worksheet/                  virtualized worksheet
  gm-analysis/                   analysis forms/results UI
  gm-console/                    console UI
  gm-timeline/                   timeline UI (or inside gm-app initially)
  gm-bridge/                     protocol + IPC client + sidecar process
assets/
  fonts/                         Inter, JetBrains Mono
  icons/                         vector icons authored to match ui_plan.fig
src/graphmatrix/bridge/          Python sidecar service
contracts/                       golden JSON fixtures for bridge DTOs
```

Suggested crate dependencies (pin exact versions/revs):

- `gpui` (pinned git revision), `gpui-macros` via `gpui`
- `serde`, `serde_json`, `arrow` / `arrow-ipc`
- `smol`, `futures`, `parking_lot`, `tracing`, `thiserror`
- `rfd` for native file dialogs
- `image` for icons/previews/digitizer image decode
- `gpui-component` may be spiked for complex inputs/tables, but default is
  custom `gm-ui` widgets on GPUI primitives because the design requires exact
  typography, heights, colors and custom composition.

### Python bridge package

New Qt-free package `src/graphmatrix/bridge/`:

- `__main__.py` — starts framed stdio server; `--project path`.
- `server.py` — length-prefixed framing, request dispatch, serialization,
  revision counter, cancellation.
- `handlers.py` — project/importer/exporter/analysis/console/timeline methods.
- `dto.py` — typed dataclasses converted to JSON; no UI toolkit imports.
- `layout_adapter.py` — wraps the existing pure layout geometry
  (`gpui/layout.py`, `document.py`, `interactions.py` logic) into versioned
  DTOs; imports only `core` and pure Python modules.
- `runtime.py` — holds `EditorState`, `CommandStack`, analysis session results,
  console namespace, live feeds, autosave/preferences.

`graphmatrix.gpui` is deleted/moved under `legacy/` only after parity; no Qt or
`gpui_toolkit` imports in the bridge.

## 4. Bridge Protocol

Framing: `u32` little-endian length + UTF-8 JSON for control messages, or a
binary frame header with Arrow IPC payload for arrays. One writer per side,
logs on stderr. Handshake checks `protocol_version`; mismatch is a fatal
startup error with a clear message.

Messages:

```json
{"id": 12, "method": "project.open", "params": {"path": "..."}}
{"id": 12, "ok": true, "result": {"revision": 4, "snapshot": {...}}}
{"event": "console.stdout", "data": {"text": "...", "stream": "stdout"}}
```

Core methods (names indicative, implementation can refine):

- `app.handshake`, `app.capabilities`, `prefs.get`, `prefs.set`
- `project.new/open/save/save_as`, `snapshot.full`, `snapshot.delta`
- `graph.apply` (typed edit payloads for title/axes/labels/scales/limits/
  graph type/journal/plot fields/annotations/reflines/layout overrides)
- `graph.add_layer/remove_layer/add_plot/remove_plot/add_annotation/
  remove_annotation/add_refline/remove_refline/reset_layout`
- `drawing.add/update/remove` (trend, arrow, rect, ellipse, text)
- `worksheet.rows` (range query for virtual grid), `worksheet.set_cells`,
  `worksheet.row_col_op`, `worksheet.column_field`, `worksheet.formula`,
  `worksheet.fill`, `worksheet.plot_columns`
- `analysis.tools` (schema: id, title, group, inputs, choices, help),
  `analysis.run`, `analysis.cancel`, `analysis.results`,
  `analysis.add_columns`, `analysis.plot_curve`, `analysis.annotate`
- `console.run`, `console.interrupt`, `console.suggest`, `console.variables`,
  `console.scripts`, `console.run_script`, `macro.record/stop/save/run`
- `timeline.state`, `timeline.goto`, `versions.create/restore/delete`
- `import.preview/run`, `export.graph/all/sheet/script/bundle`,
  `template.save/apply`, `journal.apply`
- `live.start/stop/state`, `batch.import/analysis`, `digitize.run`,
  `history.log`, `provenance.state`
- `editor.undo/redo`, `session.set_active_sheet/graph` (if needed by core)

DTOs (stable, serde-tagged, covered by golden fixtures):

- `ProjectSnapshot`: name, path, dirty, graphs summary, workbooks/sheets
  summary, active ids, recent files, live feeds.
- `FigureSnapshot`: graph id/name/title, `FigureLayout` with page rect,
  panels, axis/ticks/labels/legend/annotations/reflines/drawings, element
  rects and stable hit ids (`title`, `panel:<layer>`,
  `axis:<layer>:x|y|y2`, `label:<layer>:...`, `legend:<layer>`,
  `annotation:<i>`, `refline:<layer>:<i>`, `plot:<layer>:<i>`, `page`),
  series colors/styles, resolved/downsampled polylines, WYSIWYG overrides.
- `WorksheetPage`: sheet metadata, columns, visible-row range cells, summary
  metrics, formula text, linked-brushing rows.
- `ExplorerState`: filtered tree items, object details, property rows,
  references, recent projects.
- `AnalysisState`: tools schema, selected tool, form values, result summary,
  tables, parameters, preview curves/peaks, provenance note.
- `ConsoleState`: transcript entries, history, variables, runtime metadata,
  macro state; streamed output events.
- `TimelineState`: step nodes, branch metadata, current/redo markers, versions,
  selected step details.

Large data rules:

- Plot series and preview curves travel once per revision as Arrow arrays (or
  compact `f32`/`f64` buffers) and are cached in Rust; Rust does pixel-column
  LOD decimation and zoom/pan without bridge calls.
- Worksheet cells are fetched by visible row block and cached; prefetch
  adjacent blocks; edits are optimistic and reconciled against
  `worksheet.rows`.
- Every snapshot carries `revision`; responses include the revision they were
  computed from. Rust drops stale responses and coalesces redundant refreshes.
- One serialized mutation queue on the bridge (matching current serial reducer
  semantics); read-only queries may run concurrently.

### Interaction and latency budgets

- Rust UI thread never blocks on IPC. Dispatch via async worker/channel.
- Drag/resize/move: local element update + repaint at display refresh; commit
  `graph.apply` on pointer-up. Escape cancels locally with no command.
- Inline text editing: local buffer/caret in Rust; commit on Enter via command;
  Escape restores snapshot.
- Zoom/pan/hover: purely Rust; crosshair and readout from cached series.
- Target budgets: input handling ≤ 4 ms, frame ≤ 8.3 ms at 120 Hz for 2k-point
  graph; commit round-trip ≤ 30 ms typical, analysis runs async with progress
  events and cancellation.

## 5. Design System Implementation

- Transcribe `ui_plan.fig` variables into `gm-ui/src/tokens.rs`:
  dark/light chrome tables, paper/ink roles, series palette, typography scale,
  4 px spacing, radii, sizes (`menu_bar=40`, `toolbar=46`, `status_bar=26`,
  `nav=216`, `inspector=308`, `inspector_rail=42`, `canvas_tab_bar=36`,
  `sheet_tab_bar=32`, `dialog=684`), motion timings.
- Add a token parity test that reads a generated JSON snapshot from
  `ui_plan.fig` / existing `design.py` values and asserts exact hexes/sizes.
- Bundle Inter and JetBrains Mono; set tabular numerals in numeric cells,
  data tables, timeline times, shortcuts and status readouts.
- `gm-ui` widget set: `Button` (primary/secondary/ghost/danger/selected/
  icon), `IconButton`, `Tooltip`, `Badge`, `Card`, `TextInput`,
  `NumberInput`, `Select`, `Toggle`, `Checkbox`, `Slider`, `Tabs`,
  `Accordion`, `Table` / virtual `ListView`, `Tree`, `Dialog`, `ConfirmDialog`,
  `Toast`, `Popover`, `Menu`, `MenuBar`, `CommandPalette`, `Metric`,
  `EmptyState`, `SectionHeader`, `ColorPicker`, `PathInput`, `SplitPane`.
- Custom icons authored as SVG/vector paths matching the design; no emoji/glyph
  fallbacks.
- Theme switching updates design tokens immediately; dark/light chrome and
  canvas theme are independent preferences.

## 6. Workspace Specifications

### Figure workspace (highest risk, build first)

- Canvas: custom GPUI element rendering paper, workspace blueprint grid,
  panels, axes/spines, major/minor ticks, tick labels, axis labels, title,
  legend, annotations (bold/leader line), reference lines, drawings, series
  styles (line/scatter/line+symbol/bar/area/step/errorbar/colour-mapped/
  heatmap/contour/3D projection placeholders), selection frame/handles,
  crosshair, hover popover, linked-brushing rings.
- Interactions: hit-test from layout rects; click select; drag move; resize
  handles for text size; double-click inline edit with caret; arrow nudge
  (Shift 10 px); Delete; zoom/pan; Fit/+/−; Ctrl/Cmd+0/=/−; F2/Enter/Escape;
  Ctrl/Cmd+Z/Shift+Z/Y.
- Inspector: collapsible Figure / Axes / Selection / Layers & Plots /
  Objects / Layout accordions with native controls, 308 px / 42 px rail.
- Graph tabs with paper metadata (`FIGURE 1 · PAPER`, mm × DPI, panel/layer
  badges), canvas hints, mode tools (Select/Pan/Text).
- `gm-figure` tests: layout DTO hit targets, drag math, handle resize,
  inline edit reducer, scene bounds, zoom/pan transforms, golden renders.

### Worksheet workspace

- Virtualized grid with sticky headers, row/column indices, frozen first
  column, typed cell formatting, range selection, inline editing, clipboard
  blocks as single undo steps, formula bar (`fx`, ref, computed value), sheet
  tabs, status hint, column inspector with formula/fill/preview and summary
  metrics (MIN/MAX/MEAN/STD DEV).

### Explorer

- Filterable project tree, object summary metric tiles, columns/plots/sheets
  table, quick actions, object-properties inspector with USED BY references,
  recent projects, live feed card.

### Analysis

- Grouped tool list with searchable/shortcut access; forms generated from
  bridge tool schema; summary metrics, result table, parameter table, custom
  Rust-drawn curve/peak preview panel; Export table / Add as columns / Plot on
  active graph / Annotate on graph actions.

### Console

- Scripts/macros panel, transcript with streamed stdout/stderr/results,
  syntax-token highlighting for GraphMatrix hints, history navigation,
  completions, multi-line input, Run/Stop/Clear, session runtime metadata,
  namespace variables, macro recorder, last-run metrics, API quick reference.
  Console runs in the sidecar; Stop sends `console.interrupt`.

### Timeline

- Branching tree with main/side branches, current/past/future markers,
  virtualized step list, Step details panel (command, target, range, values,
  branch metadata), named versions with restore/create, copy undo snippet,
  compare feedback, branch switching.

### Dialogs and shell

- Open/save project, import preview, export graph with format cards + paper
  summary + size/DPI/background/grid/aspect options, export all/sheet/script/
  bundle, templates, preferences (canvas theme, chrome theme, export defaults,
  autosave, wheel zoom, discard warnings), shortcuts editor with conflict
  checks, live data, batch import/analysis recipes, digitizer, versions, color
  picker, rename/confirm/error dialogs.
- Native menu bar with all File/Edit/Data/Graph/Analyze/Export/View/Tools/Help
  entries, contextual toolbar per workspace, command palette, status bar.
- Keyboard shortcuts, tooltips, focus rings, accessibility labels, IME-safe
  text inputs, window resize/min-size persistence.

## 7. Milestones and Gates

### Phase 0 — Spike + scaffold (1–2 weeks)

- Cargo workspace with `graphmatrix-gpui`, `gm-ui`, `gm-bridge`, `gm-app`;
  GPUI window opens 1440 × 900 with bundled fonts and tokens.
- Custom shell: sidebar, menu bar, toolbar, status bar, workspace switching,
  dark/light themes matching `ui_plan.fig` frames 01/03 shell geometry.
- Python sidecar handshake + `project.open` + full snapshot for the sample
  project; explorer tree renders real data.
- Golden screenshot harness (offscreen/Xvfb) and bridge protocol fixture.
- Gate: shell screenshot diff against design within agreed tolerance
  (geometry exact; antialias/text tolerance documented); app starts sidecar
  and closes cleanly.

### Phase 1 — Read-only workspaces (3–4 weeks)

- `gm-figure` renders the full figure layout DTO: paper, axes, ticks, labels,
  titles, legends, series (all 2D styles), annotations, reference lines,
  drawings, grid, hover crosshair/readout, selection chrome (read-only zoom/pan
  first).
- Virtualized worksheet, explorer detail/property panels, analysis schema/results
  read-only, console transcript/variables, timeline tree/details.
- Export dialog; menus/toolbars wired to read-only actions.
- Gate: all nine design frames have rendered equivalents at 1440 × 900;
  2k-point hover/pan at 120 Hz on reference machine; no UI call blocks on IPC.

### Phase 2 — WYSIWYG figure editing parity (4 weeks)

- Hit testing/selection/handles/move/resize/inline edit/nudge/delete/
  undo-redo; layout overrides and drawings through bridge commands.
- Graph tabs, layers/plots inspector, graph type/journal/theme/templates,
  multi-panel layouts, log scales, minor ticks, axis visibility, panel gaps,
  plot styles, hover/linked brushing, zoom/pan, fit.
- Project new/open/save/autosave/versions/timeline jump; import/export/bundle
  from bridge.
- Gate: GPUI_PLAN M1/M2/M4 functional checks ported to Rust; Python command
  stack and matplotlib export see identical model state; layout override
  roundtrip tests.

### Phase 3 — Data + analysis + automation parity (3–4 weeks)

- Worksheet editing, range clipboard, formula bar, column metadata/formula/
  fill/preview/summary, row/col operations, plot selected.
- Explorer rename/duplicate/delete/open/plot/recent/live.
- Analysis tool schema forms, run/cancel/progress, result actions, preview.
- Console execution/completions/history/macros/scripts/suggestions; timeline
  goto/versions/compare; digitizer; live data; batch import/recipes; provenance
  log; preferences/shortcuts persistence.
- Gate: shared scenario script driven through the UI produces the same project
  file and export artifacts as Qt; analysis result tables match fixtures.

### Phase 4 — Shell polish and accessibility (2–3 weeks)

- Command palette, shortcut rebinding/conflicts, all dialog states/errors,
  drag-and-drop files, IME, focus order, keyboard-only navigation, screen
  reader labels, tooltips, reduced motion, DPI scaling.
- Gate: accessibility checklist; no regressions in 1440×900 and 1920×1080;
  Wayland/X11 smoke tests.

### Phase 5 — Packaging, CI and cutover (2–3 weeks)

- Build Rust binary + Python sidecar with PyInstaller (existing spec extended
  to bundle the bridge entry point and resources); per-OS bundles/installers.
- CI: `cargo fmt/check/clippy`, Rust unit tests, Python bridge/contract tests,
  headless screenshot diffs on Linux (plus smoke on macOS/Windows).
- Performance report (120 Hz drag/pan, startup time, snapshot/IPC latency,
  memory); parity sign-off checklist against `ui_plan.fig` and Qt features.
- Replace `graphmatrix-gpui` script with the Rust binary; remove
  `gpui_toolkit` extra and Python IR shell; keep Qt shipping until parity gate
  explicitly passes.

## 8. Testing and Verification

- Rust unit tests: tokens, geometry/hit-testing, interaction reducers, virtual
  list/window math, protocol codec, Arrow decode.
- Bridge tests (`pytest`): every method roundtrip against golden JSON fixtures;
  command semantics and undo/redo; file roundtrip; analysis/export parity with
  existing tests.
- Screenshot golden tests: render reference fixtures headlessly and compare
  against `ui_plan.fig` exports with perceptual diff; assert layout metrics
  (sidebar 216, inspector 308/42, toolbar 46, etc.) structurally as well as
  visually.
- Interaction tests: inject pointer/key events in GPUI test context; verify
  selection, drag commit count (one command per drag), inline edit, shortcuts.
- Performance benchmarks in CI on Linux: reducer/frame budget, snapshot size,
  IPC latency, large worksheet scroll, 100k-point plot LOD.

## 9. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| GPUI pre-1.0 API churn | Pin exact commit/release; isolate in `gm-ui` widgets and one `gpui` dependency; update deliberately. |
| Sidecar IPC latency for property edits | Serialized mutation queue, optimistic UI for sliders/text, coalesce updates, Arrow for arrays; keep `CoreBridge` trait so PyO3 in-process can replace IPC later. |
| Snapshot size for large sheets/graphs | Range/block queries, Arrow IPC, visible-row cache, decimation in Rust, revision-aware delta updates. |
| Figure layout vs matplotlib export drift | Python layout DTO is the single geometry contract; override roundtrip and export position tests in both Python and Rust. |
| Text metrics/fonts differ from design | Bundle Inter/JetBrains Mono; use GPUI text measurement; test at 1×/2× DPI; keep conservative fallback for hit boxes. |
| Scope explosion (Qt parity is wide) | Vertical slices: figure first, then worksheet/explorer, then analysis/console/timeline; explicit gate per phase; Qt remains reference. |
| Python sidecar crash during console execution | Supervise child; restart bridge with autosave/project recovery; report error in UI; console executes off UI thread. |
| Packaging Python + Rust per OS | Extend existing PyInstaller bundle for bridge runtime; shippable developer mode via installed Python first; test clean-VM installs. |

## 10. Definition of Done

- `graphmatrix-gpui` opens directly in GPUI with no `gpui_toolkit` dependency.
- All nine `ui_plan.fig` screens match at 1440 × 900 in dark and light chrome,
  with custom widgets, icons, typography and sidebar composition.
- WYSIWYG figure editing, worksheets, explorer, analysis, console, timeline,
  dialogs, preferences, shortcuts, live data, digitizer, batch recipes,
  versions and export maintain Qt/core parity on shared fixtures.
- Scientific outputs (project files, analysis results, exported figures and
  bundles) are unchanged; `core/` remains the single source of truth.
- Release bundles and CI jobs exist for Linux/macOS/Windows, with performance
  report and parity checklist signed off before replacing the experimental
  Python-host frontend.
