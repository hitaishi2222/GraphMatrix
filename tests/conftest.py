"""Shared pytest setup."""

import os

import pytest

# Qt tests must run headless on machines without a display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _isolate_gpui_preferences(tmp_path, monkeypatch):
    """Keep GPUI preference writes inside each test's temp directory."""
    monkeypatch.setenv("GRAPHMATRIX_GPUI_PREFS", str(tmp_path / "gpui_prefs.json"))
