"""Durable matrix/raster data for a worksheet.

A matrix sheet stores a 2-D value grid together with its true X/Y coordinate
vectors, a boolean missing mask, and the metadata needed for round-tripping
NetCDF/HDF5 imports. It is the single source for heatmap, contour, and 3-D
surface plots of raster data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

MATRIX_FORMAT = "graphmatrix-matrix"


def _float_list(values: Any) -> list[Any]:
    """Serialize an array without emitting NaN (JSON-safe None instead)."""
    arr = np.asarray(values, dtype=float)
    flat = [None if not math.isfinite(float(v)) else float(v) for v in arr.ravel()]
    if arr.ndim == 1:
        return flat
    return [
        flat[i * arr.shape[1] : (i + 1) * arr.shape[1]] for i in range(arr.shape[0])
    ]


@dataclass
class MatrixData:
    """True-coordinate 2-D raster data attached to a ``Worksheet``.

    ``values`` has shape ``(len(y), len(x))`` (row-major, row 0 = ``y[0]``).
    ``mask`` is optional with the same shape; ``True`` marks a missing cell.
    """

    x: np.ndarray
    y: np.ndarray
    values: np.ndarray
    mask: np.ndarray | None = None
    x_name: str = "X"
    y_name: str = "Y"
    value_name: str = "Z"
    x_units: str = ""
    y_units: str = ""
    value_units: str = ""
    source: str = ""
    source_var: str = ""
    dims: list[str] = field(default_factory=list)
    slice: dict[str, int] = field(default_factory=dict)
    fill_value: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    true_coords: bool = True

    def __post_init__(self) -> None:
        self.x = np.asarray(self.x, dtype=float).reshape(-1)
        self.y = np.asarray(self.y, dtype=float).reshape(-1)
        values = np.asarray(self.values, dtype=float)
        if values.ndim != 2:
            raise ValueError(f"matrix values must be 2-D, got shape {values.shape}")
        self.values = values
        if self.mask is not None:
            self.mask = np.asarray(self.mask, dtype=bool)
            if self.mask.shape != values.shape:
                raise ValueError(
                    "matrix mask shape must match values "
                    f"({self.mask.shape} != {values.shape})"
                )
        if values.shape != (self.y.size, self.x.size):
            raise ValueError(
                "matrix values shape must equal (len(y), len(x)): "
                f"{values.shape} != ({self.y.size}, {self.x.size})"
            )

    @property
    def rows(self) -> int:
        return int(self.values.shape[0])

    @property
    def cols(self) -> int:
        return int(self.values.shape[1])

    @property
    def masked_count(self) -> int:
        """Number of missing cells (explicit mask plus non-finite values)."""
        invalid = ~np.isfinite(self.values)
        if self.mask is not None:
            invalid = invalid | self.mask
        return int(np.count_nonzero(invalid))

    def effective_mask(self) -> np.ndarray:
        invalid = ~np.isfinite(self.values)
        if self.mask is not None:
            invalid = invalid | self.mask
        return invalid

    def values_with_nan(self) -> np.ndarray:
        """Values as float64 with masked cells converted to NaN."""
        out = np.array(self.values, dtype=float, copy=True)
        out[self.effective_mask()] = np.nan
        return out

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "format": MATRIX_FORMAT,
            "x": _float_list(self.x),
            "y": _float_list(self.y),
            "values": _float_list(self.values_with_nan()),
            "x_name": self.x_name,
            "y_name": self.y_name,
            "value_name": self.value_name,
            "x_units": self.x_units,
            "y_units": self.y_units,
            "value_units": self.value_units,
            "source": self.source,
            "source_var": self.source_var,
            "dims": [str(d) for d in self.dims],
            "slice": {str(k): int(v) for k, v in self.slice.items()},
            "fill_value": self.fill_value,
            "metadata": dict(self.metadata),
            "true_coords": bool(self.true_coords),
        }
        if self.mask is not None:
            payload["mask"] = self.mask.astype(int).tolist()
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> MatrixData:
        fmt = payload.get("format")
        if fmt not in (None, MATRIX_FORMAT):
            raise ValueError(f"not matrix data (format={fmt!r})")
        values = np.asarray(payload.get("values", []), dtype=float)
        if values.ndim != 2:
            raise ValueError(f"matrix values must be 2-D, got shape {values.shape}")
        x = np.asarray(payload.get("x", []), dtype=float).reshape(-1)
        y = np.asarray(payload.get("y", []), dtype=float).reshape(-1)
        raw_mask = payload.get("mask")
        mask = (
            np.asarray(raw_mask, dtype=bool)
            if raw_mask is not None
            else ~np.isfinite(values)
        )
        return cls(
            x=x,
            y=y,
            values=values,
            mask=mask,
            x_name=str(payload.get("x_name", "X") or "X"),
            y_name=str(payload.get("y_name", "Y") or "Y"),
            value_name=str(payload.get("value_name", "Z") or "Z"),
            x_units=str(payload.get("x_units", "") or ""),
            y_units=str(payload.get("y_units", "") or ""),
            value_units=str(payload.get("value_units", "") or ""),
            source=str(payload.get("source", "") or ""),
            source_var=str(payload.get("source_var", "") or ""),
            dims=[str(d) for d in payload.get("dims", []) or []],
            slice={str(k): int(v) for k, v in (payload.get("slice", {}) or {}).items()},
            fill_value=(
                None
                if payload.get("fill_value") is None
                else float(payload["fill_value"])
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
            true_coords=bool(payload.get("true_coords", True)),
        )


__all__ = ["MATRIX_FORMAT", "MatrixData"]
