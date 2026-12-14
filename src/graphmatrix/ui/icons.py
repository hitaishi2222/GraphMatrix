"""Lucide-style SVG icons for the UI, colourised for the active theme.

Two families live here:

* the *project* icons (``database``, ``folder``, ``file-text``, ``columns``,
  ``line-chart``), which are coloured per object kind so the Project Explorer
  reads at a glance;
* the *chrome* icons (``ui_icon``) used by the toolbar, the canvas tools and
  the dialogs. They are drawn in the current text colour, so they follow the
  theme instead of keeping a stale tint.

All of them are inline SVG, so the application ships without image assets and
every icon is crisp at any DPI.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer

from graphmatrix.ui import theme

#: The marker codes the Symbol menu offers, with the name of each shape.
MARKERS = {
    "o": "Circle",
    "s": "Square",
    "^": "Triangle up",
    "v": "Triangle down",
    "d": "Diamond",
    "+": "Plus",
    "x": "Cross",
    "*": "Star",
    "": "None",
}

#: Project-tree icons: the SVG body of each Lucide glyph.
_LUCIDE = {
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "file-text": '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M14 2v5a1 1 0 0 0 1 1h5M10 9H8M16 13H8M16 17H8"/>',
    "columns": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M12 3v18"/>',
    "line-chart": '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="m19 9-5 5-4-4-3 3"/>',
}


#: Icons for the application chrome (toolbar, canvas tools, dialogs).
_UI_ICONS = {
    "file-plus": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M12 18v-6"/><path d="M9 15h6"/>',
    "folder-open": '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
    "save": '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7"/><path d="M7 3v4a1 1 0 0 0 1 1h7"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
    "undo": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11"/>',
    "redo": '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5A5.5 5.5 0 0 0 4 14.5 5.5 5.5 0 0 0 9.5 20H13"/>',
    "book-plus": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20"/>',
    "table": '<path d="M12 3v18"/><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/>',
    "line-chart": '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="m19 9-5 5-4-4-3 3"/>',
    "flask": '<path d="M10 2v7.31"/><path d="M14 9.3V1.99"/><path d="M8.5 2h7"/><path d="M14 9.3a6.5 6.5 0 1 1-4 0"/><path d="M5.52 16h12.96"/>',
    "sigma": '<path d="M18 7V5a1 1 0 0 0-1-1H6.5a.5.5 0 0 0-.4.8l4.5 6a2 2 0 0 1 0 2.4l-4.5 6a.5.5 0 0 0 .4.8H17a1 1 0 0 0 1-1v-2"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>',
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/>',
    "keyboard": '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="M6 8h.01"/><path d="M10 8h.01"/><path d="M14 8h.01"/><path d="M18 8h.01"/><path d="M8 12h.01"/><path d="M12 12h.01"/><path d="M16 12h.01"/><path d="M7 16h10"/>',
    "settings": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    "command": '<path d="M15 6v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3"/>',
    "zoom-in": '<circle cx="11" cy="11" r="8"/><line x1="21" x2="16.65" y1="21" y2="16.65"/><line x1="11" x2="11" y1="8" y2="14"/><line x1="8" x2="14" y1="11" y2="11"/>',
    "zoom-out": '<circle cx="11" cy="11" r="8"/><line x1="21" x2="16.65" y1="21" y2="16.65"/><line x1="8" x2="14" y1="11" y2="11"/>',
    "scan": '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><rect width="7" height="7" x="3" y="3" rx="1"/>',
    "crosshair": '<circle cx="12" cy="12" r="10"/><line x1="22" x2="18" y1="12" y2="12"/><line x1="6" x2="2" y1="12" y2="12"/><line x1="12" x2="12" y1="6" y2="2"/><line x1="12" x2="12" y1="18" y2="22"/>',
    "grid": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/><path d="M9 3v18"/><path d="M15 3v18"/>',
    "graph-simple": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m6 16 3-4 3 2 5-6"/>',
    "graph-stack": '<rect x="3" y="3" width="18" height="8" rx="2"/><rect x="3" y="13" width="18" height="8" rx="2"/>',
    "graph-stack-line": '<path d="M3 6c3-3 6 3 9 0s6-3 9 0"/><path d="M3 12c3-3 6 3 9 0s6-3 9 0"/><path d="M3 18c3-3 6 3 9 0s6-3 9 0"/>',
    "graph-double-y": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M2 8v8"/><path d="M22 8v8"/>',
    "graph-x-twin": '<rect x="2" y="5" width="9" height="14" rx="2"/><rect x="13" y="5" width="9" height="14" rx="2"/>',
    "graph-grid": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18"/><path d="M3 12h18"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "palette": '<path d="M11 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h6"/><path d="M16 3h3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-3"/><path d="M11 3a2 2 0 0 0-2 2v4h6V5a2 2 0 0 0-2-2"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
}


def _icon_color(kind: str) -> str:
    dark = theme.is_dark() if hasattr(theme, "is_dark") else False
    palette = {
        "project": "#7aa2f7" if dark else "#3b5bdb",
        "workbook": "#e0af68" if dark else "#b8860b",
        "sheet": "#9ece6a" if dark else "#2f7d32",
        "column": "#bb9af7" if dark else "#6a4c93",
        "graph": "#f7768e" if dark else "#c2185b",
    }
    return palette.get(kind, chrome_color())


def chrome_color() -> str:
    """The neutral colour chrome icons are drawn in."""
    dark = theme.is_dark() if hasattr(theme, "is_dark") else False
    return "#c3c8d2" if dark else "#5a6069"


def _render(svg_body: str, color: str, size: int) -> QIcon:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="{color}" '
        'stroke-linecap="round" stroke-linejoin="round" stroke-width="2" '
        f'viewBox="0 0 24 24">{svg_body}</svg>'
    ).encode()
    renderer = QSvgRenderer(QByteArray(svg))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    from PySide6.QtGui import QPainter

    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


def ui_icon(name: str, size: int = 18, color: str | None = None) -> QIcon:
    """A monochrome chrome icon (toolbar, canvas tools, dialogs).

    The icon follows the theme: it is drawn in the current text colour, so it
    stays legible on both the dark and the light presets.
    """
    body = _UI_ICONS.get(name)
    if body is None:
        return QIcon()
    return _render(body, color or chrome_color(), size)


def lucide_icon(name: str, kind: str | None = None, size: int = 16) -> QIcon:
    """Build a QIcon from an embedded Lucide SVG, coloured for the theme."""
    template = _LUCIDE[name]
    color = _icon_color(kind) if kind else chrome_color()
    return _render(template, color, size)


def marker_icon(marker: str, size: int = 14, color: str | None = None) -> QIcon:
    """Draw a plot marker as an icon, for the Symbol menu.

    The menu used to list bare codes (``o``, ``s``, ``^``); a shape next to its
    name is what the user recognises. It follows the palette like every other
    chrome icon.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color or chrome_color()), max(1.4, size * 0.11)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    centre = size / 2.0
    radius = size * 0.30
    box = QRectF(centre - radius, centre - radius, 2 * radius, 2 * radius)
    top = QPointF(centre, centre - radius)
    bottom = QPointF(centre, centre + radius)
    left = QPointF(centre - radius, centre)
    right = QPointF(centre + radius, centre)
    if marker == "o":
        painter.drawEllipse(box)
    elif marker == "s":
        painter.drawRect(box)
    elif marker == "^":
        painter.drawPolygon(
            QPolygonF(
                [
                    top,
                    QPointF(centre + radius, centre + radius),
                    QPointF(centre - radius, centre + radius),
                ]
            )
        )
    elif marker == "v":
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(centre - radius, centre - radius),
                    QPointF(centre + radius, centre - radius),
                    bottom,
                ]
            )
        )
    elif marker == "d":
        painter.drawPolygon(QPolygonF([top, right, bottom, left]))
    elif marker == "+":
        painter.drawLine(left, right)
        painter.drawLine(top, bottom)
    elif marker == "x":
        painter.drawLine(
            QPointF(centre - radius, centre - radius),
            QPointF(centre + radius, centre + radius),
        )
        painter.drawLine(
            QPointF(centre - radius, centre + radius),
            QPointF(centre + radius, centre - radius),
        )
    elif marker == "*":
        for degrees in (0, 60, 120):
            angle = math.radians(degrees)
            dx, dy = radius * math.cos(angle), radius * math.sin(angle)
            painter.drawLine(
                QPointF(centre - dx, centre - dy), QPointF(centre + dx, centre + dy)
            )
    # "": an empty slot, the label says "None" for it.
    painter.end()
    return QIcon(pixmap)
