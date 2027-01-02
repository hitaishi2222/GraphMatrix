//! UI action dispatch and panel-level features for analysis, explorer and
//! graph editing.

use gm_bridge::{Column, Plot};
use gpui::{AppContext, Context, KeyDownEvent, Keystroke, Modifiers, Window};
use serde_json::{Value, json};

use crate::{
    Act, ConfirmAction, ConfirmModal, EditTarget, FormAction, FormField, GraphMatrixApp, InfoModal,
    Modal, ModalForm, PickerAction, PickerModal, PreferencesModal, Tool, Workspace,
};

fn numeric_y_name(ws: &gm_bridge::Worksheet, x_name: &str) -> String {
    ws.columns
        .iter()
        .find(|c| c.name != x_name && c.role == "Y")
        .or_else(|| ws.columns.iter().find(|c| c.name != x_name))
        .map(|c| c.name.clone())
        .unwrap_or_default()
}

fn analysis_form_for(id: &str, app: &GraphMatrixApp) -> Vec<gm_bridge::FormItem> {
    let ws = &app.snapshot.worksheet;
    let sheet = format!("{} / {}", ws.book, ws.sheet);
    let numeric: Vec<&gm_bridge::Column> = ws.columns.iter().filter(|c| c.kind != "Text").collect();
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
        "peaks" => {
            form.push(item("select", "Detect", "Prominence & width", ""));
            form.push(item("select", "Baseline", "SNIP · 32 pts", ""));
            form.push(item("select", "Smoothing", "Savitzky–Golay (11, 3)", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Prominence", "0.08", "a.u."));
            form.push(item("number", "Min distance", "6", "pts"));
            form.push(item("number", "Min width", "0.10", "s"));
            form.push(item("number", "Max peaks", "8", "peaks"));
        }
        "deconv" => {
            form.push(item("select", "Detect", "Gaussian", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Prominence", "0.08", "a.u."));
            form.push(item("number", "Min distance", "6", "pts"));
            form.push(item("number", "Min width", "0.10", "s"));
            form.push(item("number", "Max peaks", "4", "peaks"));
        }
        "linear" => {
            form.push(item("select", "Fit", "Ordinary least squares", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Confidence", "0.95", "level"));
        }
        "nls" => {
            form.push(item("select", "Model", "Pseudo-Voigt", ""));
            form.push(item("select", "Loss", "linear", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Max iterations", "200", "iter"));
        }
        "smooth" | "signals" => {
            form.push(item("select", "Method", "Smooth (Savitzky-Golay)", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Window", "11", "pts"));
            form.push(item("number", "Order", "3", "poly"));
            form.push(item("number", "Cutoff", "1.0", "Hz"));
            form.push(item("number", "Points", "200", "pts"));
        }
        "describe" => {
            form.push(item("fixed", "Summary", "Full statistics", ""));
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
        "surface_fit" => {
            let z_pick = numeric
                .iter()
                .copied()
                .find(|c| c.name != x_name && c.name != numeric_y_name(ws, &x_name))
                .or_else(|| numeric.last().copied());
            let z_col = z_pick
                .map(|c| format!("{} · {}", c.name, c.units))
                .unwrap_or_else(|| "Z".into());
            form.push(item("select", "Z column", &z_col, ""));
            form.push(item("select", "Model", "Gaussian + plane", ""));
            form.push(item("section", "PARAMETERS", "", ""));
            form.push(item("number", "Grid points", "21", "pts"));
            form.push(item("number", "Confidence", "0.95", "level"));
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
        if !matches!(act, Act::Noop) {
            self.toast = None;
        }
        if act_requires_sidecar(&act) && !self.ensure_writable("This action", cx) {
            return;
        }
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
                if self.zen_mode && ws != Workspace::Figure {
                    self.exit_zen();
                }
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
                if ws == Workspace::Timeline {
                    self.refresh_snapshot_from_bridge(cx);
                    self.workspace = Workspace::Timeline;
                }
            }
            Act::Tool(tool) => {
                self.active_tool = tool;
                self.selected_annotation = tool == Tool::Text;
                self.status_message = Some(match tool {
                    Tool::Range => "Range tool — drag on the plot to select rows".into(),
                    Tool::Pan => "Pan tool — drag to pan".into(),
                    Tool::Text => "Text tool — click the plot to place an annotation".into(),
                    Tool::Select => "Select tool".into(),
                });
            }
            Act::ToggleInspector => self.inspector_open = !self.inspector_open,
            Act::ToggleReadout => {
                self.show_readout = !self.show_readout;
                self.prefs.show_readout = self.show_readout;
                crate::actions::save_preferences(&self.prefs);
                self.view_sync("prefs.set", json!({"show_readout": self.show_readout}));
            }
            Act::TogglePlotGrid => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_grid = !fig.show_grid;
                    fig.show_grid
                };
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"show_grid": value}}),
                    "Toggle plot grid",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            Act::ToggleBackgroundGrid => self.show_bg_grid = !self.show_bg_grid,
            Act::ToggleZen => self.toggle_zen(cx),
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
                let ids = crate::actions::GRAPH_TYPE_IDS;
                if let Some(id) = ids.get(idx) {
                    self.push_undo();
                    self.active_figure_mut().graph_type = (*id).to_string();
                    if !self.mutate(
                        "graph.apply",
                        json!({"fields": {"graph_type": id}}),
                        "Change graph layout",
                        cx,
                    ) {
                        return;
                    }
                    self.mark_dirty();
                    self.status_message = Some(format!(
                        "Graph type → {}",
                        crate::actions::graph_type_label(id)
                    ));
                }
                self.open_menu = None;
            }
            Act::PlotStyle(idx) => {
                if let Some(id) = crate::actions::PLOT_STYLE_IDS.get(idx) {
                    self.apply_plot_style_to_selected(id, cx);
                }
                self.open_menu = None;
            }
            Act::ToggleLegend => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_legend = !fig.show_legend;
                    for panel in &mut fig.panels {
                        panel.show_legend = fig.show_legend;
                    }
                    fig.show_legend
                };
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"show_legend": value}}),
                    "Toggle legend",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            Act::ToggleLegendBorder => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.legend_border = !fig.legend_border;
                let value = fig.legend_border;
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"legend_border": value}}),
                    "Toggle legend border",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Legend border {}",
                    if self.active_figure().legend_border {
                        "on"
                    } else {
                        "off"
                    }
                ));
            }
            Act::ToggleMinorTicks => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_minor_ticks = !fig.show_minor_ticks;
                    fig.show_minor_ticks
                };
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"minor_ticks": value}}),
                    "Toggle minor ticks",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            Act::ToggleYAxis => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let value = {
                    let fig = self.active_figure_mut();
                    fig.show_y_axis = !fig.show_y_axis;
                    for panel in &mut fig.panels {
                        panel.show_y_axis = fig.show_y_axis;
                    }
                    fig.show_y_axis
                };
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"show_y_axis": value}}),
                    "Toggle Y axis",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            Act::ToggleBold => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                {
                    let fig = self.active_figure_mut();
                    fig.annotation.bold = !fig.annotation.bold;
                }
                self.sync_annotation_to_bridge();
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Annotation bold {}",
                    if self.active_figure().annotation.bold {
                        "on"
                    } else {
                        "off"
                    }
                ));
            }
            Act::ToggleLeader => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                {
                    let fig = self.active_figure_mut();
                    fig.annotation.leader = !fig.annotation.leader;
                }
                self.sync_annotation_to_bridge();
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Annotation leader {}",
                    if self.active_figure().annotation.leader {
                        "on"
                    } else {
                        "off"
                    }
                ));
            }
            Act::ToggleXScale => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let key = (self.active_figure().id.clone(), 0u8);
                let mut saved = self.linear_limits.get(&key).copied();
                let value = {
                    let fig = self.active_figure_mut();
                    crate::toggle_axis_scale(&mut fig.x_scale, &mut fig.x_range, &mut saved);
                    for panel in &mut fig.panels {
                        panel.x_scale = fig.x_scale.clone();
                        panel.x_range = fig.x_range;
                    }
                    fig.x_scale.clone()
                };
                if let Some(range) = saved {
                    self.linear_limits.insert(key, range);
                }
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"x_scale": value.to_lowercase()}}),
                    "Change X scale",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            Act::ToggleYScale => {
                if !self.has_graph() {
                    self.notify_error("Create or open a graph first", cx);
                    return;
                }
                self.push_undo();
                let key = (self.active_figure().id.clone(), 1u8);
                let mut saved = self.linear_limits.get(&key).copied();
                let value = {
                    let fig = self.active_figure_mut();
                    crate::toggle_axis_scale(&mut fig.y_scale, &mut fig.y_range, &mut saved);
                    for panel in &mut fig.panels {
                        panel.y_scale = fig.y_scale.clone();
                        panel.y_range = fig.y_range;
                    }
                    fig.y_scale.clone()
                };
                if let Some(range) = saved {
                    self.linear_limits.insert(key, range);
                }
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"y_scale": value.to_lowercase()}}),
                    "Change Y scale",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            Act::ToggleExportFlag(bit) => {
                let mut sync_aspect = false;
                let e = &mut self.snapshot.export;
                match bit {
                    0 => e.preserve_zoom = !e.preserve_zoom,
                    1 => e.transparent = !e.transparent,
                    2 => e.white_print = !e.white_print,
                    3 => e.include_grid = !e.include_grid,
                    4 => {
                        e.match_aspect = !e.match_aspect;
                        sync_aspect = e.match_aspect;
                    }
                    _ => {}
                }
                if sync_aspect {
                    self.sync_export_aspect_height();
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
                self.drag3d = None;
                if self
                    .active_figure()
                    .plots
                    .iter()
                    .any(|p| p.style_kind.trim().to_ascii_lowercase().starts_with("3d "))
                {
                    self.active_figure_mut().view3d = gm_bridge::View3D::default();
                    if !self.sync_view3d_to_bridge() {
                        return;
                    }
                }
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
                let receiver = cx.prompt_for_paths(gpui::PathPromptOptions {
                    files: true,
                    directories: false,
                    multiple: false,
                    prompt: Some("Open project".into()),
                });
                cx.spawn(async move |this, cx| match receiver.await {
                    Ok(Ok(Some(paths))) => {
                        if let Some(path) = paths.first() {
                            let path = path.to_string_lossy().to_string();
                            let _ = this.update(cx, |this, cx| {
                                this.open_project_path(&path, cx);
                            });
                        }
                    }
                    Ok(Ok(None)) => {}
                    Ok(Err(err)) => {
                        let _ = this.update(cx, |this, cx| {
                            this.notify_error(format!("File browser unavailable: {err}"), cx);
                            this.modal = Some(Modal::Form(ModalForm {
                                title: "Open project".into(),
                                intro: "Enter the project path (.rsproj).".into(),
                                fields: vec![FormField {
                                    label: "Project path".into(),
                                    value: this.snapshot.project.path.clone(),
                                    mono: true,
                                    options: Vec::new(),
                                }],
                                active: 0,
                                action: FormAction::OpenProject,
                                result: None,
                            }));
                            cx.notify();
                        });
                    }
                    Err(_) => {}
                })
                .detach();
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
                        "F11 / ⌘⇧M · Maximize (Zen) figure · Esc exit".into(),
                        "⌘, · Preferences".into(),
                    ],
                }));
            }
            Act::ShowDocs => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "GraphMatrix documentation".into(),
                    lines: vec![
                        "GraphMatrix is a scientific data analysis and graphing GUI.".into(),
                        "Workspaces: Figure, Worksheet, Explorer, Analysis, Console, Timeline."
                            .into(),
                        "Import CSV/TSV/Excel or Origin project data via File → Import data."
                            .into(),
                        "Analysis tools produce result tables you can add as columns or plot."
                            .into(),
                        "The embedded Python console exposes the GraphMatrixAPI (api, np).".into(),
                        "See docs/USAGE.md and docs/RUST_GPUI.md in the repository.".into(),
                    ],
                }));
            }
            Act::CheckForUpdates => self.check_for_updates(cx),
            Act::ShowAbout => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "About GraphMatrix".into(),
                    lines: vec![
                        format!(
                            "GraphMatrix {} — native Rust GPUI frontend",
                            env!("CARGO_PKG_VERSION")
                        ),
                        "Precision Instrument design system".into(),
                        "Scientific core: Python bridge sidecar".into(),
                        format!("Project: {}", self.snapshot.project.name),
                        format!(
                            "Bridge: {}",
                            if self.bridge.is_some() {
                                "connected"
                            } else if self.demo_mode {
                                "explicit demo mode (no sidecar)"
                            } else {
                                "disconnected"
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
                        .filter(|r| {
                            !self
                                .snapshot
                                .project
                                .recent
                                .iter()
                                .any(|p| p.name == r.name)
                        })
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
                if self.has_graph() {
                    self.add_layer(cx);
                } else {
                    self.notify_error("Create or open a graph first", cx);
                }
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
                if self.has_graph() {
                    self.add_annotation(cx);
                } else {
                    self.notify_error("Create or open a graph first", cx);
                }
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
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Path".into(),
                            value: "style.gmtemplate".into(),
                            mono: true,
                            options: Vec::new(),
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
                        options: Vec::new(),
                    }],
                    active: 0,
                    action: FormAction::TemplateApply,
                    result: None,
                }));
            }
            Act::OpenJournalPicker => self.open_picker(
                "Journal preset",
                PickerAction::JournalPreset,
                &crate::actions::JOURNAL_NAMES,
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
                &crate::actions::PAPER_OPTIONS,
            ),
            Act::OpenGraphTypePicker => self.open_picker(
                "Graph layout",
                PickerAction::GraphType,
                &crate::actions::GRAPH_TYPE_LABELS,
            ),
            Act::OpenPlotStylePicker => self.open_picker(
                "Plot style",
                PickerAction::PlotStyle,
                &crate::actions::PLOT_STYLE_LABELS,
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
                    intro: "Extract (x, y) points from a plot image. Anchors default to the full image (0..1 data range).".into(),
                    fields: vec![
                        FormField { label: "Image path".into(), value: String::new(), mono: true,
                options: Vec::new(),
            },
                        FormField { label: "X min".into(), value: "0".into(), mono: true,
                options: Vec::new(),
            },
                        FormField { label: "X max".into(), value: "1".into(), mono: true,
                options: Vec::new(),
            },
                        FormField { label: "Y min".into(), value: "0".into(), mono: true,
                options: Vec::new(),
            },
                        FormField { label: "Y max".into(), value: "1".into(), mono: true,
                options: Vec::new(),
            },
                    ],
                    active: 0,
                    action: FormAction::Digitize,
                    result: None,
                }));
            }
            Act::ShowLiveData => {
                let live = self.snapshot.project.live.clone();
                let ws = &self.snapshot.worksheet;
                let source_default = if live.source.contains('→') {
                    String::new()
                } else {
                    live.source.clone()
                };
                let target_default = if live.target.contains('/') && !live.target.contains('·') {
                    live.target.clone()
                } else {
                    format!("{}/{}", ws.book, ws.sheet)
                };
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Live data".into(),
                    intro: "Configure the file/sensor source feeding the active worksheet.".into(),
                    fields: vec![
                        FormField {
                            label: "Source".into(),
                            value: source_default,
                            mono: true,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Target".into(),
                            value: target_default,
                            mono: false,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Rate (Hz)".into(),
                            value: "2".into(),
                            mono: true,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Batch rows".into(),
                            value: "100".into(),
                            mono: true,
                            options: Vec::new(),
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
                        options: Vec::new(),
                    }],
                    active: 0,
                    action: FormAction::BatchImport,
                    result: None,
                }));
            }
            Act::ShowBatchAnalysis => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Batch analysis".into(),
                    intro: "Run an analysis tool across the listed sheets (comma-separated)."
                        .into(),
                    fields: vec![
                        FormField {
                            label: "Sheets".into(),
                            value: "Book1/Sheet1".into(),
                            mono: true,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Tool".into(),
                            value: "peaks".into(),
                            mono: true,
                            options: Vec::new(),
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
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Tool".into(),
                            value: self.analysis_tool.clone(),
                            mono: true,
                            options: Vec::new(),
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
            Act::ExportOrigin => self.open_export_origin_modal(),
            Act::ReconnectBridge => self.reconnect_bridge(cx),
            Act::RecoverAutosave => self.recover_autosave(cx),
            Act::ShowWelcome => {
                if self.zen_mode {
                    self.exit_zen();
                }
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

    pub(crate) fn apply_plot_style_to_selected(&mut self, style_id: &str, cx: &mut Context<Self>) {
        let style = crate::actions::plot_style_id(style_id).to_string();
        let plot_count = self.active_figure().plots.len();
        if plot_count == 0 {
            self.notify_error("Add a plot before choosing a plot style", cx);
            return;
        }
        let idx = self.selected_plot.filter(|i| *i < plot_count).unwrap_or(0);
        self.push_undo();
        let symbol = {
            let plot = &mut self.active_figure_mut().plots[idx];
            plot.style_kind = style.clone();
            let pts = plot.points.len();
            plot.style = format!("{} · {} pts", crate::actions::plot_style_label(&style), pts);
            if matches!(
                style.as_str(),
                "scatter" | "line+symbol" | "errorbar" | "color-mapped scatter" | "3d scatter"
            ) && plot.symbol.trim().is_empty()
            {
                plot.symbol = "o".into();
            }
            if matches!(
                style.as_str(),
                "line"
                    | "bar"
                    | "area"
                    | "step"
                    | "heatmap"
                    | "contour"
                    | "3d surface"
                    | "box"
                    | "violin"
            ) {
                plot.symbol.clear();
            }
            plot.symbol.clone()
        };
        let (layer, within) = plot_bridge_index_in(&self.active_figure().plots, idx);
        if !self.mutate(
            "graph.update_plot",
            json!({"layer": layer, "index": within, "style": style, "symbol": symbol}),
            "Change plot style",
            cx,
        ) {
            return;
        }
        self.selected_plot = Some(idx);
        self.mark_dirty();
        self.status_message = Some(format!(
            "Plot style → {}",
            crate::actions::plot_style_label(&style)
        ));
    }

    pub(crate) fn open_picker(&mut self, title: &str, action: PickerAction, options: &[&str]) {
        let current_value = match action {
            PickerAction::JournalPreset => {
                crate::actions::journal_display_label(&self.active_figure().journal)
            }
            PickerAction::PlotTheme => self.prefs.plot_theme.clone(),
            PickerAction::FigurePaper => self.active_figure().paper_label.clone(),
            PickerAction::GraphType => self.active_figure().graph_type.clone(),
            PickerAction::PlotStyle => {
                let fig = self.active_figure();
                let idx = self
                    .selected_plot
                    .filter(|i| *i < fig.plots.len())
                    .unwrap_or(0);
                fig.plots
                    .get(idx)
                    .map(|p| crate::actions::plot_kind_for_plot(p).to_string())
                    .unwrap_or_default()
            }
            PickerAction::Branch => self.snapshot.timeline.branch.clone(),
            _ => String::new(),
        };
        let options: Vec<String> = options.iter().map(|s| s.to_string()).collect();
        let current = options
            .iter()
            .position(|o| {
                if action == PickerAction::GraphType {
                    crate::actions::graph_type_id(o)
                        == crate::actions::graph_type_id(&current_value)
                } else if action == PickerAction::PlotStyle {
                    crate::actions::plot_style_id(o)
                        == crate::actions::plot_style_id(&current_value)
                } else if action == PickerAction::JournalPreset {
                    crate::actions::journal_canonical(o)
                        == crate::actions::journal_canonical(&current_value)
                } else {
                    o == &current_value || o.contains(&current_value)
                }
            })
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
        self.toast = None;
        if matches!(
            action,
            PickerAction::JournalPreset
                | PickerAction::PlotTheme
                | PickerAction::FigurePaper
                | PickerAction::GraphType
                | PickerAction::PlotStyle
        ) && !self.has_graph()
        {
            self.notify_error("Create or open a graph first", cx);
            self.modal = None;
            return;
        }
        if matches!(
            action,
            PickerAction::JournalPreset
                | PickerAction::PlotTheme
                | PickerAction::FigurePaper
                | PickerAction::GraphType
                | PickerAction::PlotStyle
        ) && !self.ensure_writable("Change figure settings", cx)
        {
            self.modal = None;
            return;
        }
        match action {
            PickerAction::JournalPreset => {
                let Some(preset_name) = crate::actions::journal_canonical(&choice) else {
                    self.notify_error(format!("Unknown journal preset: {choice}"), cx);
                    self.modal = None;
                    return;
                };
                let Some((width_mm, height_mm, dpi)) =
                    crate::actions::journal_preset_metrics(preset_name)
                else {
                    self.notify_error(format!("Unknown journal preset: {choice}"), cx);
                    self.modal = None;
                    return;
                };
                self.push_undo();
                {
                    let fig = self.active_figure_mut();
                    fig.journal = preset_name.to_string();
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
                if !self.mutate(
                    "journal.apply",
                    json!({"name": preset_name}),
                    "Apply journal preset",
                    cx,
                ) {
                    return;
                }
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {
                        "width_mm": width_mm,
                        "height_mm": height_mm,
                        "dpi": dpi,
                        "paper_label": self.active_figure().paper_label,
                    }}),
                    "Apply journal layout",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Journal preset → {preset_name} · {width_mm:.0} × {height_mm:.0} mm · {dpi} DPI"
                ));
            }
            PickerAction::PlotTheme => {
                self.push_undo();
                self.prefs.plot_theme = choice.clone();
                crate::actions::save_preferences(&self.prefs);
                let lower = choice.to_lowercase();
                let palette: &[&str] = if lower.contains("colorblind") {
                    &[
                        "0072B2", "D55E00", "009E73", "CC79A7", "E69F00", "56B4E9", "F0E442",
                        "000000",
                    ]
                } else if lower.contains("monochrome") || lower.contains("gray") {
                    &[
                        "18222F", "4C5B6D", "7A899D", "A6B3C3", "273447", "607289", "8B95A7",
                        "3F5065",
                    ]
                } else if lower.contains("solarized") {
                    &[
                        "268BD2", "DC322F", "859900", "B58900", "6C71C4", "2AA198", "D33682",
                        "CB4B16",
                    ]
                } else if lower.contains("vivid") {
                    &[
                        "E63946", "F4A261", "2A9D8F", "457B9D", "8338EC", "FF006E", "3A86FF",
                        "FB5607",
                    ]
                } else {
                    &[
                        "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A",
                        "8B95A7",
                    ]
                };
                let mut sent_colors = Vec::new();
                {
                    let fig = self.active_figure_mut();
                    for i in 0..fig.plots.len() {
                        let layer = fig.plots[i].panel as usize;
                        let within = fig.plots[..i]
                            .iter()
                            .filter(|p| p.panel as usize == layer)
                            .count();
                        let color = palette[i % palette.len()].to_string();
                        fig.plots[i].color = color.clone();
                        sent_colors.push((layer, within, color));
                    }
                    for (i, entry) in fig.legend.iter_mut().enumerate() {
                        entry.color = palette[i % palette.len()].to_string();
                    }
                }
                for (layer, within, color) in sent_colors {
                    if !self.mutate(
                        "graph.update_plot",
                        json!({"layer": layer, "index": within, "color": color}),
                        "Apply plot palette",
                        cx,
                    ) {
                        return;
                    }
                }
                // The picker changes the series palette; it is not a canvas/plot
                // theme id, so do not store this display label in plot_theme.
                self.mark_dirty();
                self.status_message = Some(format!("Plot theme → {choice}"));
            }
            PickerAction::FigurePaper => {
                self.push_undo();
                let (width_mm, height_mm) = crate::actions::paper_dimensions(&choice);
                {
                    let fig = self.active_figure_mut();
                    fig.paper_label = choice.clone();
                    fig.width_mm = width_mm;
                    fig.height_mm = height_mm;
                }
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {
                        "paper_label": choice,
                        "width_mm": width_mm,
                        "height_mm": height_mm,
                    }}),
                    "Change paper size",
                    cx,
                ) {
                    return;
                }
                self.reset_page_view();
                self.mark_dirty();
                self.status_message = Some(format!("Paper → {choice}"));
            }
            PickerAction::GraphType => {
                let id = crate::actions::graph_type_id(&choice);
                self.push_undo();
                self.active_figure_mut().graph_type = id.to_string();
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"graph_type": id}}),
                    "Change graph layout",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Graph layout → {}",
                    crate::actions::graph_type_label(id)
                ));
            }
            PickerAction::PlotStyle => {
                let id = crate::actions::plot_style_id(&choice).to_string();
                self.apply_plot_style_to_selected(&id, cx);
            }
            PickerAction::Branch => {
                if self.snapshot.timeline.branch != choice {
                    let old_branch = self.snapshot.timeline.branch.clone();
                    {
                        let tl = &mut self.snapshot.timeline;
                        tl.branch = choice.clone();
                        std::mem::swap(&mut tl.steps, &mut tl.side_steps);
                        tl.side_label = old_branch;
                        let main_count = tl.steps.len();
                        tl.side_detail = format!(
                            "{} step{}",
                            main_count,
                            if main_count == 1 { "" } else { "s" }
                        );
                        tl.steps_badge = format!("{} steps · 2 branches", tl.steps.len());
                    }
                }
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
                    .filter(|r| {
                        !self
                            .snapshot
                            .project
                            .recent
                            .iter()
                            .any(|p| p.name == r.name)
                    })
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
                                self.status_message =
                                    Some(format!("{} is already open", recent.name));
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
                options: Vec::new(),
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
        cx.spawn(async move |this, cx| match receiver.await {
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
                    options: Vec::new(),
                },
                FormField {
                    label: "Canvas theme".into(),
                    value: self.prefs.canvas_theme.clone(),
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "UI zoom (%)".into(),
                    value: self.prefs.ui_zoom.to_string(),
                    mono: true,
                    options: Vec::new(),
                },
                FormField {
                    label: "Autosave interval (minutes)".into(),
                    value: self.prefs.autosave_interval_min.to_string(),
                    mono: true,
                    options: Vec::new(),
                },
                FormField {
                    label: "Legend background opacity (%)".into(),
                    value: format!("{:.0}", self.prefs.legend_bg_opacity * 100.0),
                    mono: true,
                    options: Vec::new(),
                },
                FormField {
                    label: "UI refresh rate (Hz)".into(),
                    value: crate::actions::refresh_rate_label(self.prefs.ui_refresh_rate_hz),
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "Axis label gap (px)".into(),
                    value: format!("{:.1}", self.prefs.axis_label_gap),
                    mono: true,
                    options: Vec::new(),
                },
                FormField {
                    label: "Date format".into(),
                    value: self.prefs.date_format.clone(),
                    mono: false,
                    options: crate::actions::DATE_FORMAT_OPTIONS
                        .iter()
                        .map(|s| (*s).to_string())
                        .collect(),
                },
            ],
            toggles: vec![
                ("Light chrome".to_string(), self.light),
                ("Wheel zoom zooms canvas".to_string(), self.prefs.wheel_zoom),
                ("Autosave".to_string(), self.prefs.autosave),
                (
                    "Warn before discarding changes".to_string(),
                    self.prefs.discard_warnings,
                ),
                (
                    "Show data readout on hover".to_string(),
                    self.prefs.show_readout,
                ),
                ("High contrast".to_string(), self.prefs.high_contrast),
                ("Reduce motion".to_string(), self.prefs.reduced_motion),
                (
                    "Colour-vision safe plots".to_string(),
                    self.prefs.color_vision_safe,
                ),
                (
                    "Show live feed in side panel".to_string(),
                    self.prefs.show_live_feed,
                ),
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
            5 => self.prefs.high_contrast = !self.prefs.high_contrast,
            6 => self.prefs.reduced_motion = !self.prefs.reduced_motion,
            7 => {
                self.prefs.color_vision_safe = !self.prefs.color_vision_safe;
                self.prefs.plot_theme = if self.prefs.color_vision_safe {
                    "plot-colorblind".into()
                } else {
                    "Precision Instrument".into()
                };
            }
            8 => self.prefs.show_live_feed = !self.prefs.show_live_feed,
            _ => {}
        }
        gm_ui::set_high_contrast(self.prefs.high_contrast);
        gm_ui::set_reduced_motion(self.prefs.reduced_motion);
        if let Some(Modal::Preferences(p)) = self.modal.as_mut() {
            if let Some((_, value)) = p.toggles.get_mut(index) {
                *value = match index {
                    0 => self.light,
                    1 => self.prefs.wheel_zoom,
                    2 => self.prefs.autosave,
                    3 => self.prefs.discard_warnings,
                    4 => self.prefs.show_readout,
                    5 => self.prefs.high_contrast,
                    6 => self.prefs.reduced_motion,
                    7 => self.prefs.color_vision_safe,
                    8 => self.prefs.show_live_feed,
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
        self.prefs.export_dir = p
            .fields
            .first()
            .map(|f| f.value.clone())
            .unwrap_or_default();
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
        self.prefs.ui_refresh_rate_hz = p
            .fields
            .get(5)
            .map(|f| crate::actions::parse_refresh_rate(&f.value))
            .unwrap_or(self.prefs.ui_refresh_rate_hz);
        self.prefs.axis_label_gap = p
            .fields
            .get(6)
            .and_then(|f| f.value.trim().parse::<f64>().ok())
            .unwrap_or(self.prefs.axis_label_gap)
            .clamp(0.0, 40.0);
        self.prefs.date_format = p
            .fields
            .get(7)
            .map(|f| crate::actions::normalize_date_format(&f.value))
            .unwrap_or_else(|| self.prefs.date_format.clone());
        gm_figure::set_axis_label_gap(self.prefs.axis_label_gap as f32);
        gm_ui::set_ui_zoom_percent(self.prefs.ui_zoom);
        gm_ui::set_high_contrast(self.prefs.high_contrast);
        gm_ui::set_reduced_motion(self.prefs.reduced_motion);
        gpui::set_target_frame_rate(self.prefs.ui_refresh_rate_hz);
        let payload = json!({
            "chrome_theme": if self.light { "light" } else { "dark" },
            "canvas_theme": self.prefs.canvas_theme,
            "plot_theme": self.prefs.plot_theme,
            "wheel_zoom": self.prefs.wheel_zoom,
            "autosave": self.prefs.autosave,
            "autosave_interval_min": self.prefs.autosave_interval_min,
            "ui_zoom": self.prefs.ui_zoom,
            "discard_warnings": self.prefs.discard_warnings,
            "export_dir": self.prefs.export_dir,
            "show_readout": self.prefs.show_readout,
            "legend_bg_opacity": self.prefs.legend_bg_opacity,
            "axis_label_gap": self.prefs.axis_label_gap,
            "ui_refresh_rate_hz": self.prefs.ui_refresh_rate_hz,
            "high_contrast": self.prefs.high_contrast,
            "reduced_motion": self.prefs.reduced_motion,
            "color_vision_safe": self.prefs.color_vision_safe,
            "show_live_feed": self.prefs.show_live_feed,
            "date_format": self.prefs.date_format,
        });
        crate::actions::save_preferences(&self.prefs);
        self.view_sync("prefs.set", payload);
        self.refresh_snapshot_from_bridge(cx);
        self.modal = None;
        self.status_message = Some("Preferences saved".into());
        cx.notify();
    }

    pub(crate) fn apply_history_result(&mut self, result: &Value, cx: &mut Context<Self>) {
        let old_tab = self.active_tab;
        let old_workspace = self.workspace;
        if let Some(snapshot) = result
            .get("snapshot")
            .cloned()
            .and_then(|value| Self::snapshot_from_value(value).ok())
        {
            self.apply_live_snapshot(snapshot, Vec::new(), cx);
            if old_workspace != Workspace::Timeline {
                self.workspace = old_workspace;
            }
            self.active_tab = old_tab.min(self.figures.len().saturating_sub(1));
            if let Some(fig) = self.figures.get(self.active_tab) {
                self.snapshot.figure = fig.clone();
            }
        }
    }

    pub(crate) fn do_undo(&mut self, cx: &mut Context<Self>) {
        if self.local_demo() {
            if let Some(previous) = self.undo_stack.pop() {
                self.redo_stack.push(crate::AppHistoryState {
                    snapshot: self.snapshot.clone(),
                    figures: self.figures.clone(),
                });
                self.restore_history(previous);
                self.status_message = Some("Undo".into());
            } else {
                self.status_message = Some("Nothing to undo".into());
            }
            cx.notify();
            return;
        }
        if !self.ensure_writable("Undo", cx) {
            return;
        }
        match self.bridge_mutate("editor.undo", json!({})) {
            Ok(result) => {
                let undone = result
                    .get("undone")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let label = result
                    .get("label")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                self.apply_history_result(&result, cx);
                self.status_message = Some(if undone {
                    if label.is_empty() {
                        "Undo".into()
                    } else {
                        format!("Undo · {label}")
                    }
                } else {
                    "Nothing to undo".into()
                });
            }
            Err(err) => self.notify_error(format!("Undo failed: {err}"), cx),
        }
        cx.notify();
    }

    pub(crate) fn do_redo(&mut self, cx: &mut Context<Self>) {
        if self.local_demo() {
            if let Some(next) = self.redo_stack.pop() {
                self.undo_stack.push(crate::AppHistoryState {
                    snapshot: self.snapshot.clone(),
                    figures: self.figures.clone(),
                });
                self.restore_history(next);
                self.status_message = Some("Redo".into());
            } else {
                self.status_message = Some("Nothing to redo".into());
            }
            cx.notify();
            return;
        }
        if !self.ensure_writable("Redo", cx) {
            return;
        }
        match self.bridge_mutate("editor.redo", json!({})) {
            Ok(result) => {
                let redone = result
                    .get("redone")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let label = result
                    .get("label")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                self.apply_history_result(&result, cx);
                self.status_message = Some(if redone {
                    if label.is_empty() {
                        "Redo".into()
                    } else {
                        format!("Redo · {label}")
                    }
                } else {
                    "Nothing to redo".into()
                });
            }
            Err(err) => self.notify_error(format!("Redo failed: {err}"), cx),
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
                let text = if lines.is_empty() || (lines.len() == 1 && lines[0].is_empty()) {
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

    pub(crate) fn clear_worksheet_cell(&mut self, row: u32, col: u32, cx: &mut Context<Self>) {
        if let Some(r) = self
            .snapshot
            .worksheet
            .rows
            .iter_mut()
            .find(|r| r.index == row)
            && let Some(c) = r.cells.get_mut(col as usize)
        {
            c.clear();
        }
        self.snapshot.worksheet.formula_value.clear();
        self.snapshot.worksheet.formula_text.clear();
        let cell = format!("{}{}", crate::actions::column_letter_pub(col as usize), row);
        let sheet = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if !self.mutate(
            "worksheet.set_cells",
            json!({
                "a1": cell,
                "values": [[""]],
                "sheet": sheet,
            }),
            "Clear cell",
            cx,
        ) {
            return;
        }
        self.view_sync(
            "worksheet.select",
            json!({
                "sheet": sheet,
                "active_row": row,
                "active_col": col,
            }),
        );
        self.worksheet_recompute_counts();
        self.refresh_sheet_cache();
    }

    pub(crate) fn edit_cut(&mut self, cx: &mut Context<Self>) {
        self.edit_copy(cx);
        if self.workspace == Workspace::Worksheet {
            let row = self.snapshot.worksheet.selection.active_row;
            let col = self.snapshot.worksheet.selection.active_col;
            self.push_undo();
            self.clear_worksheet_cell(row, col, cx);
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
                            ..Default::default()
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
                if !self.mutate(
                    "worksheet.set_cells",
                    json!({
                        "start": active_cell,
                        "sheet": format!("{book}/{sheet}"),
                        "values": bridge_values,
                        "column_names": new_column_names,
                    }),
                    "Paste cells",
                    cx,
                ) {
                    return;
                }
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
                    if idx < self.active_figure().plots.len() {
                        let (layer, within) = self.plot_bridge_index(idx);
                        let removed_name = {
                            let fig = self.active_figure_mut();
                            let plot = fig.plots.remove(idx);
                            let names: std::collections::HashSet<String> =
                                fig.plots.iter().map(|p| p.legend.clone()).collect();
                            fig.legend.retain(|entry| {
                                entry.name != plot.legend && entry.name != plot.name
                                    || names.contains(&entry.name)
                            });
                            plot.legend
                        };
                        if self.bridge.is_some() {
                            match self.rpc(
                                "graph.remove_plot",
                                json!({"layer": layer, "index": within}),
                            ) {
                                Ok(_) => {
                                    self.refresh_snapshot_from_bridge(cx);
                                }
                                Err(err) => {
                                    self.sync_figures();
                                    self.notify_error(format!("Delete plot failed: {err}"), cx);
                                    return;
                                }
                            }
                        }
                        self.mark_dirty();
                        self.status_message = Some(format!("Deleted plot {removed_name}"));
                    }
                } else if self.selected_annotation {
                    let had_annotation = !self.active_figure().annotation.text.trim().is_empty();
                    self.active_figure_mut().annotation.text.clear();
                    self.selected_annotation = false;
                    self.annotation_editing = None;
                    if had_annotation
                        && !self.mutate(
                            "graph.remove_annotation",
                            json!({}),
                            "Delete annotation",
                            cx,
                        )
                    {
                        return;
                    }
                    self.mark_dirty();
                    self.status_message = Some("Deleted annotation".into());
                }
            }
            Workspace::Worksheet => {
                let row = self.snapshot.worksheet.selection.active_row;
                let col = self.snapshot.worksheet.selection.active_col;
                self.clear_worksheet_cell(row, col, cx);
                self.mark_dirty();
                self.status_message =
                    Some(format!("Cleared {}", self.snapshot.worksheet.active_cell));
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

    pub(crate) fn refresh_snapshot_from_bridge(&mut self, cx: &mut Context<Self>) -> bool {
        if self.bridge.is_none() {
            return false;
        }
        if let Ok(value) = self.rpc("snapshot.full", json!({}))
            && let Ok(snapshot) = Self::snapshot_from_value(value)
        {
            self.apply_live_snapshot(snapshot, Vec::new(), cx);
            return true;
        }
        false
    }

    pub(crate) fn plot_bridge_index(&self, idx: usize) -> (usize, usize) {
        plot_bridge_index_in(&self.active_figure().plots, idx)
    }

    pub(crate) fn reorder_layers_local(&mut self, from: usize, to: usize) {
        let fig = self.active_figure_mut();
        let count = fig.layer_count.max(fig.panels.len() as u32).max(1) as usize;
        if from >= count || to >= count || from == to {
            return;
        }
        while fig.panels.len() < count {
            fig.panels.push(gm_bridge::FigurePanel::default());
        }
        let mut order: Vec<usize> = (0..count).collect();
        let moved = order.remove(from);
        order.insert(to, moved);
        let mut new_index = vec![0usize; count];
        for (pos, &old) in order.iter().enumerate() {
            new_index[old] = pos;
        }
        let old_panels = fig.panels.clone();
        for (pos, &old) in order.iter().enumerate() {
            if let Some(panel) = old_panels.get(old) {
                fig.panels[pos] = panel.clone();
            }
        }
        for plot in fig.plots.iter_mut() {
            let old = plot.panel as usize;
            if old < count {
                plot.panel = new_index[old] as u32;
            }
        }
        fig.plots.sort_by_key(|p| p.panel);
        let order_names: Vec<String> = fig.plots.iter().map(|p| p.legend.clone()).collect();
        fig.legend.sort_by_key(|entry| {
            order_names
                .iter()
                .position(|name| *name == entry.name)
                .unwrap_or(usize::MAX)
        });
        fig.layer_count = count as u32;
        if let Some(last) = fig.panels.last()
            && !last.name.trim().is_empty()
        {
            fig.layer_name = last.name.clone();
        }
    }

    pub(crate) fn move_layer(&mut self, from: usize, to: usize, cx: &mut Context<Self>) {
        if !self.has_graph() || from == to {
            return;
        }
        let count = {
            let fig = self.active_figure();
            fig.layer_count.max(fig.panels.len() as u32).max(1) as usize
        };
        if from >= count || to >= count {
            return;
        }
        self.push_undo();
        if self.bridge.is_some() {
            match self.rpc("graph.move_layer", json!({"from": from, "to": to})) {
                Ok(_) => {
                    if !self.refresh_snapshot_from_bridge(cx) {
                        self.reorder_layers_local(from, to);
                    }
                }
                Err(err) => {
                    self.notify_error(format!("Move layer failed: {err}"), cx);
                    return;
                }
            }
        } else {
            self.reorder_layers_local(from, to);
        }
        self.mark_dirty();
        self.status_message = Some("Reordered layers".into());
        cx.notify();
    }

    pub(crate) fn add_layer(&mut self, cx: &mut Context<Self>) {
        if !self.has_graph() {
            self.notify_error("Create or open a graph first", cx);
            return;
        }
        self.push_undo();
        let prev_name = self.active_figure().layer_name.clone();
        let count = {
            let fig = self.active_figure();
            fig.layer_count.max(fig.panels.len() as u32).max(1)
        };
        let n = count + 1;
        let name = format!("Layer {n}");
        {
            let fig = self.active_figure_mut();
            let panel = gm_bridge::FigurePanel {
                name: name.clone(),
                x_label: fig.x_label.clone(),
                y_label: fig.y_label.clone(),
                x_range: fig.x_range,
                y_range: fig.y_range,
                ..Default::default()
            };
            fig.panels.push(panel);
            fig.layer_count = n;
            fig.layer_name = name.clone();
        }
        if self.bridge.is_some() {
            match self.rpc("graph.add_layer", json!({"name": name})) {
                Ok(_) => {
                    if self.refresh_snapshot_from_bridge(cx) {
                        self.mark_dirty();
                        self.status_message = Some(format!("Added {name}"));
                        cx.notify();
                        return;
                    }
                }
                Err(err) => {
                    let fig = self.active_figure_mut();
                    if fig.panels.last().is_some_and(|p| p.name == name) {
                        fig.panels.pop();
                    }
                    fig.layer_count = count;
                    fig.layer_name = prev_name;
                    self.sync_figures();
                    self.notify_error(format!("Add layer failed: {err}"), cx);
                    return;
                }
            }
        }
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
        if !self.mutate(
            "graph.add_annotation",
            json!({"text": "Annotation", "x": x, "y": y}),
            "Add annotation",
            cx,
        ) {
            return;
        }
        self.workspace = Workspace::Figure;
        self.mark_dirty();
        self.status_message = Some("Edit annotation text and press Enter".into());
        cx.notify();
    }

    pub(crate) fn sync_annotation_to_bridge(&mut self) -> bool {
        if !self.has_graph() {
            return true;
        }
        if !self.require_mutations_silent("Update annotation") {
            return false;
        }
        let ann = self.active_figure().annotation.clone();
        self.mutate_silent(
            "graph.apply",
            json!({"fields": {"annotation": {
                "text": ann.text,
                "x": ann.x,
                "y": ann.y,
                "size": ann.size,
                "bold": ann.bold,
                "leader": ann.leader,
                "color": ann.color,
                "leader_x": ann.leader_x,
                "leader_y": ann.leader_y,
            }}}),
            "Update annotation",
        )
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
            color: String::new(),
            width: 1.5,
            line_style: "dash".into(),
        });
        if !self.mutate(
            "graph.add_refline",
            json!({"axis": axis, "value": value, "label": label}),
            "Add reference line",
            cx,
        ) {
            return;
        }
        self.mark_dirty();
        self.status_message = Some(format!(
            "Added {} reference line at {value:.3}{}",
            if axis == "h" {
                "horizontal"
            } else {
                "vertical"
            },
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
                    options: Vec::new(),
                },
                FormField {
                    label: "Label (optional)".into(),
                    value: String::new(),
                    mono: false,
                    options: Vec::new(),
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
        if !self.mutate(
            "graph.remove_refline",
            json!({"index": idx}),
            "Delete reference line",
            cx,
        ) {
            return;
        }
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
        if !self.mutate(
            "graph.apply",
            json!({"fields": {"legend_bg_opacity": value}}),
            "Set legend opacity",
            cx,
        ) {
            return;
        }
        self.mark_dirty();
        self.status_message = Some(format!("Legend background opacity → {:.0}%", value * 100.0));
        cx.notify();
    }

    pub(crate) fn begin_plot_fill_opacity(
        &mut self,
        plot_idx: usize,
        value: f64,
        cx: &mut Context<Self>,
    ) {
        if !self.has_graph() {
            return;
        }
        if let Some(edit) = self.editing.take() {
            self.commit_edit(edit, cx);
        }
        self.push_undo();
        self.fill_opacity_drag = true;
        self.set_plot_fill_opacity(plot_idx, value, cx);
    }

    pub(crate) fn set_plot_fill_opacity(
        &mut self,
        plot_idx: usize,
        value: f64,
        cx: &mut Context<Self>,
    ) {
        if !self.has_graph() {
            return;
        }
        let value = value.clamp(0.0, 1.0);
        let (layer, within) = self.plot_bridge_index(plot_idx);
        let Some(plot) = self.active_figure_mut().plots.get_mut(plot_idx) else {
            return;
        };
        if (plot.fill_opacity - value).abs() < 1e-4 {
            return;
        }
        plot.fill_opacity = value;
        if !self.mutate(
            "graph.update_plot",
            json!({"layer": layer, "index": within, "fill_opacity": value}),
            "Set area opacity",
            cx,
        ) {
            return;
        }
        self.mark_dirty();
        self.status_message = Some(format!("Area opacity → {:.0}%", value * 100.0));
        cx.notify();
    }

    pub(crate) fn toggle_live(&mut self, cx: &mut Context<Self>) {
        let running = self.snapshot.project.live.live;
        if running {
            if !self.mutate("live.stop", json!({}), "Pause live feed", cx) {
                return;
            }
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
            .find(|c| c.name != x_col && c.role == "Y")
            .or_else(|| ws.columns.iter().find(|c| c.name != x_col))
            .map(|c| c.name.clone())
            .unwrap_or_else(|| "Y".into());
        let fig = self.active_figure();
        let layer_count = fig.layer_count.max(fig.panels.len() as u32).max(1);
        let panel_default = (self.active_panel as u32 + 1)
            .clamp(1, layer_count)
            .to_string();
        let style_options: Vec<String> = crate::actions::PLOT_STYLE_LABELS
            .iter()
            .map(|s| s.to_string())
            .collect();
        self.modal = Some(Modal::Form(ModalForm {
            title: "Add plot".into(),
            intro: "Plot a column pair from a worksheet onto the active graph.".into(),
            fields: vec![
                FormField {
                    label: "Sheet".into(),
                    value: sheet,
                    mono: true,
                    options: Vec::new(),
                },
                FormField {
                    label: "X column".into(),
                    value: x_col,
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "Y column".into(),
                    value: y_col,
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "Legend".into(),
                    value: String::new(),
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "Style".into(),
                    value: "Line + symbols".into(),
                    mono: false,
                    options: style_options,
                },
                FormField {
                    label: "Y error column".into(),
                    value: ws
                        .columns
                        .iter()
                        .find(|c| c.role == "YErr")
                        .map(|c| c.name.clone())
                        .unwrap_or_default(),
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "X error column".into(),
                    value: ws
                        .columns
                        .iter()
                        .find(|c| c.role == "XErr")
                        .map(|c| c.name.clone())
                        .unwrap_or_default(),
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "Panel (1-based)".into(),
                    value: panel_default,
                    mono: true,
                    options: Vec::new(),
                },
            ],
            active: 0,
            action: FormAction::AddPlot,
            result: None,
        }));
    }

    pub(crate) fn add_plot_from_form(&mut self, values: &[String], cx: &mut Context<Self>) {
        self.push_undo();
        let sheet = values
            .first()
            .cloned()
            .unwrap_or_else(|| "Book1/Sheet1".into());
        let panel_requested = values
            .get(7)
            .and_then(|v| v.trim().parse::<u32>().ok())
            .unwrap_or((self.active_panel as u32) + 1)
            .max(1);
        let x_name = values.get(1).cloned().unwrap_or_else(|| "X".into());
        let y_name = values.get(2).cloned().unwrap_or_else(|| "Y".into());
        let legend = values
            .get(3)
            .cloned()
            .filter(|s| !s.trim().is_empty())
            .unwrap_or_else(|| y_name.clone());
        let style_label = values
            .get(4)
            .cloned()
            .unwrap_or_else(|| "Line + symbols".into());
        let style_key = crate::actions::plot_style_id(&style_label).to_string();
        let style_display = crate::actions::plot_style_label(&style_key).to_string();
        let yerr = values.get(5).cloned().unwrap_or_default();
        let xerr = values.get(6).cloned().unwrap_or_default();
        let ws = &self.snapshot.worksheet;
        let x_idx = ws
            .columns
            .iter()
            .position(|c| c.name == x_name)
            .unwrap_or(0);
        let y_idx = ws
            .columns
            .iter()
            .position(|c| c.name == y_name)
            .unwrap_or(if ws.columns.len() > 1 { 1 } else { 0 });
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
        let layer_count = fig.layer_count.max(fig.panels.len() as u32).max(1);
        let layer_idx = (panel_requested - 1).min(layer_count - 1);
        let color = colors[fig.plots.len() % colors.len()].to_string();
        let needs_marker = style_key.contains("symbol")
            || matches!(
                style_key.as_str(),
                "line+symbol" | "scatter" | "errorbar" | "color-mapped scatter" | "3d scatter"
            );
        let symbol = if needs_marker { "o" } else { "" };
        fig.plots.push(Plot {
            name: legend.clone(),
            style: format!("{style_display} · {} pts", points.len()),
            style_kind: style_key.clone(),
            legend: legend.clone(),
            color: color.clone(),
            symbol: symbol.into(),
            y_axis: "left".into(),
            cmap: "viridis".into(),
            z_label: "Value".into(),
            z: Vec::new(),
            yerr: Vec::new(),
            xerr: Vec::new(),
            grid: None,
            points,
            line_width: 2.0,
            symbol_size: 7.0,
            line_style: "solid".into(),
            hidden: false,
            fill: false,
            fill_opacity: 0.15,
            panel: layer_idx,
            ..Plot::default()
        });
        fig.legend.push(gm_bridge::LegendEntry {
            name: legend.clone(),
            color: color.clone(),
            symbol: !symbol.is_empty(),
        });
        let bounds: Vec<f64> = fig
            .plots
            .iter()
            .flat_map(|p| p.points.iter().map(|p| p[1]))
            .collect();
        if let (Some(min), Some(max)) = (
            bounds
                .iter()
                .cloned()
                .fold(None, |a: Option<f64>, b| Some(a.map_or(b, |a| a.min(b)))),
            bounds
                .iter()
                .cloned()
                .fold(None, |a: Option<f64>, b| Some(a.map_or(b, |a| a.max(b)))),
        ) {
            let pad = ((max - min) * 0.08).max(0.01);
            fig.y_range = [min - pad, max + pad];
        }
        if self.bridge.is_some() {
            match self.rpc(
                "graph.add_plot",
                json!({
                    "sheet": sheet,
                    "x": x_name,
                    "y": y_name,
                    "legend": legend,
                    "style": style_key,
                    "color": color,
                    "symbol": symbol,
                    "yerr": yerr,
                    "xerr": xerr,
                    "line_width": 2.0,
                    "symbol_size": 7.0,
                    "line_style": "solid",
                    "layer": layer_idx,
                }),
            ) {
                Ok(_) => {
                    self.refresh_snapshot_from_bridge(cx);
                }
                Err(err) => {
                    self.notify_error(format!("Add plot failed: {err}"), cx);
                    return;
                }
            }
        }
        self.active_panel = layer_idx as usize;
        self.sync_figures();
        self.mark_dirty();
        self.workspace = Workspace::Figure;
        self.status_message = Some(format!("Added plot {legend} to panel {}", layer_idx + 1));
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
                options: Vec::new(),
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

    pub(crate) fn check_for_updates(&mut self, cx: &mut Context<Self>) {
        self.status_message = Some("Checking for updates…".into());
        cx.spawn(async move |this, cx| {
            let result = cx
                .background_spawn(async {
                    crate::update::check_latest_release(env!("CARGO_PKG_VERSION"))
                })
                .await;
            let _ = this.update(cx, |this, cx| {
                this.finish_update_check(result, cx);
            });
        })
        .detach();
    }

    fn finish_update_check(
        &mut self,
        result: Result<Option<crate::update::AvailableUpdate>, String>,
        cx: &mut Context<Self>,
    ) {
        self.status_message = None;
        match result {
            Ok(None) => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "Updates".into(),
                    lines: vec![format!(
                        "GraphMatrix {} is up to date.",
                        env!("CARGO_PKG_VERSION")
                    )],
                }));
            }
            Ok(Some(update)) => {
                if let Some(url) = update.download_url.clone() {
                    self.modal = Some(Modal::Confirm(ConfirmModal {
                        title: "Update available".into(),
                        message: format!(
                            "GraphMatrix {} is available (you have {}). Download and install it now? GraphMatrix will close while the installer runs.",
                            update.version,
                            env!("CARGO_PKG_VERSION")
                        ),
                        action: ConfirmAction::InstallUpdate {
                            url,
                            version: update.version,
                        },
                    }));
                } else {
                    self.modal = Some(Modal::Info(InfoModal {
                        title: "Update available".into(),
                        lines: vec![
                            format!(
                                "GraphMatrix {} is available (you have {}).",
                                update.version,
                                env!("CARGO_PKG_VERSION")
                            ),
                            format!("Download it from {}", update.release_url),
                        ],
                    }));
                }
            }
            Err(err) => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "Update check failed".into(),
                    lines: vec![
                        err,
                        format!(
                            "You can check for releases manually at {}",
                            crate::update::RELEASES_PAGE
                        ),
                    ],
                }));
            }
        }
        cx.notify();
    }

    fn install_update(&mut self, url: String, version: String, cx: &mut Context<Self>) {
        self.modal = Some(Modal::Info(InfoModal {
            title: "Installing update".into(),
            lines: vec![
                format!("Downloading GraphMatrix {version}…"),
                "The installer will start and GraphMatrix will close automatically.".into(),
            ],
        }));
        cx.notify();
        cx.spawn(async move |this, cx| {
            let result = cx
                .background_spawn(async move {
                    let destination =
                        std::env::temp_dir().join("GraphMatrix-windows-x64-setup.exe");
                    crate::update::download_file(&url, &destination)?;
                    crate::update::install_update(&destination)?;
                    Ok::<(), String>(())
                })
                .await;
            let _ = this.update(cx, |this, cx| match result {
                Ok(()) => {
                    this.modal = None;
                    cx.quit();
                }
                Err(err) => {
                    this.modal = Some(Modal::Info(InfoModal {
                        title: "Update failed".into(),
                        lines: vec![
                            err,
                            format!(
                                "You can download the installer manually from {}",
                                crate::update::RELEASES_PAGE
                            ),
                        ],
                    }));
                    cx.notify();
                }
            });
        })
        .detach();
    }

    pub(crate) fn confirm_action(&mut self, action: ConfirmAction, cx: &mut Context<Self>) {
        match action {
            ConfirmAction::DeleteObject => self.delete_selected_object(cx),
            ConfirmAction::InstallUpdate { url, version } => {
                self.install_update(url, version, cx);
            }
            ConfirmAction::CloseGraph(idx) => self.close_graph(idx, cx),
            ConfirmAction::ClearRecent => {
                self.push_undo();
                self.snapshot.explorer.recent.clear();
                self.snapshot.project.recent.clear();
                self.recent_projects.clear();
                if let Some(store) = crate::actions::recent_store_path() {
                    if let Some(parent) = store.parent() {
                        let _ = std::fs::create_dir_all(parent);
                    }
                    let _ = std::fs::write(&store, "[]");
                }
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
            ConfirmAction::RemoveLayer(idx) => {
                let fig = self.active_figure();
                let count = fig.layer_count.max(fig.panels.len() as u32).max(1);
                if count > 1 && self.has_graph() {
                    let idx = idx.min(count as usize - 1);
                    let mut removed = false;
                    if self.bridge.is_some() {
                        match self.rpc("graph.remove_layer", json!({"index": idx})) {
                            Ok(_) => {
                                if self.refresh_snapshot_from_bridge(cx) {
                                    removed = true;
                                }
                            }
                            Err(err) => {
                                self.notify_error(format!("Remove layer failed: {err}"), cx);
                                self.modal = None;
                                return;
                            }
                        }
                    }
                    if !removed {
                        let fig = self.active_figure_mut();
                        if idx < fig.panels.len() {
                            fig.panels.remove(idx);
                        }
                        fig.plots.retain(|p| p.panel as usize != idx);
                        for plot in fig.plots.iter_mut() {
                            if plot.panel as usize > idx {
                                plot.panel -= 1;
                            }
                        }
                        fig.layer_count = count - 1;
                        fig.layer_name = fig
                            .panels
                            .last()
                            .map(|p| p.name.clone())
                            .filter(|p| !p.trim().is_empty())
                            .unwrap_or_else(|| format!("Layer {}", fig.layer_count));
                        let names: std::collections::HashSet<String> =
                            fig.plots.iter().map(|p| p.legend.clone()).collect();
                        fig.legend.retain(|entry| names.contains(&entry.name));
                    }
                    self.sync_figures();
                    self.mark_dirty();
                    self.status_message = Some(format!("Removed layer {}", idx + 1));
                }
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
                    .enumerate()
                    .map(|(idx, c)| {
                        let count = ws
                            .rows
                            .iter()
                            .filter(|r| {
                                r.cells
                                    .get(idx)
                                    .map(|v| !v.trim().is_empty())
                                    .unwrap_or(false)
                            })
                            .count();
                        gm_bridge::ObjectColumn {
                            letter: c.letter.clone(),
                            name: c.name.clone(),
                            role: c.role.clone(),
                            units: c.units.clone(),
                            values: count.to_string(),
                            source: if c.has_formula {
                                "Formula column".into()
                            } else {
                                "Imported or generated".into()
                            },
                            is_formula: c.has_formula,
                        }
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
                self.snapshot.explorer.selected_footer = format!("Object selected · {name}");
                self.snapshot.project.active_sheet = self
                    .snapshot
                    .project
                    .sheets
                    .iter()
                    .position(|s| s.name == name)
                    .unwrap_or(self.snapshot.project.active_sheet);
            }
            "graph" => {
                let fig = self
                    .figures
                    .iter()
                    .find(|f| f.name == name)
                    .cloned()
                    .unwrap_or_else(|| self.active_figure().clone());
                let layer_count = fig.layer_count.max(fig.panels.len() as u32).max(1);
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = "GRAPH".into();
                obj.book = crate::actions::graph_type_label(&fig.graph_type).to_string();
                obj.metrics = vec![
                    gm_bridge::Metric {
                        label: "PLOTS".into(),
                        value: fig.plots.len().to_string(),
                        caption: "series".into(),
                    },
                    gm_bridge::Metric {
                        label: "POINTS".into(),
                        value: fig
                            .plots
                            .iter()
                            .map(|p| p.points.len())
                            .sum::<usize>()
                            .to_string(),
                        caption: "values".into(),
                    },
                    gm_bridge::Metric {
                        label: "WIDTH".into(),
                        value: format!("{} mm", fig.width_mm as i32),
                        caption: format!("{} DPI", fig.dpi),
                    },
                    gm_bridge::Metric {
                        label: "LAYERS".into(),
                        value: layer_count.to_string(),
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
                        value: crate::actions::graph_type_label(&fig.graph_type).to_string(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Plot style".into(),
                        value: fig
                            .plots
                            .get(
                                self.selected_plot
                                    .filter(|i| *i < fig.plots.len())
                                    .unwrap_or(0),
                            )
                            .map(|p| {
                                crate::actions::plot_style_label(
                                    crate::actions::plot_kind_for_plot(p),
                                )
                                .to_string()
                            })
                            .unwrap_or_else(|| "No plot".into()),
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
                self.snapshot.explorer.selected_footer = format!("Object selected · {name}");
            }
            "workbook" => {
                let sheets = self
                    .snapshot
                    .project
                    .sheets
                    .iter()
                    .filter(|s| s.book == name)
                    .count();
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = "WORKBOOK".into();
                obj.book = self.snapshot.project.name.clone();
                obj.columns.clear();
                obj.metrics = vec![gm_bridge::Metric {
                    label: "SHEETS".into(),
                    value: sheets.to_string(),
                    caption: "worksheets".into(),
                }];
                obj.properties = vec![
                    gm_bridge::PropertyRow {
                        label: "Type".into(),
                        value: "Workbook".into(),
                        mono: false,
                    },
                    gm_bridge::PropertyRow {
                        label: "Sheets".into(),
                        value: sheets.to_string(),
                        mono: true,
                    },
                ];
                self.snapshot.explorer.selected_footer = format!("Object selected · {name}");
            }
            "project" | "group" | "script" => {
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = match kind.as_str() {
                    "project" => "PROJECT",
                    "group" => "GROUP",
                    _ => "SCRIPT",
                }
                .into();
                obj.book = self.snapshot.project.name.clone();
                obj.columns.clear();
                obj.metrics.clear();
                obj.properties = vec![gm_bridge::PropertyRow {
                    label: "Type".into(),
                    value: match kind.as_str() {
                        "project" => "Project",
                        "group" => "Group",
                        _ => "Script",
                    }
                    .into(),
                    mono: false,
                }];
                self.snapshot.explorer.selected_footer = format!("Object selected · {name}");
            }
            _ => {
                let obj = &mut self.snapshot.explorer.object;
                obj.title = name.clone();
                obj.kind = kind.to_uppercase();
                obj.book = self.snapshot.project.name.clone();
                obj.columns.clear();
                self.snapshot.explorer.selected_footer = format!("Object selected · {name}");
            }
        }
    }

    pub(crate) fn select_explorer_object(
        &mut self,
        kind: &str,
        label: &str,
        cx: &mut Context<Self>,
    ) {
        if matches!(kind, "workbook" | "group" | "project") {
            self.explorer_selected_kind = kind.to_string();
            self.explorer_selected_name = label.to_string();
            for row in self.snapshot.explorer.tree.iter_mut() {
                row.selected = row.kind == kind && row.label == label;
                if row.selected {
                    row.expanded = !row.expanded;
                }
            }
            self.refresh_explorer_object();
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
                    && idx < self.figures.len()
                {
                    self.active_tab = idx;
                    self.sync_figures();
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
        let selected_tool =
            serde_json::to_value(&self.snapshot.analysis.selected_tool).unwrap_or(Value::Null);
        let form_value = serde_json::to_value(&self.snapshot.analysis.form).unwrap_or(Value::Null);
        let toggles_value =
            serde_json::to_value(&self.snapshot.analysis.toggles).unwrap_or(Value::Null);
        self.view_sync(
            "analysis.select_tool",
            json!({
                "id": id,
                "selected_tool": selected_tool,
                "form": form_value,
                "toggles": toggles_value,
            }),
        );
        self.status_message = Some(format!("Analysis tool → {title}"));
    }

    pub(crate) fn reset_analysis_form(&mut self, cx: &mut Context<Self>) {
        let id = self.analysis_tool.clone();
        self.snapshot.analysis.form = analysis_form_for(&id, self);
        self.snapshot.analysis.toggles = analysis_toggles_for(&id);
        let form_value = serde_json::to_value(&self.snapshot.analysis.form).unwrap_or(Value::Null);
        let toggles_value =
            serde_json::to_value(&self.snapshot.analysis.toggles).unwrap_or(Value::Null);
        self.view_sync(
            "analysis.select_tool",
            json!({"id": id, "form": form_value, "toggles": toggles_value}),
        );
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
        let strip_units =
            |value: String| -> String { value.split('·').next().unwrap_or("").trim().to_string() };
        let sheet = get_val("Sheet")
            .unwrap_or_else(|| {
                format!(
                    "{}/{}",
                    self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
                )
            })
            .replace(" / ", "/");
        let x_col = strip_units(get_val("X column").unwrap_or_else(|| "X".into()));
        let y_col = strip_units(get_val("Y column").unwrap_or_else(|| "Y".into()));
        let slope_full_range = tool == "slope"
            && get_val("Window")
                .map(|v| v.to_lowercase().contains("full"))
                .unwrap_or(false);
        let z_col_raw = get_val("Z column").unwrap_or_else(|| y_col.clone());
        let z_col = strip_units(z_col_raw);
        let mut params = json!({
            "tool": tool,
            "sheet": sheet,
            "x": x_col,
            "y": y_col,
        });
        if tool == "surface_fit" {
            params["z"] = json!(z_col);
        }
        for field in &form {
            if field.kind == "section"
                || field.kind == "fixed"
                || field.kind == "select"
                    && matches!(
                        field.label.as_str(),
                        "Sheet" | "X column" | "Y column" | "Z column"
                    )
            {
                continue;
            }
            if slope_full_range && matches!(field.label.as_str(), "Start" | "Stop") {
                continue;
            }
            let key: Option<&str> = match field.label.as_str() {
                "Prominence" => Some("prominence"),
                "Min distance" => Some("distance"),
                "Min width" => Some("width"),
                "Max peaks" => Some("max_peaks"),
                "Method" => Some("method"),
                "Window" => Some("window"),
                "Order" => Some("order"),
                "Points" => Some("points"),
                "Cutoff" => Some("cutoff"),
                "Confidence" => Some("confidence"),
                "Start" => Some("start"),
                "Stop" => Some("stop"),
                "Bins" => Some("bins"),
                "Bin count" => Some("bin_count"),
                "Alpha" => Some("alpha"),
                "Max iterations" => Some("max_iterations"),
                "Detect" => Some("detect"),
                "Baseline" => Some("baseline"),
                "Smoothing" => Some("smoothing"),
                "Model" => Some("model"),
                "Grid points" => Some("grid_n"),
                "Loss" => Some("loss"),
                "Threshold" => Some("threshold"),
                "Quantiles" => Some("quantiles"),
                "Scope" => Some("scope"),
                "Max rows" => Some("max_rows"),
                "Fit" => Some("fit"),
                "Summary" => Some("summary"),
                "Test" => Some("test"),
                _ => None,
            };
            let Some(key) = key else { continue };
            let raw = field.value.trim();
            if raw.is_empty() {
                continue;
            }
            if (field.kind == "number" || raw.parse::<f64>().is_ok())
                && let Ok(n) = raw.parse::<f64>()
            {
                if n.fract() == 0.0
                    && matches!(
                        key,
                        "distance"
                            | "max_peaks"
                            | "window"
                            | "order"
                            | "points"
                            | "bin_count"
                            | "max_iterations"
                            | "quantiles"
                            | "max_rows"
                    )
                {
                    params[key] = json!(n as i64);
                } else {
                    params[key] = json!(n);
                }
                continue;
            }
            params[key] = json!(raw);
        }
        for toggle in &self.snapshot.analysis.toggles {
            match toggle.label.as_str() {
                "Subtract baseline" => params["subtract_baseline"] = json!(toggle.on),
                "Detect negative peaks" => params["negative"] = json!(toggle.on),
                "Refine peak centres" => params["refine"] = json!(toggle.on),
                other => {
                    let key = other.to_lowercase().replace(' ', "_");
                    params[key] = json!(toggle.on);
                }
            }
        }
        if !self.start_async_request(
            "analysis.run",
            params,
            crate::PendingKind::Analysis,
            "Analysis",
            cx,
        ) && self.bridge.is_none()
        {
            self.apply_analysis_local_fallback();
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
        if !targets.iter().any(|(b, s)| b == &ws.book && s == &ws.sheet) {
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
        if let Some((book, sheet)) = parsed
            && self
                .analysis_sheet_targets()
                .iter()
                .any(|(b, s)| b == &book && s == &sheet)
        {
            return (book, sheet);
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

    pub(crate) fn ensure_analysis_graph(&mut self) -> bool {
        if self.has_graph() {
            return true;
        }
        let idx = self.figures.len();
        let graph_name = format!("Graph {}", idx + 1);
        let fig = self.blank_figure(idx, &graph_name);
        self.figures.push(fig);
        self.active_tab = idx;
        self.sync_figures();
        let created = self.active_figure().clone();
        if !self.mutate_silent(
            "graph.create",
            json!({
                "name": graph_name,
                "title": created.title,
                "graph_type": "simple",
            }),
            "Create analysis graph",
        ) {
            return false;
        }
        if !self.mutate_silent(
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
            "Style analysis graph",
        ) {
            return false;
        }
        true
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
        self.snapshot.analysis.session_badge =
            format!("{} results in session", self.analysis_history.len().max(1));
        self.snapshot.analysis.recipe_badge =
            format!("{} recipe", self.snapshot.analysis.selected_tool.title);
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
        let indexed = columns.first().map(|c| c.trim() == "#").unwrap_or(false);
        for (i, row) in table.iter().skip(1).enumerate() {
            if let Some(cells) = row.as_array() {
                let (n, values): (u32, Vec<String>) = if indexed {
                    let n = cells
                        .first()
                        .and_then(|v| {
                            v.as_u64()
                                .or_else(|| v.as_str().and_then(|s| s.parse::<u64>().ok()))
                        })
                        .unwrap_or((i + 1) as u64) as u32;
                    let values = cells
                        .iter()
                        .skip(1)
                        .map(|v| match v {
                            Value::String(s) => s.clone(),
                            other => other.to_string(),
                        })
                        .collect();
                    (n, values)
                } else {
                    let values = cells
                        .iter()
                        .map(|v| match v {
                            Value::String(s) => s.clone(),
                            other => other.to_string(),
                        })
                        .collect();
                    ((i + 1) as u32, values)
                };
                rows_out.push(gm_bridge::AnalysisRow { n, values });
            }
        }
        if columns.is_empty() {
            columns = vec!["#".into(), "X".into(), "Y".into(), "Height".into()];
        }
        if !indexed && !columns.is_empty() {
            // Keep the label column visible without an extra index header.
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
        let preferred = curve_names
            .iter()
            .find(|name| parse_pts(name).len() >= 2)
            .cloned()
            .or_else(|| curve_names.first().cloned());
        if let Some(first) = preferred {
            res.preview_curve = parse_pts(&first);
            res.curve_selector = first;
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
                .unwrap_or(if ws.columns.len() > 1 { 1 } else { 0 });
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
            if row.values.len() >= 2
                && let (Ok(x), Ok(y)) = (row.values[0].parse::<f64>(), row.values[1].parse::<f64>())
            {
                peaks.push([x, y]);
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

    pub(crate) fn add_curve_columns(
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
                ..Default::default()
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
                ..Default::default()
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
        let Some(result) = self.last_analysis.clone() else {
            self.notify_error("Run an analysis before adding columns", cx);
            return;
        };
        let (target_book, target_sheet) = self.resolved_analysis_sheet();
        // Peak tables carry several numeric fields per peak; add them all so
        // adding columns is not lossy.
        let peaks_table = result
            .get("tables")
            .and_then(|t| t.get("Peaks"))
            .and_then(Value::as_array)
            .cloned();
        let tool = result.get("tool").and_then(Value::as_str).unwrap_or("");
        if matches!(tool, "peaks" | "peak" | "peak_analysis")
            && let Some(table) = peaks_table
            && let Some(header) = table.first().and_then(Value::as_array)
        {
            let headers: Vec<String> = header
                .iter()
                .map(|v| v.as_str().unwrap_or("").to_string())
                .collect();
            let mut mapping = serde_json::Map::new();
            let mut added_names = Vec::new();
            for (ci, name) in headers.iter().enumerate() {
                if ci == 0 || name.trim().is_empty() {
                    continue;
                }
                let mut values = Vec::new();
                let mut numeric = true;
                for row in table.iter().skip(1) {
                    let text = row
                        .as_array()
                        .and_then(|r| r.get(ci))
                        .map(|v| match v {
                            Value::String(s) => s.clone(),
                            other => other.to_string(),
                        })
                        .unwrap_or_default();
                    match text.trim().parse::<f64>() {
                        Ok(v) if v.is_finite() => values.push(v),
                        _ => {
                            numeric = false;
                            break;
                        }
                    }
                }
                if !numeric || values.is_empty() {
                    continue;
                }
                let clean: String = name
                    .chars()
                    .map(|c| {
                        if c.is_alphanumeric() || c == '_' {
                            c
                        } else {
                            '_'
                        }
                    })
                    .collect();
                let col_name = if clean.eq_ignore_ascii_case("x") {
                    "Peaks_X".to_string()
                } else if clean.eq_ignore_ascii_case("y") {
                    "Peaks_Y".to_string()
                } else {
                    format!("Peaks_{clean}")
                };
                mapping.insert(
                    col_name.clone(),
                    json!({
                        "y": values,
                        "role": if col_name == "Peaks_X" { "X" } else { "Y" },
                    }),
                );
                added_names.push(col_name);
            }
            if !mapping.is_empty() {
                self.push_undo();
                let target_is_current = target_book == self.snapshot.worksheet.book
                    && target_sheet == self.snapshot.worksheet.sheet;
                let sheet_label = format!("{target_book}/{target_sheet}");
                let rpc_result = self.rpc(
                    "analysis.add_columns",
                    json!({"sheet": sheet_label, "columns": mapping.clone()}),
                );
                if let Err(err) = rpc_result {
                    self.notify_error(format!("Add columns failed: {err}"), cx);
                    return;
                }
                if target_is_current {
                    for (col_name, payload) in &mapping {
                        let values: Vec<f64> = payload
                            .get("y")
                            .and_then(Value::as_array)
                            .map(|arr| arr.iter().filter_map(Value::as_f64).collect())
                            .unwrap_or_default();
                        let role = payload.get("role").and_then(Value::as_str).unwrap_or("Y");
                        let idx = self.snapshot.worksheet.columns.len();
                        self.snapshot.worksheet.columns.push(Column {
                            letter: crate::actions::column_letter_pub(idx),
                            name: col_name.clone(),
                            role: role.into(),
                            units: String::new(),
                            kind: "Float64".into(),
                            has_formula: false,
                            width: 122.0,
                            ..Default::default()
                        });
                        let needed = self.snapshot.worksheet.rows.len().max(values.len());
                        while self.snapshot.worksheet.rows.len() < needed {
                            let index = (self.snapshot.worksheet.rows.len() + 1) as u32;
                            let width = self.snapshot.worksheet.columns.len();
                            self.snapshot.worksheet.rows.push(gm_bridge::Row {
                                index,
                                cells: vec![String::new(); width],
                                note: String::new(),
                            });
                        }
                        let width = self.snapshot.worksheet.columns.len();
                        for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
                            while row.cells.len() < width {
                                row.cells.push(String::new());
                            }
                            if let Some(v) = values.get(i) {
                                row.cells[idx] = format!("{v:.4}");
                            }
                        }
                    }
                    self.snapshot.worksheet.total_rows = self
                        .snapshot
                        .worksheet
                        .total_rows
                        .max(self.snapshot.worksheet.rows.len() as u32);
                    self.worksheet_recompute_counts();
                    self.refresh_sheet_cache();
                    self.project_sheet_size_sync();
                }
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Added {} to {target_book} / {target_sheet}",
                    added_names.join(", ")
                ));
                cx.notify();
                return;
            }
        }
        let Some((curve_name, xs, ys)) = self.selected_analysis_curve() else {
            self.notify_error("Run an analysis that produces a curve first", cx);
            return;
        };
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
        let Some((mut curve_name, mut xs, mut ys)) = self.selected_analysis_curve() else {
            self.notify_error("Run an analysis that produces a curve first", cx);
            return;
        };
        if xs.len() < 2 || ys.len() < 2 {
            let curves = self
                .last_analysis
                .as_ref()
                .map(analysis_curves)
                .unwrap_or_default();
            if let Some((name, cx_vals, cy_vals)) = curves
                .into_iter()
                .find(|(_, a, b)| a.len() >= 2 && b.len() >= 2)
            {
                curve_name = name;
                xs = cx_vals;
                ys = cy_vals;
            }
        }
        let points: Vec<[f64; 2]> = xs.iter().zip(ys.iter()).map(|(x, y)| [*x, *y]).collect();
        if points.len() < 2 {
            self.notify_error("Analysis curve has too few points to plot", cx);
            return;
        }
        let (target_book, target_sheet) = self.resolved_analysis_sheet();
        self.push_undo();
        let (x_name, y_name) =
            self.add_curve_columns(&curve_name, &xs, &ys, &target_book, &target_sheet);
        if !self.ensure_analysis_graph() {
            self.notify_error("Could not create analysis graph", cx);
            return;
        }
        let layer_name = if self.active_figure().plots.is_empty() {
            None
        } else {
            let fig = self.active_figure();
            let count = fig.layer_count.max(fig.panels.len() as u32).max(1);
            Some(format!("Layer {}", count + 1))
        };
        let colors = [
            "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
        ];
        let plot_panel = {
            let fig = self.active_figure_mut();
            let panel = if let Some(name) = &layer_name {
                let count = fig.layer_count.max(fig.panels.len() as u32).max(1);
                let new_panel = gm_bridge::FigurePanel {
                    name: name.clone(),
                    x_label: x_name.clone(),
                    y_label: y_name.clone(),
                    ..Default::default()
                };
                fig.panels.push(new_panel);
                fig.layer_count = count + 1;
                fig.layer_name = name.clone();
                count
            } else {
                0
            };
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
                panel,
                ..Plot::default()
            });
            fig.legend.push(gm_bridge::LegendEntry {
                name: curve_name.clone(),
                color,
                symbol: false,
            });
            panel
        };
        let _ = plot_panel;
        self.sync_figures();
        self.mark_dirty();
        let plot_color = self
            .active_figure()
            .plots
            .last()
            .map(|p| p.color.clone())
            .unwrap_or_else(|| "0C8C93".into());
        if self.bridge.is_some() {
            match self.rpc(
                "analysis.plot_curve",
                json!({
                    "sheet": format!("{target_book}/{target_sheet}"),
                    "x": x_name,
                    "y": y_name,
                    "legend": curve_name,
                    "x_label": x_name,
                    "y_label": y_name,
                    "layer_name": layer_name.unwrap_or_default(),
                    "style": "line",
                    "symbol": "",
                    "color": plot_color,
                }),
            ) {
                Ok(_) => {
                    self.refresh_snapshot_from_bridge(cx);
                }
                Err(err) => {
                    self.notify_error(format!("Plot curve failed: {err}"), cx);
                    return;
                }
            }
        }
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
        if !self.ensure_analysis_graph() {
            self.notify_error("Could not create analysis graph", cx);
            return;
        }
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
        if !self.mutate(
            "analysis.annotate",
            json!({
                "text": text,
                "x": x,
                "y": y,
                "bold": true,
                "leader": true,
                "color": self.active_figure().annotation.color,
            }),
            "Annotate graph",
            cx,
        ) {
            return;
        }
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
                options: Vec::new(),
            }],
            active: 0,
            action: FormAction::ExportTable,
            result: None,
        }));
    }

    pub(crate) fn write_analysis_table(&mut self, path: &str, cx: &mut Context<Self>) {
        let res = self.snapshot.analysis.results.clone();
        let indexed = res
            .columns
            .first()
            .map(|c| c.trim() == "#")
            .unwrap_or(false);
        let mut text = String::new();
        text.push_str(&res.columns.join(","));
        text.push('\n');
        for row in &res.rows {
            if indexed {
                text.push_str(&row.n.to_string());
                if !row.values.is_empty() {
                    text.push(',');
                }
            }
            text.push_str(&row.values.join(","));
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
        if let Ok(entries) = self.rpc("history.log", json!({}))
            && let Some(arr) = entries.get("entries").and_then(Value::as_array)
            && !arr.is_empty()
        {
            lines.push(String::new());
            lines.push("PROVENANCE".into());
            for entry in arr.iter().rev().take(12) {
                let time = entry.get("time").and_then(Value::as_str).unwrap_or("");
                let text = entry.get("text").and_then(Value::as_str).unwrap_or("");
                lines.push(format!("  {time} · {text}"));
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
        let old_sheet = (
            self.snapshot.worksheet.book.clone(),
            self.snapshot.worksheet.sheet.clone(),
        );
        let old_linked = self.snapshot.worksheet.linked;
        let old_annotation_text = self.snapshot.figure.annotation.text.clone();
        let editing_keep = self.editing.take();
        let annotation_edit_keep = self.annotation_editing.take();
        let selected_plot_keep = self.selected_plot;
        self.last_ack_revision = snapshot.revision;
        self.snapshot = snapshot;
        crate::actions::ensure_console_api_refs(&mut self.snapshot);
        crate::actions::normalize_snapshot_journals(&mut self.snapshot);
        if old_linked
            && old_sheet
                == (
                    self.snapshot.worksheet.book.clone(),
                    self.snapshot.worksheet.sheet.clone(),
                )
        {
            self.snapshot.worksheet.linked = true;
        }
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
        if !self.snapshot.worksheet.linked {
            for fig in self.figures.iter_mut() {
                for plot in fig.plots.iter_mut() {
                    plot.brushed_points.clear();
                }
            }
            self.snapshot.worksheet.brushed_rows.clear();
            if !self.snapshot.figure.plots.is_empty() {
                for plot in self.snapshot.figure.plots.iter_mut() {
                    plot.brushed_points.clear();
                }
            }
        }
        if self.figures.is_empty() {
            self.active_tab = 0;
            self.snapshot.figure = self.empty_figure.clone();
        } else {
            self.active_tab = active_graph.min(self.figures.len() - 1);
            self.snapshot.figure = self.figures[self.active_tab].clone();
        }
        let new_sheet = (
            self.snapshot.worksheet.book.clone(),
            self.snapshot.worksheet.sheet.clone(),
        );
        self.editing = if old_sheet == new_sheet {
            editing_keep
        } else {
            None
        };
        let new_annotation_text = self.snapshot.figure.annotation.text.clone();
        self.annotation_editing = if old_annotation_text == new_annotation_text {
            annotation_edit_keep
        } else {
            None
        };
        if let Some(fig) = self.figures.get(self.active_tab) {
            self.selected_plot = selected_plot_keep.filter(|idx| *idx < fig.plots.len());
        } else {
            self.selected_plot = None;
        }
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
        self.finish_pending_console(cx);
        self.poll_pending_requests(cx);
        if self.resync_pending {
            self.resync_pending = false;
            if self.bridge.is_some() {
                let _ = self.refresh_snapshot_from_bridge(cx);
            }
        }
        let health = match self.bridge.as_mut() {
            Some(bridge) => bridge.is_alive(),
            None => return,
        };
        if let Err(reason) = health {
            self.mark_disconnected(reason.clone());
            let msg = format!(
                "Sidecar connection lost: {reason}. Project edits are disabled until you reconnect."
            );
            self.status_message = Some(msg.clone());
            self.toast = Some((msg, true));
            cx.notify();
            return;
        }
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
                    if let Some(value) = event.get("snapshot").cloned()
                        && let Ok(snapshot) = Self::snapshot_from_value(value)
                    {
                        if crate::actions::snapshot_is_stale(
                            self.snapshot.revision,
                            snapshot.revision,
                        ) {
                            // Drop an older full snapshot so it cannot overwrite
                            // newer local/bridge state.
                            continue;
                        }
                        let opened = event
                            .get("open_graphs")
                            .and_then(Value::as_array)
                            .map(|items| {
                                items
                                    .iter()
                                    .filter_map(|v| v.as_str().map(str::to_string))
                                    .collect()
                            })
                            .unwrap_or_default();
                        self.apply_live_snapshot(snapshot, opened, cx);
                    }
                }
                "task.progress" => {
                    if let Some(task_id) = event.get("task_id").and_then(Value::as_u64)
                        && let Some(pending) = self
                            .pending_requests
                            .iter()
                            .find(|p| p.task_id == Some(task_id))
                    {
                        let context = pending.context.clone();
                        let stage = event
                            .get("stage")
                            .and_then(Value::as_str)
                            .unwrap_or("running");
                        let progress = event.get("progress").and_then(Value::as_f64).unwrap_or(0.0);
                        self.status_message = Some(format!(
                            "{context} · {stage} {:.0}%",
                            (progress * 100.0).clamp(0.0, 100.0)
                        ));
                    }
                }
                "task.completed" => {
                    self.handle_task_completed_event(event, cx);
                }
                "task.cancelled" => {
                    if let Some(task_id) = event.get("task_id").and_then(Value::as_u64)
                        && let Some(idx) = self
                            .pending_requests
                            .iter()
                            .position(|p| p.task_id == Some(task_id))
                    {
                        self.complete_pending_request(idx, Err("request cancelled".into()), cx);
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
                    self.toast = None;
                    let outcome = self.handle_ipc_ui_action(&action, &params, window, cx);
                    let payload = match outcome {
                        Ok(result) => json!({"id": id, "ok": true, "result": result}),
                        Err(err) => json!({"id": id, "ok": false, "error": err}),
                    };
                    self.bridge_notify("ipc.action_result", payload);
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
                "fields": form.fields.iter().map(|f| json!({"label": f.label, "value": f.value, "options": f.options})).collect::<Vec<_>>(),
                "result": form.result,
            }),
            Some(Modal::Preferences(p)) => json!({
                "kind": "preferences",
                "active_field": p.active_field,
                "active_toggle": p.active_toggle,
                "fields": p.fields.iter().map(|f| json!({"label": f.label, "value": f.value})).collect::<Vec<_>>(),
                "toggles": p.toggles.iter().map(|(label, on)| json!({"label": label, "on": on})).collect::<Vec<_>>(),
            }),
            Some(Modal::Confirm(c)) => {
                json!({"kind": "confirm", "title": c.title, "message": c.message})
            }
            Some(Modal::Info(info)) => {
                json!({"kind": "info", "title": info.title, "lines": info.lines})
            }
            Some(Modal::Palette(p)) => {
                json!({"kind": "palette", "query": p.query, "selected": p.selected})
            }
            Some(Modal::Picker(p)) => {
                json!({"kind": "picker", "title": p.title, "current": p.current, "options": p.options})
            }
        }
    }

    pub(crate) fn ui_state_json(&self) -> Value {
        let ws = &self.snapshot.worksheet;
        let fig = self.active_figure();
        json!({
            "workspace": format!("{:?}", self.workspace),
            "connection": {
                "connected": self.bridge.is_some(),
                "demo_mode": self.demo_mode,
                "mutations_enabled": self.mutations_enabled(),
                "error": self.connection_error,
                "revision": self.snapshot.revision,
                "last_ack_revision": self.last_ack_revision,
                "lost_unsaved_work": self.lost_unsaved_work,
                "recovery": self.recovery_info,
            },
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
                "column_roles": ws.columns.iter().map(|c| json!({"name": c.name, "role": c.role, "kind": c.kind})).collect::<Vec<_>>(),
                "column_props": {
                    "name": ws.column_props.name,
                    "role": ws.column_props.role,
                    "kind": ws.column_props.kind,
                    "formula_display": ws.column_props.formula_display,
                },
                "linked": ws.linked,
                "brushed_rows": ws.brushed_rows,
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
                "graph_type": fig.graph_type,
                "layout_rows": fig.layout_rows,
                "layout_cols": fig.layout_cols,
                "panel_gap_x": fig.panel_gap_x,
                "panel_gap_y": fig.panel_gap_y,
                "y_delta": fig.y_delta,
                "stack_offset": fig.stack_offset,
                "y_mode": fig.y_mode,
                "layer_y_modes": fig.layer_y_modes,
                "y_modes": fig.layer_y_modes,
                "journal": fig.journal,
                "paper_label": fig.paper_label,
                "width_mm": fig.width_mm,
                "height_mm": fig.height_mm,
                "dpi": fig.dpi,
                "x_label": fig.x_label,
                "y_label": fig.y_label,
                "layer_count": fig.layer_count,
                "panels": fig.panels.len(),
                "plots": fig.plots.len(),
                "brushed_points": fig.plots.iter().map(|p| p.brushed_points.len()).sum::<usize>(),
                "legend": fig.legend.len(),
                "annotation": fig.annotation.text,
            },
            "explorer": {
                "selected_kind": self.explorer_selected_kind,
                "selected_name": self.explorer_selected_name,
                "object": {
                    "title": self.snapshot.explorer.object.title,
                    "kind": self.snapshot.explorer.object.kind,
                    "book": self.snapshot.explorer.object.book,
                    "metrics": self.snapshot.explorer.object.metrics.iter().map(|m| json!({"label": m.label, "value": m.value, "caption": m.caption})).collect::<Vec<_>>(),
                    "properties": self.snapshot.explorer.object.properties.iter().map(|p| json!({"label": p.label, "value": p.value})).collect::<Vec<_>>(),
                },
                "recent": self.snapshot.explorer.recent.iter().map(|r| json!({"name": r.name, "path": r.path, "open": r.open})).collect::<Vec<_>>(),
            },
            "analysis": {
                "tool": self.analysis_tool,
                "form": self.snapshot.analysis.form.iter().map(|f| json!({"kind": f.kind, "label": f.label, "value": f.value, "unit": f.unit})).collect::<Vec<_>>(),
                "toggles": self.snapshot.analysis.toggles.iter().map(|t| json!({"label": t.label, "on": t.on})).collect::<Vec<_>>(),
                "result_title": self.snapshot.analysis.results.title,
                "result_rows": self.snapshot.analysis.results.rows.len(),
                "result_columns": self.snapshot.analysis.results.columns,
                "last_analysis": self.last_analysis,
            },
            "timeline": {
                "steps": self.snapshot.timeline.steps.len(),
                "side_steps": self.snapshot.timeline.side_steps.len(),
                "steps_badge": self.snapshot.timeline.steps_badge,
                "branch": self.snapshot.timeline.branch,
                "selected_step": self.snapshot.timeline.selected.number,
                "undo_snippet": self.snapshot.timeline.selected.undo_snippet,
            },
            "console": {
                "input": self.snapshot.console.input,
                "macro_note": self.snapshot.console.macro_note,
                "recorder_state": self.snapshot.console.session.recorder_state,
                "last_run_ms": self.snapshot.console.last_run_ms,
                "variables": self.snapshot.console.session.variables.iter().map(|v| json!({"name": v.name, "type": v.value_type})).collect::<Vec<_>>(),
                "transcript_blocks": self.snapshot.console.transcript.len(),
                "api_refs": self.snapshot.console.api_refs.iter().map(|r| r.call.clone()).collect::<Vec<_>>(),
            },
            "pending_requests": self.pending_requests.iter().map(|p| json!({
                "method": p.method,
                "context": p.context,
                "task_id": p.task_id,
                "request_id": p.request_id,
                "elapsed_ms": p.started.elapsed().as_millis() as u64,
            })).collect::<Vec<_>>(),
            "modal": self.ipc_modal_json(),
            "open_menu": self.open_menu.map(|m| format!("{:?}", m)),
            "context_menu": self.context_menu.as_ref().map(|m| json!({
                "title": m.title,
                "items": m.items.iter().map(|i| json!({"label": i.label, "action": i.action})).collect::<Vec<_>>(),
            })),
            "quick_settings": self.quick_settings.as_ref().map(|q| json!({"x": q.x, "y": q.y, "target": format!("{:?}", q.target)})),
            "export_open": self.export_open,
            "inspector_open": self.inspector_open,
            "zen": self.zen_mode,
            "light": self.light,
            "selected_annotation": self.selected_annotation,
            "selected_plot": self.selected_plot,
            "editing": self.editing.as_ref().map(|e| json!({"target": format!("{:?}", e.target), "text": e.text})),
            "annotation_editing": self.annotation_editing,
            "status_message": self.status_message,
            "toast": self.toast.as_ref().map(|(m, err)| json!({"message": m, "error": err})),
            "zoom": self.zoom,
            "pan": [self.pan.0, self.pan.1],
            "page_zoom": self.page_zoom,
            "page_pan": [self.page_pan.0, self.page_pan.1],
            "canvas": {
                "width": self.canvas_width,
                "height": self.canvas_height,
            },
            "paper_origin": [self.paper_origin.0, self.paper_origin.1],
            "prefs": {
                "wheel_zoom": self.prefs.wheel_zoom,
                "autosave": self.prefs.autosave,
                "autosave_interval_min": self.prefs.autosave_interval_min,
                "ui_zoom": self.prefs.ui_zoom,
                "discard_warnings": self.prefs.discard_warnings,
                "canvas_theme": self.prefs.canvas_theme,
                "plot_theme": self.prefs.plot_theme,
                "show_readout": self.prefs.show_readout,
                "legend_bg_opacity": self.prefs.legend_bg_opacity,
                "axis_label_gap": self.prefs.axis_label_gap,
                "ui_refresh_rate_hz": self.prefs.ui_refresh_rate_hz,
                "high_contrast": self.prefs.high_contrast,
                "reduced_motion": self.prefs.reduced_motion,
                "color_vision_safe": self.prefs.color_vision_safe,
                "show_live_feed": self.prefs.show_live_feed,
            },
            "act_names": [
                "workspace:figure", "workspace:worksheet", "workspace:explorer", "workspace:analysis", "workspace:console", "workspace:timeline",
                "menu:file", "menu:edit", "menu:data", "menu:graph", "menu:analyze", "menu:export", "menu:view", "menu:tools", "menu:help",
                "new_graph", "add_sheet", "add_workbook", "add_sample_data", "import_data", "save_project", "new_project", "open_project",
                "undo", "redo", "delete_selection", "add_annotation", "add_plot", "add_layer", "toggle_legend", "toggle_inspector",
                "toggle_theme", "toggle_zen", "open_export", "zoom_in", "zoom_out", "zoom_fit", "show_preferences", "show_command_palette",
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
            params.get(key).and_then(Value::as_u64).map(|v| v as usize)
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
                if params
                    .get("shift")
                    .and_then(Value::as_bool)
                    .unwrap_or(false)
                {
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
            "shortcuts.reload" => {
                self.shortcut_overrides = crate::actions::load_shortcut_overrides();
                Ok(self.ui_state_json())
            }
            "list_shortcuts" => {
                let entries: Vec<Value> = crate::actions::shortcut_defaults()
                    .into_iter()
                    .map(|(action_id, defaults)| {
                        let shortcuts = self.effective_shortcuts(action_id);
                        json!({
                            "action_id": action_id,
                            "shortcuts": shortcuts,
                            "defaults": defaults,
                            "customized": shortcuts != defaults,
                        })
                    })
                    .collect();
                Ok(json!({"shortcuts": entries}))
            }
            "set_shortcut" | "reset_shortcut" => {
                let action_id = param_str("action_id").unwrap_or_default();
                if action == "reset_shortcut" {
                    if action_id.is_empty() {
                        self.shortcut_overrides.clear();
                    } else {
                        self.shortcut_overrides.remove(&action_id);
                    }
                } else {
                    let shortcut = param_str("shortcut").unwrap_or_default();
                    if shortcut.trim().is_empty() {
                        self.shortcut_overrides
                            .insert(action_id.clone(), String::new());
                    } else {
                        self.shortcut_overrides.insert(action_id.clone(), shortcut);
                    }
                }
                crate::actions::save_shortcut_overrides(&self.shortcut_overrides);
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
                            if prefs.active_toggle.is_none()
                                && let Some(field) = prefs.fields.get_mut(prefs.active_field)
                            {
                                field.value = value;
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

pub(crate) fn parse_act_name(name: &str, params: &Value) -> Option<Act> {
    let arg_usize = |key: &str| params.get(key).and_then(Value::as_u64).map(|v| v as usize);
    let arg_u32 = |key: &str| params.get(key).and_then(Value::as_u64).map(|v| v as u32);
    let arg_str = |key: &str| params.get(key).and_then(Value::as_str).unwrap_or("");
    let mut parts = name.splitn(2, ':');
    let head = parts.next().unwrap_or("");
    let tail = parts.next();
    match head {
        "workspace" => {
            let value = tail
                .map(str::to_string)
                .or_else(|| {
                    params
                        .get("name")
                        .and_then(Value::as_str)
                        .map(str::to_string)
                })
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
                .or_else(|| {
                    params
                        .get("menu")
                        .and_then(Value::as_str)
                        .map(str::to_string)
                })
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
                "range" => crate::Tool::Range,
                _ => return None,
            };
            return Some(Act::Tool(tool));
        }
        "select_tab" => {
            return Some(Act::SelectTab(
                tail.and_then(|t| t.parse().ok())
                    .or_else(|| arg_usize("index"))
                    .unwrap_or(0),
            ));
        }
        "close_tab" => {
            return Some(Act::CloseTab(
                tail.and_then(|t| t.parse().ok())
                    .or_else(|| arg_usize("index"))
                    .unwrap_or(0),
            ));
        }
        "open_graph" => {
            return Some(Act::OpenGraph(
                tail.and_then(|t| t.parse().ok())
                    .or_else(|| arg_usize("index"))
                    .unwrap_or(0),
            ));
        }
        "open_sheet" => {
            return Some(Act::OpenSheet(
                tail.and_then(|t| t.parse().ok())
                    .or_else(|| arg_usize("index"))
                    .unwrap_or(0),
            ));
        }
        "select_cell" | "select_worksheet_cell" => {
            return Some(Act::SelectWorksheetCell(
                arg_u32("row").unwrap_or(1),
                arg_u32("col").unwrap_or(0),
            ));
        }
        "graph_type" => return Some(Act::GraphType(arg_usize("index").unwrap_or(0))),
        "plot_style" => return Some(Act::PlotStyle(arg_usize("index").unwrap_or(0))),
        "export_format" => return Some(Act::SetExportFormat(arg_usize("index").unwrap_or(0))),
        "set_theme" => return Some(Act::SetTheme(arg_str("name").eq_ignore_ascii_case("light"))),
        "analysis_tool" | "analysis_method" => {
            let value = tail
                .map(str::to_string)
                .or_else(|| {
                    params
                        .get("name")
                        .and_then(Value::as_str)
                        .map(str::to_string)
                })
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
        "toggle_zen" | "zen" | "maximize_figure" => Some(Act::ToggleZen),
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
        "reconnect_bridge" | "reconnect" => Some(Act::ReconnectBridge),
        "recover_autosave" => Some(Act::RecoverAutosave),
        "new_project" => Some(Act::NewProject),
        "open_project" => Some(Act::OpenProject),
        "show_preferences" | "preferences" => Some(Act::ShowPreferences),
        "show_shortcuts" => Some(Act::ShowShortcuts),
        "show_docs" => Some(Act::ShowDocs),
        "show_about" => Some(Act::ShowAbout),
        "check_for_updates" | "check_updates" => Some(Act::CheckForUpdates),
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
        "open_plot_style_picker" => Some(Act::OpenPlotStylePicker),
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
        "export_origin" => Some(Act::ExportOrigin),
        "show_welcome" => Some(Act::ShowWelcome),
        _ => None,
    }
}

pub(crate) fn act_requires_sidecar(act: &Act) -> bool {
    matches!(
        act,
        Act::SaveProject
            | Act::SaveProjectAs
            | Act::NewProject
            | Act::OpenProject
            | Act::Undo
            | Act::Redo
            | Act::Cut
            | Act::Paste
            | Act::DeleteSelection
            | Act::AddWorkbook
            | Act::AddSheet
            | Act::ImportData
            | Act::AddSampleData
            | Act::NewGraph
            | Act::GraphType(_)
            | Act::PlotStyle(_)
            | Act::TogglePlotGrid
            | Act::ToggleLegend
            | Act::ToggleLegendBorder
            | Act::ToggleMinorTicks
            | Act::ToggleYAxis
            | Act::ToggleBold
            | Act::ToggleLeader
            | Act::ToggleXScale
            | Act::ToggleYScale
            | Act::AddLayer
            | Act::AddPlot
            | Act::AddAnnotation
            | Act::AddHLine
            | Act::AddVLine
            | Act::RenameObject
            | Act::DuplicateObject
            | Act::DeleteObject
            | Act::WorksheetAddRow
            | Act::WorksheetAddColumn
            | Act::WorksheetInsertRow
            | Act::WorksheetInsertRowBelow
            | Act::WorksheetDeleteRow
            | Act::WorksheetDeleteColumn
            | Act::WorksheetFillColumn
            | Act::WorksheetPlotSelected
            | Act::AnalysisRun
            | Act::AnalysisAnnotate
            | Act::AnalysisPlot
            | Act::ConsoleRun
            | Act::ConsoleRecord
            | Act::ConsoleSaveMacro
            | Act::ConsoleRunMacro
            | Act::TimelineRestore
            | Act::TimelineCreateVersion
            | Act::ExportScript
            | Act::ExportBundle
            | Act::ExportOrigin
            | Act::ToggleLiveFeed
    )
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
        assert_eq!(
            parse_clipboard_grid("one\ntwo"),
            vec![vec!["one"], vec!["two"]]
        );
    }
}

pub(crate) fn plot_bridge_index_in(plots: &[gm_bridge::Plot], idx: usize) -> (usize, usize) {
    let Some(plot) = plots.get(idx) else {
        return (0, idx);
    };
    let layer = plot.panel as usize;
    let within = plots
        .iter()
        .take(idx)
        .filter(|p| p.panel as usize == layer)
        .count();
    (layer, within)
}

#[cfg(test)]
mod layer_index_tests {
    use super::plot_bridge_index_in;
    use gm_bridge::Plot;

    #[test]
    fn maps_global_plot_index_to_layer_and_plot_index() {
        let plots = vec![
            Plot {
                panel: 0,
                ..Plot::default()
            },
            Plot {
                panel: 1,
                ..Plot::default()
            },
            Plot {
                panel: 0,
                ..Plot::default()
            },
            Plot {
                panel: 1,
                ..Plot::default()
            },
        ];
        assert_eq!(plot_bridge_index_in(&plots, 0), (0, 0));
        assert_eq!(plot_bridge_index_in(&plots, 1), (1, 0));
        assert_eq!(plot_bridge_index_in(&plots, 2), (0, 1));
        assert_eq!(plot_bridge_index_in(&plots, 3), (1, 1));
    }
}

#[cfg(test)]
mod reliability_ui_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn reconnect_and_recovery_actions_are_parseable() {
        assert!(matches!(
            parse_act_name("reconnect_bridge", &json!({})),
            Some(Act::ReconnectBridge)
        ));
        assert!(matches!(
            parse_act_name("recover_autosave", &json!({})),
            Some(Act::RecoverAutosave)
        ));
    }

    #[test]
    fn mutating_actions_require_the_sidecar() {
        assert!(act_requires_sidecar(&Act::Undo));
        assert!(act_requires_sidecar(&Act::SaveProject));
        assert!(act_requires_sidecar(&Act::GraphType(0)));
        assert!(act_requires_sidecar(&Act::AnalysisRun));
        assert!(!act_requires_sidecar(&Act::Workspace(Workspace::Figure)));
        assert!(!act_requires_sidecar(&Act::ZoomFit));
        assert!(!act_requires_sidecar(&Act::ReconnectBridge));
    }
}
