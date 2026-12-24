"""Analysis dialogs: choose data + parameters, then show a report.

All heavy lifting lives in ``core.analysis``; these dialogs only gather input and
render :class:`~graphmatrix.core.analysis.result.AnalysisResult`.
"""

from __future__ import annotations

from typing import ClassVar

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from graphmatrix.core.analysis import (
    deconvolution,
    descriptive,
    fitting,
    peaks,
    ranged,
    regression,
    signal,
    statistics,
)
from graphmatrix.core.commands import AddColumnCommand, CommandStack, MacroCommand
from graphmatrix.core.model import Column, ColumnType, Project, Worksheet
from graphmatrix.ui.widgets import (
    fill_column_combo,
    fill_sheet_combo,
    select_combo_data,
    sheet_has_data,
    sheet_has_numeric_data,
    sheet_label,
)


class AnalysisResultDialog(QDialog):
    """Renders an AnalysisResult and can push its curves back into the project."""

    def __init__(
        self,
        result,
        *,
        project: Project | None = None,
        commands: CommandStack | None = None,
        default_sheet: Worksheet | None = None,
        add_to_graph=None,
        add_annotation=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(result.title)
        self.resize(680, 560)
        self._result = result
        self._project = project
        self._commands = commands
        self._add_to_graph = add_to_graph
        self._add_annotation = add_annotation

        layout = QVBoxLayout(self)
        view = QPlainTextEdit(result.to_text())
        view.setReadOnly(True)
        view.setFont(QFont("monospace"))
        layout.addWidget(view)

        row = QHBoxLayout()
        has_curves = (
            bool(result.curves) and project is not None and commands is not None
        )
        if has_curves:
            row.addWidget(QLabel("Curves:"))
            self.curve_combo = QComboBox()
            for name in result.curves:
                self.curve_combo.addItem(name, name)
            row.addWidget(self.curve_combo)
            row.addWidget(QLabel("Add to:"))
            self.sheet_combo = QComboBox()
            fill_sheet_combo(self.sheet_combo, project)
            if default_sheet is not None:
                index = self.sheet_combo.findText(sheet_label(project, default_sheet))
                if index >= 0:
                    self.sheet_combo.setCurrentIndex(index)
            row.addWidget(self.sheet_combo)
            add_button = QPushButton("Add as columns")
            add_button.clicked.connect(self._add_curves_as_columns)
            row.addWidget(add_button)
            if add_to_graph is not None:
                plot_button = QPushButton("Plot on active graph")
                plot_button.clicked.connect(self._plot_on_graph)
                row.addWidget(plot_button)
        if add_annotation is not None:
            annotate_button = QPushButton("Annotate on graph")
            annotate_button.clicked.connect(self._annotate_on_graph)
            row.addWidget(annotate_button)
        if row.count():
            layout.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        layout.addWidget(buttons)

    def _annotation_text(self) -> str:
        """A compact one-to-three line label derived from the result."""
        result = self._result
        summary = result.summary
        if result.kind == "slope" and "Slope" in summary:
            slope = summary["Slope"]
            err = summary.get("Slope std err", float("nan"))
            r2 = summary.get("R²", float("nan"))
            text = f"slope = {slope:.4g}"
            if err == err:  # not NaN
                text += f" ± {err:.2g}"
            return f"{text}\nR² = {r2:.4f}"
        parts = []
        for key, value in list(summary.items())[:3]:
            try:
                parts.append(f"{key} = {float(value):.4g}")
            except (TypeError, ValueError):
                parts.append(f"{key} = {value}")
        return "\n".join(parts) if parts else result.title

    def _annotate_on_graph(self) -> None:
        if self._add_annotation is not None:
            self._add_annotation(self._annotation_text())

    def _selected_curves(self) -> list[tuple[str, object, object]]:
        name = self.curve_combo.currentData()
        x, y = self._result.curves[name]
        return [(name, x, y)]

    def _add_curves_as_columns(self) -> None:
        sheet = self.sheet_combo.currentData()
        if sheet is None or self._commands is None:
            return
        commands = []
        for name, x, y in self._selected_curves():
            xname = sheet.unique_column_name(f"{name}_X")
            yname = sheet.unique_column_name(f"{name}_Y")
            commands.append(
                AddColumnCommand(
                    sheet,
                    Column(xname, ColumnType.X, x),
                    source=sheet_label(self._project, sheet),
                )
            )
            commands.append(
                AddColumnCommand(
                    sheet,
                    Column(yname, ColumnType.Y, y),
                    source=sheet_label(self._project, sheet),
                )
            )
        self._commands.push(MacroCommand(commands, f"Add {name} columns"))

    def _plot_on_graph(self) -> None:
        if self._add_to_graph is None:
            return
        sheet = self.sheet_combo.currentData()
        for name, x, y in self._selected_curves():
            self._add_to_graph(sheet, name, x, y)


class _TwoColumnDialog(QDialog):
    """Base dialog: a sheet combo plus column combos that refresh on sheet change."""

    def __init__(
        self,
        project: Project,
        title: str,
        parent=None,
        *,
        preferred_sheet: Worksheet | None = None,
        preferred_x: str = "",
        preferred_y: str = "",
        preferred_yerr: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.project = project
        self.preferred_sheet = preferred_sheet
        self.preferred_x = preferred_x
        self.preferred_y = preferred_y
        self.preferred_yerr = preferred_yerr
        self.form = QFormLayout()
        self.sheet_combo = QComboBox()
        fill_sheet_combo(self.sheet_combo, project)
        self._select_initial_sheet()
        self.sheet_combo.currentIndexChanged.connect(self._refresh_columns)
        self.form.addRow("Data source:", self.sheet_combo)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        layout.addWidget(self._buttons)

    def _select_initial_sheet(self) -> None:
        """Prefer the active graph's sheet, else the first sheet with data."""
        count = self.sheet_combo.count()
        if count == 0:
            return
        if self.preferred_sheet is not None:
            for index in range(count):
                if self.sheet_combo.itemData(index) is self.preferred_sheet:
                    self.sheet_combo.setCurrentIndex(index)
                    return
        for predicate in (sheet_has_numeric_data, sheet_has_data):
            for index in range(count):
                if predicate(self.sheet_combo.itemData(index)):
                    self.sheet_combo.setCurrentIndex(index)
                    return
        self.sheet_combo.setCurrentIndex(0)

    def _preselect(self, combo: QComboBox, name: str) -> None:
        select_combo_data(combo, name)

    def _refresh_columns(self) -> None:  # overridden
        pass

    def sheet(self) -> Worksheet | None:
        return self.sheet_combo.currentData()

    def _x_array(self, name: str):
        sheet = self.sheet()
        if sheet is None:
            raise ValueError("Choose a worksheet with data first.")
        column = sheet.column(name) if name else None
        if column is None:
            raise ValueError("Choose an X and a Y column first.")
        return column.float_data()


class DescriptiveDialog(_TwoColumnDialog):
    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Descriptive Statistics", parent, **prefs)
        self.columns = QListWidget()
        self.columns.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.form.addRow("Columns:", self.columns)
        self._refresh_columns()

    def _refresh_columns(self):
        self.columns.clear()
        sheet = self.sheet()
        if sheet is None:
            return
        for column in sheet.columns:
            item = QListWidgetItem(f"{column.name}  ({column.col_type.value})")
            item.setData(1, column.name)
            self.columns.addItem(item)

    def run(self):
        names = [i.data(1) for i in self.columns.selectedItems()] or [
            c.name for c in self.sheet().columns
        ]
        return descriptive.summarize_columns(self.sheet(), names)


class RegressionDialog(_TwoColumnDialog):
    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Regression", parent, **prefs)
        self.mode = QComboBox()
        self.mode.addItems(["Linear", "Polynomial"])
        self.degree = QSpinBox()
        self.degree.setRange(2, 10)
        self.degree.setValue(2)
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.x_min_edit = QLineEdit()
        self.x_min_edit.setPlaceholderText("blank = from first point")
        self.x_max_edit = QLineEdit()
        self.x_max_edit.setPlaceholderText("blank = to last point")
        self.form.addRow("Model:", self.mode)
        self.form.addRow("Degree:", self.degree)
        self.form.addRow("X column:", self.x_combo)
        self.form.addRow("Y column:", self.y_combo)
        self.form.addRow("Fit region: X from", self.x_min_edit)
        self.form.addRow("Fit region: X to", self.x_max_edit)
        self._refresh_columns()

    def _refresh_columns(self):
        fill_column_combo(self.x_combo, self.sheet(), types=(ColumnType.X,))
        fill_column_combo(self.y_combo, self.sheet(), types=(ColumnType.Y,))
        self._preselect(self.x_combo, self.preferred_x)
        self._preselect(self.y_combo, self.preferred_y)

    def run(self):
        def number(text):
            text = text.strip()
            return float(text) if text else None

        x = self._x_array(self.x_combo.currentData())
        y = self._x_array(self.y_combo.currentData())
        x_min, x_max = number(self.x_min_edit.text()), number(self.x_max_edit.text())
        if self.mode.currentText() == "Linear":
            return regression.linear_fit(x, y, x_min=x_min, x_max=x_max)
        return regression.polynomial_fit(
            x, y, self.degree.value(), x_min=x_min, x_max=x_max
        )


class FitDialog(_TwoColumnDialog):
    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Nonlinear Curve Fit", parent, **prefs)
        self.model_combo = QComboBox()
        self.model_combo.addItems(fitting.available_models())
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.yerr_combo = QComboBox()
        self.x_min_edit = QLineEdit()
        self.x_min_edit.setPlaceholderText("blank = from first point")
        self.x_max_edit = QLineEdit()
        self.x_max_edit.setPlaceholderText("blank = to last point")
        self.form.addRow("Model:", self.model_combo)
        self.form.addRow("X column:", self.x_combo)
        self.form.addRow("Y column:", self.y_combo)
        self.form.addRow("Y error:", self.yerr_combo)
        self.form.addRow("Fit region: X from", self.x_min_edit)
        self.form.addRow("Fit region: X to", self.x_max_edit)
        self._refresh_columns()

    def _refresh_columns(self):
        fill_column_combo(self.x_combo, self.sheet(), types=(ColumnType.X,))
        fill_column_combo(self.y_combo, self.sheet(), types=(ColumnType.Y,))
        fill_column_combo(
            self.yerr_combo, self.sheet(), types=(ColumnType.YERR,), include_none=True
        )
        self._preselect(self.x_combo, self.preferred_x)
        self._preselect(self.y_combo, self.preferred_y)
        self._preselect(self.yerr_combo, self.preferred_yerr)

    def run(self):
        def number(text):
            text = text.strip()
            return float(text) if text else None

        x = self._x_array(self.x_combo.currentData())
        y = self._x_array(self.y_combo.currentData())
        yerr = (
            self._x_array(self.yerr_combo.currentData())
            if self.yerr_combo.currentData()
            else None
        )
        return fitting.fit_model(
            self.model_combo.currentText(),
            x,
            y,
            yerr=yerr,
            x_min=number(self.x_min_edit.text()),
            x_max=number(self.x_max_edit.text()),
        )


class PeaksDialog(_TwoColumnDialog):
    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Peak Analysis", parent, **prefs)
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.prominence = QLineEdit()
        self.prominence.setPlaceholderText("blank = all local maxima")
        self.distance = QLineEdit()
        self.distance.setPlaceholderText("blank = no minimum spacing")
        self.integrate = QCheckBox("Integrate area per peak")
        self.integrate.setToolTip(
            "Trapezoidal area between each peak's prominence bases (local valleys), "
            "bound minimum subtracted as a baseline."
        )
        self.form.addRow("X column:", self.x_combo)
        self.form.addRow("Y column:", self.y_combo)
        self.form.addRow("Min prominence:", self.prominence)
        self.form.addRow("Min distance:", self.distance)
        self.form.addRow("Areas:", self.integrate)
        self._refresh_columns()

    def _refresh_columns(self):
        fill_column_combo(self.x_combo, self.sheet(), types=(ColumnType.X,))
        fill_column_combo(self.y_combo, self.sheet(), types=(ColumnType.Y,))
        self._preselect(self.x_combo, self.preferred_x)
        self._preselect(self.y_combo, self.preferred_y)

    def run(self):
        def number(text):
            text = text.strip()
            return float(text) if text else None

        return peaks.find_peaks_result(
            self._x_array(self.x_combo.currentData()),
            self._x_array(self.y_combo.currentData()),
            prominence=number(self.prominence.text()),
            distance=number(self.distance.text()),
            integrate=self.integrate.isChecked(),
        )


class DeconvolutionDialog(_TwoColumnDialog):
    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Peak Deconvolution", parent, **prefs)
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["Gaussian", "Lorentzian"])
        self.centers_edit = QLineEdit()
        self.centers_edit.setPlaceholderText(
            "comma-separated centres; blank = auto-detect"
        )
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.form.addRow("Peak shape:", self.kind_combo)
        self.form.addRow("Peak centres:", self.centers_edit)
        self.form.addRow("X column:", self.x_combo)
        self.form.addRow("Y column:", self.y_combo)
        self._refresh_columns()

    def _refresh_columns(self):
        fill_column_combo(self.x_combo, self.sheet(), types=(ColumnType.X,))
        fill_column_combo(self.y_combo, self.sheet(), types=(ColumnType.Y,))
        self._preselect(self.x_combo, self.preferred_x)
        self._preselect(self.y_combo, self.preferred_y)

    def run(self):
        x = self._x_array(self.x_combo.currentData())
        y = self._x_array(self.y_combo.currentData())
        kind = self.kind_combo.currentText().lower()
        text = self.centers_edit.text().strip()
        if not text:
            return deconvolution.deconvolve_auto(x, y, kind=kind)
        try:
            centers = [
                float(part)
                for part in text.replace(";", ",").split(",")
                if part.strip()
            ]
        except ValueError:
            result = deconvolution.AnalysisResult(
                kind="deconvolution", title="Peak Deconvolution"
            )
            result.notes = (
                "Could not parse peak centres; enter numbers separated by commas."
            )
            return result
        return deconvolution.deconvolve(x, y, centers, kind=kind)


class SignalDialog(_TwoColumnDialog):
    OPERATIONS: ClassVar[list[str]] = [
        "Smooth (Savitzky-Golay)",
        "Moving Average",
        "Low-pass Filter",
        "High-pass Filter",
        "FFT Spectrum",
        "Derivative",
        "Integrate",
        "Interpolate",
        "Baseline (polynomial)",
        "Baseline (linear)",
        "Baseline (ALS)",
        "Baseline (rolling ball)",
        "Baseline (rubber band)",
        "Baseline (median)",
    ]

    _BASELINE_OPERATION_BY_METHOD: ClassVar[dict[str, str]] = {
        "Polynomial": "Baseline (polynomial)",
        "Linear": "Baseline (linear)",
        "ALS": "Baseline (ALS)",
        "Rolling ball": "Baseline (rolling ball)",
        "Rubber band": "Baseline (rubber band)",
        "Median": "Baseline (median)",
    }
    _BASELINE_METHOD_BY_OPERATION: ClassVar[dict[str, str]] = {
        operation: method for method, operation in _BASELINE_OPERATION_BY_METHOD.items()
    }

    def __init__(self, project, parent=None, *, initial_operation=None, **prefs):
        super().__init__(project, "Signal Processing", parent, **prefs)
        self._syncing_baseline = False
        self.operation = QComboBox()
        self.operation.addItems(self.OPERATIONS)
        if initial_operation:
            index = self.operation.findText(initial_operation)
            if index >= 0:
                self.operation.setCurrentIndex(index)
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.window = QSpinBox()
        self.window.setRange(2, 1001)
        self.window.setValue(11)
        self.order = QSpinBox()
        self.order.setRange(1, 9)
        self.order.setValue(3)
        self.cutoff = QDoubleSpinBox()
        self.cutoff.setRange(0.0, 1e9)
        self.cutoff.setValue(1.0)
        self.points = QSpinBox()
        self.points.setRange(2, 100000)
        self.points.setValue(200)
        self.baseline_method = QComboBox()
        self.baseline_method.addItems(signal.BASELINE_METHODS)
        self.operation.currentIndexChanged.connect(self._sync_baseline_fields)
        self.baseline_method.currentIndexChanged.connect(
            self._sync_baseline_from_method
        )
        self.lam = QDoubleSpinBox()
        self.lam.setRange(1.0, 1e12)
        self.lam.setDecimals(0)
        self.lam.setValue(1e5)
        self.form.addRow("Operation:", self.operation)
        self.form.addRow("X column:", self.x_combo)
        self.form.addRow("Y column:", self.y_combo)
        self.form.addRow("Window / degree:", self.window)
        self.form.addRow("Order:", self.order)
        self.form.addRow("Cutoff:", self.cutoff)
        self.form.addRow("Points:", self.points)
        self.form.addRow("Baseline method:", self.baseline_method)
        self.form.addRow("Lambda (ALS):", self.lam)
        self._refresh_columns()
        self._sync_baseline_fields()

    def _refresh_columns(self):
        fill_column_combo(self.x_combo, self.sheet(), types=(ColumnType.X,))
        fill_column_combo(self.y_combo, self.sheet(), types=(ColumnType.Y,))
        self._preselect(self.x_combo, self.preferred_x)
        self._preselect(self.y_combo, self.preferred_y)

    def _sync_baseline_fields(self, _index=None):
        if self._syncing_baseline:
            return
        self._syncing_baseline = True
        try:
            op = self.operation.currentText()
            is_baseline = op.startswith("Baseline")
            mapped = self._BASELINE_METHOD_BY_OPERATION.get(op)
            if mapped is not None:
                index = self.baseline_method.findText(mapped)
                if index >= 0:
                    self.baseline_method.blockSignals(True)
                    self.baseline_method.setCurrentIndex(index)
                    self.baseline_method.blockSignals(False)
            self.baseline_method.setEnabled(is_baseline)
            self.lam.setEnabled(op == "Baseline (ALS)")
        finally:
            self._syncing_baseline = False

    def _sync_baseline_from_method(self, _index=None):
        if self._syncing_baseline:
            return
        op = self.operation.currentText()
        if not op.startswith("Baseline"):
            return
        target = self._BASELINE_OPERATION_BY_METHOD.get(
            self.baseline_method.currentText()
        )
        if target and target != op:
            self._syncing_baseline = True
            try:
                index = self.operation.findText(target)
                if index >= 0:
                    self.operation.setCurrentIndex(index)
            finally:
                self._syncing_baseline = False
            self._sync_baseline_fields()

    def run(self):
        x = self._x_array(self.x_combo.currentData())
        y = self._x_array(self.y_combo.currentData())
        op = self.operation.currentText()
        return signal.run_operation(
            op,
            x,
            y,
            window=self.window.value(),
            order=self.order.value(),
            cutoff=self.cutoff.value(),
            points=self.points.value(),
            lam=self.lam.value(),
            baseline_method=(
                self.baseline_method.currentText()
                if op.startswith("Baseline")
                else None
            ),
        )


class SlopeDialog(_TwoColumnDialog):
    """Linear fit of a series between two X values ("measure the slope here")."""

    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Slope over X Range", parent, **prefs)
        self.x_combo = QComboBox()
        self.y_combo = QComboBox()
        self.x0_edit = QLineEdit()
        self.x0_edit.setPlaceholderText("blank = from first point")
        self.x1_edit = QLineEdit()
        self.x1_edit.setPlaceholderText("blank = to last point")
        self.form.addRow("X column:", self.x_combo)
        self.form.addRow("Y column:", self.y_combo)
        self.form.addRow("X from:", self.x0_edit)
        self.form.addRow("X to:", self.x1_edit)
        self._refresh_columns()

    def _refresh_columns(self):
        fill_column_combo(self.x_combo, self.sheet(), types=(ColumnType.X,))
        fill_column_combo(self.y_combo, self.sheet(), types=(ColumnType.Y,))
        self._preselect(self.x_combo, self.preferred_x)
        self._preselect(self.y_combo, self.preferred_y)

    def run(self):
        def number(text):
            text = text.strip()
            if not text:
                return None
            return float(text)

        return ranged.slope_between(
            self._x_array(self.x_combo.currentData()),
            self._x_array(self.y_combo.currentData()),
            number(self.x0_edit.text()),
            number(self.x1_edit.text()),
        )


class StatisticsDialog(_TwoColumnDialog):
    OPERATIONS: ClassVar[list[str]] = [
        "Independent t-test",
        "Paired t-test",
        "One-sample t-test",
        "One-way ANOVA",
        "Correlation (Pearson)",
        "Correlation (Spearman)",
        "Correlation matrix",
        "Histogram",
    ]

    def __init__(self, project, parent=None, **prefs):
        super().__init__(project, "Statistics", parent, **prefs)
        self.operation = QComboBox()
        self.operation.addItems(self.OPERATIONS)
        self.a_combo = QComboBox()
        self.b_combo = QComboBox()
        self.popmean = QDoubleSpinBox()
        self.popmean.setRange(-1e12, 1e12)
        self.bins = QSpinBox()
        self.bins.setRange(2, 1000)
        self.bins.setValue(10)
        self.columns = QListWidget()
        self.columns.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.form.addRow("Test:", self.operation)
        self.form.addRow("Column A:", self.a_combo)
        self.form.addRow("Column B:", self.b_combo)
        self.form.addRow("Pop. mean:", self.popmean)
        self.form.addRow("Bins:", self.bins)
        self.form.addRow("Columns (ANOVA / matrix):", self.columns)
        self._refresh_columns()

    def _refresh_columns(self):
        fill_column_combo(self.a_combo, self.sheet(), types=(ColumnType.Y,))
        fill_column_combo(self.b_combo, self.sheet(), types=(ColumnType.Y,))
        self._preselect(self.a_combo, self.preferred_y)
        self._preselect(self.b_combo, self.preferred_y)
        self.columns.clear()
        sheet = self.sheet()
        if sheet is None:
            return
        for column in sheet.columns:
            if column.col_type == ColumnType.Y:
                item = QListWidgetItem(column.name)
                item.setData(1, column.name)
                self.columns.addItem(item)

    def run(self):
        a = self._x_array(self.a_combo.currentData())
        b = self._x_array(self.b_combo.currentData())
        op = self.operation.currentText()
        if op == "Independent t-test":
            return statistics.ttest_ind(a, b)
        if op == "Paired t-test":
            return statistics.ttest_rel(a, b)
        if op == "One-sample t-test":
            return statistics.ttest_1samp(a, self.popmean.value())
        if op == "One-way ANOVA":
            groups = [self._x_array(i.data(1)) for i in self.columns.selectedItems()]
            return statistics.anova_oneway(groups or [a, b])
        if op == "Correlation (Pearson)":
            return statistics.correlation(a, b, method="pearson")
        if op == "Correlation (Spearman)":
            return statistics.correlation(a, b, method="spearman")
        if op == "Correlation matrix":
            names = [i.data(1) for i in self.columns.selectedItems()] or [
                c.name for c in self.sheet().columns if c.col_type == ColumnType.Y
            ]
            return statistics.correlation_matrix(
                names, [self._x_array(n) for n in names]
            )
        return statistics.histogram(a, bins=self.bins.value())
