"""Core-owned schemas for analysis options, plots, journals, and project rules.

The Rust UI and Python bridge render these menus/forms instead of hard-coding
their own option lists. Keeping the canonical choices in the Qt-free core
ensures GUI, console/MCP, CLI and saved projects agree about what is supported.
"""

from __future__ import annotations

from typing import Any

from .bands import Y_MODES
from .journals import JOURNAL_PRESETS, journal_names
from .model import (
    GRAPH_TYPE_LABELS,
    GRAPH_TYPES,
    LINE_STYLES,
    SYMBOLS,
    TICK_DIRECTIONS,
    PlotStyle,
)
from .model.project import FORMAT, FORMAT_VERSION
from .plot_themes import APP_CANVAS_THEMES, PLOT_THEMES

#: Tools advertised by the analysis workspace (id -> full metadata is merged
#: with the demo/group presentation in the bridge).
ANALYSIS_TOOL_IDS: tuple[str, ...] = (
    "describe",
    "correlate",
    "histogram",
    "linear",
    "nls",
    "slope",
    "peaks",
    "deconv",
    "signals",
    "smooth",
    "anova",
    "batch",
    "surface_fit",
)

#: Loss functions accepted by nonlinear least squares.
NLS_LOSS_FUNCTIONS: tuple[str, ...] = (
    "linear",
    "soft_l1",
    "huber",
    "cauchy",
    "arctan",
)

HISTOGRAM_BIN_MODES: tuple[str, ...] = (
    "Sturges",
    "Scott",
    "Freedman–Diaconis",
    "Manual / bin count",
)

BATCH_SCOPES: tuple[str, ...] = (
    "All sheets",
    "Active sheet",
    "Current workbook",
)

DECONV_KINDS: tuple[str, ...] = ("Gaussian", "Lorentzian")


def _base_inputs(
    default_sheet: str, x_default: str, y_default: str
) -> list[dict[str, Any]]:
    return [
        {
            "id": "sheet",
            "label": "Sheet",
            "type": "sheet",
            "default": default_sheet,
        },
        {
            "id": "x",
            "label": "X column",
            "type": "column",
            "default": x_default,
        },
        {
            "id": "y",
            "label": "Y column",
            "type": "column",
            "default": y_default,
        },
    ]


def analysis_tool_choices(tool_id: str) -> list[str]:
    """Canonical select choices for one analysis tool."""
    if tool_id == "peaks":
        return ["Prominence & width", "Gaussian", "Lorentzian", "pseudo-Voigt"]
    if tool_id in ("smooth", "signals"):
        from .analysis.signal import operations as signal_operations

        return signal_operations()
    if tool_id == "deconv":
        return list(DECONV_KINDS)
    if tool_id == "nls":
        from .analysis.fitting import available_models

        return list(available_models())
    if tool_id == "histogram":
        return list(HISTOGRAM_BIN_MODES)
    if tool_id == "batch":
        return list(BATCH_SCOPES)
    if tool_id == "surface_fit":
        from .analysis.surface import SURFACE_MODELS

        return list(SURFACE_MODELS)
    return []


def analysis_tool_inputs(
    tool_id: str,
    *,
    default_sheet: str,
    x_default: str,
    y_default: str,
) -> tuple[list[dict[str, Any]], list[str], str]:
    """Return ``(inputs, choices, help_text)`` for an analysis tool."""
    inputs = _base_inputs(default_sheet, x_default, y_default)
    choices = analysis_tool_choices(tool_id)
    help_text = ""
    if tool_id == "peaks":
        inputs += [
            {
                "id": "prominence",
                "label": "Prominence",
                "type": "number",
                "default": 0.08,
                "unit": "a.u.",
            },
            {
                "id": "distance",
                "label": "Min distance",
                "type": "integer",
                "default": 6,
                "unit": "pts",
            },
            {
                "id": "width",
                "label": "Min width",
                "type": "number",
                "default": 0.1,
                "unit": "s",
            },
        ]
        help_text = "Detect peaks, refine centres and report height, FWHM and area."
    elif tool_id in ("smooth", "signals"):
        inputs += [
            {
                "id": "method",
                "label": "Method",
                "type": "select",
                "default": "Smooth (Savitzky-Golay)",
                "choices": choices,
            }
        ]
    elif tool_id == "deconv":
        inputs += [
            {
                "id": "detect",
                "label": "Detect",
                "type": "select",
                "default": "Gaussian",
                "choices": choices,
            },
            {
                "id": "max_peaks",
                "label": "Max peaks",
                "type": "integer",
                "default": 4,
            },
        ]
    elif tool_id == "nls":
        inputs += [
            {
                "id": "model",
                "label": "Model",
                "type": "select",
                "default": "Pseudo-Voigt",
                "choices": choices,
            },
            {
                "id": "loss",
                "label": "Loss",
                "type": "select",
                "default": "linear",
                "choices": list(NLS_LOSS_FUNCTIONS),
            },
        ]
    elif tool_id == "surface_fit":
        inputs += [
            {
                "id": "z",
                "label": "Z column",
                "type": "column",
                "default": "Z",
            },
            {
                "id": "model",
                "label": "Fit model",
                "type": "select",
                "default": "Gaussian + plane",
                "choices": choices,
            },
            {
                "id": "grid_n",
                "label": "Grid points",
                "type": "integer",
                "default": 21,
            },
            {
                "id": "confidence",
                "label": "Confidence",
                "type": "number",
                "default": 0.95,
            },
        ]
        help_text = "Fit a Gaussian peak plus tilted plane to X/Y/Z data with 95% CI."
    return inputs, choices, help_text


def analysis_tool_schema(
    tool_id: str,
    *,
    title: str,
    icon: str,
    group: str,
    default_sheet: str,
    x_default: str,
    y_default: str,
) -> dict[str, Any]:
    inputs, choices, help_text = analysis_tool_inputs(
        tool_id,
        default_sheet=default_sheet,
        x_default=x_default,
        y_default=y_default,
    )
    return {
        "id": tool_id,
        "title": title,
        "group": group,
        "icon": icon,
        "inputs": inputs,
        "choices": choices,
        "help": help_text or title,
    }


def plot_capabilities() -> dict[str, Any]:
    """Canonical plot/layout/theme option catalog."""
    return {
        "plot_styles": [
            {
                "id": style.value,
                "label": {
                    "line": "Line",
                    "scatter": "Scatter",
                    "line+symbol": "Line + symbols",
                    "bar": "Bar",
                    "area": "Area",
                    "step": "Step",
                    "errorbar": "Errorbar",
                    "color-mapped scatter": "Color-mapped scatter",
                    "heatmap": "Heatmap",
                    "contour": "Contour",
                    "3d scatter": "3D scatter",
                    "3d surface": "3D surface",
                    "box": "Box + points",
                    "violin": "Violin",
                }.get(style.value, style.value),
            }
            for style in PlotStyle
        ],
        "graph_layouts": [
            {"id": value.value, "label": GRAPH_TYPE_LABELS[value.value]}
            for value in GRAPH_TYPES
        ],
        "journals": list(journal_names()),
        "plot_themes": sorted(PLOT_THEMES),
        "app_themes": sorted(APP_CANVAS_THEMES),
        "line_styles": list(LINE_STYLES),
        "symbols": list(SYMBOLS),
        "tick_directions": list(TICK_DIRECTIONS),
        "y_modes": list(Y_MODES),
        "grouped_styles": ["box", "violin"],
        "grouped_palettes": ["colorblind-8"],
        "grouped_tests": ["welch_holm"],
        "missing_group_policies": ["omit_report", "include"],
        "matrix_styles": ["heatmap", "contour", "3d surface", "3d scatter"],
        "matrix_interpolations": ["none", "nearest", "bilinear"],
        "matrix_origins": ["lower", "upper"],
        "surface_models": ["Gaussian + plane"],
        "composition_templates": ["1x1", "1x2", "2x2", "l-inset"],
        "journal_sizes": {
            name: {
                "width_mm": settings["width_mm"],
                "height_mm": settings["height_mm"],
                "dpi": int(settings["dpi"]),
            }
            for name, settings in JOURNAL_PRESETS.items()
        },
    }


def project_rules() -> dict[str, Any]:
    """Stable project-format rules shared by validation and migrations."""
    from .model.migrations import MIN_SUPPORTED_VERSION

    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "readable_versions": list(range(MIN_SUPPORTED_VERSION, FORMAT_VERSION + 1)),
        "write_version": FORMAT_VERSION,
        "manifest": "project.json",
        "arrays_prefix": "arrays/",
        "backup_suffix": ".bak",
    }


def formula_schema() -> dict[str, Any]:
    """Public description of the restricted column-formula language."""
    from .model.formula import formula_functions

    return {
        "functions": sorted(formula_functions()),
        "constants": ["pi", "e", "nan"],
        "supports_absolute_a1": True,
        "supports_relative_a1": True,
        "missing_policies": ["propagate", "zero"],
        "arbitrary_python": False,
    }


def core_schemas() -> dict[str, Any]:
    """Return the complete core-owned schema bundle."""
    from .dates import DATE_FORMATS

    return {
        "analysis_tools": list(ANALYSIS_TOOL_IDS),
        "analysis_choices": {
            tool_id: analysis_tool_choices(tool_id) for tool_id in ANALYSIS_TOOL_IDS
        },
        "plots": plot_capabilities(),
        "project": project_rules(),
        "formula": formula_schema(),
        "date_formats": list(DATE_FORMATS),
    }


__all__ = [
    "ANALYSIS_TOOL_IDS",
    "BATCH_SCOPES",
    "DECONV_KINDS",
    "HISTOGRAM_BIN_MODES",
    "NLS_LOSS_FUNCTIONS",
    "analysis_tool_choices",
    "analysis_tool_inputs",
    "analysis_tool_schema",
    "core_schemas",
    "formula_schema",
    "plot_capabilities",
    "project_rules",
]
