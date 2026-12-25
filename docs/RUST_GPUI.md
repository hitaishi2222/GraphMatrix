# Native Rust GPUI frontend

This is the Phase 0/1 slice of the rewrite described in `RUST_GPUI_PLAN.md`: a
native Rust desktop UI built directly on GPUI (pinned to `gpui = 0.2.2`) with
the Python scientific core kept behind a Qt-free JSON sidecar.

## Layout

```text
Cargo.toml                 workspace
crates/
  graphmatrix-gpui/        binary, CLI flags, sidecar bootstrap
  gm-app/                  shell, menus, toolbars, sidebar, dialogs, workspaces
  gm-ui/                   Precision Instrument tokens, embedded icons, widgets
  gm-figure/               paper figure scene + deterministic layout geometry
  gm-worksheet/            worksheet grid, formula bar, column inspector
  gm-analysis/             analysis tools, setup form, results and preview chart
  gm-console/              scripts, transcript, prompt/completions, session
  gm-timeline/             branching history tree + step details
  gm-bridge/               serde DTOs, sidecar client, embedded demo snapshot
assets/
  fonts/                   Inter + JetBrains Mono (bundled)
  icons/                   Lucide SVGs (ISC)
contracts/demo_snapshot.json   golden UI snapshot shared by Rust and Python
src/graphmatrix/bridge/    Qt-free Python sidecar (`python -m graphmatrix.bridge`)
```

## Build and run

```bash
cargo build -p graphmatrix-gpui      # or cargo run -p graphmatrix-gpui
```

The binary opens a 1440 × 900 window. On startup it tries to spawn
`python -m graphmatrix.bridge` (resolved from the checkout's `src/`), performs
the `app.handshake` + `snapshot.full` exchange and falls back to the embedded
`contracts/demo_snapshot.json` fixture if Python is unavailable. Set
`GRAPHMATRIX_NO_BRIDGE=1` to force the fixture, or `GRAPHMATRIX_PYTHON=...` to
pick a Python interpreter.

Useful flags for parity/screenshot work:

```bash
graphmatrix-gpui --workspace figure|worksheet|explorer|analysis|console|timeline
graphmatrix-gpui --theme light --collapsed       # light chrome + 42 px inspector rail
graphmatrix-gpui --menu graph                    # Graph menu + Graph type submenu open
graphmatrix-gpui --export [--format 1]           # Export figure dialog
graphmatrix-gpui --tab 1                         # Calibration curve graph tab
```

## Implemented interactions

- Sidebar workspace switching, graph tabs, sheet selection, sidebar project
  cards, status bar and workspace-specific toolbars.
- Figure paper: select/deselect the annotation, drag it (one layout override
  committed on release), double-click or F2/Enter for inline text editing,
  arrow-key nudge (Shift = 10 px), Esc to cancel, zoom controls (Fit/+/−),
  Grid/Readout toggles, inspector collapse/rail, hover crosshair that samples
  the cached series, and Graph type switching from the menu.
- Figure inspector toggles: Legend, Minor ticks, Y axis, Linear/Log scales,
  Bold, Leader line; layers/plots list.
- Export dialog: format cards, width/height/resolution summary, preserve zoom,
  transparent/white print background, grid/aspect checkboxes, cancel/confirm.
- View menu: workspace switches and Dark/Light chrome switch. Generic menus
  cover File/Edit/Data/Analyze/Export/Tools/Help entries.
- Escape closes menus, dialogs and inline edit; Enter commits inline edit or
  confirms the export dialog.

## Python bridge

`src/graphmatrix/bridge/` has no Qt or `gpui_toolkit` imports:

- `demo.py` builds the golden Precision Instrument snapshot.
- `layout_adapter.py` serializes the pure-Python `compute_layout` geometry into
  versioned DTOs with stable hit ids (`title`, `panel:<layer>`,
  `axis:<layer>:x|y`, `label:<layer>:...`, `legend:<layer>`, `annotation:<i>`,
  `refline:<layer>:<i>`, `plot:<layer>:<i>`).
- `runtime.py` owns `EditorState`, the project, undo/redo, preferences, console
  namespace, analysis runs, timeline versions, import/export and automation
  handlers.
- `server.py` speaks `u32` little-endian length + UTF-8 JSON frames on
  stdin/stdout; logs go to stderr.

Run standalone:

```bash
PYTHONPATH=src python -m graphmatrix.bridge [--project path.rsproj]
```

Implemented method groups: `app.*`, `prefs.*`, `project.*`, `snapshot.*`,
`editor.undo/redo`, `session.*`, `graph.*`, `drawing.*`, `worksheet.*`,
`analysis.*`, `console.*`, `macro.*`, `timeline.*`, `versions.*`, `import.*`,
`export.*`, `template.*`, `journal.apply`, `live.*`, `batch.*`, `digitize.run`,
`history.log`, `provenance.state`.

## Tests

```bash
python -m pytest tests/test_bridge.py tests/test_rust_gpui_tokens.py
cargo test --workspace
```

- `tests/test_bridge.py` covers framing, handshake/capabilities, snapshot
  contract, graph/worksheet/analysis/console/timeline mutations, layout DTO
  hit ids, export and project save/open roundtrip.
- `tests/test_rust_gpui_tokens.py` compares the Rust `gm-ui` dark/light
  palette and shell metrics against `graphmatrix.gpui.design`.
- Rust tests cover figure geometry/hit points, series sampling, bridge framing
  and demo snapshot deserialization.
