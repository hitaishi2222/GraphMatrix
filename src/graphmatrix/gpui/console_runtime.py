"""Embedded Python console runtime for the GPUI frontend.

Keeps the persistent interpreter namespace, output transcript and macro
execution logic Qt-free so it can be unit-tested headlessly. The Qt frontend
has its own ``ConsoleView``; both expose the same ``api``/``project``
namespace built by :mod:`graphmatrix.core.scripting.api`.
"""

from __future__ import annotations

import builtins
import code
import contextlib
import io
import platform
import re
import sys
import time
import traceback
from datetime import datetime
from typing import Any

from graphmatrix.core.commands import CommandStack
from graphmatrix.core.model import Project
from graphmatrix.core.scripting.api import GraphMatrixAPI, make_namespace

MAX_TRANSCRIPT_LINES = 400


def _is_unchanged_builtin(name: str, value: Any) -> bool:
    """Return True when ``name`` still refers to the same builtin object."""
    if name not in _BUILTIN_NAMES:
        return False
    try:
        return getattr(builtins, name) is value
    except Exception:  # noqa: BLE001 - exotic builtins must never break listing
        return False


def _is_api_callable(api: Any, name: str) -> bool:
    try:
        return bool(callable(getattr(api, name)))
    except Exception:  # noqa: BLE001 - descriptors may fail on access
        return False


_DETAIL_MAX_CHARS = 32
_BUILTIN_NAMES = frozenset(dir(builtins))
_TRAILING_TOKEN_RE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\.?$")


class ConsoleRuntime:
    """Executes console lines against the active project and command stack."""

    def __init__(self, project: Project, commands: CommandStack | None = None) -> None:
        self.output: list[str] = []
        self.history: list[str] = []
        self.buffer: str = ""
        self.api: GraphMatrixAPI
        self.locals: dict[str, Any]
        self.last_run_ms: float = 0.0
        self.last_run_commands: int = 0
        self.run_count: int = 0
        self.session_started_at: datetime = datetime.now().astimezone()
        self.python_version: str = f"Python {platform.python_version()}"
        self.last_source: str = ""
        self.last_result: str | None = None
        self.last_status: str = ""
        self._project: Project = project
        self._history_index: int | None = None
        self._history_draft: str = ""
        self.set_project(project, commands)
        self.write(
            "GraphMatrix Python console. `api` and `project` are in scope. "
            "Try: api.add_column('Book1/Sheet1','X','X',data=[0,1,2])"
        )

    def set_project(
        self, project: Project, commands: CommandStack | None = None
    ) -> None:
        self._project = project
        self.api = GraphMatrixAPI(project, commands)
        self.locals = make_namespace(self.api)
        if not hasattr(self, "_baseline_names"):
            self._baseline_names: set[str] = set(self.locals)
        self.buffer = ""

    def namespace_label(self) -> str:
        """Short human-readable label for the active interpreter namespace."""
        try:
            name = str(getattr(self._project, "name", "") or "").strip()
        except Exception:  # noqa: BLE001 - label must never break the console
            name = ""
        return f"{name} namespace" if name else "namespace"

    def write(self, text: str, *, error: bool = False) -> None:
        line = f"[error] {text}" if error and text else str(text)
        if not line:
            return
        for part in line.splitlines() or [""]:
            self.output.append(part)
        if len(self.output) > MAX_TRANSCRIPT_LINES:
            self.output = self.output[-MAX_TRANSCRIPT_LINES:]

    @property
    def transcript(self) -> str:
        return "\n".join(self.output)

    def clear(self) -> None:
        self.output = []

    # -- execution -----------------------------------------------------------
    @staticmethod
    def _command_count(source: str) -> int:
        return sum(1 for line in source.splitlines() if line.strip())

    def _record_run(
        self,
        source: str,
        elapsed: float,
        status: str,
        result: str | None = None,
    ) -> None:
        self.last_run_ms = round(max(0.1, elapsed * 1000.0), 1)
        self.last_run_commands = self._command_count(source)
        self.run_count += 1
        self.last_source = source
        self.last_result = result
        self.last_status = status

    def execute(self, text: str) -> str:
        """Execute one console input line; return ``"changed"`` or ``"noop"``."""
        raw = str(text or "")
        self._history_index = None
        self._history_draft = ""
        if raw.strip():
            self.history.append(raw)
        self.buffer += raw + "\n"
        started = time.perf_counter()
        try:
            compiled = code.compile_command(self.buffer, "<console>", "single")
        except (SyntaxError, OverflowError, ValueError):
            # A pasted multi-statement block is not valid in ``single`` mode;
            # fall back to ``exec`` before reporting a syntax error.
            multiline = "\n" in self.buffer.rstrip("\n")
            compiled = None
            if multiline:
                try:
                    compiled = code.compile_command(self.buffer, "<console>", "exec")
                except (SyntaxError, OverflowError, ValueError):
                    compiled = None
            if compiled is None:
                self.buffer = ""
                self.write(traceback.format_exc().rstrip(), error=True)
                elapsed = time.perf_counter() - started
                self._record_run(raw, elapsed, "error")
                return "error"
        if compiled is None:
            return "incomplete"
        source = self.buffer
        self.buffer = ""
        stdout = io.StringIO()
        result_repr: str | None = None
        original_displayhook = sys.displayhook

        def _capture_displayhook(value: Any) -> None:
            nonlocal result_repr
            if value is not None:
                try:
                    result_repr = repr(value)
                except Exception:  # noqa: BLE001
                    result_repr = f"<{type(value).__name__}>"
            original_displayhook(value)

        status = "executed"
        try:
            with contextlib.redirect_stdout(stdout):
                sys.displayhook = _capture_displayhook  # type: ignore[assignment]
                try:
                    exec(compiled, self.locals, self.locals)  # noqa: S102
                finally:
                    sys.displayhook = original_displayhook  # type: ignore[assignment]
        except SystemExit:
            self.write("(SystemExit ignored)")
        except Exception:  # noqa: BLE001 - show the console user what failed
            status = "error"
            self.write(traceback.format_exc().rstrip(), error=True)
        output = stdout.getvalue()
        if output:
            self.write(output.rstrip())
        elapsed = time.perf_counter() - started
        self._record_run(source.rstrip("\n"), elapsed, status, result_repr)
        return "executed"

    def run_script(self, source: str) -> bool:
        """Run a multi-line script/macro; return ``True`` when it succeeded."""
        started = time.perf_counter()
        stdout = io.StringIO()
        try:
            with contextlib.redirect_stdout(stdout):
                exec(  # noqa: S102 - the console is the feature
                    compile(source, "<macro>", "exec"),
                    self.locals,
                    self.locals,
                )
        except Exception:  # noqa: BLE001
            output = stdout.getvalue()
            if output:
                self.write(output.rstrip())
            self.write(traceback.format_exc().rstrip(), error=True)
            elapsed = time.perf_counter() - started
            self._record_run(str(source), elapsed, "error")
            return False
        output = stdout.getvalue()
        if output:
            self.write(output.rstrip())
        elapsed = time.perf_counter() - started
        self._record_run(str(source), elapsed, "executed")
        return True

    # -- namespace introspection --------------------------------------------
    @staticmethod
    def _short_detail(value: Any) -> str:
        type_name = type(value).__name__
        try:
            if isinstance(value, GraphMatrixAPI):
                return type_name
            if (
                getattr(value, "__class__", None).__name__ == "module"
                or type(value).__name__ == "module"
            ):
                mod_name = str(getattr(value, "__name__", "") or "").split(".")[-1]
                return f"module · {mod_name}" if mod_name else "module"
            if type_name == "ndarray" or (
                hasattr(value, "shape")
                and type(value).__module__.split(".")[0] == "numpy"
            ):
                shape = getattr(value, "shape", None)
                if isinstance(shape, tuple):
                    return f"ndarray {shape}"
            if isinstance(value, (dict, list, tuple, set, frozenset)):
                return f"{type_name}({len(value)})"
            text = repr(value)
        except Exception:  # noqa: BLE001 - exotic objects must not break summary
            return f"<{type_name}>"
        text = " ".join(text.split())
        if len(text) > _DETAIL_MAX_CHARS:
            text = text[: _DETAIL_MAX_CHARS - 1] + "…"
        return text

    def variables_summary(self, limit: int = 8) -> list[dict[str, str]]:
        """Return display-ready summaries of user-visible console variables."""
        if limit <= 0:
            return []
        names: list[str] = []
        baseline = getattr(self, "_baseline_names", set())
        keep_baseline = {"api", "project", "np", "numpy"}
        for name, value in self.locals.items():
            if not isinstance(name, str) or not name or name.startswith("_"):
                continue
            if name in baseline and name not in keep_baseline:
                continue
            if _is_unchanged_builtin(name, value):
                continue
            names.append(name)
        # User-defined variables first, then the core namespace, with `api`
        # listed last because the redesigned console chrome shows it separately.
        names.sort(
            key=lambda n: (
                n == "api",
                n in baseline,
                n.lower(),
                n,
            )
        )
        rows: list[dict[str, str]] = []
        for name in names[:limit]:
            value = self.locals.get(name)
            try:
                type_name = type(value).__name__
            except Exception:  # noqa: BLE001
                type_name = "object"
            rows.append(
                {
                    "name": name,
                    "type": type_name,
                    "detail": self._short_detail(value),
                }
            )
        return rows

    def _api_methods(self) -> list[str]:
        try:
            names = dir(self.api)
        except Exception:  # noqa: BLE001
            return []
        methods: list[str] = []
        for name in names:
            if not name or name.startswith("_"):
                continue
            if _is_api_callable(self.api, name):
                methods.append(name)
        return sorted(set(methods), key=lambda n: (n.lower(), n))

    def suggestions(self, prefix: str = "", *, limit: int = 6) -> list[dict[str, str]]:
        """Completion candidates for the current console input prefix."""
        if limit <= 0:
            return []
        text = str(prefix or "")
        items: list[dict[str, str]] = []

        if text.startswith("api."):
            typed = text[4:]
            methods = self._api_methods()
            exact = [m for m in methods if m.lower().startswith(typed.lower())]
            contains = [
                m for m in methods if m not in exact and typed.lower() in m.lower()
            ]
            for name in (exact + contains)[:limit]:
                items.append({"label": f"api.{name}(", "kind": "method"})
            return items

        lowered = text.lower()
        variable_names: list[str] = []
        for name, value in self.locals.items():
            if not isinstance(name, str) or not name or name.startswith("_"):
                continue
            if _is_unchanged_builtin(name, value):
                continue
            variable_names.append(name)
        variable_names.sort(
            key=lambda n: (not n.lower().startswith(lowered), n.lower(), n)
        )
        for name in variable_names:
            if lowered and not name.lower().startswith(lowered):
                continue
            items.append({"label": name, "kind": "variable"})
            if len(items) >= limit:
                break
        if len(items) < limit:
            methods = self._api_methods()
            matched = [m for m in methods if m.lower().startswith(lowered)]
            matched.sort(key=lambda n: (not n.lower().startswith(lowered), n.lower()))
            for name in matched:
                if len(items) >= limit:
                    break
                items.append({"label": f"api.{name}(", "kind": "method"})
        return items

    def complete(self, text: str) -> str | None:
        """Complete the trailing token of *text* with the top suggestion."""
        source = str(text or "")
        match = _TRAILING_TOKEN_RE.search(source)
        if match is None:
            return None
        token = match.group(0)
        candidates = self.suggestions(token, limit=1)
        if not candidates:
            return None
        label = candidates[0].get("label", "")
        if not label:
            return None
        return source[: match.start()] + label

    # -- history navigation --------------------------------------------------
    def history_prev(self, current: str = "") -> str | None:
        if not self.history:
            return None
        if self._history_index is None:
            self._history_draft = str(current or "")
            self._history_index = len(self.history) - 1
        else:
            if self._history_index <= 0:
                return None
            self._history_index -= 1
        return self.history[self._history_index]

    def history_next(self) -> str | None:
        if self._history_index is None:
            return None
        if self._history_index >= len(self.history) - 1:
            self._history_index = None
            return self._history_draft if self._history_draft else None
        self._history_index += 1
        return self.history[self._history_index]


__all__ = ["MAX_TRANSCRIPT_LINES", "ConsoleRuntime"]
