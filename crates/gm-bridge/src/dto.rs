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

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PlotGrid {
    #[serde(default)]
    pub x: Vec<f64>,
    #[serde(default)]
    pub y: Vec<f64>,
    /// Row-major grid values, `y.len() * x.len()` entries.
    #[serde(default)]
    pub z: Vec<Option<f64>>,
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
