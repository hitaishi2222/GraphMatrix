"""A searchable overview of every keyboard shortcut GraphMatrix has.

The action registry already knows every command and its shortcut, so the
dialog is generated from it instead of being a second, hand-written list that
would drift. The worksheet's own shortcuts (copy, paste, rename) are added
explicitly, because they live in the worksheet widget, not in the registry.

Menu/toolbar actions can be rebound from this dialog: select a command, press
the new key combination and click Set Shortcut. Overrides are saved in
QSettings and restored on the next launch; Restore Default removes them.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from .actions import ActionRegistry, is_valid_shortcut

#: Shortcuts that only exist while a worksheet has the focus.
WORKSHEET_SHORTCUTS = (
    ("Copy the selected cells", "Ctrl+C"),
    ("Cut the selected cells", "Ctrl+X"),
    ("Paste from the clipboard", "Ctrl+V"),
    ("Rename the selected column", "F2"),
    ("Add a row at the end", "Ctrl+Alt+N"),
    ("Add a column at the end", "Ctrl+Alt+C"),
    ("Insert rows above the selection", "Ctrl+Alt+="),
    ("Delete the selected rows", "Ctrl+Alt+-"),
    ("Delete the selected columns", "Ctrl+Alt+Shift+-"),
)


class ShortcutsDialog(QDialog):
    """Lists every command with its shortcut and edits registry shortcuts."""

    def __init__(self, registry: ActionRegistry, parent=None) -> None:
        super().__init__(parent)
        self.registry = registry
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(720, 600)

        layout = QVBoxLayout(self)

        intro = QLabel(
            "Every command GraphMatrix offers. A dash means the command has no "
            "shortcut yet and is run from its menu. Select a command to set a "
            "new shortcut. On macOS the Ctrl keys are the Command key."
        )
        intro.setWordWrap(True)
        intro.setEnabled(False)
        layout.addWidget(intro)

        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter shortcuts…")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._refresh)
        layout.addWidget(self.filter)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Command", "Shortcut"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setColumnWidth(0, 380)
        self.tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        layout.addWidget(self.tree, 1)

        editor_row = QHBoxLayout()
        editor_row.addWidget(QLabel("New shortcut:"))
        self.editor = QKeySequenceEdit()
        self.editor.setClearButtonEnabled(True)
        self.editor.setEnabled(False)
        self.editor.setToolTip("Click here and press the key combination.")
        editor_row.addWidget(self.editor, 1)
        self.apply_button = QPushButton("Set Shortcut")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self._apply_shortcut)
        editor_row.addWidget(self.apply_button)
        self.reset_button = QPushButton("Restore Default")
        self.reset_button.setEnabled(False)
        self.reset_button.clicked.connect(self._reset_shortcut)
        editor_row.addWidget(self.reset_button)
        layout.addLayout(editor_row)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        restore_all = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        restore_all.clicked.connect(self._restore_all)
        layout.addWidget(buttons)

        self._entries: list[tuple[str, str, str, str | None]] = []
        self._collect(registry)
        self._refresh("")

    # -- construction --------------------------------------------------------
    def _collect(self, registry: ActionRegistry) -> None:
        """Gather (group, command, shortcut, action_id) rows."""
        seen: set[tuple[str, str]] = set()
        for spec in registry.specs():
            shortcut = registry.shortcut_texts(spec.id) or "—"
            group = spec.menu or "Other"
            key = (spec.text, shortcut)
            if key in seen:
                continue
            seen.add(key)
            self._entries.append((group, spec.text, shortcut, spec.id))
        for text, shortcut in WORKSHEET_SHORTCUTS:
            key = (text, shortcut)
            if key in seen:
                continue
            seen.add(key)
            self._entries.append(("Worksheet", text, shortcut, None))
        self._entries.sort(key=lambda item: (item[0], item[1]))

    # -- filtering -----------------------------------------------------------
    def _refresh(self, query: str) -> None:
        query = query.strip().lower()
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for group, command, shortcut, action_id in self._entries:
            if query and query not in command.lower() and query not in shortcut.lower():
                continue
            parent = groups.get(group)
            if parent is None:
                parent = QTreeWidgetItem(self.tree, [group, ""])
                parent.setFirstColumnSpanned(True)
                parent.setExpanded(True)
                groups[group] = parent
            child = QTreeWidgetItem(parent, [command, shortcut])
            if action_id is not None:
                child.setData(0, Qt.ItemDataRole.UserRole, action_id)
        for index in range(self.tree.columnCount()):
            self.tree.resizeColumnToContents(index)
        self.tree.expandAll()
        self._on_current_item_changed(self.tree.currentItem(), None)

    # -- selection / editing -------------------------------------------------
    def _current_action_id(self) -> str | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        action_id = item.data(0, Qt.ItemDataRole.UserRole)
        return str(action_id) if action_id else None

    def _select_action(self, action_id: str) -> bool:
        """Select the tree row for ``action_id`` (used by tests too)."""
        for index in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(index)
            for child_index in range(group.childCount()):
                child = group.child(child_index)
                if child.data(0, Qt.ItemDataRole.UserRole) == action_id:
                    self.tree.setCurrentItem(child)
                    self.tree.scrollToItem(child)
                    return True
        return False

    def _on_current_item_changed(self, current, _previous) -> None:
        action_id = self._current_action_id()
        editable = action_id is not None
        self.editor.setEnabled(editable)
        self.apply_button.setEnabled(editable)
        self.reset_button.setEnabled(editable)
        self._set_status("")
        if not editable:
            self.editor.clear()
            if current is not None and current.parent() is not None:
                self._set_status("Worksheet shortcuts are fixed in this build.")
            return
        action = self.registry.action(action_id)
        shortcuts = action.shortcuts()
        self.editor.setKeySequence(shortcuts[0] if shortcuts else QKeySequence())

    def _apply_shortcut(self) -> None:
        action_id = self._current_action_id()
        if action_id is None:
            return
        sequence = self.editor.keySequence()
        if sequence.isEmpty():
            self._set_status("Press a key combination first.", error=True)
            return
        if not is_valid_shortcut(sequence):
            self._set_status(
                "That is not a complete key combination (include a key).",
                error=True,
            )
            return
        owner = self.registry.shortcut_owner(sequence, exclude=action_id)
        if owner is not None:
            self._set_status(
                f"{sequence.toString(QKeySequence.SequenceFormat.NativeText)} "
                f"is already used by {owner.text}.",
                error=True,
            )
            return
        self.registry.set_shortcut(action_id, sequence)
        self._update_row(action_id)
        self._set_status(
            f"Shortcut set to "
            f"{sequence.toString(QKeySequence.SequenceFormat.NativeText)}."
        )

    def _reset_shortcut(self) -> None:
        action_id = self._current_action_id()
        if action_id is None:
            return
        self.registry.reset_shortcut(action_id)
        self._update_row(action_id)
        self._on_current_item_changed(self.tree.currentItem(), None)
        self._set_status("Default shortcut restored.")

    def _restore_all(self) -> None:
        action_id = self._current_action_id()
        self.registry.reset_all_shortcuts()
        self._entries = []
        self._collect(self.registry)
        self._refresh(self.filter.text())
        if action_id is not None:
            self._select_action(action_id)
        self._set_status("All default shortcuts restored.")

    def _update_row(self, action_id: str) -> None:
        text = self.registry.shortcut_texts(action_id) or "—"
        item = self.tree.currentItem()
        if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == action_id:
            item.setText(1, text)
        for index, (group, command, _old, aid) in enumerate(self._entries):
            if aid == action_id:
                self._entries[index] = (group, command, text, aid)
                break

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self.status.setStyleSheet("color: #d9534f;" if error else "")
        self.status.setText(text)


__all__ = ["WORKSHEET_SHORTCUTS", "ShortcutsDialog"]
