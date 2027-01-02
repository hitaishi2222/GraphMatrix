"""2-D surface fitting: Gaussian peak plus a tilted plane (lmfit)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from .result import AnalysisResult, ParamRow, r_squared

SURFACE_MODELS = ("Gaussian + plane",)


def _surface_model():
    """Build the lmfit model lazily so the core import stays light."""
    from lmfit import Model

    def _gaussian_plane(x, y, amplitude, x0, y0, sigma, plane_a, plane_b, plane_c):
        gauss = amplitude * np.exp(-((x - x0) ** 2 + (y - y0) ** 2) / (2.0 * sigma**2))
        return gauss + plane_a * x + plane_b * y + plane_c

    model = Model(_gaussian_plane, independent_vars=["x", "y"])
    model.set_param_hint("sigma", min=1e-9)
    return model


def _initial_guess(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> dict[str, float]:
    # Fit a plane first, then locate the peak in the residual.
    design = np.column_stack([x, y, np.ones_like(x)])
    try:
        coeffs, *_ = np.linalg.lstsq(design, z, rcond=None)
    except np.linalg.LinAlgError:
        coeffs = np.zeros(3)
    plane_a, plane_b, plane_c = (float(c) for c in coeffs)
    residual = z - (plane_a * x + plane_b * y + plane_c)
    peak_index = int(np.argmax(residual))
    amplitude = float(residual[peak_index])
    if not math.isfinite(amplitude) or abs(amplitude) < 1e-12:
        amplitude = float(np.ptp(z)) if z.size else 1.0
    x_span = float(np.ptp(x)) or 1.0
    y_span = float(np.ptp(y)) or 1.0
    sigma = max(min(x_span, y_span) / 4.0, 1e-6)
    return {
        "amplitude": amplitude,
        "x0": float(x[peak_index]),
        "y0": float(y[peak_index]),
        "sigma": sigma,
        "plane_a": plane_a,
        "plane_b": plane_b,
        "plane_c": plane_c,
    }


def fit_surface(
    x: Sequence[float],
    y: Sequence[float],
    z: Sequence[float],
    *,
    model: str = "Gaussian + plane",
    grid_n: int = 21,
    confidence: float = 0.95,
) -> AnalysisResult:
    """Fit a Gaussian peak plus tilted plane to scattered ``(x, y, z)`` data."""
    from scipy import stats as _stats

    if model not in SURFACE_MODELS:
        raise ValueError(
            f"unknown surface model {model!r} (available: {', '.join(SURFACE_MODELS)})"
        )
    if not 0.0 < float(confidence) < 1.0:
        raise ValueError("confidence must be between 0 and 1")
    x_arr = np.asarray(x, dtype=float).reshape(-1)
    y_arr = np.asarray(y, dtype=float).reshape(-1)
    z_arr = np.asarray(z, dtype=float).reshape(-1)
    if not (x_arr.size == y_arr.size == z_arr.size):
        raise ValueError("x, y and z must have the same length")
    mask = np.isfinite(x_arr) & np.isfinite(y_arr) & np.isfinite(z_arr)
    x_arr, y_arr, z_arr = x_arr[mask], y_arr[mask], z_arr[mask]
    result = AnalysisResult(kind="surface_fit", title="Surface Fit — Gaussian + plane")
    n = int(x_arr.size)
    if n < 7:
        result.notes = "Need at least 7 finite surface points."
        return result
    if np.ptp(x_arr) <= 0 or np.ptp(y_arr) <= 0:
        result.notes = "Surface fit needs a non-degenerate X/Y domain."
        return result

    from lmfit import Parameters

    lm_model = _surface_model()
    params = Parameters()
    guess = _initial_guess(x_arr, y_arr, z_arr)
    params.add("amplitude", value=guess["amplitude"])
    params.add("x0", value=guess["x0"])
    params.add("y0", value=guess["y0"])
    params.add("sigma", value=guess["sigma"], min=1e-9)
    params.add("plane_a", value=guess["plane_a"])
    params.add("plane_b", value=guess["plane_b"])
    params.add("plane_c", value=guess["plane_c"])
    fit = lm_model.fit(z_arr, params, x=x_arr, y=y_arr)

    z_obs_fit = np.asarray(fit.eval(x=x_arr, y=y_arr), dtype=float)
    residuals = z_arr - z_obs_fit
    r2 = float(r_squared(z_arr, z_obs_fit))
    rmse = float(np.sqrt(np.mean(residuals**2)))
    dof = max(n - len(fit.params), 1)
    tcrit = float(_stats.t.ppf(0.5 + float(confidence) / 2.0, dof))
    ci_label = f"CI{round(float(confidence) * 100)}"

    result.parameters = []
    for name in (
        "amplitude",
        "x0",
        "y0",
        "sigma",
        "plane_a",
        "plane_b",
        "plane_c",
    ):
        par = fit.params.get(name)
        if par is None:
            continue
        value = float(par.value)
        stderr = par.stderr
        if stderr is None or not math.isfinite(float(stderr)):
            ci = float("nan")
            stderr_value = None
        else:
            stderr_value = float(stderr)
            ci = float(tcrit * stderr_value)
        result.parameters.append(ParamRow(name, value, stderr_value, ci95=ci))

    # Confidence band on the fit grid via lmfit's parameter covariance.
    gx = np.linspace(float(x_arr.min()), float(x_arr.max()), max(2, int(grid_n)))
    gy = np.linspace(float(y_arr.min()), float(y_arr.max()), max(2, int(grid_n)))
    gxx, gyy = np.meshgrid(gx, gy)
    z_fit = np.asarray(fit.eval(x=gxx, y=gyy), dtype=float)
    z_score = float(_stats.norm.ppf(0.5 + float(confidence) / 2.0))
    try:
        z_ci = np.asarray(
            fit.eval_uncertainty(sigma=z_score, x=gxx, y=gyy), dtype=float
        )
        z_ci = np.abs(np.asarray(z_ci, dtype=float)).reshape(gxx.shape)
        if not np.all(np.isfinite(z_ci)):
            z_ci = np.where(np.isfinite(z_ci), z_ci, 0.0)
    except Exception:  # noqa: BLE001 - fall back to parameter-only band
        z_ci = np.zeros_like(z_fit)

    ci95 = float(
        tcrit * float(np.std(residuals, ddof=1)) / math.sqrt(max(n, 1))
        if n > 1
        else 0.0
    )
    signs = np.sign(residuals)
    surface = {
        "x": gx,
        "y": gy,
        "z_fit": np.asarray(z_fit, dtype=float),
        "z_ci": np.asarray(z_ci, dtype=float),
        "residuals": np.asarray(residuals, dtype=float),
        "residual_signs": [int(v) for v in signs.tolist()],
        "n": n,
        "model": model,
        "r2": r2,
        "rmse": rmse,
        "ci": ci95,
        "obs_x": np.asarray(x_arr, dtype=float),
        "obs_y": np.asarray(y_arr, dtype=float),
        "obs_z": np.asarray(z_arr, dtype=float),
    }
    result.surfaces["fit"] = surface
    result.summary = {
        "R²": r2,
        "RMSE": rmse,
        "N": float(n),
        "CI95": ci95,
        "Confidence": float(confidence),
        "Degrees of freedom": float(dof),
    }
    result.summary[f"{ci_label} t"] = float(tcrit)
    result.notes = f"Gaussian + plane fit with {n} points; R²={r2:.4g}, RMSE={rmse:.4g}"
    return result


def surface_fit_data(
    x: Sequence[float],
    y: Sequence[float],
    z: Sequence[float],
    model: str = "Gaussian + plane",
    *,
    grid_n: int = 21,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Return the plotting/snapshot grid dict for a surface fit."""
    result = fit_surface(x, y, z, model=model, grid_n=grid_n, confidence=confidence)
    surface = result.surfaces.get("fit")
    if surface is None:
        return {
            "x": np.asarray([], dtype=float),
            "y": np.asarray([], dtype=float),
            "z_fit": np.zeros((0, 0), dtype=float),
            "z_ci": np.zeros((0, 0), dtype=float),
            "residuals": np.asarray([], dtype=float),
            "residual_signs": [],
            "n": 0,
            "model": model,
            "r2": 0.0,
            "rmse": 0.0,
            "ci": 0.0,
            "summary": dict(result.summary),
        }
    out = dict(surface)
    out["summary"] = dict(result.summary)
    out["parameters"] = list(result.parameters)
    return out


__all__ = ["SURFACE_MODELS", "fit_surface", "surface_fit_data"]
