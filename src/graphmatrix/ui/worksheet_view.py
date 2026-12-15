"""Editable worksheet grid view.

Cell edits and structural changes go through Commands, so every edit is undoable.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from PySide6.QtCore import QEvent, QItemSelectionModel, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTableWidgetSelectionRange,
    QVBoxLayout,
    QWidget,
)

from graphmatrix.core.commands import (
    AddColumnCommand,
    CommandStack,
    DeleteRowsCommand,
    InsertRowsCommand,
    MacroCommand,
    RemoveColumnCommand,
    RenameColumnCommand,
    RenameCommand,
    ReorderColumnsCommand,
    SetCellsCommand,
    SetCellValueCommand,
    SetColumnDataCommand,
    SetColumnInfoCommand,
)
from graphmatrix.core.model import (
    DEFAULT_ROWS,
    Column,
    ColumnType,
    FormulaError,
    Worksheet,
    evaluate_column_formula,
    generate_values,
)


def _fmt(value, column: Column | None = None) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if np.isnan(value):
            return ""
        if column is not None and column.decimal is not None:
            return f"{value:.{column.decimal}f}"
        return f"{value:g}"
    return str(value)


class WorksheetView(QWidget):
    """Displays and edits a worksheet."""

    plot_column_requested = Signal(str)  # column name to plot against its partner
    #: (source, rows) emitted when the user changes the row selection
    rows_selected = Signal(str, list)
    #: one-line feedback for the status bar (invalid edits, rejected values)
    message = Signal(str)

    # Orange tint shared with the graph-canvas brush overlay.
    HIGHLIGHT_COLOR = "#ff7f0e"

    #: Rows a sheet grows by when a column is added to a short sheet, and
    #: again whenever the user edits into the last row.
    MIN_ROWS = DEFAULT_ROWS

    def __init__(
        self,
        sheet: Worksheet,
        commands: CommandStack,
        source: str,
        parent: QWidget | None = None,
        *,
        project=None,
    ) -> None:
        super().__init__(parent)
        self.sheet = sheet
        self.commands = commands
        self.source = source  # "Book/Sheet", for row labels and commands
        self.project = project  # optional: enables graph relinking on rename
        self._loading = False
        self._highlighted_rows: set[int] = set()
        self._header_anchor: int | None = (
            None  # last plain header click (Shift range base)
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget()
        self.table.setAccessibleName(f"Worksheet data: {sheet.name}")
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.horizontalHeader().setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.table.horizontalHeader().customContextMenuRequested.connect(
            self._header_menu
        )
        self.table.verticalHeader().setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.table.verticalHeader().customContextMenuRequested.connect(
            self._row_header_menu
        )
        self.table.horizontalHeader().setSectionsMovable(True)
        # With no columns the header collapses to height 0, which hides the
        # “+” button below — the only visible way to add the first column.
        self.table.horizontalHeader().setMinimumHeight(30)
        self.table.horizontalHeader().sectionMoved.connect(self._on_section_moved)
        self.table.selectionModel().selectionChanged.connect(self._broadcast_selection)
        layout.addWidget(self.table)

        # A single “+” that sits just after the last column header. It appends a
        # column, mirroring the spreadsheet convention, and replaces the old
        # header toolbar/dropdowns.
        self.add_column_button = QPushButton("+", self.table.horizontalHeader())
        self.add_column_button.setObjectName("headerAddButton")
        self.add_column_button.setFixedSize(20, 20)
        self.add_column_button.setToolTip("Add a column at the end")
        self.add_column_button.clicked.connect(self.append_column)
        header = self.table.horizontalHeader()
        header.sectionResized.connect(lambda *_: self._position_add_column_button())
        header.sectionMoved.connect(lambda *_: self._position_add_column_button())
        header.geometriesChanged.connect(self._position_add_column_button)
        header.installEventFilter(self)
        # Clicking a column header selects the column, so F2 renames it.
        header.sectionClicked.connect(self._on_header_clicked)
        # The key events of a table arrive at its viewport, not at the table.
        self.table.viewport().installEventFilter(self)
        self.table.horizontalScrollBar().valueChanged.connect(
            self._position_add_column_button
        )

        for keys, slot in (
            (QKeySequence.StandardKey.Copy, self._copy),
            (QKeySequence.StandardKey.Cut, self._cut),
            (QKeySequence.StandardKey.Paste, self._paste),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)
        f2 = QShortcut(QKeySequence("F2"), self)
        f2.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        f2.activated.connect(self._rename_selected_column)

        self.populate()

    # -- rendering -----------------------------------------------------------
    def populate(self) -> None:
        v_scroll = self.table.verticalScrollBar().value()
        h_scroll = self.table.horizontalScrollBar().value()
        current = (self.table.currentRow(), self.table.currentColumn())
        ranges = [
            (item.topRow(), item.leftColumn(), item.bottomRow(), item.rightColumn())
            for item in self.table.selectedRanges()
        ]
        self._loading = True
        self.table.setUpdatesEnabled(False)
        try:
            columns = self.sheet.columns
            rows = self.sheet.num_rows
            self.table.clear()
            self.table.setColumnCount(len(columns))
            self.table.setRowCount(max(rows, 1))
            self.table.setHorizontalHeaderLabels(
                [
                    f"{c.name}\n({c.col_type.value})"
                    + (f"\n[{c.units}]" if c.units else "")
                    for c in columns
                ]
            )
            for col_index, column in enumerate(columns):
                for row_index in range(rows):
                    value = column.get(row_index) if row_index < len(column) else ""
                    item = QTableWidgetItem(_fmt(value, column))
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                    self.table.setItem(row_index, col_index, item)
            header = self.table.horizontalHeader()
            for i in range(self.table.columnCount()):
                header.moveSection(header.visualIndex(i), i)
            # A rebuild (insert row, add column, formula) must not throw the
            # user out of the cell they were editing or drop their selection.
            for top, left, bottom, right in ranges:
                if bottom < self.table.rowCount() and right < self.table.columnCount():
                    self.table.setRangeSelected(
                        QTableWidgetSelectionRange(top, left, bottom, right), True
                    )
            if (
                0 <= current[0] < self.table.rowCount()
                and 0 <= current[1] < self.table.columnCount()
            ):
                self.table.setCurrentCell(*current)
        finally:
            self._loading = False
            self.table.setUpdatesEnabled(True)
        self._apply_row_highlight()
        if self.sheet.num_rows <= 2000:
            # Measuring every cell is O(rows); on a big sheet it costs more
            # than drawing the grid. Use the header's own hint instead.
            self.table.resizeColumnsToContents()
        else:
            for index in range(self.table.columnCount()):
                width = max(
                    90,
                    self.table.horizontalHeader().sectionSizeHint(index),
                )
                self.table.setColumnWidth(index, width)
        # Keep the user's place when a command (e.g. insert row) rebuilds.
        self.table.verticalScrollBar().setValue(v_scroll)
        self.table.horizontalScrollBar().setValue(h_scroll)
        self._position_add_column_button()

    # -- header “+”: add a column at the end --------------------------------
    def _position_add_column_button(self) -> None:
        """Place the header “+” just after the last visible column header."""
        button = getattr(self, "add_column_button", None)
        if button is None:
            return
        header = self.table.horizontalHeader()
        count = self.sheet.num_columns
        if count <= 0:
            x = 2
        else:
            last = count - 1
            x = header.sectionViewportPosition(last) + header.sectionSize(last) + 4
        y = max(0, (header.height() - button.height()) // 2)
        button.move(int(x), int(y))
        fits = x + button.width() <= header.width()
        button.setVisible(fits)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.table.horizontalHeader() and event.type() == QEvent.Type.Resize:
            self._position_add_column_button()
            return False
        if (
            obj is self.table.viewport()
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_F2
        ):
            # The table swallows F2 (it tries to edit the item), so the
            # shortcut never gets a chance: rename the column here.
            self._rename_selected_column()
            return True
        return super().eventFilter(obj, event)

    # -- row / column controls ----------------------------------------------
    def _selection_rows(self) -> tuple[int, int, int]:
        """Return (first, last, span) for the selected rows (or the current one)."""
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        if not rows:
            rows = [max(self.table.currentRow(), 0)]
        return rows[0], rows[-1], rows[-1] - rows[0] + 1

    def _selection_columns(self) -> tuple[int, int, int]:
        """Return (first, last, span) for selected columns (or the current one)."""
        columns = sorted({index.column() for index in self.table.selectedIndexes()})
        if not columns:
            current = self.table.currentColumn()
            columns = [current] if current >= 0 else []
        if not columns:
            return 0, -1, 0
        return columns[0], columns[-1], columns[-1] - columns[0] + 1

    def _insert_rows(self, index: int, count: int = 1) -> None:
        index = max(0, int(index))
        count = max(1, int(count))
        self.commands.push(InsertRowsCommand(self.sheet, index, count))
        self.table.setCurrentCell(
            min(index, max(0, self.table.rowCount() - 1)),
            max(0, self.table.currentColumn()),
        )

    def append_row(self) -> None:
        self._insert_rows(self.sheet.num_rows, 1)

    def insert_rows_above(self) -> None:
        first, _last, span = self._selection_rows()
        self._insert_rows(first, span)

    def insert_rows_below(self) -> None:
        _first, last, span = self._selection_rows()
        self._insert_rows(last + 1, span)

    def insert_multiple_rows(self) -> None:
        first, _last, _span = self._selection_rows()
        count, ok = QInputDialog.getInt(
            self, "Insert Multiple Rows", "Number of rows:", 10, 1, 100000, 1
        )
        if ok:
            self._insert_rows(first, count)

    def delete_selected_rows(self) -> None:
        first, _last, span = self._selection_rows()
        span = min(span, max(0, self.sheet.num_rows - first))
        if span <= 0:
            return
        self.commands.push(DeleteRowsCommand(self.sheet, first, span))
        self.table.setCurrentCell(
            min(first, max(0, self.table.rowCount() - 1)),
            max(0, self.table.currentColumn()),
        )

    def _add_column(self, index: int | None = None) -> None:
        """Insert a new Y column immediately, with an auto-generated name.

        The column starts blank but row-complete: at least ``MIN_ROWS`` rows
        (or the sheet's current height, if taller) so a fresh sheet is
        immediately typeable instead of a single row.
        """
        from graphmatrix.ui import preferences

        # Convention: the first column of a sheet is X, the rest are Y.
        # Either can be re-designated later via Set Type… on the header.
        col_type = ColumnType.X if self.sheet.num_columns == 0 else ColumnType.Y
        column = Column(
            self.sheet.next_column_name(col_type),
            col_type,
            [np.nan] * max(self.sheet.num_rows, self.MIN_ROWS),
            decimal=preferences.new_column_decimals(),
        )
        self.commands.push(
            AddColumnCommand(self.sheet, column, index=index, source=self.source)
        )

    def append_column(self) -> None:
        self._add_column(None)

    def insert_column_left(self) -> None:
        first, _last, _span = self._selection_columns()
        self._add_column(first)

    def insert_column_right(self) -> None:
        _first, last, _span = self._selection_columns()
        self._add_column(last + 1)

    def _insert_column_dialog(self) -> None:
        first, _last, _span = self._selection_columns()
        self._insert_column(first)

    def delete_selected_columns(self) -> None:
        first, last, span = self._selection_columns()
        if span <= 0:
            return
        columns = self.sheet.columns[first : last + 1]
        if not columns:
            return
        commands = [
            RemoveColumnCommand(self.sheet, column) for column in reversed(columns)
        ]
        if len(commands) == 1:
            self.commands.push(commands[0])
        else:
            self.commands.push(MacroCommand(commands, "Delete Columns"))
        self.table.setCurrentCell(max(0, self.table.currentRow()), max(0, first - 1))

    # -- linked brushing -----------------------------------------------------
    def _apply_row_highlight(self) -> None:
        """Tint the brush-selected rows, resetting everything else."""
        from PySide6.QtGui import QColor

        tint = QColor(self.HIGHLIGHT_COLOR)
        tint.setAlpha(40)
        on = self._highlighted_rows
        # setBackground() emits itemChanged; block signals so a purely visual
        # change is never mistaken for a user edit (which would push a command
        # and re-populate the view, looping forever).
        self.table.blockSignals(True)
        try:
            for row in range(self.table.rowCount()):
                for col in range(self.table.columnCount()):
                    item = self.table.item(row, col)
                    if item is not None:
                        item.setBackground(
                            tint if row in on else Qt.GlobalColor.transparent
                        )
        finally:
            self.table.blockSignals(False)

    def set_row_highlight(self, rows: list[int]) -> None:
        """Highlight the given worksheet rows (linked brush from graph or sheet)."""
        self._highlighted_rows = {int(r) for r in rows}
        self._apply_row_highlight()

    def selected_rows(self) -> list[int]:
        return sorted({index.row() for index in self.table.selectedIndexes()})

    def clear_row_highlight(self) -> None:
        self.set_row_highlight([])

    def _broadcast_selection(self, *_args, **_kwargs) -> None:
        """Emit the user's row selection for linked brushing.

        Guarded so programmatic highlights, table rebuilds (``populate``), and
        the brush itself don't feed back into the shared selection.
        """
        if self._loading or getattr(self, "_broadcasting", False):
            return
        self.rows_selected.emit(self.source, self.selected_rows())

    # -- editing -------------------------------------------------------------
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        row, col = item.row(), item.column()
        if col >= self.sheet.num_columns:
            return
        column = self.sheet.columns[col]
        text = item.text().strip()
        if text == "":
            value = np.nan
        else:
            try:
                value = float(text)
            except ValueError:
                value = None
        if value is None:
            if column.col_type.is_numeric or column.dtype.kind in "fiub":
                self._reject_edit(item, column, text)
                return
            value = text
        if self._is_no_op_edit(row, col, value):
            return
        if row >= self.sheet.num_rows - 1:
            # Editing into the last row: grow by another block of blank rows
            # (blank padding only; the edit itself stays undoable as usual).
            self.sheet.ensure_rows(max(self.sheet.num_rows, row + 1) + self.MIN_ROWS)
        self.commands.push(SetCellValueCommand(self.sheet, row, col, value))

    def _reject_edit(self, item: QTableWidgetItem, column: Column, text: str) -> None:
        """Refuse text in a numeric cell without losing the user's place."""
        stored = column.get(item.row()) if item.row() < len(column) else ""
        self._loading = True
        try:
            item.setText(_fmt(stored, column))
            item.setToolTip(f"'{text}' is not a number; {column.name} keeps its value")
        finally:
            self._loading = False
        self.message.emit(f"'{text}' is not a number — {column.name} keeps its value")

    def update_cell(self, row: int, col: int) -> None:
        """Refresh one cell after a command changed its value."""
        if row >= self.table.rowCount() or col >= self.table.columnCount():
            return
        item = self.table.item(row, col)
        column = self.sheet.columns[col] if col < self.sheet.num_columns else None
        if item is None or column is None:
            return
        value = column.get(row) if row < len(column) else ""
        self._loading = True
        try:
            item.setText(_fmt(value, column))
            item.setToolTip("")
        finally:
            self._loading = False

    def _is_no_op_edit(self, row: int, col: int, value) -> bool:
        """True when the parsed edit matches the stored value (nothing to do)."""
        column = self.sheet.columns[col]
        if row >= len(column):
            return False
        current = column.get(row)
        if isinstance(value, float) and isinstance(current, float):
            if np.isnan(value) and np.isnan(current):
                return True
            return value == current
        return value == current

    def _context_menu(self, pos) -> None:
        menu = QMenu(self)
        columns = self._selected_column_indices()
        if len(columns) == 1:
            column = self.sheet.columns[columns[0]]
            menu.addAction(
                f"Plot \u201c{column.name}\u201d", lambda: self._plot_column(column)
            )
            menu.addSeparator()
        elif len(columns) > 1:
            selected = [self.sheet.columns[c] for c in columns]
            menu.addAction(
                f"Plot {len(selected)} columns",
                lambda: self._plot_columns(selected),
            )
            menu.addSeparator()
        menu.addAction("Copy", self._copy)
        menu.addAction("Cut", self._cut)
        menu.addAction("Paste", self._paste)
        menu.addSeparator()

        rows_menu = menu.addMenu("Rows")
        rows_menu.addAction("Insert Row(s) Above", self.insert_rows_above)
        rows_menu.addAction("Insert Row(s) Below", self.insert_rows_below)
        rows_menu.addAction("Add Row at End", self.append_row)
        rows_menu.addAction("Insert Multiple Rows…", self.insert_multiple_rows)
        rows_menu.addSeparator()
        rows_menu.addAction("Delete Selected Row(s)", self.delete_selected_rows)

        cols_menu = menu.addMenu("Columns")
        cols_menu.addAction("Insert Column Left", self.insert_column_left)
        cols_menu.addAction("Insert Column Right", self.insert_column_right)
        cols_menu.addAction("Add Column at End", self.append_column)
        cols_menu.addAction("Insert Column with Name…", self._insert_column_dialog)
        cols_menu.addSeparator()
        cols_menu.addAction("Delete Selected Column(s)", self.delete_selected_columns)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _row_header_menu(self, pos) -> None:
        """Right-click on the row numbers: insert/delete rows."""
        row = self.table.verticalHeader().logicalIndexAt(pos)
        if row >= 0:
            if row not in self.selected_rows():
                self.table.selectRow(row)
            self.table.setCurrentCell(row, max(0, self.table.currentColumn()))
        menu = QMenu(self)
        menu.addAction("Insert Row(s) Above", self.insert_rows_above)
        menu.addAction("Insert Row(s) Below", self.insert_rows_below)
        menu.addAction("Add Row at End", self.append_row)
        menu.addAction("Insert Multiple Rows…", self.insert_multiple_rows)
        menu.addSeparator()
        menu.addAction("Delete Selected Row(s)", self.delete_selected_rows)
        menu.exec(self.table.verticalHeader().mapToGlobal(pos))

    # -- clipboard -----------------------------------------------------------
    def _selection_bounds(self) -> tuple[int, int, int, int] | None:
        ranges = self.table.selectedRanges()
        if not ranges:
            row = max(self.table.currentRow(), 0)
            col = max(self.table.currentColumn(), 0)
            return row, col, row, col
        top = min(r.topRow() for r in ranges)
        left = min(r.leftColumn() for r in ranges)
        bottom = max(r.bottomRow() for r in ranges)
        right = max(r.rightColumn() for r in ranges)
        return top, left, bottom, right

    def _selected_column_indices(self) -> list[int]:
        ranges = self.table.selectedRanges()
        if not ranges:
            col = self.table.currentColumn()
            return [col] if 0 <= col < self.sheet.num_columns else []
        cols: set[int] = set()
        for r in ranges:
            cols.update(range(r.leftColumn(), r.rightColumn() + 1))
        return sorted(c for c in cols if c < self.sheet.num_columns)

    def _select_columns(self, cols: Sequence[int]) -> None:
        """Replace the selection with exactly ``cols`` (whole columns)."""
        self.table.clearSelection()
        bottom = max(0, self.table.rowCount() - 1)
        groups: list[list[int]] = []
        for col in cols:
            if groups and col == groups[-1][-1] + 1:
                groups[-1].append(col)
            else:
                groups.append([col])
        for group in groups:
            self.table.setRangeSelected(
                QTableWidgetSelectionRange(0, group[0], bottom, group[-1]), True
            )

    def _plot_column(self, column: Column) -> None:
        self.plot_column_requested.emit(column.name)

    def _plot_columns(self, columns: Sequence[Column]) -> None:
        """Plot several columns on one graph (Y columns vs their X partner)."""
        targets = [c for c in columns if c.col_type == ColumnType.Y] or list(columns)
        for column in targets:
            self._plot_column(column)

    def _copy(self) -> None:
        bounds = self._selection_bounds()
        if bounds is None:
            return
        top, left, bottom, right = bounds
        lines = []
        for row in range(top, bottom + 1):
            cells = []
            for col in range(left, right + 1):
                item = self.table.item(row, col)
                cells.append(item.text() if item is not None else "")
            lines.append("\t".join(cells))
        QApplication.clipboard().setText("\n".join(lines))

    def _cut(self) -> None:
        self._copy()
        bounds = self._selection_bounds()
        if bounds is None:
            return
        top, left, bottom, right = bounds
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                if col < self.sheet.num_columns:
                    column = self.sheet.columns[col]
                    self.commands.push(
                        SetCellValueCommand(self.sheet, row, col, self._blank(column))
                    )

    def _cell_from_text(self, column: Column, text: str):
        if column.col_type == ColumnType.TEXT:
            return text
        if text.strip() == "":
            return np.nan
        try:
            return float(text)
        except ValueError:
            # A paste from a spreadsheet often includes headers. Never let a
            # string reach a numeric numpy column (that raises deep in the model).
            self._rejected_paste = getattr(self, "_rejected_paste", 0) + 1
            return np.nan

    def _blank(self, column: Column):
        return "" if column.col_type == ColumnType.TEXT else np.nan

    def _paste(self) -> None:
        text = QApplication.clipboard().text()
        if not text:
            return
        rows = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n").split("\n")
        row0 = max(self.table.currentRow(), 0)
        col0 = max(self.table.currentColumn(), 0)
        if col0 >= self.sheet.num_columns:
            return
        self._rejected_paste = 0
        values = [
            [
                self._cell_from_text(self.sheet.columns[col0 + dc], raw)
                for dc, raw in enumerate(line.split("\t"))
                if col0 + dc < self.sheet.num_columns
            ]
            for line in rows
        ]
        self.commands.push(SetCellsCommand(self.sheet, row0, col0, values))
        if self._rejected_paste:
            self.message.emit(
                f"{self._rejected_paste} non-numeric value(s) were left blank"
            )

    def _on_section_moved(self, logical: int, old_visual: int, new_visual: int) -> None:
        if self._loading or self.sheet.num_columns == 0:
            return
        header = self.table.horizontalHeader()
        order = [
            self.sheet.columns[header.logicalIndex(v)]
            for v in range(self.sheet.num_columns)
        ]
        if [c.name for c in order] == self.sheet.column_names:
            return
        self.commands.push(ReorderColumnsCommand(self.sheet, order))

    def _on_header_clicked(self, logical: int, modifiers=None) -> None:
        """Select the clicked column; Ctrl adds/removes, Shift extends a range."""
        if logical < 0 or logical >= self.sheet.num_columns:
            return
        if modifiers is None:
            modifiers = QApplication.keyboardModifiers()
        # The column selection is not a row selection, so it must not feed
        # the linked brush.
        self._broadcasting = True
        try:
            if modifiers & Qt.KeyboardModifier.ShiftModifier and (
                self._header_anchor is not None
            ):
                lo, hi = sorted((self._header_anchor, logical))
                self._select_columns(list(range(lo, hi + 1)))
            elif modifiers & Qt.KeyboardModifier.ControlModifier:
                current = self._selected_column_indices()
                chosen = (
                    [c for c in current if c != logical]
                    if logical in current
                    else sorted([*current, logical])
                )
                self._select_columns(chosen)
            else:
                self._header_anchor = logical
                self.table.selectColumn(logical)
            if not (modifiers & Qt.KeyboardModifier.ShiftModifier):
                self.table.selectionModel().setCurrentIndex(
                    self.table.model().index(0, logical),
                    QItemSelectionModel.SelectionFlag.NoUpdate,
                )
        finally:
            self._broadcasting = False

    def _rename_selected_column(self) -> None:
        cols = self._selected_column_indices()
        if not cols:
            return
        column = self.sheet.columns[cols[0]]
        self._rename_column(column)

    def _header_menu(self, pos) -> None:
        col = self.table.horizontalHeader().logicalIndexAt(pos)
        if col < 0 or col >= self.sheet.num_columns:
            return
        column = self.sheet.columns[col]
        menu = QMenu(self)
        selected = self._selected_column_indices()
        if col in selected and len(selected) > 1:
            menu.addAction(
                f"Plot {len(selected)} columns",
                lambda: self._plot_columns([self.sheet.columns[c] for c in selected]),
            )
        else:
            menu.addAction(
                f"Plot \u201c{column.name}\u201d", lambda: self._plot_column(column)
            )
        menu.addSeparator()
        menu.addAction("Rename Column…", lambda: self._rename_column(column))
        menu.addAction("Set Units…", lambda: self._edit_field(column, "units", "Units"))
        menu.addAction(
            "Set Comment…", lambda: self._edit_field(column, "comment", "Comment")
        )
        menu.addAction("Set Type…", lambda: self._set_type(column))
        menu.addAction("Set Decimal Places…", lambda: self._set_decimal(column))
        menu.addSeparator()
        menu.addAction("Set Formula…", lambda: self._set_formula(column))
        menu.addAction("Fill Column with Values…", lambda: self._fill_column(column))
        menu.addAction("Insert Column Left", lambda: self._add_column(col))
        menu.addAction("Insert Column Right", lambda: self._add_column(col + 1))
        menu.addAction("Add Column at End", self.append_column)
        menu.addAction("Insert Column with Name…", lambda: self._insert_column(col))
        menu.addAction(
            "Delete Column",
            lambda: self.commands.push(RemoveColumnCommand(self.sheet, column)),
        )
        menu.exec(self.table.horizontalHeader().mapToGlobal(pos))

    def _rename_column(self, column: Column) -> None:
        name, ok = QInputDialog.getText(
            self, "Rename Column", "Name:", text=column.name
        )
        if not ok:
            return
        name = (name or "").strip()
        if not name or name == column.name:
            return
        if any(c is not column and c.name == name for c in self.sheet.columns):
            QMessageBox.warning(
                self, "Name in use", f"\u201c{name}\u201d is already used."
            )
            return
        if self.project is not None:
            self.commands.push(
                RenameColumnCommand(self.project, self.sheet, column, name)
            )
        else:
            self.commands.push(RenameCommand(column, name))

    def _edit_field(self, column: Column, field: str, label: str) -> None:
        value, ok = QInputDialog.getText(
            self, label, f"{label}:", text=getattr(column, field)
        )
        if ok:
            self.commands.push(
                SetColumnInfoCommand(self.sheet, column, **{field: value})
            )

    def _set_type(self, column: Column) -> None:
        types = [t.value for t in ColumnType]
        value, ok = QInputDialog.getItem(
            self,
            "Column Type",
            "Type:",
            types,
            types.index(column.col_type.value),
            False,
        )
        if ok:
            self.commands.push(
                SetColumnInfoCommand(self.sheet, column, col_type=ColumnType(value))
            )

    def _set_decimal(self, column: Column) -> None:
        value, ok = QInputDialog.getInt(
            self,
            "Decimal Places",
            "Decimals:",
            column.decimal if column.decimal is not None else 6,
            0,
            12,
        )
        if ok:
            self.commands.push(SetColumnInfoCommand(self.sheet, column, decimal=value))

    def _set_formula(self, column: Column) -> None:
        dialog = FormulaDialog(self.sheet, column, self)
        if not dialog.exec():
            return
        text = dialog.expression.text()
        if not text.strip():
            self.commands.push(SetColumnInfoCommand(self.sheet, column, formula=""))
            return
        try:
            values = dialog.values()
        except FormulaError as exc:
            QMessageBox.warning(self, "Formula error", str(exc))
            return
        self.commands.push(
            MacroCommand(
                [
                    SetColumnDataCommand(
                        column, values, label=f"Formula {column.name}"
                    ),
                    SetColumnInfoCommand(self.sheet, column, formula=text.strip()),
                ],
                label=f"Apply Formula to {column.name}",
            )
        )

    def _fill_column(self, column: Column) -> None:
        """Fill ``column`` from a range plus an expression of ``x`` (undoable)."""
        dialog = GenerateValuesDialog(column.name, self)
        if not dialog.exec():
            return
        try:
            values = dialog.values()
        except FormulaError as exc:
            QMessageBox.warning(self, "Cannot fill column", str(exc))
            return
        self.commands.push(
            SetColumnDataCommand(column, values, label=f"Fill {column.name}")
        )

    def _insert_column(self, index: int) -> None:
        from graphmatrix.ui import preferences

        col_type = ColumnType.X if self.sheet.num_columns == 0 else ColumnType.Y
        name, ok = QInputDialog.getText(
            self,
            "Insert Column",
            "Name:",
            text=self.sheet.next_column_name(col_type),
        )
        if ok and name:
            column = Column(
                name,
                col_type,
                [np.nan] * max(self.sheet.num_rows, self.MIN_ROWS),
                decimal=preferences.new_column_decimals(),
            )
            self.commands.push(
                AddColumnCommand(self.sheet, column, index=index, source=self.source)
            )


class GenerateValuesDialog(QDialog):
    """Fill a column with ``start..stop`` by ``step`` run through an expression.

    ``stop`` is included, ``x`` is the stepped range, so the default expression
    ``x`` fills the column with the range itself and ``x**2`` / ``sin(x)`` fill it
    with the transformed range.
    """

    def __init__(self, column_name: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Fill Column — {column_name}")

        self.start = _number_edit(0.0)
        self.stop = _number_edit(10.0)
        self.step = _number_edit(1.0)
        self.expression = QLineEdit("x")
        self.expression.setPlaceholderText("x")
        self.expression.setToolTip("Expression of x, e.g. x**2, sin(x), 2*x+1")
        self.preview = QLabel()
        self.preview.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Start:", self.start)
        form.addRow("Stop (included):", self.stop)
        form.addRow("Step:", self.step)
        form.addRow("Expression of x:", self.expression)
        form.addRow(QLabel("The range is filled with the expression's values."))
        form.addRow(self.preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        for widget in (self.start, self.stop, self.step):
            widget.valueChanged.connect(self._update_preview)
        self.expression.textChanged.connect(self._update_preview)
        self._update_preview()

    def values(self) -> np.ndarray:
        """The generated array; raises FormulaError with the reason."""
        return generate_values(
            self.start.value(),
            self.stop.value(),
            self.step.value(),
            self.expression.text(),
        )

    def _update_preview(self) -> None:
        try:
            values = self.values()
        except FormulaError as exc:
            _show_status_error(self.preview, exc)
            return
        _show_values_status(self.preview, values)


class FormulaDialog(QDialog):
    """Apply a column formula with the same live status as the fill dialog."""

    def __init__(self, sheet: Worksheet, column: Column, parent=None) -> None:
        super().__init__(parent)
        self.sheet = sheet
        self.setWindowTitle(f"Set Formula — {column.name}")

        self.expression = QLineEdit(column.formula)
        self.expression.setPlaceholderText("e.g. sin(X1)+2")
        self.expression.setToolTip("Formula using column names, e.g. sin(X1)+2")
        self.preview = QLabel()
        self.preview.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Formula:", self.expression)
        form.addRow(
            QLabel(
                "It is applied now and saved with the column, but not "
                "recalculated automatically."
            )
        )
        form.addRow(self.preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.expression.textChanged.connect(self._update_preview)
        self._update_preview()

    def values(self) -> np.ndarray:
        """The formula's values; raises FormulaError with the reason."""
        try:
            return evaluate_column_formula(
                self.sheet, self.expression.text(), max(self.sheet.num_rows, 1)
            )
        except FormulaError:
            raise
        except Exception as exc:  # any runtime failure is a formula error
            raise FormulaError(str(exc)) from exc

    def _update_preview(self) -> None:
        if not self.expression.text().strip():
            self.preview.setStyleSheet("")
            self.preview.setText("Empty formula clears the stored formula.")
            return
        try:
            values = self.values()
        except FormulaError as exc:
            _show_status_error(self.preview, exc)
            return
        _show_values_status(self.preview, values)


def _show_values_status(label: QLabel, values: np.ndarray) -> None:
    shown = ", ".join(f"{v:g}" for v in values[:4])
    more = f", … {values[-1]:g}" if values.size > 4 else ""
    label.setStyleSheet("")
    label.setText(f"{values.size} value(s): {shown}{more}")


def _show_status_error(label: QLabel, exc: Exception) -> None:
    label.setStyleSheet("color: palette(placeholder-text);")
    label.setText(f"⚠ {exc}")


def _number_edit(value: float) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setDecimals(6)
    box.setRange(-1e12, 1e12)
    box.setValue(value)
    return box
