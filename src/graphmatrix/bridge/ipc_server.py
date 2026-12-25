"""Live control socket for the Rust GPUI window's sidecar process.

The Rust app spawns ``python -m graphmatrix.bridge`` as a stdio sidecar. This
module adds a same-user Unix socket (the same endpoint format the MCP server
and ``graphmatrix.core.ipc`` expect) so MCP live tools and agents can inspect
and edit the open project, and send UI actions to the running Rust window.

Frames written to stdout are the existing length-prefixed JSON frames. Events
sent to the Rust app use ``{"event": ...}`` without an ``id``; Rust's bridge
client queues them and the UI polls them on its event loop. UI actions sent to
Rust carry an ``id`` and are acknowledged with an ``ipc.action_result`` RPC
over stdin so the socket client gets the real result.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .runtime import BridgeRuntime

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
)


def _state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    d = base / "graphmatrix"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _cleanup_state_dir() -> None:
    import glob
    import re

    pattern = re.compile(r"ipc-(\d+)")
    for path in glob.glob(str(_state_dir() / "ipc-*")):
        match = pattern.search(Path(path).name)
        if not match:
            continue
        pid = int(match.group(1))
        if pid != os.getpid() and not _process_alive(pid):
            with contextlib.suppress(OSError):
                os.unlink(path)


def _summary(project: Any) -> dict[str, Any]:
    return {
        "name": project.name,
        "workbooks": [
            {
                "name": book.name,
                "sheets": [
                    {
                        "name": sheet.name,
                        "columns": sheet.column_names,
                        "rows": sheet.num_rows,
                    }
                    for sheet in book.sheets
                ],
            }
            for book in project.workbooks
        ],
        "graphs": [
            {
                "index": i + 1,
                "name": graph.name,
                "graph_type": getattr(graph, "graph_type", "simple"),
                "layout": [
                    getattr(graph, "layout_rows", 1),
                    getattr(graph, "layout_cols", 1),
                ],
                "layers": len(graph.layers),
                "plots": sum(len(layer.plots) for layer in graph.layers),
            }
            for i, graph in enumerate(project.graphs)
        ],
        "versions": [
            {
                "name": v.get("name", ""),
                "created": v.get("created", ""),
                "note": v.get("note", ""),
            }
            for v in getattr(project, "versions", [])
        ],
    }


def _screenshot_window(path: str) -> dict[str, Any]:
    """Capture the GraphMatrix window on Hyprland (grim output + crop)."""
    out = Path(path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    hyprctl_bin = shutil.which("hyprctl")
    grim_bin = shutil.which("grim")
    if not grim_bin or not hyprctl_bin:
        raise RuntimeError("screenshot requires hyprctl and grim on this desktop")
    clients = subprocess.run(  # noqa: S603 - fixed Hyprland helper
        [hyprctl_bin, "clients", "-j"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if clients.returncode != 0:
        raise RuntimeError(f"hyprctl clients failed: {clients.stderr.strip()}")
    try:
        windows = json.loads(clients.stdout)
    except ValueError as exc:
        raise RuntimeError(f"hyprctl returned invalid JSON: {exc}") from exc
    parent = os.getppid()
    target = None
    for win in windows:
        cls = str(win.get("class", ""))
        title = str(win.get("title", ""))
        if win.get("mapped", True) and (
            str(win.get("pid")) == str(parent)
            or "graphmatrix-gpui" in cls
            or cls == "GraphMatrix"
            or title == "GraphMatrix"
        ):
            target = win
            break
    if target is None:
        raise RuntimeError("no running GraphMatrix window found")
    wx, wy = target.get("at", [0, 0])
    ww, wh = target.get("size", [0, 0])
    if ww <= 0 or wh <= 0:
        raise RuntimeError("GraphMatrix window has no size")
    monitors = subprocess.run(  # noqa: S603 - fixed Hyprland helper
        [hyprctl_bin, "monitors", "-j"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    mons = json.loads(monitors.stdout) if monitors.returncode == 0 else []
    mon_idx = int(target.get("monitor", 0) or 0)
    if not (0 <= mon_idx < len(mons)):
        mon_idx = 0
    mon = mons[mon_idx] if mons else {}
    mon_name = str(mon.get("name", ""))
    scale = float(mon.get("scale", 1.0) or 1.0)
    mx, my = mon.get("x", 0), mon.get("y", 0)
    tmp = out.with_suffix(out.suffix + ".tmp.png")
    cmd = [grim_bin]
    if mon_name:
        cmd += ["-o", mon_name]
    cmd.append(str(tmp))
    shot = subprocess.run(  # noqa: S603 - grim path from shutil.which
        cmd, capture_output=True, text=True, timeout=15, check=False
    )
    if shot.returncode != 0 or not tmp.exists():
        raise RuntimeError(f"grim failed: {shot.stderr.strip() or 'no output'}")
    try:
        from PIL import Image

        with Image.open(tmp) as image:
            # Hyprland coordinates are logical; grim captures physical pixels.
            # Monitor output images start at the monitor's own origin.
            left = round((wx - mx) * scale)
            top = round((wy - my) * scale)
            right = round((wx - mx + ww) * scale)
            bottom = round((wy - my + wh) * scale)
            left = max(0, min(left, image.width - 1))
            top = max(0, min(top, image.height - 1))
            right = max(left + 1, min(right, image.width))
            bottom = max(top + 1, min(bottom, image.height))
            cropped = image.crop((left, top, right, bottom))
            cropped.save(out)
            width, height = cropped.size
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()
    return {"path": str(out), "width": width, "height": height}


class SidecarIpc:
    """Unix-socket live bridge served from the Python sidecar."""

    def __init__(
        self,
        runtime: BridgeRuntime,
        registry: Any,
        send_event: Callable[[dict[str, Any]], None],
    ) -> None:
        self.runtime = runtime
        self.registry = registry
        self.send_event = send_event
        self._lock = threading.RLock()
        self._pending: dict[Any, dict[str, Any]] = {}
        self._pending_cv = threading.Condition()
        self._next_event_id = 1
        self._closed = False
        self._client_threads: list[threading.Thread] = []
        self._path = _state_dir() / f"ipc-{os.getpid()}.sock"
        self._endpoint_file = _state_dir() / f"ipc-{os.getpid()}.json"
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None

    # -- lifecycle -----------------------------------------------------------
    def start(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self._path.unlink()
        _cleanup_state_dir()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(str(self._path))
        with contextlib.suppress(OSError):
            os.chmod(self._path, 0o600)
        sock.listen(16)
        sock.settimeout(0.5)
        self._socket = sock
        payload = {
            "pid": os.getpid(),
            "kind": "unix",
            "path": str(self._path),
        }
        with contextlib.suppress(OSError):
            self._endpoint_file.write_text(json.dumps(payload), encoding="utf-8")
        self._thread = threading.Thread(
            target=self._accept_loop, name="gm-ipc-accept", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._closed = True
        with contextlib.suppress(OSError):
            if self._socket is not None:
                self._socket.close()
        with contextlib.suppress(OSError):
            self._path.unlink()
        with contextlib.suppress(OSError):
            self._endpoint_file.unlink()

    def _accept_loop(self) -> None:
        while not self._closed and self._socket is not None:
            try:
                conn, _addr = self._socket.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            conn.settimeout(30.0)
            thread = threading.Thread(
                target=self._serve_conn,
                args=(conn,),
                name="gm-ipc-client",
                daemon=True,
            )
            self._client_threads.append(thread)
            thread.start()

    def _serve_conn(self, conn: socket.socket) -> None:
        try:
            buf = b""
            while not self._closed:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        req = json.loads(line.decode("utf-8"))
                        op = req.get("op")
                        if op not in _OPS:
                            raise ValueError(f"unknown op {op!r} (known: {_OPS})")
                        result = getattr(self, f"_op_{op}")(req)
                        response = {"ok": True, **result}
                    except Exception as exc:  # noqa: BLE001
                        response = {
                            "ok": False,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    conn.sendall(
                        json.dumps(response, default=str).encode("utf-8") + b"\n"
                    )
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                conn.close()

    # -- UI action handshake -------------------------------------------------
    def resolve_action_result(self, params: dict[str, Any]) -> None:
        key = params.get("id")
        with self._pending_cv:
            self._pending[key] = dict(params)
            self._pending_cv.notify_all()

    def _dispatch_ui(self, action: str, req: dict[str, Any]) -> Any:
        with self._pending_cv:
            event_id = self._next_event_id
            self._next_event_id += 1
        payload = {
            "event": "ui",
            "event_id": event_id,
            "action": action,
        }
        for key, value in req.items():
            if key not in ("op", "action", "timeout"):
                payload[key] = value
        self.send_event(payload)
        timeout = float(req.get("timeout", 15.0))
        deadline = time.monotonic() + timeout
        with self._pending_cv:
            while event_id not in self._pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"UI action {action!r} timed out after {timeout:.1f}s"
                    )
                self._pending_cv.wait(min(remaining, 0.5))
            result = self._pending.pop(event_id)
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error", "UI action failed")))
        return result.get("result")

    # -- ops -----------------------------------------------------------------
    def _snapshot(self, opened_graphs: list[str] | None = None) -> dict[str, Any]:
        self.runtime.demo_mode = False
        snap = self.runtime._snapshot_from_state()
        return snap

    def _push_snapshot(self, opened_graphs: list[str] | None = None) -> None:
        snap = self._snapshot()
        self.send_event(
            {
                "event": "snapshot",
                "snapshot": snap,
                "open_graphs": opened_graphs or [],
            }
        )

    def _op_ping(self, _req: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            return {
                "pid": os.getpid(),
                "ui_pid": os.getppid(),
                "project": self.runtime.state.project.name,
                "path": self.runtime.state.project_path,
            }

    def _op_summary(self, _req: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            return {"summary": _summary(self.runtime.state.project)}

    def _op_describe(self, _req: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.scripting.graphs import describe_project

        with self._lock:
            return {
                "description": describe_project(
                    self.runtime.state.project, self.runtime.state.commands
                )
            }

    def _op_run(self, req: dict[str, Any]) -> dict[str, Any]:
        code = req.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("op 'run' requires a 'code' string")
        from graphmatrix.core.scripting.api import GraphMatrixAPI, make_namespace

        done = threading.Event()
        box: dict[str, Any] = {}

        def execute() -> None:
            try:
                with self._lock:
                    self.runtime.demo_mode = False
                    state = self.runtime.state
                    before = {id(g) for g in state.project.graphs}
                    api = GraphMatrixAPI(state.project, state.commands)
                    ns = make_namespace(api)
                    buf, err = io.StringIO(), io.StringIO()
                    with (
                        contextlib.redirect_stdout(buf),
                        contextlib.redirect_stderr(err),
                    ):
                        exec(compile(code, "<ipc>", "exec"), ns)  # noqa: S102
                    stdout_text = buf.getvalue()
                    stderr_text = err.getvalue()
                    new_graphs = [
                        g.name for g in state.project.graphs if id(g) not in before
                    ]
                    if new_graphs:
                        opened = list(new_graphs)
                    # The intent helpers return the edited graph/sheet as JSON
                    # after a marker line; follow it so the window shows the edit.
                    marker = "<<<GRAPHMATRIX_JSON>>>"
                    if marker in stdout_text:
                        try:
                            line = (
                                stdout_text.split(marker, 1)[1].strip().splitlines()[0]
                            )
                            payload = json.loads(line)
                            if isinstance(payload, dict):
                                graph_name = payload.get("graph")
                                if isinstance(graph_name, str) and state.project.graph(
                                    graph_name
                                ):
                                    state.set_active_graph(graph_name)
                                source = payload.get("source")
                                if isinstance(source, str) and state.project.sheet(
                                    source
                                ):
                                    state.set_active_sheet(source)
                        except (ValueError, IndexError, AttributeError):
                            pass
                    if req.get("open_graphs") and opened:
                        state.set_active_graph(opened[-1])
                    box["stdout"] = stdout_text
                    box["stderr"] = stderr_text
                    box["opened_graphs"] = opened if new_graphs else []
                    box["snapshot"] = self.runtime._snapshot_from_state()
                done.set()
            except Exception as exc:  # noqa: BLE001
                box["error"] = f"{type(exc).__name__}: {exc}"
                done.set()

        worker = threading.Thread(target=execute, daemon=True)
        worker.start()
        done.wait(30.0)
        if "error" in box:
            raise RuntimeError(box["error"])
        if "snapshot" not in box:
            raise RuntimeError("run timed out")
        self.send_event(
            {
                "event": "snapshot",
                "snapshot": box["snapshot"],
                "open_graphs": box["opened_graphs"] if req.get("open_graphs") else [],
            }
        )
        return {
            "stdout": box.get("stdout", ""),
            "stderr": box.get("stderr", ""),
            "opened_graphs": box.get("opened_graphs", []),
        }

    def _op_open(self, req: dict[str, Any]) -> dict[str, Any]:
        path = req.get("path")
        if not path:
            raise ValueError("op 'open' requires a 'path'")
        with self._lock:
            if self.runtime.state.dirty and not req.get("force"):
                raise RuntimeError(
                    "window has unsaved changes; pass force:true to discard them"
                )
            self.runtime.project_open({"path": str(path)})
            snap = self.runtime._snapshot_from_state()
        self.send_event({"event": "snapshot", "snapshot": snap, "open_graphs": []})
        return {"opened": str(path)}

    def _op_save(self, req: dict[str, Any]) -> dict[str, Any]:
        path = req.get("path")
        with self._lock:
            target = path or self.runtime.state.project_path
            if not target:
                raise ValueError(
                    "op 'save' requires a 'path' (the project has never been saved)"
                )
            if not self.runtime.state.project_path:
                self.runtime.state.project_path = str(target)
            saved = self.runtime.state.save(str(target))
            snap = self.runtime._snapshot_from_state()
        self.send_event({"event": "snapshot", "snapshot": snap, "open_graphs": []})
        return {"saved": str(saved)}

    def _op_export(self, req: dict[str, Any]) -> dict[str, Any]:
        from graphmatrix.core.scripting.graphs import export_graphs

        graphs = req.get("graphs")
        if isinstance(graphs, str):
            graphs = [n.strip() for n in graphs.split(",") if n.strip()]
        with self._lock:
            result = export_graphs(
                self.runtime.state.project,
                self.runtime.state.commands,
                graphs=graphs,
                out_dir=str(req.get("out_dir", ".")),
                format=str(req.get("format", "pdf")),
                dpi=int(req.get("dpi", 300)),
                width_mm=float(req.get("width_mm", 100.0)),
                height_mm=float(req.get("height_mm", 75.0)),
                transparent=bool(req.get("transparent", False)),
                white_background=bool(req.get("white_background", False)),
            )
        return {"files": result.get("files", [])}

    def _op_screenshot(self, req: dict[str, Any]) -> dict[str, Any]:
        path = req.get("path")
        if not path:
            raise ValueError("op 'screenshot' requires a 'path'")
        return _screenshot_window(str(path))

    def _op_shortcuts(self, _req: dict[str, Any]) -> dict[str, Any]:
        return {
            "shortcuts": [
                {
                    "action_id": "file.save",
                    "label": "Save project",
                    "menu": "File",
                    "shortcuts": ["Ctrl+S"],
                    "defaults": ["Ctrl+S"],
                    "customized": False,
                },
                {
                    "action_id": "file.open",
                    "label": "Open project",
                    "menu": "File",
                    "shortcuts": ["Ctrl+O"],
                    "defaults": ["Ctrl+O"],
                    "customized": False,
                },
                {
                    "action_id": "edit.undo",
                    "label": "Undo",
                    "menu": "Edit",
                    "shortcuts": ["Ctrl+Z"],
                    "defaults": ["Ctrl+Z"],
                    "customized": False,
                },
                {
                    "action_id": "edit.redo",
                    "label": "Redo",
                    "menu": "Edit",
                    "shortcuts": ["Ctrl+Shift+Z", "Ctrl+Y"],
                    "defaults": ["Ctrl+Shift+Z", "Ctrl+Y"],
                    "customized": False,
                },
                {
                    "action_id": "tools.palette",
                    "label": "Command palette",
                    "menu": "Tools",
                    "shortcuts": ["Ctrl+K"],
                    "defaults": ["Ctrl+K"],
                    "customized": False,
                },
                {
                    "action_id": "tools.preferences",
                    "label": "Preferences",
                    "menu": "Tools",
                    "shortcuts": ["Ctrl+,"],
                    "defaults": ["Ctrl+,"],
                    "customized": False,
                },
                {
                    "action_id": "export.graph",
                    "label": "Export figure",
                    "menu": "Export",
                    "shortcuts": ["Ctrl+E"],
                    "defaults": ["Ctrl+E"],
                    "customized": False,
                },
            ],
            "fixed": [
                {
                    "label": "Switch workspace",
                    "shortcuts": ["Ctrl+1…6"],
                    "editable": False,
                },
                {
                    "label": "Cell navigation (Worksheet)",
                    "shortcuts": ["Arrow keys"],
                    "editable": False,
                },
                {
                    "label": "Delete selection",
                    "shortcuts": ["Del", "Backspace"],
                    "editable": False,
                },
                {
                    "label": "Edit annotation / cell",
                    "shortcuts": ["F2", "Enter"],
                    "editable": False,
                },
            ],
        }

    def _op_set_shortcut(self, _req: dict[str, Any]) -> dict[str, Any]:
        raise ValueError(
            "shortcut rebinding is not supported by the Rust GPUI frontend yet"
        )

    def _op_reset_shortcut(self, _req: dict[str, Any]) -> dict[str, Any]:
        raise ValueError(
            "shortcut rebinding is not supported by the Rust GPUI frontend yet"
        )

    def _op_ui(self, req: dict[str, Any]) -> dict[str, Any]:
        action = str(req.get("action", "state"))
        return {"result": self._dispatch_ui(action, req)}


def start_ipc_server(
    runtime: BridgeRuntime,
    registry: Any,
    send_event: Callable[[dict[str, Any]], None],
) -> SidecarIpc:
    server = SidecarIpc(runtime, registry, send_event)
    server.start()
    return server


__all__ = ["SidecarIpc", "start_ipc_server"]
