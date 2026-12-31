"""Safe column-formula evaluation.

Formulas reference other columns by name plus a small set of numpy functions,
e.g. ``Y1 * 2``, ``sin(X1)``, ``log(Y1) + 3``. No arbitrary code execution:
the expression is parsed and every name is checked against an allow-list.
"""

from __future__ import annotations

import ast
import math
import re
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
        "arctan2",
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


def formula_functions() -> tuple[str, ...]:
    """Names available to restricted column formulas."""
    return tuple(sorted(_FUNCTIONS))


class FormulaError(ValueError):
    pass


def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _check(node: ast.AST) -> None:
    if not isinstance(node, _ALLOWED_NODES):
        raise FormulaError(f"disallowed syntax: {type(node).__name__}")
    for child in ast.iter_child_nodes(node):
        _check(child)


def evaluate_column_formula(
    sheet: Worksheet | None,
    expression: str,
    n: int,
    *,
    variables: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """Evaluate ``expression`` against ``sheet``'s columns, returning n values.

    ``variables`` adds names of its own (e.g. ``{"x": array}`` for
    :func:`generate_values`); they win over a column of the same name.
    """
    expression = expression.strip()
    if expression.startswith("="):
        expression = expression[1:]
    # Spreadsheet-style caret power (`X^2`) alongside Python `**`.
    expression = expression.replace("^", "**")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"invalid formula: {exc.msg}") from exc
    _check(tree)

    env: dict[str, object] = dict(_FUNCTIONS)
    if sheet is not None:
        for index, column in enumerate(sheet.columns):
            data = column.float_data()
            env[column.name] = data
            env[f"C{index + 1}"] = data  # positional alias
            env[_column_letter(index)] = data  # spreadsheet column letter
        # Spreadsheet-style absolute cell references such as A5 / $B$12.
        for match in re.finditer(
            r"(?<![A-Za-z0-9_])(\$?[A-Za-z]{1,3}\$?[0-9]+)", expression
        ):
            token = match.group(1)
            clean = token.replace("$", "").upper()
            if clean in env:
                continue
            parts = re.match(r"([A-Z]+)([0-9]+)$", clean)
            if not parts:
                continue
            letters, digits = parts.groups()
            col_idx = 0
            for ch in letters:
                col_idx = col_idx * 26 + (ord(ch) - 64)
            col_idx -= 1
            row_idx = int(digits) - 1
            value = float("nan")
            if 0 <= col_idx < len(sheet.columns):
                arr = sheet.columns[col_idx].float_data()
                if 0 <= row_idx < arr.size:
                    value = float(arr[row_idx])
            env[token] = value
            env[clean] = value
    env.update(variables or {})
    env["n"] = n

    # Resolve cell-reference tokens that were not matched by the scan above
    # (for example when variables supplied them).
    for token in re.findall(r"\b[A-Za-z]{1,3}[0-9]+\b", expression):
        if token not in env and token.upper() in env:
            env[token] = env[token.upper()]

    for name in {n_ for n_ in ast.walk(tree) if isinstance(n_, ast.Name)}:
        if name.id not in env:
            raise FormulaError(f"unknown name: {name.id}")

    result = eval(compile(tree, "<formula>", "eval"), {"__builtins__": {}}, env)  # noqa: S307 - sandboxed
    array = np.asarray(result, dtype=float)
    if array.ndim == 0:
        array = np.full(n, float(array))
    array = array.reshape(-1)
    if array.size != n:
        raise FormulaError(f"formula returned {array.size} values for {n} rows")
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
        arr = column.float_data()
        value = float(arr[row]) if 0 <= row < arr.size else float("nan")
        variables[column.name] = value
        variables[f"C{index + 1}"] = value
        variables[_column_letter(index)] = value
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
