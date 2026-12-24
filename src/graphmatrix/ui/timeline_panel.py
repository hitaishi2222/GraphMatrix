"""Timeline panel: browse the branching undo history.

The CommandStack keeps every state as a node in a tree, not a flat list. This
panel shows that tree: the current state is marked, the active root→current path
is highlighted, and abandoned future branches stay visible so they can be
restored at any time. Selecting any node and pressing **Go to / Branch Here**
walks the project there (undoing and redoing commands as needed); the next edit
made from that point creates a new branch while keeping the old one.
"""

from __future__ import annotations

import contextlib
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from graphmatrix.core.commands import CommandStack, TimelineNode

_NODE_ROLE = int(Qt.ItemDataRole.UserRole)


class TimelinePanel(QWidget):
    """Tree view of the CommandStack timeline with checkout/branch controls."""

    def __init__(self, stack: CommandStack, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = stack
        self._items: dict[int, QTreeWidgetItem] = {}
        self._refreshing = False
        self._unsubscribe = self._stack.subscribe(self.refresh)
        self.destroyed.connect(self._cleanup)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        hint = QLabel(
            "Every step is a point in the timeline. Select any earlier step and "
            "choose Go to / Branch Here: the project returns to that state, "
            "and your next edit starts a new branch while the old branch stays "
            "available."
        )
        hint.setWordWrap(True)
        hint.setContentsMargins(4, 2, 4, 2)
        self.hint = hint
        layout.addWidget(hint)

        self.tree = QTreeWidget()
        self.tree.setObjectName("timelineTree")
        self.tree.setAccessibleName("Timeline")
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["History", "Time"])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.tree.setMinimumHeight(140)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.tree.itemDoubleClicked.connect(lambda _item, _column: self.go_selected())
        layout.addWidget(self.tree, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.go_button = QPushButton("Go to / Branch Here")
        self.go_button.setToolTip(
            "Move the project to the selected step; the next edit branches from here"
        )
        self.go_button.clicked.connect(self.go_selected)
        self.go_button.setEnabled(False)
        row.addWidget(self.go_button, 1)
        self.undo_button = QPushButton("Undo")
        self.undo_button.setToolTip("Undo one step (multiple undo is supported)")
        self.undo_button.clicked.connect(self._undo)
        row.addWidget(self.undo_button)
        self.redo_button = QPushButton("Redo")
        self.redo_button.setToolTip("Redo along the last active branch")
        self.redo_button.clicked.connect(self._redo)
        row.addWidget(self.redo_button)
        layout.addLayout(row)

        self.info_label = QLabel("")
        self.info_label.setObjectName("timelineInfo")
        self.info_label.setWordWrap(True)
        self.info_label.setContentsMargins(4, 2, 4, 2)
        layout.addWidget(self.info_label)

        self.refresh()

    # -- API -----------------------------------------------------------------
    @property
    def stack(self) -> CommandStack:
        return self._stack

    def selected_node_id(self) -> int | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        value = item.data(0, _NODE_ROLE)
        return int(value) if value is not None else None

    def select_node(self, node_id: int) -> None:
        item = self._items.get(int(node_id))
        if item is not None:
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    def go_selected(self) -> TimelineNode | None:
        node_id = self.selected_node_id()
        if node_id is None:
            return None
        if node_id == self._stack.current_id:
            return self._stack.current
        try:
            target = self._stack.goto(node_id)
        except Exception as exc:  # noqa: BLE001 - display in the panel
            self.info_label.setText(f"Could not move there: {exc}")
            return None
        return target

    def _undo(self) -> None:
        self._stack.undo()

    def _redo(self) -> None:
        self._stack.redo()

    # -- rendering -----------------------------------------------------------
    def _inactive_brush(self) -> QBrush:
        color = self.palette().color(QPalette.ColorRole.PlaceholderText)
        return QBrush(color)

    def _make_item(self, node: TimelineNode, active_ids: set[int]) -> QTreeWidgetItem:
        label = node.label
        if node is self._stack.current:
            label = f"● {label}"
        if len(node.children) > 1:
            label = f"{label}  ({len(node.children)} branches)"
        when = (
            ""
            if node.is_root
            else time.strftime("%H:%M:%S", time.localtime(node.created_at))
        )
        item = QTreeWidgetItem([label, when])
        item.setData(0, _NODE_ROLE, node.id)
        item.setToolTip(
            0,
            f"{node.label}\nStep {node.depth} · node {node.id}"
            + (
                "\nCurrent state"
                if node is self._stack.current
                else "\nOn the active path"
                if node.id in active_ids
                else "\nAnother branch — select and Go to / Branch Here to restore"
            ),
        )
        if node is self._stack.current:
            for column in (0, 1):
                font = item.font(column)
                font.setBold(True)
                item.setFont(column, font)
        elif node.id not in active_ids:
            brush = self._inactive_brush()
            item.setForeground(0, brush)
            item.setForeground(1, brush)
        return item

    def _populate(
        self, node: TimelineNode, parent: QTreeWidgetItem | None, active_ids: set[int]
    ) -> QTreeWidgetItem:
        item = self._make_item(node, active_ids)
        self._items[node.id] = item
        if parent is None:
            self.tree.addTopLevelItem(item)
        else:
            parent.addChild(item)
        for child in node.children:
            self._populate(child, item, active_ids)
        return item

    def refresh(self) -> None:
        """Rebuild the tree from the stack and select the current state."""
        self._refreshing = True
        try:
            self._items.clear()
            self.tree.clear()
            active_ids = {node.id for node in self._stack.active_path()}
            self._populate(self._stack.root, None, active_ids)
            self.tree.expandAll()
            current_item = self._items.get(self._stack.current_id)
            if current_item is not None:
                self.tree.setCurrentItem(current_item)
                self.tree.scrollToItem(current_item)
        finally:
            self._refreshing = False
        self._update_controls()

    def _update_controls(self) -> None:
        if not hasattr(self, "go_button"):
            return
        selected = self.selected_node_id()
        self.go_button.setEnabled(
            selected is not None and selected != self._stack.current_id
        )
        self.undo_button.setEnabled(self._stack.can_undo)
        self.redo_button.setEnabled(self._stack.can_redo)
        self.undo_button.setToolTip(
            f"Undo {self._stack.undo_label}".strip()
            if self._stack.can_undo
            else "Nothing to undo"
        )
        self.redo_button.setToolTip(
            f"Redo {self._stack.redo_label}".strip()
            if self._stack.can_redo
            else "Nothing to redo"
        )
        nodes = self._stack.timeline
        tips = sum(
            1 for node in nodes if node is not self._stack.root and not node.children
        )
        branch_points = sum(1 for node in nodes if len(node.children) > 1)
        current = self._stack.current
        self.info_label.setText(
            f"Current: step {current.depth} — {current.label}  ·  "
            f"{max(0, len(nodes) - 1)} step(s), {tips} tip(s), "
            f"{branch_points} branch point(s)"
        )

    def _on_selection_changed(self) -> None:
        if self._refreshing:
            return
        self._update_controls()

    def _cleanup(self, *_args) -> None:
        if self._unsubscribe is not None:
            unsubscribe = self._unsubscribe
            self._unsubscribe = None
            with contextlib.suppress(Exception):
                unsubscribe()

    def closeEvent(self, event) -> None:
        self._cleanup()
        super().closeEvent(event)


__all__ = ["TimelinePanel"]
