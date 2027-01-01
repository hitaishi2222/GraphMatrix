"""Render graphs headlessly with the native GPUI figure renderer.

The desktop app and the Rust ``graphmatrix-gpui`` binary share
``gm_figure::figure_svg``. Headless exports (MCP, CLI, scripting) try this
renderer first so their files match the GPUI design; when the native binary
is unavailable (or cannot produce a format such as PDF without
``rsvg-convert``) callers fall back to the matplotlib exporter.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path
from typing import Any

from graphmatrix.log import get_logger

log = get_logger(__name__)

_NATIVE_FORMATS = {
    "svg",
    "png",
    "jpg",
    "jpeg",
    "tif",
    "tiff",
    "pdf",
    "eps",
    "ps",
}


def figure_payload(
    graph: Any,
    project: Any,
    *,
    width_mm: float | None = None,
    height_mm: float | None = None,
    dpi: int | None = None,
    white_background: bool = False,
    theme: str = "",
    aspect: float | None = None,
) -> dict[str, Any]:
    """Build the GPUI Figure DTO for one graph using the bridge runtime."""
    from graphmatrix.bridge.runtime import BridgeRuntime

    runtime = BridgeRuntime()
    runtime.ws_ui["linked"] = False
    runtime.state.project = project
    runtime.state.active_graph_name = getattr(graph, "name", None)
    fig = runtime._figure_from_state(
        copy.deepcopy(runtime.demo["figure"]), graph_override=graph
    )
    if width_mm is not None:
        fig["width_mm"] = float(width_mm)
    if height_mm is not None:
        fig["height_mm"] = float(height_mm)
    if aspect:
        width = float(fig.get("width_mm") or 100.0)
        fig["height_mm"] = width / max(0.05, float(aspect))
    if dpi is not None:
        fig["dpi"] = int(dpi)
    plot_theme = str(fig.get("plot_theme") or "")
    journal = str(getattr(graph, "journal_preset", "") or "")
    if white_background or (journal and not plot_theme):
        fig["plot_theme"] = "plot-publication"
    elif theme and not plot_theme:
        fig["plot_theme"] = theme
    return fig


def try_export_graph_native(
    graph: Any,
    project: Any,
    path: str | Path,
    *,
    width_mm: float | None = None,
    height_mm: float | None = None,
    dpi: int = 300,
    transparent: bool = False,
    white_background: bool = False,
    theme: str = "",
    aspect: float | None = None,
    scale: float = 1.0,
) -> bool:
    """Export through ``graphmatrix-gpui --headless-export`` when possible.

    Returns True when the native renderer wrote the file; False means the
    caller should use the Python/matplotlib fallback.
    """
    if abs(float(scale) - 1.0) > 1e-6:
        return False
    path = Path(path)
    fmt = path.suffix.lower().lstrip(".")
    if fmt not in _NATIVE_FORMATS:
        return False
    from graphmatrix.launcher import find_gpui_binary

    binary = find_gpui_binary()
    if not binary:
        return False
    try:
        figure = figure_payload(
            graph,
            project,
            width_mm=width_mm,
            height_mm=height_mm,
            dpi=dpi,
            white_background=white_background,
            theme=theme,
            aspect=aspect,
        )
    except Exception as exc:  # noqa: BLE001 - fall back to the Python exporter
        log.debug("native figure payload failed for %s: %s", path, exc)
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    request = {
        "figure": figure,
        "path": str(path),
        "format": fmt,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "dpi": dpi,
        "transparent": bool(transparent),
    }
    try:
        proc = subprocess.run(  # noqa: S603 - binary from the app launcher
            [binary, "--headless-export"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("native export unavailable for %s: %s", path, exc)
        return False
    if proc.returncode != 0 or not path.is_file() or path.stat().st_size == 0:
        log.debug(
            "native export failed for %s (%s): %s",
            path,
            proc.returncode,
            proc.stderr.strip()[-400:],
        )
        return False
    return True
