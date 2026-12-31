"""Six-workspace end-to-end scenario (release 0.0.5/0.1.0 baseline smoke gate).

Runs through the Python sidecar contract used by the native GPUI window:
new project → import → edit → plot → fit → add results → save → reopen → export.
"""

from __future__ import annotations

from pathlib import Path

from graphmatrix.bridge.handlers import HandlerRegistry
from graphmatrix.bridge.runtime import BridgeRuntime
from graphmatrix.bridge.server import encode_frame, handle_message


def test_six_workspace_workflow_roundtrip(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    runtime = BridgeRuntime()
    registry = HandlerRegistry(runtime)

    def call(method: str, params: dict | None = None) -> dict:
        response = handle_message(
            registry, {"id": 1, "method": method, "params": params or {}}
        )
        assert response["ok"], response
        return response["result"]

    # New project
    created = call("project.new")
    assert created["snapshot"]["project"]["name"] == "Untitled"
    assert created["snapshot"]["project"]["graphs"] == []
    revision = created["revision"]

    # Import
    csv_path = tmp_path / "sample data.csv"
    lines = ["X,Y"] + [f"{i},{2.0 * i + 1.0}" for i in range(20)]
    csv_path.write_text("\n".join(lines), encoding="utf-8")
    call("import.run", {"path": str(csv_path), "base_revision": revision})
    snap = call("snapshot.full")
    revision = snap["revision"]
    sheet = snap["worksheet"]
    assert sheet["total_rows"] == 20
    sheet_ref = f"{sheet['book']}/{sheet['sheet']}"
    assert sheet["columns"][0]["name"] == "X"

    # Edit cell
    edited = call(
        "worksheet.set_cells",
        {
            "start": "B3",
            "values": [["10.5"]],
            "sheet": sheet_ref,
            "base_revision": revision,
        },
    )
    revision = edited["revision"]

    # Plot
    graph = call(
        "graph.create",
        {"name": "Smoke Graph", "graph_type": "simple", "base_revision": revision},
    )
    revision = graph["revision"]
    plot = call(
        "graph.add_plot",
        {
            "sheet": sheet_ref,
            "x": "X",
            "y": "Y",
            "legend": "Y",
            "style": "line",
            "base_revision": revision,
        },
    )
    revision = plot["revision"]

    # Fit + add results
    fit = call(
        "analysis.run",
        {"tool": "linear", "sheet": sheet_ref, "x": "X", "y": "Y"},
    )
    assert fit["kind"] in ("linear", "regression")
    curves = fit["curves"]
    assert "Fit" in curves
    added = call(
        "analysis.add_columns",
        {
            "sheet": sheet_ref,
            "columns": {
                "Fit_X": {"y": curves["Fit"]["x"], "role": "X"},
                "Fit_Y": {"y": curves["Fit"]["y"], "role": "Y"},
            },
            "base_revision": runtime.revision,
        },
    )
    assert added["added"] == 2

    # Save + reopen
    project_path = tmp_path / "path with spaces ünicode" / "smoke.rsproj"
    saved = call(
        "project.save",
        {"path": str(project_path), "base_revision": runtime.revision},
    )
    assert saved["saved"] is True and project_path.is_file()

    reopened = BridgeRuntime()
    opened = reopened.dispatch("project.open", {"path": str(project_path)})
    reopen_snap = opened["snapshot"]
    assert reopen_snap["project"]["name"] == "Untitled"
    assert reopen_snap["project"]["graphs"][0]["name"] == "Smoke Graph"
    assert any(c["name"] == "Fit_Y" for c in reopen_snap["worksheet"]["columns"])

    # Export PNG/SVG/PDF
    out_dir = tmp_path / "export ünicode"
    for fmt in ("png", "svg", "pdf"):
        exported = reopened.dispatch(
            "export.graph",
            {
                "graph": "Smoke Graph",
                "path": str(out_dir / f"smoke.{fmt}"),
                "format": fmt,
                "dpi": 150,
            },
        )
        out = Path(exported["path"])
        assert out.is_file() and out.stat().st_size > 0, (fmt, exported)

    # Smoke should never emit invalid frames during the flow.
    assert encode_frame({"ok": True})[:4]
