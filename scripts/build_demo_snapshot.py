#!/usr/bin/env python3
"""Write the golden UI snapshot fixture consumed by Rust tests and fallback UI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from graphmatrix.bridge.demo import build_demo_snapshot  # noqa: E402

OUT = ROOT / "contracts" / "demo_snapshot.json"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build_demo_snapshot(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
