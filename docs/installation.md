# Installation

## Requirements

- **Rust 1.95.0+** to build the native GPUI UI (`graphmatrix-gpui`);
  `rust-toolchain.toml` pins Rust 1.95.0 (MSRV 1.95.0; edition 2024).
- **Python 3.10+** with NumPy, SciPy, matplotlib, lmfit, openpyxl, pyarrow,
  click, PyYAML, and Pillow (declared in `pyproject.toml`).
- System build/runtime libraries for the native UI; see
  [System libraries](development.md#system-libraries) for Ubuntu/Debian,
  Fedora, macOS, and Windows.
- Optional: `h5py` for HDF5/NetCDF, `fastmcp` for MCP, `rsvg-convert` for
  PDF/EPS export from the native UI.

Prebuilt packages are published on GitHub Releases for Linux, Windows, and
macOS; see [Packaging & distribution](PACKAGING.md). Bundles include the native
UI and frozen Python sidecar, so they do not need system scientific Python.

## Install from source

### Recommended bootstrap (POSIX shells)

```bash
git clone https://github.com/hitaishi2222/GraphMatrix.git
cd GraphMatrix
./scripts/bootstrap.sh
source .venv/bin/activate
graphmatrix
```

`scripts/bootstrap.sh` creates/uses `.venv`, upgrades pip, installs
`-e ".[dev]"`, checks Rust/Cargo and system libraries with actionable messages,
runs Python checks, and builds `cargo build --release -p graphmatrix-gpui`
(unless `GRAPHMATRIX_BOOTSTRAP_SKIP_BUILD=1`). See
[Development](development.md) for env controls and manual steps.

### Manual setup

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cargo build --release -p graphmatrix-gpui
graphmatrix                            # launcher finds target/release/graphmatrix-gpui
# or:
./target/release/graphmatrix-gpui
```

For Windows, Rust system-library setup, and PowerShell commands see
[Development](development.md#manual-setup).

### Quick start with requirements files

`requirements.txt` lists runtime dependencies and `requirements-dev.txt` adds
test/build tools plus `h5py`:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cargo build --release -p graphmatrix-gpui
PYTHONPATH=src python -m graphmatrix
python -m pytest -q
```

The native binary still needs the sidecar dependencies (`pip install -e .` or
`pip install -r requirements.txt`). `PYTHONPATH=src` lets the sidecar import the
checkout; installing `-e .` is recommended so the `graphmatrix` CLI and
entry points resolve without it.

## Extras

| Extra | Install command | Adds |
| --- | --- | --- |
| Development | `pip install -e ".[dev]"` | pytest, PyInstaller, ruff, ty, pre-commit |
| MCP | `pip install -e ".[mcp]"` | FastMCP server (`graphmatrix-mcp`) |
| HDF5 | `pip install -e ".[hdf5]"` | HDF5 and NetCDF import (`h5py`) |
| Documentation | `pip install -e ".[docs]"` | Sphinx, MyST, sphinx-gallery, marimo |
| Legacy plot3d | `pip install -e ".[plot3d]"` | Legacy `pyvista`/`pyvistaqt` for core/headless compatibility only; **not used by the native UI** |

## Linux system libraries

The native GPUI UI needs platform build and runtime libraries. Ubuntu/Debian
(exact CI list):

```bash
sudo apt-get update
sudo apt-get install -y pkg-config libfontconfig1-dev libwayland-dev \
  libxkbcommon-dev libxkbcommon-x11-dev libegl1 libgl1-mesa-dev \
  libdbus-1-3 libglib2.0-0
```

Fedora equivalents:

```bash
sudo dnf install -y pkgconf-pkg-config fontconfig-devel wayland-devel \
  libxkbcommon-devel libxkbcommon-x11-devel mesa-libEGL-devel \
  mesa-libGL-devel dbus-devel glib2
```

`rsvg-convert` enables PDF/EPS export from the native UI; PNG/SVG/JPEG/TIFF
work without it. Install `librsvg2-bin` (Ubuntu/Debian) or `librsvg2-tools`
(Fedora), or set `GRAPHMATRIX_RSVG`.

## macOS

```bash
xcode-select --install        # Command Line Tools (clang, SDK frameworks)
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
# optional: brew install pkg-config librsvg
```

Install Python 3.10+ (python.org or Homebrew), create the venv, then build.

## Windows

Use PowerShell with:

- Python 3.10+ x64 from python.org (check "Add python.exe to PATH").
- Rust stable via rustup with the MSVC toolchain
  (`winget install Rustlang.Rustup` or <https://rustup.rs>).
- Visual Studio Build Tools with **Desktop development with C++** and the
  Windows SDK.

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
cargo build --release -p graphmatrix-gpui
.\target\release\graphmatrix-gpui.exe
```

`scripts/bootstrap.sh` is POSIX (Linux/macOS/WSL); use the manual PowerShell
steps on native Windows.

## Development hooks

```bash
pre-commit install --hook-type pre-commit --hook-type pre-push
pre-commit run --all-files
pre-commit run --all-files --hook-stage pre-push
```

Fast commit hooks run `ruff check`, `ruff format --check`, and `ty check`;
pre-push hooks run pytest, the docs build, `cargo fmt --check`,
`cargo clippy --workspace --all-targets -- -D warnings`, and
`cargo test --workspace --exclude graphmatrix-gpui` (plus config validation for
pre-commit changes). See [Development](development.md) for the clean-checkout
gate.

## Verify the installation

```bash
graphmatrix doctor
cargo build --release -p graphmatrix-gpui
./target/release/graphmatrix-gpui --smoke-test
graphmatrix
```

`doctor` checks required/optional Python modules, the native UI binary, display
environment, and matplotlib's Agg backend. `--smoke-test` verifies sidecar
handshake and snapshot round-trip without opening a window.

## Build the documentation locally

```bash
pip install -e ".[docs]"
python docs/build_docs.py
```

The site is written to `docs/_build/html/`. The build treats warnings as errors
and exports the marimo notebooks into the same output tree.
