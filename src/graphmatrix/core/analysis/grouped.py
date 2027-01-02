"""Grouped statistical plots: box/violin summaries and significance brackets."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from ..plot_themes import COLORBLIND_PALETTE


def _palette(name: str) -> tuple[str, ...]:
    key = str(name or "").strip().lower()
    if key in ("colorblind-8", "colorblind", "colorblind-safe", ""):
        return tuple(COLORBLIND_PALETTE)
    if key in ("default", "tab10", "palette"):
        return (
            "#1f77b4",
            "#d62728",
            "#2ca02c",
            "#9467bd",
            "#ff7f0e",
            "#17becf",
            "#8c564b",
            "#e377c2",
        )
    return tuple(COLORBLIND_PALETTE)


def _as_text_array(values: Any, n: int) -> list[str]:
    arr = np.asarray(values, dtype=object).reshape(-1)
    out: list[str] = []
    for index in range(n):
        if index >= arr.size:
            out.append("")
            continue
        value = arr[index]
        if value is None or (
            isinstance(value, (float, np.floating)) and not math.isfinite(float(value))
        ):
            out.append("")
        elif isinstance(value, (np.datetime64,)):
            out.append(str(value))
        else:
            out.append(str(value))
    return out


def _fmt_label(p_value: float, alpha: float) -> str:
    if not math.isfinite(p_value):
        return "ns"
    if p_value < alpha:
        if p_value < 0.001:
            return "p < 0.001"
        return f"p = {p_value:.3f}"
    return "ns"


def welch_ttest_holm(
    samples: dict[str, Sequence[float]], *, alpha: float = 0.05
) -> list[dict[str, Any]]:
    """Pairwise Welch t-tests with Holm step-down corrected p-values.

    Samples are cleaned to finite values.  Pairs with fewer than two points in
    either sample yield ``nan`` statistics/p-values (labelled ``"ns"``).
    """
    from scipy import stats

    keys = list(samples)
    cleaned = {}
    for key in keys:
        arr = np.asarray(samples[key], dtype=float).reshape(-1)
        cleaned[key] = arr[np.isfinite(arr)]
    pairs = list(itertools.combinations(keys, 2))
    raw: list[dict[str, Any]] = []
    for a, b in pairs:
        da, db = cleaned[a], cleaned[b]
        if da.size < 2 or db.size < 2:
            stat, p_value = float("nan"), float("nan")
        else:
            with np.errstate(invalid="ignore", divide="ignore"):
                result = stats.ttest_ind(da, db, equal_var=False)
            stat = float(result.statistic)
            p_value = float(result.pvalue)
            if not math.isfinite(p_value):
                p_value = float("nan")
        raw.append(
            {
                "a": a,
                "b": b,
                "statistic": stat,
                "p_value": p_value,
                "p_adjusted": p_value,
            }
        )

    m = len(raw)
    valid = [item for item in raw if math.isfinite(item["p_value"])]
    ordered = sorted(valid, key=lambda item: item["p_value"])
    previous = 0.0
    for rank, item in enumerate(ordered):
        adjusted = min(1.0, item["p_value"] * (m - rank))
        adjusted = max(previous, adjusted)
        item["p_adjusted"] = float(adjusted)
        previous = adjusted
    for item in raw:
        item["p_adjusted"] = float(item["p_adjusted"])
        item["label"] = _fmt_label(item["p_adjusted"], alpha)
    return raw


def _box_summary(values: np.ndarray, whisker: float) -> dict[str, Any]:
    if values.size == 0:
        return {
            "n": 0,
            "mean": float("nan"),
            "median": float("nan"),
            "q1": float("nan"),
            "q3": float("nan"),
            "whisker_low": float("nan"),
            "whisker_high": float("nan"),
            "outliers": [],
        }
    q1, median, q3 = np.percentile(values, [25, 50, 75])
    iqr = float(q3 - q1)
    low_fence = float(q1 - whisker * iqr)
    high_fence = float(q3 + whisker * iqr)
    inside_low = values[values >= low_fence]
    inside_high = values[values <= high_fence]
    whisker_low = (
        float(np.min(inside_low)) if inside_low.size else float(np.min(values))
    )
    whisker_high = (
        float(np.max(inside_high)) if inside_high.size else float(np.max(values))
    )
    outliers = values[(values < low_fence) | (values > high_fence)]
    return {
        "n": int(values.size),
        "mean": float(np.mean(values)),
        "median": float(median),
        "q1": float(q1),
        "q3": float(q3),
        "whisker_low": whisker_low,
        "whisker_high": whisker_high,
        "outliers": [float(v) for v in outliers.tolist()],
    }


def grouped_box_data(
    x: Sequence[Any],
    y: Sequence[float],
    group: Sequence[Any] | None = None,
    *,
    whisker: float = 1.5,
    test: str = "welch_holm",
    missing_groups: str = "omit_report",
    palette: str = "colorblind-8",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Build the grouped box/violin payload consumed by UI and exporters."""
    y_arr = np.asarray(y, dtype=float).reshape(-1)
    n = y_arr.size
    x_arr = np.asarray(x, dtype=object).reshape(-1)
    if x_arr.size < n:
        x_arr = np.concatenate([x_arr, np.array([""] * (n - x_arr.size), dtype=object)])
    category_labels = _as_text_array(x_arr[:n], n)

    if group is None:
        group_labels = ["All"] * n
        series_names = ["All"]
    else:
        group_labels = _as_text_array(group, n)
        series_names = []
        for label in group_labels:
            value = label if label != "" else "Missing"
            if value not in series_names:
                series_names.append(value)

    policy = str(missing_groups or "omit_report").strip().lower()
    omitted = 0
    rows: list[tuple[int, str, str, float]] = []
    categories: list[str] = []
    seen_categories: set[str] = set()
    for index in range(n):
        label = category_labels[index]
        grp = group_labels[index]
        value = float(y_arr[index])
        is_missing_group = group is not None and grp == ""
        if is_missing_group and policy.startswith("omit"):
            omitted += 1
            continue
        if not math.isfinite(value):
            continue
        if label == "" and category_labels.count("") == n:
            label = "All"
        if label not in seen_categories:
            seen_categories.add(label)
            categories.append(label)
        if group is not None and grp == "":
            grp = "Missing"
        rows.append((len(categories) - 1, label, grp, value))

    # Rebuild categories in first-seen order after filtering.
    categories = []
    seen_categories = set()
    for _ci, label, _grp, _value in rows:
        if label not in seen_categories:
            seen_categories.add(label)
            categories.append(label)
    if group is None:
        series_names = ["All"]
    else:
        series_names = []
        for _ci, _label, grp, _value in rows:
            if grp not in series_names:
                series_names.append(grp)
        if not series_names and not omitted:
            series_names = ["All"]

    colors = _palette(palette)
    n_series = max(1, len(series_names))
    dodge_width = 0.28 if n_series > 1 else 0.0
    series_payload: list[dict[str, Any]] = []
    flat_table: list[dict[str, Any]] = []
    per_category_values: dict[str, list[float]] = {cat: [] for cat in categories}

    for s_index, s_name in enumerate(series_names):
        color = colors[s_index % len(colors)]
        groups_payload: list[dict[str, Any]] = []
        offset = (s_index - (n_series - 1) / 2.0) * dodge_width if n_series > 1 else 0.0
        for c_index, cat in enumerate(categories):
            values = np.asarray(
                [
                    value
                    for _ci, label, grp, value in rows
                    if label == cat and grp == s_name
                ],
                dtype=float,
            )
            summary = _box_summary(values, max(0.0, float(whisker)))
            points = [
                [float(c_index) + offset, float(value)] for value in values.tolist()
            ]
            groups_payload.append(
                {
                    "category": cat,
                    "n": summary["n"],
                    "mean": summary["mean"],
                    "median": summary["median"],
                    "q1": summary["q1"],
                    "q3": summary["q3"],
                    "whisker_low": summary["whisker_low"],
                    "whisker_high": summary["whisker_high"],
                    "outliers": summary["outliers"],
                    "points": points,
                    "color": color,
                }
            )
            per_category_values[cat].extend(values.tolist())
            flat_table.append(
                {
                    "category": cat,
                    "series": s_name,
                    "color": color,
                    **{
                        key: summary[key]
                        for key in (
                            "n",
                            "mean",
                            "median",
                            "q1",
                            "q3",
                            "whisker_low",
                            "whisker_high",
                        )
                    },
                }
            )
        series_payload.append(
            {
                "name": s_name,
                "color": color,
                "groups": groups_payload,
            }
        )

    brackets: list[dict[str, Any]] = []
    test_name = str(test or "welch_holm").strip().lower()
    if (
        len(categories) >= 2
        and test_name not in ("", "none", "off", "false")
        and categories
    ):
        samples = {cat: per_category_values.get(cat, []) for cat in categories}
        tests = welch_ttest_holm(samples, alpha=alpha)
        all_values = [
            value for _ci, _label, _grp, value in rows if math.isfinite(value)
        ]
        max_y = max(all_values) if all_values else 0.0
        min_y = min(all_values) if all_values else 0.0
        span = max_y - min_y
        step = span * 0.09 if span > 0 else 1.0
        stack_index = 0
        for item in tests:
            if item["label"] == "ns" or not math.isfinite(item["p_adjusted"]):
                continue
            if item["p_adjusted"] >= alpha:
                continue
            a = categories.index(item["a"])
            b = categories.index(item["b"])
            if a > b:
                a, b = b, a
            stack_index += 1
            brackets.append(
                {
                    "a": int(a),
                    "b": int(b),
                    "label": item["label"],
                    "y": float(max_y + step * stack_index),
                }
            )

    for item in series_payload:
        item["brackets"] = [dict(bracket) for bracket in brackets]
    return {
        "categories": categories,
        "series": series_payload,
        "brackets": brackets,
        "missing_omitted": int(omitted),
        "test": str(test or "welch_holm"),
    }


def grouped_statistics(
    x: Sequence[Any],
    y: Sequence[float],
    group: Sequence[Any] | None = None,
    *,
    whisker: float = 1.5,
    palette: str = "colorblind-8",
    missing_groups: str = "omit_report",
) -> list[dict[str, Any]]:
    """A flat per-(series, category) summary table for reports/recipes."""
    payload = grouped_box_data(
        x,
        y,
        group,
        whisker=whisker,
        test="none",
        missing_groups=missing_groups,
        palette=palette,
    )
    rows: list[dict[str, Any]] = []
    for series in payload["series"]:
        for item in series["groups"]:
            rows.append(
                {
                    "category": item["category"],
                    "series": series["name"],
                    "color": item["color"],
                    "n": item["n"],
                    "mean": item["mean"],
                    "median": item["median"],
                    "q1": item["q1"],
                    "q3": item["q3"],
                    "whisker_low": item["whisker_low"],
                    "whisker_high": item["whisker_high"],
                    "outliers": len(item["outliers"]),
                }
            )
    return rows


__all__ = ["grouped_box_data", "grouped_statistics", "welch_ttest_holm"]
