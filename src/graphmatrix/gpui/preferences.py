"""Persisted preferences and recent projects for the GPUI frontend.

Kept Qt-free and JSON-backed so the state layer stays headless-testable. The
Qt frontend stores equivalent settings in ``QSettings``; this module gives the
GPUI shell the same persistence without importing Qt.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

RECENT_LIMIT = 5
APP_NAME = "graphmatrix"

EXPORT_FORMATS = ("pdf", "svg", "eps", "png", "tif", "jpg")

#: Window chrome themes supported by the native GPUI mini-app shell.
SHELL_THEMES: tuple[tuple[str, str], ...] = (
    ("dark", "Dark"),
    ("light", "Light"),
    ("midnight", "Midnight"),
    ("forest", "Forest"),
    ("black_and_white", "High contrast (black & white)"),
    ("onyx", "Onyx"),
    ("carbon_white", "Carbon White"),
    ("carbon_gray_10", "Carbon Gray 10"),
    ("carbon_gray_90", "Carbon Gray 90"),
    ("carbon_gray_100", "Carbon Gray 100"),
)
SHELL_THEME_IDS = frozenset(theme_id for theme_id, _label in SHELL_THEMES)
SHELL_THEME_LABELS = dict(SHELL_THEMES)

DEFAULTS: dict[str, Any] = {
    "theme": "classic-dark",
    "shell_theme": "dark",
    "export_format": "pdf",
    "export_dpi": 300,
    "export_width_mm": 180.0,
    "export_height_mm": 120.0,
    "export_transparent": False,
    "export_white_background": False,
    "export_match_aspect": True,
    "export_show_grid": False,
    "default_graph_type": "simple",
    "new_column_decimals": -1,
    "wheel_zoom": True,
    "warn_on_discard": True,
    "autosave_minutes": 5,
    "recent_projects": [],
    "shortcuts": {},
    "console_history": [],
}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_NAME


def preferences_path() -> Path:
    override = os.environ.get("GRAPHMATRIX_GPUI_PREFS")
    if override:
        return Path(override)
    return config_dir() / "gpui_preferences.json"


def default_preferences() -> dict[str, Any]:
    return copy.deepcopy(DEFAULTS)


def normalise_shell_theme(value: Any) -> str:
    """Return a host-supported window chrome theme id (default ``dark``)."""
    candidate = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return candidate if candidate in SHELL_THEME_IDS else "dark"


def load_preferences(path: str | Path | None = None) -> dict[str, Any]:
    """Load preferences, merging missing keys from defaults.

    Unreadable or malformed files fall back to defaults so a corrupt config can
    never prevent the app from launching.
    """
    target = Path(path) if path is not None else preferences_path()
    prefs = default_preferences()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return prefs
    if not isinstance(raw, dict):
        return prefs
    for key, default in DEFAULTS.items():
        if key not in raw:
            continue
        value = raw[key]
        if isinstance(default, bool):
            prefs[key] = bool(value)
        elif isinstance(default, (int, float)) and not isinstance(default, bool):
            try:
                number = float(value)
                prefs[key] = int(number) if isinstance(default, int) else number
            except (TypeError, ValueError):
                prefs[key] = default
        elif isinstance(default, dict):
            prefs[key] = dict(value) if isinstance(value, dict) else dict(default)
        elif isinstance(default, list):
            prefs[key] = list(value) if isinstance(value, list) else list(default)
        else:
            prefs[key] = value
    prefs["shell_theme"] = normalise_shell_theme(prefs.get("shell_theme"))
    prefs["recent_projects"] = [str(item) for item in prefs.get("recent_projects", [])]
    prefs["shortcuts"] = {
        str(key): str(value)
        for key, value in dict(prefs.get("shortcuts", {})).items()
        if str(value).strip()
    }
    prefs["console_history"] = [str(item) for item in prefs.get("console_history", [])]
    return prefs


def save_preferences(prefs: dict[str, Any], path: str | Path | None = None) -> Path:
    target = Path(path) if path is not None else preferences_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(prefs, indent=2, sort_keys=True), encoding="utf-8")
    except OSError:
        pass
    return target


def remember_recent(
    prefs: dict[str, Any], path: str | Path, *, limit: int = RECENT_LIMIT
) -> list[str]:
    """Put ``path`` first in the recent list, de-duplicated and capped."""
    text = str(path)
    rest = [item for item in prefs.get("recent_projects", []) if item != text]
    recent = [text, *rest][: max(1, int(limit))]
    prefs["recent_projects"] = recent
    return recent


def prune_recent(prefs: dict[str, Any]) -> list[str]:
    """Drop recent entries whose file no longer exists."""
    recent = [str(item) for item in prefs.get("recent_projects", [])]
    alive = [item for item in recent if Path(item).is_file()]
    prefs["recent_projects"] = alive
    return alive


__all__ = [
    "APP_NAME",
    "DEFAULTS",
    "EXPORT_FORMATS",
    "RECENT_LIMIT",
    "SHELL_THEMES",
    "SHELL_THEME_IDS",
    "SHELL_THEME_LABELS",
    "config_dir",
    "default_preferences",
    "load_preferences",
    "normalise_shell_theme",
    "preferences_path",
    "prune_recent",
    "remember_recent",
    "save_preferences",
]
