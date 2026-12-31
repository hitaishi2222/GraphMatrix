"""Release 0.1.0 bridge contracts: schemas, async scheduler, deltas."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from graphmatrix.bridge.handlers import METHOD_GROUPS
from graphmatrix.bridge.runtime import BridgeError, BridgeRuntime
from graphmatrix.bridge.scheduler import RequestScheduler
from graphmatrix.bridge.schema import (
    ASYNC_METHODS,
    ERROR_CODES,
    build_schema,
    load_schema,
    validate_capabilities,
    validate_request,
    validate_response,
)

ROOT = Path(__file__).resolve().parents[1]


def _frame(payload: dict) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    return struct.pack("<I", len(body)) + body


def _read_frame(stream) -> dict:
    header = stream.read(4)
    assert len(header) == 4
    (size,) = struct.unpack("<I", header)
    return json.loads(stream.read(size).decode("utf-8"))


# -- typed schemas / golden fixtures ----------------------------------------


def test_checked_in_bridge_schema_and_golden_fixtures_are_current():
    proc = subprocess.run(  # noqa: S603
        [sys.executable, str(ROOT / "scripts" / "build_bridge_schema.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    schema = load_schema()
    assert schema["protocol_version"] == 1
    runtime = BridgeRuntime()
    methods = runtime._method_table()
    assert set(schema["methods"]) == set(methods)
    for group in METHOD_GROUPS.values():
        for method in group:
            assert method in schema["methods"]
    for method in ASYNC_METHODS:
        assert schema["methods"][method]["async"] is True
    golden = json.loads(
        (ROOT / "contracts" / "golden_messages.json").read_text(encoding="utf-8")
    )
    for key in ("handshake_request", "handshake_response", "mutation_response"):
        assert validate_response(golden[key]) if key.endswith("response") else True
    assert schema["error_codes"]["stale_revision"] == -32002
    assert schema["snapshot"]["keys"][0] == "revision"


def test_schema_validation_rejects_invalid_requests_and_bad_envelopes():
    with pytest.raises(ValueError, match="requires parameter 'path'"):
        validate_request("project.open", {})
    with pytest.raises(ValueError, match="method not found"):
        validate_request("no.such.method", {})
    with pytest.raises(ValueError, match="base_revision"):
        validate_request("graph.create", {"base_revision": "2"})
    with pytest.raises(ValueError, match="async must be a boolean"):
        validate_request("analysis.run", {"async": "yes"})
    with pytest.raises(ValueError, match="timeout"):
        validate_request("analysis.run", {"timeout": -1})
    validate_request("analysis.run", {"async": True, "timeout": 2.5})
    assert validate_response({"id": 1, "ok": True, "result": {}}) is True
    assert validate_response({"id": 1, "ok": False, "error": "x", "code": -1})
    assert validate_response({"event": "task.progress", "task_id": 1}) is True
    assert validate_response({"id": 1, "ok": "yes"}) is False


def test_capabilities_advertise_async_delta_and_typed_contracts():
    runtime = BridgeRuntime()
    caps = runtime.app_capabilities({})
    assert caps["async_requests"] is True
    assert caps["delta_snapshots"] is True
    assert caps["cancellation"] is True
    assert caps["schema_version"] == 1
    assert "analysis.run" in caps["async_methods"]
    assert "graph.create" in caps["mutation_methods"]
    assert "snapshot.full" not in caps["mutation_methods"]
    assert caps["error_codes"] == ERROR_CODES
    assert validate_capabilities(caps)
    handshake = runtime.app_handshake({"protocol_version": 1})
    assert handshake["capabilities"]["async_requests"] is True
    assert handshake["capabilities"]["typed_schemas"] is True
    # The checked-in schema matches the generated definition.
    assert build_schema(sorted(runtime._method_table())) == load_schema()


# -- revisioned deltas -------------------------------------------------------


def test_snapshot_delta_returns_only_changed_sections_and_recovers(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    runtime = BridgeRuntime()
    runtime.project_new({})
    base = runtime.snapshot_full()
    base_rev = base["revision"]

    runtime.graph_create({"name": "Delta Graph"})
    delta = runtime.snapshot_delta({"base_revision": base_rev})
    assert delta["revision"] == runtime.revision
    assert delta["base_revision"] == base_rev
    assert delta["full"] is False
    assert "figure" in delta["changed"]
    assert "project" in delta["changed"]
    assert delta["sections"]["figure"]["name"] == "Delta Graph"
    assert "worksheet" not in delta["changed"]
    assert "worksheet" not in delta["sections"]

    # No change since the current revision.
    same = runtime.snapshot_delta({"base_revision": runtime.revision})
    assert same["changed"] == []
    assert same["sections"] == {}
    assert same["full"] is False

    # An unknown/too-old base falls back to a full snapshot.
    missing = runtime.snapshot_delta({"base_revision": 0})
    assert missing["full"] is True
    assert missing["snapshot"]["revision"] == runtime.revision
    from graphmatrix.bridge.dto import SNAPSHOT_KEYS

    assert set(missing["sections"]) == set(SNAPSHOT_KEYS)
    with pytest.raises(BridgeError, match="invalid base_revision"):
        runtime.snapshot_delta({"base_revision": "nope"})

    # History is bounded.
    for i in range(12):
        runtime.graph_create({"name": f"G{i}"})
        runtime.snapshot_full()
    assert len(runtime._snapshot_history) <= runtime._snapshot_history_limit


# -- request scheduler / cancellation / progress / backpressure --------------


class _SlowRegistry:
    def __init__(self, runtime: BridgeRuntime) -> None:
        self.runtime = runtime
        self.started = threading.Event()

    def dispatch(self, method: str, params: dict) -> dict:
        steps = int(params.get("steps", 20))
        delay = float(params.get("delay", 0.01))
        self.started.set()
        for index in range(steps):
            time.sleep(delay)
            self.runtime.task_progress("working", (index + 1) / steps, f"{index + 1}")
            self.runtime.task_check_cancelled()
        return {"done": True, "steps": steps, "revision": self.runtime.revision}


def test_scheduler_runs_background_progress_and_cancels():
    runtime = BridgeRuntime()
    events: list[dict] = []
    scheduler = RequestScheduler(
        runtime,
        _SlowRegistry(runtime),
        events.append,
        max_pending=1,
        max_workers=1,
        default_timeout=5.0,
    )
    try:
        accepted = scheduler.submit("slow", {"steps": 100, "delay": 0.01})
        task_id = accepted["task_id"]
        deadline = time.monotonic() + 2.0
        while not any(e.get("event") == "task.progress" for e in events):
            assert time.monotonic() < deadline
            time.sleep(0.005)
        with pytest.raises(BridgeError) as excinfo:
            scheduler.submit("slow", {"steps": 1})
        assert excinfo.value.code == ERROR_CODES["busy"]
        cancelled = scheduler.cancel(task_id)
        assert cancelled["cancelled"] is True
        final = scheduler.wait(task_id, timeout=2.0)
        assert final["status"] == "cancelled"
        assert final["code"] == ERROR_CODES["cancelled"]
        assert any(e.get("event") == "task.progress" for e in events)
        assert any(e.get("event") == "task.completed" for e in events)
        assert scheduler.list_tasks()["pending"] == 0

        # Timeout policy marks an uncancelled task timed out.
        timeout_task = scheduler.submit(
            "slow", {"steps": 100, "delay": 0.02}, timeout=0.05
        )
        final = scheduler.wait(timeout_task["task_id"], timeout=2.0)
        assert final["status"] == "timed_out"
        assert final["code"] == ERROR_CODES["timeout"]
    finally:
        scheduler.drain()


def test_async_stdio_requests_complete_with_progress_and_task_status():
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    proc = subprocess.Popen(
        [sys.executable, "-m", "graphmatrix.bridge"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:
        proc.stdin.write(_frame({"id": 1, "method": "project.new", "params": {}}))
        proc.stdin.write(
            _frame(
                {
                    "id": 2,
                    "method": "worksheet.set_cells",
                    "params": {
                        "start": "A1",
                        "values": [[i, 2 * i + 1] for i in range(40)],
                        "column_names": ["X", "Y"],
                    },
                }
            )
        )
        proc.stdin.flush()
        for _ in range(2):
            response = _read_frame(proc.stdout)
            assert response["ok"], response
        proc.stdin.write(
            _frame(
                {
                    "id": 3,
                    "method": "analysis.run",
                    "params": {
                        "tool": "linear",
                        "sheet": "Book1/Sheet1",
                        "x": "X",
                        "y": "Y",
                        "async": True,
                        "timeout": 15,
                    },
                }
            )
        )
        proc.stdin.flush()
        events: list[dict] = []
        while True:
            frame = _read_frame(proc.stdout)
            if frame.get("id") == 3:
                accepted = frame
                break
            if frame.get("event"):
                events.append(frame)
        assert accepted["ok"]
        events = []
        task_id = accepted["result"]["task_id"]
        completed: dict | None = None
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            frame = _read_frame(proc.stdout)
            if frame.get("event"):
                events.append(frame)
                if (
                    frame.get("event") == "task.completed"
                    and frame.get("task_id") == task_id
                ):
                    completed = frame
                    break
        assert completed is not None, events
        summary = [
            (
                e.get("event"),
                e.get("stage"),
                e.get("progress"),
                e.get("status"),
                e.get("error"),
                e.get("stage"),
                (e.get("stack") or "")[-360:],
            )
            for e in events
        ]
        assert completed["ok"] is True, (
            f"status={completed.get('status')} error={completed.get('error')} "
            f"stage={completed.get('stage')} stack={completed.get('stack')} "
            f"events={summary}"
        )
        assert any(e.get("event") == "task.progress" for e in events)
        proc.stdin.write(
            _frame({"id": 4, "method": "task.status", "params": {"task_id": task_id}})
        )
        proc.stdin.flush()
        while True:
            frame = _read_frame(proc.stdout)
            if frame.get("id") == 4:
                assert frame["ok"]
                assert frame["result"]["status"] == "done"
                break
        proc.stdin.write(
            _frame({"id": 5, "method": "task.cancel", "params": {"task_id": task_id}})
        )
        proc.stdin.flush()
        while True:
            frame = _read_frame(proc.stdout)
            if frame.get("id") == 5:
                assert frame["ok"]
                assert frame["result"]["cancelled"] is False
                break
    finally:
        if proc.stdin:
            proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
