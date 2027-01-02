"""Release 0.2.0 memory budgets, cache bounds and long-loop regression tests."""

from __future__ import annotations

import gc
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from graphmatrix.bridge.runtime import BridgeRuntime
from graphmatrix.core.model import ColumnType, Project, Workbook, Worksheet

ROOT = Path(__file__).resolve().parent.parent


def test_memory_budget_contract_and_benchmark_harness_exist():
    budgets_path = ROOT / "contracts" / "memory_budgets.json"
    assert budgets_path.is_file()
    budgets = json.loads(budgets_path.read_text(encoding="utf-8"))
    assert budgets["format"] == "graphmatrix-memory-budgets"
    assert budgets["tolerance_percent"] >= 10
    expected = {
        "idle",
        "sample_project",
        "rows_1e5",
        "worksheet_1e6",
        "edit_undo_loop",
        "large_figure",
    }
    assert expected <= set(budgets["workloads"])
    for entry in budgets["workloads"].values():
        assert entry["peak_mb"] > 20
    script = ROOT / "scripts" / "benchmark_memory.py"
    assert script.is_file()
    help_run = subprocess.run(  # noqa: S603 - fixed local interpreter
        [sys.executable, str(script), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--update-budgets" in help_run.stdout


def test_diagnostics_memory_and_bounded_snapshot_history():
    runtime = BridgeRuntime()
    runtime.project_new({})
    memory = runtime.diagnostics_memory({})
    assert memory["rss_bytes"] > 0
    assert memory["rss_mb"] > 1.0
    assert memory["snapshot_history"] <= runtime._snapshot_history_limit
    for _ in range(20):
        runtime._bump()
        runtime.snapshot_full()
    # Snapshot history is capped (default 8) so repeated refreshes stay bounded.
    assert len(runtime._snapshot_history) <= runtime._snapshot_history_limit
    after = runtime.diagnostics_memory({})
    assert after["snapshot_history"] <= runtime._snapshot_history_limit


def test_long_edit_undo_save_loop_keeps_state_and_memory_flat(tmp_path):
    runtime = BridgeRuntime()
    runtime.project_new({})
    api = runtime._api()
    sheet = runtime._sheet("Book1/Sheet1")
    for name in list(sheet.column_names):
        api.remove_column("Book1/Sheet1", name)
    x = np.linspace(0.0, 10.0, 2_000)
    api.add_column("Book1/Sheet1", "X", "X", x)
    api.add_column("Book1/Sheet1", "Y", "Y", np.sin(x))
    runtime.graph_create({"name": "Loop", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "style": "line"}
    )
    target = tmp_path / "loop.rsproj"
    gc.collect()
    before = runtime.diagnostics_memory({})["rss_mb"]
    for index in range(12):
        runtime.worksheet_set_cells(
            {"sheet": "Book1/Sheet1", "start": "B1", "values": [[float(index)]]}
        )
        runtime.editor_undo({})
    gc.collect()
    after = runtime.diagnostics_memory({})["rss_mb"]
    # The loop must not grow unboundedly on top of the already-loaded process.
    assert after - before < 80.0
    runtime.project_save({"path": str(target)})
    assert target.is_file()
    # A fresh snapshot keeps bounded sections and the edit/undo loop leaves no
    # residual worksheet changes behind.
    snap = runtime.snapshot_full()
    assert len(snap["worksheet"]["columns"]) == 2


def test_large_wide_sheet_with_nans_and_text_roundtrip(tmp_path):
    project = Project("Wide")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("Wide"))
    n = 30_000
    x = np.arange(n, dtype=float)
    y = np.where(x % 101 == 0, np.nan, np.sin(x / 100.0))
    labels = np.array(["alpha", "beta", "", "gamma"], dtype=object)
    text = np.resize(labels, n)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, y)
    sheet.add_column("Notes", ColumnType.TEXT, text)
    sheet.add_column("Masked", ColumnType.Y, y, mask=(x % 7 == 0))
    assert sheet.num_rows == n
    path = tmp_path / "wide.rsproj"
    project.save(path)
    reopened = Project.open(path)
    copy_sheet = reopened.workbooks[0].sheets[0]
    assert copy_sheet.num_rows == n
    assert int(np.isnan(copy_sheet.column("Y").float_data()).sum()) == int(
        np.isnan(y).sum()
    )
    assert copy_sheet.column("Notes").data[1] == "beta"
    assert copy_sheet.column("Masked").mask is not None
    assert int(copy_sheet.column("Masked").mask.sum()) == int((x % 7 == 0).sum())


def test_worksheet_range_rpc_does_not_materialize_whole_sheet():
    runtime = BridgeRuntime()
    runtime.project_new({})
    sheet = runtime._sheet("Book1/Sheet1")
    x = np.arange(50_000, dtype=float)
    sheet.set_value(0, 0, 0.0)  # keep default columns usable
    sheet.columns[0].data = x
    sheet.columns[1].data = np.sin(x / 100.0)
    result = runtime.worksheet_rows(
        {"sheet": "Book1/Sheet1", "start": 100, "count": 20}
    )
    assert len(result["rows"]) == 20
    assert result["total"] == 50_000
    # Only the requested block is serialized in the RPC response.
    assert result["rows"][0]["index"] == 101
