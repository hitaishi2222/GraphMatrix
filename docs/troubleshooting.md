# Diagnostics and limitations

## Logs and Help menu

- **Help → User Guide** opens `docs/USAGE.md` or the repository copy.
- **Help → Open Log Folder** opens the state directory.
- **Help → Keyboard Shortcuts…** (`F1` / `Ctrl+Shift+K`) lists and edits actions.
- **Help → About GraphMatrix** shows GraphMatrix, Python, Qt, PySide6 versions,
  the log path, and the repository link.

Logs are written to:

```text
~/.local/state/graphmatrix/graphmatrix.log
```

`XDG_STATE_HOME` changes the base directory. The log rotates at 1 MB and keeps
three backups. Set the level with:

```bash
GRAPHMATRIX_LOG_LEVEL=DEBUG graphmatrix
```

Warnings and errors also print to stderr. File and console logging are
configured once at startup by both the GUI and MCP server.

## State files and IPC

The same state directory holds instance and bridge files used by live MCP tools:

- `instance.json`: pid and last project path of the running GUI
- `ipc-<pid>*.sock`: Unix-domain socket on POSIX systems
- `ipc-<pid>*.json`: endpoint description for Unix sockets or loopback TCP
- `ipc-*.json`: endpoint descriptions in the same directory

Stale entries are removed when the owning process is no longer alive. On systems
without Unix-domain sockets, or when forced, the bridge uses loopback TCP:

```bash
GRAPHMATRIX_IPC_TRANSPORT=tcp graphmatrix
```

Only one instance entry is kept; a newer window replaces the previous slot.

## Headless and Linux display

Set `QT_QPA_PLATFORM=offscreen` for tests and headless servers:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q
```

On Wayland sets `QT_QPA_PLATFORM=wayland` by default when `WAYLAND_DISPLAY` is
present. The application desktop file name is set to `graphmatrix` so
compositors such as Hyprland treat the window as a normal application.

Frozen or minimal Linux installs need the Qt platform dependencies:

```bash
sudo apt-get install -y libegl1 libxkbcommon0 libdbus-1-3 libglib2.0-0
```

## File safety

- Saving writes to a temporary file first, then replaces the project.
- The previous good copy is kept as `<name>.rsproj.bak`.
- Autosave writes `<name>.rsproj.autosave` while unsaved changes exist and offers
  recovery on the next open.
- A project written by a newer format version is refused with a clear message.
- Opening a non-zip or foreign project file raises a format error.
- When a clean project changes on disk, the window reloads it. If the window has
  unsaved changes, it keeps them and reports the external change instead of
  overwriting work.

## Current limitations

These are known limits of this version:

- Project files use GraphMatrix's `.rsproj` format. Origin `.opj`/`.opju` files
  are not read or written.
- CMYK export is not available. Use RGB PDF/SVG/EPS/PNG/TIFF/JPEG output.
- Graph insets are not implemented. Text annotations and reference lines are
  available.
- Interactive 3D requires the optional `plot3d` extra (`PyVista` and `pyvistaqt`).
  Exports use the matplotlib 3D renderer with a default camera, not the live
  camera orientation.
- PySide6 GUI tests require Qt platform libraries; core and analysis tests are
  headless.
- Windows/macOS installers, code signing, notarization, and auto-updates require
  platform signing tools and certificates; the repository provides PyInstaller
  build scripts and CI bundles.
- Worksheet column storage is NumPy-backed. Parquet I/O uses PyArrow, but columns
  are not memory-mapped Arrow arrays.
- Live data feeds and linked brushing are session state. They are not saved in
  the project file and cannot be undone across a restart.

## Verification commands

```bash
graphmatrix doctor
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check
python docs/build_docs.py
pre-commit validate-config
```
