"""Span-based panel grid helpers (bento / CSS-grid style layout).

A grid graph has ``layout_rows`` x ``layout_cols`` equal tracks.  Every layer
(panel) may pin a rectangular region of that grid with
``grid_row`` / ``grid_col`` / ``grid_row_span`` / ``grid_col_span``.  Layers
with unset row/col are auto-placed in the first free rectangular slot
(row-major).  Empty cells are allowed.

The module is pure Python and shared by the model, scripting API, bridge
runtime and exporters so validation and placement agree everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MAX_GRID_TRACKS = 32


class GridError(ValueError):
    """Raised for invalid grid placements (overlap, out of bounds, ...)."""


@dataclass(frozen=True)
class PanelPlacement:
    """Zero-based rectangular region occupied by one panel."""

    row: int
    col: int
    row_span: int = 1
    col_span: int = 1

    @property
    def row_end(self) -> int:
        return self.row + self.row_span

    @property
    def col_end(self) -> int:
        return self.col + self.col_span

    def cells(self):
        for r in range(self.row, self.row_end):
            for c in range(self.col, self.col_end):
                yield (r, c)

    def overlaps(self, other: PanelPlacement) -> bool:
        return (
            self.row < other.row_end
            and other.row < self.row_end
            and self.col < other.col_end
            and other.col < self.col_end
        )

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.row, self.col, self.row_span, self.col_span)


def _as_int(name: str, value: Any) -> int:
    if isinstance(value, bool):
        raise GridError(f"{name} must be an integer, got {value!r}")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise GridError(f"{name} must be an integer, got {value!r}") from exc
    if not number.is_integer():
        raise GridError(f"{name} must be an integer, got {value!r}")
    return int(number)


def validate_grid_size(rows: Any, cols: Any) -> tuple[int, int]:
    """Validate and clamp-free check of grid dimensions (1..MAX)."""
    r = _as_int("rows", rows)
    c = _as_int("cols", cols)
    if r < 1 or c < 1:
        raise GridError(f"grid size must be at least 1x1, got {r}x{c}")
    if r > MAX_GRID_TRACKS or c > MAX_GRID_TRACKS:
        raise GridError(
            f"grid size {r}x{c} exceeds the maximum {MAX_GRID_TRACKS}x{MAX_GRID_TRACKS}"
        )
    return r, c


def validate_placement(placement: PanelPlacement, rows: int, cols: int) -> None:
    if placement.row < 0 or placement.col < 0:
        raise GridError(
            f"panel position must be non-negative, got row {placement.row}, col {placement.col}"
        )
    if placement.row_span < 1 or placement.col_span < 1:
        raise GridError("panel spans must be at least 1x1")
    if placement.row_end > rows or placement.col_end > cols:
        raise GridError(
            f"panel region r{placement.row}..{placement.row_end - 1} "
            f"c{placement.col}..{placement.col_end - 1} exceeds the "
            f"{rows}x{cols} grid"
        )


def explicit_placement(layer: Any, index: int = 0) -> PanelPlacement | None:
    """Return the layer's pinned placement, or None when auto-placed."""
    row = getattr(layer, "grid_row", None)
    col = getattr(layer, "grid_col", None)
    if row is None and col is None:
        return None
    if row is None or col is None:
        label = getattr(layer, "name", None) or f"Layer {index + 1}"
        raise GridError(
            f"{label} must set both grid_row and grid_col (or leave both empty)"
        )
    rs = getattr(layer, "grid_row_span", 1)
    cs = getattr(layer, "grid_col_span", 1)
    try:
        placement = PanelPlacement(
            _as_int("grid_row", row),
            _as_int("grid_col", col),
            _as_int("row_span", rs if rs is not None else 1),
            _as_int("col_span", cs if cs is not None else 1),
        )
    except GridError as exc:
        label = getattr(layer, "name", None) or f"Layer {index + 1}"
        raise GridError(f"{label}: {exc}") from exc
    return placement


def _first_free_placement(
    occupied: set[tuple[int, int]],
    rows: int,
    cols: int,
    row_span: int,
    col_span: int,
) -> tuple[int, int, int, int] | None:
    if row_span > cols or col_span > rows:
        return None
    for r in range(rows - row_span + 1):
        for c in range(cols - col_span + 1):
            if all(
                (rr, cc) not in occupied
                for rr in range(r, r + row_span)
                for cc in range(c, c + col_span)
            ):
                return r, c, row_span, col_span
    return None


def resolve_grid(
    graph: Any, *, strict: bool = True
) -> tuple[int, int, list[PanelPlacement]]:
    """Resolve effective grid size and one placement per layer.

    For non-grid templates the historical template layout is returned
    (stack = vertical, x-twin = horizontal, simple/double-y/stack-line = one
    shared panel).  For ``grid`` graphs explicit placements are validated and
    unplaced layers are auto-filled row-major; auto-placement grows the
    effective row count if the declared grid is full so callers never lose a
    panel.
    """
    layers = list(getattr(graph, "layers", []) or [])
    gtype = str(getattr(graph, "graph_type", "simple") or "simple").lower()
    if gtype == "stack":
        return (
            max(1, len(layers)),
            1,
            [PanelPlacement(i, 0, 1, 1) for i in range(len(layers))],
        )
    if gtype == "x-twin":
        return (
            1,
            max(1, len(layers)),
            [PanelPlacement(0, i, 1, 1) for i in range(len(layers))],
        )
    if gtype != "grid":
        return 1, 1, [PanelPlacement(0, 0, 1, 1) for _ in layers]

    rows = max(1, int(getattr(graph, "layout_rows", 1) or 1))
    cols = max(1, int(getattr(graph, "layout_cols", 1) or 1))
    if rows > MAX_GRID_TRACKS or cols > MAX_GRID_TRACKS:
        if strict:
            raise GridError(
                f"grid size {rows}x{cols} exceeds the maximum "
                f"{MAX_GRID_TRACKS}x{MAX_GRID_TRACKS}"
            )
        rows = min(rows, MAX_GRID_TRACKS)
        cols = min(cols, MAX_GRID_TRACKS)

    placements: list[PanelPlacement | None] = []
    occupied: set[tuple[int, int]] = set()
    owner: dict[tuple[int, int], int] = {}
    for index, layer in enumerate(layers):
        placement = explicit_placement(layer, index)
        if placement is None:
            placements.append(None)
            continue
        if strict:
            validate_placement(placement, rows, cols)
            conflicts = {owner[cell] for cell in placement.cells() if cell in occupied}
            if conflicts:
                other = min(conflicts)
                other_name = (
                    getattr(layers[other], "name", None) or f"Layer {other + 1}"
                )
                label = getattr(layer, "name", None) or f"Layer {index + 1}"
                raise GridError(
                    f"{label} (r{placement.row} c{placement.col}, "
                    f"{placement.row_span}x{placement.col_span}) overlaps "
                    f"{other_name}"
                )
        for cell in placement.cells():
            occupied.add(cell)
            owner.setdefault(cell, index)
        placements.append(placement)

    effective_rows = rows
    for index, layer in enumerate(layers):
        if placements[index] is not None:
            continue
        rs = max(1, int(getattr(layer, "grid_row_span", 1) or 1))
        cs = max(1, int(getattr(layer, "grid_col_span", 1) or 1))
        slot = _first_free_placement(occupied, effective_rows, cols, rs, cs)
        if slot is None:
            if cs > cols:
                raise GridError(f"panel column span {cs} exceeds grid columns {cols}")
            # Auto-append rows until the panel fits (full grid growth rule).
            while slot is None:
                if effective_rows >= MAX_GRID_TRACKS and strict:
                    raise GridError("grid is full and cannot grow past the maximum")
                effective_rows += 1
                slot = _first_free_placement(occupied, effective_rows, cols, rs, cs)
                if slot is None and effective_rows >= MAX_GRID_TRACKS:
                    # Fall back to placing at the new row even if span is taller.
                    if effective_rows < MAX_GRID_TRACKS:
                        continue
                    if strict:
                        raise GridError("grid is full and cannot grow further")
                    slot = (effective_rows - 1, 0, 1, 1)
                    rs, cs = 1, 1
                    break
        r, c, srs, scs = slot
        placement = PanelPlacement(r, c, srs, scs)
        placements[index] = placement
        for cell in placement.cells():
            occupied.add(cell)
            owner.setdefault(cell, index)

    return effective_rows, cols, [p for p in placements if p is not None]


def occupied_cells(
    placements: list[PanelPlacement],
) -> dict[tuple[int, int], int]:
    cells: dict[tuple[int, int], int] = {}
    for index, placement in enumerate(placements):
        for cell in placement.cells():
            cells[cell] = index
    return cells


def placement_from_spots(
    rows: int, cols: int, spots: list[int] | tuple[int, ...] | set[int]
) -> PanelPlacement:
    """Convert 1-based row-major spot numbers into a rectangular placement.

    Example on a 3x3 grid: spots ``[1, 2, 4, 5]`` -> row 0, col 0, 2x2;
    spots ``[3, 6]`` -> row 0, col 2, 2x1.  The selected set must be a filled
    rectangle; holes/non-rectangular sets raise :class:`GridError`.
    """
    rows, cols = validate_grid_size(rows, cols)
    if not spots:
        raise GridError("select at least one grid spot")
    coords: set[tuple[int, int]] = set()
    for raw in spots:
        number = _as_int("spot", raw)
        if number < 1 or number > rows * cols:
            raise GridError(
                f"spot {number} is outside the {rows}x{cols} grid (1..{rows * cols})"
            )
        zero = number - 1
        coords.add((zero // cols, zero % cols))
    min_r = min(r for r, _ in coords)
    max_r = max(r for r, _ in coords)
    min_c = min(c for _, c in coords)
    max_c = max(c for _, c in coords)
    expected = {
        (r, c) for r in range(min_r, max_r + 1) for c in range(min_c, max_c + 1)
    }
    if coords != expected:
        raise GridError(
            f"selected spots must form a filled rectangle (got {sorted(spots)})"
        )
    return PanelPlacement(
        min_r,
        min_c,
        max_r - min_r + 1,
        max_c - min_c + 1,
    )


def validate_prospective_grid(
    graph: Any,
    *,
    rows: int | None = None,
    cols: int | None = None,
    override: tuple[int, PanelPlacement | None] | None = None,
) -> tuple[int, int, list[PanelPlacement]]:
    """Validate a hypothetical grid after a size/placement edit."""
    new_rows = int(getattr(graph, "layout_rows", 1) or 1) if rows is None else rows
    new_cols = int(getattr(graph, "layout_cols", 1) or 1) if cols is None else cols
    new_rows, new_cols = validate_grid_size(new_rows, new_cols)
    layers = list(getattr(graph, "layers", []) or [])
    raw: list[PanelPlacement | None] = []
    for index, layer in enumerate(layers):
        if override is not None and override[0] == index:
            raw.append(override[1])
        else:
            raw.append(explicit_placement(layer, index))
    occupied: dict[tuple[int, int], int] = {}
    resolved: list[PanelPlacement | None] = []
    for index, placement in enumerate(raw):
        if placement is None:
            resolved.append(None)
            continue
        validate_placement(placement, new_rows, new_cols)
        for cell in placement.cells():
            if cell in occupied:
                other = occupied[cell]
                label = getattr(layers[index], "name", None) or f"Layer {index + 1}"
                other_name = (
                    getattr(layers[other], "name", None) or f"Layer {other + 1}"
                )
                raise GridError(f"{label} overlaps {other_name}")
            occupied[cell] = index
        resolved.append(placement)
    # Check auto layers fit inside the prospective grid (no growth for shrink).
    for index, placement in enumerate(resolved):
        if placement is not None:
            continue
        layer = layers[index]
        rs = max(1, int(getattr(layer, "grid_row_span", 1) or 1))
        cs = max(1, int(getattr(layer, "grid_col_span", 1) or 1))
        slot = _first_free_placement(occupied, new_rows, new_cols, rs, cs)
        if slot is None:
            label = getattr(layer, "name", None) or f"Layer {index + 1}"
            raise GridError(
                f"{label} does not fit in a {new_rows}x{new_cols} grid "
                "(occupied or exceeds bounds)"
            )
        plc = PanelPlacement(*slot)
        for cell in plc.cells():
            occupied[cell] = index
        resolved[index] = plc
    return new_rows, new_cols, [p for p in resolved if p is not None]


def placement_label(placement: PanelPlacement) -> str:
    """Human badge such as ``r1-2 c1-3 (2x3)`` (1-based UI notation)."""
    r0 = placement.row + 1
    c0 = placement.col + 1
    r1 = placement.row_end
    c1 = placement.col_end
    r = f"{r0}" if placement.row_span == 1 else f"{r0}-{r1}"
    c = f"{c0}" if placement.col_span == 1 else f"{c0}-{c1}"
    return f"r{r} c{c} ({placement.row_span}x{placement.col_span})"


__all__ = [
    "MAX_GRID_TRACKS",
    "GridError",
    "PanelPlacement",
    "explicit_placement",
    "occupied_cells",
    "placement_from_spots",
    "placement_label",
    "resolve_grid",
    "validate_grid_size",
    "validate_placement",
    "validate_prospective_grid",
]
