"""Length-prefixed JSON server for ``python -m graphmatrix.bridge``.

Framing: a 4-byte little-endian unsigned length followed by UTF-8 JSON. One
writer per side; logs go to stderr so stdout remains a clean protocol channel.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import signal
import struct
import sys
from typing import Any, BinaryIO

import numpy as np

from .dto import PROTOCOL_VERSION
from .handlers import HandlerRegistry
from .runtime import BridgeError, BridgeRuntime
from .scheduler import RequestScheduler
from .schema import ASYNC_METHODS

MAX_FRAME_BYTES = 64 * 1024 * 1024


def _json_default(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"object of type {type(value).__name__} is not JSON serializable")


def encode_frame(payload: dict[str, Any]) -> bytes:
    body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode(
        "utf-8"
    )
    if len(body) > MAX_FRAME_BYTES:
        raise ValueError("bridge message exceeds maximum frame size")
    return struct.pack("<I", len(body)) + body


def read_frame(stream: BinaryIO) -> bytes | None:
    header = stream.read(4)
    if not header:
        return None
    if len(header) < 4:
        raise EOFError("truncated bridge frame header")
    (length,) = struct.unpack("<I", header)
    if length > MAX_FRAME_BYTES:
        raise ValueError(f"bridge frame too large: {length}")
    body = b""
    while len(body) < length:
        chunk = stream.read(length - len(body))
        if not chunk:
            raise EOFError("truncated bridge frame body")
        body += chunk
    return body


def write_frame(stream: BinaryIO, payload: dict[str, Any]) -> None:
    stream.write(encode_frame(payload))
    stream.flush()


def handle_message(
    registry: HandlerRegistry, message: dict[str, Any]
) -> dict[str, Any]:
    request_id = message.get("id")
    method = message.get("method")
    if not isinstance(method, str) or not method:
        return {
            "id": request_id,
            "ok": False,
            "error": "missing method",
            "code": -32600,
        }
    try:
        result = registry.dispatch(method, message.get("params") or {})
    except BridgeError as exc:
        return {"id": request_id, "ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:  # noqa: BLE001 - keep the sidecar alive
        return {"id": request_id, "ok": False, "error": str(exc), "code": -32000}
    return {"id": request_id, "ok": True, "result": result}


def _arm_parent_death_signal() -> None:
    """On Linux, ask the kernel to terminate the sidecar if the UI dies."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(Exception):
            libc = ctypes.CDLL(None)
            PR_SET_PDEATHSIG = 1
            libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
            if os.getppid() == 1:
                os._exit(0)  # parent already exited before prctl took effect


def serve(
    runtime: BridgeRuntime | None = None,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
) -> int:
    import threading

    from .ipc_server import start_ipc_server

    _arm_parent_death_signal()
    runtime = runtime or BridgeRuntime()
    registry = HandlerRegistry(runtime)
    in_stream = stdin or sys.stdin.buffer
    out_stream = stdout or sys.stdout.buffer
    out_lock = threading.Lock()
    runtime_lock = threading.RLock()

    def write_locked(payload: dict[str, Any]) -> None:
        with out_lock:
            write_frame(out_stream, payload)

    scheduler = RequestScheduler(
        runtime, registry, write_locked, exec_lock=runtime_lock
    )
    runtime.scheduler = scheduler

    ipc = None
    if os.environ.get("GRAPHMATRIX_SIDECAR_IPC", "1") != "0":
        with contextlib.suppress(Exception):
            ipc = start_ipc_server(
                runtime,
                registry,
                lambda event: write_locked(event),
            )
    print(
        f"graphmatrix.bridge ready · protocol {PROTOCOL_VERSION} · python {sys.version.split()[0]}",
        file=sys.stderr,
        flush=True,
    )
    try:
        while True:
            try:
                frame = read_frame(in_stream)
            except EOFError:
                break
            except Exception as exc:  # noqa: BLE001
                print(
                    f"graphmatrix.bridge: framing error: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                break
            if frame is None:
                break
            try:
                message = json.loads(frame.decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                write_locked(
                    {
                        "id": None,
                        "ok": False,
                        "error": f"invalid JSON: {exc}",
                        "code": -32700,
                    }
                )
                continue
            if not isinstance(message, dict):
                write_locked(
                    {
                        "id": None,
                        "ok": False,
                        "error": "request must be an object",
                        "code": -32600,
                    }
                )
                continue
            method_name = message.get("method")
            if method_name == "ipc.action_result":
                params = message.get("params") or {}
                if ipc is not None:
                    ipc.resolve_action_result(params)
                write_locked(
                    {"id": message.get("id"), "ok": True, "result": {"ok": True}}
                )
                continue
            if method_name in (
                "console.interrupt",
                "analysis.cancel",
                "task.status",
                "task.cancel",
                "task.list",
            ):
                # Handled without runtime_lock so cancellation/status requests
                # reach the sidecar while a request holds the execution lock.
                response = handle_message(registry, message)
                write_locked(response)
                continue
            params = message.get("params") or {}
            wants_async = isinstance(params, dict) and params.get("async") is True
            if (
                wants_async
                and method_name in ASYNC_METHODS
                and method_name
                not in (
                    "console.run",
                    "console.run_script",
                    "macro.run",
                )
            ):
                request_id = message.get("id")
                try:
                    accepted = scheduler.submit(method_name, params)
                    response = {"id": request_id, "ok": True, "result": accepted}
                except BridgeError as exc:
                    response = {
                        "id": request_id,
                        "ok": False,
                        "error": exc.message,
                        "code": exc.code,
                    }
                write_locked(response)
                continue
            if method_name in ("console.run", "console.run_script", "macro.run"):
                runtime._console_started.clear()

                def _run_console(msg: dict[str, Any] = message) -> None:
                    try:
                        with runtime_lock:
                            response = handle_message(registry, msg)
                        write_locked(response)
                    except Exception as exc:  # noqa: BLE001
                        print(
                            f"graphmatrix.bridge: console write error: {exc}",
                            file=sys.stderr,
                            flush=True,
                        )

                threading.Thread(
                    target=_run_console, name="gm-console-rpc", daemon=True
                ).start()
                # Let the console worker enter the runtime before reading the
                # next frame, so an immediate interrupt cannot race its start.
                runtime._console_started.wait(1.0)
                continue
            with runtime_lock:
                response = handle_message(registry, message)
            try:
                write_locked(response)
            except Exception as exc:  # noqa: BLE001
                print(
                    f"graphmatrix.bridge: write error: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                break
    finally:
        scheduler.drain()
        if ipc is not None:
            ipc.close()
    return 0


__all__ = [
    "MAX_FRAME_BYTES",
    "encode_frame",
    "handle_message",
    "read_frame",
    "serve",
    "write_frame",
]
