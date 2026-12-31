"""Linear, polynomial, and multiple linear regression."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy import stats

from .result import AnalysisResult, ParamRow, r_squared


def _clean_xy(x: Sequence[float], y: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    if x is None or y is None:
        raise ValueError("x and y are both required")
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if x.ndim != 1 or y.ndim != 1 or x.size != y.size:
        raise ValueError(
            f"x and y must be 1-D with the same length, got shapes {x.shape} and {y.shape}"
        )
    mask = np.isfinite(x) & np.isfinite(y)
    return x[mask], y[mask]


def _window(
    x: np.ndarray, y: np.ndarray, x_min: float | None, x_max: float | None
) -> tuple[np.ndarray, np.ndarray]:
    """Restrict to ``x_min <= x <= x_max`` (numeric bounds, open ends allowed)."""
    if x_min is None and x_max is None:
        return x, y
    if x_min is not None and x_max is not None and x_min > x_max:
        x_min, x_max = x_max, x_min
    mask = np.ones(x.size, bool)
    if x_min is not None:
        mask &= x >= x_min
    if x_max is not None:
        mask &= x <= x_max
    return x[mask], y[mask]


def linear_fit(
    x: Sequence[float],
    y: Sequence[float],
    *,
    x_min: float | None = None,
    x_max: float | None = None,
    confidence: float = 0.95,
    through_origin: bool = False,
) -> AnalysisResult:
    x, y = _clean_xy(x, y)
    x, y = _window(x, y, x_min, x_max)
    result = AnalysisResult(kind="regression", title="Linear Regression")
    if x_min is not None and x_max is not None and x_min > x_max:
        x_min, x_max = x_max, x_min
    if x.size < 2:
        result.notes = "Need at least two points."
        return result
    if not 0.0 < float(confidence) < 1.0:
        raise ValueError("confidence must be between 0 and 1")
    cl = float(confidence)

    n = x.size
    if through_origin:
        denom = float(np.sum(x * x))
        slope = float(np.sum(x * y) / denom) if denom > 0 else 0.0
        intercept = 0.0
        y_fit = slope * x
        residuals = y - y_fit
        df = max(n - 1, 1)
        residual_var = float(np.sum(residuals**2)) / df
        slope_err = float(np.sqrt(residual_var / denom)) if denom > 0 else 0.0
        intercept_err = 0.0
        sst = float(np.sum((y - float(np.mean(y))) ** 2))
        r2 = 1.0 - float(np.sum(residuals**2)) / sst if sst > 0 else 0.0
        r = float(np.sign(slope) * np.sqrt(max(0.0, r2)))
        if slope_err > 0:
            t_stat = slope / slope_err
            p = float(2.0 * stats.t.sf(abs(t_stat), df))
        else:
            p = 0.0 if abs(slope) > 0 else 1.0
        r_sq = r2
    else:
        slope, intercept, r, p, stderr = stats.linregress(x, y)
        y_fit = slope * x + intercept
        df = max(n - 2, 1)
        residuals = y - y_fit
        sxx = float(np.sum((x - float(np.mean(x))) ** 2)) or 1.0
        residual_var = float(np.sum(residuals**2)) / df
        intercept_err = float(
            np.sqrt(residual_var * (1.0 / n + float(np.mean(x)) ** 2 / sxx))
        )
        slope_err = float(stderr)
        r_sq = float(r * r)
    tcrit = float(stats.t.ppf(0.5 + cl / 2.0, df))
    confidence_label = f"{cl:.0%}"
    result.parameters = [
        ParamRow("Slope", float(slope), slope_err),
        ParamRow("Intercept", float(intercept), intercept_err),
    ]
    result.summary = {
        "R": float(r),
        "R²": float(r_sq),
        "Adj R²": (
            1 - (1 - r_sq) * (n - 1) / (n - 2)
            if n > 2 and not through_origin
            else float("nan")
        ),
        "Slope StdErr": slope_err,
        "p-value": float(p),
        "N": float(n),
        "Confidence": cl,
        f"Slope {confidence_label} CI ±": tcrit * slope_err,
        f"Intercept {confidence_label} CI ±": tcrit * intercept_err,
    }
    if through_origin:
        result.summary["Fit"] = "Through origin"
    if x_min is not None or x_max is not None:
        result.summary["Fit region"] = (
            f"{x_min if x_min is not None else '−∞'} ≤ x ≤ {x_max if x_max is not None else '∞'}"
        )
    result.curves["Fit"] = (x, y_fit)
    result.notes = f"y = {slope:.6g}·x + {intercept:.6g}"
    return result


def polynomial_fit(
    x: Sequence[float],
    y: Sequence[float],
    degree: int = 2,
    *,
    x_min: float | None = None,
    x_max: float | None = None,
) -> AnalysisResult:
    x, y = _clean_xy(x, y)
    x, y = _window(x, y, x_min, x_max)
    result = AnalysisResult(
        kind="regression", title=f"Polynomial Regression (deg {degree})"
    )
    if x_min is not None and x_max is not None and x_min > x_max:
        x_min, x_max = x_max, x_min
    if x.size <= degree:
        result.notes = "Not enough points for this degree."
        return result

    coeffs = np.polyfit(x, y, degree)
    poly = np.poly1d(coeffs)
    y_fit = poly(x)
    xs = np.linspace(x.min(), x.max(), 400)
    result.parameters = [
        ParamRow(f"c{degree - i}", float(c)) for i, c in enumerate(coeffs)
    ]
    result.summary = {
        "R²": r_squared(y, y_fit),
        "RMSE": float(np.sqrt(np.mean((y - y_fit) ** 2))),
        "Degree": float(degree),
        "N": float(x.size),
    }
    if x_min is not None or x_max is not None:
        result.summary["Fit region"] = (
            f"{x_min if x_min is not None else '−∞'} ≤ x ≤ {x_max if x_max is not None else '∞'}"
        )
    result.curves["Fit"] = (xs, poly(xs))
    result.notes = "y = " + " + ".join(
        f"{c:.6g}·x^{degree - i}" for i, c in enumerate(coeffs)
    )
    return result


def multiple_regression(
    X: np.ndarray, y: Sequence[float], names: Sequence[str]
) -> AnalysisResult:
    X = np.asarray(X, float)
    y = np.asarray(y, float)
    names = list(names)
    result = AnalysisResult(kind="regression", title="Multiple Linear Regression")
    A = np.column_stack([np.ones(X.shape[0]), X])
    labels = ["Intercept", *names]

    coeffs, *_ = np.linalg.lstsq(A, y, rcond=None)
    y_fit = A @ coeffs
    n, k = A.shape
    residuals = y - y_fit
    dof = max(n - k, 1)
    sigma2 = float(np.sum(residuals**2) / dof)
    try:
        cov = sigma2 * np.linalg.inv(A.T @ A)
        errors = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        errors = np.full(k, np.nan)

    r2 = r_squared(y, y_fit)
    n_terms = X.shape[1]
    result.parameters = [
        ParamRow(lbl, float(c), float(e))
        for lbl, c, e in zip(labels, coeffs, errors, strict=False)
    ]
    result.summary = {
        "R²": r2,
        "Adj R²": 1 - (1 - r2) * (n - 1) / dof,
        "RMSE": float(np.sqrt(np.mean(residuals**2))),
        "N": float(n),
        "Predictors": float(n_terms),
    }
    result.curves["Residuals"] = (y_fit, residuals)
    return result


__all__ = ["linear_fit", "multiple_regression", "polynomial_fit"]
