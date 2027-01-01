//! Shared data-mark geometry for the GPUI canvas and the native SVG export.
//!
//! Both renderers consume the same `Mark` list, so every plot style that is
//! visible in the window is drawn identically in the Rust-exported figure.

use gm_bridge::{Figure, Plot, PlotGrid, View3D};

use crate::layout::{FigureLayout, FigureStyle, line_style_dashes};
use crate::marker::{MarkerShape, marker_shape};

#[derive(Clone, Debug)]
pub struct Polyline {
    pub pts: Vec<(f32, f32)>,
    pub width: f32,
    pub color: u32,
    pub alpha: u8,
    pub dashes: Option<Vec<f32>>,
}

#[derive(Clone, Debug)]
pub struct Polygon {
    pub pts: Vec<(f32, f32)>,
    pub color: u32,
    pub alpha: u8,
}

#[derive(Clone, Debug)]
pub struct RectMark {
    pub x: f32,
    pub y: f32,
    pub w: f32,
    pub h: f32,
    pub color: u32,
    pub alpha: u8,
}

#[derive(Clone, Debug)]
pub struct MarkerMark {
    pub x: f32,
    pub y: f32,
    pub radius: f32,
    pub shape: MarkerShape,
    pub stroke: u32,
    pub fill: u32,
    pub stroke_width: f32,
}

#[derive(Clone, Debug)]
pub enum Mark {
    Polyline(Polyline),
    Polygon(Polygon),
    Rect(RectMark),
    Marker(MarkerMark),
}

fn hex(value: &str, fallback: u32) -> u32 {
    u32::from_str_radix(value.trim().trim_start_matches('#'), 16).unwrap_or(fallback)
}

fn finite(v: f64) -> bool {
    v.is_finite()
}

fn plot_style(plot: &Plot) -> String {
    let raw = plot.style_kind.trim().to_ascii_lowercase();
    match raw.as_str() {
        "line_symbol" | "line + symbol" | "line + symbols" => "line+symbol".into(),
        "error bar" | "error_bar" => "errorbar".into(),
        _ => raw,
    }
}

fn is_z_style(style: &str) -> bool {
    matches!(
        style,
        "color-mapped scatter" | "heatmap" | "contour" | "3d scatter" | "3d surface"
    )
}

fn is_marker_style(style: &str) -> bool {
    matches!(
        style,
        "scatter" | "line+symbol" | "errorbar" | "color-mapped scatter" | "3d scatter"
    )
}

pub fn panel_is_3d(fig: &Figure) -> bool {
    fig.plots.iter().any(|p| plot_style(p).starts_with("3d "))
}

pub fn panel_index_is_3d(fig: &Figure, panel_index: usize, multi: bool) -> bool {
    fig.plots.iter().any(|p| {
        !p.hidden && plot_style(p).starts_with("3d ") && (!multi || p.panel as usize == panel_index)
    })
}

fn marker_for(plot: &Plot, style: &str) -> Option<MarkerShape> {
    if !is_marker_style(style) {
        return None;
    }
    let raw = plot.symbol.trim();
    if raw.eq_ignore_ascii_case("none") {
        return None;
    }
    if raw.is_empty() {
        Some(MarkerShape::Circle)
    } else {
        marker_shape(raw).or(Some(MarkerShape::Circle))
    }
}

fn cmap_stops(name: &str) -> &'static [(f32, (u8, u8, u8))] {
    match name.trim().to_ascii_lowercase().as_str() {
        "viridis" | "" => &[
            (0.0, (68, 1, 84)),
            (0.25, (59, 82, 139)),
            (0.5, (33, 145, 140)),
            (0.75, (94, 201, 98)),
            (1.0, (253, 231, 37)),
        ],
        "plasma" => &[
            (0.0, (13, 8, 135)),
            (0.25, (84, 2, 163)),
            (0.5, (177, 42, 144)),
            (0.75, (229, 107, 93)),
            (1.0, (253, 231, 37)),
        ],
        "inferno" => &[
            (0.0, (0, 0, 4)),
            (0.25, (87, 16, 110)),
            (0.5, (188, 55, 84)),
            (0.75, (249, 142, 9)),
            (1.0, (252, 255, 164)),
        ],
        "magma" => &[
            (0.0, (0, 0, 4)),
            (0.25, (80, 18, 123)),
            (0.5, (182, 54, 121)),
            (0.75, (251, 136, 97)),
            (1.0, (252, 253, 191)),
        ],
        "cividis" => &[
            (0.0, (0, 32, 77)),
            (0.25, (65, 77, 108)),
            (0.5, (124, 124, 121)),
            (0.75, (188, 177, 111)),
            (1.0, (254, 232, 56)),
        ],
        "coolwarm" => &[
            (0.0, (59, 76, 192)),
            (0.5, (221, 221, 221)),
            (1.0, (180, 4, 38)),
        ],
        "jet" => &[
            (0.0, (0, 0, 131)),
            (0.25, (0, 128, 255)),
            (0.5, (0, 255, 128)),
            (0.75, (255, 128, 0)),
            (1.0, (128, 0, 0)),
        ],
        "turbo" => &[
            (0.0, (48, 18, 59)),
            (0.25, (28, 180, 236)),
            (0.5, (164, 252, 60)),
            (0.75, (251, 126, 33)),
            (1.0, (122, 4, 3)),
        ],
        "gray" | "grey" => &[(0.0, (0, 0, 0)), (1.0, (255, 255, 255))],
        _ => &[(0.0, (68, 1, 84)), (1.0, (253, 231, 37))],
    }
}

pub fn cmap_color(name: &str, fraction: f32) -> u32 {
    let stops = cmap_stops(name);
    let value = fraction.clamp(0.0, 1.0);
    for pair in stops.windows(2) {
        let (left_pos, left_rgb) = pair[0];
        let (right_pos, right_rgb) = pair[1];
        if value <= right_pos {
            let span = right_pos - left_pos;
            let t = if span <= 0.0 {
                0.0
            } else {
                (value - left_pos) / span
            };
            let mix = |a: u8, b: u8| -> u32 {
                (a as f32 + (b as f32 - a as f32) * t)
                    .round()
                    .clamp(0.0, 255.0) as u32
            };
            return (mix(left_rgb.0, right_rgb.0) << 16)
                | (mix(left_rgb.1, right_rgb.1) << 8)
                | mix(left_rgb.2, right_rgb.2);
        }
    }
    let last = stops[stops.len() - 1].1;
    ((last.0 as u32) << 16) | ((last.1 as u32) << 8) | last.2 as u32
}

fn map_point(plot: &Plot, layout: &FigureLayout, x: f64, y: f64) -> (f32, f32) {
    let px = layout.map_x(x);
    let py = if plot.y_axis.eq_ignore_ascii_case("right") && layout.has_y2 {
        layout.map_y2(y)
    } else {
        layout.map_y(y)
    };
    (px, py)
}

fn mapped_points(plot: &Plot, layout: &FigureLayout) -> Vec<(f32, f32)> {
    plot.points
        .iter()
        .filter(|p| finite(p[0]) && finite(p[1]))
        .map(|p| map_point(plot, layout, p[0], p[1]))
        .collect()
}

fn dashes_for(plot: &Plot, z: f32) -> Option<Vec<f32>> {
    line_style_dashes(&plot.line_style).map(|pattern| pattern.iter().map(|v| v * z).collect())
}

fn step_mid_points(points: &[(f32, f32)]) -> Vec<(f32, f32)> {
    if points.len() < 2 {
        return points.to_vec();
    }
    let mut out = Vec::with_capacity(points.len() * 2);
    out.push(points[0]);
    for pair in points.windows(2) {
        let (x0, y0) = pair[0];
        let (x1, y1) = pair[1];
        let mid = (x0 + x1) * 0.5;
        out.push((mid, y0));
        out.push((mid, y1));
        out.push((x1, y1));
    }
    out
}

fn add_polyline(
    marks: &mut Vec<Mark>,
    pts: Vec<(f32, f32)>,
    width: f32,
    color: u32,
    alpha: u8,
    dashes: Option<Vec<f32>>,
) {
    if pts.len() >= 2 {
        marks.push(Mark::Polyline(Polyline {
            pts,
            width,
            color,
            alpha,
            dashes,
        }));
    }
}

#[allow(clippy::too_many_arguments)]
fn add_markers(
    marks: &mut Vec<Mark>,
    plot: &Plot,
    layout: &FigureLayout,
    style: &str,
    color: u32,
    style_paper: u32,
    z: f32,
    color_by_z: bool,
    cmap: &str,
) {
    let Some(shape) = marker_for(plot, style) else {
        return;
    };
    let stride = (plot.points.len() / 600).max(1);
    let z_values = &plot.z;
    let (z_min, z_max) = if color_by_z && !z_values.is_empty() {
        let mut lo = f64::INFINITY;
        let mut hi = f64::NEG_INFINITY;
        for v in z_values.iter().filter(|v| finite(**v)) {
            lo = lo.min(*v);
            hi = hi.max(*v);
        }
        if !lo.is_finite() || !hi.is_finite() {
            (0.0, 1.0)
        } else {
            (lo, hi)
        }
    } else {
        (0.0, 1.0)
    };
    let radius = (plot.symbol_size.clamp(1.0, 80.0) as f32 * 0.46 * z).max(1.2 * z);
    for (index, p) in plot.points.iter().enumerate().step_by(stride) {
        let (x, y) = (p[0], p[1]);
        if !finite(x) || !finite(y) {
            continue;
        }
        let (px, py) = map_point(plot, layout, x, y);
        let (stroke, fill) = if color_by_z {
            let frac = if index < z_values.len() && finite(z_values[index]) {
                let span = z_max - z_min;
                if span.abs() < 1e-12 {
                    0.5
                } else {
                    ((z_values[index] - z_min) / span) as f32
                }
            } else {
                0.5
            };
            let c = cmap_color(cmap, frac);
            (c, c)
        } else {
            let _ = style_paper;
            (color, color)
        };
        marks.push(Mark::Marker(MarkerMark {
            x: px,
            y: py,
            radius,
            shape,
            stroke,
            fill,
            stroke_width: (1.0 * z).max(0.6),
        }));
    }
}

fn add_errorbars(
    marks: &mut Vec<Mark>,
    plot: &Plot,
    layout: &FigureLayout,
    color: u32,
    z: f32,
    line_scale: f32,
) {
    if plot.points.is_empty() || (plot.yerr.is_empty() && plot.xerr.is_empty()) {
        return;
    }
    let width = (plot.line_width.clamp(0.25, 30.0) as f32 * 0.75 * line_scale * z).max(0.8 * z);
    let cap = 3.5 * z;
    let stride = (plot.points.len() / 220).max(1);
    for (index, p) in plot.points.iter().enumerate().step_by(stride) {
        if !finite(p[0]) || !finite(p[1]) {
            continue;
        }
        let (px, py) = map_point(plot, layout, p[0], p[1]);
        if index < plot.yerr.len() && finite(plot.yerr[index]) && plot.yerr[index] > 0.0 {
            let ev = plot.yerr[index];
            let (x1, y1) = map_point(plot, layout, p[0], p[1] - ev);
            let (x2, y2) = map_point(plot, layout, p[0], p[1] + ev);
            add_polyline(marks, vec![(x1, y1), (x2, y2)], width, color, 0xFF, None);
            add_polyline(
                marks,
                vec![(px - cap, y1), (px + cap, y1)],
                width,
                color,
                0xFF,
                None,
            );
            add_polyline(
                marks,
                vec![(px - cap, y2), (px + cap, y2)],
                width,
                color,
                0xFF,
                None,
            );
        }
        if index < plot.xerr.len() && finite(plot.xerr[index]) && plot.xerr[index] > 0.0 {
            let ev = plot.xerr[index];
            let (x1, y1) = map_point(plot, layout, p[0] - ev, p[1]);
            let (x2, y2) = map_point(plot, layout, p[0] + ev, p[1]);
            add_polyline(marks, vec![(x1, y1), (x2, y2)], width, color, 0xFF, None);
            add_polyline(
                marks,
                vec![(x1, py - cap), (x1, py + cap)],
                width,
                color,
                0xFF,
                None,
            );
            add_polyline(
                marks,
                vec![(x2, py - cap), (x2, py + cap)],
                width,
                color,
                0xFF,
                None,
            );
        }
    }
}

fn add_bars(marks: &mut Vec<Mark>, plot: &Plot, layout: &FigureLayout, color: u32, z: f32) {
    if plot.points.is_empty() {
        return;
    }
    let plot_rect = layout.plot;
    let baseline = layout.map_y(0.0).clamp(plot_rect.y, plot_rect.bottom());
    let width = if let Some(bar_width) = plot.bar_width {
        ((bar_width / (layout.x_range[1] - layout.x_range[0]).abs().max(1e-12) * plot_rect.w as f64)
            .abs() as f32)
            .clamp(1.0 * z, plot_rect.w * 0.95)
    } else {
        (plot_rect.w / plot.points.len().max(1) as f32 * 0.72).clamp(2.0 * z, 42.0 * z)
    };
    let edge_color = if plot.edge_color.trim().is_empty() {
        color
    } else {
        hex(&plot.edge_color, color)
    };
    let edge_width = if plot.edge_width > 0.0 {
        (plot.edge_width as f32).clamp(0.4, 12.0) * z
    } else {
        0.0
    };
    let offset = plot.bar_offset;
    for p in plot.points.iter() {
        if !finite(p[0]) || !finite(p[1]) {
            continue;
        }
        let x_data = p[0] + offset;
        let (px, py) = map_point(plot, layout, x_data, p[1]);
        if px + width * 0.5 < plot_rect.x || px - width * 0.5 > plot_rect.right() {
            continue;
        }
        let top = py.min(baseline);
        let h = (baseline - py).abs().max(1.0);
        let rect = RectMark {
            x: px - width * 0.5,
            y: top,
            w: width,
            h,
            color,
            alpha: 0xFF,
        };
        let rx = rect.x;
        let ry = rect.y;
        let rw = rect.w;
        let rh = rect.h;
        if !plot.hatch.trim().is_empty() && rw > 1.0 && rh > 1.0 {
            let spacing = (6.0 * z).max(2.0);
            let hatch_color = edge_color;
            let mut offset_x = -rh;
            while offset_x < rw {
                let x0 = rx + offset_x.max(0.0);
                let y0 = if offset_x < 0.0 { ry + (-offset_x) } else { ry };
                let dy = (rh - (y0 - ry)).min(rw - (x0 - rx));
                if dy > 0.5 {
                    marks.push(Mark::Polyline(Polyline {
                        pts: vec![(x0, y0), (x0 + dy, y0 + dy)],
                        width: (0.8 * z).max(0.5),
                        color: hatch_color,
                        alpha: 0xB0,
                        dashes: None,
                    }));
                }
                offset_x += spacing;
            }
        }
        marks.push(Mark::Rect(rect));
        if edge_width > 0.0 {
            let pts = vec![
                (rx, ry),
                (rx + rw, ry),
                (rx + rw, ry + rh),
                (rx, ry + rh),
                (rx, ry),
            ];
            marks.push(Mark::Polyline(Polyline {
                pts,
                width: edge_width,
                color: edge_color,
                alpha: 0xFF,
                dashes: None,
            }));
        }
    }
}

fn grid_bounds(grid: &PlotGrid) -> Option<(f64, f64)> {
    let mut lo = f64::INFINITY;
    let mut hi = f64::NEG_INFINITY;
    for v in grid.z.iter().flatten() {
        if finite(*v) {
            lo = lo.min(*v);
            hi = hi.max(*v);
        }
    }
    if lo.is_finite() && hi.is_finite() {
        Some((lo, hi))
    } else {
        None
    }
}

fn grid_cell_rect(
    grid: &PlotGrid,
    layout: &FigureLayout,
    col: usize,
    row: usize,
) -> Option<(f32, f32, f32, f32)> {
    let nx = grid.x.len();
    let ny = grid.y.len();
    if nx < 2 || ny < 2 || col >= nx || row >= ny {
        return None;
    }
    let x0 = if col == 0 {
        grid.x[0] - (grid.x[1] - grid.x[0]) * 0.5
    } else {
        (grid.x[col - 1] + grid.x[col]) * 0.5
    };
    let x1 = if col + 1 < nx {
        (grid.x[col] + grid.x[col + 1]) * 0.5
    } else {
        grid.x[col] + (grid.x[col] - grid.x[col - 1]) * 0.5
    };
    let y0 = if row == 0 {
        grid.y[0] - (grid.y[1] - grid.y[0]) * 0.5
    } else {
        (grid.y[row - 1] + grid.y[row]) * 0.5
    };
    let y1 = if row + 1 < ny {
        (grid.y[row] + grid.y[row + 1]) * 0.5
    } else {
        grid.y[row] + (grid.y[row] - grid.y[row - 1]) * 0.5
    };
    let px0 = layout.map_x(x0);
    let px1 = layout.map_x(x1);
    let py0 = layout.map_y(y0);
    let py1 = layout.map_y(y1);
    Some((
        px0.min(px1),
        py0.min(py1),
        (px1 - px0).abs().max(0.5),
        (py1 - py0).abs().max(0.5),
    ))
}

fn add_heatmap(marks: &mut Vec<Mark>, plot: &Plot, layout: &FigureLayout, contour: bool, z: f32) {
    let Some(grid) = plot.grid.as_ref() else {
        add_markers(
            marks,
            plot,
            layout,
            "scatter",
            hex(&plot.color, 0x1F77B4),
            layout_paper_fallback(),
            z,
            true,
            &plot.cmap,
        );
        return;
    };
    let Some((lo, hi)) = grid_bounds(grid) else {
        return;
    };
    let span = if (hi - lo).abs() < 1e-12 {
        1.0
    } else {
        hi - lo
    };
    let nx = grid.x.len();
    let ny = grid.y.len();
    for row in 0..ny {
        for col in 0..nx {
            let Some(Some(value)) = grid.z.get(row * nx + col) else {
                continue;
            };
            let Some((x, y, w, h)) = grid_cell_rect(grid, layout, col, row) else {
                continue;
            };
            let frac = ((*value - lo) / span) as f32;
            marks.push(Mark::Rect(RectMark {
                x,
                y,
                w,
                h,
                color: cmap_color(&plot.cmap, frac),
                alpha: 0xFF,
            }));
        }
    }
    if contour {
        // Thin iso-lines on the interpolated grid, approximating matplotlib's
        // tricontour overlay.
        let levels = 7;
        for level_index in 1..=levels {
            let level = lo + span * level_index as f64 / (levels + 1) as f64;
            for row in 0..ny.saturating_sub(1) {
                for col in 0..nx.saturating_sub(1) {
                    let vals = [
                        grid.z.get(row * nx + col).copied().flatten(),
                        grid.z.get(row * nx + col + 1).copied().flatten(),
                        grid.z.get((row + 1) * nx + col + 1).copied().flatten(),
                        grid.z.get((row + 1) * nx + col).copied().flatten(),
                    ];
                    let Some((pts, _)) = marching_square(level, vals) else {
                        continue;
                    };
                    let corners = [
                        (grid.x[col], grid.y[row]),
                        (grid.x[col + 1], grid.y[row]),
                        (grid.x[col + 1], grid.y[row + 1]),
                        (grid.x[col], grid.y[row + 1]),
                    ];
                    let mut pix = Vec::new();
                    for (edge, t) in pts {
                        let (x0, y0) = corners[edge];
                        let (x1, y1) = corners[(edge + 1) % 4];
                        let xv = x0 + (x1 - x0) * t;
                        let yv = y0 + (y1 - y0) * t;
                        pix.push((layout.map_x(xv), layout.map_y(yv)));
                    }
                    if pix.len() == 2 {
                        add_polyline(marks, pix, 0.7 * z, 0x000000, 0x66, None);
                    } else if pix.len() == 4 {
                        add_polyline(marks, vec![pix[0], pix[1]], 0.7 * z, 0x000000, 0x66, None);
                        add_polyline(marks, vec![pix[2], pix[3]], 0.7 * z, 0x000000, 0x66, None);
                    }
                }
            }
        }
    }
}

/// Marching-squares edge intersections: returns (edge index, t) pairs.
fn marching_square(level: f64, vals: [Option<f64>; 4]) -> Option<(Vec<(usize, f64)>, ())> {
    let v: Vec<f64> = vals.into_iter().map(|o| o.unwrap_or(level)).collect();
    let edges = [(0, 1), (1, 2), (2, 3), (3, 0)];
    let mut out = Vec::new();
    for (edge, (a, b)) in edges.into_iter().enumerate() {
        let va = v[a] - level;
        let vb = v[b] - level;
        if (va <= 0.0 && vb > 0.0) || (va > 0.0 && vb <= 0.0) {
            let denom = vb - va;
            let t = if denom.abs() < 1e-12 {
                0.5
            } else {
                (-va / denom).clamp(0.0, 1.0)
            };
            out.push((edge, t));
        }
    }
    if out.len() >= 2 {
        Some((out, ()))
    } else {
        None
    }
}

fn layout_paper_fallback() -> u32 {
    0xFCFCF8
}

fn view3d_frame(view: &View3D, plot_rect: crate::layout::Rect) -> (f32, f32, f32, f32, f32) {
    let az = (view.azimuth as f32).to_radians();
    let el = (view.elevation.clamp(-89.0, 89.0) as f32).to_radians();
    let scale = plot_rect.w.min(plot_rect.h) * 0.40 * (view.zoom.clamp(0.15, 20.0) as f32);
    let cx = plot_rect.x + plot_rect.w * (0.5 + view.pan_x as f32);
    let cy = plot_rect.y + plot_rect.h * (0.52 + view.pan_y as f32);
    (az, el, scale, cx, cy)
}

#[allow(clippy::type_complexity)]
fn project_3d(
    xs: &[f64],
    ys: &[f64],
    zs: &[f64],
    plot_rect: crate::layout::Rect,
    view: &View3D,
) -> (Vec<(f32, f32)>, Vec<f32>, Option<(f64, f64)>) {
    if xs.is_empty() || ys.is_empty() || zs.is_empty() {
        return (Vec::new(), Vec::new(), None);
    }
    let min_x = xs.iter().cloned().fold(f64::INFINITY, f64::min);
    let max_x = xs.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let min_y = ys.iter().cloned().fold(f64::INFINITY, f64::min);
    let max_y = ys.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let min_z = zs.iter().cloned().fold(f64::INFINITY, f64::min);
    let max_z = zs.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let span_x = (max_x - min_x).max(1e-12);
    let span_y = (max_y - min_y).max(1e-12);
    let span_z = (max_z - min_z).max(1e-12);
    let (az, el, scale, cx, cy) = view3d_frame(view, plot_rect);
    let (sin_az, cos_az) = az.sin_cos();
    let (sin_el, cos_el) = el.sin_cos();
    let n = xs.len().min(ys.len()).min(zs.len());
    let mut points = Vec::with_capacity(n);
    let mut depths = Vec::with_capacity(n);
    for i in 0..n {
        let nx = ((xs[i] - min_x) / span_x * 2.0 - 1.0) as f32;
        let ny = ((ys[i] - min_y) / span_y * 2.0 - 1.0) as f32;
        let nz = ((zs[i] - min_z) / span_z * 2.0 - 1.0) as f32;
        let xr = nx * cos_az - ny * sin_az;
        let yr = nx * sin_az + ny * cos_az;
        let sx = cx + xr * scale;
        let sy = cy - (nz * cos_el - yr * sin_el) * scale;
        points.push((sx, sy));
        depths.push(yr * cos_el + nz * sin_el);
    }
    (points, depths, Some((min_z, max_z)))
}

fn add_3d_axes(
    marks: &mut Vec<Mark>,
    layout: &FigureLayout,
    style: &FigureStyle,
    view: &View3D,
    z: f32,
) {
    let plot = layout.plot;
    let corners_x = [-1.0, 1.0, 1.0, -1.0, -1.0, 1.0, 1.0, -1.0];
    let corners_y = [-1.0, -1.0, 1.0, 1.0, -1.0, -1.0, 1.0, 1.0];
    let corners_z = [-1.0, -1.0, -1.0, -1.0, 1.0, 1.0, 1.0, 1.0];
    let (az, el, scale, cx, cy) = view3d_frame(view, plot);
    let (sin_az, cos_az) = az.sin_cos();
    let (sin_el, cos_el) = el.sin_cos();
    let project = |nx: f32, ny: f32, nz: f32| -> (f32, f32) {
        let xr = nx * cos_az - ny * sin_az;
        let yr = nx * sin_az + ny * cos_az;
        (cx + xr * scale, cy - (nz * cos_el - yr * sin_el) * scale)
    };
    let pts: Vec<(f32, f32)> = (0..8)
        .map(|i| {
            project(
                corners_x[i] as f32,
                corners_y[i] as f32,
                corners_z[i] as f32,
            )
        })
        .collect();
    for (a, b) in [
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 0),
        (4, 5),
        (5, 6),
        (6, 7),
        (7, 4),
        (0, 4),
        (1, 5),
        (2, 6),
        (3, 7),
    ] {
        add_polyline(
            marks,
            vec![pts[a], pts[b]],
            0.8 * z,
            style.ink_secondary,
            0x80,
            None,
        );
    }
}

fn add_3d(
    marks: &mut Vec<Mark>,
    plot: &Plot,
    layout: &FigureLayout,
    style: &FigureStyle,
    view: &View3D,
    z: f32,
) {
    let style_name = plot_style(plot);
    let color = hex(&plot.color, 0x1F77B4);
    add_3d_axes(marks, layout, style, view, z);
    if style_name == "3d scatter" {
        let xs: Vec<f64> = plot.points.iter().map(|p| p[0]).collect();
        let ys: Vec<f64> = plot.points.iter().map(|p| p[1]).collect();
        let zs: Vec<f64> = (0..plot.points.len())
            .map(|i| plot.z.get(i).copied().unwrap_or(0.0))
            .collect();
        let (pts, depths, zrange) = project_3d(&xs, &ys, &zs, layout.plot, view);
        if pts.is_empty() {
            return;
        }
        let mut order: Vec<usize> = (0..pts.len()).collect();
        order.sort_by(|&a, &b| {
            depths[a]
                .partial_cmp(&depths[b])
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        let (zmin, zmax) = zrange.unwrap_or((0.0, 1.0));
        let zspan = if (zmax - zmin).abs() < 1e-12 {
            1.0
        } else {
            zmax - zmin
        };
        let radius = (plot.symbol_size.clamp(1.0, 80.0) as f32 * 0.55 * z).max(2.0 * z);
        let shape = marker_for(plot, &style_name).unwrap_or(MarkerShape::Circle);
        let stride = (order.len() / 1200).max(1);
        for &idx in order.iter().step_by(stride) {
            let frac = ((zs[idx] - zmin) / zspan) as f32;
            let c = cmap_color(&plot.cmap, frac);
            marks.push(Mark::Marker(MarkerMark {
                x: pts[idx].0,
                y: pts[idx].1,
                radius,
                shape,
                stroke: c,
                fill: c,
                stroke_width: (0.7 * z).max(0.4),
            }));
        }
        return;
    }
    // 3D surface from the interpolated grid.
    let Some(grid) = plot.grid.as_ref() else {
        return;
    };
    let nx = grid.x.len();
    let ny = grid.y.len();
    if nx < 2 || ny < 2 {
        return;
    }
    let n = nx * ny;
    let mut xs = Vec::with_capacity(n);
    let mut ys = Vec::with_capacity(n);
    let mut zs = Vec::with_capacity(n);
    let mut valid = Vec::with_capacity(n);
    for row in 0..ny {
        for col in 0..nx {
            let zval = grid.z.get(row * nx + col).copied().flatten();
            xs.push(grid.x[col]);
            ys.push(grid.y[row]);
            zs.push(zval.unwrap_or(f64::NAN));
            valid.push(zval.is_some());
        }
    }
    let finite_zs: Vec<f64> = zs.iter().copied().filter(|v| finite(*v)).collect();
    if finite_zs.is_empty() {
        return;
    }
    let zlo = finite_zs.iter().cloned().fold(f64::INFINITY, f64::min);
    let zhi = finite_zs.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let zspan = if (zhi - zlo).abs() < 1e-12 {
        1.0
    } else {
        zhi - zlo
    };
    let fill_nan = |zs: &mut Vec<f64>| {
        for v in zs.iter_mut() {
            if !finite(*v) {
                *v = zlo;
            }
        }
    };
    let mut fill_zs = zs.clone();
    fill_nan(&mut fill_zs);
    let (pts, _depths, _zrange) = project_3d(&xs, &ys, &fill_zs, layout.plot, view);
    if pts.len() != n {
        return;
    }
    let width = (plot.line_width.clamp(0.25, 30.0) as f32 * 0.55 * z).max(0.7 * z);
    // Rows.
    for row in 0..ny {
        let mut segment = Vec::new();
        let mut z_sum = 0.0;
        let mut z_count = 0usize;
        for col in 0..nx {
            let idx = row * nx + col;
            if valid[idx] {
                segment.push(pts[idx]);
                z_sum += (zs[idx] - zlo) / zspan;
                z_count += 1;
            } else {
                if segment.len() >= 2 {
                    let frac = (z_sum / z_count.max(1) as f64) as f32;
                    add_polyline(
                        marks,
                        std::mem::take(&mut segment),
                        width,
                        cmap_color(&plot.cmap, frac),
                        0xFF,
                        None,
                    );
                } else {
                    segment.clear();
                }
                z_sum = 0.0;
                z_count = 0;
            }
        }
        if segment.len() >= 2 {
            let frac = (z_sum / z_count.max(1) as f64) as f32;
            add_polyline(
                marks,
                segment,
                width,
                cmap_color(&plot.cmap, frac),
                0xFF,
                None,
            );
        }
    }
    // Columns.
    for col in 0..nx {
        let mut segment = Vec::new();
        let mut z_sum = 0.0;
        let mut z_count = 0usize;
        for row in 0..ny {
            let idx = row * nx + col;
            if valid[idx] {
                segment.push(pts[idx]);
                z_sum += (zs[idx] - zlo) / zspan;
                z_count += 1;
            } else {
                if segment.len() >= 2 {
                    let frac = (z_sum / z_count.max(1) as f64) as f32;
                    add_polyline(
                        marks,
                        std::mem::take(&mut segment),
                        width * 0.8,
                        cmap_color(&plot.cmap, frac),
                        0xFF,
                        None,
                    );
                } else {
                    segment.clear();
                }
                z_sum = 0.0;
                z_count = 0;
            }
        }
        if segment.len() >= 2 {
            let frac = (z_sum / z_count.max(1) as f64) as f32;
            add_polyline(
                marks,
                segment,
                width * 0.8,
                cmap_color(&plot.cmap, frac),
                0xFF,
                None,
            );
        }
    }
    let _ = color;
}

/// Build the ordered data marks for one panel.
fn add_drawing_marks(fig: &Figure, layout: &FigureLayout, marks: &mut Vec<Mark>, z: f32) {
    for drawing in fig.drawings.iter() {
        if !drawing.visible {
            continue;
        }
        let kind = drawing.kind.trim().to_ascii_lowercase();
        match kind.as_str() {
            "rectangle" | "ellipse" | "hline" | "vline" | "arrow" | "ray" | "trendline" => {}
            _ => continue,
        }
        let color = hex(&drawing.color, 0x4C8DFF);
        let width = (drawing.line_width.max(0.1) as f32) * z;
        let fill_color = drawing
            .fill
            .as_ref()
            .filter(|value| !value.trim().is_empty())
            .map(|value| hex(value, color));
        let fill_alpha = ((drawing.fill_opacity.clamp(0.0, 1.0)) * 255.0).round() as u8;
        match kind.as_str() {
            "rectangle" | "ellipse" => {
                let (x1, x2) = if drawing.x1 <= drawing.x2 {
                    (drawing.x1, drawing.x2)
                } else {
                    (drawing.x2, drawing.x1)
                };
                let (y1, y2) = if drawing.y1 <= drawing.y2 {
                    (drawing.y1, drawing.y2)
                } else {
                    (drawing.y2, drawing.y1)
                };
                if kind == "rectangle" {
                    let (px, py) = layout.map(x1, y2);
                    let (px2, py2) = layout.map(x2, y1);
                    let rect = RectMark {
                        x: px.min(px2),
                        y: py.min(py2),
                        w: (px2 - px).abs().max(1.0),
                        h: (py2 - py).abs().max(1.0),
                        color: fill_color.unwrap_or(color),
                        alpha: if fill_color.is_some() {
                            fill_alpha.max(24)
                        } else {
                            0
                        },
                    };
                    if fill_color.is_some() {
                        marks.push(Mark::Rect(rect));
                    }
                    let rx = px.min(px2);
                    let ry = py.min(py2);
                    let rw = (px2 - px).abs();
                    let rh = (py2 - py).abs();
                    if !drawing.hatch.trim().is_empty() && rw > 1.0 && rh > 1.0 {
                        let spacing = (7.0 * z).max(3.0);
                        let mut d = -rh;
                        while d < rw {
                            let x0 = rx + d.max(0.0);
                            let y0 = if d < 0.0 { ry - d } else { ry };
                            let len = (rh - (y0 - ry)).min(rw - (x0 - rx));
                            if len > 0.5 {
                                marks.push(Mark::Polyline(Polyline {
                                    pts: vec![(x0, y0), (x0 + len, y0 + len)],
                                    width: (0.8 * z).max(0.5),
                                    color: drawing
                                        .fill
                                        .as_ref()
                                        .map(|f| hex(f, color))
                                        .unwrap_or(color),
                                    alpha: 0xA0,
                                    dashes: None,
                                }));
                            }
                            d += spacing;
                        }
                    }
                    if fill_color.is_none() || width > 0.0 {
                        marks.push(Mark::Polyline(Polyline {
                            pts: vec![
                                (rx, ry),
                                (rx + rw, ry),
                                (rx + rw, ry + rh),
                                (rx, ry + rh),
                                (rx, ry),
                            ],
                            width,
                            color,
                            alpha: 0xFF,
                            dashes: None,
                        }));
                    }
                } else {
                    let cx_data = (x1 + x2) * 0.5;
                    let cy_data = (y1 + y2) * 0.5;
                    let rx_data = ((x2 - x1) * 0.5).abs();
                    let ry_data = ((y2 - y1) * 0.5).abs();
                    let mut pts: Vec<(f32, f32)> = Vec::with_capacity(25);
                    for i in 0..24 {
                        let angle = i as f64 / 24.0 * std::f64::consts::TAU;
                        let (px, py) = layout.map(
                            cx_data + rx_data * angle.cos(),
                            cy_data + ry_data * angle.sin(),
                        );
                        pts.push((px, py));
                    }
                    if let Some(fc) = fill_color {
                        marks.push(Mark::Polygon(Polygon {
                            pts: pts.clone(),
                            color: fc,
                            alpha: fill_alpha.max(24),
                        }));
                    }
                    pts.push(pts[0]);
                    marks.push(Mark::Polyline(Polyline {
                        pts,
                        width,
                        color,
                        alpha: 0xFF,
                        dashes: None,
                    }));
                }
            }
            "hline" => {
                let y = layout.map(0.0, drawing.y1).1;
                marks.push(Mark::Polyline(Polyline {
                    pts: vec![(layout.plot.x, y), (layout.plot.right(), y)],
                    width,
                    color,
                    alpha: 0xFF,
                    dashes: None,
                }));
            }
            "vline" => {
                let x = layout.map(drawing.x1, 0.0).0;
                marks.push(Mark::Polyline(Polyline {
                    pts: vec![(x, layout.plot.y), (x, layout.plot.bottom())],
                    width,
                    color,
                    alpha: 0xFF,
                    dashes: None,
                }));
            }
            "arrow" | "ray" | "trendline" => {
                let (mut x2, mut y2) = (drawing.x2, drawing.y2);
                if kind == "ray" {
                    let dx = x2 - drawing.x1;
                    let dy = y2 - drawing.y1;
                    let mut scale = 1.0_f64;
                    if dx.abs() > 1e-12 {
                        scale = scale.max(((layout.x_range[1] - drawing.x1) / dx).abs());
                        scale = scale.max(((layout.x_range[0] - drawing.x1) / dx).abs());
                    }
                    if dy.abs() > 1e-12 {
                        scale = scale.max(((layout.y_range[1] - drawing.y1) / dy).abs());
                        scale = scale.max(((layout.y_range[0] - drawing.y1) / dy).abs());
                    }
                    x2 = drawing.x1 + dx * scale;
                    y2 = drawing.y1 + dy * scale;
                }
                let (x1p, y1p) = layout.map(drawing.x1, drawing.y1);
                let (x2p, y2p) = layout.map(x2, y2);
                marks.push(Mark::Polyline(Polyline {
                    pts: vec![(x1p, y1p), (x2p, y2p)],
                    width,
                    color,
                    alpha: 0xFF,
                    dashes: None,
                }));
                if kind == "arrow" {
                    let dx = x2p - x1p;
                    let dy = y2p - y1p;
                    let len = (dx * dx + dy * dy).sqrt().max(1e-6);
                    let ux = dx / len;
                    let uy = dy / len;
                    let head = (8.0 * z).max(4.0);
                    let px = -uy;
                    let py = ux;
                    for side in [-1.0_f32, 1.0_f32] {
                        marks.push(Mark::Polyline(Polyline {
                            pts: vec![
                                (x2p, y2p),
                                (
                                    x2p - ux * head + px * head * 0.55 * side,
                                    y2p - uy * head + py * head * 0.55 * side,
                                ),
                            ],
                            width,
                            color,
                            alpha: 0xFF,
                            dashes: None,
                        }));
                    }
                }
            }
            _ => {}
        }
    }
}

pub fn build_panel_marks(
    fig: &Figure,
    layout: &FigureLayout,
    style: &FigureStyle,
    z: f32,
    line_scale: f32,
) -> Vec<Mark> {
    let mut marks = Vec::new();
    add_drawing_marks(fig, layout, &mut marks, z);
    let plot_rect = layout.plot;
    // Draw each plot in order, matching matplotlib's series order.
    for plot in fig.plots.iter().filter(|p| !p.hidden) {
        let kind = plot_style(plot);
        let color = hex(&plot.color, 0x1F77B4);
        let width = (plot.line_width.clamp(0.25, 30.0) as f32 * line_scale * z).max(0.4);
        let dashes = dashes_for(plot, z);
        let fill_alpha = (plot.fill_opacity.clamp(0.0, 1.0) * 255.0).round() as u8;
        if plot.fill && !is_z_style(&kind) && kind != "area" && plot.points.len() >= 2 {
            {
                let pts = mapped_points(plot, layout);
                if pts.len() >= 2 {
                    let baseline = layout.map_y(0.0).clamp(plot_rect.y, plot_rect.bottom());
                    let mut poly = vec![(pts[0].0, baseline)];
                    poly.extend(pts.iter().copied());
                    poly.push((pts.last().unwrap().0, baseline));
                    marks.push(Mark::Polygon(Polygon {
                        pts: poly,
                        color,
                        alpha: fill_alpha,
                    }));
                }
            }
        }
        match kind.as_str() {
            "line" => {
                let pts = mapped_points(plot, layout);
                add_polyline(&mut marks, pts, width, color, 0xFF, dashes);
            }
            "line+symbol" => {
                let pts = mapped_points(plot, layout);
                add_polyline(&mut marks, pts, width, color, 0xFF, dashes);
                add_markers(
                    &mut marks,
                    plot,
                    layout,
                    &kind,
                    color,
                    style.paper_bg,
                    z,
                    false,
                    &plot.cmap,
                );
            }
            "scatter" => {
                add_markers(
                    &mut marks,
                    plot,
                    layout,
                    &kind,
                    color,
                    style.paper_bg,
                    z,
                    false,
                    &plot.cmap,
                );
            }
            "area" => {
                let pts = mapped_points(plot, layout);
                if pts.len() >= 2 {
                    let baseline = layout.map_y(0.0).clamp(plot_rect.y, plot_rect.bottom());
                    let mut poly = vec![(pts[0].0, baseline)];
                    poly.extend(pts.iter().copied());
                    poly.push((pts.last().unwrap().0, baseline));
                    marks.push(Mark::Polygon(Polygon {
                        pts: poly,
                        color,
                        alpha: fill_alpha,
                    }));
                    add_polyline(&mut marks, pts, width, color, 0xFF, dashes);
                }
            }
            "step" => {
                let pts = step_mid_points(&mapped_points(plot, layout));
                add_polyline(&mut marks, pts, width, color, 0xFF, dashes);
            }
            "bar" => add_bars(&mut marks, plot, layout, color, z),
            "errorbar" => {
                const MAX_POINTS: usize = 600;
                let stride = (plot.points.len() / MAX_POINTS).max(1);
                let pts: Vec<(f32, f32)> = plot
                    .points
                    .iter()
                    .step_by(stride)
                    .map(|p| map_point(plot, layout, p[0], p[1]))
                    .collect();
                add_polyline(&mut marks, pts, width, color, 0xFF, dashes);
                add_errorbars(&mut marks, plot, layout, color, z, line_scale);
                add_markers(
                    &mut marks,
                    plot,
                    layout,
                    &kind,
                    color,
                    style.paper_bg,
                    z,
                    false,
                    &plot.cmap,
                );
            }
            "color-mapped scatter" => {
                add_markers(
                    &mut marks,
                    plot,
                    layout,
                    &kind,
                    color,
                    style.paper_bg,
                    z,
                    true,
                    &plot.cmap,
                );
            }
            "heatmap" => add_heatmap(&mut marks, plot, layout, false, z),
            "contour" => add_heatmap(&mut marks, plot, layout, true, z),
            "3d scatter" | "3d surface" => add_3d(&mut marks, plot, layout, style, &fig.view3d, z),
            _ => {
                let pts = mapped_points(plot, layout);
                add_polyline(&mut marks, pts, width, color, 0xFF, dashes);
            }
        }
    }
    marks
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::figure_style;
    use crate::layout::{FigureLayout, Rect};

    #[test]
    fn view3d_rotation_zoom_and_pan_change_projection() {
        let xs = vec![0.0, 1.0, 0.0, 1.0];
        let ys = vec![0.0, 0.0, 1.0, 1.0];
        let zs = vec![0.0, 0.5, 0.25, 1.0];
        let plot = Rect::new(0.0, 0.0, 400.0, 300.0);
        let base = View3D::default();
        let (p0, _, _) = project_3d(&xs, &ys, &zs, plot, &base);

        let rotated = View3D {
            azimuth: 20.0,
            elevation: 50.0,
            ..View3D::default()
        };
        let (p1, _, _) = project_3d(&xs, &ys, &zs, plot, &rotated);
        assert!(p0 != p1, "rotation should move projected points");

        let zoomed = View3D {
            zoom: 2.0,
            ..View3D::default()
        };
        let (p2, _, _) = project_3d(&xs, &ys, &zs, plot, &zoomed);
        let cx = 200.0;
        let cy = 156.0;
        let d0 = ((p0[0].0 - cx).powi(2) + (p0[0].1 - cy).powi(2)).sqrt();
        let d2 = ((p2[0].0 - cx).powi(2) + (p2[0].1 - cy).powi(2)).sqrt();
        assert!((d2 - d0 * 2.0).abs() < 1.0, "zoom should scale projection");

        let panned = View3D {
            pan_x: 0.1,
            pan_y: -0.2,
            ..View3D::default()
        };
        let (p3, _, _) = project_3d(&xs, &ys, &zs, plot, &panned);
        assert!((p3[0].0 - p0[0].0 - 40.0).abs() < 0.1);
        assert!((p3[0].1 - p0[0].1 + 60.0).abs() < 0.1);
    }

    #[test]
    fn area_fill_uses_series_color_at_twenty_five_percent() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.plots = vec![Plot {
            style_kind: "area".into(),
            color: "#112233".into(),
            points: vec![[0.0, 0.0], [1.0, 1.0]],
            ..Plot::default()
        }];
        let layout = FigureLayout::compute(&fig);
        let style = figure_style(&fig);
        let marks = build_panel_marks(&fig, &layout, &style, 1.0, 1.0);
        let polygon = marks
            .iter()
            .find_map(|m| match m {
                Mark::Polygon(p) => Some(p),
                _ => None,
            })
            .expect("area plot should draw a polygon");
        assert_eq!(polygon.color, 0x112233);
        assert_eq!(polygon.alpha, 0x26);

        fig.plots[0].fill_opacity = 0.5;
        let marks = build_panel_marks(&fig, &layout, &style, 1.0, 1.0);
        let alpha = marks
            .iter()
            .find_map(|m| match m {
                Mark::Polygon(p) => Some(p.alpha),
                _ => None,
            })
            .expect("area plot should draw a polygon");
        assert_eq!(alpha, 0x80);
    }

    #[test]
    fn only_3d_styles_are_marked_as_3d_panels() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.plots = vec![Plot {
            style_kind: "line".into(),
            panel: 0,
            ..Plot::default()
        }];
        assert!(!panel_is_3d(&fig));
        fig.plots.push(Plot {
            style_kind: "3d surface".into(),
            panel: 1,
            ..Plot::default()
        });
        assert!(panel_is_3d(&fig));
        assert!(panel_index_is_3d(&fig, 1, true));
        assert!(!panel_index_is_3d(&fig, 0, true));
    }
}
