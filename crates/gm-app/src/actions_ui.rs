//! UI action dispatch and panel-level features for analysis, explorer and
//! graph editing.

use gpui::{Context, KeyDownEvent, Keystroke, Modifiers, Window};
use gm_bridge::{Column, Plot};
use serde_json::{Value, json};

use crate::{
    Act, ConfirmAction, ConfirmModal, EditTarget, FormAction, FormField, GraphMatrixApp,
    InfoModal, Modal, ModalForm, PickerAction, PickerModal, PreferencesModal, Tool, Workspace,
};

fn analysis_form_for(id: &str, app: &GraphMatrixApp) -> Vec<gm_bridge::FormItem> {
    let ws = &app.snapshot.worksheet;
    let sheet = format!("{} / {}", ws.book, ws.sheet);
    let numeric: Vec<&gm_bridge::Column> = ws
        .columns
        .iter()
        .filter(|c| c.kind != "Text")
        .collect();
    let x_pick = numeric
        .iter()
        .copied()
        .find(|c| c.role == "X")
        .or_else(|| numeric.first().copied())
        .or_else(|| ws.columns.first());
    let x_name = x_pick.map(|c| c.name.clone()).unwrap_or_default();
    let y_pick = numeric
        .iter()
        .copied()
        .find(|c| c.name != x_name && c.role == "Y")
        .or_else(|| numeric.iter().copied().find(|c| c.name != x_name))
        .or_else(|| ws.columns.iter().find(|c| c.name != x_name));
    let x_col = x_pick
        .map(|c| format!("{} · {}", c.name, c.units))
        .unwrap_or_else(|| "X".into());
    let y_col = y_pick
        .map(|c| format!("{} · {}", c.name, c.units))
        .unwrap_or_else(|| "Signal · a.u.".into());
    let item = |kind: &str, label: &str, value: &str, unit: &str| gm_bridge::FormItem {
        kind: kind.into(),
        label: label.into(),
        value: value.into(),
        unit: unit.into(),
    };
    let mut form = vec![
        item("section", "INPUT DATA", "", ""),
        item("select", "Sheet", &sheet, ""),
        item("select", "X column", &x_col, ""),
        item("select", "Y column", &y_col, ""),
        item("section", "METHOD", "", ""),
    ];
    match id {
        "peaks" | "deconv" => {
            form.push(item("select", "Detect", "Prominence & width", ""));
            form.push(item("select", "Baseline", "SNIP · 32 pts", ""));
            form.push(item("select", "Smoothing", "Savitzky–Golay (11, 3)", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Prominence", "0.08", "a.u."));
            form.push(item("number", "Min distance", "6", "pts"));
            form.push(item("number", "Min width", "0.10", "s"));
            form.push(item("number", "Max peaks", "8", "peaks"));
        }
        "linear" => {
            form.push(item("select", "Fit", "Ordinary least squares", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Confidence", "0.95", "level"));
        }
        "nls" => {
            form.push(item("select", "Model", "pseudo-Voigt", ""));
            form.push(item("select", "Loss", "linear", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Max iterations", "200", "iter"));
        }
        "smooth" | "signals" => {
            form.push(item("select", "Method", "Savitzky–Golay", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Window", "11", "pts"));
            form.push(item("number", "Order", "3", "poly"));
        }
        "describe" => {
            form.push(item("select", "Summary", "Full statistics", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Quantiles", "4", "q"));
        }
        "correlate" => {
            form.push(item("select", "Method", "Pearson", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Threshold", "0.05", "p"));
        }
        "histogram" => {
            form.push(item("select", "Bins", "Sturges", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Bin count", "20", "bins"));
        }
        "slope" => {
            form.push(item("select", "Window", "Selected range", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Start", "0", "s"));
            form.push(item("number", "Stop", "10", "s"));
        }
        "anova" => {
            form.push(item("select", "Test", "One-way ANOVA", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Alpha", "0.05", "level"));
        }
        "batch" => {
            form.push(item("select", "Scope", "All sheets", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Max rows", "10000", "rows"));
        }
        _ => {
            form.push(item("select", "Method", "Default", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Max iterations", "100", "iter"));
        }
    }
    form
}

fn analysis_toggles_for(id: &str) -> Vec<gm_bridge::ToggleItem> {
    let toggle = |label: &str, on: bool| gm_bridge::ToggleItem {
        label: label.into(),
        on,
    };
    match id {
        "peaks" | "deconv" => vec![
            toggle("Subtract baseline", true),
            toggle("Detect negative peaks", false),
            toggle("Refine peak centres", true),
        ],
        _ => vec![toggle("Subtract baseline", false)],
    }
}

fn analysis_curves(result: &Value) -> Vec<(String, Vec<f64>, Vec<f64>)> {
    let Some(obj) = result.get("curves").and_then(Value::as_object) else {
        return Vec::new();
    };
    obj.iter()
        .filter_map(|(name, curve)| {
            let xs = curve.get("x")?.as_array()?;
            let ys = curve.get("y")?.as_array()?;
            let mut px = Vec::new();
            let mut py = Vec::new();
            for (x, y) in xs.iter().zip(ys.iter()) {
                if let (Some(x), Some(y)) = (x.as_f64(), y.as_f64()) {
                    px.push(x);
                    py.push(y);
                }
            }
            (!px.is_empty()).then(|| (name.clone(), px, py))
        })
        .collect()
}

fn format_analysis_value(value: &Value) -> String {
    match value {
        Value::Number(n) => n
            .as_f64()
            .map(|f| {
                let s = format!("{f:.4}");
                s.trim_end_matches('0').trim_end_matches('.').to_string()
            })
            .unwrap_or_else(|| n.to_string()),
        Value::String(s) => s.clone(),
        other => other.to_string(),
    }
}

fn analysis_annotation_text(result: &Value) -> String {
    let mut lines = Vec::new();
    if let Some(summary) = result.get("summary").and_then(Value::as_object) {
        for (key, value) in summary.iter().take(3) {
            lines.push(format!("{key} = {}", format_analysis_value(value)));
        }
    }
    if lines.is_empty() {
        result
            .get("title")
            .and_then(Value::as_str)
            .unwrap_or("Analysis result")
            .to_string()
    } else {
        lines.join(" · ")
    }
}

fn parse_csv_line(line: &str) -> Vec<String> {
    let mut cells = Vec::new();
    let mut current = String::new();
    let mut quoted = false;
    let mut chars = line.chars().peekable();
    while let Some(ch) = chars.next() {
        if quoted {
            if ch == '"' {
                if chars.peek() == Some(&'"') {
                    current.push('"');
                    chars.next();
                } else {
                    quoted = false;
                }
            } else {
                current.push(ch);
            }
        } else {
            match ch {
                '"' if current.is_empty() => quoted = true,
                ',' => {
                    cells.push(std::mem::take(&mut current));
                }
                _ => current.push(ch),
            }
        }
    }
    cells.push(current);
    cells
}

fn parse_clipboard_grid(text: &str) -> Vec<Vec<String>> {
    let normalized = text.replace("\r\n", "\n").replace('\r', "\n");
    let mut lines: Vec<&str> = normalized.split('\n').collect();
    while lines.last().is_some_and(|line| line.is_empty()) {
        lines.pop();
    }
    if lines.is_empty() {
        return Vec::new();
    }
    if lines.iter().any(|line| line.contains('\t')) {
        return lines
            .iter()
            .map(|line| line.split('\t').map(str::to_string).collect())
            .collect();
    }
    if lines.iter().any(|line| line.contains(',')) {
        return lines.iter().map(|line| parse_csv_line(line)).collect();
    }
    lines.iter().map(|line| vec![line.to_string()]).collect()
}

impl GraphMatrixApp {
    pub(crate) fn apply_with_window(
        &mut self,
        act: Act,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        window.focus(&self.focus_handle);
        if let Some(edit) = self.editing.take() {
            self.commit_edit(edit, cx);
        }
        match act {
            Act::MinimizeWindow => {
                window.minimize_window();
                return;
            }
            Act::MaximizeWindow => {
                window.zoom_window();
                return;
            }
            Act::CloseWindow => {
                window.remove_window();
                return;
            }
            _ => {}
        }
        self.apply_act(act, cx);
    }

    pub(crate) fn apply_act(&mut self, act: Act, cx: &mut Context<Self>) {
        match act {
            Act::ToggleMenu(menu) => {
                self.open_menu = if self.open_menu == Some(menu) {
                    None
                } else {
                    Some(menu)
                };
                self.export_open = false;
                self.modal = None;
            }
            Act::CloseMenu => self.open_menu = None,
            Act::CloseExport => self.export_open = false,
            Act::OpenExport => {
                self.open_menu = None;
                if self.has_graph() {
                    self.export_open = true;
                } else {
                    self.notify_error("Create or open a graph first", cx);
                }
            }
            Act::Workspace(ws) => {
                self.workspace = ws;
                self.show_welcome = false;
                self.context_menu = None;
                self.open_menu = None;
                self.modal = None;
                self.status_message = None;
                self.pan_drag = None;
                self.page_pan_drag = None;
                self.dragging = None;
                self.space_held = false;
                self.editing = None;
            }
            Act::Tool(tool) => {
                self.active_tool = tool;
                if tool == Tool::Text {
                    self.selected_annotation = true;
                }
            }
            Act::ToggleInspector => self.inspector_open = !self.inspector_open,
            Act::ToggleReadout => self.show_readout = !self.show_readout,
            Act::TogglePlotGrid => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_grid = !fig.show_grid;
                    fig.show_grid
                };
                self.bridge_best_effort("graph.apply", json!({"fields": {"show_grid": value}}));
                self.mark_dirty();
            }
            Act::ToggleBackgroundGrid => self.show_bg_grid = !self.show_bg_grid,
            Act::ToggleTheme => self.light = !self.light,
            Act::SetTheme(light) => self.light = light,
            Act::SelectTab(tab) => self.switch_graph(tab, cx),
            Act::CloseTab(tab) => {
                self.modal = Some(Modal::Confirm(ConfirmModal {
                    title: "Close graph".into(),
                    message: format!(
                        "Close “{}” and remove it from this project?",
                        self.figures
                            .get(tab)
                            .map(|f| f.name.clone())
                            .unwrap_or_default()
                    ),
                    action: ConfirmAction::CloseGraph(tab),
                }));
            }
            Act::NewGraph => self.new_graph(cx),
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
                    self.push_undo();
                    self.active_figure_mut().graph_type = (*name).to_string();
                    self.bridge_best_effort("graph.apply", json!({"fields": {"graph_type": name}}));
                    self.mark_dirty();
                    self.status_message = Some(format!("Graph type → {name}"));
                }
                self.open_menu = None;
            }
            Act::ToggleLegend => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_legend = !fig.show_legend;
                    fig.show_legend
                };
                self.bridge_best_effort("graph.apply", json!({"fields": {"show_legend": value}}));
                self.mark_dirty();
            }
            Act::ToggleLegendBorder => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.legend_border = !fig.legend_border;
                let value = fig.legend_border;
                self.bridge_best_effort("graph.apply", json!({"fields": {"legend_border": value}}));
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Legend border {}",
                    if self.active_figure().legend_border { "on" } else { "off" }
                ));
            }
            Act::ToggleMinorTicks => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_minor_ticks = !fig.show_minor_ticks;
                    fig.show_minor_ticks
                };
                self.bridge_best_effort("graph.apply", json!({"fields": {"minor_ticks": value}}));
                self.mark_dirty();
            }
            Act::ToggleYAxis => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_y_axis = !fig.show_y_axis;
                    fig.show_y_axis
                };
                self.bridge_best_effort("graph.apply", json!({"fields": {"show_y_axis": value}}));
                self.mark_dirty();
            }
            Act::ToggleBold => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.annotation.bold = !fig.annotation.bold;
                self.mark_dirty();
            }
            Act::ToggleLeader => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.annotation.leader = !fig.annotation.leader;
                self.mark_dirty();
            }
            Act::ToggleXScale => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let key = (self.active_figure().id.clone(), 0u8);
                let mut saved = self.linear_limits.get(&key).copied();
                let value = {
                    let fig = self.active_figure_mut();
                    crate::toggle_axis_scale(&mut fig.x_scale, &mut fig.x_range, &mut saved);
                    fig.x_scale.clone()
                };
                if let Some(range) = saved {
                    self.linear_limits.insert(key, range);
                }
                self.bridge_best_effort("graph.apply", json!({"fields": {"x_scale": value}}));
                self.mark_dirty();
            }
            Act::ToggleYScale => {
                if !self.has_graph() { self.notify_error("Create or open a graph first", cx); return; }
                self.push_undo();
                let key = (self.active_figure().id.clone(), 1u8);
                let mut saved = self.linear_limits.get(&key).copied();
                let value = {
                    let fig = self.active_figure_mut();
                    crate::toggle_axis_scale(&mut fig.y_scale, &mut fig.y_range, &mut saved);
                    fig.y_scale.clone()
                };
                if let Some(range) = saved {
                    self.linear_limits.insert(key, range);
                }
                self.bridge_best_effort("graph.apply", json!({"fields": {"y_scale": value}}));
                self.mark_dirty();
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
                if let Some(fmt) = self.snapshot.export.formats.get(idx).cloned() {
                    self.export_format = idx;
                    self.snapshot.export.active_format = fmt.id.clone();
                    for (i, f) in self.snapshot.export.formats.iter_mut().enumerate() {
                        f.active = i == idx;
                    }
                    if let Some(path) = self.snapshot.export.save_to.rsplit_once('.') {
                        self.snapshot.export.save_to = format!("{}.{}", path.0, fmt.id.as_str());
                    }
                }
            }
            Act::SelectWorksheetCell(row, col) => self.select_cell(row, col, cx),
            Act::OpenGraph(index) => self.switch_graph(index, cx),
            Act::OpenSheet(index) => self.switch_sheet(index, cx),
            Act::ZoomIn => self.zoom = (self.zoom + 25).min(800),
            Act::ZoomOut => self.zoom = self.zoom.saturating_sub(25).max(25),
            Act::ZoomFit => {
                self.zoom = 100;
                self.pan = (0.0, 0.0);
                self.pan_drag = None;
                self.reset_page_view();
                self.status_message = Some("Figure fitted to window".into());
            }
            Act::ClearConsole => self.clear_console(cx),
            Act::Noop => {}
            Act::ConfirmExport => self.export_figure(cx),
            Act::Status(text) => {
                self.status_message = Some(text.to_string());
                self.open_menu = None;
            }
            Act::SaveProject => {
                self.save_project_to(None, cx);
            }
            Act::SaveProjectAs => self.save_project_as(cx),
            Act::NewProject => self.new_project(cx),
            Act::OpenProject => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Open project".into(),
                    intro: "Enter the project path (.rsproj).".into(),
                    fields: vec![FormField {
                        label: "Project path".into(),
                        value: self.snapshot.project.path.clone(),
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::OpenProject,
                    result: None,
                }));
            }
            Act::ShowPreferences => self.open_preferences_modal(),
            Act::ShowShortcuts => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "Keyboard shortcuts".into(),
                    lines: vec![
                        "⌘K · Command palette".into(),
                        "⌘S / ⌘⇧S · Save / Save as".into(),
                        "⌘O / ⌘N · Open / New project".into(),
                        "⌘E · Export figure".into(),
                        "⌘Z / ⌘⇧Z · Undo / Redo".into(),
                        "⌘C / ⌘X / ⌘V / Del · Copy / Cut / Paste / Delete".into(),
                        "⌘1 … ⌘6 · Switch workspace".into(),
                        "⌘0 / ⌘+ / ⌘− · Fit / Zoom in / Zoom out".into(),
                        "Space + drag · Pan figure · Scroll · Zoom".into(),
                        "F2 / Enter · Edit annotation or cell · Esc cancel".into(),
                        "⌘, · Preferences".into(),
                    ],
                }));
            }
            Act::ShowDocs => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "GraphMatrix documentation".into(),
                    lines: vec![
                        "GraphMatrix is a scientific data analysis and graphing GUI.".into(),
                        "Workspaces: Figure, Worksheet, Explorer, Analysis, Console, Timeline.".into(),
                        "Import CSV/TSV/Excel data via File → Import data.".into(),
                        "Analysis tools produce result tables you can add as columns or plot.".into(),
                        "The embedded Python console exposes the GraphMatrixAPI (api, np).".into(),
                        "See docs/USAGE.md and docs/RUST_GPUI.md in the repository.".into(),
                    ],
                }));
            }
            Act::ShowAbout => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "About GraphMatrix".into(),
                    lines: vec![
                        "GraphMatrix 0.1 — Rust GPUI frontend".into(),
                        "Precision Instrument design system".into(),
                        "Scientific core: Python bridge sidecar".into(),
                        format!("Project: {}", self.snapshot.project.name),
                        format!(
                            "Bridge: {}",
                            if self.bridge.is_some() {
                                "connected"
                            } else {
                                "offline (embedded demo)"
                            }
                        ),
                    ],
                }));
            }
            Act::ShowCommandPalette => {
                self.modal = Some(Modal::Palette(crate::PaletteModal {
                    query: String::new(),
                    selected: 0,
                }));
            }
            Act::ShowExportAll => self.export_all_graphs(cx),
            Act::Undo => self.do_undo(cx),
            Act::Redo => self.do_redo(cx),
            Act::Cut => self.edit_cut(cx),
            Act::Copy => self.edit_copy(cx),
            Act::Paste => self.edit_paste(cx),
            Act::DeleteSelection => self.delete_selection(cx),
            Act::AddWorkbook => self.add_workbook(cx),
            Act::AddSheet => self.add_sheet(cx),
            Act::ImportData => self.open_import_browser(cx),
            Act::ExportCsv => self.export_worksheet_csv(cx),
            Act::AddSampleData => self.add_sample_data(cx),
            Act::AnalysisTool(id) => {
                self.select_analysis_tool(id);
                self.workspace = Workspace::Analysis;
            }
            Act::OpenRecent(index) => {
                if let Some(path) = self.recent_projects.get(index).cloned() {
                    self.open_project_path(&path, cx);
                } else {
                    let recent = self
                        .snapshot
                        .project
                        .recent
                        .get(index)
                        .cloned()
                        .or_else(|| self.snapshot.explorer.recent.get(index).cloned());
                    if let Some(recent) = recent {
                        if !recent.open {
                            self.open_project_path(&recent.path, cx);
                        } else {
                            self.status_message = Some(format!("{} is already open", recent.name));
                        }
                    }
                }
            }
            Act::ToggleProjectSwitcher => {
                let mut options = vec!["New project…".to_string(), "Open project…".to_string()];
                options.extend(self.snapshot.project.recent.iter().map(|r| r.name.clone()));
                options.extend(
                    self.snapshot
                        .explorer
                        .recent
                        .iter()
                        .filter(|r| !self.snapshot.project.recent.iter().any(|p| p.name == r.name))
                        .map(|r| r.name.clone()),
                );
                self.modal = Some(Modal::Picker(PickerModal {
                    title: "Project".into(),
                    options,
                    current: 0,
                    action: PickerAction::ProjectPicker,
                }));
            }
            Act::ToggleLiveFeed => self.toggle_live(cx),
            Act::AddLayer => {
                if self.has_graph() { self.add_layer(cx); } else { self.notify_error("Create or open a graph first", cx); }
            }
            Act::AddPlot => {
                if self.has_graph() {
                    self.open_add_plot_modal();
                } else {
                    self.new_graph(cx);
                    self.open_add_plot_modal();
                }
            }
            Act::AddAnnotation => {
                if self.has_graph() { self.add_annotation(cx); } else { self.notify_error("Create or open a graph first", cx); }
            }
            Act::AddHLine => {
                if self.has_graph() {
                    self.open_add_refline_modal("h");
                } else {
                    self.notify_error("Create or open a graph first", cx);
                }
            }
            Act::AddVLine => {
                if self.has_graph() {
                    self.open_add_refline_modal("v");
                } else {
                    self.notify_error("Create or open a graph first", cx);
                }
            }
            Act::SaveTemplate => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Save style template".into(),
                    intro: "Save the active graph style as a reusable template.".into(),
                    fields: vec![
                        FormField {
                            label: "Template name".into(),
                            value: self.active_figure().title.clone(),
                            mono: false,
                        },
                        FormField {
                            label: "Path".into(),
                            value: "style.gmtemplate".into(),
                            mono: true,
                        },
                    ],
                    active: 0,
                    action: FormAction::TemplateSave,
                    result: None,
                }));
            }
            Act::ApplyTemplate => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Apply style template".into(),
                    intro: "Enter the template file path to apply to the active graph.".into(),
                    fields: vec![FormField {
                        label: "Template path".into(),
                        value: "style.gmtemplate".into(),
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::TemplateApply,
                    result: None,
                }));
            }
            Act::OpenJournalPicker => self.open_picker(
                "Journal preset",
                PickerAction::JournalPreset,
                &[
                    "Nature · 1 column",
                    "Science · 1 column",
                    "Nature · 2 column",
                    "Science · 2 column",
                    "IEEE · 1 column",
                    "IEEE · 2 column",
                    "ACS · 1 column",
                    "ACS · 2 column",
                    "Default · 1 column",
                ],
            ),
            Act::OpenThemePicker => self.open_picker(
                "Plot theme",
                PickerAction::PlotTheme,
                &[
                    "Classic",
                    "Precision Instrument",
                    "Colorblind-safe",
                    "Monochrome",
                    "Solarized",
                ],
            ),
            Act::OpenPaperPicker => self.open_picker(
                "Paper size",
                PickerAction::FigurePaper,
                &[
                    "Light · 180 × 120 mm",
                    "Dark · 180 × 120 mm",
                    "White · 180 × 120 mm",
                    "Light · 90 × 60 mm",
                    "Dark · 90 × 60 mm",
                    "A4 · 210 × 297 mm",
                    "Letter · 216 × 279 mm",
                ],
            ),
            Act::OpenGraphTypePicker => self.open_picker(
                "Graph type",
                PickerAction::GraphType,
                &[
                    "Simple panel",
                    "Stack (vertical)",
                    "Stacked line",
                    "Double Y (2Y)",
                    "X-Twin",
                    "Grid (m × n)",
                ],
            ),
            Act::OpenPalettePicker => self.open_picker(
                "Series palette",
                PickerAction::PlotTheme,
                &[
                    "Precision Instrument",
                    "Colorblind-safe",
                    "Monochrome",
                    "Solarized",
                    "Vivid",
                ],
            ),
            Act::ShowResultsLog => self.show_results_log(),
            Act::ShowDigitize => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Digitize from image".into(),
                    intro: "Extract (x, y) points from a plot image.".into(),
                    fields: vec![FormField {
                        label: "Image path".into(),
                        value: String::new(),
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::Digitize,
                    result: None,
                }));
            }
            Act::ShowLiveData => {
                let live = &self.snapshot.project.live;
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Live data".into(),
                    intro: "Configure the file/sensor source feeding the active worksheet.".into(),
                    fields: vec![
                        FormField {
                            label: "Source".into(),
                            value: live.source.clone(),
                            mono: true,
                        },
                        FormField {
                            label: "Target".into(),
                            value: live.target.clone(),
                            mono: false,
                        },
                        FormField {
                            label: "Rate (Hz)".into(),
                            value: "2".into(),
                            mono: true,
                        },
                        FormField {
                            label: "Batch rows".into(),
                            value: "100".into(),
                            mono: true,
                        },
                    ],
                    active: 0,
                    action: FormAction::LiveStart,
                    result: None,
                }));
            }
            Act::ShowBatchImport => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Batch import".into(),
                    intro: "Comma-separated list of CSV/TSV files.".into(),
                    fields: vec![FormField {
                        label: "Files".into(),
                        value: String::new(),
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::BatchImport,
                    result: None,
                }));
            }
            Act::ShowBatchAnalysis => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Batch analysis".into(),
                    intro: "Run an analysis tool across the listed sheets (comma-separated).".into(),
                    fields: vec![
                        FormField {
                            label: "Sheets".into(),
                            value: "Book1/Sheet1".into(),
                            mono: true,
                        },
                        FormField {
                            label: "Tool".into(),
                            value: "peaks".into(),
                            mono: true,
                        },
                    ],
                    active: 0,
                    action: FormAction::BatchAnalysis,
                    result: None,
                }));
            }
            Act::RecordMacro => {
                self.workspace = Workspace::Console;
                self.toggle_macro_recording(cx);
            }
            Act::ClearRecent => {
                self.modal = Some(Modal::Confirm(ConfirmModal {
                    title: "Clear recent projects".into(),
                    message: "Remove all entries from the recent-projects list?".into(),
                    action: ConfirmAction::ClearRecent,
                }));
            }
            Act::RenameObject => self.open_rename_modal(),
            Act::DuplicateObject => self.duplicate_selected(cx),
            Act::DeleteObject => self.open_delete_confirm(),
            Act::ShowObjectActions => self.open_object_actions(),
            Act::WorksheetAddRow => {
                let end = self.snapshot.worksheet.total_rows + 1;
                self.worksheet_row_op("insert_row", Some(end), cx)
            }
            Act::WorksheetAddColumn => self.worksheet_row_op("insert_col", None, cx),
            Act::WorksheetInsertRow => {
                let span = self
                    .snapshot
                    .worksheet
                    .selection
                    .row_end
                    .saturating_sub(self.snapshot.worksheet.selection.row_start)
                    + 1;
                self.worksheet_insert_rows(span.max(1), cx)
            }
            Act::WorksheetInsertRowBelow => {
                let span = self
                    .snapshot
                    .worksheet
                    .selection
                    .row_end
                    .saturating_sub(self.snapshot.worksheet.selection.row_start)
                    + 1;
                self.worksheet_insert_rows_below(span.max(1), cx)
            }
            Act::WorksheetDeleteRow => self.worksheet_delete_selected_rows(cx),
            Act::WorksheetDeleteColumn => self.worksheet_delete_selected_columns(cx),
            Act::WorksheetFillColumn => self.worksheet_fill_column(cx),
            Act::WorksheetFormulaFocus => self.begin_edit_target(EditTarget::WorksheetFormula),
            Act::WorksheetPlotSelected => self.worksheet_plot_selected_columns(cx),
            Act::AnalysisReset => self.reset_analysis_form(cx),
            Act::AnalysisRun => self.run_analysis(cx),
            Act::AnalysisMethods => {
                let mut options = Vec::new();
                let mut current = 0;
                for group in &self.snapshot.analysis.groups {
                    for tool in &group.tools {
                        if tool.id == self.analysis_tool {
                            current = options.len();
                        }
                        options.push(format!("{} · {}", group.label, tool.name));
                    }
                }
                self.modal = Some(Modal::Picker(PickerModal {
                    title: "Analysis methods".into(),
                    options,
                    current,
                    action: PickerAction::AnalysisTool,
                }));
            }
            Act::AnalysisBatch => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Batch analysis".into(),
                    intro: "Run an analysis tool across the listed sheets.".into(),
                    fields: vec![
                        FormField {
                            label: "Sheets".into(),
                            value: "Book1/Sheet1".into(),
                            mono: true,
                        },
                        FormField {
                            label: "Tool".into(),
                            value: self.analysis_tool.clone(),
                            mono: true,
                        },
                    ],
                    active: 0,
                    action: FormAction::BatchAnalysis,
                    result: None,
                }));
            }
            Act::AnalysisExportResults => self.open_export_table_modal(),
            Act::AnalysisDigitize => self.apply_act(Act::ShowDigitize, cx),
            Act::AnalysisAnnotate => self.analysis_annotate(cx),
            Act::AnalysisPlot => self.analysis_plot_curve(cx),
            Act::ConsoleRun => {
                if self.snapshot.console.input.trim().is_empty() {
                    self.run_selected_macro(cx);
                } else {
                    self.run_console(cx);
                }
            }
            Act::ConsoleStop => self.stop_console(cx),
            Act::ConsoleRecord => self.toggle_macro_recording(cx),
            Act::ConsoleSaveMacro => self.open_save_macro_modal(),
            Act::ConsoleRunMacro => self.run_selected_macro(cx),
            Act::ConsoleCopy => self.copy_console_transcript(cx),
            Act::ConsoleOpenFolder => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "Script folder".into(),
                    lines: {
                        let mut lines = vec![self.snapshot.console.script_folder.clone()];
                        for s in &self.snapshot.console.scripts {
                            lines.push(format!("  {} — {}", s.name, s.meta));
                        }
                        lines
                    },
                }));
            }
            Act::TimelineRestore => self.restore_timeline_selected(cx),
            Act::TimelineCreateVersion => self.open_create_version_modal(),
            Act::TimelineCopySnippet => self.copy_timeline_snippet(cx),
            Act::TimelineCompare => self.show_timeline_compare(),
            Act::ExportScript => self.export_script(cx),
            Act::ExportBundle => self.export_bundle(cx),
            Act::ShowWelcome => {
                self.show_welcome = true;
                self.workspace = Workspace::Worksheet;
                self.modal = None;
                self.context_menu = None;
            }
            Act::MinimizeWindow | Act::MaximizeWindow | Act::CloseWindow => {}
        }
        if !matches!(act, Act::ToggleMenu(_) | Act::Noop) {
            self.open_menu = None;
        }
        cx.notify();
    }

    pub(crate) fn open_picker(&mut self, title: &str, action: PickerAction, options: &[&str]) {
        let current_value = match action {
            PickerAction::JournalPreset => self.active_figure().journal.clone(),
            PickerAction::PlotTheme => self.prefs.canvas_theme.clone(),
            PickerAction::FigurePaper => self.active_figure().paper_label.clone(),
            PickerAction::GraphType => self.active_figure().graph_type.clone(),
            PickerAction::Branch => self.snapshot.timeline.branch.clone(),
            _ => String::new(),
        };
        let options: Vec<String> = options.iter().map(|s| s.to_string()).collect();
        let current = options
            .iter()
            .position(|o| o == &current_value || o.contains(&current_value))
            .unwrap_or(0);
        self.modal = Some(Modal::Picker(PickerModal {
            title: title.to_string(),
            options,
            current,
            action,
        }));
    }

    pub(crate) fn handle_picker_choice(
        &mut self,
        action: PickerAction,
        choice: String,
        index: usize,
        cx: &mut Context<Self>,
    ) {
        if matches!(
            action,
            PickerAction::JournalPreset
                | PickerAction::PlotTheme
                | PickerAction::FigurePaper
                | PickerAction::GraphType
        ) && !self.has_graph()
        {
            self.notify_error("Create or open a graph first", cx);
            self.modal = None;
            return;
        }
        match action {
            PickerAction::JournalPreset => {
                self.push_undo();
                let lower = choice.to_lowercase();
                let double = lower.contains('2')
                    || lower.contains("double")
                    || lower.contains("two");
                let (preset_name, width_mm, height_mm, dpi) = if lower.contains("nature") {
                    if double {
                        ("Nature (double column)", 183.0, 120.0, 600)
                    } else {
                        ("Nature (single column)", 89.0, 70.0, 600)
                    }
                } else if lower.contains("science") {
                    if double {
                        ("Science (double column)", 120.0, 90.0, 600)
                    } else {
                        ("Science (single column)", 55.0, 45.0, 600)
                    }
                } else if lower.contains("ieee") {
                    if double {
                        ("IEEE (double column)", 181.0, 120.0, 600)
                    } else {
                        ("IEEE (single column)", 88.0, 66.0, 600)
                    }
                } else if lower.contains("aps") {
                    ("APS (single column)", 85.0, 65.0, 600)
                } else {
                    ("Default", 100.0, 75.0, 300)
                };
                {
                    let fig = self.active_figure_mut();
                    fig.journal = choice.clone();
                    fig.width_mm = width_mm;
                    fig.height_mm = height_mm;
                    fig.dpi = dpi;
                    let style = fig
                        .paper_label
                        .split('·')
                        .next()
                        .map(|s| s.trim())
                        .filter(|s| !s.is_empty())
                        .unwrap_or("Light");
                    fig.paper_label = format!("{style} · {width_mm:.0} × {height_mm:.0} mm");
                }
                self.bridge_best_effort("journal.apply", json!({"name": preset_name}));
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {
                        "journal": choice,
                        "width_mm": width_mm,
                        "height_mm": height_mm,
                        "dpi": dpi,
                        "paper_label": self.active_figure().paper_label,
                    }}),
                );
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Journal preset → {choice} · {width_mm:.0} × {height_mm:.0} mm · {dpi} DPI"
                ));
            }
            PickerAction::PlotTheme => {
                self.push_undo();
                self.prefs.canvas_theme = choice.clone();
                let palettes: &[&[&str]] = &[
                    &["0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7"],
                    &["0072B2", "D55E00", "009E73", "CC79A7", "E69F00", "56B4E9", "F0E442", "000000"],
                    &["18222F", "4C5B6D", "7A899D", "A6B3C3", "273447", "607289", "8B95A7", "3F5065"],
                    &["268BD2", "DC322F", "859900", "B58900", "6C71C4", "2AA198", "D33682", "CB4B16"],
                    &["E63946", "F4A261", "2A9D8F", "457B9D", "8338EC", "FF006E", "3A86FF", "FB5607"],
                ];
                let palette = palettes[index % palettes.len()];
                {
                    let fig = self.active_figure_mut();
                    for (i, plot) in fig.plots.iter_mut().enumerate() {
                        plot.color = palette[i % palette.len()].to_string();
                    }
                    for (i, entry) in fig.legend.iter_mut().enumerate() {
                        entry.color = palette[i % palette.len()].to_string();
                    }
                }
                self.bridge_best_effort("graph.apply", json!({"fields": {"plot_theme": choice}}));
                self.mark_dirty();
                self.status_message = Some(format!("Plot theme → {choice}"));
            }
            PickerAction::FigurePaper => {
                self.push_undo();
                {
                    let fig = self.active_figure_mut();
                    fig.paper_label = choice.clone();
                    if choice.contains("90 × 60") {
                        fig.width_mm = 90.0;
                        fig.height_mm = 60.0;
                    } else if choice.contains("A4") {
                        fig.width_mm = 210.0;
                        fig.height_mm = 297.0;
                    } else if choice.contains("Letter") {
                        fig.width_mm = 216.0;
                        fig.height_mm = 279.0;
                    } else {
                        fig.width_mm = 180.0;
                        fig.height_mm = 120.0;
                    }
                }
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {
                        "paper_label": choice,
                        "width_mm": self.active_figure().width_mm,
                        "height_mm": self.active_figure().height_mm,
                    }}),
                );
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Paper → {} · {} × {} mm",
                    choice,
                    self.active_figure().width_mm as i32,
                    self.active_figure().height_mm as i32
                ));
            }
            PickerAction::GraphType => {
                self.push_undo();
                self.active_figure_mut().graph_type = choice.clone();
                self.bridge_best_effort("graph.apply", json!({"fields": {"graph_type": choice}}));
                self.mark_dirty();
                self.status_message = Some(format!("Graph type → {choice}"));
            }
            PickerAction::Branch => {
                self.snapshot.timeline.branch = choice.clone();
                self.status_message = Some(format!("Branch → {choice}"));
            }
            PickerAction::ObjectActions => match index {
                0 => self.open_rename_modal(),
                1 => self.duplicate_selected(cx),
                _ => self.open_delete_confirm(),
            },
            PickerAction::ProjectPicker => {
                let recent_count = self.snapshot.project.recent.len();
                let explorer_recent = self
                    .snapshot
                    .explorer
                    .recent
                    .iter()
                    .filter(|r| !self.snapshot.project.recent.iter().any(|p| p.name == r.name))
                    .cloned()
                    .collect::<Vec<_>>();
                match index {
                    0 => self.new_project(cx),
                    1 => self.apply_act(Act::OpenProject, cx),
                    i if i < 2 + recent_count => {
                        let recent = self.snapshot.project.recent[i - 2].clone();
                        if !recent.open {
                            self.open_project_path(&recent.path, cx);
                        } else {
                            self.status_message = Some(format!("{} is already open", recent.name));
                        }
                    }
                    i => {
                        if let Some(recent) = explorer_recent.get(i - 2 - recent_count) {
                            if !recent.open {
                                self.open_project_path(&recent.path, cx);
                            } else {
                                self.status_message = Some(format!("{} is already open", recent.name));
                            }
                        }
                    }
                }
            }
            PickerAction::AnalysisCurve => {
                self.snapshot.analysis.results.curve_selector = choice;
            }
            PickerAction::AnalysisSheet => {
                self.snapshot.analysis.results.sheet_selector = choice;
            }
            PickerAction::AnalysisSelect(idx) => {
                if let Some(field) = self.snapshot.analysis.form.get_mut(idx) {
                    field.value = choice;
                }
            }
            PickerAction::AnalysisTool => {
                let ids: Vec<String> = self
                    .snapshot
                    .analysis
                    .groups
                    .iter()
                    .flat_map(|g| g.tools.iter().map(|t| t.id.clone()))
                    .collect();
                if let Some(id) = ids.get(index) {
                    self.select_analysis_tool(id);
                }
            }
        }
        self.modal = None;
        cx.notify();
    }

    pub(crate) fn open_import_path_modal(&mut self) {
        self.modal = Some(Modal::Form(ModalForm {
            title: "Import data".into(),
            intro: "Enter a CSV or TSV file path to import as a new worksheet.".into(),
            fields: vec![FormField {
                label: "File path".into(),
                value: String::new(),
                mono: true,
            }],
            active: 0,
            action: FormAction::ImportData,
            result: None,
        }));
    }

    pub(crate) fn open_import_browser(&mut self, cx: &mut Context<Self>) {
        let receiver = cx.prompt_for_paths(gpui::PathPromptOptions {
            files: true,
            directories: false,
            multiple: false,
            prompt: Some("Import".into()),
        });
        cx.spawn(async move |this, cx| {
            match receiver.await {
                Ok(Ok(Some(paths))) => {
                    if let Some(path) = paths.first() {
                        let path = path.to_string_lossy().to_string();
                        let _ = this.update(cx, |this, cx| {
                            this.run_import(&path, cx);
                        });
                    }
                }
                Ok(Ok(None)) => {}
                Ok(Err(err)) => {
                    let _ = this.update(cx, |this, cx| {
                        this.notify_error(format!("File browser unavailable: {err}"), cx);
                        this.open_import_path_modal();
                    });
                }
                Err(_) => {}
            }
        })
        .detach();
    }

    pub(crate) fn open_preferences_modal(&mut self) {
        self.modal = Some(Modal::Preferences(PreferencesModal {
            active_field: 0,
            fields: vec![
                FormField {
                    label: "Export directory".into(),
                    value: self.prefs.export_dir.clone(),
                    mono: true,
                },
                FormField {
                    label: "Canvas theme".into(),
                    value: self.prefs.canvas_theme.clone(),
                    mono: false,
                },
                FormField {
                    label: "UI zoom (%)".into(),
                    value: self.prefs.ui_zoom.to_string(),
                    mono: true,
                },
                FormField {
                    label: "Autosave interval (minutes)".into(),
                    value: self.prefs.autosave_interval_min.to_string(),
                    mono: true,
                },
                FormField {
                    label: "Legend background opacity (%)".into(),
                    value: format!("{:.0}", self.prefs.legend_bg_opacity * 100.0),
                    mono: true,
                },
            ],
            toggles: vec![
                ("Light chrome".to_string(), self.light),
                ("Wheel zoom zooms canvas".to_string(), self.prefs.wheel_zoom),
                ("Autosave".to_string(), self.prefs.autosave),
                ("Warn before discarding changes".to_string(), self.prefs.discard_warnings),
                ("Show data readout on hover".to_string(), self.prefs.show_readout),
            ],
            active_toggle: None,
        }));
    }

    pub(crate) fn toggle_pref(&mut self, index: usize) {
        match index {
            0 => self.light = !self.light,
            1 => self.prefs.wheel_zoom = !self.prefs.wheel_zoom,
            2 => self.prefs.autosave = !self.prefs.autosave,
            3 => self.prefs.discard_warnings = !self.prefs.discard_warnings,
            4 => {
                self.prefs.show_readout = !self.prefs.show_readout;
                self.show_readout = self.prefs.show_readout;
            }
            _ => {}
        }
        if let Some(Modal::Preferences(p)) = self.modal.as_mut() {
            if let Some((_, value)) = p.toggles.get_mut(index) {
                *value = match index {
                    0 => self.light,
                    1 => self.prefs.wheel_zoom,
                    2 => self.prefs.autosave,
                    3 => self.prefs.discard_warnings,
                    4 => self.prefs.show_readout,
                    _ => *value,
                };
            }
            if !self.prefs.autosave && p.active_field == 3 {
                p.active_field = 0;
            }
        }
    }

    pub(crate) fn save_preferences(&mut self, cx: &mut Context<Self>) {
        let Some(Modal::Preferences(p)) = self.modal.clone() else {
            return;
        };
        self.prefs.export_dir = p.fields.first().map(|f| f.value.clone()).unwrap_or_default();
        self.prefs.canvas_theme = p.fields.get(1).map(|f| f.value.clone()).unwrap_or_default();
        self.prefs.ui_zoom = p
            .fields
            .get(2)
            .and_then(|f| f.value.trim().parse::<u32>().ok())
            .unwrap_or(self.prefs.ui_zoom)
            .clamp(gm_ui::UI_ZOOM_MIN, gm_ui::UI_ZOOM_MAX);
        self.prefs.autosave_interval_min = p
            .fields
            .get(3)
            .and_then(|f| f.value.trim().parse::<u32>().ok())
            .unwrap_or(self.prefs.autosave_interval_min)
            .max(1);
        self.prefs.legend_bg_opacity = p
            .fields
            .get(4)
            .and_then(|f| f.value.trim().parse::<f64>().ok())
            .unwrap_or(self.prefs.legend_bg_opacity * 100.0)
            .clamp(0.0, 100.0)
            / 100.0;
        gm_ui::set_ui_zoom_percent(self.prefs.ui_zoom);
        let payload = json!({
            "chrome_theme": if self.light { "light" } else { "dark" },
            "canvas_theme": self.prefs.canvas_theme,
            "wheel_zoom": self.prefs.wheel_zoom,
            "autosave": self.prefs.autosave,
            "autosave_interval_min": self.prefs.autosave_interval_min,
            "ui_zoom": self.prefs.ui_zoom,
            "discard_warnings": self.prefs.discard_warnings,
            "export_dir": self.prefs.export_dir,
            "show_readout": self.prefs.show_readout,
            "legend_bg_opacity": self.prefs.legend_bg_opacity,
        });
        crate::actions::save_preferences(&self.prefs);
        self.bridge_best_effort("prefs.set", payload);
        self.modal = None;
        self.status_message = Some("Preferences saved".into());
        cx.notify();
    }

    pub(crate) fn do_undo(&mut self, cx: &mut Context<Self>) {
        if let Some(previous) = self.undo_stack.pop() {
            self.redo_stack.push(crate::AppHistoryState {
                snapshot: self.snapshot.clone(),
                figures: self.figures.clone(),
            });
            self.restore_history(previous);
            self.bridge_best_effort("editor.undo", json!({}));
            self.status_message = Some("Undo".into());
        } else {
            match self.rpc("editor.undo", json!({})) {
                Ok(_) => self.status_message = Some("Undo".into()),
                Err(_) => self.status_message = Some("Nothing to undo".into()),
            }
        }
        cx.notify();
    }

    pub(crate) fn do_redo(&mut self, cx: &mut Context<Self>) {
        if let Some(next) = self.redo_stack.pop() {
            self.undo_stack.push(crate::AppHistoryState {
                snapshot: self.snapshot.clone(),
                figures: self.figures.clone(),
            });
            self.restore_history(next);
            self.bridge_best_effort("editor.redo", json!({}));
            self.status_message = Some("Redo".into());
        } else {
            match self.rpc("editor.redo", json!({})) {
                Ok(_) => self.status_message = Some("Redo".into()),
                Err(_) => self.status_message = Some("Nothing to redo".into()),
            }
        }
        cx.notify();
    }

    pub(crate) fn edit_copy(&mut self, cx: &mut Context<Self>) {
        match self.workspace {
            Workspace::Worksheet => {
                let sel = self.snapshot.worksheet.selection.clone();
                let ws = &self.snapshot.worksheet;
                let mut cols: Vec<usize> = if sel.column_selection {
                    self.selected_column_indices()
                } else {
                    (sel.col_start as usize..=sel.col_end as usize)
                        .filter(|c| *c < ws.columns.len())
                        .collect()
                };
                if cols.is_empty() && !ws.columns.is_empty() {
                    cols.push((sel.active_col as usize).min(ws.columns.len() - 1));
                }
                let row_start = sel.row_start.max(1);
                let row_end = sel.row_end.max(row_start);
                let mut lines = Vec::new();
                for r in row_start..=row_end {
                    if let Some(row) = ws.rows.iter().find(|row| row.index == r) {
                        let mut cells = Vec::with_capacity(cols.len());
                        for c in &cols {
                            cells.push(row.cells.get(*c).cloned().unwrap_or_default());
                        }
                        lines.push(cells.join("\t"));
                    }
                }
                let text = if lines.len() == 1 && lines[0].is_empty() {
                    ws.formula_value.clone()
                } else if lines.is_empty() {
                    ws.formula_value.clone()
                } else {
                    lines.join("\n")
                };
                self.clipboard = text;
                let copied_summary = if cols.len() == 1 && row_start == row_end {
                    format!("Copied {}", ws.active_cell)
                } else {
                    format!(
                        "Copied {} cells ({} × {})",
                        cols.len() * (row_end - row_start + 1) as usize,
                        cols.len(),
                        row_end - row_start + 1
                    )
                };
                self.status_message = Some(copied_summary);
            }
            Workspace::Figure => {
                if let Some(i) = self.selected_plot {
                    if let Some((legend, color)) = self
                        .active_figure()
                        .plots
                        .get(i)
                        .map(|p| (p.legend.clone(), p.color.clone()))
                    {
                        self.clipboard = format!("{legend}\t{color}");
                        self.status_message = Some(format!("Copied plot {legend}"));
                    }
                } else {
                    self.clipboard = self.active_figure().annotation.text.clone();
                    self.status_message = Some("Copied annotation".into());
                }
            }
            Workspace::Timeline => {
                self.clipboard = self.snapshot.timeline.selected.undo_snippet.clone();
                self.status_message = Some("Copied undo snippet".into());
            }
            _ => {
                self.clipboard = self.explorer_selected_name.clone();
                self.status_message = Some("Copied selection".into());
            }
        }
        if !self.clipboard.is_empty() {
            cx.write_to_clipboard(gpui::ClipboardItem::new_string(self.clipboard.clone()));
        }
        cx.notify();
    }

    pub(crate) fn edit_cut(&mut self, cx: &mut Context<Self>) {
        self.edit_copy(cx);
        if self.workspace == Workspace::Worksheet {
            let row = self.snapshot.worksheet.selection.active_row;
            let col = self.snapshot.worksheet.selection.active_col;
            self.push_undo();
            if let Some(r) = self.snapshot.worksheet.rows.iter_mut().find(|r| r.index == row) {
                if let Some(c) = r.cells.get_mut(col as usize) {
                    c.clear();
                }
            }
            self.snapshot.worksheet.formula_value.clear();
            self.snapshot.worksheet.formula_text.clear();
            self.mark_dirty();
            self.status_message = Some("Cut cell".into());
        }
        cx.notify();
    }

    pub(crate) fn edit_paste(&mut self, cx: &mut Context<Self>) {
        let clip = cx
            .read_from_clipboard()
            .and_then(|item| item.text())
            .filter(|text| !text.is_empty())
            .unwrap_or_else(|| self.clipboard.clone());
        if clip.trim().is_empty() {
            self.status_message = Some("Clipboard is empty".into());
            cx.notify();
            return;
        }
        self.clipboard = clip.clone();
        let grid = parse_clipboard_grid(&clip);
        if grid.is_empty() {
            self.status_message = Some("Clipboard is empty".into());
            cx.notify();
            return;
        }
        self.push_undo();
        match self.workspace {
            Workspace::Worksheet => {
                let start_row = self.snapshot.worksheet.selection.active_row.max(1) as usize;
                let start_col = self.snapshot.worksheet.selection.active_col as usize;
                let width = grid.iter().map(Vec::len).max().unwrap_or(0);
                if width == 0 {
                    self.status_message = Some("Clipboard is empty".into());
                    cx.notify();
                    return;
                }
                let mut new_column_names: Vec<String> = Vec::new();
                let (book, sheet, bridge_values, active_cell) = {
                    let ws = &mut self.snapshot.worksheet;
                    let needed_rows = (start_row - 1) + grid.len();
                    while ws.rows.len() < needed_rows {
                        let index = (ws.rows.len() + 1) as u32;
                        ws.rows.push(gm_bridge::Row {
                            index,
                            cells: vec![String::new(); ws.columns.len()],
                            note: String::new(),
                        });
                    }
                    while ws.columns.len() < start_col + width {
                        let idx = ws.columns.len();
                        let name = format!("Y{idx}");
                        new_column_names.push(name.clone());
                        ws.columns.push(Column {
                            letter: crate::actions::column_letter_pub(idx),
                            name,
                            role: "Y".into(),
                            units: String::new(),
                            kind: "Float64".into(),
                            has_formula: false,
                            width: 122.0,
                        });
                        for row in ws.rows.iter_mut() {
                            row.cells.push(String::new());
                        }
                    }
                    for (dr, row_values) in grid.iter().enumerate() {
                        let row_idx = (start_row - 1) + dr;
                        let row = &mut ws.rows[row_idx];
                        while row.cells.len() < ws.columns.len() {
                            row.cells.push(String::new());
                        }
                        for (dc, value) in row_values.iter().enumerate() {
                            row.cells[start_col + dc] = value.clone();
                        }
                    }
                    ws.total_rows = ws.total_rows.max(ws.rows.len() as u32);
                    ws.selection.active_row = start_row as u32;
                    ws.selection.row_start = start_row as u32;
                    ws.selection.row_end = (start_row + grid.len() - 1) as u32;
                    ws.selection.active_col = start_col as u32;
                    ws.selection.col_start = start_col as u32;
                    ws.selection.col_end = (start_col + width - 1) as u32;
                    ws.selection.column_selection = false;
                    ws.selection.selected_columns.clear();
                    ws.active_cell = format!(
                        "{}{}",
                        crate::actions::column_letter_pub(start_col),
                        start_row
                    );
                    ws.formula_value = grid
                        .first()
                        .and_then(|r| r.first())
                        .cloned()
                        .unwrap_or_default();
                    ws.formula_text = ws.formula_value.clone();
                    let bridge_values: Vec<Vec<Value>> = grid
                        .iter()
                        .map(|row| {
                            row.iter()
                                .map(|value| {
                                    let text = value.trim();
                                    if let Ok(n) = text.parse::<f64>() {
                                        json!(n)
                                    } else {
                                        json!(value)
                                    }
                                })
                                .collect()
                        })
                        .collect();
                    (
                        ws.book.clone(),
                        ws.sheet.clone(),
                        bridge_values,
                        ws.active_cell.clone(),
                    )
                };
                self.worksheet_recompute_counts();
                self.refresh_sheet_cache();
                let rows = self.snapshot.worksheet.total_rows;
                let cols = self.snapshot.worksheet.columns.len() as u32;
                if let Some(sheet_ref) = self
                    .snapshot
                    .project
                    .sheets
                    .iter_mut()
                    .find(|s| s.name == sheet)
                {
                    sheet_ref.rows = rows;
                    sheet_ref.cols = cols;
                }
                self.bridge_best_effort(
                    "worksheet.set_cells",
                    json!({
                        "start": active_cell,
                        "sheet": format!("{book}/{sheet}"),
                        "values": bridge_values,
                        "column_names": new_column_names,
                    }),
                );
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Pasted {} × {} block at {active_cell}",
                    grid.len(),
                    width
                ));
            }
            Workspace::Figure => {
                self.active_figure_mut().annotation.text = clip;
                self.mark_dirty();
                self.status_message = Some("Pasted into annotation".into());
            }
            Workspace::Console => {
                self.snapshot.console.input.push_str(&clip);
                self.update_console_suggestions();
                self.status_message = Some("Pasted into console".into());
            }
            Workspace::Analysis => {
                self.status_message = Some("Pasted value".into());
            }
            _ => {
                self.status_message = Some("Pasted".into());
            }
        }
        cx.notify();
    }

    pub(crate) fn delete_selection(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        match self.workspace {
            Workspace::Figure => {
                if let Some(idx) = self.selected_plot.take() {
                    let fig = self.active_figure_mut();
                    if idx < fig.plots.len() {
                        fig.plots.remove(idx);
                        if idx < fig.legend.len() {
                            fig.legend.remove(idx);
                        }
                        self.bridge_best_effort(
                            "graph.remove_plot",
                            json!({"index": idx, "layer": 0}),
                        );
                        self.mark_dirty();
                        self.status_message = Some("Deleted plot".into());
                    }
                } else if self.selected_annotation {
                    self.active_figure_mut().annotation.text.clear();
                    self.selected_annotation = false;
                    self.annotation_editing = None;
                    self.bridge_best_effort("graph.remove_annotation", json!({}));
                    self.mark_dirty();
                    self.status_message = Some("Deleted annotation".into());
                }
            }
            Workspace::Worksheet => {
                let row = self.snapshot.worksheet.selection.active_row;
                let col = self.snapshot.worksheet.selection.active_col;
                if let Some(r) = self.snapshot.worksheet.rows.iter_mut().find(|r| r.index == row) {
                    if let Some(c) = r.cells.get_mut(col as usize) {
                        c.clear();
                    }
                }
                self.snapshot.worksheet.formula_value.clear();
                self.snapshot.worksheet.formula_text.clear();
                self.refresh_sheet_cache();
                self.mark_dirty();
                self.status_message = Some("Cleared cell".into());
            }
            Workspace::Analysis => {
                self.status_message = Some("Analysis output kept in the results log".into());
            }
            Workspace::Console => {
                self.snapshot.console.input.clear();
                self.status_message = Some("Cleared console input".into());
            }
            Workspace::Timeline => {
                self.snapshot.timeline.selected.note.clear();
                self.status_message = Some("Cleared step note".into());
            }
            Workspace::Explorer => self.open_delete_confirm(),
        }
        cx.notify();
    }

    pub(crate) fn add_layer(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let n = self
            .active_figure()
            .layer_name
            .rsplit(' ')
            .next()
            .and_then(|s| s.parse::<u32>().ok())
            .unwrap_or(1)
            + 1;
        let name = format!("Layer {n}");
        self.active_figure_mut().layer_name = name.clone();
        self.bridge_best_effort("graph.add_layer", json!({"name": name}));
        self.mark_dirty();
        self.status_message = Some(format!("Added {name}"));
        cx.notify();
    }

    pub(crate) fn add_annotation(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        self.selected_annotation = true;
        self.selected_plot = None;
        let fig = self.active_figure_mut();
        if fig.annotation.text.trim().is_empty() {
            fig.annotation.text = "Annotation".into();
        }
        let x = (fig.x_range[0] + fig.x_range[1]) * 0.5;
        let y = (fig.y_range[0] + fig.y_range[1]) * 0.75;
        fig.annotation.x = x;
        fig.annotation.y = y;
        fig.annotation.leader_x = x;
        fig.annotation.leader_y = y;
        self.annotation_editing = Some(fig.annotation.text.clone());
        self.bridge_best_effort(
            "graph.add_annotation",
            json!({"text": "Annotation", "x": x, "y": y}),
        );
        self.workspace = Workspace::Figure;
        self.mark_dirty();
        self.status_message = Some("Edit annotation text and press Enter".into());
        cx.notify();
    }

    pub(crate) fn add_refline_with(
        &mut self,
        axis: &str,
        value: f64,
        label: &str,
        cx: &mut Context<Self>,
    ) {
        self.push_undo();
        self.active_figure_mut().reflines.push(gm_bridge::RefLine {
            axis: axis.to_string(),
            value,
            label: label.to_string(),
        });
        self.bridge_best_effort(
            "graph.add_refline",
            json!({"axis": axis, "value": value, "label": label}),
        );
        self.mark_dirty();
        self.status_message = Some(format!(
            "Added {} reference line at {value:.3}{}",
            if axis == "h" { "horizontal" } else { "vertical" },
            if label.trim().is_empty() {
                String::new()
            } else {
                format!(" · {label}")
            }
        ));
        cx.notify();
    }

    pub(crate) fn open_add_refline_modal(&mut self, axis: &str) {
        if !self.has_graph() {
            self.modal = None;
            return;
        }
        let fig = self.active_figure();
        let default = if axis == "h" {
            (fig.y_range[0] + fig.y_range[1]) * 0.5
        } else {
            (fig.x_range[0] + fig.x_range[1]) * 0.5
        };
        let title = if axis == "h" {
            "Add horizontal reference line"
        } else {
            "Add vertical reference line"
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: title.into(),
            intro: format!(
                "Value is in {} coordinates. Label is optional.",
                if axis == "h" { "Y" } else { "X" }
            ),
            fields: vec![
                FormField {
                    label: "Value".into(),
                    value: format!("{default:.3}"),
                    mono: true,
                },
                FormField {
                    label: "Label (optional)".into(),
                    value: String::new(),
                    mono: false,
                },
            ],
            active: 0,
            action: if axis == "h" {
                FormAction::AddHRefLine
            } else {
                FormAction::AddVRefLine
            },
            result: None,
        }));
    }

    pub(crate) fn delete_refline(&mut self, idx: usize, cx: &mut Context<Self>) {
        if idx >= self.active_figure().reflines.len() {
            return;
        }
        self.push_undo();
        self.active_figure_mut().reflines.remove(idx);
        self.bridge_best_effort("graph.remove_refline", json!({"index": idx}));
        self.mark_dirty();
        self.status_message = Some("Deleted reference line".into());
        cx.notify();
    }

    pub(crate) fn begin_legend_opacity(&mut self, value: f64, cx: &mut Context<Self>) {
        if !self.has_graph() {
            return;
        }
        if let Some(edit) = self.editing.take() {
            self.commit_edit(edit, cx);
        }
        self.push_undo();
        self.opacity_drag = true;
        self.set_legend_opacity(value, cx);
    }

    pub(crate) fn set_legend_opacity(&mut self, value: f64, cx: &mut Context<Self>) {
        if !self.has_graph() {
            return;
        }
        let value = value.clamp(0.0, 1.0);
        let fig = self.active_figure_mut();
        if (fig.legend_bg_opacity - value).abs() < 1e-4 {
            return;
        }
        fig.legend_bg_opacity = value;
        self.bridge_best_effort(
            "graph.apply",
            json!({"fields": {"legend_bg_opacity": value}}),
        );
        self.mark_dirty();
        self.status_message = Some(format!("Legend background opacity → {:.0}%", value * 100.0));
        cx.notify();
    }

    pub(crate) fn toggle_live(&mut self, cx: &mut Context<Self>) {
        let running = self.snapshot.project.live.live;
        if running {
            self.bridge_best_effort("live.stop", json!({}));
            let live = &mut self.snapshot.project.live;
            live.live = false;
            live.detail = "paused".into();
            self.status_message = Some("Live feed paused".into());
        } else {
            let source = self.snapshot.project.live.source.clone();
            let target = self.snapshot.project.live.target.clone();
            let result = self.rpc(
                "live.start",
                json!({"source": source, "target": target, "hz": 2.0}),
            );
            let live = &mut self.snapshot.project.live;
            live.live = true;
            live.detail = "live feed".into();
            self.status_message = Some(match result {
                Ok(_) => "Live feed started".into(),
                Err(err) => format!("Live feed started (local) · {err}"),
            });
        }
        cx.notify();
    }

    pub(crate) fn open_add_plot_modal(&mut self) {
        let ws = &self.snapshot.worksheet;
        let sheet = format!("{}/{}", ws.book, ws.sheet);
        let x_col = ws
            .columns
            .iter()
            .find(|c| c.role == "X")
            .or_else(|| ws.columns.first())
            .map(|c| c.name.clone())
            .unwrap_or_else(|| "X".into());
        let y_col = ws
            .columns
            .iter()
            .skip(1)
            .map(|c| c.name.clone())
            .next()
            .unwrap_or_else(|| "Y".into());
        self.modal = Some(Modal::Form(ModalForm {
            title: "Add plot".into(),
            intro: "Plot a column pair from a worksheet onto the active graph.".into(),
            fields: vec![
                FormField {
                    label: "Sheet".into(),
                    value: sheet,
                    mono: true,
                },
                FormField {
                    label: "X column".into(),
                    value: x_col,
                    mono: false,
                },
                FormField {
                    label: "Y column".into(),
                    value: y_col,
                    mono: false,
                },
                FormField {
                    label: "Legend".into(),
                    value: String::new(),
                    mono: false,
                },
                FormField {
                    label: "Style".into(),
                    value: "line+symbol".into(),
                    mono: true,
                },
            ],
            active: 0,
            action: FormAction::AddPlot,
            result: None,
        }));
    }

    pub(crate) fn add_plot_from_form(&mut self, values: &[String], cx: &mut Context<Self>) {
        self.push_undo();
        let sheet = values.first().cloned().unwrap_or_else(|| "Book1/Sheet1".into());
        let x_name = values.get(1).cloned().unwrap_or_else(|| "X".into());
        let y_name = values.get(2).cloned().unwrap_or_else(|| "Y".into());
        let legend = values
            .get(3)
            .cloned()
            .filter(|s| !s.trim().is_empty())
            .unwrap_or_else(|| y_name.clone());
        let style = values.get(4).cloned().unwrap_or_else(|| "line+symbol".into());
        let ws = &self.snapshot.worksheet;
        let x_idx = ws.columns.iter().position(|c| c.name == x_name).unwrap_or(0);
        let y_idx = ws
            .columns
            .iter()
            .position(|c| c.name == y_name)
            .unwrap_or_else(|| if ws.columns.len() > 1 { 1 } else { 0 });
        let mut points: Vec<[f64; 2]> = ws
            .rows
            .iter()
            .filter_map(|r| {
                let x = r.cells.get(x_idx)?.trim().parse::<f64>().ok()?;
                let y = r.cells.get(y_idx)?.trim().parse::<f64>().ok()?;
                Some([x, y])
            })
            .collect();
        if points.len() < 2 {
            points = (0..48)
                .map(|i| {
                    let x = i as f64 * 10.0 / 47.0;
                    [x, (x * 1.5).sin() * (-0.15 * x).exp()]
                })
                .collect();
        }
        let colors = [
            "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
        ];
        let fig = self.active_figure_mut();
        let color = colors[fig.plots.len() % colors.len()].to_string();
        let symbol = if style.contains("symbol") { "circle" } else { "" };
        fig.plots.push(Plot {
            name: legend.clone(),
            style: format!("Line + symbols · {} pts", points.len()),
            style_kind: style.clone(),
            legend: legend.clone(),
            color: color.clone(),
            symbol: symbol.into(),
            points,
line_width: 2.0,
            symbol_size: 7.0,
            line_style: "solid".into(),
            hidden: false,
            fill: false,
        });
        fig.legend.push(gm_bridge::LegendEntry {
            name: legend.clone(),
            color,
            symbol: !symbol.is_empty(),
        });
        let bounds: Vec<f64> = fig.plots.iter().flat_map(|p| p.points.iter().map(|p| p[1])).collect();
        if let (Some(min), Some(max)) = (
            bounds.iter().cloned().fold(None, |a: Option<f64>, b| Some(a.map_or(b, |a| a.min(b)))),
            bounds.iter().cloned().fold(None, |a: Option<f64>, b| Some(a.map_or(b, |a| a.max(b)))),
        ) {
            let pad = ((max - min) * 0.08).max(0.01);
            fig.y_range = [min - pad, max + pad];
        }
        self.bridge_best_effort(
            "graph.add_plot",
            json!({"sheet": sheet, "x": x_name, "y": y_name, "legend": legend, "style": style}),
        );
        self.sync_figures();
        self.mark_dirty();
        self.workspace = Workspace::Figure;
        self.status_message = Some(format!("Added plot {legend}"));
        cx.notify();
    }

    pub(crate) fn open_rename_modal(&mut self) {
        let current = if self.explorer_selected_name.is_empty() {
            self.snapshot.worksheet.sheet.clone()
        } else {
            self.explorer_selected_name.clone()
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: "Rename object".into(),
            intro: "Enter a new name for the selected object.".into(),
            fields: vec![FormField {
                label: "Name".into(),
                value: current,
                mono: false,
            }],
            active: 0,
            action: FormAction::RenameObject,
            result: None,
        }));
    }

    pub(crate) fn open_delete_confirm(&mut self) {
        let kind = if self.explorer_selected_kind.is_empty() {
            "worksheet".to_string()
        } else {
            self.explorer_selected_kind.clone()
        };
        let name = if self.explorer_selected_name.is_empty() {
            self.snapshot.worksheet.sheet.clone()
        } else {
            self.explorer_selected_name.clone()
        };
        self.modal = Some(Modal::Confirm(ConfirmModal {
            title: format!("Delete {kind}"),
            message: format!("Delete “{name}”? This can be undone with ⌘Z."),
            action: ConfirmAction::DeleteObject,
        }));
    }

    pub(crate) fn open_object_actions(&mut self) {
        self.modal = Some(Modal::Picker(PickerModal {
            title: format!("Actions · {}", self.explorer_selected_name),
            options: vec!["Rename…".into(), "Duplicate".into(), "Delete…".into()],
            current: 0,
            action: PickerAction::ObjectActions,
        }));
    }

    pub(crate) fn confirm_action(&mut self, action: ConfirmAction, cx: &mut Context<Self>) {
        match action {
            ConfirmAction::DeleteObject => self.delete_selected_object(cx),
            ConfirmAction::CloseGraph(idx) => self.close_graph(idx, cx),
            ConfirmAction::ClearRecent => {
                self.push_undo();
                self.snapshot.explorer.recent.clear();
                self.snapshot.project.recent.clear();
                self.status_message = Some("Recent projects cleared".into());
            }
            ConfirmAction::NewProject => {
                self.modal = None;
                self.new_project_now(cx);
            }
            ConfirmAction::OpenPath(path) => {
                self.modal = None;
                self.open_project_path_now(&path, cx);
            }
        }
        self.modal = None;
        cx.notify();
    }

    pub(crate) fn refresh_explorer_object(&mut self) {
        let kind = self.explorer_selected_kind.clone();
        let name = self.explorer_selected_name.clone();
        match kind.as_str() {
            "sheet" => {
                let ws = self.snapshot.worksheet.clone();
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = "WORKSHEET".into();
                obj.book = ws.book.clone();
                obj.metrics = vec![
                    gm_bridge::Metric {
                        label: "ROWS".into(),
                        value: ws.total_rows.to_string(),
                        caption: "".into(),
                    },
                    gm_bridge::Metric {
                        label: "COLUMNS".into(),
                        value: ws.columns.len().to_string(),
                        caption: format!("{} formula", ws.formula_count),
                    },
                    gm_bridge::Metric {
                        label: "NUMERIC".into(),
                        value: ws.numeric_count.to_string(),
                        caption: "numeric columns".into(),
                    },
                    gm_bridge::Metric {
                        label: "FORMULAS".into(),
                        value: ws.formula_count.to_string(),
                        caption: "computed".into(),
                    },
                ];
                obj.columns = ws
                    .columns
                    .iter()
                    .map(|c| gm_bridge::ObjectColumn {
                        letter: c.letter.clone(),
                        name: c.name.clone(),
                        role: c.role.clone(),
                        units: c.units.clone(),
                        values: ws.total_rows.to_string(),
                        source: if c.has_formula {
                            "Formula column".into()
                        } else {
                            "Imported or generated".into()
                        },
                        is_formula: c.has_formula,
                    })
                    .collect();
                obj.properties = vec![
                    gm_bridge::PropertyRow {
                        label: "Type".into(),
                        value: "Worksheet".into(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Workbook".into(),
                        value: ws.book.clone(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Rows".into(),
                        value: ws.total_rows.to_string(),
                        mono: true,
                    },
                    gm_bridge::PropertyRow {
                        label: "Columns".into(),
                        value: ws.columns.len().to_string(),
                        mono: true,
                    },
                    gm_bridge::PropertyRow {
                        label: "Formulas".into(),
                        value: ws.formula_count.to_string(),
                        mono: true,
                    },
                ];
                self.snapshot.explorer.selected_footer =
                    format!("Object selected · {name}");
                self.snapshot.project.active_sheet = self
                    .snapshot
                    .project
                    .sheets
                    .iter()
                    .position(|s| s.name == name)
                    .unwrap_or(self.snapshot.project.active_sheet);
            }
            "graph" => {
                let fig = self.active_figure().clone();
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = "GRAPH".into();
                obj.book = fig.graph_type.clone();
                obj.metrics = vec![
                    gm_bridge::Metric {
                        label: "PLOTS".into(),
                        value: fig.plots.len().to_string(),
                        caption: "series".into(),
                    },
                    gm_bridge::Metric {
                        label: "LOM".into(),
                        value: fig.plots.iter().map(|p| p.points.len()).sum::<usize>().to_string(),
                        caption: "points".into(),
                    },
                    gm_bridge::Metric {
                        label: "WIDTH".into(),
                        value: format!("{} mm", fig.width_mm as i32),
                        caption: format!("{} DPI", fig.dpi),
                    },
                    gm_bridge::Metric {
                        label: "LAYERS".into(),
                        value: "1".into(),
                        caption: fig.layer_name.clone(),
                    },
                ];
                obj.columns.clear();
                obj.properties = vec![
                    gm_bridge::PropertyRow {
                        label: "Type".into(),
                        value: "Graph".into(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Graph type".into(),
                        value: fig.graph_type.clone(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Journal".into(),
                        value: fig.journal.clone(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Paper".into(),
                        value: fig.paper_label.clone(),
                        mono: false,
                    },
                ];
                self.snapshot.explorer.selected_footer =
                    format!("Object selected · {name}");
            }
            _ => {
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = kind.to_uppercase();
                obj.book = self.snapshot.project.name.clone();
                self.snapshot.explorer.selected_footer =
                    format!("Object selected · {name}");
            }
        }
    }

    pub(crate) fn select_explorer_object(&mut self, kind: &str, label: &str, cx: &mut Context<Self>) {
        if matches!(kind, "workbook" | "group" | "project") {
            for row in self.snapshot.explorer.tree.iter_mut() {
                if row.kind == kind && row.label == label {
                    row.expanded = !row.expanded;
                }
            }
            cx.notify();
            return;
        }
        self.explorer_selected_kind = kind.to_string();
        self.explorer_selected_name = label.to_string();
        for row in self.snapshot.explorer.tree.iter_mut() {
            row.selected = row.kind == kind && row.label == label;
        }
        match kind {
            "graph" => {
                if let Some(idx) = self
                    .snapshot
                    .project
                    .graphs
                    .iter()
                    .position(|g| g.name == label)
                {
                    if idx < self.figures.len() {
                        self.active_tab = idx;
                        self.sync_figures();
                    }
                }
                self.refresh_explorer_object();
            }
            "sheet" => {
                if let Some(idx) = self
                    .snapshot
                    .project
                    .sheets
                    .iter()
                    .position(|s| s.name == label)
                {
                    self.switch_sheet(idx, cx);
                    self.workspace = Workspace::Explorer;
                }
                self.refresh_explorer_object();
            }
            "script" => {
                if let Some(idx) = self
                    .snapshot
                    .console
                    .scripts
                    .iter()
                    .position(|s| s.name == label)
                {
                    self.selected_script = Some(idx);
                }
                self.refresh_explorer_object();
                self.status_message = Some(format!("Selected script {label}"));
            }
            _ => {}
        }
        cx.notify();
    }

    pub(crate) fn select_analysis_tool(&mut self, id: &str) {
        self.analysis_tool = id.to_string();
        let groups = self.snapshot.analysis.groups.clone();
        let mut title = id.to_string();
        let mut icon = "waves".to_string();
        let mut group_name = String::new();
        for group in &groups {
            for tool in &group.tools {
                if tool.id == id {
                    title = tool.name.clone();
                    icon = tool.icon.clone();
                    group_name = group.label.clone();
                }
            }
        }
        for group in self.snapshot.analysis.groups.iter_mut() {
            for tool in group.tools.iter_mut() {
                tool.active = tool.id == id;
            }
        }
        self.snapshot.analysis.selected_tool = gm_bridge::SelectedTool {
            title: title.clone(),
            subtitle: format!("{group_name} · schema-driven setup"),
            badge: id.to_uppercase(),
            icon,
        };
        self.snapshot.analysis.form = analysis_form_for(id, self);
        self.snapshot.analysis.toggles = analysis_toggles_for(id);
        self.snapshot.analysis.form_note = format!(
            "Configure inputs for {} and press ⌘↵ or Run analysis.",
            title
        );
        self.status_message = Some(format!("Analysis tool → {title}"));
    }

    pub(crate) fn reset_analysis_form(&mut self, cx: &mut Context<Self>) {
        let id = self.analysis_tool.clone();
        self.snapshot.analysis.form = analysis_form_for(&id, self);
        self.snapshot.analysis.toggles = analysis_toggles_for(&id);
        self.status_message = Some("Analysis form reset".into());
        cx.notify();
    }

    pub(crate) fn run_analysis(&mut self, cx: &mut Context<Self>) {
        let tool = self.analysis_tool.clone();
        let form = self.snapshot.analysis.form.clone();
        let get_val = |label: &str| -> Option<String> {
            form.iter()
                .find(|f| f.label == label)
                .map(|f| f.value.clone())
        };
        let sheet = get_val("Sheet").unwrap_or_else(|| "Book1/Sheet1".into());
        let x_col = get_val("X column")
            .unwrap_or_else(|| "X".into())
            .split('·')
            .next()
            .unwrap_or("X")
            .trim()
            .to_string();
        let y_col = get_val("Y column")
            .unwrap_or_else(|| "Signal".into())
            .split('·')
            .next()
            .unwrap_or("Signal")
            .trim()
            .to_string();
        let mut params = json!({
            "tool": tool,
            "sheet": sheet.replace(" / ", "/"),
            "x": x_col,
            "y": y_col,
        });
        if let Some(v) = get_val("Prominence") {
            if let Ok(n) = v.parse::<f64>() {
                params["prominence"] = json!(n);
            }
        }
        if let Some(v) = get_val("Min distance") {
            if let Ok(n) = v.parse::<i64>() {
                params["distance"] = json!(n);
            }
        }
        if let Some(v) = get_val("Min width") {
            if let Ok(n) = v.parse::<f64>() {
                params["width"] = json!(n);
            }
        }
        if let Some(v) = get_val("Max peaks") {
            if let Ok(n) = v.parse::<i64>() {
                params["max_peaks"] = json!(n);
            }
        }
        if let Some(v) = get_val("Method") {
            params["method"] = json!(v);
        }
        if let Some(v) = get_val("Window") {
            if let Ok(n) = v.parse::<i64>() {
                params["window"] = json!(n);
            }
        }
        if let Some(v) = get_val("Order") {
            if let Ok(n) = v.parse::<i64>() {
                params["order"] = json!(n);
            }
        }
        if let Some(v) = get_val("Points") {
            if let Ok(n) = v.parse::<i64>() {
                params["points"] = json!(n);
            }
        }
        if let Some(v) = get_val("Cutoff") {
            if let Ok(n) = v.parse::<f64>() {
                params["cutoff"] = json!(n);
            }
        }
        for toggle in &self.snapshot.analysis.toggles {
            match toggle.label.as_str() {
                "Subtract baseline" => params["subtract_baseline"] = json!(toggle.on),
                "Detect negative peaks" => params["negative"] = json!(toggle.on),
                "Refine peak centres" => params["refine"] = json!(toggle.on),
                _ => {}
            }
        }
        match self.rpc("analysis.run", params) {
            Ok(result) => {
                self.last_analysis = Some(result.clone());
                self.analysis_history.push(result.clone());
                self.apply_analysis_result(&result);
                self.status_message = Some(format!(
                    "{} complete · {} result rows",
                    self.snapshot.analysis.results.title,
                    self.snapshot.analysis.results.rows.len()
                ));
            }
            Err(err) => {
                self.apply_analysis_local_fallback();
                self.notify_error(format!("Analysis ran locally (bridge: {err})"), cx);
            }
        }
        cx.notify();
    }

    pub(crate) fn analysis_sheet_targets(&self) -> Vec<(String, String)> {
        let mut targets = Vec::new();
        let mut book = String::new();
        for row in &self.snapshot.explorer.tree {
            match row.kind.as_str() {
                "workbook" => book = row.label.clone(),
                "sheet" if !book.is_empty() => targets.push((book.clone(), row.label.clone())),
                _ => {}
            }
        }
        let ws = &self.snapshot.worksheet;
        if !targets
            .iter()
            .any(|(b, s)| b == &ws.book && s == &ws.sheet)
        {
            targets.push((ws.book.clone(), ws.sheet.clone()));
        }
        targets
    }

    pub(crate) fn resolved_analysis_sheet(&self) -> (String, String) {
        let raw = self.snapshot.analysis.results.sheet_selector.trim();
        let parsed = raw
            .split_once(" / ")
            .or_else(|| raw.split_once('/'))
            .map(|(b, s)| (b.trim().to_string(), s.trim().to_string()));
        if let Some((book, sheet)) = parsed {
            if self
                .analysis_sheet_targets()
                .iter()
                .any(|(b, s)| b == &book && s == &sheet)
            {
                return (book, sheet);
            }
        }
        let ws = &self.snapshot.worksheet;
        (ws.book.clone(), ws.sheet.clone())
    }

    pub(crate) fn selected_analysis_curve(&self) -> Option<(String, Vec<f64>, Vec<f64>)> {
        let result = self.last_analysis.as_ref()?;
        let curves = analysis_curves(result);
        if curves.is_empty() {
            return None;
        }
        let selected = self.snapshot.analysis.results.curve_selector.as_str();
        curves
            .iter()
            .find(|(name, _, _)| name == selected)
            .cloned()
            .or_else(|| curves.first().cloned())
    }

    pub(crate) fn analysis_curve_names(&self) -> Vec<String> {
        self.last_analysis
            .as_ref()
            .map(|r| analysis_curves(r).into_iter().map(|(n, _, _)| n).collect())
            .unwrap_or_default()
    }

    fn ensure_analysis_graph(&mut self) {
        if self.has_graph() {
            return;
        }
        let idx = self.figures.len();
        let graph_name = format!("Graph {}", idx + 1);
        let fig = self.blank_figure(idx, &graph_name);
        self.figures.push(fig);
        self.active_tab = idx;
        self.sync_figures();
        let created = self.active_figure().clone();
        self.bridge_best_effort(
            "graph.create",
            json!({
                "name": graph_name,
                "title": created.title,
                "graph_type": "simple",
            }),
        );
        self.bridge_best_effort(
            "graph.apply",
            json!({"fields": {
                "title": created.title,
                "subtitle": created.subtitle,
                "journal": created.journal,
                "paper_label": created.paper_label,
                "width_mm": created.width_mm,
                "height_mm": created.height_mm,
                "dpi": created.dpi,
                "show_title": created.show_title,
                "show_subtitle": created.show_subtitle,
                "legend_border": created.legend_border,
                "legend_x": created.legend_x,
                "legend_y": created.legend_y,
                "legend_bg_opacity": created.legend_bg_opacity,
            }}),
        );
    }

    pub(crate) fn apply_analysis_result(&mut self, result: &Value) {
        let tool_title = result
            .get("title")
            .and_then(Value::as_str)
            .unwrap_or("Analysis")
            .to_string();
        let kind = result
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("result")
            .to_uppercase();
        let summary = result.get("summary").cloned().unwrap_or_else(|| json!({}));
        let tables = result.get("tables").cloned().unwrap_or_else(|| json!({}));
        let curves = result.get("curves").cloned().unwrap_or_else(|| json!({}));
        let res = &mut self.snapshot.analysis.results;
        res.title = tool_title;
        res.badge = kind;
        res.run_label = "RUN NOW".into();
        res.provenance = "Provenance log updated · just now".into();
        let mut metrics = Vec::new();
        if let Some(obj) = summary.as_object() {
            for (k, v) in obj.iter().take(4) {
                let value = match v {
                    Value::Number(n) => {
                        if let Some(f) = n.as_f64() {
                            if f.fract() == 0.0 {
                                format!("{f:.0}")
                            } else {
                                format!("{f:.3}")
                            }
                        } else {
                            n.to_string()
                        }
                    }
                    Value::String(s) => s.clone(),
                    other => other.to_string(),
                };
                metrics.push(gm_bridge::Metric {
                    label: k.to_uppercase(),
                    value,
                    caption: String::new(),
                });
            }
        }
        if metrics.is_empty() {
            metrics.push(gm_bridge::Metric {
                label: "STATUS".into(),
                value: "OK".into(),
                caption: "analysis complete".into(),
            });
        }
        res.metrics = metrics;
        let table = tables
            .as_object()
            .and_then(|o| o.values().next())
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let mut rows_out = Vec::new();
        let mut columns = Vec::new();
        if let Some(header) = table.first().and_then(Value::as_array) {
            columns = header
                .iter()
                .map(|v| v.as_str().unwrap_or("").to_string())
                .collect();
        }
        for (i, row) in table.iter().skip(1).enumerate() {
            if let Some(cells) = row.as_array() {
                let n = cells.first().and_then(|v| v.as_u64()).unwrap_or((i + 1) as u64) as u32;
                let values: Vec<String> = cells
                    .iter()
                    .skip(1)
                    .map(|v| match v {
                        Value::String(s) => s.clone(),
                        other => other.to_string(),
                    })
                    .collect();
                rows_out.push(gm_bridge::AnalysisRow { n, values });
            }
        }
        if columns.is_empty() {
            columns = vec!["Peak".into(), "X".into(), "Y".into(), "Height".into()];
        }
        res.columns = columns;
        res.rows = rows_out;
        res.selected_row = 0;
        let mut curve_names: Vec<String> = curves
            .as_object()
            .map(|o| o.keys().cloned().collect())
            .unwrap_or_default();
        curve_names.sort();
        let parse_pts = |name: &str| -> Vec<[f64; 2]> {
            curves
                .get(name)
                .and_then(|c| {
                    let xs = c.get("x").and_then(Value::as_array)?;
                    let ys = c.get("y").and_then(Value::as_array)?;
                    Some(
                        xs.iter()
                            .zip(ys.iter())
                            .filter_map(|(x, y)| Some([x.as_f64()?, y.as_f64()?]))
                            .collect::<Vec<_>>(),
                    )
                })
                .unwrap_or_default()
        };
        if let Some(first) = curve_names.first() {
            res.preview_curve = parse_pts(first);
            res.curve_selector = first.clone();
        } else if !res.curve_selector.is_empty() {
            res.curve_selector.clear();
        }
        let ws_label = format!(
            "{} / {}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        res.sheet_selector = ws_label;
        if let Some(second) = curve_names.get(1) {
            res.preview_fit = parse_pts(second);
        } else {
            res.preview_fit = res.preview_curve.clone();
        }
        if res.preview_curve.is_empty() {
            let ws = &self.snapshot.worksheet;
            let x_idx = 0usize;
            let y_idx = ws
                .columns
                .iter()
                .position(|c| c.name == "Signal")
                .unwrap_or_else(|| if ws.columns.len() > 1 { 1 } else { 0 });
            res.preview_curve = ws
                .rows
                .iter()
                .filter_map(|r| {
                    Some([
                        r.cells.get(x_idx)?.parse::<f64>().ok()?,
                        r.cells.get(y_idx)?.parse::<f64>().ok()?,
                    ])
                })
                .collect();
        }
        let xs: Vec<f64> = res.preview_curve.iter().map(|p| p[0]).collect();
        let ys: Vec<f64> = res.preview_curve.iter().map(|p| p[1]).collect();
        res.preview_x_max = xs.iter().cloned().fold(0.0_f64, f64::max).max(1.0);
        res.preview_y_min = ys.iter().cloned().fold(0.0_f64, f64::min).min(-1.0);
        res.preview_y_max = ys.iter().cloned().fold(0.0_f64, f64::max).max(1.0);
        let mut peaks = Vec::new();
        for row in &res.rows {
            if row.values.len() >= 2 {
                if let (Ok(x), Ok(y)) = (row.values[0].parse::<f64>(), row.values[1].parse::<f64>()) {
                    peaks.push([x, y]);
                }
            }
        }
        res.preview_peaks = peaks;
        res.preview_title = format!("{} · {}", res.title, self.snapshot.worksheet.sheet);
        res.preview_series_label = self.snapshot.worksheet.sheet.clone();
        res.preview_fit_label = "Fit".into();
        res.subtitle = format!(
            "{} results · {} · {} points",
            res.rows.len(),
            self.snapshot.worksheet.sheet,
            res.preview_curve.len()
        );
    }

    pub(crate) fn apply_analysis_local_fallback(&mut self) {
        let rows: Vec<Vec<String>> = self
            .snapshot
            .worksheet
            .rows
            .iter()
            .take(5)
            .enumerate()
            .map(|(i, r)| {
                vec![
                    (i + 1).to_string(),
                    r.cells.first().cloned().unwrap_or_default(),
                    r.cells.get(1).cloned().unwrap_or_default(),
                ]
            })
            .collect();
        let payload = json!({
            "title": self.snapshot.analysis.selected_tool.title,
            "kind": self.analysis_tool,
            "summary": {"Points": self.snapshot.worksheet.rows.len()},
            "tables": {"Result": rows},
            "curves": {}
        });
        self.apply_analysis_result(&payload);
    }

    fn add_curve_columns(
        &mut self,
        curve_name: &str,
        xs: &[f64],
        ys: &[f64],
        target_book: &str,
        target_sheet: &str,
    ) -> (String, String) {
        let existing: Vec<String> = self
            .snapshot
            .worksheet
            .columns
            .iter()
            .map(|c| c.name.clone())
            .collect();
        let target_is_current = target_book == self.snapshot.worksheet.book
            && target_sheet == self.snapshot.worksheet.sheet;
        let base_x = format!("{curve_name}_X");
        let base_y = format!("{curve_name}_Y");
        if target_is_current
            && existing.iter().any(|n| n == &base_x)
            && existing.iter().any(|n| n == &base_y)
        {
            return (base_x, base_y);
        }
        let unique_name = |base: &str, used: &[String]| -> String {
            if !used.iter().any(|n| n == base) {
                return base.to_string();
            }
            let mut n = 2usize;
            loop {
                let candidate = format!("{base}_{n}");
                if !used.iter().any(|x| x == &candidate) {
                    return candidate;
                }
                n += 1;
            }
        };
        let x_name = unique_name(&base_x, &existing);
        let mut used = existing;
        used.push(x_name.clone());
        let y_name = unique_name(&base_y, &used);
        if target_is_current {
            let ws = &mut self.snapshot.worksheet;
            let needed = ws.rows.len().max(xs.len()).max(ys.len());
            while ws.rows.len() < needed {
                let index = (ws.rows.len() + 1) as u32;
                ws.rows.push(gm_bridge::Row {
                    index,
                    cells: vec![String::new(); ws.columns.len()],
                    note: String::new(),
                });
            }
            let x_idx = ws.columns.len();
            ws.columns.push(Column {
                letter: crate::actions::column_letter_pub(x_idx),
                name: x_name.clone(),
                role: "X".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            });
            let y_idx = ws.columns.len();
            ws.columns.push(Column {
                letter: crate::actions::column_letter_pub(y_idx),
                name: y_name.clone(),
                role: "Y".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            });
            for (i, row) in ws.rows.iter_mut().enumerate() {
                while row.cells.len() < ws.columns.len() {
                    row.cells.push(String::new());
                }
                if let Some(v) = xs.get(i) {
                    row.cells[x_idx] = format!("{v:.4}");
                }
                if let Some(v) = ys.get(i) {
                    row.cells[y_idx] = format!("{v:.4}");
                }
            }
            ws.total_rows = ws.total_rows.max(needed as u32);
        }
        let mut columns_payload = serde_json::Map::new();
        columns_payload.insert(x_name.clone(), json!({"y": xs, "role": "X"}));
        columns_payload.insert(y_name.clone(), json!({"y": ys, "role": "Y"}));
        let sheet_name = format!("{target_book}/{target_sheet}");
        let _ = self.rpc(
            "analysis.add_columns",
            json!({"sheet": sheet_name, "columns": columns_payload}),
        );
        if target_is_current {
            self.worksheet_recompute_counts();
            self.refresh_sheet_cache();
            let rows = self.snapshot.worksheet.total_rows;
            let cols = self.snapshot.worksheet.columns.len() as u32;
            if let Some(sheet) = self
                .snapshot
                .project
                .sheets
                .iter_mut()
                .find(|s| s.name == target_sheet)
            {
                sheet.rows = rows;
                sheet.cols = cols;
            }
        }
        (x_name, y_name)
    }

    pub(crate) fn analysis_add_columns(&mut self, cx: &mut Context<Self>) {
        let Some(_result) = self.last_analysis.clone() else {
            self.notify_error("Run an analysis before adding columns", cx);
            return;
        };
        let Some((curve_name, xs, ys)) = self.selected_analysis_curve() else {
            self.notify_error("Run an analysis that produces a curve first", cx);
            return;
        };
        let (target_book, target_sheet) = self.resolved_analysis_sheet();
        self.push_undo();
        let (x_name, y_name) =
            self.add_curve_columns(&curve_name, &xs, &ys, &target_book, &target_sheet);
        self.mark_dirty();
        self.status_message = Some(format!(
            "Added {x_name}, {y_name} to {target_book} / {target_sheet}"
        ));
        cx.notify();
    }

    pub(crate) fn analysis_plot_curve(&mut self, cx: &mut Context<Self>) {
        let Some(_result) = self.last_analysis.clone() else {
            self.notify_error("Run an analysis before plotting", cx);
            return;
        };
        let Some((curve_name, xs, ys)) = self.selected_analysis_curve() else {
            self.notify_error("Run an analysis that produces a curve first", cx);
            return;
        };
        let points: Vec<[f64; 2]> = xs
            .iter()
            .zip(ys.iter())
            .map(|(x, y)| [*x, *y])
            .collect();
        if points.len() < 2 {
            self.notify_error("Analysis curve has too few points to plot", cx);
            return;
        }
        let (target_book, target_sheet) = self.resolved_analysis_sheet();
        self.push_undo();
        let (x_name, y_name) =
            self.add_curve_columns(&curve_name, &xs, &ys, &target_book, &target_sheet);
        self.ensure_analysis_graph();
        let layer_name = if self.active_figure().plots.is_empty() {
            None
        } else {
            let current = self.active_figure().layer_name.clone();
            let n = current
                .rsplit(' ')
                .next()
                .and_then(|s| s.parse::<u32>().ok())
                .unwrap_or(1)
                + 1;
            Some(format!("Layer {n}"))
        };
        let colors = [
            "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
        ];
        {
            let fig = self.active_figure_mut();
            if let Some(name) = &layer_name {
                fig.layer_name = name.clone();
            }
            let color = colors[fig.plots.len() % colors.len()].to_string();
            fig.plots.push(Plot {
                name: curve_name.clone(),
                style: format!("Line · {} pts", points.len()),
                style_kind: "line".into(),
                legend: curve_name.clone(),
                color: color.clone(),
                symbol: String::new(),
                points,
line_width: 2.0,
                symbol_size: 7.0,
                line_style: "solid".into(),
                hidden: false,
                fill: false,
            });
            fig.legend.push(gm_bridge::LegendEntry {
                name: curve_name.clone(),
                color,
                symbol: false,
            });
        }
        self.sync_figures();
        self.mark_dirty();
        self.bridge_best_effort(
            "analysis.plot_curve",
            json!({
                "sheet": format!("{target_book}/{target_sheet}"),
                "x": x_name,
                "y": y_name,
                "legend": curve_name,
                "layer_name": layer_name.unwrap_or_default(),
            }),
        );
        self.workspace = Workspace::Figure;
        self.status_message = Some(format!("Plotted {curve_name} on active graph"));
        cx.notify();
    }

    pub(crate) fn analysis_annotate(&mut self, cx: &mut Context<Self>) {
        let Some(result) = self.last_analysis.clone() else {
            self.notify_error("Run an analysis before annotating", cx);
            return;
        };
        let text = analysis_annotation_text(&result);
        self.push_undo();
        self.ensure_analysis_graph();
        let (x, y) = {
            let fig = self.active_figure_mut();
            let x = (fig.x_range[0] + fig.x_range[1]) * 0.5;
            let y = (fig.y_range[0] + fig.y_range[1]) * 0.8;
            fig.annotation.text = text.clone();
            fig.annotation.x = x;
            fig.annotation.y = y;
            fig.annotation.leader = true;
            fig.annotation.leader_x = x;
            fig.annotation.leader_y = y;
            (x, y)
        };
        self.selected_annotation = true;
        self.selected_plot = None;
        self.sync_figures();
        self.bridge_best_effort(
            "analysis.annotate",
            json!({"text": text, "x": x, "y": y}),
        );
        self.mark_dirty();
        self.workspace = Workspace::Figure;
        self.status_message = Some("Annotated active graph".into());
        cx.notify();
    }

    pub(crate) fn open_export_table_modal(&mut self) {
        let name = self
            .snapshot
            .analysis
            .results
            .title
            .replace(' ', "_")
            .to_lowercase();
        self.modal = Some(Modal::Form(ModalForm {
            title: "Export results table".into(),
            intro: "Write the current analysis results as CSV.".into(),
            fields: vec![FormField {
                label: "CSV path".into(),
                value: format!("{name}_results.csv"),
                mono: true,
            }],
            active: 0,
            action: FormAction::ExportTable,
            result: None,
        }));
    }

    pub(crate) fn write_analysis_table(&mut self, path: &str, cx: &mut Context<Self>) {
        let res = self.snapshot.analysis.results.clone();
        let mut text = String::new();
        text.push_str(&res.columns.join(","));
        text.push('\n');
        for row in &res.rows {
            text.push_str(&row.n.to_string());
            for value in &row.values {
                text.push(',');
                text.push_str(value);
            }
            text.push('\n');
        }
        match std::fs::write(path, text) {
            Ok(()) => self.status_message = Some(format!("Exported results table → {path}")),
            Err(err) => self.notify_error(format!("Export table failed: {err}"), cx),
        }
    }

    pub(crate) fn write_worksheet_csv(&mut self, path: &str, cx: &mut Context<Self>) {
        let ws = self.snapshot.worksheet.clone();
        let mut text = String::new();
        let header: Vec<String> = ws.columns.iter().map(|c| c.name.clone()).collect();
        text.push_str(&header.join(","));
        text.push('\n');
        for row in &ws.rows {
            let line: Vec<String> = row
                .cells
                .iter()
                .map(|c| {
                    if c.contains(',') || c.contains('"') {
                        format!("\"{}\"", c.replace('"', "\"\""))
                    } else {
                        c.clone()
                    }
                })
                .collect();
            text.push_str(&line.join(","));
            text.push('\n');
        }
        let bridge_sheet = format!("{}/{}", ws.book, ws.sheet);
        let bridged = self
            .rpc("export.sheet", json!({"path": path, "sheet": bridge_sheet}))
            .is_ok();
        let result = if bridged {
            Ok(())
        } else {
            std::fs::write(path, text).map(|_| ())
        };
        match result {
            Ok(()) => self.status_message = Some(format!("Exported worksheet CSV → {path}")),
            Err(err) => self.notify_error(format!("Export CSV failed: {err}"), cx),
        }
    }

    pub(crate) fn show_results_log(&mut self) {
        let mut lines = Vec::new();
        if self.analysis_history.is_empty() {
            lines.push("No analysis runs recorded in this session yet.".into());
        } else {
            for (i, result) in self.analysis_history.iter().rev().enumerate() {
                let title = result
                    .get("title")
                    .and_then(Value::as_str)
                    .unwrap_or("Analysis");
                let summary = result
                    .get("summary")
                    .and_then(Value::as_object)
                    .map(|o| {
                        o.iter()
                            .take(3)
                            .map(|(k, v)| format!("{k}: {v}"))
                            .collect::<Vec<_>>()
                            .join(", ")
                    })
                    .unwrap_or_default();
                lines.push(format!("{}. {title} — {summary}", i + 1));
            }
        }
        if let Ok(entries) = self.rpc("history.log", json!({})) {
            if let Some(arr) = entries.get("entries").and_then(Value::as_array) {
                if !arr.is_empty() {
                    lines.push(String::new());
                    lines.push("PROVENANCE".into());
                    for entry in arr.iter().rev().take(12) {
                        let time = entry.get("time").and_then(Value::as_str).unwrap_or("");
                        let text = entry.get("text").and_then(Value::as_str).unwrap_or("");
                        lines.push(format!("  {time} · {text}"));
                    }
                }
            }
        }
        self.modal = Some(Modal::Info(InfoModal {
            title: "Results log".into(),
            lines,
        }));
    }
}


// ---------------------------------------------------------------------------
// Live agent bridge: snapshot adoption and UI action dispatch
// ---------------------------------------------------------------------------

impl GraphMatrixApp {
    pub(crate) fn apply_live_snapshot(
        &mut self,
        snapshot: gm_bridge::AppSnapshot,
        open_graphs: Vec<String>,
        cx: &mut Context<Self>,
    ) {
        let active_graph = snapshot.project.active_graph;
        let has_live_figures = !snapshot.figures.is_empty();
        self.snapshot = snapshot;
        self.sheet_cache.clear();
        if has_live_figures {
            self.figures = self.snapshot.figures.clone();
            for (i, graph) in self.snapshot.project.graphs.iter().enumerate() {
                if let Some(fig) = self.figures.get_mut(i) {
                    fig.name = graph.name.clone();
                }
            }
        } else {
            self.rebuild_figures_from_snapshot();
        }
        if self.figures.is_empty() {
            self.active_tab = 0;
            self.snapshot.figure = self.empty_figure.clone();
        } else {
            self.active_tab = active_graph.min(self.figures.len() - 1);
            self.snapshot.figure = self.figures[self.active_tab].clone();
        }
        self.editing = None;
        self.annotation_editing = None;
        self.selected_plot = None;
        self.dragging = None;
        self.pan_drag = None;
        self.page_pan_drag = None;
        if !open_graphs.is_empty() {
            self.workspace = Workspace::Figure;
            self.show_welcome = false;
            self.status_message = Some(format!("Agent opened {}", open_graphs.join(", ")));
        }
        let path = self.snapshot.project.path.clone();
        if !path.trim().is_empty() {
            self.remember_recent(&path);
        }
        cx.notify();
    }

    pub(crate) fn poll_bridge_events(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let events = match self.bridge.as_mut() {
            Some(bridge) => bridge.poll_events(),
            None => return,
        };
        if events.is_empty() {
            return;
        }
        for event in events {
            let kind = event
                .get("event")
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string();
            match kind.as_str() {
                "snapshot" => {
                    if let Some(value) = event.get("snapshot").cloned() {
                        if let Ok(snapshot) = Self::snapshot_from_value(value) {
                            let opened = event
                                .get("open_graphs")
                                .and_then(Value::as_array)
                                .map(|items| {
                                    items
                                        .iter()
                                        .filter_map(|v| {
                                            v.as_str().map(str::to_string)
                                        })
                                        .collect()
                                })
                                .unwrap_or_default();
                            self.apply_live_snapshot(snapshot, opened, cx);
                        }
                    }
                }
                "ui" => {
                    let id = event.get("event_id").cloned().unwrap_or(Value::Null);
                    let action = event
                        .get("action")
                        .and_then(Value::as_str)
                        .unwrap_or("state")
                        .to_string();
                    let mut params = event.clone();
                    if let Some(obj) = params.as_object_mut() {
                        obj.remove("event");
                        obj.remove("event_id");
                        obj.remove("action");
                    }
                    let outcome = self.handle_ipc_ui_action(&action, &params, window, cx);
                    let payload = match outcome {
                        Ok(result) => json!({"id": id, "ok": true, "result": result}),
                        Err(err) => json!({"id": id, "ok": false, "error": err}),
                    };
                    self.bridge_best_effort("ipc.action_result", payload);
                }
                _ => {}
            }
        }
        cx.notify();
    }

    fn ipc_modal_json(&self) -> Value {
        match &self.modal {
            None => Value::Null,
            Some(Modal::Form(form)) => json!({
                "kind": "form",
                "title": form.title,
                "action": format!("{:?}", form.action),
                "active": form.active,
                "fields": form.fields.iter().map(|f| json!({"label": f.label, "value": f.value})).collect::<Vec<_>>(),
                "result": form.result,
            }),
            Some(Modal::Preferences(p)) => json!({
                "kind": "preferences",
                "active_field": p.active_field,
                "active_toggle": p.active_toggle,
                "fields": p.fields.iter().map(|f| json!({"label": f.label, "value": f.value})).collect::<Vec<_>>(),
                "toggles": p.toggles.iter().map(|(label, on)| json!({"label": label, "on": on})).collect::<Vec<_>>(),
            }),
            Some(Modal::Confirm(c)) => json!({"kind": "confirm", "title": c.title, "message": c.message}),
            Some(Modal::Info(info)) => json!({"kind": "info", "title": info.title, "lines": info.lines}),
            Some(Modal::Palette(p)) => json!({"kind": "palette", "query": p.query, "selected": p.selected}),
            Some(Modal::Picker(p)) => json!({"kind": "picker", "title": p.title, "current": p.current, "options": p.options}),
        }
    }

    pub(crate) fn ui_state_json(&self) -> Value {
        let ws = &self.snapshot.worksheet;
        let fig = self.active_figure();
        json!({
            "workspace": format!("{:?}", self.workspace),
            "active_tab": self.active_tab,
            "figures": self.figures.iter().map(|f| f.name.clone()).collect::<Vec<_>>(),
            "show_welcome": self.show_welcome,
            "project": {
                "name": self.snapshot.project.name,
                "path": self.snapshot.project.path,
                "file_name": self.snapshot.project.file_name,
                "dirty": self.snapshot.project.dirty,
                "active_graph": self.snapshot.project.active_graph,
                "active_sheet": self.snapshot.project.active_sheet,
                "graphs": self.snapshot.project.graphs.iter().map(|g| json!({"name": g.name, "plots": g.plots})).collect::<Vec<_>>(),
                "sheets": self.snapshot.project.sheets.iter().map(|s| json!({"name": s.name, "rows": s.rows, "cols": s.cols})).collect::<Vec<_>>(),
            },
            "worksheet": {
                "book": ws.book,
                "sheet": ws.sheet,
                "sheet_names": ws.sheet_names,
                "active_cell": ws.active_cell,
                "formula_text": ws.formula_text,
                "formula_value": ws.formula_value,
                "total_rows": ws.total_rows,
                "loaded_rows": ws.rows.len(),
                "columns": ws.columns.iter().map(|c| c.name.clone()).collect::<Vec<_>>(),
                "selection": {
                    "active_row": ws.selection.active_row,
                    "active_col": ws.selection.active_col,
                    "row_start": ws.selection.row_start,
                    "row_end": ws.selection.row_end,
                    "col_start": ws.selection.col_start,
                    "col_end": ws.selection.col_end,
                    "column_selection": ws.selection.column_selection,
                },
                "scroll": [self.ws_scroll_x, self.ws_scroll_y],
            },
            "figure": {
                "name": fig.name,
                "title": fig.title,
                "subtitle": fig.subtitle,
                "x_label": fig.x_label,
                "y_label": fig.y_label,
                "plots": fig.plots.len(),
                "legend": fig.legend.len(),
                "annotation": fig.annotation.text,
            },
            "modal": self.ipc_modal_json(),
            "open_menu": self.open_menu.map(|m| format!("{:?}", m)),
            "context_menu": self.context_menu.as_ref().map(|m| json!({
                "title": m.title,
                "items": m.items.iter().map(|i| json!({"label": i.label, "action": i.action})).collect::<Vec<_>>(),
            })),
            "quick_settings": self.quick_settings.as_ref().map(|q| json!({"x": q.x, "y": q.y, "target": format!("{:?}", q.target)})),
            "export_open": self.export_open,
            "inspector_open": self.inspector_open,
            "light": self.light,
            "selected_annotation": self.selected_annotation,
            "selected_plot": self.selected_plot,
            "editing": self.editing.as_ref().map(|e| json!({"target": format!("{:?}", e.target), "text": e.text})),
            "annotation_editing": self.annotation_editing,
            "status_message": self.status_message,
            "toast": self.toast.as_ref().map(|(m, err)| json!({"message": m, "error": err})),
            "zoom": self.zoom,
            "page_zoom": self.page_zoom,
            "prefs": {
                "wheel_zoom": self.prefs.wheel_zoom,
                "autosave": self.prefs.autosave,
                "autosave_interval_min": self.prefs.autosave_interval_min,
                "ui_zoom": self.prefs.ui_zoom,
                "discard_warnings": self.prefs.discard_warnings,
                "canvas_theme": self.prefs.canvas_theme,
                "show_readout": self.prefs.show_readout,
                "legend_bg_opacity": self.prefs.legend_bg_opacity,
            },
            "act_names": [
                "workspace:figure", "workspace:worksheet", "workspace:explorer", "workspace:analysis", "workspace:console", "workspace:timeline",
                "menu:file", "menu:edit", "menu:data", "menu:graph", "menu:analyze", "menu:export", "menu:view", "menu:tools", "menu:help",
                "new_graph", "add_sheet", "add_workbook", "add_sample_data", "import_data", "save_project", "new_project", "open_project",
                "undo", "redo", "delete_selection", "add_annotation", "add_plot", "add_layer", "toggle_legend", "toggle_inspector",
                "toggle_theme", "open_export", "zoom_in", "zoom_out", "zoom_fit", "show_preferences", "show_command_palette",
                "worksheet_add_row", "worksheet_add_column", "worksheet_plot_selected", "worksheet_fill_column", "worksheet_formula_focus",
                "analysis_run", "analysis_reset", "console_run", "timeline_create_version", "generate_sample_data"
            ],
        })
    }

    fn handle_ipc_ui_action(
        &mut self,
        action: &str,
        params: &Value,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Result<Value, String> {
        let param_str = |key: &str| -> Option<String> {
            params.get(key).and_then(Value::as_str).map(str::to_string)
        };
        let param_usize = |key: &str| -> Option<usize> {
            params
                .get(key)
                .and_then(Value::as_u64)
                .map(|v| v as usize)
        };
        match action {
            "state" => Ok(self.ui_state_json()),
            "workspace" => {
                let name = param_str("name").unwrap_or_default();
                let ws = match name.to_ascii_lowercase().as_str() {
                    "figure" => crate::Workspace::Figure,
                    "worksheet" => crate::Workspace::Worksheet,
                    "explorer" => crate::Workspace::Explorer,
                    "analysis" => crate::Workspace::Analysis,
                    "console" => crate::Workspace::Console,
                    "timeline" => crate::Workspace::Timeline,
                    other => return Err(format!("unknown workspace: {other}")),
                };
                self.apply_act(Act::Workspace(ws), cx);
                Ok(self.ui_state_json())
            }
            "select_sheet" | "open_sheet" => {
                let index = param_usize("index").ok_or("select_sheet needs index")?;
                self.switch_sheet(index, cx);
                Ok(self.ui_state_json())
            }
            "select_graph" | "open_graph" => {
                let index = param_usize("index").ok_or("select_graph needs index")?;
                self.switch_graph(index, cx);
                Ok(self.ui_state_json())
            }
            "select_cell" => {
                let row = param_usize("row").ok_or("select_cell needs row")? as u32;
                let col = param_usize("col").ok_or("select_cell needs col")? as u32;
                self.select_cell(row, col, cx);
                Ok(self.ui_state_json())
            }
            "click" | "ui" => {
                let id = param_str("id").ok_or("click needs id")?;
                self.handle_ui_action(&id, window, cx);
                Ok(self.ui_state_json())
            }
            "act" => {
                let name = param_str("name").ok_or("act needs name")?;
                let act = parse_act_name(&name, params)
                    .ok_or_else(|| format!("unknown action: {name}"))?;
                self.apply_act(act, cx);
                Ok(self.ui_state_json())
            }
            "key" | "key_up" => {
                let key = param_str("key").ok_or("key needs key")?;
                let mut modifiers = Modifiers::default();
                if let Some(raw) = param_str("mods") {
                    for part in raw.split('+') {
                        match part.trim().to_ascii_lowercase().as_str() {
                            "ctrl" | "control" => modifiers.control = true,
                            "shift" => modifiers.shift = true,
                            "alt" | "option" => modifiers.alt = true,
                            "cmd" | "platform" | "meta" | "super" => modifiers.platform = true,
                            _ => {}
                        }
                    }
                }
                if params.get("ctrl").and_then(Value::as_bool).unwrap_or(false) {
                    modifiers.control = true;
                }
                if params.get("shift").and_then(Value::as_bool).unwrap_or(false) {
                    modifiers.shift = true;
                }
                if params.get("alt").and_then(Value::as_bool).unwrap_or(false) {
                    modifiers.alt = true;
                }
                let key_char = param_str("char").or_else(|| {
                    if params.get("text").and_then(Value::as_bool).unwrap_or(false)
                        && key.chars().count() == 1
                    {
                        Some(key.clone())
                    } else {
                        None
                    }
                });
                let keystroke = Keystroke {
                    modifiers,
                    key,
                    key_char,
                };
                if action == "key_up" {
                    let event = gpui::KeyUpEvent { keystroke };
                    self.handle_key_up(&event, window, cx);
                } else {
                    let event = KeyDownEvent {
                        keystroke,
                        is_held: false,
                    };
                    self.handle_key_down(&event, window, cx);
                }
                Ok(self.ui_state_json())
            }
            "set_form_field" => {
                let index = param_usize("index").unwrap_or(0);
                let value = param_str("value").unwrap_or_default();
                match self.modal.as_mut() {
                    Some(Modal::Form(form)) => {
                        if index >= form.fields.len() {
                            return Err(format!("form has only {} fields", form.fields.len()));
                        }
                        form.active = index;
                        form.fields[index].value = value;
                    }
                    Some(Modal::Preferences(prefs)) => {
                        if index >= prefs.fields.len() {
                            return Err(format!(
                                "preferences has only {} fields",
                                prefs.fields.len()
                            ));
                        }
                        prefs.active_field = index;
                        prefs.active_toggle = None;
                        prefs.fields[index].value = value;
                    }
                    _ => return Err("no form modal is open".into()),
                }
                cx.notify();
                Ok(self.ui_state_json())
            }
            "submit_modal" => {
                if self.modal.is_none() {
                    return Err("no modal is open".into());
                }
                self.submit_current_modal(cx);
                Ok(self.ui_state_json())
            }
            "close_modal" => {
                self.modal = None;
                cx.notify();
                Ok(self.ui_state_json())
            }
            "submit_text" => {
                let value = param_str("value").unwrap_or_default();
                if let Some(modal) = self.modal.as_mut() {
                    match modal {
                        Modal::Form(form) => {
                            if let Some(field) = form.fields.get_mut(form.active) {
                                field.value = value;
                            }
                        }
                        Modal::Palette(p) => p.query = value,
                        Modal::Preferences(prefs) => {
                            if prefs.active_toggle.is_none() {
                                if let Some(field) = prefs.fields.get_mut(prefs.active_field) {
                                    field.value = value;
                                }
                            }
                        }
                        _ => {}
                    }
                    cx.notify();
                    self.submit_current_modal(cx);
                    return Ok(self.ui_state_json());
                }
                if self.editing.is_some() {
                    self.set_edit_text(value);
                    self.handle_inline_key("enter", Modifiers::default(), None, cx);
                    return Ok(self.ui_state_json());
                }
                if self.annotation_editing.is_some() {
                    self.annotation_editing = Some(value);
                    self.commit_annotation_edit(cx);
                    return Ok(self.ui_state_json());
                }
                Err("nothing is being edited".into())
            }
            "set_toggle" => {
                let index = param_usize("index").ok_or("set_toggle needs index")?;
                let on = params.get("on").and_then(Value::as_bool).unwrap_or(true);
                match self.modal.as_mut() {
                    Some(Modal::Preferences(prefs)) => {
                        let current = prefs.toggles.get(index).map(|(_, v)| *v).unwrap_or(false);
                        if current != on {
                            self.toggle_pref(index);
                        }
                    }
                    Some(Modal::Form(_)) => {
                        let _ = on;
                    }
                    _ => {
                        // Toggle an editable control/checkbox outside a modal
                        // through the UI action id when available.
                        let id = param_str("id").ok_or("set_toggle needs id")?;
                        self.handle_ui_action(&id, window, cx);
                    }
                }
                Ok(self.ui_state_json())
            }
            other => Err(format!("unknown ui action: {other}")),
        }
    }
}

fn parse_menu_name(name: &str) -> Option<crate::MenuId> {
    match name.to_ascii_lowercase().as_str() {
        "file" => Some(crate::MenuId::File),
        "edit" => Some(crate::MenuId::Edit),
        "data" => Some(crate::MenuId::Data),
        "graph" => Some(crate::MenuId::Graph),
        "analyze" => Some(crate::MenuId::Analyze),
        "export" => Some(crate::MenuId::Export),
        "view" => Some(crate::MenuId::View),
        "tools" => Some(crate::MenuId::Tools),
        "help" => Some(crate::MenuId::Help),
        _ => None,
    }
}

fn parse_act_name(name: &str, params: &Value) -> Option<Act> {
    let arg_usize = |key: &str| {
        params
            .get(key)
            .and_then(Value::as_u64)
            .map(|v| v as usize)
    };
    let arg_u32 = |key: &str| params.get(key).and_then(Value::as_u64).map(|v| v as u32);
    let arg_str = |key: &str| params.get(key).and_then(Value::as_str).unwrap_or("");
    let mut parts = name.splitn(2, ':');
    let head = parts.next().unwrap_or("");
    let tail = parts.next();
    match head {
        "workspace" => {
            let value = tail
                .map(str::to_string)
                .or_else(|| params.get("name").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_default();
            let ws = match value.to_ascii_lowercase().as_str() {
                "figure" => crate::Workspace::Figure,
                "worksheet" => crate::Workspace::Worksheet,
                "explorer" => crate::Workspace::Explorer,
                "analysis" => crate::Workspace::Analysis,
                "console" => crate::Workspace::Console,
                "timeline" => crate::Workspace::Timeline,
                _ => return None,
            };
            return Some(Act::Workspace(ws));
        }
        "menu" => {
            let value = tail
                .map(str::to_string)
                .or_else(|| params.get("menu").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_default();
            return parse_menu_name(&value).map(Act::ToggleMenu);
        }
        "toggle_menu" => {
            let value = arg_str("menu");
            return parse_menu_name(value).map(Act::ToggleMenu);
        }
        "tool" => {
            let value = tail.unwrap_or_else(|| arg_str("name")).to_ascii_lowercase();
            let tool = match value.as_str() {
                "select" => crate::Tool::Select,
                "pan" => crate::Tool::Pan,
                "text" => crate::Tool::Text,
                _ => return None,
            };
            return Some(Act::Tool(tool));
        }
        "select_tab" => return Some(Act::SelectTab(tail.and_then(|t| t.parse().ok()).or_else(|| arg_usize("index")).unwrap_or(0))),
        "close_tab" => return Some(Act::CloseTab(tail.and_then(|t| t.parse().ok()).or_else(|| arg_usize("index")).unwrap_or(0))),
        "open_graph" => return Some(Act::OpenGraph(tail.and_then(|t| t.parse().ok()).or_else(|| arg_usize("index")).unwrap_or(0))),
        "open_sheet" => return Some(Act::OpenSheet(tail.and_then(|t| t.parse().ok()).or_else(|| arg_usize("index")).unwrap_or(0))),
        "select_cell" | "select_worksheet_cell" => {
            return Some(Act::SelectWorksheetCell(
                arg_u32("row").unwrap_or(1),
                arg_u32("col").unwrap_or(0),
            ));
        }
        "graph_type" => return Some(Act::GraphType(arg_usize("index").unwrap_or(0))),
        "export_format" => return Some(Act::SetExportFormat(arg_usize("index").unwrap_or(0))),
        "set_theme" => return Some(Act::SetTheme(arg_str("name").eq_ignore_ascii_case("light"))),
        "analysis_tool" | "analysis_method" => {
            let value = tail
                .map(str::to_string)
                .or_else(|| params.get("name").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_default();
            let name: &'static str = match value.to_ascii_lowercase().as_str() {
                "peaks" | "peak analysis" => "peaks",
                "fit" => "fit",
                "baseline" => "baseline",
                "fft" | "fft / spectrum" => "fft",
                "integrate" => "integrate",
                "differentiate" => "differentiate",
                "smooth" => "smooth",
                "histogram" => "histogram",
                "statistics" => "statistics",
                "deconvolve" => "deconvolve",
                "digitize" => "digitize",
                "regression" => "regression",
                _ => return None,
            };
            return Some(Act::AnalysisTool(name));
        }
        _ => {}
    }
    match name {
        "close_menu" => Some(Act::CloseMenu),
        "close_export" => Some(Act::CloseExport),
        "open_export" | "export_figure" => Some(Act::OpenExport),
        "toggle_inspector" => Some(Act::ToggleInspector),
        "toggle_readout" => Some(Act::ToggleReadout),
        "toggle_plot_grid" => Some(Act::TogglePlotGrid),
        "toggle_background_grid" => Some(Act::ToggleBackgroundGrid),
        "toggle_theme" => Some(Act::ToggleTheme),
        "new_graph" | "add_graph" => Some(Act::NewGraph),
        "toggle_legend" => Some(Act::ToggleLegend),
        "toggle_legend_border" => Some(Act::ToggleLegendBorder),
        "toggle_minor_ticks" => Some(Act::ToggleMinorTicks),
        "toggle_y_axis" => Some(Act::ToggleYAxis),
        "toggle_bold" => Some(Act::ToggleBold),
        "toggle_leader" => Some(Act::ToggleLeader),
        "toggle_x_scale" => Some(Act::ToggleXScale),
        "toggle_y_scale" => Some(Act::ToggleYScale),
        "zoom_in" => Some(Act::ZoomIn),
        "zoom_out" => Some(Act::ZoomOut),
        "zoom_fit" => Some(Act::ZoomFit),
        "clear_console" => Some(Act::ClearConsole),
        "confirm_export" => Some(Act::ConfirmExport),
        "save_project" => Some(Act::SaveProject),
        "save_project_as" => Some(Act::SaveProjectAs),
        "new_project" => Some(Act::NewProject),
        "open_project" => Some(Act::OpenProject),
        "show_preferences" | "preferences" => Some(Act::ShowPreferences),
        "show_shortcuts" => Some(Act::ShowShortcuts),
        "show_docs" => Some(Act::ShowDocs),
        "show_about" => Some(Act::ShowAbout),
        "show_command_palette" | "command_palette" => Some(Act::ShowCommandPalette),
        "show_export_all" => Some(Act::ShowExportAll),
        "undo" => Some(Act::Undo),
        "redo" => Some(Act::Redo),
        "cut" => Some(Act::Cut),
        "copy" => Some(Act::Copy),
        "paste" => Some(Act::Paste),
        "delete_selection" | "delete" => Some(Act::DeleteSelection),
        "add_workbook" | "new_workbook" => Some(Act::AddWorkbook),
        "add_sheet" | "new_sheet" => Some(Act::AddSheet),
        "import_data" => Some(Act::ImportData),
        "export_csv" => Some(Act::ExportCsv),
        "add_sample_data" | "generate_sample_data" => Some(Act::AddSampleData),
        "minimize_window" => Some(Act::MinimizeWindow),
        "maximize_window" => Some(Act::MaximizeWindow),
        "close_window" => Some(Act::CloseWindow),
        "open_recent" => Some(Act::OpenRecent(arg_usize("index").unwrap_or(0))),
        "toggle_project_switcher" => Some(Act::ToggleProjectSwitcher),
        "toggle_live_feed" => Some(Act::ToggleLiveFeed),
        "add_layer" => Some(Act::AddLayer),
        "add_plot" => Some(Act::AddPlot),
        "add_annotation" | "add_annotations" => Some(Act::AddAnnotation),
        "add_h_line" | "add_hline" => Some(Act::AddHLine),
        "add_v_line" | "add_vline" => Some(Act::AddVLine),
        "save_template" => Some(Act::SaveTemplate),
        "apply_template" => Some(Act::ApplyTemplate),
        "open_journal_picker" => Some(Act::OpenJournalPicker),
        "open_theme_picker" => Some(Act::OpenThemePicker),
        "open_paper_picker" => Some(Act::OpenPaperPicker),
        "open_graph_type_picker" => Some(Act::OpenGraphTypePicker),
        "open_palette_picker" => Some(Act::OpenPalettePicker),
        "show_results_log" => Some(Act::ShowResultsLog),
        "show_digitize" => Some(Act::ShowDigitize),
        "show_live_data" => Some(Act::ShowLiveData),
        "show_batch_import" => Some(Act::ShowBatchImport),
        "show_batch_analysis" => Some(Act::ShowBatchAnalysis),
        "record_macro" => Some(Act::RecordMacro),
        "clear_recent" => Some(Act::ClearRecent),
        "rename_object" => Some(Act::RenameObject),
        "duplicate_object" => Some(Act::DuplicateObject),
        "delete_object" => Some(Act::DeleteObject),
        "show_object_actions" => Some(Act::ShowObjectActions),
        "worksheet_add_row" => Some(Act::WorksheetAddRow),
        "worksheet_add_column" => Some(Act::WorksheetAddColumn),
        "worksheet_insert_row" => Some(Act::WorksheetInsertRow),
        "worksheet_insert_row_below" => Some(Act::WorksheetInsertRowBelow),
        "worksheet_delete_row" => Some(Act::WorksheetDeleteRow),
        "worksheet_delete_column" => Some(Act::WorksheetDeleteColumn),
        "worksheet_fill_column" => Some(Act::WorksheetFillColumn),
        "worksheet_formula_focus" => Some(Act::WorksheetFormulaFocus),
        "worksheet_plot_selected" => Some(Act::WorksheetPlotSelected),
        "analysis_reset" => Some(Act::AnalysisReset),
        "analysis_run" => Some(Act::AnalysisRun),
        "analysis_methods" => Some(Act::AnalysisMethods),
        "analysis_batch" => Some(Act::AnalysisBatch),
        "analysis_export_results" => Some(Act::AnalysisExportResults),
        "analysis_digitize" => Some(Act::AnalysisDigitize),
        "analysis_annotate" => Some(Act::AnalysisAnnotate),
        "analysis_plot" => Some(Act::AnalysisPlot),
        "console_run" => Some(Act::ConsoleRun),
        "console_stop" => Some(Act::ConsoleStop),
        "console_record" => Some(Act::ConsoleRecord),
        "console_save_macro" => Some(Act::ConsoleSaveMacro),
        "console_run_macro" => Some(Act::ConsoleRunMacro),
        "console_copy" => Some(Act::ConsoleCopy),
        "console_open_folder" => Some(Act::ConsoleOpenFolder),
        "timeline_restore" => Some(Act::TimelineRestore),
        "timeline_create_version" => Some(Act::TimelineCreateVersion),
        "timeline_copy_snippet" => Some(Act::TimelineCopySnippet),
        "timeline_compare" => Some(Act::TimelineCompare),
        "export_script" => Some(Act::ExportScript),
        "export_bundle" => Some(Act::ExportBundle),
        "show_welcome" => Some(Act::ShowWelcome),
        _ => None,
    }
}

#[cfg(test)]
mod clipboard_tests {
    use super::parse_clipboard_grid;

    #[test]
    fn parses_tsv_csv_and_single_column_clipboards() {
        assert_eq!(
            parse_clipboard_grid("a\tb\nc\td\n"),
            vec![vec!["a", "b"], vec!["c", "d"]]
        );
        assert_eq!(
            parse_clipboard_grid("a,\"b,c\"\n1,2"),
            vec![vec!["a", "b,c"], vec!["1", "2"]]
        );
        assert_eq!(parse_clipboard_grid("one\ntwo"), vec![vec!["one"], vec!["two"]]);
    }
}
