# GraphMatrix — Architecture Plan

A cross-platform desktop application for scientific data analysis and graphing,
positioned as an open alternative to tools like OriginPro.

This document is the source of truth for the **current architecture, locked
decisions, data model, and baseline risks**. Forward work and release gates live
in [`ROADMAP.md`](ROADMAP.md). Retired Qt/PySide6 desktop UI and Python
`gpui-toolkit` host details are kept only in clearly marked historical documents
([`docs/historical/qt-python-host.md`](docs/historical/qt-python-host.md),
`GPUI_PLAN.md`, `RUST_GPUI_PLAN.md`); do not use them as current instructions.

_Last updated: 2026-12-30 (Release 0.0.5, native trust baseline)._

---

## 0. Current baseline

| Area | Status | Notes |
|---|---|---|
| Desktop UI | Native Rust/GPUI | `graphmatrix-gpui` is the default and only shipped GUI. Six workspaces: Figure, Worksheet, Explorer, Analysis, Console, Timeline. |
| Scientific core | Frozen Python sidecar | `graphmatrix.bridge` runs `graphmatrix.core` in a child process; core owns the model, analysis, project I/O, export, recipes, and provenance. |
| Project format | `.rsproj` v3 | Zip archive with `project.json` and `arrays/*.npy`; atomic save, `.bak`, and autosave recovery. |
| Figure export | Rust + Python | Native UI exports SVG/PNG/JPEG/TIFF directly and PDF/EPS through `rsvg-convert`. CLI/MCP/bundles use the Python matplotlib exporter. |
| Native 3D | Rust Scene2D | Orthographic interactive 3D scatter/surface projections in the Rust figure renderer; no PyVista Qt canvas. |
| Live automation | MCP + sidecar IPC | Standalone MCP session tools work in-process; live tools use the sidecar's same-user Unix socket on POSIX. |
| Packaging | Native + sidecar | Release bundles contain `graphmatrix-gpui` and the PyInstaller-frozen `graphmatrix-bridge`. |
| Verification | Python + Rust suites | Run the Python and Rust test suites plus lint/format/type checks as documented in [`docs/development.md`](docs/development.md). Do not rely on historical test counts. |
| Documentation | Rewritten for 0.0.5 | Retired Qt/PyVista/Python-host claims moved to historical notes; CI covers Linux, Windows, and macOS. |

Release 0.0.5 hardens honesty and safety around this baseline: sidecar failure
must be visible and recoverable, bridge mutations must be revision-checked and
must not silently fail, Python command history is the single project-history
authority, and docs/CI/security/contributor governance must match the shipped
native application. See `ROADMAP.md` §4.

---

## 1. Vision and scope

### 1.1 What GraphMatrix is

A desktop application for scientists and engineers to:

1. **Import** measurement/simulation data from common formats (CSV/TSV/Excel,
   Parquet, HDF5/NetCDF, and Origin projects).
2. **Organize** it in typed worksheet columns (`X`, `Y`, `YErr`, `XErr`, `Z`,
   `Label`, `Group`, `Date`, `Text`, `Disregard`).
3. **Analyze** it with a correct, reportable statistics/fitting/signal toolkit.
4. **Graph** it at publication quality — multi-layer, multi-axis 2D plus native
   3D scatter/surface.
5. **Automate** it through the embedded Python console, macros, CLI, YAML
   pipelines, and MCP.
6. **Persist and reproduce** data, graphs, named versions, provenance, and
   analysis recipes in a versioned project file and reproducible bundles.

### 1.2 Non-goals

- **Origin write compatibility.** Origin import exists for reading `.opj`,
  `.opju`, `.ogw`, `.ogg`, `.ogm` projects and variants; writing `.opj` is not
  planned.
- **General spreadsheet.** The worksheet grid serves plotting and analysis.
- **Rewriting the scientific core in Rust.** Rust owns UI rendering and
  interaction; Python remains the scientific authority.
- **Web/cloud collaboration.** Desktop first.
- **Qt/Python-host frontends.** The PySide6 UI and Python `gpui-toolkit` host
  were removed in 0.0.4 and are not revived.

---

## 2. Locked decisions

| # | Decision | Choice | Rationale |
|---|---|---|---|
| D1 | Desktop UI | **Rust + GPUI (`graphmatrix-gpui`)** | Native rendering, direct-manipulation figures, high-refresh interaction, one shipped frontend. |
| D2 | Scientific core | **Python (`graphmatrix.core`) behind a sidecar** | Existing numerical ecosystem (NumPy/SciPy/lmfit/matplotlib) and project-model authority stay in one testable place. |
| D3 | UI/core seam | **Framed JSON RPC over stdio, protocol v1** | `u32` little-endian length + UTF-8 JSON; one writer per side; max frame 64 MiB; stdout reserved for protocol, stderr for logs. |
| D4 | Core authority | **Python owns project mutations and history** | Rust renders snapshots and sends commands; it must not fork scientific behavior. Mutation handling uses request IDs and base revisions; Python command history is authoritative. |
| D5 | Project file | **`.rsproj` v3 zip + binary `.npy` arrays** | Inspectable manifest, versioned format, atomic saves, backups, autosave recovery. |
| D6 | Publication export | **Two explicit paths** | Native UI: Rust figure SVG/raster plus `rsvg-convert` for PDF/EPS. CLI/MCP/bundles: Python matplotlib exporter. Shared fixtures and documented differences are roadmap work. |
| D7 | Packaging | **Rust binary + PyInstaller-frozen sidecar** | Release bundles run without a system Python scientific stack; checksums and SBOM accompany artifacts. |
| D8 | Live automation | **Same-user local IPC + MCP** | Loopback/same-user trust boundary; no remote exposure by default; security model documented in `SECURITY.md`. |
| D9 | Testing seam | **Headless Python + Rust suites and golden snapshot contract** | `contracts/demo_snapshot.json` is shared by the Rust `gm-bridge` and Python `bridge.demo`; layout geometry and design tokens have Python fixtures/tests. |
| D10 | Plugin/script API | **Python API shared by console, CLI, MCP, recipes** | Same commands and project model; plugin loader/custom importers remain headless Python APIs. |

---

## 3. Architecture

### 3.1 Processes and seam

```text
┌─────────────────────────────────────────────────────────────┐
│ graphmatrix-gpui (Rust/GPUI)                                │
│ gm-app shell/menus/workspaces/dialogs/actions/native export │
│ gm-ui tokens/widgets · gm-figure layout/Scene2D/SVG ·         │
│ gm-worksheet · gm-analysis · gm-console · gm-timeline        │
│ gm-bridge DTOs + sidecar supervisor + framed JSON client     │
└───────────────┬─────────────────────────────────────────────┘
                │ stdin/stdout framed JSON RPC, protocol v1
                ▼
┌─────────────────────────────────────────────────────────────┐
│ graphmatrix.bridge sidecar (Python; frozen in releases)      │
│ runtime · handler validation · snapshots · live IPC server   │
│         ▼                                                    │
│ graphmatrix.core (scientific + project-model authority)      │
│ model · commands · analysis · io · recipes · provenance      │
│ code_export · report · journals · templates · pipelines      │
└─────────────────────────────────────────────────────────────┘
                ▲
                │ optional same-user Unix socket (POSIX)
         MCP live tools / local agents
```

Standalone MCP sessions, the CLI, and headless scripts call
`graphmatrix.core` directly through `GraphMatrixAPI` and the same command stack.
The CLI `graphmatrix` launcher locates and execs the Rust binary.

### 3.2 Rust workspace

```text
crates/
  graphmatrix-gpui/  binary, startup flags, bridge connection/smoke mode
  gm-app/            shell, menus, toolbars, workspaces, dialogs, actions,
                     preferences/recents/shortcuts, native figure export
  gm-ui/             Precision Instrument tokens, icons, widgets, text/UI zoom
  gm-figure/         deterministic figure layout, Scene2D marks, hit geometry,
                     M4/LOD sampling, 3D projection, SVG generation
  gm-worksheet/      virtualized worksheet grid, formula bar, column inspector
  gm-analysis/       analysis tool rail, schema-driven form, results, preview
  gm-console/        script list, transcript, prompt, completions
  gm-timeline/       branching history tree, step details, versions
  gm-bridge/         serde DTOs, sidecar spawn/supervision, framed JSON client,
                     embedded contract snapshot fixture
```

### 3.3 Python package

```text
src/graphmatrix/
  core/
    model/          Project, Workbook, Worksheet, Column, Graph, Layer, PlotSpec,
                    Annotation, ReferenceLine, project serialization (v3)
    commands.py     CommandStack with branching timeline, undo/redo
    analysis/       descriptive, regression, fitting, peaks, deconvolution,
                    ranged, signal, statistics, digitize, result types
    io/             importer registry, delimited/excel/parquet/HDF5/Origin,
                    matplotlib publication export
    scripting/      GraphMatrixAPI + intent helpers
    recipes.py      JSON analysis recipes
    pipelines.py    YAML headless pipelines
    provenance.py   plain-language methods log
    code_export.py  project-to-Python script
    report.py       analysis bundles (project/data/figures/reproduce/methods)
    journals.py     publisher presets
    templates.py    graph style templates
    plot_themes.py  shared canvas/export theme tables
    live.py         headless delimited-file live source
    instance.py     running-instance metadata helper
    ipc.py          client/endpoint helpers for live control
  bridge/
    runtime.py      BridgeRuntime: EditorState, snapshots, RPC handlers
    server.py       stdin/stdout framed protocol server
    handlers.py     method registry and parameter validation
    dto.py          protocol metadata and DTO helpers
    demo.py         golden demo snapshot builder
    layout_adapter.py pure layout DTO serialization
    ipc_server.py   same-user live control socket server (POSIX)
  gpui/             pure Python layout/geometry/design helpers + contract tests
  mcp_server.py     FastMCP server: session tools + live tools
  cli.py             run/list/export/doctor + pipeline runner
  launcher.py        locate graphmatrix-gpui and exec it
  log.py             rotating state-dir log + stderr warnings
```

`src/graphmatrix/gpui/` no longer contains a runtime frontend. It holds pure
layout/design helpers used by the bridge and compatibility tests against Rust
tokens/geometry.

---

## 4. Data model and project format

| Type | Responsibility | Key fields |
|---|---|---|
| `Column` | one typed data series | `name`, `col_type` (`X`/`Y`/`YErr`/`XErr`/`Z`/`Label`/`Group`/`Date`/`Text`/`Disregard`), `units`, `comment`, `decimals`, `formula`, `mask`, `data: np.ndarray` |
| `Worksheet` | ordered columns and row count | `name`, `columns`, `num_rows` |
| `Workbook` | ordered sheets | `name`, `sheets` |
| `Graph` | figure with layers, layout and style | `name`, `layers`, `graph_type`, layout fields, `view3d`, `journal_preset`, `layout["wysiwyg"]`, `layout["drawings"]` |
| `Layer` | panel/plot layer | plots, axis scales/limits/labels, `y_mode`, ticks, legend, theme, reference lines |
| `PlotSpec` | series binding | `source`, `x`, `y`, `yerr`, `xerr`, `z`, `style`, `color`, `line_style`, `line_width`, `symbol`, `symbol_size`, `y_axis`, `cmap`, `legend` |
| `Project` | root document | `name`, `workbooks`, `graphs`, `versions`; atomic save/open |

`.rsproj` is a zip archive containing `project.json` (format `graphmatrix-project`,
`version: 3`) and binary numeric payloads under `arrays/*.npy`. Large arrays are
internalized to `.npy` entries on save and reloaded on open. Saves write a
temporary file and replace atomically, keeping `<name>.rsproj.bak`. Autosave
recovery writes per-project recovery files under the state directory and clears
them on explicit save. A newer format version or foreign archive is rejected
with a clear error.

---

## 5. Commands, history, and sidecar contract

- `CommandStack` in Python records model mutations, supports undo/redo, and
  keeps a branching timeline (`timeline`, `current`, `active_path`,
  `goto(node_id)`); pushing from an earlier node creates a branch.
- The sidecar exposes typed RPC method groups: `app.*`, `prefs.*`, `project.*`,
  `snapshot.*`, `editor.undo/redo`, `session.*`, `graph.*`, `drawing.*`,
  `worksheet.*`, `workbook.*`, `analysis.*`, `console.*`, `macro.*`,
  `timeline.*`, `versions.*`, `import.*`, `export.*`, `template.*`,
  `journal.apply`, `live.*`, `batch.*`, `digitize.run`, `history.log`,
  `provenance.state`, and autosave recovery methods.
- Protocol version 1 enforces a 64 MiB frame limit. `app.handshake` rejects a
  protocol mismatch. Mutations accept optional `base_revision` and `request_id`
  so stale requests are refused and responses can be matched; the sidecar
  increments and returns the project revision.
- `project.save` clears recovery state and returns the saved path/revision.
  Sidecar failure/EOF/timeout is surfaced to the UI; Release 0.0.5 requires a
  persistent disconnected state, disabled mutations, retry/reconnect, and
  autosave recovery instead of silently substituting demo data. `--demo` is an
  explicit screenshot/demo-only mode.
- The UI writes logs and errors to the active workspace/status bar; sidecar
  stderr carries Python logs. `console.run`/script execution is dispatched off
  the main RPC lock so Stop/interrupt can work while code runs.

---

## 6. Scripting, automation, and extensibility

- `GraphMatrixAPI` wraps the current `Project` and `CommandStack`; console,
  macros, CLI pipelines, MCP session tools, and batch scripts share it.
- Recipes store operation + parameters (not data) as JSON; supported
  operations: `descriptive`, `regression`, `fit`, `peaks`, `deconvolution`,
  `signal`, `slope`, `digitize`.
- YAML pipelines support `import`, `column`, `graph`, `plot`, `fit`, `analyze`,
  `digitize`, `export`, `save`, and `code`.
- Standalone MCP session tools operate in-process; live tools call the running
  sidecar over its same-user IPC socket (POSIX). `live_ui` can inspect/drive
  the GPUI window and action ids for automation and tests.
- `graphmatrix.plugins` exposes a Python plugin loader for headless/core
  extensibility and `register_importer` supports custom formats. The native UI
  does not currently surface a plugin menu; bundled plugins are legacy core
  surface area until a capability-scoped plugin platform is designed.

---

## 7. Verification, packaging, and governance

- **Python verification:** `python -m pytest -q`, `python -m ruff check src tests`,
  `python -m ruff format --check src tests`, `python -m ty check`.
- **Rust verification:** `cargo fmt --all -- --check`,
  `cargo clippy --workspace --all-targets -- -D warnings`,
  `cargo test --workspace --exclude graphmatrix-gpui`,
  `cargo build --release -p graphmatrix-gpui`.
- **Docs verification:** `python docs/build_docs.py` (warnings are errors).
- **MCP/live smoke and clean-checkout verification:** see
  [`docs/development.md`](docs/development.md).
- **Packaging:** `.github/workflows/release.yml` produces Linux, Windows, and
  macOS artifacts plus `install.sh`, `install.ps1`, and `SHA256SUMS`. Release
  0.0.5 adds checksum/SBOM/third-party-notice verification and clean-VM smoke
  tests before publishing; see [`docs/PACKAGING.md`](docs/PACKAGING.md).
- **CI:** Linux, Windows, and macOS jobs cover the Python and Rust gates,
  native smoke checks, and documentation build. Pre-commit runs fast Python
  hooks on commit and slower test/docs/Rust hooks on pre-push.
- **Toolchain policy:** `rust-toolchain.toml` pins Rust **1.95.0** with rustfmt
  and Clippy; MSRV is **1.95.0** (workspace edition 2024). Update the pin only
  after a stable release has been available for at least four weeks, CI is green
  on Linux/Windows/macOS, and any code fixes are in the same PR. Python minimum
  is 3.10.
- **Security and contribution:** see [`SECURITY.md`](SECURITY.md) and
  [`CONTRIBUTING.md`](CONTRIBUTING.md).

---

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Sidecar errors or disconnects hidden from users | Silent failure/data loss | Revision/request tracking, persistent disconnected state, no silent demo fallback, autosave recovery, explicit reconnect. |
| Synchronous full-snapshot RPCs | UI stalls on large projects / slow analysis | Console is already async/interruptible; 0.1.0 adds async scheduler, deltas, cancellation, and binary transport if profile-justified. |
| Rust/Python state divergence | Undo/timeline/snapshot mismatch | Python command history authoritative; Rust keeps only ephemeral view state and resyncs from revisioned snapshots. |
| Two export implementations drift | GUI vs CLI/bundle output differences | Shared fixtures/parity tests, explicit roles for native Rust vs matplotlib export, documented intentional differences. |
| Large or hostile project/Origin files | Crashes, memory pressure, malformed data | Format validation, size limits, malformed-archive tests, clear parse errors; treat imported files as untrusted input. |
| Packaging/signing gaps | Blocked installs, SmartScreen/Gatekeeper warnings | Required Linux/Windows/macOS CI, clean-VM smoke tests, checksums/SBOM, explicit unsigned labels until signing certs are available. |
| Vendored `gpui`/`xattr` patches | Security/maintenance drift | Document upstream commit, local patches, license notices, ownership, and upstream/remove path (ROADMAP §4.3). |
| Arbitrary code execution surfaces (console/MCP) | Local compromise if exposed | Same-user/loopback trust boundary, no built-in remote auth, private reporting, documented trust model in `SECURITY.md`. |

---

## 9. Changelog

| Date | Change |
|---|---|
| 2026-12-30 | Rewrote `PLAN.md` for the native Rust/GPUI + Python sidecar architecture (0.0.5 baseline). Moved Qt/PySide6, PyVista-canvas, and Python `gpui-toolkit` host details to `docs/historical/qt-python-host.md`; removed stale milestone/test-count claims. |
| 2026-12-30 | Added contributor/security governance, development guide, bootstrap script, issue/PR templates, and historical documentation split. |
