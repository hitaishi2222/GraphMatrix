"""Direct IPC bridge between a running GraphMatrix GUI and agents/MCP.

The GUI sidecar listens on a same-user local socket (a Unix-domain socket on
POSIX, a loopback TCP port with a per-process token on Windows) and answers
newline-delimited JSON requests:

    {"op": "ping"}                                   -> {"ok": true, ...info}
    {"op": "summary"}                                -> {"ok": true, "summary": {...}}
    {"op": "run", "code": "..."}                     -> {"ok": true, "stdout": ..., "stderr": ...}
    {"op": "open", "path": "...", "force": false}    -> {"ok": true, "opened": path}
    {"op": "describe"}                              -> {"ok": true, "description": {...}}
    {"op": "save", "path": "..."}                   -> {"ok": true, "saved": path}
    {"op": "export", "out_dir": "...", ...}         -> {"ok": true, "files": [...]}
    {"op": "shortcuts"}                             -> {"ok": true, "shortcuts": [...], "fixed": [...]}
    {"op": "set_shortcut", "action_id": "...", "shortcut": "Ctrl+Alt+E"}
    {"op": "reset_shortcut", "action_id": "..."}    -> resets one, or all when omitted

``run`` executes Python against the *live* window's project through the same
GraphMatrixAPI / CommandStack the GUI console uses, so changes appear instantly
and are undoable. ``open`` replaces the window's project (refused when the
window has unsaved changes unless ``force`` is set).

Agents talk to the socket with plain ``socket`` calls (see :func:`request`) —
no Qt required on the client side.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
from pathlib import Path
from typing import Any

from graphmatrix.core.instance import process_alive
from graphmatrix.log import get_logger

log = get_logger(__name__)

#: Ops the bridge answers.
_OPS = (
    "ping",
    "summary",
    "describe",
    "run",
    "open",
    "save",
    "export",
    "screenshot",
    "shortcuts",
    "set_shortcut",
    "reset_shortcut",
    "ui",
    "memory",
)

#: Client-side default timeout in seconds.
DEFAULT_TIMEOUT = 30.0


def _state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    d = base / "graphmatrix"
    d.mkdir(parents=True, exist_ok=True)
    return d


def socket_path(pid: int | None = None, seq: int | None = None) -> str:
    """Unix-socket path for a GUI instance (default: this process).

    Each bridge in a process gets a unique sequence number so a late-destroyed
    server can never unlink a newer server's socket (QLocalServer unlinks its
    path on destruction).
    """
    pid = pid if pid is not None else os.getpid()
    suffix = "" if seq is None else f"-{seq}"
    return str(_state_dir() / f"ipc-{pid}{suffix}.sock")


def endpoint_path(pid: int | None = None, seq: int | None = None) -> str:
    """Path of the file describing a GUI instance's bridge endpoint.

    The endpoint is a Unix socket on POSIX and a loopback TCP port on Windows
    (where ``socket.AF_UNIX`` does not exist), so the file is the portable way
    for a client to find a running window.
    """
    pid = pid if pid is not None else os.getpid()
    suffix = "" if seq is None else f"-{seq}"
    return str(_state_dir() / f"ipc-{pid}{suffix}.json")


def cleanup_state_dir() -> None:
    """Remove the files of bridges whose window is gone.

    A killed window cannot clean up after itself, so its socket and endpoint
    files would pile up in the state directory.
    """
    import glob as _glob
    import re

    pattern = re.compile(r"ipc-(\d+)")
    for path in _glob.glob(str(_state_dir() / "ipc-*")):
        match = pattern.search(Path(path).name)
        if not match:
            continue
        pid = int(match.group(1))
        if pid == os.getpid():
            continue
        if not process_alive(pid):
            _unlink(path)  # the owner is gone


def write_endpoint(pid: int | None = None, seq: int | None = None, **fields) -> str:
    """Publish an endpoint description and return its path."""
    import json

    path = endpoint_path(pid, seq)
    payload = {"pid": os.getpid(), **fields}
    with contextlib.suppress(OSError):
        Path(path).write_text(json.dumps(payload), encoding="utf-8")
    return path


def read_endpoint(path: str) -> dict[str, Any] | None:
    """Read an endpoint description file, or None when it is unusable."""
    import json

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "kind" not in data:
        return None
    return data


def running_socket_path() -> str | None:
    """Socket path of a running GUI, or None when none is alive.

    Prefers the most recently created bridge socket of the process recorded in
    ``instance.json``; when that file is missing or stale (a GUI started
    without a project file never writes it) every socket in the state
    directory is probed instead, so a live window is always found.
    """
    import glob as _glob

    from graphmatrix.core.instance import get as get_instance

    if not hasattr(socket, "AF_UNIX"):
        return None  # Windows: the bridge uses a loopback TCP port
    state = _state_dir()
    candidates: list[str] = []
    running = get_instance()
    if running:
        pattern = str(state / f"ipc-{running['pid']}*.sock")
        candidates = sorted(_glob.glob(pattern), key=os.path.getmtime, reverse=True)
    for cand in sorted(
        _glob.glob(str(state / "ipc-*.sock")), key=os.path.getmtime, reverse=True
    ):
        if cand not in candidates:
            candidates.append(cand)
    for cand in candidates:
        try:
            s = _probe_socket(cand)
            s.close()
            return cand
        except OSError:
            _drop_stale_socket(cand)
            continue
    return None


def running_endpoint() -> dict[str, Any] | None:
    """The endpoint of a running GUI, or None when none is alive.

    Looks at the endpoint description files first (they cover both the Unix
    socket and the Windows loopback port), then falls back to the socket files
    of older builds.
    """
    import glob as _glob

    from graphmatrix.core.instance import get as get_instance

    state = _state_dir()
    described = sorted(
        _glob.glob(str(state / "ipc-*.json")), key=os.path.getmtime, reverse=True
    )
    running = get_instance()
    if running:
        described.sort(key=lambda p: 0 if f"ipc-{running['pid']}" in p else 1)
    for path in described:
        endpoint = read_endpoint(path)
        if endpoint is None:
            _unlink(path)
            continue
        if _endpoint_alive(endpoint):
            return endpoint
        _unlink(path)  # the window is gone: drop its description
    # Older builds only published a socket path.
    sock = running_socket_path()
    if sock:
        return {"kind": "unix", "path": sock}
    return None


def _endpoint_alive(endpoint: dict[str, Any]) -> bool:
    """True when the endpoint still answers."""
    if endpoint.get("kind") == "tcp":
        try:
            host = str(endpoint.get("host", "127.0.0.1"))
            port = int(endpoint.get("port", 0))
            with socket.create_connection((host, port), timeout=2.0):
                return True
        except (OSError, ValueError):
            return False
    path = endpoint.get("path")
    if not path:
        return False
    try:
        s = _probe_socket(str(path))
        s.close()
        return True
    except OSError:
        _drop_stale_socket(str(path))
        return False


def _unlink(path: str) -> None:
    with contextlib.suppress(OSError):
        os.unlink(path)


def _drop_stale_socket(path: str) -> None:
    """Remove a socket file left behind by a GUI that was killed."""
    import errno

    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.5)
        s.connect(path)
        s.close()
        return  # someone is listening: not stale
    except OSError as exc:
        if exc.errno not in (errno.ECONNREFUSED, errno.ENOENT):
            return
    with contextlib.suppress(OSError):
        os.unlink(path)


def _probe_socket(path: str):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(2.0)
    s.connect(path)
    return s


# -- client side (no Qt required) -------------------------------------------
def request(
    op: str,
    *,
    sock_path: str | None = None,
    endpoint: dict[str, Any] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    **payload: Any,
) -> dict[str, Any]:
    """Send one request to a running GUI's IPC bridge and return its response."""
    import time as _time

    if endpoint is None and sock_path:
        endpoint = {"kind": "unix", "path": sock_path}
    if endpoint is None:
        endpoint = running_endpoint()
    if not endpoint:
        raise RuntimeError("no running GraphMatrix instance to talk to")

    kind = endpoint.get("kind", "unix")
    deadline = _time.monotonic() + timeout
    if kind == "tcp":
        host = str(endpoint.get("host", "127.0.0.1"))
        port = int(endpoint.get("port", 0))
        sock = socket.create_connection((host, port), timeout=timeout)
    else:
        path = str(endpoint.get("path", ""))
        if not path:
            raise RuntimeError("no running GraphMatrix instance to talk to")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        while True:
            try:
                sock.connect(path)
                break
            except (ConnectionRefusedError, FileNotFoundError):
                # The GUI may still be starting up or busy; retry briefly.
                if _time.monotonic() >= deadline:
                    raise
                sock.close()
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(timeout)
                _time.sleep(0.1)
    message = {"op": op, **payload}
    if endpoint.get("token"):
        message["token"] = endpoint["token"]
    try:
        sock.sendall(json.dumps(message).encode("utf-8") + b"\n")
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    finally:
        sock.close()
    if not buf.strip():
        raise RuntimeError(f"no response from {path}")
    return json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
