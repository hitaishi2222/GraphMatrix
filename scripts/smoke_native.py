#!/usr/bin/env python3
"""Run the native UI smoke check against an in-tree GraphMatrix binary.

Finds ``target/release/graphmatrix-gpui`` (or the debug build), then delegates
to ``packaging/smoke_ui.py``. Prints SKIP (exit 0) when no binary has been
built yet so it is safe to include in developer/CI jobs that may run without a
Rust build; pass ``--strict`` to require the binary and headless display.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _find_binary(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit
    names = (
        ["graphmatrix-gpui.exe", "graphmatrix-gpui"]
        if sys.platform == "win32"
        else ["graphmatrix-gpui"]
    )
    for profile in ("release", "debug"):
        for name in names:
            candidate = ROOT / "target" / profile / name
            if candidate.is_file():
                return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, help="explicit graphmatrix-gpui path")
    parser.add_argument("--bridge", type=Path, help="explicit bundled bridge path")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="use --smoke-test mode instead of --demo",
    )
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    binary = _find_binary(args.binary)
    if binary is None or not binary.is_file():
        target = args.binary or (ROOT / "target/release/graphmatrix-gpui")
        message = f"UI binary not built yet: {target}"
        if args.strict:
            print(f"FAIL: {message}", file=sys.stderr)
            return 1
        print(f"SKIP: {message}")
        return 0

    import subprocess

    command = [
        sys.executable,
        str(ROOT / "packaging" / "smoke_ui.py"),
        str(binary),
        "--timeout",
        str(args.timeout),
    ]
    if args.bridge:
        command.extend(["--bridge", str(args.bridge)])
    if args.smoke_test:
        command.append("--smoke-test")
    if args.strict:
        command.append("--strict")
    return subprocess.call(command)  # noqa: S603 - fixed local script


if __name__ == "__main__":
    raise SystemExit(main())
