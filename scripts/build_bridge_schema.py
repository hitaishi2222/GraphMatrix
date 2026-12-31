#!/usr/bin/env python3
"""Generate the canonical bridge schema and golden message fixtures."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from graphmatrix.bridge.runtime import BridgeRuntime  # noqa: E402
from graphmatrix.bridge.schema import build_schema  # noqa: E402

SCHEMA = ROOT / "contracts" / "bridge_schema.json"
PACKAGE_SCHEMA = ROOT / "src" / "graphmatrix" / "bridge" / "bridge_schema.json"
GOLDEN = ROOT / "contracts" / "golden_messages.json"


def golden_messages() -> dict[str, object]:
    return {
        "protocol_version": 1,
        "handshake_request": {
            "id": 1,
            "method": "app.handshake",
            "params": {"client": "graphmatrix-gpui", "protocol_version": 1},
        },
        "handshake_response": {
            "id": 1,
            "ok": True,
            "result": {
                "protocol_version": 1,
                "server": "graphmatrix.bridge",
                "capabilities": {"undo_redo": True},
            },
        },
        "mutation_request": {
            "id": 2,
            "method": "graph.create",
            "params": {
                "name": "Golden",
                "request_id": "req-2",
                "base_revision": 1,
            },
        },
        "mutation_response": {
            "id": 2,
            "ok": True,
            "result": {
                "revision": 2,
                "request_id": "req-2",
                "graph": "Golden",
            },
        },
        "stale_revision_error": {
            "id": 3,
            "ok": False,
            "error": "stale revision: base 1, current 2",
            "code": -32002,
        },
        "async_request": {
            "id": 4,
            "method": "analysis.run",
            "params": {"tool": "linear", "async": True, "timeout": 15},
        },
        "async_accepted": {
            "id": 4,
            "ok": True,
            "result": {"task_id": 1, "status": "queued", "revision": 2},
        },
        "progress_event": {
            "event": "task.progress",
            "task_id": 1,
            "method": "analysis.run",
            "stage": "computing",
            "progress": 0.4,
        },
        "delta_response": {
            "id": 5,
            "ok": True,
            "result": {
                "revision": 3,
                "base_revision": 2,
                "changed": ["figure"],
                "full": False,
                "sections": {"figure": {}},
            },
        },
        "parse_error": {
            "id": None,
            "ok": False,
            "error": "invalid JSON",
            "code": -32700,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    methods = sorted(BridgeRuntime()._method_table().keys())
    schema = build_schema(methods)
    schema_text = json.dumps(schema, indent=2, sort_keys=False) + "\n"
    golden_text = json.dumps(golden_messages(), indent=2) + "\n"
    if args.check:
        current = SCHEMA.read_text(encoding="utf-8") if SCHEMA.exists() else ""
        current_golden = GOLDEN.read_text(encoding="utf-8") if GOLDEN.exists() else ""
        if current != schema_text or current_golden != golden_text:
            print(
                "bridge contracts are out of date; run scripts/build_bridge_schema.py"
            )
            return 1
        print("bridge contracts are up to date")
        return 0
    SCHEMA.write_text(schema_text, encoding="utf-8")
    PACKAGE_SCHEMA.write_text(schema_text, encoding="utf-8")
    GOLDEN.write_text(golden_text, encoding="utf-8")
    print(
        f"wrote {SCHEMA.relative_to(ROOT)}, {PACKAGE_SCHEMA.relative_to(ROOT)} "
        f"and {GOLDEN.relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
