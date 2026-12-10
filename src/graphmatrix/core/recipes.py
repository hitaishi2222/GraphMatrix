"""Analysis recipes: a saved, re-runnable analysis operation.

A recipe records *what* to compute (fit model, peak settings, signal operation, …)
but not the data. ``run_recipe`` applies it to any (x, y) pair — the mechanism behind
"re-run this analysis on the next dataset", and the unit of work in batch pipelines.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .analysis import (
    deconvolution,
    descriptive,
    digitize,
    fitting,
    peaks,
    ranged,
    regression,
    signal,
)
from .analysis.result import AnalysisResult

RECIPE_FORMAT = "graphmatrix-recipe"
RECIPE_VERSION = 1

# Operations that only need a single series (y) use x = None.
OPERATIONS = (
    "descriptive",
    "regression",
    "fit",
    "peaks",
    "deconvolution",
    "signal",
    "slope",
    "digitize",
)


@dataclass
class Recipe:
    operation: str
    params: dict[str, Any] = field(default_factory=dict)
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": RECIPE_FORMAT,
            "version": RECIPE_VERSION,
            "operation": self.operation,
            "params": self.params,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Recipe:
        if payload.get("format") not in (None, RECIPE_FORMAT):
            raise ValueError(
                f"not a GraphMatrix recipe (format={payload.get('format')!r})"
            )
        operation = payload.get("operation")
        if operation not in OPERATIONS:
            raise ValueError(f"unknown recipe operation {operation!r}")
        return cls(operation, dict(payload.get("params", {})), payload.get("label", ""))

    @property
    def name(self) -> str:
        return self.label or self.operation


def run_recipe(
    recipe: Recipe, x: Sequence[float] | None, y: Sequence[float]
) -> AnalysisResult:
    op = recipe.operation
    p = recipe.params
    if op == "descriptive":
        return descriptive.summarize(y)
    if op == "regression":
        x_min = p.get("x_min", None)
        x_max = p.get("x_max", None)
        if p.get("mode", "linear") == "polynomial":
            return regression.polynomial_fit(
                x, y, degree=int(p.get("degree", 2)), x_min=x_min, x_max=x_max
            )
        return regression.linear_fit(x, y, x_min=x_min, x_max=x_max)
    if op == "fit":
        return fitting.fit_model(
            p.get("model", "Gaussian"), x, y, x_min=p.get("x_min"), x_max=p.get("x_max")
        )
    if op == "peaks":
        return peaks.find_peaks_result(
            x,
            y,
            prominence=p.get("prominence"),
            distance=p.get("distance"),
            integrate=bool(p.get("integrate", False)),
        )
    if op == "deconvolution":
        kind = p.get("kind", "gaussian")
        centers = p.get("centers")
        if centers:
            return deconvolution.deconvolve(x, y, centers, kind=kind)
        return deconvolution.deconvolve_auto(x, y, kind=kind)
    if op == "signal":
        return signal.run_operation(
            p.get("operation", "FFT Spectrum"),
            x,
            y,
            window=int(p.get("window", 11)),
            order=int(p.get("order", 3)),
            cutoff=float(p.get("cutoff", 1.0)),
            points=int(p.get("points", 200)),
            lam=float(p.get("lam", 1e5)),
            baseline_method=p.get("baseline_method"),
        )
    if op == "slope":
        return ranged.slope_between(x, y, p.get("x0"), p.get("x1"))
    if op == "digitize":
        # x/y are unused: the input is an image named in the params.
        return digitize.digitize_curve(
            p.get("image_path", p.get("image")),
            x_anchors=p["x_anchors"],
            y_anchors=p["y_anchors"],
            threshold=float(p.get("threshold", 0.5)),
            invert=bool(p.get("invert", False)),
            color=p.get("color"),
            tolerance=float(p.get("tolerance", 0.12)),
            x_start=p.get("x_start"),
            x_end=p.get("x_end"),
            aggregate=p.get("aggregate", "median"),
            x_scale=p.get("x_scale", "linear"),
            y_scale=p.get("y_scale", "linear"),
        )
    raise ValueError(f"unknown recipe operation {op!r}")


def save_recipe(recipe: Recipe, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(json.dumps(recipe.to_dict(), indent=2), encoding="utf-8")
    return path


def load_recipe(path: str | Path) -> Recipe:
    return Recipe.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


__all__ = [
    "OPERATIONS",
    "RECIPE_FORMAT",
    "Recipe",
    "load_recipe",
    "run_recipe",
    "save_recipe",
]
