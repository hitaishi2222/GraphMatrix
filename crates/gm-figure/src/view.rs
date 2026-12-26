//! Publication-paper figure scene renderer.

use gpui::{
    Background, Bounds, ContentMask, FontWeight, Hsla, IntoElement, ParentElement, PathBuilder,
    Pixels, Point, Styled, Window, canvas, div, point, rgb, rgba, size, svg,
};
use gm_ui::px;

use gm_bridge::{Figure, Plot};
use gm_ui::{FONT_MONO, FONT_SANS, Theme};

use crate::layout::{FigureLayout, Rect, figure_style, sample_series};
use crate::marker::{MarkerShape, marker_shape};
use crate::math::render_math;

#[derive(Clone, Debug)]
pub struct FigureRenderOptions {
    pub selected: bool,
    pub show_readout: bool,
    pub editing: bool,
    pub edit_text: Option<String>,
    pub handle_labels: bool,
    pub page_scale: f32,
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
        }
    }
}

fn hex(value: &str, fallback: u32) -> u32 {
    u32::from_str_radix(value.trim_start_matches('#'), 16).unwrap_or(fallback)
}

fn is_mono_font(font: &str) -> bool {
    font.to_ascii_lowercase().contains("mono")
}

fn figure_font(font: &str) -> &'static str {
    if is_mono_font(font) {
        FONT_MONO
    } else {
        FONT_SANS
    }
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

fn stroke_polyline(
    window: &mut Window,
    origin: Point<Pixels>,
    points: &[(f32, f32)],
    width: f32,
    color: impl Into<Background>,
) {
    if points.len() < 2 {
        return;
    }
    let mut builder = PathBuilder::stroke(px(width));
    builder.move_to(point_at(origin, points[0].0, points[0].1));
    for p in &points[1..] {
        builder.line_to(point_at(origin, p.0, p.1));
    }
    if let Ok(path) = builder.build() {
        window.paint_path(path, color);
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
    let line_segments: Option<Vec<((f32, f32), (f32, f32))>> = match shape {
        MarkerShape::Plus => Some(vec![
            ((cx - r, cy), (cx + r, cy)),
            ((cx, cy - r), (cx, cy + r)),
        ]),
        MarkerShape::Cross => {
            let d = r * 0.8;
            Some(vec![
                ((cx - d, cy - d), (cx + d, cy + d)),
                ((cx - d, cy + d), (cx + d, cy - d)),
            ])
        }
        MarkerShape::VLine => Some(vec![((cx, cy - r), (cx, cy + r))]),
        MarkerShape::HLine => Some(vec![((cx - r, cy), (cx + r, cy))]),
        MarkerShape::TriUpLine => Some(vec![
            ((cx, cy), (cx, cy - r)),
            ((cx, cy), (cx - r * 0.8, cy + r * 0.5)),
            ((cx, cy), (cx + r * 0.8, cy + r * 0.5)),
        ]),
        MarkerShape::TriDownLine => Some(vec![
            ((cx, cy), (cx, cy + r)),
            ((cx, cy), (cx - r * 0.8, cy - r * 0.5)),
            ((cx, cy), (cx + r * 0.8, cy - r * 0.5)),
        ]),
        MarkerShape::TriLeftLine => Some(vec![
            ((cx, cy), (cx - r, cy)),
            ((cx, cy), (cx + r * 0.5, cy - r * 0.8)),
            ((cx, cy), (cx + r * 0.5, cy + r * 0.8)),
        ]),
        MarkerShape::TriRightLine => Some(vec![
            ((cx, cy), (cx + r, cy)),
            ((cx, cy), (cx - r * 0.5, cy - r * 0.8)),
            ((cx, cy), (cx - r * 0.5, cy + r * 0.8)),
        ]),
        _ => None,
    };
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
    let solid = matches!(
        shape,
        MarkerShape::Point
            | MarkerShape::Pixel
            | MarkerShape::FilledPlus
            | MarkerShape::FilledCross
    );
    let poly_fill = if solid { color } else { fill };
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
    let center = point(
        bounds.origin.x + px(w * 0.5),
        bounds.origin.y + px(h * 0.5),
    );
    let radius = px(w.min(h) * 0.34);
    paint_marker_at(window, center, radius, shape, color, fill, px(width));
}

fn regular_polygon(cx: f32, cy: f32, r: f32, sides: usize, start_deg: f32) -> Vec<(f32, f32)> {
    (0..sides)
        .map(|i| {
            let a = (start_deg + i as f32 * 360.0 / sides as f32).to_radians();
            (cx + r * a.cos(), cy + r * a.sin())
        })
        .collect()
}

fn marker_polygon(shape: MarkerShape, cx: f32, cy: f32, r: f32) -> Vec<(f32, f32)> {
    match shape {
        MarkerShape::Circle => regular_polygon(cx, cy, r, 24, 0.0),
        MarkerShape::Point => regular_polygon(cx, cy, r * 0.55, 16, 0.0),
        MarkerShape::Square => {
            let s = r * 0.82;
            vec![
                (cx - s, cy - s),
                (cx + s, cy - s),
                (cx + s, cy + s),
                (cx - s, cy + s),
            ]
        }
        MarkerShape::Pixel => {
            let s = r * 0.45;
            vec![
                (cx - s, cy - s),
                (cx + s, cy - s),
                (cx + s, cy + s),
                (cx - s, cy + s),
            ]
        }
        MarkerShape::TriangleUp => vec![
            (cx, cy - r),
            (cx + r * 0.95, cy + r * 0.78),
            (cx - r * 0.95, cy + r * 0.78),
        ],
        MarkerShape::TriangleDown => vec![
            (cx, cy + r),
            (cx + r * 0.95, cy - r * 0.78),
            (cx - r * 0.95, cy - r * 0.78),
        ],
        MarkerShape::TriangleLeft => vec![
            (cx - r, cy),
            (cx + r * 0.78, cy - r * 0.95),
            (cx + r * 0.78, cy + r * 0.95),
        ],
        MarkerShape::TriangleRight => vec![
            (cx + r, cy),
            (cx - r * 0.78, cy - r * 0.95),
            (cx - r * 0.78, cy + r * 0.95),
        ],
        MarkerShape::Diamond => vec![
            (cx, cy - r),
            (cx + r * 0.85, cy),
            (cx, cy + r),
            (cx - r * 0.85, cy),
        ],
        MarkerShape::ThinDiamond => vec![
            (cx, cy - r),
            (cx + r * 0.5, cy),
            (cx, cy + r),
            (cx - r * 0.5, cy),
        ],
        MarkerShape::Pentagon => regular_polygon(cx, cy, r * 0.95, 5, -90.0),
        MarkerShape::Hexagon => regular_polygon(cx, cy, r * 0.95, 6, -90.0),
        MarkerShape::HexagonRotated => regular_polygon(cx, cy, r * 0.95, 6, 0.0),
        MarkerShape::Octagon => regular_polygon(cx, cy, r * 0.92, 8, 22.5),
        MarkerShape::Star => (0..10)
            .map(|i| {
                let a = -std::f32::consts::FRAC_PI_2
                    + i as f32 * std::f32::consts::TAU / 10.0;
                let radius = if i % 2 == 0 { r } else { r * 0.42 };
                (cx + radius * a.cos(), cy + radius * a.sin())
            })
            .collect(),
        MarkerShape::FilledPlus => {
            let a = r * 0.33;
            vec![
                (cx - a, cy - r),
                (cx + a, cy - r),
                (cx + a, cy - a),
                (cx + r, cy - a),
                (cx + r, cy + a),
                (cx + a, cy + a),
                (cx + a, cy + r),
                (cx - a, cy + r),
                (cx - a, cy + a),
                (cx - r, cy + a),
                (cx - r, cy - a),
                (cx - a, cy - a),
            ]
        }
        MarkerShape::FilledCross => vec![
            (cx - r * 0.5, cy - r),
            (cx, cy - r * 0.5),
            (cx + r * 0.5, cy - r),
            (cx + r, cy - r * 0.5),
            (cx + r * 0.5, cy),
            (cx + r, cy + r * 0.5),
            (cx + r * 0.5, cy + r),
            (cx, cy + r * 0.5),
            (cx - r * 0.5, cy + r),
            (cx - r, cy + r * 0.5),
            (cx - r * 0.5, cy),
            (cx - r, cy - r * 0.5),
        ],
        MarkerShape::Plus
        | MarkerShape::Cross
        | MarkerShape::VLine
        | MarkerShape::HLine
        | MarkerShape::TriDownLine
        | MarkerShape::TriUpLine
        | MarkerShape::TriLeftLine
        | MarkerShape::TriRightLine => Vec::new(),
    }
}

fn plot_marker_shape(entry_symbol: bool, plot: Option<&Plot>) -> Option<MarkerShape> {
    plot.and_then(|p| marker_shape(&p.symbol))
        .or(if entry_symbol {
            Some(MarkerShape::Circle)
        } else {
            None
        })
}

/// Only plots with an explicit area fill (or the `area` style) paint a fill;
/// a plain line never covers layers beneath it with a background wash.
fn area_fill_enabled(plot: &Plot) -> bool {
    !plot.hidden && (plot.fill || plot.style_kind == "area")
}

fn hover_in_view(fig: &Figure) -> bool {
    fig.hover.active
        && fig.hover.x >= fig.x_range[0]
        && fig.hover.x <= fig.x_range[1]
        && fig.hover.y >= fig.y_range[0]
        && fig.hover.y <= fig.y_range[1]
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
    let spine = rgb(style.ink);
    let hover_line = rgb(style.ink_secondary);
    let line_scale = style.line_scale.max(0.5);
    let hover_visible = opts.show_readout && hover_in_view(fig);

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
            if fig.show_grid {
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

            // Soft area fills sit below every line; each plot that has fill
            // enabled draws its own fill, so back layers are not gated by the
            // first plot.
            let baseline = layout.map(0.0, 0.0).1;
            for plot_spec in fig.plots.iter().filter(|p| area_fill_enabled(p)) {
                if plot_spec.points.len() < 2 {
                    continue;
                }
                let fill_hex = hex(&plot_spec.color, 0x0C8C93);
                let mut builder = PathBuilder::fill();
                let first = layout.map(plot_spec.points[0][0], plot_spec.points[0][1]);
                builder.move_to(point_at(origin, first.0, baseline));
                for p in &plot_spec.points {
                    let (x, y) = layout.map(p[0], p[1]);
                    builder.line_to(point_at(origin, x, y));
                }
                let last = layout.map(
                    plot_spec.points[plot_spec.points.len() - 1][0],
                    plot_spec.points[plot_spec.points.len() - 1][1],
                );
                builder.line_to(point_at(origin, last.0, baseline));
                builder.close();
                if let Ok(path) = builder.build() {
                    window.paint_path(path, alpha(fill_hex, 0x12));
                }
            }

            // Reference (line) plots first, then the primary signal on top.
            for (index, plot_spec) in fig.plots.iter().enumerate() {
                if index == 0 || plot_spec.hidden {
                    continue;
                }
                let color = hex(&plot_spec.color, 0xD8524F);
                let pts: Vec<(f32, f32)> = plot_spec
                    .points
                    .iter()
                    .map(|p| layout.map(p[0], p[1]))
                    .collect();
                stroke_polyline(window, origin, &pts, 2.1 * line_scale * z, rgb(color));
            }
            if let Some(signal) = fig.plots.first().filter(|p| !p.hidden) {
                let color = hex(&signal.color, 0x0C8C93);
                let pts: Vec<(f32, f32)> = signal
                    .points
                    .iter()
                    .map(|p| layout.map(p[0], p[1]))
                    .collect();
                stroke_polyline(window, origin, &pts, 2.5 * line_scale * z, rgb(color));
            }

            // Data markers: one species per visible plot, sampled at readable x.
            let x_span = (fig.x_range[1] - fig.x_range[0]).max(1e-9);
            let step = if x_span <= 24.0 {
                1.0
            } else if x_span <= 60.0 {
                2.0
            } else {
                5.0
            };
            let start = (fig.x_range[0] / step).ceil() * step;
            for plot_spec in fig.plots.iter().filter(|p| !p.hidden) {
                let Some(shape) = marker_shape(&plot_spec.symbol) else {
                    continue;
                };
                let color = rgb(hex(&plot_spec.color, 0xD8524F));
                let fill = rgb(style.paper_bg);
                let mut value = start;
                let mut count = 0;
                while value <= fig.x_range[1] + 1e-9 && count < 80 {
                    if let Some(y) = sample_series(&plot_spec.points, value) {
                        if y >= fig.y_range[0] && y <= fig.y_range[1] {
                            let (px_x, px_y) = layout.map(value, y);
                            paint_marker_at(
                                window,
                                point_at(origin, px_x, px_y),
                                px(3.2 * z),
                                shape,
                                color,
                                fill,
                                px((1.0 * z).max(0.6)),
                            );
                        }
                    }
                    value += step;
                    count += 1;
                }
            }

            // Threshold / reference lines.
            for refline in &fig.reflines {
                if refline.axis == "h" {
                    let y = layout.map(0.0, refline.value).1;
                    stroke_dashed(
                        window,
                        origin,
                        (plot.x, y),
                        (plot.right(), y),
                        1.1 * z,
                        &[px(4.0 * z), px(4.0 * z)],
                        hover_line,
                    );
                } else {
                    let x = layout.map(refline.value, 0.0).0;
                    stroke_dashed(
                        window,
                        origin,
                        (x, plot.y),
                        (x, plot.bottom()),
                        1.1 * z,
                        &[px(4.0 * z), px(4.0 * z)],
                        hover_line,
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

    // Axes spines: dark left/bottom, pale top/right.
    if fig.show_y_axis {
        stroke_line(
            window,
            origin,
            (plot.x, plot.y),
            (plot.x, plot.bottom()),
            1.4 * z,
            spine,
        );
    }
    stroke_line(
        window,
        origin,
        (plot.x, plot.bottom()),
        (plot.right(), plot.bottom()),
        1.4 * z,
        spine,
    );
    let pale = rgb(style.grid_color);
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

    // Ticks along the bottom and left edges, following the active domains.
    let minor = rgba((style.ink << 8) | 0x8C);
    if fig.show_minor_ticks {
        for pair in layout.x_ticks.windows(2) {
            let (a, b) = (pair[0].0, pair[1].0);
            for k in 1..5 {
                let value = a + (b - a) * k as f64 / 5.0;
                let x = layout.map_x(value);
                stroke_line(
                    window,
                    origin,
                    (x, plot.bottom()),
                    (x, plot.bottom() + 2.5 * z),
                    0.8 * z,
                    minor,
                );
            }
        }
    }
    for (value, _) in &layout.x_ticks {
        let x = layout.map_x(*value);
        stroke_line(
            window,
            origin,
            (x, plot.bottom()),
            (x, plot.bottom() + 4.5 * z),
            1.1 * z,
            minor,
        );
    }
    if fig.show_y_axis {
        if fig.show_minor_ticks {
            for pair in layout.y_ticks.windows(2) {
                let (a, b) = (pair[0].0, pair[1].0);
                for k in 1..5 {
                    let value = a + (b - a) * k as f64 / 5.0;
                    let y = layout.map_y(value);
                    stroke_line(
                        window,
                        origin,
                        (plot.x - 2.5 * z, y),
                        (plot.x, y),
                        0.8 * z,
                        minor,
                    );
                }
            }
        }
        for (value, _) in &layout.y_ticks {
            let y = layout.map_y(*value);
            stroke_line(
                window,
                origin,
                (plot.x - 4.5 * z, y),
                (plot.x, y),
                1.1 * z,
                minor,
            );
        }
    }

    // Annotation leader line painted under overlay elements.
    if fig.annotation.leader {
        let peak = layout.map(fig.annotation.leader_x, fig.annotation.leader_y);
        let target = (
            layout.annotation.x + 3.0 * z,
            layout.annotation.y + layout.annotation.h - 3.0 * z,
        );
        stroke_line(window, origin, peak, target, 1.0 * z, hover_line);
    }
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
            paint_plot(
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
        .bg(rgb(style.paper_bg))
        .rounded(px(3.0 * z))
        .shadow_lg()
        .child(canvas_el);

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

    // X ticks.
    for (value, label) in &layout.x_ticks {
        let x = layout.map_x(*value);
        paper = paper.child(
            div()
                .absolute()
                .left(px(x - 22.0 * z))
                .top(px(layout.plot.bottom() + 9.0 * z))
                .w(px(44.0 * z))
                .flex()
                .justify_center()
                .font_family(figure_font(&fig.tick_font))
                .text_size(px(style.tick_pt * z))
                .font_weight(FontWeight(400.0))
                .line_height(px(style.tick_pt * 1.2 * z))
                .text_color(rgb(style.ink_secondary))
                .whitespace_nowrap()
                .child(render_math(&format!("${label}$"))),
        );
    }

    // Y ticks.
    if fig.show_y_axis {
        for (value, label) in &layout.y_ticks {
            let y = layout.map_y(*value);
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(layout.plot.x - 54.0 * z))
                    .top(px(y - 6.5 * z))
                    .w(px(42.0 * z))
                    .flex()
                    .justify_end()
                    .font_family(figure_font(&fig.tick_font))
                    .text_size(px(style.tick_pt * z))
                    .font_weight(FontWeight(400.0))
                    .line_height(px(style.tick_pt * 1.2 * z))
                    .text_color(rgb(style.ink_secondary))
                    .whitespace_nowrap()
                    .child(render_math(&format!("${label}$"))),
            );
        }
    }

    // X axis label.
    paper = paper.child(
        div()
            .absolute()
            .left(px(layout.x_label.x))
            .top(px(layout.x_label.y))
            .w(px(layout.x_label.w))
            .flex()
            .justify_center()
            .font_family(figure_font(&fig.label_font))
            .text_size(px(style.label_pt * z))
            .font_weight(FontWeight(600.0))
            .line_height(px(style.label_pt * 1.2 * z))
            .text_color(rgb(style.ink))
            .whitespace_nowrap()
            .child(render_math(&fig.x_label)),
    );

    // Y axis label: glyph outlines in a rotated SVG asset, tinted ink.
    if fig.show_y_axis {
        let y_label_pt = style.label_pt;
        let y_label_text = render_math(&fig.y_label);
        let y_label_mono = is_mono_font(&fig.label_font);
        let y_label_w = gm_ui::text_outline::measure_text_width_styled(
            &y_label_text,
            y_label_pt,
            600,
            y_label_mono,
        ) * z;
        let y_label_path = gm_ui::text_outline::rotated_text_path_styled(
            &y_label_text,
            y_label_pt,
            600,
            y_label_mono,
        );
        paper = paper.child(
            svg()
                .path(y_label_path)
                .absolute()
                .left(px((layout.plot.x - 67.0 * z).max(2.0 * z)))
                .top(px(layout.plot.y + (layout.plot.h - y_label_w) * 0.5))
                .w(px(16.0 * z))
                .h(px(y_label_w))
                .text_color(rgb(style.ink)),
        );
    }

    // Reference line labels.
    for refline in &fig.reflines {
        if refline.label.is_empty() {
            continue;
        }
        if refline.axis == "h"
            && refline.value >= fig.y_range[0]
            && refline.value <= fig.y_range[1]
        {
            let y = layout.map_y(refline.value);
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(layout.plot.right() - 118.0 * z))
                    .top(px(y - 15.0 * z))
                    .w(px(110.0 * z))
                    .flex()
                    .justify_end()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5 * z))
                    .font_weight(FontWeight(400.0))
                    .line_height(px(12.0 * z))
                    .text_color(rgb(style.ink_secondary))
                    .whitespace_nowrap()
                    .child(render_math(&refline.label)),
            );
        } else if refline.axis != "h"
            && refline.value >= fig.x_range[0]
            && refline.value <= fig.x_range[1]
        {
            let x = layout.map_x(refline.value);
            paper = paper.child(
                div()
                    .absolute()
                    .left(px((x + 5.0 * z).min(layout.plot.right() - 90.0 * z)).max(px(layout.plot.x + 2.0 * z)))
                    .top(px(layout.plot.y + 4.0 * z))
                    .w(px(110.0 * z))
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

    // Legend.
    if fig.show_legend {
        let legend = layout.legend;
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
            .flex_col()
            .px(px(10.0 * z))
            .pt(px(7.0 * z));
        if fig.legend_border {
            legend_el = legend_el
                .border(px((1.0 * z).max(0.5)))
                .border_color(rgb(style.grid_color));
        }
        for entry in &fig.legend {
            let Some(plot) = fig
                .plots
                .iter()
                .find(|p| !p.hidden && (p.legend == entry.name || p.name == entry.name))
            else {
                continue;
            };
            let color = rgb(hex(&entry.color, 0x0C8C93));
            let fill = rgb(style.paper_bg);
            let shape = plot_marker_shape(entry.symbol, Some(plot));
            let row_h = (style.legend_pt * 1.75).max(12.0) * z;
            let mut row = div()
                .h(px(row_h))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0 * z));
            let glyph = canvas(
                |_bounds, _window, _cx| (),
                move |bounds, _state, window, _cx| {
                    let scale = gm_ui::ui_scale();
                    let w = bounds.size.width.to_f64() as f32 / scale;
                    let h = bounds.size.height.to_f64() as f32 / scale;
                    let cy = bounds.origin.y + px(h * 0.5);
                    let mut builder = PathBuilder::stroke(px((2.0 * z).max(0.7)));
                    builder.move_to(point(bounds.origin.x, cy));
                    builder.line_to(point(bounds.origin.x + px(w), cy));
                    if let Ok(path) = builder.build() {
                        window.paint_path(path, color);
                    }
                    if let Some(shape) = shape {
                        paint_marker_at(
                            window,
                            point(bounds.origin.x + px(w * 0.5), cy),
                            px(3.2 * z),
                            shape,
                            color,
                            fill,
                            px((1.0 * z).max(0.6)),
                        );
                    }
                },
            )
            .w(px(20.0 * z))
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
                    .child(render_math(&entry.name)),
            );
            legend_el = legend_el.child(row);
        }
        paper = paper.child(legend_el);
    }

    // Annotation box + text + handles (only when an annotation exists).
    if !fig.annotation.text.trim().is_empty() || opts.editing {
        let ann = layout.annotation;
        let ann_color = hex(&fig.annotation.color, 0x18222F);
        let editing_text = if opts.editing {
            opts.edit_text
                .clone()
                .unwrap_or_else(|| fig.annotation.text.clone())
        } else {
            render_math(&fig.annotation.text)
        };
        let mut ann_el = div()
            .absolute()
            .left(px(ann.x))
            .top(px(ann.y))
            .w(px(ann.w))
            .h(px(ann.h))
            .flex()
            .items_center()
            .justify_center()
            .rounded(px(2.0 * z))
            .font_family(FONT_SANS)
            .text_size(px(fig.annotation.size as f32 * z))
            .font_weight(FontWeight(if fig.annotation.bold { 700.0 } else { 600.0 }))
            .line_height(px(14.0 * z))
            .text_color(rgb(ann_color))
            .whitespace_nowrap()
            .child(editing_text);
        if opts.selected || opts.editing {
            ann_el = ann_el
                .bg(rgba(0x25AC9A14))
                .border(px((if opts.editing { 1.5 } else { 1.25 }) * z))
                .border_color(rgb(if opts.editing { 0x46DCC7 } else { 0x0E9C8C }));
        }
        if opts.editing {
            ann_el = ann_el.child("");
        }
        paper = paper.child(ann_el);

        if opts.selected && !opts.editing {
            // Eight resize handles.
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

        if fig.annotation.leader {
            let (px_x, px_y) = layout.map(fig.annotation.leader_x, fig.annotation.leader_y);
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(px_x - 3.0 * z))
                    .top(px(px_y - 3.0 * z))
                    .size(px(6.0 * z))
                    .rounded_full()
                    .bg(rgb(style.ink)),
            );
        }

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
