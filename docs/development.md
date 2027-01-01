# Development

This guide covers developer setup, system libraries, checks, optional extras,
MCP/live smoke tests, and clean-checkout verification for the native Rust/GPUI
application (`graphmatrix-gpui`) and Python sidecar (`graphmatrix.bridge`).

Start with [`CONTRIBUTING.md`](https://github.com/hitaishi2222/GraphMatrix/blob/main/CONTRIBUTING.md) for architecture boundaries,
code style, and the PR checklist. Report security issues privately per
[`SECURITY.md`](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md).

## One-command bootstrap (POSIX)

```bash
git clone https://github.com/hitaishi2222/GraphMatrix.git
cd GraphMatrix
./scripts/bootstrap.sh
source .venv/bin/activate
```

`scripts/bootstrap.sh` is a POSIX shell script (`sh`) for Linux, macOS, and
WSL/Git-Bash-like environments. It:

1. Finds Python 3.10+ (`PYTHON` override) and creates/uses `.venv`
   (`VENV_DIR` override).
2. Installs `pip install -e ".[dev]"` into that venv (upgrading pip first).
3. Checks `cargo`/`rustc` against the pinned `rust-toolchain.toml` toolchain
   (Rust 1.95.0) and the platform build libraries, printing exact package
   commands when missing.
4. Runs the Python checks (`pytest`, `ruff check`, `ruff format --check`,
   `ty check`).
5. Builds `cargo build --release -p graphmatrix-gpui` and runs
   `--smoke-test` with the venv's Python as the sidecar interpreter, then
   prints next steps.

Environment controls:

- `GRAPHMATRIX_BOOTSTRAP_SKIP_CHECKS=1` — skip the Python checks.
- `GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD=1` — skip the release UI build and
  `--smoke-test` (venv and prerequisite checks still run).
- `PYTHON=python3.12 ./scripts/bootstrap.sh` — choose the base interpreter.
- `VENV_DIR=.venv-dev ./scripts/bootstrap.sh` — use another venv path.

The script fails with an actionable message if Python, Rust, or required system
libraries are missing; fix the reported prerequisite and re-run. Native Windows
PowerShell users should follow [Manual setup](#manual-setup).

## Manual setup

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
cargo build --release -p graphmatrix-gpui

graphmatrix                         # launcher finds target/release/graphmatrix-gpui
./target/release/graphmatrix-gpui --smoke-test
```

### Windows (PowerShell)

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
cargo build --release -p graphmatrix-gpui

.\target\release\graphmatrix-gpui.exe
.\target\release\graphmatrix-gpui.exe --smoke-test
graphmatrix
```

Run `cargo build` from a Developer PowerShell for VS if the MSVC linker is not
on `PATH`. `py -3.10` or newer is required.

## System libraries

The native UI uses GPUI/wgpu and needs a C/C++ toolchain plus platform font,
window, input, graphics, and D-Bus/GLib libraries on Linux. Python tests and CLI
workflows do not need these libraries or a display.

### Ubuntu / Debian

Exact CI build packages (also runtime GUI libraries):

```bash
sudo apt-get update
sudo apt-get install -y pkg-config libfontconfig1-dev libwayland-dev \
  libxkbcommon-dev libxkbcommon-x11-dev libegl1 libgl1-mesa-dev \
  libdbus-1-3 libglib2.0-0
```

Optional native PDF/EPS conversion (`rsvg-convert`):

```bash
sudo apt-get install -y librsvg2-bin
```

`scripts/bootstrap.sh` checks the `pkg-config` modules `fontconfig`,
`xkbcommon`, `xkbcommon-x11`, and `wayland-client`, plus EGL, OpenGL, D-Bus, and
GLib runtime libraries via `ldconfig`, and prints the commands above if any are
missing.
Optional headless UI smoke tests (`packaging/smoke_ui.py` / `scripts/smoke_native.py`)
also use `xvfb-run` and software Vulkan (`sudo apt-get install -y xvfb
libvulkan1 mesa-vulkan-drivers`); they are not needed for normal development or
Python tests.

### Fedora

```bash
sudo dnf install -y pkgconf-pkg-config fontconfig-devel wayland-devel \
  libxkbcommon-devel libxkbcommon-x11-devel mesa-libEGL-devel \
  mesa-libGL-devel dbus-devel glib2
```

Optional: `sudo dnf install -y librsvg2-tools`.

### macOS

```bash
xcode-select --install                 # Xcode Command Line Tools (clang, SDK)
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
# Homebrew packages:
brew install python                    # Python 3.10+ (or install from python.org)
brew install pkg-config librsvg        # pkg-config optional/recommended; librsvg for PDF/EPS
```

GPUI uses system frameworks; no extra X11 libraries are needed. If `rustup`
was not used, install the pinned 1.95.0 toolchain with rustup before building.

### Windows

- Python 3.10+ x64 from python.org or `winget`.
- Rust (pinned 1.95.0, MSVC toolchain) from <https://rustup.rs> (or
  `winget install Rustlang.Rustup`).
- Visual Studio Build Tools 2022 with **Desktop development with C++** and the
  Windows SDK (`winget install Microsoft.VisualStudio.2022.BuildTools`, then
  select the C++ workload).
- Use PowerShell; `rsvg-convert` is optional and normally not on Windows. Only
  PNG/SVG/JPEG/TIFF native export is available without providing a binary via
  `GRAPHMATRIX_RSVG`.

## Optional extras

| Extra | Command | Notes |
| --- | --- | --- |
| Development | `pip install -e ".[dev]"` | pytest, PyInstaller, ruff, ty, pre-commit. |
| MCP | `pip install -e ".[mcp]"` | Adds `fastmcp` and `graphmatrix-mcp`. |
| HDF5 | `pip install -e ".[hdf5]"` | Adds `h5py` for HDF5/NetCDF import. |
| Docs | `pip install -e ".[docs]"` | Sphinx, MyST, sphinx-gallery, marimo; needed for `python docs/build_docs.py`. |
| Legacy plot3d | `pip install -e ".[plot3d]"` | **Legacy/headless only:** adds `pyvista`/`pyvistaqt` for old core API compatibility. The native Rust UI does not use PyVista. |

## Checks and builds

No `QT_QPA_PLATFORM` or Qt packages are needed; do not set Qt variables for the
native app or Python tests.

### Python

```bash
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check
```

`ty` is a ratchet over the modules listed in `[tool.ty.src] include` in
`pyproject.toml`; widen it as packages reach zero errors. Install hooks with
`pre-commit install --hook-type pre-commit --hook-type pre-push`. Fast
Ruff/ty hooks run on commit; pytest, the docs build, `cargo fmt --check`,
strict Clippy, Rust tests, the release UI build, source and PyInstaller
sidecar smoke tests, native UI `--smoke-test`, license policy, and SBOM/notices
generation run on push. `pre-commit run --all-files` runs the fast set;
`pre-commit run --all-files --hook-stage pre-push` runs the slower set.
`make check` runs Python lint/tests, Rust fmt/Clippy/tests, and the docs
build; `make smoke` runs the source-tree bridge scenario and native launch
smoke; `make smoke-packaged` builds the PyInstaller sidecar and runs the
packaged bridge smoke scenario.

### Rust

```bash
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace --exclude graphmatrix-gpui
cargo build --release -p graphmatrix-gpui
```

CI and `cargo test --workspace --exclude graphmatrix-gpui` test the library
crates (`gm-app`, `gm-bridge`, `gm-figure`, and the other workspace crates);
the `graphmatrix-gpui` binary itself has no unit tests. `cargo clippy` and
`cargo fmt` failures are release blockers.

### Documentation

```bash
pip install -e ".[docs]"
python docs/build_docs.py
```

Cross-platform CI-only gates (Windows/macOS test matrices, GitHub Actions
`actionlint`, pip-audit/cargo-audit, and macOS runner availability) cannot be
reproduced by local pre-commit hooks; run the relevant matrix locally where
possible and rely on CI for the rest.

Sphinx runs with `-W --keep-going` (warnings are errors) and then exports the
marimo notebooks to `docs/_build/html/notebooks/`. See `docs/README.md` for
writing rules and the information architecture.

## MCP and live smoke tests

Install the MCP extra, start the native app, and test both server families.

```bash
pip install -e ".[mcp]"
```

**1. Sidecar/UI smoke (no window):**

```bash
./target/release/graphmatrix-gpui --smoke-test
# expected: "graphmatrix-gpui smoke: ok (protocol 1, ...)"
```

**2. Standalone MCP session smoke (no window):**

```bash
python -c "from graphmatrix.mcp_server import connect, summary; s = connect(); print(summary(s['project_id'])['name'])"
# expected: Untitled
```

**3. Live window smoke (POSIX, require a display):**

Start the app in one terminal:

```bash
graphmatrix
# or: ./target/release/graphmatrix-gpui
```

In a second terminal with the same `XDG_STATE_HOME`/user environment:

```bash
python -c "from graphmatrix.core.ipc import request; print(request('ping'))"
# expected: {'ok': True, 'pid': ..., 'ui_pid': ..., 'project': ..., 'path': None}

python -c "from graphmatrix.mcp_server import live_summary; print(live_summary()['name'])"
# expected: the open project name (e.g. Untitled)
```

Expected behavior: the sidecar creates
`~/.local/state/graphmatrix/ipc-<pid>.sock` (mode 0600) and
`ipc-<pid>.json` on POSIX (on Windows, `ipc-<pid>.json` describes a
token-protected `127.0.0.1` loopback port); `ping` returns the sidecar pid and
UI parent pid; live tools see the open project.
`examples/mcp_live_demo.py` demonstrates a longer live workflow if the app is
running.

**4. HTTP MCP smoke (optional):**

```bash
graphmatrix-mcp --transport http --port 8765 --no-banner
# in another terminal:
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/mcp
```

The server binds `127.0.0.1` by default and has no built-in authentication; do
not expose it beyond loopback without access control. See `SECURITY.md`.

## Clean-checkout verification

Use a fresh clone (or remove untracked build artifacts first) and ensure no
virtualenv/target directories are reused. On Linux/macOS:

```bash
git clone https://github.com/hitaishi2222/GraphMatrix.git
cd GraphMatrix
git status --short                           # expect clean tree

# 1. Prerequisites + venv + checks + release build
./scripts/bootstrap.sh
source .venv/bin/activate

# 2. Python gates
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check

# 3. Rust gates
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace --exclude graphmatrix-gpui
cargo build --release -p graphmatrix-gpui

# 4. Native app/sidecar smoke
./target/release/graphmatrix-gpui --smoke-test

# 5. Docs (install the docs extra first)
python -m pip install -e ".[docs]"
python docs/build_docs.py

# 6. Optional automation smoke
python -m pip install -e ".[mcp]"
python -c "from graphmatrix.mcp_server import connect, summary; s = connect(); print(summary(s['project_id'])['name'])"
```

Then start `graphmatrix` (or the release binary) to verify the window opens,
connects to the sidecar, imports data, edits/saves a project, runs an analysis,
and exports a figure. Verify `graphmatrix doctor` is clean. If you run the live
smoke on Linux, also confirm the sidecar endpoint appears under
`~/.local/state/graphmatrix/`.

Windows clean-checkout verification uses the PowerShell manual setup above and
the same Python/Rust/doc/smoke commands; the live endpoint is a
token-protected `127.0.0.1` TCP port described in `ipc-<pid>.json`.

## Toolchain and MSRV policy

- **Rust:** `rust-toolchain.toml` pins **Rust 1.95.0** (components `rustfmt`,
  `clippy`; minimal profile). The workspace MSRV is **1.95.0** (edition 2024).
  The pinned toolchain is authoritative for fmt/Clippy/tests/build; do not
  silently substitute a newer toolchain.
- **Rust toolchain updates:** bump the pin only after the new stable toolchain
  has been available for at least four weeks, CI is green on Linux, Windows, and
  macOS, and any required code fixes land in the same PR. Run
  `cargo fmt --all -- --check`,
  `cargo clippy --workspace --all-targets -- -D warnings`,
  `cargo test --workspace --exclude graphmatrix-gpui`, and
  `cargo build --release -p graphmatrix-gpui` on all three platforms and record
  the reason (dependency MSRV bump, compiler/library fix, security).
- **MSRV:** the supported minimum is the pinned Rust 1.95.0. Raising it is an
  explicit, documented change with CI evidence; do not raise it
  opportunistically in feature PRs. Keep `Cargo.lock` committed.
- **Python:** minimum is **Python 3.10** (`requires-python = ">=3.10"` in
  `pyproject.toml`). Raising it requires a maintainer decision, CI matrix
  update, and docs/changelog update. Dependencies are declared in
  `pyproject.toml`; update dependencies with test evidence and check optional
  extras remain installable.
- **Vendored crates:** `Cargo.toml` patches `gpui` and `xattr` to
  `vendor/gpui` and `vendor/xattr`; record upstream version/commit, local
  patches, and license/security ownership when updating them.

## Common issues

- **`graphmatrix-gpui` not found by the launcher:** build it with
  `cargo build --release -p graphmatrix-gpui`, put it on `PATH`, or set
  `GRAPHMATRIX_GPUI=/path/to/graphmatrix-gpui`.
- **Sidecar starts the wrong Python:** activate `.venv`, set
  `GRAPHMATRIX_PYTHON=.venv/bin/python` (or `.venv\Scripts\python.exe`), or set
  `GRAPHMATRIX_BRIDGE` to a frozen sidecar.
- **Native window does not open on a server:** use `--smoke-test`, CLI, tests,
  or MCP session tools; a display/compositor is required for the window.
- **PDF/EPS export error:** install `rsvg-convert` or set `GRAPHMATRIX_RSVG`;
  PNG/SVG/JPEG/TIFF do not need it.
- **Docs build warning:** Sphinx treats warnings as errors. Run
  `python docs/build_docs.py` and fix broken links/images or missing toctree
  entries; add new pages to the hidden toctree in `docs/index.md`.
