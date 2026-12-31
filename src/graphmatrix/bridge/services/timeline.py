"""Timeline/branch snapshot builder extracted from the bridge runtime."""

from __future__ import annotations

import contextlib
import time
from typing import Any


def build_timeline(self: Any, base: dict[str, Any]) -> dict[str, Any]:
    timeline = dict(base)
    stack = self.state.commands
    nodes = stack.timeline
    current = stack.current
    active_path = stack.active_path()
    active_ids = {node.id for node in active_path}
    members = {node.id: node for node in nodes}

    def _collect_descendants(node: Any) -> list[Any]:
        out: list[Any] = []
        for child in node.children:
            if child.id in members:
                out.append(child)
                out.extend(_collect_descendants(child))
        return out

    future_nodes = _collect_descendants(current)
    future_ids = {node.id for node in future_nodes}
    # Main branch: root -> current (active path), followed by any future
    # descendants of the current node (the redo/future tail).
    main_nodes = [node for node in active_path if not node.is_root] + future_nodes
    if not main_nodes:
        main_nodes = [current]
    steps: list[dict[str, Any]] = []
    for node in main_nodes:
        label = "Start" if node.is_root else node.label
        desc = ""
        if node.command is not None:
            with contextlib.suppress(Exception):
                desc = node.command.describe() or ""
        if node is current:
            state = "current"
            tag = "CURRENT" if not node.is_root else ""
        elif node.id in active_ids:
            state = "past"
            tag = ""
        else:
            state = "future"
            tag = "REDO" if current is not None and current.last_child is node else ""
        steps.append(
            {
                "number": str(node.id),
                "title": label,
                "subtitle": desc,
                "time": time.strftime("%H:%M", time.localtime(node.created_at)),
                "icon": self._timeline_icon(label),
                "state": state,
                "tag": tag,
            }
        )
    side_nodes = [
        node
        for node in nodes
        if node.id not in active_ids and node.id not in future_ids and not node.is_root
    ]
    side_nodes.sort(key=lambda node: node.id)
    side_steps: list[dict[str, Any]] = []
    for node in side_nodes:
        desc = ""
        if node.command is not None and callable(
            getattr(node.command, "describe", None)
        ):
            with contextlib.suppress(Exception):
                desc = node.command.describe() or ""
        side_steps.append(
            {
                "number": str(node.id),
                "title": node.label,
                "subtitle": desc,
                "time": time.strftime("%H:%M", time.localtime(node.created_at)),
                "icon": self._timeline_icon(node.label),
                "state": "side",
                "tag": "SIDE BRANCH",
            }
        )
    branch_count = max(1, len([node for node in nodes if not node.children]))
    timeline["steps"] = steps
    timeline["steps_badge"] = (
        f"{len(steps)} step"
        + ("" if len(steps) == 1 else "s")
        + " · "
        + f"{branch_count} branch"
        + ("" if branch_count == 1 else "es")
    )
    timeline["side_label"] = "SIDE BRANCH"
    timeline["side_detail"] = (
        f"{len(side_steps)} step" + ("" if len(side_steps) == 1 else "s")
        if side_steps
        else ""
    )
    timeline["side_steps"] = side_steps
    timeline["branch"] = "main"
    versions = self._version_dtos()
    timeline["versions"] = versions
    timeline["versions_badge"] = f"{len(versions)} named versions"
    current_number = current.id if current is not None else 0
    command = current.command if current is not None else None
    command_name = type(command).__name__ if command is not None else "Start"
    description = ""
    if command is not None:
        with contextlib.suppress(Exception):
            description = command.describe() or ""
    if not description:
        description = (
            "Initial project state"
            if current_number == 0
            else str(getattr(current, "label", "Step"))
        )
    selected_rows = [
        {"label": "Step", "value": str(current_number), "mono": True},
        {"label": "Command", "value": command_name, "mono": True},
        {"label": "Target", "value": description, "mono": False},
        {
            "label": "Branch",
            "value": "main",
            "mono": False,
        },
        {
            "label": "Time",
            "value": time.strftime(
                "%H:%M:%S",
                time.localtime(current.created_at)
                if current is not None
                else time.time(),
            ),
            "mono": True,
        },
    ]
    selected_affects = [
        {
            "title": self.snapshot_current_title(current),
            "subtitle": description,
            "icon": self._timeline_icon(self.snapshot_current_title(current)),
            "tone": "accent",
        }
    ]
    timeline["selected"] = {
        "number": int(current_number),
        "title": self.snapshot_current_title(current),
        "time": time.strftime("%H:%M", time.localtime(current.created_at))
        if current is not None and hasattr(current, "created_at")
        else "",
        "icon": self._timeline_icon(self.snapshot_current_title(current)),
        "badges": (
            [current.label] if current is not None and not current.is_root else []
        ),
        "rows": selected_rows,
        "affects": selected_affects,
        "note": "Use Restore to jump to this step."
        if current is not None and not current.is_root
        else "Run a command to start the history timeline.",
        "undo_snippet": f"# undo step {current_number}\napi.undo_to({current_number})\n"
        if current is not None and not current.is_root
        else "",
    }
    timeline["footer"] = "Click any step to jump — future steps stay on their branch."
    return timeline


__all__ = ["build_timeline"]
