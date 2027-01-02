"""Live control socket for the Rust GPUI window's sidecar process.

The Rust app spawns ``python -m graphmatrix.bridge`` as a stdio sidecar. This
module adds a same-user local socket — a Unix-domain socket on POSIX and a
loopback TCP port on Windows (the same endpoint format the MCP server and
``graphmatrix.core.ipc`` expect) so MCP live tools and agents can inspect and
edit the open project, and send UI actions to the running Rust window.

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
import secrets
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
    "memory",
)


_USE_TCP = os.name == "nt" or not hasattr(socket, "AF_UNIX")


def _state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    d = base / "graphmatrix"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _process_alive(pid: int) -> bool:
    from graphmatrix.core.instance import process_alive

    return process_alive(pid)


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


def _hypr_focus_window(
    hyprctl_bin: str, address: str, workspace_id: Any = None
) -> bool:
    """Focus a Hyprland window, handling both dispatch APIs."""
    if not address:
        return False
    with contextlib.suppress(Exception):
        res = subprocess.run(  # noqa: S603 - fixed Hyprland helper
            [hyprctl_bin, "dispatch", "focuswindow", f"address:{address}"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if (
            res.returncode == 0
            and not res.stderr.strip()
            and "error:" not in res.stdout.lower()
        ):
            return True
    with contextlib.suppress(Exception):
        res = subprocess.run(  # noqa: S603 - Hyprland 0.57+ Lua dispatch
            [
                hyprctl_bin,
                "eval",
                f'hl.dispatch(hl.dsp.focus({{window = "address:{address}"}}))',
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if (
            res.returncode == 0
            and not res.stderr.strip()
            and "error:" not in res.stdout.lower()
        ):
            return True
    if workspace_id is not None:
        with contextlib.suppress(Exception):
            subprocess.run(  # noqa: S603 - fixed Hyprland helper
                [hyprctl_bin, "dispatch", "workspace", str(workspace_id)],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        with contextlib.suppress(Exception):
            subprocess.run(  # noqa: S603 - Hyprland 0.57+ Lua dispatch
                [
                    hyprctl_bin,
                    "eval",
                    f'hl.dispatch(hl.dsp.focus({{workspace = "{workspace_id}"}}))',
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
    return False


def _hypr_json(hyprctl_bin: str, *args: str) -> Any:
    with contextlib.suppress(Exception):
        res = subprocess.run(  # noqa: S603 - fixed Hyprland helper
            [hyprctl_bin, *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0:
            return json.loads(res.stdout)
    return None


def _encode_png(
    path: Path, width: int, height: int, bgr_bottom_up: bytes, stride: int
) -> None:
    """Write 24-bit BGR bottom-up rows as a PNG without extra dependencies."""
    import struct
    import zlib

    rows = []
    for y in range(height):
        offset = (height - 1 - y) * stride
        row = bgr_bottom_up[offset : offset + width * 3]
        rgb = bytearray(width * 3)
        rgb[0::3] = row[2::3]
        rgb[1::3] = row[1::3]
        rgb[2::3] = row[0::3]
        rows.append(b"\x00" + bytes(rgb))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def _screenshot_window_windows(out: Path) -> dict[str, Any]:
    """Capture only the GraphMatrix window using Win32 GDI."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001 - older Windows lacks shcore
        with contextlib.suppress(Exception):
            user32.SetProcessDPIAware()

    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.SetActiveWindow.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

    parent = os.getppid()
    candidates: list[tuple[int, int, int]] = []
    enum_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def enum_proc(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if 0 < length < 256:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
        if pid.value == parent:
            priority = 2
        elif "GraphMatrix" in title:
            priority = 1
        else:
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        area = (rect.right - rect.left) * (rect.bottom - rect.top)
        if area > 0:
            candidates.append((priority, area, int(hwnd)))
        return True

    user32.EnumWindows.argtypes = [enum_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumWindows(enum_type(enum_proc), 0)
    if not candidates:
        raise RuntimeError("no running GraphMatrix window found")
    hwnd = max(candidates)[2]

    rect = wintypes.RECT()
    dwmapi = ctypes.windll.dwmapi
    dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd, 9, ctypes.cast(ctypes.byref(rect), ctypes.c_void_p), ctypes.sizeof(rect)
    )
    if (
        hr != 0 or rect.right <= rect.left or rect.bottom <= rect.top
    ) and not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError("could not read the GraphMatrix window bounds")
    left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
    width = right - left
    height = bottom - top
    if width <= 0 or height <= 0:
        raise RuntimeError("GraphMatrix window has no size")

    kernel32 = ctypes.windll.kernel32
    prev = user32.GetForegroundWindow()
    attached = False
    fg_tid = 0
    try:
        if prev != hwnd:
            if prev:
                fg_tid = user32.GetWindowThreadProcessId(prev, None)
            cur_tid = kernel32.GetCurrentThreadId()
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetActiveWindow(hwnd)
            time.sleep(0.3)

        user32.GetDC.argtypes = [wintypes.HWND]
        user32.GetDC.restype = ctypes.c_void_p
        user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
        gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
        gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
        gdi32.CreateCompatibleBitmap.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
        ]
        gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
        gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.SelectObject.restype = ctypes.c_void_p
        gdi32.BitBlt.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.DWORD,
        ]
        gdi32.BitBlt.restype = wintypes.BOOL
        gdi32.GetDIBits.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.UINT,
        ]
        gdi32.GetDIBits.restype = ctypes.c_int
        gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
        gdi32.DeleteDC.argtypes = [ctypes.c_void_p]

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        screen_dc = mem_dc = bitmap = old_bitmap = None
        try:
            screen_dc = user32.GetDC(None)
            mem_dc = gdi32.CreateCompatibleDC(screen_dc)
            bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
            if not screen_dc or not mem_dc or not bitmap:
                raise RuntimeError("could not create a Windows capture surface")
            old_bitmap = gdi32.SelectObject(mem_dc, bitmap)
            if not gdi32.BitBlt(
                mem_dc,
                0,
                0,
                width,
                height,
                screen_dc,
                left,
                top,
                0x00CC0020 | 0x40000000,
            ):
                raise RuntimeError(
                    "BitBlt failed while capturing the GraphMatrix window"
                )
            stride = ((width * 3 + 3) // 4) * 4
            pixels = ctypes.create_string_buffer(stride * height)
            header = BITMAPINFOHEADER()
            header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            header.biWidth = width
            header.biHeight = height
            header.biPlanes = 1
            header.biBitCount = 24
            header.biCompression = 0
            if not gdi32.GetDIBits(
                mem_dc,
                bitmap,
                0,
                height,
                ctypes.cast(pixels, ctypes.c_void_p),
                ctypes.cast(ctypes.byref(header), ctypes.c_void_p),
                0,
            ):
                raise RuntimeError(
                    "GetDIBits failed while capturing the GraphMatrix window"
                )
            _encode_png(out, width, height, pixels.raw, stride)
        finally:
            if old_bitmap and mem_dc:
                gdi32.SelectObject(mem_dc, old_bitmap)
            if bitmap:
                gdi32.DeleteObject(bitmap)
            if mem_dc:
                gdi32.DeleteDC(mem_dc)
            if screen_dc:
                user32.ReleaseDC(None, screen_dc)
    finally:
        if prev != hwnd and prev and user32.IsWindow(prev):
            with contextlib.suppress(Exception):
                user32.SetForegroundWindow(prev)
        if attached:
            with contextlib.suppress(Exception):
                user32.AttachThreadInput(kernel32.GetCurrentThreadId(), fg_tid, False)

    return {"path": str(out), "width": width, "height": height}


def _screenshot_window(path: str) -> dict[str, Any]:
    """Capture only the GraphMatrix window on Hyprland with grim.

    The screenshot needs the window composited on the current workspace, so
    the helper briefly focuses it. It always restores the user's previous
    focus/workspace afterwards so keystrokes never get redirected into
    GraphMatrix.
    """
    out = Path(path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        return _screenshot_window_windows(out)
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

    # Remember the user's current focus/workspace before borrowing it.
    prev_window = _hypr_json(hyprctl_bin, "activewindow", "-j")
    prev_address = ""
    if isinstance(prev_window, dict):
        prev_address = str(prev_window.get("address", "") or "")
    prev_workspace = _hypr_json(hyprctl_bin, "activeworkspace", "-j")
    prev_workspace_id = None
    if isinstance(prev_workspace, dict) and prev_workspace.get("id") is not None:
        prev_workspace_id = prev_workspace.get("id")

    switched = False
    if not target.get("active", False):
        address = str(target.get("address", ""))
        workspace = target.get("workspace", {})
        workspace_id = workspace.get("id") if isinstance(workspace, dict) else None
        switched = True
        _hypr_focus_window(hyprctl_bin, address, workspace_id)
        time.sleep(0.25)
    try:
        wx, wy = (int(v) for v in target.get("at", [0, 0]))
        ww, wh = (int(v) for v in target.get("size", [0, 0]))
        if ww <= 0 or wh <= 0:
            raise RuntimeError("GraphMatrix window has no size")
        cmd = [
            grim_bin,
            "-g",
            f"{wx},{wy} {ww}x{wh}",
            str(out),
        ]
        shot = subprocess.run(  # noqa: S603 - grim path from shutil.which
            cmd, capture_output=True, text=True, timeout=15, check=False
        )
        if shot.returncode != 0 or not out.exists():
            raise RuntimeError(f"grim failed: {shot.stderr.strip() or 'no output'}")
    finally:
        if switched:
            if prev_address:
                _hypr_focus_window(hyprctl_bin, prev_address, prev_workspace_id)
            elif prev_workspace_id is not None:
                with contextlib.suppress(Exception):
                    subprocess.run(  # noqa: S603 - fixed Hyprland helper
                        [
                            hyprctl_bin,
                            "dispatch",
                            "workspace",
                            str(prev_workspace_id),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=3,
                        check=False,
                    )
                with contextlib.suppress(Exception):
                    subprocess.run(  # noqa: S603 - Hyprland 0.57+ Lua dispatch
                        [
                            hyprctl_bin,
                            "eval",
                            f'hl.dispatch(hl.dsp.focus({{workspace = "{prev_workspace_id}"}}))',
                        ],
                        capture_output=True,
                        text=True,
                        timeout=3,
                        check=False,
                    )
    with out.open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("grim did not produce a PNG screenshot")
    width = int.from_bytes(header[16:20], "big")
    height = int.from_bytes(header[20:24], "big")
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
        self._use_tcp = _USE_TCP
        self._token = secrets.token_hex(32)
        self._path = _state_dir() / f"ipc-{os.getpid()}.sock"
        self._endpoint_file = _state_dir() / f"ipc-{os.getpid()}.json"
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None

    # -- lifecycle -----------------------------------------------------------
    def start(self) -> None:
        _cleanup_state_dir()
        if self._use_tcp:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            sock.listen(16)
            sock.settimeout(0.5)
            host, port = sock.getsockname()[:2]
            payload = {
                "pid": os.getpid(),
                "kind": "tcp",
                "host": host,
                "port": port,
                "token": self._token,
            }
        else:
            with contextlib.suppress(FileNotFoundError):
                self._path.unlink()
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(str(self._path))
            with contextlib.suppress(OSError):
                os.chmod(self._path, 0o600)
            sock.listen(16)
            sock.settimeout(0.5)
            payload = {
                "pid": os.getpid(),
                "kind": "unix",
                "path": str(self._path),
                "token": self._token,
            }
        self._socket = sock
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
        if not self._use_tcp:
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
                        if not isinstance(req, dict) or req.get("token") != self._token:
                            raise PermissionError("unauthorized sidecar IPC request")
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

    def _op_memory(self, _req: dict[str, Any]) -> dict[str, Any]:
        from .services import v020

        with self._lock:
            return v020.diagnostics_memory(self.runtime)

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
        from graphmatrix.core.scripting.api import make_namespace

        done = threading.Event()
        box: dict[str, Any] = {}

        def execute() -> None:
            try:
                with self._lock:
                    self.runtime.demo_mode = False
                    state = self.runtime.state
                    before = {id(g) for g in state.project.graphs}
                    start_node_id = state.commands.current_id
                    # Reuse the runtime's API so live selection/view state
                    # persists across calls (e.g. select_range -> selection_result).
                    api = self.runtime._api()
                    ns = make_namespace(api)
                    buf, err = io.StringIO(), io.StringIO()
                    try:
                        with (
                            contextlib.redirect_stdout(buf),
                            contextlib.redirect_stderr(err),
                        ):
                            exec(compile(code, "<ipc>", "exec"), ns)  # noqa: S102
                    except Exception:
                        # Roll back every command pushed by this script so a
                        # failed live_run never leaves partial invisible edits.
                        with contextlib.suppress(Exception):
                            if state.commands.current_id != start_node_id:
                                state.commands.goto(start_node_id)
                                self.runtime.state.dirty = True
                        raise
                    stdout_text = buf.getvalue()
                    stderr_text = err.getvalue()
                    sel = getattr(api, "_selection", None)
                    if sel is not None:
                        if getattr(sel, "active", False):
                            sel_state = sel.to_dict()
                            sel_state["rows"] = [int(r) for r in sel.rows]
                            self.runtime.selection_state = sel_state
                        else:
                            self.runtime.selection_state = (
                                self.runtime._default_selection()
                            )
                    new_graphs = [
                        g.name for g in state.project.graphs if id(g) not in before
                    ]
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
        width_mm = req.get("width_mm")
        height_mm = req.get("height_mm")
        with self._lock:
            result = export_graphs(
                self.runtime.state.project,
                self.runtime.state.commands,
                graphs=graphs,
                out_dir=str(req.get("out_dir", ".")),
                format=str(req.get("format", "pdf")),
                dpi=int(req.get("dpi", 300)),
                width_mm=float(width_mm) if width_mm is not None else None,
                height_mm=float(height_mm) if height_mm is not None else None,
                transparent=bool(req.get("transparent", False)),
                white_background=bool(req.get("white_background", False)),
            )
        return {"files": result.get("files", [])}

    def _op_screenshot(self, req: dict[str, Any]) -> dict[str, Any]:
        path = req.get("path")
        if not path:
            raise ValueError("op 'screenshot' requires a 'path'")
        return _screenshot_window(str(path))

    def _shortcuts_file(self) -> Path:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        directory = base / "graphmatrix"
        directory.mkdir(parents=True, exist_ok=True)
        return directory / "shortcuts.json"

    def _shortcut_defaults(self) -> list[dict[str, Any]]:
        return [
            {
                "action_id": "file.save",
                "label": "Save project",
                "menu": "File",
                "defaults": ["Ctrl+S"],
            },
            {
                "action_id": "file.open",
                "label": "Open project",
                "menu": "File",
                "defaults": ["Ctrl+O"],
            },
            {
                "action_id": "edit.undo",
                "label": "Undo",
                "menu": "Edit",
                "defaults": ["Ctrl+Z"],
            },
            {
                "action_id": "edit.redo",
                "label": "Redo",
                "menu": "Edit",
                "defaults": ["Ctrl+Shift+Z", "Ctrl+Y"],
            },
            {
                "action_id": "tools.palette",
                "label": "Command palette",
                "menu": "Tools",
                "defaults": ["Ctrl+K"],
            },
            {
                "action_id": "tools.preferences",
                "label": "Preferences",
                "menu": "Tools",
                "defaults": ["Ctrl+,"],
            },
            {
                "action_id": "export.graph",
                "label": "Export figure",
                "menu": "Export",
                "defaults": ["Ctrl+E"],
            },
            {
                "action_id": "view.zen",
                "label": "Maximize figure (Zen)",
                "menu": "View",
                "defaults": ["F11", "Ctrl+Shift+M"],
            },
        ]

    def _shortcut_overrides(self) -> dict[str, list[str]]:
        path = self._shortcuts_file()
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {
            str(key): [str(item) for item in value]
            if isinstance(value, list)
            else [str(value)]
            for key, value in raw.items()
            if value is not None
        }

    def _write_shortcut_overrides(self, overrides: dict[str, list[str]]) -> None:
        self._shortcuts_file().write_text(
            json.dumps(overrides, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def _shortcut_entries(self) -> list[dict[str, Any]]:
        overrides = self._shortcut_overrides()
        entries: list[dict[str, Any]] = []
        for item in self._shortcut_defaults():
            action_id = item["action_id"]
            defaults = list(item["defaults"])
            current = list(overrides[action_id]) if action_id in overrides else defaults
            entries.append(
                {
                    **item,
                    "shortcuts": current,
                    "customized": current != defaults,
                }
            )
        return entries

    def _op_shortcuts(self, _req: dict[str, Any]) -> dict[str, Any]:
        return {
            "shortcuts": self._shortcut_entries(),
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

    @staticmethod
    def _normalize_shortcut(shortcut: str) -> str:
        text = shortcut.strip()
        if not text:
            return ""
        parts = [part.strip() for part in text.split("+") if part.strip()]
        mods = {
            "ctrl": "Ctrl",
            "control": "Ctrl",
            "shift": "Shift",
            "alt": "Alt",
            "meta": "Meta",
            "super": "Meta",
        }
        normalized: list[str] = []
        key = ""
        for part in parts:
            low = part.lower()
            if low in mods:
                if mods[low] not in normalized:
                    normalized.append(mods[low])
            else:
                key = part
        if not key:
            raise ValueError(f"shortcut needs a key: {shortcut!r}")
        if len(key) == 1 and key.isalpha():
            key = key.upper()
        known_keys = {
            "escape",
            "esc",
            "enter",
            "return",
            "tab",
            "space",
            "delete",
            "del",
            "backspace",
            "home",
            "end",
            "pageup",
            "pagedown",
            "up",
            "down",
            "left",
            "right",
            "insert",
            "f1",
            "f2",
            "f3",
            "f4",
            "f5",
            "f6",
            "f7",
            "f8",
            "f9",
            "f10",
            "f11",
            "f12",
        }
        if len(key) > 1:
            if key.lower() not in known_keys:
                raise ValueError(f"invalid shortcut key: {key!r}")
            key = key.lower()
        order = {"Ctrl": 0, "Shift": 1, "Alt": 2, "Meta": 3}
        normalized.sort(key=lambda m: order.get(m, 99))
        normalized.append(key)
        return "+".join(normalized)

    def _notify_shortcuts_changed(self) -> None:
        with contextlib.suppress(Exception):
            self.send_event(
                {
                    "event": "ui",
                    "event_id": None,
                    "action": "shortcuts.reload",
                }
            )

    def _op_set_shortcut(self, req: dict[str, Any]) -> dict[str, Any]:
        action_id = str(req.get("action_id") or "").strip()
        if not action_id:
            raise ValueError("set_shortcut requires 'action_id'")
        defaults = {
            i["action_id"]: list(i["defaults"]) for i in self._shortcut_defaults()
        }
        if action_id not in defaults:
            raise ValueError(f"unknown action_id: {action_id!r}")
        shortcut_raw = req.get("shortcut", "")
        if isinstance(shortcut_raw, list):
            shortcut_raw = shortcut_raw[0] if shortcut_raw else ""
        shortcut = self._normalize_shortcut(str(shortcut_raw))
        current = {
            i["action_id"]: list(i["shortcuts"]) for i in self._shortcut_entries()
        }
        if shortcut:
            for other_id, values in current.items():
                if other_id == action_id:
                    continue
                if any(v.lower() == shortcut.lower() for v in values):
                    raise ValueError(
                        f"shortcut {shortcut!r} is already used by {other_id}"
                    )
        overrides = self._shortcut_overrides()
        new_value = [shortcut] if shortcut else []
        if new_value == defaults[action_id]:
            overrides.pop(action_id, None)
        else:
            overrides[action_id] = new_value
        self._write_shortcut_overrides(overrides)
        self._notify_shortcuts_changed()
        entry = next(
            item for item in self._shortcut_entries() if item["action_id"] == action_id
        )
        return {"shortcut": entry, "action": entry}

    def _op_reset_shortcut(self, req: dict[str, Any]) -> dict[str, Any]:
        action_id = str(req.get("action_id") or "").strip()
        defaults = {
            i["action_id"]: list(i["defaults"]) for i in self._shortcut_defaults()
        }
        overrides = self._shortcut_overrides()
        if action_id:
            if action_id not in defaults:
                raise ValueError(f"unknown action_id: {action_id!r}")
            overrides.pop(action_id, None)
        else:
            overrides.clear()
        self._write_shortcut_overrides(overrides)
        self._notify_shortcuts_changed()
        entries = self._shortcut_entries()
        result: dict[str, Any] = {
            "reset": action_id or "all",
            "shortcuts": entries,
        }
        if action_id:
            entry = next(
                (item for item in entries if item["action_id"] == action_id), None
            )
            result["shortcut"] = entry
            result["action"] = entry
        else:
            result["action"] = None
        return result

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
