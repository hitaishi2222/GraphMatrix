//! Render a `Figure` to a standalone SVG that mirrors the on-screen GPUI view.

use gm_bridge::Figure;

use crate::layout::{
    FigureLayout, PanelLayout, Rect, figure_style, legend_metrics_cols, line_style_dashes,
    uses_panels,
};
use crate::marker::{marker_is_solid, marker_polygon, marker_segments, marker_shape};
use crate::marks::{Mark, TextAnchor, build_panel_marks, panel_is_3d, scene_texts};
use crate::math::render_math;

#[derive(Clone, Debug, Default)]
pub struct SvgOptions {
    pub transparent: bool,
}

fn esc(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}

fn hex6(color: u32) -> String {
    format!("#{:06X}", color & 0x00FF_FFFF)
}

fn font_family(name: &str) -> String {
    let trimmed = name.trim();
    if trimmed.is_empty() {
        "Inter".to_string()
    } else {
        esc(trimmed)
    }
}

#[allow(clippy::too_many_arguments)]
fn text_el(
    x: f32,
    y: f32,
    text: &str,
    size: f32,
    weight: u32,
    color: u32,
    family: &str,
    anchor: &str,
) -> String {
    format!(
        r##"<text x="{x:.2}" y="{y:.2}" font-family="{family}" font-size="{size:.2}" font-weight="{weight}" fill="{}" text-anchor="{anchor}">{}</text>"##,
        hex6(color),
        esc(text)
    )
}

fn push_rect(out: &mut String, rect: Rect, fill: u32, opacity: f32, rx: f32) {
    out.push_str(&format!(
        r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" rx="{rx:.2}" fill="{}" fill-opacity="{opacity:.3}"/>"##,
        rect.x, rect.y, rect.w, rect.h, hex6(fill)
    ));
}

fn marker_svg(out: &mut String, symbol: &str, cx: f32, cy: f32, r: f32, color: u32, paper: u32) {
    let Some(shape) = marker_shape(symbol) else {
        return;
    };
    if let Some(segments) = marker_segments(shape, cx, cy, r) {
        for ((x1, y1), (x2, y2)) in segments {
            out.push_str(&format!(
                r##"<line x1="{x1:.2}" y1="{y1:.2}" x2="{x2:.2}" y2="{y2:.2}" stroke="{}" stroke-width="1.0" stroke-linecap="round"/>"##,
                hex6(color)
            ));
        }
        return;
    }
    let pts = marker_polygon(shape, cx, cy, r);
    let points = pts
        .iter()
        .map(|(x, y)| format!("{x:.2},{y:.2}"))
        .collect::<Vec<_>>()
        .join(" ");
    let fill = if marker_is_solid(shape) {
        hex6(color)
    } else {
        hex6(paper)
    };
    out.push_str(&format!(
        r##"<polygon points="{points}" fill="{fill}" stroke="{}" stroke-width="1.0" stroke-linejoin="round"/>"##,
        hex6(color)
    ));
}

#[allow(clippy::too_many_arguments)]
fn marker_shape_svg(
    out: &mut String,
    shape: crate::marker::MarkerShape,
    cx: f32,
    cy: f32,
    r: f32,
    color: u32,
    paper: u32,
    stroke_width: f32,
) {
    if let Some(segments) = marker_segments(shape, cx, cy, r) {
        for ((x1, y1), (x2, y2)) in segments {
            out.push_str(&format!(
                r##"<line x1="{x1:.2}" y1="{y1:.2}" x2="{x2:.2}" y2="{y2:.2}" stroke="{}" stroke-width="{stroke_width:.1}" stroke-linecap="round"/>"##,
                hex6(color)
            ));
        }
        return;
    }
    let pts = marker_polygon(shape, cx, cy, r);
    let points = pts
        .iter()
        .map(|(x, y)| format!("{x:.2},{y:.2}"))
        .collect::<Vec<_>>()
        .join(" ");
    let fill = if marker_is_solid(shape) {
        hex6(color)
    } else {
        hex6(paper)
    };
    out.push_str(&format!(
        r##"<polygon points="{points}" fill="{fill}" stroke="{}" stroke-width="{stroke_width:.1}" stroke-linejoin="round"/>"##,
        hex6(color)
    ));
}

fn emit_mark(out: &mut String, mark: &Mark) {
    match mark {
        Mark::Polyline(poly) => {
            if poly.pts.len() < 2 {
                return;
            }
            let mut d = String::new();
            for (i, (x, y)) in poly.pts.iter().enumerate() {
                if i == 0 {
                    d.push_str(&format!("M {x:.2} {y:.2}"));
                } else {
                    d.push_str(&format!(" L {x:.2} {y:.2}"));
                }
            }
            let dash = poly
                .dashes
                .as_ref()
                .map(|pat| {
                    let body = pat
                        .iter()
                        .map(|v| format!("{v:.2}"))
                        .collect::<Vec<_>>()
                        .join(" ");
                    format!(r##" stroke-dasharray="{body}""##)
                })
                .unwrap_or_default();
            out.push_str(&format!(
                r##"<path d="{d}" fill="none" stroke="{}" stroke-opacity="{:.3}" stroke-width="{:.2}" stroke-linecap="round" stroke-linejoin="round"{dash}/>"##,
                hex6(poly.color),
                poly.alpha as f32 / 255.0,
                poly.width
            ));
        }
        Mark::Polygon(poly) => {
            if poly.pts.len() < 3 {
                return;
            }
            let points = poly
                .pts
                .iter()
                .map(|(x, y)| format!("{x:.2},{y:.2}"))
                .collect::<Vec<_>>()
                .join(" ");
            out.push_str(&format!(
                r##"<polygon points="{points}" fill="{}" fill-opacity="{:.3}"/>"##,
                hex6(poly.color),
                poly.alpha as f32 / 255.0
            ));
        }
        Mark::Rect(rect) => {
            if rect.w <= 0.0 || rect.h <= 0.0 {
                return;
            }
            out.push_str(&format!(
                r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" fill="{}" fill-opacity="{:.3}"/>"##,
                rect.x,
                rect.y,
                rect.w,
                rect.h,
                hex6(rect.color),
                rect.alpha as f32 / 255.0
            ));
        }
        Mark::Marker(marker) => {
            marker_shape_svg(
                out,
                marker.shape,
                marker.x,
                marker.y,
                marker.radius,
                marker.stroke,
                marker.fill,
                marker.stroke_width,
            );
        }
    }
}

fn figure_for_panel(fig: &Figure, panel_index: usize, multi: bool) -> Figure {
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
    }
    if multi && fig.graph_type.eq_ignore_ascii_case("x-twin") && panel_index > 0 {
        out.y_label.clear();
    }
    if fig.graph_type.eq_ignore_ascii_case("stack-line") {
        out.y_label.clear();
    }
    out
}

fn layout_for_panel(layout: &FigureLayout, panel: &PanelLayout) -> FigureLayout {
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
    out
}

#[allow(clippy::too_many_arguments)]
fn write_panel_svg(
    out: &mut String,
    fig: &Figure,
    base_layout: &FigureLayout,
    panel: &PanelLayout,
    panel_index: usize,
    multi: bool,
    style: &crate::layout::FigureStyle,
    _options: &SvgOptions,
    line_scale: f32,
    tick_family: &str,
    label_family: &str,
) {
    let fig = figure_for_panel(fig, panel_index, multi);
    let layout = layout_for_panel(base_layout, panel);
    let plot = layout.plot;
    let clip_id = format!("plot-clip-{panel_index}");
    out.push_str(&format!(r##"<g clip-path="url(#{clip_id})">"##));

    let is_3d = panel_is_3d(&fig);
    if fig.show_grid && !is_3d {
        if fig.show_x_axis {
            for (value, _) in &layout.x_ticks {
                let x = layout.map_x(*value);
                out.push_str(&format!(
                    r##"<line x1="{x:.2}" y1="{:.2}" x2="{x:.2}" y2="{:.2}" stroke="{}" stroke-width="1.0"/>"##,
                    plot.y,
                    plot.bottom(),
                    hex6(style.grid_color)
                ));
            }
        }
        if fig.show_y_axis {
            for (value, _) in &layout.y_ticks {
                let y = layout.map_y(*value);
                out.push_str(&format!(
                    r##"<line x1="{:.2}" y1="{y:.2}" x2="{:.2}" y2="{y:.2}" stroke="{}" stroke-width="1.0"/>"##,
                    plot.x,
                    plot.right(),
                    hex6(style.grid_color)
                ));
            }
        }
    }

    for mark in build_panel_marks(&fig, &layout, style, 1.0, line_scale) {
        emit_mark(out, &mark);
    }

    for refline in &fig.reflines {
        let ref_color = if refline.color.trim().is_empty() {
            style.ink_secondary
        } else {
            u32::from_str_radix(refline.color.trim_start_matches('#'), 16)
                .unwrap_or(style.ink_secondary)
        };
        let default_style = refline.color.trim().is_empty()
            && (refline.width - 1.5).abs() < 1e-9
            && refline.line_style.eq_ignore_ascii_case("dash");
        let stroke_attrs = if default_style {
            r##" stroke="#4C5B6D" stroke-width="1.1" stroke-dasharray="4 4""##.to_string()
        } else {
            let ref_width = refline.width.max(0.1) as f32;
            let dash_attr = line_style_dashes(&refline.line_style)
                .map(|pat| {
                    let body = pat
                        .iter()
                        .map(|v| format!("{v:.2}"))
                        .collect::<Vec<_>>()
                        .join(" ");
                    format!(r##" stroke-dasharray="{body}""##)
                })
                .unwrap_or_default();
            format!(
                r##" stroke="{}" stroke-width="{ref_width:.2}"{dash_attr}"##,
                hex6(ref_color)
            )
        };
        if refline.axis == "h" {
            let y = layout.map(0.0, refline.value).1;
            out.push_str(&format!(
                r##"<line x1="{:.2}" y1="{y:.2}" x2="{:.2}" y2="{y:.2}"{stroke_attrs}/>"##,
                plot.x,
                plot.right()
            ));
        } else {
            let x = layout.map(refline.value, 0.0).0;
            out.push_str(&format!(
                r##"<line x1="{x:.2}" y1="{:.2}" x2="{x:.2}" y2="{:.2}"{stroke_attrs}/>"##,
                plot.y,
                plot.bottom()
            ));
        }
    }
    out.push_str("</g>");

    if panel.has_colorbar {
        let cb = panel.colorbar;
        let (lo, hi) = (panel.colorbar_range[0], panel.colorbar_range[1]);
        let steps = 64usize;
        let step_h = cb.h / steps as f32;
        for i in 0..steps {
            let frac = 1.0 - (i as f32 + 0.5) / steps as f32;
            let color = crate::marks::cmap_color(&panel.colorbar_cmap, frac);
            out.push_str(&format!(
                r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" fill="{}"/>"##,
                cb.x,
                cb.y + i as f32 * step_h,
                cb.w,
                step_h + 0.5,
                hex6(color)
            ));
        }
        let border = hex6(style.ink_secondary);
        out.push_str(&format!(
            r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" fill="none" stroke="{border}" stroke-width="0.8"/>"##,
            cb.x, cb.y, cb.w, cb.h
        ));
        for step in 0..=4 {
            let frac = step as f32 / 4.0;
            let value = lo + (hi - lo) * frac as f64;
            let y = cb.bottom() - frac * cb.h;
            out.push_str(&format!(
                r##"<line x1="{:.2}" y1="{y:.2}" x2="{:.2}" y2="{y:.2}" stroke="{border}" stroke-width="0.8"/>"##,
                cb.right(),
                cb.right() + 3.0
            ));
            let text = render_math(&crate::layout::format_tick_public(value, hi - lo));
            out.push_str(&text_el(
                cb.right() + 5.0,
                y + style.tick_pt * 0.70 * 0.35,
                &text,
                style.tick_pt * 0.85,
                400,
                style.ink_secondary,
                tick_family,
                "start",
            ));
        }
        if !panel.colorbar_label.trim().is_empty() {
            let label = render_math(&panel.colorbar_label);
            let cx = cb.right() + 46.0;
            let cy = cb.y + cb.h * 0.5;
            out.push_str(&format!(
                r##"<text x="{cx:.2}" y="{cy:.2}" dy="0.35em" transform="rotate(-90 {cx:.2} {cy:.2})" font-family="{label_family}" font-size="{:.2}" font-weight="600" fill="{}" text-anchor="middle">{}</text>"##,
                style.label_pt * 0.85,
                hex6(style.ink),
                esc(&label)
            ));
        }
    }

    if !is_3d {
        let axis_color =
            u32::from_str_radix(fig.axis_color.trim_start_matches('#'), 16).unwrap_or(style.ink);
        let axis_width = fig.axis_width.clamp(0.2, 20.0);
        let spine = hex6(axis_color);
        let pale = hex6(style.grid_color);
        if fig.show_y_axis {
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{spine}" stroke-width="{axis_width:.2}"/>"##,
            plot.x,
            plot.y,
            plot.x,
            plot.bottom(),
        ));
        }
        if fig.show_x_axis {
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{spine}" stroke-width="{axis_width:.2}"/>"##,
            plot.x,
            plot.bottom(),
            plot.right(),
            plot.bottom(),
        ));
        }
        let two_line = fig.axis_style.eq_ignore_ascii_case("two-line");
        if fig.axis_style.eq_ignore_ascii_case("box") {
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{spine}" stroke-width="{axis_width:.2}"/>"##,
            plot.x,
            plot.y,
            plot.right(),
            plot.y,
        ));
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{spine}" stroke-width="{axis_width:.2}"/>"##,
            plot.right(),
            plot.y,
            plot.right(),
            plot.bottom(),
        ));
        } else if !two_line {
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{pale}" stroke-width="1.0"/>"##,
            plot.x,
            plot.y,
            plot.right(),
            plot.y,
        ));
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{pale}" stroke-width="1.0"/>"##,
            plot.right(),
            plot.y,
            plot.right(),
            plot.bottom(),
        ));
        }

        if layout.has_y2 {
            out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{spine}" stroke-width="{axis_width:.2}"/>"##,
            plot.right(),
            plot.y,
            plot.right(),
            plot.bottom(),
        ));
        }

        let minor = hex6(axis_color);
        let tick_direction = fig.tick_direction.to_ascii_lowercase();
        let x_span = |len: f32| -> (f32, f32) {
            match tick_direction.as_str() {
                "in" => (plot.bottom() - len, plot.bottom()),
                "inout" => (plot.bottom() - len * 0.5, plot.bottom() + len * 0.5),
                _ => (plot.bottom(), plot.bottom() + len),
            }
        };
        let y_span = |len: f32| -> (f32, f32) {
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
                        let x = layout.map_x(a + (b - a) * k as f64 / (minors + 1) as f64);
                        let (y0, y1) = x_span(2.5);
                        out.push_str(&format!(
                        r##"<line x1="{x:.2}" y1="{y0:.2}" x2="{x:.2}" y2="{y1:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="0.8"/>"##
                    ));
                    }
                }
            }
            for (value, _) in &layout.x_ticks {
                let x = layout.map_x(*value);
                let (y0, y1) = x_span(4.5);
                out.push_str(&format!(
                r##"<line x1="{x:.2}" y1="{y0:.2}" x2="{x:.2}" y2="{y1:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="1.1"/>"##
            ));
            }
        }
        if fig.show_y_axis {
            if fig.show_minor_ticks {
                let minors = fig.y_minor_tick_count.clamp(1, 12) as usize;
                for pair in layout.y_ticks.windows(2) {
                    let (a, b) = (pair[0].0, pair[1].0);
                    for k in 1..=minors {
                        let y = layout.map_y(a + (b - a) * k as f64 / (minors + 1) as f64);
                        let (x0, x1) = y_span(2.5);
                        out.push_str(&format!(
                        r##"<line x1="{x0:.2}" y1="{y:.2}" x2="{x1:.2}" y2="{y:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="0.8"/>"##
                    ));
                    }
                }
            }
            for (value, _) in &layout.y_ticks {
                let y = layout.map_y(*value);
                let (x0, x1) = y_span(4.5);
                out.push_str(&format!(
                r##"<line x1="{x0:.2}" y1="{y:.2}" x2="{x1:.2}" y2="{y:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="1.1"/>"##
            ));
            }
        }

        if fig.show_x_axis {
            for (value, label) in &layout.x_ticks {
                let x = layout.map_x(*value);
                let text = crate::math::render_tick_label(label);
                out.push_str(&text_el(
                    x,
                    plot.bottom() + 9.0 + style.tick_pt * 0.9,
                    &text,
                    style.tick_pt,
                    400,
                    style.ink_secondary,
                    tick_family,
                    "middle",
                ));
            }
        }
        if fig.show_y_axis && !fig.graph_type.eq_ignore_ascii_case("stack-line") {
            for (value, label) in &layout.y_ticks {
                let y = layout.map_y(*value);
                let text = crate::math::render_tick_label(label);
                out.push_str(&text_el(
                    plot.x - 12.0,
                    y + style.tick_pt * 0.35,
                    &text,
                    style.tick_pt,
                    400,
                    style.ink_secondary,
                    tick_family,
                    "end",
                ));
            }
        }
        if layout.has_y2 && fig.show_y_axis {
            let y_span2 = |len: f32| -> (f32, f32) {
                match tick_direction.as_str() {
                    "in" => (plot.right(), plot.right() - len),
                    "inout" => (plot.right() - len * 0.5, plot.right() + len * 0.5),
                    _ => (plot.right(), plot.right() + len),
                }
            };
            if fig.show_minor_ticks {
                let minors = fig.y_minor_tick_count.clamp(1, 12) as usize;
                for pair in layout.y2_ticks.windows(2) {
                    let (a, b) = (pair[0].0, pair[1].0);
                    for k in 1..=minors {
                        let y = layout.map_y2(a + (b - a) * k as f64 / (minors + 1) as f64);
                        let (x0, x1) = y_span2(2.5);
                        out.push_str(&format!(
                        r##"<line x1="{x0:.2}" y1="{y:.2}" x2="{x1:.2}" y2="{y:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="0.8"/>"##
                    ));
                    }
                }
            }
            for (value, label) in &layout.y2_ticks {
                let y = layout.map_y2(*value);
                let (x0, x1) = y_span2(4.5);
                out.push_str(&format!(
                r##"<line x1="{x0:.2}" y1="{y:.2}" x2="{x1:.2}" y2="{y:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="1.1"/>"##
            ));
                let text = crate::math::render_tick_label(label);
                out.push_str(&text_el(
                    plot.right() + 14.0,
                    y + style.tick_pt * 0.35,
                    &text,
                    style.tick_pt,
                    400,
                    style.ink_secondary,
                    tick_family,
                    "start",
                ));
            }
        }

        if fig.show_x_axis && !fig.x_label.trim().is_empty() {
            let x_label = render_math(&fig.x_label);
            out.push_str(&text_el(
                layout.x_label.x + layout.x_label.w * 0.5,
                layout.x_label.y + style.label_pt * 0.95,
                &x_label,
                style.label_pt,
                600,
                style.ink,
                label_family,
                "middle",
            ));
        }
        if fig.show_y_axis && !fig.y_label.trim().is_empty() {
            let y_label = render_math(&fig.y_label);
            let cx = layout.y_label.x + layout.y_label.w * 0.5;
            let cy = plot.y + plot.h * 0.5;
            out.push_str(&format!(
            r##"<text x="{cx:.2}" y="{cy:.2}" dy="0.35em" transform="rotate(-90 {cx:.2} {cy:.2})" font-family="{label_family}" font-size="{:.2}" font-weight="600" fill="{}" text-anchor="middle">{}</text>"##,
            style.label_pt,
            hex6(style.ink),
            esc(&y_label)
        ));
        }
        if layout.has_y2 && fig.show_y_axis && !fig.y2_label.trim().is_empty() {
            let y2_label = render_math(&fig.y2_label);
            let cx = plot.right() + 55.0;
            let cy = plot.y + plot.h * 0.5;
            out.push_str(&format!(
            r##"<text x="{cx:.2}" y="{cy:.2}" dy="0.35em" transform="rotate(-90 {cx:.2} {cy:.2})" font-family="{label_family}" font-size="{:.2}" font-weight="600" fill="{}" text-anchor="middle">{}</text>"##,
            style.label_pt,
            hex6(style.ink),
            esc(&y2_label)
        ));
        }

        for label_layout in &panel.refline_labels {
            let Some(refline) = fig.reflines.get(label_layout.index) else {
                continue;
            };
            if refline.label.trim().is_empty() {
                continue;
            }
            let label = render_math(&refline.label);
            let rect = label_layout.rect;
            out.push_str(&text_el(
                rect.x + 2.0,
                rect.y + rect.h * 0.78,
                &label,
                9.5,
                400,
                style.ink_secondary,
                "JetBrains Mono",
                "start",
            ));
        }
    }
}

fn inset_figure_svg(fig: &Figure, inset: &gm_bridge::InsetSnapshot) -> Figure {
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

/// Build a complete SVG document for `fig` using the same geometry as the
/// on-screen renderer.
pub fn figure_svg(fig: &Figure, options: &SvgOptions) -> String {
    let layout = FigureLayout::compute(fig);
    let style = figure_style(fig);
    let paper = layout.paper;
    let line_scale = style.line_scale.max(0.5);
    let tick_family = font_family(&fig.tick_font);
    let label_family = font_family(&fig.label_font);
    let title_family = font_family(&fig.title_font);
    let subtitle_family = font_family(&fig.subtitle_font);
    let multi = uses_panels(fig);

    let mut out = String::new();
    out.push_str(&format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" width="{:.2}" height="{:.2}" viewBox="0 0 {:.2} {:.2}">"##,
        paper.w, paper.h, paper.w, paper.h
    ));
    out.push_str("<defs>");
    for (index, panel) in layout.panels.iter().enumerate() {
        out.push_str(&format!(
            r##"<clipPath id="plot-clip-{index}"><rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}"/></clipPath>"##,
            panel.plot.x, panel.plot.y, panel.plot.w, panel.plot.h
        ));
    }
    out.push_str("</defs>");
    if !options.transparent {
        push_rect(&mut out, paper, style.paper_bg, 1.0, 0.0);
    }

    for (index, panel) in layout.panels.iter().enumerate() {
        write_panel_svg(
            &mut out,
            fig,
            &layout,
            panel,
            index,
            multi,
            &style,
            options,
            line_scale,
            &tick_family,
            &label_family,
        );
    }

    for panel in layout.panels.iter() {
        if !panel.title.trim().is_empty() {
            let tr = panel.title_rect;
            let title = render_math(&panel.title);
            out.push_str(&text_el(
                tr.x,
                tr.y + tr.h * 0.78,
                &title,
                (style.label_pt * 1.02).max(7.0),
                600,
                style.ink,
                "Inter",
                "start",
            ));
        }
        if !panel.subtitle.trim().is_empty() {
            let sr = panel.subtitle_rect;
            let subtitle = render_math(&panel.subtitle);
            out.push_str(&text_el(
                sr.x,
                sr.y + sr.h * 0.78,
                &subtitle,
                (style.label_pt * 0.82).max(6.0),
                400,
                style.ink_secondary,
                "Inter",
                "start",
            ));
        }
    }

    if fig.show_title && !fig.title.trim().is_empty() {
        let title = render_math(&fig.title);
        out.push_str(&text_el(
            layout.title.x + layout.title.w * 0.5,
            layout.title.y + style.title_pt * 0.95,
            &title,
            style.title_pt,
            700,
            style.ink,
            &title_family,
            "middle",
        ));
    }
    if fig.show_subtitle && !fig.subtitle.trim().is_empty() {
        let subtitle = render_math(&fig.subtitle);
        out.push_str(&text_el(
            layout.subtitle.x + layout.subtitle.w * 0.5,
            layout.subtitle.y + style.subtitle_pt * 0.95,
            &subtitle,
            style.subtitle_pt,
            400,
            style.ink_secondary,
            &subtitle_family,
            "middle",
        ));
    }

    for (panel_index, panel) in layout.panels.iter().enumerate() {
        let panel_fig = figure_for_panel(fig, panel_index, multi);
        if !panel_fig.show_legend || panel_is_3d(&panel_fig) {
            continue;
        }
        let mut entries: Vec<gm_bridge::LegendEntry> = Vec::new();
        let mut seen = std::collections::HashSet::new();
        for plot in panel_fig.plots.iter().filter(|p| !p.hidden) {
            let name = if plot.legend.trim().is_empty() {
                plot.name.clone()
            } else {
                plot.legend.clone()
            };
            if name.trim().is_empty() || !seen.insert(name.clone()) {
                continue;
            }
            entries.push(gm_bridge::LegendEntry {
                name,
                color: plot.color.clone(),
                symbol: !plot.symbol.trim().is_empty(),
            });
        }
        if entries.is_empty() {
            continue;
        }
        let style_kind_for = |entry: &gm_bridge::LegendEntry| -> Option<String> {
            panel_fig
                .plots
                .iter()
                .find(|p| !p.hidden && (p.legend == entry.name || p.name == entry.name))
                .map(|p| p.style_kind.trim().to_ascii_lowercase())
        };
        let max_chars = entries
            .iter()
            .map(|e| render_math(&e.name).chars().count() as f32)
            .fold(0.0_f32, f32::max);
        let cols = panel.legend_cols.max(1) as usize;
        let (_, _, row_h) = legend_metrics_cols(
            &style,
            entries.len(),
            max_chars,
            multi,
            panel.legend_cols.max(1),
        );
        let legend = panel.legend;
        let legend_alpha = fig.legend_bg_opacity.clamp(0.0, 1.0) as f32;
        out.push_str(&format!(
            r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" rx="2.0" fill="{}" fill-opacity="{legend_alpha:.3}""##,
            legend.x,
            legend.y,
            legend.w,
            legend.h,
            hex6(style.paper_bg)
        ));
        if fig.legend_border {
            out.push_str(&format!(
                r##" stroke="{}" stroke-width="1.0""##,
                hex6(style.grid_color)
            ));
        }
        out.push_str("/>");
        let rows = entries.len().div_ceil(cols.max(1));
        let col_w = legend.w / cols.max(1) as f32;
        for (entry_index, entry) in entries.iter().enumerate() {
            let col_index = entry_index / rows.max(1);
            let row_index = entry_index % rows.max(1);
            let color =
                u32::from_str_radix(entry.color.trim_start_matches('#'), 16).unwrap_or(0x0C8C93);
            let top_pad = if multi { 3.0 } else { 6.0 };
            let side_pad = if multi { 6.0 } else { 10.0 };
            let glyph_w = if multi { 16.0 } else { 20.0 };
            let text_gap = if multi { 5.0 } else { 8.0 };
            let cy = legend.y + top_pad + row_index as f32 * row_h + row_h * 0.5;
            let x0 = legend.x + col_index as f32 * col_w + side_pad;
            let kind = style_kind_for(entry).unwrap_or_default();
            let draw_line = !matches!(
                kind.as_str(),
                "scatter" | "bar" | "heatmap" | "contour" | "color-mapped scatter"
            );
            let draw_box = matches!(kind.as_str(), "bar" | "heatmap" | "contour");
            if draw_box {
                out.push_str(&format!(
                    r##"<rect x="{x0:.2}" y="{:.2}" width="{glyph_w:.2}" height="{:.2}" fill="#{color:06X}" fill-opacity="0.9"/>"##,
                    cy - row_h * 0.28,
                    row_h * 0.56
                ));
            } else if draw_line {
                out.push_str(&format!(
                    r##"<line x1="{x0:.2}" y1="{cy:.2}" x2="{:.2}" y2="{cy:.2}" stroke="#{color:06X}" stroke-width="2.0"/>"##,
                    x0 + glyph_w
                ));
            }
            let Some(plot_spec) = panel_fig
                .plots
                .iter()
                .find(|p| !p.hidden && (p.legend == entry.name || p.name == entry.name))
            else {
                continue;
            };
            let draw_marker = !draw_box
                && (!matches!(kind.as_str(), "line" | "step" | "area")
                    && (kind == "scatter"
                        || kind == "color-mapped scatter"
                        || !plot_spec.symbol.trim().is_empty()));
            if draw_marker {
                let shape_symbol = if plot_spec.symbol.is_empty() {
                    "o"
                } else {
                    plot_spec.symbol.as_str()
                };
                marker_svg(
                    &mut out,
                    shape_symbol,
                    x0 + glyph_w * 0.5,
                    cy,
                    3.2,
                    color,
                    color,
                );
            }
            let name = render_math(&entry.name);
            out.push_str(&text_el(
                x0 + glyph_w + text_gap,
                cy + style.legend_pt * 0.35,
                &name,
                style.legend_pt,
                600,
                style.ink,
                "Inter",
                "start",
            ));
        }
    }

    for text in scene_texts(fig, &layout, &style) {
        let anchor = match text.anchor {
            TextAnchor::Start => "start",
            TextAnchor::Middle => "middle",
            TextAnchor::End => "end",
        };
        let weight = if text.bold { 700 } else { 400 };
        out.push_str(&text_el(
            text.x,
            text.y,
            &esc(&text.text),
            text.size,
            weight,
            text.color,
            "Inter",
            anchor,
        ));
    }

    // Nested inset axes rendered from the resolved inset plots.
    for (inset_index, inset) in fig.insets.iter().enumerate() {
        let rect = crate::layout::inset_paper_rect(fig, &layout.paper, inset);
        if rect.w <= 1.0 || rect.h <= 1.0 {
            continue;
        }
        let synthetic = inset_figure_svg(fig, inset);
        let nested_raw = figure_svg(&synthetic, &SvgOptions { transparent: true });
        let inner_start = nested_raw.find('>').map(|i| i + 1).unwrap_or(0);
        let inner_end = nested_raw.rfind("</svg>").unwrap_or(nested_raw.len());
        let nested = nested_raw[inner_start..inner_end]
            .replace("plot-clip-", &format!("inset-{inset_index}-clip-"));
        let (syn_w, syn_h) = crate::layout::paper_size(&synthetic);
        let clip_id = format!("inset-frame-{inset_index}");
        out.push_str(&format!(
            r##"<defs><clipPath id="{clip_id}"><rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}"/></clipPath></defs>"##,
            rect.x, rect.y, rect.w, rect.h
        ));
        out.push_str(&format!(
            r##"<g clip-path="url(#{clip_id})"><rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" fill="{}"/><svg x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" viewBox="0 0 {syn_w:.2} {syn_h:.2}" preserveAspectRatio="none">{}</svg></g>"##,
            rect.x,
            rect.y,
            rect.w,
            rect.h,
            hex6(style.paper_bg),
            rect.x,
            rect.y,
            rect.w,
            rect.h,
            nested,
        ));
        out.push_str(&format!(
            r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" fill="none" stroke="{}" stroke-width="0.9"/>"##,
            rect.x,
            rect.y,
            rect.w,
            rect.h,
            hex6(style.ink_secondary)
        ));
        if !inset.title.trim().is_empty() || !inset.name.trim().is_empty() {
            let label = if inset.title.trim().is_empty() {
                inset.name.clone()
            } else {
                inset.title.clone()
            };
            out.push_str(&text_el(
                rect.x,
                (rect.y - 3.0).max(style.tick_pt * 0.9),
                &render_math(&label),
                (style.tick_pt * 0.9).max(6.5),
                600,
                style.ink,
                "Inter",
                "start",
            ));
        }
    }

    if fig.annotations.is_empty() && !fig.annotation.text.trim().is_empty() {
        let ann = layout.annotation;
        let color = u32::from_str_radix(fig.annotation.color.trim_start_matches('#'), 16)
            .unwrap_or(0x18222F);
        if fig.annotation.leader {
            let (px, py) = layout.map(fig.annotation.leader_x, fig.annotation.leader_y);
            out.push_str(&format!(
                r##"<line x1="{px:.2}" y1="{py:.2}" x2="{:.2}" y2="{:.2}" stroke="{}" stroke-width="1.0"/>"##,
                ann.x + 3.0,
                ann.y + ann.h - 3.0,
                hex6(style.ink_secondary)
            ));
            out.push_str(&format!(
                r##"<circle cx="{px:.2}" cy="{py:.2}" r="3.0" fill="{}"/>"##,
                hex6(style.ink)
            ));
        }
        let text = render_math(&fig.annotation.text);
        let weight = if fig.annotation.bold { 700 } else { 600 };
        out.push_str(&format!(
            r##"<text x="{:.2}" y="{:.2}" dy="0.35em" font-family="Inter" font-size="{:.2}" font-weight="{weight}" fill="#{color:06X}" text-anchor="middle">{}</text>"##,
            ann.x + ann.w * 0.5,
            ann.y + ann.h * 0.5,
            fig.annotation.size,
            esc(&text)
        ));
    } else {
        for ann_layout in &layout.annotations {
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
            let color =
                u32::from_str_radix(ann_data.color.trim_start_matches('#'), 16).unwrap_or(0x18222F);
            if let Some((px, py)) = ann_layout.leader_point {
                out.push_str(&format!(
                r##"<line x1="{:.2}" y1="{:.2}" x2="{px:.2}" y2="{py:.2}" stroke="{}" stroke-width="1.0"/>"##,
                ann.x + ann.w * 0.5,
                ann.y + ann.h * 0.5,
                hex6(style.ink_secondary)
            ));
                out.push_str(&format!(
                    r##"<circle cx="{px:.2}" cy="{py:.2}" r="3.0" fill="{}"/>"##,
                    hex6(style.ink)
                ));
            }
            if !ann_data.background.trim().is_empty() {
                let bg = u32::from_str_radix(ann_data.background.trim_start_matches('#'), 16)
                    .unwrap_or(0xFFFFFF);
                out.push_str(&format!(
                r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" rx="2.0" fill="#{bg:06X}" fill-opacity="0.94" stroke="{}" stroke-opacity="0.35" stroke-width="0.8"/>"##,
                ann.x,
                ann.y,
                ann.w,
                ann.h,
                hex6(style.grid_color)
            ));
            }
            let weight = if ann_data.bold { 700 } else { 500 };
            let font_size = ann_data.size.max(4.0) as f32;
            let line_h = font_size * 1.28;
            for (line_index, line) in ann_layout.lines.iter().enumerate() {
                out.push_str(&format!(
                r##"<text x="{:.2}" y="{:.2}" font-family="Inter" font-size="{font_size:.2}" font-weight="{weight}" fill="#{color:06X}" text-anchor="start">{}</text>"##,
                ann.x + 4.0,
                ann.y + 4.0 + line_h * (line_index as f32 + 0.8),
                esc(line)
            ));
            }
        }
    }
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
        let color =
            u32::from_str_radix(drawing.color.trim_start_matches('#'), 16).unwrap_or(0x4C8DFF);
        let text = render_math(&drawing.text);
        out.push_str(&text_el(
            dx,
            dy + drawing.font_size.max(4.0) as f32,
            &text,
            drawing.font_size.max(4.0) as f32,
            400,
            color,
            "Inter",
            "start",
        ));
    }

    out.push_str("</svg>");
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shared_export_parity_fixture_keeps_semantics_in_native_svg() {
        let fig: gm_bridge::Figure =
            serde_json::from_str(include_str!("../../../contracts/export_parity.json"))
                .expect("valid parity fixture");
        let svg = figure_svg(&fig, &SvgOptions::default());
        for token in [
            "Parity Fixture",
            "Shared semantic fixture",
            "Time (s)",
            "Amplitude",
            "Sin",
            "Cos",
            "Parity note",
        ] {
            assert!(svg.contains(token), "missing {token:?} in native SVG");
        }
        assert!(svg.contains("<polyline") || svg.contains("<path"));
        assert!(svg.contains("#0072B2") && svg.contains("#D55E00"));
    }

    #[test]
    fn scatter_draws_filled_markers_without_connecting_line() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "simple".into();
        fig.show_legend = false;
        fig.x_range = [0.0, 10.0];
        fig.y_range = [0.0, 10.0];
        fig.plots = vec![gm_bridge::Plot {
            style_kind: "scatter".into(),
            symbol: "o".into(),
            color: "112233".into(),
            points: vec![[1.0, 2.0], [5.0, 6.0], [9.0, 3.0]],
            ..gm_bridge::Plot::default()
        }];
        let svg = figure_svg(&fig, &SvgOptions::default());
        assert!(svg.matches("<polygon").count() >= 3);
        assert!(!svg.contains(r##"fill="none" stroke="#112233""##));
    }

    #[test]
    fn heatmap_meta_style_adds_colorbar_and_grid_cells() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "simple".into();
        fig.show_legend = false;
        fig.x_range = [0.0, 1.0];
        fig.y_range = [0.0, 1.0];
        fig.plots = vec![gm_bridge::Plot {
            style_kind: "heatmap".into(),
            cmap: "viridis".into(),
            z_label: "Value".into(),
            panel: 0,
            grid: Some(gm_bridge::PlotGrid {
                x: vec![0.0, 0.5, 1.0],
                y: vec![0.0, 0.5, 1.0],
                z: vec![
                    Some(0.0),
                    Some(1.0),
                    Some(0.2),
                    Some(0.5),
                    Some(0.8),
                    Some(0.4),
                    Some(1.0),
                    Some(0.3),
                    Some(0.6),
                ],
            }),
            ..gm_bridge::Plot::default()
        }];
        let layout = FigureLayout::compute(&fig);
        assert!(layout.has_colorbar);
        let svg = figure_svg(&fig, &SvgOptions::default());
        assert!(svg.contains("Value"));
        assert!(svg.matches("<rect").count() > 60);
    }

    #[test]
    fn multi_panel_and_double_y_keep_panel_labels() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "grid".into();
        fig.layout_rows = 1;
        fig.layout_cols = 2;
        fig.show_legend = false;
        fig.plots = vec![
            gm_bridge::Plot {
                panel: 0,
                style_kind: "line".into(),
                points: vec![[0.0, 0.0], [1.0, 1.0]],
                ..gm_bridge::Plot::default()
            },
            gm_bridge::Plot {
                panel: 1,
                style_kind: "line".into(),
                points: vec![[0.0, 0.0], [1.0, 0.5]],
                ..gm_bridge::Plot::default()
            },
        ];
        let p0 = gm_bridge::FigurePanel {
            x_label: "Time".into(),
            y_label: "Left Axis".into(),
            x_range: [0.0, 1.0],
            y_range: [0.0, 1.0],
            ..Default::default()
        };
        let p1 = gm_bridge::FigurePanel {
            x_label: "Distance".into(),
            y_label: "Right Axis".into(),
            x_range: [0.0, 1.0],
            y_range: [0.0, 1.0],
            ..Default::default()
        };
        fig.panels = vec![p0, p1];
        let svg = figure_svg(&fig, &SvgOptions::default());
        assert!(svg.contains("Time"));
        assert!(svg.contains("Distance"));
        assert!(svg.contains("Left Axis"));
        assert!(svg.contains("Right Axis"));

        let mut y2 = gm_bridge::demo_snapshot().figure;
        y2.graph_type = "double-y".into();
        y2.show_legend = false;
        y2.plots = vec![
            gm_bridge::Plot {
                panel: 0,
                style_kind: "line".into(),
                points: vec![[0.0, 0.0], [1.0, 1.0]],
                ..gm_bridge::Plot::default()
            },
            gm_bridge::Plot {
                panel: 0,
                style_kind: "line".into(),
                y_axis: "right".into(),
                points: vec![[0.0, 10.0], [1.0, 20.0]],
                ..gm_bridge::Plot::default()
            },
        ];
        let panel = gm_bridge::FigurePanel {
            y2_label: "Secondary".into(),
            has_y2: true,
            y2_range: [10.0, 20.0],
            x_range: [0.0, 1.0],
            y_range: [0.0, 1.0],
            ..Default::default()
        };
        y2.panels = vec![panel];
        let svg = figure_svg(&y2, &SvgOptions::default());
        assert!(svg.contains("Secondary"));
    }

    #[test]
    fn line_with_symbol_draws_marker_for_every_data_point() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "simple".into();
        fig.show_legend = false;
        fig.x_range = [1.0, 6.0];
        fig.y_range = [0.0, 100.0];
        fig.plots = vec![gm_bridge::Plot {
            name: "SE_total_dB".into(),
            style_kind: "line+symbol".into(),
            symbol: "o".into(),
            color: "112233".into(),
            points: (0..201)
                .map(|i| {
                    let x = 1.0 + 5.0 * i as f64 / 200.0;
                    [x, x * 10.0]
                })
                .collect(),
            ..gm_bridge::Plot::default()
        }];
        let svg = figure_svg(&fig, &SvgOptions::default());
        let markers = svg
            .matches(r##"stroke="#112233" stroke-width="1.0" stroke-linejoin="round""##)
            .count();
        assert_eq!(markers, 201);
    }
}

#[cfg(test)]
mod minor_tick_tests {
    use super::*;

    #[test]
    fn minor_tick_count_changes_rendered_minor_ticks() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "simple".into();
        fig.show_legend = false;
        fig.show_minor_ticks = true;
        fig.x_tick_count = 3;
        fig.y_tick_count = 3;
        fig.x_range = [0.0, 10.0];
        fig.y_range = [0.0, 10.0];
        fig.x_minor_tick_count = 4;
        fig.y_minor_tick_count = 4;
        let four = figure_svg(&fig, &SvgOptions::default())
            .matches("stroke-width=\"0.8\"")
            .count();
        fig.x_minor_tick_count = 1;
        fig.y_minor_tick_count = 1;
        let one = figure_svg(&fig, &SvgOptions::default())
            .matches("stroke-width=\"0.8\"")
            .count();
        assert_eq!(four, 16);
        assert_eq!(one, 4);
    }
}
