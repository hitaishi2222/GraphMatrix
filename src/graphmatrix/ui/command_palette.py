"""Command palette: fuzzy-search every registered action and run it.

This is the low-risk half of "Ask GraphMatrix": instead of guessing a command grammar, it
surfaces the actions GraphMatrix already has (with their shortcuts) and ranks them by a
subsequence match, so ``exag`` finds "Export Active Graph" and ``als`` finds nothing
until such an action exists. Type, arrow, Enter.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeyEvent, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from .actions import ActionRegistry, shortcut_text


def _score(query: str, text: str) -> int | None:
    """Subsequence score: lower is better, ``None`` means no match.

    Exact and prefix matches are rewarded, as is matching near word starts, so
    ``ap`` prefers "Add Plot" over "Apply Template".
    """
    if not query:
        return 0
    lowered = text.lower()
    if query in lowered:
        return lowered.index(query)
    position = 0
    score = 0
    last = -1
    for char in query:
        found = lowered.find(char, position)
        if found == -1:
            return None
        gap = found - last
        score += gap
        if found == 0 or lowered[found - 1] in " ._/":
            score -= 1
        last = found
        position = found + 1
    return score + len(lowered)


class CommandPalette(QDialog):
    """A searchable list of actions. ``selected_action`` is set on accept."""

    def __init__(self, registry: ActionRegistry, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Command Palette")
        self.setModal(True)
        self.resize(560, 420)
        self.selected_action: str | None = None
        self._registry = registry
        self._entries: list[tuple[str, str]] = []

        for spec in registry.specs():
            label = spec.text
            shortcut = shortcut_text(spec.shortcut)
            if shortcut:
                label = f"{label}  ({shortcut})"
            if spec.menu:
                label = f"{label}  ·  {spec.menu}"
            self._entries.append((label, spec.id))

        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Type a command…")
        self.search.textChanged.connect(self._refresh)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _item: self._accept_current())
        layout.addWidget(self.list, 1)

        hint = QLabel("↑ ↓ to choose · Enter to run · Esc to close")
        hint.setEnabled(False)
        layout.addWidget(hint)

        self._refresh("")
        self.search.setFocus()

    # -- filtering -----------------------------------------------------------
    def _refresh(self, query: str) -> None:
        query = query.strip().lower()
        scored: list[tuple[int, str, str]] = []
        for label, action_id in self._entries:
            score = _score(query, label.lower())
            if score is not None:
                scored.append((score, label, action_id))
        scored.sort(key=lambda item: (item[0], item[1]))
        self.list.clear()
        disabled_color = QApplication.palette().color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text
        )
        first_enabled: int | None = None
        for _score_value, label, action_id in scored:
            action = self._registry.action(action_id)
            enabled = action.isEnabled()
            item = QListWidgetItem(label if enabled else f"{label}  —  unavailable")
            item.setData(Qt.ItemDataRole.UserRole, action_id)
            if not enabled:
                # Keep the entry visible (so the command is discoverable) but
                # out of the keyboard path: an unavailable command cannot run.
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                item.setForeground(QColor(disabled_color))
                item.setToolTip(action.toolTip())
            elif first_enabled is None:
                first_enabled = self.list.count()
            self.list.addItem(item)
        if first_enabled is not None:
            self.list.setCurrentRow(first_enabled)

    def _accept_current(self) -> None:
        item = self.list.currentItem()
        if item is None or not item.flags() & Qt.ItemFlag.ItemIsSelectable:
            return
        action = self._registry.action(item.data(Qt.ItemDataRole.UserRole))
        if not action.isEnabled():
            return
        self.selected_action = item.data(Qt.ItemDataRole.UserRole)
        self.accept()

    # -- events --------------------------------------------------------------
    def eventFilter(self, watched, event) -> bool:
        if (
            watched is self.search
            and isinstance(event, QKeyEvent)
            and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up)
        ):
            self.list.keyPressEvent(event)
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._accept_current()
            return
        super().keyPressEvent(event)


__all__ = ["CommandPalette"]
