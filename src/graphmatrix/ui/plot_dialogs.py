"""Dialog for adding a plot to a graph."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from graphmatrix.core.model import (
    LINE_STYLES,
    Z_STYLES,
    Annotation,
    ColumnType,
    PlotSpec,
    PlotStyle,
    Project,
    ReferenceLine,
)
from graphmatrix.ui.widgets import (
    color_button_style,
    fill_column_combo,
    fill_sheet_combo,
    sheet_has_data,
    sheet_has_numeric_data,
    sheet_label,
)


class AddPlotDialog(QDialog):
    def __init__(self, project: Project, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Plot")
        self._project = project

        self.sheet_combo = QComboBox()
        fill_sheet_combo(self.sheet_combo, project)
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.yerr_combo = QComboBox()
        self.z_combo = QComboBox()
        self.style_combo = QComboBox()
        for style in PlotStyle:
            self.style_combo.addItem(style.value, style)
        self.style_combo.setCurrentText(PlotStyle.LINE_SYMBOL.value)
        self.legend_edit = QLineEdit()
        self.all_y = QCheckBox("Plot every Y column (one series each)")
        self.all_y.setToolTip(
            "Add all Y columns of this sheet against the chosen X in one step."
        )

        form = QFormLayout()
        form.addRow("Data source:", self.sheet_combo)
        form.addRow("X column:", self.x_combo)
        form.addRow("Y column:", self.y_combo)
        form.addRow("Y error:", self.yerr_combo)
        form.addRow("Colour / Z column:", self.z_combo)
        form.addRow("Style:", self.style_combo)
        form.addRow("Legend label:", self.legend_edit)
        form.addRow(self.all_y)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: palette(mid);")
        layout.addWidget(self.hint)
        layout.addWidget(self._buttons)

        self.sheet_combo.currentIndexChanged.connect(self._refresh_columns)
        self.style_combo.currentIndexChanged.connect(self._sync_z_visibility)
        self.all_y.toggled.connect(self._sync_all_y)
        self._select_sheet_with_data()
        self._refresh_columns()

    def _select_sheet_with_data(self) -> None:
        """Start on a worksheet that actually holds values.

        The first sheet of a project is usually the blank default sheet the
        project was created with, so plotting from it would look like the
        dialog is broken.
        """
        count = self.sheet_combo.count()
        for predicate in (
            sheet_has_numeric_data,
            sheet_has_data,
            lambda sheet: sheet is not None and sheet.num_columns > 0,
        ):
            for index in range(count):
                if predicate(self.sheet_combo.itemData(index)):
                    self.sheet_combo.setCurrentIndex(index)
                    return

    def _update_hint(self) -> None:
        sheet = self.sheet_combo.currentData()
        okay = True
        if sheet is None:
            self.hint.setText("This project has no worksheet yet.")
            okay = False
        elif not sheet.num_columns:
            self.hint.setText(
                "This worksheet is empty. Import a data file or use "
                "Data → Add Sample Data first."
            )
            okay = False
        elif not self.x_combo.currentData() or not self.y_combo.currentData():
            self.hint.setText(
                "This worksheet needs one X column and one Y column to plot."
            )
            okay = False
        else:
            style = PlotStyle(self.style_combo.currentData())
            if style.value.startswith("3d") and not self.z_combo.currentData():
                self.hint.setText(
                    "3D styles need a Z (height/colour) column or values lie flat."
                )
            else:
                self.hint.setText("")
        self._ok_button().setEnabled(okay)

    def _ok_button(self):
        return self._buttons.button(QDialogButtonBox.StandardButton.Ok)

    def _sync_all_y(self) -> None:
        if self.all_y.isChecked():
            self.y_combo.setEnabled(False)
            self.yerr_combo.setEnabled(False)
        else:
            self.y_combo.setEnabled(True)
            self.yerr_combo.setEnabled(True)

    def _refresh_columns(self) -> None:
        sheet = self.sheet_combo.currentData()
        fill_column_combo(self.x_combo, sheet, types=(ColumnType.X,))
        fill_column_combo(self.y_combo, sheet, types=(ColumnType.Y,))
        fill_column_combo(
            self.yerr_combo, sheet, types=(ColumnType.YERR,), include_none=True
        )
        fill_column_combo(
            self.z_combo, sheet, types=(ColumnType.Z, ColumnType.Y), include_none=True
        )
        self._sync_z_visibility()
        self._update_hint()

    def _sync_z_visibility(self) -> None:
        needs_z = PlotStyle(self.style_combo.currentData()) in Z_STYLES
        self.z_combo.setEnabled(needs_z)
        self._update_hint()

    def spec(self) -> PlotSpec:
        sheet = self.sheet_combo.currentData()
        needs_z = PlotStyle(self.style_combo.currentData()) in Z_STYLES
        return PlotSpec(
            source=sheet_label(self._project, sheet),
            x=self.x_combo.currentData() or "",
            y=self.y_combo.currentData() or "",
            yerr=self.yerr_combo.currentData(),
            z=(self.z_combo.currentData() or "") if needs_z else "",
            style=self.style_combo.currentData(),
            legend=self.legend_edit.text().strip(),
        )

    def specs(self) -> list[PlotSpec]:
        """One spec per selected series (several when "every Y" is checked)."""
        base = self.spec()
        if not self.all_y.isChecked() or not base.x:
            return [base]
        sheet = self.sheet_combo.currentData()
        if sheet is None:
            return [base]
        y_names = [
            column.name for column in sheet.columns if column.col_type == ColumnType.Y
        ]
        if not y_names:
            return [base]
        return [
            PlotSpec(
                source=base.source,
                x=base.x,
                y=name,
                style=base.style,
                legend=base.legend if len(y_names) == 1 else "",
            )
            for name in y_names
        ]


class ReferenceLineDialog(QDialog):
    """Choose an H-line or V-line: position, colour, width, dash, and label."""

    def __init__(self, parent=None, *, orientation: str = "h") -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Reference Line")
        self._color = "#888888"

        self.orientation_combo = QComboBox()
        self.orientation_combo.addItem("Horizontal (y = …)", "h")
        self.orientation_combo.addItem("Vertical (x = …)", "v")
        self.orientation_combo.setCurrentIndex(0 if orientation == "h" else 1)
        self.position = QDoubleSpinBox()
        self.position.setRange(-1e12, 1e12)
        self.position.setDecimals(4)
        self.position.setValue(0.0)
        self.color_button = QPushButton("colour")
        self.color_button.clicked.connect(self._pick_color)
        self.width = QDoubleSpinBox()
        self.width.setRange(0.5, 10.0)
        self.width.setSingleStep(0.5)
        self.width.setValue(1.5)
        self.style_combo = QComboBox()
        for style in LINE_STYLES:
            self.style_combo.addItem(style, style)
        self.style_combo.setCurrentText("dash")
        self.label_edit = QLineEdit()

        form = QFormLayout()
        form.addRow("Orientation:", self.orientation_combo)
        form.addRow("Position:", self.position)
        form.addRow("Colour:", self.color_button)
        form.addRow("Width:", self.width)
        form.addRow("Line style:", self.style_combo)
        form.addRow("Label:", self.label_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self._update_color_button()

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self._color), self, "Reference Line Colour"
        )
        if color.isValid():
            self._color = color.name()
            self._update_color_button()

    def _update_color_button(self) -> None:
        # The button paints itself in the line colour, so its label needs a
        # colour that stays readable on that swatch.
        self.color_button.setText(self._color)
        self.color_button.setStyleSheet(color_button_style(self._color, self._color))

    def reference_line(self) -> ReferenceLine:
        return ReferenceLine(
            orientation=self.orientation_combo.currentData(),
            position=self.position.value(),
            color=self._color,
            width=self.width.value(),
            line_style=self.style_combo.currentData(),
            label=self.label_edit.text().strip(),
        )


class AnnotationDialog(QDialog):
    """Create or edit a text annotation (text, axes position, colour, size)."""

    def __init__(
        self,
        parent=None,
        *,
        annotation: Annotation | None = None,
        position: tuple[float, float] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Annotation" if annotation else "Add Annotation")
        self._color = annotation.color if annotation is not None else "#000000"

        self.text_edit = QLineEdit(annotation.text if annotation is not None else "")
        self.text_edit.setPlaceholderText("Label text")
        x, y = (
            (annotation.x, annotation.y)
            if annotation is not None
            else (position or (0.05, 0.95))
        )
        self.x_spin = QDoubleSpinBox()
        self.x_spin.setRange(-10.0, 10.0)
        self.x_spin.setDecimals(4)
        self.x_spin.setSingleStep(0.01)
        self.x_spin.setValue(float(x))
        self.y_spin = QDoubleSpinBox()
        self.y_spin.setRange(-10.0, 10.0)
        self.y_spin.setDecimals(4)
        self.y_spin.setSingleStep(0.01)
        self.y_spin.setValue(float(y))
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(6.0, 96.0)
        self.size_spin.setDecimals(1)
        self.size_spin.setValue(
            float(annotation.size) if annotation is not None else 11.0
        )
        self.color_button = QPushButton("colour")
        self.color_button.clicked.connect(self._pick_color)

        form = QFormLayout()
        form.addRow("Text:", self.text_edit)
        form.addRow("X (axes fraction):", self.x_spin)
        form.addRow("Y (axes fraction):", self.y_spin)
        form.addRow("Colour:", self.color_button)
        form.addRow("Font size:", self.size_spin)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._buttons)
        self.text_edit.textChanged.connect(self._sync_ok)
        self._update_color_button()
        self._sync_ok()

    def _sync_ok(self) -> None:
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(bool(self.text_edit.text().strip()))

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._color), self, "Annotation Colour")
        if color.isValid():
            self._color = color.name()
            self._update_color_button()

    def _update_color_button(self) -> None:
        self.color_button.setText(self._color)
        self.color_button.setStyleSheet(color_button_style(self._color, self._color))

    def annotation(self) -> Annotation:
        return Annotation(
            text=self.text_edit.text().strip(),
            x=float(self.x_spin.value()),
            y=float(self.y_spin.value()),
            color=self._color,
            size=float(self.size_spin.value()),
        )
