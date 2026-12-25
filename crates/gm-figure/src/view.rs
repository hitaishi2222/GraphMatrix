//! Publication-paper figure scene renderer.

use gpui::{
    Background, Bounds, ContentMask, FontWeight, Hsla, IntoElement, ParentElement, PathBuilder,
    Pixels, Point, Styled, Window, canvas, div, point, px, rgb, rgba, size, svg,
};

use gm_bridge::{Figure, Plot};
use gm_ui::{FONT_MONO, FONT_SANS, Theme};

use crate::layout::{FigureLayout, PAPER_H, PAPER_W, Rect, sample_series};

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
            show_readout: true,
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
    let grid = rgb(0xE7ECF1);
    let spine = rgb(0x273447);
    let hover_line = rgb(0x4C5B6D);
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

            // Signal area: soft wash between the curve and the zero baseline.
            if let Some(signal) = fig.plots.first() {
                let fill_hex = hex(&signal.color, 0x0C8C93);
                let baseline = layout.map(0.0, 0.0).1;
                if signal.points.len() > 1 {
                    let mut builder = PathBuilder::fill();
                    let first = layout.map(signal.points[0][0], signal.points[0][1]);
                    builder.move_to(point_at(origin, first.0, baseline));
                    for p in &signal.points {
                        let (x, y) = layout.map(p[0], p[1]);
                        builder.line_to(point_at(origin, x, y));
                    }
                    let last = layout.map(
                        signal.points[signal.points.len() - 1][0],
                        signal.points[signal.points.len() - 1][1],
                    );
                    builder.line_to(point_at(origin, last.0, baseline));
                    builder.close();
                    if let Ok(path) = builder.build() {
                        window.paint_path(path, alpha(fill_hex, 0x12));
                    }
                }
            }

            // Reference (line) plots first, then the primary signal on top.
            for (index, plot_spec) in fig.plots.iter().enumerate() {
                if index == 0 && plot_spec.style_kind == "line+symbol" {
                    continue;
                }
                let color = hex(&plot_spec.color, 0xD8524F);
                let pts: Vec<(f32, f32)> = plot_spec
                    .points
                    .iter()
                    .map(|p| layout.map(p[0], p[1]))
                    .collect();
                stroke_polyline(
                    window,
                    origin,
                    &pts,
                    if index == 0 { 2.5 } else { 2.1 } * z,
                    rgb(color),
                );
            }
            if let Some(signal) = fig.plots.first() {
                let color = hex(&signal.color, 0x0C8C93);
                let pts: Vec<(f32, f32)> = signal
                    .points
                    .iter()
                    .map(|p| layout.map(p[0], p[1]))
                    .collect();
                stroke_polyline(window, origin, &pts, 2.5 * z, rgb(color));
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
                    alpha(0x4C5B6D, 0x99),
                );
                stroke_dashed(
                    window,
                    origin,
                    (plot.x, hy),
                    (plot.right(), hy),
                    0.9 * z,
                    &[px(3.0 * z), px(3.0 * z)],
                    alpha(0x4C5B6D, 0x99),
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
    let pale = rgb(0xD5DEE7);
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
    let minor = alpha(0x273447, 0x8C);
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

pub fn render_paper(fig: &Figure, theme: Theme, opts: &FigureRenderOptions) -> gpui::Div {
    let z = opts.page_scale.clamp(0.1, 8.0);
    let layout = FigureLayout::compute(fig).scaled(z);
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
    .w(px(PAPER_W * z))
    .h(px(PAPER_H * z));

    let mut paper = div()
        .relative()
        .w(px(PAPER_W * z))
        .h(px(PAPER_H * z))
        .bg(rgb(theme.p().paper))
        .rounded(px(3.0 * z))
        .shadow_lg()
        .child(canvas_el);

    // Title + subtitle.
    paper = paper
        .child(
            div()
                .absolute()
                .left(px(layout.title.x))
                .top(px(layout.title.y))
                .w(px(layout.title.w))
                .flex()
                .justify_center()
                .font_family(FONT_SANS)
                .text_size(px(17.0 * z))
                .font_weight(FontWeight(700.0))
                .line_height(px(21.0 * z))
                .text_color(rgb(0x18222F))
                .whitespace_nowrap()
                .child(fig.title.clone()),
        )
        .child(
            div()
                .absolute()
                .left(px(layout.subtitle.x))
                .top(px(layout.subtitle.y))
                .w(px(layout.subtitle.w))
                .flex()
                .justify_center()
                .font_family(FONT_SANS)
                .text_size(px(9.5 * z))
                .font_weight(FontWeight(400.0))
                .line_height(px(12.0 * z))
                .text_color(rgb(0x7A8898))
                .whitespace_nowrap()
                .child(fig.subtitle.clone()),
        );

    // X ticks.
    for (value, label) in &layout.x_ticks {
        let x = layout.map_x(*value);
        paper = paper.child(
            div()
                .absolute()
                .left(px(x - 22.0 * z))
                .top(px(388.0 * z))
                .w(px(44.0 * z))
                .flex()
                .justify_center()
                .font_family(FONT_SANS)
                .text_size(px(10.0 * z))
                .font_weight(FontWeight(400.0))
                .line_height(px(12.0 * z))
                .text_color(rgb(0x4C5B6D))
                .whitespace_nowrap()
                .child(label.clone()),
        );
    }

    // Y ticks.
    if fig.show_y_axis {
        for (value, label) in &layout.y_ticks {
            let y = layout.map_y(*value);
            paper = paper.child(
                div()
                    .absolute()
                    .left(px(22.0 * z))
                    .top(px(y - 6.5 * z))
                    .w(px(42.0 * z))
                    .flex()
                    .justify_end()
                    .font_family(FONT_SANS)
                    .text_size(px(10.0 * z))
                    .font_weight(FontWeight(400.0))
                    .line_height(px(12.0 * z))
                    .text_color(rgb(0x4C5B6D))
                    .whitespace_nowrap()
                    .child(label.clone()),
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
            .font_family(FONT_SANS)
            .text_size(px(11.5 * z))
            .font_weight(FontWeight(600.0))
            .line_height(px(14.0 * z))
            .text_color(rgb(0x18222F))
            .whitespace_nowrap()
            .child(fig.x_label.clone()),
    );

    // Y axis label: glyph outlines in a rotated SVG asset, tinted ink.
    if fig.show_y_axis {
        let y_label_w = gm_ui::text_outline::measure_text_width(&fig.y_label, 11.5, 600) * z;
        let y_label_path = gm_ui::text_outline::rotated_text_path(&fig.y_label, 11.5, 600);
        paper = paper.child(
            svg()
                .path(y_label_path)
                .absolute()
                .left(px(9.0 * z))
                .top(px(layout.plot.y + (layout.plot.h - y_label_w) * 0.5))
                .w(px(16.0 * z))
                .h(px(y_label_w))
                .text_color(rgb(0x18222F)),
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
                    .text_color(rgb(0x4C5B6D))
                    .whitespace_nowrap()
                    .child(refline.label.clone()),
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
                    .text_color(rgb(0x4C5B6D))
                    .whitespace_nowrap()
                    .child(refline.label.clone()),
            );
        }
    }

    // Data markers on the primary signal series at readable x positions.
    if let Some(signal) = fig.plots.first() {
        let color = rgb(hex(&signal.color, 0x0C8C93));
        let x_span = (fig.x_range[1] - fig.x_range[0]).max(1e-9);
        let step = if x_span <= 24.0 {
            1.0
        } else if x_span <= 60.0 {
            2.0
        } else {
            5.0
        };
        let start = (fig.x_range[0] / step).ceil() * step;
        let mut value = start;
        let mut count = 0;
        while value <= fig.x_range[1] + 1e-9 && count < 80 {
            if let Some(y) = sample_series(&signal.points, value) {
                if y >= fig.y_range[0] && y <= fig.y_range[1] {
                    let (px_x, px_y) = layout.map(value, y);
                    paper = paper.child(
                        div()
                            .absolute()
                            .left(px(px_x - 3.2 * z))
                            .top(px(px_y - 3.2 * z))
                            .size(px(6.4 * z))
                            .rounded_full()
                            .bg(rgb(0xFCFCF8))
                            .border(px((1.0 * z).max(0.5)))
                            .border_color(color),
                    );
                }
            }
            value += step;
            count += 1;
        }
    }

    // Legend.
    if fig.show_legend {
        let legend = layout.legend;
        let mut legend_el = div()
            .absolute()
            .left(px(legend.x))
            .top(px(legend.y))
            .w(px(legend.w))
            .h(px(legend.h))
            .bg(rgb(0xFCFCF8))
            .border(px((1.0 * z).max(0.5)))
            .border_color(rgb(0xDCE3EA))
            .rounded(px(2.0 * z))
            .flex()
            .flex_col()
            .px(px(10.0 * z))
            .pt(px(7.0 * z));
        for entry in &fig.legend {
            let color = rgb(hex(&entry.color, 0x0C8C93));
            let mut row = div()
                .h(px(18.0 * z))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0 * z));
            if entry.symbol {
                row = row.child(
                    div()
                        .relative()
                        .w(px(20.0 * z))
                        .h(px(8.0 * z))
                        .flex()
                        .items_center()
                        .child(div().w(px(20.0 * z)).h(px(2.0 * z)).bg(color))
                        .child(
                            div()
                                .absolute()
                                .left(px(7.0 * z))
                                .top(px(1.0 * z))
                                .size(px(6.0 * z))
                                .rounded_full()
                                .bg(rgb(0xFCFCF8))
                                .border(px((1.0 * z).max(0.5)))
                                .border_color(color),
                        ),
                );
            } else {
                row = row.child(div().w(px(20.0 * z)).h(px(2.0 * z)).bg(color));
            }
            row = row.child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(px(10.0 * z))
                    .font_weight(FontWeight(600.0))
                    .line_height(px(12.0 * z))
                    .text_color(rgb(0x18222F))
                    .whitespace_nowrap()
                    .child(entry.name.clone()),
            );
            legend_el = legend_el.child(row);
        }
        paper = paper.child(legend_el);
    }

    // Annotation box + text + handles.
    let ann = layout.annotation;
    let ann_color = hex(&fig.annotation.color, 0x18222F);
    let editing_text = if opts.editing {
        opts.edit_text
            .clone()
            .unwrap_or_else(|| fig.annotation.text.clone())
    } else {
        fig.annotation.text.clone()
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
                    .bg(rgb(0xFCFCF8))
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
                .bg(rgb(0x18222F)),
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
                                .child(fig.hover.series.clone()),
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
            let w = bounds.size.width.to_f64() as f32;
            let h = bounds.size.height.to_f64() as f32;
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
