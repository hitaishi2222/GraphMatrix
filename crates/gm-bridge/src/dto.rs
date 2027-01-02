//! Stable data-transfer objects shared between the Python sidecar and the
//! Rust GPUI frontend. Every snapshot carries a monotonic `revision`.

use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct AppSnapshot {
    #[serde(default)]
    pub revision: u64,
    #[serde(default)]
    pub project: Project,
    #[serde(default)]
    pub figure: Figure,
    /// All graph figures when the live sidecar supplies more than the active one.
    #[serde(default)]
    pub figures: Vec<Figure>,
    #[serde(default)]
    pub worksheet: Worksheet,
    #[serde(default)]
    pub explorer: Explorer,
    #[serde(default)]
    pub analysis: Analysis,
    #[serde(default)]
    pub console: Console,
    #[serde(default)]
    pub timeline: Timeline,
    #[serde(default)]
    pub export: ExportDialog,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Project {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub file_name: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub dirty: bool,
    #[serde(default)]
    pub active_graph: usize,
    #[serde(default)]
    pub active_sheet: usize,
    #[serde(default)]
    pub graphs: Vec<GraphRef>,
    #[serde(default)]
    pub sheets: Vec<SheetRef>,
    #[serde(default)]
    pub recent: Vec<Recent>,
    #[serde(default)]
    pub live: LiveFeed,
    #[serde(default)]
    pub scripts: Vec<ScriptRef>,
    #[serde(default)]
    pub modified: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GraphRef {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub plots: u32,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct SheetRef {
    #[serde(default)]
    pub book: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub rows: u32,
    #[serde(default)]
    pub cols: u32,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Recent {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub when: String,
    #[serde(default)]
    pub open: bool,
    #[serde(default)]
    pub icon: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct LiveFeed {
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub target: String,
    #[serde(default)]
    pub detail: String,
    #[serde(default)]
    pub live: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ScriptRef {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub meta: String,
}

fn default_true() -> bool {
    true
}

fn default_legend_x() -> f64 {
    486.0
}

fn default_legend_y() -> f64 {
    88.0
}

fn default_legend_opacity() -> f64 {
    0.8
}

fn default_plot_line_width() -> f64 {
    2.0
}

fn default_plot_symbol_size() -> f64 {
    7.0
}

fn default_plot_fill_opacity() -> f64 {
    0.15
}

fn default_plot_line_style() -> String {
    "solid".into()
}

fn default_tick_direction() -> String {
    "out".into()
}

fn default_axis_style() -> String {
    "l".into()
}

fn default_axis_width() -> f64 {
    1.4
}

fn default_minor_tick_count() -> u32 {
    4
}

fn default_layer_count() -> u32 {
    1
}

fn default_panel_gap() -> f64 {
    12.0
}

fn default_stack_offset() -> f64 {
    1.2
}

fn default_y_mode() -> String {
    "absolute".into()
}

fn default_plot_points() -> bool {
    true
}

fn default_plot_n() -> bool {
    true
}

fn default_whisker() -> f64 {
    1.5
}

fn default_missing_groups() -> String {
    "omit_report".into()
}

fn default_stats_test() -> String {
    "welch_holm".into()
}

fn default_box_opacity() -> f64 {
    0.22
}

fn default_palette() -> String {
    "colorblind-8".into()
}

fn default_interpolation() -> String {
    "none".into()
}

fn default_origin() -> String {
    "lower".into()
}

fn default_surface_opacity() -> f64 {
    0.85
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct View3D {
    #[serde(default = "default_view_azimuth")]
    pub azimuth: f64,
    #[serde(default = "default_view_elevation")]
    pub elevation: f64,
    #[serde(default = "default_view_zoom")]
    pub zoom: f64,
    #[serde(default)]
    pub pan_x: f64,
    #[serde(default)]
    pub pan_y: f64,
}

fn default_view_azimuth() -> f64 {
    -60.0
}
fn default_view_elevation() -> f64 {
    30.0
}
fn default_view_zoom() -> f64 {
    1.0
}

impl Default for View3D {
    fn default() -> Self {
        Self {
            azimuth: default_view_azimuth(),
            elevation: default_view_elevation(),
            zoom: default_view_zoom(),
            pan_x: 0.0,
            pan_y: 0.0,
        }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Selection {
    #[serde(default)]
    pub active: bool,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub graph: String,
    #[serde(default)]
    pub panel: u32,
    #[serde(default)]
    pub x_column: String,
    #[serde(default)]
    pub y_column: String,
    #[serde(default)]
    pub row_ids: Vec<u64>,
    #[serde(default)]
    pub row_start: u32,
    #[serde(default)]
    pub row_end: u32,
    #[serde(default)]
    pub x_label: String,
    #[serde(default)]
    pub y_label: String,
    #[serde(default)]
    pub x_min: f64,
    #[serde(default)]
    pub x_max: f64,
    #[serde(default)]
    pub y_min: f64,
    #[serde(default)]
    pub y_max: f64,
    #[serde(default)]
    pub count: u32,
    #[serde(default)]
    pub total: u32,
    #[serde(default)]
    pub x_text: String,
    #[serde(default)]
    pub y_text: String,
    #[serde(default)]
    pub linked_views: Vec<LinkedView>,
    #[serde(default)]
    pub actions: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct LinkedView {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub detail: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct DateAxis {
    #[serde(default)]
    pub active: bool,
    #[serde(default)]
    pub timezone: String,
    #[serde(default)]
    pub timezone_label: String,
    #[serde(default)]
    pub format: String,
    #[serde(default)]
    pub locale: String,
    #[serde(default)]
    pub locator: String,
    #[serde(default)]
    pub tick_positions: Vec<f64>,
    #[serde(default)]
    pub tick_labels: Vec<String>,
    #[serde(default)]
    pub missing_dates: Vec<String>,
    #[serde(default)]
    pub missing_count: u32,
    #[serde(default)]
    pub gap_ranges: Vec<String>,
    #[serde(default)]
    pub epoch_range: [f64; 2],
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub range_min: f64,
    #[serde(default)]
    pub range_max: f64,
    #[serde(default)]
    pub range_min_text: String,
    #[serde(default)]
    pub range_max_text: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct InsetSnapshot {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub source_graph: String,
    #[serde(default)]
    pub source_panel: u32,
    #[serde(default)]
    pub x_mm: f64,
    #[serde(default)]
    pub y_mm: f64,
    #[serde(default = "default_inset_w")]
    pub w_mm: f64,
    #[serde(default = "default_inset_h")]
    pub h_mm: f64,
    #[serde(default)]
    pub x_range: [f64; 2],
    #[serde(default)]
    pub y_range: [f64; 2],
    #[serde(default)]
    pub linked_panel: Option<u32>,
    #[serde(default = "default_true")]
    pub share_x: bool,
    #[serde(default)]
    pub share_y: bool,
    #[serde(default = "default_true")]
    pub clip: bool,
    #[serde(default = "default_true")]
    pub show_axes: bool,
    #[serde(default)]
    pub show_legend: bool,
    #[serde(default)]
    pub plots: Vec<Plot>,
}

fn default_inset_w() -> f64 {
    40.0
}
fn default_inset_h() -> f64 {
    30.0
}

impl Default for InsetSnapshot {
    fn default() -> Self {
        Self {
            id: String::new(),
            name: String::new(),
            title: String::new(),
            source_graph: String::new(),
            source_panel: 0,
            x_mm: 0.0,
            y_mm: 0.0,
            w_mm: default_inset_w(),
            h_mm: default_inset_h(),
            x_range: [0.0, 1.0],
            y_range: [0.0, 1.0],
            linked_panel: None,
            share_x: true,
            share_y: false,
            clip: true,
            show_axes: true,
            show_legend: false,
            plots: Vec::new(),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Composition {
    #[serde(default)]
    pub template: String,
    #[serde(default)]
    pub width_mm: f64,
    #[serde(default)]
    pub height_mm: f64,
    #[serde(default)]
    pub dpi: u32,
    #[serde(default = "default_snap_mm")]
    pub snap_mm: f64,
    #[serde(default)]
    pub show_guides: bool,
    #[serde(default = "default_true")]
    pub clip_inset: bool,
    #[serde(default)]
    pub panel_count: u32,
    #[serde(default)]
    pub inset_count: u32,
}

fn default_snap_mm() -> f64 {
    1.0
}

impl Default for Composition {
    fn default() -> Self {
        Self {
            template: String::new(),
            width_mm: 0.0,
            height_mm: 0.0,
            dpi: 0,
            snap_mm: 1.0,
            show_guides: false,
            clip_inset: true,
            panel_count: 0,
            inset_count: 0,
        }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Figure {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default = "default_true")]
    pub show_title: bool,
    #[serde(default = "default_true")]
    pub show_subtitle: bool,
    #[serde(default)]
    pub graph_type: String,
    #[serde(default)]
    pub layout_rows: u32,
    #[serde(default)]
    pub layout_cols: u32,
    #[serde(default = "default_panel_gap")]
    pub panel_gap_x: f64,
    #[serde(default = "default_panel_gap")]
    pub panel_gap_y: f64,
    #[serde(default)]
    pub y_delta: f64,
    #[serde(default = "default_stack_offset")]
    pub stack_offset: f64,
    #[serde(default = "default_y_mode")]
    pub y_mode: String,
    #[serde(default, rename = "y_modes", alias = "layer_y_modes")]
    pub layer_y_modes: Vec<String>,
    #[serde(default)]
    pub panels: Vec<FigurePanel>,
    #[serde(default)]
    pub journal: String,
    #[serde(default)]
    pub plot_theme: String,
    #[serde(default)]
    pub view3d: View3D,
    #[serde(default)]
    pub paper_label: String,
    #[serde(default)]
    pub width_mm: f64,
    #[serde(default)]
    pub height_mm: f64,
    #[serde(default)]
    pub dpi: u32,
    #[serde(default)]
    pub x_label: String,
    #[serde(default)]
    pub y_label: String,
    #[serde(default)]
    pub y2_label: String,
    #[serde(default)]
    pub x_scale: String,
    #[serde(default)]
    pub y_scale: String,
    #[serde(default)]
    pub x_range: [f64; 2],
    #[serde(default)]
    pub y_range: [f64; 2],
    #[serde(default)]
    pub show_legend: bool,
    #[serde(default = "default_true")]
    pub legend_border: bool,
    #[serde(default = "default_legend_x")]
    pub legend_x: f64,
    #[serde(default = "default_legend_y")]
    pub legend_y: f64,
    #[serde(default = "default_legend_opacity")]
    pub legend_bg_opacity: f64,
    #[serde(default = "default_true")]
    pub show_grid: bool,
    #[serde(default)]
    pub tick_font: String,
    #[serde(default)]
    pub tick_size: f32,
    #[serde(default)]
    pub label_font: String,
    #[serde(default)]
    pub label_size: f32,
    #[serde(default)]
    pub title_font: String,
    #[serde(default)]
    pub title_size: f32,
    #[serde(default)]
    pub subtitle_font: String,
    #[serde(default)]
    pub subtitle_size: f32,
    #[serde(default)]
    pub x_tick_count: u32,
    #[serde(default)]
    pub y_tick_count: u32,
    #[serde(default = "default_minor_tick_count")]
    pub x_minor_tick_count: u32,
    #[serde(default = "default_minor_tick_count")]
    pub y_minor_tick_count: u32,
    #[serde(default)]
    pub show_minor_ticks: bool,
    #[serde(default = "default_true")]
    pub show_x_axis: bool,
    #[serde(default)]
    pub show_y_axis: bool,
    #[serde(default = "default_tick_direction")]
    pub tick_direction: String,
    #[serde(default = "default_axis_style")]
    pub axis_style: String,
    #[serde(default)]
    pub axis_color: String,
    #[serde(default = "default_axis_width")]
    pub axis_width: f64,
    #[serde(default)]
    pub annotation: Annotation,
    #[serde(default)]
    pub annotations: Vec<Annotation>,
    #[serde(default)]
    pub drawings: Vec<Drawing>,
    #[serde(default)]
    pub layer_name: String,
    #[serde(default = "default_layer_count")]
    pub layer_count: u32,
    #[serde(default)]
    pub plots: Vec<Plot>,
    #[serde(default)]
    pub reflines: Vec<RefLine>,
    #[serde(default)]
    pub hover: Hover,
    #[serde(default)]
    pub legend: Vec<LegendEntry>,
    #[serde(default)]
    pub selection: Selection,
    #[serde(default)]
    pub date_axis: DateAxis,
    #[serde(default)]
    pub insets: Vec<InsetSnapshot>,
    #[serde(default)]
    pub composition: Composition,
    #[serde(default)]
    pub show_panel_labels: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FigurePanel {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub x_label: String,
    #[serde(default)]
    pub y_label: String,
    #[serde(default)]
    pub y2_label: String,
    #[serde(default)]
    pub x_scale: String,
    #[serde(default)]
    pub y_scale: String,
    #[serde(default)]
    pub y2_scale: String,
    #[serde(default)]
    pub x_range: [f64; 2],
    #[serde(default)]
    pub y_range: [f64; 2],
    #[serde(default)]
    pub y2_range: [f64; 2],
    #[serde(default)]
    pub has_y2: bool,
    #[serde(default = "default_true")]
    pub show_y_axis: bool,
    #[serde(default = "default_true")]
    pub show_x_axis: bool,
    #[serde(default = "default_true")]
    pub show_legend: bool,
    #[serde(default)]
    pub tick_direction: String,
    #[serde(default = "default_axis_style")]
    pub axis_style: String,
    #[serde(default)]
    pub axis_color: String,
    #[serde(default = "default_axis_width")]
    pub axis_width: f64,
    #[serde(default)]
    pub show_minor_ticks: bool,
    #[serde(default)]
    pub reflines: Vec<RefLine>,
    #[serde(default = "default_y_mode")]
    pub y_mode: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default)]
    pub grid_row: u32,
    #[serde(default)]
    pub grid_col: u32,
    #[serde(default = "default_span")]
    pub row_span: u32,
    #[serde(default = "default_span")]
    pub col_span: u32,
    #[serde(default)]
    pub x_tick_labels: Vec<String>,
    #[serde(default)]
    pub y_tick_labels: Vec<String>,
    #[serde(default)]
    pub x_tick_positions: Vec<f64>,
    #[serde(default)]
    pub y_tick_positions: Vec<f64>,
    #[serde(default = "default_legend_cols")]
    pub legend_cols: u32,
    #[serde(default = "default_legend_anchor")]
    pub legend_anchor: String,
    #[serde(default)]
    pub legend_x: Option<f64>,
    #[serde(default)]
    pub legend_y: Option<f64>,
    #[serde(default)]
    pub x_datetime: bool,
    #[serde(default)]
    pub x_timezone: String,
    #[serde(default)]
    pub x_date_format: String,
    #[serde(default)]
    pub x_tick_locator: String,
    #[serde(default)]
    pub panel_label: String,
    #[serde(default)]
    pub missing_date_policy: String,
}

fn default_span() -> u32 {
    1
}

fn default_legend_cols() -> u32 {
    1
}

fn default_legend_anchor() -> String {
    "auto".into()
}

impl Default for FigurePanel {
    fn default() -> Self {
        Self {
            name: String::new(),
            x_label: String::new(),
            y_label: String::new(),
            y2_label: String::new(),
            x_scale: "Linear".into(),
            y_scale: "Linear".into(),
            y2_scale: "Linear".into(),
            x_range: [0.0, 1.0],
            y_range: [0.0, 1.0],
            y2_range: [0.0, 1.0],
            has_y2: false,
            show_y_axis: true,
            show_x_axis: true,
            show_legend: true,
            tick_direction: "out".into(),
            axis_style: "l".into(),
            axis_color: String::new(),
            axis_width: default_axis_width(),
            show_minor_ticks: true,
            reflines: Vec::new(),
            y_mode: default_y_mode(),
            title: String::new(),
            subtitle: String::new(),
            grid_row: 0,
            grid_col: 0,
            row_span: 1,
            col_span: 1,
            x_tick_labels: Vec::new(),
            y_tick_labels: Vec::new(),
            x_tick_positions: Vec::new(),
            y_tick_positions: Vec::new(),
            legend_cols: 1,
            legend_anchor: "auto".into(),
            legend_x: None,
            legend_y: None,
            x_datetime: false,
            x_timezone: String::new(),
            x_date_format: String::new(),
            x_tick_locator: String::new(),
            panel_label: String::new(),
            missing_date_policy: String::new(),
        }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Annotation {
    #[serde(default)]
    pub text: String,
    #[serde(default)]
    pub x: f64,
    #[serde(default)]
    pub y: f64,
    #[serde(default)]
    pub size: f64,
    #[serde(default)]
    pub bold: bool,
    #[serde(default)]
    pub leader: bool,
    #[serde(default)]
    pub color: String,
    #[serde(default)]
    pub leader_x: f64,
    #[serde(default)]
    pub leader_y: f64,
    #[serde(default)]
    pub panel: u32,
    #[serde(default)]
    pub background: String,
    #[serde(default = "default_true")]
    pub wrap: bool,
    #[serde(default = "default_align")]
    pub align: String,
}

fn default_align() -> String {
    "left".into()
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Drawing {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub x1: f64,
    #[serde(default)]
    pub y1: f64,
    #[serde(default)]
    pub x2: f64,
    #[serde(default)]
    pub y2: f64,
    #[serde(default)]
    pub text: String,
    #[serde(default)]
    pub font_size: f64,
    #[serde(default)]
    pub color: String,
    #[serde(default)]
    pub fill: Option<String>,
    #[serde(default)]
    pub fill_opacity: f64,
    #[serde(default)]
    pub line_width: f64,
    #[serde(default = "default_true")]
    pub visible: bool,
    #[serde(default)]
    pub locked: bool,
    #[serde(default)]
    pub panel: u32,
    #[serde(default)]
    pub hatch: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct PlotGrid {
    #[serde(default)]
    pub x: Vec<f64>,
    #[serde(default)]
    pub y: Vec<f64>,
    /// Row-major grid values, `y.len() * x.len()` entries.
    #[serde(default)]
    pub z: Vec<Option<f64>>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GroupedPlot {
    #[serde(default)]
    pub categories: Vec<String>,
    #[serde(default)]
    pub series: Vec<GroupedSeries>,
    #[serde(default)]
    pub brackets: Vec<SignificanceBracket>,
    #[serde(default)]
    pub missing_omitted: u32,
    #[serde(default)]
    pub test: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GroupedSeries {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub color: String,
    #[serde(default)]
    pub groups: Vec<GroupedGroup>,
    #[serde(default)]
    pub brackets: Vec<SignificanceBracket>,
    #[serde(default)]
    pub missing_omitted: u32,
    #[serde(default)]
    pub test: String,
}

fn null_as_zero<'de, D>(deserializer: D) -> Result<f64, D::Error>
where
    D: serde::Deserializer<'de>,
{
    Ok(Option::<f64>::deserialize(deserializer)?.unwrap_or(0.0))
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GroupedGroup {
    #[serde(default)]
    pub category: String,
    #[serde(default)]
    pub n: u32,
    #[serde(default, deserialize_with = "null_as_zero")]
    pub mean: f64,
    #[serde(default, deserialize_with = "null_as_zero")]
    pub median: f64,
    #[serde(default, deserialize_with = "null_as_zero")]
    pub q1: f64,
    #[serde(default, deserialize_with = "null_as_zero")]
    pub q3: f64,
    #[serde(default, deserialize_with = "null_as_zero")]
    pub whisker_low: f64,
    #[serde(default, deserialize_with = "null_as_zero")]
    pub whisker_high: f64,
    #[serde(default)]
    pub outliers: Vec<f64>,
    #[serde(default)]
    pub points: Vec<[f64; 2]>,
    #[serde(default)]
    pub color: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct SignificanceBracket {
    #[serde(default)]
    pub a: u32,
    #[serde(default)]
    pub b: u32,
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub y: f64,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct FitMeta {
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub r2: f64,
    #[serde(default)]
    pub rmse: f64,
    #[serde(default)]
    pub ci: f64,
    #[serde(default)]
    pub n: u32,
    #[serde(default)]
    pub fit_grid: PlotGrid,
    #[serde(default)]
    pub ci_grid: PlotGrid,
    #[serde(default)]
    pub residual_colors: Vec<f64>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Plot {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub style: String,
    #[serde(default)]
    pub style_kind: String,
    #[serde(default)]
    pub legend: String,
    #[serde(default)]
    pub color: String,
    #[serde(default)]
    pub symbol: String,
    #[serde(default)]
    pub y_axis: String,
    #[serde(default)]
    pub cmap: String,
    #[serde(default)]
    pub z_label: String,
    #[serde(default)]
    pub z: Vec<f64>,
    #[serde(default)]
    pub yerr: Vec<f64>,
    #[serde(default)]
    pub xerr: Vec<f64>,
    #[serde(default)]
    pub grid: Option<PlotGrid>,
    #[serde(default)]
    pub points: Vec<[f64; 2]>,
    #[serde(default)]
    pub brushed_points: Vec<[f64; 2]>,
    #[serde(default)]
    pub hidden: bool,
    #[serde(default)]
    pub fill: bool,
    #[serde(default = "default_plot_fill_opacity")]
    pub fill_opacity: f64,
    #[serde(default)]
    pub panel: u32,
    #[serde(default = "default_plot_line_width")]
    pub line_width: f64,
    #[serde(default = "default_plot_symbol_size")]
    pub symbol_size: f64,
    #[serde(default = "default_plot_line_style")]
    pub line_style: String,
    #[serde(default)]
    pub bar_width: Option<f64>,
    #[serde(default)]
    pub bar_offset: f64,
    #[serde(default)]
    pub edge_color: String,
    #[serde(default)]
    pub edge_width: f64,
    #[serde(default)]
    pub hatch: String,
    #[serde(default)]
    pub group: String,
    #[serde(default = "default_plot_points")]
    pub show_points: bool,
    #[serde(default = "default_plot_n")]
    pub show_n: bool,
    #[serde(default)]
    pub show_outliers: bool,
    #[serde(default = "default_whisker")]
    pub whisker: f64,
    #[serde(default = "default_missing_groups")]
    pub missing_groups: String,
    #[serde(default = "default_stats_test")]
    pub stats_test: String,
    #[serde(default = "default_true")]
    pub significance: bool,
    #[serde(default)]
    pub show_stats_table: bool,
    #[serde(default = "default_box_opacity")]
    pub box_opacity: f64,
    #[serde(default = "default_palette")]
    pub palette: String,
    #[serde(default = "default_interpolation")]
    pub interpolation: String,
    #[serde(default = "default_origin")]
    pub origin: String,
    #[serde(default = "default_true")]
    pub equal_aspect: bool,
    #[serde(default = "default_true")]
    pub show_colorbar: bool,
    #[serde(default = "default_true")]
    pub mask_hatch: bool,
    #[serde(default)]
    pub fit_surface: bool,
    #[serde(default)]
    pub fit_model: String,
    #[serde(default)]
    pub show_ci: bool,
    #[serde(default)]
    pub residual_colors: bool,
    #[serde(default = "default_surface_opacity")]
    pub surface_opacity: f64,
    #[serde(default)]
    pub grouped: Option<GroupedPlot>,
    #[serde(default)]
    pub masked_count: u32,
    #[serde(default)]
    pub x_label: String,
    #[serde(default)]
    pub y_label: String,
    #[serde(default)]
    pub metadata_rows: Vec<String>,
    #[serde(default)]
    pub fit_meta: Option<FitMeta>,
}

impl Default for Plot {
    fn default() -> Self {
        Self {
            name: String::new(),
            style: String::new(),
            style_kind: String::new(),
            legend: String::new(),
            color: String::new(),
            symbol: String::new(),
            y_axis: "left".into(),
            cmap: "viridis".into(),
            z_label: "Value".into(),
            z: Vec::new(),
            yerr: Vec::new(),
            xerr: Vec::new(),
            grid: None,
            points: Vec::new(),
            brushed_points: Vec::new(),
            hidden: false,
            fill: false,
            fill_opacity: default_plot_fill_opacity(),
            panel: 0,
            line_width: default_plot_line_width(),
            symbol_size: default_plot_symbol_size(),
            line_style: default_plot_line_style(),
            bar_width: None,
            bar_offset: 0.0,
            edge_color: String::new(),
            edge_width: 0.0,
            hatch: String::new(),
            group: String::new(),
            show_points: true,
            show_n: true,
            show_outliers: false,
            whisker: 1.5,
            missing_groups: "omit_report".into(),
            stats_test: "welch_holm".into(),
            significance: true,
            show_stats_table: false,
            box_opacity: 0.22,
            palette: "colorblind-8".into(),
            interpolation: "none".into(),
            origin: "lower".into(),
            equal_aspect: true,
            show_colorbar: true,
            mask_hatch: true,
            fit_surface: false,
            fit_model: String::new(),
            show_ci: false,
            residual_colors: false,
            surface_opacity: 0.85,
            grouped: None,
            masked_count: 0,
            x_label: String::new(),
            y_label: String::new(),
            metadata_rows: Vec::new(),
            fit_meta: None,
        }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RefLine {
    #[serde(default)]
    pub axis: String,
    #[serde(default)]
    pub value: f64,
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub color: String,
    #[serde(default = "default_ref_width")]
    pub width: f64,
    #[serde(default = "default_ref_style")]
    pub line_style: String,
}

fn default_ref_width() -> f64 {
    1.5
}

fn default_ref_style() -> String {
    "dash".into()
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Hover {
    #[serde(default)]
    pub active: bool,
    #[serde(default)]
    pub x: f64,
    #[serde(default)]
    pub y: f64,
    #[serde(default)]
    pub delta: f64,
    #[serde(default)]
    pub series: String,
    #[serde(default)]
    pub x_text: String,
    #[serde(default)]
    pub y_text: String,
    #[serde(default)]
    pub delta_text: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct LegendEntry {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub color: String,
    #[serde(default)]
    pub symbol: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Worksheet {
    #[serde(default)]
    pub book: String,
    #[serde(default)]
    pub sheet: String,
    #[serde(default)]
    pub sheet_names: Vec<String>,
    #[serde(default)]
    pub columns: Vec<Column>,
    #[serde(default)]
    pub rows: Vec<Row>,
    #[serde(default)]
    pub total_rows: u32,
    #[serde(default)]
    pub active_cell: String,
    #[serde(default)]
    pub formula_text: String,
    #[serde(default)]
    pub formula_value: String,
    #[serde(default)]
    pub meta_title: String,
    #[serde(default)]
    pub meta_detail: String,
    #[serde(default)]
    pub range_hint: String,
    #[serde(default)]
    pub linked: bool,
    #[serde(default)]
    pub brushed_rows: Vec<u32>,
    #[serde(default)]
    pub numeric_count: u32,
    #[serde(default)]
    pub formula_count: u32,
    #[serde(default)]
    pub column_props: ColumnProps,
    #[serde(default)]
    pub metrics: Vec<Metric>,
    #[serde(default)]
    pub selection: CellSelection,
    #[serde(default)]
    pub formula_state: String,
    #[serde(default)]
    pub formula_error: String,
    #[serde(default)]
    pub formula_cycle: Vec<String>,
    #[serde(default)]
    pub formula_ms: f64,
    #[serde(default)]
    pub dependencies: Vec<String>,
    #[serde(default)]
    pub dependents: Vec<String>,
    #[serde(default)]
    pub used_in: u32,
    #[serde(default)]
    pub missing_values: u32,
    #[serde(default = "default_true")]
    pub auto_recalculate: bool,
    #[serde(default = "default_missing_policy")]
    pub missing_policy: String,
    #[serde(default)]
    pub formula_status_line: String,
    #[serde(default)]
    pub matrix: Option<MatrixSummary>,
}

fn default_missing_policy() -> String {
    "propagate".into()
}

fn null_as_u32<'de, D>(deserializer: D) -> Result<u32, D::Error>
where
    D: serde::Deserializer<'de>,
{
    Ok(Option::<u32>::deserialize(deserializer)?.unwrap_or(0))
}

fn null_as_f64<'de, D>(deserializer: D) -> Result<f64, D::Error>
where
    D: serde::Deserializer<'de>,
{
    Ok(Option::<f64>::deserialize(deserializer)?.unwrap_or(0.0))
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct MatrixSummary {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub rows: u32,
    #[serde(default)]
    pub cols: u32,
    #[serde(default)]
    pub x_name: String,
    #[serde(default)]
    pub y_name: String,
    #[serde(default)]
    pub value_name: String,
    #[serde(default)]
    pub x_units: String,
    #[serde(default)]
    pub y_units: String,
    #[serde(default)]
    pub value_units: String,
    #[serde(default)]
    pub masked_count: u32,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub source_var: String,
    #[serde(default)]
    pub dims: Vec<String>,
    #[serde(default)]
    pub slice: std::collections::BTreeMap<String, i64>,
    #[serde(default)]
    pub metadata: std::collections::BTreeMap<String, String>,
    #[serde(default = "default_true")]
    pub true_coords: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Column {
    #[serde(default)]
    pub letter: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub role: String,
    #[serde(default)]
    pub units: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub has_formula: bool,
    #[serde(default)]
    pub width: f32,
    #[serde(default = "default_column_decimals")]
    pub decimals: String,
    #[serde(default)]
    pub comment: String,
    #[serde(default)]
    pub fill_start: String,
    #[serde(default)]
    pub fill_stop: String,
    #[serde(default)]
    pub fill_step: String,
    #[serde(default)]
    pub formula: String,
    #[serde(default)]
    pub formula_state: String,
    #[serde(default)]
    pub formula_error: String,
    #[serde(default)]
    pub formula_cycle: Vec<String>,
    #[serde(default)]
    pub dependencies: Vec<String>,
    #[serde(default)]
    pub dependents: Vec<String>,
    #[serde(default)]
    pub used_in: u32,
    #[serde(default)]
    pub missing_values: u32,
    #[serde(default = "default_true")]
    pub auto_recalculate: bool,
    #[serde(default = "default_missing_policy")]
    pub missing_policy: String,
    #[serde(default)]
    pub timezone: String,
    #[serde(default)]
    pub date_format: String,
    #[serde(default)]
    pub date_locale: String,
}

fn default_column_decimals() -> String {
    "4".into()
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Row {
    #[serde(default)]
    pub index: u32,
    #[serde(default)]
    pub cells: Vec<String>,
    #[serde(default)]
    pub note: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ColumnProps {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub role: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub units: String,
    #[serde(default)]
    pub decimals: String,
    #[serde(default)]
    pub comment: String,
    #[serde(default)]
    pub formula_display: String,
    #[serde(default)]
    pub fill_start: String,
    #[serde(default)]
    pub fill_stop: String,
    #[serde(default)]
    pub fill_step: String,
    #[serde(default)]
    pub fill_preview: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Metric {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub value: String,
    #[serde(default)]
    pub caption: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct CellSelection {
    #[serde(default)]
    pub row_start: u32,
    #[serde(default)]
    pub row_end: u32,
    #[serde(default)]
    pub col_start: u32,
    #[serde(default)]
    pub col_end: u32,
    #[serde(default)]
    pub active_row: u32,
    #[serde(default)]
    pub active_col: u32,
    #[serde(default)]
    pub column_selection: bool,
    #[serde(default)]
    pub selected_columns: Vec<u32>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Explorer {
    #[serde(default)]
    pub tree: Vec<TreeRow>,
    #[serde(default)]
    pub object: ObjectDetail,
    #[serde(default)]
    pub recent: Vec<Recent>,
    #[serde(default)]
    pub used_by: Vec<UsedBy>,
    #[serde(default)]
    pub selected_footer: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct TreeRow {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub depth: u32,
    #[serde(default)]
    pub selected: bool,
    #[serde(default)]
    pub expanded: bool,
    #[serde(default)]
    pub meta: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub accent: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ObjectDetail {
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub book: String,
    #[serde(default)]
    pub metrics: Vec<Metric>,
    #[serde(default)]
    pub columns: Vec<ObjectColumn>,
    #[serde(default)]
    pub properties: Vec<PropertyRow>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ObjectColumn {
    #[serde(default)]
    pub letter: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub role: String,
    #[serde(default)]
    pub units: String,
    #[serde(default)]
    pub values: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub is_formula: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct PropertyRow {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub value: String,
    #[serde(default)]
    pub mono: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct UsedBy {
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub tone: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Analysis {
    #[serde(default)]
    pub tool_count: u32,
    #[serde(default)]
    pub session_badge: String,
    #[serde(default)]
    pub recipe_badge: String,
    #[serde(default)]
    pub groups: Vec<ToolGroup>,
    #[serde(default)]
    pub selected_tool: SelectedTool,
    #[serde(default)]
    pub form: Vec<FormItem>,
    #[serde(default)]
    pub toggles: Vec<ToggleItem>,
    #[serde(default)]
    pub form_note: String,
    #[serde(default)]
    pub results: AnalysisResults,
    #[serde(default)]
    pub recipes: Vec<RecipeCard>,
    #[serde(default)]
    pub active_recipe: Option<ActiveRecipe>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeCard {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub summary: String,
    #[serde(default)]
    pub steps: Vec<RecipeStepInfo>,
    #[serde(default)]
    pub builtin: bool,
    #[serde(default)]
    pub saved: bool,
    #[serde(default)]
    pub valid: bool,
    #[serde(default)]
    pub active: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeStepInfo {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub tool: String,
    #[serde(default)]
    pub label: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeRange {
    #[serde(default, deserialize_with = "null_as_u32")]
    pub row_start: u32,
    #[serde(default, deserialize_with = "null_as_u32")]
    pub row_end: u32,
    #[serde(default, deserialize_with = "null_as_f64")]
    pub x_min: f64,
    #[serde(default, deserialize_with = "null_as_f64")]
    pub x_max: f64,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeValidationCheck {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub detail: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeValidation {
    #[serde(default)]
    pub valid: bool,
    #[serde(default)]
    pub checks: Vec<RecipeValidationCheck>,
    #[serde(default)]
    pub errors: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeOutput {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub detail: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeRunStep {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub tool: String,
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub params: std::collections::BTreeMap<String, serde_json::Value>,
    #[serde(default)]
    pub state: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub elapsed_ms: f64,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RecipeBatchItem {
    #[serde(default)]
    pub sheet: String,
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub progress: f64,
    #[serde(default)]
    pub detail: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ActiveRecipe {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub x: String,
    #[serde(default)]
    pub y: String,
    #[serde(default)]
    pub range: RecipeRange,
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub progress: f64,
    #[serde(default)]
    pub percent: u32,
    #[serde(default)]
    pub step_index: u32,
    #[serde(default)]
    pub step_count: u32,
    #[serde(default)]
    pub elapsed_ms: f64,
    #[serde(default)]
    pub steps: Vec<RecipeRunStep>,
    #[serde(default)]
    pub validation: RecipeValidation,
    #[serde(default)]
    pub outputs: Vec<RecipeOutput>,
    #[serde(default)]
    pub results: Option<AnalysisResults>,
    #[serde(default)]
    pub batch: Vec<RecipeBatchItem>,
    #[serde(default)]
    pub provenance_note: String,
    #[serde(default)]
    pub reproduce_command: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ToolGroup {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub tools: Vec<Tool>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Tool {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub active: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct SelectedTool {
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default)]
    pub badge: String,
    #[serde(default)]
    pub icon: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct FormItem {
    #[serde(default)]
    pub kind: String, // section | select | number
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub value: String,
    #[serde(default)]
    pub unit: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ToggleItem {
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub on: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct AnalysisResults {
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub badge: String,
    #[serde(default)]
    pub run_label: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default)]
    pub metrics: Vec<Metric>,
    #[serde(default)]
    pub preview_title: String,
    #[serde(default)]
    pub preview_series_label: String,
    #[serde(default)]
    pub preview_fit_label: String,
    #[serde(default)]
    pub preview_x_label: String,
    #[serde(default)]
    pub preview_x_max: f64,
    #[serde(default)]
    pub preview_y_min: f64,
    #[serde(default)]
    pub preview_y_max: f64,
    #[serde(default)]
    pub preview_curve: Vec<[f64; 2]>,
    #[serde(default)]
    pub preview_fit: Vec<[f64; 2]>,
    #[serde(default)]
    pub preview_peaks: Vec<[f64; 2]>,
    #[serde(default)]
    pub columns: Vec<String>,
    #[serde(default)]
    pub rows: Vec<AnalysisRow>,
    #[serde(default)]
    pub selected_row: usize,
    #[serde(default)]
    pub curve_selector: String,
    #[serde(default)]
    pub sheet_selector: String,
    #[serde(default)]
    pub provenance: String,
    #[serde(default)]
    pub summary: std::collections::BTreeMap<String, serde_json::Value>,
    #[serde(default)]
    pub tables: std::collections::BTreeMap<String, serde_json::Value>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct AnalysisRow {
    #[serde(default)]
    pub n: u32,
    #[serde(default)]
    pub values: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Console {
    #[serde(default)]
    pub scripts: Vec<ScriptCard>,
    #[serde(default)]
    pub history: Vec<HistoryEntry>,
    #[serde(default)]
    pub transcript: Vec<ConsoleBlock>,
    #[serde(default)]
    pub suggestions: Vec<Suggestion>,
    #[serde(default)]
    pub input: String,
    #[serde(default)]
    pub cursor_line: u32,
    #[serde(default)]
    pub cursor_col: u32,
    #[serde(default)]
    pub session: ConsoleSession,
    #[serde(default)]
    pub macro_note: String,
    #[serde(default)]
    pub last_run_ms: String,
    #[serde(default)]
    pub last_run_points: String,
    #[serde(default)]
    pub api_refs: Vec<ApiRef>,
    #[serde(default)]
    pub script_folder: String,
    #[serde(default)]
    pub script_files: u32,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ScriptCard {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub meta: String,
    #[serde(default)]
    pub kind: String, // macro | script
    #[serde(default)]
    pub active: bool,
    #[serde(default)]
    pub playable: bool,
    #[serde(default)]
    pub path: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct HistoryEntry {
    #[serde(default)]
    pub command: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ConsoleSession {
    #[serde(default)]
    pub interpreter: String,
    #[serde(default)]
    pub namespace: String,
    #[serde(default)]
    pub project: String,
    #[serde(default)]
    pub undo_step: String,
    #[serde(default)]
    pub last_run: String,
    #[serde(default)]
    pub variables: Vec<Variable>,
    #[serde(default)]
    pub recorder_state: String,
    #[serde(default)]
    pub connected: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Variable {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub value_type: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ApiRef {
    #[serde(default)]
    pub call: String,
    #[serde(default)]
    pub description: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Suggestion {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub kind: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ConsoleBlock {
    #[default]
    Blank,
    Command {
        #[serde(default)]
        lines: Vec<String>,
        #[serde(default)]
        cont: bool,
    },
    OutputCard {
        #[serde(default)]
        title: String,
        #[serde(default)]
        subtitle: String,
        #[serde(default)]
        rows: Vec<Vec<String>>,
        #[serde(default)]
        footer: String,
    },
    Success {
        #[serde(default)]
        text: String,
    },
    Error {
        #[serde(default)]
        text: String,
    },
    Comment {
        #[serde(default)]
        text: String,
    },
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Timeline {
    #[serde(default)]
    pub steps_badge: String,
    #[serde(default)]
    pub versions_badge: String,
    #[serde(default)]
    pub branch: String,
    #[serde(default)]
    pub steps: Vec<TimelineStep>,
    #[serde(default)]
    pub side_label: String,
    #[serde(default)]
    pub side_detail: String,
    #[serde(default)]
    pub side_steps: Vec<TimelineStep>,
    #[serde(default)]
    pub selected: StepDetails,
    #[serde(default)]
    pub versions: Vec<Version>,
    #[serde(default)]
    pub footer: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct TimelineStep {
    #[serde(default)]
    pub number: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default)]
    pub time: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub state: String, // past | current | future | side | branch
    #[serde(default)]
    pub tag: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct StepDetails {
    #[serde(default)]
    pub number: u32,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub time: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub badges: Vec<String>,
    #[serde(default)]
    pub rows: Vec<PropertyRow>,
    #[serde(default)]
    pub affects: Vec<UsedBy>,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub undo_snippet: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Version {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub when: String,
    #[serde(default)]
    pub step: u32,
    #[serde(default)]
    pub current: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ExportDialog {
    #[serde(default)]
    pub formats: Vec<ExportFormat>,
    #[serde(default)]
    pub width_mm: String,
    #[serde(default)]
    pub height_mm: String,
    #[serde(default)]
    pub resolution: String,
    #[serde(default)]
    pub preserve_zoom: bool,
    #[serde(default)]
    pub transparent: bool,
    #[serde(default)]
    pub white_print: bool,
    #[serde(default)]
    pub include_grid: bool,
    #[serde(default)]
    pub match_aspect: bool,
    #[serde(default)]
    pub save_to: String,
    #[serde(default)]
    pub summary: String,
    #[serde(default)]
    pub dimensions: String,
    #[serde(default)]
    pub active_format: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ExportFormat {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub active: bool,
}

#[cfg(test)]
mod v020_dto_tests {
    use super::*;

    #[test]
    fn v020_snapshot_fields_deserialize_with_exact_snake_case_keys() {
        let value = serde_json::json!({
            "figure": {
                "selection": {
                    "active": true, "source": "Book1/Sheet1", "graph": "Main", "panel": 0,
                    "x_column": "X", "y_column": "Signal", "row_ids": [42, 43], "row_start": 42,
                    "row_end": 43, "x_label": "X", "y_label": "Signal", "x_min": 1.0,
                    "x_max": 2.0, "y_min": -1.0, "y_max": 1.0, "count": 2, "total": 240,
                    "x_text": "1.0 – 2.0", "y_text": "-1 – 1",
                    "linked_views": [{"name": "Sheet1", "detail": "highlighted rows"}],
                    "actions": ["fit", "slope", "stats"]
                },
                "date_axis": {
                    "active": true, "timezone": "Asia/Kolkata", "timezone_label": "UTC+05:30",
                    "format": "%b %d", "locale": "en-GB", "locator": "days",
                    "tick_positions": [0.0, 1.0], "tick_labels": ["Jan 15", "Jan 16"],
                    "missing_dates": ["2026-01-17"], "missing_count": 1,
                    "gap_ranges": ["Jan 17"], "epoch_range": [1.0, 2.0], "note": "skipped"
                },
                "insets": [{
                    "id": "inset-1", "name": "Inset", "title": "Zoom", "source_graph": "Main",
                    "source_panel": 0, "x_mm": 100.0, "y_mm": 10.0, "w_mm": 50.0, "h_mm": 40.0,
                    "x_range": [0.0, 5.0], "y_range": [0.0, 1.0], "linked_panel": 0,
                    "share_x": true, "share_y": false, "clip": true, "show_axes": true,
                    "show_legend": false,
                    "plots": [{"name": "Zoomed", "style_kind": "line", "points": [[0.0, 0.0]]}]
                }],
                "composition": {
                    "template": "l-inset", "width_mm": 180.0, "height_mm": 120.0, "dpi": 300,
                    "snap_mm": 1.0, "show_guides": true, "clip_inset": true,
                    "panel_count": 2, "inset_count": 1
                },
                "show_panel_labels": true,
                "panels": [{
                    "x_datetime": true, "x_timezone": "Asia/Kolkata", "x_date_format": "%b %d",
                    "x_tick_locator": "days", "panel_label": "A", "missing_date_policy": "skip_report"
                }],
                "plots": [{
                    "name": "Box", "style_kind": "box", "group": "Arm", "show_points": true,
                    "show_n": true, "show_outliers": true, "whisker": 1.5,
                    "missing_groups": "omit_report", "stats_test": "welch_holm",
                    "significance": true, "show_stats_table": true, "box_opacity": 0.22,
                    "palette": "colorblind-8", "interpolation": "none", "origin": "lower",
                    "equal_aspect": true, "show_colorbar": true, "mask_hatch": true,
                    "fit_surface": true, "fit_model": "Gaussian + plane", "show_ci": true,
                    "residual_colors": true, "surface_opacity": 0.85,
                    "masked_count": 14, "x_label": "Lon", "y_label": "Lat", "z_label": "Rain (mm)",
                    "metadata_rows": ["48×60 grid"],
                    "grouped": {
                        "categories": ["Control", "Treated"],
                        "series": [{
                            "name": "Signal", "color": "#0C8C93",
                            "groups": [{
                                "category": "Control", "n": 4, "mean": 3.0, "median": 3.0,
                                "q1": 2.0, "q3": 4.0, "whisker_low": 1.0, "whisker_high": 5.0,
                                "outliers": [7.5], "points": [[0.0, 3.0]], "color": "#0C8C93"
                            }]
                        }],
                        "brackets": [{"a": 0, "b": 1, "label": "p = 0.002", "y": 8.5}],
                        "missing_omitted": 1, "test": "Welch t-test · Holm"
                    },
                    "fit_meta": {
                        "model": "Gaussian + plane", "r2": 0.996, "rmse": 0.01, "ci": 0.95,
                        "n": 16,
                        "fit_grid": {"x": [0.0, 1.0], "y": [0.0, 1.0], "z": [0.0, 0.5, 0.5, 1.0]},
                        "ci_grid": {"x": [0.0, 1.0], "y": [0.0, 1.0], "z": [0.1, 0.1, 0.1, 0.1]},
                        "residual_colors": [0.1, -0.2, 0.05, -0.1]
                    }
                }]
            },
            "worksheet": {
                "formula_state": "cycle", "formula_error": "Cycle detected",
                "formula_cycle": ["B", "E", "B"], "formula_ms": 0.4,
                "dependencies": ["A"], "dependents": ["E"], "used_in": 3,
                "missing_values": 1, "auto_recalculate": true, "missing_policy": "propagate",
                "formula_status_line": "Valid · 0.4 ms",
                "matrix": {
                    "name": "rainfall_grid", "rows": 48, "cols": 60, "x_name": "lon",
                    "y_name": "lat", "value_name": "rain", "x_units": "°E", "y_units": "°N",
                    "value_units": "mm", "masked_count": 14, "source": "rain.nc",
                    "source_var": "rain", "dims": ["time", "lat", "lon"],
                    "slice": {"time": 0}, "metadata": {"long_name": "Rainfall"},
                    "true_coords": true
                },
                "columns": [{
                    "letter": "B", "name": "Residual", "kind": "Float64",
                    "formula_state": "valid", "formula_error": "", "formula_cycle": [],
                    "dependencies": ["A"], "dependents": ["E"], "used_in": 2,
                    "missing_values": 1, "auto_recalculate": true,
                    "missing_policy": "propagate", "timezone": "Asia/Kolkata",
                    "date_format": "%Y-%m-%d", "date_locale": "en-GB"
                }]
            },
            "analysis": {
                "recipes": [{
                    "name": "Damped fit", "summary": "Generate + fit", "builtin": true,
                    "saved": true, "valid": true, "active": true,
                    "steps": [{"id": "s1", "tool": "peaks", "label": "Find peaks"}]
                }],
                "active_recipe": {
                    "name": "Damped fit", "source": "Book1/Sheet1", "x": "X", "y": "Signal",
                    "range": {"row_start": 1, "row_end": 240, "x_min": 0.0, "x_max": 10.0},
                    "status": "running", "progress": 0.5, "percent": 50,
                    "step_index": 2, "step_count": 4, "elapsed_ms": 12.0,
                    "steps": [{
                        "id": "s1", "tool": "peaks", "label": "Find peaks",
                        "params": {"prominence": 0.08}, "state": "done", "message": "ok",
                        "elapsed_ms": 4.0
                    }],
                    "validation": {
                        "valid": true,
                        "checks": [{"label": "Columns", "ok": true, "detail": "found"}],
                        "errors": []
                    },
                    "outputs": [{"label": "Peaks", "detail": "4 rows"}],
                    "results": {"title": "Peaks", "badge": "OK"},
                    "batch": [{"sheet": "Sheet1", "status": "queued", "progress": 0.0, "detail": ""}],
                    "provenance_note": "recipe v2", "reproduce_command": "graphmatrix pipeline run fixed.json"
                }
            }
        });
        let snap: AppSnapshot = serde_json::from_value(value).expect("v0.2.0 snapshot parses");
        assert!(snap.figure.selection.active);
        assert_eq!(snap.figure.selection.row_ids, vec![42, 43]);
        assert_eq!(snap.figure.date_axis.timezone_label, "UTC+05:30");
        assert_eq!(snap.figure.insets.len(), 1);
        assert_eq!(snap.figure.insets[0].w_mm, 50.0);
        assert_eq!(snap.figure.composition.template, "l-inset");
        assert!(snap.figure.show_panel_labels);
        assert!(snap.figure.panels[0].x_datetime);
        assert_eq!(snap.figure.panels[0].panel_label, "A");
        let plot = &snap.figure.plots[0];
        assert_eq!(plot.style_kind, "box");
        assert_eq!(plot.group, "Arm");
        assert!(plot.show_outliers && plot.show_stats_table);
        assert_eq!(
            plot.grouped.as_ref().unwrap().brackets[0].label,
            "p = 0.002"
        );
        assert_eq!(plot.fit_meta.as_ref().unwrap().fit_grid.z.len(), 4);
        assert_eq!(snap.worksheet.formula_cycle, vec!["B", "E", "B"]);
        assert_eq!(snap.worksheet.matrix.as_ref().unwrap().masked_count, 14);
        assert_eq!(snap.worksheet.columns[0].date_locale, "en-GB");
        assert_eq!(snap.analysis.recipes[0].name, "Damped fit");
        let recipe = snap.analysis.active_recipe.as_ref().unwrap();
        assert_eq!(recipe.status, "running");
        assert_eq!(
            recipe.steps[0].params.get("prominence").unwrap(),
            &serde_json::json!(0.08)
        );
    }

    #[test]
    fn v020_defaults_fill_when_optional_fields_are_absent() {
        let snap: AppSnapshot =
            serde_json::from_value(serde_json::json!({"worksheet": {"columns": [{}]}}))
                .expect("empty snapshot");
        assert!(!snap.figure.selection.active);
        assert!(snap.figure.insets.is_empty());
        assert_eq!(snap.figure.composition.snap_mm, 1.0);
        assert!(snap.worksheet.auto_recalculate);
        assert!(snap.worksheet.columns[0].auto_recalculate);
        assert_eq!(snap.worksheet.columns[0].missing_policy, "propagate");
        assert_eq!(snap.worksheet.missing_policy, "propagate");
        assert!(snap.analysis.recipes.is_empty());
        assert!(snap.analysis.active_recipe.is_none());
        let plot: Plot = serde_json::from_value(serde_json::json!({})).unwrap();
        assert!(plot.show_points && plot.show_n && plot.equal_aspect && plot.show_colorbar);
        assert_eq!(plot.box_opacity, 0.22);
        assert_eq!(plot.whisker, 1.5);
        assert_eq!(plot.origin, "lower");
    }
}
