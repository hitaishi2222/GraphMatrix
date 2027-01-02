"""Command pattern: undo/redo, and macro recording.

Every mutation of the model goes through a Command. The stack notifies
subscribers on any change (for UI refresh) and can emit each pushed command to a
recorder (for macro generation).
"""

from __future__ import annotations

import copy
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .model import (
    Annotation,
    Column,
    Graph,
    GraphType,
    Layer,
    PlotSpec,
    PlotStyle,
    Project,
    ReferenceLine,
    Workbook,
    Worksheet,
)


class Command(ABC):
    """A reversible action against the model."""

    label: str = "Command"

    @abstractmethod
    def execute(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    @abstractmethod
    def undo(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def to_script(self) -> str | None:
        """Return an API call that reproduces this command, or None."""
        return None

    def describe(self) -> str | None:
        """Return a plain-language sentence for the provenance log, or None.

        Commands that only implement bookkeeping (adding a column, editing a cell)
        stay silent so the methods report highlights meaningful operations.
        """
        return None


@dataclass(eq=False)
class TimelineNode:
    """One state in the branching undo timeline.

    The root node (``parent is None``, ``command is None``) is the state before
    any command. A pushed command creates a child of the current node; undoing
    moves to the parent; jumping to another node walks the tree by undoing to
    the common ancestor and re-executing down to the target. Pushing while not
    at a leaf therefore creates a branch instead of discarding the old future.
    """

    id: int
    parent: TimelineNode | None = None
    command: Command | None = None
    label: str = "Start"
    created_at: float = field(default_factory=time.time)
    depth: int = 0
    children: list[TimelineNode] = field(default_factory=list)
    #: Child reached by Redo when the current node has several branches.
    last_child: TimelineNode | None = field(default=None, repr=False)

    @property
    def is_root(self) -> bool:
        return self.parent is None

    def descendant_ids(self) -> list[int]:
        """Ids of this node and every descendant (pre-order)."""
        out = [self.id]
        for child in self.children:
            out.extend(child.descendant_ids())
        return out


class CommandStack:
    """Branching undo/redo timeline with change and push notification.

    Ordinary :meth:`undo`/:meth:`redo` behave like a linear undo stack along
    the active branch. Every pushed command is kept as a node in a tree, so
    :meth:`goto` can move to any earlier point (including across branches) and
    the next :meth:`push` branches off from there without losing the old path.
    """

    def __init__(self, *, limit: int = 500) -> None:
        self._limit = max(1, int(limit))
        self._next_id = 1
        self._root = TimelineNode(0, None, None, "Start", depth=0)
        self._nodes: dict[int, TimelineNode] = {0: self._root}
        self._current = self._root
        self._listeners: list[Callable[[], None]] = []
        self._push_listeners: list[Callable[[Command], None]] = []
        self._last_change = ""

    # -- notification --------------------------------------------------------
    def subscribe(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(callback)
        return lambda: (
            self._listeners.remove(callback) if callback in self._listeners else None
        )

    def subscribe_push(self, callback: Callable[[Command], None]) -> Callable[[], None]:
        self._push_listeners.append(callback)
        return lambda: (
            self._push_listeners.remove(callback)
            if callback in self._push_listeners
            else None
        )

    def _notify(self) -> None:
        for callback in list(self._listeners):
            callback()

    # -- timeline access -----------------------------------------------------
    @property
    def root(self) -> TimelineNode:
        """The initial (empty-history) node."""
        return self._root

    @property
    def current(self) -> TimelineNode:
        """The node representing the project's present state."""
        return self._current

    @property
    def current_id(self) -> int:
        return self._current.id

    @property
    def timeline(self) -> list[TimelineNode]:
        """Every node, oldest first (creation order)."""
        return sorted(self._nodes.values(), key=lambda node: node.id)

    def node(self, node_id: int) -> TimelineNode:
        try:
            return self._nodes[int(node_id)]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"no timeline node {node_id!r}") from exc

    def active_path(self) -> list[TimelineNode]:
        """Nodes from the root to the current node (inclusive)."""
        path: list[TimelineNode] = []
        node: TimelineNode | None = self._current
        while node is not None:
            path.append(node)
            node = node.parent
        path.reverse()
        return path

    def path_to(self, node_id: int) -> list[TimelineNode]:
        """Nodes from the root to ``node_id`` (inclusive)."""
        target = self.node(node_id)
        path: list[TimelineNode] = []
        node: TimelineNode | None = target
        while node is not None:
            path.append(node)
            node = node.parent
        path.reverse()
        return path

    def is_active(self, node_id: int) -> bool:
        """True when ``node_id`` lies on the current root→current path."""
        node = self.node(node_id)
        while node is not None:
            if node is self._current:
                return True
            node = node.parent
        return False

    def timeline_dict(self) -> dict[str, Any]:
        """A JSON-friendly snapshot of the tree (for UI/transport/tests)."""
        active = {node.id for node in self.active_path()}
        return {
            "root": self._root.id,
            "current": self._current.id,
            "last_change": self._last_change,
            "nodes": [
                {
                    "id": node.id,
                    "parent": node.parent.id if node.parent is not None else None,
                    "label": node.label,
                    "depth": node.depth,
                    "children": [child.id for child in node.children],
                    "created_at": node.created_at,
                    "current": node is self._current,
                    "active": node.id in active,
                }
                for node in self.timeline
            ],
        }

    # -- mutation ------------------------------------------------------------
    def push(self, command: Command, *, execute: bool = True) -> Command:
        if execute:
            command.execute()
        parent = self._current
        node = TimelineNode(
            self._next_id,
            parent=parent,
            command=command,
            label=command.label or "Edit",
            depth=parent.depth + 1,
        )
        self._next_id += 1
        parent.children.append(node)
        parent.last_child = node
        self._nodes[node.id] = node
        self._current = node
        self._trim_to_limit()
        self._last_change = "push"
        for callback in list(self._push_listeners):
            callback(command)
        self._notify()
        return command

    def _redo_target(self) -> TimelineNode | None:
        node = self._current
        if not node.children:
            return None
        if node.last_child is not None and node.last_child in node.children:
            return node.last_child
        return node.children[-1]

    def undo(self) -> Command | None:
        node = self._current
        if node.parent is None or node.command is None:
            return None
        command = node.command
        command.undo()
        parent = node.parent
        parent.last_child = node
        self._current = parent
        self._last_change = "undo"
        self._notify()
        return command

    def redo(self) -> Command | None:
        target = self._redo_target()
        if target is None or target.command is None:
            return None
        target.command.execute()
        self._current.last_child = target
        self._current = target
        self._last_change = "redo"
        self._notify()
        return target.command

    def goto(self, node_id: int) -> TimelineNode:
        """Move the project to any timeline node, across branches if needed.

        Commands are undone back to the lowest common ancestor of the current
        and target nodes, then re-executed down the target branch. The old path
        remains in the tree; a subsequent :meth:`push` creates a new branch at
        the target node.
        """
        target = self.node(node_id)
        if target is self._current:
            return target
        current_path = self.active_path()
        target_path = self.path_to(target.id)
        common = 0
        while (
            common < len(current_path)
            and common < len(target_path)
            and current_path[common] is target_path[common]
        ):
            common += 1
        lca_index = max(0, common - 1)  # index of the shared ancestor
        # Undo the current branch back to the shared ancestor.
        for node in reversed(current_path[lca_index + 1 :]):
            if node.command is not None:
                node.command.undo()
            if node.parent is not None:
                node.parent.last_child = node
        # Re-execute the target branch down from the shared ancestor.
        for node in target_path[lca_index + 1 :]:
            if node.command is not None:
                node.command.execute()
            if node.parent is not None:
                node.parent.last_child = node
        self._current = target
        self._last_change = "jump"
        self._notify()
        return target

    #: Friendly alias: “check out” a point in the timeline.
    checkout = goto

    def clear(self) -> None:
        self._next_id = 1
        self._root = TimelineNode(0, None, None, "Start", depth=0)
        self._nodes = {0: self._root}
        self._current = self._root
        self._last_change = "clear"
        self._notify()

    # -- limit ---------------------------------------------------------------
    def _trim_to_limit(self) -> None:
        """Bound the tree size while keeping the active path intact.

        Old leaf branches are dropped first (oldest created). If the active
        path alone exceeds the limit, the root is rebased onto its sole child,
        matching the linear stack's old “drop the oldest step” behaviour.
        """
        while len(self._nodes) - 1 > self._limit:
            leaves = [
                node
                for node in self._nodes.values()
                if node is not self._root
                and node is not self._current
                and not node.children
            ]
            if not leaves:
                break
            victim = min(leaves, key=lambda node: node.id)
            parent = victim.parent
            if parent is not None and victim in parent.children:
                parent.children.remove(victim)
                if parent.last_child is victim:
                    parent.last_child = parent.children[-1] if parent.children else None
            del self._nodes[victim.id]
        while len(self._nodes) - 1 > self._limit:
            if self._root is self._current or len(self._root.children) != 1:
                break
            new_root = self._root.children[0]
            old_root = self._root
            new_root.parent = None
            self._root = new_root
            self._update_depth(new_root, 0)
            self._nodes.pop(old_root.id, None)

    def _update_depth(self, node: TimelineNode, depth: int) -> None:
        node.depth = depth
        for child in node.children:
            self._update_depth(child, depth + 1)

    # -- state ---------------------------------------------------------------
    @property
    def last_change(self) -> str:
        """One of push/undo/redo/jump/clear (the last stack operation)."""
        return self._last_change

    @property
    def can_undo(self) -> bool:
        return self._current.parent is not None

    @property
    def last_command(self) -> Command | None:
        """The command most recently applied on the active path."""
        return self._current.command if not self._current.is_root else None

    @property
    def can_redo(self) -> bool:
        return self._redo_target() is not None

    @property
    def undo_label(self) -> str:
        if self._current.is_root or self._current.command is None:
            return ""
        return self._current.command.label

    @property
    def redo_label(self) -> str:
        target = self._redo_target()
        if target is None or target.command is None:
            return ""
        return target.command.label


def _script_array(values: np.ndarray) -> str:
    return repr(np.asarray(values).tolist())


def _cell_formula_columns(sheet: Worksheet) -> set[str]:
    names: set[str] = set()
    for ref in getattr(sheet, "cell_formulas", {}):
        try:
            _row, col_idx = sheet._parse_a1(ref)
        except Exception:  # noqa: BLE001 - ignore malformed historical refs
            col_idx = -1
        if 0 <= col_idx < len(sheet.columns):
            names.add(sheet.columns[col_idx].name)
    return names


def _capture_formula_state(
    sheet: Worksheet, extra_columns: Sequence[Column] = ()
) -> dict[str, Any]:
    """Snapshot formula-relevant columns and worksheet error state for undo."""
    tracked: list[Column] = []
    seen: set[int] = set()
    cell_cols = _cell_formula_columns(sheet)
    for column in sheet.columns:
        if column.formula or column.name in cell_cols:
            tracked.append(column)
            seen.add(id(column))
    for column in extra_columns:
        if id(column) not in seen:
            tracked.append(column)
            seen.add(id(column))
    return {
        "columns": [
            (
                column,
                column.data.copy(),
                None if column.mask is None else column.mask.copy(),
                column.formula,
                int(column.formula_anchor_row),
                bool(column.formula_auto),
                column.missing_policy,
                column.formula_last_valid,
            )
            for column in tracked
        ],
        "errors": dict(sheet.formula_errors),
        "cycles": {k: list(v) for k, v in sheet.formula_cycles.items()},
        "ms": float(sheet.formula_ms),
        "cell_formulas": dict(sheet.cell_formulas),
    }


def _restore_formula_state(sheet: Worksheet, state: dict[str, Any] | None) -> None:
    if not state:
        return
    for column, data, mask, formula, anchor, auto, policy, last_valid in state.get(
        "columns", []
    ):
        column._data = data.copy()
        column._mask = None if mask is None else mask.copy()
        column.formula = formula
        column.formula_anchor_row = anchor
        column.formula_auto = auto
        column.missing_policy = policy
        column.formula_last_valid = last_valid
    sheet.formula_errors = dict(state.get("errors", {}))
    sheet.formula_cycles = {k: list(v) for k, v in state.get("cycles", {}).items()}
    sheet.formula_ms = float(state.get("ms", 0.0))
    if "cell_formulas" in state:
        sheet.cell_formulas = dict(state["cell_formulas"])


# ---------------------------------------------------------------------------
# Structure commands
# ---------------------------------------------------------------------------


class AddWorkbookCommand(Command):
    label = "Add Workbook"

    def __init__(self, project: Project, workbook: Workbook) -> None:
        self._project, self._workbook = project, workbook

    def execute(self) -> None:
        self._project.add_workbook(self._workbook)

    def undo(self) -> None:
        self._project.remove_workbook(self._workbook)

    def to_script(self) -> str:
        name = self._workbook.name
        lines = [f"api.add_workbook({name!r})"]
        for sheet in self._workbook.sheets:
            lines.append(f"api.add_worksheet({name!r}, {sheet.name!r})")
            for column in sheet.columns:
                lines.append(_column_script(f"{name}/{sheet.name}", sheet.name, column))
        return "\n".join(lines)


class RemoveWorkbookCommand(Command):
    label = "Remove Workbook"

    def __init__(self, project: Project, workbook: Workbook) -> None:
        self._project, self._workbook = project, workbook
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._project.remove_workbook(self._workbook)

    def undo(self) -> None:
        self._project.add_workbook(self._workbook, index=self._index)


class AddWorksheetCommand(Command):
    label = "Add Worksheet"

    def __init__(self, workbook: Workbook, sheet: Worksheet) -> None:
        self._workbook, self._sheet = workbook, sheet

    def execute(self) -> None:
        self._workbook.add_sheet(self._sheet)

    def undo(self) -> None:
        self._workbook.remove_sheet(self._sheet)

    def to_script(self) -> str:
        return f"api.add_worksheet({self._workbook.name!r}, {self._sheet.name!r})"


class RemoveWorksheetCommand(Command):
    label = "Remove Worksheet"

    def __init__(self, workbook: Workbook, sheet: Worksheet) -> None:
        self._workbook, self._sheet = workbook, sheet
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._workbook.remove_sheet(self._sheet)

    def undo(self) -> None:
        self._workbook.add_sheet(self._sheet, index=self._index)


class AddColumnCommand(Command):
    label = "Add Column"

    def __init__(
        self,
        sheet: Worksheet,
        column: Column,
        *,
        index: int | None = None,
        source: str | None = None,
    ) -> None:
        self._sheet, self._column, self._index = sheet, column, index
        self._source = source or sheet.name

    def execute(self) -> None:
        sheet = self._sheet
        self._formula_state = _capture_formula_state(sheet)
        sheet.insert_column(self._column, index=self._index)
        if self._column.formula:
            from .model.formula import FormulaError, evaluate_timed

            try:
                values, _ms = evaluate_timed(
                    sheet,
                    self._column.formula,
                    sheet.num_rows,
                    anchor_row=int(self._column.formula_anchor_row or 1),
                    missing_policy=self._column.missing_policy,
                )
            except FormulaError as exc:
                sheet.formula_errors[self._column.name] = str(exc)
            else:
                self._column.data = values
                self._column.formula_last_valid = self._column.formula
            sheet.recalculate_formulas()
        else:
            sheet.recalculate_formulas()

    def undo(self) -> None:
        self._sheet.remove_column(self._column)
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))

    def to_script(self) -> str:
        return _column_script(self._source, self._sheet.name, self._column)


class RemoveColumnCommand(Command):
    label = "Remove Column"

    def __init__(self, sheet: Worksheet, column: Column) -> None:
        self._sheet, self._column = sheet, column
        self._index: int | None = None

    def execute(self) -> None:
        self._formula_state = _capture_formula_state(
            self._sheet, extra_columns=[self._column]
        )
        self._index = self._sheet.remove_column(self._column)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        self._sheet.insert_column(self._column, index=self._index)
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))


class SetCellsCommand(Command):
    """Set a rectangular block of cells in one undoable step (used by paste).

    The whole sheet is snapshotted before applying so that row and column
    growth caused by writing past the current grid is undone exactly.
    """

    label = "Edit Cells"

    def __init__(
        self,
        sheet: Worksheet,
        row: int,
        column: int,
        values: Sequence[Sequence[Any]],
        column_names: Sequence[str] | None = None,
    ) -> None:
        self._sheet, self._row, self._column = sheet, row, column
        self._values = [list(r) for r in values]
        self._column_names = [str(name) for name in (column_names or [])]
        self._saved: list[Column] = []
        self._formula_status: dict[str, Any] = {}

    @staticmethod
    def _numeric_cell(value: Any) -> bool:
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float, np.number)):
            return True
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return True
            try:
                float(text)
            except ValueError:
                return False
            return True
        return False

    def execute(self) -> None:
        self._saved = [copy.deepcopy(c) for c in self._sheet.columns]
        self._formula_status = {
            "errors": dict(self._sheet.formula_errors),
            "cycles": {k: list(v) for k, v in self._sheet.formula_cycles.items()},
            "ms": float(self._sheet.formula_ms),
            "cell_formulas": dict(self._sheet.cell_formulas),
        }
        width = max((len(r) for r in self._values), default=0)
        needed = self._column + width
        while self._sheet.num_columns < needed:
            index = self._sheet.num_columns
            offset = index - self._column
            if 0 <= offset < len(self._column_names):
                name = self._column_names[offset]
            else:
                name = f"Y{index}"
            column_values = [
                (row[offset] if offset < len(row) else "") for row in self._values
            ]
            if all(self._numeric_cell(v) for v in column_values):
                data = np.full(self._sheet.num_rows, np.nan, dtype=float)
            else:
                data = np.full(self._sheet.num_rows, "", dtype=object)
            self._sheet.add_column(name, "Y", data.tolist())
        for dr, row_values in enumerate(self._values):
            for dc, raw in enumerate(row_values):
                col_index = self._column + dc
                if col_index >= self._sheet.num_columns:
                    break
                column = self._sheet.columns[col_index]
                value = raw
                if isinstance(value, str) and column.dtype.kind in "fiub":
                    text = value.strip()
                    if not text:
                        value = np.nan
                    else:
                        try:
                            value = float(text)
                        except ValueError:
                            column._data = column._data.astype(object)
                self._sheet.set_value(self._row + dr, col_index, value)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        self._sheet.columns = self._saved
        self._sheet.formula_errors = dict(self._formula_status.get("errors", {}))
        self._sheet.formula_cycles = {
            k: list(v) for k, v in self._formula_status.get("cycles", {}).items()
        }
        self._sheet.formula_ms = float(self._formula_status.get("ms", 0.0))
        if "cell_formulas" in self._formula_status:
            self._sheet.cell_formulas = dict(self._formula_status["cell_formulas"])


class ReorderColumnsCommand(Command):
    label = "Reorder Columns"

    def __init__(self, sheet: Worksheet, order: Sequence[Column]) -> None:
        self._sheet = sheet
        self._new = list(order)
        self._old: list[Column] = []

    def execute(self) -> None:
        self._old = list(self._sheet.columns)
        self._formula_state = _capture_formula_state(self._sheet)
        self._sheet.columns = list(self._new)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        self._sheet.columns = list(self._old)
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))


class SetCellValueCommand(Command):
    label = "Edit Cell"

    def __init__(
        self, sheet: Worksheet, row: int, column_index: int, value: Any
    ) -> None:
        self._sheet, self._row, self._column_index, self._value = (
            sheet,
            row,
            column_index,
            value,
        )
        self._old: Any = None
        self._old_len = 0

    @property
    def sheet(self) -> Worksheet:
        return self._sheet

    @property
    def row(self) -> int:
        return self._row

    @property
    def column_index(self) -> int:
        return self._column_index

    def execute(self) -> None:
        column = self._sheet.columns[self._column_index]
        self._formula_state = _capture_formula_state(
            self._sheet, extra_columns=[column]
        )
        self._old_len = len(column)
        self._old = column.get(self._row) if self._row < self._old_len else None
        self._sheet.set_value(self._row, self._column_index, self._value)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        column = self._sheet.columns[self._column_index]
        if self._row < self._old_len:
            column.set(self._row, self._old)
        else:
            # This edit grew the sheet; remove exactly the rows it added.
            self._sheet.delete_rows(self._old_len, (self._row + 1) - self._old_len)
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))


class SetColumnInfoCommand(Command):
    label = "Edit Column"

    def __init__(self, sheet: Worksheet, column: Column, **fields: Any) -> None:
        self._sheet, self._column, self._fields = sheet, column, fields
        self._old: dict[str, Any] = {}

    def execute(self) -> None:
        self._formula_state = _capture_formula_state(
            self._sheet, extra_columns=[self._column]
        )
        for key, value in self._fields.items():
            self._old[key] = getattr(self._column, key)
            setattr(self._column, key, value)
        if any(
            key in self._fields
            for key in (
                "formula",
                "formula_auto",
                "missing_policy",
                "formula_anchor_row",
                "data",
            )
        ):
            self._sheet.recalculate_formulas()

    def undo(self) -> None:
        for key, value in self._old.items():
            setattr(self._column, key, value)
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))


class SetAttributesCommand(Command):
    """Generic attribute setter for any model object (specs, layers, names)."""

    def __init__(self, target: Any, label: str = "Edit", **fields: Any) -> None:
        self._target, self._fields = target, fields
        self.label = label
        self._old: dict[str, Any] = {}

    def execute(self) -> None:
        for key, value in self._fields.items():
            self._old[key] = getattr(self._target, key)
            setattr(self._target, key, value)

    def undo(self) -> None:
        for key, value in self._old.items():
            setattr(self._target, key, value)


class SetReferenceLineFieldsCommand(Command):
    """Edit a reference line's position/orientation/label/style in one step.

    ``SetAttributesCommand`` cannot carry a model attribute also named
    ``label`` (it collides with the command-label argument), so reference-line
    edits use this dedicated command.
    """

    label = "Edit Reference Line"

    def __init__(
        self,
        line: ReferenceLine,
        *,
        position: float | None = None,
        orientation: str | None = None,
        label: str | None = None,
        color: str | None = None,
        width: float | None = None,
        line_style: str | None = None,
    ) -> None:
        self._line = line
        self._new = {
            key: value
            for key, value in (
                ("position", position),
                ("orientation", orientation),
                ("label", label),
                ("color", color),
                ("width", width),
                ("line_style", line_style),
            )
            if value is not None
        }
        self._old: dict[str, Any] = {}

    def execute(self) -> None:
        for key, value in self._new.items():
            self._old[key] = getattr(self._line, key)
            setattr(self._line, key, value)

    def undo(self) -> None:
        for key, value in self._old.items():
            setattr(self._line, key, value)


class ApplyJournalPresetCommand(Command):
    """Apply a journal preset and restyle every plot in one undoable step."""

    def __init__(self, graph: Graph, name: str) -> None:
        self._graph = graph
        self._name = name
        self.label = f"Apply Journal Preset: {name or 'Default'}"
        self._old_preset = ""
        self._old_plots: list[tuple[PlotSpec, float, float]] = []

    def execute(self) -> None:
        from .journals import apply_journal_preset

        self._old_preset = self._graph.journal_preset
        self._old_layout = copy.deepcopy(getattr(self._graph, "layout", {}))
        self._old_plots = [
            (spec, float(spec.line_width), float(spec.symbol_size))
            for layer in self._graph.layers
            for spec in layer.plots
        ]
        apply_journal_preset(self._graph, self._name)

    def undo(self) -> None:
        self._graph.journal_preset = self._old_preset
        self._graph.layout = copy.deepcopy(getattr(self, "_old_layout", {}))
        for spec, line_width, symbol_size in self._old_plots:
            spec.line_width = line_width
            spec.symbol_size = symbol_size

    def to_script(self) -> str | None:
        return (
            f"api.set_property({self._graph.name!r}, 'journal_preset', {self._name!r})"
        )


class SetColumnDataCommand(Command):
    label = "Set Column Data"

    def __init__(
        self,
        column: Column,
        data: Sequence[Any],
        label: str | None = None,
        *,
        sheet: Worksheet | None = None,
    ) -> None:
        self._column = column
        self._new = np.asarray(data)
        self._old = column.data.copy()
        self._sheet = sheet
        if label:
            self.label = label

    def execute(self) -> None:
        self._formula_state = (
            _capture_formula_state(self._sheet, extra_columns=[self._column])
            if self._sheet is not None
            else None
        )
        self._column.data = self._new
        if self._sheet is not None:
            self._sheet.recalculate_formulas()

    def undo(self) -> None:
        self._column.data = self._old
        if self._sheet is not None:
            _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))

    def describe(self) -> str | None:
        return f"Set values of column '{self._column.name}'"


class SetColumnFormulaCommand(Command):
    """Assign a column formula and auto-recalculate dependents in one step."""

    label = "Set Formula"

    def __init__(
        self,
        sheet: Worksheet,
        column: Column,
        expression: str,
        *,
        anchor_row: int | None = None,
        auto_recalculate: bool | None = None,
        missing_policy: str | None = None,
    ) -> None:
        self._sheet = sheet
        self._column = column
        self._expression = expression
        self._anchor_row = anchor_row
        self._auto = auto_recalculate
        self._missing_policy = missing_policy
        self._state: dict[str, Any] | None = None
        self.result: dict[str, Any] = {}

    def execute(self) -> None:
        self._state = _capture_formula_state(self._sheet, extra_columns=[self._column])
        self.result = self._sheet.set_column_formula(
            self._column,
            self._expression,
            anchor_row=self._anchor_row,
            auto_recalculate=self._auto,
            missing_policy=self._missing_policy,
        )

    def undo(self) -> None:
        _restore_formula_state(self._sheet, self._state)

    def describe(self) -> str | None:
        return f"Set formula on column '{self._column.name}'"

    def to_script(self) -> str | None:
        return (
            f"api.set_column_formula({self._sheet.name!r}, "
            f"{self._column.name!r}, {self._expression!r})"
        )


class SetFormulaOptionsCommand(Command):
    """Toggle auto-recalculation / missing-data policy for one column."""

    label = "Formula Options"

    def __init__(
        self,
        sheet: Worksheet,
        column: Column,
        *,
        auto_recalculate: bool | None = None,
        missing_policy: str | None = None,
    ) -> None:
        self._sheet = sheet
        self._column = column
        self._auto = auto_recalculate
        self._missing_policy = missing_policy
        self._state: dict[str, Any] | None = None
        self._old: dict[str, Any] = {}

    def execute(self) -> None:
        self._state = _capture_formula_state(self._sheet, extra_columns=[self._column])
        self._old = {
            "formula_auto": self._column.formula_auto,
            "missing_policy": self._column.missing_policy,
        }
        if self._auto is not None:
            self._column.formula_auto = bool(self._auto)
        if self._missing_policy is not None:
            self._column.missing_policy = (
                "zero" if str(self._missing_policy).lower() == "zero" else "propagate"
            )
        if self._column.formula and (
            self._column.formula_auto or self._missing_policy is not None
        ):
            self._sheet.recalculate_formulas()

    def undo(self) -> None:
        for key, value in self._old.items():
            setattr(self._column, key, value)
        _restore_formula_state(self._sheet, self._state)


class RenameCommand(Command):
    label = "Rename"

    def __init__(self, target: Any, new_name: str) -> None:
        self._target, self._new = target, new_name
        self._old = getattr(target, "name", None)

    def execute(self) -> None:
        self._target.name = self._new

    def undo(self) -> None:
        self._target.name = self._old


class RenameColumnCommand(Command):
    """Rename a worksheet column and repoint every graph that used it."""

    label = "Rename Column"

    def __init__(self, project: Project, sheet: Worksheet, column: Column, new: str):
        self._project = project
        self._sheet = sheet
        self._column = column
        self._old = column.name
        self._new = new

    def execute(self) -> None:
        from .model.formula import rewrite_formula_references

        self._formula_state = _capture_formula_state(
            self._sheet, extra_columns=[self._column]
        )
        for column in self._sheet.columns:
            if column.formula:
                column.formula = rewrite_formula_references(
                    column.formula, self._old, self._new
                )
        for ref, expression in list(self._sheet.cell_formulas.items()):
            self._sheet.cell_formulas[ref] = rewrite_formula_references(
                expression, self._old, self._new
            )
        self._column.name = self._new
        self._project.remap_column(self._sheet, self._old, self._new)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        self._project.remap_column(self._sheet, self._new, self._old)
        self._column.name = self._old
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))

    def describe(self) -> str | None:
        return f"Renamed column '{self._old}' to '{self._new}'"


class RenameWorkbookCommand(Command):
    """Rename a workbook and repoint every graph that sourced from it."""

    label = "Rename Workbook"

    def __init__(self, project: Project, workbook: Workbook, new_name: str) -> None:
        self._project = project
        self._workbook = workbook
        self._old = workbook.name
        self._new = new_name

    def execute(self) -> None:
        self._workbook.name = self._new
        self._project.remap_sources(self._old, self._new)

    def undo(self) -> None:
        self._project.remap_sources(self._new, self._old)
        self._workbook.name = self._old

    def describe(self) -> str | None:
        return f"Renamed workbook '{self._old}' to '{self._new}'"


class RenameWorksheetCommand(Command):
    """Rename a worksheet and repoint every graph that sourced from it."""

    label = "Rename Worksheet"

    def __init__(
        self, project: Project, workbook: Workbook, sheet: Worksheet, new_name: str
    ) -> None:
        self._project = project
        self._workbook = workbook
        self._sheet = sheet
        self._old = sheet.name
        self._new = new_name
        self._old_source = f"{workbook.name}/{self._old}"
        self._new_source = f"{workbook.name}/{self._new}"

    def execute(self) -> None:
        self._sheet.name = self._new
        self._project.remap_sources(self._old_source, self._new_source)

    def undo(self) -> None:
        self._project.remap_sources(self._new_source, self._old_source)
        self._sheet.name = self._old

    def describe(self) -> str | None:
        return f"Renamed worksheet '{self._old}' to '{self._new}'"


class InsertRowsCommand(Command):
    label = "Insert Rows"

    def __init__(self, sheet: Worksheet, index: int, count: int = 1) -> None:
        self._sheet, self._index, self._count = sheet, index, count

    def execute(self) -> None:
        self._row_ids = list(self._sheet.row_ids)
        self._formula_state = _capture_formula_state(self._sheet)
        self._sheet.insert_rows(self._index, self._count)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        self._sheet.delete_rows(self._index, self._count)
        self._sheet.row_ids = list(getattr(self, "_row_ids", []))
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))


class DeleteRowsCommand(Command):
    label = "Delete Rows"

    def __init__(self, sheet: Worksheet, index: int, count: int = 1) -> None:
        self._sheet, self._index, self._count = sheet, index, count
        self._cache: list[np.ndarray] = []
        self._masks: list[np.ndarray | None] = []

    def execute(self) -> None:
        self._row_ids = list(self._sheet.row_ids)
        self._formula_state = _capture_formula_state(self._sheet)
        self._cache = [
            c.data[self._index : self._index + self._count].copy()
            for c in self._sheet.columns
        ]
        self._masks = [
            (
                None
                if c.mask is None
                else c.mask[self._index : self._index + self._count].copy()
            )
            for c in self._sheet.columns
        ]
        self._sheet.delete_rows(self._index, self._count)
        self._sheet.recalculate_formulas()

    def undo(self) -> None:
        for column, saved, mask in zip(
            self._sheet.columns, self._cache, self._masks, strict=False
        ):
            head, tail = column.data[: self._index], column.data[self._index :]
            column._data = np.concatenate([head, saved, tail])
            if column.mask is not None and mask is not None:
                head_m = column.mask[: self._index]
                tail_m = column.mask[self._index :]
                column._mask = np.concatenate([head_m, mask, tail_m])
        self._sheet.row_ids = list(getattr(self, "_row_ids", []))
        _restore_formula_state(self._sheet, getattr(self, "_formula_state", None))


# ---------------------------------------------------------------------------
# Graph commands
# ---------------------------------------------------------------------------


class AddGraphCommand(Command):
    label = "Add Graph"

    def __init__(self, project: Project, graph: Graph) -> None:
        self._project, self._graph = project, graph

    def execute(self) -> None:
        self._project.add_graph(self._graph)

    def undo(self) -> None:
        self._project.remove_graph(self._graph)

    def to_script(self) -> str:
        return f"api.add_graph({self._graph.name!r})"


class RemoveGraphCommand(Command):
    label = "Remove Graph"

    def __init__(self, project: Project, graph: Graph) -> None:
        self._project, self._graph = project, graph
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._project.remove_graph(self._graph)

    def undo(self) -> None:
        self._project.add_graph(self._graph, index=self._index)


class AddLayerCommand(Command):
    label = "Add Layer"

    def __init__(self, graph: Graph, layer: Layer) -> None:
        self._graph, self._layer = graph, layer
        self._old_rows: int | None = None
        self._old_cols: int | None = None
        self._old_grid: tuple[Any, Any, int, int] | None = None

    def execute(self) -> None:
        graph = self._graph
        layer = self._layer
        self._old_rows = int(graph.layout_rows)
        self._old_cols = int(graph.layout_cols)
        self._old_grid = (
            layer.grid_row,
            layer.grid_col,
            int(layer.grid_row_span or 1),
            int(layer.grid_col_span or 1),
        )
        graph.layers.append(layer)
        if str(graph.graph_type) == "grid":
            try:
                from .grid import resolve_grid

                rows, _cols, placements = resolve_grid(graph, strict=False)
                if rows != graph.layout_rows:
                    graph.layout_rows = rows
                graph.sync_layout()
                if layer.grid_row is None and placements:
                    placement = placements[-1]
                    layer.grid_row = placement.row
                    layer.grid_col = placement.col
                    layer.grid_row_span = placement.row_span
                    layer.grid_col_span = placement.col_span
            except Exception:  # noqa: BLE001, S110 - keep historical lenient add
                pass

    def undo(self) -> None:
        layer = self._layer
        if layer in self._graph.layers:
            self._graph.layers.remove(layer)
        if self._old_rows is not None:
            self._graph.layout_rows = self._old_rows
        if self._old_cols is not None:
            self._graph.layout_cols = self._old_cols
        if self._old_grid is not None:
            layer.grid_row, layer.grid_col, layer.grid_row_span, layer.grid_col_span = (
                self._old_grid
            )


class MoveLayerCommand(Command):
    label = "Move Layer"

    def __init__(self, graph: Graph, from_index: int, to_index: int) -> None:
        self._graph = graph
        self._from = from_index
        self._to = to_index

    def execute(self) -> None:
        layer = self._graph.layers.pop(self._from)
        self._graph.layers.insert(self._to, layer)

    def undo(self) -> None:
        layer = self._graph.layers.pop(self._to)
        self._graph.layers.insert(self._from, layer)


class RemoveLayerCommand(Command):
    label = "Remove Layer"

    def __init__(self, graph: Graph, layer: Layer) -> None:
        self._graph, self._layer = graph, layer
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._graph.remove_layer(self._layer)

    def undo(self) -> None:
        index = self._index if self._index is not None else len(self._graph.layers)
        self._graph.layers.insert(index, self._layer)


class SetGraphTypeCommand(Command):
    """Switch a graph's layout template (simple/stack/stack-line/2Y/x-twin/grid).

    Only the graph type and its derived panel grid change; layers and plots are
    left intact, so switching back and forth never loses data.

    A stacked-line figure is read as a set of shapes, so its layers are drawn
    normalized (0..1) when the template is chosen; the previous modes are
    restored when the command is undone.
    """

    label = "Graph Type"

    def __init__(self, graph: Graph, graph_type: str) -> None:
        self._graph = graph
        self._new = graph_type
        self._old: str | None = None
        self._old_rows: int | None = None
        self._old_cols: int | None = None
        self._old_modes: list[str] = []
        self._added: list[Layer] = []

    def execute(self) -> None:
        self._old = self._graph.graph_type
        self._old_rows = self._graph.layout_rows
        self._old_cols = self._graph.layout_cols
        self._added = []
        self._graph.graph_type = self._new
        # A template that only ever has one panel looks identical to Simple.
        # Give a 1x1 Grid a 2x2 default and Stack/X-Twin/Stacked-line a second panel,
        # exactly as creating a graph of that type does.
        if self._new == GraphType.GRID.value:
            if self._graph.layout_rows == 1 and self._graph.layout_cols == 1:
                self._graph.layout_rows = 2
                self._graph.layout_cols = 2
        elif (
            self._new
            in (
                GraphType.STACK.value,
                GraphType.X_TWIN.value,
                GraphType.STACK_LINE.value,
            )
            and len(self._graph.layers) == 1
            and self._graph.layers[0].plots
        ):
            extra = Layer("Layer 2")
            extra.plots = [copy.deepcopy(spec) for spec in self._graph.layers[0].plots]
            self._graph.layers.append(extra)
            self._added.append(extra)
        self._graph.sync_layout()
        if self._new == GraphType.STACK_LINE.value:
            self._old_modes = [
                getattr(layer, "y_mode", "absolute") for layer in self._graph.layers
            ]
            for layer in self._graph.layers:
                layer.y_mode = "normalized"

    def undo(self) -> None:
        for layer in self._added:
            self._graph.remove_layer(layer)
        self._added = []
        self._graph.graph_type = self._old if self._old is not None else "simple"
        if self._old_rows is not None:
            self._graph.layout_rows = self._old_rows
        if self._old_cols is not None:
            self._graph.layout_cols = self._old_cols
        if self._old_modes:
            for layer, mode in zip(self._graph.layers, self._old_modes, strict=False):
                layer.y_mode = mode

    def describe(self) -> str | None:
        return f"Set '{self._graph.name}' to a {self._new} graph"


class AddPlotCommand(Command):
    label = "Add Plot"

    def __init__(self, graph: Graph, layer: Layer, spec: PlotSpec) -> None:
        self._graph, self._layer, self._spec = graph, layer, spec

    def execute(self) -> None:
        self._layer.add_plot(self._spec)

    def undo(self) -> None:
        self._layer.remove_plot(self._spec)

    def to_script(self) -> str:
        s = self._spec
        return (
            f"api.add_plot({self._graph.name!r}, {s.source!r}, {s.x!r}, {s.y!r}, "
            f"style={PlotStyle(s.style).value!r}, legend={s.legend!r})"
        )

    def describe(self) -> str | None:
        s = self._spec
        return (
            f"Plotted '{s.y}' versus '{s.x}' from '{s.source}' on '{self._graph.name}'"
        )


class RemovePlotCommand(Command):
    label = "Remove Plot"

    def __init__(self, graph: Graph, layer: Layer, spec: PlotSpec) -> None:
        self._graph, self._layer, self._spec = graph, layer, spec
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._layer.remove_plot(self._spec)

    def undo(self) -> None:
        self._layer.plots.insert(
            self._index if self._index is not None else len(self._layer.plots),
            self._spec,
        )


class AddInsetCommand(Command):
    label = "Add Inset"

    def __init__(self, graph: Graph, inset: Any) -> None:
        self._graph, self._inset = graph, inset

    def execute(self) -> None:
        self._graph.insets.append(self._inset)

    def undo(self) -> None:
        if self._inset in self._graph.insets:
            self._graph.insets.remove(self._inset)

    def describe(self) -> str | None:
        name = getattr(self._inset, "name", "") or getattr(self._inset, "id", "")
        return f"Added inset '{name}' to '{self._graph.name}'"


class RemoveInsetCommand(Command):
    label = "Remove Inset"

    def __init__(self, graph: Graph, inset: Any) -> None:
        self._graph, self._inset = graph, inset
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._graph.insets.index(self._inset)
        del self._graph.insets[self._index]

    def undo(self) -> None:
        self._graph.insets.insert(self._index or 0, self._inset)


class AddAnnotationCommand(Command):
    label = "Add Annotation"

    def __init__(self, graph: Graph, annotation: Annotation) -> None:
        self._graph, self._annotation = graph, annotation

    def execute(self) -> None:
        self._graph.annotations.append(self._annotation)

    def undo(self) -> None:
        self._graph.annotations.remove(self._annotation)

    def describe(self) -> str | None:
        return f"Annotated '{self._graph.name}': {self._annotation.text!r}"


class RemoveAnnotationCommand(Command):
    label = "Remove Annotation"

    def __init__(self, graph: Graph, annotation: Annotation) -> None:
        self._graph, self._annotation = graph, annotation
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._graph.annotations.index(self._annotation)
        del self._graph.annotations[self._index]

    def undo(self) -> None:
        self._graph.annotations.insert(self._index or 0, self._annotation)


class AddReferenceLineCommand(Command):
    label = "Add Reference Line"

    def __init__(self, layer: Layer, line: ReferenceLine) -> None:
        self._layer, self._line = layer, line

    def execute(self) -> None:
        self._layer.add_ref_line(self._line)

    def undo(self) -> None:
        self._layer.remove_ref_line(self._line)

    def describe(self) -> str | None:
        orientation = "vertical" if self._line.orientation == "v" else "horizontal"
        return f"Added {orientation} reference line at {self._line.position:g}"


class RemoveReferenceLineCommand(Command):
    label = "Remove Reference Line"

    def __init__(self, layer: Layer, line: ReferenceLine) -> None:
        self._layer, self._line = layer, line
        self._index: int | None = None

    def execute(self) -> None:
        self._index = self._layer.remove_ref_line(self._line)

    def undo(self) -> None:
        self._layer.ref_lines.insert(
            self._index if self._index is not None else len(self._layer.ref_lines),
            self._line,
        )


class MacroCommand(Command):
    """Groups several commands into a single undoable step."""

    def __init__(self, commands: Iterable[Command], label: str = "Macro") -> None:
        self._commands = list(commands)
        self.label = label

    def execute(self) -> None:
        for command in self._commands:
            command.execute()

    def undo(self) -> None:
        for command in reversed(self._commands):
            command.undo()

    def to_script(self) -> str | None:
        parts = [c.to_script() for c in self._commands]
        if any(p is None for p in parts):
            return None
        return "\n".join(p for p in parts if p)

    def describe(self) -> str | None:
        described: list[str] = []
        for command in self._commands:
            text = command.describe()
            if text:
                described.append(text)
        if not described:
            return None
        return f"{self.label}: " + "; ".join(described)


def _column_script(source: str, sheet_name: str, column: Column) -> str:
    ref = source or sheet_name
    extra = ""
    if column.formula:
        extra += f", formula={column.formula!r}"
    if column.decimal is not None:
        extra += f", decimal={column.decimal!r}"
    return (
        f"api.add_column({ref!r}, {column.name!r}, {column.col_type.value!r}, "
        f"data={_script_array(column.data)}, units={column.units!r}, "
        f"comment={column.comment!r}{extra})"
    )
