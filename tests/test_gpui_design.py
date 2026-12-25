"""Design-token alignment tests for the GPUI figure and worksheet scenes."""

from __future__ import annotations

import numpy as np
import pytest

from graphmatrix.core.model import (
    ColumnType,
    Graph,
    PlotSpec,
    Project,
    Workbook,
    Worksheet,
)
from graphmatrix.core.plot_themes import resolve_theme
from graphmatrix.gpui.design import (
    DARK,
    LIGHT,
    PAPER,
    SERIES_PALETTE,
    colors_for,
    host_theme_bundle,
    is_light_theme,
    token,
)
from graphmatrix.gpui.layout import ThemeTokens, compute_layout
from graphmatrix.gpui.worksheet_scene import (
    WorksheetScene,
    WorksheetTheme,
    worksheet_theme_for,
)
from graphmatrix.gpui.worksheet_scene import (
    build_scene as build_worksheet_scene,
)


def _project() -> tuple[Project, Graph]:
    project = Project("Design")
    book = project.add_workbook(Workbook("Book1"))
    sheet = book.add_sheet(Worksheet("Sheet1"))
    x = np.linspace(0.0, 10.0, 100)
    sheet.add_column("X", ColumnType.X, x)
    sheet.add_column("Y", ColumnType.Y, np.sin(x))
    sheet.add_column("Y2", ColumnType.Y, np.cos(x))
    graph = project.add_graph(Graph("Graph1", title="Test figure"))
    graph.first_layer.add_plot(PlotSpec("Book1/Sheet1", "X", "Y", legend="Signal"))
    return project, graph


def _scene_nodes(scene) -> dict[str, dict]:
    nodes: dict[str, dict] = {}

    def visit(items):
        for node in items:
            nodes[node["id"]] = node
            kind = node["kind"]
            if kind["type"] == "group":
                visit(kind["children"])

    visit(scene.to_spec()["scene"]["nodes"])
    return nodes


def _color_hex(color: dict) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        round(color["r"] * 255), round(color["g"] * 255), round(color["b"] * 255)
    )


def test_design_token_lookup_dark_and_light():
    assert is_light_theme("classic-dark") is False
    assert is_light_theme("classic-light") is True
    assert is_light_theme("precision-light") is True
    assert is_light_theme("") is False

    dark = colors_for("classic-dark")
    light = colors_for("classic-light")
    assert dark["bg.popover"] == "#151F2C"
    assert dark["accent.photon"] == DARK["accent.photon"] == "#46DCC7"
    assert dark["accent.soft"] == "#0F302E"
    assert light["bg.chrome"] == LIGHT["bg.chrome"] == "#F7F9FC"
    assert light["accent.photon"] == LIGHT["accent.photon"] == "#0E9F8F"
    assert light["accent.soft"] == "#E1F5F1"

    assert token("accent.photon", "classic-dark") == "#46DCC7"
    assert token("accent.photon", "classic-light") == "#0E9F8F"
    assert token("data.signal") == PAPER["data.signal"] == "#0C8C93"
    with pytest.raises(KeyError):
        token("missing.token", "classic-dark")


def test_theme_tokens_use_paper_ink_photon_and_series_palette():
    project, graph = _project()
    dark = ThemeTokens.resolve(graph, app_theme="classic-dark")
    assert dark.background == PAPER["paper"] == "#FCFCF8"
    assert dark.panel_background == PAPER["paper"]
    assert dark.foreground == PAPER["ink"] == "#18222F"
    assert dark.muted == PAPER["ink.secondary"] == "#4C5B6D"
    assert dark.border == PAPER["paper.grid"] == "#DCE4ED"
    assert dark.grid_alpha == pytest.approx(0.12)
    assert dark.workspace == PAPER["blueprint.grid"] == "#101924"
    assert dark.selection == DARK["accent.photon"] == "#46DCC7"
    assert dark.accent == DARK["accent.photon"] == "#46DCC7"
    assert dark.handle_fill == PAPER["paper"]
    assert dark.palette == SERIES_PALETTE
    assert dark.palette[:4] == (
        PAPER["data.signal"],
        PAPER["data.reference"],
        PAPER["data.fit"],
        PAPER["data.peak"],
    )

    light = ThemeTokens.resolve(graph, app_theme="classic-light")
    assert light.background == PAPER["paper"]
    assert light.foreground == PAPER["ink"]
    assert light.workspace == LIGHT["canvas.grid"] == "#E7ECF3"
    assert light.selection == LIGHT["accent.photon"] == "#0E9F8F"
    assert light.accent == LIGHT["accent.photon"] == "#0E9F8F"
    assert light.handle_fill == PAPER["paper"]
    assert light.palette == SERIES_PALETTE

    layout = compute_layout(project, graph, width=700, height=500)
    assert layout.theme.background == PAPER["paper"]
    assert layout.series["plot:0:0"].color == SERIES_PALETTE[0]

    graph.first_layer.plots[0].color = "#123456"
    explicit_color = compute_layout(project, graph, width=700, height=500)
    assert explicit_color.series["plot:0:0"].color == "#123456"
    graph.first_layer.plots[0].color = ""

    graph.plot_theme = "plot-classic-dark"
    explicit = ThemeTokens.resolve(graph, app_theme="classic-light")
    expected = resolve_theme("plot-classic-dark", "classic-light")
    assert (
        explicit.background,
        explicit.foreground,
        explicit.grid_alpha,
    ) == expected
    assert explicit.workspace == LIGHT["canvas.grid"]
    assert explicit.selection == LIGHT["accent.photon"]
    assert explicit.palette == SERIES_PALETTE


def test_scene_paints_blueprint_grid_hover_crosshair_and_selection_chrome():
    pytest.importorskip("gpui_toolkit")
    from graphmatrix.gpui.scene import Crosshair, HoverInfo, build_scene

    project, graph = _project()
    layout = compute_layout(project, graph, width=700, height=500)
    plot = layout.panels[0].plot_rect
    crosshair = Crosshair(
        panel_index=0,
        x=plot.cx,
        y=plot.cy,
        x_value=5.0,
        y_value=0.0,
        x_label="5",
        y_label="0",
    )
    hover = HoverInfo(
        series_id="plot:0:0",
        layer_index=0,
        plot_index=0,
        legend="Signal",
        x=5.0,
        y=0.0,
        row=12,
        screen_x=plot.cx,
        screen_y=plot.cy,
    )
    scene = build_scene(
        layout,
        revision=1,
        crosshair=crosshair,
        hover=hover,
        selection="title",
    )
    nodes = _scene_nodes(scene)

    assert _color_hex(nodes["canvas-workspace"]["kind"]["fill"]["color"]) == "#101924"
    assert _color_hex(nodes["page"]["kind"]["fill"]["color"]) == PAPER["paper"]
    assert "workspace-grid-v-0" in nodes
    assert "workspace-grid-h-0" in nodes
    assert "workspace-grid-v-1" in nodes
    vertical_0 = nodes["workspace-grid-v-0"]["kind"]
    vertical_1 = nodes["workspace-grid-v-1"]["kind"]
    assert vertical_1["start"]["x"] - vertical_0["start"]["x"] == pytest.approx(24.0)
    grid_color = vertical_0["stroke"]["color"]
    assert _color_hex(grid_color) == PAPER["blueprint.line"]
    assert 0.0 < grid_color["a"] < 1.0

    # Hover readout is always the elevated dark popover with photon chrome.
    hover_box = nodes["hover-box"]["kind"]
    assert _color_hex(hover_box["fill"]["color"]) == DARK["bg.popover"] == "#151F2C"
    assert _color_hex(hover_box["stroke"]["color"]) == DARK["accent.photon"]
    assert _color_hex(nodes["hover-text-0"]["kind"]["color"]) == "#E9EFF6"
    assert _color_hex(nodes["hover-text-1"]["kind"]["color"]) == "#95A5B9"
    assert _color_hex(nodes["hover-point"]["kind"]["stroke"]["color"]) == "#46DCC7"

    # Crosshair badges keep their IDs, graphite fill and primary text.
    for badge_id, text_id in (
        ("crosshair-badge-x", "crosshair-badge-x-text"),
        ("crosshair-badge-y", "crosshair-badge-y-text"),
    ):
        badge = nodes[badge_id]["kind"]
        assert _color_hex(badge["fill"]["color"]) == DARK["bg.base"] == "#080B10"
        assert _color_hex(badge["stroke"]["color"]) == DARK["accent.photon"]
        assert _color_hex(nodes[text_id]["kind"]["color"]) == "#E9EFF6"
    guide = nodes["crosshair-v-0"]["kind"]["stroke"]["color"]
    assert guide["a"] < 0.35

    # Selection chrome uses the photon selection token and paper handles.
    frame_stroke = nodes["selection-frame-title"]["kind"]["stroke"]
    assert _color_hex(frame_stroke["color"]) == DARK["accent.photon"]
    handle_fill = nodes["handle-nw-title"]["kind"]["fill"]["color"]
    assert _color_hex(handle_fill) == PAPER["paper"]

    # Light chrome paints the blue-grey workspace grid.
    light_layout = compute_layout(
        project, graph, width=700, height=500, app_theme="classic-light"
    )
    light_nodes = _scene_nodes(build_scene(light_layout, revision=1))
    assert (
        _color_hex(light_nodes["canvas-workspace"]["kind"]["fill"]["color"])
        == LIGHT["canvas.grid"]
    )
    assert (
        _color_hex(light_nodes["workspace-grid-v-0"]["kind"]["stroke"]["color"])
        == LIGHT["canvas.grid-line"]
    )


def test_worksheet_theme_uses_design_tokens_and_preserves_bg_contract():
    dark = worksheet_theme_for("classic-dark")
    assert dark.bg == resolve_theme("", "classic-dark")[0] == "#191a1d"
    assert dark.header_bg == DARK["bg.chrome"] == "#0C1118"
    assert dark.grid == DARK["border.subtle"] == "#1C2837"
    assert dark.text == DARK["text.primary"] == "#E9EFF6"
    assert dark.selected == DARK["accent.soft"] == "#0F302E"
    assert dark.accent == DARK["accent.photon"] == "#46DCC7"

    light = worksheet_theme_for("classic-light")
    assert light.bg == resolve_theme("", "classic-light")[0] == "#ffffff"
    assert light.header_bg == LIGHT["bg.chrome"] == "#F7F9FC"
    assert light.grid == LIGHT["border.subtle"] == "#DCE4ED"
    assert light.text == LIGHT["text.primary"] == "#152033"
    assert light.selected == LIGHT["accent.soft"] == "#E1F5F1"
    assert light.accent == LIGHT["accent.photon"] == "#0E9F8F"

    default = WorksheetTheme()
    assert default.bg == "#ffffff"
    assert default.header_bg != default.bg
    assert default.selected != default.accent


def test_worksheet_range_cells_use_soft_teal_tint_and_accent_chrome():
    pytest.importorskip("gpui_toolkit")
    sheet = Worksheet("Data")
    sheet.add_column("X1", ColumnType.X, [0.0, 1.0, 2.0, 3.0])
    sheet.add_column("Y1", ColumnType.Y, [10.0, 11.0, 12.0, 13.0])
    scene = WorksheetScene(
        sheet,
        viewport_width=800.0,
        viewport_height=600.0,
        theme=worksheet_theme_for("classic-light"),
    )
    scene.select_range((0, 0), (1, 1))
    nodes = _scene_nodes(build_worksheet_scene(scene, width=800, height=600))

    theme = scene.theme
    assert _color_hex(nodes["ws-sel"]["kind"]["stroke"]["color"]) == theme.accent
    assert _color_hex(nodes["ws-cell-1-1"]["kind"]["fill"]["color"]) == theme.selected
    range_fill = _color_hex(nodes["ws-cell-0-0"]["kind"]["fill"]["color"])
    assert range_fill != theme.bg.upper()
    assert range_fill != theme.selected.upper()
    assert (
        _color_hex(nodes["ws-header-cols-bg"]["kind"]["fill"]["color"])
        == theme.header_bg
    )


def test_host_theme_bundle_matches_design_tokens_and_skips_native_presets():
    assert host_theme_bundle("midnight") is None
    assert host_theme_bundle("forest") is None
    dark = host_theme_bundle("dark")
    light = host_theme_bundle("light")
    assert dark is not None and light is not None
    assert dark["manifest"]["id"] == "precision-dark"
    assert light["manifest"]["id"] == "precision-light"
    assert dark["theme"]["background"] == {"r": 8, "g": 11, "b": 16, "a": 255}
    assert dark["theme"]["accent"] == {"r": 70, "g": 220, "b": 199, "a": 255}
    assert light["theme"]["background"] == {"r": 232, "g": 237, "b": 243, "a": 255}
    assert light["theme"]["accent"] == {"r": 14, "g": 159, "b": 143, "a": 255}
    assert dark["theme"]["surface"] == {"r": 15, "g": 22, "b": 32, "a": 255}
    assert len(dark["theme"]["band_colors"]) == len(SERIES_PALETTE)
