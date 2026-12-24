"""Declarative action/menu registry.

Actions are declared once (id, text, shortcut, menu) and reused by both the menu
bar and the toolbar. Keeping them in one place avoids the classic Qt drift where
a menu item and its shortcut get out of sync.

Shortcuts are written platform-neutrally: ``"Ctrl+S"`` becomes ``Cmd+S`` on
macOS, and the standard editor keys (new, open, save, undo, redo, close,
preferences, help) use :class:`QKeySequence.StandardKey`, so they follow the
platform's own conventions.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QMenuBar

from .settings import app_settings

#: Alt+<letter> access for the menu bar (Windows/Linux convention).
_MENU_MNEMONICS = {
    "File": "&File",
    "Edit": "&Edit",
    "Data": "&Data",
    "Graph": "&Graph",
    "Analyze": "&Analyze",
    "Export": "E&xport",
    "View": "&View",
    "Tools": "&Tools",
    "Help": "&Help",
}


@dataclass
class ActionSpec:
    id: str
    text: str
    shortcut: str | QKeySequence.StandardKey | None = None
    menu: str | None = None
    checkable: bool = False
    tooltip: str | None = None
    separator_before: bool = False
    extra_shortcuts: tuple[str | QKeySequence.StandardKey, ...] = ()


def portable_sequence(text: str) -> str:
    """Rewrite ``Ctrl`` as the platform's primary modifier.

    On macOS the primary modifier is ``Meta`` (the Command key); everywhere
    else it is ``Ctrl``. Writing the shortcut once in the action registry is
    therefore enough - no per-platform tables.
    """
    if sys.platform != "darwin":
        return text
    return text.replace("Ctrl+", "Meta+").replace("Ctrl", "Meta")


def key_sequence(
    shortcut: str | QKeySequence.StandardKey | None,
) -> QKeySequence | None:
    """Build a :class:`QKeySequence` from a portable shortcut description."""
    if shortcut is None:
        return None
    if isinstance(shortcut, QKeySequence.StandardKey):
        return QKeySequence(shortcut)
    return QKeySequence(portable_sequence(str(shortcut)))


def is_valid_shortcut(sequence: QKeySequence | None) -> bool:
    """True for a single, complete key combination Qt can actually bind.

    ``QKeySequence("NotAKey")`` is non-empty internally but renders as an empty
    string; ``"Ctrl+Shift"`` parses the modifier as the key. Both would be
    stored as broken overrides unless rejected here.
    """
    if sequence is None or sequence.isEmpty() or sequence.count() != 1:
        return False
    if not sequence.toString(QKeySequence.SequenceFormat.PortableText).strip():
        return False
    from PySide6.QtCore import Qt

    invalid_keys = {
        Qt.Key.Key_unknown,
        Qt.Key.Key_Control,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Alt,
        Qt.Key.Key_Meta,
        Qt.Key.Key_Super_L,
        Qt.Key.Key_Super_R,
    }
    return sequence[0].key() not in invalid_keys


def shortcut_text(
    shortcut: str | QKeySequence.StandardKey | None,
) -> str:
    """The human-readable form of a shortcut (native to the platform)."""
    sequence = key_sequence(shortcut)
    if sequence is None:
        return ""
    return sequence.toString(QKeySequence.SequenceFormat.NativeText)


_SHORTCUT_PREFIX = "shortcuts/"


def _default_sequences(spec: ActionSpec) -> list[QKeySequence]:
    sequences: list[QKeySequence] = []
    for value in (spec.shortcut, *spec.extra_shortcuts):
        sequence = key_sequence(value)
        if (
            sequence is not None
            and not sequence.isEmpty()
            and sequence not in sequences
        ):
            sequences.append(sequence)
    return sequences


def _saved_shortcut(action_id: str) -> str | None:
    settings = app_settings()
    if settings is None:
        return None
    key = f"{_SHORTCUT_PREFIX}{action_id}"
    if not settings.contains(key):
        return None
    value = settings.value(key)
    return "" if value is None else str(value)


def _store_shortcut(action_id: str, value: str | None) -> None:
    settings = app_settings()
    if settings is None:
        return
    key = f"{_SHORTCUT_PREFIX}{action_id}"
    if value is None:
        settings.remove(key)
    else:
        settings.setValue(key, value)


class ActionRegistry:
    """Creates and remembers QActions; builds menus from their specs."""

    def __init__(self, parent) -> None:
        self._parent = parent
        self._specs: list[ActionSpec] = []
        self._actions: dict[str, QAction] = {}
        self._by_id: dict[str, ActionSpec] = {}

    def register(
        self,
        spec: ActionSpec,
        callback: Callable[[], None] | None = None,
        *,
        enabled: bool = True,
    ) -> QAction:
        action = QAction(spec.text, self._parent)
        saved = _saved_shortcut(spec.id)
        if saved is None:
            sequences = _default_sequences(spec)
        elif saved:
            candidate = QKeySequence(saved)
            if is_valid_shortcut(candidate):
                sequences = [candidate]
            else:
                # Ignore a corrupt override from an older build.
                sequences = _default_sequences(spec)
                _store_shortcut(spec.id, None)
        else:
            sequences = []
        if sequences:
            action.setShortcuts(sequences)
        action.setCheckable(spec.checkable)
        if spec.tooltip:
            action.setToolTip(spec.tooltip)
            action.setStatusTip(spec.tooltip)
        action.setEnabled(enabled)
        if callback is not None:
            action.triggered.connect(lambda _checked=False, cb=callback: cb())
        self._specs.append(spec)
        self._actions[spec.id] = action
        self._by_id[spec.id] = spec
        return action

    def action(self, action_id: str) -> QAction:
        return self._actions[action_id]

    def items(self):
        """(id, QAction) pairs, for availability/tooltip bookkeeping."""
        return self._actions.items()

    def specs(self) -> list[ActionSpec]:
        return list(self._specs)

    def shortcut_list(self, action_id: str) -> list[str]:
        """Every effective shortcut for an action, as native display text."""
        return [
            sequence.toString(QKeySequence.SequenceFormat.NativeText)
            for sequence in self._actions[action_id].shortcuts()
        ]

    def default_shortcut_list(self, action_id: str) -> list[str]:
        """The default shortcut(s) for an action, as native display text."""
        return [
            sequence.toString(QKeySequence.SequenceFormat.NativeText)
            for sequence in _default_sequences(self._by_id[action_id])
        ]

    def shortcut_texts(self, action_id: str) -> str:
        """Joins :meth:`shortcut_list` for display in the shortcuts dialog."""
        return ", ".join(self.shortcut_list(action_id))

    def shortcut_owner(
        self, sequence: QKeySequence, *, exclude: str | None = None
    ) -> ActionSpec | None:
        """The action already bound to ``sequence``, if any."""
        for spec in self._specs:
            if spec.id == exclude:
                continue
            if any(
                existing == sequence for existing in self._actions[spec.id].shortcuts()
            ):
                return spec
        return None

    def set_shortcut(self, action_id: str, sequence: QKeySequence | None) -> None:
        """Apply and persist a user shortcut override for ``action_id``."""
        action = self._actions[action_id]
        if sequence is None or sequence.isEmpty():
            action.setShortcuts([])
            _store_shortcut(action_id, "")
            return
        if not is_valid_shortcut(sequence):
            raise ValueError(f"invalid shortcut {sequence.toString()!r}")
        action.setShortcuts([sequence])
        _store_shortcut(
            action_id,
            sequence.toString(QKeySequence.SequenceFormat.NativeText),
        )

    def reset_shortcut(self, action_id: str) -> None:
        """Remove an override and restore the action's default shortcut(s)."""
        action = self._actions[action_id]
        sequences = _default_sequences(self._by_id[action_id])
        action.setShortcuts(sequences)
        _store_shortcut(action_id, None)

    def reset_all_shortcuts(self) -> None:
        for spec in self._specs:
            self.reset_shortcut(spec.id)

    def build_menus(
        self, menubar: QMenuBar, *, order: list[str] | None = None
    ) -> dict[str, QMenu]:
        """Create menus for every spec.menu, in first-seen (or explicit) order."""
        menus: dict[str, QMenu] = {}
        if order:
            for name in order:
                if any(s.menu == name for s in self._specs) and name not in menus:
                    menus[name] = menubar.addMenu(_MENU_MNEMONICS.get(name, name))
        for spec in self._specs:
            if spec.menu is None:
                continue
            if spec.menu not in menus:
                menus[spec.menu] = menubar.addMenu(
                    _MENU_MNEMONICS.get(spec.menu, spec.menu)
                )
            menu = menus[spec.menu]
            if spec.separator_before and not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(self._actions[spec.id])
        return menus


__all__ = [
    "ActionRegistry",
    "ActionSpec",
    "is_valid_shortcut",
    "key_sequence",
    "portable_sequence",
    "shortcut_text",
]
