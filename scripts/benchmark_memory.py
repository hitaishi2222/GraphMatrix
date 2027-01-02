#!/usr/bin/env python3
"""Repeatable memory benchmark for GraphMatrix (GUI sidecar + core workloads).

Each workload runs in a fresh Python process so RSS numbers do not add up
across workloads. Reports current (steady) and peak RSS in MiB for:

* ``idle``            — import + construct a ``BridgeRuntime``
* ``sample_project``  — 20k-row project, full snapshot, one PNG export
* ``rows_1e5``        — 100k-row CSV import + worksheet snapshot + save
* ``worksheet_1e6``   — 1e6-row wide worksheet (NaNs + text column) + range RPC
* ``edit_undo_loop``  — 30 × edit → snapshot → undo → save (bounded history)
* ``large_figure``    — 200k-point series snapshot + SVG export

Usage:
    python scripts/benchmark_memory.py                 # measure + compare
    python scripts/benchmark_memory.py --json          # machine-readable
    python scripts/benchmark_memory.py --update-budgets
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

BUDGETS = ROOT / "contracts" / "memory_budgets.json"
WORKLOADS = (
    "idle",
    "sample_project",
    "rows_1e5",
    "worksheet_1e6",
    "edit_undo_loop",
    "large_figure",
)


def _rss_mb() -> tuple[float, float]:
    """Return ``(current_rss_mb, peak_rss_mb)`` for this process."""
    current_kb = 0
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    current_kb = int(line.split()[1])
                    break
    except OSError:
        current_kb = 0
    peak_kb = 0
    try:
        import resource

        peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # Linux reports KiB, macOS reports bytes.
        peak_kb = peak if sys.platform != "darwin" else peak // 1024
    except Exception:  # noqa: BLE001
        peak_kb = current_kb
    return round(current_kb / 1024.0, 2), round(peak_kb / 1024.0, 2)


def _runtime():
    from graphmatrix.bridge.runtime import BridgeRuntime

    runtime = BridgeRuntime()
    runtime.project_new({})
    return runtime


def _add_columns(runtime, columns):
    api = runtime._api()
    source = "Book1/Sheet1"
    sheet = runtime._sheet(source)
    for name in list(sheet.column_names):
        api.remove_column(source, name)
    for name, kind, values in columns:
        api.add_column(source, name, kind, values)
    return sheet


def workload_idle() -> None:
    _runtime()


def workload_sample_project() -> None:
    import numpy as np

    runtime = _runtime()
    n = 20_000
    x = np.linspace(0.0, 10.0, n)
    _add_columns(
        runtime,
        [
            ("X", "X", x),
            ("Signal", "Y", np.sin(x) * np.exp(-x / 7.0)),
            ("Reference", "Y", np.cos(x)),
        ],
    )
    runtime.graph_create({"name": "G", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Signal", "style": "line"}
    )
    runtime.snapshot_full()
    with tempfile.TemporaryDirectory() as directory:
        runtime.export_graph(
            {"graph": "G", "path": str(Path(directory) / "g.png"), "format": "png"}
        )


def workload_rows_1e5() -> None:
    import numpy as np

    runtime = _runtime()
    n = 100_000
    x = np.linspace(0.0, 100.0, n)
    _add_columns(
        runtime,
        [
            ("X", "X", x),
            ("Y", "Y", 2.0 * x + 1.0 + np.sin(x)),
            ("Y2", "Y", np.cos(x)),
        ],
    )
    runtime.snapshot_full()
    with tempfile.TemporaryDirectory() as directory:
        runtime.project_save({"path": str(Path(directory) / "rows.rsproj")})


def workload_worksheet_1e6() -> None:
    import numpy as np

    runtime = _runtime()
    n = 1_000_000
    x = np.arange(n, dtype=float)
    y = np.sin(x / 1000.0)
    labels = np.array(["a", "bb", "ccc", ""], dtype=object)
    text = np.resize(labels, n)
    y[::97] = np.nan
    _add_columns(
        runtime,
        [("X", "X", x), ("Y", "Y", y), ("Notes", "Text", text)],
    )
    # Range RPC keeps the hot path off a full 1M-row snapshot.
    runtime._api().sheet("Book1/Sheet1")
    rows = runtime.worksheet_rows({"sheet": "Book1/Sheet1", "start": 0, "count": 60})
    assert len(rows["rows"]) == 60
    # Core analysis tolerates missing rows.
    assert float(np.nanmean(y)) < 1.0


def workload_edit_undo_loop() -> None:
    import numpy as np

    runtime = _runtime()
    n = 5_000
    x = np.linspace(0.0, 10.0, n)
    _add_columns(
        runtime,
        [("X", "X", x), ("Y", "Y", np.sin(x)), ("Z", "Y", np.cos(x))],
    )
    runtime.graph_create({"name": "G", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "style": "line"}
    )
    with tempfile.TemporaryDirectory() as directory:
        target = str(Path(directory) / "loop.rsproj")
        for index in range(30):
            runtime.worksheet_set_cells(
                {"sheet": "Book1/Sheet1", "start": "B1", "values": [[float(index)]]}
            )
            runtime.snapshot_full()
            runtime.editor_undo({})
            runtime.project_save({"path": target})


def workload_large_figure() -> None:
    import numpy as np

    runtime = _runtime()
    n = 200_000
    x = np.linspace(0.0, 100.0, n)
    y = np.sin(x) * np.exp(-x / 40.0) + 0.05 * np.cos(31.0 * x)
    _add_columns(runtime, [("X", "X", x), ("Y", "Y", y)])
    runtime.graph_create({"name": "Big", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "style": "line"}
    )
    runtime.snapshot_full()
    with tempfile.TemporaryDirectory() as directory:
        runtime.export_graph(
            {"graph": "Big", "path": str(Path(directory) / "big.svg"), "format": "svg"}
        )


WORKLOAD_FUNCS = {
    "idle": workload_idle,
    "sample_project": workload_sample_project,
    "rows_1e5": workload_rows_1e5,
    "worksheet_1e6": workload_worksheet_1e6,
    "edit_undo_loop": workload_edit_undo_loop,
    "large_figure": workload_large_figure,
}


def run_one(name: str) -> dict[str, float | str]:
    before_current, _ = _rss_mb()
    WORKLOAD_FUNCS[name]()
    current, peak = _rss_mb()
    return {
        "workload": name,
        "steady_mb": current,
        "peak_mb": peak,
        "growth_mb": round(current - before_current, 2),
    }


def measure_all() -> dict[str, dict[str, float | str]]:
    results: dict[str, dict[str, float | str]] = {}
    for name in WORKLOADS:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--workload",
            name,
            "--json",
        ]
        completed = subprocess.run(  # noqa: S603 - fixed local interpreter + script
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=240,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                f"workload {name!r} failed: {completed.stderr.strip()[-800:]}"
            )
        try:
            results[name] = json.loads(completed.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError) as exc:
            raise RuntimeError(
                f"workload {name!r} returned invalid JSON: {completed.stdout!r}"
            ) from exc
    return results


def compare_budgets(results: dict[str, dict[str, float | str]]) -> dict[str, object]:
    if not BUDGETS.is_file():
        return {"ok": False, "error": "missing contracts/memory_budgets.json"}
    budgets = json.loads(BUDGETS.read_text(encoding="utf-8"))
    tolerance = float(budgets.get("tolerance_percent", 25.0))
    entries = budgets.get("workloads", {})
    checks = []
    ok = True
    for name in WORKLOADS:
        measured = float(results[name]["peak_mb"])
        budget = float(entries.get(name, {}).get("peak_mb", 0.0))
        limit = budget * (1.0 + tolerance / 100.0)
        passed = measured <= limit if budget > 0 else True
        ok = ok and passed
        checks.append(
            {
                "workload": name,
                "peak_mb": measured,
                "budget_mb": budget,
                "limit_mb": round(limit, 2),
                "ok": passed,
            }
        )
    return {
        "ok": ok,
        "tolerance_percent": tolerance,
        "checks": checks,
    }


def write_budgets(results: dict[str, dict[str, float | str]]) -> None:
    payload = {
        "format": "graphmatrix-memory-budgets",
        "version": 1,
        "tolerance_percent": 30.0,
        "measured_on": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        "workloads": {
            name: {
                "peak_mb": round(float(results[name]["peak_mb"]), 1),
                "steady_mb": round(float(results[name]["steady_mb"]), 1),
            }
            for name in WORKLOADS
        },
    }
    BUDGETS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workload", choices=WORKLOADS, help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--update-budgets", action="store_true")
    parser.add_argument("--budget", action="store_true", help="fail on budget overrun")
    args = parser.parse_args(argv)
    if args.workload:
        result = run_one(args.workload)
        print(json.dumps(result))
        return 0
    results = measure_all()
    if args.update_budgets:
        write_budgets(results)
    comparison = compare_budgets(results) if BUDGETS.is_file() else {}
    payload = {"results": results, "comparison": comparison}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for name in WORKLOADS:
            item = results[name]
            print(
                f"{name:<16} steady {float(item['steady_mb']):7.1f} MiB  "
                f"peak {float(item['peak_mb']):7.1f} MiB"
            )
        if comparison:
            print("budget:", "PASS" if comparison.get("ok") else "FAIL")
    if args.budget and not comparison.get("ok", True):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
