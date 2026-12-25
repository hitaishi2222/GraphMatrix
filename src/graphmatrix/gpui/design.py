"""Precision Instrument design tokens for the GraphMatrix GPUI shell.

The values here are transcribed from the ``ui_plan.fig`` design system page
(``GRAPHMATRIX · DESIGN SYSTEM · V0.1 · DEC 2026``).  They are pure data and
Qt-free so both the declarative UI builders and the Scene2D canvas renderers
can share one palette, spacing rhythm and typography scale.

The native GPUI widget host owns chrome painting for standard widgets; the
tokens below drive the figure/worksheet Scene2D surfaces, the status bar,
selection chrome and any accent colours the shell emits itself.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Colour tokens
# ---------------------------------------------------------------------------

DARK: Final[dict[str, str]] = {
    "bg.base": "#080B10",
    "bg.chrome": "#0C1118",
    "bg.panel": "#0F1620",
    "bg.input": "#0A1018",
    "bg.elevated": "#18222F",
    "bg.popover": "#151F2C",
    "border.subtle": "#1C2837",
    "border.strong": "#2B3B50",
    "text.primary": "#E9EFF6",
    "text.secondary": "#95A5B9",
    "text.tertiary": "#607289",
    "text.muted": "#3F5065",
    "accent.photon": "#46DCC7",
    "accent.soft": "#0F302E",
    "accent.border": "#1E5F58",
    "signal.amber": "#F5B455",
    "danger": "#F07178",
    "analysis.violet": "#A99BFF",
    "canvas.grid": "#101924",
    "canvas.grid-line": "#162332",
}

LIGHT: Final[dict[str, str]] = {
    "bg.base": "#E8EDF3",
    "bg.chrome": "#F7F9FC",
    "bg.panel": "#FFFFFF",
    "bg.input": "#FFFFFF",
    "bg.elevated": "#FFFFFF",
    "bg.popover": "#FFFFFF",
    "border.subtle": "#DCE4ED",
    "border.strong": "#C4D0DE",
    "text.primary": "#152033",
    "text.secondary": "#52627A",
    "text.tertiary": "#7A899D",
    "text.muted": "#A6B3C3",
    "accent.photon": "#0E9F8F",
    "accent.soft": "#E1F5F1",
    "accent.border": "#9ADBD2",
    "signal.amber": "#B36B08",
    "danger": "#C43B47",
    "analysis.violet": "#6353D6",
    "canvas.grid": "#E7ECF3",
    "canvas.grid-line": "#D6DFE9",
}

#: Publication paper + ink roles are identical in dark and light chrome; the
#: figure page itself is always a light sheet on the blueprint workspace.
PAPER: Final[dict[str, str]] = {
    "paper": "#FCFCF8",
    "ink": "#18222F",
    "ink.secondary": "#4C5B6D",
    "paper.grid": "#DCE4ED",
    "data.signal": "#0C8C93",
    "data.reference": "#D8524F",
    "data.fit": "#6B5BE0",
    "data.peak": "#F5B455",
    "blueprint.grid": "#101924",
    "blueprint.line": "#162332",
}

#: Ordered series cycle for GPUI preview surfaces.
SERIES_PALETTE: Final[tuple[str, ...]] = (
    PAPER["data.signal"],
    PAPER["data.reference"],
    PAPER["data.fit"],
    PAPER["data.peak"],
    "#4FA6D9",
    "#C77DBA",
    "#7AB87A",
    "#8B95A7",
)

# ---------------------------------------------------------------------------
# Typography scale (px)
# ---------------------------------------------------------------------------

TYPOGRAPHY: Final[dict[str, dict[str, float]]] = {
    "display": {"size": 30.0, "weight": 700.0},
    "heading": {"size": 20.0, "weight": 700.0},
    "title": {"size": 13.0, "weight": 600.0},
    "body": {"size": 12.5, "weight": 500.0},
    "secondary": {"size": 11.5, "weight": 400.0},
    "label": {"size": 9.5, "weight": 700.0, "tracking": 0.11},
    "formula": {"size": 11.5, "weight": 400.0},
    "numeric": {"size": 10.5, "weight": 400.0},
    "figure.title": {"size": 17.0, "weight": 700.0},
    "figure.label": {"size": 11.5, "weight": 600.0},
    "figure.tick": {"size": 10.0, "weight": 400.0},
    "figure.legend": {"size": 10.0, "weight": 600.0},
}

FONT_SANS: Final[str] = "Inter"
FONT_MONO: Final[str] = "JetBrains Mono"

# ---------------------------------------------------------------------------
# Spacing, shape, sizing and motion (4 px rhythm)
# ---------------------------------------------------------------------------

SPACING: Final[dict[str, float]] = {
    "icon": 4.0,
    "control": 8.0,
    "card": 12.0,
    "section": 16.0,
    "panel": 24.0,
    "group": 32.0,
    "page": 48.0,
}

RADIUS: Final[dict[str, float]] = {
    "xs": 4.0,
    "sm": 6.0,
    "md": 8.0,
    "lg": 10.0,
    "xl": 14.0,
}

SIZES: Final[dict[str, float]] = {
    "control.min": 26.0,
    "control.max": 32.0,
    "menu_bar": 40.0,
    "toolbar": 46.0,
    "status_bar": 26.0,
    "nav": 216.0,
    "inspector": 308.0,
    "inspector_rail": 42.0,
    "canvas_tab_bar": 36.0,
    "sheet_tab_bar": 32.0,
    "dialog": 684.0,
    "figure_width_mm": 180.0,
    "figure_height_mm": 120.0,
    "figure_dpi": 300.0,
}

MOTION: Final[dict[str, float]] = {
    "hover_ms": 90.0,
    "menu_ms": 120.0,
    "inspector_ms": 160.0,
    "tooltip_delay_ms": 350.0,
}

#: Status-bar working loop: Explore → Figure → Worksheet → Analyze → Apply → Ship.
WORKING_LOOP: Final[tuple[tuple[str, str], ...]] = (
    ("Explore", "Open project, inspect tree, metadata & recent work."),
    ("Figure", "Select, drag, resize and edit directly on the paper."),
    ("Worksheet", "Formula bar, ranges, column properties and fill tools."),
    ("Analyze", "Peaks, fits, signal processing and statistical tests."),
    ("Apply", "Add curve as columns, plot on the active graph, annotate."),
    ("Ship", "Export WYSIWYG figure, script or timeline snapshot."),
)

WORKSPACE_ORDER: Final[tuple[str, ...]] = (
    "figure",
    "worksheet",
    "explorer",
    "analysis",
    "console",
    "timeline",
)

WORKSPACE_NUMBERS: Final[dict[str, int]] = {
    "figure": 1,
    "worksheet": 2,
    "explorer": 3,
    "analysis": 4,
    "console": 5,
    "timeline": 6,
}

_LIGHT_THEME_IDS = frozenset(
    {
        "classic-light",
        "modern-light",
        "shadcn-light",
        "precision-light",
        "light",
    }
)


def is_light_theme(theme_id: str | None) -> bool:
    """Return ``True`` when ``theme_id`` names a light appearance preset."""
    text = str(theme_id or "").strip().lower()
    if text in _LIGHT_THEME_IDS:
        return True
    return text.endswith("-light") or text == "light"


def colors_for(theme_id: str | None = None) -> dict[str, str]:
    """Return the chrome/UI token table for the active appearance."""
    return dict(LIGHT if is_light_theme(theme_id) else DARK)


def token(name: str, theme_id: str | None = None) -> str:
    """Look up one UI token, falling back to paper roles and dark chrome."""
    table = colors_for(theme_id)
    if name in table:
        return table[name]
    if name in PAPER:
        return PAPER[name]
    raise KeyError(name)


def _hex_color(value: str, alpha: int = 255) -> dict[str, int]:
    text = value.lstrip("#")
    return {
        "r": int(text[0:2], 16),
        "g": int(text[2:4], 16),
        "b": int(text[4:6], 16),
        "a": int(alpha),
    }


def _blend(first: str, second: str, amount: float) -> str:
    one = _hex_color(first)
    two = _hex_color(second)
    channels = (
        round(one[channel] + (two[channel] - one[channel]) * amount)
        for channel in ("r", "g", "b")
    )
    return "#{:02X}{:02X}{:02X}".format(*channels)


def host_theme_bundle(theme_id: str | None) -> dict[str, object] | None:
    """Return a community theme bundle for the Precision Instrument chrome.

    Only the dark and light shell presets map to the design system; other
    host presets (midnight, forest, Carbon variants) stay native themes. The
    native host applies the returned bundle through ``themes.community_activate``.
    """
    key = str(theme_id or "").strip().lower()
    if key not in {"dark", "light"}:
        return None
    table = LIGHT if key == "light" else DARK
    name = (
        "Precision Instrument Light" if key == "light" else "Precision Instrument Dark"
    )
    accent = table["accent.photon"]
    accent_hover = _blend(accent, "#FFFFFF" if key == "dark" else "#000000", 0.16)
    ink = table["text.primary"]
    panel = table["bg.panel"]
    base = table["bg.base"]
    border = table["border.subtle"]
    success = accent
    warning = table["signal.amber"]
    error = table["danger"]
    info = table["analysis.violet"]
    band_colors = [
        PAPER["data.signal"],
        PAPER["data.reference"],
        PAPER["data.fit"],
        PAPER["data.peak"],
        "#4FA6D9",
        "#C77DBA",
        "#7AB87A",
        "#8B95A7",
    ]
    theme: dict[str, object] = {
        "name": name,
        "background": _hex_color(base),
        "background_secondary": _hex_color(table["bg.chrome"]),
        "background_tertiary": _hex_color(panel),
        "surface": _hex_color(panel),
        "surface_hover": _hex_color(table["bg.elevated"]),
        "surface_selected": _hex_color(table["accent.soft"]),
        "text_primary": _hex_color(ink),
        "text_secondary": _hex_color(table["text.secondary"]),
        "text_muted": _hex_color(table["text.tertiary"]),
        "text_disabled": _hex_color(table["text.muted"]),
        "border": _hex_color(border),
        "border_focused": _hex_color(accent),
        "accent": _hex_color(accent),
        "accent_hover": _hex_color(accent_hover),
        "accent_muted": _hex_color(table["accent.soft"]),
        "text_on_accent": _hex_color("#06131A"),
        "text_on_accent_muted": _hex_color("#06131A", 204),
        "success": _hex_color(success),
        "warning": _hex_color(warning),
        "error": _hex_color(error),
        "info": _hex_color(info),
        "meter_normal": _hex_color(success),
        "meter_warning": _hex_color(warning),
        "meter_clip": _hex_color(error),
        "button_mute_active": _hex_color(error),
        "button_solo_active": _hex_color(warning),
        "button_dim_active": _hex_color(info),
        "progress_bar_bg": _hex_color(border),
        "progress_bar_fill": _hex_color(accent),
        "toast_success_bg": _hex_color(table["accent.soft"]),
        "toast_error_bg": _hex_color(error, 40),
        "toast_info_bg": _hex_color(info, 40),
        "toast_warning_bg": _hex_color(warning, 40),
        "plugin_colors": {
            "eq": _hex_color(accent),
            "gain": _hex_color(success),
            "upmixer": _hex_color(info),
            "compressor": _hex_color(error),
            "limiter": _hex_color(warning),
            "gate": _hex_color(warning),
            "loudness": _hex_color(info),
            "binaural": _hex_color("#C77DBA"),
            "convolution": _hex_color(accent),
            "monitor": _hex_color(success),
            "spectrum": _hex_color(info),
            "mute_solo": _hex_color(info),
        },
        "graph_colors": {
            "input": _hex_color(info),
            "target": _hex_color(success),
            "filter_response": _hex_color(accent),
            "corrected": _hex_color(accent),
            "error": _hex_color(error),
            "deviation": _hex_color(info),
            "grid": _hex_color(border, 50),
            "secondary_line": _hex_color(table["text.secondary"]),
            "directivity_er": _hex_color("#C77DBA"),
            "directivity_sp": _hex_color(info),
        },
        "band_colors": [_hex_color(color) for color in band_colors],
        "eq_curve_colors": {
            "background": _hex_color(panel),
            "grid": _hex_color(border, 60),
            "curve_boost": _hex_color(accent),
            "curve_cut": _hex_color(error),
            "fill_boost": _hex_color(accent, 64),
            "fill_cut": _hex_color(error, 64),
            "zero_line": _hex_color(border, 100),
        },
        "spectrum_colors": {
            "background": _hex_color(base),
            "bass": _hex_color(accent),
            "mids": _hex_color(warning),
            "treble": _hex_color(error),
        },
        "meter_colors": {
            "background": _hex_color(panel),
            "normal": _hex_color(success),
            "warning": _hex_color(warning),
            "clip": _hex_color(error),
            "peak": _hex_color(ink),
            "text": _hex_color(table["text.secondary"]),
        },
        "peak_indicator": _hex_color(ink),
        "drag_over_highlight": _hex_color(accent, 64),
        "drag_over_border": _hex_color(accent),
        "neutral_indicator": _hex_color(accent),
        "warning_background": _hex_color(warning, 51),
        "knob_color": _hex_color(ink),
        "optimization_color": _hex_color(info),
        "grid_color": _hex_color(border, 40),
        "separator_size": 20.0,
        "font_family": FONT_SANS,
        "design_language": "neutral",
    }
    return {
        "manifest": {
            "schema_version": 1,
            "id": f"precision-{key}",
            "display_name": name,
            "author": "GraphMatrix",
            "license": "MIT",
            "tags": ["graphite", "photon"],
        },
        "theme": theme,
    }


__all__ = [
    "DARK",
    "FONT_MONO",
    "FONT_SANS",
    "LIGHT",
    "MOTION",
    "PAPER",
    "RADIUS",
    "SERIES_PALETTE",
    "SIZES",
    "SPACING",
    "TYPOGRAPHY",
    "WORKING_LOOP",
    "WORKSPACE_NUMBERS",
    "WORKSPACE_ORDER",
    "colors_for",
    "host_theme_bundle",
    "is_light_theme",
    "token",
]
