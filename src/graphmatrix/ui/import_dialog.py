"""Import options and a live preview for delimited data files.

The importer can guess a delimiter and a header row, but instrument exports
often need a nudge: a semicolon file with a preamble, a Latin-1 header, or a
quote convention that changes which row is the header. This dialog shows what
the current choices produce before the file enters the project.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from graphmatrix.core.io.delimited import read_sheet

_ENCODINGS = (
    ("Auto-detect", None),
    ("UTF-8", "utf-8"),
    ("Windows-1252 / Latin-1", "cp1252"),
    ("UTF-16", "utf-16"),
)
_DELIMITERS = (
    ("Auto-detect", None),
    ("Comma", ","),
    ("Tab", "\t"),
    ("Semicolon", ";"),
    ("Pipe", "|"),
)
_TEXT_SUFFIXES = {".csv", ".tsv", ".txt", ".dat"}


class ImportOptionsDialog(QDialog):
    """Choose encoding/delimiter/header/skip rows and preview the result."""

    def __init__(self, path: str | Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = Path(path)
        self.setWindowTitle(f"Import — {self._path.name}")
        self.resize(760, 560)

        self.encoding_combo = QComboBox()
        for label, value in _ENCODINGS:
            self.encoding_combo.addItem(label, value)
        self.delimiter_combo = QComboBox()
        for label, value in _DELIMITERS:
            self.delimiter_combo.addItem(label, value)
        self.header_combo = QComboBox()
        self.header_combo.addItem("Auto-detect", None)
        self.header_combo.addItem("First row is a header", True)
        self.header_combo.addItem("No header row", False)
        self.skip_rows = QSpinBox()
        self.skip_rows.setRange(0, 10000)
        self.skip_rows.setSuffix(" rows skipped")
        self.first_row_label = QLabel("")
        self.first_row_label.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Encoding:", self.encoding_combo)
        form.addRow("Delimiter:", self.delimiter_combo)
        form.addRow("Header:", self.header_combo)
        form.addRow("Skip rows:", self.skip_rows)

        self.preview = QTableWidget(0, 0)
        self.preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview.setAlternatingRowColors(True)
        self.preview.horizontalHeader().setStretchLastSection(True)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: palette(mid);")

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(QLabel("Preview (first 25 rows):"))
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.first_row_label)
        layout.addWidget(self._buttons)

        for widget in (
            self.encoding_combo,
            self.delimiter_combo,
            self.header_combo,
            self.skip_rows,
        ):
            if isinstance(widget, QSpinBox):
                widget.valueChanged.connect(self._refresh)
            else:
                widget.currentIndexChanged.connect(self._refresh)

        is_text = self._path.suffix.lower() in _TEXT_SUFFIXES
        for widget in (
            self.encoding_combo,
            self.delimiter_combo,
            self.header_combo,
            self.skip_rows,
        ):
            widget.setEnabled(is_text)
        self._refresh()

    # -- options -------------------------------------------------------------
    def options(self) -> dict:
        return {
            "encoding": self.encoding_combo.currentData(),
            "delimiter": self.delimiter_combo.currentData(),
            "has_header": self.header_combo.currentData(),
            "skip_rows": self.skip_rows.value(),
        }

    # -- preview -------------------------------------------------------------
    def _refresh(self) -> None:
        if self._path.suffix.lower() not in _TEXT_SUFFIXES:
            self.message.setText(
                "This format is read by its own reader; options are automatic."
            )
            self.preview.setRowCount(0)
            self.preview.setColumnCount(0)
            self._ok(True)
            return
        try:
            sheet = read_sheet(self._path, max_rows=26, **self.options())
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.message.setText(f"Cannot read this file:\n{exc}")
            self.preview.setRowCount(0)
            self.preview.setColumnCount(0)
            self._ok(False)
            return
        self.message.setText(
            f"{sheet.num_columns} column(s) detected"
            + (" · first column is X" if sheet.num_columns else "")
        )
        columns = sheet.column_names[:12]
        rows = min(sheet.num_rows, 25)
        self.preview.setColumnCount(len(columns))
        self.preview.setHorizontalHeaderLabels(columns)
        self.preview.setRowCount(rows)
        for row in range(rows):
            for col in range(len(columns)):
                value = sheet.columns[col].get(row)
                text = "" if value is None else str(value)
                item = QTableWidgetItem(text)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.preview.setItem(row, col, item)
        self.preview.resizeColumnsToContents()
        header_note = (
            "The first row is used as column names."
            if self.header_combo.currentData() is not False
            else "Column names are generated (C1, C2, …)."
        )
        self.first_row_label.setText(
            f"{header_note} Showing {rows} of {sheet.num_rows} preview row(s)."
        )
        self._ok(bool(columns))

    def _ok(self, enabled: bool) -> None:
        button = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        if button is not None:
            button.setEnabled(enabled)


__all__ = ["ImportOptionsDialog"]
