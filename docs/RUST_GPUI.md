# Native Rust GPUI implementation notes

The shipped desktop UI is the Rust workspace in `crates/`, built directly on
GPUI (`gpui = 0.2.2`, with a local patched copy under `vendor/gpui`). The Python
scientific core runs in a Qt-free sidecar (`python -m graphmatrix.bridge`).

For architecture, user-facing behavior, and current limitations see
[GPUI](GPUI.md). For setup, system libraries, and tests see
[Development](development.md).

## Workspace layout

```text
Cargo.toml                 workspace (edition 2024, version 0.0.x)
crates/
  graphmatrix-gpui/        binary, flags (`--demo`, `--smoke-test`, workspace/theme/export)
  gm-app/                  shell, menus, toolbars, sidebar, dialogs, workspaces,
                           actions, preferences/recents/shortcuts, native export
  gm-ui/                   Precision Instrument tokens, icons, bundled fonts,
                           widgets, UI zoom, text outlines
  gm-figure/               paper figure layout, Scene2D marks, sampling, hit
                           geometry, 3D projection, SVG generation
  gm-worksheet/            worksheet grid, formula bar, column inspector
  gm-analysis/             analysis tools, forms, results, preview chart
  gm-console/              scripts/macros, transcript, prompt, completions
  gm-timeline/             branching history tree, step details, versions
  gm-bridge/               serde DTOs, sidecar supervisor, framed JSON client,
                           embedded demo snapshot fixture
assets/fonts/              Inter + JetBrains Mono (bundled)
assets/icons/              Lucide SVGs (ISC)
contracts/demo_snapshot.json   golden snapshot shared by Rust and Python
src/graphmatrix/bridge/    Python sidecar runtime/server/DTOs/live IPC
```

## Build and run

```bash
cargo build --release -p graphmatrix-gpui
./target/release/graphmatrix-gpui [project.rsproj]
./target/release/graphmatrix-gpui --smoke-test
```

Development: `cargo run -p graphmatrix-gpui`. The binary opens a 1440 × 900
window. On startup it starts the bundled `graphmatrix-bridge` sidecar if
present, otherwise a Python interpreter that can import `numpy`/`matplotlib`
running `-m graphmatrix.bridge` from the checkout `src/`. It performs
`app.handshake`, `project.open`/`project.new`/`snapshot.full`
(`--demo` only), and polls sidecar events. A failed connection shows a
persistent disconnected banner with reconnect/recovery actions; it does not
silently use demo data.

Environment controls:

- `GRAPHMATRIX_BRIDGE` — explicit sidecar executable path.
- `GRAPHMATRIX_RESOURCE_DIR` — directory to search for a bundled sidecar.
- `GRAPHMATRIX_PYTHON` — interpreter used for source-checkout sidecar runs.
- `GRAPHMATRIX_NO_BRIDGE=1` — disable sidecar for UI development (mutations
  disabled; disconnected state unless `--demo`).
- `GRAPHMATRIX_DEMO=1` — explicit demo snapshot mode.
- `GRAPHMATRIX_RSVG` — `rsvg-convert` path for PDF/EPS export.

Useful flags for parity/screenshot work:

```bash
graphmatrix-gpui --workspace figure|worksheet|explorer|analysis|console|timeline
graphmatrix-gpui --theme light|dark
graphmatrix-gpui --collapsed              # 42 px inspector rail
graphmatrix-gpui --menu graph             # Graph menu open
graphmatrix-gpui --export                 # Export figure dialog
graphmatrix-gpui --tab 1                  # second graph tab
graphmatrix-gpui --smoke-test             # headless handshake/snapshot check
```

## Implemented interactions

- Sidebar workspace switching, graph tabs, sheet selection, project cards,
  status bar, and workspace-specific toolbars.
- Figure paper: select/deselect/drag annotations, double-click/F2 inline text
  edit, arrow-key nudge (Shift = 10 px), Escape cancel, zoom controls
  (Fit/+/−), Grid/Readout toggles, inspector collapse/rail, hover crosshair
  sampling, graph type/style pickers, 3D rotate/pan/zoom, reference lines,
  drawings, and linked-brushing rings.
- Export dialog: format cards, width/height/resolution summary, preserve zoom,
  transparent/white background, grid/aspect options, cancel/confirm; native
  SVG/PNG/JPEG/TIFF writer and rsvg-backed PDF/EPS conversion.
- Worksheet: virtualized grid, inline edit, keyboard navigation, range
  copy/cut/paste, formula bar, column inspector/fill/formula, row/column ops.
- Analysis/Console/Timeline: schema-driven forms and results, transcript/run/stop,
  scripts/macros, branching timeline and named versions.
- Light/dark chrome, UI zoom, preferences, recent projects, command palette,
  shortcut reload from `shortcuts.json`.

## Python bridge

`src/graphmatrix/bridge/` has no Qt or `gpui_toolkit` imports:

- `demo.py` builds the golden Precision Instrument snapshot.
- `layout_adapter.py` serializes pure-Python layout geometry into versioned DTOs
  with stable hit ids (`title`, `panel:<layer>`, `axis:<layer>:x|y`,
  `label:<layer>:...`, `legend:<layer>`, `annotation:<i>`,
  `refline:<layer>:<i>`, `plot:<layer>:<i>`).
- `runtime.py` owns `EditorState`, project, command/undo history, autosave
  recovery, preferences, console namespace, analysis, timeline/versions,
  import/export, templates/journals, live/batch/digitize, and provenance.
- `server.py` speaks `u32` little-endian + UTF-8 JSON frames on stdin/stdout
  (protocol v1, 64 MiB max); logs go to stderr. Console/script runs are
  dispatched asynchronously so `console.interrupt` can stop them.
- `ipc_server.py` serves the same-user live endpoint (`ipc-<pid>.sock` and
  `ipc-<pid>.json` on POSIX; a token-protected `127.0.0.1` TCP port in
  `ipc-<pid>.json` on Windows) for MCP live tools and UI action dispatch.

Run standalone:

```bash
PYTHONPATH=src python -m graphmatrix.bridge [--project path.rsproj]
```

Implemented method groups: `app.*`, `prefs.*`, `project.*` (including autosave
recovery), `snapshot.*`, `editor.undo/redo`, `session.*`, `graph.*`,
`drawing.*`, `worksheet.*`, `workbook.*`, `analysis.*`, `console.*`, `macro.*`,
`timeline.*`, `versions.*`, `import.*`, `export.*`, `template.*`,
`journal.apply`, `live.*`, `batch.*`, `digitize.run`, `history.log`,
`provenance.state`. Mutations support `base_revision`/`request_id`; stale
revisions are rejected with code `-32002`.

## Tests

```bash
python -m pytest -q
cargo test --workspace --exclude graphmatrix-gpui
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
```

Python tests cover core model/I/O/analysis/export, bridge framing/handshake/
snapshot contract, graph/worksheet/analysis/console/timeline mutations, layout
DTOs, Origin import, MCP/live helpers, and design-token parity. Rust tests
cover figure geometry/marks/3D projection/SVG, design tokens, bridge framing
and snapshot deserialization, app/action state, and native export. Regenerate
the golden snapshot with `python scripts/build_demo_snapshot.py` only when the
contract intentionally changes.
