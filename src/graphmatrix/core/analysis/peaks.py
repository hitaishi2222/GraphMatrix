"""Peak finding, characterisation, and integration."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy.signal import find_peaks, peak_prominences, peak_widths

from .result import AnalysisResult


def find_peaks_result(
    x: Sequence[float],
    y: Sequence[float],
    *,
    height: float | None = None,
    prominence: float | None = None,
    distance: float | None = None,
    width: float | None = None,
    integrate: bool = False,
    baseline: str | bool | None = None,
    smoothing: int | bool | None = None,
    subtract_baseline: bool = False,
    max_peaks: int | None = None,
    **extra: object,
) -> AnalysisResult:
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    result = AnalysisResult(kind="peaks", title="Peak Analysis")
    del extra  # tolerate optional dialog-only hints

    # Optional preprocessing so recipe steps can smooth/detrend before finding
    # peaks without duplicating the pipeline.
    if smoothing not in (None, False, 0, ""):
        if isinstance(smoothing, dict):
            window = int(smoothing.get("window", 11) or 11)
            order = int(smoothing.get("order", 3) or 3)
        elif isinstance(smoothing, bool):
            window, order = 11, 3
        else:
            window, order = int(smoothing), 3
        from . import signal as _signal

        smoothed = _signal.smooth_savgol(x, y, window=window, order=order)
        curve = smoothed.curves.get("Smoothed")
        if curve is not None:
            y = np.asarray(curve[1], dtype=float)
    if subtract_baseline or baseline not in (None, False, ""):
        from . import signal as _signal

        method = baseline if isinstance(baseline, str) and baseline else "linear"
        corrected = _signal.baseline_correction(x, y, method=method)
        curve = corrected.curves.get("Corrected")
        if curve is not None:
            y = np.asarray(curve[1], dtype=float)

    indices, props = find_peaks(
        y, height=height, prominence=prominence, distance=distance, width=width
    )
    if indices.size == 0:
        result.notes = "No peaks found with the given criteria."
        return result
    if integrate:
        # Re-find with a trivial threshold so the base arrays
        # (left_bases/right_bases) are always populated: bases are the valleys
        # the peak rises out of and define the integration bounds.
        _indices, props = find_peaks(
            y,
            height=height,
            prominence=0.0 if prominence is None else prominence,
            distance=distance,
            width=width,
        )
        if _indices.size:
            indices = _indices

    if max_peaks is not None and indices.size > max(0, int(max_peaks)):
        limit = max(0, int(max_peaks))
        original_len = int(indices.size)
        if limit == 0:
            indices = indices[:0]
            props = {}
        else:
            heights = y[indices] if indices.size else np.asarray([], float)
            if (
                "prominences" in props
                and np.asarray(props["prominences"]).size == indices.size
            ):
                ranking = np.asarray(props["prominences"], dtype=float)
            else:
                ranking = heights
            keep = np.sort(np.argsort(ranking)[-limit:])
            indices = indices[keep]
            filtered = {}
            for key, value in props.items():
                if (
                    isinstance(value, np.ndarray)
                    and value.ndim >= 1
                    and value.shape[0] == original_len
                ):
                    filtered[key] = value[keep]
                else:
                    filtered[key] = value
            props = filtered

    if "prominences" in props and np.asarray(props["prominences"]).size == indices.size:
        prominences = np.asarray(props["prominences"], dtype=float)
    else:
        # scipy leaves ``prominences`` out of props when its find_peaks call
        # had prominence=None; compute them explicitly so the table/auto
        # deconvolution never gets a column of NaN.
        try:
            prominences, _, _ = peak_prominences(y, indices)
        except (ValueError, IndexError):
            prominences = np.full(indices.size, np.nan)

    widths, _, _left_ips, _right_ips = peak_widths(y, indices, rel_height=0.5)
    if x.size > 1 and x.max() != x.min():
        scale = (x.max() - x.min()) / (x.size - 1)
        fwhm = widths * scale
    else:
        fwhm = widths

    heights = y[indices]

    header = ["#", "X", "Y", "Height", "Prominence", "FWHM"]
    if integrate:
        header.append("Area")
    table = [header]

    for i, idx in enumerate(indices):
        row = [
            str(i + 1),
            f"{x[idx]:.6g}",
            f"{y[idx]:.6g}",
            f"{heights[i]:.6g}",
            f"{prominences[i]:.6g}",
            f"{fwhm[i]:.6g}",
        ]
        if integrate:
            area = _area_for_peak(x, y, props, i, int(idx))
            row.append(f"{area:.6g}")
            result.summary[f"Area {i + 1}"] = area
        table.append(row)
    result.tables["Peaks"] = table
    result.summary.setdefault("Peaks", float(indices.size))
    result.summary.setdefault("Max height", float(np.max(heights)))
    result.summary.setdefault("Mean FWHM", float(np.mean(fwhm)))
    if integrate:
        result.notes = (
            "Areas integrate the signal between each peak's prominence bases "
            "(local valleys), with the bound minimum subtracted as a baseline."
        )
    result.curves["Peaks"] = (x[indices], heights)
    # Full trace so peak markers can always be overlaid on the signal.
    result.curves["Signal"] = (x, y)
    return result


def _area_for_peak(
    x: np.ndarray, y: np.ndarray, props: dict, j: int, idx: int
) -> float:
    """Per-peak trapezoidal area between the peak's prominence bases.

    ``props`` may be empty (partial-match indices are unused in that path).
    ``j`` indexes the peak order *within this call's find_peaks result*, so the
    base arrays must be looked up with ``j`` (they are per-peak).
    """
    if not y.size:
        return 0.0
    left = int(props["left_bases"][j]) if "left_bases" in props else max(0, idx - 1)
    right = (
        int(props["right_bases"][j])
        if "right_bases" in props
        else min(y.size - 1, idx + 1)
    )
    left = max(0, min(left, len(y) - 1))
    right = max(left, min(right, len(y) - 1))
    left = min(left, idx)
    right = max(right, idx)
    segment = y[left : right + 1]
    if segment.size < 2:
        return 0.0
    segment = segment - float(np.min(segment))
    return float(np.trapezoid(segment, x[left : right + 1]))


__all__ = ["find_peaks_result"]
