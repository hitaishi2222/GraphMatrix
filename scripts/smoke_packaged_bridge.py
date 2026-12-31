#!/usr/bin/env python3
"""Build the frozen Python sidecar with PyInstaller and run the packaged smoke test."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="graphmatrix-sidecar-") as tmp:
        tmp_path = Path(tmp)
        dist = tmp_path / "dist"
        work = tmp_path / "build"
        build = subprocess.run(  # noqa: S603 - fixed repo script
            [
                sys.executable,
                "-m",
                "PyInstaller",
                str(ROOT / "packaging" / "bridge.spec"),
                "--noconfirm",
                "--clean",
                "--distpath",
                str(dist),
                "--workpath",
                str(work),
                "--log-level",
                "ERROR",
            ],
            cwd=ROOT,
            check=False,
        )
        if build.returncode != 0:
            print("FAIL: PyInstaller sidecar build failed", file=sys.stderr)
            return build.returncode
        exe_name = (
            "graphmatrix-bridge.exe"
            if sys.platform == "win32"
            else "graphmatrix-bridge"
        )
        exe = dist / "graphmatrix-bridge" / exe_name
        if not exe.is_file():
            print(f"FAIL: packaged bridge not found at {exe}", file=sys.stderr)
            return 1
        smoke = subprocess.run(  # noqa: S603 - fixed repo script
            [sys.executable, str(ROOT / "packaging" / "smoke_bridge.py"), str(exe)],
            cwd=ROOT,
            check=False,
        )
        return smoke.returncode


if __name__ == "__main__":
    raise SystemExit(main())
