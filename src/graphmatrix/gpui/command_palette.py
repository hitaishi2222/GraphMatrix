"""Pure-Python command-palette state for the GPUI frontend.

The Qt command palette (``graphmatrix.ui.command_palette``) is a QDialog that
filters ``ActionRegistry`` entries.  The GPUI palette keeps the same search and
keyboard model as a headless state object; building the visual node is a lazy
helper so this module never imports Qt or ``gpui_toolkit`` on import.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .actions import ActionRegistry, ActionSpec, default_registry

_PRIMARY_MODIFIERS = frozenset(
    {"ctrl", "control", "ctl", "meta", "cmd", "command", "super", "win"}
)
_ALT_MODIFIERS = frozenset({"alt", "option", "opt"})


def _modifier_set(modifiers: Iterable[str] | str | None) -> set[str]:
    if modifiers is None:
        return set()
    if isinstance(modifiers, str):
        tokens = modifiers.replace("+", " ").split()
    else:
        tokens = [str(token) for token in modifiers]
    return {token.strip().lower() for token in tokens if token.strip()}


class _OpenFlag:
    """Boolean-like palette flag that is also callable as ``state.open()``."""

    __slots__ = ("_state",)

    def __init__(self, state: CommandPaletteState) -> None:
        self._state = state

    def __bool__(self) -> bool:
        return self._state.is_open

    def __call__(self, query: str | None = None) -> None:
        self._state._open_palette(query)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _OpenFlag):
            return bool(self) is bool(other)
        if isinstance(other, bool):
            return bool(self) is other
        if isinstance(other, int):
            return int(bool(self)) == other
        return NotImplemented

    def __hash__(self) -> int:
        return hash(bool(self))

    def __int__(self) -> int:
        return int(bool(self))

    def __repr__(self) -> str:
        return repr(bool(self))


class CommandPaletteState:
    """Search, selection and keyboard state for the GPUI command palette.

    ``state.open`` works both as a truthy open flag and as the command
    ``state.open()``; ``state.is_open`` is the plain boolean view.  The
    ``close()`` method closes the palette.
    """

    def __init__(
        self,
        registry: ActionRegistry | None = None,
        *,
        query: str = "",
        is_open: bool = False,
    ) -> None:
        self.registry = registry if registry is not None else default_registry()
        self.query = ""
        self.results: list[ActionSpec] = []
        self.selected_index = 0
        self._is_open = False
        self.query = str(query or "")
        self._refresh()
        if is_open:
            self._is_open = True

    # -- open/close ---------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self._is_open

    @is_open.setter
    def is_open(self, value: bool) -> None:
        self._is_open = bool(value)

    @property
    def open(self) -> _OpenFlag:
        return _OpenFlag(self)

    @open.setter
    def open(self, value: bool) -> None:
        self._is_open = bool(value)

    def _open_palette(self, query: str | None = None) -> None:
        self._is_open = True
        self.selected_index = 0
        self.query = "" if query is None else str(query)
        self._refresh()

    def close(self) -> None:
        self._is_open = False

    # -- results ------------------------------------------------------------
    def _refresh(self) -> None:
        self.results = self.registry.search(self.query, include_disabled=False)
        if self.results:
            self.selected_index = max(
                0, min(self.selected_index, len(self.results) - 1)
            )
        else:
            self.selected_index = 0

    def set_query(self, query: str) -> None:
        self.query = str(query or "")
        self.selected_index = 0
        self._refresh()

    def move(self, delta: int) -> None:
        if not self.results:
            self.selected_index = 0
            return
        self.selected_index = (self.selected_index + int(delta)) % len(self.results)

    def selected(self) -> ActionSpec | None:
        if 0 <= self.selected_index < len(self.results):
            spec = self.results[self.selected_index]
            return spec if spec.enabled else None
        return None

    def confirm(self) -> ActionSpec | None:
        spec = self.selected()
        if spec is None or not spec.enabled:
            return None
        return spec

    # -- keyboard -----------------------------------------------------------
    def on_key(
        self,
        key: str,
        modifiers: Iterable[str] | str = (),
    ) -> str | None:
        """Handle one palette key press, returning a UI token or ``None``.

        Tokens are ``"changed"`` (query or selection changed), ``"confirmed"``
        (Enter selected an action), and ``"closed"`` (Escape).
        """
        if not self._is_open:
            return None
        mods = _modifier_set(modifiers)
        primary = bool(_PRIMARY_MODIFIERS & mods)
        alt = bool(_ALT_MODIFIERS & mods)
        shift = "shift" in mods
        name = str(key)
        lowered = name.strip().lower()
        if lowered in {"escape", "esc"}:
            self.close()
            return "closed"
        if lowered in {"enter", "return"}:
            if self.confirm() is None:
                return None
            self.close()
            return "confirmed"
        if lowered in {"arrowdown", "down"}:
            if not self.results:
                return None
            self.move(1)
            return "changed"
        if lowered in {"arrowup", "up"}:
            if not self.results:
                return None
            self.move(-1)
            return "changed"
        if lowered == "backspace":
            if not self.query:
                return None
            self.set_query(self.query[:-1])
            return "changed"
        if primary or alt:
            return None
        if name in {" ", "Space"} or lowered == "space":
            char = " "
        elif len(name) == 1:
            char = name.upper() if shift and name.isalpha() and name.islower() else name
        else:
            return None
        self.set_query(self.query + char)
        return "changed"


def build_palette_node(
    state: CommandPaletteState,
    *,
    id: str = "command-palette",
    action: str = "ui.palette_select",
) -> Any:
    """Build a ``gpui_toolkit`` node tree for ``state`` lazily.

    ``gpui_toolkit`` is imported inside the function so the pure state and
    registry remain usable without the optional GPUI extra installed.
    """
    from gpui_toolkit import ui

    selected = state.selected()
    items: list[dict[str, Any]] = []
    for spec in state.results:
        shortcut = state.registry.shortcut_for(spec.id)
        meta = [spec.category]
        if shortcut:
            meta.append(shortcut)
        description = " · ".join(meta)
        make_item = getattr(ui, "list_item", None)
        if callable(make_item):
            item = make_item(
                spec.id,
                spec.label,
                description=description,
                disabled=not spec.enabled,
            )
        else:
            item = {
                "id": spec.id,
                "label": spec.label,
                "description": description,
                "disabled": not spec.enabled,
            }
        items.append(item)
    query_input = ui.text_input(
        id=f"{id}-query",
        value=state.query,
        placeholder="Type a command…",
        action=action,
        commit_action=action,
        help="Type to filter · ↑↓ choose · Enter run · Esc close",
    )
    result_list = ui.list_view(
        items,
        id=f"{id}-results",
        selected=selected.id if selected is not None else None,
        select_action=action,
    )
    card = ui.card(
        [query_input, result_list],
        title="Command Palette",
        id=f"{id}-card",
    )
    return ui.vstack([card], id=id, gap=8.0)


__all__ = ["CommandPaletteState", "build_palette_node"]
