#!/usr/bin/env python3
"""Build the Sphinx documentation site and export marimo notebooks.

The script treats Sphinx warnings as errors, runs the gallery examples from
``docs/gallery``, and writes standalone marimo HTML exports plus their source
files next to the Sphinx HTML output.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
BUILD = DOCS / "_build" / "html"
NOTEBOOKS = DOCS / "notebooks"


def _run(label: str, args: list[str]) -> None:
    print(f"[docs] {label}: {' '.join(args)}", flush=True)
    subprocess.run(args, cwd=ROOT, check=True)  # noqa: S603 - fixed local commands


def build_site() -> None:
    _run(
        "sphinx",
        [
            sys.executable,
            "-m",
            "sphinx",
            "-W",
            "--keep-going",
            "-b",
            "html",
            str(DOCS),
            str(BUILD),
        ],
    )


def export_notebooks() -> None:
    sources = sorted(NOTEBOOKS.glob("*.py"))
    if not sources:
        print("[docs] no marimo notebooks found", file=sys.stderr)
        return
    out_dir = BUILD / "notebooks"
    out_dir.mkdir(parents=True, exist_ok=True)
    for source in sources:
        target = out_dir / f"{source.stem}.html"
        _run(
            f"marimo {source.stem}",
            [
                sys.executable,
                "-m",
                "marimo",
                "export",
                "html",
                str(source),
                "-o",
                str(target),
                "--force",
            ],
        )
        shutil.copy2(source, out_dir / source.name)
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError(f"marimo export produced no HTML for {source}")


def main() -> int:
    build_site()
    export_notebooks()
    print(f"[docs] built {BUILD / 'index.html'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
