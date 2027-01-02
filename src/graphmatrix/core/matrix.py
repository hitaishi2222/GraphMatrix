"""Matrix/raster data and NetCDF inspection/import.

Optional ``xarray`` is used when available; the base install falls back to
``h5py`` (NetCDF-4/HDF5) and ``scipy.io.netcdf_file`` (NetCDF-3).
"""

from __future__ import annotations

import contextlib
import math
from pathlib import Path
from typing import Any

import numpy as np

from .model import ColumnType, Workbook, Worksheet

try:  # The model owns MatrixData; this fallback keeps standalone use importable.
    from .model.matrix_data import MatrixData
except ImportError:  # pragma: no cover - used only before the model lands

    class MatrixData:  # type: ignore[no-redef]
        def __init__(
            self,
            x,
            y,
            values,
            *,
            mask=None,
            x_name="X",
            y_name="Y",
            value_name="Z",
            x_units="",
            y_units="",
            value_units="",
            source="",
            source_var="",
            dims=None,
            slice=None,
            fill_value=None,
            metadata=None,
            true_coords=True,
        ):
            self.x = np.asarray(x, dtype=float)
            self.y = np.asarray(y, dtype=float)
            self.values = np.asarray(values, dtype=float)
            self.mask = mask
            self.x_name = x_name
            self.y_name = y_name
            self.value_name = value_name
            self.x_units = x_units
            self.y_units = y_units
            self.value_units = value_units
            self.source = source
            self.source_var = source_var
            self.dims = list(dims or [])
            self.slice = dict(slice or {})
            self.fill_value = fill_value
            self.metadata = dict(metadata or {})
            self.true_coords = bool(true_coords)

        @property
        def masked_count(self) -> int:
            if self.mask is None:
                return 0
            return int(np.count_nonzero(self.mask))

        def to_dict(self):
            return {
                "format": "graphmatrix-matrix",
                "x": self.x.tolist(),
                "y": self.y.tolist(),
                "values": self.values.tolist(),
                "mask": None if self.mask is None else self.mask.tolist(),
                "x_name": self.x_name,
                "y_name": self.y_name,
                "value_name": self.value_name,
                "x_units": self.x_units,
                "y_units": self.y_units,
                "value_units": self.value_units,
                "source": self.source,
                "source_var": self.source_var,
                "dims": list(self.dims),
                "slice": dict(self.slice),
                "fill_value": self.fill_value,
                "metadata": dict(self.metadata),
                "true_coords": self.true_coords,
            }

        @classmethod
        def from_dict(cls, payload):
            return cls(
                payload.get("x", []),
                payload.get("y", []),
                payload.get("values", []),
                mask=payload.get("mask"),
                x_name=payload.get("x_name", "X"),
                y_name=payload.get("y_name", "Y"),
                value_name=payload.get("value_name", "Z"),
                x_units=payload.get("x_units", ""),
                y_units=payload.get("y_units", ""),
                value_units=payload.get("value_units", ""),
                source=payload.get("source", ""),
                source_var=payload.get("source_var", ""),
                dims=payload.get("dims", []),
                slice=payload.get("slice", {}),
                fill_value=payload.get("fill_value"),
                metadata=payload.get("metadata", {}),
                true_coords=payload.get("true_coords", True),
            )


MAX_MATRIX_CELLS = 20_000_000
MAX_NETCDF_BYTES = 512 * 1024 * 1024

_X_HINTS = ("lon", "longitude", "x", "easting", "col", "column")
_Y_HINTS = ("lat", "latitude", "y", "northing", "row")
_TIME_HINTS = ("time", "t", "date", "datetime", "timestamp", "step")


def _json_safe(value: Any) -> Any:
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, np.ndarray):
        return [_json_safe(v) for v in value.tolist()]
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.datetime64):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return value


def _xarray_available() -> bool:
    try:
        import xarray  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _attrs_text(attrs: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in attrs.items():
        safe = _json_safe(value)
        if isinstance(safe, (list, tuple, dict)):
            out[str(key)] = str(safe)
        elif safe is None:
            out[str(key)] = ""
        else:
            out[str(key)] = str(safe)
    return out


def _is_time_dim(name: str) -> bool:
    low = str(name or "").strip().lower()
    if low in _TIME_HINTS:
        return True
    return low.startswith(
        ("time_", "time-", "time ", "date_", "date-", "datetime_", "timestamp_")
    )


def _pick_hint(names: list[str], hints: tuple[str, ...]) -> str:
    lowered = {name.lower(): name for name in names}
    for hint in hints:
        for low, original in lowered.items():
            if low == hint:
                return original
    for hint in hints:
        for low, original in lowered.items():
            if hint in low:
                return original
    return ""


def _load_with_xarray(path: Path) -> dict[str, Any]:
    import xarray as xr

    try:
        ds = xr.open_dataset(path)
    except Exception:  # noqa: BLE001 - try the NetCDF3 engine fallback
        ds = xr.open_dataset(path, engine="scipy")
    try:
        variables: dict[str, dict[str, Any]] = {}
        for name, var in ds.data_vars.items():
            data = np.asarray(var.values)
            var_attrs = dict(var.attrs)
            encoding = dict(getattr(var, "encoding", {}) or {})
            if "_FillValue" not in var_attrs and encoding.get("_FillValue") is not None:
                var_attrs["_FillValue"] = encoding["_FillValue"]
            if (
                "missing_value" not in var_attrs
                and encoding.get("missing_value") is not None
            ):
                var_attrs["missing_value"] = encoding["missing_value"]
            variables[str(name)] = {
                "dims": [str(d) for d in var.dims],
                "shape": list(data.shape),
                "dtype": str(data.dtype),
                "attrs": _attrs_text(var_attrs),
                "data": data,
            }
        coords: dict[str, dict[str, Any]] = {}
        for name, var in ds.coords.items():
            data = np.asarray(var.values)
            coords[str(name)] = {
                "dims": [str(d) for d in var.dims],
                "shape": list(data.shape),
                "attrs": _attrs_text(dict(var.attrs)),
                "data": data,
            }
        dims = {str(name): int(size) for name, size in ds.sizes.items()}
        attrs = _attrs_text(dict(ds.attrs))
    finally:
        ds.close()
    return {
        "source": "xarray",
        "variables": variables,
        "coords": coords,
        "dims": dims,
        "attrs": attrs,
    }


def _load_with_h5py(path: Path) -> dict[str, Any]:
    import h5py

    def decode(value: Any) -> Any:
        if isinstance(value, np.ndarray):
            if value.shape == ():
                return decode(value.item())
            if value.size == 1:
                return decode(value.reshape(-1)[0])
            return _json_safe(value.tolist())
        if isinstance(value, (bytes, bytearray)):
            return value.decode("utf-8", errors="replace")
        if isinstance(value, np.generic):
            return value.item()
        return value

    datasets: list[tuple[str, Any, dict[str, Any]]] = []
    dims: dict[str, int] = {}
    attrs: dict[str, str] = {}

    def walk(group: Any, prefix: str) -> None:
        for key in group:
            if key == "dimensions" and prefix == "":
                continue
            item = group[key]
            name = f"{prefix}{key}"
            if isinstance(item, h5py.Group):
                walk(item, f"{name}/")
                continue
            data = np.asarray(item[()])
            item_attrs = {str(k): decode(v) for k, v in item.attrs.items()}
            datasets.append((name, item, {"data": data, "attrs": item_attrs}))

    with h5py.File(path, "r") as handle:
        for key, value in handle.attrs.items():
            attrs[str(key)] = str(decode(value))
        walk(handle, "")
        dim_handles = handle.get("dimensions", {})
        if dim_handles:
            for dim_name in dim_handles:
                with contextlib.suppress(Exception):
                    dims.setdefault(str(dim_name), int(dim_handles[dim_name].size))

        dimid_to_name: dict[int, str] = {}
        for name, _item, info in datasets:
            raw_attrs = info["attrs"]
            if str(raw_attrs.get("CLASS", "")).endswith("DIMENSION_SCALE"):
                leaf = name.split("/")[-1]
                dims[leaf] = int(info["data"].size)
                dimid = raw_attrs.get("_Netcdf4Dimid")
                if dimid is not None:
                    with contextlib.suppress(TypeError, ValueError):
                        dimid_to_name[int(dimid)] = leaf

        variables: dict[str, dict[str, Any]] = {}
        coords: dict[str, dict[str, Any]] = {}
        for name, item, info in datasets:
            data = info["data"]
            item_attrs = {str(k): str(decode(v)) for k, v in item.attrs.items()}
            raw_attrs = info["attrs"]
            is_dim_scale = str(raw_attrs.get("CLASS", "")).endswith("DIMENSION_SCALE")
            entry = {
                "dims": [],
                "shape": list(data.shape),
                "dtype": str(data.dtype),
                "attrs": item_attrs,
                "data": data,
            }
            if is_dim_scale:
                leaf = name.split("/")[-1]
                entry["coords_scale"] = leaf
                coords[leaf] = entry
                continue
            # Resolve dimension names from DIMENSION_LIST references or dim ids.
            resolved_dims: list[str] = []
            if "DIMENSION_LIST" in item.attrs:
                try:
                    for refs in item.attrs["DIMENSION_LIST"]:
                        dim_name = ""
                        if len(refs):
                            target = handle[refs[0]]
                            dim_name = str(getattr(target, "name", "")).lstrip("/")
                        resolved_dims.append(dim_name)
                except Exception:  # noqa: BLE001 - fall back to dim ids
                    resolved_dims = []
            if not any(resolved_dims):
                raw_ids = item.attrs.get("_Netcdf4Coordinates")
                if raw_ids is not None:
                    try:
                        ids = np.atleast_1d(np.asarray(raw_ids)).tolist()
                        resolved_dims = [
                            dimid_to_name.get(int(dim_id), f"dim{i}")
                            for i, dim_id in enumerate(ids)
                        ]
                    except Exception:  # noqa: BLE001 - leave generic dims
                        resolved_dims = []
            if resolved_dims:
                entry["dims"] = resolved_dims
            leaf = name.split("/")[-1]
            hint_match = (
                data.ndim == 1 and leaf.lower() in _X_HINTS + _Y_HINTS + _TIME_HINTS
            ) or (data.ndim == 1 and leaf in dims)
            if hint_match:
                coords[leaf] = entry
            else:
                variables[name] = entry
    return {
        "source": "h5py",
        "variables": variables,
        "coords": coords,
        "dims": dims,
        "attrs": attrs,
    }


def _load_with_scipy(path: Path) -> dict[str, Any]:
    from scipy.io import netcdf_file

    variables: dict[str, dict[str, Any]] = {}
    coords: dict[str, dict[str, Any]] = {}
    dims: dict[str, int] = {}
    attrs: dict[str, str] = {}
    with netcdf_file(str(path), "r", mmap=False) as handle:
        for key, value in handle._attributes.items():
            attrs[str(key)] = str(_json_safe(value))
        for name, dim in handle.dimensions.items():
            dims[str(name)] = int(dim)
        coord_names = set(dims)
        for name, var in handle.variables.items():
            data = np.array(var.data)
            var_attrs = _attrs_text(dict(getattr(var, "_attributes", {})))
            entry = {
                "dims": [str(d) for d in (var.dimensions or ())],
                "shape": list(data.shape),
                "dtype": str(data.dtype),
                "attrs": var_attrs,
                "data": data,
            }
            if name in coord_names and data.ndim == 1:
                coords[name] = entry
            else:
                variables[name] = entry
    return {
        "source": "scipy.netcdf_file",
        "variables": variables,
        "coords": coords,
        "dims": dims,
        "attrs": attrs,
    }


def _load_dataset(path: Path, *, prefer_xarray: bool = True) -> dict[str, Any]:
    errors: list[str] = []
    if prefer_xarray and _xarray_available():
        try:
            return _load_with_xarray(path)
        except Exception as exc:  # noqa: BLE001 - try fallbacks
            errors.append(f"xarray: {exc}")
    try:
        return _load_with_h5py(path)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"h5py: {exc}")
    try:
        return _load_with_scipy(path)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"scipy: {exc}")
    raise ValueError(f"could not read NetCDF file {path.name}: " + "; ".join(errors))


def _variable_fill_value(var: dict[str, Any]) -> float | None:
    raw = var.get("attrs", {}).get("_FillValue") or var.get("attrs", {}).get(
        "missing_value"
    )
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _select_variable_id(dataset: dict[str, Any]) -> str:
    names = list(dataset["variables"])
    if not names:
        raise ValueError("NetCDF file has no data variables")
    for name in names:
        var = dataset["variables"][name]
        if (
            var["shape"]
            and len(var["shape"]) >= 2
            and np.dtype(var["dtype"]).kind in ("fiub",)
        ):
            return name
    return names[0]


def _choose_x_y_dim(
    dims: list[str], coords: dict[str, dict[str, Any]]
) -> tuple[str, str]:
    coord_names = list(coords)
    x_name = ""
    y_name = ""
    if len(dims) >= 2:
        y_name = dims[-2]
        x_name = dims[-1]
    elif len(dims) == 1:
        x_name = dims[-1]
    # Prefer explicit coordinate variables matching hints when their dim matches.
    x_hint = _pick_hint(coord_names + dims, _X_HINTS)
    y_hint = _pick_hint(coord_names + dims, _Y_HINTS)
    if x_hint:
        coord = coords.get(x_hint)
        if coord is not None and coord["dims"] and coord["dims"][-1] in dims:
            x_name = coord["dims"][-1]
        elif x_hint in dims:
            x_name = x_hint
    if y_hint and len(dims) >= 2:
        coord = coords.get(y_hint)
        if coord is not None and coord["dims"] and coord["dims"][-1] in dims:
            y_name = coord["dims"][-1]
        elif y_hint in dims:
            y_name = y_hint
    return x_name, y_name


def _coord_for_dim(
    dataset: dict[str, Any], dim: str, requested: str = ""
) -> tuple[np.ndarray | None, str, str, bool]:
    coords = dataset["coords"]
    if requested:
        entry = coords.get(requested)
        if entry is not None:
            data = np.asarray(entry["data"])
            units = entry.get("attrs", {}).get("units", "")
            return (
                data.reshape(-1) if data.ndim == 1 else data,
                requested,
                str(units or ""),
                True,
            )
        if requested in dataset["dims"]:
            dim = requested
    # A 1-D coordinate variable whose dim is ``dim`` (or named as dim).
    if dim in coords:
        entry = coords[dim]
        data = np.asarray(entry["data"])
        if data.ndim == 1:
            return (
                data,
                dim,
                str(entry.get("attrs", {}).get("units", "") or ""),
                True,
            )
    for name, entry in coords.items():
        dims = entry.get("dims", [])
        data = np.asarray(entry["data"])
        if dims and dims[-1] == dim and data.ndim == 1:
            return (
                data,
                name,
                str(entry.get("attrs", {}).get("units", "") or ""),
                True,
            )
    return None, dim, "", False


def _slice_variable(
    var: dict[str, Any],
    *,
    time_index: int | None,
    requested_x: str,
    requested_y: str,
) -> tuple[np.ndarray, list[str], dict[str, int], str]:
    data = np.asarray(var["data"])
    dims = list(var.get("dims") or [f"dim{i}" for i in range(data.ndim)])
    while len(dims) < data.ndim:
        dims.insert(0, f"dim{len(dims)}")
    slice_info: dict[str, int] = {}
    while data.ndim > 2:
        squeeze_axis = 0
        for axis, dim_name in enumerate(dims):
            if axis < data.ndim - 2 and _is_time_dim(dim_name):
                squeeze_axis = axis
                break
        if squeeze_axis >= data.ndim - 2:
            squeeze_axis = 0
        dim_name = dims[squeeze_axis]
        is_time = _is_time_dim(dim_name)
        index = 0 if not is_time or time_index is None else int(time_index)
        if data.shape[squeeze_axis] > 0:
            index = max(0, min(int(index), data.shape[squeeze_axis] - 1))
        else:
            index = 0
        slice_info[dim_name] = index
        data = np.take(data, index, axis=squeeze_axis)
        dims.pop(squeeze_axis)
    if data.ndim == 1:
        data = data.reshape(1, -1)
        dims = ["row", dims[-1]]
    elif data.ndim == 0:
        data = data.reshape(1, 1)
        dims = ["row", "col"]
    elif data.ndim > 2:
        data = data[0, 0] if data.ndim == 2 else data.reshape(data.shape[-2:])
        dims = dims[-2:]
    return data, dims, slice_info, ""


def _preview_slice(
    dataset: dict[str, Any],
    var_name: str,
    requested_x: str,
    requested_y: str,
    time_index: int | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    var = dataset["variables"][var_name]
    original_dims = list(var.get("dims") or [])
    data, dims, slice_info, _ = _slice_variable(
        var,
        time_index=time_index,
        requested_x=requested_x,
        requested_y=requested_y,
    )
    x_dim, y_dim = _choose_x_y_dim(dims, dataset["coords"])
    if requested_x in dataset["dims"] and requested_x in dims:
        x_dim = requested_x
    if requested_y in dataset["dims"] and requested_y in dims:
        y_dim = requested_y
    row_axis = dims.index(y_dim) if y_dim in dims else 0
    col_axis = dims.index(x_dim) if x_dim in dims else 1
    if row_axis == col_axis:
        row_axis, col_axis = 0, 1
    values = np.asarray(data, dtype=float)
    if row_axis == 1 and col_axis == 0:
        values = values.T
    x_coords, x_name, x_units, x_real = _coord_for_dim(dataset, x_dim, requested_x)
    y_coords, y_name, y_units, y_real = _coord_for_dim(dataset, y_dim, requested_y)
    nx = values.shape[1]
    ny = values.shape[0]
    if x_coords is not None and x_coords.ndim == 1 and x_coords.size == nx:
        x = np.asarray(x_coords, dtype=float)
    elif x_coords is not None and x_coords.ndim == 2 and x_coords.shape == values.shape:
        x = np.asarray(x_coords[0], dtype=float)
    else:
        x = np.arange(nx, dtype=float)
        x_real = False
        x_name = requested_x or x_name or x_dim
    if y_coords is not None and y_coords.ndim == 1 and y_coords.size == ny:
        y = np.asarray(y_coords, dtype=float)
    elif y_coords is not None and y_coords.ndim == 2 and y_coords.shape == values.shape:
        y = np.asarray(y_coords[:, 0], dtype=float)
    else:
        y = np.arange(ny, dtype=float)
        y_real = False
        y_name = requested_y or y_name or y_dim
    fill_value = _variable_fill_value(var)
    mask = ~np.isfinite(values)
    if fill_value is not None:
        with np.errstate(invalid="ignore"):
            mask |= np.isclose(values, fill_value, rtol=0.0, atol=0.0) | (
                values == fill_value
            )
    meta = {
        "var": var,
        "x_name": x_name or x_dim or "X",
        "y_name": y_name or y_dim or "Y",
        "x_units": x_units,
        "y_units": y_units,
        "dims": original_dims or dims,
        "slice": slice_info,
        "x_real": x_real,
        "y_real": y_real,
    }
    return x, y, values, mask, meta


def inspect_netcdf(path: str | Path) -> dict[str, Any]:
    """Inspect a NetCDF dataset and return the import-dialog preview payload."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    size_bytes = path.stat().st_size
    if size_bytes > MAX_NETCDF_BYTES:
        raise ValueError(
            f"NetCDF file exceeds the {MAX_NETCDF_BYTES} byte import limit"
        )
    dataset = _load_dataset(path)
    vars_payload = []
    for name, var in dataset["variables"].items():
        vars_payload.append(
            {
                "name": name,
                "dtype": str(var["dtype"]),
                "dims": list(var.get("dims", [])),
                "shape": list(var.get("shape", [])),
                "units": str(var.get("attrs", {}).get("units", "")),
                "attrs": dict(var.get("attrs", {})),
            }
        )
    dims_payload = []
    for name, size in dataset["dims"].items():
        dims_payload.append(
            {"name": name, "size": int(size), "start": 0, "stop": int(size)}
        )
    coords_payload: dict[str, Any] = {}
    for name, entry in dataset["coords"].items():
        coords_payload[name] = _json_safe(np.asarray(entry["data"]))

    variable = _select_variable_id(dataset)
    var = dataset["variables"][variable]
    dims = list(var.get("dims", []))
    x_hint = _pick_hint(list(dataset["coords"]) + dims, _X_HINTS)
    y_hint = _pick_hint(list(dataset["coords"]) + dims, _Y_HINTS)
    time_dim = ""
    for dim_name in dims:
        if _is_time_dim(dim_name):
            time_dim = dim_name
            break
    time_index = 0 if len(dims) > 2 else None
    suggested_x = (
        x_hint
        if x_hint in dims or x_hint in dataset["coords"]
        else (dims[-1] if dims else "")
    )
    suggested_y = (
        y_hint
        if y_hint in dims or y_hint in dataset["coords"]
        else (dims[-2] if len(dims) >= 2 else "")
    )
    mask_count = 0
    slice_label = ""
    masked_cells = 0
    try:
        _x_vals, _y_vals, values, mask, meta = _preview_slice(
            dataset, variable, "", "", time_index
        )
        mask_count = int(np.count_nonzero(mask))
        masked_cells = mask_count
        cells = int(values.size)
        slice_parts = [f"{k}={v}" for k, v in meta["slice"].items()]
        slice_label = (
            f"{variable}[{', '.join(slice_parts)}]" if slice_parts else variable
        )
        notes = (
            f"{mask_count} of {cells} values masked"
            if mask_count
            else f"{cells} values, no missing cells"
        )
    except Exception as exc:  # noqa: BLE001
        notes = f"preview unavailable: {exc}"
    fill_value = _variable_fill_value(var)
    return {
        "format": "netcdf",
        "path": str(path),
        "size_bytes": int(size_bytes),
        "xarray_available": _xarray_available(),
        "variables": vars_payload,
        "dimensions": dims_payload,
        "coords": coords_payload,
        "attrs": dict(dataset["attrs"]),
        "suggested": {
            "variable": variable,
            "x": suggested_x,
            "y": suggested_y,
            "time_dim": time_dim,
            "time_index": time_index,
            "fill_value": fill_value,
            "missing_policy": "mask_nan",
            "destination": "matrix" if len(dims) >= 2 else "long",
        },
        "missing_count": mask_count,
        "masked_cells": masked_cells,
        "slice_label": slice_label,
        "notes": notes,
    }


def import_netcdf(
    path: str | Path,
    *,
    variable: str | None = None,
    x: str | None = None,
    y: str | None = None,
    time_index: int | None = None,
    missing_policy: str = "mask_nan",
    as_matrix: bool = True,
    preserve_metadata: bool = True,
    fill_value: float | None = None,
) -> MatrixData | dict[str, Any]:
    """Import a NetCDF variable as a :class:`MatrixData` or long-table dict."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    size_bytes = path.stat().st_size
    if size_bytes > MAX_NETCDF_BYTES:
        raise ValueError(
            f"NetCDF file exceeds the {MAX_NETCDF_BYTES} byte import limit"
        )
    dataset = _load_dataset(path)
    var_name = variable or _select_variable_id(dataset)
    if var_name not in dataset["variables"]:
        raise KeyError(f"no NetCDF variable {var_name!r}")
    var = dataset["variables"][var_name]
    values, _, _, _ = _slice_variable(
        var,
        time_index=time_index,
        requested_x=x or "",
        requested_y=y or "",
    )
    rows, cols = int(values.shape[0]), int(values.shape[1])
    if rows * cols > MAX_MATRIX_CELLS:
        raise ValueError(
            f"matrix has {rows * cols} cells, exceeding the "
            f"{MAX_MATRIX_CELLS} cell memory limit"
        )
    x_vals, y_vals, values, mask, meta = _preview_slice(
        dataset,
        var_name,
        x or "",
        y or "",
        time_index,
    )
    if fill_value is not None:
        with np.errstate(invalid="ignore"):
            mask |= np.isclose(values, fill_value, rtol=0.0, atol=0.0)
        var_fill = fill_value
    else:
        var_fill = _variable_fill_value(var)
    mask = np.asarray(mask, dtype=bool)
    masked_count = int(np.count_nonzero(mask))
    policy = str(missing_policy or "mask_nan").strip().lower()
    clean = np.asarray(values, dtype=float).copy()
    if policy in ("zero", "fill_zero"):
        clean[mask] = 0.0
        stored_mask: np.ndarray | None = np.zeros_like(mask)
    else:
        clean[mask] = np.nan
        stored_mask = mask if (mask is not None) else None
    # Drop an all-False mask to keep payloads small.
    if stored_mask is not None and not stored_mask.any():
        stored_mask = np.zeros_like(stored_mask)

    metadata: dict[str, Any] = {}
    if preserve_metadata:
        metadata = {
            "global_attrs": dict(dataset["attrs"]),
            "variable_attrs": dict(var.get("attrs", {})),
            "units": str(var.get("attrs", {}).get("units", "")),
            "long_name": str(var.get("attrs", {}).get("long_name", "")),
            "source_engine": dataset["source"],
            "masked_count": masked_count,
            "cells": int(clean.size),
        }
        if meta["slice"]:
            metadata["slice"] = dict(meta["slice"])
        if meta["x_name"]:
            metadata.setdefault(f"coords.{meta['x_name']}", meta["x_name"])
        if meta["y_name"]:
            metadata.setdefault(f"coords.{meta['y_name']}", meta["y_name"])
    matrix = MatrixData(
        np.asarray(x_vals, dtype=float),
        np.asarray(y_vals, dtype=float),
        clean,
        mask=stored_mask,
        x_name=meta["x_name"] or "X",
        y_name=meta["y_name"] or "Y",
        value_name=var_name,
        x_units=meta["x_units"],
        y_units=meta["y_units"],
        value_units=str(var.get("attrs", {}).get("units", "")),
        source=str(path),
        source_var=var_name,
        dims=list(meta["dims"]),
        slice=dict(meta["slice"]),
        fill_value=var_fill,
        metadata=metadata,
        true_coords=bool(meta["x_real"] and meta["y_real"]),
    )
    if as_matrix:
        return matrix
    return matrix_to_long_table(matrix)


def matrix_to_long_table(matrix: MatrixData) -> dict[str, Any]:
    """Flatten a matrix to ``{"columns": [X, Y, Z]}`` long-table columns."""
    x = np.asarray(matrix.x, dtype=float)
    y = np.asarray(matrix.y, dtype=float)
    values = np.asarray(matrix.values, dtype=float)
    mask = getattr(matrix, "mask", None)
    if mask is not None:
        values = np.where(np.asarray(mask, dtype=bool), np.nan, values)
    ny, nx = values.shape
    x_col = np.tile(x[:nx], ny)
    y_col = np.repeat(y[:ny], nx)
    z_col = values.reshape(-1)
    x_name = getattr(matrix, "x_name", "X") or "X"
    y_name = getattr(matrix, "y_name", "Y") or "Y"
    value_name = getattr(matrix, "value_name", "Z") or "Z"
    names = [x_name, y_name, value_name]
    if len(set(names)) < 3:
        seen: set[str] = set()
        unique: list[str] = []
        for base in names:
            candidate = base
            index = 2
            while candidate in seen:
                candidate = f"{base}{index}"
                index += 1
            seen.add(candidate)
            unique.append(candidate)
        x_name, y_name, value_name = unique
    return {
        "format": "graphmatrix-long-table",
        "columns": [
            {"name": x_name, "type": "X", "values": x_col.tolist()},
            {"name": y_name, "type": "Y", "values": y_col.tolist()},
            {"name": value_name, "type": "Z", "values": z_col.tolist()},
        ],
        "metadata": dict(getattr(matrix, "metadata", {}) or {}),
    }


def load_netcdf_workbook(
    path: str | Path, options: dict[str, Any] | None = None, **kwargs: Any
) -> Workbook:
    """Load a NetCDF file into a one-sheet Workbook (matrix or long table)."""
    path = Path(path)
    opts = dict(options or {})
    opts.update(kwargs)
    opts.pop("sheet", None)
    as_matrix = bool(opts.pop("as_matrix", True))
    destination = str(opts.pop("destination", "") or "").strip().lower()
    if destination in ("long", "long_table", "table", "long table"):
        as_matrix = False
    elif destination in (
        "matrix",
        "matrix_raster",
        "raster",
        "matrix / raster sheet (2d)",
    ):
        as_matrix = True
    allowed = {
        "variable",
        "x",
        "y",
        "time_index",
        "missing_policy",
        "preserve_metadata",
        "fill_value",
    }
    opts = {key: value for key, value in opts.items() if key in allowed}
    opts.setdefault("missing_policy", "mask_nan")
    result = import_netcdf(path, as_matrix=as_matrix, **opts)
    workbook = Workbook(path.stem)
    sheet = Worksheet(path.stem)
    if as_matrix:
        sheet.kind = "matrix"
        sheet.matrix = result
        workbook.add_sheet(sheet)
        return workbook
    for col in result.get("columns", []):
        sheet.add_column(
            col["name"],
            ColumnType(col["type"]),
            col.get("values", []),
        )
    sheet.kind = "table"
    workbook.add_sheet(sheet)
    return workbook


__all__ = [
    "MAX_MATRIX_CELLS",
    "MAX_NETCDF_BYTES",
    "MatrixData",
    "import_netcdf",
    "inspect_netcdf",
    "load_netcdf_workbook",
    "matrix_to_long_table",
]
