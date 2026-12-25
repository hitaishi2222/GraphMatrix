"""Protocol, contract and behaviour tests for the Qt-free Python bridge."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from graphmatrix.bridge.demo import build_demo_snapshot
from graphmatrix.bridge.dto import PROTOCOL_VERSION, SNAPSHOT_KEYS
from graphmatrix.bridge.handlers import METHOD_GROUPS, HandlerRegistry
from graphmatrix.bridge.layout_adapter import LAYOUT_DTO_VERSION, figure_layout_dto
from graphmatrix.bridge.runtime import BridgeError, BridgeRuntime

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def runtime() -> BridgeRuntime:
    return BridgeRuntime()


def _frame(payload: dict) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    return struct.pack("<I", len(body)) + body


def _read_frame(stream) -> dict:
    header = stream.read(4)
    assert len(header) == 4
    (size,) = struct.unpack("<I", header)
    return json.loads(stream.read(size).decode("utf-8"))


def test_bridge_modules_are_qt_and_toolkit_free():
    code = (
        "import sys; import graphmatrix.bridge.runtime, graphmatrix.bridge.server; "
        "bad=[m for m in sys.modules if m.startswith(('PySide6','gpui_toolkit','graphmatrix.gpui.app'))]; "
        "print(bad)"
    )
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert proc.stdout.strip() == "[]"


def test_demo_snapshot_matches_golden_contract_fixture(runtime):
    fixture = json.loads(
        (ROOT / "contracts" / "demo_snapshot.json").read_text(encoding="utf-8")
    )
    assert runtime.snapshot_full() == fixture
    assert build_demo_snapshot() == fixture
    assert tuple(fixture) == SNAPSHOT_KEYS
    assert runtime.revision == fixture["revision"]


def test_handshake_and_capabilities(runtime):
    info = runtime.app_handshake({"protocol_version": PROTOCOL_VERSION})
    assert info["protocol_version"] == PROTOCOL_VERSION
    assert info["capabilities"]["undo_redo"] is True
    with pytest.raises(BridgeError) as excinfo:
        runtime.app_handshake({"protocol_version": PROTOCOL_VERSION + 1})
    assert excinfo.value.code == -32001
    capabilities = runtime.app_capabilities({})
    advertised = set(capabilities["methods"])
    for group in METHOD_GROUPS.values():
        for method in group:
            assert method in advertised
    assert set(METHOD_GROUPS["app"]) <= advertised


def test_unknown_method_returns_protocol_error():
    registry = HandlerRegistry(BridgeRuntime())
    with pytest.raises(BridgeError) as excinfo:
        registry.dispatch("no.such.method", {})
    assert excinfo.value.code == -32601
    with pytest.raises(BridgeError) as excinfo:
        registry.dispatch("project.open", {})
    assert excinfo.value.code == -32602


def test_graph_apply_updates_revision_and_figure(runtime):
    revision = runtime.revision
    result = runtime.graph_apply(
        {"fields": {"title": "Relaxation", "x_label": "t (s)"}}
    )
    assert result["revision"] == revision + 1
    assert result["figure"]["title"] == "Relaxation"
    assert result["figure"]["x_label"] == "t (s)"
    assert runtime.snapshot_full()["revision"] == revision + 1
    with pytest.raises(BridgeError):
        runtime.graph_apply({"fields": {}})


def test_worksheet_cells_formula_and_rows(runtime):
    block = runtime.worksheet_rows({"start": 10, "end": 13})
    assert block["rows"][1]["index"] == 12
    assert block["rows"][1]["cells"][1] == "0.8178"
    runtime.worksheet_set_cells({"start": "B12", "values": [[0.5, 0.25]]})
    block = runtime.worksheet_rows({"start": 11, "end": 12})
    assert block["rows"][0]["cells"][1:3] == ["0.5000", "0.2500"]
    assert runtime.snapshot_full()["worksheet"]["active_cell"] == "B12"
    result = runtime.worksheet_formula({"formula": "=A1*2", "column": "B"})
    assert result["formula"] == "=A1*2"
    assert runtime.snapshot_full()["worksheet"]["formula_text"] == "=A1*2"


def test_analysis_tools_and_peak_run(runtime):
    tools = runtime.analysis_tools({})["tools"]
    assert len(tools) == 12
    peaks = next(tool for tool in tools if tool["id"] == "peaks")
    assert peaks["title"] == "Peak analysis"
    assert any(item["id"] == "prominence" for item in peaks["inputs"])

    result = runtime.analysis_run(
        {"tool": "peaks", "prominence": 0.08, "distance": 6, "width": 0.1}
    )
    assert result["summary"]["Peaks"] == 4
    table = result["tables"]["Peaks"]
    assert len(table) == 5  # header + 4 peaks
    assert table[0][0] == "#"
    assert result["curves"]
    assert runtime.analysis_results({})["tool"] == "peaks"


def test_console_run_suggest_variables_and_errors(runtime):
    result = runtime.console_run({"code": "print('hello')\nvalue = 6 * 7"})
    assert result["stdout"].strip() == "hello"
    assert result["error"] is None
    expr = runtime.console_run({"code": "value + 1"})
    assert expr["result"] == "43"
    bad = runtime.console_run({"code": "raise ValueError('boom')"})
    assert bad["error"] and "boom" in bad["error"]
    variables = runtime.console_variables({})["variables"]
    assert {"name": "value", "type": "int"} in variables
    suggestion = runtime.console_suggest({"prefix": "api.export"})
    names = [item["name"] for item in suggestion["items"]]
    assert "api.export(" in names


def test_timeline_goto_and_versions(runtime):
    state = runtime.timeline_state({})["timeline"]
    assert len(state["steps"]) == 11
    moved = runtime.timeline_goto({"step": "12"})["timeline"]
    step12 = next(s for s in moved["steps"] if s["number"] == "12")
    assert step12["state"] == "current"
    created = runtime.versions_create({"name": "v2.0 · test", "step": 12})["version"]
    assert created["name"] == "v2.0 · test"
    assert (
        runtime.versions_restore({"name": "v2.0 · test"})["restored"] == "v2.0 · test"
    )
    deleted = runtime.versions_delete({"name": "v2.0 · test"})
    assert deleted["deleted"] == 1


def test_layout_adapter_emits_stable_hit_ids():
    from graphmatrix.gpui.document import _sample_project

    project = _sample_project()
    graph = project.graphs[0]
    dto = figure_layout_dto(project, graph)
    assert dto["version"] == LAYOUT_DTO_VERSION
    assert dto["graph"] == "Graph1"
    ids = {element["id"] for element in dto["elements"]}
    for expected in (
        "title",
        "panel:0",
        "axis:0:x",
        "axis:0:y",
        "legend:0",
        "annotation:0",
        "plot:0:0",
        "plot:0:1",
    ):
        assert expected in ids
    assert dto["panels"] and dto["panels"][0]["plot_rect"]["width"] > 0
    assert dto["series"] and len(dto["series"][0]["points"]) > 10
    assert any(element["id"].startswith("refline:0:") for element in dto["elements"])


def test_export_graph_and_bundle(runtime, tmp_path):
    png = tmp_path / "figure.png"
    result = runtime.export_graph(
        {
            "path": str(png),
            "width_mm": 50,
            "height_mm": 35,
            "dpi": 72,
            "white_background": True,
        }
    )
    assert Path(result["path"]) == png
    assert png.stat().st_size > 1000
    bundle = tmp_path / "bundle.zip"
    exported = runtime.export_bundle({"path": str(bundle)})
    assert exported["bytes"] > 100
    assert bundle.is_file()


def test_project_save_open_roundtrip_in_core(runtime, tmp_path):
    from graphmatrix.gpui.document import _sample_project

    path = tmp_path / "roundtrip.rsproj"
    result = runtime.project_save({"path": str(path)})
    assert Path(result["path"]).is_file()
    # Opening a real project switches the bridge from the demo fixture to the
    # core-backed snapshot builder.
    opened = runtime.project_open({"path": str(path)})
    snapshot = opened["snapshot"]
    assert snapshot["project"]["name"] == runtime.state.project.name
    assert snapshot["project"]["graphs"][0]["name"] == "Graph1"
    assert snapshot["figure"]["title"]
    assert snapshot["worksheet"]["rows"]
    _ = _sample_project()


def test_sidecar_framing_handshake_and_snapshot_roundtrip():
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
        proc.stdin.write(
            _frame(
                {
                    "id": 1,
                    "method": "app.handshake",
                    "params": {"protocol_version": PROTOCOL_VERSION},
                }
            )
        )
        proc.stdin.write(_frame({"id": 2, "method": "snapshot.full", "params": {}}))
        proc.stdin.write(_frame({"id": 3, "method": "does.not.exist", "params": {}}))
        proc.stdin.flush()
        handshake = _read_frame(proc.stdout)
        snapshot = _read_frame(proc.stdout)
        missing = _read_frame(proc.stdout)
        assert handshake["id"] == 1 and handshake["ok"] is True
        assert handshake["result"]["protocol_version"] == PROTOCOL_VERSION
        assert snapshot["id"] == 2 and snapshot["ok"] is True
        assert list(snapshot["result"]) == list(SNAPSHOT_KEYS)
        assert missing["id"] == 3 and missing["ok"] is False
        assert "method not found" in missing["error"]
    finally:
        if proc.stdin:
            proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
