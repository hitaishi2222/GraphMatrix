//! Publication-paper figure scene renderer.

use gm_ui::px;
use gpui::{
    Background, Bounds, ContentMask, FontWeight, Hsla, IntoElement, ParentElement, PathBuilder,
    Pixels, Point, Styled, Window, canvas, div, point, rgb, rgba, size, svg,
};

use gm_bridge::{Figure, Plot};
use gm_ui::{FONT_MONO, FONT_SANS, Theme};

use crate::layout::{
    FigureLayout, PanelLayout, Rect, figure_font_name, figure_style, legend_metrics_cols,
    line_style_dashes, uses_panels,
};
use crate::marker::{MarkerShape, marker_is_solid, marker_polygon, marker_segments, marker_shape};
use crate::marks::{Mark, build_panel_marks, cmap_color, panel_is_3d, scene_texts};
use crate::math::{render_math, render_tick_label};

#[derive(Clone, Debug)]
pub struct FigureRenderOptions {
    pub selected: bool,
    pub show_readout: bool,
    pub editing: bool,
    pub edit_text: Option<String>,
    pub handle_labels: bool,
    pub page_scale: f32,
    pub transparent: bool,
}

impl Default for FigureRenderOptions {
    fn default() -> Self {
        Self {
            selected: true,
            show_readout: false,
            editing: false,
            edit_text: None,
            handle_labels: false,
            page_scale: 1.0,
            transparent: false,
        }
    }
}

fn hex(value: &str, fallback: u32) -> u32 {
    u32::from_str_radix(value.trim_start_matches('#'), 16).unwrap_or(fallback)
}

fn figure_font(font: &str) -> String {
    figure_font_name(font)
}

fn alpha(hex_color: u32, a: u8) -> gpui::Rgba {
    rgba((hex_color << 8) | a as u32)
}

fn point_at(origin: Point<Pixels>, x: f32, y: f32) -> Point<Pixels> {
    point(origin.x + px(x), origin.y + px(y))
}

fn stroke_line(
    window: &mut Window,
    origin: Point<Pixels>,
    a: (f32, f32),
    b: (f32, f32),
    width: f32,
    color: impl Into<Background>,
) {
    let mut builder = PathBuilder::stroke(px(width));
    builder.move_to(point_at(origin, a.0, a.1));
    builder.line_to(point_at(origin, b.0, b.1));
    if let Ok(path) = builder.build() {
        window.paint_path(path, color);
    }
}

fn stroke_dashed(
    window: &mut Window,
    origin: Point<Pixels>,
    a: (f32, f32),
    b: (f32, f32),
    width: f32,
    dash: &[Pixels],
    color: impl Into<Background>,
) {
    let mut builder = PathBuilder::stroke(px(width)).dash_array(dash);
    builder.move_to(point_at(origin, a.0, a.1));
    builder.line_to(point_at(origin, b.0, b.1));
    if let Ok(path) = builder.build() {
        window.paint_path(path, color);
    }
}

fn stroke_ring(
    window: &mut Window,
    origin: Point<Pixels>,
    center: (f32, f32),
    radius: f32,
    width: f32,
    color: impl Into<Background>,
) {
    let segments = 24usize;
    let mut builder = PathBuilder::stroke(px(width));
    for i in 0..=segments {
        let angle = i as f32 / segments as f32 * std::f32::consts::TAU;
        let x = center.0 + radius * angle.cos();
        let y = center.1 + radius * angle.sin();
        if i == 0 {
            builder.move_to(point_at(origin, x, y));
        } else {
            builder.line_to(point_at(origin, x, y));
        }
    }
    if let Ok(path) = builder.build() {
        window.paint_path(path, color);
    }
}

fn stroke_polyline(
    window: &mut Window,
    origin: Point<Pixels>,
    points: &[(f32, f32)],
    width: f32,
    color: impl Into<Background>,
) {
    stroke_polyline_styled(window, origin, points, width, None, color);
}

fn stroke_polyline_styled(
    window: &mut Window,
    origin: Point<Pixels>,
    points: &[(f32, f32)],
    width: f32,
    dashes: Option<&[f32]>,
    color: impl Into<Background>,
) {
    if points.len() < 2 {
        return;
    }
    let mut builder = PathBuilder::stroke(px(width));
    if let Some(dash) = dashes {
        let pattern: Vec<Pixels> = dash.iter().map(|v| px(*v)).collect();
        builder = builder.dash_array(&pattern);
    }
    builder.move_to(point_at(origin, points[0].0, points[0].1));
    for p in &points[1..] {
        builder.line_to(point_at(origin, p.0, p.1));
    }
    if let Ok(path) = builder.build() {
        window.paint_path(path, color);
    }
}

fn paint_mark(window: &mut Window, origin: Point<Pixels>, mark: Mark) {
    match mark {
        Mark::Polyline(poly) => {
            stroke_polyline_styled(
                window,
                origin,
                &poly.pts,
                poly.width,
                poly.dashes.as_deref(),
                alpha(poly.color, poly.alpha),
            );
        }
        Mark::Polygon(poly) => {
            if poly.pts.len() < 3 {
                return;
            }
            let mut builder = PathBuilder::fill();
            builder.move_to(point_at(origin, poly.pts[0].0, poly.pts[0].1));
            for p in &poly.pts[1..] {
                builder.line_to(point_at(origin, p.0, p.1));
            }
            builder.close();
            if let Ok(path) = builder.build() {
                window.paint_path(path, alpha(poly.color, poly.alpha));
            }
        }
        Mark::Rect(rect) => {
            if rect.w <= 0.0 || rect.h <= 0.0 {
                return;
            }
            let bounds = Bounds {
                origin: point_at(origin, rect.x, rect.y),
                size: size(px(rect.w), px(rect.h)),
            };
            window.paint_quad(gpui::fill(bounds, alpha(rect.color, rect.alpha)));
        }
        Mark::Marker(marker) => {
            paint_marker_at(
                window,
                point_at(origin, marker.x, marker.y),
                px(marker.radius),
                marker.shape,
                rgb(marker.stroke),
                rgb(marker.fill),
                px(marker.stroke_width),
            );
        }
    }
}

/// Paint a marker centered at `center` in absolute window pixels.
pub fn paint_marker_at(
    window: &mut Window,
    center: Point<Pixels>,
    radius: Pixels,
    shape: MarkerShape,
    color: gpui::Rgba,
    fill: gpui::Rgba,
    stroke_w: Pixels,
) {
    // `center`, `radius` and `stroke_w` are already window pixels.
    let cx = center.x.to_f64() as f32;
    let cy = center.y.to_f64() as f32;
    let r = radius.to_f64().max(1.0) as f32;
    let line_segments = marker_segments(shape, cx, cy, r);
    if let Some(segments) = line_segments {
        for (a, b) in segments {
            let mut builder = PathBuilder::stroke(stroke_w);
            builder.move_to(point(gpui::px(a.0), gpui::px(a.1)));
            builder.line_to(point(gpui::px(b.0), gpui::px(b.1)));
            if let Ok(path) = builder.build() {
                window.paint_path(path, color);
            }
        }
        return;
    }
    let pts = marker_polygon(shape, cx, cy, r);
    let poly_fill = if marker_is_solid(shape) { color } else { fill };
    let mut fill_builder = PathBuilder::fill();
    for (i, (x, y)) in pts.iter().enumerate() {
        if i == 0 {
            fill_builder.move_to(point(gpui::px(*x), gpui::px(*y)));
        } else {
            fill_builder.line_to(point(gpui::px(*x), gpui::px(*y)));
        }
    }
    fill_builder.close();
    if let Ok(path) = fill_builder.build() {
        window.paint_path(path, poly_fill);
    }
    let mut stroke_builder = PathBuilder::stroke(stroke_w);
    for (i, (x, y)) in pts.iter().enumerate() {
        if i == 0 {
            stroke_builder.move_to(point(gpui::px(*x), gpui::px(*y)));
        } else {
            stroke_builder.line_to(point(gpui::px(*x), gpui::px(*y)));
        }
    }
    stroke_builder.close();
    if let Ok(path) = stroke_builder.build() {
        window.paint_path(path, color);
    }
}

/// Paint a marker filling `bounds` (used by the inspector legend previews).
pub fn paint_marker_in_bounds(
    bounds: Bounds<Pixels>,
    shape: MarkerShape,
    color: gpui::Rgba,
    fill: gpui::Rgba,
    width: f32,
    window: &mut Window,
) {
    let scale = gm_ui::ui_scale();
    let w = bounds.size.width.to_f64() as f32 / scale;
    let h = bounds.size.height.to_f64() as f32 / scale;
    let center = point(bounds.origin.x + px(w * 0.5), bounds.origin.y + px(h * 0.5));
    let radius = px(w.min(h) * 0.34);
    paint_marker_at(window, center, radius, shape, color, fill, px(width));
}

#[allow(dead_code)]
fn area_fill_enabled(plot: &Plot) -> bool {
    !plot.hidden && (plot.fill || plot.style_kind == "area")
}

fn plot_marker_shape(entry_symbol: bool, plot: Option<&Plot>) -> Option<MarkerShape> {
    plot.and_then(|p| marker_shape(&p.symbol))
        .or(if entry_symbol {
            Some(MarkerShape::Circle)
        } else {
            None
        })
}

fn hover_in_view(fig: &Figure) -> bool {
    fig.hover.active
        && fig.hover.x >= fig.x_range[0]
        && fig.hover.x <= fig.x_range[1]
        && fig.hover.y >= fig.y_range[0]
        && fig.hover.y <= fig.y_range[1]
}

fn panel_figure(fig: &Figure, panel_index: usize, multi: bool) -> Figure {
    let mut out = fig.clone();
    if multi {
        if let Some(meta) = fig.panels.get(panel_index) {
            out.x_label = meta.x_label.clone();
            out.y_label = meta.y_label.clone();
            out.y2_label = meta.y2_label.clone();
            out.x_scale = meta.x_scale.clone();
            out.y_scale = meta.y_scale.clone();
            out.x_range = meta.x_range;
            out.y_range = meta.y_range;
            out.show_x_axis = meta.show_x_axis;
            out.show_y_axis = meta.show_y_axis;
            out.show_legend = meta.show_legend;
            out.reflines = meta.reflines.clone();
        }
    } else if out.y2_label.trim().is_empty()
        && let Some(meta) = fig.panels.get(panel_index)
    {
        out.y2_label = meta.y2_label.clone();
    }
    if multi {
        out.plots = fig
            .plots
            .iter()
            .filter(|p| p.panel as usize == panel_index)
            .cloned()
            .collect();
        out.drawings = fig
            .drawings
            .iter()
            .filter(|d| d.panel as usize == panel_index)
            .cloned()
            .collect();
        out.annotation.leader = out.annotation.leader && panel_index == 0;
        out.hover.active = out.hover.active && panel_index == 0;
    }
    if multi && fig.graph_type.eq_ignore_ascii_case("x-twin") && panel_index > 0 {
        out.y_label.clear();
    }
    if fig.graph_type.eq_ignore_ascii_case("stack-line") {
        out.y_label.clear();
    }
    out
}

fn panel_layout(layout: &FigureLayout, panel: &PanelLayout) -> FigureLayout {
    let mut out = layout.clone();
    out.plot = panel.plot;
    out.x_label = panel.x_label;
    out.y_label = panel.y_label;
    out.x_range = panel.x_range;
    out.y_range = panel.y_range;
    out.y2_range = panel.y2_range;
    out.x_log = panel.x_log;
    out.y_log = panel.y_log;
    out.y2_log = panel.y2_log;
    out.x_ticks = panel.x_ticks.clone();
    out.y_ticks = panel.y_ticks.clone();
    out.y2_ticks = panel.y2_ticks.clone();
    out.has_y2 = panel.has_y2;
    out.has_colorbar = panel.has_colorbar;
    out.colorbar = panel.colorbar;
    out.colorbar_range = panel.colorbar_range;
    out.colorbar_cmap = panel.colorbar_cmap.clone();
    out.colorbar_label = panel.colorbar_label.clone();
    out
}

fn paint_panels(
    origin: Point<Pixels>,
    fig: &Figure,
    layout: &FigureLayout,
    opts: &FigureRenderOptions,
    scale: f32,
    window: &mut Window,
) {
    let multi = uses_panels(fig);
    for (index, panel) in layout.panels.iter().enumerate() {
        let fig_for_panel = panel_figure(fig, index, multi);
        let layout_for_panel = panel_layout(layout, panel);
        paint_plot(
            origin,
            &fig_for_panel,
            &layout_for_panel,
            opts,
            scale,
            window,
        );
    }
}

fn inset_synthetic_figure(fig: &Figure, inset: &gm_bridge::InsetSnapshot) -> Figure {
    let mut out = fig.clone();
    out.id = inset.id.clone();
    out.name = inset.name.clone();
    out.title = inset.title.clone();
    out.subtitle = String::new();
    out.show_title = false;
    out.show_subtitle = false;
    out.graph_type = "simple".into();
    out.layout_rows = 1;
    out.layout_cols = 1;
    out.panels.clear();
    out.annotations.clear();
    out.annotation.text.clear();
    out.drawings.clear();
    out.reflines.clear();
    out.legend.clear();
    out.insets.clear();
    out.composition = gm_bridge::Composition {
        width_mm: inset.w_mm,
        height_mm: inset.h_mm,
        ..Default::default()
    };
    out.show_panel_labels = false;
    out.selection = Default::default();
    out.show_x_axis = inset.show_axes;
    out.show_y_axis = inset.show_axes;
    out.show_legend = inset.show_legend;
    out.show_grid = false;
    out.width_mm = inset.w_mm.max(1.0);
    out.height_mm = inset.h_mm.max(1.0);
    out.x_range = if inset.x_range[1] != inset.x_range[0] {
        inset.x_range
    } else {
        fig.x_range
    };
    out.y_range = if inset.y_range[1] != inset.y_range[0] {
        inset.y_range
    } else {
        fig.y_range
    };
    out.x_label = inset.title.clone();
    out.y_label = String::new();
    out.y2_label.clear();
    out.plots = inset
        .plots
        .iter()
        .cloned()
        .map(|mut p| {
            p.panel = 0;
            p
        })
        .collect();
    out
}

fn paint_insets(
    origin: Point<Pixels>,
    fig: &Figure,
    layout: &FigureLayout,
    opts: &FigureRenderOptions,
    scale: f32,
    window: &mut Window,
) {
    if fig.insets.is_empty() {
        return;
    }
    let z = scale.clamp(0.1, 8.0);
    let paper_unscaled = Rect::new(
        layout.paper.x / z,
        layout.paper.y / z,
        layout.paper.w / z,
        layout.paper.h / z,
    );
    for inset in &fig.insets {
        let base_rect = crate::layout::inset_paper_rect(fig, &paper_unscaled, inset);
        let rect = Rect::new(
            base_rect.x * z,
            base_rect.y * z,
            base_rect.w * z,
            base_rect.h * z,
        );
        if rect.w <= 1.0 || rect.h <= 1.0 {
            continue;
        }
        let synthetic = inset_synthetic_figure(fig, inset);
        let style = figure_style(&synthetic);
        let syn_layout = FigureLayout::compute(&synthetic);
        if syn_layout.panels.is_empty() {
            continue;
        }
        let inset_scale = rect.w / syn_layout.paper.w.max(1.0);
        let scaled = syn_layout.scaled(inset_scale);
        let panel = scaled.panels[0].clone();
        let mut panel_fig = panel_figure(&synthetic, 0, false);
        panel_fig.plots = synthetic.plots.clone();
        let panel_layout = panel_layout(&scaled, &panel);
        let inner_opts = FigureRenderOptions {
            selected: false,
            show_readout: false,
            editing: false,
            edit_text: None,
            handle_labels: false,
            page_scale: opts.page_scale,
            transparent: false,
        };
        let inset_origin = point_at(origin, rect.x, rect.y);
        let clip_bounds = Bounds {
            origin: inset_origin,
            size: size(px(rect.w), px(rect.h)),
        };
        window.with_content_mask(
            Some(ContentMask {
                bounds: clip_bounds,
            }),
            |window| {
                let bg = Bounds {
                    origin: inset_origin,
                    size: size(px(rect.w), px(rect.h)),
                };
                window.paint_quad(gpui::fill(bg, rgb(style.paper_bg)));
                paint_plot(
                    inset_origin,
                    &panel_fig,
                    &panel_layout,
                    &inner_opts,
                    inset_scale,
                    window,
                );
            },
        );
        // Inset frame / guide.
        let frame = rgb(if fig.composition.show_guides || inset.show_axes {
            style.ink_secondary
        } else {
            style.grid_color
        });
        let x0 = rect.x;
        let y0 = rect.y;
        let x1 = rect.right();
        let y1 = rect.bottom();
        stroke_line(window, origin, (x0, y0), (x1, y0), 0.9 * z, frame);
        stroke_line(window, origin, (x1, y0), (x1, y1), 0.9 * z, frame);
        stroke_line(window, origin, (x1, y1), (x0, y1), 0.9 * z, frame);
        stroke_line(window, origin, (x0, y1), (x0, y0), 0.9 * z, frame);
    }
}

fn paint_plot(
    origin: Point<Pixels>,
    fig: &Figure,
    layout: &FigureLayout,
    opts: &FigureRenderOptions,
    scale: f32,
    window: &mut Window,
) {
    let z = scale.clamp(0.1, 8.0);
    let plot = layout.plot;
    let style = figure_style(fig);
    let grid = rgb(style.grid_color);
    let axis_color = hex(&fig.axis_color, style.ink);
    let spine = rgb(axis_color);
    let axis_width = (fig.axis_width.clamp(0.2, 20.0) as f32).max(0.2);
    let tick_direction = fig.tick_direction.to_ascii_lowercase();
    let hover_line = rgb(style.ink_secondary);
    let line_scale = style.line_scale.max(0.5);
    let hover_visible = opts.show_readout && hover_in_view(fig);
    let is_3d = panel_is_3d(fig);

    let plot_bounds = Bounds {
        origin: point_at(origin, plot.x, plot.y),
        size: size(px(plot.w), px(plot.h)),
    };
    window.with_content_mask(
        Some(ContentMask {
            bounds: plot_bounds,
        }),
        |window| {
            // Grid lines follow the active axis ticks so zoom/pan stays readable.
            if fig.show_grid && !is_3d {
                if fig.show_x_axis {
                    for (value, _) in &layout.x_ticks {
                        let x = layout.map_x(*value);
                        stroke_line(
                            window,
                            origin,
                            (x, plot.y),
                            (x, plot.bottom()),
                            1.0 * z,
                            grid,
                        );
                    }
                }
                if fig.show_y_axis {
                    for (value, _) in &layout.y_ticks {
                        let y = layout.map_y(*value);
                        stroke_line(
                            window,
                            origin,
                            (plot.x, y),
                            (plot.right(), y),
                            1.0 * z,
                            grid,
                        );
                    }
                }
            }

            // Shared data marks for every plot style.
            for mark in build_panel_marks(fig, layout, &style, z, line_scale) {
                paint_mark(window, origin, mark);
            }

            // Threshold / reference lines (per-line colour, width and dash).
            for refline in &fig.reflines {
                let ref_color = if refline.color.trim().is_empty() {
                    hover_line
                } else {
                    rgb(hex(&refline.color, style.ink_secondary))
                };
                let ref_width = (refline.width.max(0.1) as f32).max(0.6) * z;
                let dash = line_style_dashes(&refline.line_style)
                    .map(|pat| pat.iter().map(|v| px(v * z)).collect::<Vec<_>>());
                if refline.axis == "h" {
                    let y = layout.map(0.0, refline.value).1;
                    if let Some(pattern) = dash.as_deref() {
                        stroke_dashed(
                            window,
                            origin,
                            (plot.x, y),
                            (plot.right(), y),
                            ref_width,
                            pattern,
                            ref_color,
                        );
                    } else {
                        stroke_line(
                            window,
                            origin,
                            (plot.x, y),
                            (plot.right(), y),
                            ref_width,
                            ref_color,
                        );
                    }
                } else {
                    let x = layout.map(refline.value, 0.0).0;
                    if let Some(pattern) = dash.as_deref() {
                        stroke_dashed(
                            window,
                            origin,
                            (x, plot.y),
                            (x, plot.bottom()),
                            ref_width,
                            pattern,
                            ref_color,
                        );
                    } else {
                        stroke_line(
                            window,
                            origin,
                            (x, plot.y),
                            (x, plot.bottom()),
                            ref_width,
                            ref_color,
                        );
                    }
                }
            }

            // Linked-brushing rings over brushed worksheet data points.
            let brush_color = rgb(0xF5B455);
            for plot_spec in fig.plots.iter().filter(|p| !p.hidden) {
                for pt in &plot_spec.brushed_points {
                    if !pt[0].is_finite() || !pt[1].is_finite() {
                        continue;
                    }
                    let (bx, by) = layout.map(pt[0], pt[1]);
                    if bx < plot.x - 1.0
                        || bx > plot.right() + 1.0
                        || by < plot.y - 1.0
                        || by > plot.bottom() + 1.0
                    {
                        continue;
                    }
                    stroke_ring(
                        window,
                        origin,
                        (bx, by),
                        (6.5 * z).max(2.5),
                        (2.0 * z).max(0.8),
                        brush_color,
                    );
                }
            }

            // Hover guides.
            if hover_visible {
                let (hx, hy) = layout.hover_point;
                stroke_dashed(
                    window,
                    origin,
                    (hx, plot.y),
                    (hx, plot.bottom()),
                    0.9 * z,
                    &[px(3.0 * z), px(3.0 * z)],
                    rgba((style.ink_secondary << 8) | 0x99),
                );
                stroke_dashed(
                    window,
                    origin,
                    (plot.x, hy),
                    (plot.right(), hy),
                    0.9 * z,
                    &[px(3.0 * z), px(3.0 * z)],
                    rgba((style.ink_secondary << 8) | 0x99),
                );
            }
        },
    );

    // Axes spines: L-shape (dark left/bottom, pale top/right) or full box.
    // 3D styles draw their own 3D box through the shared marks.
    if !is_3d {
        let spine_w = axis_width * z;
        if fig.show_y_axis {
            stroke_line(
                window,
                origin,
                (plot.x, plot.y),
                (plot.x, plot.bottom()),
                spine_w,
                spine,
            );
        }
        if fig.show_x_axis {
            stroke_line(
                window,
                origin,
                (plot.x, plot.bottom()),
                (plot.right(), plot.bottom()),
                spine_w,
                spine,
            );
        }
        let pale = rgb(style.grid_color);
        let two_line = fig.axis_style.eq_ignore_ascii_case("two-line");
        if fig.axis_style.eq_ignore_ascii_case("box") {
            stroke_line(
                window,
                origin,
                (plot.x, plot.y),
                (plot.right(), plot.y),
                spine_w,
                spine,
            );
            stroke_line(
                window,
                origin,
                (plot.right(), plot.y),
                (plot.right(), plot.bottom()),
                spine_w,
                spine,
            );
        } else if !two_line {
            stroke_line(
                window,
                origin,
                (plot.x, plot.y),
                (plot.right(), plot.y),
                1.0 * z,
                pale,
            );
            stroke_line(
                window,
                origin,
                (plot.right(), plot.y),
                (plot.right(), plot.bottom()),
                1.0 * z,
                pale,
            );
        }

        // Ticks along the bottom and left edges, following the active domains.
        let minor = rgba((axis_color << 8) | 0x8C);
        let x_tick = |len: f32| -> (f32, f32) {
            match tick_direction.as_str() {
                "in" => (plot.bottom() - len, plot.bottom()),
                "inout" => (plot.bottom() - len * 0.5, plot.bottom() + len * 0.5),
                _ => (plot.bottom(), plot.bottom() + len),
            }
        };
        let y_tick = |len: f32| -> (f32, f32) {
            match tick_direction.as_str() {
                "in" => (plot.x, plot.x + len),
                "inout" => (plot.x - len * 0.5, plot.x + len * 0.5),
                _ => (plot.x - len, plot.x),
            }
        };
        if fig.show_x_axis {
            if fig.show_minor_ticks {
                let minors = fig.x_minor_tick_count.clamp(1, 12) as usize;
                for pair in layout.x_ticks.windows(2) {
                    let (a, b) = (pair[0].0, pair[1].0);
                    for k in 1..=minors {
                        let value = a + (b - a) * k as f64 / (minors + 1) as f64;
                        let x = layout.map_x(value);
                        let (y0, y1) = x_tick(2.5 * z);
                        stroke_line(window, origin, (x, y0), (x, y1), 0.8 * z, minor);
                    }
                }
            }
            for (value, _) in &layout.x_ticks {
                let x = layout.map_x(*value);
                let (y0, y1) = x_tick(4.5 * z);
                stroke_line(window, origin, (x, y0), (x, y1), 1.1 * z, minor);
            }
        }
        if fig.show_y_axis {
            if fig.show_minor_ticks {
                let minors = fig.y_minor_tick_count.clamp(1, 12) as usize;
                for pair in layout.y_ticks.windows(2) {
                    let (a, b) = (pair[0].0, pair[1].0);
                    for k in 1..=minors {
                        let value = a + (b - a) * k as f64 / (minors + 1) as f64;
                        let y = layout.map_y(value);
                        let (x0, x1) = y_tick(2.5 * z);
                        stroke_line(window, origin, (x0, y), (x1, y), 0.8 * z, minor);
                    }
                }
            }
            for (value, _) in &layout.y_ticks {
                let y = layout.map_y(*value);
                let (x0, x1) = y_tick(4.5 * z);
                stroke_line(window, origin, (x0, y), (x1, y), 1.1 * z, minor);
            }
        }

        // Secondary (right-hand) Y axis for double-Y plots.
        if layout.has_y2 {
            let y_span = |len: f32| -> (f32, f32) {
                match tick_direction.as_str() {
                    "in" => (plot.right(), plot.right() - len),
                    "inout" => (plot.right() - len * 0.5, plot.right() + len * 0.5),
                    _ => (plot.right(), plot.right() + len),
                }
            };
            stroke_line(
                window,
                origin,
                (plot.right(), plot.y),
                (plot.right(), plot.bottom()),
                spine_w,
                spine,
            );
            if fig.show_minor_ticks {
                let minors = fig.y_minor_tick_count.clamp(1, 12) as usize;
                for pair in layout.y2_ticks.windows(2) {
                    let (a, b) = (pair[0].0, pair[1].0);
                    for k in 1..=minors {
                        let value = a + (b - a) * k as f64 / (minors + 1) as f64;
                        let y = layout.map_y2(value);
                        let (x0, x1) = y_span(2.5 * z);
                        stroke_line(window, origin, (x0, y), (x1, y), 0.8 * z, minor);
                    }
                }
            }
            for (value, _) in &layout.y2_ticks {
                let y = layout.map_y2(*value);
                let (x0, x1) = y_span(4.5 * z);
                stroke_line(window, origin, (x0, y), (x1, y), 1.1 * z, minor);
            }
        }
    }

    // Colorbar for Z-carrying 2D styles and 3D surface.
    if layout.has_colorbar {
        let cb = layout.colorbar;
        let (lo, hi) = (layout.colorbar_range[0], layout.colorbar_range[1]);
        let span = if (hi - lo).abs() < 1e-12 {
            1.0
        } else {
            hi - lo
        };
        let steps = 64usize;
        let step_h = cb.h / steps as f32;
        for i in 0..steps {
            let frac = 1.0 - (i as f32 + 0.5) / steps as f32;
            let color = cmap_color(&layout.colorbar_cmap, frac);
            let bounds = Bounds {
                origin: point_at(origin, cb.x, cb.y + i as f32 * step_h),
                size: size(px(cb.w), px(step_h + 0.4)),
            };
            window.paint_quad(gpui::fill(bounds, rgb(color)));
        }
        let border = rgb(style.ink_secondary);
        stroke_line(
            window,
            origin,
            (cb.x, cb.y),
            (cb.right(), cb.y),
            0.8 * z,
            border,
        );
        stroke_line(
            window,
            origin,
            (cb.x, cb.bottom()),
            (cb.right(), cb.bottom()),
            0.8 * z,
            border,
        );
        stroke_line(
            window,
            origin,
            (cb.x, cb.y),
            (cb.x, cb.bottom()),
            0.8 * z,
            border,
        );
        stroke_line(
            window,
            origin,
            (cb.right(), cb.y),
            (cb.right(), cb.bottom()),
            0.8 * z,
            border,
        );
        for step in 0..=4 {
            let frac = step as f32 / 4.0;
            let y = cb.bottom() - frac * cb.h;
            stroke_line(
                window,
                origin,
                (cb.right(), y),
                (cb.right() + 3.0 * z, y),
                0.8 * z,
                border,
            );
        }
        let _ = span;
    }
}

fn panel_legend_entries(fig: &Figure) -> Vec<gm_bridge::LegendEntry> {
    let mut seen = std::collections::HashSet::new();
    let mut out = Vec::new();
    for plot in fig.plots.iter().filter(|p| !p.hidden) {
        let name = if plot.legend.trim().is_empty() {
            plot.name.clone()
        } else {
            plot.legend.clone()
        };
        if name.trim().is_empty() || !seen.insert(name.clone()) {
            continue;
        }
        out.push(gm_bridge::LegendEntry {
            name,
            color: plot.color.clone(),
            symbol: !plot.symbol.trim().is_empty(),
        });
    }
    out
}

fn plot_style_key(plot: &Plot) -> String {
    plot.style_kind.trim().to_ascii_lowercase()
}

pub fn render_paper(fig: &Figure, _theme: Theme, opts: &FigureRenderOptions) -> gpui::Div {
    let z = opts.page_scale.clamp(0.1, 8.0);
    let base_layout = FigureLayout::compute(fig);
    let style = figure_style(fig);
    let paper_w = base_layout.paper.w * z;
    let paper_h = base_layout.paper.h * z;
    let layout = base_layout.scaled(z);
    let paint_fig = fig.clone();
    let paint_layout = layout.clone();
    let paint_opts = opts.clone();

    let canvas_el = canvas(
        move |_bounds, _window, _cx| (),
        move |bounds, _state, window, _cx| {
            paint_panels(
                bounds.origin,
                &paint_fig,
                &paint_layout,
                &paint_opts,
                z,
                window,
            );
            paint_insets(
                bounds.origin,
                &paint_fig,
                &paint_layout,
                &paint_opts,
                z,
                window,
            );
        },
    )
    .absolute()
    .left(px(0.0))
    .top(px(0.0))
    .w(px(paper_w))
    .h(px(paper_h));

    let mut paper = div()
        .relative()
        .w(px(paper_w))
        .h(px(paper_h))
        .rounded(px(3.0 * z))
        .shadow_lg()
        .child(canvas_el);
    if !opts.transparent {
        paper = paper.bg(rgb(style.paper_bg));
    }

    // Title + subtitle (optional).
    if fig.show_title && !fig.title.trim().is_empty() {
        paper = paper.child(
            div()
                .absolute()
                .left(px(layout.title.x))
                .top(px(layout.title.y))
                .w(px(layout.title.w))
                .flex()
                .justify_center()
                .font_family(figure_font(&fig.title_font))
                .text_size(px(style.title_pt * z))
                .font_weight(FontWeight(700.0))
                .line_height(px(style.title_pt * 1.25 * z))
                .text_color(rgb(style.ink))
                .whitespace_nowrap()
                .child(render_math(&fig.title)),
        );
    }
    if fig.show_subtitle && !fig.subtitle.trim().is_empty() {
        paper = paper.child(
            div()
                .absolute()
                .left(px(layout.subtitle.x))
                .top(px(layout.subtitle.y))
                .w(px(layout.subtitle.w))
                .flex()
                .justify_center()
                .font_family(figure_font(&fig.subtitle_font))
                .text_size(px(style.subtitle_pt * z))
                .font_weight(FontWeight(400.0))
                .line_height(px(style.subtitle_pt * 1.25 * z))
                .text_color(rgb(style.ink_secondary))
                .whitespace_nowrap()
                .child(render_math(&fig.subtitle)),
        );
    }

    // Per-panel titles/subtitles.
    for panel in layout.panels.iter() {
        if !panel.title.trim().is_empty() {
            let tr = panel.title_rect;
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(tr.x))
                    .top(px(tr.y))
                    .w(px(tr.w))
                    .h(px(tr.h.max(10.0)))
                    .flex()
                    .items_center()
                    .font_family(FONT_SANS)
                    .text_size(px((style.label_pt * 1.02).max(7.0) * z))
                    .font_weight(FontWeight(600.0))
                    .text_color(rgb(style.ink))
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(render_math(&panel.title)),
            );
        }
        if !panel.subtitle.trim().is_empty() {
            let sr = panel.subtitle_rect;
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(sr.x))
                    .top(px(sr.y))
                    .w(px(sr.w))
                    .h(px(sr.h.max(9.0)))
                    .flex()
                    .items_center()
                    .font_family(FONT_SANS)
                    .text_size(px((style.label_pt * 0.82).max(6.0) * z))
                    .font_weight(FontWeight(400.0))
                    .text_color(rgb(style.ink_secondary))
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(render_math(&panel.subtitle)),
            );
        }
    }

    // Per-panel ticks and axis labels (one panel for single-panel figures).
    let multi = uses_panels(fig);
    for (panel_index, panel) in layout.panels.iter().enumerate() {
        let panel_fig = panel_figure(fig, panel_index, multi);
        let is_3d = panel_is_3d(&panel_fig);
        if !is_3d {
            if panel_fig.show_x_axis {
                for (value, label) in &panel.x_ticks {
                    let x = panel.map_x(*value);
                    paper = paper.child(
                        div()
                            .absolute()
                            .left(px(x - 22.0 * z))
                            .top(px(panel.plot.bottom() + 9.0 * z))
                            .w(px(44.0 * z))
                            .flex()
                            .justify_center()
                            .font_family(figure_font(&panel_fig.tick_font))
                            .text_size(px(style.tick_pt * z))
                            .font_weight(FontWeight(400.0))
                            .line_height(px(style.tick_pt * 1.2 * z))
                            .text_color(rgb(style.ink_secondary))
                            .whitespace_nowrap()
                            .child(render_tick_label(label)),
                    );
                }
            }
            if panel_fig.show_y_axis && !panel_fig.graph_type.eq_ignore_ascii_case("stack-line") {
                for (value, label) in &panel.y_ticks {
                    let y = panel.map_y(*value);
                    paper = paper.child(
                        div()
                            .absolute()
                            .left(px(panel.plot.x - 54.0 * z))
                            .top(px(y - 6.5 * z))
                            .w(px(42.0 * z))
                            .flex()
                            .justify_end()
                            .font_family(figure_font(&panel_fig.tick_font))
                            .text_size(px(style.tick_pt * z))
                            .font_weight(FontWeight(400.0))
                            .line_height(px(style.tick_pt * 1.2 * z))
                            .text_color(rgb(style.ink_secondary))
                            .whitespace_nowrap()
                            .child(render_tick_label(label)),
                    );
                }
            }
            if panel.has_y2 && panel_fig.show_y_axis {
                for (value, label) in &panel.y2_ticks {
                    let y = panel.map_y2(*value);
                    paper = paper.child(
                        div()
                            .absolute()
                            .left(px(panel.plot.right() + 10.0 * z))
                            .top(px(y - 6.5 * z))
                            .w(px(42.0 * z))
                            .flex()
                            .justify_start()
                            .font_family(figure_font(&panel_fig.tick_font))
                            .text_size(px(style.tick_pt * z))
                            .font_weight(FontWeight(400.0))
                            .line_height(px(style.tick_pt * 1.2 * z))
                            .text_color(rgb(style.ink_secondary))
                            .whitespace_nowrap()
                            .child(render_tick_label(label)),
                    );
                }
            }
            if panel_fig.show_x_axis && !panel_fig.x_label.trim().is_empty() {
                paper = paper.child(
                    div()
                        .absolute()
                        .left(px(panel.x_label.x))
                        .top(px(panel.x_label.y))
                        .w(px(panel.x_label.w))
                        .flex()
                        .justify_center()
                        .font_family(figure_font(&panel_fig.label_font))
                        .text_size(px(style.label_pt * z))
                        .font_weight(FontWeight(600.0))
                        .line_height(px(style.label_pt * 1.2 * z))
                        .text_color(rgb(style.ink))
                        .whitespace_nowrap()
                        .child(render_math(&panel_fig.x_label)),
                );
            }
            if panel_fig.show_y_axis && !panel_fig.y_label.trim().is_empty() {
                let y_label_pt = style.label_pt;
                let y_label_text = render_math(&panel_fig.y_label);
                let y_label_family = figure_font_name(&panel_fig.label_font);
                let y_label_w = gm_ui::text_outline::measure_text_width_for_family(
                    &y_label_text,
                    y_label_pt,
                    600,
                    &y_label_family,
                ) * z;
                let y_label_path = gm_ui::text_outline::rotated_text_path_for_family(
                    &y_label_text,
                    y_label_pt,
                    600,
                    &y_label_family,
                );
                let y_label_center = panel.y_label.x + panel.y_label.w * 0.5;
                paper = paper.child(
                    svg()
                        .path(y_label_path)
                        .absolute()
                        .left(px(y_label_center - 8.0 * z))
                        .top(px(panel.plot.y + (panel.plot.h - y_label_w) * 0.5))
                        .w(px(16.0 * z))
                        .h(px(y_label_w))
                        .text_color(rgb(style.ink)),
                );
            }
            if panel.has_y2 && panel_fig.show_y_axis && !panel_fig.y2_label.trim().is_empty() {
                let y2_label_pt = style.label_pt;
                let y2_label_text = render_math(&panel_fig.y2_label);
                let y2_label_family = figure_font_name(&panel_fig.label_font);
                let y2_label_w = gm_ui::text_outline::measure_text_width_for_family(
                    &y2_label_text,
                    y2_label_pt,
                    600,
                    &y2_label_family,
                ) * z;
                let y2_label_path = gm_ui::text_outline::rotated_text_path_for_family(
                    &y2_label_text,
                    y2_label_pt,
                    600,
                    &y2_label_family,
                );
                paper = paper.child(
                    svg()
                        .path(y2_label_path)
                        .absolute()
                        .left(px(panel.plot.right() + 48.0 * z))
                        .top(px(panel.plot.y + (panel.plot.h - y2_label_w) * 0.5))
                        .w(px(16.0 * z))
                        .h(px(y2_label_w))
                        .text_color(rgb(style.ink)),
                );
            }
        }
        if panel.has_colorbar {
            let cb = panel.colorbar;
            let (lo, hi) = (panel.colorbar_range[0], panel.colorbar_range[1]);
            for step in 0..=4 {
                let frac = step as f32 / 4.0;
                let value = lo + (hi - lo) * frac as f64;
                let y = cb.bottom() - frac * cb.h;
                let text = crate::layout::format_tick_public(value, hi - lo);
                paper = paper.child(
                    div()
                        .absolute()
                        .left(px(cb.right() + 5.0 * z))
                        .top(px(y - style.tick_pt * 0.55 * z))
                        .w(px(40.0 * z))
                        .font_family(figure_font(&panel_fig.tick_font))
                        .text_size(px(style.tick_pt * 0.85 * z))
                        .line_height(px(style.tick_pt * 1.05 * z))
                        .text_color(rgb(style.ink_secondary))
                        .whitespace_nowrap()
                        .child(render_math(&text)),
                );
            }
            if !panel.colorbar_label.trim().is_empty() {
                let label = render_math(&panel.colorbar_label);
                let family = figure_font_name(&panel_fig.label_font);
                let width = gm_ui::text_outline::measure_text_width_for_family(
                    &label,
                    style.label_pt * 0.85,
                    600,
                    &family,
                ) * z;
                let path = gm_ui::text_outline::rotated_text_path_for_family(
                    &label,
                    style.label_pt * 0.85,
                    600,
                    &family,
                );
                paper = paper.child(
                    svg()
                        .path(path)
                        .absolute()
                        .left(px(cb.right() + 38.0 * z))
                        .top(px(cb.y + (cb.h - width) * 0.5))
                        .w(px(14.0 * z))
                        .h(px(width))
                        .text_color(rgb(style.ink)),
                );
            }
        }
    }

    // Reference line labels (auto-placed by FigureLayout to avoid collisions).
    for (panel_index, panel) in layout.panels.iter().enumerate() {
        let panel_fig = panel_figure(fig, panel_index, multi);
        for label_layout in &panel.refline_labels {
            let Some(refline) = panel_fig.reflines.get(label_layout.index) else {
                continue;
            };
            if refline.label.trim().is_empty() {
                continue;
            }
            let rect = label_layout.rect;
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(rect.x))
                    .top(px(rect.y))
                    .w(px(rect.w))
                    .h(px(rect.h))
                    .flex()
                    .items_center()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5 * z))
                    .font_weight(FontWeight(400.0))
                    .line_height(px(12.0 * z))
                    .text_color(rgb(style.ink_secondary))
                    .whitespace_nowrap()
                    .child(render_math(&refline.label)),
            );
        }
    }

    // Annotation leader lines painted over the paper but under boxes.
    if layout.annotations.iter().any(|a| a.leader_point.is_some()) {
        let leader_layout = layout.clone();
        let leader_style = style;
        let leader_canvas = canvas(
            |_bounds, _window, _cx| (),
            move |bounds, _state, window, _cx| {
                for ann_layout in &leader_layout.annotations {
                    let Some((pt_x, pt_y)) = ann_layout.leader_point else {
                        continue;
                    };
                    // Start near the annotation box edge closest to the point.
                    let r = ann_layout.rect;
                    let sx = pt_x.clamp(r.x, r.right());
                    let sy = pt_y.clamp(r.y, r.bottom());
                    stroke_line(
                        window,
                        bounds.origin,
                        (sx, sy),
                        (pt_x, pt_y),
                        1.0 * z,
                        rgb(leader_style.ink_secondary),
                    );
                    window.paint_quad(gpui::fill(
                        Bounds {
                            origin: point_at(bounds.origin, pt_x - 3.0 * z, pt_y - 3.0 * z),
                            size: size(px(6.0 * z), px(6.0 * z)),
                        },
                        rgb(leader_style.ink),
                    ));
                }
            },
        )
        .absolute()
        .left(px(0.0))
        .top(px(0.0))
        .w(px(paper_w))
        .h(px(paper_h));
        paper = paper.child(leader_canvas);
    }

    // Per-panel legends (single-panel legends use the draggable paper rect).
    for (panel_index, panel) in layout.panels.iter().enumerate() {
        let panel_fig = panel_figure(fig, panel_index, multi);
        if !panel_fig.show_legend || panel_is_3d(&panel_fig) {
            continue;
        }
        let entries = panel_legend_entries(&panel_fig);
        if entries.is_empty() {
            continue;
        }
        let max_chars = entries
            .iter()
            .map(|e| render_math(&e.name).chars().count() as f32)
            .fold(0.0_f32, f32::max);
        let cols = panel.legend_cols.max(1) as usize;
        let (_, _, row_h_unscaled) = legend_metrics_cols(
            &style,
            entries.len(),
            max_chars,
            multi,
            panel.legend_cols.max(1),
        );
        let row_h = row_h_unscaled * z;
        let legend = panel.legend;
        let legend_alpha = (fig.legend_bg_opacity.clamp(0.0, 1.0) * 255.0).round() as u8;
        let mut legend_el = div()
            .absolute()
            .left(px(legend.x))
            .top(px(legend.y))
            .w(px(legend.w))
            .h(px(legend.h))
            .bg(alpha(style.paper_bg, legend_alpha))
            .rounded(px(2.0 * z))
            .flex()
            .flex_row()
            .px(px((if multi { 6.0 } else { 10.0 }) * z))
            .pt(px((if multi { 3.0 } else { 6.0 }) * z));
        if fig.legend_border {
            legend_el = legend_el
                .border(px((1.0 * z).max(0.5)))
                .border_color(rgb(style.grid_color));
        }
        let rows = entries.len().div_ceil(cols);
        let col_w = legend.w / cols as f32;
        for col_index in 0..cols {
            let mut col_el = div().w(px((col_w - 2.0).max(8.0))).flex().flex_col();
            for row_index in 0..rows {
                let entry_index = col_index * rows + row_index;
                let Some(entry) = entries.get(entry_index) else {
                    break;
                };
                let Some(plot) = panel_fig
                    .plots
                    .iter()
                    .find(|p| !p.hidden && (p.legend == entry.name || p.name == entry.name))
                else {
                    continue;
                };
                let color = rgb(hex(&entry.color, 0x0C8C93));
                let style_kind = plot_style_key(plot);
                let draw_line = !matches!(
                    style_kind.as_str(),
                    "scatter" | "bar" | "heatmap" | "contour" | "color-mapped scatter"
                );
                let draw_box = matches!(style_kind.as_str(), "bar" | "heatmap" | "contour");
                let shape = if draw_box || !draw_line {
                    None
                } else {
                    plot_marker_shape(entry.symbol, Some(plot))
                };
                let glyph_w = if multi { 16.0 } else { 20.0 } * z;
                let mut row = div()
                    .h(px(row_h))
                    .w_full()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px((if multi { 5.0 } else { 8.0 }) * z));
                let glyph = canvas(
                    |_bounds, _window, _cx| (),
                    move |bounds, _state, window, _cx| {
                        let h = bounds.size.height.to_f64() as f32;
                        let w = bounds.size.width.to_f64() as f32;
                        let cy = bounds.origin.y + px(h * 0.5);
                        if draw_box {
                            let bx = bounds.origin.x + px(2.0 * z);
                            let bw = px((w - 4.0 * z).max(4.0));
                            let bh = px((h * 0.55).max(4.0));
                            let by = cy - px(h * 0.275);
                            window.paint_quad(gpui::fill(
                                Bounds {
                                    origin: point(bx, by),
                                    size: size(bw, bh),
                                },
                                color,
                            ));
                        } else if draw_line {
                            let mut builder = PathBuilder::stroke(px((2.0 * z).max(0.7)));
                            builder.move_to(point(bounds.origin.x, cy));
                            builder.line_to(point(bounds.origin.x + px(w), cy));
                            if let Ok(path) = builder.build() {
                                window.paint_path(path, color);
                            }
                        } else {
                            let c = bounds.origin.x + px(w * 0.5);
                            paint_marker_at(
                                window,
                                point(c, cy),
                                px(3.2 * z),
                                MarkerShape::Circle,
                                color,
                                color,
                                px((1.0 * z).max(0.6)),
                            );
                        }
                        if let Some(shape) = shape {
                            paint_marker_at(
                                window,
                                point(bounds.origin.x + px(w * 0.5), cy),
                                px(3.2 * z),
                                shape,
                                color,
                                color,
                                px((1.0 * z).max(0.6)),
                            );
                        }
                    },
                )
                .w(px(glyph_w))
                .h(px(row_h));
                row = row.child(glyph);
                row = row.child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(style.legend_pt * z))
                        .font_weight(FontWeight(600.0))
                        .line_height(px(style.legend_pt * 1.2 * z))
                        .text_color(rgb(style.ink))
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .child(render_math(&entry.name)),
                );
                col_el = col_el.child(row);
            }
            legend_el = legend_el.child(col_el);
        }
        paper = paper.child(legend_el);
    }

    // Annotation boxes + text + handles (multi-annotation, wrapped, optional
    // background box).
    for (ann_rendered, ann_layout) in layout.annotations.iter().enumerate() {
        let ann_data = if ann_layout.source_index == usize::MAX {
            &fig.annotation
        } else {
            match fig.annotations.get(ann_layout.source_index) {
                Some(value) => value,
                None => continue,
            }
        };
        if ann_data.text.trim().is_empty() {
            continue;
        }
        let ann = ann_layout.rect;
        let ann_color = hex(&ann_data.color, 0x18222F);
        let size = ann_data.size.max(4.0) as f32 * z;
        let mut text_el = div().flex().flex_col().items_start().justify_center();
        for line in &ann_layout.lines {
            text_el = text_el.child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(px(size))
                    .font_weight(FontWeight(if ann_data.bold { 700.0 } else { 500.0 }))
                    .line_height(px(size * 1.28))
                    .text_color(rgb(ann_color))
                    .whitespace_nowrap()
                    .child(line.clone()),
            );
        }
        let mut ann_el = div()
            .absolute()
            .left(px(ann.x))
            .top(px(ann.y))
            .w(px(ann.w))
            .h(px(ann.h))
            .flex()
            .items_center()
            .justify_start()
            .px(px(4.0 * z))
            .rounded(px(2.0 * z))
            .child(text_el);
        if !ann_data.background.trim().is_empty() {
            let bg = hex(&ann_data.background, 0xFFFFFF);
            ann_el = ann_el
                .bg(alpha(bg, 0xF2))
                .border(px((0.8 * z).max(0.4)))
                .border_color(rgba((style.grid_color << 8) | 0xAA));
        }
        if (opts.selected || opts.editing) && ann_rendered == 0 {
            ann_el = ann_el
                .border(px((if opts.editing { 1.5 } else { 1.25 }) * z))
                .border_color(rgb(if opts.editing { 0x46DCC7 } else { 0x0E9C8C }));
        }
        paper = paper.child(ann_el);
        if opts.selected && !opts.editing && ann_rendered == 0 {
            let hs = 3.5 * z;
            let handle_positions = [
                (ann.x - hs, ann.y - hs),
                (ann.x + ann.w * 0.5 - hs, ann.y - hs),
                (ann.right() - hs, ann.y - hs),
                (ann.x - hs, ann.y + ann.h * 0.5 - hs),
                (ann.right() - hs, ann.y + ann.h * 0.5 - hs),
                (ann.x - hs, ann.bottom() - hs),
                (ann.x + ann.w * 0.5 - hs, ann.bottom() - hs),
                (ann.right() - hs, ann.bottom() - hs),
            ];
            for (hx, hy) in handle_positions {
                paper = paper.child(
                    div()
                        .absolute()
                        .left(px(hx))
                        .top(px(hy))
                        .size(px(7.0 * z))
                        .rounded(px(2.0 * z))
                        .bg(rgb(style.paper_bg))
                        .border(px(1.5 * z))
                        .border_color(rgb(0x0E9C8C)),
                );
            }
        }
    }

    // Text drawing shapes (data anchored).
    for drawing in fig.drawings.iter().filter(|d| d.visible) {
        let kind = drawing.kind.trim().to_ascii_lowercase();
        if kind != "text" || drawing.text.trim().is_empty() {
            continue;
        }
        let panel_index = if multi {
            (drawing.panel as usize).min(layout.panels.len().saturating_sub(1))
        } else {
            0
        };
        let Some(panel) = layout.panels.get(panel_index) else {
            continue;
        };
        let (dx, dy) = panel.map(drawing.x1, drawing.y1);
        let color = rgb(hex(&drawing.color, 0x4C8DFF));
        let font_size = (drawing.font_size.max(4.0) as f32) * z;
        paper = paper.child(
            div()
                .absolute()
                .left(px(dx))
                .top(px(dy))
                .font_family(FONT_SANS)
                .text_size(px(font_size))
                .text_color(color)
                .whitespace_nowrap()
                .child(render_math(&drawing.text)),
        );
    }

    // Shared scene text annotations (grouped stats labels, brackets, panel
    // letters, date metadata and matrix footers).
    let base_layout_for_text = FigureLayout::compute(fig);
    for text in scene_texts(fig, &base_layout_for_text, &style) {
        let size = text.size.max(5.0) * z;
        let approx_chars = text.text.chars().count() as f32;
        let width = approx_chars * size * 0.62 + 4.0;
        let left = match text.anchor {
            crate::marks::TextAnchor::Start => text.x * z,
            crate::marks::TextAnchor::Middle => text.x * z - width * 0.5,
            crate::marks::TextAnchor::End => text.x * z - width,
        };
        paper = paper.child(
            div()
                .absolute()
                .left(px(left))
                .top(px(text.y * z - size))
                .w(px(width.max(8.0)))
                .font_family(FONT_SANS)
                .text_size(px(size))
                .font_weight(FontWeight(if text.bold { 700.0 } else { 400.0 }))
                .line_height(px(size * 1.2))
                .text_color(rgb(text.color))
                .whitespace_nowrap()
                .child(text.text.clone()),
        );
    }

    // Inset titles above their frames.
    for inset in &fig.insets {
        if inset.title.trim().is_empty() && inset.name.trim().is_empty() {
            continue;
        }
        let rect = crate::layout::inset_paper_rect(fig, &base_layout_for_text.paper, inset);
        let label = if inset.title.trim().is_empty() {
            inset.name.clone()
        } else {
            inset.title.clone()
        };
        paper = paper.child(
            div()
                .absolute()
                .left(px(rect.x * z))
                .top(px((rect.y - 2.0) * z - style.tick_pt * z))
                .font_family(FONT_SANS)
                .text_size(px((style.tick_pt * 0.9).max(6.5) * z))
                .font_weight(FontWeight(600.0))
                .text_color(rgb(style.ink))
                .whitespace_nowrap()
                .child(render_math(&label)),
        );
    }

    // Hover crosshair ring, value badges and data readout popover.
    if opts.show_readout && hover_in_view(fig) {
        let (hx, hy) = layout.hover_point;
        paper = paper.child(
            div()
                .absolute()
                .left(px(hx - 7.0 * z))
                .top(px(hy - 7.0 * z))
                .size(px(14.0 * z))
                .rounded_full()
                .bg(rgba(0xFFFFFFCC))
                .border(px(2.0 * z))
                .border_color(rgb(0x0C8C93)),
        );
        paper = paper.child(
            div()
                .absolute()
                .left(px(hx - 2.5 * z))
                .top(px(hy - 2.5 * z))
                .size(px(5.0 * z))
                .rounded_full()
                .bg(rgb(0x0C8C93)),
        );
        let xb = layout.hover_x_badge;
        let yb = layout.hover_y_badge;
        let x_short = fig
            .hover
            .x_text
            .split_whitespace()
            .next()
            .unwrap_or("")
            .to_string();
        paper = paper
            .child(
                div()
                    .absolute()
                    .left(px(xb.x))
                    .top(px(xb.y))
                    .w(px(xb.w))
                    .h(px(xb.h))
                    .rounded(px(4.0 * z))
                    .bg(rgb(0x182433))
                    .flex()
                    .items_center()
                    .justify_center()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5 * z))
                    .font_weight(FontWeight(600.0))
                    .text_color(rgb(0xF2F6FA))
                    .whitespace_nowrap()
                    .child(x_short),
            )
            .child(
                div()
                    .absolute()
                    .left(px(yb.x))
                    .top(px(yb.y))
                    .w(px(yb.w))
                    .h(px(yb.h))
                    .rounded(px(4.0 * z))
                    .bg(rgb(0x182433))
                    .flex()
                    .items_center()
                    .justify_center()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5 * z))
                    .font_weight(FontWeight(600.0))
                    .text_color(rgb(0xF2F6FA))
                    .whitespace_nowrap()
                    .child(format!("{:+.2}", fig.hover.y)),
            );

        let tip = layout.hover_readout;
        let series_color = fig
            .plots
            .first()
            .map(|p| hex(&p.color, 0x0C8C93))
            .unwrap_or(0x0C8C93);
        paper = paper.child(
            div()
                .absolute()
                .left(px(tip.x))
                .top(px(tip.y))
                .w(px(tip.w))
                .h(px(tip.h))
                .rounded(px(8.0 * z))
                .bg(rgb(0x101925))
                .border(px((1.0 * z).max(0.5)))
                .border_color(rgb(0x2C3D52))
                .shadow_lg()
                .px(px(9.0 * z))
                .pt(px(8.0 * z))
                .flex()
                .flex_col()
                .gap(px(3.0 * z))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0 * z))
                        .child(div().size(px(6.0 * z)).rounded_full().bg(rgb(series_color)))
                        .child(
                            div()
                                .flex_1()
                                .font_family(FONT_SANS)
                                .text_size(px(11.0 * z))
                                .font_weight(FontWeight(600.0))
                                .text_color(rgb(0xEAF0F7))
                                .whitespace_nowrap()
                                .child(render_math(&fig.hover.series)),
                        )
                        .child(
                            div()
                                .font_family(FONT_MONO)
                                .text_size(px(9.0 * z))
                                .text_color(rgb(0x6E8198))
                                .whitespace_nowrap()
                                .child(fig.hover.x_text.clone()),
                        ),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(10.5 * z))
                        .line_height(px(14.0 * z))
                        .text_color(rgb(0xA4B4C8))
                        .whitespace_nowrap()
                        .child(fig.hover.y_text.clone()),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(9.5 * z))
                        .line_height(px(13.0 * z))
                        .text_color(rgb(0x6E8198))
                        .whitespace_nowrap()
                        .child(fig.hover.delta_text.clone()),
                ),
        );
    }

    paper
}

/// Canvas-workspace background grid (24 px minor, 120 px major).
pub fn workspace_grid_canvas(theme: Theme) -> impl IntoElement {
    let minor = theme.grid_minor();
    let major = theme.grid_major();
    canvas(
        move |_bounds, _window, _cx| (),
        move |bounds, _state, window, _cx| {
            let scale = gm_ui::ui_scale();
            let w = bounds.size.width.to_f64() as f32 / scale;
            let h = bounds.size.height.to_f64() as f32 / scale;
            let origin = bounds.origin;
            let mut minor_b = PathBuilder::stroke(px(1.0));
            let mut major_b = PathBuilder::stroke(px(1.0));
            let mut x = w % 24.0;
            let mut i = 0;
            while x - 120.0 < w {
                let value = x - 24.0;
                if value >= 0.0 {
                    let builder = if i % 5 == 0 {
                        &mut major_b
                    } else {
                        &mut minor_b
                    };
                    builder.move_to(point_at(origin, value, 0.0));
                    builder.line_to(point_at(origin, value, h));
                }
                x += 24.0;
                i += 1;
            }
            let mut y = h % 24.0;
            let mut j = 0;
            while y - 24.0 < h {
                let value = y - 24.0;
                if value >= 0.0 {
                    let builder = if j % 5 == 0 {
                        &mut major_b
                    } else {
                        &mut minor_b
                    };
                    builder.move_to(point_at(origin, 0.0, value));
                    builder.line_to(point_at(origin, w, value));
                }
                y += 24.0;
                j += 1;
            }
            if let Ok(p) = minor_b.build() {
                window.paint_path(p, minor);
            }
            if let Ok(p) = major_b.build() {
                window.paint_path(p, major);
            }
        },
    )
    .size_full()
}

/// Compact dark preview chart used by the Analysis workspace.
#[allow(clippy::too_many_arguments)]
pub fn paint_analysis_preview(
    window: &mut Window,
    bounds: Bounds<Pixels>,
    bounds_w: f32,
    bounds_h: f32,
    curve: &[[f64; 2]],
    fit: &[[f64; 2]],
    peaks: &[[f64; 2]],
    x_max: f64,
    y_min: f64,
    y_max: f64,
    accent: u32,
    grid_color: u32,
    axis_text: u32,
) {
    let origin = bounds.origin;
    let left = 14.0;
    let right = bounds_w - 14.0;
    let top = 26.0;
    let bottom = bounds_h - 22.0;
    let map = |x: f64, y: f64| -> (f32, f32) {
        let tx = (x / x_max.max(1e-9)) as f32;
        let ty = ((y - y_min) / (y_max - y_min).max(1e-9)) as f32;
        (left + tx * (right - left), bottom - ty * (bottom - top))
    };
    for i in 0..=4 {
        let y = top + (bottom - top) * i as f32 / 4.0;
        stroke_line(window, origin, (left, y), (right, y), 1.0, rgb(grid_color));
    }
    for i in 0..=5 {
        let x = left + (right - left) * i as f32 / 5.0;
        stroke_line(window, origin, (x, top), (x, bottom), 1.0, rgb(grid_color));
    }
    let curve_pts: Vec<(f32, f32)> = curve.iter().map(|p| map(p[0], p[1])).collect();
    stroke_polyline(window, origin, &curve_pts, 1.9, rgb(accent));
    let fit_pts: Vec<(f32, f32)> = fit.iter().map(|p| map(p[0], p[1])).collect();
    if fit_pts.len() > 1 {
        // Dashed fit path.
        let mut builder = PathBuilder::stroke(px(1.6)).dash_array(&[px(3.0), px(2.5)]);
        builder.move_to(point_at(origin, fit_pts[0].0, fit_pts[0].1));
        for p in &fit_pts[1..] {
            builder.line_to(point_at(origin, p.0, p.1));
        }
        if let Ok(p) = builder.build() {
            window.paint_path(p, rgb(0x6B5BE0));
        }
    }
    for peak in peaks {
        let (px_x, px_y) = map(peak[0], peak[1]);
        stroke_dashed(
            window,
            origin,
            (px_x, px_y),
            (px_x, bottom),
            1.0,
            &[px(2.5), px(2.5)],
            alpha(0xF5B455, 0x99),
        );
    }
    // Small axis labels.
    stroke_line(
        window,
        origin,
        (left, bottom),
        (right, bottom),
        1.0,
        rgb(0x223247),
    );
    stroke_line(
        window,
        origin,
        (left, top),
        (left, bottom),
        1.0,
        rgb(0x223247),
    );
    let _ = axis_text;
}

/// Marker positions for the analysis preview chart, returned as paper-space
/// points for overlay divs.
pub fn analysis_preview_point(
    bounds_w: f32,
    bounds_h: f32,
    x: f64,
    y: f64,
    x_max: f64,
    y_min: f64,
    y_max: f64,
) -> (f32, f32) {
    let left = 14.0;
    let right = bounds_w - 14.0;
    let top = 26.0;
    let bottom = bounds_h - 22.0;
    let tx = (x / x_max.max(1e-9)) as f32;
    let ty = ((y - y_min) / (y_max - y_min).max(1e-9)) as f32;
    (left + tx * (right - left), bottom - ty * (bottom - top))
}

#[allow(dead_code)]
fn _unused(_: &Plot, _: &Rect, _: &Hsla, _: &Theme, _: &dyn Fn() -> Option<gpui::Div>) {}

#[cfg(test)]
mod tests {
    use super::*;

    fn plot(name: &str, style_kind: &str, fill: bool, hidden: bool) -> Plot {
        Plot {
            name: name.into(),
            style_kind: style_kind.into(),
            legend: name.into(),
            points: vec![[0.0, 0.0], [1.0, 1.0]],
            fill,
            hidden,
            ..Plot::default()
        }
    }

    #[test]
    fn every_enabled_plot_gets_an_area_fill() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.plots = vec![
            plot("front", "line+symbol", false, false),
            plot("back", "line+symbol", true, false),
            plot("hidden", "line+symbol", true, true),
            plot("area", "area", false, false),
        ];
        let filled: Vec<&str> = fig
            .plots
            .iter()
            .filter(|p| area_fill_enabled(p))
            .map(|p| p.legend.as_str())
            .collect();
        assert_eq!(filled, vec!["back", "area"]);
    }

    #[test]
    fn no_area_fill_without_an_area_plot() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.plots = vec![
            plot("front", "line+symbol", false, false),
            plot("back", "line+symbol", false, false),
        ];
        assert!(!fig.plots.iter().any(area_fill_enabled));
    }
}
