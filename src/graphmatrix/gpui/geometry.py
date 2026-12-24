"""Small geometry helpers shared by the GPUI figure layout and scene builder.

Pure Python, no GPUI or Qt imports, so the maths can be unit-tested headlessly.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def moved(self, dx: float, dy: float) -> Point:
        return Point(self.x + dx, self.y + dy)

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def x0(self) -> float:
        return self.x

    @property
    def y0(self) -> float:
        return self.y

    @property
    def x1(self) -> float:
        return self.x + self.width

    @property
    def y1(self) -> float:
        return self.y + self.height

    @property
    def cx(self) -> float:
        return self.x + self.width / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.height / 2.0

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    def moved(self, dx: float, dy: float) -> Rect:
        return Rect(self.x + dx, self.y + dy, self.width, self.height)

    def resized(self, width: float, height: float) -> Rect:
        return Rect(self.x, self.y, max(0.0, width), max(0.0, height))

    def expanded(self, pad: float) -> Rect:
        return Rect(
            self.x - pad,
            self.y - pad,
            self.width + 2.0 * pad,
            self.height + 2.0 * pad,
        )

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1

    def intersects(self, other: Rect) -> bool:
        return not (
            self.x1 <= other.x0
            or other.x1 <= self.x0
            or self.y1 <= other.y0
            or other.y1 <= self.y0
        )

    def intersection(self, other: Rect) -> Rect | None:
        x0 = max(self.x0, other.x0)
        y0 = max(self.y0, other.y0)
        x1 = min(self.x1, other.x1)
        y1 = min(self.y1, other.y1)
        if x1 <= x0 or y1 <= y0:
            return None
        return Rect(x0, y0, x1 - x0, y1 - y0)

    def union(self, other: Rect) -> Rect:
        x0 = min(self.x0, other.x0)
        y0 = min(self.y0, other.y0)
        x1 = max(self.x1, other.x1)
        y1 = max(self.y1, other.y1)
        return Rect(x0, y0, x1 - x0, y1 - y0)

    def normalized(self) -> Rect:
        x0 = min(self.x0, self.x1)
        y0 = min(self.y0, self.y1)
        return Rect(x0, y0, abs(self.width), abs(self.height))

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.width, self.height)


def clamp(value: float, low: float, high: float) -> float:
    if high < low:
        low, high = high, low
    return max(low, min(high, value))


def finite_range(
    values, *, fallback: tuple[float, float] = (0.0, 1.0)
) -> tuple[float, float]:
    """Return ``(min, max)`` over finite values, with a non-degenerate fallback."""
    xs = [
        float(v)
        for v in values
        if isinstance(v, (int, float)) and math.isfinite(float(v))
    ]
    if not xs:
        return fallback
    low, high = min(xs), max(xs)
    if low == high:
        span = abs(low) if low != 0 else 1.0
        return (low - 0.5 * span, high + 0.5 * span)
    return (low, high)


def nice_ticks(
    low: float,
    high: float,
    *,
    target: int = 6,
    log: bool = False,
    include_zero: bool = False,
) -> list[float]:
    """Human-friendly tick positions for a linear or log axis."""
    low = float(low)
    high = float(high)
    if not (math.isfinite(low) and math.isfinite(high)):
        return []
    if low == high:
        return [low]
    if low > high:
        low, high = high, low
    if include_zero:
        low = min(low, 0.0)
        high = max(high, 0.0)

    if log:
        if low <= 0 or high <= 0:
            return []
        low_log, high_log = math.log10(low), math.log10(high)
        step = max(1, math.floor((high_log - low_log) / max(1, target - 1)))
        start = int(math.floor(low_log / step) * step)
        end = int(math.ceil(high_log / step) * step)
        ticks = [10.0**exponent for exponent in range(start, end + 1, step)]
        return [t for t in ticks if low * 1e-9 <= t <= high * 1e9] or [low, high]

    raw_step = (high - low) / max(1, int(target))
    magnitude = 10.0 ** math.floor(math.log10(raw_step))
    residual = raw_step / magnitude
    if residual <= 1.0:
        nice = 1.0
    elif residual <= 2.0:
        nice = 2.0
    elif residual <= 2.5:
        nice = 2.5
    elif residual <= 5.0:
        nice = 5.0
    else:
        nice = 10.0
    step = nice * magnitude
    start = math.ceil((low - step * 1e-9) / step) * step
    stop = math.floor((high + step * 1e-9) / step) * step
    count = round((stop - start) / step)
    if count < 0:
        return [low, high]
    if count > 500:
        return [low, high]
    ticks = [start + index * step for index in range(count + 1)]
    return [0.0 if abs(t) < step * 1e-9 else float(t) for t in ticks]


def minor_ticks(
    ticks: list[float], *, log: bool = False, subdivisions: int = 4
) -> list[float]:
    """Midpoint-style minor tick positions between major ticks."""
    if len(ticks) < 2:
        return []
    if log:
        result: list[float] = []
        for left, right in itertools.pairwise(ticks):
            if left <= 0 or right <= 0:
                continue
            ratio = (right / left) ** (1.0 / (subdivisions + 1))
            result.extend(left * (ratio**index) for index in range(1, subdivisions + 1))
        return result
    result = []
    for left, right in itertools.pairwise(ticks):
        step = (right - left) / (subdivisions + 1)
        result.extend(left + step * index for index in range(1, subdivisions + 1))
    return result


def format_tick(value: float, *, sci: bool = False, digits: int = 4) -> str:
    """Compact tick label, avoiding negative zero and noisy floats."""
    if not math.isfinite(value):
        return ""
    if value == 0:
        value = 0.0
    if sci or abs(value) >= 1e5 or (0 < abs(value) < 1e-3):
        return f"{value:.{max(1, digits - 1)}g}"
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def map_scale(
    value: float,
    domain: tuple[float, float],
    codomain: tuple[float, float],
    *,
    log: bool = False,
) -> float:
    """Map ``value`` from a data domain to a pixel codomain (may be inverted)."""
    low, high = float(domain[0]), float(domain[1])
    out_low, out_high = float(codomain[0]), float(codomain[1])
    if log:
        if value <= 0 or low <= 0 or high <= 0:
            return math.nan
        value, low, high = math.log10(value), math.log10(low), math.log10(high)
    span = high - low
    if span == 0 or not math.isfinite(span):
        return (out_low + out_high) / 2.0
    fraction = (value - low) / span
    return out_low + fraction * (out_high - out_low)


def unmap_scale(
    position: float,
    domain: tuple[float, float],
    codomain: tuple[float, float],
    *,
    log: bool = False,
) -> float:
    """Inverse of :func:`map_scale`: pixel position back to a data value."""
    low, high = float(domain[0]), float(domain[1])
    out_low, out_high = float(codomain[0]), float(codomain[1])
    span = out_high - out_low
    if span == 0 or not math.isfinite(span):
        return (low + high) / 2.0
    fraction = (position - out_low) / span
    if log:
        if low <= 0 or high <= 0:
            return math.nan
        return 10.0 ** (
            math.log10(low) + fraction * (math.log10(high) - math.log10(low))
        )
    return low + fraction * (high - low)


def text_size(text: str, font_size: float) -> tuple[float, float]:
    """Approximate text width/height for layout and hit boxes.

    Scene2D does not expose font metrics to Python; the factor is deliberately
    a little generous so selection frames never clip real text.
    """
    lines = text.splitlines() or [""]
    width = max((len(line) for line in lines), default=0) * font_size * 0.58
    return (max(width, font_size * 0.6), len(lines) * font_size * 1.25)


def rot_rect_corners(rect: Rect, *, rotation_deg: float = 0.0) -> list[Point]:
    if not rotation_deg:
        return [
            Point(rect.x0, rect.y0),
            Point(rect.x1, rect.y0),
            Point(rect.x1, rect.y1),
            Point(rect.x0, rect.y1),
        ]
    radians = math.radians(rotation_deg)
    cos_a, sin_a = math.cos(radians), math.sin(radians)
    corners = []
    for px, py in (
        (rect.x0, rect.y0),
        (rect.x1, rect.y0),
        (rect.x1, rect.y1),
        (rect.x0, rect.y1),
    ):
        dx, dy = px - rect.cx, py - rect.cy
        corners.append(
            Point(rect.cx + dx * cos_a - dy * sin_a, rect.cy + dx * sin_a + dy * cos_a)
        )
    return corners


__all__ = [
    "Point",
    "Rect",
    "clamp",
    "finite_range",
    "format_tick",
    "map_scale",
    "minor_ticks",
    "nice_ticks",
    "rot_rect_corners",
    "text_size",
    "unmap_scale",
]
