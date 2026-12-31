"""Nonlinear curve fitting via lmfit.

`fit_model` builds a model from :data:`MODELS`, guesses initial parameters (or uses
the caller's), fits, and returns an :class:`AnalysisResult` with parameters ±
standard error, goodness-of-fit, and the fitted curve — GraphMatrix's answer to Origin's
NLFit, backed by lmfit.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from ...log import get_logger
from .result import AnalysisResult, ParamRow, r_squared

log = get_logger(__name__)

# (function, [param names], [default values])
_MODEL_SPECS: dict[str, tuple[Callable[..., np.ndarray], list[str], list[float]]] = {}


def _register(
    name: str, func: Callable[..., np.ndarray], params: list[str], defaults: list[float]
) -> None:
    _MODEL_SPECS[name] = (func, params, defaults)


def _gaussian(x, amplitude, center, sigma):
    return amplitude * np.exp(-((x - center) ** 2) / (2 * sigma**2))


def _lorentzian(x, amplitude, center, gamma):
    return amplitude * gamma**2 / ((x - center) ** 2 + gamma**2)


def _pseudo_voigt(x, amplitude, center, fwhm, eta):
    """Pseudo-Voigt profile: a Gaussian/Lorentzian mixture sharing FWHM.

    ``eta`` is the Lorentzian fraction (0 = pure Gaussian, 1 = pure Lorentzian).
    """
    eta = np.clip(eta, 0.0, 1.0)
    sigma = fwhm / (2.0 * np.sqrt(2.0 * np.log(2.0)))
    gamma = fwhm / 2.0
    gaussian = np.exp(-((x - center) ** 2) / (2.0 * sigma**2))
    lorentzian = gamma**2 / ((x - center) ** 2 + gamma**2)
    return amplitude * ((1.0 - eta) * gaussian + eta * lorentzian)


def _exponential_decay(x, amplitude, decay, offset):
    return amplitude * np.exp(-x / decay) + offset


def _exponential_growth(x, amplitude, rate, offset):
    return amplitude * np.exp(rate * x) + offset


def _sinusoid(x, amplitude, frequency, phase, offset):
    return amplitude * np.sin(2 * np.pi * frequency * x + phase) + offset


def _power_law(x, amplitude, exponent):
    return amplitude * np.power(np.abs(x), exponent)


def _sigmoid(x, amplitude, center, width, offset):
    return amplitude / (1 + np.exp(-(x - center) / width)) + offset


def _step(x, amplitude, center, sigma):
    return amplitude * 0.5 * (1 + np.tanh((x - center) / sigma))


def _log_normal(x, amplitude, center, sigma):
    x = np.where(x <= 0, 1e-12, x)
    return amplitude * np.exp(-((np.log(x) - center) ** 2) / (2 * sigma**2))


_register("Gaussian", _gaussian, ["amplitude", "center", "sigma"], [1.0, 0.0, 1.0])
_register("Lorentzian", _lorentzian, ["amplitude", "center", "gamma"], [1.0, 0.0, 1.0])
_register(
    "Pseudo-Voigt",
    _pseudo_voigt,
    ["amplitude", "center", "fwhm", "eta"],
    [1.0, 0.0, 1.0, 0.5],
)
_register(
    "Exponential Decay",
    _exponential_decay,
    ["amplitude", "decay", "offset"],
    [1.0, 1.0, 0.0],
)
_register(
    "Exponential Growth",
    _exponential_growth,
    ["amplitude", "rate", "offset"],
    [1.0, 0.1, 0.0],
)
_register(
    "Sinusoid",
    _sinusoid,
    ["amplitude", "frequency", "phase", "offset"],
    [1.0, 1.0, 0.0, 0.0],
)
_register("Power Law", _power_law, ["amplitude", "exponent"], [1.0, 1.0])
_register(
    "Sigmoid",
    _sigmoid,
    ["amplitude", "center", "width", "offset"],
    [1.0, 0.0, 1.0, 0.0],
)
_register("Step", _step, ["amplitude", "center", "sigma"], [1.0, 0.0, 1.0])
_register("Log-Normal", _log_normal, ["amplitude", "center", "sigma"], [1.0, 0.0, 1.0])


def available_models() -> list[str]:
    return sorted(_MODEL_SPECS)


def _positive(value: float, floor: float = 1e-6) -> float:
    return value if value > floor else floor


def _sorted_xy(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(x, kind="stable")
    return x[order], y[order]


def _half_width(xs: np.ndarray, ys: np.ndarray, peak_index: int, level: float) -> float:
    """Width between the two crossings of ``level`` around ``peak_index``."""
    left = peak_index
    while left > 0 and ys[left - 1] >= level:
        left -= 1
    right = peak_index
    while right < ys.size - 1 and ys[right + 1] >= level:
        right += 1
    width = float(xs[right] - xs[left])
    if not np.isfinite(width) or width <= 0:
        span = float(xs[-1] - xs[0]) if xs.size > 1 else 1.0
        width = max(span / 10.0, 1e-6)
    return width


def _initial_guesses(model_name: str, x: np.ndarray, y: np.ndarray) -> dict[str, float]:
    """Data-aware starting parameters for the built-in nonlinear models.

    The fixed defaults (Gaussian at x=0, width=1, ...) left fits stalled on
    real data whose peak was elsewhere or much narrower. Estimate positions
    and scales from the observed range instead; a caller's ``p0`` still wins.
    """
    if x.size < 2:
        return {}
    xs, ys = _sorted_xy(x, y)
    span = float(xs[-1] - xs[0])
    if not np.isfinite(span) or span <= 0:
        span = 1.0
    y_min = float(np.min(ys))
    y_max = float(np.max(ys))
    y_range = y_max - y_min
    if not np.isfinite(y_range) or y_range <= 0:
        y_range = max(abs(y_max), 1.0)
    if model_name in ("Gaussian", "Lorentzian", "Pseudo-Voigt"):
        peak = int(np.argmax(ys))
        baseline = y_min
        peak_height = y_max - baseline
        if peak_height <= 1e-12:
            peak = int(np.argmin(ys))
            baseline = y_max
            peak_height = y_min - baseline
            amplitude = peak_height
        else:
            amplitude = peak_height
        level = baseline + 0.5 * peak_height
        width = _half_width(xs, ys, peak, level)
        center = float(xs[peak])
        if model_name == "Gaussian":
            return {
                "amplitude": _positive(abs(amplitude), 1e-6)
                * (1.0 if amplitude >= 0 else -1.0),
                "center": center,
                "sigma": _positive(width / 2.3548, span / 500.0),
            }
        if model_name == "Pseudo-Voigt":
            return {
                "amplitude": _positive(abs(amplitude), 1e-6)
                * (1.0 if amplitude >= 0 else -1.0),
                "center": center,
                "fwhm": _positive(width, span / 500.0),
                "eta": 0.5,
            }
        return {
            "amplitude": _positive(abs(amplitude), 1e-6)
            * (1.0 if amplitude >= 0 else -1.0),
            "center": center,
            "gamma": _positive(width / 2.0, span / 500.0),
        }

    if model_name == "Step":
        # The step is where the signal changes fastest.
        slope = np.diff(ys) / np.where(np.diff(xs) != 0, np.diff(xs), 1.0)
        if slope.size:
            center = float(
                0.5
                * (
                    xs[int(np.argmax(np.abs(slope)))]
                    + xs[int(np.argmax(np.abs(slope))) + 1]
                )
            )
        else:
            center = float(xs[0])
        amplitude = y_max - y_min
        if abs(ys[-1] - ys[0]) > 1e-12:
            amplitude = float(ys[-1] - ys[0])
        return {
            "amplitude": amplitude if abs(amplitude) > 1e-9 else 1.0,
            "center": center,
            "sigma": _positive(span / 10.0, span / 500.0),
        }

    if model_name in ("Exponential Decay", "Exponential Growth"):
        offset = float(np.min(ys))
        amplitude = float(ys[0] - offset)
        if abs(amplitude) < 1e-9:
            amplitude = float(ys[-1] - offset)
        if abs(amplitude) < 1e-9:
            amplitude = y_range
        if model_name == "Exponential Decay":
            return {
                "amplitude": amplitude,
                "decay": _positive(span / 3.0, span / 500.0),
                "offset": offset,
            }
        low = ys[0] - offset
        high = ys[-1] - offset
        if low != 0 and high / low > 0:
            rate = float(np.log(high / low) / span)
        else:
            rate = 0.1 / span
        if abs(rate) < 1e-6:
            rate = 0.1 / span
        return {"amplitude": amplitude, "rate": rate, "offset": offset}

    if model_name == "Sinusoid":
        detrended = ys - float(np.mean(ys))
        frequency = 1.0 / span
        if detrended.size >= 4:
            dx = float(np.mean(np.diff(xs)))
            if dx > 0:
                freqs = np.fft.rfftfreq(detrended.size, d=dx)
                spectrum = np.abs(np.fft.rfft(detrended))
                if spectrum.size > 1:
                    k = int(np.argmax(spectrum[1:]) + 1)
                    if freqs[k] > 0 and np.isfinite(freqs[k]):
                        frequency = float(freqs[k])
        return {
            "amplitude": max(y_range / 2.0, 1e-6),
            "frequency": _positive(frequency, 1.0 / max(span, 1e-6)),
            "phase": 0.0,
            "offset": float(np.mean(ys)),
        }

    if model_name == "Power Law":
        positive = (xs > 0) & (ys > 0)
        if int(np.count_nonzero(positive)) >= 2:
            px, py = xs[positive], ys[positive]
            coeffs = np.polyfit(np.log(px), np.log(py), 1)
            exponent = float(coeffs[0])
            amplitude = float(np.exp(coeffs[1]))
            if np.isfinite(exponent) and np.isfinite(amplitude) and amplitude > 0:
                return {"amplitude": amplitude, "exponent": exponent}
        scale = _positive(float(np.mean(np.abs(xs))), 1.0)
        amplitude = _positive(float(np.mean(np.abs(ys))) / scale, 1e-6)
        return {"amplitude": amplitude, "exponent": 1.0}

    if model_name == "Sigmoid":
        offset = float(ys[0])
        amplitude = float(ys[-1] - ys[0])
        if abs(amplitude) < 1e-9:
            amplitude = y_range
        mid = offset + 0.5 * amplitude
        center = float(xs[int(np.argmin(np.abs(ys - mid)))])
        # 10-90% transition width is ~4.39 * the logistic width.
        low_level = offset + 0.1 * amplitude
        high_level = offset + 0.9 * amplitude
        try:
            left = float(
                np.interp(
                    low_level,
                    ys if amplitude > 0 else ys[::-1],
                    xs if amplitude > 0 else xs[::-1],
                )
            )
            right = float(
                np.interp(
                    high_level,
                    ys if amplitude > 0 else ys[::-1],
                    xs if amplitude > 0 else xs[::-1],
                )
            )
            width = abs(right - left) / 4.394
        except Exception:  # noqa: BLE001 - non-monotonic data: use a safe span
            width = span / 10.0
        if not np.isfinite(width) or width <= 0:
            width = span / 10.0
        return {
            "amplitude": amplitude,
            "center": center,
            "width": _positive(width, span / 500.0),
            "offset": offset,
        }

    if model_name == "Log-Normal":
        positive = xs > 0
        if int(np.count_nonzero(positive)) >= 2:
            px, py = xs[positive], ys[positive]
            peak = int(np.argmax(py))
            center = float(np.log(px[peak]))
            amplitude = float(py[peak])
            half = 0.5 * (float(py[peak]) + float(np.min(py)))
            if py[peak] > half:
                left = px[: peak + 1][py[: peak + 1] >= half]
                right = px[peak:][py[peak:] >= half]
                if left.size and right.size and left[0] > 0 and right[-1] > 0:
                    width_log = float(np.log(right[-1]) - np.log(left[0]))
                else:
                    width_log = float(np.log(px[-1] / px[0])) / 3.0
            else:
                width_log = float(np.log(px[-1] / px[0])) / 3.0
            sigma = _positive(abs(width_log) / 2.3548, 0.01)
            return {
                "amplitude": _positive(abs(amplitude), 1e-6),
                "center": center,
                "sigma": sigma,
            }
        return {
            "amplitude": max(y_max, 1e-6),
            "center": 0.0,
            "sigma": 1.0,
        }

    return {}


def fit_model(
    model_name: str,
    x: Sequence[float],
    y: Sequence[float],
    *,
    yerr: Sequence[float] | None = None,
    p0: dict[str, float] | None = None,
    x_min: float | None = None,
    x_max: float | None = None,
    loss: str = "linear",
    max_nfev: int | None = None,
) -> AnalysisResult:
    """Fit ``model_name`` to ``(x, y)``.

    ``x_min``/``x_max`` restrict the fit to a numeric X window (open ends allowed)
    — the dialog equivalent of dragging a region, per the M10 decision to scope
    fits by *numeric bounds*. ``yerr`` is filtered with the same finite/window
    mask as the data. Initial guesses are derived from the data's shape unless
    ``p0`` supplies explicit starting values.
    """
    import lmfit

    raw_x = np.asarray(x, float)
    raw_y = np.asarray(y, float)
    if raw_x.ndim != 1 or raw_y.ndim != 1 or raw_x.size != raw_y.size:
        raise ValueError(
            "x and y must be 1-D with the same length, got shapes "
            f"{raw_x.shape} and {raw_y.shape}"
        )
    raw_err = None
    if yerr is not None:
        raw_err = np.asarray(yerr, float)
        if raw_err.ndim != 1 or raw_err.size != raw_x.size:
            raise ValueError(
                "yerr must be 1-D with the same length as x and y, got shape "
                f"{raw_err.shape}"
            )

    if x_min is not None and x_max is not None and x_min > x_max:
        x_min, x_max = x_max, x_min
    mask = np.isfinite(raw_x) & np.isfinite(raw_y)
    if raw_err is not None:
        mask &= np.isfinite(raw_err)
    if x_min is not None:
        mask &= raw_x >= x_min
    if x_max is not None:
        mask &= raw_x <= x_max
    x = raw_x[mask]
    y = raw_y[mask]
    result = AnalysisResult(kind="fit", title=f"Nonlinear Fit — {model_name}")

    if model_name not in _MODEL_SPECS:
        result.notes = (
            f"Unknown model {model_name!r}. Known: {', '.join(available_models())}"
        )
        return result

    func, param_names, defaults = _MODEL_SPECS[model_name]
    if x.size < len(param_names) + 1:
        result.notes = "Not enough data points for this model."
        return result

    model = lmfit.Model(func, independent_vars=["x"])
    params = model.make_params()
    guesses = _initial_guesses(model_name, x, y)
    for name in param_names:
        value = guesses.get(name, defaults[param_names.index(name)])
        if p0 and name in p0:
            value = p0[name]
        params[name].set(value=float(value))
    if model_name == "Pseudo-Voigt":
        # eta is a mixing fraction, not an unbounded width.
        eta = float(params["eta"].value)
        params["eta"].set(value=max(0.0, min(1.0, eta)), min=0.0, max=1.0)
        if float(params["fwhm"].value) <= 0:
            params["fwhm"].set(value=1.0, min=1e-12)

    weights = None
    if raw_err is not None:
        ye = raw_err[mask]
        ye = np.where(ye == 0, np.nan, ye)
        weights = 1.0 / ye

    loss_aliases = {
        "least-squares": "linear",
        "least_squares": "linear",
        "least squares": "linear",
        "linear": "linear",
        "l2": "linear",
        "none": "linear",
        "soft_l1": "soft_l1",
        "soft-l1": "soft_l1",
        "soft l1": "soft_l1",
        "softl1": "soft_l1",
        "huber": "huber",
        "cauchy": "cauchy",
        "arctan": "arctan",
        "arctangent": "arctan",
    }
    loss_key = str(loss or "linear").strip().lower()
    canonical_loss = loss_aliases.get(loss_key, loss_key)
    if canonical_loss not in {"linear", "soft_l1", "huber", "cauchy", "arctan"}:
        result.notes = (
            f"Unknown loss {loss!r}; available: linear, soft_l1, huber, cauchy, arctan"
        )
        return result
    fit_kwargs: dict[str, Any] = {}
    if canonical_loss != "linear":
        fit_kwargs["method"] = "least_squares"
        fit_kwargs["fit_kws"] = {"loss": canonical_loss}
    if max_nfev is not None:
        try:
            limit = int(max_nfev)
        except (TypeError, ValueError):
            limit = None
        if limit is not None and limit > 0:
            fit_kwargs["max_nfev"] = limit

    try:
        fit = model.fit(y, params, x=x, weights=weights, **fit_kwargs)
    except Exception as exc:  # noqa: BLE001 - report fit failures to the user
        result.notes = f"Fit failed: {exc}"
        return result

    y_fit = fit.best_fit
    result.parameters = [
        ParamRow(
            name,
            float(fit.params[name].value),
            None if fit.params[name].stderr is None else float(fit.params[name].stderr),
        )
        for name in param_names
    ]
    r2 = float(getattr(fit, "rsquared", r_squared(y, y_fit)))
    result.summary = {
        "R²": r2,
        "Reduced χ²": float(fit.redchi),
        "χ²": float(fit.chisqr),
        "AIC": float(fit.aic),
        "BIC": float(fit.bic),
        "N": float(x.size),
    }
    result.summary["Loss"] = canonical_loss
    if max_nfev is not None:
        result.summary["Max iterations"] = float(max_nfev)
        result.summary["Iterations"] = float(getattr(fit, "nfev", 0) or 0)
    if x_min is not None or x_max is not None:
        result.summary["Fit region"] = (
            f"{x_min if x_min is not None else '−∞'} ≤ x ≤ "
            f"{x_max if x_max is not None else '∞'}"
        )
    xs = np.linspace(x.min(), x.max(), 400)
    params = {name: fit.params[name].value for name in param_names}
    result.curves["Fit"] = (xs, func(xs, **params))
    # Confidence band (±1 sigma) when lmfit can provide the uncertainty.
    try:
        dely = fit.eval_uncertainty(x=xs, sigma=1.0)
        result.curves["Fit +1σ"] = (xs, func(xs, **params) + np.asarray(dely))
        result.curves["Fit -1σ"] = (xs, func(xs, **params) - np.asarray(dely))
    except Exception as exc:  # noqa: BLE001 - not every model has one
        log.debug("no confidence band for this model: %s", exc)
    result.curves["Residuals"] = (x, y - y_fit)
    notes = "Parameters: " + ", ".join(
        f"{p.name}={p.value:.5g}" + (f"±{p.error:.3g}" if p.error else "")
        for p in result.parameters
    )
    warnings: list[str] = []
    if not bool(getattr(fit, "success", True)):
        message = str(getattr(fit, "message", "") or "convergence failed")
        warnings.append(f"fit did not converge ({message})")
    if not np.isfinite(r2) or r2 < 0:
        warnings.append(f"poor fit (R² = {r2:.4g}); check the model or initial guesses")
    if warnings:
        notes = "WARNING: " + "; ".join(warnings) + ". " + notes
    result.notes = notes
    return result


def fit_custom(
    func: Callable[..., np.ndarray],
    param_names: Sequence[str],
    x: Sequence[float],
    y: Sequence[float],
    *,
    p0: dict[str, float] | None = None,
    x_min: float | None = None,
    x_max: float | None = None,
) -> AnalysisResult:
    """Fit a caller-supplied model function."""
    _MODEL_SPECS["__custom__"] = (func, list(param_names), [1.0] * len(param_names))
    try:
        return fit_model("__custom__", x, y, p0=p0, x_min=x_min, x_max=x_max)
    finally:
        _MODEL_SPECS.pop("__custom__", None)


__all__ = ["MODELS", "available_models", "fit_custom", "fit_model"]
MODELS = list(_MODEL_SPECS)
