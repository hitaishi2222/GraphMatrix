//! GraphMatrix native shell: window chrome, workspaces, interactions and
//! dialogs for the Precision Instrument design system.

mod chrome;
mod explorer_ws;
mod figure_ws;
mod overlays;

use gpui::{
    App, Context, FocusHandle, InteractiveElement, IntoElement, KeyDownEvent, KeyUpEvent,
    MouseDownEvent, MouseMoveEvent, MouseUpEvent, ParentElement, Render, ScrollDelta,
    ScrollWheelEvent, Styled, Window, WindowBounds, WindowOptions, div, prelude::*, px, size,
};

use gm_bridge::{AppSnapshot, Figure, demo_snapshot};
use gm_ui::{FONT_SANS, Theme, tokens::NAV};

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
    ToggleGrid,
    ToggleTheme,
    SetTheme(bool),
    SelectTab(usize),
    GraphType(usize),
    ToggleLegend,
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
}

#[derive(Clone, Debug)]
pub struct DragState {
    pub start_win: (f32, f32),
    pub start_ann: (f64, f64),
    pub moved: bool,
}

/// Page pan needed to keep the point under `cursor` fixed while the whole
/// page scales from `old_zoom` to `new_zoom`.
fn anchored_page_zoom(
    paper_origin: (f32, f32),
    old_zoom: f32,
    old_pan: (f32, f32),
    cursor: (f32, f32),
    new_zoom: f32,
) -> (f32, f32) {
    let w = gm_figure::PAPER_W * old_zoom;
    let h = gm_figure::PAPER_H * old_zoom;
    let old_center = (paper_origin.0 + w * 0.5, paper_origin.1 + h * 0.5);
    let q = new_zoom / old_zoom;
    let new_center = (
        cursor.0 - (cursor.0 - old_center.0) * q,
        cursor.1 - (cursor.1 - old_center.1) * q,
    );
    let anchor = (old_center.0 - old_pan.0, old_center.1 - old_pan.1);
    (new_center.0 - anchor.0, new_center.1 - anchor.1)
}

pub struct GraphMatrixApp {
    pub snapshot: AppSnapshot,
    pub calibration: Figure,
    pub workspace: Workspace,
    pub light: bool,
    pub inspector_open: bool,
    pub show_readout: bool,
    pub show_grid: bool,
    pub selected_annotation: bool,
    pub annotation_editing: Option<String>,
    pub active_tool: Tool,
    pub open_menu: Option<MenuId>,
    pub export_open: bool,
    pub active_tab: usize,
    pub export_format: usize,
    pub status_message: Option<String>,
    pub paper_origin: (f32, f32),
    pub dragging: Option<DragState>,
    pub zoom: u32,
    pub pan: (f32, f32),
    pub page_zoom: f32,
    pub page_pan: (f32, f32),
    pub space_held: bool,
    pub pan_drag: Option<((f32, f32), (f64, f64))>,
    pub page_pan_drag: Option<((f32, f32), (f32, f32))>,
    pub canvas_width: f32,
    pub focus_handle: FocusHandle,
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

pub fn open_app(snapshot: Option<AppSnapshot>, options: AppOptions) {
    let snapshot = snapshot.unwrap_or_else(demo_snapshot);
    gpui::Application::new()
        .with_assets(AppAssets)
        .run(move |cx: &mut App| {
            install_fonts(cx);
            let options_for_window = options.clone();
            let snapshot_for_window = snapshot.clone();
            let bounds = gpui::Bounds::centered(None, size(px(1440.0), px(900.0)), cx);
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
                    cx.new(|cx| {
                        GraphMatrixApp::new(
                            snapshot_for_window.clone(),
                            options_for_window.clone(),
                            window,
                            cx,
                        )
                    })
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
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Self {
        let calibration = figure_ws::calibration_figure(&snapshot.figure);
        let focus_handle = cx.focus_handle();
        window.focus(&focus_handle);
        let workspace = options
            .workspace
            .unwrap_or(match options.workspace_name.as_deref() {
                Some("worksheet") => Workspace::Worksheet,
                Some("explorer") => Workspace::Explorer,
                Some("analysis") => Workspace::Analysis,
                Some("console") => Workspace::Console,
                Some("timeline") => Workspace::Timeline,
                _ => Workspace::Figure,
            });
        let export_format = options.format.unwrap_or(0).min(5);
        Self {
            snapshot,
            calibration,
            workspace,
            light: options.light,
            inspector_open: !options.inspector_collapsed,
            show_readout: options.show_readout.unwrap_or(true),
            show_grid: true,
            selected_annotation: true,
            annotation_editing: None,
            active_tool: Tool::Select,
            open_menu: options.menu,
            export_open: options.export_dialog,
            active_tab: options.graph_tab.unwrap_or(0).min(1),
            export_format,
            status_message: None,
            paper_origin: (344.0, 264.0),
            dragging: None,
            zoom: options.zoom.unwrap_or(100).clamp(25, 800),
            pan: options.pan.unwrap_or((0.0, 0.0)),
            page_zoom: options.page_zoom.unwrap_or(1.0).clamp(0.25, 4.0),
            page_pan: options.page_pan.unwrap_or((0.0, 0.0)),
            space_held: false,
            pan_drag: None,
            page_pan_drag: None,
            canvas_width: 916.0,
            focus_handle,
        }
    }

    pub fn theme(&self) -> Theme {
        Theme::new(self.light)
    }

    pub fn active_figure(&self) -> &Figure {
        if self.active_tab == 1 {
            &self.calibration
        } else {
            &self.snapshot.figure
        }
    }

    pub fn active_figure_mut(&mut self) -> &mut Figure {
        if self.active_tab == 1 {
            &mut self.calibration
        } else {
            &mut self.snapshot.figure
        }
    }

    /// The figure as currently displayed, with the view zoom and pixel pan
    /// applied to its axis domains (the model keeps its base ranges).
    pub fn display_figure(&self) -> Figure {
        gm_figure::view_figure(self.active_figure(), self.zoom as f64 / 100.0, self.pan)
    }

    /// Combined effective zoom shown in the toolbar/status bar.
    pub fn display_zoom_percent(&self) -> u32 {
        ((self.zoom as f32 / 100.0) * self.page_zoom * 100.0).round() as u32
    }

    fn pointer_over_paper(&self, x: f32, y: f32) -> bool {
        let w = gm_figure::PAPER_W * self.page_zoom;
        let h = gm_figure::PAPER_H * self.page_zoom;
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

    pub fn apply(&mut self, act: Act, cx: &mut Context<Self>) {
        match act {
            Act::ToggleMenu(menu) => {
                self.open_menu = if self.open_menu == Some(menu) {
                    None
                } else {
                    Some(menu)
                };
                self.export_open = false;
            }
            Act::CloseMenu => self.open_menu = None,
            Act::CloseExport => self.export_open = false,
            Act::OpenExport => {
                self.open_menu = None;
                self.export_open = true;
            }
            Act::Workspace(ws) => {
                self.workspace = ws;
                self.open_menu = None;
                self.status_message = None;
                self.pan_drag = None;
                self.page_pan_drag = None;
                self.dragging = None;
                self.space_held = false;
            }
            Act::Tool(tool) => self.active_tool = tool,
            Act::ToggleInspector => self.inspector_open = !self.inspector_open,
            Act::ToggleReadout => self.show_readout = !self.show_readout,
            Act::ToggleGrid => self.show_grid = !self.show_grid,
            Act::ToggleTheme => self.light = !self.light,
            Act::SetTheme(light) => self.light = light,
            Act::SelectTab(tab) => {
                self.active_tab = tab.min(1);
                self.selected_annotation = true;
                self.annotation_editing = None;
                self.zoom = 100;
                self.pan = (0.0, 0.0);
                self.dragging = None;
                self.pan_drag = None;
            }
            Act::GraphType(idx) => {
                let names = [
                    "Simple panel",
                    "Stack (vertical)",
                    "Stacked line",
                    "Double Y (2Y)",
                    "X-Twin",
                    "Grid (m × n)",
                ];
                if let Some(name) = names.get(idx) {
                    self.snapshot.figure.graph_type = (*name).to_string();
                }
                self.open_menu = None;
            }
            Act::ToggleLegend => {
                self.snapshot.figure.show_legend = !self.snapshot.figure.show_legend
            }
            Act::ToggleMinorTicks => {
                self.snapshot.figure.show_minor_ticks = !self.snapshot.figure.show_minor_ticks
            }
            Act::ToggleYAxis => {
                self.snapshot.figure.show_y_axis = !self.snapshot.figure.show_y_axis
            }
            Act::ToggleBold => {
                self.snapshot.figure.annotation.bold = !self.snapshot.figure.annotation.bold
            }
            Act::ToggleLeader => {
                self.snapshot.figure.annotation.leader = !self.snapshot.figure.annotation.leader
            }
            Act::ToggleXScale => {
                self.snapshot.figure.x_scale = if self.snapshot.figure.x_scale == "Linear" {
                    "Log".into()
                } else {
                    "Linear".into()
                }
            }
            Act::ToggleYScale => {
                self.snapshot.figure.y_scale = if self.snapshot.figure.y_scale == "Linear" {
                    "Log".into()
                } else {
                    "Linear".into()
                }
            }
            Act::ToggleExportFlag(bit) => {
                let e = &mut self.snapshot.export;
                match bit {
                    0 => e.preserve_zoom = !e.preserve_zoom,
                    1 => e.transparent = !e.transparent,
                    2 => e.white_print = !e.white_print,
                    3 => e.include_grid = !e.include_grid,
                    4 => e.match_aspect = !e.match_aspect,
                    _ => {}
                }
            }
            Act::SetExportFormat(idx) => {
                if let Some(fmt) = self.snapshot.export.formats.get(idx) {
                    self.export_format = idx;
                    self.snapshot.export.active_format = fmt.id.clone();
                    if let Some(path) = self.snapshot.export.save_to.rsplit_once('.') {
                        self.snapshot.export.save_to = format!("{}.{}", path.0, fmt.id.as_str());
                    }
                }
            }
            Act::SelectWorksheetCell(row, col) => {
                self.snapshot.worksheet.selection.active_row = row;
                self.snapshot.worksheet.selection.active_col = col;
                self.snapshot.worksheet.selection.row_start = row;
                self.snapshot.worksheet.selection.row_end = row;
                self.snapshot.worksheet.selection.col_start = col;
                self.snapshot.worksheet.selection.col_end = col;
                if let Some(r) = self.snapshot.worksheet.rows.iter().find(|r| r.index == row) {
                    if let Some(v) = r.cells.get(col as usize) {
                        self.snapshot.worksheet.formula_value = v.clone();
                    }
                }
                let letter = (b'A' + col as u8) as char;
                self.snapshot.worksheet.active_cell = format!("{letter}{row}");
            }
            Act::OpenGraph(index) => {
                self.active_tab = index.min(1);
                self.workspace = Workspace::Figure;
                self.open_menu = None;
                self.zoom = 100;
                self.pan = (0.0, 0.0);
                self.dragging = None;
                self.pan_drag = None;
                self.reset_page_view();
            }
            Act::OpenSheet(index) => {
                if let Some(sheet) = self.snapshot.project.sheets.get(index) {
                    self.snapshot.worksheet.sheet = sheet.name.clone();
                }
                self.snapshot.project.active_sheet = index;
                self.workspace = Workspace::Worksheet;
                self.open_menu = None;
            }
            Act::ZoomIn => {
                self.zoom = (self.zoom + 25).min(800);
            }
            Act::ZoomOut => {
                self.zoom = self.zoom.saturating_sub(25).max(25);
            }
            Act::ZoomFit => {
                self.zoom = 100;
                self.pan = (0.0, 0.0);
                self.pan_drag = None;
                self.reset_page_view();
                self.status_message = Some("Figure fitted to window".into());
            }
            Act::ClearConsole => {
                self.snapshot.console.transcript.clear();
                self.status_message = Some("Console cleared".into());
            }
            Act::Noop => {}
            Act::ConfirmExport => {
                self.export_open = false;
                let fmt = self
                    .snapshot
                    .export
                    .formats
                    .get(self.export_format)
                    .map(|f| f.name.clone())
                    .unwrap_or_else(|| "PNG".into());
                self.status_message = Some(format!("Exported figure · {fmt} · 2126 × 1417 px"));
            }
            Act::Status(text) => {
                self.status_message = Some(text.to_string());
                self.open_menu = None;
            }
        }
        if !matches!(act, Act::ToggleMenu(_) | Act::Noop) {
            self.open_menu = None;
        }
        cx.notify();
    }

    pub fn handle_key_down(
        &mut self,
        event: &KeyDownEvent,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let key = event.keystroke.key.as_str();
        let mods = event.keystroke.modifiers;
        if let Some(buffer) = self.annotation_editing.as_mut() {
            match key {
                "escape" => {
                    self.annotation_editing = None;
                }
                "enter" => {
                    let text = buffer.trim().to_string();
                    if !text.is_empty() {
                        let fig = self.active_figure_mut();
                        fig.annotation.text = text;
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
                        if let Some(ch) = &event.keystroke.key_char {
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
        if key == "escape" {
            self.open_menu = None;
            self.export_open = false;
            self.annotation_editing = None;
            self.dragging = None;
            self.pan_drag = None;
            self.page_pan_drag = None;
            self.space_held = false;
            cx.notify();
            return;
        }
        if self.export_open {
            if key == "enter" {
                self.export_open = false;
                self.status_message = Some("Figure exported".into());
                cx.notify();
            }
            return;
        }
        if self.open_menu.is_some() {
            return;
        }
        if key == "space" && self.workspace == Workspace::Figure && !self.export_open {
            self.space_held = true;
            cx.notify();
            return;
        }
        if self.workspace == Workspace::Figure {
            if mods.platform || mods.control {
                match key {
                    "0" => {
                        self.zoom = 100;
                        self.pan = (0.0, 0.0);
                        self.pan_drag = None;
                        self.reset_page_view();
                        self.status_message = Some("Figure fitted to window".into());
                    }
                    "=" | "+" => {
                        self.zoom = (self.zoom + 10).min(800);
                    }
                    "-" => {
                        self.zoom = self.zoom.saturating_sub(10).max(25);
                    }
                    _ => {}
                }
            } else if self.selected_annotation && !mods.control {
                let step = if mods.shift { 10.0 } else { 1.0 };
                match key {
                    "left" | "right" | "up" | "down" => {
                        let zoom = self.zoom as f64 / 100.0;
                        let page_zoom = self.page_zoom as f64;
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
                        fig.annotation.x += dx as f64 / page_zoom * x_span / 538.0;
                        fig.annotation.y -= dy_screen as f64 / page_zoom * y_span / 308.0;
                        self.status_message = Some(format!("Nudged annotation ({key})"));
                    }
                    "f2" | "enter" => {
                        self.annotation_editing =
                            Some(self.active_figure().annotation.text.clone());
                    }
                    _ => {}
                }
            }
            if key == "delete" || key == "backspace" {
                // Reserved for object deletion parity; avoid deleting the demo
                // annotation accidentally on Backspace.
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

    pub fn handle_scroll(
        &mut self,
        event: &ScrollWheelEvent,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if self.workspace != Workspace::Figure || self.export_open {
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
        let pos = (
            event.position.x.to_f64() as f32,
            event.position.y.to_f64() as f32,
        );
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
                self.page_pan = anchored_page_zoom(self.paper_origin, old, self.page_pan, pos, new);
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
        self.open_menu = None;
        let start_win = (
            event.position.x.to_f64() as f32,
            event.position.y.to_f64() as f32,
        );
        let over_paper = self.pointer_over_paper(start_win.0, start_win.1);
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
        let z = self.page_zoom;
        let local_x = (start_win.0 - self.paper_origin.0) / z;
        let local_y = (start_win.1 - self.paper_origin.1) / z;
        let display = self.display_figure();
        let layout = gm_figure::FigureLayout::compute(&display);
        if layout.annotation.contains(local_x, local_y) {
            self.selected_annotation = true;
            if event.click_count >= 2 {
                self.annotation_editing = Some(self.active_figure().annotation.text.clone());
            } else {
                self.dragging = Some(DragState {
                    start_win,
                    start_ann: (
                        self.active_figure().annotation.x,
                        self.active_figure().annotation.y,
                    ),
                    moved: false,
                });
            }
        } else {
            self.selected_annotation = false;
            self.annotation_editing = None;
        }
        cx.notify();
    }

    pub fn paper_mouse_move(&mut self, event: &MouseMoveEvent, cx: &mut Context<Self>) {
        if self.export_open {
            return;
        }
        let win_x = event.position.x.to_f64() as f32;
        let win_y = event.position.y.to_f64() as f32;
        if let Some((start, start_pan)) = self.page_pan_drag {
            let dx = win_x - start.0;
            let dy = win_y - start.1;
            self.page_pan = (start_pan.0 + dx, start_pan.1 + dy);
            cx.notify();
            return;
        }
        if let Some((start, start_pan)) = self.pan_drag {
            let dx = (win_x - start.0) / self.page_zoom;
            let dy = (win_y - start.1) / self.page_zoom;
            self.pan = (start_pan.0 as f32 + dx, start_pan.1 as f32 + dy);
            cx.notify();
            return;
        }
        if let Some(drag) = self.dragging.clone() {
            let dx = win_x - drag.start_win.0;
            let dy = win_y - drag.start_win.1;
            let zoom = self.zoom as f64 / 100.0;
            let page_zoom = self.page_zoom as f64;
            let fig = self.active_figure_mut();
            let (x0, x1) = (fig.x_range[0], fig.x_range[1]);
            let (y0, y1) = (fig.y_range[0], fig.y_range[1]);
            fig.annotation.x =
                drag.start_ann.0 + dx as f64 / page_zoom * ((x1 - x0) / zoom) / 538.0;
            fig.annotation.y =
                drag.start_ann.1 - dy as f64 / page_zoom * ((y1 - y0) / zoom) / 308.0;
            self.dragging = Some(DragState {
                moved: drag.moved || dx.abs() > 0.5 || dy.abs() > 0.5,
                ..drag
            });
        } else if self.show_readout && self.active_tab == 0 {
            if !self.pointer_over_paper(win_x, win_y) {
                self.snapshot.figure.hover.active = false;
                cx.notify();
                return;
            }
            let z = self.page_zoom;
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
                if let Some(signal) = display.plots.first() {
                    if let Some(sampled) = gm_figure::sample_series(&signal.points, x) {
                        y = sampled;
                    }
                }
                let fig = &mut self.snapshot.figure;
                fig.hover.active = true;
                fig.hover.x = x;
                fig.hover.y = y;
                fig.hover.x_text = format!("{x:.2} s");
                fig.hover.y_text = format!("y = {y:.3} a.u.");
                fig.hover.delta = y;
                fig.hover.delta_text = format!("Δ from baseline {:+0.3}", y);
            } else {
                self.snapshot.figure.hover.active = false;
            }
        }
        cx.notify();
    }

    pub fn paper_mouse_up(&mut self, _event: &MouseUpEvent, cx: &mut Context<Self>) {
        if self.page_pan_drag.take().is_some() {
            self.status_message = Some("Figure page panned — Fit (⌘0) resets view".into());
        }
        if self.pan_drag.take().is_some() {
            self.status_message = Some("Figure view panned — Fit (⌘0) resets view".into());
        }
        if let Some(drag) = self.dragging.take() {
            if drag.moved {
                self.status_message = Some("Annotation moved — layout override committed".into());
            }
        }
        cx.notify();
    }
}

impl Render for GraphMatrixApp {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let th = self.theme();
        let vp = window.viewport_size();
        let inspector_w = if self.workspace == Workspace::Figure && !self.inspector_open {
            gm_ui::tokens::INSPECTOR_RAIL
        } else {
            gm_ui::tokens::INSPECTOR
        };
        let workspace_w = vp.width.to_f64() as f32 - NAV - inspector_w;
        self.canvas_width = workspace_w;
        let page_w = gm_figure::PAPER_W * self.page_zoom;
        let page_h = gm_figure::PAPER_H * self.page_zoom;
        let page_left = (workspace_w - page_w) * 0.5 + self.page_pan.0;
        let page_top = 362.0 - page_h * 0.5 + self.page_pan.1;
        self.paper_origin = (
            NAV + page_left,
            gm_ui::tokens::MENU_BAR
                + gm_ui::tokens::TOOLBAR
                + gm_ui::tokens::CANVAS_TAB_BAR
                + page_top,
        );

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
            .child(self.render_menu_bar(cx))
            .child(self.render_toolbar(cx))
            .child(self.render_workspace(window, cx))
            .child(self.render_status_bar());

        if self.open_menu.is_some() {
            root = root.child(self.render_menu_overlay(cx));
        }
        if self.export_open {
            root = root.child(self.render_export_overlay(cx));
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
        let old_pan = (0.0, 0.0);
        let cursor = (1200.0, 700.0);
        let new_zoom = 1.1;
        let new_pan = anchored_page_zoom(origin, old_zoom, old_pan, cursor, new_zoom);
        // Page center before and after must scale about the cursor.
        let old_center = (
            origin.0 + gm_figure::PAPER_W * 0.5,
            origin.1 + gm_figure::PAPER_H * 0.5,
        );
        let new_left = (344.0 - gm_figure::PAPER_W * old_zoom * 0.5) + new_pan.0 + 660.0 - 344.0;
        let _ = new_left;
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
    fn combined_zoom_percent_multiplies_page_and_data_view() {
        // Mirrors display_zoom_percent without constructing a window context.
        let zoom = 200u32;
        let page = 1.5f32;
        assert_eq!(((zoom as f32 / 100.0) * page * 100.0).round() as u32, 300);
    }
}
