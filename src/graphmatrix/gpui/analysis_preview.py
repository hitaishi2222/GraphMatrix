"""Reusable dark preview charts for GPUI analysis results.

The module keeps every data-processing helper free of GPUI/Qt imports: curve
cleanup, table fallbacks, peak marker extraction, axis rounding and decimation
are plain Python so they can be unit-tested headlessly.  Only
:func:`build_analysis_preview` imports ``gpui_toolkit.scene2d`` lazily when a
``Scene2D`` is actually constructed.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .design import DARK, PAPER
from .geometry import Rect, clamp, format_tick, map_scale, nice_ticks

# Precision Instrument tokens: the preview sits on the dark analysis panel.
_BACKGROUND = DARK["bg.panel"]
_TEXT_PRIMARY = DARK["text.primary"]
_TEXT_SECONDARY = DARK["text.secondary"]
_GRID = DARK["border.subtle"]
_AXIS = DARK["border.strong"]

_SIGNAL = PAPER["data.signal"]
_FIT = PAPER["data.fit"]
_REFERENCE = PAPER["data.reference"]
_PEAK = PAPER["data.peak"]

_NODE_PREFIX = "analysis-preview"
_MAX_PREVIEW_POINTS = 320
_PEAK_LABEL_LIMIT = 12


@dataclass(frozen=True)
class _Series:
    name: str
    points: list[tuple[float, float]]
    role: str
    bars: bool = False


# ---------------------------------------------------------------------------
# Pure data helpers
# ---------------------------------------------------------------------------


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _sequence_values(values: Any) -> list[Any]:
    if values is None or isinstance(values, (str, bytes, bytearray)):
        return []
    try:
        return list(values)
    except TypeError:
        return []


def _clean_points(x_values: Any, y_values: Any) -> list[tuple[float, float]]:
    xs = _sequence_values(x_values)
    ys = _sequence_values(y_values)
    count = min(len(xs), len(ys))
    points: list[tuple[float, float]] = []
    for index in range(count):
        x = _finite_float(xs[index])
        y = _finite_float(ys[index])
        if x is None or y is None:
            continue
        points.append((x, y))
    return points


def _curve_value_points(value: Any) -> list[tuple[float, float]]:
    if value is None or isinstance(value, (str, bytes, bytearray)):
        return []
    try:
        count = len(value)
    except TypeError:
        return []
    if count != 2:
        return []
    try:
        x_values, y_values = value
    except (TypeError, ValueError):
        return []
    return _clean_points(x_values, y_values)


def _table_headers_and_rows(
    table: Any,
) -> tuple[list[str] | None, list[Any]]:
    if table is None or isinstance(table, (str, bytes, bytearray)):
        return None, []
    try:
        rows = list(table)
    except TypeError:
        return None, []
    if not rows:
        return None, []
    try:
        raw_headers = list(rows[0])
    except TypeError:
        return None, []
    headers = [str(cell).strip().lower() for cell in raw_headers]
    return headers, rows[1:]


def _is_center_header(header: str) -> bool:
    return "centre" in header or "center" in header


def _is_x_header(header: str) -> bool:
    if _is_center_header(header):
        return True
    if header == "x":
        return True
    return header.startswith(("x ", "x(", "x_", "x/", "x-", "x:"))


def _is_height_header(header: str) -> bool:
    return "height" in header


def _is_y_header(header: str) -> bool:
    if _is_height_header(header):
        return True
    if header == "y":
        return True
    if header.startswith(("y ", "y(", "y_", "y/", "y-", "y:")):
        return True
    return any(
        token in header
        for token in (
            "amplitude",
            "intensity",
            "signal",
            "response",
            "value",
            "count",
        )
    )


def _header_indices(headers: list[str]) -> tuple[int | None, int | None]:
    x_index = next(
        (index for index, header in enumerate(headers) if _is_center_header(header)),
        None,
    )
    if x_index is None:
        x_index = next(
            (index for index, header in enumerate(headers) if _is_x_header(header)),
            None,
        )
    y_index = next(
        (index for index, header in enumerate(headers) if _is_height_header(header)),
        None,
    )
    if y_index is None:
        y_index = next(
            (index for index, header in enumerate(headers) if _is_y_header(header)),
            None,
        )
    return x_index, y_index


def _rows_to_points(
    rows: list[Any], x_index: int, y_index: int
) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for row in rows:
        if isinstance(row, (str, bytes, bytearray)):
            continue
        try:
            cells = list(row)
        except TypeError:
            continue
        if x_index >= len(cells) or y_index >= len(cells):
            continue
        x = _finite_float(cells[x_index])
        y = _finite_float(cells[y_index])
        if x is None or y is None:
            continue
        points.append((x, y))
    return points


def _ordered_tables(result: Any) -> list[tuple[str, Any]]:
    tables = getattr(result, "tables", None)
    if not isinstance(tables, Mapping):
        return []
    items = [(str(name or ""), table) for name, table in tables.items()]
    items.sort(key=lambda item: 0 if "peak" in item[0].lower() else 1)
    return items


def _table_peak_data(result: Any) -> tuple[str | None, list[tuple[float, float]]]:
    for name, table in _ordered_tables(result):
        headers, rows = _table_headers_and_rows(table)
        if not headers:
            continue
        x_index, y_index = _header_indices(headers)
        if x_index is None or y_index is None or x_index == y_index:
            continue
        points = _rows_to_points(rows, x_index, y_index)
        if points:
            return name, points
    return None, []


def _peaks_curve_points(result: Any) -> list[tuple[float, float]]:
    curves = getattr(result, "curves", None)
    if not isinstance(curves, Mapping):
        return []
    for name, value in curves.items():
        lowered = str(name).strip().lower()
        if lowered not in ("peaks", "peak markers"):
            continue
        points = _curve_value_points(value)
        if points:
            return points
    return []


def _limit_points(
    points: list[tuple[float, float]], max_points: int
) -> list[tuple[float, float]]:
    if max_points <= 0 or not points:
        return []
    if len(points) <= max_points:
        selected = list(points)
    else:
        selected = sorted(points, key=lambda item: item[1], reverse=True)[:max_points]
    return sorted(selected, key=lambda item: item[0])


def _detect_y_maxima(
    points: list[tuple[float, float]], max_points: int
) -> list[tuple[float, float]]:
    if not points or max_points <= 0:
        return []
    ordered = sorted(points, key=lambda item: item[0])
    if len(ordered) == 1:
        return _limit_points(ordered, max_points)
    peaks: list[tuple[float, float]] = []
    for index in range(1, len(ordered) - 1):
        previous = ordered[index - 1][1]
        current = ordered[index][1]
        following = ordered[index + 1][1]
        if current > previous and current >= following:
            peaks.append(ordered[index])
    if not peaks:
        values = [item[1] for item in ordered]
        if len(set(values)) > 1:
            peaks = [max(ordered, key=lambda item: item[1])]
    return _limit_points(peaks, max_points)


def peak_markers_from_result(
    result: Any, max_points: int = _PEAK_LABEL_LIMIT
) -> list[tuple[float, float]]:
    """Return ``(centre, height)`` peak annotations for an analysis result.

    Table columns whose headers contain ``centre``/``center`` and ``height``
    (or an ``X``/``Y``-like pair) are preferred, which covers both the core
    peaks table and custom fit/deconvolution tables.  When no table carries
    peak coordinates, an explicit ``Peaks`` curve or local maxima of the main
    signal curve are used.  Non-finite rows are skipped and at most
    ``max_points`` highest peaks are returned, ordered by x.
    """
    if result is None:
        return []
    try:
        limit = int(max_points)
    except (TypeError, ValueError):
        limit = _PEAK_LABEL_LIMIT
    if limit <= 0:
        return []

    _table_name, table_points = _table_peak_data(result)
    if table_points:
        return _limit_points(table_points, limit)

    peak_points = _peaks_curve_points(result)
    if peak_points:
        return _limit_points(peak_points, limit)

    curves = getattr(result, "curves", None)
    if isinstance(curves, Mapping):
        candidates: list[tuple[int, int, list[tuple[float, float]]]] = []
        for name, value in curves.items():
            lowered = str(name).strip().lower()
            if "fit" in lowered or lowered == "residuals":
                continue
            points = _curve_value_points(value)
            if len(points) < 2:
                continue
            if lowered == "signal":
                priority = 0
            elif lowered in ("data", "y", "composite", "smoothed", "filtered"):
                priority = 1
            else:
                priority = 2
            candidates.append((priority, len(points), points))
        candidates.sort(key=lambda item: (item[0], -item[1]))
        for _priority, _count, points in candidates:
            markers = _detect_y_maxima(points, limit)
            if markers:
                return markers
    return []


def _extract_series(result: Any) -> list[_Series]:
    curves = getattr(result, "curves", None)
    if not isinstance(curves, Mapping):
        return []
    series: list[_Series] = []
    for name, value in curves.items():
        lowered = str(name).strip().lower()
        if lowered in ("peaks", "peak markers"):
            continue
        points = _curve_value_points(value)
        if not points:
            continue
        if lowered == "signal" or lowered.startswith("signal "):
            role = "signal"
        elif "fit" in lowered:
            role = "fit"
        else:
            role = "reference"
        series.append(_Series(str(name or "Curve"), points, role))
    return series


def _synthesize_series(result: Any) -> _Series | None:
    table_name, points = _table_peak_data(result)
    if not points:
        return None
    kind = str(getattr(result, "kind", "") or "").lower()
    title = str(getattr(result, "title", "") or "").lower()
    is_peak = "peak" in kind or "peak" in title or "peak" in str(table_name).lower()
    name = "Signal" if is_peak else (table_name or "Data")
    bars = is_peak or len(points) <= 24
    return _Series(name, points, "signal", bars=bars)


def _decimate_points(
    points: list[tuple[float, float]], limit: int = _MAX_PREVIEW_POINTS
) -> list[tuple[float, float]]:
    """Bucket decimation preserving first/last/min/max samples per bucket."""
    count = len(points)
    if count <= limit or limit <= 0:
        return list(points)
    bucket_count = max(1, limit // 4)
    output: list[tuple[float, float]] = []
    for bucket in range(bucket_count):
        start = bucket * count // bucket_count
        end = (bucket + 1) * count // bucket_count
        if start >= end:
            continue
        chunk = points[start:end]
        min_index = min(range(len(chunk)), key=lambda index: chunk[index][1])
        max_index = max(range(len(chunk)), key=lambda index: chunk[index][1])
        for index in sorted({0, len(chunk) - 1, min_index, max_index}):
            output.append(chunk[index])
    return output if output else list(points)


def _dashed_subpaths(
    points: list[tuple[float, float]], *, dash: float = 7.0, gap: float = 4.0
) -> list[list[tuple[float, float]]]:
    if len(points) < 2:
        return []
    dash = max(0.5, float(dash))
    gap = max(0.5, float(gap))
    result: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = [points[0]]
    drawing = True
    remaining = dash
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        dx = x1 - x0
        dy = y1 - y0
        segment = math.hypot(dx, dy)
        if segment <= 1e-12:
            continue
        ux = dx / segment
        uy = dy / segment
        travelled = 0.0
        while travelled < segment - 1e-12:
            step = min(remaining, segment - travelled)
            next_x = x0 + ux * (travelled + step)
            next_y = y0 + uy * (travelled + step)
            if drawing:
                current.append((next_x, next_y))
            travelled += step
            remaining -= step
            if remaining <= 1e-9:
                if drawing and len(current) >= 2:
                    result.append(current)
                drawing = not drawing
                remaining = dash if drawing else gap
                current = [(next_x, next_y)] if drawing else []
        if drawing and current:
            current[-1] = (x1, y1)
    if drawing and len(current) >= 2:
        result.append(current)
    return result


def _with_alpha(color: str, alpha: float) -> str:
    text = str(color or "").strip()
    if not text.startswith("#"):
        return text
    digits = text[1:]
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    if len(digits) == 8:
        digits = digits[:6]
    if len(digits) != 6:
        return text
    value = max(0.0, min(1.0, float(alpha)))
    return f"#{digits}{round(value * 255):02x}"


def _axis_domain_and_ticks(
    low: float, high: float, *, target: int
) -> tuple[tuple[float, float], list[float]]:
    if not (math.isfinite(low) and math.isfinite(high)):
        return (0.0, 1.0), [0.0, 1.0]
    if low > high:
        low, high = high, low
    if low == high:
        span = abs(low) * 0.1 if low != 0 else 1.0
        low -= span
        high += span
    ticks = nice_ticks(low, high, target=target)
    if len(ticks) < 2:
        ticks = [low, high]
    return (min(low, ticks[0]), max(high, ticks[-1])), ticks


def _header_text(result: Any, series: list[_Series]) -> str:
    title = str(getattr(result, "title", "") or "").strip()
    kind = str(getattr(result, "kind", "") or "").strip().lower()
    main_name = next(
        (item.name for item in series if item.role == "signal"),
        series[0].name if series else "",
    )
    if kind == "peaks" or "peak" in title.lower():
        label = "Detected peaks"
        return f"{label} · {main_name}" if main_name else label
    if title and main_name and title.lower() != main_name.lower():
        return f"{title} · {main_name}"
    return title or main_name or "Analysis preview"


def _legend_entries(
    series: list[_Series], markers: list[tuple[float, float]]
) -> list[tuple[str, str, str, bool]]:
    entries: list[tuple[str, str, str, bool]] = []
    signal = next((item for item in series if item.role == "signal"), None)
    if signal is not None:
        entries.append(("line", signal.name, _SIGNAL, False))
    fit = next((item for item in series if item.role == "fit"), None)
    if fit is not None:
        entries.append(("line", fit.name, _FIT, True))
    if markers:
        entries.append(("dot", "Peaks", _PEAK, False))
    for item in series:
        if item.role != "reference":
            continue
        if any(entry[1] == item.name for entry in entries):
            continue
        entries.append(("line", item.name, _REFERENCE, False))
        if len(entries) >= 4:
            break
    return entries


def _truncate_text(text: str, max_width: float, size: float) -> str:
    if max_width <= 0:
        return ""
    max_chars = max(1, int(max_width / max(1e-6, size * 0.58)))
    if len(text) <= max_chars:
        return text
    if max_chars <= 1:
        return "…"
    return text[: max_chars - 1].rstrip() + "…"


def _plot_rect(width: float, height: float) -> Rect:
    left = min(50.0, max(30.0, width * 0.09))
    right = min(16.0, max(8.0, width * 0.03))
    top = min(40.0, max(22.0, height * 0.20))
    bottom = min(32.0, max(20.0, height * 0.15))
    return Rect(
        left,
        top,
        max(1.0, width - left - right),
        max(1.0, height - top - bottom),
    )


# ---------------------------------------------------------------------------
# Scene2D builder
# ---------------------------------------------------------------------------


def build_analysis_preview(
    result: Any,
    *,
    width: float = 560.0,
    height: float = 220.0,
    revision: int = 1,
    scene_id: str = "analysis-preview-scene",
) -> Any | None:
    """Build a compact dark publication-style ``Scene2D`` preview.

    Returns ``None`` for ``None``, empty results, or results without any
    finite plottable curves/table columns.  ``gpui_toolkit.scene2d`` is
    imported lazily so the helper functions remain usable headlessly.
    """
    if result is None:
        return None
    try:
        scene_width = float(width)
        scene_height = float(height)
    except (TypeError, ValueError):
        return None
    if (
        not math.isfinite(scene_width)
        or not math.isfinite(scene_height)
        or scene_width <= 0
        or scene_height <= 0
    ):
        return None
    try:
        scene_revision = max(1, int(revision))
    except (TypeError, ValueError):
        scene_revision = 1
    resolved_id = str(scene_id or "").strip() or "analysis-preview-scene"

    series = _extract_series(result)
    _table_name, table_markers = _table_peak_data(result)
    peak_curve_points = _peaks_curve_points(result)
    kind = str(getattr(result, "kind", "") or "").strip().lower()
    title = str(getattr(result, "title", "") or "").strip()
    peak_result = "peak" in kind or "peak" in title.lower()
    markers: list[tuple[float, float]] = []
    if peak_result or table_markers or peak_curve_points:
        markers = peak_markers_from_result(result, _PEAK_LABEL_LIMIT)
        if not markers and peak_curve_points:
            markers = _limit_points(peak_curve_points, _PEAK_LABEL_LIMIT)

    if not series:
        synthesized = _synthesize_series(result)
        if synthesized is not None:
            series.append(synthesized)
        elif peak_curve_points:
            series.append(
                _Series(
                    "Signal" if peak_result else "Peaks",
                    peak_curve_points,
                    "signal",
                    bars=True,
                )
            )
    if not series and not markers:
        return None

    all_x = [point[0] for item in series for point in item.points]
    all_y = [point[1] for item in series for point in item.points]
    all_x.extend(point[0] for point in markers)
    all_y.extend(point[1] for point in markers)
    if not all_x or not all_y:
        return None
    x_min, x_max = min(all_x), max(all_x)
    y_min, y_max = min(all_y), max(all_y)

    has_bars = any(item.bars for item in series)
    if has_bars:
        y_min = min(y_min, 0.0)
        y_max = max(y_max, 0.0)

    if x_min == x_max:
        span = abs(x_min) * 0.1 if x_min != 0 else 1.0
        x_low_raw = x_min - span
        x_high_raw = x_max + span
    else:
        pad = (x_max - x_min) * 0.04
        x_low_raw = x_min - pad
        x_high_raw = x_max + pad

    y_span = y_max - y_min
    if y_span == 0:
        y_span = abs(y_max) * 0.1 if y_max != 0 else 1.0
    y_low_raw = 0.0 if has_bars and y_min >= 0.0 else y_min - y_span * 0.05
    y_high_raw = 0.0 if has_bars and y_max <= 0.0 else y_max + y_span * 0.08

    x_domain, x_ticks = _axis_domain_and_ticks(x_low_raw, x_high_raw, target=5)
    y_domain, y_ticks = _axis_domain_and_ticks(y_low_raw, y_high_raw, target=4)
    plot = _plot_rect(scene_width, scene_height)

    import importlib

    sdk = importlib.import_module("gpui_toolkit.scene2d")
    prefix = _NODE_PREFIX
    nodes: list[Any] = []

    nodes.append(
        sdk.SceneRect(
            f"{prefix}-background",
            0.0,
            0.0,
            scene_width,
            scene_height,
            fill=_BACKGROUND,
            stroke=sdk.Stroke(_GRID, 1.0),
            hit_id=None,
        )
    )

    header = _header_text(result, series)
    legend_entries = _legend_entries(series, markers)
    legend_font = 9.5
    legend_swatch = 16.0
    legend_gap = 5.0
    legend_spacing = 12.0

    def legend_total() -> float:
        widths = [
            legend_swatch + legend_gap + len(label) * legend_font * 0.58
            for _kind, label, _color, _dashed in legend_entries
        ]
        return sum(widths) + legend_spacing * max(0, len(widths) - 1)

    while len(legend_entries) > 1 and legend_total() > max(0.0, scene_width - 32.0):
        legend_entries.pop()
    total_legend = legend_total()
    legend_x = (
        scene_width - 16.0 - total_legend if legend_entries else scene_width - 16.0
    )
    accent_color = (
        _SIGNAL
        if any(item.role == "signal" for item in series)
        else _FIT
        if any(item.role == "fit" for item in series)
        else _PEAK
        if markers
        else _REFERENCE
    )
    header_x = 25.0
    max_header_width = max(40.0, legend_x - 12.0 - header_x)
    header_text = _truncate_text(header, max_header_width, 12.5)
    nodes.append(
        sdk.SceneRect(
            f"{prefix}-header-accent",
            16.0,
            13.0,
            3.0,
            13.0,
            fill=accent_color,
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneText(
            f"{prefix}-header-text",
            header_x,
            11.5,
            header_text,
            12.5,
            _TEXT_PRIMARY,
            align="left",
            hit_id=None,
        )
    )

    legend_y = 20.0
    cursor_x = legend_x
    for index, (entry_kind, label, color, dashed) in enumerate(legend_entries):
        if entry_kind == "line":
            if dashed:
                nodes.append(
                    sdk.SceneLine(
                        f"{prefix}-legend-{index}-swatch-0",
                        (cursor_x, legend_y),
                        (cursor_x + 6.5, legend_y),
                        sdk.Stroke(color, 1.8),
                        hit_id=None,
                    )
                )
                nodes.append(
                    sdk.SceneLine(
                        f"{prefix}-legend-{index}-swatch-1",
                        (cursor_x + 10.0, legend_y),
                        (cursor_x + 16.0, legend_y),
                        sdk.Stroke(color, 1.8),
                        hit_id=None,
                    )
                )
            else:
                nodes.append(
                    sdk.SceneLine(
                        f"{prefix}-legend-{index}-swatch",
                        (cursor_x, legend_y),
                        (cursor_x + 16.0, legend_y),
                        sdk.Stroke(color, 1.9),
                        hit_id=None,
                    )
                )
        else:
            nodes.append(
                sdk.SceneCircle(
                    f"{prefix}-legend-{index}-dot",
                    cursor_x + 8.0,
                    legend_y,
                    3.1,
                    fill=color,
                    stroke=sdk.Stroke(_BACKGROUND, 1.0),
                    hit_id=None,
                )
            )
        nodes.append(
            sdk.SceneText(
                f"{prefix}-legend-{index}-text",
                cursor_x + 16.0 + 5.0,
                legend_y - 5.0,
                label,
                legend_font,
                _TEXT_SECONDARY,
                align="left",
                hit_id=None,
            )
        )
        cursor_x += (
            legend_swatch + legend_gap + len(label) * legend_font * 0.58
        ) + legend_spacing

    grid_stroke = sdk.Stroke(_GRID, 1.0)
    for index, value in enumerate(x_ticks):
        px = map_scale(value, x_domain, (plot.x0, plot.x1))
        if not math.isfinite(px):
            continue
        nodes.append(
            sdk.SceneLine(
                f"{prefix}-grid-x-{index}",
                (float(px), float(plot.y0)),
                (float(px), float(plot.y1)),
                grid_stroke,
                hit_id=None,
            )
        )
    for index, value in enumerate(y_ticks):
        py = map_scale(value, y_domain, (plot.y1, plot.y0))
        if not math.isfinite(py):
            continue
        nodes.append(
            sdk.SceneLine(
                f"{prefix}-grid-y-{index}",
                (float(plot.x0), float(py)),
                (float(plot.x1), float(py)),
                grid_stroke,
                hit_id=None,
            )
        )

    axis_stroke = sdk.Stroke(_AXIS, 1.2)
    nodes.append(
        sdk.SceneLine(
            f"{prefix}-axis-x",
            (float(plot.x0), float(plot.y1)),
            (float(plot.x1), float(plot.y1)),
            axis_stroke,
            hit_id=None,
        )
    )
    nodes.append(
        sdk.SceneLine(
            f"{prefix}-axis-y",
            (float(plot.x0), float(plot.y0)),
            (float(plot.x0), float(plot.y1)),
            axis_stroke,
            hit_id=None,
        )
    )

    for index, value in enumerate(x_ticks):
        px = map_scale(value, x_domain, (plot.x0, plot.x1))
        if not math.isfinite(px):
            continue
        nodes.append(
            sdk.SceneLine(
                f"{prefix}-tick-x-{index}",
                (float(px), float(plot.y1)),
                (float(px), float(plot.y1 + 4.0)),
                axis_stroke,
                hit_id=None,
            )
        )
        nodes.append(
            sdk.SceneText(
                f"{prefix}-tick-x-{index}-label",
                float(px),
                float(plot.y1 + 7.0),
                format_tick(value),
                9.5,
                _TEXT_SECONDARY,
                align="center",
                hit_id=None,
            )
        )
    for index, value in enumerate(y_ticks):
        py = map_scale(value, y_domain, (plot.y1, plot.y0))
        if not math.isfinite(py):
            continue
        nodes.append(
            sdk.SceneLine(
                f"{prefix}-tick-y-{index}",
                (float(plot.x0 - 4.0), float(py)),
                (float(plot.x0), float(py)),
                axis_stroke,
                hit_id=None,
            )
        )
        nodes.append(
            sdk.SceneText(
                f"{prefix}-tick-y-{index}-label",
                float(plot.x0 - 8.0),
                float(py - 4.5),
                format_tick(value),
                9.5,
                _TEXT_SECONDARY,
                align="right",
                hit_id=None,
            )
        )

    def add_path(
        children: list[Any],
        node_id: str,
        points: list[tuple[float, float]],
        stroke: Any,
    ) -> None:
        if len(points) < 2:
            return
        commands = [
            sdk.PathCommand("move_to", ((float(points[0][0]), float(points[0][1])),))
        ]
        for px, py in points[1:]:
            commands.append(sdk.PathCommand("line_to", ((float(px), float(py)),)))
        children.append(sdk.ScenePath(node_id, commands, stroke=stroke, hit_id=None))

    def to_pixels(
        points: list[tuple[float, float]],
    ) -> list[tuple[float, float]]:
        mapped: list[tuple[float, float]] = []
        for x_value, y_value in points:
            px = map_scale(x_value, x_domain, (plot.x0, plot.x1))
            py = map_scale(y_value, y_domain, (plot.y1, plot.y0))
            if math.isfinite(px) and math.isfinite(py):
                mapped.append((float(px), float(py)))
        return mapped

    children: list[Any] = []
    draw_order = sorted(
        series,
        key=lambda item: {"reference": 0, "fit": 1, "signal": 2}.get(item.role, 0),
    )
    for series_index, item in enumerate(draw_order):
        color = {
            "signal": _SIGNAL,
            "fit": _FIT,
            "reference": _REFERENCE,
        }.get(item.role, _REFERENCE)
        if item.bars:
            baseline = map_scale(0.0, y_domain, (plot.y1, plot.y0))
            baseline = clamp(float(baseline), plot.y0, plot.y1)
            bar_width = max(
                3.0,
                min(
                    24.0,
                    plot.width / max(1, len(item.points)) * 0.45,
                ),
            )
            for point_index, (x_value, y_value) in enumerate(item.points):
                px = map_scale(x_value, x_domain, (plot.x0, plot.x1))
                py = map_scale(y_value, y_domain, (plot.y1, plot.y0))
                if not (math.isfinite(px) and math.isfinite(py)):
                    continue
                top = min(float(py), baseline)
                bar_height = max(1.0, abs(baseline - float(py)))
                children.append(
                    sdk.SceneRect(
                        f"{prefix}-series-{series_index}-bar-{point_index}",
                        float(px - bar_width / 2.0),
                        float(top),
                        float(bar_width),
                        float(bar_height),
                        fill=_with_alpha(color, 0.32),
                        stroke=sdk.Stroke(color, 1.1),
                        hit_id=None,
                    )
                )
            continue
        sampled = _decimate_points(item.points, _MAX_PREVIEW_POINTS)
        pixel_points = to_pixels(sampled)
        if not pixel_points:
            continue
        if len(pixel_points) == 1:
            children.append(
                sdk.SceneCircle(
                    f"{prefix}-series-{series_index}-point-0",
                    float(pixel_points[0][0]),
                    float(pixel_points[0][1]),
                    2.5,
                    fill=color,
                    stroke=None,
                    hit_id=None,
                )
            )
        elif item.role == "fit":
            for dash_index, dash_points in enumerate(
                _dashed_subpaths(pixel_points, dash=7.0, gap=4.0)
            ):
                add_path(
                    children,
                    f"{prefix}-series-{series_index}-dash-{dash_index}",
                    dash_points,
                    sdk.Stroke(color, 1.7),
                )
        else:
            width_px = 2.0 if item.role == "signal" else 1.5
            add_path(
                children,
                f"{prefix}-series-{series_index}-line",
                pixel_points,
                sdk.Stroke(color, width_px),
            )

    for marker_index, (x_value, y_value) in enumerate(markers):
        px = map_scale(x_value, x_domain, (plot.x0, plot.x1))
        py = map_scale(y_value, y_domain, (plot.y1, plot.y0))
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        px = float(px)
        py = float(py)
        children.append(
            sdk.SceneCircle(
                f"{prefix}-peak-marker-{marker_index}",
                px,
                py,
                4.0,
                fill=_PEAK,
                stroke=sdk.Stroke(_BACKGROUND, 1.5),
                hit_id=None,
            )
        )
        align = "left"
        label_x = px + 5.0
        if px > plot.x1 - 16.0:
            align = "right"
            label_x = px - 5.0
        label_y = py - 14.0
        if py < plot.y0 + 14.0:
            label_y = py + 4.0
        children.append(
            sdk.SceneText(
                f"{prefix}-peak-label-{marker_index}",
                float(label_x),
                float(label_y),
                str(marker_index + 1),
                9.5,
                _PEAK,
                align=align,
                hit_id=None,
            )
        )

    if children:
        clip = sdk.Scene2DClip(
            float(plot.x),
            float(plot.y),
            float(plot.width),
            float(plot.height),
        )
        nodes.append(
            sdk.Scene2DGroup(
                f"{prefix}-data",
                children,
                clip=clip,
                hit_id=None,
            )
        )

    return sdk.Scene2D(
        resolved_id,
        scene_width,
        scene_height,
        nodes,
        revision=scene_revision,
        background=_BACKGROUND,
    )


__all__ = ["build_analysis_preview", "peak_markers_from_result"]
