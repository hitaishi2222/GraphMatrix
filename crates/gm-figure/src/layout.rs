//! Deterministic figure geometry shared by rendering, hit-testing and tests.

use gm_bridge::{Figure, Plot};

pub const PAPER_W: f32 = 660.0;
pub const PAPER_H: f32 = 440.0;
pub const PLOT_X: f32 = 76.0;
pub const PLOT_Y: f32 = 71.0;
pub const PLOT_W: f32 = 538.0;
pub const PLOT_H: f32 = 308.0;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rect {
    pub x: f32,
    pub y: f32,
    pub w: f32,
    pub h: f32,
}

impl Rect {
    pub const fn new(x: f32, y: f32, w: f32, h: f32) -> Self {
        Self { x, y, w, h }
    }

    pub fn right(&self) -> f32 {
        self.x + self.w
    }

    pub fn bottom(&self) -> f32 {
        self.y + self.h
    }

    pub fn contains(&self, x: f32, y: f32) -> bool {
        x >= self.x && y >= self.y && x <= self.right() && y <= self.bottom()
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct FigureLayout {
    pub paper: Rect,
    pub plot: Rect,
    pub title: Rect,
    pub subtitle: Rect,
    pub legend: Rect,
    pub annotation: Rect,
    pub hover_point: (f32, f32),
    pub hover_x_badge: Rect,
    pub hover_y_badge: Rect,
    pub hover_readout: Rect,
    pub x_label: Rect,
    pub y_label: Rect,
    pub x_range: [f64; 2],
    pub y_range: [f64; 2],
    pub x_log: bool,
    pub y_log: bool,
    pub x_ticks: Vec<(f64, String)>,
    pub y_ticks: Vec<(f64, String)>,
}

pub fn annotation_box_size(fig: &Figure) -> (f32, f32) {
    let chars = fig.annotation.text.chars().count() as f32;
    let w = (chars * 6.6 + 20.0).max(44.0);
    (w, 22.0)
}

fn axis_t(value: f64, min: f64, max: f64, log: bool) -> f64 {
    if log {
        let lo = min.max(1e-12);
        let hi = max.max(lo * 1.000001);
        let v = value.max(1e-12);
        if (hi.ln() - lo.ln()).abs() < f64::EPSILON {
            0.5
        } else {
            (v.ln() - lo.ln()) / (hi.ln() - lo.ln())
        }
    } else if (max - min).abs() < f64::EPSILON {
        0.5
    } else {
        (value - min) / (max - min)
    }
}

impl FigureLayout {
    pub fn compute(fig: &Figure) -> Self {
        let plot = Rect::new(PLOT_X, PLOT_Y, PLOT_W, PLOT_H);
        let (aw, ah) = annotation_box_size(fig);
        let (ax, ay) = map_data(fig, &plot, fig.annotation.x, fig.annotation.y);
        let annotation = Rect::new(ax - aw * 0.5, ay - ah * 0.5, aw, ah);
        let (hx, hy) = map_data(fig, &plot, fig.hover.x, fig.hover.y);
        let x_log = fig.x_scale.eq_ignore_ascii_case("log");
        let y_log = fig.y_scale.eq_ignore_ascii_case("log");
        let x_ticks = if x_log {
            log_ticks(fig.x_range[0], fig.x_range[1], 5)
        } else {
            nice_ticks(fig.x_range[0], fig.x_range[1], 5)
        };
        let y_ticks = if y_log {
            log_ticks(fig.y_range[0], fig.y_range[1], 4)
        } else {
            nice_ticks(fig.y_range[0], fig.y_range[1], 4)
        };
        Self {
            paper: Rect::new(0.0, 0.0, PAPER_W, PAPER_H),
            plot,
            title: Rect::new(0.0, 20.0, PAPER_W, 22.0),
            subtitle: Rect::new(0.0, 44.0, PAPER_W, 14.0),
            legend: Rect::new(486.0, 88.0, 118.0, 46.0),
            annotation,
            hover_point: (hx, hy),
            hover_x_badge: Rect::new(
                (hx - 21.0).clamp(plot.x - 22.0, plot.right() - 20.0),
                plot.bottom() + 5.0,
                42.0,
                17.0,
            ),
            hover_y_badge: Rect::new(52.0, hy - 8.5, 46.0, 17.0),
            hover_readout: Rect::new(
                (hx - 172.0).clamp(8.0, PAPER_W - 160.0),
                hy + 28.0,
                152.0,
                66.0,
            ),
            x_label: Rect::new(PLOT_X, 404.0, PLOT_W, 18.0),
            y_label: Rect::new(8.0, PLOT_Y + 62.0, 18.0, PLOT_H - 124.0),
            x_range: fig.x_range,
            y_range: fig.y_range,
            x_log,
            y_log,
            x_ticks,
            y_ticks,
        }
    }

    /// Return a copy with every screen-space rectangle and point scaled by
    /// `z` (used for whole-page zoom). Data domains and tick values stay the
    /// same; `map` then projects through the scaled plot rectangle.
    pub fn scaled(&self, z: f32) -> Self {
        let r = |rect: Rect| Rect::new(rect.x * z, rect.y * z, rect.w * z, rect.h * z);
        let mut out = self.clone();
        out.paper = r(self.paper);
        out.plot = r(self.plot);
        out.title = r(self.title);
        out.subtitle = r(self.subtitle);
        out.legend = r(self.legend);
        out.annotation = r(self.annotation);
        out.hover_point = (self.hover_point.0 * z, self.hover_point.1 * z);
        out.hover_x_badge = r(self.hover_x_badge);
        out.hover_y_badge = r(self.hover_y_badge);
        out.hover_readout = r(self.hover_readout);
        out.x_label = r(self.x_label);
        out.y_label = r(self.y_label);
        out
    }

    pub fn map(&self, x: f64, y: f64) -> (f32, f32) {
        let tx = axis_t(x, self.x_range[0], self.x_range[1], self.x_log);
        let ty = axis_t(y, self.y_range[0], self.y_range[1], self.y_log);
        (
            self.plot.x + tx as f32 * self.plot.w,
            self.plot.bottom() - ty as f32 * self.plot.h,
        )
    }

    pub fn map_x(&self, x: f64) -> f32 {
        let tx = axis_t(x, self.x_range[0], self.x_range[1], self.x_log);
        self.plot.x + tx as f32 * self.plot.w
    }

    pub fn map_y(&self, y: f64) -> f32 {
        let ty = axis_t(y, self.y_range[0], self.y_range[1], self.y_log);
        self.plot.bottom() - ty as f32 * self.plot.h
    }

    /// Hit-test the annotation box (the only movable label in the demo model).
    pub fn hit_annotation(&self, x: f32, y: f32) -> bool {
        self.annotation.contains(x, y)
    }
}

/// Apply the interactive view transform (zoom factor + pixel pan) to a copy
/// of the figure's axis domains. The model keeps its base ranges; rendering
/// maps series, annotations, hover and reference lines through this view.
pub fn view_figure(base: &Figure, zoom: f64, pan: (f32, f32)) -> Figure {
    let mut fig = base.clone();
    let zoom = zoom.clamp(0.05, 32.0);
    if (zoom - 1.0).abs() < 1e-9 && pan.0.abs() < 1e-6 && pan.1.abs() < 1e-6 {
        return fig;
    }
    let (x0, x1) = (base.x_range[0], base.x_range[1]);
    let (y0, y1) = (base.y_range[0], base.y_range[1]);
    let x_span = (x1 - x0) / zoom;
    let y_span = (y1 - y0) / zoom;
    let cx = (x0 + x1) * 0.5 - (pan.0 as f64 / PLOT_W as f64) * x_span;
    let cy = (y0 + y1) * 0.5 + (pan.1 as f64 / PLOT_H as f64) * y_span;
    fig.x_range = [cx - x_span * 0.5, cx + x_span * 0.5];
    fig.y_range = [cy - y_span * 0.5, cy + y_span * 0.5];
    fig
}

/// Generate nice, evenly spaced ticks and labels for a linear axis.
pub fn nice_ticks(min: f64, max: f64, target: usize) -> Vec<(f64, String)> {
    if !min.is_finite() || !max.is_finite() || max <= min {
        return Vec::new();
    }
    let span = max - min;
    let raw = span / target.max(1) as f64;
    if raw <= 0.0 || !raw.is_finite() {
        return Vec::new();
    }
    let magnitude = 10.0f64.powf(raw.log10().floor());
    let normalized = raw / magnitude;
    let nice = if normalized <= 1.0 {
        1.0
    } else if normalized <= 2.0 {
        2.0
    } else if normalized <= 2.5 {
        2.5
    } else if normalized <= 5.0 {
        5.0
    } else {
        10.0
    };
    let step = nice * magnitude;
    let decimals = decimals_for_step(step);
    let eps = step * 1e-9;
    let mut values = Vec::new();
    let first = (min / step).ceil() * step;
    let mut value = first;
    for _ in 0..200 {
        if value > max + eps {
            break;
        }
        let v = if value.abs() < eps { 0.0 } else { value };
        values.push((v, format_tick_value(v, decimals)));
        value += step;
    }
    values
}

/// Generate log-spaced ticks (1, 2, 5 × 10^n) inside a positive domain.
pub fn log_ticks(min: f64, max: f64, target: usize) -> Vec<(f64, String)> {
    if !min.is_finite() || !max.is_finite() || max <= min {
        return Vec::new();
    }
    let lo = min.max(1e-12);
    let hi = max.max(lo * 10.0);
    let start_exp = lo.log10().floor() as i32;
    let end_exp = hi.log10().ceil() as i32;
    let mut values = Vec::new();
    for exp in start_exp..=end_exp {
        for mult in [1.0, 2.0, 5.0] {
            let v = mult * 10f64.powi(exp);
            if v >= lo * 0.999999 && v <= hi * 1.000001 {
                values.push(v);
            }
        }
    }
    if values.len() > target * 2 + 2 {
        // Keep full decades if the range spans many orders of magnitude.
        let decades: Vec<f64> = values
            .iter()
            .cloned()
            .filter(|v| {
                let e = v.log10();
                (e - e.round()).abs() < 1e-6
            })
            .collect();
        if decades.len() >= 2 {
            values = decades;
        }
    }
    values
        .into_iter()
        .map(|v| (v, format_log_tick(v)))
        .collect()
}

fn format_log_tick(value: f64) -> String {
    let exp = value.log10();
    if (exp - exp.round()).abs() < 1e-6 {
        format!("10^{}", exp.round() as i32)
    } else if value >= 0.01 && value < 100000.0 {
        let text = format!("{value:.3}");
        text.trim_end_matches('0').trim_end_matches('.').to_string()
    } else {
        format!("{value:.0e}")
    }
}

fn decimals_for_step(step: f64) -> usize {
    for p in 0..=5 {
        let scaled = step * 10f64.powi(p);
        if (scaled - scaled.round()).abs() < 1e-6 {
            return p as usize;
        }
    }
    4
}

fn format_tick_value(value: f64, decimals: usize) -> String {
    let text = format!("{value:.decimals$}");
    let text = if text.starts_with('-') && text[1..].chars().all(|c| c == '0' || c == '.') {
        format!("0{}", &text[text.find('.').unwrap_or(text.len())..])
    } else {
        text
    };
    text.replace('-', "−")
}

/// Map normalized data coordinates: x in [0, 1] corresponds to `x_range`,
/// y in [-1, 1] corresponds to `y_range`.
pub fn map_data(fig: &Figure, plot: &Rect, x: f64, y: f64) -> (f32, f32) {
    let x_log = fig.x_scale.eq_ignore_ascii_case("log");
    let y_log = fig.y_scale.eq_ignore_ascii_case("log");
    let tx = axis_t(x, fig.x_range[0], fig.x_range[1], x_log);
    let ty = axis_t(y, fig.y_range[0], fig.y_range[1], y_log);
    (
        plot.x + tx as f32 * plot.w,
        plot.bottom() - ty as f32 * plot.h,
    )
}

/// Map a paper-local pixel back into data coordinates.
pub fn unmap_data(fig: &Figure, plot: &Rect, px: f32, py: f32) -> (f64, f64) {
    let x_log = fig.x_scale.eq_ignore_ascii_case("log");
    let y_log = fig.y_scale.eq_ignore_ascii_case("log");
    let tx = ((px - plot.x) / plot.w) as f64;
    let ty = ((plot.bottom() - py) / plot.h) as f64;
    let (x0, x1) = (fig.x_range[0], fig.x_range[1]);
    let (y0, y1) = (fig.y_range[0], fig.y_range[1]);
    let x = if x_log {
        let (lo, hi) = (x0.max(1e-12), x1.max(x0.max(1e-12) * 1.000001));
        (lo * (hi / lo).powf(tx)).max(1e-12)
    } else {
        x0 + tx * (x1 - x0)
    };
    let y = if y_log {
        let (lo, hi) = (y0.max(1e-12), y1.max(y0.max(1e-12) * 1.000001));
        (lo * (hi / lo).powf(ty)).max(1e-12)
    } else {
        y0 + ty * (y1 - y0)
    };
    (x, y)
}

/// Interpolate the plotted y value at a given data x (linear scan; series are
/// sorted by x). Returns `None` when outside the sampled domain.
pub fn sample_series(points: &[[f64; 2]], x: f64) -> Option<f64> {
    if points.is_empty() {
        return None;
    }
    if x < points[0][0] || x > points[points.len() - 1][0] {
        return None;
    }
    let mut lo = 0usize;
    let mut hi = points.len() - 1;
    while hi - lo > 1 {
        let mid = (lo + hi) / 2;
        if points[mid][0] <= x {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    let (x0, y0) = (points[lo][0], points[lo][1]);
    let (x1, y1) = (points[hi][0], points[hi][1]);
    if (x1 - x0).abs() < f64::EPSILON {
        Some(y0)
    } else {
        let t = (x - x0) / (x1 - x0);
        Some(y0 + t * (y1 - y0))
    }
}

/// Nearest plotted point to a cursor in data space.
pub fn nearest_point(points: &[[f64; 2]], x: f64, y: f64) -> Option<(usize, [f64; 2])> {
    let mut best: Option<(usize, f64)> = None;
    for (i, p) in points.iter().enumerate() {
        let dx = p[0] - x;
        let dy = p[1] - y;
        let d = dx * dx + dy * dy;
        if best.is_none_or(|(_, bd)| d < bd) {
            best = Some((i, d));
        }
    }
    best.map(|(i, _)| (i, points[i]))
}

pub fn first_plot(fig: &Figure) -> Option<&Plot> {
    fig.plots.first()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn layout_matches_design_geometry() {
        let snap = gm_bridge::demo_snapshot();
        let layout = FigureLayout::compute(&snap.figure);
        assert_eq!(layout.plot, Rect::new(76.0, 71.0, 538.0, 308.0));
        assert_eq!(layout.legend, Rect::new(486.0, 88.0, 118.0, 46.0));
        assert_eq!(layout.paper, Rect::new(0.0, 0.0, 660.0, 440.0));
        // Design tick targets from ui_plan.fig.
        let (x0, y1) = layout.map(0.0, 1.0);
        assert!((x0 - 76.0).abs() < 0.01);
        assert!((y1 - 71.0).abs() <= 0.6);
        let (x10, y_1) = layout.map(10.0, -1.0);
        assert!((x10 - 614.0).abs() < 0.01);
        assert!((y_1 - 379.0).abs() <= 0.6);
    }

    #[test]
    fn hover_maps_to_design_crosshair() {
        let snap = gm_bridge::demo_snapshot();
        let layout = FigureLayout::compute(&snap.figure);
        assert!((layout.hover_point.0 - 471.4).abs() < 1.0);
        assert!(layout.hit_annotation(layout.annotation.x + 4.0, layout.annotation.y + 4.0));
    }

    #[test]
    fn ticks_adapt_to_visible_domain() {
        let ticks = nice_ticks(0.0, 10.0, 5);
        let values: Vec<f64> = ticks.iter().map(|(v, _)| *v).collect();
        assert_eq!(values, vec![0.0, 2.0, 4.0, 6.0, 8.0, 10.0]);
        assert_eq!(ticks[0].1, "0");
        let y = nice_ticks(-1.0, 1.0, 4);
        assert_eq!(y[0].1, "−1.0");
        assert_eq!(y[2].1, "0.0");
        let zoomed = nice_ticks(2.0, 6.0, 5);
        assert!(zoomed.len() >= 4);
        assert!(zoomed.iter().all(|(v, _)| *v >= 2.0 && *v <= 6.0));
    }

    #[test]
    fn view_transform_zooms_and_pans_domains() {
        let snap = gm_bridge::demo_snapshot();
        let same = view_figure(&snap.figure, 1.0, (0.0, 0.0));
        assert_eq!(same.x_range, snap.figure.x_range);
        assert_eq!(same.y_range, snap.figure.y_range);

        let zoomed = view_figure(&snap.figure, 2.0, (0.0, 0.0));
        assert!((zoomed.x_range[1] - zoomed.x_range[0] - 5.0).abs() < 1e-9);
        assert!((zoomed.x_range[0] - 2.5).abs() < 1e-9);
        assert!((zoomed.y_range[1] - zoomed.y_range[0] - 1.0).abs() < 1e-9);
        assert!((zoomed.y_range[0] + 0.5).abs() < 1e-9);
        // The base figure is untouched.
        assert_eq!(snap.figure.x_range, [0.0, 10.0]);

        let panned = view_figure(&snap.figure, 2.0, (PLOT_W * 0.5, 0.0));
        // Dragging the content right by half the plot shifts the domain left.
        assert!((panned.x_range[0] - 0.0).abs() < 1e-9);
        assert!((panned.x_range[1] - 5.0).abs() < 1e-9);
        let panned_down = view_figure(&snap.figure, 2.0, (0.0, PLOT_H * 0.5));
        // Dragging down moves the visible domain up.
        assert!(panned_down.y_range[0].abs() < 1e-9);
        assert!((panned_down.y_range[1] - 1.0).abs() < 1e-9);

        let layout = FigureLayout::compute(&zoomed);
        assert_eq!(layout.x_range, zoomed.x_range);
        let values: Vec<f64> = layout.x_ticks.iter().map(|(v, _)| *v).collect();
        assert!(values.iter().all(|v| *v >= 2.5 && *v <= 7.5));
        assert!(values.len() >= 4);
    }

    #[test]
    fn scaled_layout_scales_hit_rects_and_mapping() {
        let snap = gm_bridge::demo_snapshot();
        let layout = FigureLayout::compute(&snap.figure);
        let double = layout.scaled(2.0);
        assert_eq!(double.paper, Rect::new(0.0, 0.0, 1320.0, 880.0));
        assert_eq!(double.plot, Rect::new(152.0, 142.0, 1076.0, 616.0));
        let (x1, y1) = layout.map(10.0, -1.0);
        let (x2, y2) = double.map(10.0, -1.0);
        assert!(((x2 - x1 * 2.0).abs() < 1e-3) && ((y2 - y1 * 2.0).abs() < 1e-3));
        assert!(double.annotation.x > layout.annotation.x);
    }

    #[test]
    fn sample_and_unmap_roundtrip() {
        let snap = gm_bridge::demo_snapshot();
        let plot = Rect::new(PLOT_X, PLOT_Y, PLOT_W, PLOT_H);
        let (px, py) = map_data(&snap.figure, &plot, 7.35, 0.05);
        let (x, y) = unmap_data(&snap.figure, &plot, px, py);
        assert!((x - 7.35).abs() < 1e-3);
        assert!((y - 0.05).abs() < 1e-3);
        let signal = &snap.figure.plots[0].points;
        assert!(sample_series(signal, 5.0).is_some());
    }

    #[test]
    fn log_scale_maps_decades_and_generates_log_ticks() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.x_scale = "Log".into();
        fig.x_range = [0.1, 10.0];
        let layout = FigureLayout::compute(&fig);
        assert!(layout.x_log);
        let (x_lo, _) = layout.map(0.1, 0.0);
        let (x_hi, _) = layout.map(10.0, 0.0);
        assert!((x_lo - layout.plot.x).abs() < 1e-3);
        assert!((x_hi - layout.plot.right()).abs() < 1e-3);
        let values: Vec<f64> = layout.x_ticks.iter().map(|(v, _)| *v).collect();
        assert!(values.contains(&0.1) || values.contains(&1.0));
        assert!(values.contains(&10.0));
        let labels: Vec<&str> = layout.x_ticks.iter().map(|(_, l)| l.as_str()).collect();
        assert!(labels.iter().any(|l| l.contains("10^") || *l == "1" || *l == "10"));
    }

    #[test]
    fn log_unmap_inverts_map() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.x_scale = "Log".into();
        fig.x_range = [0.1, 10.0];
        let layout = FigureLayout::compute(&fig);
        let (px, py) = layout.map(2.0, 0.5);
        let (x, y) = unmap_data(&fig, &layout.plot, px, py);
        assert!((x - 2.0).abs() < 1e-6);
        assert!((y - 0.5).abs() < 1e-6);
    }
}
