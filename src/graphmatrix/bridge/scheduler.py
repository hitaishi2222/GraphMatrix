"""Background request scheduler for the bridge sidecar.

Long-running requests (analysis, import/export, project open/save, snapshots and
live updates) can be submitted with ``async: true``. They run on worker threads
so the sidecar's protocol reader keeps accepting cancellation/status requests
and the UI event loop stays responsive. Mutating requests remain serialized by
an execution lock; late responses for timed-out or cancelled tasks are
discarded.
"""

from __future__ import annotations

import contextlib
import importlib
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .schema import ERROR_CODES


@dataclass
class TaskRecord:
    id: int
    method: str
    params: dict[str, Any]
    request_id: Any = None
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    progress: float = 0.0
    stage: str = "queued"
    message: str = ""
    result: Any = None
    error: str | None = None
    code: int | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    timeout_seconds: float | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "task_id": self.id,
            "method": self.method,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "progress": self.progress,
            "stage": self.stage,
            "message": self.message,
        }
        if self.request_id is not None:
            payload["request_id"] = self.request_id
        if self.result is not None:
            payload["result"] = self.result
        if self.error is not None:
            payload["error"] = self.error
        if self.code is not None:
            payload["code"] = self.code
        return payload


#: Heavy native-extension modules loaded on the submitting thread before a
#: worker runs them. Importing scipy's compiled extensions from a background
#: thread can stall on Windows (DLL loader/import initialization), so warm the
#: modules through the main protocol thread first.
_METHOD_PRELOADS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "analysis.",
        (
            "scipy.signal",
            "scipy.stats",
            "scipy.linalg",
            "scipy.optimize",
            "scipy.interpolate",
            "scipy.integrate",
            "scipy.sparse",
            "lmfit",
            "graphmatrix.core.analysis.peaks",
            "graphmatrix.core.analysis.statistics",
            "graphmatrix.core.analysis.fitting",
            "graphmatrix.core.analysis.descriptive",
            "graphmatrix.core.analysis.regression",
            "graphmatrix.core.analysis.deconvolution",
            "graphmatrix.core.analysis.ranged",
        ),
    ),
    (
        "export.",
        ("matplotlib", "matplotlib.pyplot", "graphmatrix.core.io.export"),
    ),
    (
        "import.",
        (
            "openpyxl",
            "pyarrow",
            "graphmatrix.core.io.origin_io",
            "graphmatrix.core.io.delimited",
        ),
    ),
    (
        "batch.",
        (
            "scipy.stats",
            "graphmatrix.core.batch",
            "graphmatrix.core.io.origin_io",
        ),
    ),
    ("digitize.", ("PIL.Image", "graphmatrix.core.analysis.digitize")),
)


def warm_up_for_method(method: str) -> None:
    """Import modules needed by ``method`` on the calling (main) thread."""
    for prefix, modules in _METHOD_PRELOADS:
        if method.startswith(prefix):
            for module in modules:
                with contextlib.suppress(Exception):
                    importlib.import_module(module)


class RequestScheduler:
    """Bounded, cancellable, progress-reporting background dispatcher."""

    def __init__(
        self,
        runtime: Any,
        registry: Any,
        emit: Callable[[dict[str, Any]], None] | None = None,
        *,
        max_pending: int = 32,
        max_workers: int = 4,
        default_timeout: float = 120.0,
        exec_lock: threading.Lock | threading.RLock | None = None,
    ) -> None:
        self.runtime = runtime
        self.registry = registry
        self.emit = emit
        self.max_pending = max(1, int(max_pending))
        self.max_workers = max(1, int(max_workers))
        self.default_timeout = float(default_timeout)
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._exec_lock = exec_lock or threading.Lock()
        self._next_id = 1
        self._tasks: dict[int, TaskRecord] = {}
        self._queue: deque[int] = deque()
        self._workers: list[threading.Thread] = []
        self._closed = False
        for index in range(self.max_workers):
            worker = threading.Thread(
                target=self._worker_loop,
                name=f"gm-rpc-worker-{index}",
                daemon=True,
            )
            worker.start()
            self._workers.append(worker)

    # -- event helpers -------------------------------------------------------
    def _emit_event(self, payload: dict[str, Any]) -> None:
        if self.emit is None:
            return
        with contextlib.suppress(Exception):
            self.emit(payload)

    def _report_progress(
        self,
        task_id: int,
        method: str,
        stage: str,
        progress: float,
        message: str = "",
    ) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status not in ("queued", "running"):
                return
            task.stage = str(stage or task.stage)
            task.progress = max(0.0, min(1.0, float(progress)))
            task.message = str(message or "")
            payload = task.to_dict()
        self._emit_event(
            {
                "event": "task.progress",
                "task_id": task_id,
                "method": method,
                "stage": payload["stage"],
                "progress": payload["progress"],
                "message": payload["message"],
            }
        )

    # -- lifecycle -----------------------------------------------------------
    def submit(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        from .runtime import BridgeError

        raw = dict(params or {})
        # ``async`` is a transport hint and must not leak into handlers.
        raw.pop("async", None)
        warm_up_for_method(method)
        explicit_timeout = raw.get("timeout") if timeout is None else timeout
        if explicit_timeout is not None:
            try:
                timeout_seconds = float(explicit_timeout)
            except (TypeError, ValueError) as exc:
                raise BridgeError(
                    "timeout must be a positive number",
                    code=ERROR_CODES["invalid_params"],
                ) from exc
            if timeout_seconds <= 0:
                raise BridgeError(
                    "timeout must be a positive number",
                    code=ERROR_CODES["invalid_params"],
                )
        else:
            timeout_seconds = self.default_timeout
        with self._lock:
            if self._closed:
                raise BridgeError("bridge scheduler is shut down", code=-32000)
            active = sum(
                1
                for task in self._tasks.values()
                if task.status in ("queued", "running")
            )
            if active >= self.max_pending:
                raise BridgeError(
                    f"bridge busy: {active} pending tasks (limit {self.max_pending})",
                    code=ERROR_CODES["busy"],
                )
            task = TaskRecord(
                id=self._next_id,
                method=method,
                params=raw,
                request_id=raw.get("request_id"),
                timeout_seconds=timeout_seconds,
            )
            self._next_id += 1
            self._tasks[task.id] = task
            self._queue.append(task.id)
            self._condition.notify_all()
        timer = threading.Timer(timeout_seconds, self._timeout_task, args=(task.id,))
        timer.daemon = True
        timer.start()
        task._timer = timer  # type: ignore[attr-defined]
        self._emit_event(
            {
                "event": "task.queued",
                "task_id": task.id,
                "method": method,
                "request_id": task.request_id,
            }
        )
        return {
            "task_id": task.id,
            "status": "queued",
            "revision": getattr(self.runtime, "revision", 0),
        }

    def _timeout_task(self, task_id: int) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status in (
                "done",
                "error",
                "cancelled",
                "timed_out",
            ):
                return
            task.cancel_event.set()
            if task.status == "queued":
                task.status = "timed_out"
                task.code = ERROR_CODES["timeout"]
                task.error = (
                    f"request `{task.method}` timed out after {task.timeout_seconds}s"
                )
                task.finished_at = time.time()
                payload = task.to_dict()
            else:
                task.status = "timed_out"
                task.code = ERROR_CODES["timeout"]
                task.error = (
                    f"request `{task.method}` timed out after {task.timeout_seconds}s"
                )
                task.finished_at = time.time()
                payload = task.to_dict()
        self._emit_event(
            {
                "event": "task.completed",
                "task_id": task_id,
                "method": task.method,
                "ok": False,
                "error": task.error,
                "code": task.code,
                "status": task.status,
                "stage": task.stage,
                "progress": task.progress,
                "revision": getattr(self.runtime, "revision", 0),
            }
        )
        _ = payload

    def _worker_loop(self) -> None:
        while True:
            with self._condition:
                while not self._queue and not self._closed:
                    self._condition.wait(0.25)
                if not self._queue and self._closed:
                    return
                task_id = self._queue.popleft()
                task = self._tasks.get(task_id)
                if task is None:
                    continue
                if task.status != "queued":
                    continue
                task.status = "running"
                task.started_at = time.time()
                task.stage = "running"
                method = task.method
            self._emit_event(
                {
                    "event": "task.started",
                    "task_id": task_id,
                    "method": method,
                }
            )
            self._execute(task)
            payload: dict[str, Any] = {
                "event": "task.completed",
                "task_id": task.id,
                "method": task.method,
                "ok": task.status == "done",
                "status": task.status,
                "revision": getattr(self.runtime, "revision", 0),
            }
            if task.result is not None:
                payload["result"] = task.result
            if task.error is not None:
                payload["error"] = task.error
            if task.code is not None:
                payload["code"] = task.code
            self._emit_event(payload)

    def _execute(self, task: TaskRecord) -> None:
        method = task.method
        request_id = task.request_id

        def progress_cb(stage: str, fraction: float, message: str = "") -> None:
            self._report_progress(task.id, method, stage, fraction, message)

        context_manager = getattr(self.runtime, "task_context", None)
        try:
            # Mutations are serialized; safe read-only work still takes the lock
            # so the core project model is never read mid-mutation.
            with self._exec_lock:
                with self._lock:
                    task.stage = "executing"
                if task.status != "running" or task.cancel_event.is_set():
                    raise _CancelledError("request cancelled before start")
                context = (
                    context_manager(task.cancel_event, progress_cb)
                    if callable(context_manager)
                    else contextlib.nullcontext()
                )
                with context:
                    result = self.registry.dispatch(method, dict(task.params))
            with self._lock:
                if task.status in ("timed_out", "cancelled"):
                    return
                task.status = "done"
                task.result = result
                task.progress = 1.0
                task.stage = "done"
                task.finished_at = time.time()
                timer = getattr(task, "_timer", None)
                if timer is not None:
                    timer.cancel()
        except _CancelledError as exc:
            self._finish_error(task, str(exc), ERROR_CODES["cancelled"], "cancelled")
        except Exception as exc:  # noqa: BLE001 - include BridgeError details
            code = getattr(exc, "code", None)
            message = getattr(exc, "message", None) or str(exc)
            if isinstance(code, int) and code == ERROR_CODES["cancelled"]:
                self._finish_error(task, message, code, "cancelled")
                return
            if task.cancel_event.is_set() or task.status == "timed_out":
                if task.status == "timed_out":
                    return
                self._finish_error(task, message, ERROR_CODES["cancelled"], "cancelled")
                return
            self._finish_error(
                task,
                message,
                code if isinstance(code, int) else ERROR_CODES["server_error"],
                "error",
            )
        finally:
            _ = request_id

    def _finish_error(
        self, task: TaskRecord, message: str, code: int, status: str
    ) -> None:
        with self._lock:
            if task.status in ("timed_out",):
                return
            task.status = status
            task.error = message
            task.code = code
            task.finished_at = time.time()
            timer = getattr(task, "_timer", None)
            if timer is not None:
                timer.cancel()

    # -- status/cancel -------------------------------------------------------
    def status(self, task_id: int) -> dict[str, Any]:
        from .runtime import BridgeError

        with self._lock:
            task = self._tasks.get(int(task_id))
            if task is None:
                raise BridgeError(f"unknown task_id: {task_id}", code=-32602)
            return task.to_dict()

    def cancel(self, task_id: int | None = None) -> dict[str, Any]:
        from .runtime import BridgeError

        with self._lock:
            if task_id is None:
                targets = [
                    task
                    for task in self._tasks.values()
                    if task.status in ("queued", "running")
                ]
            else:
                task = self._tasks.get(int(task_id))
                if task is None:
                    raise BridgeError(f"unknown task_id: {task_id}", code=-32602)
                targets = [task]
            cancelled = []
            for task in targets:
                if task.status in ("done", "error", "cancelled", "timed_out"):
                    continue
                task.cancel_event.set()
                if task.status == "queued":
                    task.status = "cancelled"
                    task.code = ERROR_CODES["cancelled"]
                    task.error = "request cancelled"
                    task.finished_at = time.time()
                cancelled.append(task.id)
        for task_id_value in cancelled:
            self._emit_event(
                {
                    "event": "task.cancelled",
                    "task_id": task_id_value,
                    "cancelled": True,
                    "error": "request cancelled",
                    "code": ERROR_CODES["cancelled"],
                }
            )
        return {
            "cancelled": bool(cancelled),
            "task_ids": cancelled,
            "revision": getattr(self.runtime, "revision", 0),
        }

    def cancel_methods(self, methods: set[str]) -> dict[str, Any]:
        with self._lock:
            ids = [
                task.id
                for task in self._tasks.values()
                if task.method in methods and task.status in ("queued", "running")
            ]
        cancelled: list[int] = []
        for task_id in ids:
            result = self.cancel(task_id)
            if result.get("cancelled"):
                cancelled.append(task_id)
        return {
            "cancelled": bool(cancelled),
            "task_ids": cancelled,
            "revision": getattr(self.runtime, "revision", 0),
        }

    def list_tasks(self) -> dict[str, Any]:
        with self._lock:
            tasks = [task.to_dict() for task in self._tasks.values()]
        return {
            "tasks": tasks[-64:],
            "pending": sum(1 for t in tasks if t["status"] in ("queued", "running")),
            "revision": getattr(self.runtime, "revision", 0),
        }

    def wait(self, task_id: int, timeout: float | None = None) -> dict[str, Any]:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            state = self.status(task_id)
            if state["status"] in ("done", "error", "cancelled", "timed_out"):
                return state
            if deadline is not None and time.monotonic() >= deadline:
                return state
            time.sleep(0.005)

    def drain(self, timeout: float = 2.0) -> None:
        with self._lock:
            self.cancel(None)
            self._closed = True
            self._condition.notify_all()
            self._queue.clear()
        deadline = time.monotonic() + timeout
        for worker in self._workers:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            worker.join(remaining)


class _CancelledError(Exception):
    pass


__all__ = ["RequestScheduler", "TaskRecord", "warm_up_for_method"]
