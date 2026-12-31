"""Release 0.0.5/0.1.0 baseline reliability contracts: truthful mutations, history, recovery."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest

from graphmatrix.bridge.runtime import BridgeError, BridgeRuntime


def _runtime(tmp_path: Path, monkeypatch) -> BridgeRuntime:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    runtime = BridgeRuntime()
    runtime.project_new({})
    return runtime


def _write_sample_csv(path: Path) -> None:
    lines = ["x,y"] + [f"{i},{2.0 * i + 1.0}" for i in range(12)]
    path.write_text("\n".join(lines), encoding="utf-8")


def test_mutation_requires_matching_base_revision_and_echoes_request_id(
    tmp_path, monkeypatch
):
    runtime = _runtime(tmp_path, monkeypatch)
    current = runtime.revision
    result = runtime.dispatch(
        "graph.create",
        {"name": "Fresh", "request_id": "req-7", "base_revision": current},
    )
    assert result["request_id"] == "req-7"
    assert result["revision"] == current + 1

    with pytest.raises(BridgeError) as excinfo:
        runtime.dispatch(
            "graph.create",
            {"name": "Stale", "request_id": "req-8", "base_revision": current},
        )
    assert excinfo.value.code == -32002
    assert "stale revision" in excinfo.value.message
    assert "Stale" not in [g.name for g in runtime.state.project.graphs]


def test_undo_redo_and_timeline_return_authoritative_snapshot_with_branches(
    tmp_path, monkeypatch
):
    runtime = _runtime(tmp_path, monkeypatch)
    runtime.graph_create({"name": "First"})
    first_revision = runtime.revision
    undone = runtime.editor_undo({})
    assert undone["undone"] is True
    assert undone["revision"] == first_revision + 1
    assert undone["snapshot"]["revision"] == runtime.revision
    assert undone["snapshot"]["project"]["graphs"] == []
    assert "timeline" in undone

    # A branch created after undo stays in the timeline side branch.
    runtime.graph_create({"name": "Branch"})
    assert [g.name for g in runtime.state.project.graphs] == ["Branch"]
    state = runtime.timeline_state({})
    assert state["timeline"]["side_steps"], state["timeline"]
    assert any(step["title"] == "Add Graph" for step in state["timeline"]["side_steps"])

    # Jump back to root across the branch; snapshot and revision must match.
    root = runtime.dispatch("timeline.goto", {"step": 0})
    assert root["snapshot"]["revision"] == root["revision"]
    assert root["snapshot"]["project"]["graphs"] == []
    jumped_branch = runtime.dispatch("timeline.goto", {"step": 2})
    assert jumped_branch["snapshot"]["project"]["graphs"][0]["name"] == "Branch"
    jumped_first = runtime.dispatch("timeline.goto", {"step": 1})
    assert jumped_first["snapshot"]["project"]["graphs"][0]["name"] == "First"
    assert jumped_first["snapshot"]["revision"] == jumped_first["revision"]
    assert runtime.timeline_state({})["timeline"]["side_steps"]


def test_autosave_recovery_is_written_and_cleared_on_explicit_save(
    tmp_path, monkeypatch
):
    runtime = _runtime(tmp_path, monkeypatch)
    project_path = tmp_path / "recovery.rsproj"
    saved = runtime.dispatch("project.save", {"path": str(project_path)})
    assert saved["saved"] is True
    assert (
        runtime.project_recovery_info({"path": str(project_path)})["available"] is False
    )

    runtime.graph_create({"name": "Unsaved graph"})
    info = runtime.dispatch("project.recovery_info", {"path": str(project_path)})
    assert info["available"] is True
    assert info["recovery_revision"] == runtime.revision
    # The protocol envelope revision must remain the live runtime revision,
    # never the recovery metadata revision.
    assert info["revision"] == runtime.revision

    # Simulate a new sidecar process after a crash: recover from the autosave
    # without claiming unsaved work was preserved.
    fresh = BridgeRuntime()
    recovered = fresh.project_recover_autosave({"path": str(project_path)})
    assert recovered["recovered"] is True
    assert recovered["snapshot"]["project"]["graphs"][0]["name"] == "Unsaved graph"
    assert fresh.state.project_path == str(project_path)
    assert fresh.state.dirty is True

    # Explicit save clears the recovery file.
    runtime.dispatch("project.save", {"path": str(project_path)})
    assert (
        runtime.project_recovery_info({"path": str(project_path)})["available"] is False
    )


def test_autosave_respects_preference(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    path = tmp_path / "no-autosave.rsproj"
    runtime.dispatch("project.save", {"path": str(path)})
    runtime.prefs_set({"autosave": False})
    runtime.graph_create({"name": "No autosave"})
    assert runtime.project_recovery_info({"path": str(path)})["available"] is False


def test_project_save_returns_acknowledged_revision(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    path = tmp_path / "rev.rsproj"
    before = runtime.revision
    result = runtime.dispatch(
        "project.save", {"path": str(path), "base_revision": before}
    )
    assert result["revision"] == before + 1
    assert runtime.revision == before + 1
    assert path.is_file()


def test_graph_layout_edit_is_undoable_through_python_history(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    runtime.graph_create({"name": "Layout"})
    runtime.graph_apply({"fields": {"width_mm": 183.0, "panel_gap_x": 4.0}})
    assert runtime.state.project.graphs[0].layout["width_mm"] == 183.0
    undone = runtime.editor_undo({})
    assert undone["undone"] is True
    assert runtime.state.project.graphs[0].layout.get("width_mm") != 183.0
    redone = runtime.editor_redo({})
    assert redone["redone"] is True
    assert runtime.state.project.graphs[0].layout["width_mm"] == 183.0


def test_sidecar_serve_exits_cleanly_on_stdin_eof(monkeypatch):
    from graphmatrix.bridge.server import serve

    monkeypatch.setenv("GRAPHMATRIX_SIDECAR_IPC", "0")
    runtime = BridgeRuntime()
    out = io.BytesIO()
    assert serve(runtime, stdin=io.BytesIO(b""), stdout=out) == 0


def test_sidecar_rejects_protocol_mismatch_before_serving(monkeypatch):
    runtime = BridgeRuntime()
    with pytest.raises(BridgeError) as excinfo:
        runtime.dispatch("app.handshake", {"protocol_version": 999})
    assert excinfo.value.code == -32001


def test_sidecar_stdin_eof_while_request_in_flight_does_not_orphan():
    # The server loop must exit when its parent closes the protocol pipe even
    # after handling a request; verify the subprocess does not linger.
    import struct
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    env = dict(
        os.environ,
        PYTHONPATH=str(root / "src"),
        GRAPHMATRIX_SIDECAR_IPC="0",
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "graphmatrix.bridge"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    assert proc.stdin is not None and proc.stdout is not None
    body = json.dumps(
        {"id": 1, "method": "app.handshake", "params": {"protocol_version": 1}}
    ).encode()
    proc.stdin.write(struct.pack("<I", len(body)) + body)
    proc.stdin.flush()
    header = proc.stdout.read(4)
    assert len(header) == 4
    (size,) = struct.unpack("<I", header)
    response = json.loads(proc.stdout.read(size))
    assert response["ok"] is True
    proc.stdin.close()
    proc.wait(timeout=5)
    assert proc.returncode == 0
