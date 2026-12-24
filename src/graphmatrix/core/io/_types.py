"""Column-type inference shared by the importers."""

from __future__ import annotations

import re
from collections.abc import Sequence

import numpy as np

from ..model import Column, ColumnType, Worksheet


def infer_dtype(values: Sequence[object]) -> np.dtype:
    """Best-effort dtype: numeric if everything parses as float, else object."""
    arrays = [v for v in values if v is not None and v != ""]
    if not arrays:
        return np.dtype(np.float64)
    try:
        np.asarray(arrays, dtype=float)
        return np.dtype(np.float64)
    except (ValueError, TypeError):
        return np.dtype(object)


def _cell_numeric(value: object) -> bool | None:
    """True/False for numeric/text cells, None for blank/missing cells."""
    if value is None:
        return None
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float, np.number)):
        try:
            return None if np.isnan(float(value)) else True
        except (TypeError, ValueError):
            return False
    text = str(value).strip()
    if not text:
        return None
    try:
        float(text)
        return True
    except ValueError:
        return False


def guess_header(rows: Sequence[Sequence[object]]) -> bool:
    """Infer whether the first row is a header, column by column.

    A real table often has a leading categorical column (sample name, label)
    whose data rows stay text, so requiring *every* cell below the first row
    to be numeric misses the header entirely. Instead, a column counts as
    evidence for a header when its first cell is text and at least one later
    cell in that same column is numeric (e.g. ``freq_GHz`` above numbers).
    """
    sample = [list(row) for row in rows[:6]]
    if len(sample) < 2:
        return False
    width = max((len(row) for row in sample), default=0)
    for col in range(width):
        first = _cell_numeric(sample[0][col] if col < len(sample[0]) else None)
        if first is not False:
            continue
        later = [_cell_numeric(row[col]) for row in sample[1:] if col < len(row)]
        if any(cell is True for cell in later):
            return True
    return False


def _split_units(name: str) -> tuple[str, str]:
    """Split a ``Name (units)`` header into its name and unit string."""
    name = name.strip()
    if name.endswith(")") and "(" in name:
        base, _, rest = name.rpartition("(")
        base = base.strip()
        units = rest[:-1].strip()
        if base and units:
            return base, units
    return name, ""


def _name_type(name: str, index: int) -> ColumnType:
    """Infer a column designation from a header like ``YErr1`` or ``Z``."""
    token = re.sub(r"[^a-z0-9]", "", name.strip().lower())
    prefixes = (
        ("xerr", ColumnType.XERR),
        ("yerr", ColumnType.YERR),
        ("x", ColumnType.X),
        ("y", ColumnType.Y),
        ("z", ColumnType.Z),
        ("label", ColumnType.LABEL),
        ("name", ColumnType.LABEL),
        ("group", ColumnType.GROUP),
        ("date", ColumnType.DATE),
        ("time", ColumnType.X),
        ("wavelength", ColumnType.X),
        ("intensity", ColumnType.Y),
        ("signal", ColumnType.Y),
        ("value", ColumnType.Y),
        ("comment", ColumnType.TEXT),
        ("text", ColumnType.TEXT),
    )
    for prefix, col_type in prefixes:
        if token == prefix or token.startswith(prefix):
            return col_type
    return ColumnType.X if index == 0 else ColumnType.Y


def build_worksheet(
    name: str, header: Sequence[str] | None, rows: Sequence[Sequence[object]]
) -> Worksheet:
    """Build a worksheet from a header + rows, inferring types and designations."""
    ncols = max([len(r) for r in rows] + ([len(header)] if header else [0]), default=0)
    if header is None:
        names = [f"C{i + 1}" for i in range(ncols)]
        units = [""] * ncols
    else:
        cleaned = [
            str(h).strip() if str(h).strip() else f"C{i + 1}"
            for i, h in enumerate(header)
        ]
        cleaned += [f"C{i + 1}" for i in range(len(cleaned), ncols)]
        pairs = [_split_units(item) for item in cleaned]
        units = [unit for _, unit in pairs]
        used: set[str] = set()
        names = []
        for col_name, _unit in pairs:
            candidate, suffix = col_name, 1
            while candidate in used:
                candidate = f"{col_name}{suffix}"
                suffix += 1
            used.add(candidate)
            names.append(candidate)

    sheet = Worksheet(name)
    for col_index in range(ncols):
        raw = [row[col_index] if col_index < len(row) else None for row in rows]
        dtype = infer_dtype(raw)
        if dtype == np.dtype(object):
            data = ["" if v is None else str(v) for v in raw]
            col_type = ColumnType.TEXT
        else:
            data = [np.nan if v in (None, "") else float(v) for v in raw]
            col_type = _name_type(names[col_index], col_index)
        sheet.add_column(names[col_index], col_type, data, units=units[col_index])
    # A leading text/sample column leaves a header like ``freq_GHz`` as Y.
    # When the sheet has no X designation yet, promote the first usable numeric
    # column so the imported table is immediately plottable.
    if not any(column.col_type == ColumnType.X for column in sheet.columns):
        skip = (
            ColumnType.LABEL,
            ColumnType.GROUP,
            ColumnType.DATE,
            ColumnType.TEXT,
            ColumnType.XERR,
            ColumnType.YERR,
            ColumnType.DISREGARD,
        )
        for column in sheet.columns:
            if column.col_type not in skip and column.dtype.kind in "fiub":
                column.col_type = ColumnType.X
                break
    return sheet


def first_xy_names(sheet: Worksheet) -> tuple[str | None, str | None]:
    x = next((c.name for c in sheet.columns if c.col_type == ColumnType.X), None)
    y = next((c.name for c in sheet.columns if c.col_type == ColumnType.Y), None)
    return x, y


__all__ = [
    "Column",
    "build_worksheet",
    "first_xy_names",
    "guess_header",
    "infer_dtype",
]
