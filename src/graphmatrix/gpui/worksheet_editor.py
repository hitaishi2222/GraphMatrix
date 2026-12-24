"""Undoable inline cell editing for the GPUI worksheet.

``WorksheetEditor`` wraps a :class:`WorksheetScene` (optionally with a core
``CommandStack``) and translates pointer/keyboard input into edit-state
transitions.  Commits use the core ``SetCellValueCommand`` so edits participate
in undo/redo and stay consistent with ``WorksheetScene.set_value`` coercion.
"""

from __future__ import annotations

import importlib
import math
import numbers
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from graphmatrix.core.commands import CommandStack, SetCellValueCommand

from .worksheet_scene import WorksheetScene

DOUBLE_CLICK_SECONDS = 0.5

_KEY_ALIASES = {
    "return": "enter",
    "enter": "enter",
    "esc": "escape",
    "escape": "escape",
    "backspace": "backspace",
    "del": "delete",
    "delete": "delete",
    "tab": "tab",
    "space": "space",
    "spacebar": "space",
    "f2": "f2",
}


def _parse_modifiers(modifiers: Sequence[str] | str | None) -> set[str]:
    if isinstance(modifiers, str):
        return {modifiers.lower()}
    return {str(item).lower() for item in (modifiers or ())}


def _normalize_key(key: str) -> str:
    if key in ("\r", "\n"):
        return "enter"
    if key == "\t":
        return "tab"
    if key == " ":
        return "space"
    if len(key) == 1:
        return key
    lowered = key.lower()
    return _KEY_ALIASES.get(lowered, lowered)


def _apply_shift(key: str, shift: bool) -> str:
    if shift and len(key) == 1 and key.isalpha():
        return key.upper()
    return key


def _single_line(text: str) -> str:
    result = str(text).replace("\r\n", " ")
    for token in ("\r", "\n", "\t", "\u2028", "\u2029"):
        result = result.replace(token, " ")
    return result


def _is_missing_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, np.datetime64):
        return bool(np.isnat(value))
    if isinstance(value, numbers.Real):
        try:
            return math.isnan(float(value))
        except (TypeError, ValueError):
            return False
    return False


def _is_blank_value(value: Any) -> bool:
    if isinstance(value, str):
        return value == ""
    return _is_missing_value(value)


def _values_equal(first: Any, second: Any) -> bool:
    if _is_missing_value(first) and _is_missing_value(second):
        return True
    try:
        return bool(first == second)
    except (TypeError, ValueError):
        return False


@dataclass(init=False)
class WorksheetEditor:
    """Inline cell edit state machine for a :class:`WorksheetScene`.

    ``edit_cell`` is the ``(row, col)`` being edited while ``edit_active`` is
    true, and ``edit_buffer`` holds the raw text being edited.  Pass
    ``commands`` to make commits undoable through the core command stack;
    without it commits fall back to ``WorksheetScene.set_value``.
    """

    scene: WorksheetScene
    commands: CommandStack | None
    edit_cell: tuple[int, int] | None
    edit_buffer: str
    edit_active: bool
    double_click_seconds: float
    _last_click_cell: tuple[int, int] | None = field(default=None, repr=False)
    _last_click_at: float | None = field(default=None, repr=False)
    _original_text: str = field(default="", repr=False)
    _started_from_display: bool = field(default=False, repr=False)

    def __init__(
        self,
        scene: WorksheetScene,
        commands: CommandStack | None = None,
        *,
        double_click_seconds: float = DOUBLE_CLICK_SECONDS,
    ) -> None:
        self.scene = scene
        self.commands = commands
        self.edit_cell = None
        self.edit_buffer = ""
        self.edit_active = False
        try:
            threshold = float(double_click_seconds)
        except (TypeError, ValueError):
            threshold = DOUBLE_CLICK_SECONDS
        if not math.isfinite(threshold) or threshold < 0:
            threshold = DOUBLE_CLICK_SECONDS
        self.double_click_seconds = threshold
        self._last_click_cell = None
        self._last_click_at = None
        self._original_text = ""
        self._started_from_display = False

    @property
    def worksheet(self) -> Any:
        return self.scene.worksheet

    # -- edit state -----------------------------------------------------------
    def _cursor_cell(self) -> tuple[int, int] | None:
        scene = self.scene
        rows, cols = scene.num_rows, scene.num_columns
        if rows <= 0 or cols <= 0:
            return None
        cell = scene.selected_cell
        if cell is not None:
            try:
                row, col = int(cell[0]), int(cell[1])
            except (TypeError, ValueError, IndexError):
                cell = None
            else:
                if 0 <= row < rows and 0 <= col < cols:
                    return row, col
        row = max(0, min(int(scene.cursor_row), rows - 1))
        col = max(0, min(int(scene.cursor_col), cols - 1))
        return row, col

    def begin_edit(
        self,
        cell: tuple[int, int] | None = None,
        initial: str | None = None,
    ) -> bool:
        """Start editing ``cell`` (default: selected/cursor cell).

        With ``initial`` the buffer starts with that text (used when typing a
        character starts the edit); otherwise it starts with the cell's
        current display text.
        """
        scene = self.scene
        rows, cols = scene.num_rows, scene.num_columns
        if rows <= 0 or cols <= 0:
            return False
        if cell is None:
            target = self._cursor_cell()
            if target is None:
                return False
        else:
            try:
                row, col = int(cell[0]), int(cell[1])
            except (TypeError, ValueError, IndexError):
                return False
            target = (
                max(0, min(row, rows - 1)),
                max(0, min(col, cols - 1)),
            )
        row, col = target
        if scene.selected_cell != (row, col):
            scene.select_cell(row, col)
        if initial is None:
            text = scene.display_text(row, col)
            self._started_from_display = True
        else:
            text = _single_line(initial)
            self._started_from_display = False
        self._original_text = text
        self.edit_cell = (row, col)
        self.edit_buffer = text
        self.edit_active = True
        self._last_click_cell = None
        self._last_click_at = None
        return True

    def _clear_edit_state(self) -> None:
        self.edit_cell = None
        self.edit_buffer = ""
        self.edit_active = False
        self._original_text = ""
        self._started_from_display = False

    def cancel(self) -> bool:
        """Abandon the active edit without touching the model."""
        was_active = self.edit_active
        self._clear_edit_state()
        return was_active

    def commit(self) -> bool:
        """Commit the active edit; return ``False`` if invalid or not editing.

        Numeric/datetime parsing failures leave the edit active so the user
        can correct the text.  No-op edits close the edit without pushing a
        command.
        """
        if not self.edit_active or self.edit_cell is None:
            return False
        scene = self.scene
        row, col = self.edit_cell
        if not (0 <= row < scene.num_rows and 0 <= col < scene.num_columns):
            self._clear_edit_state()
            return False
        text = self.edit_buffer
        if self._started_from_display and text == self._original_text:
            self._clear_edit_state()
            return True
        try:
            value = scene.coerce_value(col, text)
        except ValueError:
            return False
        column = scene.worksheet.columns[col]
        if row < len(column):
            if _values_equal(column.get(row), value):
                self._clear_edit_state()
                return True
        elif _is_blank_value(value):
            # A ragged column has no stored cell here yet; committing a blank
            # into the displayed empty row is not a change.
            self._clear_edit_state()
            return True
        if self.commands is not None:
            scene.prepare_column_for_write(col)
            self.commands.push(SetCellValueCommand(scene.worksheet, row, col, value))
        else:
            scene.set_value(row, col, value)
        self._clear_edit_state()
        return True

    # -- display/status helpers ----------------------------------------------
    def editing_display(self) -> str:
        """Editable text with a trailing caret, or ``""`` when not editing."""
        if not self.edit_active:
            return ""
        return f"{_single_line(self.edit_buffer)}|"

    def status_text(self) -> str:
        """One-line status for the app's worksheet status area."""
        if self.edit_active and self.edit_cell is not None:
            row, col = self.edit_cell
            return f"Editing R{row + 1}C{col + 1}: {self.editing_display()}"
        cell = self.scene.selected_cell
        if cell is not None:
            row, col = int(cell[0]), int(cell[1])
            return f"Selected R{row + 1}C{col + 1}: {self.scene.display_text(row, col)}"
        return ""

    def editing_cell_rect(self) -> tuple[float, float, float, float] | None:
        """Scene-space rect of the cell being edited, if any."""
        if not self.edit_active or self.edit_cell is None:
            return None
        try:
            return self.scene.cell_rect(*self.edit_cell)
        except IndexError:
            return None

    def editing_overlay_nodes(self) -> list[Any]:
        """Scene2D overlay nodes highlighting the active edit cell.

        ``gpui_toolkit`` is imported lazily; returns ``[]`` when not editing.
        """
        rect = self.editing_cell_rect()
        if rect is None or self.edit_cell is None:
            return []
        sdk = importlib.import_module("gpui_toolkit.scene2d")
        row, col = self.edit_cell
        x, y, width, height = rect
        theme = self.scene.theme
        nodes: list[Any] = [
            sdk.SceneRect(
                "ws-edit-cell",
                float(x),
                float(y),
                max(0.0, float(width)),
                max(0.0, float(height)),
                fill=theme.selected,
                stroke=sdk.Stroke(theme.accent, 2.0),
                hit_id=f"cell:{row}:{col}",
            )
        ]
        text = self.editing_display()
        if text:
            padding = max(0.0, self.scene.cell_padding)
            font_size = max(1.0, self.scene.font_size)
            offset_y = max(0.0, (self.scene.row_height - font_size * 1.2) / 2.0)
            nodes.append(
                sdk.SceneText(
                    "ws-edit-text",
                    float(x + padding),
                    float(y + offset_y),
                    text,
                    float(font_size),
                    theme.text,
                    hit_id=f"cell:{row}:{col}",
                )
            )
        return nodes

    # -- input adapters -------------------------------------------------------
    def on_key(
        self,
        key: str | Any,
        modifiers: Sequence[str] | str = (),
    ) -> str | None:
        """Reduce a key event to edit actions or scene navigation actions.

        Returns ``"edit_started"``, ``"edit_changed"``, ``"commit"``,
        ``"cancel"`` while editing, or delegates navigation keys to
        ``WorksheetScene.on_key`` (``"move"``, ``"clear"``, ``"delete"``).
        """
        key_text: str
        if not isinstance(key, str):
            event = key
            phase = str(getattr(event, "phase", "down") or "down").lower()
            if phase not in ("", "down"):
                return None
            event_modifiers = getattr(event, "modifiers", None)
            if event_modifiers is not None:
                modifiers = event_modifiers
            raw_key = getattr(event, "key", "")
            key_text = "" if raw_key is None else str(raw_key)
        else:
            key_text = key
        if not key_text:
            return None
        mods = _parse_modifiers(modifiers)
        ctrl = bool(mods & {"ctrl", "control"})
        meta = bool(mods & {"meta", "cmd", "command"})
        alt = "alt" in mods or "option" in mods
        shift = "shift" in mods
        shortcut = ctrl or meta or alt
        normalized = _normalize_key(key_text)

        if self.edit_active:
            if shortcut:
                return None
            if normalized == "escape":
                self.cancel()
                return "cancel"
            if normalized == "enter":
                if not self.commit():
                    return None
                self.scene.move_enter(reverse=shift)
                return "commit"
            if normalized == "tab":
                if not self.commit():
                    return None
                self.scene.move_tab(reverse=shift)
                return "commit"
            if normalized == "backspace":
                if not self.edit_buffer:
                    return None
                self.edit_buffer = self.edit_buffer[:-1]
                return "edit_changed"
            if normalized == "space":
                self.edit_buffer += " "
                return "edit_changed"
            if normalized == "delete":
                return None
            if len(key_text) == 1 and key_text.isprintable():
                self.edit_buffer += _apply_shift(key_text, shift)
                return "edit_changed"
            return None

        if shortcut:
            action = self.scene.on_key(key_text, modifiers)
            return None if action == "edit" else action
        if normalized == "f2":
            return "edit_started" if self.begin_edit() else None
        if normalized == "space":
            return "edit_started" if self.begin_edit(initial=" ") else None
        if len(key_text) == 1 and key_text.isprintable():
            initial = _apply_shift(key_text, shift)
            return "edit_started" if self.begin_edit(initial=initial) else None
        return self.scene.on_key(key_text, modifiers)

    def handle_scene_key(
        self,
        key: str | Any,
        modifiers: Sequence[str] | str = (),
    ) -> str | None:
        """Alias for :meth:`on_key` suitable for scene key callbacks."""
        return self.on_key(key, modifiers)

    def on_pointer(
        self,
        phase: str | Any,
        x: float | None = None,
        y: float | None = None,
        hit_id: str | None = None,
        *,
        timestamp: float | None = None,
    ) -> str | None:
        """Reduce pointer input to selection/edit actions.

        A second press on the same cell within ``double_click_seconds`` starts
        an edit with the cell's current display text.  Pointers while editing
        commit the buffer first (invalid numeric input keeps editing active).
        """
        event: Any = None
        if not isinstance(phase, str):
            event = phase
            phase = str(getattr(event, "phase", "down"))
            if hit_id is None:
                hit_id = getattr(event, "hit_id", None)
            if x is None:
                x = getattr(event, "x", None)
            if y is None:
                y = getattr(event, "y", None)
        phase_name = str(phase).lower()
        if phase_name not in ("down", "up"):
            return None
        if timestamp is None:
            event_timestamp = (
                getattr(event, "timestamp", None) if event is not None else None
            )
            try:
                now = (
                    float(event_timestamp)
                    if event_timestamp is not None
                    else time.monotonic()
                )
            except (TypeError, ValueError):
                now = time.monotonic()
        else:
            try:
                now = float(timestamp)
            except (TypeError, ValueError):
                now = time.monotonic()
        if not math.isfinite(now):
            now = time.monotonic()

        if self.edit_active:
            if phase_name != "down":
                return None
            if not self.commit():
                return None
            action = self.scene.on_pointer(phase, x, y, hit_id)
            self._last_click_cell = None
            self._last_click_at = None
            return action or "commit"

        action = self.scene.on_pointer(phase, x, y, hit_id)
        if phase_name != "down":
            return action
        if action != "select_cell":
            self._last_click_cell = None
            self._last_click_at = None
            return action
        cell = self.scene.selected_cell
        if cell is not None:
            cell = (int(cell[0]), int(cell[1]))
        if (
            cell is not None
            and self._last_click_cell == cell
            and self._last_click_at is not None
            and 0.0 <= now - self._last_click_at <= self.double_click_seconds
        ):
            self._last_click_cell = None
            self._last_click_at = None
            if self.begin_edit(cell):
                return "edit_started"
            return action
        self._last_click_cell = cell
        self._last_click_at = now if cell is not None else None
        return action


__all__ = [
    "DOUBLE_CLICK_SECONDS",
    "WorksheetEditor",
]
