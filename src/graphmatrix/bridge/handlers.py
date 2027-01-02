"""Method registry and parameter validation shared by the bridge server."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .runtime import BridgeError, BridgeRuntime
from .schema import REQUIRED_PARAMS, validate_request

Handler = Callable[[dict[str, Any]], dict[str, Any]]

#: Method groups advertised in ``app.capabilities``.
METHOD_GROUPS: dict[str, tuple[str, ...]] = {
    "app": (
        "app.handshake",
        "app.capabilities",
        "schemas.get",
        "prefs.get",
        "prefs.set",
        "diagnostics.memory",
    ),
    "project": (
        "project.new",
        "project.open",
        "project.save",
        "project.save_as",
        "project.recover_backup",
        "snapshot.full",
        "snapshot.delta",
    ),
    "graph": (
        "graph.create",
        "graph.remove",
        "graph.apply",
        "graph.add_layer",
        "graph.remove_layer",
        "graph.move_layer",
        "graph.add_plot",
        "graph.update_plot",
        "graph.remove_plot",
        "graph.add_annotation",
        "graph.remove_annotation",
        "graph.add_refline",
        "graph.remove_refline",
        "graph.reset_layout",
        "graph.add_inset",
        "graph.update_inset",
        "graph.remove_inset",
        "graph.compose",
        "drawing.add",
        "drawing.update",
        "drawing.remove",
    ),
    "worksheet": (
        "worksheet.rows",
        "worksheet.set_cells",
        "worksheet.formula",
        "worksheet.formula_options",
        "worksheet.revert_formula",
        "worksheet.recalculate",
        "worksheet.row_col_op",
        "worksheet.column_field",
        "worksheet.fill",
        "worksheet.plot_columns",
        "worksheet.select",
        "worksheet.set_linked",
    ),
    "analysis": (
        "analysis.tools",
        "analysis.run",
        "analysis.cancel",
        "analysis.results",
        "analysis.add_columns",
        "analysis.plot_curve",
        "analysis.annotate",
    ),
    "selection": (
        "selection.set_range",
        "selection.set_rows",
        "selection.clear",
        "selection.action",
    ),
    "recipe": (
        "recipe.list",
        "recipe.save",
        "recipe.delete",
        "recipe.validate",
        "recipe.run",
        "recipe.cancel",
    ),
    "console": (
        "console.run",
        "console.interrupt",
        "console.suggest",
        "console.variables",
        "console.scripts",
        "console.run_script",
        "macro.record",
        "macro.stop",
        "macro.save",
        "macro.run",
    ),
    "timeline": (
        "timeline.state",
        "timeline.goto",
        "versions.create",
        "versions.restore",
        "versions.delete",
    ),
    "io": (
        "import.preview",
        "import.run",
        "export.graph",
        "export.all",
        "export.sheet",
        "export.script",
        "export.bundle",
        "export.origin",
        "template.save",
        "template.apply",
        "journal.apply",
    ),
    "automation": (
        "live.start",
        "live.stop",
        "live.state",
        "batch.import",
        "batch.analysis",
        "digitize.run",
        "history.log",
        "provenance.state",
        "editor.undo",
        "editor.redo",
        "session.set_active_sheet",
        "session.set_active_graph",
        "task.status",
        "task.cancel",
        "task.list",
    ),
}


class HandlerRegistry:
    """Dispatch table with required-parameter validation."""

    def __init__(self, runtime: BridgeRuntime) -> None:
        self.runtime = runtime
        self._handlers: dict[str, Handler] = runtime._method_table()

    def methods(self) -> list[str]:
        return sorted(self._handlers)

    def dispatch(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        params = params or {}
        if not isinstance(params, dict):
            raise BridgeError("params must be a JSON object", code=-32602)
        handler = self._handlers.get(method)
        if handler is None:
            raise BridgeError(f"method not found: {method}", code=-32601)
        try:
            validate_request(method, params, strict_methods=False)
        except ValueError as exc:
            message = str(exc)
            if message.startswith("method not found"):
                raise BridgeError(message, code=-32601) from exc
            raise BridgeError(message, code=-32602) from exc
        for key in REQUIRED_PARAMS.get(method, ()):
            if key not in params:
                raise BridgeError(f"{method} requires parameter {key!r}", code=-32602)
        return handler(params)


__all__ = ["METHOD_GROUPS", "HandlerRegistry"]
