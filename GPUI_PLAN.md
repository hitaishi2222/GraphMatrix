# GraphMatrix GPUI Frontend — Migration Plan

> **Historical document — retired Python `gpui-toolkit` host plan.**
> This plan is superseded by the native Rust/GPUI implementation (`crates/*`) and
> the Python sidecar (`graphmatrix.bridge`). The Python `gpui-toolkit` frontend
> was removed in 0.0.4. Statements below about Qt/PySide6 remaining the shipping
> UI or about a Python-host runtime describe an earlier prototype and are **not
> current instructions**. See [`docs/GPUI.md`](docs/GPUI.md),
> [`PLAN.md`](PLAN.md), and
> [`docs/historical/qt-python-host.md`](docs/historical/qt-python-host.md).


Status: **experimental, isolated on the `gpui` branch**. Nothing in this plan is
merged into `dev`/`main` until the GPUI frontend reaches feature parity and passes
its own acceptance gates.

> Superseded UI direction: see `RUST_GPUI_PLAN.md` for the plan to replace the
> Python `gpui-toolkit` host shell with a native Rust GPUI UI while keeping the
> Python scientific core.

> Design update: the shell now implements the `ui_plan.fig` **Precision
> Instrument** system — graphite/photon design tokens, paper-and-ink figure
> canvas, graph/sheet tabs, worksheet formula bar and summary metrics,
> Explorer filtering and tables, analysis result preview, console session
> inspector, timeline step details, restyled export dialog and 1440 × 900
> frames. Tokens live in `src/graphmatrix/gpui/design.py`; see `docs/GPUI.md`.
>
> Progress update: the desktop shell (native menu bar, toolbars, Explorer,
> Figure, Worksheet, Analysis, Console and Timeline workspaces, inspector,
> native dialogs, preferences, shortcuts, versions, timeline, live data,
> batch import/analysis, digitizer, templates, 3D Scene2D previews, drawings
> export, autosave) and the M1–M4 parity tracks are implemented and covered by
> headless tests. See `docs/GPUI.md` for the current feature map, architecture
> and remaining M5 packaging/CI limitations.

## 1. Why a second frontend

The Qt/PySide6 frontend is mature and stays the shipping UI. The GPUI frontend is
for two things Qt + embedded matplotlib do not deliver well enough:

1. **Direct-manipulation, OriginPro-style WYSIWYG figure editing.** A figure is a
   vector scene: click any title, axis, tick label, panel, legend, annotation,
   reference line, series or text; drag to move; resize with handles; edit text
   inline; nudge with arrow keys. No modal "edit properties" round-trip for every
   visual change.
2. **High refresh-rate interaction.** GPU-rendered canvas with incremental scene
   patches, targeting 120 Hz drag/zoom/pan on a 120 Hz display and keeping the
   Python event handler under the frame budget.

Non-goals for this branch: changing the data model, changing analysis maths,
changing project format, changing the CLI/MCP contracts, or removing Qt. `core/`
remains the single source of truth and stays Qt-free.

## 2. Runtime choice

Use the **GPUI runtime exposed by `gpui-toolkit`'s Python host**
(`pip install gpui-toolkit`, wheel bundles the native `gpui-python-host`).
Rationale:

- GraphMatrix is Python-first: all analysis, I/O, scripting, MCP, recipes and
  export live in `graphmatrix.core`. The Python GPUI runtime hosts the app
  in-process, so `core/` objects and commands are reused directly — no second
  model, no IPC serialization tax for every analysis call.
- The native Rust host renders GPUI elements and `Scene2D` retained vector
  primitives on the GPU (Metal/DX12/Vulkan). `Scene2D` exposes exactly what a
  WYSIWYG figure editor needs: rects, rounded rects, circles, lines, paths,
  text, groups, transforms, clipping, hit IDs, pointer/keyboard input and
  revision-checked patches.
- `longbridge/gpui-kit` (the website linked in the original discussion) is a
  Rust component framework without a first-party Python binding. A Rust
  `gpui-kit` app would be a separate binary with a Python RPC bridge; it can be
  revisited later behind the same scene/document boundary, but it is not the
  fastest path to a working WYSIWYG frontend.

The new code lives under `src/graphmatrix/gpui/` and imports `gpui_toolkit`
lazily so core tests and the Qt app never require it. Optional extra:

```toml
[project.optional-dependencies]
gpui = ["gpui-toolkit>=0.11.1,<0.12"]
```

Entry points: `python -m graphmatrix.gpui [project.rsproj]` and
`graphmatrix-gpui`.

## 3. Architecture

```
graphmatrix.core (unchanged, Qt-free)
        ▲ commands / model / resolve_plot / export
        │
graphmatrix.gpui.document      EditorState: project, active graph, selection,
        │                      edit buffer, pan/zoom, layout overrides
        ├── layout.py          Graph -> FigureLayout (pure geometry, no GPUI)
        ├── scene.py           FigureLayout + selection -> GPUI Scene2D nodes
        ├── interactions.py    pointer/key reducer -> selection/drag/edit ops
        └── app.py             GPUI App: sections, sidebar, canvas event loop,
                               action dispatch, patch emitter
```

### 3.1 Pure-Python geometry core (headless testable)

`layout.py` turns a `Graph` + `Project` + theme into a `FigureLayout`:

- page/figure rectangle in scene coordinates, zoom/pan transform;
- panels for every layer according to graph type/layout (single, stack,
  double-Y, X-twin, grid, stacked-line bands);
- axes geometry (spines, ticks, tick labels, axis labels) using linear/log
  scales and `Layer.x_min/x_max/y_min/y_max`, with data-derived limits when
  unset;
- resolved series via `core.plotting.resolve_plot` / `core.bands`, sampled to
  screen polylines; decimation for high point counts;
- title, legend entries/box, annotations, reference lines, colourbar/3D
  placeholder and plot hit regions.

Every selectable object gets a stable ID and a rectangle:
`title`, `panel:<layer>`, `axis:<layer>:x|y|y2`, `label:<layer>:x|y|y2`,
`legend:<layer>`, `annotation:<i>`, `refline:<layer>:<i>`, `plot:<layer>:<i>`,
`page`.

Layout overrides (user drags/resizes text, offsets axes, moves legend) are stored
in `Graph.wysiwyg_layout` (new optional dict, serialized with the project and
generated scripts). Coordinates are fractions of the figure/panel so exports and
a resized canvas stay consistent. `Annotation.x/y` mutate directly through a
command; all other moves are undoable commands against `Graph.wysiwyg_layout`.

### 3.2 WYSIWYG interaction contract

- **Single click** selects the topmost hit target (handles first, then objects).
  Clicking empty canvas clears selection; clicking a series selects that plot
  and highlights it.
- **Drag** moves title, labels, legend, annotations, reference lines, or the
  selected axis (changes its offset). Dragging a panel/plot pans its data view
  or drags a point when in point-edit mode later.
- **Selection frame** with 8 handles around text-like objects; side handles
  resize font size (drag up/right grows, down/left shrinks). Resize is live with
  a minimum font size.
- **Double-click** on text-like object enters inline editing (caret drawn in
  scene; typing/Backspace/Enter/Escape handled by Python key reducer).
  Enter commits, Escape cancels. Editing goes through commands (undoable).
- **Keyboard**: arrows nudge by 1 screen px (Shift = 10 px), Delete removes the
  selected annotation/reference line/plot/layer, Ctrl/Cmd+Z undo, Ctrl/Cmd+Shift+Z
  / Ctrl+Y redo, Ctrl/Cmd+A select all text? (reserved), Escape deselects/cancels,
  F2/Enter edits text, Ctrl/Cmd+0 fit, Ctrl/Cmd+= zoom in, Ctrl/Cmd+- zoom out.
- **Hover**: pointer over plots shows nearest data point readout (value/row),
  highlight point; cursor feedback via selection frame geometry.
- **Scene updates**: only send `Scene2DPatch` between consecutive revisions while
  dragging; full replace on graph switch/project load.

### 3.3 Application shell (feature parity tracks)

1. **Figure workspace (P0)**: WYSIWYG canvas, graph selector, layers/plots list,
   inspector panel (title, axes, labels, legend, plot style, reference lines,
   annotations), undo/redo, zoom/fit, grid/hover toggles, save/open project.
2. **Worksheets (P1)**: virtualized table scene / GPUI data table for typed
   columns, cell editing, formula bar, row/column ops; linked brushing with
   graph points.
3. **Analysis (P1)**: all existing analysis dialogs ported as GPUI forms using
   `ui.*` widgets; results tables; recipes and batch runs from core.
4. **Automation & I/O (P1)**: console, command palette, import/export dialogs,
   analysis bundle, templates, journal presets, preferences, shortcuts.
5. **3D / digitizer / live / timeline (P2)**: digitizer overlay canvas; 3D
   scene via GPUI mesh/scene3d or an embedded surface; timeline panel; live data.
6. **MCP/IPC (P2)**: keep existing Qt IPC bridge; expose equivalent editor
   commands on the GPUI state so agents can drive selection/drag/edit too.

## 4. Milestones and acceptance gates

### M0 — Plan + skeleton (this commit)
- Branch `gpui`; plan; optional dependency; pure-Python model/layout/scene/
  interaction skeleton; headless tests; IR dump smoke test.

### M1 — WYSIWYG figure MVP
- Render a real project graph from `Project` (title, panels, axes, ticks,
  labels, legend, plots, annotations, reference lines, grid) in `Scene2D`.
- Hit-test/select every object; drag move; text resize handles; inline text
  edit; annotations/ref lines undo/redo through `CommandStack`; arrow-key nudge.
- Click/drag latency budget: reducer ≤ 8 ms for 2k-point graph on laptop;
  patch diff ≤ 64 KiB per drag frame; no full-scene rebuild on move.
- Headless tests for layout, hit targets, drag math, scene validation, patch
  application, undo/redo; live smoke test under Wayland/X11.

### M2 — Full figure editor parity
- Multi-panel layouts (stack, X-twin, grid, double-Y, stacked-line), plot styles
  (line/scatter/line+symbol/bar/area/step/errorbar, colour-mapped/heatmap/
  contour), tick direction/minor ticks, axis visibility, log scales, legends,
  panel gaps, theme changes, hover readout, linked brush, zoom/pan, copy style.

### M3 — Shell parity
- Project tree, tabs, menus/toolbar/command palette/shortcut editor, worksheet
  grid + editing, properties inspector, preferences/themes, file dialogs,
  recent files, save/open, version timeline, MCP/IPC.

### M4 — Analysis + export parity
- All analysis dialogs/results, digitizer overlay, recipes/batch/pipelines,
  export settings + bundle, embedded console, macro record/play.
- Publication export remains matplotlib-backed from the same `Graph`; WYSIWYG
  layout overrides are honoured by both canvas and exporter.

### M5 — Packaging + CI + migration gate
- `graphmatrix-gpui` PyInstaller bundle per OS; CI job for GPUI tests + headless
  IR validation; docs; performance report (120 Hz drag on reference machine);
  parity checklist signed off; only then consider merging to main.

## 5. Parallel workstreams (sub-agents)

To avoid file conflicts each sub-agent owns a disjoint set of files:

| Workstream | Files | Deliverable |
|---|---|---|
| A — Model & geometry | `src/graphmatrix/gpui/geometry.py`, `layout.py`, `document.py` | Pure-Python layout with selections, updates, undoable commands; unit tests. |
| B — GPUI scene & interaction | `src/graphmatrix/gpui/scene.py`, `interactions.py` | Scene2D node builder, hit test, drag/resize/inline edit reducer; unit tests. |
| C — App shell & runtime | `src/graphmatrix/gpui/app.py`, `__main__.py`, `inspector.py` | Running GPUI window, canvas event loop, sidebar inspector, actions, patches; smoke test. |
| D — Docs/packaging/tests | `docs/GPUI.md`, `pyproject.toml`, `tests/test_gpui_*.py` | Install/run docs, optional extra, CI-friendly tests, IR dump check. |

Integration is done by the primary agent after all four land. Rules: no edits to
`src/graphmatrix/core/` except the additive `Graph.wysiwyg_layout` field and its
serialization/export; no Qt imports in `graphmatrix.gpui` except the existing
IPC bridge wrapper; `gpui_toolkit` imported lazily in `app.py`/`__main__.py`
only.

## 6. Risks and guard rails

- `gpui-toolkit` is pre-1.0; pin `>=0.11.1,<0.12` and keep rendering behind our
  own `FigureLayout`/`Scene2D` builder so a later Rust `gpui-kit` host or a
  newer toolkit version is a backend swap, not a rewrite.
- WYSIWYG layout vs matplotlib export drift: layout overrides live on the Graph
  and the exporter must consume them (M4 gate includes pixel/positions checks).
- Large datasets: decimate polylines to canvas pixel budget (LOD) before
  building Scene2D; never send every raw point to the host.
- Text metrics: Scene2D does not expose text measurement to Python; use a
  conservative width estimate for hit boxes/caret; verify on real display.
- Keep Qt frontend fully green: run `pytest`, `ruff`, `ty` before each commit.
