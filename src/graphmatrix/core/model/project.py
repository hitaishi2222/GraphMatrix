"""Project: the root document, with `.rsproj` save/open.

A `.rsproj` file is a zip archive containing ``project.json`` (the manifest) plus
``arrays/col_*.npy`` entries for numeric column data. Large numeric payloads live
in the binary entries; metadata and non-numeric data stay in JSON. The envelope is
format-versioned so it can evolve without breaking older files.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from .graph import Graph
from .migrations import CURRENT_VERSION, migrate_payload
from .workbook import Workbook

FORMAT = "graphmatrix-project"
FORMAT_VERSION = CURRENT_VERSION
_MANIFEST = "project.json"

#: Hard resource limits for untrusted project archives.
MAX_PROJECT_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_ENTRIES = 4096
MAX_ARRAY_BYTES = 256 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 1024 * 1024 * 1024


def _is_numeric_dtype(dtype: np.dtype) -> bool:
    return np.dtype(dtype).kind in "fiub"


def _save_array(array: np.ndarray, arrays: dict[str, bytes], prefix: str) -> str:
    key = f"arrays/{prefix}_{len(arrays):05d}.npy"
    buffer = io.BytesIO()
    np.save(buffer, array)
    arrays[key] = buffer.getvalue()
    return key


def _externalize(node: Any, arrays: dict[str, bytes]) -> Any:
    """Replace numeric column/matrix data with references to .npy entries."""
    if isinstance(node, dict):
        if node.get("format") == "graphmatrix-matrix":
            out = dict(node)
            for key, dtype in (
                ("x", float),
                ("y", float),
                ("values", float),
                ("mask", bool),
            ):
                if key in out:
                    array = np.asarray(out.pop(key), dtype=dtype)
                    out[f"{key}_array"] = _save_array(array, arrays, f"matrix_{key}")
            return out
        if "col_type" in node and "data" in node:
            node = dict(node)
            try:
                dtype = np.dtype(node.get("dtype", "float64"))
            except TypeError:
                dtype = None
            if dtype is not None and _is_numeric_dtype(dtype):
                array = np.asarray(node["data"], dtype=dtype)
                key = _save_array(array, arrays, "col")
                del node["data"]
                node["array"] = key
            return node
        return {k: _externalize(v, arrays) for k, v in node.items()}
    if isinstance(node, list):
        return [_externalize(v, arrays) for v in node]
    return node


def _load_array_entry(zf: zipfile.ZipFile, entry: Any) -> np.ndarray:
    if not isinstance(entry, str) or not entry.startswith("arrays/"):
        raise ValueError(f"invalid array entry reference: {entry!r}")
    parts = Path(entry).parts
    if ".." in parts or entry.startswith("/") or len(parts) != 2:
        raise ValueError(f"invalid array entry path: {entry!r}")
    try:
        raw = zf.read(entry)
    except KeyError as exc:
        raise ValueError(f"missing array entry: {entry}") from exc
    if len(raw) > MAX_ARRAY_BYTES:
        raise ValueError(f"array entry too large: {entry}")
    try:
        array = np.load(io.BytesIO(raw), allow_pickle=False)
    except (ValueError, OSError, EOFError) as exc:
        raise ValueError(f"invalid array entry {entry}: {exc}") from exc
    if not isinstance(array, np.ndarray):
        raise ValueError(f"array entry {entry} is not an ndarray")
    if array.dtype.kind == "O":
        raise ValueError(f"array entry {entry} uses unsupported object dtype")
    return array


def _internalize(node: Any, zf: zipfile.ZipFile) -> Any:
    """Load numeric column/matrix data back from .npy entries with bounds."""
    if isinstance(node, dict):
        if node.get("format") == "graphmatrix-matrix":
            out = dict(node)
            for key in ("x", "y", "values", "mask"):
                ref_key = f"{key}_array"
                if ref_key in out:
                    array = _load_array_entry(zf, out.pop(ref_key))
                    allowed_ndim = (1,) if key in ("x", "y") else (1, 2)
                    if array.ndim not in allowed_ndim:
                        raise ValueError(
                            f"matrix {key} array must be "
                            f"{allowed_ndim}-D, got shape {array.shape}"
                        )
                    if key == "mask" and array.dtype.kind not in "biuf":
                        raise ValueError("matrix mask array must be boolean/numeric")
                    out[key] = array
            return out
        if "array" in node:
            node = dict(node)
            entry = node["array"]
            array = _load_array_entry(zf, entry)
            if array.ndim != 1:
                raise ValueError(
                    f"array entry {entry} must be 1-D, got shape {array.shape}"
                )
            del node["array"]
            node["data"] = array
            return node
        return {k: _internalize(v, zf) for k, v in node.items()}
    if isinstance(node, list):
        return [_internalize(v, zf) for v in node]
    return node


class Project:
    """The root document: workbooks (data) and graphs (figures)."""

    def __init__(self, name: str = "Untitled") -> None:
        self.name = name
        self.workbooks: list[Workbook] = []
        self.graphs: list[Graph] = []
        self.versions: list[dict[str, Any]] = []
        #: Saved v0.2.0 recipe documents and the persisted provenance log.
        self.recipes: list[dict[str, Any]] = []
        self.provenance: list[dict[str, Any]] = []

    # -- workbooks -----------------------------------------------------------
    def add_workbook(self, workbook: Workbook, *, index: int | None = None) -> Workbook:
        if index is None:
            self.workbooks.append(workbook)
        else:
            self.workbooks.insert(index, workbook)
        return workbook

    def remove_workbook(self, workbook: Workbook) -> int:
        index = self.workbooks.index(workbook)
        del self.workbooks[index]
        return index

    def workbook(self, name: str) -> Workbook | None:
        for book in self.workbooks:
            if book.name == name:
                return book
        return None

    # -- graphs --------------------------------------------------------------
    def add_graph(self, graph: Graph, *, index: int | None = None) -> Graph:
        if index is None:
            self.graphs.append(graph)
        else:
            self.graphs.insert(index, graph)
        return graph

    def remove_graph(self, graph: Graph) -> int:
        index = self.graphs.index(graph)
        del self.graphs[index]
        return index

    def graph(self, name: str) -> Graph | None:
        for item in self.graphs:
            if item.name == name:
                return item
        return None

    # -- history (attached by GraphMatrixAPI / the editor) -------------------
    def undo(self) -> bool:
        stack = getattr(self, "_commands", None)
        if stack is None:
            raise RuntimeError("no command history attached to this project")
        return stack.undo() is not None

    def redo(self) -> bool:
        stack = getattr(self, "_commands", None)
        if stack is None:
            raise RuntimeError("no command history attached to this project")
        return stack.redo() is not None

    def undo_to(self, step: int) -> dict[str, Any]:
        """Jump the attached command timeline to node ``step``."""
        stack = getattr(self, "_commands", None)
        if stack is None:
            raise RuntimeError("no command history attached to this project")
        node = stack.goto(int(step))
        return {"step": node.id, "label": node.label}

    # -- versions ------------------------------------------------------------
    def create_version(self, name: str, note: str = "") -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("version name is required")
        if any(v.get("name") == name for v in self.versions):
            raise ValueError(f"version {name!r} already exists")
        snapshot = self.to_dict()
        snapshot.pop("versions", None)
        version = {
            "name": name,
            "created": datetime.now().isoformat(timespec="seconds"),
            "note": note,
            "snapshot": snapshot,
        }
        self.versions.append(version)
        return version

    def restore_version(self, name: str) -> None:
        version = next((v for v in self.versions if v.get("name") == name), None)
        if version is None:
            raise KeyError(f"no version {name!r}")
        snapshot = version["snapshot"]
        self.name = snapshot.get("name", self.name)
        self.workbooks = [Workbook.from_dict(b) for b in snapshot.get("workbooks", [])]
        self.graphs = [Graph.from_dict(g) for g in snapshot.get("graphs", [])]

    def delete_version(self, name: str) -> None:
        self.versions = [v for v in self.versions if v.get("name") != name]

    def rename_version(self, old: str, new: str) -> None:
        new = new.strip()
        if not new or any(
            v.get("name") == new for v in self.versions if v.get("name") != old
        ):
            raise ValueError("invalid or duplicate version name")
        for v in self.versions:
            if v.get("name") == old:
                v["name"] = new

    # -- lookup --------------------------------------------------------------
    def sheet(self, source: str):
        """Resolve a "Book/Sheet" reference to a Worksheet, or None."""
        if "/" not in source:
            return None
        book_name, sheet_name = source.split("/", 1)
        book = self.workbook(book_name)
        return book.sheet(sheet_name) if book else None

    def source_for(self, sheet) -> str:
        """The qualified ``Book/Sheet`` label of a worksheet (or its name)."""
        for book in self.workbooks:
            for candidate in book.sheets:
                if candidate is sheet:
                    return f"{book.name}/{candidate.name}"
        return getattr(sheet, "name", "")

    def remap_column(self, sheet, old: str, new: str) -> None:
        """Rewrite plot references to a renamed column of one worksheet.

        A ``PlotSpec`` stores column names, not objects, so renaming a column
        must update every field that pointed at it or the graph goes blank.
        """
        if old == new:
            return
        source = self.source_for(sheet)
        for graph in self.graphs:
            for layer in graph.layers:
                for spec in layer.plots:
                    if spec.source != source:
                        continue
                    for field in ("x", "y", "yerr", "xerr", "z"):
                        if getattr(spec, field, None) == old:
                            setattr(spec, field, new)
                    if spec.legend == old:
                        spec.legend = new

    def unique_name(self, prefix: str) -> str:
        existing = {b.name for b in self.workbooks} | {g.name for g in self.graphs}
        if prefix not in existing:
            return prefix
        i = 1
        while f"{prefix}{i}" in existing:
            i += 1
        return f"{prefix}{i}"

    def remap_graph(self, old: str, new: str) -> None:
        """Rewrite inset/composition references after renaming a graph."""
        if old == new:
            return
        for graph in self.graphs:
            for inset in getattr(graph, "insets", []):
                if inset.source_graph == old:
                    inset.source_graph = new

    def remap_sources(self, old: str, new: str) -> None:
        """Rewrite plot references so ``old``/``old/...`` becomes ``new``.

        ``old`` is a source prefix: a workbook name ("Book1") or a qualified
        sheet ("Book1/Sheet1"). Used when renaming a workbook or worksheet so
        existing graphs keep pointing at their data.
        """
        if old == new:
            return
        for graph in self.graphs:
            for layer in graph.layers:
                for spec in layer.plots:
                    if spec.source == old:
                        spec.source = new
                    elif spec.source.startswith(old + "/"):
                        spec.source = new + spec.source[len(old) :]

    # -- serialization -------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "name": self.name,
            "workbooks": [b.to_dict() for b in self.workbooks],
            "graphs": [g.to_dict() for g in self.graphs],
            "versions": self.versions,
            "recipes": [dict(r) for r in self.recipes],
            "provenance": [dict(p) for p in self.provenance],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Project:
        fmt = payload.get("format")
        if fmt not in (None, FORMAT):
            raise ValueError(f"not a GraphMatrix project (format={fmt!r})")
        migrated = migrate_payload(payload)
        project = cls(migrated.get("name", "Untitled"))
        project.workbooks = [
            Workbook.from_dict(b) for b in migrated.get("workbooks", [])
        ]
        project.graphs = [Graph.from_dict(g) for g in migrated.get("graphs", [])]
        project.versions = migrated.get("versions", []) or []
        raw_recipes = migrated.get("recipes", [])
        project.recipes = (
            [dict(item) for item in raw_recipes if isinstance(item, dict)]
            if isinstance(raw_recipes, list)
            else []
        )
        raw_provenance = migrated.get("provenance", [])
        project.provenance = (
            [dict(item) for item in raw_provenance if isinstance(item, dict)]
            if isinstance(raw_provenance, list)
            else []
        )
        return project

    @staticmethod
    def backup_path(path: str | Path) -> Path:
        """The previous good copy kept beside a project file."""
        path = Path(path)
        return path.with_name(f"{path.name}.bak")

    def save(self, path: str | Path) -> Path:
        """Write the project atomically, keeping the previous copy as `.bak`.

        A crash or a full disk must never leave a half-written project in place
        of a good one, so the new archive is written to a temporary file in the
        same directory, flushed, and only then swapped in with ``os.replace``.
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays: dict[str, bytes] = {}
        manifest = _externalize(self.to_dict(), arrays)
        manifest["version"] = FORMAT_VERSION
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(_MANIFEST, json.dumps(manifest, indent=2))
                for key, blob in arrays.items():
                    zf.writestr(key, blob)
            with tmp.open("rb+") as handle:
                os.fsync(handle.fileno())
            if path.exists():
                # A backup we cannot write must not block the real save.
                with contextlib.suppress(OSError):
                    shutil.copy2(path, self.backup_path(path))
            os.replace(tmp, path)
            # Fsync the directory so the rename itself survives a crash.
            with contextlib.suppress(OSError, AttributeError):
                flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                dir_fd = os.open(path.parent, flags)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return path

    @classmethod
    def open(cls, path: str | Path) -> Project:
        path = Path(path)
        try:
            if path.stat().st_size > MAX_PROJECT_BYTES:
                raise ValueError(f"project archive exceeds {MAX_PROJECT_BYTES} bytes")
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ENTRIES:
                    raise ValueError(
                        f"project archive has too many entries ({len(infos)})"
                    )
                total_uncompressed = 0
                manifest_info = None
                for info in infos:
                    if (
                        info.filename.startswith("/")
                        or ".." in Path(info.filename).parts
                    ):
                        raise ValueError(f"unsafe entry path: {info.filename!r}")
                    if info.file_size > MAX_ARRAY_BYTES:
                        raise ValueError(f"entry too large: {info.filename!r}")
                    total_uncompressed += int(info.file_size)
                    if total_uncompressed > MAX_TOTAL_UNCOMPRESSED:
                        raise ValueError(
                            "project archive expands beyond the size limit"
                        )
                    if info.filename == _MANIFEST:
                        manifest_info = info
                if manifest_info is None:
                    raise ValueError("missing project.json manifest")
                if manifest_info.file_size > MAX_MANIFEST_BYTES:
                    raise ValueError(
                        f"project manifest exceeds {MAX_MANIFEST_BYTES} bytes"
                    )
                payload = json.loads(zf.read(_MANIFEST).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("project manifest must be a JSON object")
                payload = _internalize(payload, zf)
        except (
            zipfile.BadZipFile,
            KeyError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
            OSError,
        ) as exc:
            raise ValueError(
                f"{path} is not a GraphMatrix project file ({exc})"
            ) from exc
        return cls.from_dict(payload)

    @classmethod
    def open_backup(cls, path: str | Path) -> Project:
        """Open the ``.bak`` copy kept beside a project file."""
        backup = cls.backup_path(path)
        if not backup.is_file():
            raise FileNotFoundError(f"no backup found for {path}")
        project = cls.open(backup)
        project.name = project.name
        return project

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"Project(name={self.name!r}, books={len(self.workbooks)}, graphs={len(self.graphs)})"
