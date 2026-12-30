# Historical: Qt/PySide6 and Python-host frontends

> **Historical only. Not current instructions.**
> GraphMatrix 0.0.4 removed the Python Qt/PySide6 desktop UI
> (`graphmatrix.ui`, `graphmatrix.app`) and the Python `gpui-toolkit` host
> modules. The current and only shipped frontend is the native Rust/GPUI
> application (`graphmatrix-gpui`) with the Python sidecar
> (`graphmatrix.bridge`). For current behavior use [`../GPUI.md`](../GPUI.md),
> [`../USAGE.md`](../USAGE.md), and the repository [`README.md`](https://github.com/hitaishi2222/GraphMatrix/blob/main/README.md).
>
> Environment variables such as `QT_QPA_PLATFORM`, `pyqtgraph`, Qt platform
> libraries, PySide6, and the `gpui-toolkit` Python extra belong to this retired
> history. They are not needed or valid for the native UI.

This page preserves the retired design and implementation record so Git history
and older discussions remain understandable. It is not a supported setup path.

---

## 1. Qt/PySide6 desktop host (retired in 0.0.4)

### Design at the time

The original Milestones M0–M10 implemented a Python-first desktop application:

- **UI:** PySide6 (Qt), `QMainWindow` with docks/tabs, a project explorer tree,
  properties inspector, graph editor dock, embedded Python console, and
  tabbed workspace. Entry points were `graphmatrix.app:run` and the `ui/`
  package (`main_window.py`, `menus.py`, `actions.py`, panels, dialogs).
- **2D canvas:** pyqtgraph behind a `PlotCanvas` interface, with a matplotlib
  figure renderer for publication export. `Preferences` had a
  `canvas/backend` choice (`matplotlib` or `pyqtgraph`).
- **3D canvas:** optional `plot3d` extra (`pyvista` + `pyvistaqt`) embedded the
  PyVista/VTK scene in the Qt canvas; matplotlib 3D handled vector export.
- **Themes:** Qt style/QSS presets Classic/Modern Dark and Light, later shadcn
  Dark/Light; `QSettings` persisted theme, recent projects, and preferences.
- **Plugins/menus:** `graphmatrix.plugins` modules discovered at startup and
  added actions to a Qt **Plugins** menu via `PluginContext(window, registry,
  commands, plugins_menu)`.
- **Keyboard shortcuts:** Qt `QKeySequence`, plus a rebindable menu/toolbar
  shortcut dialog with conflict detection persisted to `QSettings`.
- **Platform/CI packaging:** PyInstaller Qt bundles, Qt platform plugin
  libraries, and headless tests run with `QT_QPA_PLATFORM=offscreen`. A Qt
  live MCP/IPC bridge (`core.ipc.IpcBridge`) used `QLocalSocket`/Qt timers.

### Original architecture sketch

```text
┌──────────────────────────────────────────────┐
│                 ui/  (PySide6)               │
│ MainWindow · docks · panels · PlotCanvas     │
└───────────────▲──────────────────────────────┘
                │ reads/mutates via Commands
┌───────────────┴──────────────────────────────┐
│                core/  (no Qt)                │
│ model · commands · io · analysis · scripting │
└──────────────────────────────────────────────┘
```

The core boundary rule survived the migration: the scientific/project-model
engine remains toolkit-free. Phase 2 of the retired planner proposed rewriting
hot paths in Rust (PyO3) or Cython behind that boundary. The actual 0.0.x
release instead froze the Python core as a sidecar process and rewrote the UI in
native Rust/GPUI.

### Original milestones (Qt era)

| Milestone | Historical content |
|---|---|
| M0 | Package skeleton, `Column`/`Worksheet`/`Workbook`/`Graph`/`Project`, `CommandStack`, PySide6 shell, read-only worksheet, minimal pyqtgraph canvas, plugin loader. |
| M1 | Editable worksheet grid, typed column properties/units/comments/decimals/masks/formulas, copy/cut/paste, column reorder, CSV/TSV/Excel/Parquet/HDF5 import, drag-and-drop import, binary `.rsproj` `.npy` payloads. |
| M2 | 2D canvas: multi-layer graphs, line/scatter/line+symbol/bar/area/step/errorbar, axes/scales/limits, legend, secondary Y, annotations, style templates, LOD downsampling, drag column to plot. |
| M3 | Analysis toolkit: statistics, regression, lmfit nonlinear fits, peaks/FWHM, Gaussian/Lorentzian deconvolution, recipes, FFT/smoothing/filters/derivatives/baselines, t-tests/ANOVA/correlation/histogram. |
| M4 | Publication export: PDF/SVG/EPS/PNG/TIFF via matplotlib, size/DPI, dual axes/annotations, batch export. |
| M5 | Automation: embedded Python console, macro recording/scripts, batch import, batch recipe pipeline. |
| M6 | Ship scaffold: PyInstaller spec, GitHub Actions matrix, packaging docs. |
| M7 | Reference lines, dashed/dotted styles, hover crosshair/readout, slope over range, extra baseline corrections. |
| M8 | Provenance/methods log, `project_to_script`, analysis bundle, journal presets. |
| M9 | Curve digitizer from image, command palette (`Ctrl+Shift+P`). |
| M10 | Numeric fit regions, peak integration, batch statistics, colour-mapped scatter/heatmap/contour, PyVista 3D scatter/surface with matplotlib 3D export. |
| M11 | Linked brushing v1 between worksheets and graphs; later items remained queued. |

Historical caveats from that era included: PyVista camera orientation not
transferred to matplotlib 3D export, matplotlib/pyqtgraph 2D canvas scale,
no CMYK output, no graph insets, installer signing/notarization gaps, and
NumPy columns rather than Arrow storage. The native rewrite carried forward the
same broad workflow scope while replacing the UI and 3D rendering.

### Qt-era plugin/scripting shape

The old plugin example imported Qt action types from `graphmatrix.ui.actions`
and used a `PluginContext` with `window`, `registry`, `commands`, and
`plugins_menu`. That context no longer exists in the native UI. The Python core
plugin loader and `register_importer` extension point remain as headless
Python APIs; see [`../scripting.md`](../scripting.md).

### Qt-era test/CI conventions

Old docs instructed `QT_QPA_PLATFORM=offscreen python -m pytest -q`, listed
PySide6/pyqtgraph in `doctor`, and described Qt platform packages as runtime
requirements. Those instructions applied only to the retired Qt frontend. The
native UI is headless-testable without a display for Python/CI checks and does
not read Qt environment variables.

---

## 2. Python `gpui-toolkit` host prototype (retired)

Before the native Rust implementation, an intermediate branch used the Python
`gpui-toolkit` package (pinned `>=0.11.1,<0.12`) as a Python host around GPUI.
In that design:

- `python -m graphmatrix.gpui` / a `graphmatrix-gpui` Python console script
  opened a GPUI window driven by Python `gpui_toolkit` widgets.
- `src/graphmatrix/gpui/` held runtime modules such as `views.py`, `app.py`,
  `scene.py`, `interactions.py`, `preferences.py`, and `console_runtime.py`
  built on the toolkit's `ui.*` widgets and Scene2D canvas.
- Packaging required the separate `gpui` extra and a Python-host runtime.
- The design kept `graphmatrix.core` as project authority and sent Scene2D
  patches, but the UI process itself remained Python and dependent on
  pre-1.0 `gpui-toolkit` APIs.

This direction was superseded by `RUST_GPUI_PLAN.md` and the native Rust
implementation in `crates/` (0.0.3–0.0.4). The native app imports neither
`gpui_toolkit` nor PySide6. What remains under `src/graphmatrix/gpui/` is a set
of pure Python layout/geometry/design helpers and their contract tests; it is
not a runnable frontend.

---

## 3. What replaced it

Current architecture, setup, and usage:

- [`../GPUI.md`](../GPUI.md) — native Rust/GPUI shell, sidecar protocol, limits.
- [`../development.md`](../development.md) — bootstrap, system libraries, tests,
  MCP/live smoke, clean-checkout verification.
- [`../PACKAGING.md`](../PACKAGING.md) — release bundles and verification.
- [`../../PLAN.md`](https://github.com/hitaishi2222/GraphMatrix/blob/main/PLAN.md) — current architecture/decisions.
- [`../../ROADMAP.md`](https://github.com/hitaishi2222/GraphMatrix/blob/main/ROADMAP.md) — forward releases and 0.0.5 gates.

Marked historical planning copies also remain at the repository root
(`GPUI_PLAN.md` for the retired Python host and `RUST_GPUI_PLAN.md` for the
original rewrite plan; some details in the latter were deferred or changed). For
the complete pre-rewrite text (old `PLAN.md` and `docs/GPUI.md`), see repository
Git history before the 2026-12-30 documentation cleanup commit.
