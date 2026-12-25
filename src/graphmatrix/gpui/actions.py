"""Pure-Python action catalogue and shortcut table for the GPUI frontend.

The Qt frontend builds its menus from :mod:`graphmatrix.ui.actions` and
:mod:`graphmatrix.ui.menus`.  The GPUI shell keeps the same catalogue shape
without importing Qt or ``gpui_toolkit`` at module import time, so the
registry, shortcut routing and command-palette search stay headless-testable.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class ActionSpec:
    """One user-invokable action in the GPUI frontend."""

    id: str
    label: str
    category: str
    shortcut: str | None = None
    keywords: tuple[str, ...] = ()
    description: str = ""
    enabled: bool = True
    action: str | None = None
    extra_shortcuts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("action id must be a non-empty string")
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError(f"action {self.id!r} requires a non-empty label")
        if not isinstance(self.category, str) or not self.category.strip():
            raise ValueError(f"action {self.id!r} requires a non-empty category")
        if self.action is None:
            object.__setattr__(self, "action", self.id)
        if self.shortcut == "":
            object.__setattr__(self, "shortcut", None)
        if not isinstance(self.keywords, tuple):
            object.__setattr__(
                self, "keywords", tuple(str(item) for item in self.keywords)
            )
        if not isinstance(self.extra_shortcuts, tuple):
            object.__setattr__(
                self,
                "extra_shortcuts",
                tuple(str(item) for item in self.extra_shortcuts),
            )


_PRIMARY_MODIFIERS = frozenset(
    {
        "ctrl",
        "control",
        "ctl",
        "meta",
        "cmd",
        "command",
        "super",
        "win",
        "windows",
    }
)
_SHIFT_MODIFIERS = frozenset({"shift"})
_ALT_MODIFIERS = frozenset({"alt", "option", "opt"})

_KEY_NAMES = {
    "esc": "Escape",
    "escape": "Escape",
    "return": "Enter",
    "enter": "Enter",
    "tab": "Tab",
    "space": "Space",
    "spacebar": "Space",
    "backspace": "Backspace",
    "delete": "Delete",
    "del": "Delete",
    "insert": "Insert",
    "ins": "Insert",
    "home": "Home",
    "end": "End",
    "pageup": "PageUp",
    "pgup": "PageUp",
    "pagedown": "PageDown",
    "pgdn": "PageDown",
    "up": "ArrowUp",
    "arrowup": "ArrowUp",
    "down": "ArrowDown",
    "arrowdown": "ArrowDown",
    "left": "ArrowLeft",
    "arrowleft": "ArrowLeft",
    "right": "ArrowRight",
    "arrowright": "ArrowRight",
    "plus": "+",
    "add": "+",
    "minus": "-",
    "subtract": "-",
    "comma": ",",
    "period": ".",
    "dot": ".",
    "slash": "/",
    "backslash": "\\",
    "equals": "=",
    "equal": "=",
}

#: Portable key aliases understood by shortcut matching.
_KEY_EQUIVALENCE_GROUPS = (
    frozenset({"+", "="}),
    frozenset({"-", "_"}),
    frozenset({"0", "Home"}),
)

_WORD_BREAKS = " ._/-:()[]"


def _normalize_key(key: object) -> str:
    text = str(key).strip()
    if not text:
        return ""
    if len(text) == 1:
        return text.lower()
    lowered = text.lower()
    if lowered in _KEY_NAMES:
        return _KEY_NAMES[lowered]
    if len(lowered) == 4 and lowered.startswith("key") and lowered[3].isalpha():
        return lowered[3]
    if len(lowered) == 6 and lowered.startswith("digit") and lowered[5].isdigit():
        return lowered[5]
    if lowered.startswith("f") and lowered[1:].isdigit():
        number = int(lowered[1:])
        if 1 <= number <= 24:
            return f"F{number}"
    return text[0].upper() + text[1:]


def _canonical_modifier(token: str) -> str | None:
    lowered = token.strip().lower()
    if not lowered:
        return None
    if lowered in _PRIMARY_MODIFIERS:
        return "primary"
    if lowered in _SHIFT_MODIFIERS:
        return "shift"
    if lowered in _ALT_MODIFIERS:
        return "alt"
    return None


def _parse_modifiers(modifiers: Iterable[str] | str | None) -> frozenset[str]:
    if modifiers is None:
        return frozenset()
    if isinstance(modifiers, str):
        tokens = modifiers.replace("+", " ").split()
    else:
        tokens = [str(token) for token in modifiers]
    result: set[str] = set()
    for token in tokens:
        canonical = _canonical_modifier(token)
        if canonical is not None:
            result.add(canonical)
    return frozenset(result)


def _parse_shortcut(shortcut: str) -> tuple[frozenset[str], str]:
    text = str(shortcut).strip()
    if not text:
        return frozenset(), ""
    if text == "+":
        return frozenset(), "+"
    parts = [part.strip() for part in text.split("+")]
    if parts and parts[-1] == "" and len(parts) >= 2:
        key_name = "+"
        modifier_tokens = [part for part in parts[:-2] if part]
    else:
        key_name = parts[-1]
        modifier_tokens = [part for part in parts[:-1] if part]
    modifiers: set[str] = set()
    for token in modifier_tokens:
        canonical = _canonical_modifier(token)
        if canonical is not None:
            modifiers.add(canonical)
    return frozenset(modifiers), _normalize_key(key_name)


def _keys_equivalent(left: str, right: str) -> bool:
    if left == right:
        return True
    pair = frozenset({left, right})
    return any(pair <= group for group in _KEY_EQUIVALENCE_GROUPS)


def _shortcut_matches(
    key: str,
    modifiers: Iterable[str] | str | None,
    shortcut: str,
) -> bool:
    shortcut_mods, shortcut_key = _parse_shortcut(shortcut)
    if not shortcut_key:
        return False
    input_key = _normalize_key(key)
    if not _keys_equivalent(input_key, shortcut_key):
        return False
    input_mods = _parse_modifiers(modifiers)
    if input_mods == shortcut_mods:
        return True
    # On US layouts '+' and '_' are typed with Shift; accept either form when
    # the shortcut itself does not require Shift.
    return (
        "shift" in input_mods
        and "shift" not in shortcut_mods
        and input_mods - {"shift"} == shortcut_mods
        and (input_key in {"+", "_"} or shortcut_key in {"+", "_"})
    )


def _fuzzy_score(query: str, text: str) -> int | None:
    """Subsequence score: lower is better, ``None`` means no match.

    Exact and prefix matches are rewarded, as is matching near word starts, so
    ``exg`` prefers "Export Graph..." over longer candidates.
    """
    if not query:
        return 0
    lowered = text.casefold()
    if not lowered:
        return None
    index = lowered.find(query)
    if index != -1:
        score = index * 2
        if index == 0:
            score -= 4
        elif lowered[index - 1] in _WORD_BREAKS:
            score -= 2
        return score
    position = 0
    score = 0
    last = -1
    for char in query:
        found = lowered.find(char, position)
        if found == -1:
            return None
        gap = found - last
        score += gap
        if found == 0 or lowered[found - 1] in _WORD_BREAKS:
            score -= 1
        last = found
        position = found + 1
    return score + len(lowered)


def _spec_score(query: str, spec: ActionSpec) -> int | None:
    if not query:
        return 0
    id_text = spec.id.replace(".", " ").replace("_", " ").replace(":", " ")
    candidates = (
        (spec.label, 0),
        (" ".join(spec.keywords), 5),
        (id_text, 8),
        (spec.category, 10),
        (spec.description, 15),
    )
    best: int | None = None
    for text, penalty in candidates:
        score = _fuzzy_score(query, text)
        if score is None:
            continue
        candidate = score + penalty
        if best is None or candidate < best:
            best = candidate
    return best


class ActionRegistry:
    """Pure-Python registry of :class:`ActionSpec` entries and shortcuts."""

    def __init__(self, specs: Iterable[ActionSpec] | None = None) -> None:
        self._specs: dict[str, ActionSpec] = {}
        self._aliases: dict[str, str] = {}
        self._shortcut_overrides: dict[str, str | None] = {}
        if specs is not None:
            for spec in specs:
                self.register(spec)

    def register(
        self,
        spec: ActionSpec,
        *,
        aliases: Iterable[str] = (),
    ) -> ActionSpec:
        if not isinstance(spec, ActionSpec):
            raise TypeError("register() expects an ActionSpec")
        if spec.id in self._specs:
            raise ValueError(f"duplicate action id {spec.id!r}")
        seen: set[str] = set()
        for alias in aliases:
            if not isinstance(alias, str) or not alias.strip():
                raise ValueError("action alias must be a non-empty string")
            if alias == spec.id:
                continue
            if alias in seen or alias in self._specs or alias in self._aliases:
                raise ValueError(f"duplicate action id or alias {alias!r}")
            seen.add(alias)
        self._specs[spec.id] = spec
        for alias in seen:
            self._aliases[alias] = spec.id
        return spec

    def register_alias(self, alias: str, action_id: str) -> None:
        if not isinstance(alias, str) or not alias.strip():
            raise ValueError("action alias must be a non-empty string")
        if action_id not in self._specs:
            raise KeyError(action_id)
        if alias in self._specs or alias in self._aliases:
            raise ValueError(f"duplicate action id or alias {alias!r}")
        self._aliases[alias] = action_id

    def get(self, action_id: str) -> ActionSpec | None:
        spec = self._specs.get(action_id)
        if spec is not None:
            return spec
        target = self._aliases.get(action_id)
        if target is None:
            return None
        return self._specs.get(target)

    def __contains__(self, action_id: object) -> bool:
        return isinstance(action_id, str) and self.get(action_id) is not None

    def __len__(self) -> int:
        return len(self._specs)

    def items(self) -> list[tuple[str, ActionSpec]]:
        return list(self._specs.items())

    def specs(self) -> list[ActionSpec]:
        return list(self._specs.values())

    def search(
        self,
        query: str,
        *,
        include_disabled: bool = True,
    ) -> list[ActionSpec]:
        needle = str(query or "").strip().casefold()
        specs = [
            spec for spec in self._specs.values() if include_disabled or spec.enabled
        ]
        if not needle:
            return specs
        scored: list[tuple[int, int, int, str, str, ActionSpec]] = []
        for spec in specs:
            score = _spec_score(needle, spec)
            if score is None:
                continue
            scored.append(
                (
                    score,
                    0 if spec.enabled else 1,
                    len(spec.label),
                    spec.label.casefold(),
                    spec.id,
                    spec,
                )
            )
        scored.sort(key=lambda item: item[:5])
        return [item[5] for item in scored]

    def by_category(self) -> dict[str, list[ActionSpec]]:
        grouped: dict[str, list[ActionSpec]] = {}
        for spec in self._specs.values():
            grouped.setdefault(spec.category, []).append(spec)
        return grouped

    def shortcuts_for(self, action_id: str) -> tuple[str, ...]:
        spec = self.get(action_id)
        if spec is None:
            return ()
        if spec.id in self._shortcut_overrides:
            override = self._shortcut_overrides[spec.id]
            return (override,) if override else ()
        shortcuts: list[str] = []
        for shortcut in (spec.shortcut, *spec.extra_shortcuts):
            if shortcut and shortcut not in shortcuts:
                shortcuts.append(shortcut)
        return tuple(shortcuts)

    def shortcut_for(self, action_id: str) -> str | None:
        shortcuts = self.shortcuts_for(action_id)
        return shortcuts[0] if shortcuts else None

    def default_shortcut_for(self, action_id: str) -> str | None:
        spec = self.get(action_id)
        if spec is None:
            return None
        return spec.shortcut

    def set_shortcut_override(self, action_id: str, shortcut: str | None) -> None:
        """Persist an in-memory shortcut override for one action.

        ``None`` or an empty string removes the override and restores defaults.
        """
        spec = self.get(action_id)
        if spec is None:
            raise KeyError(action_id)
        value = None if shortcut in (None, "") else str(shortcut).strip()
        if value is None or value == spec.shortcut:
            self._shortcut_overrides.pop(spec.id, None)
        else:
            self._shortcut_overrides[spec.id] = value

    def clear_shortcut_overrides(self) -> None:
        self._shortcut_overrides.clear()

    def shortcut_overrides(self) -> dict[str, str]:
        return {key: value for key, value in self._shortcut_overrides.items() if value}

    def shortcut_conflicts(
        self, shortcut: str, *, ignore: str | None = None
    ) -> list[str]:
        """Return action ids whose effective shortcut collides with ``shortcut``."""
        target = str(shortcut or "").strip()
        if not target:
            return []
        target_mods, target_key = _parse_shortcut(target)
        if not target_key:
            return []
        conflicting: list[str] = []
        for spec in self._specs.values():
            if spec.id == ignore:
                continue
            for candidate in self.shortcuts_for(spec.id):
                mods, key = _parse_shortcut(candidate)
                if mods == target_mods and _keys_equivalent(key, target_key):
                    conflicting.append(spec.id)
                    break
        return conflicting

    def action_for_shortcut(
        self,
        key: str,
        modifiers: Iterable[str] | str | None = (),
    ) -> ActionSpec | None:
        for spec in self._specs.values():
            if not spec.enabled:
                continue
            for shortcut in self.shortcuts_for(spec.id):
                if shortcut and _shortcut_matches(key, modifiers, shortcut):
                    return spec
        return None


_ANALYSIS_TOOLS: tuple[tuple[str, str, str], ...] = (
    (
        "descriptive",
        "Run Descriptive Statistics",
        "Summary statistics for one or more worksheet columns.",
    ),
    (
        "regression",
        "Run Regression",
        "Linear or polynomial least-squares regression over an X range.",
    ),
    (
        "fit",
        "Run Nonlinear Curve Fit",
        "Fit a built-in nonlinear model to worksheet columns.",
    ),
    (
        "peaks",
        "Run Peak Analysis",
        "Find peaks and report position, height, prominence and area.",
    ),
    (
        "deconvolution",
        "Run Peak Deconvolution",
        "Fit a sum of overlapping Gaussian or Lorentzian peaks.",
    ),
    (
        "signal",
        "Run Signal Processing",
        "Smooth, filter, transform, differentiate or integrate data.",
    ),
    (
        "slope",
        "Run Slope over X Range",
        "Measure the linear slope between two X bounds.",
    ),
    (
        "statistics",
        "Run Statistics / t-test / ANOVA",
        "Run t-tests, ANOVA, correlation tests or a histogram.",
    ),
    (
        "batch_stats",
        "Run Batch Statistics",
        "Summarize every numeric column across all project sheets.",
    ),
)

_ANALYSIS_SPECS = tuple(
    ActionSpec(
        id=f"analysis.run:{tool_id}",
        label=label,
        category="Analyze",
        keywords=("analysis", "run", "tool", tool_id),
        description=description,
    )
    for tool_id, label, description in _ANALYSIS_TOOLS
)

DEFAULT_ACTIONS: tuple[ActionSpec, ...] = (
    # -- File ---------------------------------------------------------------
    ActionSpec(
        id="file.new",
        label="New Project",
        category="File",
        shortcut="Ctrl+N",
        keywords=("new", "project", "blank"),
        description="Create a new project.",
    ),
    ActionSpec(
        id="ui.open_project",
        label="Open Project...",
        category="File",
        shortcut="Ctrl+O",
        keywords=("open", "project", "load", "rsproj"),
        description="Open a saved .rsproj project.",
    ),
    ActionSpec(
        id="ui.save",
        label="Save Project",
        category="File",
        shortcut="Ctrl+S",
        keywords=("save", "project", "write"),
        description="Save the active project.",
    ),
    ActionSpec(
        id="file.save_as",
        label="Save Project As...",
        category="File",
        shortcut="Ctrl+Shift+S",
        keywords=("save as", "project", "copy"),
        description="Save the project under a new path.",
    ),
    ActionSpec(
        id="file.import",
        label="Import Data...",
        category="File",
        shortcut="Ctrl+I",
        keywords=("import", "data", "csv", "excel"),
        description="Import data from a worksheet file.",
    ),
    ActionSpec(
        id="file.close",
        label="Close",
        category="File",
        shortcut="Ctrl+W",
        keywords=("close", "tab", "document"),
        description="Close the active tab.",
    ),
    ActionSpec(
        id="file.exit",
        label="Exit",
        category="File",
        shortcut="Ctrl+Q",
        keywords=("quit", "exit", "close window"),
        description="Exit GraphMatrix.",
    ),
    # -- Edit ---------------------------------------------------------------
    ActionSpec(
        id="ui.undo",
        label="Undo",
        category="Edit",
        shortcut="Ctrl+Z",
        keywords=("undo", "revert", "history"),
        description="Undo the last edit.",
    ),
    ActionSpec(
        id="ui.redo",
        label="Redo",
        category="Edit",
        shortcut="Ctrl+Shift+Z",
        keywords=("redo", "repeat", "history"),
        description="Redo the last undone edit.",
        extra_shortcuts=("Ctrl+Y",),
    ),
    ActionSpec(
        id="edit.timeline",
        label="Timeline...",
        category="Edit",
        keywords=("timeline", "history", "branch", "versions"),
        description="Browse history, jump to a step, and branch the timeline.",
    ),
    ActionSpec(
        id="ui.edit_inline",
        label="Rename / Edit Selected Text",
        category="Edit",
        shortcut="F2",
        keywords=("rename", "edit", "text", "inline", "label"),
        description="Edit the selected title, label, annotation or legend inline.",
    ),
    ActionSpec(
        id="ui.delete",
        label="Delete Selected Object",
        category="Edit",
        shortcut="Delete",
        keywords=("delete", "remove", "selected", "clear"),
        description="Delete the selected annotation, reference line or plot.",
    ),
    # -- View ---------------------------------------------------------------
    ActionSpec(
        id="ui.zoom_in",
        label="Zoom In",
        category="View",
        shortcut="Ctrl+=",
        keywords=("zoom", "in", "magnify", "plus"),
        description="Zoom in on the active graph panel.",
    ),
    ActionSpec(
        id="ui.zoom_out",
        label="Zoom Out",
        category="View",
        shortcut="Ctrl+-",
        keywords=("zoom", "out", "shrink", "minus"),
        description="Zoom out on the active graph panel.",
    ),
    ActionSpec(
        id="ui.fit",
        label="Fit Figure",
        category="View",
        shortcut="Ctrl+0",
        keywords=("fit", "reset zoom", "page", "zoom fit"),
        description="Fit the figure to the canvas.",
    ),
    ActionSpec(
        id="ui.toggle_grid",
        label="Toggle Grid",
        category="View",
        shortcut="Ctrl+G",
        keywords=("grid", "show grid", "axes", "lines"),
        description="Show or hide the graph grid.",
    ),
    ActionSpec(
        id="ui.toggle_hover",
        label="Toggle Data Readout (Hover)",
        category="View",
        shortcut="Ctrl+H",
        keywords=("hover", "readout", "tooltip", "crosshair", "data point"),
        description="Show or hide nearest-point hover readouts.",
    ),
    ActionSpec(
        id="ui.toggle_inspector",
        label="Toggle Properties Panel",
        category="View",
        keywords=("properties", "inspector", "sidebar", "panel", "collapse"),
        description="Show or hide the properties panel.",
    ),
    ActionSpec(
        id="view.theme",
        label="Theme...",
        category="View",
        keywords=("theme", "appearance", "dark", "light", "preset", "colours"),
        description="Change the application colour theme.",
    ),
    ActionSpec(
        id="view.preferences",
        label="Preferences...",
        category="View",
        shortcut="Ctrl+,",
        keywords=("preferences", "settings", "options", "config"),
        description="Open application preferences.",
    ),
    ActionSpec(
        id="view.reset_layout",
        label="Reset Layout",
        category="View",
        keywords=("reset", "layout", "panels", "workspace"),
        description="Reset the workspace layout to its default.",
    ),
    ActionSpec(
        id="view.next_tab",
        label="Next Tab",
        category="View",
        shortcut="Ctrl+Tab",
        keywords=("tab", "next", "switch", "cycle"),
        description="Switch to the next tab.",
    ),
    ActionSpec(
        id="view.prev_tab",
        label="Previous Tab",
        category="View",
        shortcut="Ctrl+Shift+Tab",
        keywords=("tab", "previous", "switch", "back"),
        description="Switch to the previous tab.",
    ),
    # -- Data ---------------------------------------------------------------
    ActionSpec(
        id="ui.add_plot",
        label="Add Plot to Active Graph",
        category="Data",
        shortcut="Ctrl+Shift+P",
        keywords=("add plot", "plot", "graph", "series", "curve"),
        description="Add a plot from worksheet columns to the active graph.",
    ),
    ActionSpec(
        id="ui.add_layer",
        label="Add Layer",
        category="Data",
        shortcut="Ctrl+L",
        keywords=("add layer", "layer", "panel", "axes"),
        description="Add a new layer to the active graph.",
    ),
    ActionSpec(
        id="ui.add_annotation",
        label="Add Annotation",
        category="Data",
        keywords=("add annotation", "annotation", "text", "note"),
        description="Add a text annotation to the active graph.",
    ),
    ActionSpec(
        id="ui.add_hline",
        label="Add Horizontal Reference Line",
        category="Data",
        shortcut="Ctrl+R",
        keywords=("hline", "reference line", "horizontal", "refline"),
        description="Add a horizontal reference line to the active layer.",
    ),
    ActionSpec(
        id="ui.add_vline",
        label="Add Vertical Reference Line",
        category="Data",
        keywords=("vline", "reference line", "vertical", "refline"),
        description="Add a vertical reference line to the active layer.",
    ),
    ActionSpec(
        id="data.add_workbook",
        label="Add Workbook",
        category="Data",
        keywords=("workbook", "add workbook", "book"),
        description="Add a workbook to the project.",
    ),
    ActionSpec(
        id="data.add_worksheet",
        label="Add Worksheet",
        category="Data",
        keywords=("worksheet", "add sheet", "sheet"),
        description="Add a worksheet to the active workbook.",
    ),
    ActionSpec(
        id="data.add_graph",
        label="Add Graph",
        category="Data",
        keywords=("graph", "add graph", "figure"),
        description="Add a graph to the project.",
    ),
    ActionSpec(
        id="data.sample",
        label="Add Sample Data",
        category="Data",
        keywords=("sample", "example", "demo", "data"),
        description="Add a sample worksheet to the project.",
    ),
    ActionSpec(
        id="data.add_row",
        label="Add Row at End",
        category="Data",
        shortcut="Ctrl+Alt+N",
        keywords=("row", "add row", "append"),
        description="Append a row to the active worksheet.",
    ),
    ActionSpec(
        id="data.add_column",
        label="Add Column at End",
        category="Data",
        shortcut="Ctrl+Alt+C",
        keywords=("column", "add column", "append"),
        description="Append a Y column to the active worksheet.",
    ),
    ActionSpec(
        id="data.insert_row",
        label="Insert Row Above Selection",
        category="Data",
        shortcut="Ctrl+Alt+=",
        keywords=("insert row", "row", "above"),
        description="Insert rows above the selected worksheet rows.",
    ),
    ActionSpec(
        id="data.insert_row_below",
        label="Insert Row Below Selection",
        category="Data",
        keywords=("insert row", "row", "below"),
        description="Insert rows below the selected worksheet rows.",
    ),
    ActionSpec(
        id="data.delete_rows",
        label="Delete Selected Rows",
        category="Data",
        shortcut="Ctrl+Alt+-",
        keywords=("delete rows", "row", "remove"),
        description="Delete the selected worksheet rows.",
    ),
    ActionSpec(
        id="data.delete_columns",
        label="Delete Selected Columns",
        category="Data",
        shortcut="Ctrl+Alt+Shift+-",
        keywords=("delete columns", "column", "remove"),
        description="Delete the selected worksheet columns.",
    ),
    # -- Graph --------------------------------------------------------------
    ActionSpec(
        id="graph.new_from_data",
        label="New Graph From Data",
        category="Graph",
        keywords=("new graph", "from data", "plot", "figure"),
        description="Create a graph from the selected worksheet data.",
    ),
    ActionSpec(
        id="graph.type",
        label="Graph Type...",
        category="Graph",
        keywords=("graph type", "layout", "panel", "stack", "grid", "2y", "x-twin"),
        description="Change the active graph layout: simple, stack, 2Y, X-twin or grid.",
    ),
    ActionSpec(
        id="graph.journal",
        label="Journal Preset...",
        category="Graph",
        keywords=("journal", "preset", "style", "publication", "typography"),
        description="Restyle plots and export typography for a journal preset.",
    ),
    ActionSpec(
        id="graph.save_template",
        label="Save Style Template...",
        category="Graph",
        keywords=("template", "style", "save template"),
        description="Save the active graph style as a reusable template.",
    ),
    ActionSpec(
        id="graph.apply_template",
        label="Apply Style Template...",
        category="Graph",
        keywords=("template", "style", "apply template"),
        description="Apply a saved style template to the active graph.",
    ),
    ActionSpec(
        id="graph.palette",
        label="Plot Colour Palette...",
        category="Graph",
        keywords=("palette", "colour", "color", "chart palette", "series"),
        description="Choose the colour palette used for plotted series.",
    ),
    # -- Analyze ------------------------------------------------------------
    *_ANALYSIS_SPECS,
    ActionSpec(
        id="analyze.digitize",
        label="Digitize Curve from Image...",
        category="Analyze",
        keywords=("digitize", "image", "curve", "extract"),
        description="Extract data points from an image curve.",
    ),
    ActionSpec(
        id="analyze.smooth",
        label="Smooth Curve...",
        category="Analyze",
        keywords=("smooth", "filter", "noise", "curve"),
        description="Smooth a data curve.",
    ),
    # -- Export -------------------------------------------------------------
    ActionSpec(
        id="ui.export",
        label="Export Graph...",
        category="Export",
        shortcut="Ctrl+E",
        keywords=(
            "export",
            "graph",
            "export active graph",
            "save figure",
            "image",
            "png",
            "pdf",
            "svg",
        ),
        description="Export the active graph to PNG, PDF, SVG and other formats.",
    ),
    ActionSpec(
        id="export.all_graphs",
        label="Export All Graphs...",
        category="Export",
        keywords=("export all", "graphs", "batch export"),
        description="Export every graph in the project.",
    ),
    ActionSpec(
        id="export.sheet",
        label="Export Worksheet as CSV...",
        category="Export",
        keywords=("export", "sheet", "worksheet", "csv"),
        description="Export the active worksheet as a CSV file.",
    ),
    ActionSpec(
        id="export.script",
        label="Export Project as Python Script...",
        category="Export",
        keywords=("export", "script", "python", "code"),
        description="Export the project as a reproducible Python script.",
    ),
    ActionSpec(
        id="export.bundle",
        label="Export Analysis Bundle...",
        category="Export",
        keywords=("export", "bundle", "analysis", "archive"),
        description="Export a project with its analysis inputs and results.",
    ),
    # -- Tools --------------------------------------------------------------
    ActionSpec(
        id="tools.palette",
        label="Command Palette...",
        category="Tools",
        shortcut="Ctrl+K",
        keywords=("command", "palette", "search", "run", "chart palette"),
        description="Search and run any GraphMatrix command.",
        action="command_palette",
        extra_shortcuts=("Ctrl+P",),
    ),
    ActionSpec(
        id="tools.methods",
        label="Analysis Methods...",
        category="Tools",
        keywords=("methods", "analysis", "reference", "docs"),
        description="Browse available analysis methods.",
    ),
    ActionSpec(
        id="tools.console",
        label="Python Console",
        category="Tools",
        keywords=("console", "python", "repl", "script"),
        description="Open the embedded Python console.",
    ),
    ActionSpec(
        id="tools.record",
        label="Record Macro",
        category="Tools",
        keywords=("macro", "record", "script"),
        description="Record actions into a reusable macro.",
    ),
    ActionSpec(
        id="tools.save_macro",
        label="Save Recorded Macro...",
        category="Tools",
        keywords=("macro", "save", "script"),
        description="Save the recorded macro as a script.",
    ),
    ActionSpec(
        id="tools.run_macro",
        label="Run Script...",
        category="Tools",
        keywords=("run", "script", "macro", "python"),
        description="Run a Python script or macro.",
    ),
    ActionSpec(
        id="tools.batch",
        label="Batch Import...",
        category="Tools",
        keywords=("batch", "import", "files"),
        description="Batch-import multiple data files.",
    ),
    ActionSpec(
        id="tools.batch_analysis",
        label="Batch Analysis (Recipe)...",
        category="Tools",
        keywords=("batch", "analysis", "recipe", "pipeline"),
        description="Run an analysis recipe over multiple datasets.",
    ),
    ActionSpec(
        id="tools.live",
        label="Live Data...",
        category="Tools",
        keywords=("live", "stream", "data", "acquisition"),
        description="Connect to a live data source.",
    ),
    # -- Help ---------------------------------------------------------------
    ActionSpec(
        id="help.guide",
        label="User Guide",
        category="Help",
        keywords=("guide", "docs", "documentation", "manual", "help"),
        description="Open the GraphMatrix user guide.",
    ),
    ActionSpec(
        id="help.log",
        label="Open Log Folder",
        category="Help",
        keywords=("log", "folder", "diagnostics", "debug"),
        description="Open the folder containing application logs.",
    ),
    ActionSpec(
        id="help.shortcuts",
        label="Keyboard Shortcuts...",
        category="Help",
        shortcut="F1",
        keywords=("shortcuts", "keyboard", "keys", "hotkeys", "bindings"),
        description="View and edit keyboard shortcuts.",
        extra_shortcuts=("Ctrl+Shift+K",),
    ),
    ActionSpec(
        id="help.about",
        label="About GraphMatrix",
        category="Help",
        keywords=("about", "version", "license", "credits", "info"),
        description="Show version and license information.",
    ),
    # -- Internal field/selection actions handled by the GPUI shell ---------
    ActionSpec(
        id="ui.select_graph",
        label="Select Graph",
        category="Graph",
        enabled=False,
        description="Internal action for the graph selector.",
    ),
    ActionSpec(
        id="ui.select_layer",
        label="Select Layer",
        category="Data",
        enabled=False,
        description="Internal action for layer selection buttons.",
    ),
    ActionSpec(
        id="ui.select_plot",
        label="Select Plot",
        category="Data",
        enabled=False,
        description="Internal action for plot selection buttons.",
    ),
    ActionSpec(
        id="ui.set_graph_title",
        label="Set Graph Title",
        category="Graph",
        enabled=False,
        description="Internal action for the graph title field.",
    ),
    ActionSpec(
        id="ui.set_x_label",
        label="Set X Label",
        category="Graph",
        enabled=False,
        description="Internal action for the X axis label field.",
    ),
    ActionSpec(
        id="ui.set_y_label",
        label="Set Y Label",
        category="Graph",
        enabled=False,
        description="Internal action for the Y axis label field.",
    ),
    ActionSpec(
        id="ui.set_y2_label",
        label="Set Right Y Label",
        category="Graph",
        enabled=False,
        description="Internal action for the secondary Y axis label field.",
    ),
    ActionSpec(
        id="ui.set_graph_type",
        label="Set Graph Type",
        category="Graph",
        enabled=False,
        description="Internal action for the graph type selector.",
    ),
    ActionSpec(
        id="ui.set_x_scale",
        label="Set X Scale",
        category="Graph",
        enabled=False,
        description="Internal action for the X scale selector.",
    ),
    ActionSpec(
        id="ui.set_y_scale",
        label="Set Y Scale",
        category="Graph",
        enabled=False,
        description="Internal action for the Y scale selector.",
    ),
    ActionSpec(
        id="ui.set_x_min",
        label="Set X Minimum",
        category="Graph",
        enabled=False,
        description="Internal action for the X minimum field.",
    ),
    ActionSpec(
        id="ui.set_x_max",
        label="Set X Maximum",
        category="Graph",
        enabled=False,
        description="Internal action for the X maximum field.",
    ),
    ActionSpec(
        id="ui.set_y_min",
        label="Set Y Minimum",
        category="Graph",
        enabled=False,
        description="Internal action for the Y minimum field.",
    ),
    ActionSpec(
        id="ui.set_y_max",
        label="Set Y Maximum",
        category="Graph",
        enabled=False,
        description="Internal action for the Y maximum field.",
    ),
    ActionSpec(
        id="ui.set_show_legend",
        label="Set Show Legend",
        category="Graph",
        enabled=False,
        description="Internal action for the legend visibility checkbox.",
    ),
    ActionSpec(
        id="ui.set_selection_text",
        label="Set Selection Text",
        category="Edit",
        enabled=False,
        description="Internal action for the selected-object text field.",
    ),
    ActionSpec(
        id="ui.set_annotation_x",
        label="Set Annotation X",
        category="Graph",
        enabled=False,
        description="Internal action for the annotation X field.",
    ),
    ActionSpec(
        id="ui.set_annotation_y",
        label="Set Annotation Y",
        category="Graph",
        enabled=False,
        description="Internal action for the annotation Y field.",
    ),
    ActionSpec(
        id="ui.set_annotation_size",
        label="Set Annotation Font Size",
        category="Graph",
        enabled=False,
        description="Internal action for the annotation size field.",
    ),
    ActionSpec(
        id="ui.set_plot_style",
        label="Set Plot Style",
        category="Graph",
        enabled=False,
        description="Internal action for the plot style selector.",
    ),
    ActionSpec(
        id="ui.set_plot_line_style",
        label="Set Plot Line Style",
        category="Graph",
        enabled=False,
        description="Internal action for the plot line style selector.",
    ),
    ActionSpec(
        id="ui.set_plot_legend",
        label="Set Plot Legend",
        category="Graph",
        enabled=False,
        description="Internal action for the plot legend field.",
    ),
    ActionSpec(
        id="ui.set_plot_color",
        label="Set Plot Colour",
        category="Graph",
        enabled=False,
        description="Internal action for the plot colour field.",
    ),
    ActionSpec(
        id="ui.set_plot_width",
        label="Set Plot Line Width",
        category="Graph",
        enabled=False,
        description="Internal action for the plot line width field.",
    ),
    ActionSpec(
        id="ui.set_plot_symbol",
        label="Set Plot Symbol",
        category="Graph",
        enabled=False,
        description="Internal action for the plot symbol selector.",
    ),
    ActionSpec(
        id="ui.set_plot_yaxis",
        label="Set Plot Y Axis",
        category="Graph",
        enabled=False,
        description="Internal action for the plot Y axis selector.",
    ),
    ActionSpec(
        id="ui.set_theme",
        label="Set Theme",
        category="View",
        enabled=False,
        description="Internal action for the application theme selector.",
    ),
    ActionSpec(
        id="ui.set_export_path",
        label="Set Export Path",
        category="Export",
        enabled=False,
        description="Internal action for the export path field.",
    ),
    ActionSpec(
        id="ui.add_plot_x",
        label="Set New Plot X Column",
        category="Data",
        enabled=False,
        description="Internal action for the new plot X column field.",
    ),
    ActionSpec(
        id="ui.add_plot_y",
        label="Set New Plot Y Column",
        category="Data",
        enabled=False,
        description="Internal action for the new plot Y column field.",
    ),
    ActionSpec(
        id="ui.analysis_tool",
        label="Select Analysis Tool",
        category="Analyze",
        enabled=False,
        description="Internal action for the analysis tool selector.",
    ),
    ActionSpec(
        id="ui.analysis_field",
        label="Update Analysis Field",
        category="Analyze",
        enabled=False,
        description="Internal action prefix for analysis form fields.",
    ),
)


DEFAULT_ALIASES: dict[str, str] = {
    # Keyboard-originated action names from the canvas interaction reducer.
    "save": "ui.save",
    "export": "ui.export",
    "open": "ui.open_project",
    "zoom_in": "ui.zoom_in",
    "zoom_out": "ui.zoom_out",
    "fit": "ui.fit",
    "new_annotation": "ui.add_annotation",
    "add_refline": "ui.add_hline",
    "command_palette": "tools.palette",
    # Qt menu action ids for parity with graphmatrix.ui.menus.
    "file.open": "ui.open_project",
    "file.save": "ui.save",
    "file.export": "ui.export",
    "export.graph": "ui.export",
    "graph.export": "ui.export",
    "graph.add_plot": "ui.add_plot",
    "graph.add_layer": "ui.add_layer",
    "graph.add_annotation": "ui.add_annotation",
    "graph.add_ref_line": "ui.add_hline",
    "graph.hover": "ui.toggle_hover",
    "graph.zoom_in": "ui.zoom_in",
    "graph.zoom_out": "ui.zoom_out",
    "graph.zoom_fit": "ui.fit",
    "edit.undo": "ui.undo",
    "edit.redo": "ui.redo",
    "edit.delete": "ui.delete",
    "edit.rename": "ui.edit_inline",
    "ui.command_palette": "tools.palette",
    "tools.command_palette": "tools.palette",
    "ui.exit": "file.exit",
    "ui.close_tab": "file.close",
    **{
        f"analyze.{tool_id}": f"analysis.run:{tool_id}"
        for tool_id, _label, _description in _ANALYSIS_TOOLS
    },
    **{
        f"analysis.{tool_id}": f"analysis.run:{tool_id}"
        for tool_id, _label, _description in _ANALYSIS_TOOLS
    },
}


def default_registry() -> ActionRegistry:
    """Return a fresh registry populated with the GPUI default actions."""
    registry = ActionRegistry(DEFAULT_ACTIONS)
    for alias, target in DEFAULT_ALIASES.items():
        registry.register_alias(alias, target)
    return registry


__all__ = [
    "DEFAULT_ACTIONS",
    "DEFAULT_ALIASES",
    "ActionRegistry",
    "ActionSpec",
    "default_registry",
]
