# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Qt-free GraphMatrix Python sidecar.

Build with: pyinstaller packaging/bridge.spec --noconfirm --clean
Produces dist/graphmatrix-bridge/ containing graphmatrix-bridge(.exe).
"""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

SRC = os.path.abspath(os.path.join(SPECPATH, "..", "src"))
ENTRY = os.path.join(SPECPATH, "bridge_entry.py")

hiddenimports = (
    collect_submodules("graphmatrix")
    + collect_submodules("lmfit")
    + collect_submodules("openpyxl")
    + collect_submodules("pyarrow")
    + [
        "scipy.special._cdflib",
        # PyInstaller's matplotlib hook scans matplotlib.use() and only keeps
        # Agg; savefig() needs the vector backends at runtime.
        "matplotlib.backends.backend_agg",
        "matplotlib.backends.backend_pdf",
        "matplotlib.backends.backend_ps",
        "matplotlib.backends.backend_svg",
    ]
)

datas = collect_data_files("matplotlib") + collect_data_files("graphmatrix")

a = Analysis(
    [ENTRY],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "pyqtgraph",
        "gpui_toolkit",
        "IPython",
        "pytest",
        "pyvista",
        "torch",
        "torchvision",
        "torchaudio",
        "tensorflow",
        "jax",
        "numba",
        "pandas",
        "sympy",
        "notebook",
        "jupyter",
        "dask",
        "distributed",
        "xarray",
        "cloudpickle",
        "fsspec",
        "pyarrow_hotfix",
        "sklearn",
        "scikit-learn",
        "skimage",
        "plotly",
        "bokeh",
        "sqlalchemy",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="graphmatrix-bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="graphmatrix-bridge",
)
