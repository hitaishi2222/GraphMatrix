//! Render a `Figure` to a standalone SVG that mirrors the on-screen GPUI view.

use gm_bridge::Figure;

use crate::layout::{
    FigureLayout, Rect, figure_style, line_style_dashes, sample_series,
};
use crate::marker::{marker_is_solid, marker_polygon, marker_segments, marker_shape};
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

/// Build a complete SVG document for `fig` using the same geometry as the
/// on-screen renderer.
pub fn figure_svg(fig: &Figure, options: &SvgOptions) -> String {
    let layout = FigureLayout::compute(fig);
    let style = figure_style(fig);
    let paper = layout.paper;
    let plot = layout.plot;
    let line_scale = style.line_scale.max(0.5);
    let tick_family = font_family(&fig.tick_font);
    let label_family = font_family(&fig.label_font);
    let title_family = font_family(&fig.title_font);
    let subtitle_family = font_family(&fig.subtitle_font);

    let mut out = String::new();
    out.push_str(&format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" width="{:.2}" height="{:.2}" viewBox="0 0 {:.2} {:.2}">"##,
        paper.w, paper.h, paper.w, paper.h
    ));
    out.push_str(&format!(
        r##"<defs><clipPath id="plot-clip"><rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}"/></clipPath></defs>"##,
        plot.x, plot.y, plot.w, plot.h
    ));
    if !options.transparent {
        push_rect(&mut out, paper, style.paper_bg, 1.0, 0.0);
    }

    // Grid + series, clipped to the plot rectangle.
    out.push_str(r##"<g clip-path="url(#plot-clip)">"##);
    if fig.show_grid {
        for (value, _) in &layout.x_ticks {
            let x = layout.map_x(*value);
            out.push_str(&format!(
                r##"<line x1="{x:.2}" y1="{:.2}" x2="{x:.2}" y2="{:.2}" stroke="{}" stroke-width="1.0"/>"##,
                plot.y,
                plot.bottom(),
                hex6(style.grid_color)
            ));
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

    // Area fills.
    let baseline = layout.map(0.0, 0.0).1;
    for plot_spec in fig
        .plots
        .iter()
        .filter(|p| !p.hidden && (p.fill || p.style_kind == "area"))
    {
        if plot_spec.points.len() < 2 {
            continue;
        }
        let color = hex6(u32::from_str_radix(plot_spec.color.trim_start_matches('#'), 16).unwrap_or(0x0C8C93));
        let mut d = String::new();
        let first = layout.map(plot_spec.points[0][0], plot_spec.points[0][1]);
        d.push_str(&format!("M {:.2} {:.2}", first.0, baseline));
        for p in &plot_spec.points {
            let (x, y) = layout.map(p[0], p[1]);
            d.push_str(&format!(" L {x:.2} {y:.2}"));
        }
        let last = layout.map(
            plot_spec.points[plot_spec.points.len() - 1][0],
            plot_spec.points[plot_spec.points.len() - 1][1],
        );
        d.push_str(&format!(" L {:.2} {:.2} Z", last.0, baseline));
        out.push_str(&format!(
            r##"<path d="{d}" fill="{color}" fill-opacity="0.071"/>"##
        ));
    }

    // Lines: reference plots first, then the primary plot on top.
    let draw_line = |plot_spec: &gm_bridge::Plot, out: &mut String| {
        if plot_spec.hidden || plot_spec.points.len() < 2 {
            return;
        }
        let color = u32::from_str_radix(
            plot_spec.color.trim_start_matches('#'),
            16,
        )
        .unwrap_or(0xD8524F);
        let width = (plot_spec.line_width.clamp(0.25, 30.0) as f32) * line_scale;
        let pts = plot_spec
            .points
            .iter()
            .map(|p| layout.map(p[0], p[1]))
            .collect::<Vec<_>>();
        let mut d = String::new();
        for (i, (x, y)) in pts.iter().enumerate() {
            if i == 0 {
                d.push_str(&format!("M {x:.2} {y:.2}"));
            } else {
                d.push_str(&format!(" L {x:.2} {y:.2}"));
            }
        }
        let dash = line_style_dashes(&plot_spec.line_style)
            .map(|pattern| {
                pattern
                    .iter()
                    .map(|v| format!("{v:.2}"))
                    .collect::<Vec<_>>()
                    .join(" ")
            })
            .map(|dash| format!(r##" stroke-dasharray="{dash}""##))
            .unwrap_or_default();
        out.push_str(&format!(
            r##"<path d="{d}" fill="none" stroke="#{color:06X}" stroke-width="{width:.2}" stroke-linecap="round" stroke-linejoin="round"{dash}/>"##
        ));
    };
    for (index, plot_spec) in fig.plots.iter().enumerate() {
        if index != 0 {
            draw_line(plot_spec, &mut out);
        }
    }
    if let Some(first) = fig.plots.first() {
        draw_line(first, &mut out);
    }

    // Markers.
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
        let color = u32::from_str_radix(
            plot_spec.color.trim_start_matches('#'),
            16,
        )
        .unwrap_or(0xD8524F);
        let radius = (plot_spec.symbol_size.clamp(1.0, 80.0) as f32) * 0.46;
        let mut value = start;
        let mut count = 0;
        while value <= fig.x_range[1] + 1e-9 && count < 80 {
            if let Some(y) = sample_series(&plot_spec.points, value) {
                if y >= fig.y_range[0] && y <= fig.y_range[1] {
                    let (px, py) = layout.map(value, y);
                    marker_svg(
                        &mut out,
                        &plot_spec.symbol,
                        px,
                        py,
                        radius,
                        color,
                        style.paper_bg,
                    );
                }
            }
            value += step;
            count += 1;
        }
    }

    // Reference lines inside the clip.
    for refline in &fig.reflines {
        if refline.axis == "h" {
            let y = layout.map(0.0, refline.value).1;
            out.push_str(&format!(
                r##"<line x1="{:.2}" y1="{y:.2}" x2="{:.2}" y2="{y:.2}" stroke="{}" stroke-width="1.1" stroke-dasharray="4 4"/>"##,
                plot.x,
                plot.right(),
                hex6(style.ink_secondary)
            ));
        } else {
            let x = layout.map(refline.value, 0.0).0;
            out.push_str(&format!(
                r##"<line x1="{x:.2}" y1="{:.2}" x2="{x:.2}" y2="{:.2}" stroke="{}" stroke-width="1.1" stroke-dasharray="4 4"/>"##,
                plot.y,
                plot.bottom(),
                hex6(style.ink_secondary)
            ));
        }
    }
    out.push_str("</g>");

    // Spines.
    if fig.show_y_axis {
        out.push_str(&format!(
            r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{}" stroke-width="1.4"/>"##,
            plot.x,
            plot.y,
            plot.x,
            plot.bottom(),
            hex6(style.ink)
        ));
    }
    out.push_str(&format!(
        r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{}" stroke-width="1.4"/>"##,
        plot.x,
        plot.bottom(),
        plot.right(),
        plot.bottom(),
        hex6(style.ink)
    ));
    out.push_str(&format!(
        r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{}" stroke-width="1.0"/>"##,
        plot.x,
        plot.y,
        plot.right(),
        plot.y,
        hex6(style.grid_color)
    ));
    out.push_str(&format!(
        r##"<line x1="{:.2}" y1="{:.2}" x2="{:.2}" y2="{:.2}" stroke="{}" stroke-width="1.0"/>"##,
        plot.right(),
        plot.y,
        plot.right(),
        plot.bottom(),
        hex6(style.grid_color)
    ));

    // Ticks.
    let minor = hex6(style.ink);
    if fig.show_minor_ticks {
        for pair in layout.x_ticks.windows(2) {
            let (a, b) = (pair[0].0, pair[1].0);
            for k in 1..5 {
                let x = layout.map_x(a + (b - a) * k as f64 / 5.0);
                out.push_str(&format!(
                    r##"<line x1="{x:.2}" y1="{:.2}" x2="{x:.2}" y2="{:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="0.8"/>"##,
                    plot.bottom(),
                    plot.bottom() + 2.5
                ));
            }
        }
    }
    for (value, _) in &layout.x_ticks {
        let x = layout.map_x(*value);
        out.push_str(&format!(
            r##"<line x1="{x:.2}" y1="{:.2}" x2="{x:.2}" y2="{:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="1.1"/>"##,
            plot.bottom(),
            plot.bottom() + 4.5
        ));
    }
    if fig.show_y_axis {
        if fig.show_minor_ticks {
            for pair in layout.y_ticks.windows(2) {
                let (a, b) = (pair[0].0, pair[1].0);
                for k in 1..5 {
                    let y = layout.map_y(a + (b - a) * k as f64 / 5.0);
                    out.push_str(&format!(
                        r##"<line x1="{:.2}" y1="{y:.2}" x2="{:.2}" y2="{y:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="0.8"/>"##,
                        plot.x - 2.5,
                        plot.x
                    ));
                }
            }
        }
        for (value, _) in &layout.y_ticks {
            let y = layout.map_y(*value);
            out.push_str(&format!(
                r##"<line x1="{:.2}" y1="{y:.2}" x2="{:.2}" y2="{y:.2}" stroke="{minor}" stroke-opacity="0.55" stroke-width="1.1"/>"##,
                plot.x - 4.5,
                plot.x
            ));
        }
    }

    // Tick labels.
    for (value, label) in &layout.x_ticks {
        let x = layout.map_x(*value);
        let text = render_math(&format!("${label}$"));
        out.push_str(&text_el(
            x,
            plot.bottom() + 9.0 + style.tick_pt * 0.9,
            &text,
            style.tick_pt,
            400,
            style.ink_secondary,
            &tick_family,
            "middle",
        ));
    }
    if fig.show_y_axis {
        for (value, label) in &layout.y_ticks {
            let y = layout.map_y(*value);
            let text = render_math(&format!("${label}$"));
            out.push_str(&text_el(
                plot.x - 12.0,
                y + style.tick_pt * 0.35,
                &text,
                style.tick_pt,
                400,
                style.ink_secondary,
                &tick_family,
                "end",
            ));
        }
    }

    // Axis labels.
    let x_label = render_math(&fig.x_label);
    out.push_str(&text_el(
        layout.x_label.x + layout.x_label.w * 0.5,
        layout.x_label.y + style.label_pt * 0.95,
        &x_label,
        style.label_pt,
        600,
        style.ink,
        &label_family,
        "middle",
    ));
    if fig.show_y_axis && !fig.y_label.trim().is_empty() {
        let y_label = render_math(&fig.y_label);
        let cx = plot.x - 59.0;
        let cy = plot.y + plot.h * 0.5;
        out.push_str(&format!(
            r##"<text x="{cx:.2}" y="{cy:.2}" dy="0.35em" transform="rotate(-90 {cx:.2} {cy:.2})" font-family="{label_family}" font-size="{:.2}" font-weight="600" fill="{}" text-anchor="middle">{}</text>"##,
            style.label_pt,
            hex6(style.ink),
            esc(&y_label)
        ));
    }

    // Title + subtitle.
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

    // Legend.
    if fig.show_legend {
        let legend = layout.legend;
        let alpha = fig.legend_bg_opacity.clamp(0.0, 1.0) as f32;
        out.push_str(&format!(
            r##"<rect x="{:.2}" y="{:.2}" width="{:.2}" height="{:.2}" rx="2.0" fill="{}" fill-opacity="{alpha:.3}""##,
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
        let row_h = (style.legend_pt * 1.75).max(12.0);
        for (index, entry) in fig.legend.iter().enumerate() {
            let Some(plot_spec) = fig
                .plots
                .iter()
                .find(|p| !p.hidden && (p.legend == entry.name || p.name == entry.name))
            else {
                continue;
            };
            let color = u32::from_str_radix(entry.color.trim_start_matches('#'), 16)
                .unwrap_or(0x0C8C93);
            let cy = legend.y + 7.0 + index as f32 * row_h + row_h * 0.5;
            let x0 = legend.x + 10.0;
            out.push_str(&format!(
                r##"<line x1="{x0:.2}" y1="{cy:.2}" x2="{:.2}" y2="{cy:.2}" stroke="#{color:06X}" stroke-width="2.0"/>"##,
                x0 + 20.0
            ));
            let shape_symbol = if plot_spec.symbol.is_empty() && entry.symbol {
                "o"
            } else {
                plot_spec.symbol.as_str()
            };
            marker_svg(
                &mut out,
                shape_symbol,
                x0 + 10.0,
                cy,
                3.2,
                color,
                style.paper_bg,
            );
            let name = render_math(&entry.name);
            out.push_str(&text_el(
                x0 + 20.0 + 8.0,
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

    // Reference line labels.
    for refline in &fig.reflines {
        if refline.label.is_empty() {
            continue;
        }
        let label = render_math(&refline.label);
        if refline.axis == "h"
            && refline.value >= fig.y_range[0]
            && refline.value <= fig.y_range[1]
        {
            let y = layout.map_y(refline.value);
            out.push_str(&text_el(
                plot.right() - 8.0,
                y - 15.0 + 9.5 * 0.9,
                &label,
                9.5,
                400,
                style.ink_secondary,
                "JetBrains Mono",
                "end",
            ));
        } else if refline.axis != "h"
            && refline.value >= fig.x_range[0]
            && refline.value <= fig.x_range[1]
        {
            let x = layout.map_x(refline.value);
            out.push_str(&text_el(
                x + 5.0,
                plot.y + 4.0 + 9.5 * 0.9,
                &label,
                9.5,
                400,
                style.ink_secondary,
                "JetBrains Mono",
                "start",
            ));
        }
    }

    // Annotation.
    if !fig.annotation.text.trim().is_empty() {
        let ann = layout.annotation;
        let color = u32::from_str_radix(
            fig.annotation.color.trim_start_matches('#'),
            16,
        )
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
    }

    out.push_str("</svg>");
    out
}
