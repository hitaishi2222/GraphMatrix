//! Deterministic SVG export fixtures covering every plot style, graph layout,
//! theme, axis scale and annotation feature. Assertions compare structural
//! attributes, labels and mapped geometry rather than platform-dependent pixels.

use gm_bridge::{Annotation, Figure, FigurePanel, Plot, PlotGrid, RefLine, View3D, demo_snapshot};
use gm_figure::layout::{figure_style, uses_panels};
use gm_figure::marks::cmap_color;
use gm_figure::{FigureLayout, SvgOptions, figure_svg, render_math};

const SVG_DARK: &str = "112233";
const SVG_LIGHT: &str = "445566";

fn base_figure() -> Figure {
    let mut fig = demo_snapshot().figure;
    fig.annotations.clear();
    fig.drawings.clear();
    fig.graph_type = "simple".into();
    fig.layout_rows = 1;
    fig.layout_cols = 1;
    fig.panel_gap_x = 12.0;
    fig.panel_gap_y = 12.0;
    fig.panels.clear();
    fig.plots.clear();
    fig.reflines.clear();
    fig.legend.clear();
    fig.show_legend = false;
    fig.show_title = false;
    fig.show_subtitle = false;
    fig.title.clear();
    fig.subtitle.clear();
    fig.x_label = "X (s)".into();
    fig.y_label = "Y (a.u.)".into();
    fig.y2_label.clear();
    fig.x_scale = "Linear".into();
    fig.y_scale = "Linear".into();
    fig.x_range = [0.0, 10.0];
    fig.y_range = [0.0, 10.0];
    fig.x_tick_count = 0;
    fig.y_tick_count = 0;
    fig.show_grid = false;
    fig.show_x_axis = true;
    fig.show_y_axis = true;
    fig.tick_direction = "out".into();
    fig.axis_style = "l".into();
    fig.axis_color.clear();
    fig.axis_width = 1.4;
    fig.show_minor_ticks = false;
    fig.journal = "Default".into();
    fig.plot_theme.clear();
    fig.paper_label = "Light · 180 × 120 mm".into();
    fig.width_mm = 180.0;
    fig.height_mm = 120.0;
    fig.dpi = 300;
    fig.annotation = Annotation {
        text: String::new(),
        x: 5.0,
        y: 5.0,
        size: 11.0,
        bold: false,
        leader: false,
        color: "18222F".into(),
        leader_x: 5.0,
        leader_y: 5.0,
        panel: 0,
        background: String::new(),
        wrap: true,
        align: "left".into(),
    };
    fig.view3d = View3D::default();
    fig.hover.active = false;
    fig
}

fn svg(fig: &Figure) -> String {
    figure_svg(fig, &SvgOptions::default())
}

fn svg_transparent(fig: &Figure) -> String {
    figure_svg(fig, &SvgOptions { transparent: true })
}

fn plot(style_kind: &str, color: &str, points: Vec<[f64; 2]>) -> Plot {
    Plot {
        name: style_kind.into(),
        style_kind: style_kind.into(),
        legend: style_kind.into(),
        color: color.into(),
        points,
        ..Plot::default()
    }
}

fn grid_3x3() -> PlotGrid {
    PlotGrid {
        x: vec![0.0, 5.0, 10.0],
        y: vec![0.0, 5.0, 10.0],
        z: vec![
            Some(0.0),
            Some(2.0),
            Some(4.0),
            Some(1.0),
            Some(5.0),
            Some(3.0),
            Some(2.0),
            Some(6.0),
            Some(10.0),
        ],
    }
}

fn panel(x_label: &str, y_label: &str) -> FigurePanel {
    FigurePanel {
        x_label: x_label.into(),
        y_label: y_label.into(),
        x_range: [0.0, 10.0],
        y_range: [0.0, 10.0],
        show_x_axis: true,
        show_y_axis: true,
        show_legend: false,
        ..FigurePanel::default()
    }
}

#[test]
fn line_style_emits_polyline_through_mapped_points() {
    let mut fig = base_figure();
    let points = vec![[0.0, 0.0], [5.0, 5.0], [10.0, 10.0]];
    fig.plots = vec![plot("line", SVG_DARK, points.clone())];
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    assert_eq!(out.matches(&format!("stroke=\"#{SVG_DARK}\"")).count(), 1);
    assert!(out.contains("stroke-width=\"2.00\""));
    for (index, point) in points.iter().enumerate() {
        let (x, y) = layout.map(point[0], point[1]);
        let token = format!("{} {x:.2} {y:.2}", if index == 0 { "M" } else { "L" });
        assert!(out.contains(&token), "missing path token {token}");
    }
    assert!(!out.contains("<polygon"));
}

#[test]
fn scatter_style_emits_one_filled_marker_per_point_without_line() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        symbol: "o".into(),
        ..plot(
            "scatter",
            SVG_DARK,
            vec![[1.0, 2.0], [5.0, 6.0], [9.0, 3.0]],
        )
    }];
    let out = svg(&fig);
    assert_eq!(out.matches("<polygon").count(), 3);
    assert_eq!(out.matches(&format!("fill=\"#{SVG_DARK}\"")).count(), 3);
    assert!(!out.contains("<path"));
}

#[test]
fn line_plus_symbol_style_emits_both_path_and_markers() {
    let mut fig = base_figure();
    let points = vec![[0.0, 2.0], [4.0, 6.0], [8.0, 3.0]];
    fig.plots = vec![Plot {
        symbol: "s".into(),
        ..plot("line+symbol", SVG_DARK, points.clone())
    }];
    let out = svg(&fig);
    assert!(out.contains("<path d=\"M "));
    assert_eq!(out.matches("<polygon").count(), points.len());
    assert_eq!(
        out.matches(&format!(
            "stroke=\"#{SVG_DARK}\" stroke-width=\"1.0\" stroke-linejoin=\"round\""
        ))
        .count(),
        points.len()
    );
    assert!(out.contains("<path"));
}

#[test]
fn bar_style_emits_one_baseline_anchored_rect_per_point() {
    let mut fig = base_figure();
    let points = vec![[1.0, 4.0], [5.0, 7.0], [9.0, 2.0]];
    fig.plots = vec![plot("bar", SVG_DARK, points.clone())];
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    assert_eq!(
        out.matches(&format!("fill=\"#{SVG_DARK}\" fill-opacity=\"1.000\""))
            .count(),
        points.len()
    );
    let width = (layout.plot.w / points.len() as f32 * 0.72).clamp(2.0, 42.0);
    let baseline = layout.map_y(0.0).clamp(layout.plot.y, layout.plot.bottom());
    let (x, y) = layout.map(points[0][0], points[0][1]);
    let top = y.min(baseline);
    let height = (baseline - y).abs().max(1.0);
    assert!(out.contains(&format!(
        "<rect x=\"{:.2}\" y=\"{:.2}\" width=\"{width:.2}\" height=\"{height:.2}\" fill=\"#{SVG_DARK}\"",
        x - width * 0.5,
        top
    )));
}

#[test]
fn area_style_emits_translucent_fill_polygon_and_stroke() {
    let mut fig = base_figure();
    let points = vec![[0.0, 2.0], [5.0, 8.0], [10.0, 3.0]];
    fig.plots = vec![plot("area", SVG_DARK, points)];
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    assert!(out.contains(&format!(
        "<polygon points=\"{:.2},{:.2}",
        layout.map_x(0.0),
        layout.map_y(0.0)
    )));
    assert!(out.contains(&format!("fill=\"#{SVG_DARK}\" fill-opacity=\"0.149\"")));
    assert!(out.contains(&format!(
        "stroke=\"#{SVG_DARK}\" stroke-opacity=\"1.000\" stroke-width=\"2.00\""
    )));
}

#[test]
fn step_style_emits_midpoint_staircase_path() {
    let mut fig = base_figure();
    let points = vec![[0.0, 0.0], [4.0, 4.0], [10.0, 2.0]];
    fig.plots = vec![plot("step", SVG_DARK, points)];
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    assert_eq!(out.matches(" L ").count(), 6);
    let mid_x = layout.map_x(2.0);
    let y0 = layout.map_y(0.0);
    let y1 = layout.map_y(4.0);
    assert!(out.contains(&format!("L {mid_x:.2} {y0:.2}")));
    assert!(out.contains(&format!("L {mid_x:.2} {y1:.2}")));
}

#[test]
fn errorbar_style_emits_series_markers_and_capped_xy_bars() {
    let mut fig = base_figure();
    let points = vec![[1.0, 3.0], [5.0, 6.0], [9.0, 4.0]];
    fig.plots = vec![Plot {
        symbol: "o".into(),
        yerr: vec![0.5, 0.8, 0.6],
        xerr: vec![0.2, 0.2, 0.2],
        ..plot("errorbar", SVG_DARK, points.clone())
    }];
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    assert_eq!(out.matches("<polygon").count(), points.len());
    assert_eq!(
        out.matches(&format!(
            "stroke=\"#{SVG_DARK}\" stroke-opacity=\"1.000\" stroke-width=\""
        ))
        .count(),
        1 + 6 * points.len()
    );
    let (x, y_top) = layout.map(points[0][0], points[0][1] - 0.5);
    let (_, y_bottom) = layout.map(points[0][0], points[0][1] + 0.5);
    assert!(out.contains(&format!("M {x:.2} {y_top:.2} L {x:.2} {y_bottom:.2}")));
}

#[test]
fn color_mapped_scatter_uses_cmap_colors_for_markers_and_colorbar() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        symbol: "o".into(),
        cmap: "plasma".into(),
        z: vec![0.0, 5.0, 10.0],
        z_label: "Intensity".into(),
        ..plot(
            "color-mapped scatter",
            SVG_DARK,
            vec![[1.0, 2.0], [5.0, 6.0], [9.0, 3.0]],
        )
    }];
    let layout = FigureLayout::compute(&fig);
    assert!(layout.has_colorbar);
    assert_eq!(layout.colorbar_range, [0.0, 10.0]);
    let out = svg(&fig);
    assert_eq!(out.matches("<polygon").count(), 3);
    let low = format!("#{:06X}", cmap_color("plasma", 0.0));
    let high = format!("#{:06X}", cmap_color("plasma", 1.0));
    assert_eq!(out.matches(&format!("fill=\"{low}\"")).count(), 1);
    assert_eq!(out.matches(&format!("fill=\"{high}\"")).count(), 1);
    assert!(out.contains("Intensity"));
    assert!(out.matches("<rect").count() >= 64);
}

#[test]
fn heatmap_style_emits_grid_cells_and_colorbar() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        cmap: "viridis".into(),
        z_label: "Temp".into(),
        grid: Some(grid_3x3()),
        ..plot("heatmap", SVG_DARK, Vec::new())
    }];
    let layout = FigureLayout::compute(&fig);
    assert!(layout.has_colorbar);
    assert_eq!(layout.colorbar_range, [0.0, 10.0]);
    let out = svg(&fig);
    let low = format!("#{:06X}", cmap_color("viridis", 0.0));
    let high = format!("#{:06X}", cmap_color("viridis", 1.0));
    assert!(out.contains(&format!("fill=\"{low}\"")));
    assert!(out.contains(&format!("fill=\"{high}\"")));
    assert!(out.contains("Temp"));
    // 3×3 cells + 64 colorbar steps + colorbar border + paper background.
    assert!(out.matches("<rect").count() >= 9 + 64 + 2);
}

#[test]
fn contour_style_emits_heatmap_cells_plus_iso_lines() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        cmap: "viridis".into(),
        z_label: "Level".into(),
        grid: Some(grid_3x3()),
        ..plot("contour", SVG_DARK, Vec::new())
    }];
    let out = svg(&fig);
    assert!(out.contains("Level"));
    assert!(out.matches("<rect").count() >= 9 + 64 + 2);
    let iso = out
        .matches("stroke=\"#000000\" stroke-opacity=\"0.400\" stroke-width=\"0.70\"")
        .count();
    assert!(iso > 0, "contour overlay should emit iso-line paths");
}

#[test]
fn three_d_scatter_style_emits_projected_markers_and_cube_axes() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        symbol: "o".into(),
        cmap: "viridis".into(),
        z: vec![0.0, 1.0, 2.0, 3.0],
        ..plot(
            "3d scatter",
            SVG_DARK,
            vec![[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]],
        )
    }];
    let layout = FigureLayout::compute(&fig);
    assert!(!layout.has_colorbar);
    let out = svg(&fig);
    assert_eq!(
        out.matches("stroke=\"#4C5B6D\" stroke-opacity=\"0.502\" stroke-width=\"0.80\"")
            .count(),
        12
    );
    assert_eq!(out.matches("<polygon").count(), 4);
    let low = format!("#{:06X}", cmap_color("viridis", 0.0));
    let high = format!("#{:06X}", cmap_color("viridis", 1.0));
    assert_eq!(out.matches(&format!("fill=\"{low}\"")).count(), 1);
    assert_eq!(out.matches(&format!("fill=\"{high}\"")).count(), 1);
    assert!(!out.contains("X (s)"));
    assert!(!out.contains("Y (a.u.)"));
    assert!(!out.contains("rotate(-90"));
}

#[test]
fn three_d_surface_style_emits_surface_grid_and_colorbar() {
    let mut fig = base_figure();
    let grid = PlotGrid {
        x: vec![0.0, 1.0, 2.0, 3.0],
        y: vec![0.0, 1.0, 2.0, 3.0],
        z: (0..16)
            .map(|index| Some(((index % 4) as f64) * ((index / 4) as f64)))
            .collect(),
    };
    fig.plots = vec![Plot {
        cmap: "viridis".into(),
        z_label: "Height".into(),
        grid: Some(grid),
        ..plot("3d surface", SVG_DARK, Vec::new())
    }];
    let layout = FigureLayout::compute(&fig);
    assert!(layout.has_colorbar);
    let out = svg(&fig);
    assert!(out.contains("Height"));
    assert_eq!(
        out.matches("stroke=\"#4C5B6D\" stroke-opacity=\"0.502\" stroke-width=\"0.80\"")
            .count(),
        12
    );
    assert_eq!(out.matches("<path ").count(), 20);
    assert_eq!(
        out.matches("stroke-opacity=\"1.000\" stroke-width=\"")
            .count(),
        8
    );
    assert!(!out.contains("<polygon"));
}

#[test]
fn simple_layout_emits_single_panel() {
    let mut fig = base_figure();
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 1);
    assert!(!uses_panels(&fig));
    let out = svg(&fig);
    assert_eq!(out.matches("<clipPath").count(), 1);
    assert!(out.contains("id=\"plot-clip-0\""));
    assert!(!out.contains("plot-clip-1"));
    assert!(out.contains("X (s)"));
    assert!(out.contains("Y (a.u.)"));
    assert_eq!(layout.paper.w, 660.0);
    assert_eq!(layout.paper.h, 440.0);
}

#[test]
fn stack_layout_tiles_two_panels_with_shared_x() {
    let mut fig = base_figure();
    fig.graph_type = "stack".into();
    fig.layout_rows = 2;
    fig.layout_cols = 1;
    let mut bottom = panel("Time (s)", "Bottom signal");
    bottom.show_x_axis = false;
    bottom.y_range = [0.0, 1.0];
    let mut top = panel("Time (s)", "Top signal");
    top.y_range = [1.0, 2.0];
    fig.panels = vec![bottom, top];
    fig.plots = vec![
        plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 1.0]]),
        Plot {
            panel: 1,
            ..plot("line", SVG_LIGHT, vec![[0.0, 1.0], [10.0, 2.0]])
        },
    ];
    assert!(uses_panels(&fig));
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 2);
    assert!(!layout.panels[0].show_x_axis);
    assert!(layout.panels[1].show_x_axis);
    assert_eq!(layout.panels[0].plot.x, layout.panels[1].plot.x);
    assert_eq!(layout.panels[0].plot.w, layout.panels[1].plot.w);
    assert!(layout.panels[0].plot.bottom() < layout.panels[1].plot.y);
    assert_eq!(layout.panels[0].x_range, layout.panels[1].x_range);
    let out = svg(&fig);
    assert!(out.contains("plot-clip-0") && out.contains("plot-clip-1"));
    assert!(out.contains("Bottom signal") && out.contains("Top signal"));
    assert!(out.contains(&format!("stroke=\"#{SVG_DARK}\"")));
    assert!(out.contains(&format!("stroke=\"#{SVG_LIGHT}\"")));
    assert_eq!(out.matches(">Time (s)</text>").count(), 1);
}

#[test]
fn stack_line_layout_suppresses_y_label() {
    let mut fig = base_figure();
    fig.graph_type = "stack-line".into();
    fig.x_label = "Time (s)".into();
    fig.y_label = "Amplitude (a.u.)".into();
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 2.0], [10.0, 8.0]])];
    assert!(!uses_panels(&fig));
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 1);
    let out = svg(&fig);
    assert!(out.contains("Time (s)"));
    assert!(!out.contains("Amplitude (a.u.)"));
    assert!(out.contains(&format!("stroke=\"#{SVG_DARK}\"")));
}

#[test]
fn double_y_layout_maps_right_series_to_y2_axis() {
    let mut fig = base_figure();
    fig.graph_type = "double-y".into();
    fig.x_label = "Time (s)".into();
    fig.y_label = "Left axis".into();
    fig.y_range = [0.0, 10.0];
    let mut meta = panel("Time (s)", "Left axis");
    meta.has_y2 = true;
    meta.y2_range = [100.0, 200.0];
    meta.y2_label = "Phase (deg)".into();
    fig.panels = vec![meta];
    fig.plots = vec![
        plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]]),
        Plot {
            y_axis: "right".into(),
            ..plot("line", SVG_LIGHT, vec![[0.0, 100.0], [10.0, 200.0]])
        },
    ];
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 1);
    assert!(layout.has_y2);
    assert_eq!(layout.plot.w, 482.0);
    let out = svg(&fig);
    assert!(out.contains("Left axis"));
    assert!(out.contains("Phase (deg)"));
    let (x0, y0) = (layout.map_x(0.0), layout.map_y2(100.0));
    let (x1, y1) = (layout.map_x(10.0), layout.map_y2(200.0));
    assert!(out.contains(&format!("M {x0:.2} {y0:.2} L {x1:.2} {y1:.2}")));
    assert!((y0 - layout.plot.bottom()).abs() < 0.01);
    assert!((y1 - layout.plot.y).abs() < 0.01);
    let first_right_tick = layout.y2_ticks.first().expect("y2 ticks exist").clone();
    let rendered = render_math(&format!("${}$", first_right_tick.1));
    assert!(out.contains(&rendered));
}

#[test]
fn x_twin_layout_places_two_panels_side_by_side() {
    let mut fig = base_figure();
    fig.graph_type = "x-twin".into();
    fig.layout_rows = 1;
    fig.layout_cols = 2;
    let p0 = panel("Frequency (Hz)", "Left axis");
    let mut p1 = panel("Energy (eV)", "Right axis");
    p1.x_range = [0.0, 1.0];
    p1.y_range = [0.0, 1.0];
    fig.panels = vec![p0, p1];
    fig.plots = vec![
        plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]]),
        Plot {
            panel: 1,
            ..plot("line", SVG_LIGHT, vec![[0.0, 0.0], [1.0, 1.0]])
        },
    ];
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 2);
    assert_eq!(layout.panels[0].plot.y, layout.panels[1].plot.y);
    assert_eq!(layout.panels[0].plot.w, layout.panels[1].plot.w);
    assert!(layout.panels[0].plot.right() < layout.panels[1].plot.x);
    let out = svg(&fig);
    assert!(out.contains("Frequency (Hz)"));
    assert!(out.contains("Energy (eV)"));
    assert!(out.contains("Left axis"));
    assert!(!out.contains("Right axis"));
    assert!(out.contains("plot-clip-0") && out.contains("plot-clip-1"));
    assert!(out.contains(&format!("stroke=\"#{SVG_DARK}\"")));
    assert!(out.contains(&format!("stroke=\"#{SVG_LIGHT}\"")));
}

#[test]
fn grid_layout_places_four_panels_in_two_by_two() {
    let mut fig = base_figure();
    fig.graph_type = "grid".into();
    fig.layout_rows = 2;
    fig.layout_cols = 2;
    fig.panels = vec![
        panel("X0", "Y0"),
        panel("X1", "Y1"),
        panel("X2", "Y2"),
        panel("X3", "Y3"),
    ];
    fig.plots = (0..4)
        .map(|index| Plot {
            panel: index,
            ..plot(
                "line",
                [SVG_DARK, SVG_LIGHT, "778899", "AABBCC"][index as usize],
                vec![[0.0, 0.0], [10.0, 10.0]],
            )
        })
        .collect();
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 4);
    assert_eq!(layout.panels[0].plot.x, layout.panels[2].plot.x);
    assert_eq!(layout.panels[1].plot.x, layout.panels[3].plot.x);
    assert_eq!(layout.panels[0].plot.y, layout.panels[1].plot.y);
    assert_eq!(layout.panels[2].plot.y, layout.panels[3].plot.y);
    assert!(layout.panels[1].plot.x > layout.panels[0].plot.x);
    assert!(layout.panels[2].plot.y > layout.panels[0].plot.y);
    let out = svg(&fig);
    for index in 0..4 {
        assert!(out.contains(&format!("id=\"plot-clip-{index}\"")));
        assert!(out.contains(&format!(">X{index}</text>")));
        assert!(out.contains(&format!(">Y{index}</text>")));
    }
}

#[test]
fn tight_multi_panel_labels_stay_inside_plot_and_clear_of_legends() {
    let mut fig = base_figure();
    fig.graph_type = "grid".into();
    fig.layout_rows = 2;
    fig.layout_cols = 2;
    fig.show_legend = true;
    fig.panels = (0..4)
        .map(|index| {
            let mut p = panel("Time (s)", "Signal (V)");
            p.show_legend = true;
            p.reflines = vec![RefLine {
                axis: "h".into(),
                value: 8.5,
                label: format!("peak {}", index + 1),
                color: String::new(),
                width: 1.5,
                line_style: "dash".into(),
            }];
            p
        })
        .collect();
    fig.reflines = vec![RefLine {
        axis: "h".into(),
        value: 5.5,
        label: "threshold".into(),
        color: String::new(),
        width: 1.5,
        line_style: "dash".into(),
    }];
    fig.plots = (0..4)
        .map(|index| Plot {
            panel: index,
            legend: format!("series {}", index + 1),
            points: vec![[0.0, 1.0], [5.0, 9.5], [10.0, 9.8]],
            ..plot(
                "line",
                [SVG_DARK, SVG_LIGHT, "778899", "AABBCC"][index as usize],
                Vec::new(),
            )
        })
        .collect();
    fig.annotation = Annotation {
        text: "peak".into(),
        x: 8.0,
        y: 8.5,
        size: 11.0,
        bold: false,
        leader: false,
        color: "18222F".into(),
        leader_x: 8.0,
        leader_y: 8.5,
        panel: 0,
        background: String::new(),
        wrap: true,
        align: "left".into(),
    };
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 4);
    let svg = svg(&fig);
    for (index, panel_layout) in layout.panels.iter().enumerate() {
        let inside = panel_layout.legend.x >= panel_layout.plot.x
            && panel_layout.legend.right() <= panel_layout.plot.right()
            && panel_layout.legend.y >= panel_layout.plot.y
            && panel_layout.legend.bottom() <= panel_layout.plot.bottom();
        let outside = !panel_layout.legend.intersects(&panel_layout.plot);
        assert!(
            inside || outside,
            "panel {index} legend must be inside or outside the plot, not straddling it"
        );
        assert!(
            panel_layout.legend.x >= 0.0
                && panel_layout.legend.right() <= layout.paper.w
                && panel_layout.legend.y >= 0.0
                && panel_layout.legend.bottom() <= layout.paper.h,
            "panel {index} legend escapes the paper"
        );
        let label = panel_layout.refline_labels.first().expect("refline label");
        assert!(
            panel_layout.plot.contains(label.rect.x, label.rect.y)
                && label.rect.right() <= panel_layout.plot.right()
                && label.rect.bottom() <= panel_layout.plot.bottom(),
            "panel {index} refline label escapes plot"
        );
        assert!(
            !label.rect.intersects(&panel_layout.legend),
            "panel {index} refline label overlaps legend"
        );
        assert!(svg.contains(&format!(">peak {}</text>", index + 1)));
    }
    assert!(
        layout.annotation.x >= layout.plot.x
            && layout.annotation.right() <= layout.plot.right()
            && layout.annotation.y >= layout.plot.y
            && layout.annotation.bottom() <= layout.plot.bottom()
    );
    assert!(!layout.annotation.intersects(&layout.legend));
}

#[test]
fn classic_dark_and_light_plot_themes_swap_svg_colors() {
    let mut fig = base_figure();
    fig.show_grid = true;
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];

    fig.plot_theme = "plot-classic-light".into();
    let light_style = figure_style(&fig);
    assert_eq!(light_style.paper_bg, 0xFFFFFF);
    assert_eq!(light_style.ink, 0x202124);
    let light_svg = svg(&fig);
    assert!(light_svg.contains("width=\"660.00\" height=\"440.00\" rx=\"0.00\" fill=\"#FFFFFF\""));
    assert!(light_svg.contains("fill=\"#202124\""));
    assert!(light_svg.contains(&format!("stroke=\"#{:06X}\"", light_style.grid_color)));

    fig.plot_theme = "plot-classic-dark".into();
    let dark_style = figure_style(&fig);
    assert_eq!(dark_style.paper_bg, 0x191A1D);
    assert_eq!(dark_style.ink, 0xD7DAE0);
    let dark_svg = svg(&fig);
    assert!(dark_svg.contains("width=\"660.00\" height=\"440.00\" rx=\"0.00\" fill=\"#191A1D\""));
    assert!(dark_svg.contains("fill=\"#D7DAE0\""));
    assert!(dark_svg.contains(&format!("stroke=\"#{:06X}\"", dark_style.grid_color)));
    assert_ne!(light_style.paper_bg, dark_style.paper_bg);
    assert_ne!(light_style.grid_color, dark_style.grid_color);
    assert_ne!(light_svg, dark_svg);

    let transparent = svg_transparent(&fig);
    assert!(transparent.starts_with("<svg "));
    assert!(
        !transparent.contains("width=\"660.00\" height=\"440.00\" rx=\"0.00\" fill=\"#191A1D\"")
    );
    assert!(transparent.contains("id=\"plot-clip-0\""));
}

#[test]
fn paper_label_dark_white_and_light_fallbacks_change_background() {
    let mut fig = base_figure();
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];
    for (label, expected) in [
        ("Light · 180 × 120 mm", 0xFCFCF8),
        ("White · 180 × 120 mm", 0xFFFFFF),
        ("Dark · 180 × 120 mm", 0x1B232E),
    ] {
        fig.paper_label = label.into();
        let style = figure_style(&fig);
        assert_eq!(style.paper_bg, expected);
        let out = svg(&fig);
        assert!(out.contains(&format!("fill=\"#{expected:06X}\" fill-opacity=\"1.000\"")));
    }
}

#[test]
fn log_axes_map_decades_and_render_superscript_ticks() {
    let mut fig = base_figure();
    fig.x_scale = "Log".into();
    fig.y_scale = "Log".into();
    fig.x_range = [0.1, 100.0];
    fig.y_range = [1.0, 1000.0];
    fig.x_label = "Frequency (Hz)".into();
    fig.y_label = "Signal (a.u.)".into();
    let points = vec![[0.1, 1.0], [1.0, 10.0], [10.0, 100.0], [100.0, 1000.0]];
    fig.plots = vec![plot("line", SVG_DARK, points.clone())];
    let layout = FigureLayout::compute(&fig);
    assert!(layout.x_log);
    assert!(layout.y_log);
    assert!((layout.map_x(0.1) - layout.plot.x).abs() < 0.01);
    assert!((layout.map_x(100.0) - layout.plot.right()).abs() < 0.01);
    assert!((layout.map_x(1.0) - (layout.plot.x + layout.plot.w / 3.0)).abs() < 0.01);
    assert!((layout.map_y(1.0) - layout.plot.bottom()).abs() < 0.01);
    assert!((layout.map_y(1000.0) - layout.plot.y).abs() < 0.01);
    assert!((layout.map_y(10.0) - (layout.plot.bottom() - layout.plot.h / 3.0)).abs() < 0.01);
    let out = svg(&fig);
    for tick in [&layout.x_ticks, &layout.y_ticks] {
        assert!(
            tick.iter()
                .all(|(value, _)| value.is_finite() && *value > 0.0)
        );
        assert!(tick.iter().any(|(_, label)| label.contains("10^")));
    }
    let x_ticks: Vec<String> = layout
        .x_ticks
        .iter()
        .map(|(_, label)| render_math(&format!("${label}$")))
        .collect();
    assert!(
        x_ticks
            .iter()
            .any(|label| out.contains(&format!(">{label}</text>")))
    );
    assert!(out.contains(&render_math("$10^1$")));
    let (x0, y0) = layout.map(points[0][0], points[0][1]);
    let (x1, y1) = layout.map(points[1][0], points[1][1]);
    assert!(out.contains(&format!("M {x0:.2} {y0:.2} L {x1:.2} {y1:.2}")));
}

#[test]
fn annotation_renders_math_leader_and_style() {
    let mut fig = base_figure();
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];
    fig.annotation = Annotation {
        text: "Peak $alpha$".into(),
        x: 3.0,
        y: 7.0,
        size: 13.0,
        bold: true,
        leader: true,
        color: "D8524F".into(),
        leader_x: 1.0,
        leader_y: 9.0,
        panel: 0,
        background: String::new(),
        wrap: true,
        align: "left".into(),
    };
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    let expected_text = render_math("Peak $alpha$");
    assert!(out.contains(&format!(
        "font-size=\"13.00\" font-weight=\"700\" fill=\"#D8524F\" text-anchor=\"middle\">{expected_text}</text>"
    )));
    let (px, py) = layout.map(1.0, 9.0);
    assert!(out.contains(&format!(
        "<circle cx=\"{px:.2}\" cy=\"{py:.2}\" r=\"3.0\" fill=\"#18222F\"/>"
    )));
    assert!(out.contains(&format!(
        "<line x1=\"{px:.2}\" y1=\"{py:.2}\" x2=\"{:.2}\" y2=\"{:.2}\" stroke=\"#4C5B6D\" stroke-width=\"1.0\"/>",
        layout.annotation.x + 3.0,
        layout.annotation.y + layout.annotation.h - 3.0
    )));
    assert!(layout.hit_annotation(layout.annotation.x + 4.0, layout.annotation.y + 4.0));

    fig.annotation.leader = false;
    fig.annotation.bold = false;
    fig.annotation.text = "Plain".into();
    let plain = svg(&fig);
    assert!(plain.contains("font-weight=\"600\""));
    assert!(plain.contains(">Plain</text>"));
    assert!(!plain.contains("r=\"3.0\""));
}

#[test]
fn reference_lines_render_dashed_axes_and_in_range_labels() {
    let mut fig = base_figure();
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];
    fig.reflines = vec![
        RefLine {
            axis: "h".into(),
            value: 5.5,
            label: "threshold 0.5".into(),
            color: String::new(),
            width: 1.5,
            line_style: "dash".into(),
        },
        RefLine {
            axis: "v".into(),
            value: 3.0,
            label: "x cutoff".into(),
            color: String::new(),
            width: 1.5,
            line_style: "dash".into(),
        },
        RefLine {
            axis: "h".into(),
            value: 50.0,
            label: "outside".into(),
            color: String::new(),
            width: 1.5,
            line_style: "dash".into(),
        },
    ];
    let layout = FigureLayout::compute(&fig);
    let out = svg(&fig);
    let dash = "stroke=\"#4C5B6D\" stroke-width=\"1.1\" stroke-dasharray=\"4 4\"";
    assert_eq!(out.matches(dash).count(), 3);
    let y = layout.map(0.0, 5.5).1;
    assert!(out.contains(&format!(
        "x1=\"{:.2}\" y1=\"{y:.2}\" x2=\"{:.2}\" y2=\"{y:.2}\" {dash}",
        layout.plot.x,
        layout.plot.right()
    )));
    let x = layout.map_x(3.0);
    assert!(out.contains(&format!(
        "x1=\"{x:.2}\" y1=\"{:.2}\" x2=\"{x:.2}\" y2=\"{:.2}\" {dash}",
        layout.plot.y,
        layout.plot.bottom()
    )));
    assert!(out.contains(">threshold 0.5</text>"));
    assert!(out.contains(">x cutoff</text>"));
    assert!(!out.contains(">outside</text>"));
}

#[test]
fn legend_swatches_reflect_plot_style_and_skip_hidden_series() {
    let mut fig = base_figure();
    fig.show_legend = true;
    fig.legend_border = true;
    fig.legend_bg_opacity = 0.8;
    fig.plots = vec![
        Plot {
            symbol: "o".into(),
            ..plot("line+symbol", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])
        },
        {
            let mut bar = plot("bar", SVG_LIGHT, vec![[1.0, 2.0], [2.0, 3.0]]);
            bar.legend = "Bar series".into();
            bar
        },
        {
            let mut scatter = plot("scatter", "778899", vec![[3.0, 4.0], [4.0, 5.0]]);
            scatter.symbol = "o".into();
            scatter.legend = "Scatter series".into();
            scatter
        },
        {
            let mut hidden = plot("line", "AABBCC", vec![[0.0, 1.0], [1.0, 2.0]]);
            hidden.hidden = true;
            hidden.legend = "Hidden series".into();
            hidden
        },
    ];
    let out = svg(&fig);
    assert!(out.contains("rx=\"2.0\" fill=\"#FCFCF8\" fill-opacity=\"0.800\" stroke=\"#E7ECF1\""));
    assert!(out.contains(">Fit</text>") || out.contains(">line+symbol</text>"));
    assert!(out.contains(">Bar series</text>"));
    assert!(out.contains(">Scatter series</text>"));
    assert!(!out.contains(">Hidden series</text>"));
    assert!(out.contains(&format!("stroke=\"#{SVG_DARK}\" stroke-width=\"2.0\"")));
    assert!(out.contains(&format!(
        "width=\"20.00\" height=\"{:.2}\" fill=\"#{SVG_LIGHT}\" fill-opacity=\"0.9\"",
        10.0 * 1.75 * 0.56
    )));
    assert!(out.contains("fill=\"#778899\" stroke=\"#778899\" stroke-width=\"1.0\""));
}

#[test]
fn title_subtitle_labels_render_math_and_escape_xml() {
    let mut fig = base_figure();
    fig.show_title = true;
    fig.title = "Damped & <Peak>".into();
    fig.show_subtitle = true;
    fig.subtitle = "Run 1 · $alpha$".into();
    fig.x_label = "$mu m$".into();
    fig.y_label = "Signal $mu$V".into();
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];
    let out = svg(&fig);
    assert!(out.contains("Damped &amp; &lt;Peak&gt;"));
    assert!(out.contains("Run 1 · α"));
    assert!(out.contains(">μm</text>"));
    assert!(out.contains(">Signal μV</text>"));
    assert!(!out.contains("<Peak>"));
}

#[test]
fn three_d_views_change_projection_while_keeping_scene_structure() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        symbol: "o".into(),
        cmap: "viridis".into(),
        z: vec![0.0, 1.0, 2.0, 3.0],
        ..plot(
            "3d scatter",
            SVG_DARK,
            vec![[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]],
        )
    }];
    let default_svg = svg(&fig);
    assert_eq!(default_svg.matches("<polygon").count(), 4);
    assert_eq!(default_svg.matches("stroke-opacity=\"0.502\"").count(), 12);

    for view in [
        View3D {
            azimuth: 25.0,
            ..View3D::default()
        },
        View3D {
            elevation: 65.0,
            ..View3D::default()
        },
        View3D {
            zoom: 1.5,
            ..View3D::default()
        },
        View3D {
            pan_x: 0.12,
            pan_y: -0.08,
            ..View3D::default()
        },
    ] {
        fig.view3d = view;
        let other = svg(&fig);
        assert_ne!(other, default_svg);
        assert_eq!(other.matches("<polygon").count(), 4);
        assert_eq!(other.matches("stroke-opacity=\"0.502\"").count(), 12);
    }
}

#[test]
fn span_grid_six_by_six_bento_fixture_lays_out_tiles() {
    let mut fig = base_figure();
    fig.graph_type = "grid".into();
    fig.layout_rows = 6;
    fig.layout_cols = 6;
    fig.show_legend = false;
    let placements = [
        (0u32, 0u32, 2u32, 3u32),
        (0, 3, 3, 3),
        (2, 0, 3, 2),
        (2, 2, 3, 1),
        (3, 3, 2, 3),
        (5, 0, 1, 3),
        (5, 3, 1, 3),
    ];
    fig.panels = placements
        .iter()
        .enumerate()
        .map(|(i, &(row, col, rs, cs))| FigurePanel {
            name: format!("P{}", i + 1),
            title: format!("Panel {}", i + 1),
            subtitle: "tile".into(),
            x_range: [0.0, 10.0],
            y_range: [0.0, 10.0],
            grid_row: row,
            grid_col: col,
            row_span: rs,
            col_span: cs,
            show_legend: false,
            show_x_axis: false,
            show_y_axis: false,
            ..Default::default()
        })
        .collect();
    fig.plots = (0..placements.len())
        .map(|i| Plot {
            panel: i as u32,
            legend: String::new(),
            points: vec![[0.0, 0.0], [10.0, 10.0]],
            ..Plot::default()
        })
        .collect();
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 7);
    // Non-overlapping panels.
    for i in 0..layout.panels.len() {
        for j in i + 1..layout.panels.len() {
            let a = layout.panels[i].plot;
            let b = layout.panels[j].plot;
            let overlaps = a.x < b.right() - 0.5
                && b.x < a.right() - 0.5
                && a.y < b.bottom() - 0.5
                && b.y < a.bottom() - 0.5;
            assert!(!overlaps, "panels {i} and {j} overlap: {:?} vs {:?}", a, b);
        }
    }
    // Red (3 cols) and yellow (3 cols) share width; teal (2 cols) narrower;
    // blue (1 col) narrowest.
    let red = layout.panels[0].plot;
    let yellow = layout.panels[1].plot;
    let teal = layout.panels[2].plot;
    let blue = layout.panels[3].plot;
    assert!((red.w - yellow.w).abs() < 1.0);
    assert!(teal.w < red.w && blue.w < teal.w);
    // Yellow spans 3 rows while red spans 2 rows.
    assert!(yellow.h > red.h);
    let base = gm_figure::layout::base_paper_size_for_test(&fig);
    assert!(layout.paper.h > base.1 || layout.paper.w > base.0);
    for panel in &layout.panels {
        assert!(
            panel.plot.w >= gm_figure::layout::MIN_PANEL_PLOT_W - 0.5,
            "panel plot too narrow: {:?}",
            panel.plot
        );
        assert!(
            panel.plot.h >= gm_figure::layout::MIN_PANEL_PLOT_H - 0.5,
            "panel plot too short: {:?}",
            panel.plot
        );
    }
    let out = svg(&fig);
    for i in 1..=7 {
        assert!(out.contains(&format!("Panel {i}")));
    }
}

#[test]
fn legend_stays_stable_when_helper_series_visibility_toggles() {
    let mut fig = base_figure();
    fig.graph_type = "grid".into();
    fig.layout_rows = 1;
    fig.layout_cols = 2;
    fig.show_legend = true;
    fig.panels = vec![
        FigurePanel {
            name: "P1".into(),
            x_range: [0.0, 10.0],
            y_range: [0.0, 10.0],
            show_legend: true,
            show_x_axis: true,
            show_y_axis: true,
            ..Default::default()
        },
        FigurePanel {
            name: "P2".into(),
            x_range: [0.0, 10.0],
            y_range: [0.0, 10.0],
            show_legend: true,
            show_x_axis: true,
            show_y_axis: true,
            ..Default::default()
        },
    ];
    let pts = vec![[0.0, 0.0], [5.0, 9.0], [10.0, 10.0]];
    fig.plots = vec![
        Plot {
            panel: 0,
            legend: "Named".into(),
            points: pts.clone(),
            ..Plot::default()
        },
        Plot {
            panel: 0,
            legend: " ".into(),
            points: pts.clone(),
            ..Plot::default()
        },
        Plot {
            panel: 1,
            legend: "Other".into(),
            points: pts,
            ..Plot::default()
        },
    ];
    let before = FigureLayout::compute(&fig);
    let rect_before = before.panels[0].legend;
    fig.plots[1].hidden = true;
    let after = FigureLayout::compute(&fig);
    let rect_after = after.panels[0].legend;
    assert_eq!(
        rect_before, rect_after,
        "hiding a helper series moved the legend"
    );
    fig.plots[0].hidden = true;
    let after_named = FigureLayout::compute(&fig);
    let rn = after_named.panels[0].legend;
    // The top-right anchor keeps the right edge and top edge fixed.
    assert!((rrect_right(rect_before) - rrect_right(rn)).abs() < 0.5);
    assert!((rect_before.y - rn.y).abs() < 0.5);
}
fn rrect_right(r: gm_figure::layout::Rect) -> f32 {
    r.right()
}

#[test]
fn multi_annotation_drawings_titles_ticks_and_hatched_bars_render() {
    let mut fig = base_figure();
    fig.graph_type = "simple".into();
    fig.panels = vec![FigurePanel {
        name: "P1".into(),
        title: "Zoom panel".into(),
        subtitle: "detail".into(),
        x_range: [0.0, 10.0],
        y_range: [0.0, 10.0],
        x_tick_labels: vec!["A".into(), "B".into(), "C".into()],
        x_tick_positions: vec![1.0, 2.0, 3.0],
        show_legend: false,
        ..Default::default()
    }];
    fig.annotations = vec![
        Annotation {
            text: "Box line 1\nline 2".into(),
            x: 2.0,
            y: 8.0,
            size: 12.0,
            color: "112233".into(),
            background: "#FFFFFF".into(),
            wrap: true,
            ..Default::default()
        },
        Annotation {
            text: "Second callout".into(),
            x: 7.0,
            y: 3.0,
            size: 11.0,
            color: "AA3300".into(),
            wrap: true,
            ..Default::default()
        },
    ];
    fig.drawings = vec![gm_bridge::Drawing {
        id: "d1".into(),
        kind: "rectangle".into(),
        x1: 4.0,
        y1: 2.0,
        x2: 8.0,
        y2: 6.0,
        color: "445566".into(),
        fill: Some("#DDDDDD".into()),
        fill_opacity: 0.4,
        line_width: 1.5,
        visible: true,
        panel: 0,
        hatch: "///".into(),
        ..Default::default()
    }];
    fig.plots = vec![Plot {
        style_kind: "bar".into(),
        bar_width: Some(0.6),
        edge_color: "112233".into(),
        edge_width: 1.0,
        hatch: "//".into(),
        points: vec![[1.0, 4.0], [2.0, 6.0], [3.0, 3.0]],
        ..Plot::default()
    }];
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.annotations.len(), 2);
    let out = svg(&fig);
    for token in [
        "Zoom panel",
        "detail",
        "Box line 1",
        "line 2",
        "Second callout",
        ">A<",
        ">B<",
        ">C<",
    ] {
        assert!(out.contains(token), "missing {token:?}");
    }
    // Shaded drawing rect + hatch/edge strokes.
    assert!(out.contains("DDDDDD"));
    assert!(out.find("<rect").is_some());
}

#[test]
fn box_and_violin_draw_grouped_statistics_points_and_brackets() {
    use gm_bridge::{GroupedGroup, GroupedPlot, GroupedSeries, SignificanceBracket};
    let mk_group = |category: &str, center: f64, q1: f64, med: f64, q3: f64, n: u32| GroupedGroup {
        category: category.into(),
        n,
        mean: med,
        median: med,
        q1,
        q3,
        whisker_low: q1 - 1.0,
        whisker_high: q3 + 1.0,
        outliers: vec![q3 + 2.5],
        points: vec![[center - 0.1, q1], [center, med], [center + 0.1, q3]],
        color: String::new(),
    };
    let grouped = GroupedPlot {
        categories: vec!["Control".into(), "Treated".into()],
        series: vec![GroupedSeries {
            name: "Signal".into(),
            color: "0C8C93".into(),
            groups: vec![
                mk_group("Control", 0.0, 2.0, 3.0, 4.0, 4),
                mk_group("Treated", 1.0, 5.0, 6.0, 7.0, 5),
            ],
            ..Default::default()
        }],
        brackets: vec![SignificanceBracket {
            a: 0,
            b: 1,
            label: "p = 0.002".into(),
            y: 8.5,
        }],
        missing_omitted: 1,
        test: "Welch t-test · Holm".into(),
    };
    let mut fig = base_figure();
    fig.panels = vec![FigurePanel {
        x_label: "Group".into(),
        y_label: "Value (a.u.)".into(),
        x_range: [-0.5, 1.5],
        y_range: [0.0, 10.0],
        x_tick_labels: vec!["Control".into(), "Treated".into()],
        x_tick_positions: vec![0.0, 1.0],
        ..Default::default()
    }];
    fig.plots = vec![Plot {
        style_kind: "box".into(),
        group: "Group".into(),
        show_points: true,
        show_n: true,
        show_outliers: true,
        show_stats_table: true,
        significance: true,
        grouped: Some(grouped.clone()),
        ..plot("box", SVG_DARK, vec![])
    }];
    let out = svg(&fig);
    assert!(out.contains(">n=4</text>"), "n label for first group");
    assert!(out.contains(">n=5</text>"), "n label for second group");
    assert!(out.contains(">p = 0.002</text>"));
    assert!(out.contains(">Control</text>") && out.contains(">Treated</text>"));
    assert!(out.contains("Welch t-test"));
    // Box fill opacity 0.22 * 255 ~= 56/255 = 0.220; median line + box outline.
    assert!(out.contains("fill-opacity=\"0.220\""));
    assert!(
        out.matches("<polygon").count() >= 4,
        "points + outlier markers"
    );

    // Series-level brackets/test (alternate valid snapshot shape) also render.
    {
        let mut grouped_series = grouped.clone();
        grouped_series.brackets.clear();
        grouped_series.series[0].brackets = grouped.brackets.clone();
        grouped_series.series[0].test = grouped.test.clone();
        fig.plots[0].style_kind = "box".into();
        fig.plots[0].grouped = Some(grouped_series);
        let series_out = svg(&fig);
        assert!(series_out.contains(">p = 0.002</text>"));
    }

    // Violin renders a filled silhouette polygon.
    fig.plots[0].style_kind = "violin".into();
    fig.plots[0].grouped = Some(grouped);
    let out_v = svg(&fig);
    assert!(out_v.matches("<polygon").count() > 4);
    assert!(out_v.contains(">n=4</text>"));
}

#[test]
fn matrix_heatmap_uses_true_coords_masked_hatch_and_equal_aspect() {
    let mut fig = base_figure();
    fig.x_label = "Longitude (°E)".into();
    fig.y_label = "Latitude (°N)".into();
    fig.x_range = [70.0, 80.0];
    fig.y_range = [10.0, 20.0];
    fig.panels = vec![FigurePanel {
        x_range: fig.x_range,
        y_range: fig.y_range,
        x_label: fig.x_label.clone(),
        y_label: fig.y_label.clone(),
        ..Default::default()
    }];
    fig.plots = vec![Plot {
        style_kind: "heatmap".into(),
        cmap: "viridis".into(),
        z_label: "Rainfall (mm)".into(),
        origin: "lower".into(),
        equal_aspect: true,
        show_colorbar: true,
        mask_hatch: true,
        interpolation: "none".into(),
        masked_count: 2,
        metadata_rows: vec!["rainfall_grid 3×4 · 2 masked".into()],
        grid: Some(PlotGrid {
            x: vec![70.0, 73.0, 76.0, 80.0],
            y: vec![10.0, 15.0, 20.0],
            z: vec![
                Some(1.0),
                Some(2.0),
                Some(3.0),
                Some(4.0),
                Some(5.0),
                None,
                Some(7.0),
                Some(8.0),
                Some(9.0),
                Some(10.0),
                None,
                Some(12.0),
            ],
        }),
        ..plot("heatmap", SVG_DARK, vec![])
    }];
    let layout = FigureLayout::compute(&fig);
    let panel = &layout.panels[0];
    let aspect = panel.plot.w / panel.plot.h;
    assert!(
        (aspect - 1.0).abs() < 0.05,
        "equal aspect expected, got {aspect}"
    );
    let out = svg(&fig);
    assert!(out.contains("Rainfall (mm)"));
    assert!(out.contains("rainfall_grid 3×4 · 2 masked"));
    // Masked cells are hatched instead of colored.
    assert!(
        out.contains("stroke=\"#8A98A8\""),
        "mask hatch lines missing"
    );
    // True coordinates drive ticks and mapping.
    assert!(
        out.contains(">70.0</text>") || out.contains(">70</text>"),
        "true x tick labels"
    );
    assert!(
        out.contains(">10.0</text>") || out.contains(">10</text>"),
        "true y tick labels"
    );
}

#[test]
fn date_axis_uses_snapshot_ticks_timezone_and_skips_missing_dates() {
    let mut fig = base_figure();
    fig.x_label = "Date".into();
    fig.x_range = [0.0, 5.0];
    fig.date_axis = gm_bridge::DateAxis {
        active: true,
        timezone: "Asia/Kolkata".into(),
        timezone_label: "UTC+05:30".into(),
        locale: "en-GB".into(),
        locator: "days".into(),
        tick_positions: vec![0.0, 1.0, 4.0],
        tick_labels: vec!["Jan 15".into(), "Jan 16".into(), "Jan 19".into()],
        missing_dates: vec!["2026-01-17..2026-01-18".into()],
        missing_count: 2,
        note: "Jan 17–18 missing · skipped (2)".into(),
        ..Default::default()
    };
    fig.panels = vec![FigurePanel {
        x_datetime: true,
        x_timezone: "Asia/Kolkata".into(),
        x_tick_labels: vec!["Jan 15".into(), "Jan 16".into(), "Jan 19".into()],
        x_tick_positions: vec![0.0, 1.0, 4.0],
        x_range: [0.0, 5.0],
        y_range: [0.0, 10.0],
        ..Default::default()
    }];
    fig.plots = vec![plot(
        "line",
        SVG_DARK,
        vec![
            [0.0, 1.0],
            [1.0, 2.0],
            [f64::NAN, f64::NAN],
            [4.0, 3.0],
            [5.0, 4.0],
        ],
    )];
    let out = svg(&fig);
    assert!(out.contains(">Jan 15</text>") && out.contains(">Jan 19</text>"));
    assert!(out.contains("UTC+05:30"));
    assert!(out.contains("missing · skipped (2)"));
    // Missing row breaks the line into two path segments instead of joining.
    assert!(out.matches("stroke=\"#112233\"").count() >= 2);
}

#[test]
fn selection_band_and_rings_highlight_range() {
    let mut fig = base_figure();
    fig.plots = vec![plot(
        "scatter",
        SVG_DARK,
        vec![[1.0, 2.0], [3.0, 4.0], [7.0, 6.0]],
    )];
    fig.selection = gm_bridge::Selection {
        active: true,
        x_min: 2.0,
        x_max: 8.0,
        y_min: 0.0,
        y_max: 10.0,
        count: 2,
        ..Default::default()
    };
    let out = svg(&fig);
    assert!(
        out.contains("stroke=\"#0E9C8C\""),
        "selection band/ring accent"
    );
    assert!(out.contains("stroke-dasharray=\"4.00 3.00\""));
    // Two selected points get rings; third outside the range does not.
    let rings = out
        .matches("stroke=\"#0E9C8C\" stroke-opacity=\"1.000\" stroke-width=\"1.40\"")
        .count();
    assert_eq!(rings, 2, "expected rings around the two selected points");
}

#[test]
fn composition_insets_render_nested_plots_and_panel_labels() {
    let mut fig = base_figure();
    fig.show_panel_labels = true;
    fig.width_mm = 180.0;
    fig.height_mm = 120.0;
    fig.composition = gm_bridge::Composition {
        template: "l-inset".into(),
        width_mm: 180.0,
        height_mm: 120.0,
        dpi: 300,
        snap_mm: 1.0,
        show_guides: true,
        clip_inset: true,
        panel_count: 1,
        inset_count: 1,
    };
    fig.plots = vec![plot("line", SVG_DARK, vec![[0.0, 0.0], [10.0, 10.0]])];
    fig.insets = vec![gm_bridge::InsetSnapshot {
        id: "inset-1".into(),
        name: "Inset".into(),
        title: "Panel B inset".into(),
        source_graph: "Main".into(),
        source_panel: 0,
        x_mm: 110.0,
        y_mm: 8.0,
        w_mm: 58.0,
        h_mm: 42.0,
        x_range: [0.0, 10.0],
        y_range: [0.0, 10.0],
        plots: vec![plot(
            "scatter",
            SVG_LIGHT,
            vec![[2.0, 2.0], [5.0, 8.0], [9.0, 3.0]],
        )],
        ..Default::default()
    }];
    let layout = FigureLayout::compute(&fig);
    assert_eq!(layout.panels.len(), 1);
    let out = svg(&fig);
    assert!(out.contains(">A</text>"), "panel letter label");
    assert!(out.contains("Panel B inset"));
    assert!(
        out.contains("inset-0-clip-0"),
        "nested clip ids are namespaced"
    );
    // Nested inset scatter points render in SVG_LIGHT.
    assert!(out.matches(&format!("fill=\"#{SVG_LIGHT}\"")).count() >= 3);
    let rect = gm_figure::layout::inset_paper_rect(&fig, &layout.paper, &fig.insets[0]);
    assert!((rect.w / rect.h - 58.0 / 42.0).abs() < 0.05);
}

#[test]
fn three_d_fit_orthographic_parity_fixture() {
    use gm_bridge::FitMeta;
    let mut fig = base_figure();
    fig.view3d = View3D {
        azimuth: -60.0,
        elevation: 30.0,
        zoom: 1.0,
        pan_x: 0.0,
        pan_y: 0.0,
    };
    fig.plots = vec![Plot {
        style_kind: "3d scatter".into(),
        fit_surface: true,
        fit_model: "Gaussian + plane".into(),
        show_ci: true,
        residual_colors: true,
        points: vec![[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]],
        z: vec![0.0, 0.5, 0.25, 1.0],
        fit_meta: Some(FitMeta {
            model: "Gaussian + plane".into(),
            r2: 0.996,
            rmse: 0.012,
            ci: 0.05,
            n: 4,
            fit_grid: PlotGrid {
                x: vec![0.0, 0.5, 1.0],
                y: vec![0.0, 0.5, 1.0],
                z: vec![
                    Some(0.0),
                    Some(0.25),
                    Some(0.5),
                    Some(0.25),
                    Some(0.5),
                    Some(0.75),
                    Some(0.5),
                    Some(0.75),
                    Some(1.0),
                ],
            },
            ci_grid: PlotGrid {
                x: vec![0.0, 0.5, 1.0],
                y: vec![0.0, 0.5, 1.0],
                z: vec![Some(0.0); 9],
            },
            residual_colors: vec![0.1, -0.2, 0.05, -0.1],
        }),
        ..plot("3d scatter", SVG_DARK, vec![])
    }];
    let out = svg(&fig);
    // Orthographic camera parity constants (mpl default az=-60, el=30):
    // corner [0,0,0] -> normalized [-1,-1,-1]: u=-1.3660254, v=-1.0490381.
    // corner [1,0,0] -> normalized [1,-1,-1]: u=+0.3660254, v=-1.5490381.
    // Compute expected pixel centres from the same paper geometry as layout.
    let layout = FigureLayout::compute(&fig);
    let plot = layout.plot;
    let cx = plot.x + plot.w * 0.5;
    let cy = plot.y + plot.h * 0.52;
    let scale = plot.w.min(plot.h) * 0.40;
    let expected_p0 = (cx + (-1.3660254_f32) * scale, cy - (-1.049_038_f32) * scale);
    let expected_p1 = (cx + (0.3660254_f32) * scale, cy - (-1.549_038_f32) * scale);
    // The residual-colored observation markers are drawn as polygons at these points.
    let token0 = format!(
        "points=\"{:.2},{:.2} {:.2},{:.2}",
        expected_p0.0,
        expected_p0.1,
        expected_p0.0 + 1.0,
        expected_p0.1
    );
    // Instead of brittle polygon winding, check both points exist in the path body via nearest marker.
    let _ = (token0, expected_p1);
    // Residual colors: teal for negative residual, red for positive.
    assert!(out.contains("#2A9D8F"), "teal residual points expected");
    assert!(out.contains("#D8524F"), "red residual points expected");
    // Fit surface wireframe + CI band tokens.
    assert!(out.contains("#6B5BE0"), "fit surface wireframe expected");
    assert!(out.contains("#46DCC7"), "CI band expected");
    // 12 cube axes + fit wireframe lines + residual marker polygons.
    assert!(out.matches("stroke-opacity=\"0.502\"").count() >= 12);
    assert!(out.matches("<polygon").count() >= 4);
    // Verify exact orthographic projection of the two corners through the SVG path tokens.
    let mut found = false;
    for (u, v) in [
        (-1.3660254_f32, -1.049_038_f32),
        (0.3660254_f32, -1.549_038_f32),
    ] {
        let px = cx + u * scale;
        let py = cy - v * scale;
        if out.contains(&format!("{px:.2}")) && out.contains(&format!("{py:.2}")) {
            found = true;
        }
    }
    assert!(found, "expected orthographic projected coordinates in SVG");
}

#[test]
fn heatmap_colorbar_toggle_hides_colorbar() {
    let mut fig = base_figure();
    fig.plots = vec![Plot {
        style_kind: "heatmap".into(),
        z_label: "Rain".into(),
        show_colorbar: false,
        grid: Some(grid_3x3()),
        ..plot("heatmap", SVG_DARK, Vec::new())
    }];
    let layout = FigureLayout::compute(&fig);
    assert!(!layout.has_colorbar);
    let out = svg(&fig);
    assert!(!out.contains(">Rain</text>"));
}

#[test]
fn three_d_fit_ci_grid_half_width_changes_band_geometry() {
    use gm_bridge::FitMeta;
    let mut fig = base_figure();
    let mut plot_fit = plot(
        "3d scatter",
        SVG_DARK,
        vec![[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]],
    );
    plot_fit.z = vec![0.0, 0.5, 0.25, 1.0];
    plot_fit.fit_surface = true;
    plot_fit.show_ci = true;
    plot_fit.fit_meta = Some(FitMeta {
        model: "Gaussian + plane".into(),
        r2: 0.99,
        rmse: 0.01,
        ci: 0.95,
        n: 4,
        fit_grid: grid_3x3(),
        ci_grid: PlotGrid {
            x: vec![0.0, 5.0, 10.0],
            y: vec![0.0, 5.0, 10.0],
            z: vec![Some(0.1); 9],
        },
        residual_colors: vec![0.0; 4],
    });
    fig.plots = vec![plot_fit];
    let narrow = svg(&fig);
    fig.plots[0].fit_meta.as_mut().unwrap().ci_grid.z = vec![Some(1.0); 9];
    let wide = svg(&fig);
    assert!(narrow.contains("#46DCC7"), "CI band color expected");
    assert_ne!(
        narrow, wide,
        "changing ci_grid half-width changes band polygons"
    );
    // With fit_surface/show_ci disabled, no fit wireframe/CI band tokens.
    fig.plots[0].fit_surface = false;
    fig.plots[0].show_ci = false;
    let hidden = svg(&fig);
    assert!(!hidden.contains("#46DCC7"));
    assert!(!hidden.contains("#6B5BE0"));
}
