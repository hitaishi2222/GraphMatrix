"""Analysis recipes: saved, validated, re-runnable analysis workflows.

Version 1 recipes (single operation) remain supported through :class:`Recipe` and
:func:`run_recipe`.  Version 2 :class:`RecipeDocument` recipes bundle an ordered
list of typed steps, a data source/range, validation, progress/cancel support,
batch execution, provenance and a reproduce command.
"""

from __future__ import annotations

import copy
import json
import math
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .analysis.result import AnalysisResult
from .model import Column, ColumnType

RECIPE_FORMAT = "graphmatrix-recipe"
RECIPE_VERSION = 1
RECIPE_DOCUMENT_VERSION = 2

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

TOOL_ALIASES = {
    "linear": "linear",
    "linear_fit": "linear",
    "linear regression": "linear",
    "regression": "regression",
    "fit": "fit",
    "nls": "fit",
    "nonlinear_fit": "fit",
    "peaks": "peaks",
    "peak": "peaks",
    "describe": "descriptive",
    "descriptive": "descriptive",
    "stats": "descriptive",
    "slope": "slope",
    "surface_fit": "surface_fit",
    "surface": "surface_fit",
    "surface fit": "surface_fit",
    "signal": "signal",
    "signals": "signal",
    "smooth": "signal",
    "deconvolution": "deconvolution",
    "deconv": "deconvolution",
    "digitize": "digitize",
}

SUPPORTED_TOOLS = tuple(sorted(set(TOOL_ALIASES.values())))


def _normalize_tool(tool: str) -> str:
    key = str(tool or "").strip().lower()
    key = re.sub(r"[\s\-]+", "_", key)
    key = key.replace("_", " ")
    # Try the raw normalized token first, then the underscored alias map.
    candidate = str(tool or "").strip().lower()
    if candidate in TOOL_ALIASES:
        return TOOL_ALIASES[candidate]
    if key in TOOL_ALIASES:
        return TOOL_ALIASES[key]
    under = re.sub(r"[\s\-]+", "_", candidate)
    if under in TOOL_ALIASES:
        return TOOL_ALIASES[under]
    if under in ("linear", "regression", "fit", "peaks", "descriptive", "slope"):
        return under
    return ""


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


@dataclass
class RecipeStep:
    tool: str
    params: dict[str, Any] = field(default_factory=dict)
    label: str = ""
    id: str = ""

    def __post_init__(self) -> None:
        self.tool = str(self.tool or "")
        if not self.id:
            self.id = (
                re.sub(r"[^A-Za-z0-9_]+", "_", self.tool or "step").strip("_") or "step"
            )
        if not self.label:
            self.label = str(self.tool or "Step").replace("_", " ").title()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "label": self.label,
            "params": copy.deepcopy(self.params),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RecipeStep:
        return cls(
            payload.get("tool", payload.get("operation", "")),
            dict(payload.get("params", {}) or {}),
            str(payload.get("label", "") or ""),
            str(payload.get("id", "") or ""),
        )


@dataclass
class RecipeDocument:
    name: str = ""
    summary: str = ""
    source: str = ""
    x: str = ""
    y: str = ""
    z: str = ""
    range: dict[str, Any] = field(default_factory=dict)
    steps: list[RecipeStep] = field(default_factory=list)
    parameters: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.steps = [
            step if isinstance(step, RecipeStep) else RecipeStep.from_dict(step)
            for step in self.steps
        ]
        self.range = dict(self.range or {})
        self.parameters = dict(self.parameters or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": RECIPE_FORMAT,
            "version": RECIPE_DOCUMENT_VERSION,
            "name": self.name,
            "summary": self.summary,
            "source": self.source,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "range": copy.deepcopy(self.range),
            "steps": [step.to_dict() for step in self.steps],
            "parameters": copy.deepcopy(self.parameters),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RecipeDocument:
        if payload.get("format") not in (None, RECIPE_FORMAT):
            raise ValueError(
                f"not a GraphMatrix recipe (format={payload.get('format')!r})"
            )
        raw_version = payload.get("version", RECIPE_DOCUMENT_VERSION)
        try:
            version = int(raw_version)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid recipe version {raw_version!r}") from exc
        if version > RECIPE_DOCUMENT_VERSION:
            raise ValueError(f"unsupported recipe version {version}")
        if "steps" in payload and payload.get("steps") is not None:
            steps = [
                RecipeStep.from_dict(item)
                for item in payload.get("steps", [])
                if isinstance(item, dict)
            ]
            return cls(
                name=str(payload.get("name", "") or ""),
                summary=str(payload.get("summary", "") or ""),
                source=str(payload.get("source", "") or ""),
                x=str(payload.get("x", "") or ""),
                y=str(payload.get("y", "") or ""),
                z=str(payload.get("z", "") or ""),
                range=dict(payload.get("range", {}) or {}),
                steps=steps,
                parameters=dict(payload.get("parameters", {}) or {}),
            )
        # Legacy v1 single-operation payload converts into a one-step document.
        operation = payload.get("operation")
        if operation not in OPERATIONS:
            raise ValueError(f"unknown recipe operation {operation!r}")
        label = str(payload.get("label", "") or "")
        step = RecipeStep(
            operation,
            dict(payload.get("params", {}) or {}),
            label=label or operation.replace("_", " ").title(),
            id="step_1",
        )
        return cls(
            name=label or operation,
            summary="",
            steps=[step],
        )

    @classmethod
    def from_file(cls, path: str | Path) -> RecipeDocument:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def builtin_recipes() -> list[dict[str, Any]]:
    """The built-in recipe library: 6 cards plus 2 templates."""
    cards = [
        {
            "name": "Damped response fit",
            "summary": "4 steps · fit + stats + export",
            "steps": [
                {
                    "id": "fit",
                    "tool": "fit",
                    "label": "Damped decay fit",
                    "params": {"model": "Exponential Decay"},
                },
                {
                    "id": "describe",
                    "tool": "descriptive",
                    "label": "Summary statistics",
                    "params": {},
                },
                {
                    "id": "peaks",
                    "tool": "peaks",
                    "label": "Residual peak check",
                    "params": {"prominence": 0.05, "integrate": True},
                },
            ],
        },
        {
            "name": "Baseline + export",
            "summary": "Linear baseline correction then peak reporting.",
            "steps": [
                {
                    "id": "baseline",
                    "tool": "signal",
                    "label": "Baseline (linear)",
                    "params": {"operation": "Baseline (linear)"},
                },
                {
                    "id": "peaks",
                    "tool": "peaks",
                    "label": "Peak detection",
                    "params": {"prominence": 0.05, "integrate": True},
                },
            ],
        },
        {
            "name": "Batch descriptive stats",
            "summary": "Descriptive statistics for every selected sheet.",
            "steps": [
                {
                    "id": "describe",
                    "tool": "descriptive",
                    "label": "Descriptive statistics",
                    "params": {},
                }
            ],
        },
        {
            "name": "Calibration linear fit",
            "summary": "Linear calibration plus a descriptive residual summary.",
            "steps": [
                {
                    "id": "linear",
                    "tool": "linear",
                    "label": "Linear regression",
                    "params": {},
                },
                {
                    "id": "describe",
                    "tool": "descriptive",
                    "label": "Descriptive statistics",
                    "params": {},
                },
            ],
        },
        {
            "name": "Peak finder",
            "summary": "Detect peaks, refine centres and report height/FWHM/area.",
            "steps": [
                {
                    "id": "peaks",
                    "tool": "peaks",
                    "label": "Peak detection",
                    "params": {
                        "prominence": 0.08,
                        "distance": 6,
                        "width": 0.1,
                        "integrate": True,
                    },
                }
            ],
        },
        {
            "name": "Surface fit",
            "summary": "Fit a Gaussian peak plus tilted plane to X/Y/Z data.",
            "steps": [
                {
                    "id": "surface",
                    "tool": "surface_fit",
                    "label": "Gaussian + plane surface fit",
                    "params": {"model": "Gaussian + plane"},
                }
            ],
        },
    ]
    templates = [
        {
            "name": "Fit + report bundle",
            "summary": "Fit a curve, summarise it and produce output columns.",
            "steps": [
                {
                    "id": "fit",
                    "tool": "fit",
                    "label": "Curve fit",
                    "params": {"model": "Gaussian"},
                },
                {
                    "id": "describe",
                    "tool": "descriptive",
                    "label": "Summary statistics",
                    "params": {},
                },
            ],
        },
        {
            "name": "Import → plot → fit",
            "summary": "Summarise imported data then fit a calibration curve.",
            "steps": [
                {
                    "id": "describe",
                    "tool": "descriptive",
                    "label": "Summary statistics",
                    "params": {},
                },
                {
                    "id": "linear",
                    "tool": "linear",
                    "label": "Linear fit",
                    "params": {},
                },
            ],
        },
    ]
    out: list[dict[str, Any]] = []
    for template, card in [(False, c) for c in cards] + [(True, t) for t in templates]:
        payload = {
            "format": RECIPE_FORMAT,
            "version": RECIPE_DOCUMENT_VERSION,
            "name": card["name"],
            "summary": card["summary"],
            "source": "",
            "x": "",
            "y": "",
            "z": "",
            "range": {},
            "steps": card["steps"],
            "parameters": {},
            "builtin": True,
            "template": template,
            "saved": False,
        }
        out.append(payload)
    return out


def _coerce_document(
    recipe: Recipe | RecipeDocument | dict[str, Any],
) -> RecipeDocument:
    if isinstance(recipe, RecipeDocument):
        return recipe
    if isinstance(recipe, Recipe):
        return RecipeDocument.from_dict(recipe.to_dict())
    if isinstance(recipe, dict):
        return RecipeDocument.from_dict(recipe)
    raise TypeError(f"unsupported recipe type {type(recipe).__name__}")


def _first_recipe_sheet(project: Any) -> Any:
    """First table sheet with usable numeric data, else first table sheet."""
    sheets = [sheet for book in project.workbooks for sheet in book.sheets]
    for sheet in sheets:
        if getattr(sheet, "kind", "table") == "matrix":
            continue
        if any(_is_numeric_column(col) and len(col) for col in sheet.columns):
            return sheet
    for sheet in sheets:
        if getattr(sheet, "kind", "table") != "matrix" and sheet.columns:
            return sheet
    return None


def _resolve_recipe_defaults(project: Any, doc: RecipeDocument) -> RecipeDocument:
    """Fill empty source/X/Y (/Z for surface_fit) from the project's first sheet."""
    source = doc.source
    x_name, y_name, z_name = doc.x, doc.y, doc.z
    sheet = project.sheet(source) if source else None
    if sheet is None and not source:
        sheet = _first_recipe_sheet(project)
        if sheet is not None:
            source = project.source_for(sheet) or getattr(sheet, "name", "")
    if sheet is None:
        return doc
    numeric = [col for col in sheet.columns if _is_numeric_column(col)]
    if not numeric:
        return doc
    if not x_name:
        xcol = next(
            (col for col in numeric if col.col_type == ColumnType.X),
            numeric[0],
        )
        x_name = xcol.name
    if not y_name:
        ycol = next(
            (
                col
                for col in numeric
                if col.col_type == ColumnType.Y and col.name != x_name
            ),
            next((col for col in numeric if col.name != x_name), None),
        )
        y_name = ycol.name if ycol is not None else x_name
    tools = [_normalize_tool(step.tool) for step in doc.steps]
    if not z_name and "surface_fit" in tools:
        zcol = next(
            (
                col
                for col in numeric
                if col.col_type == ColumnType.Z and col.name not in (x_name, y_name)
            ),
            next(
                (col for col in numeric if col.name not in (x_name, y_name)),
                next((col for col in numeric if col.name == y_name), None),
            ),
        )
        z_name = zcol.name if zcol is not None else y_name
    if source == doc.source and x_name == doc.x and y_name == doc.y and z_name == doc.z:
        return doc
    return RecipeDocument(
        name=doc.name,
        summary=doc.summary,
        source=source,
        x=x_name,
        y=y_name,
        z=z_name,
        range=copy.deepcopy(doc.range),
        steps=[RecipeStep.from_dict(step.to_dict()) for step in doc.steps],
        parameters=copy.deepcopy(doc.parameters),
    )


def _is_numeric_column(column: Column) -> bool:
    if column.is_numeric:
        return True
    kind = getattr(column.dtype, "kind", "")
    return kind in ("fiubM")


def validate_recipe(
    project: Any, recipe: Recipe | RecipeDocument | dict[str, Any]
) -> dict[str, Any]:
    """Validate a recipe against the live project before running it."""
    checks: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []

    def check(label: str, ok: bool, detail: str = "") -> None:
        checks.append({"label": label, "ok": bool(ok), "detail": detail})
        if not ok:
            errors.append(detail or label)

    try:
        doc = _coerce_document(recipe)
        doc = _resolve_recipe_defaults(project, doc)
        check("Format", True, f"version {RECIPE_DOCUMENT_VERSION}")
    except (ValueError, TypeError) as exc:
        check("Format", False, str(exc))
        return {
            "valid": False,
            "checks": checks,
            "errors": errors,
            "warnings": warnings,
        }

    check("Name", bool(doc.name.strip()), doc.name or "recipe name is empty")
    check("Steps", bool(doc.steps), f"{len(doc.steps)} step(s)")
    tools_ok = True
    normalized_tools: list[str] = []
    for index, step in enumerate(doc.steps):
        normalized = _normalize_tool(step.tool)
        if not normalized:
            tools_ok = False
            check(
                "Tool",
                False,
                f"step {index + 1}: unknown tool {step.tool!r}",
            )
        else:
            normalized_tools.append(normalized)
    if tools_ok and doc.steps:
        check("Tools", True, ", ".join(normalized_tools))

    sheet = project.sheet(doc.source) if doc.source else None
    source_ok = sheet is not None
    check(
        "Source sheet",
        source_ok,
        doc.source if source_ok else f"no worksheet {doc.source!r}",
    )
    if not source_ok:
        return {
            "valid": False,
            "checks": checks,
            "errors": errors,
            "warnings": warnings,
        }

    xcol = sheet.column(doc.x) if doc.x else None
    ycol = sheet.column(doc.y) if doc.y else None
    if "digitize" not in normalized_tools:
        x_ok = xcol is not None and _is_numeric_column(xcol)
        check(
            "X column",
            x_ok,
            (
                f"{doc.x} (numeric)"
                if x_ok
                else f"missing or non-numeric X column {doc.x!r}"
            ),
        )
        y_ok = ycol is not None and _is_numeric_column(ycol)
        check(
            "Y column",
            y_ok,
            (
                f"{doc.y} (numeric)"
                if y_ok
                else f"missing or non-numeric Y column {doc.y!r}"
            ),
        )
    else:
        check("X column", True, "not required for digitize")

    if "surface_fit" in normalized_tools:
        z_name = doc.z
        if not z_name:
            for step in doc.steps:
                if _normalize_tool(step.tool) == "surface_fit":
                    z_name = str(step.params.get("z", "") or "")
                    if z_name:
                        break
        if not z_name:
            zcol_guess = next(
                (c for c in sheet.columns if c.col_type == ColumnType.Z),
                None,
            )
            if zcol_guess is not None:
                z_name = zcol_guess.name
        zcol = sheet.column(z_name) if z_name else None
        z_ok = zcol is not None and _is_numeric_column(zcol)
        check(
            "Z column",
            z_ok,
            (
                f"{z_name} (numeric)"
                if z_ok
                else f"surface_fit needs a numeric Z column (got {z_name!r})"
            ),
        )

    # Range validation.
    total_rows = int(sheet.num_rows)
    row_start = doc.range.get("row_start")
    row_end = doc.range.get("row_end")
    range_ok = True
    range_detail = f"{total_rows} rows available"
    try:
        if row_start is not None:
            start = int(row_start)
            if start < 1 or start > max(1, total_rows):
                range_ok = False
                range_detail = f"row_start {start} out of range 1..{total_rows}"
        if row_end is not None:
            end = int(row_end)
            if end < 1 or end > max(1, total_rows):
                range_ok = False
                range_detail = f"row_end {end} out of range 1..{total_rows}"
        if (
            row_start is not None
            and row_end is not None
            and int(row_start) > int(row_end)
        ):
            range_ok = False
            range_detail = "row_start is after row_end"
        x_min = doc.range.get("x_min")
        x_max = doc.range.get("x_max")
        if x_min is not None and x_max is not None and float(x_min) > float(x_max):
            range_ok = False
            range_detail = "x_min is greater than x_max"
        if range_ok and (row_start is not None or row_end is not None):
            start_index = max(0, int(row_start or 1) - 1)
            end_index = min(total_rows, int(row_end or total_rows))
            if end_index - start_index < 2:
                warnings.append("selected range contains fewer than 2 rows")
    except (TypeError, ValueError) as exc:
        range_ok = False
        range_detail = f"invalid range: {exc}"
    check("Range", range_ok, range_detail)

    # Check selected row count for regression/fit/slope.
    if xcol is not None and ycol is not None:
        x_arr = xcol.float_data()
        y_arr = ycol.float_data()
        start_index = max(0, int(row_start or 1) - 1)
        end_index = min(
            min(x_arr.size, y_arr.size), int(row_end or min(x_arr.size, y_arr.size))
        )
        window_x = x_arr[start_index:end_index]
        window_y = y_arr[start_index:end_index]
        x_min = doc.range.get("x_min")
        x_max = doc.range.get("x_max")
        if x_min is not None or x_max is not None:
            mask = np.isfinite(window_x) & np.isfinite(window_y)
            if x_min is not None:
                mask &= window_x >= float(x_min)
            if x_max is not None:
                mask &= window_x <= float(x_max)
            window_x = window_x[mask]
            window_y = window_y[mask]
        usable = int(np.count_nonzero(np.isfinite(window_x) & np.isfinite(window_y)))
        if any(
            tool in ("linear", "regression", "fit", "slope", "surface_fit")
            for tool in normalized_tools
        ):
            required = 7 if "surface_fit" in normalized_tools else 2
            if usable < required:
                warnings.append(
                    f"range has {usable} usable points; {required} recommended"
                )

    return {
        "valid": not errors,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def _format_value(value: Any) -> str:
    if isinstance(value, (int, np.integer)) and not isinstance(value, bool):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return f"{number:.6g}" if math.isfinite(number) else str(number)
    return str(value)


def _apply_range(
    doc: RecipeDocument,
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    n = min(x.size, y.size)
    if z is not None:
        n = min(n, z.size)
    x_arr, y_arr = x[:n], y[:n]
    z_arr = z[:n] if z is not None else None
    row_start = doc.range.get("row_start")
    row_end = doc.range.get("row_end")
    if row_start is not None or row_end is not None:
        start = max(0, int(row_start or 1) - 1)
        end = min(n, int(row_end or n))
        x_arr, y_arr = x_arr[start:end], y_arr[start:end]
        if z_arr is not None:
            z_arr = z_arr[start:end]
    x_min = doc.range.get("x_min")
    x_max = doc.range.get("x_max")
    if x_min is not None or x_max is not None:
        mask = np.isfinite(x_arr)
        if x_min is not None:
            mask &= x_arr >= float(x_min)
        if x_max is not None:
            mask &= x_arr <= float(x_max)
        x_arr, y_arr = x_arr[mask], y_arr[mask]
        if z_arr is not None:
            z_arr = z_arr[mask]
    return x_arr, y_arr, z_arr


def _run_step(
    doc: RecipeDocument,
    step: RecipeStep,
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray | None,
) -> AnalysisResult:
    tool = _normalize_tool(step.tool)
    params = dict(step.params or {})
    if tool == "descriptive":
        from .analysis import descriptive

        return descriptive.summarize(
            y,
            name=params.get("name", doc.y or "Data"),
            cl=float(params.get("cl", 0.95) or 0.95),
            quantiles=params.get("quantiles"),
        )
    if tool == "linear":
        from .analysis import regression

        return regression.linear_fit(
            x,
            y,
            confidence=float(params.get("confidence", 0.95) or 0.95),
            through_origin=bool(params.get("through_origin", False)),
        )
    if tool == "regression":
        from .analysis import regression

        mode = str(params.get("mode", "linear") or "linear").lower()
        if mode == "polynomial":
            return regression.polynomial_fit(
                x,
                y,
                degree=int(params.get("degree", 2) or 2),
                x_min=params.get("x_min"),
                x_max=params.get("x_max"),
            )
        return regression.linear_fit(
            x,
            y,
            x_min=params.get("x_min"),
            x_max=params.get("x_max"),
            confidence=float(params.get("confidence", 0.95) or 0.95),
            through_origin=bool(params.get("through_origin", False)),
        )
    if tool == "fit":
        from .analysis import fitting

        p0 = params.get("p0")
        p0 = {str(k): float(v) for k, v in p0.items()} if isinstance(p0, dict) else None
        return fitting.fit_model(
            str(params.get("model", "Gaussian") or "Gaussian"),
            x,
            y,
            p0=p0,
            x_min=params.get("x_min"),
            x_max=params.get("x_max"),
            loss=str(params.get("loss", "linear") or "linear"),
        )
    if tool == "peaks":
        from .analysis import peaks

        return peaks.find_peaks_result(
            x,
            y,
            height=params.get("height"),
            prominence=params.get("prominence"),
            distance=params.get("distance"),
            width=params.get("width"),
            integrate=bool(params.get("integrate", False)),
            baseline=params.get("baseline"),
            smoothing=params.get("smoothing"),
            subtract_baseline=bool(params.get("subtract_baseline", False)),
            max_peaks=params.get("max_peaks"),
        )
    if tool == "slope":
        from .analysis import ranged

        return ranged.slope_between(
            x,
            y,
            params.get("x0", params.get("x_min")),
            params.get("x1", params.get("x_max")),
        )
    if tool == "surface_fit":
        if z is None:
            raise ValueError("surface_fit needs a Z column")
        from .analysis import surface

        return surface.fit_surface(
            x,
            y,
            z,
            model=str(params.get("model", "Gaussian + plane") or "Gaussian + plane"),
            grid_n=int(params.get("grid_n", 21) or 21),
            confidence=float(params.get("confidence", 0.95) or 0.95),
        )
    if tool == "signal":
        from .analysis import signal

        return signal.run_operation(
            str(params.get("operation", "FFT Spectrum") or "FFT Spectrum"),
            x,
            y,
            window=int(params.get("window", 11) or 11),
            order=int(params.get("order", 3) or 3),
            cutoff=float(params.get("cutoff", 1.0) or 1.0),
            points=int(params.get("points", 200) or 200),
            lam=float(params.get("lam", 1e5) or 1e5),
            baseline_method=params.get("baseline_method"),
        )
    if tool == "deconvolution":
        from .analysis import deconvolution

        kind = str(params.get("kind", "gaussian") or "gaussian")
        centers = params.get("centers")
        if centers:
            return deconvolution.deconvolve(x, y, centers, kind=kind)
        return deconvolution.deconvolve_auto(
            x,
            y,
            kind=kind,
            max_peaks=int(params.get("max_peaks", 4) or 4),
            prominence=params.get("prominence"),
            distance=params.get("distance"),
            width=params.get("width"),
        )
    if tool == "digitize":
        from .analysis import digitize

        return digitize.digitize_curve(
            params.get("image_path", params.get("image")),
            x_anchors=params["x_anchors"],
            y_anchors=params["y_anchors"],
            threshold=float(params.get("threshold", 0.5)),
            invert=bool(params.get("invert", False)),
            color=params.get("color"),
            tolerance=float(params.get("tolerance", 0.12)),
            x_start=params.get("x_start"),
            x_end=params.get("x_end"),
            aggregate=params.get("aggregate", "median"),
            x_scale=params.get("x_scale", "linear"),
            y_scale=params.get("y_scale", "linear"),
        )
    raise ValueError(f"unknown recipe tool {step.tool!r}")


def _emit_progress(
    progress: Callable[[float, str, str], None] | None,
    fraction: float,
    message: str,
    stage: str,
) -> None:
    if progress is None:
        return
    progress(max(0.0, min(1.0, float(fraction))), str(message), str(stage))


def _cancelled(cancel: Callable[[], Any] | None) -> bool:
    if cancel is None:
        return False
    try:
        return bool(cancel())
    except Exception:  # noqa: BLE001 - a broken cancel hook means "don't cancel"
        return False


def _result_outputs(step: RecipeStep, result: AnalysisResult) -> list[dict[str, str]]:
    label = step.label or step.tool
    outputs: list[dict[str, str]] = []
    for key, value in (result.summary or {}).items():
        outputs.append(
            {
                "label": f"{label} · {key}",
                "detail": _format_value(value),
            }
        )
    for name, table in (result.tables or {}).items():
        rows = max(0, len(table) - 1)
        outputs.append(
            {
                "label": f"{label} · {name}",
                "detail": f"{rows} row(s)",
            }
        )
    return outputs


def run_recipe_document(
    project: Any,
    recipe: Recipe | RecipeDocument | dict[str, Any],
    *,
    progress: Callable[[float, str, str], None] | None = None,
    cancel: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Validate and run a v2 recipe document, step by step."""
    started = time.perf_counter()
    try:
        doc = _coerce_document(recipe)
    except (ValueError, TypeError) as exc:
        return {
            "ok": False,
            "cancelled": False,
            "status": "error",
            "steps": [],
            "results": {},
            "outputs": [],
            "provenance": [],
            "elapsed_ms": 0.0,
            "validation": {
                "valid": False,
                "checks": [],
                "errors": [str(exc)],
                "warnings": [],
            },
            "error": str(exc),
        }
    doc = _resolve_recipe_defaults(project, doc)
    validation = validate_recipe(project, doc)
    if not validation["valid"]:
        return {
            "ok": False,
            "cancelled": False,
            "status": "error",
            "steps": [],
            "results": {},
            "outputs": [],
            "provenance": [],
            "elapsed_ms": (time.perf_counter() - started) * 1000.0,
            "validation": validation,
            "error": "; ".join(validation["errors"]),
        }

    sheet = project.sheet(doc.source)
    xcol = sheet.column(doc.x)
    ycol = sheet.column(doc.y)
    zcol = None
    if "surface_fit" in [_normalize_tool(s.tool) for s in doc.steps]:
        z_name = doc.z
        if not z_name:
            for step in doc.steps:
                if _normalize_tool(step.tool) == "surface_fit":
                    z_name = str(step.params.get("z", "") or "")
                    if z_name:
                        break
        if not z_name:
            guess = next((c for c in sheet.columns if c.col_type == ColumnType.Z), None)
            z_name = guess.name if guess is not None else ""
        zcol = sheet.column(z_name) if z_name else None
    x_arr = xcol.float_data()
    y_arr = ycol.float_data()
    z_arr = zcol.float_data() if zcol is not None else None
    x_arr, y_arr, z_arr = _apply_range(doc, x_arr, y_arr, z_arr)

    step_payloads = [
        {
            "id": step.id,
            "tool": step.tool,
            "label": step.label,
            "params": copy.deepcopy(step.params),
            "state": "pending",
            "result": None,
            "error": "",
            "elapsed_ms": 0.0,
        }
        for step in doc.steps
    ]
    results: dict[str, AnalysisResult] = {}
    outputs: list[dict[str, str]] = []
    provenance: list[dict[str, str]] = [
        {
            "kind": "recipe",
            "text": f"Recipe '{doc.name or 'untitled'}' on {doc.source} ({doc.x}, {doc.y})",
            "detail": f"{len(doc.steps)} step(s)",
            "source": doc.source,
        }
    ]
    total_steps = max(1, len(doc.steps))
    _emit_progress(progress, 0.0, f"Validated {doc.name or 'recipe'}", "validate")
    status = "done"
    cancelled = False
    error_message = ""
    _emit_progress(progress, 0.0, "Starting", "run")

    for index, step in enumerate(doc.steps):
        if _cancelled(cancel):
            cancelled = True
            status = "cancelled"
            for rest in step_payloads[index:]:
                rest["state"] = "cancelled"
            break
        fraction = index / total_steps
        _emit_progress(
            progress,
            fraction,
            f"{index + 1}/{total_steps} · {step.label or step.tool}",
            "step",
        )
        if _cancelled(cancel):
            cancelled = True
            status = "cancelled"
            for rest in step_payloads[index:]:
                rest["state"] = "cancelled"
            break
        step_started = time.perf_counter()
        payload = step_payloads[index]
        payload["state"] = "running"
        try:
            result = _run_step(doc, step, x_arr, y_arr, z_arr)
            elapsed = (time.perf_counter() - step_started) * 1000.0
            payload["state"] = "done"
            payload["result"] = result
            payload["elapsed_ms"] = elapsed
            result_id = step.id or f"step_{index + 1}"
            if result_id in results:
                result_id = f"{result_id}_{index + 1}"
            results[result_id] = result
            outputs.extend(_result_outputs(step, result))
            provenance.append(
                {
                    "kind": "recipe_step",
                    "text": (
                        f"{step.label or step.tool}: {step.tool} on {doc.source} "
                        f"({doc.x}, {doc.y})"
                    ),
                    "detail": json.dumps(step.params, sort_keys=True, default=str),
                    "source": doc.source,
                }
            )
        except Exception as exc:  # noqa: BLE001 - report step failure to UI
            elapsed = (time.perf_counter() - step_started) * 1000.0
            payload["state"] = "error"
            payload["error"] = str(exc)
            payload["elapsed_ms"] = elapsed
            status = "error"
            error_message = str(exc)
            timeline = getattr(project, "provenance", None)
            if isinstance(timeline, list):
                timeline.extend(provenance)
            return {
                "ok": False,
                "cancelled": False,
                "status": status,
                "steps": step_payloads,
                "results": results,
                "outputs": outputs,
                "provenance": provenance,
                "elapsed_ms": (time.perf_counter() - started) * 1000.0,
                "validation": validation,
                "error": error_message,
            }
        _emit_progress(
            progress,
            (index + 1) / total_steps,
            f"Completed {step.label or step.tool}",
            "step",
        )

    if results and any(
        bool(getattr(result, "curves", None)) for result in results.values()
    ):
        # Keep curve-producing results last so downstream "add outputs as
        # columns" picks a plottable result even after descriptive steps.
        ordered = {
            key: value
            for key, value in results.items()
            if not getattr(value, "curves", None)
        }
        ordered.update(
            {
                key: value
                for key, value in results.items()
                if getattr(value, "curves", None)
            }
        )
        results = ordered
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if status == "done":
        _emit_progress(progress, 1.0, "Done", "done")
    timeline = getattr(project, "provenance", None)
    if isinstance(timeline, list):
        timeline.extend(provenance)
    return {
        "ok": status == "done",
        "cancelled": cancelled,
        "status": status,
        "steps": step_payloads,
        "results": results,
        "outputs": outputs,
        "provenance": provenance,
        "elapsed_ms": elapsed_ms,
        "validation": validation,
        "error": error_message,
    }


def _first_columns(sheet: Any) -> tuple[str, str, str]:
    x_name = ""
    y_name = ""

    def _usable(col: Column) -> bool:
        if len(col) == 0:
            return False
        kind = getattr(col.dtype, "kind", "")
        return col.col_type.is_numeric or kind in "fiu"

    for col in sheet.columns:
        if col.col_type == ColumnType.X and _usable(col):
            x_name = col.name
            break
    for col in sheet.columns:
        if col.col_type == ColumnType.Y and _usable(col):
            y_name = col.name
            break
    if not x_name:
        for col in sheet.columns:
            if _usable(col) and col.name != y_name:
                x_name = col.name
                break
    if not y_name:
        for col in sheet.columns:
            if _usable(col) and col.name != x_name:
                y_name = col.name
                break
    z_name = ""
    for col in sheet.columns:
        if col.col_type == ColumnType.Z and _usable(col):
            z_name = col.name
            break
    return x_name, y_name, z_name


def run_recipe_batch(
    project: Any,
    recipe: Recipe | RecipeDocument | dict[str, Any],
    sheets: Sequence[Any] | None = None,
    *,
    progress: Callable[[float, str, str], None] | None = None,
    cancel: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Run a recipe over multiple project sheets with overall progress/cancel."""
    started = time.perf_counter()
    try:
        base_doc = _coerce_document(recipe)
    except (ValueError, TypeError) as exc:
        return {
            "ok": False,
            "cancelled": False,
            "status": "error",
            "items": [],
            "batch": [],
            "error": str(exc),
            "elapsed_ms": 0.0,
        }
    if sheets is None:
        targets = [s for book in project.workbooks for s in book.sheets]
    else:
        targets = []
        for item in sheets:
            if item is None:
                continue
            if isinstance(item, str):
                sheet = project.sheet(item)
                if sheet is None:
                    for book in project.workbooks:
                        sheet = book.sheet(item)
                        if sheet is not None:
                            break
                if sheet is not None:
                    targets.append(sheet)
            elif hasattr(item, "columns"):
                targets.append(item)
    total = max(1, len(targets))
    items: list[dict[str, Any]] = []
    batch_payload: list[dict[str, Any]] = [
        {
            "sheet": getattr(sheet, "name", str(sheet)),
            "status": "queued",
            "progress": 0.0,
            "detail": "queued",
        }
        for sheet in targets
    ]
    overall_cancelled = False
    _emit_progress(progress, 0.0, "Batch queued", "batch")
    for index, sheet in enumerate(targets):
        if _cancelled(cancel):
            overall_cancelled = True
            for rest in batch_payload[index:]:
                rest["status"] = "cancelled"
                rest["detail"] = "cancelled"
            break
        source = project.source_for(sheet)
        x_name = base_doc.x if sheet.column(base_doc.x) is not None else ""
        y_name = base_doc.y if sheet.column(base_doc.y) is not None else ""
        z_name = base_doc.z if sheet.column(base_doc.z) is not None else ""
        if not x_name or not y_name or not z_name:
            guess_x, guess_y, guess_z = _first_columns(sheet)
            x_name = x_name or guess_x
            y_name = y_name or guess_y
            z_name = z_name or guess_z
        child = RecipeDocument(
            name=base_doc.name,
            summary=base_doc.summary,
            source=source,
            x=x_name,
            y=y_name,
            z=z_name,
            range=copy.deepcopy(base_doc.range),
            steps=[RecipeStep.from_dict(step.to_dict()) for step in base_doc.steps],
            parameters=copy.deepcopy(base_doc.parameters),
        )
        batch_payload[index]["status"] = "running"
        batch_payload[index]["detail"] = "running"
        _emit_progress(
            progress,
            index / total,
            f"{sheet.name}: starting",
            "batch",
        )

        def _child_progress(
            fraction: float,
            message: str,
            stage: str,
            *,
            sheet_index: int = index,
            sheet_name: str = getattr(sheet, "name", ""),
        ) -> None:
            overall = (sheet_index + max(0.0, min(1.0, fraction))) / total
            batch_payload[sheet_index]["progress"] = float(max(0.0, min(1.0, fraction)))
            _emit_progress(progress, overall, f"{sheet_name}: {message}", stage)

        run = run_recipe_document(
            project,
            child,
            progress=_child_progress if progress is not None else None,
            cancel=cancel,
        )
        detail = (
            f"{len(run.get('results', {}))} result(s)"
            if run.get("ok")
            else (run.get("error") or run.get("status", "error"))
        )
        items.append(
            {
                "sheet": getattr(sheet, "name", ""),
                "source": source,
                "status": run.get("status", "error"),
                "ok": bool(run.get("ok")),
                "cancelled": bool(run.get("cancelled")),
                "progress": 1.0 if run.get("ok") else 0.0,
                "detail": detail,
                "results": run.get("results", {}),
                "outputs": run.get("outputs", []),
                "provenance": run.get("provenance", []),
                "validation": run.get("validation"),
                "elapsed_ms": run.get("elapsed_ms", 0.0),
            }
        )
        batch_payload[index]["status"] = run.get("status", "error")
        batch_payload[index]["progress"] = 1.0 if run.get("ok") else 0.0
        batch_payload[index]["detail"] = detail
        if run.get("cancelled"):
            overall_cancelled = True
            for rest in batch_payload[index + 1 :]:
                rest["status"] = "cancelled"
                rest["detail"] = "cancelled"
            break
        _emit_progress(
            progress,
            (index + 1) / total,
            f"{sheet.name}: {run.get('status', 'error')}",
            "batch",
        )
    if overall_cancelled:
        status = "cancelled"
    elif all(item["ok"] for item in items) and len(items) == len(targets):
        status = "done"
    else:
        status = "error"
    if status == "done":
        _emit_progress(progress, 1.0, "Batch done", "done")
    return {
        "ok": status == "done",
        "cancelled": overall_cancelled,
        "status": status,
        "items": items,
        "sheet_runs": items,
        "batch": batch_payload,
        "elapsed_ms": (time.perf_counter() - started) * 1000.0,
    }


def apply_recipe_result(
    project: Any,
    recipe: Recipe | RecipeDocument | dict[str, Any],
    results: dict[str, AnalysisResult],
) -> list[str]:
    """Add result curves from a recipe run back as worksheet columns."""
    doc = _coerce_document(recipe)
    sheet = project.sheet(doc.source)
    if sheet is None:
        raise KeyError(f"no worksheet {doc.source!r}")
    added: list[str] = []
    for result_id, result in results.items():
        for name, (x, y) in (result.curves or {}).items():
            suffix = "" if len(results) == 1 else f"_{result_id}"
            base = f"{name}{suffix}"
            x_name = sheet.unique_column_name(f"{base}_X")
            y_name = sheet.unique_column_name(f"{base}_Y")
            sheet.add_column(x_name, ColumnType.X, np.asarray(x, dtype=float))
            sheet.add_column(y_name, ColumnType.Y, np.asarray(y, dtype=float))
            added.extend([x_name, y_name])
    return added


def recipe_reproduce_command(
    recipe: Recipe | RecipeDocument | dict[str, Any], project_path: str | Path
) -> str:
    """A CLI command that reproduces the recipe against a saved project."""
    try:
        doc = _coerce_document(recipe)
        name = doc.name or (doc.steps[0].tool if doc.steps else "recipe")
    except (ValueError, TypeError):
        name = "recipe"
    slug = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "recipe"
    return (
        f"graphmatrix pipeline run recipes/{slug}.json --project {Path(project_path)}"
    )


def run_recipe(
    recipe: Recipe, x: Sequence[float] | None, y: Sequence[float]
) -> AnalysisResult:
    op = recipe.operation
    p = recipe.params
    if op == "descriptive":
        from .analysis import descriptive

        return descriptive.summarize(y)
    if op == "regression":
        from .analysis import regression

        x_min = p.get("x_min", None)
        x_max = p.get("x_max", None)
        if p.get("mode", "linear") == "polynomial":
            return regression.polynomial_fit(
                x, y, degree=int(p.get("degree", 2)), x_min=x_min, x_max=x_max
            )
        return regression.linear_fit(x, y, x_min=x_min, x_max=x_max)
    if op == "fit":
        from .analysis import fitting

        return fitting.fit_model(
            p.get("model", "Gaussian"), x, y, x_min=p.get("x_min"), x_max=p.get("x_max")
        )
    if op == "peaks":
        from .analysis import peaks

        return peaks.find_peaks_result(
            x,
            y,
            prominence=p.get("prominence"),
            distance=p.get("distance"),
            integrate=bool(p.get("integrate", False)),
        )
    if op == "deconvolution":
        from .analysis import deconvolution

        kind = p.get("kind", "gaussian")
        centers = p.get("centers")
        if centers:
            return deconvolution.deconvolve(x, y, centers, kind=kind)
        return deconvolution.deconvolve_auto(x, y, kind=kind)
    if op == "signal":
        from .analysis import signal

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
        from .analysis import ranged

        return ranged.slope_between(x, y, p.get("x0"), p.get("x1"))
    if op == "digitize":
        from .analysis import digitize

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


def save_recipe(recipe: Recipe | RecipeDocument, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(json.dumps(recipe.to_dict(), indent=2), encoding="utf-8")
    return path


def load_recipe(path: str | Path) -> Recipe:
    return Recipe.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save_recipe_document(
    recipe: RecipeDocument | dict[str, Any], path: str | Path
) -> Path:
    doc = _coerce_document(recipe)
    path = Path(path)
    path.write_text(json.dumps(doc.to_dict(), indent=2), encoding="utf-8")
    return path


def load_recipe_document(path: str | Path) -> RecipeDocument:
    return RecipeDocument.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


__all__ = [
    "OPERATIONS",
    "RECIPE_DOCUMENT_VERSION",
    "RECIPE_FORMAT",
    "RECIPE_VERSION",
    "SUPPORTED_TOOLS",
    "Recipe",
    "RecipeDocument",
    "RecipeStep",
    "apply_recipe_result",
    "builtin_recipes",
    "load_recipe",
    "load_recipe_document",
    "recipe_reproduce_command",
    "run_recipe",
    "run_recipe_batch",
    "run_recipe_document",
    "save_recipe",
    "save_recipe_document",
    "validate_recipe",
]
