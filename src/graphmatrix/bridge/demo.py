"""Golden demo snapshot shared by the bridge runtime and fixture generator.

The schema mirrors ``crates/gm-bridge/src/dto.rs`` and
``contracts/demo_snapshot.json``.
"""

from __future__ import annotations

import copy
import math

WORKSHEET_ROWS = [
    ("0.0000", "0.3123", "0.7341", "0.3117", "0.0007", "1.00", ""),
    ("0.0418", "0.3956", "0.7438", "0.3937", "0.0020", "0.83", ""),
    ("0.0837", "0.4730", "0.7491", "0.4699", "0.0032", "0.71", ""),
    ("0.1255", "0.5438", "0.7500", "0.5395", "0.0043", "0.63", ""),
    ("0.1674", "0.6071", "0.7465", "0.6017", "0.0054", "0.56", "inject test pulse"),
    ("0.2092", "0.6626", "0.7385", "0.6562", "0.0063", "0.50", ""),
    ("0.2510", "0.7097", "0.7261", "0.7025", "0.0072", "0.45", ""),
    ("0.2929", "0.7484", "0.7093", "0.7404", "0.0080", "0.42", ""),
    ("0.3347", "0.7784", "0.6883", "0.7698", "0.0086", "0.38", ""),
    ("0.3766", "0.7998", "0.6631", "0.7906", "0.0092", "0.36", ""),
    ("0.4184", "0.8129", "0.6340", "0.8032", "0.0096", "0.33", ""),
    ("0.4602", "0.8178", "0.6011", "0.8078", "0.0100", "0.31", "peak maximum"),
    ("0.5021", "0.8150", "0.5645", "0.8048", "0.0103", "0.29", "analyte A"),
    ("0.5439", "0.8050", "0.5246", "0.7946", "0.0104", "0.28", ""),
    ("0.5858", "0.7884", "0.4816", "0.7779", "0.0105", "0.26", ""),
    ("0.6276", "0.7657", "0.4358", "0.7552", "0.0105", "0.25", ""),
    ("0.6694", "0.7376", "0.3875", "0.7272", "0.0104", "0.24", "shoulder"),
    ("0.7113", "0.7048", "0.3370", "0.6945", "0.0103", "0.23", ""),
    ("0.7531", "0.6679", "0.2847", "0.6578", "0.0101", "0.22", ""),
    ("0.7950", "0.6274", "0.2309", "0.6176", "0.0098", "0.21", ""),
    ("0.8368", "0.5842", "0.1759", "0.5747", "0.0095", "0.20", "baseline check"),
    ("0.8786", "0.5385", "0.1202", "0.5294", "0.0092", "0.19", ""),
    ("0.9205", "0.4911", "0.0641", "0.4823", "0.0088", "0.19", ""),
    ("0.9623", "0.4422", "0.0081", "0.4338", "0.0084", "0.18", ""),
]


def signal(x: float) -> float:
    return 0.92 * math.exp(-0.25 * x) * math.sin(2.2 * x + 0.3) + 0.055 * math.sin(
        4.8 * x + 0.5
    ) * math.exp(-0.08 * x)


def reference(x: float) -> float:
    return 0.78 * math.exp(-0.12 * x) * math.cos(1.76 * (x - 0.12))


def figure_points(fn) -> list[list[float]]:
    pts = []
    for i in range(240):
        x = i * 10.0 / 239.0
        pts.append([round(x, 5), round(fn(x), 5)])
    return pts


def build() -> dict:
    xs = [i * 10.0 / 239.0 for i in range(240)]
    signal_pts = figure_points(signal)
    reference_pts = figure_points(reference)
    peak_xs = [0.49, 3.73, 6.72, 9.55]
    peak_ys = [signal(x) for x in peak_xs]

    worksheet = {
        "book": "Book1",
        "sheet": "Sheet1",
        "sheet_names": ["Sheet1", "Peaks", "Spectrum"],
        "columns": [
            {
                "letter": "A",
                "name": "X",
                "role": "X",
                "units": "s",
                "kind": "Float64",
                "has_formula": False,
                "width": 96.0,
            },
            {
                "letter": "B",
                "name": "Signal",
                "role": "Y",
                "units": "a.u.",
                "kind": "Float64",
                "has_formula": True,
                "width": 122.0,
            },
            {
                "letter": "C",
                "name": "Reference",
                "role": "Y",
                "units": "a.u.",
                "kind": "Float64",
                "has_formula": False,
                "width": 122.0,
            },
            {
                "letter": "D",
                "name": "Peak fit",
                "role": "Y",
                "units": "a.u.",
                "kind": "Float64",
                "has_formula": False,
                "width": 122.0,
            },
            {
                "letter": "E",
                "name": "Residual",
                "role": "Y",
                "units": "a.u.",
                "kind": "Float64",
                "has_formula": False,
                "width": 114.0,
            },
            {
                "letter": "F",
                "name": "Weight",
                "role": "Y",
                "units": "",
                "kind": "Float64",
                "has_formula": False,
                "width": 92.0,
            },
            {
                "letter": "G",
                "name": "Notes",
                "role": "-",
                "units": "",
                "kind": "Text",
                "has_formula": False,
                "width": 179.0,
            },
        ],
        "rows": [
            {
                "index": i + 1,
                "cells": [r[0], r[1], r[2], r[3], r[4], r[5], r[6]],
                "note": r[6],
            }
            for i, r in enumerate(WORKSHEET_ROWS)
        ],
        "total_rows": 240,
        "active_cell": "B12",
        "formula_text": "=0.9*exp(-0.25*A12)*sin(2.2*A12+0.3)",
        "formula_value": "0.4602",
        "meta_title": "Column B · Signal",
        "meta_detail": "Float64 · a.u. · 4 decimals · 240 values",
        "range_hint": "Rows 12–15 highlight 4 points on “Damped response”",
        "linked": True,
        "numeric_count": 3,
        "formula_count": 1,
        "column_props": {
            "name": "Signal",
            "kind": "numeric",
            "units": "a.u.",
            "decimals": "4",
            "comment": "Normalised response",
            "formula_display": "= 0.9*exp(-0.25*A)+sin(2.2*A+0.3)\n  + 0.055*sin(4.8*A+0.5)*exp(-0.08*A)",
            "fill_start": "0",
            "fill_stop": "10",
            "fill_step": "0.0418",
            "fill_preview": "Linear ramp · 240 values · preview 0.0000 → 10.0000",
        },
        "metrics": [
            {"label": "MIN", "value": "-0.6821", "caption": ""},
            {"label": "MAX", "value": "0.9184", "caption": ""},
            {"label": "MEAN", "value": "0.0412", "caption": ""},
            {"label": "STD DEV", "value": "0.4120", "caption": ""},
        ],
        "selection": {
            "row_start": 12,
            "row_end": 15,
            "col_start": 1,
            "col_end": 2,
            "active_row": 12,
            "active_col": 1,
        },
    }

    figure = {
        "id": "graph-1",
        "name": "Graph 1",
        "title": "Damped response",
        "subtitle": "Signal and phase reference · 240 points per series",
        "graph_type": "Simple panel",
        "journal": "Nature · 1 column",
        "paper_label": "Light · 180 × 120 mm",
        "width_mm": 180.0,
        "height_mm": 120.0,
        "dpi": 300,
        "x_label": "Time (s)",
        "y_label": "Amplitude (a.u.)",
        "x_scale": "Linear",
        "y_scale": "Linear",
        "x_range": [0.0, 10.0],
        "y_range": [-1.0, 1.0],
        "show_legend": True,
        "show_grid": True,
        "show_minor_ticks": True,
        "show_y_axis": True,
        "annotation": {
            "text": "Peak A",
            "x": 2.02,
            "y": 0.80,
            "size": 11.0,
            "bold": True,
            "leader": True,
            "color": "18222F",
            "leader_x": 0.49,
            "leader_y": 0.93,
        },
        "layer_name": "Layer 1",
        "plots": [
            {
                "name": "Signal",
                "style": "Line + symbols · 240 pts",
                "style_kind": "line+symbol",
                "legend": "Signal",
                "color": "0C8C93",
                "symbol": "circle",
                "points": signal_pts,
                "fill": True,
            },
            {
                "name": "Reference",
                "style": "Line · 240 pts",
                "style_kind": "line",
                "legend": "Reference",
                "color": "D8524F",
                "symbol": "",
                "points": reference_pts,
            },
        ],
        "reflines": [
            {"axis": "h", "value": 0.55, "label": "threshold 0.5"},
        ],
        "hover": {
            "active": True,
            "x": 7.35,
            "y": 0.054,
            "delta": 0.054,
            "series": "Signal",
            "x_text": "7.35 s",
            "y_text": "y = 0.054 a.u.",
            "delta_text": "Δ from baseline +0.054",
        },
        "legend": [
            {"name": "Signal", "color": "0C8C93", "symbol": True},
            {"name": "Reference", "color": "D8524F", "symbol": False},
        ],
    }

    tree = [
        {
            "label": "Damped response",
            "kind": "project",
            "depth": 0,
            "selected": False,
            "expanded": True,
            "meta": "",
            "icon": "folder",
            "accent": False,
        },
        {
            "label": "GRAPHS",
            "kind": "group",
            "depth": 1,
            "selected": False,
            "expanded": False,
            "meta": "2",
            "icon": "",
            "accent": False,
        },
        {
            "label": "Damped response",
            "kind": "graph",
            "depth": 2,
            "selected": False,
            "expanded": False,
            "meta": "5 plots",
            "icon": "chart-spline",
            "accent": False,
        },
        {
            "label": "Calibration curve",
            "kind": "graph",
            "depth": 2,
            "selected": False,
            "expanded": False,
            "meta": "4 plots",
            "icon": "chart-spline",
            "accent": False,
        },
        {
            "label": "WORKBOOKS",
            "kind": "group",
            "depth": 1,
            "selected": False,
            "expanded": False,
            "meta": "2",
            "icon": "",
            "accent": False,
        },
        {
            "label": "Book1",
            "kind": "workbook",
            "depth": 2,
            "selected": False,
            "expanded": True,
            "meta": "2 sheets",
            "icon": "book-open",
            "accent": False,
        },
        {
            "label": "Sheet1",
            "kind": "sheet",
            "depth": 3,
            "selected": True,
            "expanded": False,
            "meta": "240 × 3",
            "icon": "table-2",
            "accent": True,
        },
        {
            "label": "Peaks",
            "kind": "sheet",
            "depth": 3,
            "selected": False,
            "expanded": False,
            "meta": "48 × 4",
            "icon": "table-2",
            "accent": False,
        },
        {
            "label": "Book2",
            "kind": "workbook",
            "depth": 2,
            "selected": False,
            "expanded": False,
            "meta": "1 sheet",
            "icon": "book-open",
            "accent": False,
        },
        {
            "label": "SCRIPTS",
            "kind": "group",
            "depth": 1,
            "selected": False,
            "expanded": False,
            "meta": "3",
            "icon": "",
            "accent": False,
        },
        {
            "label": "peak_fit.py",
            "kind": "script",
            "depth": 2,
            "selected": False,
            "expanded": False,
            "meta": "macro",
            "icon": "file-code",
            "accent": False,
        },
        {
            "label": "batch_export.py",
            "kind": "script",
            "depth": 2,
            "selected": False,
            "expanded": False,
            "meta": "script",
            "icon": "file-code",
            "accent": False,
        },
        {
            "label": "live_tail.py",
            "kind": "script",
            "depth": 2,
            "selected": False,
            "expanded": False,
            "meta": "script",
            "icon": "file-code",
            "accent": False,
        },
    ]

    explorer = {
        "tree": tree,
        "object": {
            "title": "Sheet1",
            "kind": "WORKSHEET",
            "book": "Book1",
            "metrics": [
                {"label": "ROWS", "value": "240", "caption": "0 – 10 s sampled"},
                {"label": "COLUMNS", "value": "3", "caption": "1 formula"},
                {"label": "NUMERIC", "value": "3", "caption": "Float64 · no NaN"},
                {"label": "FORMULAS", "value": "1", "caption": "Signal column"},
            ],
            "columns": [
                {
                    "letter": "A",
                    "name": "X",
                    "role": "X",
                    "units": "s",
                    "values": "240",
                    "source": "Imported from CSV",
                    "is_formula": False,
                },
                {
                    "letter": "B",
                    "name": "Signal",
                    "role": "Y",
                    "units": "a.u.",
                    "values": "240",
                    "source": "Formula column",
                    "is_formula": True,
                },
                {
                    "letter": "C",
                    "name": "Reference",
                    "role": "Y",
                    "units": "a.u.",
                    "values": "240",
                    "source": "Imported from CSV",
                    "is_formula": False,
                },
            ],
            "properties": [
                {"label": "Type", "value": "Worksheet", "mono": False},
                {"label": "Workbook", "value": "Book1", "mono": False},
                {"label": "Rows", "value": "240", "mono": True},
                {"label": "Columns", "value": "3", "mono": True},
                {"label": "Formulas", "value": "1", "mono": True},
                {"label": "Modified", "value": "Today, 12:42", "mono": False},
                {"label": "Project path", "value": "~/Lab/2026/…", "mono": False},
            ],
        },
        "recent": [
            {
                "name": "Damped response",
                "path": "~/Lab/2026/damped_response.rsproj",
                "when": "Just now",
                "open": True,
                "icon": "chart-spline",
            },
            {
                "name": "Calibration curve",
                "path": "~/Lab/2026/calibration_curve.rsproj",
                "when": "Yesterday",
                "open": False,
                "icon": "chart-spline",
            },
            {
                "name": "Battery cycling",
                "path": "~/Lab/2026/battery_cycling.rsproj",
                "when": "3 days ago",
                "open": False,
                "icon": "activity",
            },
        ],
        "used_by": [
            {
                "title": "Damped response",
                "subtitle": "Signal · Reference · 240 pts",
                "icon": "chart-spline",
                "tone": "accent",
            },
            {
                "title": "Peak analysis",
                "subtitle": "Last run · 4 peaks found",
                "icon": "flask-conical",
                "tone": "violet",
            },
        ],
        "selected_footer": "Object selected · Sheet1",
    }

    analysis = {
        "tool_count": 12,
        "session_badge": "4 results in session",
        "recipe_badge": "Unsaved recipe",
        "groups": [
            {
                "label": "SUMMARISE",
                "tools": [
                    {
                        "id": "describe",
                        "name": "Descriptive statistics",
                        "icon": "sigma",
                        "active": False,
                    },
                    {
                        "id": "correlate",
                        "name": "Correlation & covariance",
                        "icon": "chart-scatter",
                        "active": False,
                    },
                    {
                        "id": "histogram",
                        "name": "Histogram & distribution",
                        "icon": "chart-column",
                        "active": False,
                    },
                ],
            },
            {
                "label": "FIT & MODEL",
                "tools": [
                    {
                        "id": "linear",
                        "name": "Linear regression",
                        "icon": "chart-line",
                        "active": False,
                    },
                    {
                        "id": "nls",
                        "name": "Nonlinear least squares",
                        "icon": "chart-spline",
                        "active": False,
                    },
                    {
                        "id": "slope",
                        "name": "Slope over range",
                        "icon": "activity",
                        "active": False,
                    },
                ],
            },
            {
                "label": "PEAKS & SIGNALS",
                "tools": [
                    {
                        "id": "peaks",
                        "name": "Peak analysis",
                        "icon": "waves",
                        "active": True,
                    },
                    {
                        "id": "deconv",
                        "name": "Peak deconvolution",
                        "icon": "layers",
                        "active": False,
                    },
                    {
                        "id": "signals",
                        "name": "Signal processing",
                        "icon": "sliders-horizontal",
                        "active": False,
                    },
                    {
                        "id": "smooth",
                        "name": "Smoothing",
                        "icon": "filter",
                        "active": False,
                    },
                ],
            },
            {
                "label": "TESTS",
                "tools": [
                    {
                        "id": "anova",
                        "name": "t-test & ANOVA",
                        "icon": "flask-conical",
                        "active": False,
                    },
                    {
                        "id": "batch",
                        "name": "Batch statistics",
                        "icon": "database",
                        "active": False,
                    },
                ],
            },
        ],
        "selected_tool": {
            "title": "Peak analysis",
            "subtitle": "Prominence, widths & peak fit",
            "badge": "PEAKS",
            "icon": "waves",
        },
        "form": [
            {"kind": "section", "label": "INPUT DATA", "value": "", "unit": ""},
            {"kind": "select", "label": "Sheet", "value": "Book1 / Sheet1", "unit": ""},
            {"kind": "select", "label": "X column", "value": "X · s", "unit": ""},
            {
                "kind": "select",
                "label": "Y column",
                "value": "Signal · a.u.",
                "unit": "",
            },
            {"kind": "section", "label": "METHOD", "value": "", "unit": ""},
            {
                "kind": "select",
                "label": "Detect",
                "value": "Prominence & width",
                "unit": "",
            },
            {
                "kind": "select",
                "label": "Baseline",
                "value": "SNIP · 32 pts",
                "unit": "",
            },
            {
                "kind": "select",
                "label": "Smoothing",
                "value": "Savitzky–Golay (11, 3)",
                "unit": "",
            },
            {"kind": "section", "label": "PARAMETERS", "value": "", "unit": ""},
            {"kind": "number", "label": "Prominence", "value": "0.08", "unit": "a.u."},
            {"kind": "number", "label": "Min distance", "value": "6", "unit": "pts"},
            {"kind": "number", "label": "Min width", "value": "0.10", "unit": "s"},
            {"kind": "number", "label": "Max peaks", "value": "8", "unit": "peaks"},
        ],
        "toggles": [
            {"label": "Subtract baseline", "on": True},
            {"label": "Detect negative peaks", "on": False},
            {"label": "Refine peak centres", "on": True},
        ],
        "form_note": "Gaussian, Lorentzian or pseudo-Voigt peaks · least-squares refinement",
        "results": {
            "title": "Peak analysis",
            "badge": "PEAKS",
            "run_label": "RUN 12:43",
            "subtitle": "4 peaks found in Signal · Book1 / Sheet1 · 240 points",
            "metrics": [
                {"label": "PEAKS FOUND", "value": "4", "caption": "in 0–10 s window"},
                {"label": "MAX HEIGHT", "value": "0.930", "caption": "a.u. · peak 1"},
                {
                    "label": "MEAN FWHM",
                    "value": "0.98",
                    "caption": "s · width at half max",
                },
                {
                    "label": "R² (FIT)",
                    "value": "0.994",
                    "caption": "pseudo-Voigt model",
                },
            ],
            "preview_title": "Detected peaks · Signal",
            "preview_series_label": "Signal",
            "preview_fit_label": "Fit",
            "preview_x_label": "",
            "preview_x_max": 10.0,
            "preview_y_min": -1.0,
            "preview_y_max": 1.0,
            "preview_curve": signal_pts,
            "preview_fit": [[round(x, 5), round(signal(x), 5)] for x in xs],
            "preview_peaks": [[peak_xs[i], round(peak_ys[i], 5)] for i in range(4)],
            "columns": [
                "#",
                "CENTRE X (S)",
                "HEIGHT",
                "FWHM (S)",
                "PROMINENCE",
                "AREA",
            ],
            "rows": [
                {"n": 1, "values": ["0.49", "0.930", "1.03", "0.451", "1.019"]},
                {"n": 2, "values": ["3.73", "0.450", "1.15", "0.763", "0.553"]},
                {"n": 3, "values": ["6.72", "0.291", "0.89", "0.424", "0.277"]},
                {"n": 4, "values": ["9.55", "0.152", "0.83", "0.046", "0.134"]},
            ],
            "selected_row": 1,
            "curve_selector": "peak_fit · 240 pts",
            "sheet_selector": "Book1 / Sheet1",
            "provenance": "Baseline SNIP · Savitzky–Golay smoothing · prominence ≥ 0.08 a.u.",
        },
    }

    console = {
        "scripts": [
            {
                "name": "Peak fit + annotate",
                "meta": "6 commands · macro",
                "kind": "macro",
                "active": True,
                "playable": True,
            },
            {
                "name": "Baseline + export",
                "meta": "4 commands · macro",
                "kind": "macro",
                "active": False,
                "playable": False,
            },
            {
                "name": "Batch CSV import",
                "meta": "folder recipe",
                "kind": "macro",
                "active": False,
                "playable": False,
            },
            {
                "name": "peak_fit.py",
                "meta": "analysis · matplotlib",
                "kind": "script",
                "active": False,
                "playable": False,
            },
            {
                "name": "batch_export.py",
                "meta": "export all graphs",
                "kind": "script",
                "active": False,
                "playable": False,
            },
            {
                "name": "live_tail.py",
                "meta": "live feed helper",
                "kind": "script",
                "active": False,
                "playable": False,
            },
        ],
        "history": [
            {"command": "show peaks table"},
            {"command": "add column “Peak fit”"},
            {"command": "plot peak_fit"},
            {"command": 'api.analyze("peaks")'},
            {"command": "api.add_columns(…)"},
        ],
        "transcript": [
            {"kind": "command", "lines": ["import numpy as np"], "cont": False},
            {
                "kind": "command",
                "lines": [
                    'peaks = api.analyze("peaks", sheet="Book1/Sheet1",',
                    '        x="X", y="Signal", prominence=0.08, baseline="snip")',
                ],
                "cont": True,
            },
            {
                "kind": "output_card",
                "title": "RESULT  peak result · 4 peaks · R² 0.994",
                "subtitle": "",
                "rows": [
                    ["#", "centre (s)", "height", "fwhm (s)", "prominence", "area"],
                    ["1", "0.49", "0.930", "1.03", "0.451", "1.019"],
                    ["2", "3.73", "0.450", "1.15", "0.763", "0.553"],
                    ["3", "6.72", "0.291", "0.89", "0.424", "0.277"],
                    ["4", "9.55", "0.152", "0.83", "0.046", "0.134"],
                ],
                "footer": 'curve "fit" · 240 points · baseline SNIP(32) · saved to analysis log',
            },
            {
                "kind": "command",
                "lines": [
                    'api.add_columns("Book1/Sheet1", {"Peak fit": peaks.curve("fit")})'
                ],
                "cont": False,
            },
            {
                "kind": "success",
                "text": "Added 1 column · 240 rows · undo: AddColumn(0)",
            },
            {
                "kind": "command",
                "lines": [
                    'api.plot("Book1/Sheet1", x="X", y="Peak fit", style="line")'
                ],
                "cont": False,
            },
            {
                "kind": "success",
                "text": "Added Peak fit to Damped response · Layer 1 · violet",
            },
            {
                "kind": "command",
                "lines": [
                    'api.annotate("Damped response", "4 peaks · mean FWHM 0.98 s",',
                    "               x=0.5, y=0.95)",
                ],
                "cont": True,
            },
            {
                "kind": "success",
                "text": "Annotation added · Figure 1 · undo: AddAnnotation",
            },
            {
                "kind": "comment",
                "text": "# type a command or call api.* — Tab completes",
            },
        ],
        "suggestions": [
            {"name": "api.export_graph(", "kind": "method"},
            {"name": "api.export_bundle(", "kind": "method"},
            {"name": "api.export_sheet(", "kind": "method"},
        ],
        "input": 'api.export("Damped response", "figures/figure1.pdf", dpi=300)',
        "cursor_line": 14,
        "cursor_col": 58,
        "session": {
            "interpreter": "Python 3.12.4",
            "namespace": "api, np",
            "project": "Damped response",
            "undo_step": "18 of 19",
            "last_run": "42 ms",
            "variables": [
                {"name": "peaks", "value_type": "PeakResult"},
                {"name": "fit", "value_type": "ndarray (240,)"},
                {"name": "np", "value_type": "module · numpy"},
                {"name": "api", "value_type": "GraphMatrixAPI"},
            ],
            "recorder_state": "IDLE",
            "connected": True,
        },
        "macro_note": "Every pushed command is captured with its arguments, then saved as a runnable script.",
        "last_run_ms": "42 ms",
        "last_run_points": "240 pts",
        "api_refs": [
            {"call": "api.analyze()", "description": "Run analysis"},
            {"call": "api.add_columns()", "description": "Add curve column"},
            {"call": "api.plot()", "description": "Plot on figure"},
            {"call": "api.export()", "description": "Export figure"},
        ],
        "script_folder": "~/Lab/2026/scripts",
        "script_files": 3,
    }

    def step(number, title, subtitle, time, icon, state="past", tag=""):
        return {
            "number": str(number),
            "title": title,
            "subtitle": subtitle,
            "time": time,
            "icon": icon,
            "state": state,
            "tag": tag,
        }

    timeline = {
        "steps_badge": "19 steps · 2 branches",
        "versions_badge": "2 named versions",
        "branch": "main",
        "steps": [
            step(
                9,
                "Set Y label “Amplitude (a.u.)”",
                "Graph 1 · Layer 1",
                "12:18",
                "type",
            ),
            step(
                10,
                "Move legend to top-right",
                "Drag · WYSIWYG layout override",
                "12:19",
                "move",
            ),
            step(
                11,
                "Set column formula in Signal",
                "Book1 / Sheet1 · +0.9*exp(-0.25*A)+sin(2.2*A+0.3)",
                "12:21",
                "table-2",
                tag="BRANCH",
            ),
            step(
                12,
                "Run Peak analysis",
                "4 peaks · prominence 0.08 a.u. · SNIP baseline",
                "12:24",
                "waves",
            ),
            step(
                13,
                "Add curve “Peak fit” as column D",
                "Book1 / Sheet1 · 240 values",
                "12:27",
                "plus",
            ),
            step(
                14,
                "Plot Peak fit on Damped response",
                "Layer 1 · line · violet",
                "12:28",
                "chart-spline",
            ),
            step(
                15,
                "Add annotation “Peak A”",
                "Figure 1 · x 0.40 · y 0.55",
                "12:30",
                "type",
            ),
            step(
                16,
                "Drag annotation to (146, 94)",
                "WYSIWYG layout override",
                "12:31",
                "move",
            ),
            step(
                17, "Toggle data readout", "View · hover preview", "12:32", "crosshair"
            ),
            step(
                18,
                "Paste range B12:C15",
                "Worksheet · 4 rows × 2 cols · 8 cells",
                "12:34",
                "table-2",
                state="current",
                tag="CURRENT",
            ),
            step(
                19,
                "Set figure title “Damped response”",
                "Future step · stays on main branch",
                "–",
                "type",
                state="future",
                tag="REDO",
            ),
        ],
        "side_label": "SIDE BRANCH · robust-fit",
        "side_detail": "forked from step 11",
        "side_steps": [
            step(
                "B1",
                "Switch fit model to robust",
                "Nonlinear fit · Huber loss",
                "12:22",
                "sliders-horizontal",
                state="side",
                tag="SIDE BRANCH",
            ),
            step(
                "B2",
                "Refit peaks & compare residuals",
                "R² 0.991 · 2 curves",
                "12:24",
                "waves",
                state="side",
                tag="SIDE BRANCH",
            ),
        ],
        "selected": {
            "number": 18,
            "title": "Paste range B12:C15",
            "time": "Current state · today 12:34:08",
            "icon": "table-2",
            "badges": ["CURRENT", "SET CELLS", "UNDOABLE"],
            "rows": [
                {"label": "Command", "value": "SetCellsCommand", "mono": True},
                {"label": "Target", "value": "Book1 / Sheet1", "mono": False},
                {
                    "label": "Range",
                    "value": "B12:C15   (4 × 2 = 8 cells)",
                    "mono": False,
                },
                {"label": "Values", "value": "Undo buffer · 8 values", "mono": False},
                {"label": "Queue", "value": "Step 18 of 19 · redo 1", "mono": False},
            ],
            "affects": [
                {
                    "title": "Book1 / Sheet1",
                    "subtitle": "8 cells updated · Signal & Reference",
                    "icon": "table-2",
                    "tone": "accent",
                },
                {
                    "title": "Damped response",
                    "subtitle": "Linked brushing · 4 rows highlighted",
                    "icon": "chart-spline",
                    "tone": "amber",
                },
            ],
            "note": "Restoring rewinds the project; future steps remain on their branch.",
            "undo_snippet": "",
        },
        "versions": [
            {
                "name": "v1.3 · Peak fit ready",
                "when": "Today 12:26 · step 14",
                "step": 14,
                "current": True,
            },
            {
                "name": "v1.2 · Baseline removed",
                "when": "Today 11:40 · step 8",
                "step": 8,
                "current": False,
            },
        ],
        "footer": "Click any step to jump — future steps stay on their branch and can be redone.",
    }

    export = {
        "formats": [
            {"id": "png", "name": "PNG", "kind": "Raster", "active": True},
            {"id": "pdf", "name": "PDF", "kind": "Vector", "active": False},
            {"id": "svg", "name": "SVG", "kind": "Vector", "active": False},
            {"id": "eps", "name": "EPS", "kind": "Vector", "active": False},
            {"id": "tiff", "name": "TIFF", "kind": "Raster", "active": False},
            {"id": "jpeg", "name": "JPEG", "kind": "Raster", "active": False},
        ],
        "width_mm": "180",
        "height_mm": "120",
        "resolution": "300",
        "preserve_zoom": False,
        "transparent": False,
        "white_print": True,
        "include_grid": True,
        "match_aspect": True,
        "save_to": "~/Lab/2026/figures/damped_response.png",
        "summary": "Publication-ready, WYSIWYG output",
        "dimensions": "180 × 120 mm at 300 DPI · 2126 × 1417 px",
        "active_format": "png",
    }

    return {
        "revision": 19,
        "project": {
            "name": "Damped response",
            "file_name": "damped_response.rsproj",
            "path": "~/Lab/2026/damped_response.rsproj",
            "dirty": True,
            "active_graph": 0,
            "active_sheet": 0,
            "graphs": [
                {"name": "Damped response", "plots": 5},
                {"name": "Calibration curve", "plots": 4},
            ],
            "sheets": [
                {"name": "Sheet1", "rows": 240, "cols": 3},
                {"name": "Peaks", "rows": 48, "cols": 4},
                {"name": "Spectrum", "rows": 1024, "cols": 2},
            ],
            "recent": explorer["recent"],
            "live": {
                "source": "live_scan.csv → Sheet1",
                "target": "tailing · 2 Hz · 1,204 rows",
                "detail": "live feed",
                "live": True,
            },
            "scripts": [
                {"name": "peak_fit.py", "meta": "macro"},
                {"name": "batch_export.py", "meta": "script"},
                {"name": "live_tail.py", "meta": "script"},
            ],
            "modified": "12:42",
        },
        "figure": figure,
        "worksheet": worksheet,
        "explorer": explorer,
        "analysis": analysis,
        "console": console,
        "timeline": timeline,
        "export": export,
    }


def build_demo_snapshot() -> dict:
    """Return a fresh copy of the Precision Instrument demo snapshot."""
    return copy.deepcopy(build())
