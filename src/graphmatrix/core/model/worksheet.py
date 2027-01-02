"""Worksheet: an ordered set of typed columns.

A worksheet may also be a *matrix* sheet (``kind == "matrix"``) carrying a
``MatrixData`` rectangular grid with true X/Y coordinates. Rows have stable
integer IDs (``row_ids``) so linked range selections remain valid across edits.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator, Sequence
from typing import Any

import numpy as np

from .columns import Column, ColumnType
from .formula import (
    FormulaError,
    evaluate_cell_formula,
    evaluate_column_formula,
    evaluate_timed,
    referenced_columns,
)
from .matrix_data import MatrixData

#: Blank rows in the X/Y columns a freshly created worksheet starts with.
DEFAULT_ROWS = 50


class Worksheet:
    """A sheet holding typed columns.

    Row count is derived from the longest column (ragged columns are allowed
    during editing, as in Origin), or from the matrix height for a matrix sheet.
    """

    def __init__(self, name: str = "Sheet1") -> None:
        self.name = name
        self.columns: list[Column] = []
        self.cell_formulas: dict[str, str] = {}
        self.row_ids: list[int] = []
        self.kind: str = "table"
        self.matrix: MatrixData | None = None
        # Runtime formula status (recomputed on demand, not serialized).
        self.formula_errors: dict[str, str] = {}
        self.formula_cycles: dict[str, list[str]] = {}
        self.formula_ms: float = 0.0

    def populate_default_columns(self, rows: int = DEFAULT_ROWS) -> Worksheet:
        """Give an empty sheet ready-to-type X and Y columns.

        This is the new-worksheet default: the user can type data straight
        away instead of first having to create columns. No-op when the
        sheet already has columns (imported/loaded sheets unaffected).
        """
        if not self.columns:
            blanks = [float("nan")] * max(0, int(rows))
            self.add_column("X", ColumnType.X, blanks)
            self.add_column("Y", ColumnType.Y, blanks)
        return self

    # -- columns -------------------------------------------------------------
    def add_column(
        self,
        name: str,
        col_type: ColumnType | str = ColumnType.Y,
        data: Sequence[Any] | None = None,
        *,
        units: str = "",
        comment: str = "",
        formula: str = "",
        dtype: Any = None,
        decimal: int | None = None,
        index: int | None = None,
        mask: Sequence[bool] | None = None,
        timezone: str = "",
        date_format: str = "",
        date_locale: str = "",
        formula_auto: bool = True,
        formula_anchor_row: int = 1,
        missing_policy: str = "propagate",
        formula_last_valid: str = "",
    ) -> Column:
        column = Column(
            name,
            col_type,
            data,
            units=units,
            comment=comment,
            formula=formula,
            dtype=dtype,
            decimal=decimal,
            mask=mask,
            timezone=timezone,
            date_format=date_format,
            date_locale=date_locale,
            formula_auto=formula_auto,
            formula_anchor_row=formula_anchor_row,
            missing_policy=missing_policy,
            formula_last_valid=formula_last_valid,
        )
        self.insert_column(column, index=index)
        return column

    def insert_column(self, column: Column, index: int | None = None) -> Column:
        if index is None:
            self.columns.append(column)
        else:
            self.columns.insert(index, column)
        return column

    def remove_column(self, column: Column) -> int:
        """Remove a column, returning the index it occupied."""
        index = self.columns.index(column)
        del self.columns[index]
        return index

    def column(self, name: str) -> Column | None:
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def column_index(self, column: Column) -> int:
        return self.columns.index(column)

    def move_column(self, from_index: int, to_index: int) -> None:
        column = self.columns.pop(from_index)
        self.columns.insert(to_index, column)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def next_column_name(self, col_type: ColumnType | str) -> str:
        prefix = ColumnType(col_type).value
        existing = set(self.column_names)
        i = 1
        while f"{prefix}{i}" in existing:
            i += 1
        return f"{prefix}{i}"

    def unique_column_name(self, base: str) -> str:
        existing = set(self.column_names)
        if base not in existing:
            return base
        i = 1
        while f"{base}{i}" in existing:
            i += 1
        return f"{base}{i}"

    def unique_sheet_name(self) -> str:  # convenience for callers
        return self.name

    # -- stable source-row IDs ----------------------------------------------
    def ensure_row_ids(self) -> list[int]:
        """Make ``row_ids`` cover exactly the sheet's current rows."""
        rows = self.num_rows
        if len(self.row_ids) < rows:
            next_id = max(self.row_ids, default=0) + 1
            self.row_ids.extend(range(next_id, next_id + rows - len(self.row_ids)))
        elif len(self.row_ids) > rows:
            self.row_ids = self.row_ids[:rows]
        return self.row_ids

    def row_id(self, index: int) -> int:
        """Stable source-row ID for a 0-based row index."""
        self.ensure_row_ids()
        if not 0 <= index < len(self.row_ids):
            raise IndexError(f"row {index} out of range")
        return int(self.row_ids[index])

    def row_index(self, row_id: int) -> int | None:
        """0-based row index for a stable row ID, or None if gone."""
        self.ensure_row_ids()
        try:
            return self.row_ids.index(int(row_id))
        except ValueError:
            return None

    # -- rows ----------------------------------------------------------------
    def ensure_rows(self, count: int) -> None:
        for column in self.columns:
            if len(column) < count:
                column.insert_blanks(len(column), count - len(column))
        if self.row_ids:
            self.ensure_row_ids()

    def insert_rows(self, index: int, count: int = 1) -> None:
        count = max(0, int(count))
        if count == 0:
            return
        had_ids = bool(self.row_ids)
        if had_ids:
            self.ensure_row_ids()
        for column in self.columns:
            column.insert_blanks(index, count)
        if had_ids:
            next_id = max(self.row_ids, default=0) + 1
            self.row_ids[index:index] = list(range(next_id, next_id + count))

    def delete_rows(self, index: int, count: int = 1) -> None:
        count = max(0, int(count))
        if count == 0:
            return
        had_ids = bool(self.row_ids)
        if had_ids:
            self.ensure_row_ids()
        for column in self.columns:
            column.delete_rows(index, count)
        if had_ids:
            del self.row_ids[index : index + count]

    def set_value(self, row: int, column_index: int, value: Any) -> None:
        column = self.columns[column_index]
        if row >= len(column):
            self.ensure_rows(row + 1)
        column.set(row, value)

    def apply_formula(self, column: Column, expression: str) -> np.ndarray:
        """Fill ``column`` from a formula referencing other columns by name."""
        n = self.num_rows or len(column)
        values = evaluate_column_formula(
            self,
            expression,
            n,
            anchor_row=column.formula_anchor_row,
            missing_policy=column.missing_policy,
        )
        column.data = values
        return values

    # -- formula dependency graph / recalculation ----------------------------
    @staticmethod
    def _parse_a1(ref: str) -> tuple[int, int]:
        match = re.match(r"^\$?([A-Za-z]{1,3})\$?([0-9]+)$", ref.strip())
        if not match:
            raise ValueError(f"invalid cell reference {ref!r}")
        letters, digits = match.groups()
        col_idx = 0
        for ch in letters.upper():
            col_idx = col_idx * 26 + (ord(ch) - 64)
        return int(digits) - 1, col_idx - 1

    def _cell_formula_columns(self) -> dict[str, list[tuple[str, int, int]]]:
        """Map owning column name -> [(a1, row, col_idx)] cell formulas."""
        out: dict[str, list[tuple[str, int, int]]] = {}
        for a1, expr in self.cell_formulas.items():
            if not str(expr or "").strip():
                continue
            try:
                row, col_idx = self._parse_a1(a1)
            except ValueError:
                continue
            if 0 <= col_idx < len(self.columns):
                name = self.columns[col_idx].name
                out.setdefault(name, []).append((a1, row, col_idx))
        return out

    def dependency_graph(self) -> dict[str, list[str]]:
        """Column name -> referenced column names (including cell formulas)."""
        cell_cols = self._cell_formula_columns()
        deps: dict[str, list[str]] = {}
        for column in self.columns:
            refs: set[str] = set()
            if column.formula:
                refs |= referenced_columns(self, column.formula)
            for _a1, _row, _col_idx in cell_cols.get(column.name, []):
                refs |= referenced_columns(self, self.cell_formulas[_a1])
            if column.formula or column.name in cell_cols:
                deps[column.name] = sorted(refs)
        return deps

    def _formula_graph(self) -> tuple[dict[str, set[str]], list[str]]:
        """Return ``(edges, formula_nodes)`` over formula columns."""
        cell_cols = self._cell_formula_columns()
        formula_nodes: list[str] = []
        edges: dict[str, set[str]] = {}
        for column in self.columns:
            refs: set[str] = set()
            has_formula = bool(column.formula) or column.name in cell_cols
            if column.formula:
                refs |= referenced_columns(self, column.formula)
            for a1, _row, _col_idx in cell_cols.get(column.name, []):
                refs |= referenced_columns(self, self.cell_formulas[a1])
            if has_formula:
                formula_nodes.append(column.name)
                edges[column.name] = {ref for ref in refs if self.column(ref)}
        return edges, formula_nodes

    def _find_cycles(
        self, edges: dict[str, set[str]], formula_nodes: list[str]
    ) -> tuple[dict[str, list[str]], list[str], list[str]]:
        """Detect formula cycles and return ``(cycles, order, dependents_of_cycle)``."""
        nodes = set(formula_nodes)
        state: dict[str, int] = dict.fromkeys(formula_nodes, 0)
        order: list[str] = []
        cycles: dict[str, list[str]] = {}
        stack: list[str] = []

        def visit(node: str) -> None:
            state[node] = 1
            stack.append(node)
            for dep in sorted(edges.get(node, set())):
                if dep not in nodes:
                    continue
                if state.get(dep, 0) == 1:
                    start = stack.index(dep)
                    cycle = [*stack[start:], dep]
                    for i, item in enumerate(cycle[:-1]):
                        rotated = cycle[i:-1] + cycle[:i] + [cycle[i]]
                        cycles.setdefault(item, rotated)
                elif state.get(dep, 0) == 0:
                    visit(dep)
            stack.pop()
            state[node] = 2
            order.append(node)

        for node in formula_nodes:
            if state.get(node, 0) == 0:
                visit(node)

        # Nodes that (transitively) depend on a cycle must not be re-evaluated
        # with stale intermediate values.
        cycle_nodes = set(cycles)
        reverse: dict[str, set[str]] = {node: set() for node in nodes}
        for node, deps in edges.items():
            for dep in deps:
                if dep in nodes:
                    reverse.setdefault(dep, set()).add(node)
        dependents: set[str] = set()
        frontier = list(cycle_nodes)
        while frontier:
            current = frontier.pop()
            for parent in reverse.get(current, set()):
                if parent not in cycle_nodes and parent not in dependents:
                    dependents.add(parent)
                    frontier.append(parent)
        return cycles, order, sorted(dependents)

    def formula_cycles_map(self) -> dict[str, list[str]]:
        edges, nodes = self._formula_graph()
        cycles, _order, _dependents = self._find_cycles(edges, nodes)
        return cycles

    def recalculate_formulas(self, only: Sequence[str] | None = None) -> list[str]:
        """Recalculate auto formula columns in dependency order.

        Cycles and formula errors never raise: affected columns keep their last
        valid data, ``formula_errors``/``formula_cycles`` describe the problem,
        and ``formula_ms`` reports the elapsed time.
        """
        started = time.perf_counter()
        edges, formula_nodes = self._formula_graph()
        if not formula_nodes:
            self.formula_errors = {}
            self.formula_cycles = {}
            self.formula_ms = (time.perf_counter() - started) * 1000.0
            return []
        cycles, order, blocked = self._find_cycles(edges, formula_nodes)
        self.formula_cycles = {name: list(path) for name, path in cycles.items()}
        self.formula_errors = {}
        for name, path in cycles.items():
            self.formula_errors[name] = (
                f"Cycle detected — {' ← '.join(path)}. "
                "This formula depends on its own result."
            )
        for name in blocked:
            self.formula_errors[name] = (
                "Formula depends on an unresolved cycle; last valid values kept."
            )

        selected: set[str] | None = None
        if only is not None:
            selected = {str(name) for name in only}
            # Include transitive dependents of the requested columns.
            changed = True
            while changed:
                changed = False
                for node, deps in edges.items():
                    if node in selected:
                        continue
                    if deps & selected:
                        selected.add(node)
                        changed = True

        changed_columns: list[str] = []
        cell_cols = self._cell_formula_columns()
        for name in order:
            column = self.column(name)
            if column is None:
                continue
            if selected is not None and name not in selected:
                continue
            if name in cycles or name in blocked:
                continue
            did_change = False
            if column.formula and column.formula_auto:
                n = self.num_rows
                if n == 0:
                    continue
                try:
                    values, _ms = evaluate_timed(
                        self,
                        column.formula,
                        n,
                        anchor_row=int(column.formula_anchor_row or 1),
                        missing_policy=column.missing_policy,
                    )
                except FormulaError as exc:
                    self.formula_errors[name] = str(exc)
                else:
                    old = column.float_data()
                    column.data = values
                    column.formula_last_valid = column.formula
                    self.formula_errors.pop(name, None)
                    if not _arrays_equal(old, values):
                        did_change = True
            # Explicit cell formulas on this column (spreadsheet overrides).
            for a1, row, _col_idx in cell_cols.get(name, []):
                expression = self.cell_formulas.get(a1, "")
                if not expression:
                    continue
                if column.formula and column.formula_auto and column.formula_anchor_row:
                    # A column-level auto formula already broadcast every row.
                    # Keep an explicit cell formula only when it targets one cell
                    # of an otherwise manual column.
                    break
                if row < 0 or row >= len(column):
                    continue
                try:
                    value = evaluate_cell_formula(self, expression, row)
                except FormulaError as exc:
                    self.formula_errors[name] = str(exc)
                else:
                    old_val = float(column.float_data()[row])
                    if not _values_equal(old_val, value):
                        column.set(row, value)
                        did_change = True
            if did_change:
                changed_columns.append(name)
        self.formula_ms = (time.perf_counter() - started) * 1000.0
        return changed_columns

    def set_column_formula(
        self,
        column: Column,
        expression: str,
        *,
        anchor_row: int | None = None,
        auto_recalculate: bool | None = None,
        missing_policy: str | None = None,
    ) -> dict[str, Any]:
        """Assign a column formula and auto-recalculate with cycle detection.

        On a cycle or evaluator error the current data is preserved (last valid
        values) while the formula/error state records the problem.
        """
        started = time.perf_counter()
        text = str(expression or "").strip()
        if not text:
            raise FormulaError("formula must not be empty")
        if not text.startswith("="):
            text = "=" + text
        column.formula = text
        if anchor_row is not None:
            column.formula_anchor_row = max(1, int(anchor_row))
        if auto_recalculate is not None:
            column.formula_auto = bool(auto_recalculate)
        if missing_policy is not None:
            column.missing_policy = (
                "zero" if str(missing_policy).lower() == "zero" else "propagate"
            )
        edges, formula_nodes = self._formula_graph()
        cycles, _order, blocked = self._find_cycles(edges, formula_nodes)
        if column.name in cycles:
            path = cycles[column.name]
            for name, cycle in cycles.items():
                self.formula_cycles[name] = list(cycle)
                self.formula_errors[name] = (
                    f"Cycle detected — {' ← '.join(cycle)}. "
                    "This formula depends on its own result."
                )
            for name in blocked:
                self.formula_errors.setdefault(
                    name, "Formula depends on an unresolved cycle."
                )
            self.formula_ms = (time.perf_counter() - started) * 1000.0
            return {
                "values": column.float_data(),
                "error": self.formula_errors[column.name],
                "cycle": list(path),
                "ms": self.formula_ms,
                "state": "cycle",
            }
        n = self.num_rows
        if n == 0:
            self.formula_ms = (time.perf_counter() - started) * 1000.0
            return {
                "values": column.float_data(),
                "error": "",
                "cycle": [],
                "ms": self.formula_ms,
                "state": "valid",
            }
        try:
            values, _ms = evaluate_timed(
                self,
                text,
                n,
                anchor_row=int(column.formula_anchor_row or 1),
                missing_policy=column.missing_policy,
            )
        except FormulaError as exc:
            self.formula_errors[column.name] = str(exc)
            self.formula_cycles.pop(column.name, None)
            self.formula_ms = (time.perf_counter() - started) * 1000.0
            return {
                "values": column.float_data(),
                "error": str(exc),
                "cycle": [],
                "ms": self.formula_ms,
                "state": "error",
            }
        column.data = values
        column.formula_last_valid = text
        self.formula_errors.pop(column.name, None)
        self.formula_cycles.pop(column.name, None)
        if column.formula_auto:
            self.recalculate_formulas()
        else:
            self.formula_ms = (time.perf_counter() - started) * 1000.0
        error = self.formula_errors.get(column.name, "")
        cycle = self.formula_cycles.get(column.name, [])
        state = "cycle" if cycle else ("error" if error else "valid")
        return {
            "values": column.float_data(),
            "error": error,
            "cycle": list(cycle),
            "ms": self.formula_ms,
            "state": state,
        }

    def revert_column_formula(self, column: Column) -> bool:
        """Restore the last valid expression of a failed column formula."""
        last = str(getattr(column, "formula_last_valid", "") or "").strip()
        if not last:
            return False
        self.set_column_formula(
            column,
            last,
            anchor_row=column.formula_anchor_row,
            auto_recalculate=column.formula_auto,
            missing_policy=column.missing_policy,
        )
        return True

    # -- shape ---------------------------------------------------------------
    @property
    def num_columns(self) -> int:
        return len(self.columns)

    @property
    def num_rows(self) -> int:
        rows = max((len(c) for c in self.columns), default=0)
        if self.matrix is not None:
            rows = max(rows, self.matrix.rows)
        return rows

    def __len__(self) -> int:
        return self.num_rows

    def __iter__(self) -> Iterator[Column]:
        return iter(self.columns)

    # -- serialization -------------------------------------------------------
    def to_dict(self, *, include_data: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "columns": [c.to_dict(include_data=include_data) for c in self.columns],
        }
        if self.kind != "table":
            payload["kind"] = self.kind
        if self.matrix is not None and include_data:
            payload["matrix"] = self.matrix.to_dict()
        if self.row_ids:
            payload["row_ids"] = [int(v) for v in self.row_ids]
        if self.cell_formulas:
            payload["cell_formulas"] = dict(self.cell_formulas)
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Worksheet:
        sheet = cls(payload.get("name", "Sheet1"))
        for col_payload in payload.get("columns", []):
            sheet.insert_column(Column.from_dict(col_payload))
        raw_formulas = payload.get("cell_formulas", {})
        if isinstance(raw_formulas, dict):
            sheet.cell_formulas = {str(k): str(v) for k, v in raw_formulas.items()}
        raw_matrix = payload.get("matrix")
        if isinstance(raw_matrix, dict):
            sheet.matrix = MatrixData.from_dict(raw_matrix)
            sheet.kind = "matrix"
        kind = str(payload.get("kind", "") or "")
        if kind:
            sheet.kind = kind
        raw_ids = payload.get("row_ids")
        if isinstance(raw_ids, list) and raw_ids:
            sheet.row_ids = [int(v) for v in raw_ids]
        return sheet

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        matrix = " matrix" if self.matrix is not None else ""
        return (
            f"Worksheet(name={self.name!r}, cols={self.num_columns}, "
            f"rows={self.num_rows}{matrix})"
        )


def _arrays_equal(a: Any, b: Any) -> bool:
    try:
        return bool(
            np.array_equal(
                np.asarray(a, dtype=float),
                np.asarray(b, dtype=float),
                equal_nan=True,
            )
        )
    except (TypeError, ValueError):
        return False


def _values_equal(a: float, b: float) -> bool:
    if np.isnan(a) and np.isnan(b):
        return True
    return bool(a == b)


__all__ = ["DEFAULT_ROWS", "Worksheet"]
