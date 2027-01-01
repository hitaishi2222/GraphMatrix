"""Visual screenshot assets referenced by the README."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def test_maximized_grid_screenshot_asset_matches_documented_size():
    path = ROOT / "assets" / "screenshots" / "graph-grid-maximized.png"
    assert path.is_file()
    with Image.open(path) as image:
        assert image.size == (1600, 970)
