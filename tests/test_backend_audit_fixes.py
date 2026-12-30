"""Regression tests for the 2026-12-30 audit backend fixes."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from graphmatrix.bridge.runtime import BridgeError, BridgeRuntime
from graphmatrix.core.analysis import (
    deconvolution,
    descriptive,
    fitting,
    signal,
    statistics,
)
from graphmatrix.core.analysis.regression import linear_fit
from graphmatrix.core.journals import JOURNAL_PRESETS, journal_names
from graphmatrix.core.model import (
    ColumnType,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.gpui.document import EditorState, _sample_project

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def sample_path(tmp_path: Path) -> Path:
    path = tmp_path / "sample.rsproj"
    _sample_project().save(path)
    return path


@pytest.fixture()
def rt(sample_path: Path) -> BridgeRuntime:
    runtime = BridgeRuntime()
    runtime.project_open({"path": str(sample_path)})
    return runtime


def _frame(payload: dict) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    return struct.pack("<I", len(body)) + body


def _read_frame(stream) -> dict:
    header = stream.read(4)
    assert len(header) == 4
    (size,) = struct.unpack("<I", header)
    return json.loads(stream.read(size).decode("utf-8"))


# -- project open / bridge state --------------------------------------------


def test_open_skips_empty_first_workbook_and_rolls_back_on_failure(tmp_path):
    project = Project("WithData")
    project.add_workbook(Workbook("EmptyBook"))
    book = Workbook("Data")
    sheet = book.add_sheet(Worksheet("S"))
    sheet.add_column("X", ColumnType.X, [1.0, 2.0])
    sheet.add_column("Y", ColumnType.Y, [2.0, 4.0])
    project.add_workbook(book)
    path = tmp_path / "first_empty.rsproj"
    project.save(path)

    state = EditorState.open(path)
    assert state.active_sheet == "Data/S"
    editor_default = EditorState.default()
    assert editor_default.active_sheet == "Book1/Sheet1"

    runtime = BridgeRuntime()
    other = tmp_path / "other.rsproj"
    _sample_project().save(other)
    runtime.project_open({"path": str(other)})
    opened = runtime.project_open({"path": str(path)})
    assert opened["snapshot"]["worksheet"]["sheet"] == "S"

    bad = Project("NoSheets")
    bad.add_workbook(Workbook("Empty"))
    bad_path = tmp_path / "bad.rsproj"
    bad.save(bad_path)
    before_name = runtime.state.project.name
    with pytest.raises(BridgeError, match="cannot open project"):
        runtime.project_open({"path": str(bad_path)})
    assert runtime.state.project.name == before_name
    assert runtime.snapshot_full()["worksheet"]["sheet"] == "S"


# -- worksheet columns -------------------------------------------------------


def test_rename_column_remaps_graph_references_and_preserves_info(rt):
    result = rt.worksheet_column_field(
        {
            "sheet": "Book1/Peaks",
            "column": "Height",
            "field": "name",
            "value": "Amplitude",
        }
    )
    assert result["value"] == "Amplitude"
    graph = rt.state.project.graph("Calibration curve")
    ys = [spec.y for layer in graph.layers for spec in layer.plots]
    assert "Amplitude" in ys and "Height" not in ys
    # Units/comment/type edits still work through SetColumnInfoCommand.
    rt.worksheet_column_field(
        {
            "sheet": "Book1/Peaks",
            "column": "Amplitude",
            "field": "units",
            "value": "mV",
        }
    )
    rt.worksheet_column_field(
        {
            "sheet": "Book1/Peaks",
            "column": "Amplitude",
            "field": "comment",
            "value": "renamed",
        }
    )
    rt.worksheet_column_field(
        {
            "sheet": "Book1/Peaks",
            "column": "Amplitude",
            "field": "decimals",
            "value": "2",
        }
    )
    col = rt.state.project.sheet("Book1/Peaks").column("Amplitude")
    assert col is not None and col.units == "mV" and col.comment == "renamed"
    assert col.decimal == 2
    rt.editor_undo({})  # undo decimal
    rt.editor_undo({})  # undo comment
    rt.editor_undo({})  # undo units
    rt.editor_undo({})  # undo rename
    graph = rt.state.project.graph("Calibration curve")
    ys = [spec.y for layer in graph.layers for spec in layer.plots]
    assert "Height" in ys and "Amplitude" not in ys


def test_column_type_mapping_accepts_all_core_roles(rt):
    rt.session_set_active_sheet({"sheet": "Book1/Peaks"})
    expected = {
        "z": "Z",
        "date": "Date",
        "group": "Group",
        "yerr": "YErr",
        "xerr": "XErr",
        "label": "Label",
        "text": "Text",
        "disregard": "-",
        "x": "X",
        "y": "Y",
    }
    for value, role in expected.items():
        rt.worksheet_column_field(
            {
                "sheet": "Book1/Peaks",
                "column": "FWHM",
                "field": "col_type",
                "value": value,
            }
        )
        columns = rt.snapshot_full()["worksheet"]["columns"]
        col = next(c for c in columns if c["name"] == "FWHM")
        assert col["role"] == role, value
    with pytest.raises(BridgeError, match="invalid column type"):
        rt.worksheet_column_field(
            {"field": "col_type", "value": "nonsense", "column": "FWHM"}
        )


# -- analysis ----------------------------------------------------------------


def test_pseudo_voigt_model_and_nls_parameters(rt):
    assert "Pseudo-Voigt" in fitting.available_models()
    x = np.linspace(0.0, 10.0, 300)
    sigma = 1.2 / (2.0 * np.sqrt(2.0 * np.log(2.0)))
    gamma = 1.2 / 2.0
    y = 2.0 * (
        0.7 * np.exp(-((x - 5.0) ** 2) / (2 * sigma**2))
        + 0.3 * gamma**2 / ((x - 5.0) ** 2 + gamma**2)
    )
    fitted = fitting.fit_model("Pseudo-Voigt", x, y)
    params = {p.name: p.value for p in fitted.parameters}
    assert fitted.title.endswith("Pseudo-Voigt")
    assert params["eta"] == pytest.approx(0.3, abs=0.05)
    assert params["fwhm"] == pytest.approx(1.2, abs=0.05)

    result = rt.analysis_run(
        {
            "tool": "nls",
            "sheet": "Book1/Peaks",
            "x": "X",
            "y": "Height",
            "model": "pseudo-Voigt",
            "loss": "huber",
            "max_iterations": 60,
        }
    )
    assert "Pseudo-Voigt" in result["title"]
    assert "Gaussian" not in result["title"]
    assert result["summary"]["Model"] == "Pseudo-Voigt"
    assert result["summary"]["Loss"] == "huber"
    assert result["summary"]["Max iterations"] == 60.0
    names = {row["name"] for row in result["parameters"]}
    assert {"amplitude", "center", "fwhm", "eta"} <= names

    limited = rt.analysis_run(
        {
            "tool": "nls",
            "sheet": "Book1/Peaks",
            "x": "X",
            "y": "Height",
            "model": "Gaussian",
            "max_iterations": 1,
        }
    )
    assert limited["summary"]["Iterations"] <= 1.0


def test_descriptive_quantiles_and_linear_confidence(rt):
    core = descriptive.summarize([1.0, 2.0, 3.0, 4.0, 5.0], quantiles=4)
    assert core.summary["P25"] == pytest.approx(2.0)
    assert core.summary["P50"] == pytest.approx(3.0)
    assert core.summary["P75"] == pytest.approx(4.0)
    custom = descriptive.summarize([1.0, 2.0, 3.0, 4.0, 5.0], quantiles=[0.1, 0.9])
    assert "P10" in custom.summary and "P90" in custom.summary

    desc = rt.analysis_run(
        {
            "tool": "describe",
            "sheet": "Book1/Peaks",
            "x": "X",
            "y": "Height",
            "quantiles": 5,
        }
    )
    assert {"P20", "P40", "P60", "P80"} <= set(desc["summary"])

    noisy_x = [0, 1, 2, 3, 4]
    noisy_y = [1.0, 3.0, 4.8, 7.2, 9.0]
    lin80 = linear_fit(noisy_x, noisy_y, confidence=0.80)
    lin99 = linear_fit(noisy_x, noisy_y, confidence=0.99)
    ci80 = next(
        v for k, v in lin80.summary.items() if k.startswith("Slope ") and "CI" in k
    )
    ci99 = next(
        v for k, v in lin99.summary.items() if k.startswith("Slope ") and "CI" in k
    )
    assert ci99 > ci80
    run = rt.analysis_run(
        {
            "tool": "linear",
            "sheet": "Book1/Peaks",
            "x": "X",
            "y": "Height",
            "confidence": 0.99,
        }
    )
    assert run["summary"]["Confidence"] == 0.99
    assert any("CI" in key for key in run["summary"])
    through = rt.analysis_run(
        {
            "tool": "linear",
            "sheet": "Book1/Peaks",
            "x": "X",
            "y": "Height",
            "fit": "Through origin",
        }
    )
    assert through["summary"]["Fit"] == "Through origin"
    by_name = {row["name"]: row["value"] for row in through["parameters"]}
    assert by_name["Intercept"] == 0.0


def test_histogram_bin_modes_and_manual_count(rt):
    base = {"tool": "histogram", "sheet": "Book1/Peaks", "x": "X", "y": "Height"}
    sturges = rt.analysis_run({**base, "bins": "Sturges"})
    assert sturges["summary"]["Bin mode"] == "sturges"
    assert sturges["summary"]["Bins"] == 7.0
    scott = rt.analysis_run({**base, "bins_mode": "Scott"})
    assert scott["summary"]["Bin mode"] == "scott"
    fd = rt.analysis_run({**base, "bins": "Freedman–Diaconis"})
    assert fd["summary"]["Bin mode"] == "fd"
    manual = rt.analysis_run(
        {**base, "bins_mode": "Manual / bin count", "bin_count": 6}
    )
    assert manual["summary"]["Bins"] == 6.0
    assert manual["summary"]["Bin mode"] == "manual"
    # A numeric Bin count alongside the Bins selector works as manual count.
    legacy = rt.analysis_run({**base, "bins": 20})
    assert legacy["summary"]["Bins"] == 20.0
    combined = rt.analysis_run({**base, "bins": "Sturges", "bin_count": 20})
    assert combined["summary"]["Bins"] == 7.0

    core = statistics.histogram([1, 2, 3, 4, 5, 6], bins="sturges")
    assert "Histogram" in core.curves
    assert core.summary["Bins"] >= 1


def test_correlation_threshold_batch_scope_and_deconvolution_params(rt):
    sig = rt.analysis_run(
        {
            "tool": "correlate",
            "sheet": "Book1/Peaks",
            "x": "X",
            "y": "Height",
            "threshold": 1e-100,
        }
    )
    assert sig["summary"]["Significant"] == 0.0
    assert sig["summary"]["Threshold"] == 1e-100
    assert "significance threshold" in sig["notes"]

    all_batch = rt.analysis_run({"tool": "batch", "scope": "All sheets"})
    assert all_batch["summary"]["Sheets"] == 3.0
    active = rt.analysis_run(
        {
            "tool": "batch",
            "scope": "Active sheet",
            "sheet": "Book1/Peaks",
            "max_rows": 5,
        }
    )
    assert active["summary"]["Sheets"] == 1.0
    assert active["summary"]["Max rows"] == 5.0
    rows = active["tables"]["Columns"][1:]
    assert rows and all(row[1] in {"X", "Height", "FWHM", "Area"} for row in rows)
    assert all(row[3] == "5" for row in rows)

    deconv = rt.analysis_run(
        {
            "tool": "deconv",
            "sheet": "Book1/Spectrum",
            "x": "Frequency",
            "y": "Amplitude",
            "detect": "Lorentzian",
            "max_peaks": 2,
            "prominence": 0.1,
            "distance": 5,
            "width": 0.01,
        }
    )
    assert "Lorentzian" in deconv["title"]
    assert deconv["summary"]["Peaks"] == 2.0
    assert "Composite" in deconv["curves"]

    # Core auto deconvolution forwards peak-detection parameters.
    x = np.linspace(-5, 5, 1001)
    y = np.exp(-((x + 2) ** 2) / 0.5) + np.exp(-((x - 2) ** 2) / 0.5)
    auto = deconvolution.deconvolve_auto(
        x, y, max_peaks=2, kind="gaussian", prominence=0.01
    )
    assert auto.summary.get("Peaks", 0) >= 1


def test_all_signal_operations_and_aliases_map(rt):
    base = {
        "tool": "signals",
        "sheet": "Book1/Peaks",
        "x": "X",
        "y": "Height",
        "window": 11,
        "order": 3,
        "cutoff": 0.1,
        "points": 40,
    }
    for operation in signal.operations():
        result = rt.analysis_run({**base, "method": operation})
        assert result["curves"], operation
    for alias in ("Savitzky–Golay", "Low-pass Filter", "FFT Spectrum"):
        result = rt.analysis_run({**base, "method": alias})
        assert result["curves"]

    tools = rt.analysis_tools({})["tools"]
    signals = next(t for t in tools if t["id"] == "signals")
    assert set(signal.operations()) <= set(signals["choices"])


# -- console -----------------------------------------------------------------


def test_console_api_is_graphmatrix_api_and_returns_fit_curve():
    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.worksheet_set_cells(
        {
            "start": "A1",
            "values": [[float(i), 2.0 * i + 1.0] for i in range(10)],
            "column_names": ["X", "Y"],
        }
    )
    out = runtime.console_run(
        {
            "code": (
                "print(api.project.name)\n"
                "print(hasattr(api, 'create_graph'), hasattr(api, 'set_property'))\n"
                "r = api.analyze('linear', sheet='Book1/Sheet1', x='X', y='Y')\n"
                "c = r.curve('fit')\n"
                "print(len(c.x), round(c.y[0], 3), round(c.y[-1], 3))\n"
                "g = api.create_graph('G', graph_type='simple')\n"
                "api.add_plot('G', 'Book1/Sheet1', 'X', 'Y', style='line')\n"
                "api.set_property('G', 'title', 'Made in console')\n"
                "api.add_columns('Book1/Sheet1', {'Fitted': c})\n"
            )
        }
    )
    assert out["error"] is None
    lines = out["stdout"].splitlines()
    assert lines[0] == "Untitled"
    assert lines[1] == "True True"
    assert lines[2] == "10 1.0 19.0"
    assert out["revision"] == out["snapshot"]["revision"]
    column_names = [c["name"] for c in out["snapshot"]["worksheet"]["columns"]]
    assert "Fitted" in column_names
    assert out["snapshot"]["figure"]["title"] == "Made in console"


def test_console_undo_to_helpers():
    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.worksheet_set_cells({"start": "A1", "values": [[1.0]]})
    runtime.worksheet_row_col_op(
        {"op": "insert_row", "index": 0, "sheet": "Book1/Sheet1"}
    )
    assert runtime.state.commands.current_id == 2
    out = runtime.console_run({"code": "print(api.undo_to(1)['step'])"})
    assert out["error"] is None
    assert runtime.state.commands.current_id == 1
    out = runtime.console_run({"code": "api.project.undo_to(0)"})
    assert out["error"] is None
    assert runtime.state.commands.current_id == 0


def test_macro_records_ui_and_console_commands_and_replays(rt, sample_path, tmp_path):
    rt.macro_record({})
    rt.worksheet_row_col_op(
        {"op": "insert_row", "index": 0, "count": 2, "sheet": "Book1/Peaks"}
    )
    rt.worksheet_column_field(
        {
            "sheet": "Book1/Peaks",
            "column": "X",
            "field": "name",
            "value": "PeakX",
        }
    )
    rt.graph_apply({"fields": {"title": "Recorded title"}})
    rt.console_run(
        {"code": "api.add_columns('Book1/Peaks', {'FromConsole': [1, 2, 3]})"}
    )
    stopped = rt.macro_stop({})
    assert len(stopped["commands"]) == 4
    assert len(stopped["entries"]) == 4
    commands = {entry["command"] for entry in stopped["entries"]}
    assert {
        "InsertRowsCommand",
        "RenameColumnCommand",
        "SetAttributesCommand",
        "AddColumnCommand",
    } <= commands
    assert any("'PeakX'" in cmd for cmd in stopped["commands"])
    assert any("'FromConsole'" in cmd for cmd in stopped["commands"])

    macro_path = tmp_path / "recorded.py"
    saved = rt.macro_save({"name": "recorded", "path": str(macro_path)})
    assert saved["commands"] == 4

    fresh = BridgeRuntime()
    fresh.project_open({"path": str(sample_path)})
    ran = fresh.console_run({"code": macro_path.read_text(encoding="utf-8")})
    assert ran["error"] is None
    sheet = fresh.state.project.sheet("Book1/Peaks")
    assert sheet.num_rows == 50
    assert "PeakX" in sheet.column_names
    assert "FromConsole" in sheet.column_names
    assert fresh.state.project.graphs[0].title == "Recorded title"


def test_console_interrupt_stops_loop_and_sleep():
    runtime = BridgeRuntime()
    runtime.project_new({})
    for code in (
        "while True:\n    pass",
        "import time\nprint('before')\ntime.sleep(5)\nprint('after')",
    ):
        box: dict[str, dict] = {}

        def run(code: str = code, box: dict[str, dict] = box) -> None:
            box["result"] = runtime.console_run({"code": code})

        worker = threading.Thread(target=run)
        started = time.monotonic()
        worker.start()
        time.sleep(0.15)
        interrupted = runtime.console_interrupt({})
        worker.join(3.0)
        elapsed = time.monotonic() - started
        assert interrupted["interrupted"] is True
        assert not worker.is_alive()
        assert elapsed < 2.0
        result = box["result"]
        assert result["interrupted"] is True
        assert "Interrupted" in (result["error"] or "")
        assert result["elapsed_ms"] < 2000


def test_stdio_bridge_can_interrupt_running_console():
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
                    "method": "console.run",
                    "params": {"code": "while True:\n    pass"},
                }
            )
        )
        proc.stdin.flush()
        time.sleep(0.25)
        proc.stdin.write(_frame({"id": 2, "method": "console.interrupt", "params": {}}))
        proc.stdin.flush()
        responses = {}
        deadline = time.monotonic() + 5.0
        while len(responses) < 2 and time.monotonic() < deadline:
            frame = _read_frame(proc.stdout)
            if frame.get("id") in (1, 2):
                responses[frame["id"]] = frame
        assert set(responses) == {1, 2}
        console = responses[1]
        assert console["ok"] is True
        assert console["result"]["interrupted"] is True
        assert "Interrupted" in (console["result"]["error"] or "")
        proc.stdin.write(
            _frame({"id": 3, "method": "console.run", "params": {"code": "1+1"}})
        )
        proc.stdin.flush()
        follow_up = _read_frame(proc.stdout)
        assert follow_up["id"] == 3 and follow_up["result"]["result"] == "2"
    finally:
        if proc.stdin:
            proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


# -- timeline / linked brushing --------------------------------------------


def test_timeline_branches_are_normalized_and_undo_snippet_runs(rt):
    initial = rt.snapshot_full()["timeline"]
    assert initial["steps_badge"] == "1 step · 1 branch"
    for _ in range(3):
        rt.worksheet_row_col_op(
            {"op": "insert_row", "index": 0, "sheet": "Book1/Peaks"}
        )
    rt.editor_undo({})  # current at node 2
    rt.worksheet_row_col_op(
        {"op": "insert_row", "index": 1, "sheet": "Book1/Peaks"}
    )  # node 4
    timeline = rt.snapshot_full()["timeline"]
    main_numbers = [step["number"] for step in timeline["steps"]]
    side_numbers = [step["number"] for step in timeline["side_steps"]]
    assert main_numbers == ["1", "2", "4"]
    assert side_numbers == ["3"]
    assert not (set(main_numbers) & set(side_numbers))
    assert timeline["steps_badge"] == "3 steps · 2 branches"
    assert timeline["side_steps"][0]["state"] == "side"
    # Current selected details are populated.
    assert timeline["selected"]["rows"]
    assert timeline["selected"]["affects"]
    assert "api.undo_to(" in timeline["selected"]["undo_snippet"]
    # Running the copied snippet works in the console.
    ran = rt.console_run({"code": timeline["selected"]["undo_snippet"]})
    assert ran["error"] is None
    # Jumping back exposes the future branch nodes in the main list and clears
    # side_steps (both branches now descend from the current node).
    jumped = rt.timeline_goto({"step": 2})["timeline"]
    main_numbers = [step["number"] for step in jumped["steps"]]
    assert "3" in main_numbers and "4" in main_numbers
    assert any(step["state"] == "future" for step in jumped["steps"])
    assert jumped["side_steps"] == []


def test_linked_brushing_persists_and_populates_brushed_points(rt):
    rt.worksheet_select(
        {"row_start": 2, "row_end": 4, "active_row": 2, "active_col": 0}
    )
    linked = rt.worksheet_set_linked({"linked": True})
    assert linked["linked"] is True
    assert linked["brushed_rows"] == [2, 3, 4]
    snapshot = rt.snapshot_full()
    worksheet = snapshot["worksheet"]
    assert worksheet["linked"] is True
    assert worksheet["brushed_rows"] == [2, 3, 4]
    assert snapshot["figure"]["plots"]
    for plot in snapshot["figure"]["plots"]:
        assert len(plot["brushed_points"]) == 3
    # The points correspond to plotted rows 2..4 of the active sheet.
    sheet = rt.state.project.sheet("Book1/Sheet1")
    xs = sheet.column("X").float_data()
    ys = sheet.column("Signal").float_data()
    first = snapshot["figure"]["plots"][0]["brushed_points"][0]
    assert first[0] == pytest.approx(float(xs[1]))
    assert first[1] == pytest.approx(float(ys[1]))
    # Persists across repeated snapshots and clears when switched off.
    assert rt.snapshot_full()["worksheet"]["linked"] is True
    rt.worksheet_set_linked({"linked": False})
    off = rt.snapshot_full()
    assert off["worksheet"]["linked"] is False
    assert off["worksheet"]["brushed_rows"] == []
    assert all(p["brushed_points"] == [] for p in off["figure"]["plots"])


# -- figure layout / journals / graph delete --------------------------------


def test_figure_layout_fields_graph_apply_and_paper(rt):
    figure = rt.snapshot_full()["figure"]
    for key in ("panel_gap_x", "panel_gap_y", "y_delta", "stack_offset"):
        assert isinstance(figure[key], (int, float))
    assert isinstance(figure["y_mode"], str)
    applied = rt.graph_apply(
        {
            "fields": {
                "panel_gap_x": 20.0,
                "panel_gap_y": 15.0,
                "y_delta": 0.5,
                "stack_offset": 1.6,
                "layout_rows": 2,
                "layout_cols": 3,
                "y_mode": "normalized",
                "paper_label": "A4 landscape",
                "width_mm": 297.0,
                "height_mm": 210.0,
                "dpi": 600,
            }
        }
    )
    fig = applied["figure"]
    assert fig["panel_gap_x"] == 20.0
    assert fig["panel_gap_y"] == 15.0
    assert fig["y_delta"] == 0.5
    assert fig["stack_offset"] == 1.6
    assert fig["layout_rows"] == 2 and fig["layout_cols"] == 3
    assert fig["y_mode"] == "normalized"
    assert fig["panels"][0]["y_mode"] == "normalized"
    assert fig["paper_label"] == "A4 landscape"
    assert fig["width_mm"] == 297.0 and fig["height_mm"] == 210.0
    assert fig["dpi"] == 600
    graph = rt.state.active_graph
    assert graph.panel_gap_x == 20.0
    assert graph.stack_offset == 1.6
    assert graph.first_layer.y_mode == "normalized"


def test_journal_apply_supports_all_core_presets_and_rejects_unknown(rt):
    names = journal_names()
    assert len(names) == 8
    for name in names:
        result = rt.journal_apply({"name": name})
        assert result["preset"] == name
        graph = rt.state.active_graph
        assert graph.journal_preset == name
        settings = JOURNAL_PRESETS[name]
        figure = rt.snapshot_full()["figure"]
        assert figure["width_mm"] == settings["width_mm"]
        assert figure["height_mm"] == settings["height_mm"]
        assert figure["dpi"] == int(settings["dpi"])
        assert graph.layout["width_mm"] == settings["width_mm"]
    # Case/spacing variants map to the canonical core preset.
    lower = rt.journal_apply({"name": "nature (single column)"})
    assert lower["preset"] == "Nature (single column)"
    display = rt.journal_apply({"name": "Science · 2 column"})
    assert display["preset"] == "Science (double column)"
    before = rt.state.active_graph.journal_preset
    with pytest.raises(BridgeError, match="unknown journal preset"):
        rt.journal_apply({"name": "ACS · 1 column"})
    assert rt.state.active_graph.journal_preset == before


def test_graph_remove_can_remove_last_graph_and_keeps_sheets(tmp_path):
    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.graph_create({"name": "Only"})
    sheets_before = sum(len(b.sheets) for b in runtime.state.project.workbooks)
    result = runtime.graph_remove({"name": "Only"})
    assert result["removed"] == "Only"
    assert runtime.state.project.graphs == []
    assert sum(len(b.sheets) for b in runtime.state.project.workbooks) == sheets_before
    snapshot = runtime.snapshot_full()
    assert snapshot["figure"]["name"] == ""
