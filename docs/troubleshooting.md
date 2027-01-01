# Diagnostics and limitations

GraphMatrix's desktop UI is the native Rust/GPUI binary `graphmatrix-gpui`, and
the scientific engine runs in the Python sidecar `graphmatrix.bridge`. Qt,
PySide6, `pyqtgraph`, and PyVista are not part of the native UI; Qt environment
variables do not configure it.

## Logs and diagnostics

- Python logs are written to
  `$XDG_STATE_HOME/graphmatrix/graphmatrix.log` (default
  `~/.local/state/graphmatrix/graphmatrix.log`), rotating at 1 MB with three
  backups. Warnings and errors also go to stderr.
- Set `GRAPHMATRIX_LOG_LEVEL=DEBUG` for detailed logging:
  `GRAPHMATRIX_LOG_LEVEL=DEBUG graphmatrix`.
- Sidecar stderr is inherited by the native app, so sidecar startup/import
  errors appear in the terminal or launcher logs. The native UI shows a
  persistent disconnected banner with reconnect/recovery actions when the
  sidecar is unavailable or exits; it does not silently substitute demo data.
- `graphmatrix doctor` checks the Python version, required/optional modules,
  the `graphmatrix-gpui` binary, display-session variables, and matplotlib's
  Agg backend.
- `graphmatrix-gpui --smoke-test [project.rsproj]` performs a headless sidecar
  handshake and full snapshot round-trip; use it to verify a source build or
  packaged sidecar.
- **Help → About GraphMatrix** shows the project and whether the sidecar is
  connected. The native Help menu has Keyboard shortcuts, Documentation, Check
  for updates, and About; it does not have a Qt-era log-folder action.

## Sidecar startup and connection

The app looks for a bundled sidecar first, then a source-checkout Python:

1. `GRAPHMATRIX_BRIDGE` (explicit executable), then executable-relative paths
   (`resources/`, `resources/bin/`, `bridge/`, macOS `../Resources/`,
   `../lib/graphmatrix/`), then `GRAPHMATRIX_RESOURCE_DIR`.
2. `GRAPHMATRIX_PYTHON`, then Python candidates that can import `numpy` and
   `matplotlib` (`python3`, `python`, `.venv`/pyenv candidates), run with
   `-m graphmatrix.bridge` and the checkout `src/` on `PYTHONPATH`.

| Symptom | Check |
| --- | --- |
| "Python bridge is unavailable" / disconnected banner | Install dependencies with `pip install -e ".[dev]"` in the active venv, run `python -m graphmatrix.bridge` manually to see the error, or set `GRAPHMATRIX_PYTHON` to the right interpreter. |
| Wrong interpreter selected from a desktop launcher | Set `GRAPHMATRIX_PYTHON` to the venv's Python executable; desktop PATH environments are often minimal. |
| Packaged app cannot find sidecar | Ensure `graphmatrix-bridge` (or `.exe`) sits next to `graphmatrix-gpui`, or set `GRAPHMATRIX_BRIDGE`. |
| `request timed out after 15s` | A quick synchronous request exceeded its timeout; long operations should use the async scheduler (`async: true`/UI actions). Check logs and use Escape/task.cancel or Console Stop for cancellable work. |
| Sidecar exited / EOF | Check logs/stderr for a Python traceback (missing dependency, corrupt project, crash), then reconnect/restart. Recovery uses the latest autosave or explicit save; unsaved in-memory edits may be lost. |
| Mutations disabled in `--demo` or `GRAPHMATRIX_NO_BRIDGE=1` | Those modes are for screenshots/UI development. Start without them for a real project session. |

The sidecar exposes a same-user local socket when `GRAPHMATRIX_SIDECAR_IPC` is
not `0` — a Unix-domain socket on POSIX and a `127.0.0.1` loopback TCP port on
Windows — with an endpoint file `ipc-<pid>.json` under the state directory. A
stale endpoint/socket from a dead process is cleaned up and ignored; MCP live
tools use this endpoint on all platforms.

## Build and display prerequisites

The native UI uses GPUI/wgpu and needs the toolchain pinned in
`rust-toolchain.toml` (Rust 1.95.0, MSRV 1.95.0) plus platform libraries. Exact commands per OS are in
[System libraries](development.md#system-libraries). Typical failures:

- Linux build fails finding `fontconfig`, `xkbcommon`, Wayland, EGL/GL, D-Bus,
  or GLib headers: install the `-dev` packages from `development.md`.
- Linux runtime fails to create a window: ensure an X11 or Wayland desktop
  session and EGL/GL libraries are installed; headless servers cannot open the
  GUI window (use CLI/MCP/headless tests instead).
- macOS build fails: install Xcode Command Line Tools (`xcode-select --install`)
  and a Rust toolchain via rustup.
- Windows build fails: install Visual Studio Build Tools (Desktop development
  with C++) and the Windows SDK, and use the stable MSVC Rust toolchain.

Python tests and CLI/test workflows are headless and do not require Qt. Do not
set `QT_QPA_PLATFORM` for tests or the native app; it is a retired Qt variable.
`graphmatrix doctor` may still print it because it reports session variables
useful when diagnosing legacy environments; the native UI ignores it.

PDF/EPS export from the native UI needs `rsvg-convert`:

- Ubuntu/Debian: `sudo apt-get install -y librsvg2-bin`
- Fedora: `sudo dnf install -y librsvg2-tools`
- macOS: `brew install librsvg`

`GRAPHMATRIX_RSVG` can point to a specific binary. PNG/SVG/JPEG/TIFF export has
no external converter requirement.

## State and config files

POSIX state directory (`XDG_STATE_HOME` override, default
`~/.local/state/graphmatrix/`):

- `graphmatrix.log` — rotating Python log.
- `autosave/` — per-project autosave recovery files (`*.rsproj`, `*.json`).
- `ipc-<pid>.sock` / `ipc-<pid>.json` — sidecar live-control endpoint on POSIX.

POSIX config directory (`XDG_CONFIG_HOME` override, default
`~/.config/graphmatrix/`):

- `preferences.json`, `recent.json`, `shortcuts.json` — native UI prefs,
  recent projects (last five existing), and shortcut overrides.
- `scripts/` — saved console scripts/macros.

Windows: the Rust UI stores preferences/recent/shortcuts under `%APPDATA%`;
Python state uses `Path.home()` conventions (`~/.local/state/graphmatrix`
unless overridden). `%USERPROFILE%` is used for home-directory lookups.

## File safety and recovery

- `.rsproj` saves write a temporary file and replace the target atomically; the
  previous good copy is kept as `<name>.rsproj.bak`.
- Autosave writes recovery files for dirty saved projects under the state
  directory; explicit save clears the recovery entry for that project. The UI
  can recover autosave after a sidecar disconnect/crash.
- A project written by a newer format version is refused with a clear message.
  Non-zip, corrupt, or foreign files raise a format error and leave the current
  project in memory.
- Sidecar mutation failures return an error to the active workspace; mutations
  carry base revisions so stale responses cannot overwrite newer state. A
  failed save or analysis must not report success.
- Opening untrusted projects/scripts grants the sidecar Python execution and
  filesystem access as your user; see [SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md).

## Current limitations

- **Synchronous bridge RPCs:** most requests wait for the sidecar (15 s
  timeout). Large imports/analyses/exports can block interaction; the console
  path is async/interruptible. A general async scheduler is planned for 0.1.0.
- **Snapshot size:** full JSON snapshots (64 MiB frame limit) materialize
  worksheet rows/figures; large projects can hit CPU/memory/latency limits.
- **Export paths:** native Rust export and Python matplotlib export are
  separate implementations. PDF/EPS in the native UI require `rsvg-convert`;
  CLI/MCP/bundle exports use matplotlib.
- **3D:** native 3D scatter/surface are interactive orthographic Scene2D
  projections, not a full GPU 3D camera. 3D surface fits and full preview/export
  camera parity remain roadmap work. PyVista is not used by the native UI; the
  `plot3d` extra is legacy core/headless only.
- **Platform features:** `live_screenshot` uses `hyprctl` + `grim` on Hyprland
  and Win32 GDI capture on Windows; both briefly focus the window and restore
  the previous focus. Native file drag-and-drop onto the window is not
  implemented; use the import dialog.
- **Workflow gaps:** no in-app plugin menu, no continuous background live-file
  tailing in the native sidecar, and the in-app shortcuts dialog is read-only
  (live MCP shortcut tools can rebind supported menu actions).
- **Output/storage:** CMYK export is not available. Graph insets and
  figure-composition panels are not implemented. Worksheet columns are
  NumPy-backed, not memory-mapped Arrow. Linked brushing and live-feed session
  state are not saved in project files.
- **Distribution:** CI covers Linux, Windows, and macOS. Installer signing,
  notarization, and auto-updates require platform certificates and are tracked
  in the release gates; unsigned artifacts should be labeled as such. See
  [Packaging](PACKAGING.md).

## Verification commands

```bash
graphmatrix doctor
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace --exclude graphmatrix-gpui
cargo build --release -p graphmatrix-gpui
python docs/build_docs.py
pre-commit validate-config
```

For exact setup, optional extras, MCP/live smoke tests, and clean-checkout
verification, see [Development](development.md).
