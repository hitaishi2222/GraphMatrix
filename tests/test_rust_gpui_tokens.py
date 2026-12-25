"""Parity checks between Rust gm-ui tokens and the Python design system."""

from __future__ import annotations

import re
from pathlib import Path

from graphmatrix.gpui import design

ROOT = Path(__file__).resolve().parents[1]
TOKENS = (ROOT / "crates" / "gm-ui" / "src" / "tokens.rs").read_text(encoding="utf-8")

FIELD_TO_TOKEN = {
    "bg_base": "bg.base",
    "bg_chrome": "bg.chrome",
    "bg_panel": "bg.panel",
    "bg_input": "bg.input",
    "bg_elevated": "bg.elevated",
    "bg_popover": "bg.popover",
    "border_subtle": "border.subtle",
    "border_strong": "border.strong",
    "text_primary": "text.primary",
    "text_secondary": "text.secondary",
    "text_tertiary": "text.tertiary",
    "text_muted": "text.muted",
    "accent": "accent.photon",
    "accent_soft": "accent.soft",
    "accent_border": "accent.border",
    "amber": "signal.amber",
    "danger": "danger",
    "violet": "analysis.violet",
}


def _palette(name: str) -> dict[str, str]:
    match = re.search(
        rf"pub const {name}: Palette = Palette \{{(.*?)\}};", TOKENS, re.S
    )
    assert match, f"missing {name} palette in tokens.rs"
    return dict(re.findall(r"(\w+):\s*0x([0-9A-Fa-f]{6})", match.group(1)))


def test_rust_dark_and_light_palettes_match_python_design_tokens():
    for rust_name, python_table in (("DARK", design.DARK), ("LIGHT", design.LIGHT)):
        rust = _palette(rust_name)
        for field, token in FIELD_TO_TOKEN.items():
            assert field in rust, (rust_name, field)
            assert "#" + rust[field].upper() == python_table[token].upper(), (
                rust_name,
                field,
                token,
            )
    dark = _palette("DARK")
    light = _palette("LIGHT")
    assert "#" + dark["grid_minor"].upper() == design.DARK["canvas.grid"].upper()
    assert "#" + light["canvas_bg"].upper() == design.LIGHT["canvas.grid"].upper()


def test_rust_paper_and_series_palette_match_design():
    assert design.PAPER["paper"].upper() == "#FCFCF8"
    paper_block = re.search(r"pub mod paper \{(.*?)\n\}", TOKENS, re.S)
    assert paper_block
    block = paper_block.group(1)
    assert "PAPER: u32 = 0xFCFCF8" in block
    assert "INK: u32 = 0x18222F" in block
    assert "DATA_SIGNAL: u32 = 0x0C8C93" in block
    assert "DATA_REFERENCE: u32 = 0xD8524F" in block
    assert "DATA_FIT: u32 = 0x6B5BE0" in block
    assert "DATA_PEAK: u32 = 0xF5B455" in block
    for color in design.SERIES_PALETTE[:4]:
        assert f"0x{color.lstrip('#').upper()}" in block


def test_rust_shell_metrics_match_design_sizes():
    expected = {
        "MENU_BAR": "menu_bar",
        "TOOLBAR": "toolbar",
        "STATUS_BAR": "status_bar",
        "CANVAS_TAB_BAR": "canvas_tab_bar",
        "SHEET_TAB_BAR": "sheet_tab_bar",
        "DIALOG": "dialog",
    }
    for const, key in expected.items():
        match = re.search(rf"pub const {const}: f32 = ([0-9.]+);", TOKENS)
        assert match, const
        assert float(match.group(1)) == float(design.SIZES[key])
    for name, value in (("NAV", 216.0), ("INSPECTOR", 308.0), ("INSPECTOR_RAIL", 42.0)):
        match = re.search(rf"pub const {name}: f32 = ([0-9.]+);", TOKENS)
        assert match and float(match.group(1)) == value
