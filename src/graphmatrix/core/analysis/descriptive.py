"""Descriptive statistics."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy import stats

from .result import AnalysisResult


def _quantile_levels(quantiles: int | Sequence[float] | None) -> list[float]:
    """Turn a quantile count or list into percentile levels in ``(0, 100)``.

    An integer ``k`` selects the ``k``-quantiles (``k == 4`` gives the
    quartiles 25/50/75). A sequence may contain percentiles (e.g. ``[10, 90]``)
    or fractions in ``(0, 1)`` (e.g. ``[0.1, 0.9]``).
    """
    if quantiles is None:
        return []
    if isinstance(quantiles, str):
        text = quantiles.strip()
        if not text:
            return []
        try:
            quantiles = int(float(text))
        except ValueError:
            parts = [part for part in text.replace(";", ",").split(",") if part.strip()]
            try:
                quantiles = [float(part) for part in parts]
            except ValueError:
                return []
    if isinstance(quantiles, (int, float)) and not isinstance(quantiles, bool):
        count = int(quantiles)
        if count < 2:
            return []
        return [100.0 * idx / count for idx in range(1, count)]
    levels: list[float] = []
    try:
        for value in quantiles:  # type: ignore[union-attr]
            level = float(value)
            if not np.isfinite(level):
                continue
            if 0.0 < level <= 1.0:
                level *= 100.0
            if 0.0 < level < 100.0:
                levels.append(level)
    except TypeError:
        return []
    return levels


def summarize(
    data: Sequence[float],
    name: str = "Data",
    *,
    cl: float = 0.95,
    quantiles: int | Sequence[float] | None = None,
) -> AnalysisResult:
    values = np.asarray(data, dtype=float)
    values = values[np.isfinite(values)]
    n = values.size
    result = AnalysisResult(
        kind="descriptive", title=f"Descriptive Statistics — {name}"
    )
    if n == 0:
        result.notes = "No finite data."
        return result

    mean = float(np.mean(values))
    std = float(np.std(values, ddof=1)) if n > 1 else 0.0
    sem = std / np.sqrt(n) if n > 1 else 0.0
    half = float(stats.t.ppf(0.5 + cl / 2, n - 1) * sem) if n > 1 else 0.0
    q1, q3 = np.percentile(values, [25, 75])

    result.summary = {
        "N": float(n),
        "Mean": mean,
        "Std Dev": std,
        "Variance": float(np.var(values, ddof=1)) if n > 1 else 0.0,
        "Std Error": float(sem),
        f"CI {cl:.0%} ±": half,
        "Min": float(np.min(values)),
        "Max": float(np.max(values)),
        "Range": float(np.max(values) - np.min(values)),
        "Median": float(np.median(values)),
        "Q1": float(q1),
        "Q3": float(q3),
        "IQR": float(q3 - q1),
        "Skewness": float(stats.skew(values, bias=False)) if n > 2 else 0.0,
        "Kurtosis": float(stats.kurtosis(values, bias=False)) if n > 3 else 0.0,
        "Sum": float(np.sum(values)),
    }
    levels = _quantile_levels(quantiles)
    if levels:
        percentiles = np.percentile(values, levels)
        for level, value in zip(levels, percentiles, strict=False):
            result.summary[f"P{level:g}"] = float(value)
        result.notes = "Quantiles: " + ", ".join(f"P{level:g}" for level in levels)
    return result


def batch_summary(
    project,
    *,
    sheets: Sequence[object] | None = None,
    max_rows: int | None = None,
) -> AnalysisResult:
    """One report row per numeric column across the selected sheets.

    The "many datasets at a glance" table: pairs with the batch pipelines, and
    is the M10 standings report — Sheet, Column, Type, N, Missing, Mean, SD,
    Min, Median, Max. ``sheets`` restricts the report to the supplied
    worksheets (default: every sheet in the project); ``max_rows`` limits how
    many leading rows of each column are summarised.
    """
    limit: int | None = None
    if max_rows is not None:
        try:
            parsed = int(max_rows)
        except (TypeError, ValueError):
            parsed = 0
        if parsed > 0:
            limit = parsed
    if sheets is None:
        selected = [sheet for book in project.workbooks for sheet in book.sheets]
    else:
        selected = []
        for item in sheets:
            if item is None:
                continue
            if isinstance(item, str):
                item = project.sheet(item)
                if item is None:
                    continue
            if hasattr(item, "columns"):
                selected.append(item)
    header = [
        "Sheet",
        "Column",
        "Type",
        "N",
        "Missing",
        "Mean",
        "Std Dev",
        "Min",
        "Median",
        "Max",
    ]
    rows = [header]
    for sheet in selected:
        for column in sheet.columns:
            if not column.is_numeric:
                continue
            values = column.float_data()
            if limit is not None:
                values = values[:limit]
            missing = int(np.sum(~np.isfinite(values)))
            values = values[np.isfinite(values)]
            name = f"{sheet.name}"
            col_name = column.name
            if values.size == 0:
                rows.append(
                    [
                        name,
                        col_name,
                        str(column.col_type),
                        "0",
                        str(missing),
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
                continue
            rows.append(
                [
                    name,
                    col_name,
                    str(column.col_type),
                    str(values.size),
                    str(missing),
                    f"{float(np.mean(values)):.6g}",
                    f"{float(np.std(values, ddof=1)) if values.size > 1 else 0:.6g}",
                    f"{float(np.min(values)):.6g}",
                    f"{float(np.median(values)):.6g}",
                    f"{float(np.max(values)):.6g}",
                ]
            )
    result = AnalysisResult(kind="batch-stats", title="Batch Statistics")
    result.tables["Columns"] = rows
    n_columns = max(len(rows) - 1, 0)
    result.summary = {
        "Sheets": float(len(selected)),
        "Columns": float(n_columns),
    }
    if limit is not None:
        result.summary["Max rows"] = float(limit)
    if n_columns == 0:
        result.notes = "No numeric columns in the project."
    return result


def summarize_columns(sheet, names: Sequence[str]) -> AnalysisResult:
    rows = [["Column", "N", "Mean", "Std Dev", "Min", "Max"]]
    for name in names:
        column = sheet.column(name)
        if column is None:
            continue
        values = column.float_data()
        values = values[np.isfinite(values)]
        if values.size == 0:
            rows.append([name, "0", "", "", "", ""])
            continue
        rows.append(
            [
                name,
                str(values.size),
                f"{np.mean(values):.6g}",
                f"{np.std(values, ddof=1) if values.size > 1 else 0:.6g}",
                f"{np.min(values):.6g}",
                f"{np.max(values):.6g}",
            ]
        )
    result = AnalysisResult(
        kind="descriptive", title="Descriptive Statistics — Columns"
    )
    result.tables["Summary"] = rows
    return result


__all__ = ["batch_summary", "summarize", "summarize_columns"]
