# Installation

## Requirements

- Python 3.10 or newer
- PySide6, NumPy, SciPy, matplotlib, pyqtgraph, lmfit, openpyxl, pyarrow
- Optional: `h5py` for HDF5/NetCDF, `fastmcp` for the MCP server, `PyVista` and
  `pyvistaqt` for interactive 3D views

## Install from source

```bash
git clone https://github.com/hitaishi2222/GraphMatrix.git
cd GraphMatrix
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,mcp]"
graphmatrix
```

On Windows, activate the environment with `.venv\Scripts\activate`.

## Quick start with requirements file

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# run the app from the source tree
PYTHONPATH=src python -m graphmatrix

# run core tests
pytest
```

## Extras

| Extra | Install command | Adds |
| --- | --- | --- |
| Development | `pip install -e ".[dev]"` | pytest, PyInstaller, ruff, ty, pre-commit |
| MCP | `pip install -e ".[mcp]"` | FastMCP server (`graphmatrix-mcp`) |
| HDF5 | `pip install -e ".[hdf5]"` | HDF5 and NetCDF import |
| 3D plotting | `pip install -e ".[plot3d]"` | PyVista live 3D canvas |
| Documentation | `pip install -e ".[docs]"` | Sphinx, MyST, sphinx-gallery, marimo |

## Linux system libraries

PySide6 needs platform libraries on minimal Linux systems:

```bash
sudo apt-get install -y libegl1 libxkbcommon0 libdbus-1-3 libglib2.0-0
```

For headless tests and servers set `QT_QPA_PLATFORM=offscreen`.

## Development hooks

Install the Git hooks after installing the dev extra:

```bash
pre-commit install
pre-commit run --all-files
```

The hooks run `ruff check`, `ruff format --check`, `ty check`, the test suite,
and the documentation build when documentation files change.

## Verify the installation

```bash
graphmatrix doctor
```

The `doctor` command checks Python, required and optional modules, and the
display environment.

## Build the documentation locally

```bash
pip install -e ".[docs]"
python docs/build_docs.py
```

The site is written to `docs/_build/html/`. Open `docs/_build/html/index.html` in
a browser. The build treats warnings as errors and exports the marimo notebooks
into the same output tree.
