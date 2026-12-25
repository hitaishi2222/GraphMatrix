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

#[derive(Clone, Copy, Debug, PartialEq)]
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
}

pub fn annotation_box_size(fig: &Figure) -> (f32, f32) {
    let chars = fig.annotation.text.chars().count() as f32;
    let w = (chars * 6.6 + 20.0).max(44.0);
    (w, 22.0)
}

impl FigureLayout {
    pub fn compute(fig: &Figure) -> Self {
        let plot = Rect::new(PLOT_X, PLOT_Y, PLOT_W, PLOT_H);
        let (aw, ah) = annotation_box_size(fig);
        let (ax, ay) = map_data(fig, &plot, fig.annotation.x, fig.annotation.y);
        let annotation = Rect::new(ax - aw * 0.5, ay - ah * 0.5, aw, ah);
        let (hx, hy) = map_data(fig, &plot, fig.hover.x, fig.hover.y);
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
        }
    }

    pub fn map(&self, x: f64, y: f64) -> (f32, f32) {
        let tx = if (self.x_range[1] - self.x_range[0]).abs() < f64::EPSILON {
            0.5
        } else {
            (x - self.x_range[0]) / (self.x_range[1] - self.x_range[0])
        };
        let ty = if (self.y_range[1] - self.y_range[0]).abs() < f64::EPSILON {
            0.5
        } else {
            (y - self.y_range[0]) / (self.y_range[1] - self.y_range[0])
        };
        (
            self.plot.x + tx as f32 * self.plot.w,
            self.plot.bottom() - ty as f32 * self.plot.h,
        )
    }

    /// Hit-test the annotation box (the only movable label in the demo model).
    pub fn hit_annotation(&self, x: f32, y: f32) -> bool {
        self.annotation.contains(x, y)
    }
}

/// Map normalized data coordinates: x in [0, 1] corresponds to `x_range`,
/// y in [-1, 1] corresponds to `y_range`.
pub fn map_data(fig: &Figure, plot: &Rect, x: f64, y: f64) -> (f32, f32) {
    let x0 = fig.x_range[0];
    let x1 = fig.x_range[1];
    let y0 = fig.y_range[0];
    let y1 = fig.y_range[1];
    let tx = if (x1 - x0).abs() < f64::EPSILON {
        0.5
    } else {
        (x - x0) / (x1 - x0)
    };
    let ty = if (y1 - y0).abs() < f64::EPSILON {
        0.5
    } else {
        (y - y0) / (y1 - y0)
    };
    (
        plot.x + tx as f32 * plot.w,
        plot.bottom() - ty as f32 * plot.h,
    )
}

/// Map a paper-local pixel back into data coordinates.
pub fn unmap_data(fig: &Figure, plot: &Rect, px: f32, py: f32) -> (f64, f64) {
    let tx = ((px - plot.x) / plot.w) as f64;
    let ty = ((plot.bottom() - py) / plot.h) as f64;
    let x = fig.x_range[0] + tx * (fig.x_range[1] - fig.x_range[0]);
    let y = fig.y_range[0] + ty * (fig.y_range[1] - fig.y_range[0]);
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
}
