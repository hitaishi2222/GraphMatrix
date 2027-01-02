"""Release 0.2.0 bridge/snapshot integration tests."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pytest

from graphmatrix.bridge.runtime import BridgeError, BridgeRuntime
from graphmatrix.core.model import FORMAT_VERSION, MatrixData


def _runtime() -> BridgeRuntime:
    runtime = BridgeRuntime()
    runtime.project_new({})
    return runtime


def _fresh_xy(runtime: BridgeRuntime, xvals, yname="Y", yvals=None):
    api = runtime._api()
    sheet = runtime._sheet("Book1/Sheet1")
    for name in list(sheet.column_names):
        api.remove_column("Book1/Sheet1", name)
    api.add_column("Book1/Sheet1", "X", "X", list(xvals))
    api.add_column(
        "Book1/Sheet1",
        yname,
        "Y",
        list(yvals) if yvals is not None else [0.0] * len(xvals),
    )
    return sheet


def test_formula_autorecalc_cycle_revert_and_undo():
    runtime = _runtime()
    sheet = _fresh_xy(runtime, [1.0, 2.0, 3.0, 4.0])
    api = runtime._api()
    api.add_column("Book1/Sheet1", "B", "Y", [0.0, 0.0, 0.0, 0.0])
    api.add_column("Book1/Sheet1", "C", "Y", [0.0, 0.0, 0.0, 0.0])
    # Text/label columns on the same sheet must not break formula evaluation.
    api.add_column("Book1/Sheet1", "Notes", "Text", ["a", "b", "c", "d"])
    runtime.ws_ui["selection"]["active_col"] = 1
    runtime.ws_ui["selection"]["active_row"] = 2

    res = runtime.worksheet_formula(
        {
            "column": "B",
            "formula": "=A2*2",
            "anchor_row": 2,
            "missing_policy": "propagate",
        }
    )
    assert res["state"] == "valid"
    assert res["values"][:4] == [2.0, 4.0, 6.0, 8.0]
    assert "A · X" in res["dependencies"]

    res = runtime.worksheet_formula({"column": "C", "formula": "=B+1"})
    assert res["state"] == "valid"
    assert res["values"][:4] == [3.0, 5.0, 7.0, 9.0]

    # Editing a dependency recalculates B and then C (dependency order).
    runtime.worksheet_set_cells(
        {"sheet": "Book1/Sheet1", "start": "A1", "values": [[10.0]]}
    )
    snap = runtime.snapshot_full()
    cols = {c["name"]: c for c in snap["worksheet"]["columns"]}
    assert sheet.column("B").float_data()[:4].tolist() == [20.0, 4.0, 6.0, 8.0]
    assert sheet.column("C").float_data()[:4].tolist() == [21.0, 5.0, 7.0, 9.0]
    assert cols["B"]["formula_state"] == "valid"
    assert cols["C"]["dependencies"] == ["C · B"]
    assert cols["B"]["dependents"] == ["D · C"]

    # Undo restores formula values; redo recomputes them.
    runtime.editor_undo({})
    assert sheet.column("B").float_data()[:4].tolist() == [2.0, 4.0, 6.0, 8.0]
    runtime.editor_redo({})
    assert sheet.column("B").float_data()[:4].tolist() == [20.0, 4.0, 6.0, 8.0]

    # Cycle keeps the last valid data and reports the cycle path.
    runtime.ws_ui["selection"]["active_row"] = 2
    res = runtime.worksheet_formula({"column": "B", "formula": "=C*2"})
    assert res["state"] == "cycle"
    assert res["cycle"] == ["B", "C", "B"]
    assert "Cycle detected" in res["error"]
    assert "was not changed" not in res["error"]  # message is column-level
    runtime.ws_ui["selection"]["active_col"] = 2
    snap = runtime.snapshot_full()
    assert snap["worksheet"]["formula_state"] == "cycle"
    assert snap["worksheet"]["formula_cycle"] == ["B", "C", "B"]
    assert sheet.column("B").float_data()[:4].tolist() == [20.0, 4.0, 6.0, 8.0]

    reverted = runtime.worksheet_revert_formula({"column": "B"})
    assert reverted["state"] == "valid"
    assert reverted["values"][:4] == [20.0, 4.0, 6.0, 8.0]

    # Formula options: turning auto-recalculate off stops updates.
    options = runtime.worksheet_formula_options(
        {"column": "B", "auto_recalculate": False, "missing_policy": "zero"}
    )
    assert options["auto_recalculate"] is False
    assert options["missing_policy"] == "zero"
    runtime.worksheet_set_cells(
        {"sheet": "Book1/Sheet1", "start": "A1", "values": [[20.0]]}
    )
    assert sheet.column("B").float_data()[:4].tolist() == [20.0, 4.0, 6.0, 8.0]


def test_selection_shared_range_fit_slope_stats_and_one_undo_step():
    runtime = _runtime()
    _fresh_xy(runtime, [1.0, 2.0, 3.0, 4.0, 5.0], yvals=[2.0, 4.0, 6.0, 8.0, 10.0])
    runtime.graph_create({"name": "G", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "style": "line", "legend": "Y"}
    )
    runtime.graph_create({"name": "Other", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "style": "line", "legend": "Y"}
    )
    runtime.session_set_active_graph({"graph": "G"})

    res = runtime.selection_set_range({"graph": "G", "x_min": 2.0, "x_max": 4.0})
    sel = res["selection"]
    assert sel["active"] is True
    assert sel["count"] == 3
    assert sel["row_ids"] == [2, 3, 4]
    assert sel["row_start"] == 2 and sel["row_end"] == 4
    assert sel["x_min"] == 2.0 and sel["x_max"] == 4.0
    assert any("Other" in view["name"] for view in sel["linked_views"])

    snap = runtime.snapshot_full()
    assert snap["figure"]["selection"]["count"] == 3
    assert snap["worksheet"]["brushed_rows"] == [2, 3, 4]
    assert snap["figure"]["plots"][0]["brushed_points"] == [
        [2.0, 4.0],
        [3.0, 6.0],
        [4.0, 8.0],
    ]
    # The other graph also gets the linked overlay points.
    other = next(f for f in snap["figures"] if f["name"] == "Other")
    assert len(other["plots"][0]["brushed_points"]) == 3

    # Stable source-row IDs survive inserting a row before the selection.
    runtime.worksheet_row_col_op({"op": "insert_row", "index": 0, "count": 1})
    action = runtime.selection_action({"action": "fit", "apply": True})
    assert action["action"] == "fit"
    assert action["applied"] is True
    assert action["result"]["summary"]["R²"] == pytest.approx(1.0, abs=1e-6)
    assert action["result"]["summary"]["N"] == 3.0
    assert action["result"]["curves"]["Fit"]["y"][0] == pytest.approx(4.0, abs=1e-6)
    snap = runtime.snapshot_full()
    assert snap["worksheet"]["brushed_rows"] == [3, 4, 5]

    # Apply added columns + annotation as one undoable operation.
    undo = runtime.editor_undo({})
    assert undo["undone"] is True
    assert undo["label"] == "Apply selection analysis"
    sheets = runtime._sheet("Book1/Sheet1")
    assert sheets.column("Fit_X") is None
    assert runtime._graph("G").annotations == []
    runtime.editor_redo({})
    assert runtime._sheet("Book1/Sheet1").column("Fit_X") is not None
    assert runtime._graph("G").annotations

    slope = runtime.selection_action({"action": "slope", "apply": False})
    assert slope["result"]["kind"] == "slope"
    assert slope["result"]["summary"]["Slope"] == pytest.approx(2.0, abs=1e-6)
    stats = runtime.selection_action({"action": "stats", "apply": False})
    assert stats["result"]["kind"] == "descriptive"
    copied = runtime.selection_action({"action": "copy"})
    assert len(copied["x"]) == 3 and len(copied["y"]) == 3

    rows_res = runtime.selection_set_rows({"graph": "G", "row_start": 2, "row_end": 3})
    assert rows_res["selection"]["row_ids"] == [1, 2]
    cleared = runtime.selection_clear({})
    assert cleared["selection"]["active"] is False
    with pytest.raises(BridgeError):
        runtime.selection_action({"action": "fit"})


def test_recipes_bridge_validate_run_apply_persist_and_batch():
    runtime = _runtime()
    x = np.linspace(0.0, 5.0, 40)
    y = 0.5 * x + 1.0 + 0.01 * np.sin(x)
    _fresh_xy(runtime, x, yvals=y)
    recipe = {
        "name": "Linear + summary",
        "source": "Book1/Sheet1",
        "x": "X",
        "y": "Y",
        "steps": [
            {"id": "lin", "tool": "linear", "label": "Linear regression", "params": {}},
            {
                "id": "desc",
                "tool": "descriptive",
                "label": "Descriptive stats",
                "params": {},
            },
        ],
    }
    saved = runtime.recipe_save({"recipe": recipe})
    assert saved["saved"] is True
    cards = runtime.recipe_list({})["recipes"]
    assert any(c["name"] == "Linear + summary" and c["saved"] for c in cards)
    assert any(c["builtin"] for c in cards)
    validation = runtime.recipe_validate({"name": "Linear + summary"})
    assert validation["valid"] is True
    assert validation["validation"]["checks"]
    assert all(check["ok"] for check in validation["validation"]["checks"])

    run = runtime.recipe_run({"name": "Linear + summary", "apply": True})
    assert run["ok"] is True
    assert run["status"] == "done"
    assert run["result"]["kind"] in ("linear", "regression", "descriptive")
    assert run["recipe"]["status"] == "done"
    assert run["recipe"]["step_count"] == 2
    assert run["applied"] is True
    assert runtime._sheet("Book1/Sheet1").column("Fit_X") is not None

    # Provenance and recipes persist in the project archive.
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        path = Path(directory) / "recipes.rsproj"
        runtime.project_save({"path": str(path)})
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(zf.read("project.json"))
        assert manifest["version"] == FORMAT_VERSION == 4
        assert manifest["recipes"][0]["name"] == "Linear + summary"
        assert manifest["provenance"]
        reopened = BridgeRuntime()
        reopened.project_open({"path": str(path)})
        assert opened_recipe_names(reopened) == ["Linear + summary"]
        assert reopened.provenance

    deleted = runtime.recipe_delete({"name": "Linear + summary"})
    assert deleted["removed"] is True
    assert not any(
        c["name"] == "Linear + summary" and c["saved"]
        for c in runtime.recipe_list({})["recipes"]
    )


def opened_recipe_names(runtime: BridgeRuntime) -> list[str]:
    return [r.get("name", "") for r in runtime.state.project.recipes]


def test_grouped_stat_plot_snapshot_and_export(tmp_path):
    runtime = _runtime()
    api = runtime._api()
    sheet = runtime._sheet("Book1/Sheet1")
    for name in list(sheet.column_names):
        api.remove_column("Book1/Sheet1", name)
    treatments = ["Control"] * 4 + ["Low"] * 4 + ["High"] * 4
    sessions = ["Day 1"] * 6 + ["Day 7"] * 6
    values = [1.0, 2.0, 1.5, 2.5, 2.0, 3.0, 7.5, 8.5, 8.0, 9.0, 8.5, 9.5]
    api.add_column("Book1/Sheet1", "Treatment", "Label", treatments)
    api.add_column("Book1/Sheet1", "Response", "Y", values)
    api.add_column("Book1/Sheet1", "Session", "Group", sessions)
    runtime.graph_create({"name": "Stats", "graph_type": "simple"})
    added = runtime.graph_add_plot(
        {
            "sheet": "Book1/Sheet1",
            "x": "Treatment",
            "y": "Response",
            "group": "Session",
            "style": "box + points",
            "legend": "Response",
            "show_n": True,
            "significance": True,
            "stats_test": "welch_holm",
        }
    )
    assert added["legend"] == "Response"
    snap = runtime.snapshot_full()
    plot = snap["figure"]["plots"][0]
    assert plot["style_kind"] == "box"
    assert plot["show_points"] is True
    assert plot["group"] == "Session"
    grouped = plot["grouped"]
    assert grouped["categories"] == ["Control", "Low", "High"]
    assert len(grouped["series"]) == 2
    first = grouped["series"][0]
    assert len(first["groups"]) == 3
    assert sum(g["n"] for g in first["groups"]) == 6
    assert first["groups"][0]["n"] == 4
    assert grouped["brackets"]
    assert grouped["test"] == "welch_holm"

    out = tmp_path / "stats.png"
    exported = runtime.export_graph(
        {"graph": "Stats", "path": str(out), "format": "png"}
    )
    assert Path(exported["path"]).is_file() and out.stat().st_size > 1000
    svg = tmp_path / "stats.svg"
    runtime.export_graph({"graph": "Stats", "path": str(svg), "format": "svg"})
    assert "<svg" in svg.read_text(encoding="utf-8")


def _write_netcdf(path: Path) -> None:
    try:
        import xarray as xr

        lon = np.linspace(10.0, 20.0, 12)
        lat = np.linspace(40.0, 50.0, 8)
        time = np.array(["2026-01-01", "2026-01-02"], dtype="datetime64[ns]")
        data = np.arange(2 * 8 * 12, dtype="float32").reshape(2, 8, 12) / 100.0
        data[1, 2, 3] = np.nan
        data[1, 4, 5] = np.nan
        ds = xr.Dataset(
            {
                "temp": (
                    ("time", "lat", "lon"),
                    data,
                    {
                        "units": "K",
                        "long_name": "temperature",
                        "standard_name": "air_temperature",
                        "_FillValue": -9999.0,
                    },
                ),
                "precip": (
                    ("time", "lat", "lon"),
                    np.ones_like(data),
                    {"units": "mm"},
                ),
            },
            coords={"time": time, "lat": lat, "lon": lon},
            attrs={
                "title": "Rainfall grid",
                "source": "unit-test",
                "history": "created for v0.2.0 tests",
                "Conventions": "CF-1.8",
            },
        )
        ds.to_netcdf(path, engine="h5netcdf")
        return
    except Exception:
        from scipy.io import netcdf_file

        lon = np.linspace(10.0, 20.0, 12, dtype="float32")
        lat = np.linspace(40.0, 50.0, 8, dtype="float32")
        data = np.arange(2 * 8 * 12, dtype="float32").reshape(2, 8, 12) / 100.0
        data[1, 2, 3] = np.nan
        data[1, 4, 5] = np.nan
        with netcdf_file(str(path), "w") as handle:
            handle.createDimension("time", 2)
            handle.createDimension("lat", 8)
            handle.createDimension("lon", 12)
            time_var = handle.createVariable("time", "f", ("time",))
            time_var[:] = np.arange(2, dtype="float32")
            lat_var = handle.createVariable("lat", "f", ("lat",))
            lat_var[:] = lat
            lon_var = handle.createVariable("lon", "f", ("lon",))
            lon_var[:] = lon
            var = handle.createVariable("temp", "f", ("time", "lat", "lon"))
            var[:] = data
            var.units = "K"
            var.long_name = "temperature"
            var.standard_name = "air_temperature"
            var._FillValue = np.float32(-9999.0)
            precip = handle.createVariable("precip", "f", ("time", "lat", "lon"))
            precip[:] = np.ones_like(data)
            precip.units = "mm"
            handle.title = "Rainfall grid"
            handle.source = "unit-test"
            handle.history = "created for v0.2.0 tests"
            handle.Conventions = "CF-1.8"


def test_matrix_netcdf_import_heatmap_and_roundtrip(tmp_path):
    nc_path = tmp_path / "rainfall_grid.nc"
    _write_netcdf(nc_path)
    runtime = _runtime()
    preview = runtime.import_preview({"path": str(nc_path)})
    info = preview["netcdf"]
    assert info["format"] == "netcdf"
    # Flat metadata lets the native import dialog detect NetCDF directly.
    assert preview["format"] == "netcdf"
    assert preview["variables"] == info["variables"]
    assert preview["suggested"]["variable"] == info["suggested"]["variable"]
    names = {v["name"] for v in info["variables"]}
    assert {"temp", "precip"} <= names
    assert any(d["name"] == "lon" for d in info["dimensions"])
    suggested = info["suggested"]
    assert suggested["variable"] == "temp"
    preview2 = runtime.import_preview(
        {
            "path": str(nc_path),
            "variable": "temp",
            "x": "lon",
            "y": "lat",
            "time_index": 1,
        }
    )
    assert preview2["netcdf"]["suggested"]["variable"] == "temp"
    assert "temp" in preview2["columns"]

    imported = runtime.import_run(
        {
            "path": str(nc_path),
            "variable": "temp",
            "x": "lon",
            "y": "lat",
            "time_index": 1,
            "missing_policy": "mask_nan",
            "as_matrix": True,
            "sheet": "rainfall_grid",
        }
    )
    assert imported["matrix"]["rows"] == 8
    assert imported["matrix"]["cols"] == 12
    assert imported["matrix"]["masked_count"] >= 2
    snap = runtime.snapshot_full()
    matrix = snap["worksheet"]["matrix"]
    assert matrix["name"] == "rainfall_grid"
    assert matrix["masked_count"] >= 2
    assert matrix["metadata"]["units"] == "K"
    assert matrix["x_name"] == "lon" and matrix["y_name"] == "lat"

    runtime.graph_create({"name": "Heat", "graph_type": "simple"})
    runtime.graph_add_plot(
        {
            "sheet": f"{imported['book']}/rainfall_grid",
            "x": "lon",
            "y": "lat",
            "z": "temp",
            "style": "heatmap",
            "legend": "Temperature field",
        }
    )
    snap = runtime.snapshot_full()
    plot = snap["figure"]["plots"][0]
    assert plot["style_kind"] == "heatmap"
    assert plot["grid"] is not None
    assert len(plot["grid"]["x"]) == 12
    assert len(plot["grid"]["y"]) == 8
    assert len(plot["grid"]["z"]) == 96
    assert plot["masked_count"] >= 2
    assert plot["z_label"] == "T (K)" or plot["z_label"]

    out = tmp_path / "heat.png"
    runtime.export_graph({"graph": "Heat", "path": str(out), "format": "png"})
    assert out.is_file() and out.stat().st_size > 1000

    # Round-trip matrix data + metadata in the project archive.
    path = tmp_path / "matrix.rsproj"
    runtime.project_save({"path": str(path)})
    reopened = BridgeRuntime()
    reopened.project_open({"path": str(path)})
    sheet = next(
        s
        for book in reopened.state.project.workbooks
        for s in book.sheets
        if s.name == "rainfall_grid"
    )
    assert sheet.kind == "matrix"
    assert isinstance(sheet.matrix, MatrixData)
    assert sheet.matrix.masked_count == matrix["masked_count"]
    assert sheet.matrix.metadata.get("units") == "K"

    # Export matrix as long-form CSV.
    csv_path = tmp_path / "matrix.csv"
    book_name = next(
        book.name
        for book in reopened.state.project.workbooks
        if any(s is sheet for s in book.sheets)
    )
    exported = reopened.export_sheet(
        {"sheet": f"{book_name}/{sheet.name}", "path": str(csv_path)}
    )
    assert exported["rows"] == 96
    assert csv_path.read_text(encoding="utf-8").splitlines()[0] == "lon,lat,temp"


def test_date_axis_timezone_ticks_missing_dates_and_roundtrip(tmp_path):
    runtime = _runtime()
    api = runtime._api()
    sheet = runtime._sheet("Book1/Sheet1")
    for name in list(sheet.column_names):
        api.remove_column("Book1/Sheet1", name)
    # Daily dates in Asia/Kolkata with Jan 16-17 missing.
    days = [d for d in range(1, 32) if d not in (16, 17)]
    iso = [f"2026-01-{d:02d}" for d in days]
    dates = np.array(iso, dtype="datetime64[D]")
    api.add_column("Book1/Sheet1", "Date", "Date", dates)
    api.set_date_column(
        "Book1/Sheet1",
        "Date",
        timezone="Asia/Kolkata",
        date_format="MMM dd",
        date_locale="en-GB",
    )
    api.add_column(
        "Book1/Sheet1",
        "Signal",
        "Y",
        [float(np.sin(i / 4.0)) for i in range(len(days))],
    )
    runtime.graph_create({"name": "DateG", "graph_type": "simple"})
    runtime.graph_add_plot(
        {
            "sheet": "Book1/Sheet1",
            "x": "Date",
            "y": "Signal",
            "style": "line",
            "legend": "Signal",
        }
    )
    snap = runtime.snapshot_full()
    axis = snap["figure"]["date_axis"]
    assert axis["active"] is True
    assert axis["timezone"] == "Asia/Kolkata"
    assert "UTC+05:30" in axis["timezone_label"]
    assert len(axis["tick_positions"]) == len(axis["tick_labels"]) > 0
    assert axis["missing_count"] >= 2
    assert any(
        "16" in text and "17" in text for text in axis["missing_dates"] + [axis["note"]]
    )
    panel = snap["figure"]["panels"][0]
    assert panel["x_datetime"] is True
    assert panel["x_tick_labels"] == axis["tick_labels"]

    cols = {c["name"]: c for c in snap["worksheet"]["columns"]}
    assert cols["Date"]["kind"] == "Date"
    assert cols["Date"]["timezone"] == "Asia/Kolkata"
    assert cols["Date"]["date_format"] == "MMM dd"

    # Selection by epoch range works on the numeric date axis.
    pos = axis["tick_positions"]
    res = runtime.selection_set_range(
        {"graph": "DateG", "x_min": pos[0], "x_max": pos[2]}
    )
    assert res["selection"]["count"] > 0

    path = tmp_path / "dates.rsproj"
    runtime.project_save({"path": str(path)})
    reopened = BridgeRuntime()
    reopened.project_open({"path": str(path)})
    sheet2 = reopened._sheet("Book1/Sheet1")
    col = sheet2.column("Date")
    assert col.timezone == "Asia/Kolkata"
    assert col.date_format == "MMM dd"
    assert col.col_type.value == "Date"
    reopened_snap = reopened.snapshot_full()
    assert reopened_snap["figure"]["date_axis"]["active"] is True


def test_date_x_range_text_preference_and_formatted_editing():
    from graphmatrix.core import dates as core_dates

    assert (
        core_dates.format_epoch(
            1767551400.0,
            timezone="Asia/Kolkata",
            date_format="DD-MM-YYYY",
        )
        == "05-01-2026"
    )
    assert core_dates.parse_date_text(
        "05-01-2026", timezone="Asia/Kolkata", date_format="DD-MM-YYYY"
    ) == pytest.approx(1767551400.0)

    runtime = _runtime()
    runtime.prefs_set({"date_format": "YYYY-MM-DD"})
    api = runtime._api()
    sheet = runtime._sheet("Book1/Sheet1")
    for name in list(sheet.column_names):
        api.remove_column("Book1/Sheet1", name)
    dates = np.array(
        ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-10"],
        dtype="datetime64[D]",
    )
    api.add_column("Book1/Sheet1", "Date", "Date", dates)
    api.add_column("Book1/Sheet1", "Signal", "Y", [1.0, 2.0, 3.0, 4.0, 5.0])
    runtime.graph_create({"name": "DateRange", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "Date", "y": "Signal", "style": "line"}
    )
    snap = runtime.snapshot_full()
    axis = snap["figure"]["date_axis"]
    assert axis["format"] == "YYYY-MM-DD"
    assert axis["range_min_text"] == "2026-01-05"
    assert axis["range_max_text"] == "2026-01-10"

    # Layer format overrides preference and controls both display and parsing.
    runtime.graph_apply(
        {"graph": "DateRange", "layer": 0, "fields": {"x_date_format": "DD-MM-YYYY"}}
    )
    snap = runtime.snapshot_full()
    axis = snap["figure"]["date_axis"]
    assert axis["format"] == "DD-MM-YYYY"
    assert axis["range_min_text"] == "05-01-2026"
    assert axis["range_max_text"] == "10-01-2026"

    runtime.graph_apply(
        {
            "graph": "DateRange",
            "layer": 0,
            "fields": {"x_min": "06-01-2026", "x_max": "08-01-2026"},
        }
    )
    snap = runtime.snapshot_full()
    axis = snap["figure"]["date_axis"]
    assert axis["range_min_text"] == "06-01-2026"
    assert axis["range_max_text"] == "08-01-2026"
    layer = runtime._graph("DateRange").first_layer
    assert layer.x_min == pytest.approx(
        core_dates.parse_date_text("06-01-2026", date_format="DD-MM-YYYY")
    )
    with pytest.raises(BridgeError, match="invalid date"):
        runtime.graph_apply(
            {"graph": "DateRange", "layer": 0, "fields": {"x_min": "not-a-date"}}
        )

    # Removing the layer format falls back to the preference default.
    runtime.prefs_set({"date_format": "DD/MM/YYYY"})
    runtime.graph_apply(
        {"graph": "DateRange", "layer": 0, "fields": {"x_date_format": ""}}
    )
    snap = runtime.snapshot_full()
    axis = snap["figure"]["date_axis"]
    assert axis["format"] == "DD/MM/YYYY"
    assert axis["range_min_text"] == "06/01/2026"


def test_composition_insets_and_roundtrip(tmp_path):
    runtime = _runtime()
    _fresh_xy(runtime, [1.0, 2.0, 3.0, 4.0], yvals=[2.0, 4.0, 6.0, 8.0])
    runtime.graph_create({"name": "Base", "graph_type": "simple"})
    runtime.graph_add_plot(
        {"sheet": "Book1/Sheet1", "x": "X", "y": "Y", "style": "line", "legend": "Y"}
    )
    added = runtime.graph_add_inset(
        {
            "graph": "Base",
            "linked_panel": 0,
            "x_min": 2.0,
            "x_max": 3.5,
            "x_mm": 60.0,
            "y_mm": 20.0,
            "w_mm": 40.0,
            "h_mm": 30.0,
            "share_x": True,
            "title": "Zoom",
        }
    )
    inset_id = added["inset"]["id"]
    snap = runtime.snapshot_full()
    inset = snap["figure"]["insets"][0]
    assert inset["id"] == inset_id
    assert inset["x_range"] == [2.0, 3.5]
    assert inset["w_mm"] == 40.0
    assert len(inset["plots"]) == 1
    assert inset["linked_panel"] == 0

    updated = runtime.graph_update_inset(
        {"graph": "Base", "inset": inset_id, "w_mm": 55.0, "title": "Zoom A"}
    )
    assert updated["inset"]["w_mm"] == 55.0
    assert updated["inset"]["title"] == "Zoom A"

    composed = runtime.graph_compose(
        {"name": "Composite", "sources": ["Base"], "template": "l-inset"}
    )
    assert composed["graph"] == "Composite"
    snap = runtime.snapshot_full()
    assert snap["figure"]["composition"]["template"] == "l-inset"
    assert snap["figure"]["composition"]["width_mm"] == 180.0
    assert snap["figure"]["composition"]["inset_count"] == 1
    assert snap["figure"]["insets"]
    assert snap["figure"]["show_panel_labels"] is True

    out = tmp_path / "composite.png"
    runtime.export_graph({"graph": "Composite", "path": str(out), "format": "png"})
    assert out.is_file() and out.stat().st_size > 1000

    removed = runtime.graph_remove_inset({"graph": "Composite", "inset": "inset-1"})
    assert removed["removed"]
    # Undo restores the inset.
    runtime.editor_undo({})
    assert len(runtime._graph("Composite").insets) == 1

    path = tmp_path / "composite.rsproj"
    runtime.project_save({"path": str(path)})
    reopened = BridgeRuntime()
    reopened.project_open({"path": str(path)})
    graph = reopened._graph("Composite")
    assert graph.composition["template"] == "l-inset"
    assert len(graph.insets) == 1


def test_surface_fit_analysis_plot_and_snapshot(tmp_path):
    runtime = _runtime()
    api = runtime._api()
    sheet = runtime._sheet("Book1/Sheet1")
    for name in list(sheet.column_names):
        api.remove_column("Book1/Sheet1", name)
    gx = np.linspace(-2.0, 2.0, 11)
    gy = np.linspace(-2.0, 2.0, 11)
    xs, ys, zs = [], [], []
    for yy in gy:
        for xx in gx:
            xs.append(float(xx))
            ys.append(float(yy))
            zs.append(
                0.2
                + 0.05 * float(xx)
                - 0.03 * float(yy)
                + 1.2
                * np.exp(
                    -((float(xx) - 0.1) ** 2 + (float(yy) + 0.2) ** 2) / (2 * 0.6**2)
                )
            )
    api.add_column("Book1/Sheet1", "X", "X", xs)
    api.add_column("Book1/Sheet1", "Y", "Y", ys)
    api.add_column("Book1/Sheet1", "Z", "Z", zs)
    result = runtime.analysis_run(
        {"tool": "surface_fit", "sheet": "Book1/Sheet1", "x": "X", "y": "Y", "z": "Z"}
    )
    assert result["kind"] == "surface_fit"
    assert result["summary"]["R²"] > 0.99
    fit = result["surfaces"]["fit"]
    assert len(fit["x"]) == 21 and len(fit["y"]) == 21
    assert len(fit["z_fit"]) > 0
    assert result["parameters"]
    assert any(p.get("ci95") is not None for p in result["parameters"])

    runtime.graph_create({"name": "Surface", "graph_type": "simple"})
    runtime.graph_add_plot(
        {
            "sheet": "Book1/Sheet1",
            "x": "X",
            "y": "Y",
            "z": "Z",
            "style": "3d surface",
            "fit_surface": True,
            "fit_model": "Gaussian + plane",
            "show_ci": True,
            "residual_colors": True,
            "legend": "Surface",
        }
    )
    snap = runtime.snapshot_full()
    plot = snap["figure"]["plots"][0]
    assert plot["style_kind"] == "3d surface"
    assert plot["fit_surface"] is True
    meta = plot["fit_meta"]
    assert meta["model"] == "Gaussian + plane"
    assert meta["r2"] > 0.99
    assert meta["n"] == 121
    assert len(meta["fit_grid"]["x"]) == 21
    assert meta["fit_grid"]["z"]
    assert meta["ci_grid"]["z"]
    assert len(meta["residual_colors"]) == 121

    out = tmp_path / "surface.png"
    runtime.export_graph({"graph": "Surface", "path": str(out), "format": "png"})
    assert out.is_file() and out.stat().st_size > 1000


def test_version_format_migration_diagnostics_and_contracts():
    runtime = _runtime()
    caps = runtime.app_capabilities({})
    assert "selection.set_range" in caps["methods"]
    assert "recipe.run" in caps["methods"]
    assert "worksheet.formula_options" in caps["methods"]
    assert "graph.add_inset" in caps["methods"]
    assert "diagnostics.memory" in caps["methods"]
    for feature in (
        "selection",
        "formulas",
        "recipes",
        "grouped_plots",
        "composition",
        "matrix",
        "netcdf",
        "date_axis",
        "surface_fit",
    ):
        assert feature in caps["features"]

    mem = runtime.diagnostics_memory({})
    assert mem["rss_bytes"] > 0
    assert "snapshot_history" in mem

    # Migration v3 -> v4 adds recipes/provenance defaults.
    from graphmatrix.core.model import migrate_payload

    migrated = migrate_payload(
        {"format": "graphmatrix-project", "version": 3, "workbooks": [], "graphs": []}
    )
    assert migrated["version"] == FORMAT_VERSION == 4
    assert migrated["recipes"] == []
    assert migrated["provenance"] == []
