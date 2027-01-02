"""Release 0.1.0 feature contracts: schemas, palettes, accessibility, services."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from graphmatrix.bridge.runtime import BridgeRuntime
from graphmatrix.bridge.schema import (
    ASYNC_METHODS,
    ERROR_CODES,
    REQUIRED_PARAMS,
    is_mutation,
    validate_request,
)
from graphmatrix.core.io.export import export_graph
from graphmatrix.core.model import (
    ColumnType,
    Graph,
    PlotSpec,
    PlotStyle,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.core.plot_themes import (
    COLORBLIND_PALETTE,
    DEFAULT_PALETTE,
    PLOT_THEMES,
    palette_for_theme,
    series_color,
)
from graphmatrix.core.schemas import (
    ANALYSIS_TOOL_IDS,
    analysis_tool_choices,
    core_schemas,
    formula_schema,
    plot_capabilities,
    project_rules,
)

ROOT = Path(__file__).resolve().parents[1]


def test_core_schemas_are_owned_by_core_and_match_runtime():
    runtime = BridgeRuntime()
    payload = runtime.schemas_get({})
    schemas = payload["schemas"]
    assert set(schemas) >= {
        "analysis_tools",
        "analysis_choices",
        "plots",
        "project",
        "formula",
    }
    runtime_tools = runtime.analysis_tools({})["tools"]
    assert {tool["id"] for tool in runtime_tools} == set(ANALYSIS_TOOL_IDS)
    for tool in runtime_tools:
        assert tool["choices"] == analysis_tool_choices(tool["id"])
    caps = plot_capabilities()
    assert len(caps["plot_styles"]) == 14
    assert len(caps["graph_layouts"]) == 6
    assert "Pseudo-Voigt" in analysis_tool_choices("nls")
    assert "Derivative" in analysis_tool_choices("signals")
    assert "plot-colorblind" in caps["plot_themes"]
    assert project_rules()["format_version"] == 4
    assert project_rules()["readable_versions"] == [1, 2, 3, 4]
    assert formula_schema()["arbitrary_python"] is False
    assert "sin" in formula_schema()["functions"]
    assert core_schemas()["plots"]["journals"]
    assert validate_request("schemas.get", {}) == {}


def test_capabilities_separate_read_only_and_mutation_methods():
    runtime = BridgeRuntime()
    caps = runtime.app_capabilities({})
    assert "schemas.get" in caps["methods"]
    assert "schemas.get" not in caps["mutation_methods"]
    assert "snapshot.full" not in caps["mutation_methods"]
    assert "snapshot.delta" in caps["methods"]
    assert "graph.create" in caps["mutation_methods"]
    assert "task.status" in caps["methods"]
    for method in ASYNC_METHODS:
        assert method in caps["methods"] or method == "export.origin"
    assert is_mutation("graph.create") is True
    assert is_mutation("snapshot.delta") is False
    assert is_mutation("schemas.get") is False
    assert REQUIRED_PARAMS["project.open"] == ("path",)
    assert ERROR_CODES["cancelled"] == -32003
    assert ERROR_CODES["busy"] == -32005


def test_accessibility_preferences_roundtrip_and_palette_helpers():
    runtime = BridgeRuntime()
    defaults = runtime.prefs_get({})
    assert defaults["high_contrast"] is False
    assert defaults["reduced_motion"] is False
    assert defaults["color_vision_safe"] is False
    runtime.prefs_set(
        {"high_contrast": True, "reduced_motion": True, "color_vision_safe": True}
    )
    prefs = runtime.prefs_get({})
    assert prefs["high_contrast"] and prefs["reduced_motion"]
    assert prefs["color_vision_safe"]
    assert len(COLORBLIND_PALETTE) == 8
    assert len(set(COLORBLIND_PALETTE)) == 8
    assert "plot-colorblind" in PLOT_THEMES
    assert palette_for_theme("plot-colorblind") == COLORBLIND_PALETTE
    assert series_color(0, COLORBLIND_PALETTE) == COLORBLIND_PALETTE[0]
    assert series_color(0) == DEFAULT_PALETTE[0]
    # Every hex is valid and all colours are pairwise distinct in RGB.
    for hex_color in COLORBLIND_PALETTE:
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}", hex_color)
    assert len({c.upper() for c in COLORBLIND_PALETTE}) == len(COLORBLIND_PALETTE)
    # Okabe-Ito avoids the red/green opposition; verify luminance spread for
    # grayscale publication when combined with distinct line/marker styles.
    luminance = []
    for hex_color in COLORBLIND_PALETTE:
        r, g, b = (int(hex_color[i : i + 2], 16) / 255.0 for i in (1, 3, 5))
        luminance.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
    assert max(luminance) - min(luminance) > 0.5


def test_colorblind_plot_theme_is_used_by_export(tmp_path):
    project = Project("Palette")
    sheet = project.add_workbook(Workbook("B")).add_sheet(Worksheet("S"))
    x = np.linspace(0, 1, 10)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y1", ColumnType.Y, x)
    sheet.add_column("Y2", ColumnType.Y, 1 - x)
    graph = project.add_graph(Graph("G", "Palette"))
    graph.plot_theme = "plot-colorblind"
    layer = graph.first_layer
    layer.show_legend = True
    layer.plots.append(
        PlotSpec(
            "B/S", "X", "Y1", style=PlotStyle.LINE, legend="up", line_style="solid"
        )
    )
    layer.plots.append(
        PlotSpec(
            "B/S",
            "X",
            "Y2",
            style=PlotStyle.LINE_SYMBOL,
            legend="down",
            line_style="dash",
            symbol="o",
        )
    )
    out = export_graph(graph, project, tmp_path / "palette.svg", white_background=True)
    svg = out.read_text(encoding="utf-8").upper()
    # matplotlib writes uppercase hex in SVG attributes on most versions.
    for color in COLORBLIND_PALETTE[:2]:
        assert color.upper() in svg
    assert "UP" in svg and "DOWN" in svg
    assert "dash" in svg.lower() or "stroke-dasharray" in svg.lower()


def test_timeline_and_snapshot_services_are_characterized():
    from graphmatrix.bridge.services import snapshots, timeline

    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.graph_create({"name": "Service graph"})
    runtime.snapshot_full()
    full = snapshots.full_delta(runtime.snapshot_full(), 1)
    assert full["full"] is True
    assert set(full["sections"]) == set(full["changed"])
    unchanged = snapshots.unchanged_delta(runtime.revision, runtime.revision)
    assert unchanged["changed"] == []
    built = timeline.build_timeline(runtime, runtime.demo["timeline"])
    assert "steps" in built and "side_steps" in built
    # Runtime delegates to the service identically.
    assert (
        runtime._timeline_from_state(runtime.demo["timeline"])["steps"]
        == built["steps"]
    )


def test_origin_export_roundtrip_and_export_all_format(tmp_path):
    from graphmatrix.bridge.runtime import BridgeRuntime
    from graphmatrix.core.io.origin_io import read_origin, write_origin
    from graphmatrix.gpui.document import _sample_project

    project = _sample_project()
    for suffix in (".opj", ".opju"):
        path = tmp_path / f"project{suffix}"
        written = write_origin(project, path)
        assert written.is_file()
        loaded = read_origin(path)
        assert [b.name for b in loaded.workbooks] == [b.name for b in project.workbooks]
        assert [g.name for g in loaded.graphs] == [g.name for g in project.graphs]
        assert loaded.workbooks[0].sheets[0].column_names == [
            "X",
            "Signal",
            "Reference",
        ]

    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.graph_create({"name": "G"})
    out_dir = tmp_path / "origin-out"
    exported = runtime.export_all({"directory": str(out_dir), "format": "opj"})
    assert exported["count"] == 1
    assert Path(exported["paths"][0]).is_file()
    assert runtime.export_origin({"path": str(tmp_path / "manual.opju")})["bytes"] > 0


def test_010_docs_and_release_metadata_exist():
    for name in (
        "tutorial.md",
        "accessibility.md",
        "COMPATIBILITY.md",
        "EXPORT.md",
        "trust-model.md",
    ):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        assert len(text) > 200, name
    from graphmatrix import __version__

    assert __version__ == "0.2.0"
    cargo = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
    assert 'version = "0.2.0"' in cargo
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
        encoding="utf-8"
    )
    assert "continue-on-error: true" not in release
    assert "COMPATIBILITY.md" in release
    assert "macos-15-intel" in release and "arm64" in release


def test_cli_and_mcp_export_origin_archive(tmp_path):
    from click.testing import CliRunner

    from graphmatrix.cli import cli
    from graphmatrix.mcp_server import connect, export_project

    project_path = tmp_path / "cli.rsproj"
    _sample = __import__(
        "graphmatrix.gpui.document", fromlist=["_sample_project"]
    )._sample_project()
    _sample.save(project_path)

    target_dir = tmp_path / "origin"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "export",
            str(project_path),
            "--format",
            "opj",
            "--out",
            str(target_dir),
            "--json",
        ],
    )
    assert result.exit_code == 0, result.output
    files = json.loads(result.output)["files"]
    assert files and Path(files[0]).is_file()
    from graphmatrix.core.io.origin_io import read_origin

    assert read_origin(files[0]).workbooks

    mcp_dir = tmp_path / "mcp-origin"
    exported = export_project(str(project_path), out_dir=str(mcp_dir), format="opju")
    assert exported["files"] and Path(exported["files"][0]).is_file()
    session = connect(str(project_path))
    from graphmatrix.mcp_server import export as mcp_export

    via_session = mcp_export(
        session["project_id"], out_dir=str(tmp_path / "session"), format="opj"
    )
    assert via_session["files"] and Path(via_session["files"][0]).is_file()
