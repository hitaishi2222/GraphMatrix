#!/usr/bin/env python3
"""Packaged-app smoke test for the GraphMatrix Python bridge sidecar.

Launches ``graphmatrix-bridge`` (or ``python -m graphmatrix.bridge`` with
``--python-module``) over stdin/stdout framed JSON and drives the core
six-workspace scenario:

  handshake -> project.new -> CSV import -> edit cell/column -> create graph
  -> add plot -> linear fit -> add result columns -> save -> reopen -> export
  PNG/SVG/PDF

Only the Python standard library is used, so the driver works in a minimal
container with ``python3 -I -S`` and no scientific Python packages. It writes
all fixtures into a temporary directory whose name contains spaces and
non-ASCII characters to exercise path handling.

Usage:
    python packaging/smoke_bridge.py /path/to/graphmatrix-bridge[.exe]
    python packaging/smoke_bridge.py --python-module
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

MAX_FRAME_BYTES = 64 * 1024 * 1024


class SmokeFailure(RuntimeError):
    """Raised when the bridge smoke scenario fails."""


def _encode_frame(payload: dict[str, Any]) -> bytes:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise SmokeFailure("request frame exceeds bridge maximum size")
    return struct.pack("<I", len(body)) + body


def _read_exact(stream: Any, length: int) -> bytes | None:
    chunks: list[bytes] = []
    remaining = length
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            if not chunks:
                return None
            raise SmokeFailure("truncated bridge frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class BridgeProcess:
    def __init__(self, command: list[str], env: dict[str, str], cwd: Path) -> None:
        self.command = command
        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._next_id = 0
        self._eof = False
        self.proc = subprocess.Popen(  # noqa: S603 - explicit path supplied by caller
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=str(cwd),
        )
        if (
            self.proc.stdin is None
            or self.proc.stdout is None
            or self.proc.stderr is None
        ):
            raise SmokeFailure("failed to open bridge pipes")
        self._stdout_thread = threading.Thread(
            target=self._read_stdout, name="smoke-bridge-stdout", daemon=True
        )
        self._stderr_thread = threading.Thread(
            target=self._read_stderr, name="smoke-bridge-stderr", daemon=True
        )
        self._stdout_thread.start()
        self._stderr_thread.start()

    def _read_stdout(self) -> None:
        stream = self.proc.stdout
        assert stream is not None
        try:
            while True:
                header = _read_exact(stream, 4)
                if header is None:
                    break
                (length,) = struct.unpack("<I", header)
                if length > MAX_FRAME_BYTES:
                    self._responses.put(
                        {"__invalid__": f"bridge frame too large: {length}"}
                    )
                    break
                body = _read_exact(stream, length)
                if body is None:
                    self._responses.put({"__invalid__": "truncated bridge frame body"})
                    break
                try:
                    message = json.loads(body.decode("utf-8"))
                except Exception as exc:  # noqa: BLE001
                    self._responses.put({"__invalid__": f"invalid bridge JSON: {exc}"})
                    break
                if not isinstance(message, dict):
                    self._responses.put(
                        {"__invalid__": "bridge response is not a JSON object"}
                    )
                    break
                self._responses.put(message)
        except Exception as exc:  # noqa: BLE001
            self._responses.put({"__invalid__": f"bridge stdout read error: {exc}"})
        finally:
            self._responses.put({"__eof__": True})

    def _read_stderr(self) -> None:
        stream = self.proc.stderr
        assert stream is not None
        try:
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                self._stderr_lines.append(line)
        except Exception:  # noqa: BLE001 - diagnostics only
            pass

    def stderr_text(self) -> str:
        return "\n".join(self._stderr_lines)

    def _write(self, payload: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        try:
            self.proc.stdin.write(_encode_frame(payload))
            self.proc.stdin.flush()
        except OSError as exc:
            raise SmokeFailure(f"could not write to bridge: {exc}") from exc

    def call(
        self, method: str, params: dict[str, Any] | None = None, timeout: float = 120.0
    ) -> dict[str, Any]:
        if self._eof:
            raise SmokeFailure(f"bridge already closed before {method}")
        self._next_id += 1
        request_id = self._next_id
        self._write({"id": request_id, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SmokeFailure(
                    f"timed out waiting for bridge response to {method}\n"
                    f"{self._stderr_tail()}"
                )
            try:
                message = self._responses.get(timeout=remaining)
            except queue.Empty:
                continue
            if "__invalid__" in message:
                raise SmokeFailure(str(message["__invalid__"]))
            if "__eof__" in message:
                self._eof = True
                raise SmokeFailure(
                    f"bridge exited before replying to {method} "
                    f"(exit code {self.proc.poll()})\n{self._stderr_tail()}"
                )
            if message.get("id") != request_id:
                # Ignore unsolicited event frames (they have no id); anything
                # else with a mismatched id is a protocol error.
                if message.get("id") is None:
                    continue
                raise SmokeFailure(
                    f"bridge response id mismatch: expected {request_id}, "
                    f"got {message.get('id')} for {method}"
                )
            if not message.get("ok"):
                raise SmokeFailure(
                    f"bridge method {method} failed: {message.get('error')} "
                    f"(code {message.get('code')})\n{self._stderr_tail()}"
                )
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    def _stderr_tail(self) -> str:
        lines = self._stderr_lines[-25:]
        return "--- bridge stderr ---\n" + "\n".join(lines) if lines else ""

    def close(self) -> None:
        if self.proc.stdin is not None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        self._stdout_thread.join(timeout=2)
        self._stderr_thread.join(timeout=2)

    def terminate(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)


def _build_command(args: argparse.Namespace) -> tuple[list[str], dict[str, str], Path]:
    if args.python_module:
        repo = Path(__file__).resolve().parent.parent
        src = repo / "src"
        env = dict(os.environ)
        previous = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(src) + (os.pathsep + previous if previous else "")
        env["GRAPHMATRIX_SIDECAR_IPC"] = "0"
        return [sys.executable, "-m", "graphmatrix.bridge"], env, repo

    if not args.bridge:
        raise SmokeFailure("a path to graphmatrix-bridge is required")
    executable = Path(args.bridge).expanduser().resolve()
    if not executable.is_file():
        raise SmokeFailure(f"bridge executable not found: {executable}")
    env = dict(os.environ)
    # Make sure a packaged binary does not silently fall back to a source
    # checkout or a developer's Python environment.
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(key, None)
    env["GRAPHMATRIX_SIDECAR_IPC"] = "0"
    env.setdefault("MPLBACKEND", "Agg")
    return [str(executable)], env, executable.parent


def _write_smoke_csv(path: Path) -> tuple[float, float]:
    lines = ["x,y"]
    for index in range(12):
        x = float(index) * 0.5
        y = 1.75 + 2.5 * x + 0.01 * ((index % 3) - 1)
        lines.append(f"{x:.6f},{y:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1.75, 2.5


def run_scenario(bridge: BridgeProcess, work: Path) -> None:
    handshake = bridge.call("app.handshake", {"protocol_version": 1})
    if handshake.get("protocol_version") != 1:
        raise SmokeFailure(f"unexpected protocol version: {handshake!r}")
    capabilities = handshake.get("capabilities") or {}
    if not capabilities.get("export", False):
        raise SmokeFailure("bridge handshake did not advertise export support")

    new_result = bridge.call("project.new", {})
    if "snapshot" not in new_result:
        raise SmokeFailure("project.new did not return a snapshot")

    csv_path = work / "smoke data ünicode.csv"
    intercept, slope = _write_smoke_csv(csv_path)
    imported = bridge.call("import.run", {"path": str(csv_path)})
    if int(imported.get("rows", 0)) != 12:
        raise SmokeFailure(f"unexpected imported row count: {imported!r}")
    sheet = f"{imported['book']}/{imported['sheet']}"

    block = bridge.call("worksheet.rows", {"sheet": sheet, "start": 0, "end": 12})
    columns = [str(column.get("name")) for column in block.get("columns") or []]
    if len(columns) < 2:
        raise SmokeFailure(f"import did not create two columns: {columns!r}")
    x_name, y_name = columns[0], columns[1]

    # Edit a cell in the imported data and update column metadata.
    bridge.call(
        "worksheet.set_cells",
        {"sheet": sheet, "start": "B2", "values": [[3.2]]},
    )
    bridge.call(
        "worksheet.column_field",
        {"sheet": sheet, "column": y_name, "field": "units", "value": "a.u."},
    )
    block = bridge.call("worksheet.rows", {"sheet": sheet, "start": 1, "end": 2})
    if not block.get("rows"):
        raise SmokeFailure("edited worksheet row is missing")
    cells = block["rows"][0].get("cells") or []
    try:
        edited_value = float(cells[1])
    except (IndexError, TypeError, ValueError) as exc:
        raise SmokeFailure(f"edited cell did not round-trip: {cells!r}") from exc
    if abs(edited_value - 3.2) > 1e-6:
        raise SmokeFailure(f"edited cell value mismatch: {edited_value!r}")
    col_meta = {c.get("name"): c for c in block.get("columns") or []}
    if (col_meta.get(y_name) or {}).get("units") != "a.u.":
        raise SmokeFailure("column metadata edit did not persist")

    created = bridge.call(
        "graph.create",
        {"name": "SmokeGraph", "title": "Smoke linear fit", "graph_type": "simple"},
    )
    graph_name = str(created.get("graph") or "SmokeGraph")
    bridge.call(
        "graph.add_plot",
        {
            "sheet": sheet,
            "x": x_name,
            "y": y_name,
            "legend": "Smoke data",
            "style": "line+symbol",
            "symbol": "o",
        },
    )

    analysis = bridge.call(
        "analysis.run",
        {"tool": "linear", "sheet": sheet, "x": x_name, "y": y_name},
    )
    curves = analysis.get("curves") or {}
    fit_curve = curves.get("Fit") or next(iter(curves.values()), None)
    if not isinstance(fit_curve, dict) or not fit_curve.get("x"):
        raise SmokeFailure("linear analysis did not return a fit curve")
    added = bridge.call(
        "analysis.add_columns",
        {
            "sheet": sheet,
            "columns": {
                "Fit_X": {"y": fit_curve["x"], "role": "X"},
                "Fit_Y": {"y": fit_curve["y"], "role": "Y"},
            },
        },
    )
    if int(added.get("added", 0)) < 2:
        raise SmokeFailure(f"analysis.add_columns added too few columns: {added!r}")
    # Confirm the fitted slope is sane (data was generated with slope ~2.5).
    parameters = analysis.get("parameters") or []
    slope_value = next(
        (
            p.get("value")
            for p in parameters
            if str(p.get("name", "")).lower() == "slope"
        ),
        None,
    )
    if slope_value is None or abs(float(slope_value) - slope) > 0.25:
        raise SmokeFailure(
            f"unexpected linear fit slope {slope_value!r} (intercept {intercept})"
        )

    project_path = work / "smoke project ünicode.rsproj"
    saved = bridge.call("project.save", {"path": str(project_path)})
    if not project_path.is_file() or project_path.stat().st_size == 0:
        raise SmokeFailure(f"project did not save to {project_path}")
    if saved.get("path") and Path(saved["path"]) != project_path:
        # Project.save returns the resolved path; accept either if contents exist.
        if not Path(saved["path"]).is_file():
            raise SmokeFailure(f"project.save reported missing file: {saved!r}")

    opened = bridge.call("project.open", {"path": str(project_path)})
    snapshot = opened.get("snapshot") or {}
    if "project" not in snapshot:
        raise SmokeFailure("project.open did not return a snapshot")
    reopened_columns = [
        column.get("name")
        for column in (snapshot.get("worksheet") or {}).get("columns") or []
    ]
    if "Fit_X" not in reopened_columns or "Fit_Y" not in reopened_columns:
        # Some snapshots expose only the active sheet; fall back to rows API.
        reopened_block = bridge.call(
            "worksheet.rows", {"sheet": sheet, "start": 0, "end": 1}
        )
        reopened_columns = [
            column.get("name") for column in reopened_block.get("columns") or []
        ]
    if "Fit_X" not in reopened_columns or "Fit_Y" not in reopened_columns:
        raise SmokeFailure(f"result columns missing after reopen: {reopened_columns!r}")

    for extension in ("png", "svg", "pdf"):
        output = work / f"smoke graph ünicode.{extension}"
        exported = bridge.call(
            "export.graph",
            {"graph": graph_name, "path": str(output), "dpi": 120},
        )
        if not output.is_file() or output.stat().st_size == 0:
            raise SmokeFailure(f"export.graph did not write {output}")
        reported = exported.get("path")
        if reported and not Path(reported).is_file():
            raise SmokeFailure(f"export.graph reported missing file: {reported!r}")

    stderr = bridge.stderr_text()
    lower = stderr.lower()
    for marker in (
        "traceback (most recent call last)",
        "framing error",
        "bridge protocol mismatch",
        "failed to start",
        "write error",
    ):
        if marker in lower:
            raise SmokeFailure(
                f"bridge stderr contained protocol/runtime error {marker!r}:\n{stderr}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "bridge",
        nargs="?",
        help="path to packaged graphmatrix-bridge executable (or .exe on Windows)",
    )
    parser.add_argument(
        "--python-module",
        action="store_true",
        help="run `python -m graphmatrix.bridge` from the source tree instead",
    )
    args = parser.parse_args(argv)
    if not args.python_module and not args.bridge:
        parser.error("provide the path to graphmatrix-bridge or pass --python-module")

    temp_root = Path(tempfile.mkdtemp(prefix="Graph Matrix ünicode "))
    work = temp_root / "Graph Matrix ünicode work"
    work.mkdir(parents=True, exist_ok=True)
    bridge: BridgeProcess | None = None
    try:
        command, env, cwd = _build_command(args)
        # Exercise a working directory with spaces/non-ASCII in the bridge.
        run_cwd = work if not args.python_module else cwd
        bridge = BridgeProcess(command, env, cwd=run_cwd)
        run_scenario(bridge, work)
        bridge.close()
        bridge = None
        print(
            "PASS: packaged bridge smoke test (handshake, import, edit, plot, "
            "fit, result columns, save/reopen, PNG/SVG/PDF export)"
        )
        return 0
    except (SmokeFailure, OSError, subprocess.SubprocessError) as exc:
        print(f"FAIL: bridge smoke test: {exc}", file=sys.stderr)
        if bridge is not None:
            stderr_tail = bridge._stderr_tail()
            if stderr_tail:
                print(stderr_tail, file=sys.stderr)
            bridge.terminate()
        return 1
    finally:
        if bridge is not None:
            bridge.terminate()
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
