"""Small reusable widgets shared by dialogs and views."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from graphmatrix.core.model import ColumnType, Project, Worksheet

#: MIME type used when dragging a single column from the Project Explorer onto a graph.
COLUMN_MIME = "application/x-graphmatrix-column"


class CollapsibleSection(QWidget):
    """A sidebar section with a clickable header, like a panel in Photoshop.

    The header carries a chevron and the title; the body folds away, so a long
    inspector stays readable in a short dock and only the section being worked
    on takes space.
    """

    def __init__(
        self,
        title: str,
        body: QWidget,
        *,
        expanded: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.title = title
        self.body = body
        self.header = QToolButton(self)
        self.header.setObjectName("sectionHeader")
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setToolTip(f"Show or hide {title.lower()}")
        self.header.toggled.connect(self._on_header_toggled)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.header)
        layout.addWidget(body)
        self.set_expanded(expanded)

    def is_expanded(self) -> bool:
        return not self.body.isHidden()

    def set_expanded(self, expanded: bool) -> None:
        """Fold the body away, or bring it back."""
        expanded = bool(expanded)
        if self.header.isChecked() != expanded:
            self.header.blockSignals(True)
            self.header.setChecked(expanded)
            self.header.blockSignals(False)
        self._on_header_toggled(expanded)

    def _on_header_toggled(self, expanded: bool) -> None:
        self.header.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.body.setVisible(bool(expanded))


def contrast_text_color(background: str) -> str:
    """Black or white - whichever stays readable on ``background``.

    Colour buttons paint themselves in the colour they hold, so the label has
    to be legible on that colour instead of the application's text colour.
    """
    color = QColor(background)
    if not color.isValid():
        return "#000000"
    luminance = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return "#000000" if luminance > 140 else "#ffffff"


def color_button_style(background: str, text: str) -> str:
    """Style sheet for a button that shows ``background`` as a colour swatch."""
    fg = contrast_text_color(background)
    return (
        f"background-color: {background}; color: {fg};"
        " border: 1px solid palette(mid); border-radius: 6px; padding: 4px 10px;"
    )


def sheet_label(project: Project, sheet: Worksheet) -> str:
    for book in project.workbooks:
        if sheet in book.sheets:
            return f"{book.name}/{sheet.name}"
    return sheet.name


def sheet_has_data(sheet: Worksheet | None) -> bool:
    """True when at least one column holds a real (non-blank) value."""
    return sheet is not None and any(column.has_values for column in sheet.columns)


def sheet_has_numeric_data(sheet: Worksheet | None) -> bool:
    """True when at least one numeric-typed column holds real values."""
    if sheet is None:
        return False
    return any(
        column.has_values and column.col_type.is_numeric and column.dtype.kind in "fiub"
        for column in sheet.columns
    )


def select_combo_data(combo: QComboBox, value: object) -> bool:
    """Select the entry whose item data equals ``value``; return success."""
    if value is None or value == "":
        return False
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)
        return True
    return False


def fill_sheet_combo(combo: QComboBox, project: Project) -> None:
    combo.clear()
    for book in project.workbooks:
        for sheet in book.sheets:
            combo.addItem(f"{book.name}/{sheet.name}", sheet)


def fill_column_combo(
    combo: QComboBox,
    sheet: Worksheet | None,
    *,
    types: tuple[ColumnType, ...] | None = None,
    include_none: bool = False,
) -> None:
    combo.clear()
    if include_none:
        combo.addItem("(none)", None)
    if sheet is None:
        return
    for column in sheet.columns:
        if types is not None and column.col_type not in types:
            continue
        combo.addItem(f"{column.name}  ({column.col_type.value})", column.name)
