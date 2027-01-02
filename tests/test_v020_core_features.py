"""GraphMatrix 0.2.0 core-feature contracts.

Covers dates, matrix/NetCDF, grouped statistics, surface fitting, shared
selection, reproducible recipes, plotting resolution, publication export and
the Python scripting API.
"""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path

import numpy as np
import pytest
from scipy import stats
from scipy.io import netcdf_file

from graphmatrix.core import dates, matrix, recipes, selection
from graphmatrix.core.analysis import descriptive, grouped, surface
from graphmatrix.core.commands import CommandStack
from graphmatrix.core.io import importer
from graphmatrix.core.io.export import _apply_date_policy, export_graph
from graphmatrix.core.model import (
    Column,
    ColumnType,
    Graph,
    Inset,
    MatrixData,
    PlotSpec,
    PlotStyle,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.core.plotting import (
    resolve_layer_date_axis,
    resolve_plot,
)
from graphmatrix.core.schemas import (
    ANALYSIS_TOOL_IDS,
    analysis_tool_choices,
    core_schemas,
    plot_capabilities,
    project_rules,
)
from graphmatrix.core.scripting.api import GraphMatrixAPI

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sheet_api() -> tuple[GraphMatrixAPI, CommandStack]:
    stack = CommandStack()
    api = GraphMatrixAPI(Project("Test"), stack)
    return api, stack


def _make_nc(path: Path, *, fill: float = -9999.0) -> Path:
    with netcdf_file(str(path), "w") as handle:
        handle.createDimension("lat", 3)
        handle.createDimension("lon", 4)
        lat = handle.createVariable("lat", "f8", ("lat",))
        lat[:] = [10.0, 20.0, 30.0]
        lat.units = "degN"
        lon = handle.createVariable("lon", "f8", ("lon",))
        lon[:] = [70.0, 71.0, 72.0, 73.0]
        lon.units = "degE"
        rain = handle.createVariable("rain", "f8", ("lat", "lon"))
        arr = np.arange(12, dtype=float).reshape(3, 4)
        arr[1, 2] = fill
        rain[:] = arr
        rain.units = "mm"
        rain.long_name = "Rainfall"
        rain._FillValue = fill
        handle.title = "Rainfall fixture"
        handle.source = "unit-test"
    return path


def _simple_project() -> tuple[Project, Graph]:
    project = Project("P")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    x = np.linspace(0.0, 10.0, 101)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, 3.0 * x + 2.0)
    graph = Graph("G")
    graph.first_layer.plots.append(PlotSpec("B/S", "X", "Y"))
    project.add_graph(graph)
    return project, graph


# ---------------------------------------------------------------------------
# Dates / timezone / date axes
# ---------------------------------------------------------------------------


def test_dates_timezone_epoch_and_iso_serialization_roundtrip():
    tz = dates.resolve_timezone("Asia/Kolkata")
    assert dates.timezone_label(tz) == "UTC+05:30"
    assert dates.timezone_label("+05:30") == "UTC+05:30"
    with pytest.raises(ValueError):
        dates.resolve_timezone("Not/AZone")

    wall = "2026-01-15 00:00:00"
    epoch_utc = dates.wall_clock_to_epoch(wall, "UTC")
    epoch_ist = dates.wall_clock_to_epoch(wall, "Asia/Kolkata")
    assert epoch_utc - epoch_ist == pytest.approx(5.5 * 3600.0)
    back = dates.epoch_to_wall_clock(epoch_ist, tz)
    assert back.year == 2026 and back.month == 1 and back.day == 15
    assert back.hour == 0

    col = Column(
        "When",
        ColumnType.DATE,
        np.array(["2026-01-15", "NaT", "2026-01-18"], dtype="datetime64[ns]"),
        timezone="Asia/Kolkata",
    )
    epochs = dates.column_epoch_seconds(col)
    assert epochs[0] == pytest.approx(epoch_ist)
    assert math.isnan(epochs[1])
    assert epochs[2] - epochs[0] == pytest.approx(3 * 86400.0)

    payload = col.to_dict()
    assert isinstance(payload["data"][0], str)
    restored = Column.from_dict(payload)
    assert restored.timezone == "Asia/Kolkata"
    assert restored.dtype.kind == "M"
    assert np.isnat(restored.data[1])
    assert str(restored.data[0]).startswith("2026-01-15")


def test_axis_ticks_daily_missing_report_gaps_and_locators():
    col = Column(
        "When",
        ColumnType.DATE,
        np.array(["2026-01-15", "2026-01-18", "2026-01-19"], dtype="datetime64[ns]"),
        timezone="Asia/Kolkata",
    )
    epochs = dates.column_epoch_seconds(col)
    ticks = dates.axis_ticks(
        epochs, timezone="Asia/Kolkata", locale="en-GB", locator="auto"
    )
    assert ticks["locator"] == "days"
    assert ticks["timezone_label"] == "UTC+05:30"
    assert ticks["missing_dates"] == ["2026-01-16..2026-01-17"]
    assert ticks["missing_count"] == 2
    assert len(ticks["positions"]) == len(ticks["labels"]) == 5
    assert ticks["labels"][0] == "15 Jan"
    assert "missing" in ticks["note"]
    assert ticks["epoch_range"] == pytest.approx([epochs[0], epochs[2]])
    assert len(ticks["gaps"]) == 1
    gap_lo, gap_hi = ticks["gaps"][0]
    assert gap_hi - gap_lo == pytest.approx(2 * 86400.0)

    # Weekly locator picks Mondays, monthly locator first-of-month.
    long_epochs = dates.column_epoch_seconds(
        Column(
            "W",
            ColumnType.DATE,
            np.array(
                ["2026-01-05", "2026-02-15", "2026-03-20"], dtype="datetime64[ns]"
            ),
        )
    )
    weekly = dates.axis_ticks(long_epochs, locator="weeks", max_ticks=8)
    assert weekly["locator"] == "weeks"
    assert 2 <= len(weekly["positions"]) <= 8
    monthly = dates.axis_ticks(long_epochs, locator="months", max_ticks=8)
    assert monthly["locator"] == "months"
    assert any("Feb" in label or "2026-02" in label for label in monthly["labels"])

    # Custom date format + locale.
    formatted = dates.axis_ticks(
        epochs, timezone="Asia/Kolkata", date_format="%d/%m/%Y", locator="days"
    )
    assert formatted["labels"][0] == "15/01/2026"

    empty = dates.axis_ticks([np.nan, np.nan])
    assert empty["positions"] == [] and empty["note"] == "No dates"


def test_date_range_selection_maps_wall_clock_to_epoch():
    project = Project("Dates")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    when = np.array(
        ["2026-01-15", "2026-01-16", "2026-01-18", "2026-01-19"],
        dtype="datetime64[ns]",
    )
    sheet.add_column("When", ColumnType.DATE, when)
    sheet.add_column("Y", ColumnType.Y, [1.0, 2.0, 3.0, 4.0])
    sel = dates.date_range_selection(
        project,
        "B/S",
        "When",
        "Y",
        "2026-01-15 00:00",
        "2026-01-18 12:00",
        "Asia/Kolkata",
    )
    assert sel.active and sel.count == 3
    assert sel.rows == [0, 1, 2]
    assert sel.x_min < sel.x_max


# ---------------------------------------------------------------------------
# Matrix / NetCDF
# ---------------------------------------------------------------------------


def test_inspect_and_import_netcdf_matrix_with_mask_and_metadata(tmp_path):
    nc = _make_nc(tmp_path / "rainfall_grid.nc")
    info = matrix.inspect_netcdf(nc)
    assert info["format"] == "netcdf"
    assert info["size_bytes"] == nc.stat().st_size
    names = [v["name"] for v in info["variables"]]
    assert names == ["rain"]
    rain_var = info["variables"][0]
    assert rain_var["units"] == "mm"
    assert rain_var["dims"] == ["lat", "lon"]
    assert info["suggested"]["variable"] == "rain"
    assert info["suggested"]["x"] == "lon"
    assert info["suggested"]["y"] == "lat"
    assert info["suggested"]["time_dim"] == ""
    assert info["suggested"]["fill_value"] == pytest.approx(-9999.0)
    assert info["masked_cells"] == 1
    assert "1 of 12" in info["notes"]
    assert info["attrs"]["title"] == "Rainfall fixture"

    mat = matrix.import_netcdf(nc)
    assert isinstance(mat, MatrixData)
    assert mat.rows == 3 and mat.cols == 4
    np.testing.assert_allclose(mat.x, [70.0, 71.0, 72.0, 73.0])
    np.testing.assert_allclose(mat.y, [10.0, 20.0, 30.0])
    assert mat.masked_count == 1
    assert np.isnan(mat.values[1, 2])
    assert mat.x_name == "lon" and mat.y_name == "lat"
    assert mat.value_name == "rain"
    assert mat.x_units == "degE" and mat.y_units == "degN"
    assert mat.value_units == "mm"
    assert mat.dims == ["lat", "lon"]
    assert mat.true_coords is True
    assert mat.source == str(nc)
    assert mat.metadata["long_name"] == "Rainfall"
    assert mat.metadata["global_attrs"]["title"] == "Rainfall fixture"
    long = matrix.matrix_to_long_table(mat)
    assert [c["name"] for c in long["columns"]] == ["lon", "lat", "rain"]
    assert len(long["columns"][0]["values"]) == 12
    assert math.isnan(long["columns"][2]["values"][6])


def test_netcdf_fallback_reader_without_xarray(monkeypatch, tmp_path):
    nc = _make_nc(tmp_path / "fallback.nc")
    monkeypatch.setattr(matrix, "_xarray_available", lambda: False)
    info = matrix.inspect_netcdf(nc)
    assert info["variables"][0]["name"] == "rain"
    assert info["masked_cells"] == 1
    mat = matrix.import_netcdf(nc)
    assert mat.rows == 3 and mat.cols == 4
    assert mat.masked_count == 1


def test_matrix_memory_limits_and_long_table_workbook(tmp_path, monkeypatch):
    nc = _make_nc(tmp_path / "limits.nc")
    monkeypatch.setattr(matrix, "MAX_MATRIX_CELLS", 10)
    with pytest.raises(ValueError, match="memory limit"):
        matrix.import_netcdf(nc)
    monkeypatch.setattr(matrix, "MAX_MATRIX_CELLS", matrix.MAX_MATRIX_CELLS)
    monkeypatch.setattr(matrix, "MAX_NETCDF_BYTES", 10)
    with pytest.raises(ValueError, match="byte"):
        matrix.inspect_netcdf(nc)
    monkeypatch.undo()

    long_book = matrix.load_netcdf_workbook(nc, {"as_matrix": False})
    assert long_book.sheets[0].kind == "table"
    assert long_book.sheets[0].column_names == ["lon", "lat", "rain"]
    assert long_book.sheets[0].num_rows == 12
    assert math.isnan(long_book.sheets[0].column("rain").float_data()[6])

    mat_book = matrix.load_netcdf_workbook(nc, {"as_matrix": True})
    assert mat_book.sheets[0].kind == "matrix"
    assert mat_book.sheets[0].matrix.masked_count == 1

    assert ".nc" in importer.supported_extensions()
    imported = importer.import_file(nc, as_matrix=False)
    assert imported.sheets[0].column_names == ["lon", "lat", "rain"]
    imported_matrix = importer.import_file(nc)
    assert imported_matrix.sheets[0].kind == "matrix"


def test_matrix_metadata_roundtrip_project_v4(tmp_path):
    nc = _make_nc(tmp_path / "roundtrip.nc")
    mat = matrix.import_netcdf(nc)
    mat.metadata["custom"] = "kept"
    project = Project("Matrix")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("rain"))
    sheet.kind = "matrix"
    sheet.matrix = mat
    graph = Graph("Heat")
    graph.first_layer.plots.append(
        PlotSpec("B/rain", "", "", style=PlotStyle.HEATMAP, cmap="plasma")
    )
    project.add_graph(graph)
    path = project.save(tmp_path / "matrix.rsproj")
    with zipfile.ZipFile(path) as zf:
        entries = zf.namelist()
        manifest = json.loads(zf.read("project.json"))
    assert manifest["version"] == 4
    assert any("matrix" in name and name.endswith(".npy") for name in entries)

    reopened = Project.open(path)
    restored = reopened.sheet("B/rain")
    assert restored.kind == "matrix"
    assert restored.matrix is not None
    np.testing.assert_allclose(restored.matrix.x, mat.x)
    np.testing.assert_allclose(restored.matrix.y, mat.y)
    np.testing.assert_allclose(restored.matrix.values, mat.values, equal_nan=True)
    assert np.array_equal(restored.matrix.mask, mat.mask)
    assert restored.matrix.metadata["custom"] == "kept"
    assert restored.matrix.masked_count == 1
    resolved = resolve_plot(reopened, reopened.graph("Heat").first_layer.plots[0])
    assert resolved is not None and resolved.grid is not None
    assert resolved.grid.z.shape == (3, 4)
    assert resolved.grid.masked_count == 1
    assert resolved.grid.true_coords is True
    assert resolved.grid.x_label == "lon (degE)"
    assert resolved.grid.z_label == "rain (mm)"
    assert any("Rainfall" in row for row in resolved.grid.metadata_rows)
    assert resolved.matrix_meta is not None
    assert resolved.matrix_meta["rows"] == 3
    assert resolved.matrix_meta["metadata"]["custom"] == "kept"


# ---------------------------------------------------------------------------
# Grouped statistics
# ---------------------------------------------------------------------------


def test_welch_holm_matches_scipy_and_holm_stepdown():
    samples = {
        "control": [1.0, 2.0, 3.0, 4.0, 5.0],
        "treated": [2.0, 3.0, 4.0, 5.0, 6.0],
        "high": [10.0, 11.0, 12.0, 13.0, 14.0],
    }
    results = grouped.welch_ttest_holm(samples)
    assert len(results) == 3
    raw_p = []
    for item in results:
        a = np.asarray(samples[item["a"]], float)
        b = np.asarray(samples[item["b"]], float)
        stat, p = stats.ttest_ind(a, b, equal_var=False)
        assert item["statistic"] == pytest.approx(float(stat))
        assert item["p_value"] == pytest.approx(float(p))
        raw_p.append(float(p))
    m = len(raw_p)
    ordered = sorted(results, key=lambda item: item["p_value"])
    previous = 0.0
    for rank, item in enumerate(ordered):
        expected = max(previous, min(1.0, item["p_value"] * (m - rank)))
        assert item["p_adjusted"] == pytest.approx(expected)
        previous = expected
        assert item["p_adjusted"] >= item["p_value"] - 1e-12
        assert item["label"].startswith(("p = ", "p < ", "ns"))
    # The big difference is significant, the overlapping pair is not.
    assert any(item["label"].startswith("p <") for item in results)
    assert any(item["label"] == "ns" for item in results)


def test_grouped_box_data_statistics_outliers_and_missing_groups():
    values = [1.0, 2.0, 3.0, 4.0, 100.0]
    payload = grouped.grouped_box_data(
        ["a"] * 5, values, palette="colorblind-8", test="none"
    )
    assert payload["categories"] == ["a"]
    assert len(payload["series"]) == 1
    group = payload["series"][0]["groups"][0]
    assert group["n"] == 5
    assert group["mean"] == pytest.approx(22.0)
    assert group["median"] == pytest.approx(3.0)
    assert group["q1"] == pytest.approx(2.0)
    assert group["q3"] == pytest.approx(4.0)
    assert group["whisker_low"] == pytest.approx(1.0)
    assert group["whisker_high"] == pytest.approx(4.0)
    assert group["outliers"] == [100.0]
    assert len(group["points"]) == 5
    assert group["points"][0][1] == pytest.approx(1.0)
    assert group["color"].startswith("#")

    grouped_payload = grouped.grouped_box_data(
        ["c", "c", "t", "t", "c", "t"],
        [1.0, 2.0, 10.0, 11.0, 3.0, 12.0],
        ["g1", "g2", "g1", "g2", "g1", "g2"],
        test="welch_holm",
    )
    assert grouped_payload["categories"] == ["c", "t"]
    assert [s["name"] for s in grouped_payload["series"]] == ["g1", "g2"]
    assert grouped_payload["brackets"]
    assert grouped_payload["brackets"][0]["y"] > 12.0
    assert grouped_payload["brackets"][0]["label"].startswith("p <")

    missing = grouped.grouped_box_data(
        ["a", "a", "b", "b"],
        [1.0, 2.0, 3.0, 4.0],
        ["g1", None, "g1", ""],
        missing_groups="omit_report",
    )
    assert missing["missing_omitted"] == 2
    assert missing["categories"] == ["a", "b"]
    assert [g["n"] for g in missing["series"][0]["groups"]] == [1, 1]

    table = grouped.grouped_statistics(["a", "a", "b"], [1.0, 2.0, 3.0])
    assert {row["category"] for row in table} == {"a", "b"}
    assert all("median" in row and "n" in row for row in table)


def test_grouped_plot_resolution_and_export(tmp_path):
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    rng = np.random.default_rng(3)
    cats = ["ctrl"] * 12 + ["low"] * 12 + ["high"] * 12
    vals = np.r_[
        rng.normal(0.0, 0.5, 12),
        rng.normal(1.5, 0.5, 12),
        rng.normal(3.0, 0.5, 12),
    ]
    api.add_column("B/S", "Cat", "Group", data=cats)
    api.add_column("B/S", "Val", "Y", data=vals)
    graph = api.add_graph("G")
    assert graph.name == "G"
    spec = api.add_stat_plot(
        "G",
        "B/S",
        "Cat",
        "Val",
        style="box",
        show_stats_table=True,
    )
    assert spec.style is PlotStyle.BOX
    resolved = resolve_plot(api.project, spec)
    assert resolved is not None and resolved.grouped is not None
    assert resolved.grouped["categories"] == ["ctrl", "low", "high"]
    assert resolved.grouped["series"][0]["groups"][0]["n"] == 12

    graph = api.graph("G")
    for style in (PlotStyle.BOX, PlotStyle.VIOLIN):
        spec.style = style
        out = export_graph(
            graph,
            api.project,
            tmp_path / f"grouped_{style.value}.svg",
            width_mm=140,
            height_mm=90,
            white_background=True,
        )
        assert out.stat().st_size > 1000
        svg = out.read_text(encoding="utf-8")
        assert "ctrl" in svg and "high" in svg
        assert "n=12" in svg
        assert "Group" in svg  # stats table annotation
        assert "p =" in svg or "p &lt;" in svg or "p <" in svg
    # PNG/PDF also render.
    png = export_graph(
        graph,
        api.project,
        tmp_path / "grouped.png",
        width_mm=100,
        height_mm=70,
        dpi=60,
    )
    assert png.stat().st_size > 500


# ---------------------------------------------------------------------------
# Surface fitting
# ---------------------------------------------------------------------------


def test_surface_fit_recovers_gaussian_plus_plane_with_uncertainties():
    rng = np.random.default_rng(7)
    gx, gy = np.meshgrid(np.linspace(-3, 3, 14), np.linspace(-3, 3, 14))
    x = gx.ravel()
    y = gy.ravel()
    z = (
        4.5 * np.exp(-((x - 0.4) ** 2 + (y + 0.2) ** 2) / (2 * 0.75**2))
        + 0.15 * x
        - 0.08 * y
        + 1.2
        + rng.normal(0.0, 0.02, x.size)
    )
    result = surface.fit_surface(
        x, y, z, model="Gaussian + plane", grid_n=17, confidence=0.95
    )
    assert result.kind == "surface_fit"
    assert result.summary["N"] == float(x.size)
    assert result.summary["R²"] > 0.99
    assert result.summary["RMSE"] < 0.1
    assert result.summary["CI95"] > 0
    params = {p.name: p for p in result.parameters}
    assert params["amplitude"].value == pytest.approx(4.5, abs=0.2)
    assert params["x0"].value == pytest.approx(0.4, abs=0.1)
    assert params["y0"].value == pytest.approx(-0.2, abs=0.1)
    assert params["sigma"].value == pytest.approx(0.75, abs=0.15)
    assert params["plane_a"].value == pytest.approx(0.15, abs=0.05)
    assert params["plane_b"].value == pytest.approx(-0.08, abs=0.05)
    assert params["plane_c"].value == pytest.approx(1.2, abs=0.1)
    assert all(p.error is not None and p.error > 0 for p in result.parameters)
    assert all(p.ci95 is not None and p.ci95 > 0 for p in result.parameters)

    fit = result.surfaces["fit"]
    assert fit["x"].shape == (17,)
    assert fit["y"].shape == (17,)
    assert fit["z_fit"].shape == (17, 17)
    assert fit["z_ci"].shape == (17, 17)
    assert fit["residuals"].shape == (x.size,)
    assert len(fit["residual_signs"]) == x.size
    assert fit["n"] == x.size
    assert np.nanmax(fit["z_ci"]) > 0

    data = surface.surface_fit_data(x, y, z, grid_n=11)
    assert data["z_fit"].shape == (11, 11)
    assert data["summary"]["R²"] > 0.99
    assert {
        "model",
        "x",
        "y",
        "z_fit",
        "z_ci",
        "residuals",
        "residual_signs",
        "r2",
        "rmse",
        "ci",
        "n",
    } <= set(data)
    assert data["n"] == x.size
    assert data["r2"] > 0.99
    with pytest.raises(ValueError):
        surface.fit_surface(x, y, z, model="nope")
    too_few = surface.fit_surface([0, 1, 2], [0, 1, 2], [1, 2, 3])
    assert too_few.surfaces == {} and too_few.notes


def test_surface_fit_plotting_resolution_and_3d_export(tmp_path, monkeypatch):
    rng = np.random.default_rng(11)
    gx, gy = np.meshgrid(np.linspace(-2, 2, 9), np.linspace(-2, 2, 9))
    x = gx.ravel()
    y = gy.ravel()
    z = (
        3.0 * np.exp(-((x - 0.2) ** 2 + (y - 0.1) ** 2) / (2 * 0.6**2))
        + 0.1 * x
        + 0.5
        + rng.normal(0.0, 0.01, x.size)
    )
    project = Project("Surface")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, y)
    sheet.add_column("Z", ColumnType.Z, z)
    graph = project.add_graph(Graph("Fit3D"))
    spec = PlotSpec(
        "B/S",
        "X",
        "Y",
        z="Z",
        style=PlotStyle.SURFACE3D,
        fit_surface=True,
        fit_model="Gaussian + plane",
        show_ci=True,
        residual_colors=True,
        surface_opacity=0.8,
    )
    graph.first_layer.plots.append(spec)
    graph.layout["view3d"] = {"azimuth": 35.0, "elevation": 28.0}
    resolved = resolve_plot(project, spec)
    assert resolved is not None and resolved.fit_surface is not None
    assert resolved.fit_surface["z_fit"].shape == (21, 21)
    assert resolved.fit_surface["summary"]["R²"] > 0.99

    original_set_proj = None
    with pytest.MonkeyPatch.context() as patch:
        called = []
        try:
            from mpl_toolkits.mplot3d.axes3d import Axes3D

            original_set_proj = Axes3D.set_proj_type

            def _spy(self, proj_type="persp", focal_length=None):
                called.append(proj_type)
                if focal_length is None:
                    return original_set_proj(self, proj_type)
                return original_set_proj(self, proj_type, focal_length)

            patch.setattr(Axes3D, "set_proj_type", _spy)
        except Exception:
            original_set_proj = None
        out = export_graph(
            graph,
            project,
            tmp_path / "surface_fit.svg",
            width_mm=110,
            height_mm=85,
            white_background=True,
        )
        assert original_set_proj is None or "ortho" in called
    assert out.stat().st_size > 1000
    svg = out.read_text(encoding="utf-8").lower()
    assert "#2a9d8f" in svg and "#d1495b" in svg
    assert "rmse" in svg or "r²" in svg or "r" in svg


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


def test_selection_rows_stable_ids_and_exact_analysis():
    project = Project("Sel")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    x = np.linspace(0.0, 10.0, 240)
    y = 2.5 * x - 1.0
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, y)
    sheet.ensure_row_ids()

    sel = selection.select_rows(
        sheet,
        42,
        118,
        source="B/S",
        x_column="X",
        y_column="Y",
        graph="G",
    )
    assert sel.active
    assert sel.row_start == 42 and sel.row_end == 118
    assert sel.count == 77 and sel.total == 240
    assert sel.rows[0] == 41 and sel.rows[-1] == 117
    assert sel.row_ids[0] == 42 and sel.row_ids[-1] == 118
    assert sel.x_min == pytest.approx(x[41])
    assert sel.x_max == pytest.approx(x[117])
    assert sel.to_dict()["count"] == 77

    # Insert two rows before row 42: stable IDs and row indices stay linked.
    sheet.insert_rows(5, 2)
    assert sheet.row_id(0) == 1
    assert sheet.row_id(43) == 42
    sheet.delete_rows(0, 1)
    sheet.ensure_row_ids()
    ids = selection._row_ids(sheet, sel.rows)
    assert len(ids) == len(sel.rows)

    x_range = selection.select_x_range(project, "B/S", "X", "Y", 2.0, 4.0)
    assert x_range.active
    expected_indices = np.nonzero((x >= 2.0) & (x <= 4.0))[0]
    assert x_range.count == len(expected_indices)
    arrays = selection.selection_arrays(project, x_range)
    assert arrays["x"].size == x_range.count
    np.testing.assert_allclose(arrays["y"], 2.5 * arrays["x"] - 1.0)

    fit = selection.selection_analysis(project, x_range, kind="fit")
    assert fit.parameters[0].value == pytest.approx(2.5, rel=1e-9)
    assert fit.parameters[1].value == pytest.approx(-1.0, rel=1e-9)
    assert fit.summary["Selected rows"] == float(x_range.count)

    slope = selection.selection_analysis(project, x_range, kind="slope")
    assert slope.kind == "slope"
    assert slope.summary["Slope"] == pytest.approx(2.5, rel=1e-9)
    assert slope.summary["N points"] == float(x_range.count)

    stats_result = selection.selection_analysis(project, x_range, kind="stats")
    expected = descriptive.summarize(arrays["y"])
    assert stats_result.summary["Mean"] == pytest.approx(expected.summary["Mean"])
    assert stats_result.summary["N"] == float(x_range.count)
    assert stats_result.summary["X Mean"] == pytest.approx(float(np.mean(arrays["x"])))

    cols = selection.result_columns(fit)
    assert set(cols) == {"Fit_X", "Fit_Y"}
    assert cols["Fit_X"].size == x_range.count


def test_selection_apply_is_one_undoable_macro():
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    x = np.linspace(0.0, 10.0, 101)
    api.add_column("B/S", "X", "X", data=x)
    api.add_column("B/S", "Y", "Y", data=3.0 * x + 1.0)
    api.add_graph("G", source="B/S", x="X", y="Y")
    sel = api.select_range("G", x_min=2.0, x_max=6.0)
    assert sel.count > 10
    fit = api.selection_fit()
    assert fit.parameters[0].value == pytest.approx(3.0, rel=1e-9)
    before_columns = api.sheet("B/S").column_names
    before_annotations = len(api.graph("G").annotations)
    undo_before = _stack.can_undo
    assert undo_before
    result = api.apply_selection_result(fit, mode="both")
    assert set(result["columns"]) == {"Fit_X", "Fit_Y"}
    assert api.sheet("B/S").num_columns == len(before_columns) + 2
    assert len(api.graph("G").annotations) == before_annotations + 1
    api.undo(1)
    assert api.sheet("B/S").column_names == before_columns
    assert len(api.graph("G").annotations) == before_annotations
    api.redo(1)
    assert api.sheet("B/S").num_columns == len(before_columns) + 2
    assert len(api.graph("G").annotations) == before_annotations + 1
    cleared = api.clear_selection()
    assert cleared["active"] is False
    with pytest.raises(ValueError):
        api.selection_result("fit")
    # selection_result applies fit/slope by default and copy returns rows.
    api.select_range("G", x_min=2.0, x_max=4.0)
    copied = api.selection_result("copy")
    assert copied["kind"] == "copy" and len(copied["x"]) == len(copied["y"])
    applied_fit = api.selection_result("fit")
    assert applied_fit.applied is True
    assert applied_fit.applied_columns
    assert applied_fit.to_dict()["summary"]["Slope"] == pytest.approx(3.0, rel=1e-9)


# ---------------------------------------------------------------------------
# Recipes v2
# ---------------------------------------------------------------------------


def _recipe_project() -> Project:
    project = Project("Recipes")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    x = np.linspace(0.0, 10.0, 101)
    y = 2.0 * x + 1.0
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, y)
    sheet.add_column("Z", ColumnType.Z, y)
    second = project.workbook("B").add_sheet(Worksheet("S2"))
    second.add_column("X", ColumnType.X, x)
    second.add_column("Y", ColumnType.Y, 4.0 * x - 2.0)
    return project


def test_recipe_document_v2_roundtrip_legacy_and_library(tmp_path):
    legacy = recipes.Recipe("fit", {"model": "Gaussian"}, label="g")
    doc = recipes.RecipeDocument.from_dict(legacy.to_dict())
    assert doc.name == "g" and len(doc.steps) == 1
    assert doc.steps[0].tool == "fit"
    payload = doc.to_dict()
    assert payload["format"] == recipes.RECIPE_FORMAT
    assert payload["version"] == 2
    restored = recipes.RecipeDocument.from_dict(payload)
    assert restored.to_dict() == payload

    path = recipes.save_recipe_document(restored, tmp_path / "r.json")
    loaded = recipes.load_recipe_document(path)
    assert loaded.name == "g"
    assert loaded.steps[0].params["model"] == "Gaussian"
    with pytest.raises(ValueError):
        recipes.RecipeDocument.from_dict(
            {"format": recipes.RECIPE_FORMAT, "version": 99, "steps": []}
        )

    library = recipes.builtin_recipes()
    assert len(library) == 8
    templates = [item for item in library if item.get("template")]
    cards = [item for item in library if not item.get("template")]
    assert len(cards) == 6 and len(templates) == 2
    for item in library:
        assert item["builtin"] is True
        assert item["steps"]
        RecipeDocument = recipes.RecipeDocument.from_dict(item)
        assert RecipeDocument.name


def test_recipe_validation_run_progress_provenance_and_error():
    project = _recipe_project()
    doc = recipes.RecipeDocument(
        name="Multi",
        source="B/S",
        x="X",
        y="Y",
        range={"row_start": 1, "row_end": 101},
        steps=[
            recipes.RecipeStep("linear", label="Linear fit", id="linear"),
            recipes.RecipeStep("descriptive", label="Summary", id="describe"),
        ],
    )
    validation = recipes.validate_recipe(project, doc)
    assert validation["valid"] is True
    assert all(
        {"label", "ok", "detail"} <= set(check) for check in validation["checks"]
    )
    assert validation["errors"] == []

    progress_calls: list[tuple[float, str, str]] = []
    run = recipes.run_recipe_document(
        project,
        doc,
        progress=lambda f, m, s: progress_calls.append((f, m, s)),
    )
    assert run["ok"] and run["status"] == "done"
    assert set(run["results"]) == {"linear", "describe"}
    assert run["results"]["linear"].parameters[0].value == pytest.approx(2.0)
    assert any(entry["label"].startswith("Linear fit") for entry in run["outputs"])
    assert len(run["provenance"]) >= 3
    assert run["provenance"][0]["kind"] == "recipe"
    assert all(0.0 <= fraction <= 1.0 for fraction, _message, _stage in progress_calls)
    assert progress_calls[-1][0] == pytest.approx(1.0)
    assert project.provenance[-1]["kind"] == "recipe_step"
    assert run["elapsed_ms"] >= 0
    assert recipes.recipe_reproduce_command(doc, "demo.rsproj").startswith(
        "graphmatrix pipeline run recipes/multi.json --project demo.rsproj"
    )

    bad_tool = recipes.RecipeDocument(
        name="Bad",
        source="B/S",
        x="X",
        y="Y",
        steps=[recipes.RecipeStep("bogus")],
    )
    invalid = recipes.validate_recipe(project, bad_tool)
    assert invalid["valid"] is False
    assert any("unknown tool" in err for err in invalid["errors"])
    missing_source = recipes.RecipeDocument(
        name="Missing",
        source="Nope/Nope",
        x="X",
        y="Y",
        steps=[recipes.RecipeStep("linear")],
    )
    assert recipes.validate_recipe(project, missing_source)["valid"] is False
    # Empty source/X/Y resolve to the project's first sheet/data columns so
    # built-in cards validate on any data-bearing project.
    for builtin in recipes.builtin_recipes():
        assert recipes.validate_recipe(project, builtin)["valid"] is True
    names = {item["name"] for item in recipes.builtin_recipes()}
    assert {
        "Damped response fit",
        "Baseline + export",
        "Batch descriptive stats",
        "Calibration linear fit",
        "Fit + report bundle",
        "Import → plot → fit",
    } <= names
    damped = next(
        item
        for item in recipes.builtin_recipes()
        if item["name"] == "Damped response fit"
    )
    assert damped["summary"] == "4 steps · fit + stats + export"
    bad_range = recipes.RecipeDocument(
        name="Range",
        source="B/S",
        x="X",
        y="Y",
        range={"row_start": 10, "row_end": 5},
        steps=[recipes.RecipeStep("linear")],
    )
    assert recipes.validate_recipe(project, bad_range)["valid"] is False

    failing = recipes.RecipeDocument(
        name="Fail",
        source="B/S",
        x="X",
        y="Y",
        steps=[recipes.RecipeStep("signal", {"operation": "Nope"})],
    )
    failed_run = recipes.run_recipe_document(project, failing)
    assert failed_run["ok"] is False and failed_run["status"] == "error"
    assert failed_run["steps"][0]["state"] == "error"
    assert failed_run["steps"][0]["error"]

    # peaks step supports smoothing/baseline/max_peaks options.
    peak_x = np.linspace(-5, 5, 401)
    peak_y = np.exp(-((peak_x + 1.5) ** 2) / 0.4) + np.exp(-((peak_x - 1.5) ** 2) / 0.4)
    peak_sheet = project.workbook("B").add_sheet(Worksheet("Peaks"))
    peak_sheet.add_column("X", ColumnType.X, peak_x)
    peak_sheet.add_column("Y", ColumnType.Y, peak_y)
    peaks_doc = recipes.RecipeDocument(
        name="Peaks",
        source="B/Peaks",
        x="X",
        y="Y",
        steps=[
            recipes.RecipeStep(
                "peaks",
                {"prominence": 0.1, "smoothing": 5, "max_peaks": 1},
            )
        ],
    )
    peaks_run = recipes.run_recipe_document(project, peaks_doc)
    assert peaks_run["ok"]
    assert peaks_run["results"]["peaks"].summary["Peaks"] == 1.0


def test_recipe_cancel_and_batch_and_surface_step():
    project = _recipe_project()
    doc = recipes.RecipeDocument(
        name="Cancel",
        source="B/S",
        x="X",
        y="Y",
        steps=[
            recipes.RecipeStep("linear", id="linear"),
            recipes.RecipeStep("descriptive", id="describe"),
        ],
    )
    flag = {"cancel": False}

    def progress(fraction: float, message: str, stage: str) -> None:
        if stage == "step" and message.startswith("Completed Linear"):
            flag["cancel"] = True

    cancelled = recipes.run_recipe_document(
        project, doc, progress=progress, cancel=lambda: flag["cancel"]
    )
    assert cancelled["cancelled"] is True
    assert cancelled["status"] == "cancelled"
    assert cancelled["steps"][0]["state"] == "done"
    assert cancelled["steps"][1]["state"] == "cancelled"
    assert "linear" in cancelled["results"] and "describe" not in cancelled["results"]

    batch_progress: list[float] = []
    batch = recipes.run_recipe_batch(
        project,
        doc,
        progress=lambda f, m, s: batch_progress.append(f),
    )
    assert batch["ok"] and batch["status"] == "done"
    assert len(batch["items"]) == 2
    assert all(item["ok"] for item in batch["items"])
    assert [entry["status"] for entry in batch["batch"]] == ["done", "done"]
    assert batch_progress and max(batch_progress) == pytest.approx(1.0)
    assert batch["items"][0]["results"]["linear"].parameters[0].value == pytest.approx(
        2.0
    )
    assert batch["items"][1]["results"]["linear"].parameters[0].value == pytest.approx(
        4.0
    )

    gx, gy = np.meshgrid(np.linspace(-2, 2, 8), np.linspace(-2, 2, 8))
    sheet = project.workbook("B").add_sheet(Worksheet("Surf"))
    xx, yy = gx.ravel(), gy.ravel()
    sheet.add_column("X", ColumnType.X, xx)
    sheet.add_column("Y", ColumnType.Y, yy)
    sheet.add_column("Z", ColumnType.Z, 2 * np.exp(-(xx**2 + yy**2)) + 0.3)
    surface_doc = recipes.RecipeDocument(
        name="Surface",
        source="B/Surf",
        x="X",
        y="Y",
        z="Z",
        steps=[recipes.RecipeStep("surface_fit", {"grid_n": 9})],
    )
    surface_run = recipes.run_recipe_document(project, surface_doc)
    assert surface_run["ok"]
    assert surface_run["results"]["surface_fit"].surfaces["fit"]["z_fit"].shape == (
        9,
        9,
    )


# ---------------------------------------------------------------------------
# Plotting + export parity for dates / matrix / composition / 3D
# ---------------------------------------------------------------------------


def test_date_axis_plotting_layer_merge_and_export_policies(tmp_path):
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    when = np.array(
        ["2026-01-15", "2026-01-18", "2026-01-19", "2026-01-20"],
        dtype="datetime64[ns]",
    )
    api.add_column("B/S", "When", "Date", data=when)
    api.add_column("B/S", "Y", "Y", data=[1.0, 2.0, 3.0, 4.0])
    api.set_date_column("B/S", "When", timezone="Asia/Kolkata", date_locale="en-GB")
    graph = api.add_graph("G", source="B/S", x="When", y="Y", style="line")
    api.set_date_axis(
        "G",
        timezone="Asia/Kolkata",
        date_locale="en-GB",
        tick_locator="days",
        missing_date_policy="skip_report",
    )
    spec = graph.first_layer.plots[0]
    resolved = resolve_plot(api.project, spec)
    assert resolved is not None and resolved.date_axis is not None
    assert resolved.date_axis["active"] is True
    assert resolved.date_axis["missing_dates"] == ["2026-01-16..2026-01-17"]
    assert np.all(np.isfinite(resolved.x[:2]))

    layer_axis = resolve_layer_date_axis(api.project, graph.first_layer)
    assert layer_axis is not None
    assert layer_axis["timezone_label"] == "UTC+05:30"
    assert layer_axis["missing_count"] == 2
    assert layer_axis["tick_labels"][0] == "15 Jan"

    for policy in ("skip_report", "gap", "zero"):
        graph.first_layer.missing_date_policy = policy
        out = export_graph(
            graph,
            api.project,
            tmp_path / f"date_{policy}.svg",
            width_mm=120,
            height_mm=80,
            white_background=True,
        )
        assert out.stat().st_size > 1000
        svg = out.read_text(encoding="utf-8")
        assert "UTC+05:30" in svg
        assert "missing" in svg

    # Policy helper: skip leaves data; gap inserts NaN; zero inserts 0.
    base = resolve_plot(api.project, spec)
    gap_lo = float(base.x[0]) + 1.0
    gap_hi = float(base.x[1]) - 1.0
    info = {
        "missing_policy": "skip_report",
        "gaps": [[gap_lo, gap_hi]],
    }
    kept = _apply_date_policy(base, info, spec)
    assert kept.x.size == base.x.size
    info["missing_policy"] = "gap"
    broken = _apply_date_policy(base, info, spec)
    assert broken.x.size == base.x.size + 1
    assert np.isnan(broken.y).sum() == 1
    info["missing_policy"] = "zero"
    zeroed = _apply_date_policy(base, info, spec)
    assert zeroed.x.size >= base.x.size + 1
    assert 0.0 in zeroed.y.tolist()


def test_matrix_exports_heatmap_contour_and_3d(tmp_path):
    nc = _make_nc(tmp_path / "grid.nc")
    mat = matrix.import_netcdf(nc)
    project = Project("MatrixExport")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("grid"))
    sheet.kind = "matrix"
    sheet.matrix = mat
    for style in (PlotStyle.HEATMAP, PlotStyle.CONTOUR, PlotStyle.SURFACE3D):
        graph = Graph(f"G_{style.name}")
        graph.first_layer.plots.append(
            PlotSpec(
                "B/grid",
                "",
                "",
                style=style,
                cmap="viridis",
                show_colorbar=True,
                equal_aspect=True,
                mask_hatch=True,
            )
        )
        graph.layout["view3d"] = {"azimuth": 35.0, "elevation": 28.0}
        project.add_graph(graph)
        out = export_graph(
            graph,
            project,
            tmp_path / f"{style.name.lower()}.svg",
            width_mm=110,
            height_mm=85,
            white_background=True,
        )
        assert out.stat().st_size > 1000
        svg = out.read_text(encoding="utf-8")
        assert "lon" in svg and "lat" in svg and "rain" in svg
        assert "mm" in svg


def test_composition_insets_panel_letters_export(tmp_path):
    project, graph = _simple_project()
    graph.composition = {
        "template": "l-inset",
        "width_mm": 180.0,
        "height_mm": 120.0,
        "dpi": 200,
        "snap_mm": 1.0,
        "show_guides": True,
        "clip_inset": True,
    }
    graph.show_panel_labels = True
    graph.insets.append(
        Inset(
            id="inset-1",
            name="Inset",
            title="Zoom · linked range",
            source_graph="G",
            linked_panel=0,
            x_mm=90.0,
            y_mm=20.0,
            w_mm=70.0,
            h_mm=45.0,
            x_min=2.0,
            x_max=6.0,
            share_x=True,
            show_axes=True,
            show_legend=False,
            clip=True,
        )
    )
    out = export_graph(
        graph,
        project,
        tmp_path / "composed.svg",
        white_background=True,
    )
    assert out.stat().st_size > 1000
    svg = out.read_text(encoding="utf-8")
    assert "Zoom" in svg
    assert "linked to Panel A" in svg
    assert ">A<" in svg or "A" in svg
    # Composition dimensions drive the page size when explicit mm omitted.
    from PIL import Image

    png = export_graph(
        graph,
        project,
        tmp_path / "composed.png",
        dpi=60,
        white_background=True,
    )
    with Image.open(png) as image:
        width, height = image.size
    assert width / height == pytest.approx(180.0 / 120.0, rel=0.05)


# ---------------------------------------------------------------------------
# API v0.2.0 methods + formula/date undo roundtrip
# ---------------------------------------------------------------------------


def test_api_formulas_auto_recalc_missing_policy_cycle_and_undo():
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    api.add_column("B/S", "A", "X", data=[1.0, 2.0, 3.0, 4.0])
    api.add_column("B/S", "B", "Y", data=[0.0, 0.0, 0.0, 0.0])
    api.add_column("B/S", "E", "Y", data=[0.0, 0.0, 0.0, 0.0])

    result = api.set_column_formula("B/S", "B", "A*2")
    assert result["state"] == "valid"
    sheet = api.sheet("B/S")
    np.testing.assert_allclose(sheet.column("B").float_data(), [2.0, 4.0, 6.0, 8.0])
    # Relative A1-style reference broadcasts from anchor row.
    api.set_column_formula("B/S", "E", "A1 + B", anchor_row=1)
    np.testing.assert_allclose(sheet.column("E").float_data(), [3.0, 6.0, 9.0, 12.0])

    # Editing a dependency recalculates dependents automatically.
    api.set_cell("B/S", 0, 0, 10.0)
    np.testing.assert_allclose(sheet.column("B").float_data(), [20.0, 4.0, 6.0, 8.0])
    np.testing.assert_allclose(sheet.column("E").float_data(), [30.0, 6.0, 9.0, 12.0])

    # Undo the edit + formula assignment, then redo both.
    api.undo(2)
    assert sheet.column("E").formula == ""
    assert sheet.column("A").float_data()[0] == pytest.approx(1.0)
    api.redo(2)
    assert sheet.column("E").formula == "=A1 + B"
    np.testing.assert_allclose(sheet.column("B").float_data(), [20.0, 4.0, 6.0, 8.0])
    np.testing.assert_allclose(sheet.column("E").float_data(), [30.0, 6.0, 9.0, 12.0])

    # Dependency graph and cycle detection preserve last valid values.
    deps = sheet.dependency_graph()
    assert deps["B"] == ["A"]
    assert deps["E"] == ["A", "B"]
    old_b = sheet.column("B").float_data().copy()
    cycle = api.set_column_formula("B/S", "B", "E + 1")
    assert cycle["state"] == "cycle"
    assert cycle["cycle"] == ["B", "E", "B"]
    np.testing.assert_allclose(sheet.column("B").float_data(), old_b)
    assert "Cycle" in sheet.formula_errors["B"] or "Cycle" in cycle["error"]
    reverted = api.revert_formula("B/S", "B")
    assert reverted["reverted"] is True and reverted["state"] == "valid"
    assert sheet.column("B").formula == "=A*2"

    # Missing-data policy.
    api.add_worksheet("B", "Missing")
    api.add_column("B/Missing", "A", "X", data=[1.0, np.nan, 3.0])
    api.add_column("B/Missing", "B", "Y", data=[0.0, 0.0, 0.0])
    api.set_column_formula("B/Missing", "B", "A*2")
    np.testing.assert_allclose(
        api.sheet("B/Missing").column("B").float_data(),
        [2.0, np.nan, 6.0],
        equal_nan=True,
    )
    api.set_formula_options("B/Missing", "B", missing_policy="zero")
    np.testing.assert_allclose(
        api.sheet("B/Missing").column("B").float_data(), [2.0, 0.0, 6.0]
    )
    options = api.set_formula_options("B/Missing", "B", auto_recalculate=False)
    assert options["auto_recalculate"] is False
    api.set_column_data("B/Missing", "A", [2.0, 2.0, 2.0])
    # Auto recalculation is off for B, so data stays until explicitly recalculated.
    assert api.sheet("B/Missing").column("B").float_data()[0] == pytest.approx(2.0)
    api.set_formula_options("B/Missing", "B", auto_recalculate=True)
    recalc = api.recalculate_formulas("B/Missing")
    assert isinstance(recalc["changed"], list)
    assert api.sheet("B/Missing").column("B").float_data()[0] == pytest.approx(4.0)


def test_api_dates_composition_insets_netcdf_and_capabilities(tmp_path):
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    when = np.array(["2026-01-15", "2026-01-16"], dtype="datetime64[ns]")
    api.add_column("B/S", "When", "Date", data=when)
    api.add_column("B/S", "Y", "Y", data=[1.0, 2.0])
    col = api.set_date_column(
        "B/S", "When", timezone="Asia/Kolkata", date_locale="en-GB"
    )
    assert col.col_type is ColumnType.DATE and col.timezone == "Asia/Kolkata"
    api.add_graph("G", source="B/S", x="When", y="Y", style="line")
    axis = api.set_date_axis(
        "G", timezone="Asia/Kolkata", date_locale="en-GB", tick_locator="days"
    )
    assert axis["timezone_label"] == "UTC+05:30"
    with pytest.raises(ValueError):
        api.set_date_axis("G", tick_locator="hours")
    with pytest.raises(ValueError):
        api.set_date_axis("G", missing_date_policy="bogus")

    inset = api.add_inset(
        "G",
        id="i1",
        name="Zoom",
        source_graph="G",
        linked_panel=0,
        x_mm=60.0,
        y_mm=10.0,
        w_mm=40.0,
        h_mm=25.0,
        share_x=True,
    )
    assert isinstance(inset, Inset) and inset.id == "i1"
    api.update_inset("G", "i1", title="Updated inset", w_mm=45.0)
    assert api.graph("G").insets[0].title == "Updated inset"
    assert api.graph("G").insets[0].w_mm == pytest.approx(45.0)
    api.undo(1)
    assert api.graph("G").insets[0].title == ""
    api.redo(1)
    graph2 = api.compose_figures("Comp", ["G"], template="2x2")
    assert graph2.composition["template"] == "2x2"
    assert graph2.composition["width_mm"] == pytest.approx(180.0)
    assert graph2.show_panel_labels is True
    composition = api.set_composition("Comp", width_mm=100.0, height_mm=80.0, dpi=150)
    assert composition["width_mm"] == pytest.approx(100.0)
    assert api.graph("Comp").composition["dpi"] == 150
    api.remove_inset("G", "i1")
    assert api.graph("G").insets == []
    api.undo(1)
    assert len(api.graph("G").insets) == 1

    nc = _make_nc(tmp_path / "import.nc")
    book = api.import_netcdf(str(nc), book="NC Book", sheet="Matrix Sheet")
    assert book.name == "NC Book"
    assert book.sheets[0].name == "Matrix Sheet"
    assert book.sheets[0].kind == "matrix"
    assert api.project.workbook(book.name) is not None
    api.undo(1)
    assert api.project.workbook(book.name) is None

    from graphmatrix.core.scripting.graphs import memory_stats

    mem = memory_stats(api.project, _stack)
    assert mem["rss_bytes"] > 0 and mem["rss_mb"] > 0
    assert {"snapshot_history", "analysis_history", "graphs", "sheets"} <= set(mem)

    desc = api.describe_project()
    for flag in (
        "grouped_plots",
        "matrix",
        "netcdf",
        "dates",
        "composition",
        "selection",
        "formulas",
        "recipes",
        "surface_fit",
    ):
        assert desc["capabilities"][flag] is True
    assert plot_capabilities()["grouped_styles"] == ["box", "violin"]
    assert project_rules()["format_version"] == 4
    assert project_rules()["readable_versions"] == [1, 2, 3, 4]
    assert "surface_fit" in ANALYSIS_TOOL_IDS
    assert analysis_tool_choices("surface_fit") == ["Gaussian + plane"]
    schemas = core_schemas()
    assert schemas["analysis_tools"] == list(ANALYSIS_TOOL_IDS)


def test_api_recipe_methods_and_surface_fit(tmp_path):
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    x = np.linspace(0.0, 10.0, 101)
    api.add_column("B/S", "X", "X", data=x)
    api.add_column("B/S", "Y", "Y", data=2.0 * x + 1.0)
    doc = {
        "format": "graphmatrix-recipe",
        "version": 2,
        "name": "Saved linear",
        "summary": "linear",
        "source": "B/S",
        "x": "X",
        "y": "Y",
        "steps": [{"id": "linear", "tool": "linear", "label": "Linear"}],
    }
    saved = api.save_recipe(doc, persist=True)
    assert saved["name"] == "Saved linear"
    assert any(r["name"] == "Saved linear" for r in api.project.recipes)
    cards = api.list_recipes()
    assert len(cards) >= 9
    saved_card = next(card for card in cards if card["name"] == "Saved linear")
    assert saved_card["saved"] is True and saved_card["valid"] is True
    assert len(api.recipe_library()) == 8
    assert api.validate_recipe(doc)["valid"] is True
    api.undo(1)
    assert not any(r["name"] == "Saved linear" for r in api.project.recipes)
    api.redo(1)
    assert any(r["name"] == "Saved linear" for r in api.project.recipes)

    run = api.run_recipe(doc, apply=True)
    assert run["ok"] and run["status"] == "done"
    assert run["columns"] == ["Fit_X", "Fit_Y"]
    assert api.sheet("B/S").column("Fit_X") is not None
    api.undo(1)
    assert api.sheet("B/S").column("Fit_X") is None

    gx, gy = np.meshgrid(np.linspace(-2, 2, 8), np.linspace(-2, 2, 8))
    api.add_worksheet("B", "Surf")
    xx, yy = gx.ravel(), gy.ravel()
    api.add_column("B/Surf", "X", "X", data=xx)
    api.add_column("B/Surf", "Y", "Y", data=yy)
    api.add_column("B/Surf", "Z", "Z", data=2 * np.exp(-(xx**2 + yy**2)) + 0.2)
    fit = api.fit_surface("B/Surf", "X", "Y", "Z")
    assert fit.kind == "surface_fit"
    assert fit.summary["R²"] > 0.99
    assert "fit" in fit.surfaces


def test_api_project_v4_roundtrip_all_new_state(tmp_path):
    api, _stack = _sheet_api()
    api.add_workbook("B")
    api.add_worksheet("B", "S")
    x = np.linspace(0.0, 5.0, 21)
    api.add_column("B/S", "X", "X", data=x)
    api.add_column("B/S", "Y", "Y", data=2 * x + 1)
    api.add_column(
        "B/S", "D", "Date", data=np.array(["2026-01-15"] * 21, dtype="datetime64[ns]")
    )
    api.set_date_column("B/S", "D", timezone="Asia/Kolkata")
    api.add_column("B/S", "F", "Y", data=[0.0] * 21)
    api.set_column_formula("B/S", "F", "X*2")
    graph = api.add_graph("G", source="B/S", x="X", y="Y", style="line")
    api.set_date_axis("G", timezone="Asia/Kolkata")
    api.add_inset("G", id="i1", name="Inset", linked_panel=0, x_mm=50.0, y_mm=10.0)
    api.set_composition("G", template="l-inset", width_mm=180.0, height_mm=120.0)
    graph.first_layer.plots[0].fit_surface = True
    graph.first_layer.plots[0].fit_model = "Gaussian + plane"
    graph.first_layer.plots[0].group = "D"
    graph.first_layer.plots[0].box_opacity = 0.3
    api.save_recipe(
        {
            "name": "R",
            "source": "B/S",
            "x": "X",
            "y": "Y",
            "steps": [{"id": "linear", "tool": "linear"}],
        }
    )
    api.project.provenance.append(
        {"kind": "manual", "text": "note", "detail": "", "source": "B/S"}
    )
    path = api.project.save(tmp_path / "full.rsproj")
    reopened = Project.open(path)
    assert reopened.to_dict()["version"] == 4
    restored = reopened.sheet("B/S")
    assert restored.column("D").timezone == "Asia/Kolkata"
    assert restored.column("D").dtype.kind == "M"
    assert restored.column("F").formula == "=X*2"
    np.testing.assert_allclose(restored.column("F").float_data(), 2 * x)
    restored_graph = reopened.graph("G")
    assert restored_graph.composition["width_mm"] == pytest.approx(180.0)
    assert len(restored_graph.insets) == 1
    spec = restored_graph.first_layer.plots[0]
    assert spec.fit_surface is True
    assert spec.fit_model == "Gaussian + plane"
    assert spec.group == "D"
    assert spec.box_opacity == pytest.approx(0.3)
    assert restored_graph.layers[0].x_timezone == "Asia/Kolkata"
    assert reopened.recipes[0]["name"] == "R"
    assert reopened.provenance[-1]["kind"] == "manual"

    # Migration v3 fixture opens and saves as v4.
    fixture = Path(__file__).resolve().parent / "fixtures" / "projects" / "v3.rsproj"
    migrated = Project.open(fixture)
    assert migrated.to_dict()["version"] == 4
    assert migrated.recipes == [] and migrated.provenance == []
    out = migrated.save(tmp_path / "migrated.rsproj")
    assert Project.open(out).to_dict()["version"] == 4


# sanity: export_graph legacy parity still works through the new code path
def test_legacy_export_parity_still_renders(tmp_path):
    project, graph = _simple_project()
    out = export_graph(
        graph,
        project,
        tmp_path / "legacy.svg",
        width_mm=100,
        height_mm=75,
        white_background=True,
    )
    assert out.stat().st_size > 1000
    assert "path" in out.read_text(encoding="utf-8")
