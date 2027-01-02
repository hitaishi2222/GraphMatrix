"""Safe column-formula evaluation.

Formulas reference other columns by name plus a small set of numpy functions,
e.g. ``Y1 * 2``, ``sin(X1)``, ``log(Y1) + 3``. No arbitrary code execution:
the expression is parsed and every name is checked against an allow-list.

Spreadsheet-style cell references (``A12``, ``$A$12``) are supported. When a
formula is anchored at a row (``anchor_row`` is 1-based), relative row
references broadcast over the column: for output row ``r``,
``A12`` with ``anchor_row=12`` reads column A on row ``r``. A ``$`` before the
row number pins the reference to that absolute row.
"""

from __future__ import annotations

import ast
import math
import re
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:  # pragma: no cover
    from .worksheet import Worksheet

_FUNCTIONS = {
    name: getattr(np, name)
    for name in (
        "sin",
        "cos",
        "tan",
        "arcsin",
        "arccos",
        "arctan",
        "arctan2",
        "sinh",
        "cosh",
        "tanh",
        "exp",
        "log",
        "log10",
        "log2",
        "sqrt",
        "abs",
        "sign",
        "floor",
        "ceil",
        "round",
        "where",
        "minimum",
        "maximum",
        "clip",
        "power",
    )
    if hasattr(np, name)
}
_FUNCTIONS.update({"pi": math.pi, "e": math.e, "nan": np.nan})

_ALLOWED_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.Mod,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.FloorDiv,
    ast.Compare,
    ast.IfExp,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.Tuple,
    ast.List,
    ast.Subscript,
    ast.Slice,
)

_CELL_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(\$?)([A-Za-z]{1,3})(\$?)([0-9]+)\b")


def formula_functions() -> tuple[str, ...]:
    """Names available to restricted column formulas."""
    return tuple(sorted(_FUNCTIONS))


class FormulaError(ValueError):
    pass


class FormulaCycleError(FormulaError):
    """Raised when a formula depends on its own result."""

    def __init__(self, message: str, cycle: list[str] | None = None) -> None:
        super().__init__(message)
        self.cycle = list(cycle or [])


def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


#: Public alias used by the bridge/UI.
column_letter = _column_letter


def _letters_to_index(letters: str) -> int:
    index = 0
    for ch in letters.upper():
        index = index * 26 + (ord(ch) - 64)
    return index - 1


def _check(node: ast.AST) -> None:
    if not isinstance(node, _ALLOWED_NODES):
        raise FormulaError(f"disallowed syntax: {type(node).__name__}")
    for child in ast.iter_child_nodes(node):
        _check(child)


def _alias_maps(sheet: Worksheet | None) -> tuple[dict[str, str], set[str]]:
    """Return ``(aliases, cell_skip)`` for a sheet's columns.

    ``aliases`` maps every usable reference token (column name, ``C1`` and
    spreadsheet letter) to the canonical column name. ``cell_skip`` maps
    tokens that look like cell refs but are actually column aliases.
    """
    aliases: dict[str, str] = {}
    if sheet is None:
        return aliases, set()
    for index, column in enumerate(sheet.columns):
        aliases[column.name] = column.name
        aliases[f"C{index + 1}"] = column.name
        aliases[_column_letter(index)] = column.name
    skip = {token.upper() for token in aliases}
    return aliases, skip


def _preprocess(
    sheet: Worksheet | None, expression: str
) -> tuple[str, dict[str, tuple[int, int, bool, bool]]]:
    """Replace cell-reference tokens with safe identifiers.

    Returns ``(python_expression, refs)`` where ``refs`` maps a synthetic
    identifier to ``(col_index, row_index_0based, abs_row, abs_col)``.
    """
    aliases, skip = _alias_maps(sheet)
    refs: dict[str, tuple[int, int, bool, bool]] = {}

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        abs_col_marker, letters, abs_row_marker, digits = match.groups()
        if token in aliases or token.upper() in skip:
            return token
        if token.lower() in _FUNCTIONS or token.lower() in ("pi", "e", "nan"):
            return token
        col_idx = _letters_to_index(letters)
        row_idx = max(0, int(digits) - 1)
        abs_row = bool(abs_row_marker)
        abs_col = bool(abs_col_marker)
        name = f"__cell_{col_idx}_{row_idx}_{int(abs_row)}_{int(abs_col)}"
        refs[name] = (col_idx, row_idx, abs_row, abs_col)
        return name

    rewritten = _CELL_TOKEN_RE.sub(replace, expression)
    return rewritten, refs


def _numeric_values(column: Any) -> np.ndarray:
    """Numeric column values as float64; text/label columns become NaN."""
    try:
        return column.float_data()
    except (TypeError, ValueError):
        return np.full(len(column), np.nan, dtype=float)


def _normalize_expression(expression: str) -> str:
    expression = expression.strip()
    if expression.startswith("="):
        expression = expression[1:]
    # Spreadsheet-style caret power (`X^2`) alongside Python `**`.
    return expression.replace("^", "**")


def referenced_columns(sheet: Worksheet | None, expression: str) -> set[str]:
    """Column names referenced by ``expression`` (names, aliases, cell refs).

    Unknown identifiers are ignored so cycle detection sees only real columns.
    """
    if sheet is None or not str(expression).strip():
        return set()
    prepared = _normalize_expression(expression)
    rewritten, refs = _preprocess(sheet, prepared)
    aliases, _skip = _alias_maps(sheet)
    try:
        tree = ast.parse(rewritten, mode="eval")
    except SyntaxError:
        return set()
    referenced: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            name = node.id
            if name in refs:
                col_idx = refs[name][0]
                if 0 <= col_idx < len(sheet.columns):
                    referenced.add(sheet.columns[col_idx].name)
            elif name in aliases:
                referenced.add(aliases[name])
    return referenced


#: Alias kept for callers that prefer the longer name.
formula_dependencies = referenced_columns


def rewrite_formula_references(expression: str, old: str, new: str) -> str:
    """Rename column-name references from ``old`` to ``new`` in a formula."""
    if not expression or old == new:
        return expression
    if not old.isidentifier() or not new.isidentifier():
        return expression
    if old.lower() in _FUNCTIONS or old.lower() in ("pi", "e", "nan"):
        return expression
    pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(old)}(?![A-Za-z0-9_])")
    return pattern.sub(new, expression)


def formula_uses_cell_refs(expression: str) -> bool:
    """True when the expression contains spreadsheet cell references."""
    return bool(_CELL_TOKEN_RE.search(str(expression or "")))


def _apply_missing_policy(values: Any, policy: str) -> Any:
    if str(policy or "propagate").lower() != "zero":
        return values
    if isinstance(values, np.ndarray):
        out = np.asarray(values, dtype=float)
        return np.where(np.isfinite(out), out, 0.0)
    try:
        value = float(values)
    except (TypeError, ValueError):
        return values
    return value if math.isfinite(value) else 0.0


def evaluate_column_formula(
    sheet: Worksheet | None,
    expression: str,
    n: int,
    *,
    variables: Mapping[str, Any] | None = None,
    anchor_row: int | None = None,
    missing_policy: str = "propagate",
) -> np.ndarray:
    """Evaluate ``expression`` against ``sheet``'s columns, returning n values.

    ``variables`` adds names of its own (e.g. ``{"x": array}`` for
    :func:`generate_values`); they win over a column of the same name.

    ``anchor_row`` is the 1-based row the formula was entered at. When set,
    relative cell references broadcast over the column (``A12`` at
    ``anchor_row=12`` reads row ``r`` for output row ``r``); a ``$`` before the
    row number keeps that row absolute. ``missing_policy="zero"`` replaces
    non-finite inputs/results with 0; the default propagates NaN.
    """
    prepared = _normalize_expression(expression)
    rewritten, refs = _preprocess(sheet, prepared)
    try:
        tree = ast.parse(rewritten, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"invalid formula: {exc.msg}") from exc
    _check(tree)

    env: dict[str, object] = dict(_FUNCTIONS)
    if sheet is not None:
        # Positional aliases first so explicit column names win on conflict.
        for index, column in enumerate(sheet.columns):
            data = _numeric_values(column)
            env[f"C{index + 1}"] = data  # positional alias
            env[_column_letter(index)] = data  # spreadsheet column letter
        for column in sheet.columns:
            env[column.name] = _numeric_values(column)
    for key, value in (variables or {}).items():
        env[key] = value

    for name, (col_idx, row_idx, abs_row, _abs_col) in refs.items():
        arr: np.ndarray | None = None
        if sheet is not None and 0 <= col_idx < len(sheet.columns):
            arr = _numeric_values(sheet.columns[col_idx])
        if anchor_row is not None and not abs_row:
            offset = row_idx - (int(anchor_row) - 1)
            target = np.arange(n) + offset
            if arr is None:
                values = np.full(n, np.nan)
            else:
                values = np.full(n, np.nan)
                valid = (target >= 0) & (target < arr.size)
                values[valid] = arr[target[valid]]
            env[name] = values
        else:
            scalar = float("nan")
            if arr is not None and 0 <= row_idx < arr.size:
                scalar = float(arr[row_idx])
            env[name] = scalar
    env["n"] = n

    if str(missing_policy or "propagate").lower() == "zero":
        for key, value in list(env.items()):
            if (
                isinstance(value, np.ndarray)
                or key == "__cell"
                or key not in ("__builtins__",)
            ):
                env[key] = _apply_missing_policy(value, "zero")

    for name_node in {n_ for n_ in ast.walk(tree) if isinstance(n_, ast.Name)}:
        if name_node.id not in env:
            raise FormulaError(f"unknown name: {name_node.id}")

    try:
        result = eval(  # noqa: S307 - sandboxed AST + allow-listed env
            compile(tree, "<formula>", "eval"),
            {"__builtins__": {}},
            env,
        )
    except FormulaError:
        raise
    except Exception as exc:
        raise FormulaError(f"formula evaluation failed: {exc}") from exc
    try:
        array = np.asarray(result, dtype=float)
    except (TypeError, ValueError) as exc:
        raise FormulaError(f"formula result is not numeric: {exc}") from exc
    if array.ndim == 0:
        array = np.full(n, float(array))
    array = array.reshape(-1)
    if array.size != n:
        raise FormulaError(f"formula returned {array.size} values for {n} rows")
    if str(missing_policy or "propagate").lower() == "zero":
        array = np.where(np.isfinite(array), array, 0.0)
    return array


def evaluate_cell_formula(
    sheet: Worksheet,
    expression: str,
    row: int,
) -> float:
    """Evaluate a spreadsheet formula for one cell on ``row`` (0-based).

    Bare column names/letters refer to that row's values; explicit references
    such as ``A5`` refer to that exact cell.
    """
    variables: dict[str, Any] = {}
    for index, column in enumerate(sheet.columns):
        arr = _numeric_values(column)
        value = float(arr[row]) if 0 <= row < arr.size else float("nan")
        variables[f"C{index + 1}"] = value
        variables[_column_letter(index)] = value
    for column in sheet.columns:
        arr = _numeric_values(column)
        variables[column.name] = (
            float(arr[row]) if 0 <= row < arr.size else float("nan")
        )
    values = evaluate_column_formula(sheet, expression, 1, variables=variables)
    return float(values[0])


def generate_values(
    start: float,
    stop: float,
    step: float = 1.0,
    expression: str = "x",
    sheet: Worksheet | None = None,
) -> np.ndarray:
    """Values of ``expression`` over ``start..stop`` by ``step``, stop *included*.

    The stepped range is the variable ``x``, so the default ``expression="x"``
    fills a column with the range itself (0, 1, …, 10 for
    ``start=0, stop=10, step=1``) and ``x**2`` or ``sin(x)`` fill it with the
    transformed range. Formulas may also use other columns of ``sheet``. Raises
    :class:`FormulaError` for a zero step, a range that never reaches ``stop``
    from ``start``, or an expression whose result does not match the row count.
    """
    start, stop, step = float(start), float(stop), float(step)
    if step == 0:
        raise FormulaError("step must not be zero")
    # Stop is included: one row per step plus both ends. The tolerance keeps
    # 0..1 by 0.1 from dropping the last row to floating-point error.
    span = (stop - start) / step
    count = math.floor(span + abs(span) * 1e-12 + 1e-9) + 1
    if count <= 0:
        raise FormulaError(
            f"range({start:g}, {stop:g}, {step:g}) is empty: step moves away from stop"
        )
    x = start + step * np.arange(count, dtype=float)
    values = evaluate_column_formula(
        sheet, expression.strip() or "x", x.size, variables={"x": x}
    )
    if values.size != x.size:
        raise FormulaError(
            f"expression returned {values.size} values for {x.size} rows"
        )
    return values


def evaluate_timed(
    sheet: Worksheet | None,
    expression: str,
    n: int,
    *,
    anchor_row: int | None = None,
    missing_policy: str = "propagate",
) -> tuple[np.ndarray, float]:
    """Evaluate a column formula and return ``(values, milliseconds)``."""
    started = time.perf_counter()
    values = evaluate_column_formula(
        sheet,
        expression,
        n,
        anchor_row=anchor_row,
        missing_policy=missing_policy,
    )
    return values, (time.perf_counter() - started) * 1000.0


__all__ = [
    "FormulaCycleError",
    "FormulaError",
    "column_letter",
    "evaluate_cell_formula",
    "evaluate_column_formula",
    "evaluate_timed",
    "formula_dependencies",
    "formula_functions",
    "formula_uses_cell_refs",
    "generate_values",
    "referenced_columns",
    "rewrite_formula_references",
]
