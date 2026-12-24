"""Curve digitizer: recover data points from a picture of a plot.

Given a raster image (PNG/JPEG/TIFF or a numpy array) and two *axis anchors* per
axis — the pixel position and the data value of two calibration points — this walks
the curve's pixels column by column and inverts the pixel→data map. The map is
linear by default; pass ``x_scale="log"`` / ``y_scale="log"`` for a log axis
(anchors stay in *data* units, interpolation happens in log10 space).

It is intentionally small and dependency-light: Pillow reads the image, numpy does
the rest. Use a *color* target plus tolerance to pull out one trace from a busy
figure, or the default darkness threshold for a simple black-on-white plot.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np

from .result import AnalysisResult

#: pixel-value pairs: ``((pixel_a, value_a), (pixel_b, value_b))``.
AnchorPair = tuple[tuple[float, float], tuple[float, float]]

_AGGREGATES = ("median", "mean", "top", "bottom")
_SCALES = ("linear", "log")


def _load_rgb(image: str | Path | np.ndarray) -> np.ndarray:
    """Load ``image`` as an ``(H, W, 3)`` float array in ``[0, 1]``."""
    if isinstance(image, np.ndarray):
        arr = np.asarray(image, dtype=float)
    else:
        from PIL import Image

        with Image.open(image) as handle:
            arr = np.asarray(handle.convert("RGB"), dtype=float)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=-1)
    elif arr.ndim == 3 and arr.shape[-1] >= 3:
        arr = arr[..., :3]
    else:
        raise ValueError("image must be 2-D grayscale or 3-channel RGB")
    if arr.size and arr.max() > 1.0 + 1e-9:
        arr = arr / 255.0
    return np.clip(arr, 0.0, 1.0)


def _luminance(rgb: np.ndarray) -> np.ndarray:
    weights = np.array([0.2126, 0.7152, 0.0722])
    return rgb @ weights


def _linear(pixel: float, p_a: float, v_a: float, p_b: float, v_b: float) -> float:
    if p_b == p_a:
        raise ValueError("the two anchors for an axis share the same pixel coordinate")
    return v_a + (pixel - p_a) * (v_b - v_a) / (p_b - p_a)


def _normalize_scale(axis: str, scale: object) -> str:
    value = getattr(scale, "value", scale)
    normalized = str(value).strip().lower()
    if normalized not in _SCALES:
        raise ValueError(f"{axis}_scale must be one of {_SCALES}, got {scale!r}")
    return normalized


def _validate_anchors(axis: str, anchors: AnchorPair, scale: str) -> None:
    (p_a, v_a), (p_b, v_b) = anchors
    if p_b == p_a:
        raise ValueError(
            f"{axis}_anchors: the two anchors for an axis share the same "
            f"pixel coordinate ({p_a!r})"
        )
    if v_b == v_a:
        raise ValueError(
            f"{axis}_anchors: the two anchors for an axis share the same "
            f"value ({v_a!r}) — a flat calibration cannot be inverted"
        )
    if scale == "log" and (v_a <= 0 or v_b <= 0):
        raise ValueError(
            f"{axis}_scale='log' requires positive anchor values, "
            f"got {v_a!r} and {v_b!r}"
        )


def _to_scaled(value: float, scale: str) -> float:
    return math.log10(value) if scale == "log" else float(value)


def _from_scaled(scaled: float, scale: str) -> float:
    return 10.0**scaled if scale == "log" else float(scaled)


def _value_for_pixel(
    pixel: float, p_a: float, v_a: float, p_b: float, v_b: float, scale: str
) -> float:
    if p_b == p_a:
        raise ValueError("the two anchors for an axis share the same pixel coordinate")
    s_a, s_b = _to_scaled(v_a, scale), _to_scaled(v_b, scale)
    return _from_scaled(s_a + (pixel - p_a) * (s_b - s_a) / (p_b - p_a), scale)


def _curve_mask(
    rgb: np.ndarray,
    *,
    threshold: float,
    invert: bool,
    color: Sequence[float] | str | None,
    tolerance: float,
) -> np.ndarray:
    if color is not None:
        if isinstance(color, str):
            hex_color = color.lstrip("#")
            if len(hex_color) != 6:
                raise ValueError(f"color string must be '#rrggbb', got {color!r}")
            target = np.array(
                [int(hex_color[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
            )
        else:
            try:
                target = np.asarray(color, dtype=float)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"color must be an RGB triple or '#rrggbb', got {color!r}"
                ) from exc
            if target.ndim != 1 or target.size != 3:
                raise ValueError(
                    "color must be an RGB triple of three numbers or '#rrggbb', "
                    f"got {color!r}"
                )
            if target.max() > 1.0 + 1e-9:
                target = target / 255.0
        distance = np.sqrt(((rgb - target[:3]) ** 2).sum(axis=-1))
        return distance <= tolerance
    gray = _luminance(rgb)
    if invert:
        return gray >= (1.0 - threshold)
    return gray <= threshold


def _row_span(y_anchors: AnchorPair, height: int) -> tuple[int, int]:
    (p0, _), (p1, _) = y_anchors
    lo = max(0, math.floor(min(p0, p1)))
    hi = min(height - 1, math.ceil(max(p0, p1)))
    return lo, hi


def digitize_curve(
    image: str | Path | np.ndarray,
    *,
    x_anchors: AnchorPair,
    y_anchors: AnchorPair,
    threshold: float = 0.5,
    invert: bool = False,
    color: Sequence[float] | str | None = None,
    tolerance: float = 0.12,
    x_start: float | None = None,
    x_end: float | None = None,
    aggregate: str = "median",
    x_scale: object = "linear",
    y_scale: object = "linear",
) -> AnalysisResult:
    """Extract ``(x, y)`` points from a plotted curve in ``image``.

    ``x_anchors`` and ``y_anchors`` each map two pixel coordinates to two data values;
    the two points must differ in *both* pixel coordinate and value (that is the
    calibration), validated up front for each axis. Use ``color`` (an RGB triple
    or a ``'#rrggbb'`` string)
    with ``tolerance`` to isolate a coloured trace; otherwise pixels darker than
    ``threshold`` are treated as the curve (``invert`` flips this to light-on-dark).

    ``x_scale``/``y_scale`` may be ``"linear"`` (default) or ``"log"``. With
    ``"log"`` the anchors (and ``x_start``/``x_end``) stay in data units but the
    pixel→value interpolation happens in log10 space, so a curve on a log axis
    comes back in real units instead of log10. Log anchors must be positive.

    Raises ``ValueError`` when no curve pixels fall inside the calibrated span,
    naming the span and the colour/threshold tried — an empty result is never
    returned as a silent success.
    """
    if aggregate not in _AGGREGATES:
        raise ValueError(f"aggregate must be one of {_AGGREGATES}, got {aggregate!r}")
    x_scale = _normalize_scale("x", x_scale)
    y_scale = _normalize_scale("y", y_scale)
    _validate_anchors("x", x_anchors, x_scale)
    _validate_anchors("y", y_anchors, y_scale)
    if x_start is not None and x_end is not None and x_start > x_end:
        raise ValueError(f"x_start ({x_start!r}) must not exceed x_end ({x_end!r})")
    if x_scale == "log":
        for name, bound in (("x_start", x_start), ("x_end", x_end)):
            if bound is not None and bound <= 0:
                raise ValueError(
                    f"x_scale='log' requires a positive {name}, got {bound!r}"
                )

    rgb = _load_rgb(image)
    height, width = rgb.shape[:2]
    mask = _curve_mask(
        rgb, threshold=threshold, invert=invert, color=color, tolerance=tolerance
    )

    (px_a, vx_a), (px_b, vx_b) = x_anchors
    (py_a, vy_a), (py_b, vy_b) = y_anchors
    row_lo, row_hi = _row_span(y_anchors, height)

    col_lo = max(0, math.ceil(min(px_a, px_b)))
    col_hi = min(width - 1, math.floor(max(px_a, px_b)))
    if x_start is not None or x_end is not None:
        xs = np.array(
            [
                _value_for_pixel(col_lo, px_a, vx_a, px_b, vx_b, x_scale),
                _value_for_pixel(col_hi, px_a, vx_a, px_b, vx_b, x_scale),
            ]
        )
        lo_val, hi_val = min(xs), max(xs)
        if x_start is not None:
            lo_val = max(lo_val, x_start)
        if x_end is not None:
            hi_val = min(hi_val, x_end)
        col_lo = max(
            col_lo, math.ceil(_pixel_for(lo_val, px_a, vx_a, px_b, vx_b, x_scale))
        )
        col_hi = min(
            col_hi, math.floor(_pixel_for(hi_val, px_a, vx_a, px_b, vx_b, x_scale))
        )

    xs: list[float] = []
    ys: list[float] = []
    for col in range(col_lo, col_hi + 1):
        rows = np.flatnonzero(mask[row_lo : row_hi + 1, col])
        if rows.size == 0:
            continue
        rows = rows + row_lo
        if aggregate == "median":
            row = float(np.median(rows))
        elif aggregate == "mean":
            row = float(rows.mean())
        elif aggregate == "top":
            row = float(rows.min())
        else:  # bottom
            row = float(rows.max())
        xs.append(_value_for_pixel(col, px_a, vx_a, px_b, vx_b, x_scale))
        ys.append(_value_for_pixel(row, py_a, vy_a, py_b, vy_b, y_scale))

    if not xs:
        span = (
            mask[row_lo : row_hi + 1, col_lo : col_hi + 1]
            if col_lo <= col_hi
            else mask[0:0, 0:0]
        )
        total_ink = int(mask.sum())
        where = (
            f"{total_ink} pixel(s) match elsewhere in the image — "
            "the curve lies outside the anchor span"
            if total_ink and not span.any()
            else "no pixels in the image match"
            if total_ink == 0
            else "pixels match inside the span but in no scanned column"
        )
        tried = (
            f"color={list(color)!r}, tolerance={tolerance!r}"
            if color is not None
            else f"threshold={threshold!r}, invert={invert!r}"
        )
        raise ValueError(
            f"no curve pixels inside the anchor span "
            f"(rows {row_lo}–{row_hi}, cols {col_lo}–{col_hi}); "
            f"tried {tried}; {where}"
        )

    order = np.argsort(xs, kind="stable")
    x = np.asarray(xs, dtype=float)[order]
    y = np.asarray(ys, dtype=float)[order]

    summary: dict[str, float] = {"N points": float(x.size)}
    if x.size:
        summary["x min"] = float(x.min())
        summary["x max"] = float(x.max())
        summary["y min"] = float(np.nanmin(y))
        summary["y max"] = float(np.nanmax(y))
    notes = (
        "Digitized from image pixels. The result depends on the calibration anchors; "
        "verify by overlaying the recovered points on the source image."
    )
    return AnalysisResult(
        kind="digitize",
        title="Digitized Curve",
        summary=summary,
        curves={"Digitized": (x, y)},
        notes=notes,
    )


def _pixel_for(
    value: float, p_a: float, v_a: float, p_b: float, v_b: float, scale: str = "linear"
) -> float:
    if v_b == v_a:
        raise ValueError("the two anchors for an axis share the same value")
    s_a, s_b, s_v = (
        _to_scaled(v_a, scale),
        _to_scaled(v_b, scale),
        _to_scaled(value, scale),
    )
    return p_a + (s_v - s_a) * (p_b - p_a) / (s_b - s_a)


def anchor_pairs(
    anchors: Iterable[tuple[float, float]],
) -> AnchorPair:  # pragma: no cover - helper
    """Coerce a 2-element iterable of ``(pixel, value)`` into an :data:`AnchorPair`."""
    items = list(anchors)
    if len(items) != 2:
        raise ValueError("an axis needs exactly two anchors")
    return (tuple(items[0]), tuple(items[1]))  # type: ignore[return-value]


__all__ = ["AnchorPair", "anchor_pairs", "digitize_curve"]
