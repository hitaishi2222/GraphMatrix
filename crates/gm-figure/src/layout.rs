//! Deterministic figure geometry shared by rendering, hit-testing and tests.

use gm_bridge::{Figure, Plot};
use std::collections::HashSet;
use std::sync::atomic::{AtomicU32, Ordering};

/// Default gap (in paper pixels) between tick numbers and the axis label.
pub const DEFAULT_AXIS_LABEL_GAP: f32 = 8.0;
/// Stored in tenths of a pixel so the setter is lock-free.
static AXIS_LABEL_GAP_TENTHS: AtomicU32 = AtomicU32::new(80);

pub fn axis_label_gap() -> f32 {
    AXIS_LABEL_GAP_TENTHS.load(Ordering::Relaxed) as f32 / 10.0
}

pub fn set_axis_label_gap(gap: f32) {
    let value = if gap.is_finite() {
        gap
    } else {
        DEFAULT_AXIS_LABEL_GAP
    };
    let tenths = (value.clamp(0.0, 40.0) * 10.0).round() as u32;
    AXIS_LABEL_GAP_TENTHS.store(tenths, Ordering::Relaxed);
}

fn tick_label_width(label: &str, tick_pt: f32) -> f32 {
    let text = crate::math::render_math(label);
    text.chars().filter(|c| !c.is_whitespace()).count() as f32 * tick_pt * 0.6
}

/// Resolve a stored font setting to a CSS / GPUI family name.
pub fn figure_font_name(font: &str) -> String {
    let trimmed = font.trim();
    if trimmed.is_empty() {
        "Inter".to_string()
    } else {
        trimmed.to_string()
    }
}

/// Line dash presets offered by the plot quick settings dropdown.
pub const LINE_STYLE_OPTIONS: [(&str, &str); 6] = [
    ("solid", "Solid"),
    ("dash", "Dashed"),
    ("dot", "Dotted"),
    ("double-dash", "Double dashed"),
    ("dashdot", "Dot-dash"),
    ("longdash", "Long dashed"),
];

/// Dash/gap lengths in paper pixels for a line-style token (`None` = solid).
pub fn line_style_dashes(style: &str) -> Option<&'static [f32]> {
    match style.trim().to_ascii_lowercase().as_str() {
        "solid" | "" => None,
        "dash" | "dashed" => Some(&[9.0, 5.0]),
        "dot" | "dotted" => Some(&[2.0, 4.0]),
        "double-dash" | "double_dash" | "doubledash" => Some(&[7.0, 3.0, 7.0, 7.0]),
        "dashdot" | "dot-dash" | "dot_dash" => Some(&[9.0, 4.0, 2.0, 4.0]),
        "longdash" | "long-dash" => Some(&[16.0, 6.0]),
        _ => None,
    }
}

pub fn line_style_label(style: &str) -> &'static str {
    let key = style.trim().to_ascii_lowercase();
    LINE_STYLE_OPTIONS
        .iter()
        .find(|(token, _)| *token == key)
        .map(|(_, label)| *label)
        .unwrap_or("Solid")
}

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

    pub fn intersects(&self, other: &Rect) -> bool {
        self.x < other.right()
            && self.right() > other.x
            && self.y < other.bottom()
            && self.bottom() > other.y
    }
}

/// Visual styling derived from the figure's paper and journal preset.
#[derive(Clone, Copy, Debug)]
pub struct FigureStyle {
    pub paper_bg: u32,
    pub ink: u32,
    pub ink_secondary: u32,
    pub grid_color: u32,
    pub title_pt: f32,
    pub subtitle_pt: f32,
    pub label_pt: f32,
    pub tick_pt: f32,
    pub legend_pt: f32,
    pub line_scale: f32,
}

fn blend_hex(fg: u32, bg: u32, bg_weight: f32) -> u32 {
    let a = bg_weight.clamp(0.0, 1.0);
    let mix = |shift: u32| {
        let f = ((fg >> shift) & 0xFF) as f32;
        let b = ((bg >> shift) & 0xFF) as f32;
        (f * (1.0 - a) + b * a).round().clamp(0.0, 255.0) as u32
    };
    (mix(16) << 16) | (mix(8) << 8) | mix(0)
}

/// Resolve a canonical canvas/plot theme id the same way the Python exporter
/// does (`core.plot_themes.resolve_theme`). Unknown ids fall back to
/// `classic-dark`, matching `resolve_theme`.
pub fn resolve_plot_theme(theme_id: &str) -> (u32, u32, f32) {
    let key = theme_id.trim().to_ascii_lowercase();
    match key.as_str() {
        "plot-classic-light" => (0xFFFFFF, 0x202124, 0.25),
        "plot-classic-dark" | "classic-dark" | "dark" => (0x191A1D, 0xD7DAE0, 0.16),
        "plot-seaborn" => (0xF0F0F0, 0x262626, 0.30),
        "plot-earth" => (0xF6F1E7, 0x3B2F2F, 0.25),
        "plot-monochrome" => (0xFFFFFF, 0x000000, 0.20),
        "plot-publication" => (0xFFFFFF, 0x000000, 0.15),
        "plot-colorblind" => (0xFFFFFF, 0x000000, 0.20),
        "classic-light" | "light" => (0xFFFFFF, 0x202124, 0.25),
        "modern-dark" => (0x0E1015, 0xDDE1EA, 0.14),
        "modern-light" => (0xFFFFFF, 0x1B1E2B, 0.20),
        "shadcn-dark" => (0x0A0A0A, 0xFAFAFA, 0.10),
        "shadcn-light" => (0xFFFFFF, 0x0A0A0A, 0.10),
        _ => (0x191A1D, 0xD7DAE0, 0.16),
    }
}

pub fn figure_style(fig: &Figure) -> FigureStyle {
    let (paper_bg, ink, ink_secondary, grid_color) = if !fig.plot_theme.trim().is_empty() {
        let (bg, fg, alpha) = resolve_plot_theme(&fig.plot_theme);
        (bg, fg, blend_hex(fg, bg, 0.55), blend_hex(fg, bg, alpha))
    } else {
        let paper = fig.paper_label.to_lowercase();
        let dark_paper = paper.contains("dark");
        let white_paper = paper.contains("white");
        if dark_paper {
            (0x1B232E, 0xF2F6FA, 0xB7C4D4, 0x314257)
        } else if white_paper {
            (0xFFFFFF, 0x18222F, 0x4C5B6D, 0xE3E9F0)
        } else {
            (0xFCFCF8, 0x18222F, 0x4C5B6D, 0xE7ECF1)
        }
    };
    let journal = fig.journal.to_lowercase();
    let (title_pt, subtitle_pt, label_pt, tick_pt, legend_pt, line_scale) =
        if journal.contains("science") {
            (10.0, 6.5, 7.5, 6.0, 6.5, 0.5)
        } else if journal.contains("nature") {
            (12.0, 7.5, 8.5, 6.5, 7.0, 0.55)
        } else if journal.contains("ieee") || journal.contains("aps") {
            (13.0, 8.0, 9.5, 8.0, 8.0, 0.55)
        } else {
            (17.0, 9.5, 11.5, 10.0, 10.0, 1.0)
        };
    let mut style = FigureStyle {
        paper_bg,
        ink,
        ink_secondary,
        grid_color,
        title_pt,
        subtitle_pt,
        label_pt,
        tick_pt,
        legend_pt,
        line_scale,
    };
    if fig.title_size > 0.0 {
        style.title_pt = fig.title_size.clamp(4.0, 72.0);
    }
    if fig.subtitle_size > 0.0 {
        style.subtitle_pt = fig.subtitle_size.clamp(4.0, 48.0);
    }
    if fig.label_size > 0.0 {
        style.label_pt = fig.label_size.clamp(4.0, 48.0);
    }
    if fig.tick_size > 0.0 {
        style.tick_pt = fig.tick_size.clamp(4.0, 32.0);
    }
    style
}

/// Pixel size of the paper page, preserving the 660x440 base at 180x120 mm
/// while letting paper/journal aspect ratios change the rendered page.
pub const MIN_PANEL_PLOT_W: f32 = 58.0;
pub const MIN_PANEL_PLOT_H: f32 = 40.0;
const COL_GUTTER_BASE: f32 = 56.0;
const ROW_GUTTER_BASE: f32 = 30.0;
const SMALL_ROW_GAP_BASE: f32 = 10.0;

pub fn base_paper_size_for_test(fig: &Figure) -> (f32, f32) {
    base_paper_size(fig)
}

fn base_paper_size(fig: &Figure) -> (f32, f32) {
    let w_mm = if fig.width_mm.is_finite() && fig.width_mm > 0.0 {
        fig.width_mm as f32
    } else if fig.composition.width_mm.is_finite() && fig.composition.width_mm > 0.0 {
        fig.composition.width_mm as f32
    } else {
        180.0
    };
    let h_mm = if fig.height_mm.is_finite() && fig.height_mm > 0.0 {
        fig.height_mm as f32
    } else if fig.composition.height_mm.is_finite() && fig.composition.height_mm > 0.0 {
        fig.composition.height_mm as f32
    } else {
        120.0
    };
    let ratio = (w_mm / h_mm).clamp(0.35, 3.5);
    let area = PAPER_W * PAPER_H;
    let w = (area * ratio).sqrt();
    let h = w / ratio;
    (w, h)
}

#[allow(clippy::type_complexity)]
fn paper_placements(fig: &Figure) -> (usize, usize, Vec<(usize, usize, usize, usize)>) {
    let kind = fig.graph_type.trim().to_ascii_lowercase();
    let panel_count = fig.panels.len();
    if panel_count == 0 || !matches!(kind.as_str(), "grid" | "stack" | "x-twin") {
        return (1, 1, Vec::new());
    }
    let explicit_grid = kind == "grid"
        && fig
            .panels
            .iter()
            .any(|p| p.grid_row != 0 || p.grid_col != 0 || p.row_span > 1 || p.col_span > 1);
    let mut declared_rows = fig.layout_rows.max(1) as usize;
    let mut declared_cols = fig.layout_cols.max(1) as usize;
    if kind == "grid" {
        for panel in &fig.panels {
            declared_rows =
                declared_rows.max(panel.grid_row as usize + panel.row_span.max(1) as usize);
            declared_cols =
                declared_cols.max(panel.grid_col as usize + panel.col_span.max(1) as usize);
        }
    }
    let (rows, cols) = match kind.as_str() {
        "stack" => (panel_count.max(1), 1),
        "x-twin" => (1, panel_count.max(1)),
        _ => (declared_rows.max(1), declared_cols.max(1)),
    };
    let mut placements = Vec::with_capacity(panel_count);
    for index in 0..panel_count {
        let placement = if kind == "stack" {
            (index, 0, 1, 1)
        } else if kind == "x-twin" {
            (0, index, 1, 1)
        } else if explicit_grid {
            let panel = &fig.panels[index];
            let row = (panel.grid_row as usize).min(rows.saturating_sub(1));
            let col = (panel.grid_col as usize).min(cols.saturating_sub(1));
            let row_span = (panel.row_span.max(1) as usize).min(rows.saturating_sub(row));
            let col_span = (panel.col_span.max(1) as usize).min(cols.saturating_sub(col));
            (row, col, row_span.max(1), col_span.max(1))
        } else {
            (
                (index / cols.max(1)).min(rows.saturating_sub(1)),
                index % cols.max(1),
                1,
                1,
            )
        };
        placements.push(placement);
    }
    (rows, cols, placements)
}

fn required_paper_scale(fig: &Figure, base_w: f32, base_h: f32) -> f32 {
    let (rows, cols, placements) = paper_placements(fig);
    if rows * cols <= 1 || placements.is_empty() {
        return 1.0;
    }
    let style = figure_style(fig);
    let sx = base_w / PAPER_W;
    let sy = base_h / PAPER_H;
    let has_title = fig.show_title && !fig.title.trim().is_empty();
    let has_subtitle = fig.show_subtitle && !fig.subtitle.trim().is_empty();
    let plot_y = match (has_title, has_subtitle) {
        (true, true) => PLOT_Y,
        (true, false) => 54.0,
        (false, true) => 46.0,
        (false, false) => 20.0,
    };
    let area_w = PLOT_W * sx;
    let area_h = (((PLOT_Y + PLOT_H) * sy) - plot_y * sy).max(40.0 * sy);
    let inner_left = if cols > 1 { COL_GUTTER_BASE * sx } else { 0.0 };
    let inner_bottom = if rows > 1 { ROW_GUTTER_BASE * sy } else { 0.0 };
    let small_row_gap = if rows > 1 {
        SMALL_ROW_GAP_BASE * sy
    } else {
        0.0
    };
    let panel_show_x = |idx: usize| -> bool {
        fig.panels
            .get(idx)
            .map(|p| p.show_x_axis)
            .unwrap_or(fig.show_x_axis)
    };
    let panel_show_y = |idx: usize| -> bool {
        fig.panels
            .get(idx)
            .map(|p| p.show_y_axis)
            .unwrap_or(fig.show_y_axis)
    };
    let col_gutters: Vec<f32> = (0..cols.saturating_sub(1))
        .map(|boundary| {
            let right_col = boundary + 1;
            let needs = placements
                .iter()
                .enumerate()
                .any(|(idx, &(_, col, _, _))| col == right_col && panel_show_y(idx));
            if needs { inner_left } else { 0.0 }
        })
        .collect();
    let row_gutters: Vec<f32> = (0..rows.saturating_sub(1))
        .map(|boundary| {
            let needs_x = placements
                .iter()
                .enumerate()
                .any(|(idx, &(row, _, row_span, _))| {
                    row + row_span.saturating_sub(1) == boundary && panel_show_x(idx)
                });
            if needs_x { inner_bottom } else { small_row_gap }
        })
        .collect();
    let gap_x_pct = ((fig.panel_gap_x.max(0.0) as f32) / 100.0).min(0.9);
    let gap_y_pct = ((fig.panel_gap_y.max(0.0) as f32) / 100.0).min(0.9);
    let cw = ((area_w - col_gutters.iter().sum::<f32>())
        / (cols as f32 + gap_x_pct * (cols as f32 - 1.0)).max(0.1))
    .max(1.0);
    let ch = ((area_h - row_gutters.iter().sum::<f32>())
        / (rows as f32 + gap_y_pct * (rows as f32 - 1.0)).max(0.1))
    .max(1.0);
    let min_col_span = placements.iter().map(|p| p.3).min().unwrap_or(1).max(1) as f32;
    let min_row_span = placements.iter().map(|p| p.2).min().unwrap_or(1).max(1) as f32;
    let title_em = style.label_pt.max(6.0);
    let title_h = title_em * 1.2 + 2.0;
    let subtitle_h = title_em * 0.9 + 1.0;
    let max_header_h = placements
        .iter()
        .enumerate()
        .map(|(idx, _)| {
            let panel = fig.panels.get(idx);
            let mut h = 0.0;
            if panel.map(|p| !p.title.trim().is_empty()).unwrap_or(false) {
                h += title_h;
            }
            if panel
                .map(|p| !p.subtitle.trim().is_empty())
                .unwrap_or(false)
            {
                h += subtitle_h;
            }
            h
        })
        .fold(0.0_f32, f32::max);
    let required_cw = (MIN_PANEL_PLOT_W / min_col_span).max(1.0);
    let required_ch = ((MIN_PANEL_PLOT_H + max_header_h) / min_row_span).max(1.0);
    let scale_w = required_cw / cw;
    let scale_h = required_ch / ch;
    scale_w.max(scale_h).clamp(1.0, 8.0)
}

/// Physical page dimensions in millimetres used to map composition geometry.
pub fn paper_mm(fig: &Figure) -> (f32, f32) {
    let w = if fig.width_mm.is_finite() && fig.width_mm > 0.0 {
        fig.width_mm as f32
    } else if fig.composition.width_mm.is_finite() && fig.composition.width_mm > 0.0 {
        fig.composition.width_mm as f32
    } else {
        180.0
    };
    let h = if fig.height_mm.is_finite() && fig.height_mm > 0.0 {
        fig.height_mm as f32
    } else if fig.composition.height_mm.is_finite() && fig.composition.height_mm > 0.0 {
        fig.composition.height_mm as f32
    } else {
        120.0
    };
    (w, h)
}

/// Map an inset's millimetre rectangle onto paper-space pixels (top-left
/// origin, matching the editor geometry).
pub fn inset_paper_rect(fig: &Figure, paper: &Rect, inset: &gm_bridge::InsetSnapshot) -> Rect {
    let (w_mm, h_mm) = paper_mm(fig);
    let sx = paper.w / w_mm.max(1e-6);
    let sy = paper.h / h_mm.max(1e-6);
    Rect::new(
        paper.x + inset.x_mm as f32 * sx,
        paper.y + inset.y_mm as f32 * sy,
        inset.w_mm.max(1.0) as f32 * sx,
        inset.h_mm.max(1.0) as f32 * sy,
    )
}

/// Pixel size of the paper page, preserving the requested width/height ratio
/// while growing dense grids enough to keep a readable minimum panel size.
pub fn paper_size(fig: &Figure) -> (f32, f32) {
    let (w0, h0) = base_paper_size(fig);
    let scale = required_paper_scale(fig, w0, h0);
    (w0 * scale, h0 * scale)
}

#[derive(Clone, Debug, PartialEq)]
pub struct ReflineLabelLayout {
    /// Index into the effective reference-line list for the panel.
    pub index: usize,
    pub rect: Rect,
}

#[derive(Clone, Debug, PartialEq)]
pub struct PanelLayout {
    pub plot: Rect,
    pub title: String,
    pub subtitle: String,
    pub title_rect: Rect,
    pub subtitle_rect: Rect,
    pub x_label: Rect,
    pub y_label: Rect,
    pub y2_label: Rect,
    pub legend: Rect,
    pub legend_cols: u32,
    pub panel_index: usize,
    pub x_range: [f64; 2],
    pub y_range: [f64; 2],
    pub y2_range: [f64; 2],
    pub x_log: bool,
    pub y_log: bool,
    pub y2_log: bool,
    pub x_ticks: Vec<(f64, String)>,
    pub y_ticks: Vec<(f64, String)>,
    pub y2_ticks: Vec<(f64, String)>,
    pub has_y2: bool,
    pub has_colorbar: bool,
    pub colorbar: Rect,
    pub colorbar_range: [f64; 2],
    pub colorbar_cmap: String,
    pub colorbar_label: String,
    pub show_x_axis: bool,
    pub show_y_axis: bool,
    pub refline_labels: Vec<ReflineLabelLayout>,
}

impl PanelLayout {
    pub fn scaled(&self, z: f32) -> Self {
        let r = |rect: Rect| Rect::new(rect.x * z, rect.y * z, rect.w * z, rect.h * z);
        let mut out = self.clone();
        out.plot = r(self.plot);
        out.title_rect = r(self.title_rect);
        out.subtitle_rect = r(self.subtitle_rect);
        out.x_label = r(self.x_label);
        out.y_label = r(self.y_label);
        out.y2_label = r(self.y2_label);
        out.legend = r(self.legend);
        out.colorbar = r(self.colorbar);
        out.refline_labels = self
            .refline_labels
            .iter()
            .map(|label| ReflineLabelLayout {
                index: label.index,
                rect: r(label.rect),
            })
            .collect();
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

    pub fn map_y2(&self, y: f64) -> f32 {
        let ty = axis_t(y, self.y2_range[0], self.y2_range[1], self.y2_log);
        self.plot.bottom() - ty as f32 * self.plot.h
    }
}

fn plot_colorbar_range(plot: &Plot) -> Option<(f64, f64)> {
    let style = plot.style_kind.trim().to_ascii_lowercase();
    let wants = matches!(
        style.as_str(),
        "color-mapped scatter" | "heatmap" | "contour" | "3d surface"
    );
    if !wants {
        return None;
    }
    let mut low = f64::INFINITY;
    let mut high = f64::NEG_INFINITY;
    if let Some(grid) = plot.grid.as_ref() {
        for value in grid.z.iter().flatten() {
            if value.is_finite() {
                low = low.min(*value);
                high = high.max(*value);
            }
        }
    }
    if !low.is_finite() {
        for value in plot.z.iter().copied() {
            if value.is_finite() {
                low = low.min(value);
                high = high.max(value);
            }
        }
    }
    if low.is_finite() && high.is_finite() {
        if (high - low).abs() < 1e-12 {
            Some((low - 0.5, high + 0.5))
        } else {
            Some((low, high))
        }
    } else {
        None
    }
}

pub fn uses_panels(fig: &Figure) -> bool {
    let rows = fig.layout_rows.max(1);
    let cols = fig.layout_cols.max(1);
    let kind = fig.graph_type.trim().to_ascii_lowercase();
    if !fig.panels.is_empty() && rows * cols > 1 && kind == "grid" {
        return true;
    }
    fig.panels.len() > 1 && rows * cols > 1 && matches!(kind.as_str(), "stack" | "x-twin")
}

#[derive(Clone, Debug, PartialEq)]
pub struct AnnotationLayout {
    pub source_index: usize,
    pub panel: usize,
    pub rect: Rect,
    pub lines: Vec<String>,
    pub leader_point: Option<(f32, f32)>,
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
    pub y2_range: [f64; 2],
    pub x_log: bool,
    pub y_log: bool,
    pub y2_log: bool,
    pub x_ticks: Vec<(f64, String)>,
    pub y_ticks: Vec<(f64, String)>,
    pub y2_ticks: Vec<(f64, String)>,
    pub has_y2: bool,
    pub has_colorbar: bool,
    pub colorbar: Rect,
    pub colorbar_range: [f64; 2],
    pub colorbar_cmap: String,
    pub colorbar_label: String,
    pub panels: Vec<PanelLayout>,
    pub annotations: Vec<AnnotationLayout>,
}

/// Shared legend box metrics for the on-screen renderer, SVG export and
/// collision-aware placement. Multi-panel legends are compact so they fit in
/// tight grid/stack tiles without covering curves.
pub fn legend_metrics(
    style: &FigureStyle,
    entry_count: usize,
    max_chars: f32,
    multi: bool,
) -> (f32, f32, f32) {
    legend_metrics_cols(style, entry_count, max_chars, multi, 1)
}

pub fn legend_metrics_cols(
    style: &FigureStyle,
    entry_count: usize,
    max_chars: f32,
    multi: bool,
    cols: u32,
) -> (f32, f32, f32) {
    let cols = cols.max(1) as usize;
    let entries = entry_count.max(1) as f32;
    if cols > 1 {
        let row_h = if multi {
            (style.legend_pt * 1.45).max(10.5)
        } else {
            (style.legend_pt * 1.75).max(12.0)
        };
        let max_chars = max_chars.max(4.0);
        let glyph = if multi { 26.0 } else { 36.0 };
        let col_w = (max_chars * style.legend_pt * 0.62 + glyph).max(72.0);
        let rows = (entry_count.max(1) as f32 / cols as f32).ceil();
        let pad_x = if multi { 12.0 } else { 20.0 };
        let pad_y = if multi { 6.0 } else { 12.0 };
        (
            (col_w * cols as f32 + pad_x).max(72.0),
            (rows * row_h + pad_y).max(18.0),
            row_h,
        )
    } else if multi {
        let row_h = (style.legend_pt * 1.45).max(10.5);
        let max_chars = max_chars.max(4.0);
        let w = (max_chars * style.legend_pt * 0.62 + 34.0).max(72.0);
        let h = (entries * row_h + 6.0).max(18.0);
        (w, h, row_h)
    } else {
        let row_h = (style.legend_pt * 1.75).max(12.0);
        let max_chars = max_chars.max(6.0);
        let w = (max_chars * style.legend_pt * 0.62 + 48.0).max(118.0);
        let h = (entries * row_h + 12.0).max(34.0);
        (w, h, row_h)
    }
}

/// Split annotation text into wrapped display lines for a given pixel width.
pub fn wrap_annotation_lines(text: &str, size: f32, max_width: f32, wrap: bool) -> Vec<String> {
    let rendered = crate::math::render_math(text);
    let char_w = (size * 0.62).max(3.0);
    let max_chars = ((max_width / char_w).floor() as usize).max(6);
    let mut lines: Vec<String> = Vec::new();
    for raw_line in rendered.split('\n') {
        if !wrap || raw_line.chars().count() <= max_chars {
            lines.push(raw_line.to_string());
            continue;
        }
        let mut current = String::new();
        for word in raw_line.split_whitespace() {
            if current.is_empty() {
                if word.chars().count() <= max_chars {
                    current.push_str(word);
                } else {
                    let mut chunk = String::new();
                    for ch in word.chars() {
                        chunk.push(ch);
                        if chunk.chars().count() >= max_chars {
                            lines.push(std::mem::take(&mut chunk));
                        }
                    }
                    current = chunk;
                }
            } else if current.chars().count() + 1 + word.chars().count() <= max_chars {
                current.push(' ');
                current.push_str(word);
            } else {
                lines.push(std::mem::take(&mut current));
                current.push_str(word);
            }
        }
        if !current.is_empty() {
            lines.push(current);
        }
    }
    if lines.is_empty() {
        lines.push(String::new());
    }
    lines
}

pub fn annotation_box_size(fig: &Figure) -> (f32, f32) {
    let chars = crate::math::render_math(&fig.annotation.text)
        .chars()
        .count() as f32;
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

fn sample_panel_points(
    plots: &[&Plot],
    plot: &Rect,
    x_range: [f64; 2],
    y_range: [f64; 2],
    x_log: bool,
    y_log: bool,
) -> Vec<(f32, f32)> {
    let mut points = Vec::new();
    for plot_spec in plots {
        if plot_spec.points.is_empty() || plot_spec.style_kind.starts_with("3d ") {
            continue;
        }
        let step = (plot_spec.points.len() / 320).max(1);
        for pt in plot_spec.points.iter().step_by(step) {
            if !pt[0].is_finite() || !pt[1].is_finite() {
                continue;
            }
            if x_log && pt[0] <= 0.0 {
                continue;
            }
            if y_log && pt[1] <= 0.0 {
                continue;
            }
            if pt[0] < x_range[0] || pt[0] > x_range[1] {
                continue;
            }
            if pt[1] < y_range[0] || pt[1] > y_range[1] {
                continue;
            }
            let x = plot.x + axis_t(pt[0], x_range[0], x_range[1], x_log) as f32 * plot.w;
            let y = plot.bottom() - axis_t(pt[1], y_range[0], y_range[1], y_log) as f32 * plot.h;
            if plot.contains(x, y) {
                points.push((x, y));
            }
        }
    }
    points
}

fn rect_point_overlap(rect: &Rect, points: &[(f32, f32)]) -> usize {
    points
        .iter()
        .filter(|(x, y)| {
            *x >= rect.x - 2.0
                && *x <= rect.right() + 2.0
                && *y >= rect.y - 2.0
                && *y <= rect.bottom() + 2.0
        })
        .count()
}

fn expand_rect(rect: &Rect, pad: f32) -> Rect {
    Rect::new(
        rect.x - pad,
        rect.y - pad,
        rect.w + pad * 2.0,
        rect.h + pad * 2.0,
    )
}

fn clamp_rect_into(rect: Rect, outer: &Rect) -> Rect {
    let max_x = (outer.right() - rect.w).max(outer.x);
    let max_y = (outer.bottom() - rect.h).max(outer.y);
    Rect::new(
        rect.x.clamp(outer.x, max_x),
        rect.y.clamp(outer.y, max_y),
        rect.w,
        rect.h,
    )
}

#[allow(clippy::too_many_arguments)]
fn place_legend(
    fig: &Figure,
    plot: &Rect,
    multi: bool,
    size: (f32, f32),
    full_size: (f32, f32),
    points_all: &[(f32, f32)],
    anchor: &str,
    layer_legend_x: Option<f64>,
    layer_legend_y: Option<f64>,
    sx: f32,
    sy: f32,
    outside: &[Rect],
    blockers: &[Rect],
) -> Rect {
    let (w, h) = size;
    let (fw, fh) = full_size;
    let pad_x = 6.0 * sx;
    let pad_y = 6.0 * sy;
    let corner_rect = |index: usize, cw: f32, ch: f32| -> Rect {
        let rect = match index {
            0 => Rect::new(plot.right() - cw - pad_x, plot.y + pad_y, cw, ch), // tr
            1 => Rect::new(plot.x + pad_x, plot.y + pad_y, cw, ch),            // tl
            2 => Rect::new(
                plot.right() - cw - pad_x,
                plot.bottom() - ch - pad_y,
                cw,
                ch,
            ), // br
            3 => Rect::new(plot.x + pad_x, plot.bottom() - ch - pad_y, cw, ch), // bl
            4 => Rect::new(plot.x + (plot.w - cw) * 0.5, plot.y + pad_y, cw, ch), // tc
            _ => Rect::new(
                plot.x + (plot.w - cw) * 0.5,
                plot.bottom() - ch - pad_y,
                cw,
                ch,
            ), // bc
        };
        clamp_rect_into(rect, plot)
    };
    let score_of = |rect: &Rect, pts: &[(f32, f32)]| -> usize {
        rect_point_overlap(rect, pts) * 100
            + blockers.iter().filter(|b| rect.intersects(b)).count() * 1000
    };
    let best_anchor = || -> usize {
        let mut best = 0usize;
        let mut best_score = usize::MAX;
        for idx in 0..6 {
            let candidate = corner_rect(idx, fw.max(w), fh.max(h));
            let score = score_of(&candidate, points_all);
            if score < best_score {
                best = idx;
                best_score = score;
                if score == 0 {
                    break;
                }
            }
        }
        best
    };
    if multi {
        if anchor.eq_ignore_ascii_case("outside") && !outside.is_empty() {
            return outside[0];
        }
        if let (Some(lx), Some(ly)) = (layer_legend_x, layer_legend_y) {
            let desired = Rect::new((lx as f32 * sx).max(0.0), (ly as f32 * sy).max(0.0), w, h);
            return clamp_rect_into(desired, plot);
        }
        let fixed = match anchor.to_ascii_lowercase().as_str() {
            "tr" => Some(0usize),
            "tl" => Some(1),
            "br" => Some(2),
            "bl" => Some(3),
            "tc" => Some(4),
            "bc" => Some(5),
            _ => None,
        };
        if let Some(idx) = fixed {
            return corner_rect(idx, w, h);
        }
        return corner_rect(best_anchor(), w, h);
    }
    // Single-panel legacy: fig.legend_x/y is a draggable absolute position.
    let desired = Rect::new(
        (fig.legend_x as f32 * sx).max(0.0),
        (fig.legend_y as f32 * sy).max(0.0),
        w,
        h,
    );
    let inside = desired.x >= plot.x - 0.01
        && desired.right() <= plot.right() + 0.01
        && desired.y >= plot.y - 0.01
        && desired.bottom() <= plot.bottom() + 0.01;
    let clamped = clamp_rect_into(desired, plot);
    if inside && rect_point_overlap(&clamped, points_all) <= 2 {
        return clamped;
    }
    let idx = best_anchor();
    let best = corner_rect(idx, w, h);
    if score_of(&clamped, points_all) < score_of(&best, points_all) {
        return clamped;
    }
    best
}

fn place_refline_label(
    plot: &Rect,
    line: (f32, bool),
    size: (f32, f32),
    occupied: &[Rect],
    points: &[(f32, f32)],
) -> Rect {
    let (line_pos, horizontal) = line;
    let (w, h) = size;
    let min_x = plot.x + 2.0;
    let max_x = (plot.right() - w - 2.0).max(min_x);
    let min_y = plot.y + 2.0;
    let max_y = (plot.bottom() - h - 2.0).max(min_y);
    let mut candidates: Vec<Rect> = Vec::new();
    if horizontal {
        let xs = [
            plot.right() - w - 4.0,
            plot.x + 4.0,
            plot.x + (plot.w - w) * 0.5,
            plot.x + plot.w * 0.25 - w * 0.5,
            plot.x + plot.w * 0.75 - w * 0.5,
        ];
        let ys = [line_pos - h - 2.0, line_pos + 2.0];
        for x in xs {
            for y in ys {
                candidates.push(Rect::new(
                    x.clamp(min_x, max_x),
                    y.clamp(min_y, max_y),
                    w,
                    h,
                ));
            }
        }
    } else {
        let ys = [
            plot.y + 4.0,
            plot.bottom() - h - 4.0,
            plot.y + (plot.h - h) * 0.5,
            plot.y + plot.h * 0.25 - h * 0.5,
            plot.y + plot.h * 0.75 - h * 0.5,
        ];
        let xs = [line_pos + 4.0, line_pos - w - 4.0];
        for x in xs {
            for y in ys {
                candidates.push(Rect::new(
                    x.clamp(min_x, max_x),
                    y.clamp(min_y, max_y),
                    w,
                    h,
                ));
            }
        }
    }
    let mut best = candidates[0];
    let mut best_score = usize::MAX;
    for candidate in &candidates {
        let collisions = occupied
            .iter()
            .filter(|r| candidate.intersects(&expand_rect(r, 12.0)))
            .count();
        let overlap = rect_point_overlap(candidate, points);
        let score = collisions * 100_000 + overlap * 100;
        if score < best_score {
            best = *candidate;
            best_score = score;
            if score == 0 {
                break;
            }
        }
    }
    best
}

fn place_annotation(base: Rect, plot: &Rect, occupied: &[Rect], points: &[(f32, f32)]) -> Rect {
    let (w, h) = (base.w, base.h);
    let step_x = w * 0.75 + 4.0;
    let step_y = h + 6.0;
    let mut best = clamp_rect_into(base, plot);
    let mut best_score = usize::MAX;
    for ix in [0.0_f32, -1.0, 1.0, -2.0, 2.0, -3.0, 3.0] {
        for iy in [0.0_f32, -1.0, 1.0, -2.0, 2.0] {
            let candidate = Rect::new(base.x + ix * step_x, base.y + iy * step_y, w, h);
            let clamped = clamp_rect_into(candidate, plot);
            let collisions = occupied.iter().filter(|r| clamped.intersects(r)).count();
            let overlap = rect_point_overlap(&clamped, points);
            let distance = (ix.abs() + iy.abs()) as usize;
            let score = collisions * 1_000_000 + overlap * 1000 + distance;
            if score < best_score {
                best = clamped;
                best_score = score;
                if score == 0 {
                    return best;
                }
            }
        }
    }
    best
}

impl FigureLayout {
    pub fn compute(fig: &Figure) -> Self {
        let (pw, ph) = paper_size(fig);
        let sx = pw / PAPER_W;
        let sy = ph / PAPER_H;
        let has_title = fig.show_title && !fig.title.trim().is_empty();
        let has_subtitle = fig.show_subtitle && !fig.subtitle.trim().is_empty();
        // Reclaim vertical space when the title/subtitle are removed so the
        // plot grows instead of leaving an empty band at the top of the paper.
        let (title_y, subtitle_y, plot_y) = match (has_title, has_subtitle) {
            (true, true) => (20.0, 44.0, PLOT_Y),
            (true, false) => (20.0, 44.0, 54.0),
            (false, true) => (20.0, 20.0, 46.0),
            (false, false) => (20.0, 44.0, 20.0),
        };
        let plot_bottom = (PLOT_Y + PLOT_H) * sy;
        let plot_top = plot_y * sy;
        let area = Rect::new(
            PLOT_X * sx,
            plot_top,
            PLOT_W * sx,
            (plot_bottom - plot_top).max(40.0 * sy),
        );
        let style = figure_style(fig);
        let x_target = if fig.x_tick_count > 0 {
            fig.x_tick_count.clamp(2, 12) as usize
        } else {
            5
        };
        let y_target = if fig.y_tick_count > 0 {
            fig.y_tick_count.clamp(2, 12) as usize
        } else {
            4
        };
        let multi = uses_panels(fig);
        let panel_count = if multi { fig.panels.len() } else { 1 };
        let kind = fig.graph_type.trim().to_ascii_lowercase();
        let explicit_grid = kind == "grid"
            && fig
                .panels
                .iter()
                .any(|p| p.grid_row != 0 || p.grid_col != 0 || p.row_span > 1 || p.col_span > 1);
        let mut declared_rows = fig.layout_rows.max(1) as usize;
        let mut declared_cols = fig.layout_cols.max(1) as usize;
        if kind == "grid" {
            for panel in &fig.panels {
                let rs = panel.row_span.max(1) as usize;
                let cs = panel.col_span.max(1) as usize;
                declared_rows = declared_rows.max(panel.grid_row as usize + rs);
                declared_cols = declared_cols.max(panel.grid_col as usize + cs);
            }
        }
        let (rows, cols) = if multi {
            match kind.as_str() {
                "stack" => (panel_count.max(1), 1),
                "x-twin" => (1, panel_count.max(1)),
                _ => (declared_rows.max(1), declared_cols.max(1)),
            }
        } else {
            (1, 1)
        };
        let mut placements: Vec<(usize, usize, usize, usize)> = Vec::with_capacity(panel_count);
        for index in 0..panel_count {
            let placement = if !multi {
                (0, 0, 1, 1)
            } else if kind == "stack" {
                (index, 0, 1, 1)
            } else if kind == "x-twin" {
                (0, index, 1, 1)
            } else if kind == "grid" && explicit_grid {
                if let Some(panel) = fig.panels.get(index) {
                    let row = (panel.grid_row as usize).min(rows.saturating_sub(1));
                    let col = (panel.grid_col as usize).min(cols.saturating_sub(1));
                    let row_span = (panel.row_span.max(1) as usize).min(rows.saturating_sub(row));
                    let col_span = (panel.col_span.max(1) as usize).min(cols.saturating_sub(col));
                    (row, col, row_span.max(1), col_span.max(1))
                } else {
                    (0, 0, 1, 1)
                }
            } else {
                (
                    (index / cols.max(1)).min(rows.saturating_sub(1)),
                    index % cols.max(1),
                    1,
                    1,
                )
            };
            placements.push(placement);
        }
        // Panel gaps are percentages of a cell, matching the Python layout.
        let gap_x_pct = ((fig.panel_gap_x.max(0.0) as f32) / 100.0).min(0.9);
        let gap_y_pct = ((fig.panel_gap_y.max(0.0) as f32) / 100.0).min(0.9);
        let inner_left = if cols > 1 { COL_GUTTER_BASE * sx } else { 0.0 };
        let inner_bottom = if rows > 1 { ROW_GUTTER_BASE * sy } else { 0.0 };
        let small_row_gap = if rows > 1 {
            SMALL_ROW_GAP_BASE * sy
        } else {
            0.0
        };
        let panel_show_x_axis = |idx: usize| -> bool {
            fig.panels
                .get(idx)
                .map(|p| p.show_x_axis)
                .unwrap_or(fig.show_x_axis)
        };
        let panel_show_y_axis = |idx: usize| -> bool {
            fig.panels
                .get(idx)
                .map(|p| p.show_y_axis)
                .unwrap_or(fig.show_y_axis)
        };
        let col_gutters: Vec<f32> = (0..cols.saturating_sub(1))
            .map(|boundary| {
                let right_col = boundary + 1;
                let needs = placements
                    .iter()
                    .enumerate()
                    .any(|(idx, &(_, col, _, _))| col == right_col && panel_show_y_axis(idx));
                if needs { inner_left } else { 0.0 }
            })
            .collect();
        let row_gutters: Vec<f32> = (0..rows.saturating_sub(1))
            .map(|boundary| {
                let needs_x = placements
                    .iter()
                    .enumerate()
                    .any(|(idx, &(row, _, row_span, _))| {
                        row + row_span.saturating_sub(1) == boundary && panel_show_x_axis(idx)
                    });
                if needs_x { inner_bottom } else { small_row_gap }
            })
            .collect();
        let total_col_gutters: f32 = col_gutters.iter().sum();
        let total_row_gutters: f32 = row_gutters.iter().sum();
        let plot_w = if cols > 1 {
            let denom = cols as f32 + gap_x_pct * (cols as f32 - 1.0);
            ((area.w - total_col_gutters) / denom.max(0.1)).max(24.0)
        } else {
            area.w
        };
        let plot_h = if rows > 1 {
            let denom = rows as f32 + gap_y_pct * (rows as f32 - 1.0);
            ((area.h - total_row_gutters) / denom.max(0.1)).max(24.0)
        } else {
            area.h
        };
        let gap_x = if cols > 1 { gap_x_pct * plot_w } else { 0.0 };
        let gap_y = if rows > 1 { gap_y_pct * plot_h } else { 0.0 };
        let mut cell_x0 = Vec::with_capacity(cols);
        let mut cell_x1 = Vec::with_capacity(cols);
        let mut cursor_x = area.x;
        for col in 0..cols {
            cell_x0.push(cursor_x);
            let x1 = cursor_x + plot_w;
            cell_x1.push(x1);
            cursor_x = x1 + gap_x + col_gutters.get(col).copied().unwrap_or(0.0);
        }
        let mut cell_y0 = Vec::with_capacity(rows);
        let mut cell_y1 = Vec::with_capacity(rows);
        let mut cursor_y = area.y;
        for row in 0..rows {
            cell_y0.push(cursor_y);
            let y1 = cursor_y + plot_h;
            cell_y1.push(y1);
            cursor_y = y1 + gap_y + row_gutters.get(row).copied().unwrap_or(0.0);
        }
        let _ = (cell_x0.len(), cell_y0.len());

        let mut panels: Vec<PanelLayout> = Vec::with_capacity(panel_count);
        for index in 0..panel_count {
            let meta = fig.panels.get(index);
            let panel_has_right = fig
                .plots
                .iter()
                .any(|p| p.panel as usize == index && p.y_axis.eq_ignore_ascii_case("right"));
            let (x_range, y_range, y2_range, x_scale, y_scale, has_y2, show_x_axis, show_y_axis) =
                if multi {
                    if let Some(panel) = meta {
                        let has_right = panel.has_y2 || panel_has_right;
                        (
                            panel.x_range,
                            panel.y_range,
                            if has_right {
                                panel.y2_range
                            } else {
                                panel.y_range
                            },
                            panel.x_scale.as_str(),
                            panel.y_scale.as_str(),
                            has_right,
                            panel.show_x_axis,
                            panel.show_y_axis,
                        )
                    } else {
                        (
                            fig.x_range,
                            fig.y_range,
                            fig.y_range,
                            fig.x_scale.as_str(),
                            fig.y_scale.as_str(),
                            panel_has_right,
                            fig.show_x_axis,
                            fig.show_y_axis,
                        )
                    }
                } else {
                    let has_right = meta.map(|p| p.has_y2).unwrap_or(false) || panel_has_right;
                    let y2_range = if has_right {
                        meta.map(|p| p.y2_range).unwrap_or(fig.y_range)
                    } else {
                        fig.y_range
                    };
                    (
                        fig.x_range,
                        fig.y_range,
                        y2_range,
                        fig.x_scale.as_str(),
                        fig.y_scale.as_str(),
                        has_right,
                        fig.show_x_axis,
                        fig.show_y_axis,
                    )
                };
            let (row, col, row_span, col_span) =
                placements.get(index).copied().unwrap_or((0, 0, 1, 1));
            let base_plot = if multi {
                let col_end = (col + col_span).min(cols).max(col + 1);
                let row_end = (row + row_span).min(rows).max(row + 1);
                let x = cell_x0.get(col).copied().unwrap_or(area.x);
                let y = cell_y0.get(row).copied().unwrap_or(area.y);
                let w = (cell_x1.get(col_end - 1).copied().unwrap_or(area.right()) - x).max(10.0);
                let h = (cell_y1.get(row_end - 1).copied().unwrap_or(area.bottom()) - y).max(10.0);
                Rect::new(x, y, w, h)
            } else {
                area
            };
            let panel_title_text = meta.map(|p| p.title.clone()).unwrap_or_default();
            let panel_subtitle_text = meta.map(|p| p.subtitle.clone()).unwrap_or_default();
            let title_em = style.label_pt.max(6.0);
            let raw_title_h = if !panel_title_text.trim().is_empty() {
                title_em * 1.2 + 2.0
            } else {
                0.0
            };
            let raw_subtitle_h = if !panel_subtitle_text.trim().is_empty() {
                title_em * 0.9 + 1.0
            } else {
                0.0
            };
            let header_budget = (base_plot.h - MIN_PANEL_PLOT_H).max(0.0);
            let title_h = raw_title_h.min(header_budget);
            let subtitle_h = raw_subtitle_h.min((header_budget - title_h).max(0.0));
            let title_rect = Rect::new(base_plot.x, base_plot.y, base_plot.w, title_h);
            let subtitle_rect =
                Rect::new(base_plot.x, base_plot.y + title_h, base_plot.w, subtitle_h);
            let mut plot = Rect::new(
                base_plot.x,
                base_plot.y + title_h + subtitle_h,
                base_plot.w,
                (base_plot.h - title_h - subtitle_h).max(10.0),
            );
            let mut has_colorbar = false;
            let mut colorbar_range = [0.0, 1.0];
            let mut colorbar_cmap = "viridis".to_string();
            let mut colorbar_label = "Value".to_string();
            for plot_spec in fig.plots.iter().filter(|p| !p.hidden) {
                if multi && plot_spec.panel as usize != index {
                    continue;
                }
                if !plot_spec.show_colorbar {
                    continue;
                }
                if let Some((zlo, zhi)) = plot_colorbar_range(plot_spec) {
                    has_colorbar = true;
                    colorbar_range = [zlo, zhi];
                    colorbar_cmap = if plot_spec.cmap.trim().is_empty() {
                        "viridis".into()
                    } else {
                        plot_spec.cmap.clone()
                    };
                    colorbar_label = if plot_spec.z_label.trim().is_empty() {
                        "Value".into()
                    } else {
                        plot_spec.z_label.clone()
                    };
                    break;
                }
            }
            if has_y2 {
                // Reserve room for the right-hand ticks and Y2 label, like
                // matplotlib's twinx + constrained layout.
                plot.w = (plot.w - 56.0 * sx).max(18.0);
            }
            if has_colorbar {
                plot.w = (plot.w - 44.0 * sx).max(18.0);
            }
            // Equal data aspect for matrix heatmaps (matplotlib set_aspect('equal')).
            {
                let equal_plot = fig.plots.iter().find(|p| {
                    !p.hidden
                        && (!multi || p.panel as usize == index)
                        && matches!(
                            p.style_kind.trim().to_ascii_lowercase().as_str(),
                            "heatmap" | "contour"
                        )
                        && p.equal_aspect
                });
                if let Some(plot_spec) = equal_plot {
                    let (span_x, span_y) = if let Some(grid) = plot_spec.grid.as_ref() {
                        if grid.x.len() >= 2 && grid.y.len() >= 2 {
                            (
                                (grid.x[grid.x.len() - 1] - grid.x[0]).abs(),
                                (grid.y[grid.y.len() - 1] - grid.y[0]).abs(),
                            )
                        } else {
                            (
                                (x_range[1] - x_range[0]).abs(),
                                (y_range[1] - y_range[0]).abs(),
                            )
                        }
                    } else {
                        (
                            (x_range[1] - x_range[0]).abs(),
                            (y_range[1] - y_range[0]).abs(),
                        )
                    };
                    if span_x > 1e-12 && span_y > 1e-12 {
                        let target_ratio = (span_x / span_y) as f32;
                        let desired_w = plot.h * target_ratio;
                        if desired_w < plot.w {
                            let new_w = desired_w.max(MIN_PANEL_PLOT_W * 0.5);
                            let dx = (plot.w - new_w) * 0.5;
                            plot.x += dx;
                            plot.w = new_w;
                        } else if desired_w > plot.w {
                            let desired_h = plot.w / target_ratio;
                            if desired_h < plot.h {
                                let new_h = desired_h.max(MIN_PANEL_PLOT_H * 0.5);
                                let dy = (plot.h - new_h) * 0.5;
                                plot.y += dy;
                                plot.h = new_h;
                            }
                        }
                    }
                }
            }
            let colorbar = Rect::new(
                plot.right() + 9.0 * sx,
                plot.y + plot.h * 0.08,
                11.0 * sx,
                (plot.h * 0.84).max(20.0),
            );
            let x_log = x_scale.eq_ignore_ascii_case("log");
            let y_log = y_scale.eq_ignore_ascii_case("log");
            let y2_log = y_scale.eq_ignore_ascii_case("log");
            let panel_x_target = if fig.x_tick_count > 0 {
                x_target
            } else {
                ((plot.w / (style.tick_pt.max(5.0) * 3.1)).floor() as usize).clamp(2, x_target)
            };
            let panel_y_target = if fig.y_tick_count > 0 {
                y_target
            } else {
                ((plot.h / (style.tick_pt.max(5.0) * 2.5)).floor() as usize).clamp(2, y_target)
            };
            let mut x_ticks = if x_log {
                log_ticks(x_range[0], x_range[1], panel_x_target)
            } else if fig.x_tick_count > 0 {
                explicit_ticks(x_range[0], x_range[1], panel_x_target)
            } else {
                nice_ticks(x_range[0], x_range[1], panel_x_target)
            };
            let mut y_ticks = if y_log {
                log_ticks(y_range[0], y_range[1], panel_y_target)
            } else if fig.y_tick_count > 0 {
                explicit_ticks(y_range[0], y_range[1], panel_y_target)
            } else {
                nice_ticks(y_range[0], y_range[1], panel_y_target)
            };
            if let Some(panel_meta) = meta {
                if !panel_meta.x_tick_labels.is_empty() {
                    x_ticks = panel_meta
                        .x_tick_labels
                        .iter()
                        .enumerate()
                        .map(|(i, label)| {
                            let value = panel_meta
                                .x_tick_positions
                                .get(i)
                                .copied()
                                .unwrap_or((i + 1) as f64);
                            (value, label.clone())
                        })
                        .collect();
                } else if fig.date_axis.active
                    && !fig.date_axis.tick_labels.is_empty()
                    && fig.date_axis.tick_positions.len() == fig.date_axis.tick_labels.len()
                {
                    x_ticks = fig
                        .date_axis
                        .tick_labels
                        .iter()
                        .enumerate()
                        .map(|(i, label)| (fig.date_axis.tick_positions[i], label.clone()))
                        .collect();
                }
                if !panel_meta.y_tick_labels.is_empty() {
                    y_ticks = panel_meta
                        .y_tick_labels
                        .iter()
                        .enumerate()
                        .map(|(i, label)| {
                            let value = panel_meta
                                .y_tick_positions
                                .get(i)
                                .copied()
                                .unwrap_or((i + 1) as f64);
                            (value, label.clone())
                        })
                        .collect();
                }
            }
            let y2_ticks = if y2_log {
                log_ticks(y2_range[0], y2_range[1], y_target)
            } else if fig.y_tick_count > 0 {
                explicit_ticks(y2_range[0], y2_range[1], y_target)
            } else {
                nice_ticks(y2_range[0], y2_range[1], y_target)
            };
            // Place both axis labels a consistent gap beyond the tick-label
            // boxes. The Y label tracks the widest Y tick so extra digits or
            // precision never eat into that gap.
            let gap = axis_label_gap();
            let x_label_top = plot.bottom() + 9.0 + style.tick_pt * 1.2 + gap;
            let x_label = if multi {
                Rect::new(plot.x, x_label_top, plot.w, 16.0 * sy)
            } else {
                Rect::new(plot.x, x_label_top, plot.w, 18.0 * sy)
            };
            let max_y_tick_w = y_ticks
                .iter()
                .map(|(_, label)| tick_label_width(label, style.tick_pt))
                .fold(0.0_f32, f32::max);
            let y_label_center = plot.x - 12.0 - max_y_tick_w - gap - style.label_pt * 0.6;
            let y_label_x = y_label_center - 9.0 * sx;
            let y_label = if multi {
                let yh = (plot.h * 0.55).max(16.0);
                Rect::new(y_label_x, plot.y + (plot.h - yh) * 0.5, 18.0 * sx, yh)
            } else {
                Rect::new(
                    y_label_x,
                    plot.y + 62.0 * sy,
                    18.0 * sx,
                    (plot.h - 124.0 * sy).max(20.0),
                )
            };
            let y2_label = Rect::new(
                plot.right() + 46.0 * sx,
                plot.y + (plot.h - 18.0 * sy).max(16.0) * 0.5,
                18.0 * sx,
                (plot.h * 0.55).max(16.0),
            );
            let panel_plots: Vec<&Plot> = fig
                .plots
                .iter()
                .filter(|p| !p.hidden && (!multi || p.panel as usize == index))
                .collect();
            let panel_plots_all: Vec<&Plot> = fig
                .plots
                .iter()
                .filter(|p| !multi || p.panel as usize == index)
                .collect();
            let mut seen = HashSet::new();
            let mut legend_names: Vec<String> = Vec::new();
            let mut all_legend_names: Vec<String> = Vec::new();
            let mut seen_all = HashSet::new();
            for plot_spec in &panel_plots_all {
                let name = if plot_spec.legend.trim().is_empty() {
                    plot_spec.name.clone()
                } else {
                    plot_spec.legend.clone()
                };
                if !name.trim().is_empty() && seen_all.insert(name.clone()) {
                    all_legend_names.push(name);
                }
            }
            for plot_spec in &panel_plots {
                let name = if plot_spec.legend.trim().is_empty() {
                    plot_spec.name.clone()
                } else {
                    plot_spec.legend.clone()
                };
                if !name.trim().is_empty() && seen.insert(name.clone()) {
                    legend_names.push(name);
                }
            }
            let panel_show_legend = if multi {
                meta.map(|p| p.show_legend).unwrap_or(fig.show_legend)
            } else {
                fig.show_legend
            };
            let legend_cols = meta.map(|p| p.legend_cols.max(1)).unwrap_or(1);
            let legend_max_chars = legend_names
                .iter()
                .map(|name| crate::math::render_math(name).chars().count() as f32)
                .fold(0.0_f32, f32::max);
            let full_max_chars = all_legend_names
                .iter()
                .map(|name| crate::math::render_math(name).chars().count() as f32)
                .fold(0.0_f32, f32::max);
            let (legend_w, legend_h, _) = legend_metrics_cols(
                &style,
                legend_names.len(),
                legend_max_chars,
                multi,
                legend_cols,
            );
            let (full_w, full_h, _) = legend_metrics_cols(
                &style,
                all_legend_names.len(),
                full_max_chars,
                multi,
                legend_cols,
            );
            let data_points =
                sample_panel_points(&panel_plots, &plot, x_range, y_range, x_log, y_log);
            let all_points =
                sample_panel_points(&panel_plots_all, &plot, x_range, y_range, x_log, y_log);
            let effective_reflines = if multi {
                meta.map(|p| p.reflines.as_slice())
                    .unwrap_or(fig.reflines.as_slice())
            } else {
                fig.reflines.as_slice()
            };
            let mut ref_obstacles: Vec<Rect> = Vec::new();
            for refline in effective_reflines {
                if refline.axis == "h" && refline.value >= y_range[0] && refline.value <= y_range[1]
                {
                    let y = plot.bottom()
                        - axis_t(refline.value, y_range[0], y_range[1], y_log) as f32 * plot.h;
                    ref_obstacles.push(Rect::new(plot.x, y - 2.0, plot.w, 4.0));
                } else if refline.axis != "h"
                    && refline.value >= x_range[0]
                    && refline.value <= x_range[1]
                {
                    let x = plot.x
                        + axis_t(refline.value, x_range[0], x_range[1], x_log) as f32 * plot.w;
                    ref_obstacles.push(Rect::new(x - 2.0, plot.y, 4.0, plot.h));
                }
            }
            let mut outside_candidates: Vec<Rect> = Vec::new();
            if multi {
                let size = (legend_w * sx, legend_h * sy);
                if !show_x_axis {
                    let y = plot.bottom() + 4.0 * sy;
                    if y + size.1 <= ph - 2.0 {
                        outside_candidates.push(Rect::new(
                            (plot.right() - size.0 - 2.0).max(plot.x),
                            y,
                            size.0,
                            size.1,
                        ));
                        outside_candidates.push(Rect::new(plot.x + 2.0, y, size.0, size.1));
                    }
                } else if row > 0 {
                    let prev_idx = index.saturating_sub(cols);
                    let prev_x_label = panels.get(prev_idx).and_then(|p| {
                        if !p.show_x_axis {
                            return None;
                        }
                        let chars = fig
                            .panels
                            .get(prev_idx)
                            .map(|meta| {
                                crate::math::render_math(&meta.x_label).chars().count() as f32
                            })
                            .unwrap_or(4.0)
                            .max(1.0);
                        let w = (chars * style.label_pt * 0.62 + 6.0).min(p.x_label.w);
                        Some(Rect::new(
                            p.x_label.x + (p.x_label.w - w) * 0.5,
                            p.x_label.y,
                            w,
                            p.x_label.h,
                        ))
                    });
                    let prev_legend = panels.get(prev_idx).map(|p| p.legend);
                    let y = plot.y - size.1 - 3.0;
                    for x in [(plot.right() - size.0 - 2.0).max(plot.x), plot.x + 2.0] {
                        let candidate = Rect::new(x, y, size.0, size.1);
                        if candidate.x >= 0.0
                            && candidate.right() <= pw
                            && candidate.y >= 0.0
                            && !prev_x_label.is_some_and(|r| candidate.intersects(&r))
                            && !prev_legend.is_some_and(|r| candidate.intersects(&r))
                        {
                            outside_candidates.push(candidate);
                            break;
                        }
                    }
                }
            }
            let legend_anchor = meta
                .map(|p| p.legend_anchor.clone())
                .unwrap_or_else(|| "auto".to_string());
            let layer_legend_x = if multi {
                meta.and_then(|p| p.legend_x)
            } else {
                None
            };
            let layer_legend_y = if multi {
                meta.and_then(|p| p.legend_y)
            } else {
                None
            };
            let legend = place_legend(
                fig,
                &plot,
                multi,
                (legend_w * sx, legend_h * sy),
                (full_w * sx, full_h * sy),
                &all_points,
                &legend_anchor,
                layer_legend_x,
                layer_legend_y,
                sx,
                sy,
                &outside_candidates,
                &ref_obstacles,
            );
            let mut occupied: Vec<Rect> = Vec::new();
            if panel_show_legend && !legend_names.is_empty() {
                occupied.push(legend);
            }
            if has_colorbar {
                occupied.push(colorbar);
            }
            let mut refline_labels: Vec<ReflineLabelLayout> = Vec::new();
            for (ref_index, refline) in effective_reflines.iter().enumerate() {
                if refline.label.trim().is_empty() {
                    continue;
                }
                let label = crate::math::render_math(&refline.label);
                let chars = label.chars().count() as f32;
                let label_w = (chars * 5.7 + 8.0).max(24.0);
                let label_h = 12.0;
                let rect = if refline.axis == "h" {
                    if refline.value < y_range[0] || refline.value > y_range[1] {
                        continue;
                    }
                    let line_y = plot.bottom()
                        - axis_t(refline.value, y_range[0], y_range[1], y_log) as f32 * plot.h;
                    place_refline_label(
                        &plot,
                        (line_y, true),
                        (label_w, label_h),
                        &occupied,
                        &data_points,
                    )
                } else {
                    if refline.value < x_range[0] || refline.value > x_range[1] {
                        continue;
                    }
                    let line_x = plot.x
                        + axis_t(refline.value, x_range[0], x_range[1], x_log) as f32 * plot.w;
                    place_refline_label(
                        &plot,
                        (line_x, false),
                        (label_w, label_h),
                        &occupied,
                        &data_points,
                    )
                };
                occupied.push(rect);
                refline_labels.push(ReflineLabelLayout {
                    index: ref_index,
                    rect,
                });
            }
            panels.push(PanelLayout {
                plot,
                title: panel_title_text,
                subtitle: panel_subtitle_text,
                title_rect,
                subtitle_rect,
                x_label,
                y_label,
                y2_label,
                legend,
                legend_cols,
                panel_index: index,
                x_range,
                y_range,
                y2_range,
                x_log,
                y_log,
                y2_log,
                x_ticks,
                y_ticks,
                y2_ticks,
                has_y2,
                has_colorbar,
                colorbar,
                colorbar_range,
                colorbar_cmap,
                colorbar_label,
                show_x_axis,
                show_y_axis,
                refline_labels,
            });
        }
        let first = panels[0].clone();
        let plot = first.plot;
        let x_range = first.x_range;
        let y_range = first.y_range;
        let y2_range = first.y2_range;
        let x_log = first.x_log;
        let y_log = first.y_log;
        let y2_log = first.y2_log;
        let x_ticks = first.x_ticks.clone();
        let y_ticks = first.y_ticks.clone();
        let y2_ticks = first.y2_ticks.clone();
        let has_y2 = first.has_y2;
        let has_colorbar = first.has_colorbar;
        let colorbar = first.colorbar;
        let colorbar_range = first.colorbar_range;
        let colorbar_cmap = first.colorbar_cmap.clone();
        let colorbar_label = first.colorbar_label.clone();
        let mut annotations_layout: Vec<AnnotationLayout> = Vec::new();
        let palette: Vec<(usize, &gm_bridge::Annotation)> = if fig.annotations.is_empty() {
            if fig.annotation.text.trim().is_empty() {
                Vec::new()
            } else {
                vec![(usize::MAX, &fig.annotation)]
            }
        } else {
            fig.annotations.iter().enumerate().collect()
        };
        for (source_index, ann) in palette {
            if ann.text.trim().is_empty() {
                continue;
            }
            let ann_panel = if multi {
                (ann.panel as usize).min(panels.len().saturating_sub(1))
            } else {
                0
            };
            let panel = &panels[ann_panel];
            let size = ann.size.max(4.0) as f32;
            let wrap = ann.wrap;
            let lines =
                wrap_annotation_lines(&ann.text, size, (panel.plot.w * 0.86).max(48.0), wrap);
            let max_chars = lines
                .iter()
                .map(|l| l.chars().count() as f32)
                .fold(1.0_f32, f32::max);
            let pad = if ann.background.trim().is_empty() {
                2.0
            } else {
                5.0
            };
            let aw = (max_chars * size * 0.62 + pad * 2.0).max(40.0);
            let ah = (lines.len() as f32 * size * 1.30 + pad * 2.0).max(18.0);
            let (px, py) = panel.map(ann.x, ann.y);
            let base = Rect::new(px - aw * 0.5, py - ah * 0.5, aw, ah);
            let mut occupied: Vec<Rect> = Vec::new();
            if (multi
                && fig
                    .panels
                    .get(ann_panel)
                    .map(|p| p.show_legend)
                    .unwrap_or(fig.show_legend))
                || (!multi && fig.show_legend)
            {
                occupied.push(panel.legend);
            }
            if panel.has_colorbar {
                occupied.push(panel.colorbar);
            }
            for label in &panel.refline_labels {
                occupied.push(label.rect);
            }
            let ann_plots: Vec<&Plot> = fig
                .plots
                .iter()
                .filter(|p| !p.hidden && (!multi || p.panel as usize == ann_panel))
                .collect();
            let pts = sample_panel_points(
                &ann_plots,
                &panel.plot,
                panel.x_range,
                panel.y_range,
                panel.x_log,
                panel.y_log,
            );
            let rect = place_annotation(base, &panel.plot, &occupied, &pts);
            let leader_point = if ann.leader {
                let lx = if ann.leader_x == 0.0 && ann.leader_y == 0.0 {
                    ann.x
                } else {
                    ann.leader_x
                };
                let ly = if ann.leader_x == 0.0 && ann.leader_y == 0.0 {
                    ann.y
                } else {
                    ann.leader_y
                };
                Some(panel.map(lx, ly))
            } else {
                None
            };
            annotations_layout.push(AnnotationLayout {
                source_index,
                panel: ann_panel,
                rect,
                lines,
                leader_point,
            });
        }
        let annotation = annotations_layout
            .first()
            .map(|a| a.rect)
            .unwrap_or_else(|| {
                let (ax, ay) = map_data(fig, &plot, fig.annotation.x, fig.annotation.y);
                let (aw, ah) = annotation_box_size(fig);
                Rect::new(ax - aw * 0.5, ay - ah * 0.5, aw, ah)
            });
        let legend = first.legend;
        let (hx, hy) = map_data(fig, &plot, fig.hover.x, fig.hover.y);
        Self {
            paper: Rect::new(0.0, 0.0, pw, ph),
            plot,
            title: Rect::new(0.0, title_y * sy, pw, 22.0 * sy),
            subtitle: Rect::new(0.0, subtitle_y * sy, pw, 14.0 * sy),
            legend,
            annotation,
            hover_point: (hx, hy),
            hover_x_badge: Rect::new(
                (hx - 21.0).clamp(plot.x - 22.0, (plot.right() - 20.0).max(plot.x)),
                plot.bottom() + 5.0,
                42.0,
                17.0,
            ),
            hover_y_badge: Rect::new(52.0 * sx, hy - 8.5, 46.0, 17.0),
            hover_readout: Rect::new(
                (hx - 172.0).clamp(8.0, (pw - 160.0).max(8.0)),
                hy + 28.0,
                152.0,
                66.0,
            ),
            x_label: first.x_label,
            y_label: first.y_label,
            x_range,
            y_range,
            y2_range,
            x_log,
            y_log,
            y2_log,
            x_ticks,
            y_ticks,
            y2_ticks,
            has_y2,
            has_colorbar,
            colorbar,
            colorbar_range,
            colorbar_cmap,
            colorbar_label,
            panels,
            annotations: annotations_layout,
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
        out.annotations = self
            .annotations
            .iter()
            .map(|ann| AnnotationLayout {
                source_index: ann.source_index,
                panel: ann.panel,
                rect: r(ann.rect),
                lines: ann.lines.clone(),
                leader_point: ann.leader_point.map(|(x, y)| (x * z, y * z)),
            })
            .collect();
        out.hover_point = (self.hover_point.0 * z, self.hover_point.1 * z);
        out.hover_x_badge = r(self.hover_x_badge);
        out.hover_y_badge = r(self.hover_y_badge);
        out.hover_readout = r(self.hover_readout);
        out.x_label = r(self.x_label);
        out.y_label = r(self.y_label);
        out.y2_range = self.y2_range;
        out.y2_log = self.y2_log;
        out.y2_ticks = self.y2_ticks.clone();
        out.has_colorbar = self.has_colorbar;
        out.colorbar = r(self.colorbar);
        out.colorbar_range = self.colorbar_range;
        out.colorbar_cmap = self.colorbar_cmap.clone();
        out.colorbar_label = self.colorbar_label.clone();
        out.panels = self.panels.iter().map(|p| p.scaled(z)).collect();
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

    pub fn map_y2(&self, y: f64) -> f32 {
        let ty = axis_t(y, self.y2_range[0], self.y2_range[1], self.y2_log);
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
    let (pw, ph) = paper_size(base);
    let plot_w = PLOT_W * (pw / PAPER_W);
    let plot_h = PLOT_H * (ph / PAPER_H);
    let cx = (x0 + x1) * 0.5 - (pan.0 as f64 / plot_w as f64) * x_span;
    let cy = (y0 + y1) * 0.5 + (pan.1 as f64 / plot_h as f64) * y_span;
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

/// Generate exactly `count` evenly spaced major ticks across the domain.
/// Used when the user explicitly sets a major-tick count so the visible
/// tick count tracks the setting regardless of nice-step rounding.
pub fn explicit_ticks(min: f64, max: f64, count: usize) -> Vec<(f64, String)> {
    if !min.is_finite() || !max.is_finite() || max <= min {
        return Vec::new();
    }
    let n = count.max(2);
    let step = (max - min) / (n - 1) as f64;
    let decimals = ((0.0 - step.log10()).ceil().max(0.0) as usize + 1).min(4);
    (0..n)
        .map(|i| {
            let value = if i == 0 {
                min
            } else if i + 1 == n {
                max
            } else {
                min + step * i as f64
            };
            (value, format_tick_value(value, decimals))
        })
        .collect()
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
    } else if (0.01..100000.0).contains(&value) {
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

pub fn format_tick_public(value: f64, span: f64) -> String {
    let span = span.abs().max(1e-12);
    let decimals = ((0.0 - (span / 4.0).log10()).ceil().max(0.0) as usize + 1).min(4);
    format_tick_value(value, decimals)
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
        assert_eq!(layout.legend, Rect::new(486.0, 88.0, 118.0, 36.5));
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
    fn stack_panels_tile_vertically_with_shared_x() {
        let mut snap = gm_bridge::demo_snapshot();
        let mut fig = snap.figure.clone();
        fig.graph_type = "stack".into();
        fig.layout_rows = 2;
        fig.layout_cols = 1;
        let bottom = gm_bridge::FigurePanel {
            name: "Layer 1".into(),
            x_range: fig.x_range,
            y_range: [0.0, 1.0],
            show_x_axis: false,
            ..Default::default()
        };
        let mut top = bottom.clone();
        top.name = "Layer 2".into();
        top.y_range = [1.0, 2.0];
        top.show_x_axis = true;
        fig.panels = vec![bottom, top];
        fig.show_x_axis = false;
        snap.figure = fig;
        let layout = FigureLayout::compute(&snap.figure);
        assert_eq!(layout.panels.len(), 2);
        let first = &layout.panels[0];
        let second = &layout.panels[1];
        assert!(!first.show_x_axis && second.show_x_axis);
        assert!(first.plot.bottom() < second.plot.y);
        assert_eq!(first.plot.x, second.plot.x);
        assert_eq!(first.plot.w, second.plot.w);
        assert_eq!(first.x_range, second.x_range);
        let svg = crate::figure_svg(&snap.figure, &crate::SvgOptions::default());
        assert!(svg.contains("plot-clip-0") && svg.contains("plot-clip-1"));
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
        assert!(
            labels
                .iter()
                .any(|l| l.contains("10^") || *l == "1" || *l == "10")
        );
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

    #[test]
    fn paper_size_and_journal_style_change_with_preset() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        let (w, h) = paper_size(&fig);
        assert!((w - 660.0).abs() < 0.01);
        assert!((h - 440.0).abs() < 0.01);
        fig.journal = "Science · 1 column".into();
        fig.width_mm = 55.0;
        fig.height_mm = 45.0;
        let style = figure_style(&fig);
        assert!(style.label_pt < 9.0);
        assert!(style.line_scale < 1.0);
        let (w2, h2) = paper_size(&fig);
        assert!((w2 / h2 - 55.0 / 45.0).abs() < 0.01);
        fig.paper_label = "Dark · 55 × 45 mm".into();
        let dark = figure_style(&fig);
        assert_ne!(dark.paper_bg, style.paper_bg);
        assert!(dark.ink != style.ink);
    }

    #[test]
    fn hiding_title_and_subtitle_expands_plot_into_freed_space() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        let base = FigureLayout::compute(&fig);
        assert_eq!(base.plot.y, 71.0);
        assert_eq!(base.plot.h, 308.0);

        fig.show_subtitle = false;
        let no_sub = FigureLayout::compute(&fig);
        assert!(no_sub.plot.y < base.plot.y);
        assert!(no_sub.plot.h > base.plot.h);

        fig.show_title = false;
        let none = FigureLayout::compute(&fig);
        assert!(none.plot.y < no_sub.plot.y);
        assert!(none.plot.h > no_sub.plot.h);
        assert_eq!(none.plot.bottom(), base.plot.bottom());

        fig.show_title = true;
        fig.show_subtitle = true;
        let back = FigureLayout::compute(&fig);
        assert_eq!(back.plot, base.plot);
    }

    #[test]
    fn tight_grid_places_legends_and_refline_labels_without_collisions() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "grid".into();
        fig.layout_rows = 2;
        fig.layout_cols = 2;
        fig.panels = (0..4)
            .map(|index| gm_bridge::FigurePanel {
                name: format!("P{}", index + 1),
                x_label: "X (mm)".into(),
                y_label: "Signal".into(),
                x_range: [0.0, 10.0],
                y_range: [0.0, 10.0],
                show_x_axis: true,
                show_y_axis: true,
                show_legend: true,
                ..Default::default()
            })
            .collect();
        for (index, panel) in fig.panels.iter_mut().enumerate() {
            panel.reflines = vec![
                gm_bridge::RefLine {
                    axis: "h".into(),
                    value: 8.5,
                    label: format!("peak {}", index + 1),
                    color: String::new(),
                    width: 1.5,
                    line_style: "dash".into(),
                },
                gm_bridge::RefLine {
                    axis: "v".into(),
                    value: 8.8,
                    label: format!("cutoff {}", index + 1),
                    color: String::new(),
                    width: 1.5,
                    line_style: "dash".into(),
                },
            ];
        }
        fig.plots = (0..4)
            .map(|index| gm_bridge::Plot {
                panel: index,
                legend: format!("series {}", index + 1),
                points: vec![[0.0, 0.0], [5.0, 9.5], [10.0, 10.0]],
                ..gm_bridge::Plot::default()
            })
            .collect();
        fig.legend.clear();
        let layout = FigureLayout::compute(&fig);
        assert_eq!(layout.panels.len(), 4);
        for panel in &layout.panels {
            let inside = panel.plot.x <= panel.legend.x
                && panel.legend.right() <= panel.plot.right()
                && panel.plot.y <= panel.legend.y
                && panel.legend.bottom() <= panel.plot.bottom();
            let outside = !panel.legend.intersects(&panel.plot);
            assert!(
                inside || outside,
                "legend must be cleanly inside or outside its panel plot: {:?} vs {:?}",
                panel.legend,
                panel.plot
            );
            assert!(
                panel.legend.x >= 0.0
                    && panel.legend.right() <= layout.paper.w
                    && panel.legend.y >= 0.0
                    && panel.legend.bottom() <= layout.paper.h,
                "legend must stay on the paper: {:?}",
                panel.legend
            );
            assert_eq!(panel.refline_labels.len(), 2);
            for (i, label) in panel.refline_labels.iter().enumerate() {
                assert!(
                    panel.plot.contains(label.rect.x, label.rect.y)
                        && label.rect.right() <= panel.plot.right()
                        && label.rect.bottom() <= panel.plot.bottom(),
                    "refline label must stay inside plot: {:?}",
                    label.rect
                );
                assert!(
                    !label.rect.intersects(&panel.legend),
                    "refline label overlaps legend: {:?} / {:?}",
                    label.rect,
                    panel.legend
                );
                for other in panel.refline_labels.iter().skip(i + 1) {
                    assert!(
                        !label.rect.intersects(&other.rect),
                        "refline labels overlap: {:?} / {:?}",
                        label.rect,
                        other.rect
                    );
                }
            }
        }
    }

    #[test]
    fn multi_panel_grid_uses_paper_space_instead_of_wasting_gutters() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "grid".into();
        fig.layout_rows = 2;
        fig.layout_cols = 2;
        fig.panels = (0..4)
            .map(|index| gm_bridge::FigurePanel {
                name: format!("P{}", index + 1),
                x_range: [0.0, 10.0],
                y_range: [0.0, 1.0],
                show_x_axis: true,
                show_y_axis: true,
                show_legend: false,
                ..Default::default()
            })
            .collect();
        fig.plots = (0..4)
            .map(|index| gm_bridge::Plot {
                panel: index,
                points: vec![[0.0, 0.0], [10.0, 1.0]],
                ..gm_bridge::Plot::default()
            })
            .collect();
        let layout = FigureLayout::compute(&fig);
        let top_left = &layout.panels[0];
        let bottom_right = &layout.panels[3];
        // The bottom row fills down to the plot-area baseline, leaving only
        // the paper's normal label margin instead of an empty per-cell band.
        assert!(bottom_right.plot.bottom() >= 378.0);
        assert!(bottom_right.plot.bottom() <= layout.paper.h - 50.0);
        // First column starts at the paper plot origin without an extra gutter.
        assert!((top_left.plot.x - PLOT_X).abs() < 0.01);
        assert!(top_left.plot.w > 215.0);
        assert!(top_left.plot.h > 120.0);
        assert_eq!(top_left.plot.w, bottom_right.plot.w);
        assert!(bottom_right.plot.right() <= layout.paper.w - 30.0);
        assert!(bottom_right.plot.bottom() <= layout.paper.h - 50.0);
    }

    #[test]
    fn stack_legends_are_compact_and_stay_off_the_curves() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "stack".into();
        fig.layout_rows = 3;
        fig.layout_cols = 1;
        fig.panels = (0..3)
            .map(|index| gm_bridge::FigurePanel {
                name: format!("P{}", index + 1),
                x_range: [0.0, 10.0],
                y_range: [-0.7, 0.7],
                show_x_axis: index == 2,
                show_y_axis: true,
                show_legend: true,
                ..Default::default()
            })
            .collect();
        let points: Vec<[f64; 2]> = (0..161)
            .map(|i| {
                let x = i as f64 * 10.0 / 160.0;
                [x, 0.9 * (-0.22 * x).exp() * (2.1 * x + 0.3).sin()]
            })
            .collect();
        fig.plots = (0..3)
            .map(|index| gm_bridge::Plot {
                panel: index,
                legend: "Signal".into(),
                points: points.clone(),
                ..gm_bridge::Plot::default()
            })
            .collect();
        let layout = FigureLayout::compute(&fig);
        for (index, panel) in layout.panels.iter().enumerate() {
            assert!(
                panel.legend.h <= 22.0 && panel.legend.w <= 80.0,
                "stack legend should be compact: {:?}",
                panel.legend
            );
            let hits = fig.plots[index]
                .points
                .iter()
                .filter(|p| {
                    let (x, y) = panel.map(p[0], p[1]);
                    x >= panel.legend.x - 1.0
                        && x <= panel.legend.right() + 1.0
                        && y >= panel.legend.y - 1.0
                        && y <= panel.legend.bottom() + 1.0
                })
                .count();
            assert_eq!(hits, 0, "legend overlaps data in panel {index}");
        }
    }

    #[test]
    fn double_y_legend_stays_clear_of_secondary_axis_ticks() {
        let mut fig = gm_bridge::demo_snapshot().figure;
        fig.graph_type = "double-y".into();
        fig.x_range = [0.0, 10.0];
        fig.y_range = [-1.0, 1.0];
        fig.legend_x = 486.0;
        fig.legend_y = 88.0;
        let meta = gm_bridge::FigurePanel {
            x_range: fig.x_range,
            y_range: fig.y_range,
            has_y2: true,
            y2_range: [0.0, 100.0],
            y2_label: "Counts".into(),
            ..Default::default()
        };
        fig.panels = vec![meta];
        fig.plots = vec![
            gm_bridge::Plot {
                legend: "Left".into(),
                points: vec![[0.0, 0.0], [10.0, 1.0]],
                ..gm_bridge::Plot::default()
            },
            gm_bridge::Plot {
                legend: "Right".into(),
                y_axis: "right".into(),
                points: vec![[0.0, 0.0], [10.0, 100.0]],
                ..gm_bridge::Plot::default()
            },
        ];
        fig.legend = vec![
            gm_bridge::LegendEntry {
                name: "Left".into(),
                color: "0C8C93".into(),
                symbol: false,
            },
            gm_bridge::LegendEntry {
                name: "Right".into(),
                color: "D8524F".into(),
                symbol: false,
            },
        ];
        let layout = FigureLayout::compute(&fig);
        assert!(layout.has_y2);
        assert!(layout.legend.right() <= layout.plot.right());
        assert!(layout.legend.x >= layout.plot.x);
        assert!(layout.y2_ticks.iter().all(|(value, _)| {
            let y = layout.map_y2(*value);
            !layout.legend.contains(layout.plot.right() + 14.0, y)
        }));
    }

    #[test]
    fn line_style_presets_have_visual_dash_patterns() {
        assert_eq!(LINE_STYLE_OPTIONS.len(), 6);
        assert_eq!(line_style_dashes("solid"), None);
        assert_eq!(line_style_label("double-dash"), "Double dashed");
        for (token, _) in LINE_STYLE_OPTIONS {
            if token != "solid" {
                assert!(
                    line_style_dashes(token).is_some(),
                    "{token} needs a pattern"
                );
            }
        }
        assert_ne!(line_style_dashes("dash"), line_style_dashes("double-dash"));
    }
}

#[cfg(test)]
mod explicit_tick_tests {
    use super::*;
    use gm_bridge::demo_snapshot;

    #[test]
    fn explicit_tick_count_is_honored() {
        for count in 2..=12u32 {
            let mut fig = demo_snapshot().figure;
            fig.x_range = [7.92, 12.082];
            fig.y_range = [8.6, 10.8];
            fig.x_tick_count = count;
            fig.y_tick_count = count;
            let layout = FigureLayout::compute(&fig);
            assert_eq!(layout.x_ticks.len(), count as usize);
            assert_eq!(layout.y_ticks.len(), count as usize);
            assert_eq!(layout.x_ticks.first().unwrap().0, 7.92);
            assert_eq!(layout.x_ticks.last().unwrap().0, 12.082);
        }
    }
    #[test]
    fn axis_labels_keep_configured_gap_from_tick_numbers() {
        let old_gap = crate::layout::axis_label_gap();
        crate::layout::set_axis_label_gap(crate::layout::DEFAULT_AXIS_LABEL_GAP);
        for label_size in [0.0, 24.0] {
            let mut fig = gm_bridge::demo_snapshot().figure;
            fig.label_size = label_size;
            let layout = FigureLayout::compute(&fig);
            let style = crate::layout::figure_style(&fig);
            let panel = &layout.panels[0];
            assert!(
                ((panel.plot.bottom() + 9.0 + style.tick_pt * 1.2 + 8.0) - panel.x_label.y).abs()
                    < 0.01
            );
            assert!(((panel.plot.x - 48.0) - panel.y_label.x).abs() > 0.0);
        }
        // Wider tick numbers push the Y label left without changing the gap.
        let mut narrow = gm_bridge::demo_snapshot().figure;
        narrow.y_range = [0.0, 6.0];
        let mut wide = narrow.clone();
        wide.y_range = [0.0, 0.000123456];
        let narrow_layout = FigureLayout::compute(&narrow);
        let wide_layout = FigureLayout::compute(&wide);
        let style = crate::layout::figure_style(&narrow);
        let gap_for = |layout: &FigureLayout| {
            let panel = &layout.panels[0];
            let max_w = panel
                .y_ticks
                .iter()
                .map(|(_, label)| {
                    crate::math::render_math(label)
                        .chars()
                        .filter(|c| !c.is_whitespace())
                        .count() as f32
                        * style.tick_pt
                        * 0.6
                })
                .fold(0.0_f32, f32::max);
            let label_right = panel.y_label.x + panel.y_label.w * 0.5 + style.label_pt * 0.6;
            let tick_left = panel.plot.x - 12.0 - max_w;
            tick_left - label_right
        };
        let g1 = gap_for(&narrow_layout);
        let g2 = gap_for(&wide_layout);
        assert!((g1 - 8.0).abs() < 0.01, "narrow gap {g1}");
        assert!((g2 - 8.0).abs() < 0.01, "wide gap {g2}");
        assert!(wide_layout.panels[0].y_label.x < narrow_layout.panels[0].y_label.x);
        crate::layout::set_axis_label_gap(old_gap);
    }
}
