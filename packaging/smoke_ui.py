#!/usr/bin/env python3
"""Launch smoke test for the native GraphMatrix UI binary.

Starts the UI with ``--demo`` (or ``--smoke-test`` when requested) under
``xvfb-run`` on headless Linux, directly on Windows/macOS, and verifies from
stderr that it connected to the Python bridge sidecar rather than silently
falling back to embedded demo data.

In ``--demo`` mode the UI is expected to keep running until the timeout; a
clean exit (code 0) is also accepted. ``--smoke-test`` mode (for binaries that
implement the self-terminating smoke path) requires a zero exit code.

Only the Python standard library is used so a clean CI container without
scientific Python can run the driver with ``python3 -I -S``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

CONNECTED_MARKER = "connected to Python bridge"
SMOKE_OK_MARKER = "graphmatrix-gpui smoke: ok"
EXTRA_FAILURE_MARKERS = (
    "Python bridge unavailable",
    "Python sidecar unavailable",
    "bridge protocol mismatch",
    "using embedded",
    "using explicit demo snapshot",
    "bridge disabled",
)


def _command_prefix(
    *, strict: bool, needs_display: bool
) -> tuple[list[str], str | None]:
    if (
        needs_display
        and sys.platform.startswith("linux")
        and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    ):
        xvfb = shutil.which("xvfb-run")
        if not xvfb:
            message = (
                "no DISPLAY/WAYLAND_DISPLAY and xvfb-run is not installed; "
                "install xvfb to smoke-test the UI on headless Linux"
            )
            if strict:
                raise RuntimeError(message)
            return [], f"SKIP: {message}"
        return [xvfb, "-a"], None
    return [], None


def _terminate_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            subprocess.run(  # noqa: S603 - fixed Windows taskkill helper
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        except Exception:  # noqa: BLE001
            proc.kill()
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()


def run_ui_smoke(
    ui: Path,
    *,
    bridge: Path | None = None,
    timeout: float = 15.0,
    mode: str = "demo",
    strict: bool = False,
) -> int:
    if not ui.is_file():
        message = f"UI binary not found: {ui}"
        if strict:
            print(f"FAIL: {message}", file=sys.stderr)
            return 1
        print(f"SKIP: {message}")
        return 0
    if bridge is not None and not bridge.is_file():
        print(f"FAIL: bundled bridge not found: {bridge}", file=sys.stderr)
        return 1
    prefix, skip = _command_prefix(strict=strict, needs_display=(mode != "smoke-test"))
    if skip:
        print(skip)
        return 0

    flag = "--smoke-test" if mode == "smoke-test" else "--demo"
    command = [*prefix, str(ui), flag]
    env = dict(os.environ)
    env.pop("GRAPHMATRIX_NO_BRIDGE", None)
    env["GRAPHMATRIX_SIDECAR_IPC"] = "0"
    if bridge is not None:
        env["GRAPHMATRIX_BRIDGE"] = str(bridge.resolve())
    if sys.platform.startswith("linux"):
        env.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")

    popen_kwargs: dict[str, object] = {}
    if not sys.platform.startswith("win"):
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(  # noqa: S603 - explicit binary supplied by caller
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        env=env,
        **popen_kwargs,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _terminate_tree(proc)
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
    returncode = proc.returncode

    combined = f"{stdout}\n{stderr}"
    if mode == "smoke-test":
        success_marker = SMOKE_OK_MARKER in combined or CONNECTED_MARKER in combined
        expected = "graphmatrix-gpui smoke: ok"
    else:
        success_marker = CONNECTED_MARKER in combined
        expected = "connected to Python bridge"
    if not success_marker:
        print(
            f"FAIL: UI did not log {expected!r} "
            f"(mode={mode}, timed_out={timed_out}, rc={returncode})",
            file=sys.stderr,
        )
        print("--- UI stdout/stderr (tail) ---", file=sys.stderr)
        print("\n".join(combined.splitlines()[-40:]), file=sys.stderr)
        return 1
    lowered = combined.lower()
    if any(marker.lower() in lowered for marker in EXTRA_FAILURE_MARKERS):
        print(
            "FAIL: UI fell back to embedded data or reported a sidecar/bridge failure",
            file=sys.stderr,
        )
        print("\n".join(combined.splitlines()[-40:]), file=sys.stderr)
        return 1
    if "panicked at" in combined:
        print("FAIL: UI panicked during smoke launch", file=sys.stderr)
        print("\n".join(combined.splitlines()[-40:]), file=sys.stderr)
        return 1

    if mode == "smoke-test":
        if timed_out or returncode != 0:
            print(
                f"FAIL: --smoke-test did not exit cleanly "
                f"(timed_out={timed_out}, rc={returncode})",
                file=sys.stderr,
            )
            print("\n".join(combined.splitlines()[-40:]), file=sys.stderr)
            return 1
        print("PASS: UI --smoke-test connected to bundled bridge and exited cleanly")
        return 0
    if not timed_out and returncode != 0:
        print(
            f"FAIL: UI exited with code {returncode} before smoke timeout",
            file=sys.stderr,
        )
        print("\n".join(combined.splitlines()[-40:]), file=sys.stderr)
        return 1
    state = (
        "timed out as expected (interactive --demo UI)"
        if timed_out
        else "exited cleanly"
    )
    print(f"PASS: UI connected to bundled bridge under --demo ({state})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ui", type=Path, help="path to graphmatrix-gpui binary")
    parser.add_argument(
        "--bridge",
        type=Path,
        help="path to bundled graphmatrix-bridge (sets GRAPHMATRIX_BRIDGE)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=15.0,
        help="seconds to let the demo UI run before expecting it to stay alive",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="invoke --smoke-test and require a clean zero exit",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail instead of skipping when the binary or xvfb-run is missing",
    )
    args = parser.parse_args(argv)
    mode = "smoke-test" if args.smoke_test else "demo"
    try:
        return run_ui_smoke(
            args.ui,
            bridge=args.bridge,
            timeout=args.timeout,
            mode=mode,
            strict=args.strict,
        )
    except RuntimeError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
