#![recursion_limit = "512"]
//! GraphMatrix native shell: window chrome, workspaces, interactions and
//! dialogs for the Precision Instrument design system.

mod actions;
mod actions_handlers;
mod actions_ui;
mod chrome;
mod explorer_ws;
mod export;
mod figure_ws;
mod overlays;
mod update;
mod v020;

use std::collections::HashMap;

use gpui::{
    App, Context, FocusHandle, InteractiveElement, IntoElement, KeyDownEvent, KeyUpEvent,
    MouseDownEvent, MouseMoveEvent, MouseUpEvent, ParentElement, Render, ScrollDelta,
    ScrollWheelEvent, Styled, Window, WindowBounds, WindowOptions, div, prelude::*, size,
};

use gm_bridge::{AppSnapshot, BridgeClient, Figure, Worksheet, demo_snapshot};
use gm_ui::{FONT_SANS, Theme, tokens::NAV};
use serde::{Deserialize, Serialize};

pub use export::export_figure_headless_json;

const ZEN_PAD_TOP: f32 = 40.0;
const ZEN_PAD_SIDE: f32 = 12.0;
const ZEN_PAD_BOTTOM: f32 = 12.0;

fn zen_available(canvas_width: f32, canvas_height: f32) -> (f32, f32) {
    (
        (canvas_width - 2.0 * ZEN_PAD_SIDE).max(100.0),
        (canvas_height - ZEN_PAD_TOP - ZEN_PAD_BOTTOM).max(100.0),
    )
}

fn fit_page_scale(
    canvas_width: f32,
    canvas_height: f32,
    paper_w: f32,
    paper_h: f32,
    zen: bool,
) -> f32 {
    let paper_w = paper_w.max(1.0);
    let paper_h = paper_h.max(1.0);
    if zen {
        let (avail_w, avail_h) = zen_available(canvas_width, canvas_height);
        (avail_w / paper_w).min(avail_h / paper_h).max(0.05)
    } else {
        let fit_w = canvas_width * 0.70 / paper_w;
        let fit_h = canvas_height * 0.80 / paper_h;
        fit_w.min(fit_h).max(0.05)
    }
}

/// Page frame for a given viewport, paper size, effective page scale and pan.
fn page_frame(
    canvas_width: f32,
    canvas_height: f32,
    paper_w: f32,
    paper_h: f32,
    page_scale: f32,
    pan: (f32, f32),
    zen: bool,
) -> (f32, f32, f32, f32) {
    let page_w = paper_w * page_scale;
    let page_h = paper_h * page_scale;
    if zen {
        let (avail_w, avail_h) = zen_available(canvas_width, canvas_height);
        (
            page_w,
            page_h,
            ZEN_PAD_SIDE + (avail_w - page_w) * 0.5 + pan.0,
            ZEN_PAD_TOP + (avail_h - page_h) * 0.5 + pan.1,
        )
    } else {
        (
            page_w,
            page_h,
            (canvas_width - page_w) * 0.5 + pan.0,
            (canvas_height - page_h) * 0.5 + pan.1,
        )
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Workspace {
    Figure,
    Worksheet,
    Explorer,
    Analysis,
    Console,
    Timeline,
}

impl Workspace {
    pub fn number(self) -> u8 {
        match self {
            Workspace::Figure => 1,
            Workspace::Worksheet => 2,
            Workspace::Explorer => 3,
            Workspace::Analysis => 4,
            Workspace::Console => 5,
            Workspace::Timeline => 6,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Workspace::Figure => "Figure",
            Workspace::Worksheet => "Worksheet",
            Workspace::Explorer => "Explorer",
            Workspace::Analysis => "Analysis",
            Workspace::Console => "Console",
            Workspace::Timeline => "Timeline",
        }
    }

    pub fn icon(self) -> &'static str {
        match self {
            Workspace::Figure => "chart-spline",
            Workspace::Worksheet => "table-2",
            Workspace::Explorer => "folder-tree",
            Workspace::Analysis => "flask-conical",
            Workspace::Console => "square-terminal",
            Workspace::Timeline => "git-branch",
        }
    }

    pub const ALL: [Workspace; 6] = [
        Workspace::Figure,
        Workspace::Worksheet,
        Workspace::Explorer,
        Workspace::Analysis,
        Workspace::Console,
        Workspace::Timeline,
    ];
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Tool {
    Select,
    Pan,
    Text,
    Range,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum MenuId {
    File,
    Edit,
    Data,
    Graph,
    Analyze,
    Export,
    View,
    Tools,
    Help,
}

impl MenuId {
    pub fn label(self) -> &'static str {
        match self {
            MenuId::File => "File",
            MenuId::Edit => "Edit",
            MenuId::Data => "Data",
            MenuId::Graph => "Graph",
            MenuId::Analyze => "Analyze",
            MenuId::Export => "Export",
            MenuId::View => "View",
            MenuId::Tools => "Tools",
            MenuId::Help => "Help",
        }
    }

    pub fn index(self) -> usize {
        match self {
            MenuId::File => 0,
            MenuId::Edit => 1,
            MenuId::Data => 2,
            MenuId::Graph => 3,
            MenuId::Analyze => 4,
            MenuId::Export => 5,
            MenuId::View => 6,
            MenuId::Tools => 7,
            MenuId::Help => 8,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Act {
    ToggleMenu(MenuId),
    CloseMenu,
    CloseExport,
    OpenExport,
    Workspace(Workspace),
    Tool(Tool),
    ToggleInspector,
    ToggleReadout,
    TogglePlotGrid,
    ToggleBackgroundGrid,
    ToggleZen,
    ToggleTheme,
    SetTheme(bool),
    SelectTab(usize),
    CloseTab(usize),
    NewGraph,
    GraphType(usize),
    PlotStyle(usize),
    ToggleLegend,
    ToggleLegendBorder,
    ToggleMinorTicks,
    ToggleYAxis,
    ToggleBold,
    ToggleLeader,
    ToggleXScale,
    ToggleYScale,
    ToggleExportFlag(u8),
    SetExportFormat(usize),
    SelectWorksheetCell(u32, u32),
    OpenGraph(usize),
    OpenSheet(usize),
    ZoomIn,
    ZoomOut,
    ZoomFit,
    ClearConsole,
    Noop,
    ConfirmExport,
    Status(&'static str),
    // Project / file / edit
    SaveProject,
    SaveProjectAs,
    NewProject,
    OpenProject,
    ShowPreferences,
    ShowShortcuts,
    ShowDocs,
    ShowAbout,
    CheckForUpdates,
    ShowCommandPalette,
    ShowExportAll,
    Undo,
    Redo,
    Cut,
    Copy,
    Paste,
    DeleteSelection,
    // Data
    AddWorkbook,
    AddSheet,
    ImportData,
    ExportCsv,
    AddSampleData,
    // Analysis
    AnalysisTool(&'static str),
    // Window controls
    MinimizeWindow,
    MaximizeWindow,
    CloseWindow,
    // Sidebar / menus
    OpenRecent(usize),
    ToggleProjectSwitcher,
    ToggleLiveFeed,
    AddLayer,
    AddPlot,
    AddAnnotation,
    AddHLine,
    AddVLine,
    SaveTemplate,
    ApplyTemplate,
    OpenJournalPicker,
    OpenThemePicker,
    OpenPaperPicker,
    OpenGraphTypePicker,
    OpenPlotStylePicker,
    OpenPalettePicker,
    ShowResultsLog,
    ShowDigitize,
    ShowLiveData,
    ShowBatchImport,
    ShowBatchAnalysis,
    RecordMacro,
    ClearRecent,
    RenameObject,
    DuplicateObject,
    DeleteObject,
    ShowObjectActions,
    // Worksheet toolbar
    WorksheetAddRow,
    WorksheetAddColumn,
    WorksheetInsertRow,
    WorksheetInsertRowBelow,
    WorksheetDeleteRow,
    WorksheetDeleteColumn,
    WorksheetFillColumn,
    WorksheetFormulaFocus,
    WorksheetPlotSelected,
    // Analysis toolbar
    AnalysisReset,
    AnalysisRun,
    AnalysisMethods,
    AnalysisBatch,
    AnalysisExportResults,
    AnalysisDigitize,
    AnalysisAnnotate,
    AnalysisPlot,
    // Console toolbar
    ConsoleRun,
    ConsoleStop,
    ConsoleRecord,
    ConsoleSaveMacro,
    ConsoleRunMacro,
    ConsoleCopy,
    ConsoleOpenFolder,
    // Timeline toolbar
    TimelineRestore,
    TimelineCreateVersion,
    TimelineCopySnippet,
    TimelineCompare,
    // Exports
    ExportScript,
    ExportBundle,
    ExportOrigin,
    ShowWelcome,
    // Sidecar connection / recovery
    ReconnectBridge,
    RecoverAutosave,
}

#[derive(Clone, Debug)]
pub struct ContextMenuItem {
    pub label: String,
    pub action: Option<String>,
    pub shortcut: Option<String>,
    pub danger: bool,
}

#[derive(Clone, Debug)]
pub struct ContextMenu {
    pub x: f32,
    pub y: f32,
    pub title: String,
    pub items: Vec<ContextMenuItem>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum QuickTarget {
    Title,
    Subtitle,
    XTicks,
    YTicks,
    XLabel,
    YLabel,
    PlotArea,
    PlotSeries(usize),
    Axes,
}

#[derive(Clone, Debug)]
pub struct QuickSettings {
    pub x: f32,
    pub y: f32,
    pub target: QuickTarget,
    pub line_menu_open: bool,
    pub axis_style_menu_open: bool,
    pub tick_menu_open: bool,
}

/// The 8 built-in plot colours; the selector also offers 10 saved slots.
pub const COLOR_PRESETS: [&str; 8] = [
    "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
];

#[derive(Clone, Debug, PartialEq)]
pub enum ColorTarget {
    Plot(usize),
    Annotation,
    Axis,
}

#[derive(Clone, Debug)]
pub struct ColorPickerState {
    pub position: Option<(f32, f32)>,
    pub target: ColorTarget,
    pub hex: String,
    pub save_mode: bool,
}

#[derive(Clone, Debug)]
pub struct MarkerPickerState {
    pub position: Option<(f32, f32)>,
    pub plot_index: usize,
}

#[derive(Clone, Debug)]
pub struct FontPickerState {
    pub position: Option<(f32, f32)>,
    pub target: QuickTarget,
    pub query: String,
    pub scroll: usize,
}

/// Toggle one axis between linear and log, remembering the linear limits so
/// switching back restores the original domain.
pub(crate) fn toggle_axis_scale(
    scale: &mut String,
    range: &mut [f64; 2],
    saved_linear: &mut Option<[f64; 2]>,
) {
    if scale == "Linear" {
        *saved_linear = Some(*range);
        *scale = "Log".into();
        let max = range[1].max(1.0);
        if range[0] <= 0.0 {
            range[0] = (max * 0.01).max(1e-3);
        }
        if range[1] <= range[0] {
            range[1] = range[0] * 10.0;
        }
    } else {
        *scale = "Linear".into();
        if let Some(linear) = *saved_linear {
            *range = linear;
        }
    }
}

fn point_segment_distance(px: f32, py: f32, a: (f32, f32), b: (f32, f32)) -> f32 {
    let dx = b.0 - a.0;
    let dy = b.1 - a.1;
    let len_sq = dx * dx + dy * dy;
    if len_sq <= 1e-9 {
        return ((px - a.0).powi(2) + (py - a.1).powi(2)).sqrt();
    }
    let t = (((px - a.0) * dx + (py - a.1) * dy) / len_sq).clamp(0.0, 1.0);
    let qx = a.0 + t * dx;
    let qy = a.1 + t * dy;
    ((px - qx).powi(2) + (py - qy).powi(2)).sqrt()
}

fn quick_target_at(
    fig: &Figure,
    layout: &gm_figure::FigureLayout,
    x: f32,
    y: f32,
) -> Option<QuickTarget> {
    if fig.show_title && !fig.title.trim().is_empty() && layout.title.contains(x, y) {
        return Some(QuickTarget::Title);
    }
    if fig.show_subtitle && !fig.subtitle.trim().is_empty() && layout.subtitle.contains(x, y) {
        return Some(QuickTarget::Subtitle);
    }
    let multi = layout.panels.len() > 1;
    for (panel_index, panel) in layout.panels.iter().enumerate() {
        let plot = panel.plot;
        if !fig.x_label.trim().is_empty()
            && (!multi || panel.show_x_axis)
            && panel.x_label.contains(x, y)
        {
            return Some(QuickTarget::XLabel);
        }
        if fig.show_y_axis
            && !fig.y_label.trim().is_empty()
            && (!multi || panel.show_y_axis)
            && panel.y_label.contains(x, y)
        {
            return Some(QuickTarget::YLabel);
        }
        if (!multi || panel.show_x_axis)
            && x >= plot.x - 16.0
            && x <= plot.right() + 16.0
            && y >= plot.bottom() - 1.0
            && y <= plot.bottom() + 34.0
        {
            return Some(QuickTarget::XTicks);
        }
        if fig.show_y_axis
            && (!multi || panel.show_y_axis)
            && x >= plot.x - 68.0
            && x <= plot.x - 2.0
            && y >= plot.y - 10.0
            && y <= plot.bottom() + 10.0
        {
            return Some(QuickTarget::YTicks);
        }
        if plot.contains(x, y) {
            let mut best: Option<(usize, f32)> = None;
            for (index, plot_spec) in fig.plots.iter().enumerate() {
                if multi && plot_spec.panel as usize != panel_index {
                    continue;
                }
                if plot_spec.hidden || plot_spec.points.len() < 2 {
                    continue;
                }
                let mut min_d = f32::INFINITY;
                let mut prev: Option<(f32, f32)> = None;
                for pt in &plot_spec.points {
                    let current = panel.map(pt[0], pt[1]);
                    if let Some(prev) = prev {
                        let d = point_segment_distance(x, y, prev, current);
                        if d < min_d {
                            min_d = d;
                        }
                    }
                    prev = Some(current);
                }
                if min_d <= 10.0 && best.is_none_or(|(_, best_d)| min_d < best_d) {
                    best = Some((index, min_d));
                }
            }
            if let Some((index, _)) = best {
                return Some(QuickTarget::PlotSeries(index));
            }
            return Some(QuickTarget::PlotArea);
        }
    }
    None
}

#[derive(Clone, Debug, PartialEq)]
pub enum EditTarget {
    FigureTitle,
    FigureSubtitle,
    FigureXLabel,
    FigureYLabel,
    PanelXLabel(usize),
    PanelYLabel(usize),
    PanelY2Label(usize),
    PanelTitle(usize),
    PanelSubtitle(usize),
    FigureXMin,
    FigureXMax,
    FigureYMin,
    FigureYMax,
    FigureLayoutRows,
    FigureLayoutCols,
    FigurePanelGapX,
    FigurePanelGapY,
    FigureYDelta,
    FigureStackOffset,
    LayerYMode(usize),
    AnnotationSize,
    AnnotationColor,
    AxisWidth,
    RefLineValue(usize),
    RefLineLabel(usize),
    PlotLegend(usize),
    PlotColor(usize),
    ExportWidth,
    ExportHeight,
    ExportResolution,
    ExportSaveTo,
    WorksheetFormula,
    WorksheetCell(u32, u32),
    ColumnName,
    ColumnUnits,
    ColumnDecimals,
    ColumnComment,
    FillStart,
    FillStop,
    FillStep,
    AnalysisParam(usize),
    AnalysisSelect(usize),
    ConsoleInput,
    ExplorerFilter,
    TimelineFilter,
    ConsoleFilter,
}

#[derive(Clone, Debug)]
pub struct InlineEdit {
    pub target: EditTarget,
    pub original: String,
    pub text: String,
    pub numeric: bool,
    pub mono: bool,
}

#[derive(Clone, Debug)]
pub struct FormField {
    pub label: String,
    pub value: String,
    pub mono: bool,
    /// Non-empty for select/choice fields; the value is one of these options.
    pub options: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct ModalForm {
    pub title: String,
    pub intro: String,
    pub fields: Vec<FormField>,
    pub active: usize,
    pub action: FormAction,
    pub result: Option<String>,
}

#[derive(Clone, Debug)]
pub struct PickerModal {
    pub title: String,
    pub options: Vec<String>,
    pub current: usize,
    pub action: PickerAction,
}

#[derive(Clone, Debug)]
pub struct ConfirmModal {
    pub title: String,
    pub message: String,
    pub action: ConfirmAction,
}

#[derive(Clone, Debug)]
pub struct InfoModal {
    pub title: String,
    pub lines: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct PaletteModal {
    pub query: String,
    pub selected: usize,
}

#[derive(Clone, Debug)]
pub struct PreferencesModal {
    pub active_field: usize,
    pub fields: Vec<FormField>,
    pub toggles: Vec<(String, bool)>,
    pub active_toggle: Option<usize>,
}

#[derive(Clone, Debug)]
pub enum Modal {
    Palette(PaletteModal),
    Picker(PickerModal),
    Form(ModalForm),
    Confirm(ConfirmModal),
    Info(InfoModal),
    Preferences(PreferencesModal),
}

#[derive(Clone, Debug, PartialEq)]
pub enum PickerAction {
    JournalPreset,
    PlotTheme,
    FigurePaper,
    GraphType,
    PlotStyle,
    Branch,
    AnalysisSelect(usize),
    ObjectActions,
    AnalysisCurve,
    AnalysisSheet,
    AnalysisTool,
    ProjectPicker,
}

#[derive(Clone, Debug, PartialEq)]
pub enum FormAction {
    OpenProject,
    SaveAs,
    ImportData,
    ExportTable,
    TemplateSave,
    TemplateApply,
    Digitize,
    LiveStart,
    BatchImport,
    BatchAnalysis,
    CreateVersion,
    RenameObject,
    AddPlot,
    ExportDestination,
    ExportWorksheetCsv,
    ExportOrigin,
    SaveMacro,
    ExportAll,
    NewProjectName,
    ColumnName,
    ColumnUnits,
    ColumnComment,
    ColumnType,
    ColumnDecimals,
    ColumnFormula,
    ColumnFill,
    ColumnFillFormula,
    InsertColumnNamed,
    InsertRowsCount,
    AddHRefLine,
    AddVRefLine,
    AxisWidth,
    ColumnTimezone,
    ColumnDateFormat,
    ColumnDateLocale,
    DateAxisTimezone,
    DateAxisFormat,
    DateAxisLocale,
    DateRange,
    InsetTitle,
    CompositionField(String),
    ComposeFigure,
    RecipeEdit,
}

pub(crate) fn is_default_graph_name(name: &str) -> bool {
    name.trim()
        .strip_prefix("Graph")
        .map(|rest| rest.trim())
        .is_some_and(|rest| !rest.is_empty() && rest.chars().all(|ch| ch.is_ascii_digit()))
}

pub(crate) fn canvas_theme_light(value: &str, fallback_light: bool) -> bool {
    match value.trim().to_ascii_lowercase().as_str() {
        "classic-light" | "light" | "modern-light" | "shadcn-light" => true,
        "classic-dark" | "dark" | "modern-dark" | "shadcn-dark" => false,
        _ => fallback_light,
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum ConfirmAction {
    DeleteObject,
    CloseGraph(usize),
    ClearRecent,
    NewProject,
    OpenPath(String),
    RemoveLayer(usize),
    InstallUpdate { url: String, version: String },
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Preferences {
    pub wheel_zoom: bool,
    pub autosave: bool,
    pub autosave_interval_min: u32,
    pub ui_zoom: u32,
    pub discard_warnings: bool,
    pub export_dir: String,
    pub canvas_theme: String,
    pub plot_theme: String,
    pub show_readout: bool,
    pub show_live_feed: bool,
    pub legend_bg_opacity: f64,
    pub axis_label_gap: f64,
    pub ui_refresh_rate_hz: u32,
    pub color_slots: Vec<String>,
    pub high_contrast: bool,
    pub reduced_motion: bool,
    pub color_vision_safe: bool,
    pub date_format: String,
}

impl Default for Preferences {
    fn default() -> Self {
        Self {
            wheel_zoom: true,
            autosave: true,
            autosave_interval_min: 5,
            ui_zoom: 100,
            discard_warnings: true,
            export_dir: String::new(),
            canvas_theme: "classic-dark".into(),
            plot_theme: "Precision Instrument".into(),
            show_readout: false,
            show_live_feed: true,
            legend_bg_opacity: 0.8,
            axis_label_gap: 8.0,
            // 0 follows the display's native refresh rate.
            ui_refresh_rate_hz: 0,
            color_slots: vec![String::new(); 10],
            high_contrast: false,
            reduced_motion: false,
            color_vision_safe: false,
            date_format: "DD-MM-YYYY".into(),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct AppOptions {
    pub workspace: Option<Workspace>,
    pub light: bool,
    pub inspector_collapsed: bool,
    pub menu: Option<MenuId>,
    pub export_dialog: bool,
    pub show_readout: Option<bool>,
    pub format: Option<usize>,
    pub graph_tab: Option<usize>,
    pub workspace_name: Option<String>,
    pub zoom: Option<u32>,
    pub pan: Option<(f32, f32)>,
    pub page_zoom: Option<f32>,
    pub page_pan: Option<(f32, f32)>,
    /// Start in the maximized/zen figure view (`--zen`).
    pub zen: bool,
    /// Explicit `--demo` / screenshot mode. Demo data is never substituted
    /// silently for a failed project open or sidecar failure.
    pub demo: bool,
    /// Error shown persistently when the initial sidecar connection/open fails.
    pub startup_error: Option<String>,
    /// Project path requested at startup (used by Reconnect to retry).
    pub startup_path: Option<String>,
}

#[derive(Clone, Debug)]
pub struct RangeDrag {
    pub start_win: (f32, f32),
    pub start_data: (f64, f64),
    pub current_data: (f64, f64),
    pub panel: usize,
    pub moved: bool,
}

#[derive(Clone, Debug)]
pub struct NetCdfModal {
    pub path: String,
    pub preview: serde_json::Value,
    pub selected_variable: String,
    pub x_coord: String,
    pub y_coord: String,
    pub time_dim: String,
    pub time_index: i64,
    pub missing_policy: String,
    pub as_matrix: bool,
    pub preserve_metadata: bool,
    pub message: String,
}

#[derive(Clone, Debug)]
pub struct DragState {
    pub start_win: (f32, f32),
    pub start_ann: (f64, f64),
    pub moved: bool,
}

#[derive(Clone, Debug)]
pub enum Drag3D {
    Rotate {
        start_win: (f32, f32),
        start_azimuth: f64,
        start_elevation: f64,
    },
    Pan {
        start_win: (f32, f32),
        start_pan: (f64, f64),
    },
}

/// Page pan needed to keep the point under `cursor` fixed while the whole
/// page scales by `q` (new effective page scale / old effective page scale).
fn anchored_page_zoom(
    paper_origin: (f32, f32),
    paper_size: (f32, f32),
    old_pan: (f32, f32),
    cursor: (f32, f32),
    q: f32,
) -> (f32, f32) {
    let old_center = (
        paper_origin.0 + paper_size.0 * 0.5,
        paper_origin.1 + paper_size.1 * 0.5,
    );
    let new_center = (
        cursor.0 - (cursor.0 - old_center.0) * q,
        cursor.1 - (cursor.1 - old_center.1) * q,
    );
    let anchor = (old_center.0 - old_pan.0, old_center.1 - old_pan.1);
    (new_center.0 - anchor.0, new_center.1 - anchor.1)
}

/// View state saved when entering Maximize / Zen mode and restored on exit.
#[derive(Clone, Copy, Debug)]
pub struct ZenRestore {
    pub inspector_open: bool,
    pub selected_annotation: bool,
    pub zoom: u32,
    pub pan: (f32, f32),
    pub page_zoom: f32,
    pub page_pan: (f32, f32),
}

#[derive(Clone)]
pub struct AppHistoryState {
    pub snapshot: AppSnapshot,
    pub figures: Vec<Figure>,
}

#[derive(Clone, Debug)]
pub enum PendingKind {
    Analysis,
    Recipe {
        name: String,
    },
    Import {
        path: String,
        rows: u64,
        columns: usize,
    },
    Open {
        path: String,
    },
    Save {
        target: String,
    },
    ApplySnapshot {
        success: String,
        workspace: Option<Workspace>,
        mark_dirty: bool,
        select_sheet: bool,
    },
}

#[derive(Clone, Debug)]
pub struct PendingRequest {
    pub id: u64,
    pub method: String,
    pub kind: PendingKind,
    pub context: String,
    pub request_id: u64,
    pub base_revision: u64,
    pub task_id: Option<u64>,
    pub started: std::time::Instant,
}

pub struct GraphMatrixApp {
    pub snapshot: AppSnapshot,
    pub figures: Vec<Figure>,
    pub empty_figure: Figure,
    pub show_welcome: bool,
    pub recent_projects: Vec<String>,
    pub recent_dismissed: bool,
    pub bridge: Option<BridgeClient>,
    pub pending_console: Option<(u64, String)>,
    pub pending_requests: Vec<PendingRequest>,
    pub buffered_task_events: HashMap<u64, serde_json::Value>,
    pub workspace: Workspace,
    pub light: bool,
    pub inspector_open: bool,
    pub show_readout: bool,
    pub show_bg_grid: bool,
    pub zen_mode: bool,
    pub zen_restore: Option<ZenRestore>,
    pub selected_annotation: bool,
    pub annotation_editing: Option<String>,
    pub active_tool: Tool,
    pub open_menu: Option<MenuId>,
    pub export_open: bool,
    pub active_tab: usize,
    pub active_panel: usize,
    pub selected_plot: Option<usize>,
    pub export_format: usize,
    pub status_message: Option<String>,
    pub paper_origin: (f32, f32),
    pub dragging: Option<DragState>,
    pub range_drag: Option<RangeDrag>,
    pub active_inset: usize,
    pub recipe_selection: Option<String>,
    pub netcdf_modal: Option<NetCdfModal>,
    pub drag3d: Option<Drag3D>,
    pub zoom: u32,
    pub pan: (f32, f32),
    pub page_zoom: f32,
    pub page_pan: (f32, f32),
    pub space_held: bool,
    pub pan_drag: Option<((f32, f32), (f64, f64))>,
    pub page_pan_drag: Option<((f32, f32), (f32, f32))>,
    pub canvas_width: f32,
    pub canvas_height: f32,
    pub ws_scroll_x: f32,
    pub ws_scroll_y: f32,
    pub focus_handle: FocusHandle,
    pub editing: Option<InlineEdit>,
    pub modal: Option<Modal>,
    pub undo_stack: Vec<AppHistoryState>,
    pub redo_stack: Vec<AppHistoryState>,
    /// Explicit demo/screenshot mode. When false, project mutations require
    /// the Python sidecar and are disabled while disconnected.
    pub demo_mode: bool,
    /// Persistent connection error displayed in the workspace banner.
    pub connection_error: Option<String>,
    /// Path to retry on reconnect (project requested at startup or current).
    pub startup_path: Option<String>,
    /// Monotonic request sequence for bridge mutations.
    pub bridge_request_seq: u64,
    /// Last authoritative bridge revision acknowledged by this UI.
    pub last_ack_revision: u64,
    /// Unsaved local work may have been lost when the sidecar disconnected.
    pub lost_unsaved_work: bool,
    /// Pending authoritative snapshot refresh after a failed mutation.
    pub resync_pending: bool,
    /// Latest autosave recovery metadata reported by the sidecar.
    pub recovery_info: Option<serde_json::Value>,
    pub clipboard: String,
    pub sheet_cache: HashMap<String, Worksheet>,
    pub analysis_tool: String,
    pub analysis_history: Vec<serde_json::Value>,
    pub last_analysis: Option<serde_json::Value>,
    pub selected_script: Option<usize>,
    pub timeline_selected: String,
    pub explorer_selected_kind: String,
    pub explorer_selected_name: String,
    pub explorer_filter: String,
    pub timeline_filter: String,
    pub console_filter: String,
    pub fig_sections: [bool; 10],
    pub prefs: Preferences,
    pub shortcut_overrides: HashMap<String, String>,
    pub toast: Option<(String, bool)>,
    pub context_menu: Option<ContextMenu>,
    pub quick_settings: Option<QuickSettings>,
    pub color_picker: Option<ColorPickerState>,
    pub marker_picker: Option<MarkerPickerState>,
    pub font_picker: Option<FontPickerState>,
    pub available_fonts: Vec<String>,
    pub column_anchor: Option<usize>,
    pub grid_anchor: Option<(usize, usize)>,
    pub legend_drag_panel: Option<usize>,
    pub row_anchor: Option<u32>,
    pub legend_drag: Option<((f32, f32), (f64, f64))>,
    pub opacity_drag: bool,
    pub fill_opacity_drag: bool,
    pub linear_limits: HashMap<(String, u8), [f64; 2]>,
    pub text_input: gpui::Entity<gm_ui::TextInputState>,
    _input_subscription: gpui::Subscription,
    pub input_key: Option<String>,
    pub input_active: bool,
}

pub struct AppAssets;

impl gpui::AssetSource for AppAssets {
    fn load(&self, path: &str) -> gpui::Result<Option<std::borrow::Cow<'static, [u8]>>> {
        if let Some(bytes) = gm_ui::text_outline::load_dynamic_asset(path) {
            return Ok(Some(std::borrow::Cow::Owned(bytes)));
        }
        Ok(gm_ui::icons::load(path))
    }

    fn list(&self, path: &str) -> gpui::Result<Vec<gpui::SharedString>> {
        Ok(gm_ui::icons::list(path)
            .into_iter()
            .map(gpui::SharedString::from)
            .collect())
    }
}

pub fn open_app(snapshot: Option<AppSnapshot>, options: AppOptions, bridge: Option<BridgeClient>) {
    let snapshot = snapshot.unwrap_or_else(|| {
        if options.demo {
            demo_snapshot()
        } else {
            gm_bridge::empty_snapshot()
        }
    });
    gpui::Application::new()
        .with_assets(AppAssets)
        .run(move |cx: &mut App| {
            install_fonts(cx);
            gm_ui::init_text_inputs(cx);
            let options_for_window = options.clone();
            let snapshot_for_window = snapshot.clone();
            let bridge = std::cell::RefCell::new(bridge);
            let bounds = gpui::Bounds::centered(None, size(gpui::px(1440.0), gpui::px(900.0)), cx);
            cx.open_window(
                WindowOptions {
                    window_bounds: Some(WindowBounds::Windowed(bounds)),
                    app_id: Some("graphmatrix-gpui".into()),
                    titlebar: Some(gpui::TitlebarOptions {
                        title: Some("GraphMatrix".into()),
                        appears_transparent: true,
                        traffic_light_position: None,
                    }),
                    ..Default::default()
                },
                move |window, cx| {
                    let view = cx.new(|cx| {
                        GraphMatrixApp::new(
                            snapshot_for_window.clone(),
                            options_for_window.clone(),
                            bridge.take(),
                            window,
                            cx,
                        )
                    });
                    cx.new(|cx| gpui_component::Root::new(view, window, cx))
                },
            )
            .expect("open GraphMatrix window");
            cx.activate(true);
        });
}

fn install_fonts(cx: &App) {
    use std::borrow::Cow;
    let fonts: Vec<Cow<'static, [u8]>> = vec![
        Cow::Borrowed(include_bytes!("../../../assets/fonts/Inter-Regular.ttf")),
        Cow::Borrowed(include_bytes!("../../../assets/fonts/Inter-Medium.ttf")),
        Cow::Borrowed(include_bytes!("../../../assets/fonts/Inter-SemiBold.ttf")),
        Cow::Borrowed(include_bytes!("../../../assets/fonts/Inter-Bold.ttf")),
        Cow::Borrowed(include_bytes!("../../../assets/fonts/Inter-ExtraBold.ttf")),
        Cow::Borrowed(include_bytes!(
            "../../../assets/fonts/JetBrainsMono-Regular.ttf"
        )),
        Cow::Borrowed(include_bytes!(
            "../../../assets/fonts/JetBrainsMono-Medium.ttf"
        )),
        Cow::Borrowed(include_bytes!(
            "../../../assets/fonts/JetBrainsMono-SemiBold.ttf"
        )),
        Cow::Borrowed(include_bytes!(
            "../../../assets/fonts/JetBrainsMono-Bold.ttf"
        )),
    ];
    if let Err(err) = cx.text_system().add_fonts(fonts) {
        eprintln!("graphmatrix-gpui: failed to load bundled fonts: {err:#}");
    }
}

impl GraphMatrixApp {
    pub fn new(
        snapshot: AppSnapshot,
        options: AppOptions,
        bridge: Option<BridgeClient>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Self {
        let mut snapshot = snapshot;
        crate::actions::ensure_console_api_refs(&mut snapshot);
        crate::actions::normalize_snapshot_journals(&mut snapshot);
        let empty_figure = snapshot.figure.clone();
        let figures: Vec<Figure> = if !snapshot.figures.is_empty() {
            let mut figs = snapshot.figures.clone();
            for (i, graph) in snapshot.project.graphs.iter().enumerate() {
                if let Some(fig) = figs.get_mut(i) {
                    fig.name = graph.name.clone();
                }
            }
            figs
        } else {
            let mut figs: Vec<Figure> = Vec::new();
            if !snapshot.project.graphs.is_empty() {
                let calibration = figure_ws::calibration_figure(&snapshot.figure);
                figs.push(snapshot.figure.clone());
                if snapshot.project.graphs.len() > 1 {
                    figs.push(calibration);
                } else {
                    figs[0].name = snapshot
                        .project
                        .graphs
                        .first()
                        .map(|g| g.name.clone())
                        .unwrap_or_else(|| "Graph 1".into());
                }
                if let Some(g0) = snapshot.project.graphs.first() {
                    figs[0].name = g0.name.clone();
                }
                if let Some(g1) = snapshot.project.graphs.get(1)
                    && let Some(fig1) = figs.get_mut(1)
                {
                    fig1.name = g1.name.clone();
                }
            }
            figs
        };
        let initial_tab = options
            .graph_tab
            .unwrap_or(snapshot.project.active_graph)
            .min(figures.len().saturating_sub(1));
        if let Some(fig) = figures.get(initial_tab) {
            snapshot.figure = fig.clone();
        }
        let mut recent_projects = crate::actions::load_recent_projects();
        let opened_path = snapshot.project.path.trim().to_string();
        if !opened_path.is_empty() {
            recent_projects.retain(|p| p != &opened_path);
            recent_projects.insert(0, opened_path);
            recent_projects.truncate(5);
        }
        let recent_rows: Vec<gm_bridge::Recent> = recent_projects
            .iter()
            .map(|p| gm_bridge::Recent {
                name: std::path::Path::new(p)
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or(p)
                    .to_string(),
                path: p.clone(),
                when: "Recent".into(),
                open: p == &snapshot.project.path,
                icon: "chart-spline".into(),
            })
            .collect();
        if snapshot.explorer.recent.is_empty() && !recent_rows.is_empty() {
            snapshot.explorer.recent = recent_rows.clone();
            snapshot.project.recent = recent_rows;
        }
        let show_welcome = figures.is_empty()
            && snapshot.project.path.trim().is_empty()
            && options.workspace.is_none();
        for row in snapshot.explorer.tree.iter_mut() {
            row.expanded = true;
        }
        let focus_handle = cx.focus_handle();
        window.focus(&focus_handle);
        let text_input = cx.new(|cx| gm_ui::TextInputState::new(window, cx));
        let input_subscription =
            cx.subscribe(&text_input, |this, _, event: &gm_ui::TextInputEvent, cx| {
                this.on_text_input_event(event, cx);
            });
        let workspace = options
            .workspace
            .unwrap_or(match options.workspace_name.as_deref() {
                Some("worksheet") => Workspace::Worksheet,
                Some("explorer") => Workspace::Explorer,
                Some("analysis") => Workspace::Analysis,
                Some("console") => Workspace::Console,
                Some("timeline") => Workspace::Timeline,
                _ if show_welcome => Workspace::Worksheet,
                _ => Workspace::Figure,
            });
        let zen_mode =
            options.zen && workspace == Workspace::Figure && !show_welcome && !figures.is_empty();
        let export_format = options.format.unwrap_or(0).min(5);
        let prefs = crate::actions::load_preferences();
        gm_figure::set_axis_label_gap(prefs.axis_label_gap as f32);
        gm_ui::set_high_contrast(prefs.high_contrast);
        gm_ui::set_reduced_motion(prefs.reduced_motion);
        gpui::set_target_frame_rate(prefs.ui_refresh_rate_hz);
        let default_show_readout = prefs.show_readout;
        let shortcut_overrides = crate::actions::load_shortcut_overrides();
        let timeline_selected = snapshot.timeline.selected.number.to_string();
        let mut available_fonts = cx.text_system().all_font_names();
        available_fonts.sort_by_key(|name| name.to_lowercase());
        available_fonts.dedup_by(|a, b| a.eq_ignore_ascii_case(b));
        for bundled in ["Inter", "JetBrains Mono"] {
            if !available_fonts
                .iter()
                .any(|name| name.eq_ignore_ascii_case(bundled))
            {
                available_fonts.push(bundled.to_string());
            }
        }
        let demo_mode = options.demo;
        let connection_error = options.startup_error.clone().or_else(|| {
            if bridge.is_none() && !demo_mode {
                Some(
                    "Python sidecar is not connected. Project edits are disabled until you reconnect."
                        .into(),
                )
            } else {
                None
            }
        });
        let startup_path = options.startup_path.clone().or_else(|| {
            let path = snapshot.project.path.trim();
            if path.is_empty() {
                None
            } else {
                Some(path.to_string())
            }
        });
        let last_ack_revision = snapshot.revision;
        let mut app = Self {
            snapshot,
            figures,
            empty_figure,
            show_welcome,
            recent_projects,
            recent_dismissed: false,
            bridge,
            pending_console: None,
            pending_requests: Vec::new(),
            buffered_task_events: HashMap::new(),
            workspace,
            light: options.light,
            inspector_open: !options.inspector_collapsed,
            show_readout: options.show_readout.unwrap_or(default_show_readout),
            show_bg_grid: true,
            zen_mode,
            zen_restore: None,
            selected_annotation: true,
            annotation_editing: None,
            active_tool: Tool::Select,
            open_menu: options.menu,
            export_open: options.export_dialog,
            active_tab: initial_tab,
            active_panel: 0,
            selected_plot: None,
            export_format,
            status_message: None,
            paper_origin: (344.0, 264.0),
            dragging: None,
            range_drag: None,
            active_inset: 0,
            recipe_selection: None,
            netcdf_modal: None,
            drag3d: None,
            zoom: options.zoom.unwrap_or(100).clamp(25, 800),
            pan: options.pan.unwrap_or((0.0, 0.0)),
            page_zoom: options.page_zoom.unwrap_or(1.0).clamp(0.25, 4.0),
            page_pan: options.page_pan.unwrap_or((0.0, 0.0)),
            space_held: false,
            pan_drag: None,
            page_pan_drag: None,
            canvas_width: 916.0,
            canvas_height: 752.0,
            ws_scroll_x: 0.0,
            ws_scroll_y: 0.0,
            focus_handle,
            editing: None,
            modal: None,
            undo_stack: Vec::new(),
            redo_stack: Vec::new(),
            demo_mode,
            connection_error,
            startup_path,
            bridge_request_seq: 0,
            last_ack_revision,
            lost_unsaved_work: false,
            resync_pending: false,
            recovery_info: None,
            clipboard: String::new(),
            sheet_cache: HashMap::new(),
            analysis_tool: "peaks".into(),
            analysis_history: Vec::new(),
            last_analysis: None,
            selected_script: None,
            timeline_selected,
            explorer_selected_kind: "sheet".into(),
            explorer_selected_name: "Sheet1".into(),
            explorer_filter: String::new(),
            timeline_filter: String::new(),
            console_filter: String::new(),
            fig_sections: [true; 10],
            prefs,
            shortcut_overrides,
            toast: None,
            context_menu: None,
            quick_settings: None,
            color_picker: None,
            marker_picker: None,
            font_picker: None,
            available_fonts,
            column_anchor: None,
            grid_anchor: None,
            legend_drag_panel: None,
            row_anchor: None,
            legend_drag: None,
            opacity_drag: false,
            fill_opacity_drag: false,
            linear_limits: HashMap::new(),
            text_input,
            _input_subscription: input_subscription,
            input_key: None,
            input_active: false,
        };
        if !app.figures.is_empty() {
            // Keep a truly blank fallback for when the last graph is closed.
            app.empty_figure = app.blank_figure(0, "");
        }
        if app.snapshot.worksheet.column_props.role.trim().is_empty() {
            let idx = app.snapshot.worksheet.selection.active_col as usize;
            if let Some(col) = app.snapshot.worksheet.columns.get(idx) {
                app.snapshot.worksheet.column_props.role =
                    crate::actions::canonical_column_role(&col.role)
                        .unwrap_or(if col.role.trim().is_empty() {
                            "-"
                        } else {
                            &col.role
                        })
                        .to_string();
            }
        }
        app.view_sync(
            "prefs.set",
            serde_json::json!({"date_format": app.prefs.date_format.clone()}),
        );
        app.refresh_snapshot_from_bridge(cx);
        cx.spawn_in(window, async move |this, cx| {
            loop {
                gpui::Timer::after(std::time::Duration::from_millis(40)).await;
                if this
                    .update_in(cx, |app, window, cx| {
                        app.poll_bridge_events(window, cx);
                    })
                    .is_err()
                {
                    break;
                }
            }
        })
        .detach();
        app
    }

    pub fn theme(&self) -> Theme {
        Theme::new(self.light)
    }

    /// Theme for the figure workspace canvas backdrop and grid. Independent of
    /// the chrome theme so the canvas can stay dark on a light UI (or vice versa).
    pub(crate) fn graph_sidebar_label(&self, index: usize) -> String {
        let Some(graph) = self.snapshot.project.graphs.get(index) else {
            return String::new();
        };
        if is_default_graph_name(&graph.name)
            && let Some(fig) = self.figures.get(index)
        {
            let title = fig.title.trim();
            if !title.is_empty() {
                return title.to_string();
            }
        }
        graph.name.clone()
    }

    pub fn canvas_theme(&self) -> Theme {
        Theme::new(canvas_theme_light(&self.prefs.canvas_theme, self.light))
    }

    pub fn has_graph(&self) -> bool {
        !self.figures.is_empty()
    }

    pub fn active_figure(&self) -> &Figure {
        self.figures
            .get(self.active_tab)
            .unwrap_or(&self.empty_figure)
    }

    pub fn active_figure_mut(&mut self) -> &mut Figure {
        if self.figures.is_empty() {
            return &mut self.empty_figure;
        }
        let idx = self.active_tab.min(self.figures.len() - 1);
        &mut self.figures[idx]
    }

    /// True when the window point lies inside a 3D panel plot rectangle.
    fn pointer_over_3d_plot(&self, win_x: f32, win_y: f32) -> bool {
        if self.workspace != Workspace::Figure || self.show_welcome {
            return false;
        }
        let z = self.page_scale();
        if z <= 0.0 {
            return false;
        }
        let local_x = (win_x - self.paper_origin.0) / z;
        let local_y = (win_y - self.paper_origin.1) / z;
        let fig = self.active_figure();
        let multi = gm_figure::layout::uses_panels(fig);
        let layout = gm_figure::FigureLayout::compute(fig);
        layout.panels.iter().enumerate().any(|(idx, panel)| {
            panel.plot.contains(local_x, local_y)
                && gm_figure::marks::panel_index_is_3d(fig, idx, multi)
        })
    }

    fn sync_view3d_to_bridge(&mut self) -> bool {
        if !self.require_mutations_silent("Update 3D view") {
            return false;
        }
        let v = self.active_figure().view3d.clone();
        self.mutate_silent(
            "graph.apply",
            serde_json::json!({
                "fields": {
                    "view3d": {
                        "azimuth": v.azimuth,
                        "elevation": v.elevation,
                        "zoom": v.zoom,
                        "pan_x": v.pan_x,
                        "pan_y": v.pan_y,
                    }
                }
            }),
            "Update 3D view",
        )
    }

    /// The figure as currently displayed, with the view zoom and pixel pan
    /// applied to its axis domains (the model keeps its base ranges).
    pub fn display_figure(&self) -> Figure {
        let mut fig =
            gm_figure::view_figure(self.active_figure(), self.zoom as f64 / 100.0, self.pan);
        fig.plots.retain(|p| !p.hidden);
        let visible: Vec<String> = fig
            .plots
            .iter()
            .flat_map(|p| [p.legend.clone(), p.name.clone()])
            .collect();
        fig.legend
            .retain(|entry| visible.iter().any(|name| name == &entry.name));
        fig
    }

    /// Figure copy prepared for export/preview: honours preserve-zoom, the
    /// export size/resolution, grid toggle and white-print background.
    pub(crate) fn export_ready_figure(&self) -> Figure {
        let ex = &self.snapshot.export;
        let mut fig = if ex.preserve_zoom {
            gm_figure::view_figure(self.active_figure(), self.zoom as f64 / 100.0, self.pan)
        } else {
            self.active_figure().clone()
        };
        if let Ok(width) = ex.width_mm.parse::<f64>()
            && width > 0.0
        {
            fig.width_mm = width;
        }
        if let Ok(height) = ex.height_mm.parse::<f64>()
            && height > 0.0
        {
            fig.height_mm = height;
        }
        if let Ok(dpi) = ex.resolution.parse::<f64>()
            && dpi > 0.0
        {
            fig.dpi = dpi.round() as u32;
        }
        if ex.match_aspect {
            let base = self.active_figure();
            if base.width_mm > 0.0 && base.height_mm > 0.0 && fig.width_mm > 0.0 {
                fig.height_mm =
                    (fig.width_mm * base.height_mm / base.width_mm * 1000.0).round() / 1000.0;
            }
        }
        fig.show_grid = ex.include_grid;
        if ex.white_print {
            fig.paper_label = format!("White · {:.0} × {:.0} mm", fig.width_mm, fig.height_mm);
        }
        fig
    }

    /// Combined effective zoom shown in the toolbar/status bar.
    pub fn display_zoom_percent(&self) -> u32 {
        ((self.zoom as f32 / 100.0) * self.page_zoom * 100.0).round() as u32
    }

    fn ensure_worksheet_selection_visible(&mut self, row: u32, col: u32) {
        let row_pos = self
            .snapshot
            .worksheet
            .rows
            .iter()
            .position(|r| r.index == row)
            .unwrap_or_else(|| row.saturating_sub(1) as usize) as f32;
        let row_top = row_pos * 24.0;
        let view_h =
            (self.canvas_height + gm_ui::tokens::CANVAS_TAB_BAR - 44.0 - 44.0 - 28.0 - 32.0 - 45.0)
                .max(80.0);
        if row_top < self.ws_scroll_y {
            self.ws_scroll_y = row_top;
        } else if row_top + 24.0 > self.ws_scroll_y + view_h {
            self.ws_scroll_y = row_top + 24.0 - view_h;
        }
        let col_left = gm_worksheet::column_left(&self.snapshot.worksheet, col as usize);
        let col_right = gm_worksheet::column_left(&self.snapshot.worksheet, col as usize + 1);
        let view_w = self.canvas_width.max(100.0);
        if col_left < self.ws_scroll_x {
            self.ws_scroll_x = col_left;
        } else if col_right > self.ws_scroll_x + view_w {
            self.ws_scroll_x = col_right - view_w;
        }
        let max_y = (self.snapshot.worksheet.rows.len() as f32 * 24.0 - view_h).max(0.0);
        self.ws_scroll_y = self.ws_scroll_y.clamp(0.0, max_y);
        let content_w = gm_worksheet::column_left(
            &self.snapshot.worksheet,
            self.snapshot.worksheet.columns.len(),
        );
        let max_x = (content_w - view_w).max(0.0);
        self.ws_scroll_x = self.ws_scroll_x.clamp(0.0, max_x);
    }

    /// Scale that fits the paper to the available canvas: 70% × 80% in the
    /// normal workspace, and nearly the whole viewport in Maximize / Zen mode
    /// (keeping a slim top strip for the exit control).
    fn page_fit_scale(&self) -> f32 {
        let (paper_w, paper_h) = gm_figure::paper_size(self.active_figure());
        fit_page_scale(
            self.canvas_width,
            self.canvas_height,
            paper_w,
            paper_h,
            self.zen_mode,
        )
    }

    /// Page rectangle relative to the workspace canvas: (width, height, left, top).
    pub(crate) fn page_frame(&self) -> (f32, f32, f32, f32) {
        let (paper_w, paper_h) = gm_figure::paper_size(self.active_figure());
        page_frame(
            self.canvas_width,
            self.canvas_height,
            paper_w,
            paper_h,
            self.page_scale(),
            self.page_pan,
            self.zen_mode,
        )
    }

    /// Enter or leave Maximize / Zen figure view.
    pub(crate) fn toggle_zen(&mut self, cx: &mut Context<Self>) {
        if self.zen_mode {
            self.exit_zen();
        } else if self.workspace == Workspace::Figure
            && !self.show_welcome
            && !self.figures.is_empty()
        {
            self.zen_restore = Some(ZenRestore {
                inspector_open: self.inspector_open,
                selected_annotation: self.selected_annotation,
                zoom: self.zoom,
                pan: self.pan,
                page_zoom: self.page_zoom,
                page_pan: self.page_pan,
            });
            self.zen_mode = true;
            self.open_menu = None;
            self.export_open = false;
            self.modal = None;
            self.context_menu = None;
            self.quick_settings = None;
            self.color_picker = None;
            self.marker_picker = None;
            self.font_picker = None;
            self.dragging = None;
            self.range_drag = None;
            self.netcdf_modal = None;
            self.drag3d = None;
            self.pan_drag = None;
            self.page_pan_drag = None;
            self.legend_drag = None;
            self.zoom = 100;
            self.pan = (0.0, 0.0);
            self.page_zoom = 1.0;
            self.page_pan = (0.0, 0.0);
            self.status_message = Some("Zen figure — F11 or Esc to exit".into());
        } else {
            self.status_message = Some("Open a figure to use Maximize / Zen view".into());
        }
        cx.notify();
    }

    pub(crate) fn exit_zen(&mut self) {
        if !self.zen_mode {
            return;
        }
        self.zen_mode = false;
        self.pan_drag = None;
        self.page_pan_drag = None;
        self.dragging = None;
        self.legend_drag = None;
        if let Some(saved) = self.zen_restore.take() {
            self.inspector_open = saved.inspector_open;
            self.selected_annotation = saved.selected_annotation;
            self.zoom = saved.zoom;
            self.pan = saved.pan;
            self.page_zoom = saved.page_zoom;
            self.page_pan = saved.page_pan;
        }
        self.status_message = Some("Exited Zen figure view".into());
    }

    /// Effective on-screen page scale: auto-fit × user page zoom.
    fn page_scale(&self) -> f32 {
        self.page_zoom * self.page_fit_scale()
    }

    fn pointer_over_paper(&self, x: f32, y: f32) -> bool {
        let (paper_w, paper_h) = gm_figure::paper_size(self.active_figure());
        let z = self.page_scale();
        let w = paper_w * z;
        let h = paper_h * z;
        x >= self.paper_origin.0
            && x <= self.paper_origin.0 + w
            && y >= self.paper_origin.1
            && y <= self.paper_origin.1 + h
    }

    fn reset_page_view(&mut self) {
        self.page_zoom = 1.0;
        self.page_pan = (0.0, 0.0);
        self.page_pan_drag = None;
    }

    pub fn handle_key_down(
        &mut self,
        event: &KeyDownEvent,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let key = event.keystroke.key.as_str();
        let mods = event.keystroke.modifiers;
        let ch = event.keystroke.key_char.as_deref();
        if self.input_active {
            if self.modal.is_some() {
                if key == "escape" || key == "enter" || matches!(key, "tab" | "up" | "down") {
                    self.handle_modal_key(key, mods, ch, cx);
                }
                return;
            }
            if self.font_picker.is_some() {
                match key {
                    "escape" => {
                        self.font_picker = None;
                        cx.notify();
                    }
                    "enter" => {
                        self.pick_first_font();
                        cx.notify();
                    }
                    _ => {}
                }
                return;
            }
            if self.color_picker.is_some() {
                match key {
                    "escape" => {
                        self.color_picker = None;
                        cx.notify();
                    }
                    "enter" | "tab" => {
                        self.commit_color_picker(cx);
                        cx.notify();
                    }
                    _ => {}
                }
                return;
            }
            if self.annotation_editing.is_some() {
                match key {
                    "escape" => {
                        self.annotation_editing = None;
                        cx.notify();
                    }
                    "enter" | "tab" => self.commit_annotation_edit(cx),
                    _ => {}
                }
                return;
            }
            if self.editing.is_some() {
                match key {
                    "escape" => {
                        self.cancel_edit();
                        cx.notify();
                    }
                    "enter" | "tab" => {
                        self.handle_inline_key("enter", mods, ch, cx);
                    }
                    _ => {}
                }
                return;
            }
        }
        if self.modal.is_some() && self.handle_modal_key(key, mods, ch, cx) {
            return;
        }
        if self.editing.is_some() && self.handle_inline_key(key, mods, ch, cx) {
            return;
        }
        if let Some(buffer) = self.annotation_editing.as_mut() {
            match key {
                "escape" => {
                    self.annotation_editing = None;
                }
                "enter" => {
                    let text = buffer.trim().to_string();
                    if !text.is_empty() {
                        let fig = self.active_figure_mut();
                        fig.annotation.text = text.clone();
                        let ann = fig.annotation.clone();
                        if !self.mutate(
                            "graph.apply",
                            serde_json::json!({"fields": {"annotation": {"text": ann.text, "x": ann.x, "y": ann.y, "size": ann.size, "bold": ann.bold, "leader": ann.leader, "color": ann.color}}}),
                            "Edit annotation",
                            cx,
                        ) {
                            self.annotation_editing = None;
                            return;
                        }
                        self.mark_dirty();
                    }
                    self.annotation_editing = None;
                    self.status_message = Some("Annotation text committed".into());
                }
                "backspace" => {
                    buffer.pop();
                }
                "space" => buffer.push(' '),
                _ => {
                    if !mods.control && !mods.alt {
                        if let Some(ch) = ch {
                            if ch.chars().count() == 1 {
                                buffer.push_str(ch);
                            }
                        } else if key.chars().count() == 1 {
                            buffer.push_str(key);
                        }
                    }
                }
            }
            cx.notify();
            return;
        }
        if self.export_open && !(mods.platform || mods.control) {
            if key == "escape" {
                self.export_open = false;
                cx.notify();
                return;
            }
            if key == "enter" {
                self.export_figure(cx);
                return;
            }
        }
        if key == "escape" {
            if self.zen_mode && !self.export_open && self.modal.is_none() {
                self.exit_zen();
                cx.notify();
                return;
            }
            if self.workspace == Workspace::Analysis {
                self.cancel_pending_analysis(cx);
            }
            self.open_menu = None;
            self.quick_settings = None;
            self.color_picker = None;
            self.marker_picker = None;
            self.font_picker = None;
            self.export_open = false;
            self.annotation_editing = None;
            self.dragging = None;
            self.drag3d = None;
            self.pan_drag = None;
            self.page_pan_drag = None;
            self.space_held = false;
            cx.notify();
            return;
        }
        if self.open_menu.is_some() {
            if key == "k" && (mods.platform || mods.control) {
                let _ = window;
                self.open_menu = None;
                self.apply_act(Act::ShowCommandPalette, cx);
            }
            return;
        }
        if mods.platform || mods.control || mods.alt {
            let combo = crate::actions::canonical_combo(key, &mods);
            if let Some(action_id) = self.shortcut_action_for(&combo)
                && self.apply_shortcut_action(action_id, cx)
            {
                return;
            }
        }
        if mods.platform || mods.control {
            let handled = match key {
                "k" if self.shortcut_matches("tools.palette", "Ctrl+K") => {
                    if mods.shift {
                        self.apply_act(Act::ShowShortcuts, cx);
                    } else {
                        self.apply_act(Act::ShowCommandPalette, cx);
                    }
                    true
                }
                "s" => {
                    if mods.shift {
                        self.apply_act(Act::SaveProjectAs, cx);
                    } else if self.shortcut_matches("file.save", "Ctrl+S") {
                        self.apply_act(Act::SaveProject, cx);
                    } else {
                        return;
                    }
                    true
                }
                "o" if self.shortcut_matches("file.open", "Ctrl+O") => {
                    self.apply_act(Act::OpenProject, cx);
                    true
                }
                "n" | "c" if mods.alt => {
                    if self.workspace == Workspace::Worksheet && !self.show_welcome {
                        if key == "n" {
                            self.apply_act(Act::WorksheetAddRow, cx);
                        } else {
                            self.apply_act(Act::WorksheetAddColumn, cx);
                        }
                    }
                    true
                }
                "n" => {
                    self.apply_act(Act::NewProject, cx);
                    true
                }
                "e" if self.shortcut_matches("export.graph", "Ctrl+E") => {
                    self.apply_act(Act::OpenExport, cx);
                    true
                }
                "," if self.shortcut_matches("tools.preferences", "Ctrl+,") => {
                    self.apply_act(Act::ShowPreferences, cx);
                    true
                }
                "z" => {
                    if mods.shift {
                        if self.shortcut_matches("edit.redo", "Ctrl+Shift+Z") {
                            self.apply_act(Act::Redo, cx);
                        } else {
                            return;
                        }
                    } else if self.shortcut_matches("edit.undo", "Ctrl+Z") {
                        self.apply_act(Act::Undo, cx);
                    } else {
                        return;
                    }
                    true
                }
                "y" if self.shortcut_matches("edit.redo", "Ctrl+Y") => {
                    self.apply_act(Act::Redo, cx);
                    true
                }
                "x" => {
                    self.apply_act(Act::Cut, cx);
                    true
                }
                "c" => {
                    self.apply_act(Act::Copy, cx);
                    true
                }
                "v" => {
                    self.apply_act(Act::Paste, cx);
                    true
                }
                "f" => {
                    self.apply_act(Act::Workspace(Workspace::Explorer), cx);
                    true
                }
                "p" if mods.shift => {
                    self.apply_act(Act::ShowCommandPalette, cx);
                    true
                }
                "w" => {
                    if !self.figures.is_empty() {
                        self.apply_act(Act::CloseTab(self.active_tab), cx);
                    }
                    true
                }
                "1" => {
                    self.apply_act(Act::Workspace(Workspace::Figure), cx);
                    true
                }
                "2" => {
                    self.apply_act(Act::Workspace(Workspace::Worksheet), cx);
                    true
                }
                "3" => {
                    self.apply_act(Act::Workspace(Workspace::Explorer), cx);
                    true
                }
                "4" => {
                    self.apply_act(Act::Workspace(Workspace::Analysis), cx);
                    true
                }
                "5" => {
                    self.apply_act(Act::Workspace(Workspace::Console), cx);
                    true
                }
                "6" => {
                    self.apply_act(Act::Workspace(Workspace::Timeline), cx);
                    true
                }
                "0" if self.workspace == Workspace::Figure => {
                    self.apply_act(Act::ZoomFit, cx);
                    true
                }
                "=" | "+" if self.workspace == Workspace::Figure => {
                    self.apply_act(Act::ZoomIn, cx);
                    true
                }
                "-" if self.workspace == Workspace::Figure => {
                    self.apply_act(Act::ZoomOut, cx);
                    true
                }
                _ => false,
            };
            if handled {
                return;
            }
        }
        if key == "f1" {
            self.apply_act(Act::ShowShortcuts, cx);
            return;
        }
        if key == "f11" && !mods.control && !mods.alt && !mods.platform {
            self.apply_act(Act::ToggleZen, cx);
            return;
        }
        if key == "f2" && !mods.control && !mods.alt {
            if self.workspace == Workspace::Explorer || self.show_welcome {
                self.open_rename_modal();
                cx.notify();
                return;
            }
            if self.workspace == Workspace::Worksheet {
                self.handle_ui_action("ws.col_rename", window, cx);
                return;
            }
        }
        if key == "delete" || key == "backspace" {
            self.apply_act(Act::DeleteSelection, cx);
            return;
        }
        if self.workspace == Workspace::Worksheet
            && !self.show_welcome
            && self.editing.is_none()
            && self.modal.is_none()
            && !mods.control
            && !mods.alt
            && matches!(key, "left" | "right" | "up" | "down")
        {
            let ws = &self.snapshot.worksheet;
            let row = ws.selection.active_row;
            let col = ws.selection.active_col;
            let max_col = ws.columns.len().saturating_sub(1) as u32;
            let max_row = ws.rows.len().max(1) as u32;
            let (new_row, new_col) = match key {
                "left" => (row, col.saturating_sub(1)),
                "right" => (row, (col + 1).min(max_col)),
                "up" => (row.saturating_sub(1).max(1), col),
                "down" => ((row + 1).min(max_row), col),
                _ => (row, col),
            };
            if new_row != row || new_col != col {
                if mods.shift {
                    let sel = &mut self.snapshot.worksheet.selection;
                    let anchor_row = sel.row_start.max(1).min(max_row);
                    let anchor_col = sel.col_start.min(max_col);
                    sel.row_start = anchor_row.min(new_row);
                    sel.row_end = anchor_row.max(new_row);
                    sel.col_start = anchor_col.min(new_col);
                    sel.col_end = anchor_col.max(new_col);
                    sel.active_row = new_row;
                    sel.active_col = new_col;
                    sel.column_selection = false;
                    sel.selected_columns.clear();
                    let ws = &mut self.snapshot.worksheet;
                    ws.active_cell = format!(
                        "{}{}",
                        crate::actions::column_letter_pub(new_col as usize),
                        new_row
                    );
                    if let Some(r) = ws.rows.iter().find(|r| r.index == new_row)
                        && let Some(v) = r.cells.get(new_col as usize)
                    {
                        ws.formula_value = v.clone();
                        ws.formula_text = v.clone();
                    }
                    self.status_message = Some(format!(
                        "Range {}{}:{}{} selected",
                        crate::actions::column_letter_pub(anchor_col as usize),
                        anchor_row,
                        crate::actions::column_letter_pub(new_col as usize),
                        new_row
                    ));
                    let sel_copy = self.snapshot.worksheet.selection.clone();
                    let sheet = format!(
                        "{}/{}",
                        self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
                    );
                    self.view_sync(
                        "worksheet.select",
                        serde_json::json!({
                            "sheet": sheet,
                            "row_start": sel_copy.row_start,
                            "row_end": sel_copy.row_end,
                            "col_start": sel_copy.col_start,
                            "col_end": sel_copy.col_end,
                            "active_row": sel_copy.active_row,
                            "active_col": sel_copy.active_col,
                            "column_selection": sel_copy.column_selection,
                            "selected_columns": sel_copy.selected_columns,
                        }),
                    );
                    self.refresh_linked_selection_snapshot(cx);
                } else {
                    self.select_cell(new_row, new_col, cx);
                }
                self.ensure_worksheet_selection_visible(new_row, new_col);
            }
            return;
        }
        if self.workspace == Workspace::Worksheet
            && !self.show_welcome
            && !mods.control
            && !mods.alt
        {
            if key == "enter" {
                let row = self.snapshot.worksheet.selection.active_row;
                let col = self.snapshot.worksheet.selection.active_col;
                self.begin_edit_target(EditTarget::WorksheetCell(row, col));
                cx.notify();
                return;
            }
            let typed = ch
                .filter(|c| c.chars().count() == 1)
                .map(str::to_string)
                .or_else(|| {
                    if key.chars().count() == 1 && !mods.shift {
                        Some(key.to_string())
                    } else {
                        None
                    }
                });
            if let Some(typed) = typed {
                let row = self.snapshot.worksheet.selection.active_row;
                let col = self.snapshot.worksheet.selection.active_col;
                self.begin_edit_target(EditTarget::WorksheetCell(row, col));
                self.set_edit_text(typed);
                cx.notify();
                return;
            }
        }
        if self.workspace == Workspace::Console && !mods.control && !mods.alt {
            if key == "enter" {
                self.begin_console_input();
                cx.notify();
                return;
            }
            if (key == "up" || key == "down")
                && let Some(first) = self.snapshot.console.history.first()
            {
                self.snapshot.console.input = first.command.clone();
                self.update_console_suggestions();
                cx.notify();
                return;
            }
            let typed = ch
                .filter(|c| c.chars().count() == 1)
                .map(str::to_string)
                .or_else(|| {
                    if key.chars().count() == 1 && !mods.shift {
                        Some(key.to_string())
                    } else {
                        None
                    }
                });
            if let Some(typed) = typed {
                self.begin_console_input();
                let mut text = self.snapshot.console.input.clone();
                text.push_str(&typed);
                self.set_edit_text(text);
                self.snapshot.console.input = self
                    .editing
                    .as_ref()
                    .map(|e| e.text.clone())
                    .unwrap_or_default();
                cx.notify();
                return;
            }
        }
        if key == "space" && self.workspace == Workspace::Figure && !self.export_open {
            self.space_held = true;
            cx.notify();
            return;
        }
        if self.workspace == Workspace::Figure {
            if !mods.control && self.selected_annotation {
                let step = if mods.shift { 10.0 } else { 1.0 };
                match key {
                    "left" | "right" | "up" | "down" => {
                        let zoom = self.zoom as f64 / 100.0;
                        let page_zoom = self.page_scale() as f64;
                        let plot = gm_figure::FigureLayout::compute(self.active_figure()).plot;
                        let fig = self.active_figure_mut();
                        let dx = if key == "left" {
                            -step
                        } else if key == "right" {
                            step
                        } else {
                            0.0
                        };
                        let dy_screen = if key == "up" {
                            step
                        } else if key == "down" {
                            -step
                        } else {
                            0.0
                        };
                        let x_span = (fig.x_range[1] - fig.x_range[0]) / zoom;
                        let y_span = (fig.y_range[1] - fig.y_range[0]) / zoom;
                        fig.annotation.x += dx / page_zoom * x_span / plot.w as f64;
                        fig.annotation.y -= dy_screen / page_zoom * y_span / plot.h as f64;
                        self.status_message = Some(format!("Nudged annotation ({key})"));
                    }
                    "f2" | "enter" => {
                        self.push_undo();
                        self.annotation_editing =
                            Some(self.active_figure().annotation.text.clone());
                    }
                    _ => {}
                }
            } else if key == "f2" || key == "enter" {
                self.push_undo();
                self.annotation_editing = Some(self.active_figure().annotation.text.clone());
            }
            let _ = window;
        }
        cx.notify();
    }

    pub fn handle_key_up(
        &mut self,
        event: &KeyUpEvent,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if event.keystroke.key == "space" {
            self.space_held = false;
            cx.notify();
        }
    }

    pub fn handle_worksheet_scroll(
        &mut self,
        event: &ScrollWheelEvent,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if self.workspace != Workspace::Worksheet || self.show_welcome {
            return;
        }
        let (dx, dy) = match event.delta {
            ScrollDelta::Pixels(point) => (point.x.to_f64() as f32, point.y.to_f64() as f32),
            ScrollDelta::Lines(point) => (point.x * 36.0, point.y * 36.0),
        };
        if dx.abs() < 1e-6 && dy.abs() < 1e-6 {
            return;
        }
        let rows = self.snapshot.worksheet.rows.len() as f32;
        let view_h =
            (self.canvas_height + gm_ui::tokens::CANVAS_TAB_BAR - 44.0 - 44.0 - 28.0 - 32.0 - 45.0)
                .max(80.0);
        let max_y = (rows * 24.0 - view_h).max(0.0);
        self.ws_scroll_y = (self.ws_scroll_y - dy).clamp(0.0, max_y);
        let content_w = gm_worksheet::column_left(
            &self.snapshot.worksheet,
            self.snapshot.worksheet.columns.len(),
        );
        let view_w = self.canvas_width.max(100.0);
        let max_x = (content_w - view_w).max(0.0);
        self.ws_scroll_x = (self.ws_scroll_x - dx).clamp(0.0, max_x);
        cx.notify();
    }

    pub fn handle_scroll(
        &mut self,
        event: &ScrollWheelEvent,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if self.workspace != Workspace::Figure || self.export_open || !self.prefs.wheel_zoom {
            return;
        }
        let (delta, continuous) = match event.delta {
            ScrollDelta::Pixels(point) => (point.y.to_f64(), true),
            ScrollDelta::Lines(point) => (point.y as f64, false),
        };
        if delta.abs() < 1e-6 {
            return;
        }
        let step = if continuous {
            (delta.abs() * 0.08).clamp(1.0, 25.0)
        } else {
            (delta.abs() * 5.0).clamp(5.0, 50.0)
        }
        .round() as u32;
        let step = step.max(1);
        let scale = gm_ui::ui_scale();
        let pos = (
            event.position.x.to_f64() as f32 / scale,
            event.position.y.to_f64() as f32 / scale,
        );
        if self.pointer_over_3d_plot(pos.0, pos.1) {
            // 3D plots zoom the projected 3D scene instead of 2D data axes.
            let factor = if delta > 0.0 { 1.12 } else { 1.0 / 1.12 };
            let view = &mut self.active_figure_mut().view3d;
            view.zoom = (view.zoom * factor).clamp(0.15, 20.0);
            self.sync_view3d_to_bridge();
            self.mark_dirty();
            cx.notify();
            return;
        }
        if self.pointer_over_paper(pos.0, pos.1) {
            // Pointer over the white figure: zoom the data view inside the plot.
            if delta > 0.0 {
                self.zoom = (self.zoom + step).min(800);
            } else {
                self.zoom = self.zoom.saturating_sub(step).max(25);
            }
        } else {
            // Pointer over the black grid: zoom the entire page around the cursor.
            let old = self.page_zoom;
            let factor = 1.0 + step as f32 / 100.0;
            let new = if delta > 0.0 {
                (old * factor).min(4.0)
            } else {
                (old / factor).max(0.25)
            };
            if (new - old).abs() > 1e-4 {
                let fit = self.page_fit_scale();
                let (base_w, base_h) = gm_figure::paper_size(self.active_figure());
                let old_size = (base_w * fit * old, base_h * fit * old);
                self.page_pan =
                    anchored_page_zoom(self.paper_origin, old_size, self.page_pan, pos, new / old);
                self.page_zoom = new;
            }
        }
        cx.notify();
    }

    pub fn paper_mouse_down(
        &mut self,
        event: &MouseDownEvent,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        window.focus(&self.focus_handle);
        if self.export_open {
            return;
        }
        if let Some(edit) = self.editing.take() {
            self.commit_edit(edit, cx);
        }
        self.open_menu = None;
        self.context_menu = None;
        self.quick_settings = None;
        let scale = gm_ui::ui_scale();
        let start_win = (
            event.position.x.to_f64() as f32 / scale,
            event.position.y.to_f64() as f32 / scale,
        );
        let over_paper = self.pointer_over_paper(start_win.0, start_win.1);
        let over_3d = over_paper && self.pointer_over_3d_plot(start_win.0, start_win.1);
        if event.button == gpui::MouseButton::Middle && !over_3d {
            // Preserve 2D mouse behaviour: middle-click is only used by 3D pan.
            return;
        }
        if over_3d {
            let view = self.active_figure().view3d.clone();
            let middle = event.button == gpui::MouseButton::Middle;
            let panning =
                middle || event.modifiers.shift || self.space_held || self.active_tool == Tool::Pan;
            self.drag3d = Some(if panning {
                Drag3D::Pan {
                    start_win,
                    start_pan: (view.pan_x, view.pan_y),
                }
            } else {
                Drag3D::Rotate {
                    start_win,
                    start_azimuth: view.azimuth,
                    start_elevation: view.elevation,
                }
            });
            self.dragging = None;
            self.pan_drag = None;
            self.page_pan_drag = None;
            self.annotation_editing = None;
            self.selected_annotation = false;
            self.status_message = Some(if panning {
                "3D view pan — drag to move, scroll to zoom".into()
            } else {
                "3D view rotate — drag to rotate, Shift/right-drag pans, scroll zooms".into()
            });
            cx.notify();
            return;
        }
        if self.space_held || self.active_tool == Tool::Pan {
            if over_paper {
                self.pan_drag = Some((start_win, (self.pan.0 as f64, self.pan.1 as f64)));
            } else {
                self.page_pan_drag = Some((start_win, self.page_pan));
            }
            self.dragging = None;
            self.annotation_editing = None;
            self.selected_annotation = false;
            cx.notify();
            return;
        }
        if !over_paper {
            self.selected_annotation = false;
            self.annotation_editing = None;
            self.dragging = None;
            cx.notify();
            return;
        }
        let z = self.page_scale();
        let local_x = (start_win.0 - self.paper_origin.0) / z;
        let local_y = (start_win.1 - self.paper_origin.1) / z;
        let display = self.display_figure();
        let layout = gm_figure::FigureLayout::compute(&display);
        if self.active_tool == Tool::Text {
            let plot = layout.plot;
            let tx = ((local_x - plot.x) / plot.w).clamp(0.0, 1.0) as f64;
            let ty = ((plot.bottom() - local_y) / plot.h).clamp(0.0, 1.0) as f64;
            let x = display.x_range[0] + tx * (display.x_range[1] - display.x_range[0]);
            let y = display.y_range[0] + ty * (display.y_range[1] - display.y_range[0]);
            self.push_undo();
            self.selected_annotation = true;
            self.selected_plot = None;
            self.active_tool = Tool::Select;
            {
                let fig = self.active_figure_mut();
                fig.annotation.x = x;
                fig.annotation.y = y;
                fig.annotation.leader_x = x;
                fig.annotation.leader_y = y;
                if fig.annotation.text.trim().is_empty() {
                    fig.annotation.text = "Annotation".into();
                }
            }
            self.annotation_editing = Some(self.active_figure().annotation.text.clone());
            self.mark_dirty();
            self.status_message = Some("Annotation placed — type text, Enter commits".into());
            cx.notify();
            return;
        }
        if self.active_tool == Tool::Range {
            let mut hit_panel = None;
            for (pi, panel) in layout.panels.iter().enumerate() {
                if panel.plot.contains(local_x, local_y) {
                    hit_panel = Some((pi, panel.clone()));
                    break;
                }
            }
            if let Some((pi, panel)) = hit_panel {
                let tx = ((local_x - panel.plot.x) / panel.plot.w).clamp(0.0, 1.0) as f64;
                let ty = ((panel.plot.bottom() - local_y) / panel.plot.h).clamp(0.0, 1.0) as f64;
                let x = panel.x_range[0] + tx * (panel.x_range[1] - panel.x_range[0]);
                let y = panel.y_range[0] + ty * (panel.y_range[1] - panel.y_range[0]);
                self.selected_annotation = false;
                self.quick_settings = None;
                self.dragging = None;
                self.range_drag = Some(RangeDrag {
                    start_win,
                    start_data: (x, y),
                    current_data: (x, y),
                    panel: pi,
                    moved: false,
                });
                self.status_message = Some("Drag a range on the plot to select rows".into());
                cx.notify();
                return;
            }
        }
        if !self.active_figure().annotation.text.trim().is_empty()
            && layout.annotation.contains(local_x, local_y)
        {
            self.selected_annotation = true;
            if event.click_count >= 2 {
                self.push_undo();
                self.annotation_editing = Some(self.active_figure().annotation.text.clone());
            } else {
                self.push_undo();
                self.dragging = Some(DragState {
                    start_win,
                    start_ann: (
                        self.active_figure().annotation.x,
                        self.active_figure().annotation.y,
                    ),
                    moved: false,
                });
            }
        } else if self.active_figure().show_legend
            && !self.active_figure().legend.is_empty()
            && layout
                .panels
                .iter()
                .any(|p| p.legend.contains(local_x, local_y))
        {
            self.push_undo();
            self.selected_annotation = false;
            self.annotation_editing = None;
            self.dragging = None;
            let fig = self.active_figure();
            let (pw, ph) = gm_figure::paper_size(fig);
            let sx = (pw / gm_figure::PAPER_W).max(0.01);
            let sy = (ph / gm_figure::PAPER_H).max(0.01);
            let hit_panel = layout
                .panels
                .iter()
                .enumerate()
                .find(|(_, p)| p.legend.contains(local_x, local_y))
                .map(|(i, _)| i);
            let start_pos = hit_panel
                .and_then(|pi| layout.panels.get(pi))
                .map(|p| ((p.legend.x / sx) as f64, (p.legend.y / sy) as f64))
                .unwrap_or((fig.legend_x, fig.legend_y));
            self.legend_drag_panel = hit_panel;
            self.legend_drag = Some((start_win, start_pos));
        } else {
            self.selected_annotation = false;
            self.annotation_editing = None;
            if let Some(target) = quick_target_at(&display, &layout, local_x, local_y) {
                if let QuickTarget::PlotSeries(index) = target {
                    self.selected_plot = Some(index);
                } else {
                    self.selected_plot = None;
                }
                self.quick_settings = Some(QuickSettings {
                    x: start_win.0,
                    y: start_win.1,
                    target,
                    line_menu_open: false,
                    axis_style_menu_open: false,
                    tick_menu_open: false,
                });
            }
        }
        cx.notify();
    }

    pub fn paper_right_click(&mut self, event: &MouseDownEvent, cx: &mut Context<Self>) {
        if self.export_open || !self.has_graph() {
            return;
        }
        let scale = gm_ui::ui_scale();
        let win_x = event.position.x.to_f64() as f32 / scale;
        let win_y = event.position.y.to_f64() as f32 / scale;
        // Any right-click on the figure paper opens the axes menu. Restricting
        // it to a narrow strip around the spines made it easy to miss when
        // clicking tick labels, axis labels or the title area.
        if !self.pointer_over_paper(win_x, win_y) {
            return;
        }
        if self.pointer_over_3d_plot(win_x, win_y) {
            let view = self.active_figure().view3d.clone();
            self.context_menu = None;
            self.open_menu = None;
            self.quick_settings = None;
            self.drag3d = Some(Drag3D::Pan {
                start_win: (win_x, win_y),
                start_pan: (view.pan_x, view.pan_y),
            });
            self.status_message = Some("3D view pan — drag to move, scroll to zoom".into());
            cx.notify();
            return;
        }
        self.context_menu = None;
        self.open_menu = None;
        self.quick_settings = Some(QuickSettings {
            x: win_x,
            y: win_y,
            target: QuickTarget::Axes,
            line_menu_open: false,
            axis_style_menu_open: false,
            tick_menu_open: false,
        });
        cx.notify();
    }

    pub fn paper_mouse_move(&mut self, event: &MouseMoveEvent, cx: &mut Context<Self>) {
        if self.export_open {
            return;
        }
        let scale = gm_ui::ui_scale();
        let win_x = event.position.x.to_f64() as f32 / scale;
        let win_y = event.position.y.to_f64() as f32 / scale;
        if let Some(drag) = self.drag3d.clone() {
            let page_scale = self.page_scale().max(1e-3);
            match drag {
                Drag3D::Rotate {
                    start_win,
                    start_azimuth,
                    start_elevation,
                } => {
                    let dx = (win_x - start_win.0) / page_scale;
                    let dy = (win_y - start_win.1) / page_scale;
                    let view = &mut self.active_figure_mut().view3d;
                    view.azimuth = start_azimuth - dx as f64 * 0.5;
                    view.elevation = (start_elevation - dy as f64 * 0.5).clamp(-89.0, 89.0);
                }
                Drag3D::Pan {
                    start_win,
                    start_pan,
                } => {
                    let dx = (win_x - start_win.0) / page_scale;
                    let dy = (win_y - start_win.1) / page_scale;
                    let plot = gm_figure::FigureLayout::compute(self.active_figure()).plot;
                    let view = &mut self.active_figure_mut().view3d;
                    view.pan_x =
                        (start_pan.0 + dx as f64 / plot.w.max(1.0) as f64).clamp(-3.0, 3.0);
                    view.pan_y =
                        (start_pan.1 + dy as f64 / plot.h.max(1.0) as f64).clamp(-3.0, 3.0);
                }
            }
            cx.notify();
            return;
        }
        if let Some((start, start_pos)) = self.legend_drag {
            let page_scale = self.page_scale();
            let dx = (win_x - start.0) / page_scale;
            let dy = (win_y - start.1) / page_scale;
            let (pw, ph) = gm_figure::paper_size(self.active_figure());
            let sx = (pw / gm_figure::PAPER_W).max(0.01);
            let sy = (ph / gm_figure::PAPER_H).max(0.01);
            let layout = gm_figure::FigureLayout::compute(self.active_figure());
            let new_x = start_pos.0 + dx as f64 / sx as f64;
            let new_y = start_pos.1 + dy as f64 / sy as f64;
            if let Some(pi) = self.legend_drag_panel {
                let (w, h) = layout
                    .panels
                    .get(pi)
                    .map(|p| (p.legend.w, p.legend.h))
                    .unwrap_or((layout.legend.w, layout.legend.h));
                let max_x = (gm_figure::PAPER_W - w / sx).max(0.0) as f64;
                let max_y = (gm_figure::PAPER_H - h / sy).max(0.0) as f64;
                let fig = self.active_figure_mut();
                if let Some(panel) = fig.panels.get_mut(pi) {
                    panel.legend_x = Some(new_x.clamp(0.0, max_x));
                    panel.legend_y = Some(new_y.clamp(0.0, max_y));
                }
            } else {
                let max_x = (gm_figure::PAPER_W - layout.legend.w / sx).max(0.0) as f64;
                let max_y = (gm_figure::PAPER_H - layout.legend.h / sy).max(0.0) as f64;
                let fig = self.active_figure_mut();
                fig.legend_x = new_x.clamp(0.0, max_x);
                fig.legend_y = new_y.clamp(0.0, max_y);
            }
            cx.notify();
            return;
        }
        if let Some((start, start_pan)) = self.page_pan_drag {
            let dx = win_x - start.0;
            let dy = win_y - start.1;
            self.page_pan = (start_pan.0 + dx, start_pan.1 + dy);
            cx.notify();
            return;
        }
        if let Some((start, start_pan)) = self.pan_drag {
            let page_scale = self.page_scale();
            let dx = (win_x - start.0) / page_scale;
            let dy = (win_y - start.1) / page_scale;
            self.pan = (start_pan.0 as f32 + dx, start_pan.1 as f32 + dy);
            cx.notify();
            return;
        }
        if let Some(drag) = self.range_drag.clone() {
            let z = self.page_scale();
            let local_x = (win_x - self.paper_origin.0) / z;
            let local_y = (win_y - self.paper_origin.1) / z;
            let display = self.display_figure();
            let layout = gm_figure::FigureLayout::compute(&display);
            let panel = layout
                .panels
                .get(drag.panel)
                .cloned()
                .unwrap_or_else(|| layout.panels[0].clone());
            let tx = ((local_x - panel.plot.x) / panel.plot.w).clamp(0.0, 1.0) as f64;
            let ty = ((panel.plot.bottom() - local_y) / panel.plot.h).clamp(0.0, 1.0) as f64;
            let x = panel.x_range[0] + tx * (panel.x_range[1] - panel.x_range[0]);
            let y = panel.y_range[0] + ty * (panel.y_range[1] - panel.y_range[0]);
            let moved = drag.moved
                || (win_x - drag.start_win.0).abs() > 2.0
                || (win_y - drag.start_win.1).abs() > 2.0;
            self.range_drag = Some(RangeDrag {
                current_data: (x, y),
                moved,
                ..drag
            });
            // Live local highlight while dragging.
            let fig = self.active_figure_mut();
            fig.selection.active = true;
            fig.selection.x_min = drag.start_data.0.min(x);
            fig.selection.x_max = drag.start_data.0.max(x);
            fig.selection.y_min = drag.start_data.1.min(y);
            fig.selection.y_max = drag.start_data.1.max(y);
            cx.notify();
            return;
        }
        if let Some(drag) = self.dragging.clone() {
            let dx = win_x - drag.start_win.0;
            let dy = win_y - drag.start_win.1;
            let zoom = self.zoom as f64 / 100.0;
            let page_zoom = self.page_scale() as f64;
            let plot = gm_figure::FigureLayout::compute(self.active_figure()).plot;
            let fig = self.active_figure_mut();
            let (x0, x1) = (fig.x_range[0], fig.x_range[1]);
            let (y0, y1) = (fig.y_range[0], fig.y_range[1]);
            fig.annotation.x =
                drag.start_ann.0 + dx as f64 / page_zoom * ((x1 - x0) / zoom) / plot.w as f64;
            fig.annotation.y =
                drag.start_ann.1 - dy as f64 / page_zoom * ((y1 - y0) / zoom) / plot.h as f64;
            self.dragging = Some(DragState {
                moved: drag.moved || dx.abs() > 0.5 || dy.abs() > 0.5,
                ..drag
            });
        } else if self.show_readout {
            if !self.pointer_over_paper(win_x, win_y) {
                self.active_figure_mut().hover.active = false;
                cx.notify();
                return;
            }
            let z = self.page_scale();
            let local_x = (win_x - self.paper_origin.0) / z;
            let local_y = (win_y - self.paper_origin.1) / z;
            let display = self.display_figure();
            let plot = gm_figure::FigureLayout::compute(&display).plot;
            if local_x >= plot.x
                && local_x <= plot.right()
                && local_y >= plot.y
                && local_y <= plot.bottom()
            {
                let tx = ((local_x - plot.x) / plot.w) as f64;
                let ty = ((plot.bottom() - local_y) / plot.h) as f64;
                let x = display.x_range[0] + tx * (display.x_range[1] - display.x_range[0]);
                let mut y = display.y_range[0] + ty * (display.y_range[1] - display.y_range[0]);
                if let Some(signal) = display.plots.first()
                    && let Some(sampled) = gm_figure::sample_series(&signal.points, x)
                {
                    y = sampled;
                }
                let fig = self.active_figure_mut();
                fig.hover.active = true;
                fig.hover.x = x;
                fig.hover.y = y;
                fig.hover.x_text = format!("{x:.2} s");
                fig.hover.y_text = format!("y = {y:.3} a.u.");
                fig.hover.delta = y;
                fig.hover.delta_text = format!("Δ from baseline {:+0.3}", y);
            } else {
                self.active_figure_mut().hover.active = false;
            }
        }
        cx.notify();
    }

    pub fn paper_mouse_up(&mut self, _event: &MouseUpEvent, cx: &mut Context<Self>) {
        if let Some(drag) = self.range_drag.take() {
            if drag.moved {
                self.commit_range_selection(drag, cx);
            } else {
                self.status_message =
                    Some("Range tool: drag across the plot to select rows".into());
                cx.notify();
            }
            return;
        }
        if self.drag3d.take().is_some() {
            if self.sync_view3d_to_bridge() {
                self.mark_dirty();
                self.status_message = Some(
                    "3D view updated — drag rotates, Shift/right-drag pans, scroll zooms".into(),
                );
            }
            cx.notify();
            return;
        }
        if self.legend_drag.take().is_some() {
            let dragged_panel = self.legend_drag_panel.take();
            if let Some(pi) = dragged_panel {
                let (x, y) = self
                    .active_figure()
                    .panels
                    .get(pi)
                    .and_then(|p| p.legend_x.zip(p.legend_y))
                    .unwrap_or((486.0, 88.0));
                if self.mutate(
                    "graph.apply",
                    serde_json::json!({"layer": pi, "fields": {"legend_x": x, "legend_y": y}}),
                    "Move legend",
                    cx,
                ) {
                    self.mark_dirty();
                    self.status_message =
                        Some("Legend repositioned — drag it on the figure to move".into());
                }
            } else {
                let (x, y) = {
                    let fig = self.active_figure();
                    (fig.legend_x, fig.legend_y)
                };
                if self.mutate(
                    "graph.apply",
                    serde_json::json!({"fields": {"legend_x": x, "legend_y": y}}),
                    "Move legend",
                    cx,
                ) {
                    self.mark_dirty();
                    self.status_message =
                        Some("Legend repositioned — drag it on the figure to move".into());
                }
            }
        }
        if self.page_pan_drag.take().is_some() {
            self.status_message = Some("Figure page panned — Fit (⌘0) resets view".into());
        }
        if self.pan_drag.take().is_some() {
            self.status_message = Some("Figure view panned — Fit (⌘0) resets view".into());
        }
        if let Some(drag) = self.dragging.take()
            && drag.moved
        {
            let ann = self.active_figure().annotation.clone();
            if self.mutate(
                    "graph.apply",
                    serde_json::json!({"fields": {"annotation": {"text": ann.text, "x": ann.x, "y": ann.y, "size": ann.size, "bold": ann.bold, "leader": ann.leader, "color": ann.color}}}),
                    "Move annotation",
                    cx,
                ) {
                    self.mark_dirty();
                    self.status_message = Some("Annotation moved — layout override committed".into());
                }
        }
        cx.notify();
    }
}

impl Render for GraphMatrixApp {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        gm_ui::set_ui_zoom_percent(self.prefs.ui_zoom);
        gm_ui::set_high_contrast(self.prefs.high_contrast);
        gm_ui::set_reduced_motion(self.prefs.reduced_motion);
        let scale = gm_ui::ui_scale();
        let th = self.theme();
        gm_ui::sync_component_theme(th, cx);
        self.sync_text_input(window, cx);
        let vp = window.viewport_size();
        let zen = self.zen_mode;
        let nav_w = if zen { 0.0 } else { NAV };
        let inspector_w = if self.show_welcome || zen {
            0.0
        } else if matches!(self.workspace, Workspace::Figure | Workspace::Worksheet)
            && !self.inspector_open
        {
            gm_ui::tokens::INSPECTOR_RAIL
        } else {
            gm_ui::tokens::INSPECTOR
        };
        let workspace_w = vp.width.to_f64() as f32 / scale - nav_w - inspector_w;
        self.canvas_width = workspace_w;
        let banner_h = if self.connection_error.is_some() {
            36.0
        } else if self.demo_mode && self.bridge.is_none() {
            30.0
        } else {
            0.0
        };
        let vh = vp.height.to_f64() as f32 / scale;
        let chrome_h = if zen {
            0.0
        } else {
            gm_ui::tokens::MENU_BAR
                + gm_ui::tokens::TOOLBAR
                + gm_ui::tokens::CANVAS_TAB_BAR
                + gm_ui::tokens::STATUS_BAR
        };
        self.canvas_height = (vh - banner_h - chrome_h).max(80.0);
        let (_page_w, _page_h, page_left, page_top) = self.page_frame();
        let top_chrome = if zen {
            0.0
        } else {
            gm_ui::tokens::MENU_BAR + gm_ui::tokens::TOOLBAR + gm_ui::tokens::CANVAS_TAB_BAR
        };
        self.paper_origin = (nav_w + page_left, banner_h + top_chrome + page_top);

        let mut root = div()
            .id("gm-app-root")
            .relative()
            .size_full()
            .flex()
            .flex_col()
            .bg(th.bg_base())
            .text_color(th.text_primary())
            .font_family(FONT_SANS)
            .track_focus(&self.focus_handle)
            .on_key_down(cx.listener(Self::handle_key_down))
            .on_key_up(cx.listener(Self::handle_key_up))
            .on_mouse_up(
                gpui::MouseButton::Left,
                cx.listener(|this, _: &gpui::MouseUpEvent, _window, _cx| {
                    this.opacity_drag = false;
                    this.fill_opacity_drag = false;
                }),
            );
        if !zen {
            root = root.child(self.render_menu_bar(cx));
        }
        if self.connection_error.is_some() {
            root = root.child(self.render_connection_banner(cx));
        } else if self.demo_mode && self.bridge.is_none() {
            root = root.child(self.render_demo_banner());
        }
        if !zen {
            root = root.child(self.render_toolbar(cx));
        }
        root = root.child(self.render_workspace(window, cx));
        if !zen {
            root = root.child(self.render_status_bar());
        }

        if self.open_menu.is_some() {
            root = root.child(self.render_menu_overlay(cx));
        }
        if self.export_open {
            root = root.child(self.render_export_overlay(cx));
        }
        if self.modal.is_some() {
            root = root.child(self.render_modal_overlay(cx));
        }
        if self.netcdf_modal.is_some() {
            root = root.child(self.render_netcdf_overlay(cx));
        }
        if self.context_menu.is_some() {
            root = root.child(self.render_context_overlay(window, cx));
        }
        if self.quick_settings.is_some() {
            root = root.child(self.render_quick_settings_overlay(window, cx));
        }
        if self.color_picker.is_some() {
            root = root.child(self.render_color_picker_overlay(window, cx));
        }
        if self.marker_picker.is_some() {
            root = root.child(self.render_marker_picker_overlay(window, cx));
        }
        if self.font_picker.is_some() {
            root = root.child(self.render_font_picker_overlay(window, cx));
        }
        if let Some((message, is_error)) = self.toast.clone() {
            root = root.child(self.render_toast_overlay(message, is_error, cx));
        }
        root
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn page_zoom_keeps_cursor_anchor_fixed() {
        let origin = (344.0, 264.0);
        let old_zoom = 1.0;
        let new_zoom = 1.1;
        let old_size = (gm_figure::PAPER_W * old_zoom, gm_figure::PAPER_H * old_zoom);
        let old_pan = (0.0, 0.0);
        let cursor = (1200.0, 700.0);
        let new_pan = anchored_page_zoom(origin, old_size, old_pan, cursor, new_zoom / old_zoom);
        let old_center = (
            origin.0 + gm_figure::PAPER_W * 0.5,
            origin.1 + gm_figure::PAPER_H * 0.5,
        );
        // A base-page point under the cursor before zoom stays under it after.
        let base = (
            (cursor.0 - origin.0) / old_zoom,
            (cursor.1 - origin.1) / old_zoom,
        );
        let anchor = (old_center.0 - old_pan.0, old_center.1 - old_pan.1);
        let new_center = (anchor.0 + new_pan.0, anchor.1 + new_pan.1);
        let new_origin = (
            new_center.0 - gm_figure::PAPER_W * new_zoom * 0.5,
            new_center.1 - gm_figure::PAPER_H * new_zoom * 0.5,
        );
        let projected = (
            new_origin.0 + base.0 * new_zoom,
            new_origin.1 + base.1 * new_zoom,
        );
        assert!((projected.0 - cursor.0).abs() < 1e-3);
        assert!((projected.1 - cursor.1).abs() < 1e-3);
    }

    #[test]
    fn toggling_log_back_restores_linear_limits() {
        let mut scale = "Linear".to_string();
        let mut range = [0.0, 10.0];
        let mut saved = None;
        toggle_axis_scale(&mut scale, &mut range, &mut saved);
        assert_eq!(scale, "Log");
        assert!(range[0] > 0.0);
        toggle_axis_scale(&mut scale, &mut range, &mut saved);
        assert_eq!(scale, "Linear");
        assert_eq!(range, [0.0, 10.0]);
    }

    #[test]
    fn quick_targets_hit_axis_ticks_labels_and_series() {
        let snap = gm_bridge::demo_snapshot();
        let fig = &snap.figure;
        let layout = gm_figure::FigureLayout::compute(fig);
        let plot = layout.plot;
        assert_eq!(
            quick_target_at(fig, &layout, plot.x + 10.0, plot.bottom() + 15.0),
            Some(QuickTarget::XTicks)
        );
        assert_eq!(
            quick_target_at(fig, &layout, plot.x - 20.0, plot.y + 20.0),
            Some(QuickTarget::YTicks)
        );
        assert_eq!(
            quick_target_at(fig, &layout, plot.x + 50.0, layout.x_label.y + 2.0),
            Some(QuickTarget::XLabel)
        );
        assert_eq!(
            quick_target_at(fig, &layout, layout.title.x + 100.0, layout.title.y + 4.0),
            Some(QuickTarget::Title)
        );
        let signal = &fig.plots[0];
        let (sx, sy) = layout.map(signal.points[0][0], signal.points[0][1]);
        assert_eq!(
            quick_target_at(fig, &layout, sx + 2.0, sy + 2.0),
            Some(QuickTarget::PlotSeries(0))
        );
    }

    #[test]
    fn zen_page_fills_1500x950_and_1600x970_without_distortion() {
        let (paper_w, paper_h) = (660.0_f32, 440.0_f32);
        for (canvas_w, canvas_h) in [(1500.0_f32, 950.0_f32), (1600.0_f32, 970.0_f32)] {
            let z = fit_page_scale(canvas_w, canvas_h, paper_w, paper_h, true);
            let (page_w, page_h, left, top) =
                page_frame(canvas_w, canvas_h, paper_w, paper_h, z, (0.0, 0.0), true);
            assert!((page_w / page_h - paper_w / paper_h).abs() < 1e-4);
            assert!(page_w <= canvas_w && page_h <= canvas_h);
            let fill_w = page_w / canvas_w;
            let fill_h = page_h / canvas_h;
            assert!(
                fill_w.max(fill_h) > 0.94,
                "paper too small: {fill_w} / {fill_h}"
            );
            assert!(top >= 36.0, "paper must stay clear of the exit control");
            assert!(left >= 0.0 && top >= 0.0);
        }
        // 200% UI zoom halves the design-space viewport; the paper still fits.
        let z = fit_page_scale(750.0, 475.0, paper_w, paper_h, true);
        let (page_w, page_h, _, _) =
            page_frame(750.0, 475.0, paper_w, paper_h, z, (0.0, 0.0), true);
        assert!(page_w <= 750.0 && page_h <= 475.0);
        assert!((page_w / page_h - paper_w / paper_h).abs() < 1e-4);
        assert!(page_h / (475.0 - 52.0) > 0.99);
    }

    #[test]
    fn zen_shortcut_is_registered_and_parseable() {
        assert!(
            crate::actions::shortcut_defaults()
                .iter()
                .any(|(id, keys)| {
                    *id == "view.zen"
                        && keys.iter().any(|k| k == "F11")
                        && keys.iter().any(|k| k == "Ctrl+Shift+M")
                })
        );
        assert!(matches!(
            crate::actions_ui::parse_act_name("toggle_zen", &serde_json::json!({})),
            Some(Act::ToggleZen)
        ));
    }

    #[test]
    fn combined_zoom_percent_multiplies_page_and_data_view() {
        // Mirrors display_zoom_percent without constructing a window context.
        let zoom = 200u32;
        let page = 1.5f32;
        assert_eq!(((zoom as f32 / 100.0) * page * 100.0).round() as u32, 300);
    }
    #[test]
    fn canvas_theme_is_independent_of_chrome_theme() {
        assert!(!canvas_theme_light("classic-dark", true));
        assert!(canvas_theme_light("classic-light", false));
        assert!(canvas_theme_light("classic-light", false));
        assert!(canvas_theme_light("", true));
        assert!(!canvas_theme_light("", false));
    }
    #[test]
    fn default_graph_names_are_detected() {
        assert!(is_default_graph_name("Graph 2"));
        assert!(is_default_graph_name("Graph2"));
        assert!(!is_default_graph_name("Haze spectrum"));
        assert!(!is_default_graph_name("Graph 2b"));
        assert!(!is_default_graph_name("Graph"));
    }
}
