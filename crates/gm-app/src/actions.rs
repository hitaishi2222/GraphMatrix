//! State mutations, bridge calls, inline editing and modal actions.

use gpui::Context;
use gm_bridge::{AppSnapshot, Column, Figure, Plot, Row, Worksheet};
use serde_json::{Value, json};

use crate::{
    Act, AppHistoryState, ConfirmAction, ConfirmModal, ContextMenu, ContextMenuItem, EditTarget,
    FormAction, FormField, GraphMatrixApp, InlineEdit, Modal, ModalForm, Workspace,
};

/// Flat list of commands shown in the command palette.
pub struct PaletteItem {
    pub label: &'static str,
    pub hint: &'static str,
    pub act: Act,
}

pub fn palette_items() -> Vec<PaletteItem> {
    vec![
        PaletteItem { label: "Go to Figure", hint: "Workspace", act: Act::Workspace(Workspace::Figure) },
        PaletteItem { label: "Go to Worksheet", hint: "Workspace", act: Act::Workspace(Workspace::Worksheet) },
        PaletteItem { label: "Go to Explorer", hint: "Workspace", act: Act::Workspace(Workspace::Explorer) },
        PaletteItem { label: "Go to Analysis", hint: "Workspace", act: Act::Workspace(Workspace::Analysis) },
        PaletteItem { label: "Go to Console", hint: "Workspace", act: Act::Workspace(Workspace::Console) },
        PaletteItem { label: "Go to Timeline", hint: "Workspace", act: Act::Workspace(Workspace::Timeline) },
        PaletteItem { label: "Save project", hint: "⌘S", act: Act::SaveProject },
        PaletteItem { label: "Save project as…", hint: "⌘⇧S", act: Act::SaveProjectAs },
        PaletteItem { label: "Open project…", hint: "⌘O", act: Act::OpenProject },
        PaletteItem { label: "New project…", hint: "⌘N", act: Act::NewProject },
        PaletteItem { label: "Export figure…", hint: "⌘E", act: Act::OpenExport },
        PaletteItem { label: "Export all graphs", hint: "Export", act: Act::ShowExportAll },
        PaletteItem { label: "Import data…", hint: "Data", act: Act::ImportData },
        PaletteItem { label: "Add sample data", hint: "Data", act: Act::AddSampleData },
        PaletteItem { label: "Add graph", hint: "Graph", act: Act::NewGraph },
        PaletteItem { label: "New workbook", hint: "Data", act: Act::AddWorkbook },
        PaletteItem { label: "New worksheet", hint: "Data", act: Act::AddSheet },
        PaletteItem { label: "Show welcome screen", hint: "View", act: Act::ShowWelcome },
        PaletteItem { label: "Export worksheet CSV", hint: "Data", act: Act::ExportCsv },
        PaletteItem { label: "Add plot…", hint: "Graph", act: Act::AddPlot },
        PaletteItem { label: "Add layer", hint: "Graph", act: Act::AddLayer },
        PaletteItem { label: "Add annotation", hint: "Graph", act: Act::AddAnnotation },
        PaletteItem { label: "Add horizontal reference line", hint: "Graph", act: Act::AddHLine },
        PaletteItem { label: "Add vertical reference line", hint: "Graph", act: Act::AddVLine },
        PaletteItem { label: "Undo", hint: "⌘Z", act: Act::Undo },
        PaletteItem { label: "Redo", hint: "⌘⇧Z", act: Act::Redo },
        PaletteItem { label: "Toggle properties panel", hint: "View", act: Act::ToggleInspector },
        PaletteItem { label: "Toggle data readout", hint: "View", act: Act::ToggleReadout },
        PaletteItem { label: "Toggle plot grid", hint: "View", act: Act::TogglePlotGrid },
        PaletteItem { label: "Toggle background grid", hint: "View", act: Act::ToggleBackgroundGrid },
        PaletteItem { label: "Toggle light/dark chrome", hint: "View", act: Act::ToggleTheme },
        PaletteItem { label: "Fit figure to window", hint: "⌘0", act: Act::ZoomFit },
        PaletteItem { label: "Run analysis", hint: "Analysis", act: Act::AnalysisRun },
        PaletteItem { label: "Clear console", hint: "Console", act: Act::ClearConsole },
        PaletteItem { label: "Record macro", hint: "Console", act: Act::RecordMacro },
        PaletteItem { label: "Create version…", hint: "Timeline", act: Act::TimelineCreateVersion },
        PaletteItem { label: "Compare branches", hint: "Timeline", act: Act::TimelineCompare },
        PaletteItem { label: "Preferences…", hint: "⌘,", act: Act::ShowPreferences },
        PaletteItem { label: "Keyboard shortcuts", hint: "Help", act: Act::ShowShortcuts },
        PaletteItem { label: "About GraphMatrix", hint: "Help", act: Act::ShowAbout },
    ]
}

pub(crate) fn column_letter_pub(idx: usize) -> String {
    let idx = idx.min(25);
    ((b'A' + idx as u8) as char).to_string()
}

fn column_letter(idx: usize) -> String {
    const LETTERS: &[char] = &[
        'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q',
        'R', 'S', 'T', 'U', 'V', 'W', 'X', 'Y', 'Z',
    ];
    if idx < 26 {
        LETTERS[idx].to_string()
    } else {
        format!("A{}", idx - 25)
    }
}


fn expand_home(path: &str) -> String {
    if let Some(rest) = path.strip_prefix("~/") {
        if let Ok(home) = std::env::var("HOME") {
            return format!("{home}/{rest}");
        }
    }
    path.to_string()
}

pub(crate) fn recent_store_path() -> Option<std::path::PathBuf> {
    let home = std::env::var("HOME").ok()?;
    Some(
        std::path::PathBuf::from(home)
            .join(".config")
            .join("graphmatrix")
            .join("recent.json"),
    )
}

pub(crate) fn preferences_store_path() -> Option<std::path::PathBuf> {
    let home = std::env::var("HOME").ok()?;
    Some(
        std::path::PathBuf::from(home)
            .join(".config")
            .join("graphmatrix")
            .join("preferences.json"),
    )
}

pub(crate) fn load_preferences() -> crate::Preferences {
    let mut prefs: crate::Preferences = preferences_store_path()
        .and_then(|path| std::fs::read_to_string(path).ok())
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default();
    prefs.color_slots.resize(10, String::new());
    prefs.color_slots.truncate(10);
    prefs
}

/// Normalise a hex colour to uppercase `RRGGBB` (accepts `#rgb`/`#rrggbb`).
pub(crate) fn normalize_hex_color(text: &str) -> Option<String> {
    let raw = text.trim().trim_start_matches('#');
    if !raw.chars().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    match raw.len() {
        3 => Some(raw.chars().flat_map(|c| [c, c]).collect::<String>().to_uppercase()),
        6 => Some(raw.to_uppercase()),
        _ => None,
    }
}

pub(crate) fn save_preferences(prefs: &crate::Preferences) {
    let Some(path) = preferences_store_path() else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Ok(text) = serde_json::to_string_pretty(prefs) {
        let _ = std::fs::write(path, text);
    }
}

pub(crate) fn load_recent_projects() -> Vec<String> {
    let Some(path) = recent_store_path() else {
        return Vec::new();
    };
    let Ok(text) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    let mut paths: Vec<String> = serde_json::from_str(&text).unwrap_or_default();
    paths.retain(|p| std::path::Path::new(&expand_home(p)).exists());
    paths.truncate(5);
    paths
}

impl GraphMatrixApp {

    // ------------------------------------------------------------------
    // Bridge + history helpers
    // ------------------------------------------------------------------
    pub(crate) fn rpc(&mut self, method: &str, params: Value) -> Result<Value, String> {
        match self.bridge.as_mut() {
            Some(bridge) => bridge.request(method, params),
            None => Err("Python bridge unavailable".into()),
        }
    }

    pub(crate) fn bridge_best_effort(&mut self, method: &str, params: Value) {
        if self.bridge.is_some() {
            let _ = self.rpc(method, params);
        }
    }

    pub(crate) fn push_undo(&mut self) {
        self.undo_stack.push(AppHistoryState {
            snapshot: self.snapshot.clone(),
            figures: self.figures.clone(),
        });
        if self.undo_stack.len() > 80 {
            self.undo_stack.remove(0);
        }
        self.redo_stack.clear();
    }

    pub(crate) fn restore_history(&mut self, state: AppHistoryState) {
        self.snapshot = state.snapshot;
        self.figures = state.figures;
        if self.figures.is_empty() {
            self.figures.push(self.snapshot.figure.clone());
        }
        self.active_tab = self.active_tab.min(self.figures.len().saturating_sub(1));
        self.editing = None;
        self.annotation_editing = None;
    }

    pub(crate) fn sync_figures(&mut self) {
        if self.figures.is_empty() {
            self.snapshot.figure = self.empty_figure.clone();
            self.snapshot.project.graphs.clear();
            self.snapshot.project.active_graph = 0;
            self.active_tab = 0;
            return;
        }
        self.snapshot.figure = self.figures[0].clone();
        self.snapshot.project.graphs = self
            .figures
            .iter()
            .map(|fig| gm_bridge::GraphRef {
                name: fig.name.clone(),
                plots: fig.plots.len() as u32,
            })
            .collect();
        self.snapshot.project.active_graph = self.active_tab;
    }

    pub(crate) fn rebuild_figures_from_snapshot(&mut self) {
        let base = self.snapshot.figure.clone();
        let mut figures = Vec::new();
        if self.snapshot.project.graphs.is_empty() {
            self.empty_figure = base;
        } else {
            for (idx, graph) in self.snapshot.project.graphs.iter().enumerate() {
                if idx == 0 {
                    let mut fig = base.clone();
                    fig.name = graph.name.clone();
                    figures.push(fig);
                } else if idx == 1 && graph.name.to_lowercase().contains("calibration") {
                    let mut fig = crate::figure_ws::calibration_figure(&base);
                    fig.name = graph.name.clone();
                    figures.push(fig);
                } else {
                    let mut fig = base.clone();
                    fig.id = format!("graph-{}", idx + 1);
                    fig.name = graph.name.clone();
                    fig.title = graph.name.clone();
                    fig.plots.clear();
                    fig.legend.clear();
                    fig.reflines.clear();
                    figures.push(fig);
                }
            }
        }
        self.figures = figures;
        if self.figures.is_empty() {
            self.active_tab = 0;
        } else {
            self.active_tab = self.active_tab.min(self.figures.len() - 1);
        }
        self.sync_figures();
    }

    pub(crate) fn notify_error(&mut self, msg: impl Into<String>, cx: &mut Context<Self>) {
        let msg = msg.into();
        self.status_message = Some(msg.clone());
        self.toast = Some((msg, true));
        cx.notify();
    }

    pub(crate) fn remember_recent(&mut self, path: &str) {
        let path = path.trim();
        if path.is_empty() {
            return;
        }
        let path = expand_home(path);
        self.recent_projects.retain(|p| p != &path);
        self.recent_projects.insert(0, path);
        self.recent_projects.truncate(5);
        if let Some(store) = recent_store_path() {
            if let Some(parent) = store.parent() {
                let _ = std::fs::create_dir_all(parent);
            }
            if let Ok(text) = serde_json::to_string_pretty(&self.recent_projects) {
                let _ = std::fs::write(store, text);
            }
        }
        self.snapshot.project.recent = self
            .recent_projects
            .iter()
            .map(|p| gm_bridge::Recent {
                name: std::path::Path::new(p)
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or(p)
                    .to_string(),
                path: p.clone(),
                when: "Recent".into(),
                open: false,
                icon: "chart-spline".into(),
            })
            .collect();
        let recents = self.snapshot.project.recent.clone();
        self.snapshot.explorer.recent = recents;
    }

    pub(crate) fn mark_dirty(&mut self) {
        self.snapshot.project.dirty = true;
        self.snapshot.project.modified = "Now".into();
        self.sync_figures();
    }

    pub(crate) fn snapshot_from_value(value: Value) -> Result<AppSnapshot, String> {
        serde_json::from_value(value).map_err(|e| format!("decode snapshot: {e}"))
    }

    // ------------------------------------------------------------------
    // Project / file actions
    // ------------------------------------------------------------------
    pub(crate) fn open_project_path(&mut self, path: &str, cx: &mut Context<Self>) -> bool {
        if self.prefs.discard_warnings && self.snapshot.project.dirty && !path.trim().is_empty() {
            self.modal = Some(Modal::Confirm(ConfirmModal {
                title: "Discard unsaved changes?".into(),
                message: format!(
                    "Open {path}? The current project has unsaved changes (undo still covers them in this session)."
                ),
                action: ConfirmAction::OpenPath(path.to_string()),
            }));
            return false;
        }
        self.open_project_path_now(path, cx)
    }

    pub(crate) fn open_project_path_now(&mut self, path: &str, cx: &mut Context<Self>) -> bool {
        let path = path.trim();
        if path.is_empty() {
            self.notify_error("Project path is empty", cx);
            return false;
        }
        match self.rpc("project.open", json!({ "path": path })) {
            Ok(result) => {
                if let Some(value) = result.get("snapshot").cloned() {
                    match Self::snapshot_from_value(value) {
                        Ok(snapshot) => {
                            self.push_undo();
                            self.snapshot = snapshot;
                            self.rebuild_figures_from_snapshot();
                            self.active_tab = 0;
                            self.show_welcome = false;
                            self.workspace = if self.figures.is_empty() {
                                Workspace::Worksheet
                            } else {
                                Workspace::Figure
                            };
                            self.analysis_tool = "peaks".into();
                            self.last_analysis = None;
                            self.analysis_history.clear();
                            self.sheet_cache.clear();
                            self.remember_recent(&path);
                            self.status_message = Some(format!("Opened {}", path));
                            cx.notify();
                            return true;
                        }
                        Err(err) => self.notify_error(err, cx),
                    }
                } else {
                    self.notify_error("Bridge returned no snapshot", cx);
                }
            }
            Err(err) => self.notify_error(err, cx),
        }
        false
    }

    pub(crate) fn new_project(&mut self, cx: &mut Context<Self>) {
        if self.prefs.discard_warnings && self.snapshot.project.dirty {
            self.modal = Some(Modal::Confirm(ConfirmModal {
                title: "Discard unsaved changes?".into(),
                message: "Create a new project? The current project has unsaved changes.".into(),
                action: ConfirmAction::NewProject,
            }));
            return;
        }
        self.new_project_now(cx);
    }

    pub(crate) fn new_project_now(&mut self, cx: &mut Context<Self>) {
        let snapshot = match self.rpc("project.new", json!({})) {
            Ok(result) => result
                .get("snapshot")
                .cloned()
                .and_then(|value| Self::snapshot_from_value(value).ok()),
            Err(_) => None,
        }
        .unwrap_or_else(gm_bridge::empty_snapshot);
        self.push_undo();
        self.snapshot = snapshot;
        self.active_tab = 0;
        self.empty_figure = self.snapshot.figure.clone();
        self.rebuild_figures_from_snapshot();
        self.sheet_cache.clear();
        self.analysis_history.clear();
        self.last_analysis = None;
        self.editing = None;
        self.selected_plot = None;
        self.annotation_editing = None;
        self.explorer_filter.clear();
        self.timeline_filter.clear();
        self.console_filter.clear();
        self.explorer_selected_kind = "sheet".into();
        self.explorer_selected_name = "Sheet1".into();
        self.show_welcome = true;
        self.workspace = Workspace::Worksheet;
        self.context_menu = None;
        self.status_message = Some("New project created".into());
        cx.notify();
    }

    pub(crate) fn default_blank_worksheet(&self, book: &str, sheet: &str) -> Worksheet {
        let mut ws = gm_bridge::empty_snapshot().worksheet;
        ws.book = book.to_string();
        ws.sheet = sheet.to_string();
        ws.sheet_names = vec![sheet.to_string()];
        ws
    }

    pub(crate) fn save_project_to(&mut self, path: Option<&str>, cx: &mut Context<Self>) {
        let target = path
            .map(str::to_string)
            .or_else(|| {
                if self.snapshot.project.path.trim().is_empty() {
                    None
                } else {
                    Some(self.snapshot.project.path.clone())
                }
            });
        let Some(target) = target else {
            self.save_project_as(cx);
            return;
        };
        match self.rpc("project.save", json!({ "path": target })) {
            Ok(result) => {
                let saved = result
                    .get("path")
                    .and_then(Value::as_str)
                    .unwrap_or(&target)
                    .to_string();
                self.snapshot.project.path = saved.clone();
                self.snapshot.project.file_name = saved
                    .rsplit('/')
                    .next()
                    .unwrap_or(&saved)
                    .to_string();
                self.snapshot.project.dirty = false;
                self.remember_recent(&saved);
                self.status_message = Some(format!("Saved {saved}"));
                cx.notify();
            }
            Err(err) => self.notify_error(format!("Save failed: {err}"), cx),
        }
    }

    pub(crate) fn save_project_as(&mut self, _cx: &mut Context<Self>) {
        let default_path = if self.snapshot.project.path.trim().is_empty() {
            format!("{}.rsproj", self.snapshot.project.name.replace(' ', "_"))
        } else {
            self.snapshot.project.path.clone()
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: "Save project as".into(),
            intro: "Enter the path for the project archive.".into(),
            fields: vec![FormField {
                label: "Project path".into(),
                value: default_path,
                mono: true,
            }],
            active: 0,
            action: FormAction::SaveAs,
            result: None,
        }));
    }

    pub(crate) fn export_figure(&mut self, cx: &mut Context<Self>) {
        self.export_open = false;
        if !self.has_graph() {
            self.notify_error("Create or open a graph first", cx);
            return;
        }
        let fmt_id = self
            .snapshot
            .export
            .formats
            .get(self.export_format)
            .map(|f| f.id.clone())
            .unwrap_or_else(|| "png".into());
        let save_to = expand_home(self.snapshot.export.save_to.trim());
        let mut path = std::path::PathBuf::from(if save_to.is_empty() {
            format!("figure.{fmt_id}")
        } else {
            save_to
        });
        path.set_extension(&fmt_id);
        let width_mm: f64 = self.snapshot.export.width_mm.parse().unwrap_or(180.0);
        let height_mm: f64 = self.snapshot.export.height_mm.parse().unwrap_or(120.0);
        let dpi: f64 = self.snapshot.export.resolution.parse().unwrap_or(300.0);
        if width_mm <= 0.0 || height_mm <= 0.0 || dpi <= 0.0 {
            self.notify_error("Export size and resolution must be positive", cx);
            return;
        }
        let fig = self.export_ready_figure();
        let options = crate::export::FigureExportOptions {
            width_mm,
            height_mm,
            dpi,
            transparent: self.snapshot.export.transparent,
            format: fmt_id.clone(),
        };
        match crate::export::export_figure_file(&fig, &path, &options) {
            Ok(bytes) => {
                self.status_message = Some(format!(
                    "Exported figure · {fmt_id} · {} ({bytes} bytes)",
                    path.display()
                ));
            }
            Err(err) => {
                self.notify_error(format!("Export failed: {err}"), cx);
            }
        }
        cx.notify();
    }

    pub(crate) fn export_all_graphs(&mut self, cx: &mut Context<Self>) {
        let dir = if !self.prefs.export_dir.trim().is_empty() {
            expand_home(&self.prefs.export_dir)
        } else {
            expand_home(&self.snapshot.export.save_to)
                .rsplit_once('/')
                .map(|(d, _)| d.to_string())
                .unwrap_or_else(|| "export".into())
        };
        let fmt = self
            .snapshot
            .export
            .formats
            .get(self.export_format)
            .map(|f| f.id.clone())
            .unwrap_or_else(|| "png".into());
        let width_mm: f64 = self.snapshot.export.width_mm.parse().unwrap_or(180.0);
        let height_mm: f64 = self.snapshot.export.height_mm.parse().unwrap_or(120.0);
        let dpi: f64 = self.snapshot.export.resolution.parse().unwrap_or(300.0);
        let options = crate::export::FigureExportOptions {
            width_mm,
            height_mm,
            dpi,
            transparent: self.snapshot.export.transparent,
            format: fmt.clone(),
        };
        let dir_path = std::path::PathBuf::from(&dir);
        let mut exported = Vec::new();
        let mut failures = Vec::new();
        for (index, fig) in self.figures.iter().enumerate() {
            let mut out_fig = fig.clone();
            out_fig.width_mm = width_mm;
            out_fig.height_mm = height_mm;
            out_fig.dpi = dpi.round().max(1.0) as u32;
            out_fig.show_grid = self.snapshot.export.include_grid;
            if self.snapshot.export.white_print {
                out_fig.paper_label = format!("White · {width_mm:.0} × {height_mm:.0} mm");
            }
            let stem = if out_fig.name.trim().is_empty() {
                format!("graph_{}", index + 1)
            } else {
                out_fig
                    .name
                    .chars()
                    .map(|c| if c.is_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
                    .collect()
            };
            let path = dir_path.join(format!("{stem}.{fmt}"));
            match crate::export::export_figure_file(&out_fig, &path, &options) {
                Ok(_) => exported.push(path.display().to_string()),
                Err(err) => failures.push(format!("{}: {err}", out_fig.name)),
            }
        }
        if exported.is_empty() {
            self.notify_error(
                format!("Export all failed: {}", failures.join("; ")),
                cx,
            );
        } else if failures.is_empty() {
            self.status_message = Some(format!(
                "Exported {} graphs to {dir}",
                exported.len()
            ));
        } else {
            self.status_message = Some(format!(
                "Exported {} graphs; failed {}: {}",
                exported.len(),
                failures.len(),
                failures.join("; ")
            ));
        }
        cx.notify();
    }

    pub(crate) fn export_worksheet_csv(&mut self, cx: &mut Context<Self>) {
        let default_path = format!(
            "{}/{}.csv",
            if self.prefs.export_dir.is_empty() {
                ".".to_string()
            } else {
                self.prefs.export_dir.clone()
            },
            self.snapshot.worksheet.sheet.replace(' ', "_")
        );
        self.modal = Some(Modal::Form(ModalForm {
            title: "Export worksheet CSV".into(),
            intro: "Write the active sheet as comma-separated values.".into(),
            fields: vec![FormField {
                label: "CSV path".into(),
                value: default_path,
                mono: true,
            }],
            active: 0,
            action: FormAction::ExportWorksheetCsv,
            result: None,
        }));
        let _ = cx;
    }

    pub(crate) fn export_script(&mut self, cx: &mut Context<Self>) {
        let default_path = format!(
            "{}/{}_script.py",
            if self.prefs.export_dir.is_empty() {
                ".".into()
            } else {
                self.prefs.export_dir.clone()
            },
            self.snapshot.project.name.replace(' ', "_")
        );
        match self.rpc("export.script", json!({ "path": default_path })) {
            Ok(result) => {
                let path = result.get("path").and_then(Value::as_str).unwrap_or(&default_path);
                self.status_message = Some(format!("Exported Python script → {path}"));
            }
            Err(err) => {
                // Local fallback: produce a readable script from the demo state.
                let script = format!(
                    "# GraphMatrix project script: {}\n# Generated locally\nimport numpy as np\napi.plot('Book1/Sheet1', x='X', y='Signal')\n",
                    self.snapshot.project.name
                );
                match std::fs::write(&default_path, script) {
                    Ok(()) => self.status_message = Some(format!("Exported Python script → {default_path}")),
                    Err(io_err) => self.notify_error(format!("Export script failed: {err} ({io_err})"), cx),
                }
            }
        }
        cx.notify();
    }

    pub(crate) fn export_bundle(&mut self, cx: &mut Context<Self>) {
        let default_path = format!(
            "{}/{}_bundle.zip",
            if self.prefs.export_dir.is_empty() {
                ".".into()
            } else {
                self.prefs.export_dir.clone()
            },
            self.snapshot.project.name.replace(' ', "_")
        );
        match self.rpc("export.bundle", json!({ "path": default_path })) {
            Ok(result) => {
                let path = result.get("path").and_then(Value::as_str).unwrap_or(&default_path);
                self.status_message = Some(format!("Exported analysis bundle → {path}"));
            }
            Err(err) => self.notify_error(format!("Export bundle failed: {err}"), cx),
        }
        cx.notify();
    }

    pub(crate) fn run_import(&mut self, path: &str, cx: &mut Context<Self>) {
        match self.rpc("import.preview", json!({ "path": path })) {
            Ok(preview) => {
                let columns: Vec<String> = preview
                    .get("columns")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(str::to_string))
                            .collect()
                    })
                    .unwrap_or_default();
                let rows = preview.get("rows").and_then(Value::as_u64).unwrap_or(0);
                let row_preview: Vec<Vec<String>> = preview
                    .get("preview")
                    .and_then(Value::as_array)
                    .map(|rows| {
                        rows.iter()
                            .map(|r| {
                                r.as_array()
                                    .map(|cells| {
                                        cells
                                            .iter()
                                            .map(|c| c.as_str().unwrap_or("").to_string())
                                            .collect()
                                    })
                                    .unwrap_or_default()
                            })
                            .collect()
                    })
                    .unwrap_or_default();
                self.push_undo();
                let sheet_name = std::path::Path::new(path)
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("Imported")
                    .to_string();
                let mut imported_via_bridge = false;
                if self.bridge.is_some() {
                    match self.rpc("import.run", json!({ "path": path })) {
                        Ok(_) => match self.rpc("snapshot.full", json!({})) {
                            Ok(value) => match Self::snapshot_from_value(value) {
                                Ok(snapshot) => {
                                    self.apply_live_snapshot(snapshot, Vec::new(), cx);
                                    if let Some(idx) = self
                                        .snapshot
                                        .project
                                        .sheets
                                        .iter()
                                        .position(|s| s.name == self.snapshot.worksheet.sheet)
                                    {
                                        self.snapshot.project.active_sheet = idx;
                                    }
                                    self.explorer_selected_kind = "sheet".into();
                                    self.explorer_selected_name =
                                        self.snapshot.worksheet.sheet.clone();
                                    imported_via_bridge = true;
                                }
                                Err(err) => self.notify_error(err, cx),
                            },
                            Err(err) => self.notify_error(err, cx),
                        },
                        Err(err) => self.notify_error(format!("Import failed: {err}"), cx),
                    }
                }
                if imported_via_bridge {
                    self.mark_dirty();
                    self.show_welcome = false;
                    self.workspace = Workspace::Worksheet;
                    self.status_message = Some(format!(
                        "Imported {} rows × {} columns from {path}",
                        rows,
                        columns.len()
                    ));
                } else if self.bridge.is_none() {
                    self.add_local_sheet(&sheet_name, &columns, &row_preview, rows as u32);
                    self.mark_dirty();
                    self.show_welcome = false;
                    self.workspace = Workspace::Worksheet;
                    self.status_message = Some(format!(
                        "Imported {} rows × {} columns from {path}",
                        rows,
                        columns.len()
                    ));
                }
            }
            Err(err) => self.notify_error(format!("Import failed: {err}"), cx),
        }
        cx.notify();
    }

    fn add_local_sheet(
        &mut self,
        sheet_name: &str,
        headers: &[String],
        preview: &[Vec<String>],
        total_rows: u32,
    ) {
        let cols: Vec<Column> = headers
            .iter()
            .enumerate()
            .map(|(i, name)| Column {
                letter: column_letter(i),
                name: name.clone(),
                role: if i == 0 { "X".into() } else { "Y".into() },
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            })
            .collect();
        let mut rows: Vec<Row> = Vec::new();
        for (i, cells) in preview.iter().enumerate() {
            rows.push(Row {
                index: (i + 1) as u32,
                cells: cells.clone(),
                note: String::new(),
            });
        }
        if rows.is_empty() && total_rows > 0 {
            for i in 0..total_rows.min(24) {
                rows.push(Row {
                    index: i + 1,
                    cells: vec![String::new(); headers.len()],
                    note: String::new(),
                });
            }
        }
        let mut ws = self.snapshot.worksheet.clone();
        ws.book = "Imported".into();
        ws.sheet = sheet_name.to_string();
        if !self.snapshot.project.sheets.iter().any(|s| s.name == sheet_name) {
            self.snapshot.project.sheets.push(gm_bridge::SheetRef {
                name: sheet_name.to_string(),
                rows: total_rows.max(rows.len() as u32),
                cols: cols.len() as u32,
            });
        }
        if !ws.sheet_names.iter().any(|s| s == sheet_name) {
            ws.sheet_names.push(sheet_name.to_string());
        }
        ws.columns = cols.clone();
        ws.rows = rows;
        ws.total_rows = total_rows.max(preview.len() as u32).max(1);
        ws.numeric_count = cols.len() as u32;
        ws.selection.active_row = 1;
        ws.selection.row_start = 1;
        ws.selection.row_end = 1;
        ws.selection.active_col = 1.min(cols.len().saturating_sub(1) as u32);
        ws.selection.col_start = ws.selection.active_col;
        ws.selection.col_end = ws.selection.active_col;
        ws.active_cell = format!("{}{}", column_letter(ws.selection.active_col as usize), 1);
        ws.formula_value = ws
            .rows
            .first()
            .and_then(|r| r.cells.get(ws.selection.active_col as usize))
            .cloned()
            .unwrap_or_default();
        ws.formula_text = ws.formula_value.clone();
        if let Some(col) = cols.first() {
            ws.column_props.name = col.name.clone();
            ws.column_props.units = col.units.clone();
        }
        let name = sheet_name.to_string();
        self.sheet_cache.insert(name.clone(), ws.clone());
        self.snapshot.worksheet = ws;
        if let Some(idx) = self.snapshot.project.sheets.iter().position(|s| s.name == name) {
            self.snapshot.project.active_sheet = idx;
        }
    }

    pub(crate) fn add_sample_data(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let blank_default = self.snapshot.worksheet.columns.len() == 2
            && self.snapshot.worksheet.columns[0].name == "X"
            && self.snapshot.worksheet.columns[1].name == "Y"
            && self
                .snapshot
                .worksheet
                .rows
                .iter()
                .all(|r| r.cells.iter().all(|c| c.trim().is_empty()));
        let (x_name, y_name) = if blank_default {
            ("X".to_string(), "Y".to_string())
        } else {
            let existing = |name: &str| {
                self.snapshot
                    .worksheet
                    .columns
                    .iter()
                    .any(|c| c.name == name)
            };
            let mut xi = 1usize;
            let mut x_name = format!("X{xi}");
            while existing(&x_name) {
                xi += 1;
                x_name = format!("X{xi}");
            }
            let mut yi = 1usize;
            let mut y_name = format!("Y{yi}");
            while existing(&y_name) {
                yi += 1;
                y_name = format!("Y{yi}");
            }
            (x_name, y_name)
        };
        let n = 200usize;
        let x_vals: Vec<f64> = (0..n)
            .map(|i| i as f64 * 2.0 * std::f64::consts::PI / (n - 1) as f64)
            .collect();
        let y_vals: Vec<f64> = x_vals.iter().map(|x| x.sin()).collect();
        let rows: Vec<Row> = (0..n)
            .map(|i| Row {
                index: (i + 1) as u32,
                cells: vec![format!("{:.4}", x_vals[i]), format!("{:.4}", y_vals[i])],
                note: String::new(),
            })
            .collect();
        if blank_default {
            let ws = &mut self.snapshot.worksheet;
            ws.columns = vec![
                Column {
                    letter: "A".into(),
                    name: x_name.clone(),
                    role: "X".into(),
                    units: "rad".into(),
                    kind: "Float64".into(),
                    has_formula: false,
                    width: 122.0,
                },
                Column {
                    letter: "B".into(),
                    name: y_name.clone(),
                    role: "Y".into(),
                    units: String::new(),
                    kind: "Float64".into(),
                    has_formula: false,
                    width: 122.0,
                },
            ];
            ws.rows = rows;
            ws.total_rows = n as u32;
        } else {
            // Add two new columns to the existing sheet.
            let x_idx = self.snapshot.worksheet.columns.len();
            let y_idx = x_idx + 1;
            self.snapshot.worksheet.columns.push(Column {
                letter: column_letter(x_idx),
                name: x_name.clone(),
                role: "X".into(),
                units: "rad".into(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            });
            self.snapshot.worksheet.columns.push(Column {
                letter: column_letter(y_idx),
                name: y_name.clone(),
                role: "Y".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            });
            let old_rows = self.snapshot.worksheet.rows.clone();
            let row_count = n.max(old_rows.len());
            let mut new_rows = Vec::new();
            for i in 0..row_count {
                let mut cells = old_rows
                    .get(i)
                    .map(|r| r.cells.clone())
                    .unwrap_or_default();
                while cells.len() < x_idx {
                    cells.push(String::new());
                }
                if i < n {
                    cells.push(format!("{:.4}", x_vals[i]));
                    cells.push(format!("{:.4}", y_vals[i]));
                } else {
                    cells.push(String::new());
                    cells.push(String::new());
                }
                new_rows.push(Row {
                    index: (i + 1) as u32,
                    cells,
                    note: String::new(),
                });
            }
            self.snapshot.worksheet.rows = new_rows;
            self.snapshot.worksheet.total_rows = row_count as u32;
        }
        {
            let ws = &mut self.snapshot.worksheet;
            ws.selection.active_row = 1;
            ws.selection.row_start = 1;
            ws.selection.row_end = 1;
            ws.selection.active_col = 0;
            ws.selection.col_start = 0;
            ws.selection.col_end = 0;
            ws.selection.column_selection = false;
            ws.selection.selected_columns.clear();
            ws.active_cell = "A1".into();
            ws.formula_text = ws.rows.first().and_then(|r| r.cells.first()).cloned().unwrap_or_default();
            ws.formula_value = ws.formula_text.clone();
            ws.column_props.name = x_name.clone();
            ws.column_props.units = "rad".into();
            ws.column_props.comment = String::new();
            ws.column_props.fill_start = "0".into();
            ws.column_props.fill_stop = format!("{:.4}", 2.0 * std::f64::consts::PI);
            ws.column_props.fill_step = format!("{:.4}", 2.0 * std::f64::consts::PI / 199.0);
            ws.meta_title = format!("Column A · {x_name}");
            ws.meta_detail = format!("Float64 · rad · 4 decimals · {n} values");
            ws.metrics = vec![
                gm_bridge::Metric { label: "MIN".into(), value: "0.0000".into(), caption: String::new() },
                gm_bridge::Metric { label: "MAX".into(), value: format!("{:.4}", std::f64::consts::PI * 2.0), caption: String::new() },
                gm_bridge::Metric { label: "MEAN".into(), value: format!("{:.4}", std::f64::consts::PI), caption: String::new() },
                gm_bridge::Metric { label: "STD DEV".into(), value: "1.8138".into(), caption: String::new() },
            ];
        }
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        let book_name = self.snapshot.worksheet.book.clone();
        if let Some(sheet) = self.snapshot.project.sheets.iter_mut().find(|s| s.name == sheet_name) {
            sheet.rows = n as u32;
            sheet.cols = self.snapshot.worksheet.columns.len() as u32;
        }
        self.worksheet_recompute_counts();
        self.refresh_sheet_cache();
        self.mark_dirty();
        self.show_welcome = false;
        self.workspace = Workspace::Worksheet;
        // Mirror the sample values into the bridge state so save/plot use them.
        let values: Vec<Vec<serde_json::Value>> = (0..n)
            .map(|i| {
                vec![
                    serde_json::json!(format!("{:.4}", x_vals[i])),
                    serde_json::json!(format!("{:.4}", y_vals[i])),
                ]
            })
            .collect();
        let col_offset = if blank_default { 0 } else { self.snapshot.worksheet.columns.len() - 2 };
        let _ = self.rpc(
            "worksheet.set_cells",
            json!({
                "start": format!("{}{}", column_letter(col_offset), 1),
                "values": values,
                "sheet": format!("{book_name}/{sheet_name}"),
            }),
        );
        self.status_message = Some(format!(
            "Added sample data · {n} rows · sin(x) → {sheet_name}"
        ));
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Worksheet helpers
    // ------------------------------------------------------------------
    pub(crate) fn synthesize_sheet(&self, name: &str) -> Worksheet {
        let mut ws = self.snapshot.worksheet.clone();
        let (rows, cols, _) = self
            .snapshot
            .project
            .sheets
            .iter()
            .find(|s| s.name == name)
            .map(|s| (s.rows, s.cols, ()))
            .unwrap_or((48, 3, ()));
        ws.book = self.snapshot.worksheet.book.clone();
        ws.sheet = name.to_string();
        ws.total_rows = rows.max(1);
        let cols = cols.max(1) as usize;
        let mut columns = Vec::new();
        for i in 0..cols {
            columns.push(Column {
                letter: column_letter(i),
                name: if i == 0 {
                    "X".into()
                } else if name == "Peaks" {
                    ["X", "Height", "FWHM", "Area"][i.min(3)].to_string()
                } else {
                    format!("Column {}", i + 1)
                },
                role: if i == 0 { "X".into() } else { "Y".into() },
                units: if i == 0 { "s".into() } else { "a.u.".into() },
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            });
        }
        let shown = rows.min(40) as usize;
        let mut new_rows = Vec::new();
        for r in 0..shown {
            let x = r as f64 * 0.2;
            let mut cells = Vec::new();
            for c in 0..cols {
                let v = if c == 0 {
                    x
                } else {
                    (x * (1.0 + c as f64 * 0.5)).sin() * 0.9 / c as f64
                };
                cells.push(format!("{v:.4}"));
            }
            new_rows.push(Row {
                index: (r + 1) as u32,
                cells,
                note: String::new(),
            });
        }
        ws.columns = columns;
        ws.rows = new_rows;
        ws.selection.active_row = 1;
        ws.selection.row_start = 1;
        ws.selection.row_end = 1;
        ws.selection.active_col = 0;
        ws.selection.col_start = 0;
        ws.selection.col_end = 0;
        ws.active_cell = "A1".into();
        ws.formula_value = ws
            .rows
            .first()
            .and_then(|r| r.cells.first())
            .cloned()
            .unwrap_or_default();
        ws.formula_text = ws.formula_value.clone();
        ws.numeric_count = ws.columns.len() as u32;
        ws.formula_count = 0;
        ws.column_props.name = ws.columns.first().map(|c| c.name.clone()).unwrap_or_default();
        ws.column_props.units = ws.columns.first().map(|c| c.units.clone()).unwrap_or_default();
        ws.column_props.kind = "numeric".into();
        ws.meta_title = format!("Column A · {}", ws.column_props.name);
        ws.meta_detail = format!(
            "Float64 · {} · {} values",
            ws.column_props.units,
            ws.total_rows
        );
        ws
    }

    pub(crate) fn switch_sheet(&mut self, index: usize, cx: &mut Context<Self>) {
        let Some(sheet) = self.snapshot.project.sheets.get(index).cloned() else {
            return;
        };
        self.push_undo();
        let old_name = self.snapshot.worksheet.sheet.clone();
        self.sheet_cache
            .insert(old_name, self.snapshot.worksheet.clone());
        if let Some(cached) = self.sheet_cache.get(&sheet.name).cloned() {
            self.snapshot.worksheet = cached;
        } else {
            self.snapshot.worksheet = self.synthesize_sheet(&sheet.name);
            let ws = self.snapshot.worksheet.clone();
            self.sheet_cache.insert(sheet.name.clone(), ws);
        }
        self.snapshot.worksheet.sheet_names = self
            .snapshot
            .project
            .sheets
            .iter()
            .map(|s| s.name.clone())
            .collect();
        self.snapshot.project.active_sheet = index;
        self.show_welcome = false;
        self.workspace = Workspace::Worksheet;
        self.ws_scroll_x = 0.0;
        self.ws_scroll_y = 0.0;
        self.explorer_selected_kind = "sheet".into();
        self.explorer_selected_name = sheet.name.clone();
        self.bridge_best_effort(
            "session.set_active_sheet",
            json!({ "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet.name) }),
        );
        self.status_message = Some(format!("Opened sheet {}", sheet.name));
        cx.notify();
    }

    pub(crate) fn select_cell(&mut self, row: u32, col: u32, cx: &mut Context<Self>) {
        let row = row.max(1);
        let col = col.min(self.snapshot.worksheet.columns.len().saturating_sub(1) as u32);
        let ws = &mut self.snapshot.worksheet;
        ws.selection.active_row = row;
        ws.selection.row_start = row;
        ws.selection.row_end = row;
        ws.selection.active_col = col;
        ws.selection.col_start = col;
        ws.selection.col_end = col;
        ws.selection.column_selection = false;
        ws.selection.selected_columns.clear();
        self.column_anchor = None;
        self.row_anchor = None;
        if let Some(r) = ws.rows.iter().find(|r| r.index == row) {
            if let Some(v) = r.cells.get(col as usize) {
                ws.formula_value = v.clone();
                ws.formula_text = v.clone();
            } else {
                ws.formula_value.clear();
                ws.formula_text.clear();
            }
        } else {
            ws.formula_value.clear();
            ws.formula_text.clear();
        }
        ws.active_cell = format!("{}{}", column_letter(col as usize), row);
        let col_info = ws.columns.get(col as usize).cloned();
        if let Some(col_info) = col_info {
            ws.column_props.name = col_info.name.clone();
            ws.column_props.units = col_info.units.clone();
            ws.meta_title = format!("Column {} · {}", col_info.letter, col_info.name);
        }
        self.explorer_selected_kind = "sheet".into();
        self.explorer_selected_name = self.snapshot.worksheet.sheet.clone();
        cx.notify();
    }

    pub(crate) fn selected_column_index(&self) -> usize {
        self.snapshot.worksheet.selection.active_col as usize
    }

    pub(crate) fn worksheet_recompute_counts(&mut self) {
        let ws = &mut self.snapshot.worksheet;
        ws.numeric_count = ws
            .columns
            .iter()
            .filter(|c| c.kind != "Text")
            .count() as u32;
        ws.formula_count = ws.columns.iter().filter(|c| c.has_formula).count() as u32;
        if let Some(col) = ws.columns.get(ws.selection.active_col as usize) {
            ws.column_props.name = col.name.clone();
            ws.column_props.units = col.units.clone();
            ws.meta_title = format!("Column {} · {}", col.letter, col.name);
            ws.meta_detail = format!(
                "{} · {} · {} decimals · {} values",
                col.kind,
                if col.units.is_empty() { "unitless" } else { &col.units },
                ws.column_props.decimals,
                ws.total_rows
            );
        }
    }

    pub(crate) fn worksheet_apply_formula(&mut self, expression: &str, cx: &mut Context<Self>) {
        let expr = expression.trim().to_string();
        if expr.is_empty() {
            self.status_message = Some("Formula error: formula is empty".into());
            cx.notify();
            return;
        }
        let col_idx = self.selected_column_index();
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        let col_name = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.name.clone())
            .unwrap_or_else(|| "B".into());
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "B".into());
        // Ask the bridge first (it evaluates with numpy); fall back to the
        // built-in evaluator for demo mode and bridge failures.
        let mut values: Option<Vec<f64>> = None;
        let mut bridge_error: Option<String> = None;
        match self.rpc(
            "worksheet.formula",
            json!({ "formula": expr, "column": col_letter, "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet_name) }),
        ) {
            Ok(result) => {
                if let Some(arr) = result.get("values").and_then(Value::as_array) {
                    let parsed: Vec<f64> = arr.iter().filter_map(|v| v.as_f64()).collect();
                    if !parsed.is_empty() {
                        values = Some(parsed);
                    }
                }
            }
            Err(err) => bridge_error = Some(err),
        }
        let values = match values {
            Some(values) => values,
            None => match self.eval_formula_local(&expr) {
                Ok(values) => values,
                Err(local_err) => {
                    let msg = if bridge_error.is_some() && !local_err.contains("unknown name") {
                        bridge_error.unwrap_or(local_err)
                    } else {
                        local_err
                    };
                    self.status_message = Some(format!("Formula error: {msg}"));
                    cx.notify();
                    return;
                }
            },
        };
        self.push_undo();
        let decimals = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse::<usize>()
            .unwrap_or(4);
        for (i, value) in values.iter().enumerate() {
            if let Some(row) = self.snapshot.worksheet.rows.get_mut(i) {
                while row.cells.len() <= col_idx {
                    row.cells.push(String::new());
                }
                row.cells[col_idx] = format!("{value:.decimals$}");
            }
        }
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = true;
            col.name = col.name.clone();
        }
        self.snapshot.worksheet.formula_text = expr.clone();
        self.snapshot.worksheet.column_props.formula_display = format!(
            "= {}",
            expr.trim_start_matches('=')
        );
        self.snapshot.worksheet.column_props.name = col_name;
        let ws = self.snapshot.worksheet.clone();
        self.sheet_cache.insert(sheet_name, ws);
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.status_message = Some(format!(
            "Formula applied to column {} ({} values)",
            col_letter,
            values.len()
        ));
        cx.notify();
    }

    pub(crate) fn eval_formula_local(&self, expr: &str) -> Result<Vec<f64>, String> {
        // Per-row evaluator for column formulas: resolve column names/letters
        // to the current row's value, then parse the arithmetic expression.
        let body = expr.trim_start_matches('=').trim();
        if body.is_empty() {
            return Err("formula is empty".into());
        }
        let rows = &self.snapshot.worksheet.rows;
        if rows.is_empty() {
            return Err("worksheet has no rows".into());
        }
        let mut out = Vec::with_capacity(rows.len());
        for row in rows {
            let mut col_values: std::collections::HashMap<String, f64> =
                std::collections::HashMap::new();
            for (c_idx, col) in self.snapshot.worksheet.columns.iter().enumerate() {
                let val = row
                    .cells
                    .get(c_idx)
                    .cloned()
                    .unwrap_or_default()
                    .trim()
                    .parse::<f64>()
                    .unwrap_or(0.0);
                col_values.insert(col.name.to_uppercase(), val);
                col_values.insert(col.letter.to_uppercase(), val);
                col_values.insert(format!("C{}", c_idx + 1), val);
            }
            let replaced = substitute_formula_refs(body, &col_values)?;
            let value = eval_expr(&replaced)
                .ok_or_else(|| "invalid formula syntax".to_string())?;
            out.push(value);
        }
        Ok(out)
    }

    pub(crate) fn worksheet_apply_column_field(
        &mut self,
        field: &str,
        value: &str,
        cx: &mut Context<Self>,
    ) {
        let col_idx = self.selected_column_index();
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "A".into());
        self.bridge_best_effort(
            "worksheet.column_field",
            json!({
                "field": if field == "decimals" { "decimal" } else { field },
                "value": value,
                "column": col_letter,
                "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet_name),
            }),
        );
        match field {
            "name" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.name = value.to_string();
                }
                self.snapshot.worksheet.column_props.name = value.to_string();
            }
            "units" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.units = value.to_string();
                }
                self.snapshot.worksheet.column_props.units = value.to_string();
            }
            "comment" => self.snapshot.worksheet.column_props.comment = value.to_string(),
            "decimals" => self.snapshot.worksheet.column_props.decimals = value.to_string(),
            "col_type" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.role = match value {
                        "x" | "X" => "X".into(),
                        "y" | "Y" => "Y".into(),
                        _ => value.to_string(),
                    };
                }
                self.snapshot.worksheet.column_props.kind = value.to_string();
            }
            _ => {}
        }
        if field == "name" || field == "units" {
            if let Some(explorer_col) = self
                .snapshot
                .explorer
                .object
                .columns
                .get_mut(col_idx)
            {
                if field == "name" {
                    explorer_col.name = value.to_string();
                } else {
                    explorer_col.units = value.to_string();
                }
            }
        }
        self.worksheet_recompute_counts();
        self.mark_dirty();
        cx.notify();
    }

    pub(crate) fn worksheet_row_op(&mut self, op: &str, index: Option<u32>, cx: &mut Context<Self>) {
        self.push_undo();
        let active_row = self.snapshot.worksheet.selection.active_row.max(1);
        let row_idx = index.unwrap_or(active_row);
        let col_idx = self.selected_column_index();
        self.bridge_best_effort(
            "worksheet.row_col_op",
            json!({ "op": op, "index": row_idx.saturating_sub(1), "count": 1 }),
        );
        match op {
            "insert_row" => {
                let zero = (row_idx.saturating_sub(1)) as usize;
                let pos = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter()
                    .position(|r| r.index >= row_idx)
                    .unwrap_or(self.snapshot.worksheet.rows.len());
                let cols = self.snapshot.worksheet.columns.len();
                self.snapshot.worksheet.rows.insert(
                    pos.min(self.snapshot.worksheet.rows.len()),
                    Row {
                        index: row_idx,
                        cells: vec![String::new(); cols],
                        note: String::new(),
                    },
                );
                for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
                    row.index = (i + 1) as u32;
                }
                self.snapshot.worksheet.total_rows += 1;
                let _ = zero;
            }
            "delete_row" => {
                if self.snapshot.worksheet.rows.len() > 1 {
                    let pos = self
                        .snapshot
                        .worksheet
                        .rows
                        .iter()
                        .position(|r| r.index == row_idx)
                        .unwrap_or(0);
                    self.snapshot.worksheet.rows.remove(pos);
                    for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
                        row.index = (i + 1) as u32;
                    }
                    self.snapshot.worksheet.total_rows =
                        self.snapshot.worksheet.total_rows.saturating_sub(1);
                }
            }
            "insert_col" => {
                let insert_at = index
                    .map(|_| col_idx + 1)
                    .unwrap_or(self.snapshot.worksheet.columns.len());
                let insert_at = insert_at.min(self.snapshot.worksheet.columns.len());
                let name = format!("Y{}", self.snapshot.worksheet.columns.len());
                self.snapshot.worksheet.columns.insert(
                    insert_at,
                    Column {
                        letter: column_letter(insert_at),
                        name,
                        role: "Y".into(),
                        units: String::new(),
                        kind: "Float64".into(),
                        has_formula: false,
                        width: 100.0,
                    },
                );
                for row in self.snapshot.worksheet.rows.iter_mut() {
                    if row.cells.len() < self.snapshot.worksheet.columns.len() {
                        row.cells.insert(insert_at.min(row.cells.len()), String::new());
                    }
                }
                for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
                    col.letter = column_letter(i);
                }
            }
            "delete_col" => {
                if self.snapshot.worksheet.columns.len() > 1 {
                    let idx = col_idx.min(self.snapshot.worksheet.columns.len() - 1);
                    self.snapshot.worksheet.columns.remove(idx);
                    for row in self.snapshot.worksheet.rows.iter_mut() {
                        if idx < row.cells.len() {
                            row.cells.remove(idx);
                        }
                    }
                    for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
                        col.letter = column_letter(i);
                    }
                    self.snapshot.worksheet.selection.active_col =
                        idx.min(self.snapshot.worksheet.columns.len().saturating_sub(1)) as u32;
                    self.snapshot.worksheet.selection.col_start =
                        self.snapshot.worksheet.selection.active_col;
                    self.snapshot.worksheet.selection.col_end =
                        self.snapshot.worksheet.selection.active_col;
                }
            }
            _ => {}
        }
        if let Some(sheet) = self
            .snapshot
            .project
            .sheets
            .iter_mut()
            .find(|s| s.name == self.snapshot.worksheet.sheet)
        {
            sheet.rows = self.snapshot.worksheet.total_rows;
            sheet.cols = self.snapshot.worksheet.columns.len() as u32;
        }
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        cx.notify();
    }

    pub(crate) fn worksheet_fill_column(&mut self, cx: &mut Context<Self>) {
        let rows = self.snapshot.worksheet.rows.len().max(1);
        self.worksheet_fill_with_count(rows, cx);
    }

    pub(crate) fn refresh_sheet_cache(&mut self) {
        let name = self.snapshot.worksheet.sheet.clone();
        let ws = self.snapshot.worksheet.clone();
        self.sheet_cache.insert(name, ws);
    }

    pub(crate) fn selected_column_indices(&self) -> Vec<usize> {
        let sel = &self.snapshot.worksheet.selection;
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            return Vec::new();
        }
        if sel.column_selection {
            if !sel.selected_columns.is_empty() {
                let mut cols: Vec<usize> = sel
                    .selected_columns
                    .iter()
                    .map(|c| *c as usize)
                    .filter(|c| *c < count)
                    .collect();
                cols.sort_unstable();
                cols.dedup();
                if !cols.is_empty() {
                    return cols;
                }
            }
            let start = sel.col_start as usize;
            let end = (sel.col_end as usize).min(count - 1);
            if start <= end {
                return (start..=end).collect();
            }
        }
        vec![(sel.active_col as usize).min(count - 1)]
    }

    pub(crate) fn select_column(&mut self, col: u32, mode: &str, cx: &mut Context<Self>) {
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            return;
        }
        let col = (col as usize).min(count - 1) as u32;
        let total = self.snapshot.worksheet.total_rows.max(1);
        {
            let sel = &mut self.snapshot.worksheet.selection;
            match mode {
                "shift" => {
                    let anchor = self
                        .column_anchor
                        .unwrap_or(sel.active_col as usize)
                        .min(count - 1);
                    let (lo, hi) = if anchor <= col as usize {
                        (anchor, col as usize)
                    } else {
                        (col as usize, anchor)
                    };
                    sel.column_selection = true;
                    sel.col_start = lo as u32;
                    sel.col_end = hi as u32;
                    sel.active_col = col;
                    sel.selected_columns = (lo..=hi as usize).map(|c| c as u32).collect();
                }
                "ctrl" => {
                    let mut cols = if sel.column_selection && !sel.selected_columns.is_empty() {
                        sel.selected_columns.clone()
                    } else if sel.column_selection {
                        (sel.col_start..=sel.col_end).collect()
                    } else {
                        vec![sel.active_col]
                    };
                    if cols.contains(&col) {
                        if cols.len() > 1 {
                            cols.retain(|c| *c != col);
                        }
                    } else {
                        cols.push(col);
                    }
                    cols.sort_unstable();
                    cols.dedup();
                    if self.column_anchor.is_none() {
                        self.column_anchor = Some(col as usize);
                    }
                    sel.column_selection = true;
                    sel.selected_columns = cols.clone();
                    sel.col_start = *cols.first().unwrap_or(&col);
                    sel.col_end = *cols.last().unwrap_or(&col);
                    sel.active_col = col;
                }
                _ => {
                    self.column_anchor = Some(col as usize);
                    sel.column_selection = true;
                    sel.selected_columns = vec![col];
                    sel.col_start = col;
                    sel.col_end = col;
                    sel.active_col = col;
                }
            }
            sel.row_start = 1;
            sel.row_end = total;
            sel.active_row = 1;
        }
        self.row_anchor = None;
        let info = self.snapshot.worksheet.columns.get(col as usize).cloned();
        if let Some(info) = info {
            let ws = &mut self.snapshot.worksheet;
            ws.active_cell = format!("{}1", info.letter);
            ws.formula_value = ws
                .rows
                .first()
                .and_then(|r| r.cells.get(col as usize))
                .cloned()
                .unwrap_or_default();
            ws.formula_text = ws.formula_value.clone();
            ws.column_props.name = info.name.clone();
            ws.column_props.units = info.units.clone();
            ws.meta_title = format!("Column {} · {}", info.letter, info.name);
            let selected = self.selected_column_indices();
            self.status_message = Some(if selected.len() == 1 {
                format!("Column {} selected · {} rows", info.name, total)
            } else {
                format!("{} columns selected", selected.len())
            });
        }
        cx.notify();
    }

    pub(crate) fn select_row(&mut self, row: u32, mode: &str, cx: &mut Context<Self>) {
        let rows_len = self.snapshot.worksheet.rows.len() as u32;
        if rows_len == 0 {
            return;
        }
        let row = row.clamp(1, rows_len);
        let col_count = self.snapshot.worksheet.columns.len() as u32;
        {
            let sel = &mut self.snapshot.worksheet.selection;
            match mode {
                "shift" => {
                    let anchor = self.row_anchor.unwrap_or(sel.active_row).clamp(1, rows_len);
                    let (lo, hi) = if anchor <= row { (anchor, row) } else { (row, anchor) };
                    sel.row_start = lo;
                    sel.row_end = hi;
                    sel.active_row = row;
                }
                "ctrl" => {
                    sel.row_start = sel.row_start.min(row);
                    sel.row_end = sel.row_end.max(row);
                    sel.active_row = row;
                }
                _ => {
                    self.row_anchor = Some(row);
                    sel.row_start = row;
                    sel.row_end = row;
                    sel.active_row = row;
                }
            }
            sel.column_selection = false;
            sel.selected_columns.clear();
            sel.col_start = 0;
            sel.col_end = col_count.saturating_sub(1);
            sel.active_col = 0;
        }
        self.column_anchor = None;
        let cell_val = self
            .snapshot
            .worksheet
            .rows
            .iter()
            .find(|r| r.index == row)
            .and_then(|r| r.cells.first())
            .cloned()
            .unwrap_or_default();
        let ws = &mut self.snapshot.worksheet;
        ws.active_cell = format!("A{row}");
        ws.formula_value = cell_val.clone();
        ws.formula_text = cell_val;
        self.status_message = Some(format!("Row {row} selected"));
        cx.notify();
    }

    fn worksheet_insert_rows_at(&mut self, at_row: u32, count: u32, cx: &mut Context<Self>) {
        let count = count.max(1);
        self.push_undo();
        let at_row = at_row.clamp(1, self.snapshot.worksheet.total_rows + 1);
        self.bridge_best_effort(
            "worksheet.row_col_op",
            json!({"op": "insert_row", "index": at_row.saturating_sub(1), "count": count}),
        );
        let pos = self
            .snapshot
            .worksheet
            .rows
            .iter()
            .position(|r| r.index >= at_row)
            .unwrap_or(self.snapshot.worksheet.rows.len());
        let col_count = self.snapshot.worksheet.columns.len();
        for i in 0..count {
            self.snapshot.worksheet.rows.insert(
                (pos + i as usize).min(self.snapshot.worksheet.rows.len()),
                Row {
                    index: at_row + i,
                    cells: vec![String::new(); col_count],
                    note: String::new(),
                },
            );
        }
        for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
            row.index = (i + 1) as u32;
        }
        self.snapshot.worksheet.total_rows += count;
        self.snapshot.worksheet.selection.active_row = at_row;
        self.snapshot.worksheet.selection.row_start = at_row;
        self.snapshot.worksheet.selection.row_end = at_row + count - 1;
        self.snapshot.worksheet.selection.column_selection = false;
        self.snapshot.worksheet.active_cell = format!("A{at_row}");
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Inserted {count} row(s) at row {at_row}"));
        cx.notify();
    }

    pub(crate) fn worksheet_insert_rows(&mut self, count: u32, cx: &mut Context<Self>) {
        let at = self
            .snapshot
            .worksheet
            .selection
            .row_start
            .max(1);
        self.worksheet_insert_rows_at(at, count, cx);
    }

    pub(crate) fn worksheet_insert_rows_below(&mut self, count: u32, cx: &mut Context<Self>) {
        let at = self
            .snapshot
            .worksheet
            .selection
            .row_end
            .max(1)
            + 1;
        self.worksheet_insert_rows_at(at, count, cx);
    }

    pub(crate) fn worksheet_append_row(&mut self, cx: &mut Context<Self>) {
        let at = self.snapshot.worksheet.total_rows + 1;
        self.worksheet_insert_rows_at(at, 1, cx);
    }

    pub(crate) fn worksheet_delete_selected_rows(&mut self, cx: &mut Context<Self>) {
        let sel = self.snapshot.worksheet.selection.clone();
        let start = sel.row_start.max(1);
        let end = sel.row_end.max(start);
        let count = (end - start + 1).min(self.snapshot.worksheet.total_rows);
        let remaining = self.snapshot.worksheet.total_rows.saturating_sub(count);
        if remaining == 0 {
            self.notify_error("Cannot delete all rows — leave at least one row", cx);
            return;
        }
        self.push_undo();
        self.bridge_best_effort(
            "worksheet.row_col_op",
            json!({"op": "delete_row", "index": start.saturating_sub(1), "count": count}),
        );
        let before = self.snapshot.worksheet.rows.len();
        self.snapshot
            .worksheet
            .rows
            .retain(|r| r.index < start || r.index > end);
        let removed_visible = before - self.snapshot.worksheet.rows.len();
        for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
            row.index = (i + 1) as u32;
        }
        self.snapshot.worksheet.total_rows = remaining;
        if removed_visible == 0 && !self.snapshot.worksheet.rows.is_empty() {
            // Selection was beyond rendered rows: remove from the end of the view.
            self.snapshot.worksheet.rows.pop();
        }
        self.snapshot.project.sheets.iter_mut().for_each(|s| {
            if s.name == self.snapshot.worksheet.sheet {
                s.rows = self.snapshot.worksheet.total_rows;
            }
        });
        self.snapshot.worksheet.selection.row_start = start.min(remaining).max(1);
        self.snapshot.worksheet.selection.row_end = start.min(remaining).max(1);
        self.snapshot.worksheet.selection.active_row = start.min(remaining).max(1);
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Deleted {count} row(s)"));
        cx.notify();
    }

    pub(crate) fn worksheet_insert_column_at(
        &mut self,
        insert_at: usize,
        name: Option<String>,
        cx: &mut Context<Self>,
    ) {
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            self.notify_error("Worksheet has no columns", cx);
            return;
        }
        let insert_at = insert_at.min(count);
        self.push_undo();
        self.bridge_best_effort(
            "worksheet.row_col_op",
            json!({"op": "insert_col", "index": insert_at, "count": 1}),
        );
        let name = name
            .map(|n| n.trim().to_string())
            .filter(|n| !n.is_empty())
            .unwrap_or_else(|| format!("Y{}", count + 1));
        self.snapshot.worksheet.columns.insert(
            insert_at,
            Column {
                letter: column_letter(insert_at),
                name,
                role: "Y".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
            },
        );
        for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
            col.letter = column_letter(i);
        }
        for row in self.snapshot.worksheet.rows.iter_mut() {
            let at = insert_at.min(row.cells.len());
            row.cells.insert(at, String::new());
        }
        let new_col = insert_at as u32;
        self.snapshot.worksheet.selection.column_selection = true;
        self.snapshot.worksheet.selection.selected_columns = vec![new_col];
        self.snapshot.worksheet.selection.col_start = new_col;
        self.snapshot.worksheet.selection.col_end = new_col;
        self.snapshot.worksheet.selection.active_col = new_col;
        self.snapshot.worksheet.selection.row_start = 1;
        self.snapshot.worksheet.selection.row_end = self.snapshot.worksheet.total_rows.max(1);
        self.snapshot.worksheet.selection.active_row = 1;
        self.column_anchor = Some(insert_at);
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Inserted column at position {}", insert_at + 1));
        cx.notify();
    }

    pub(crate) fn worksheet_insert_named_column(&mut self, name: &str, cx: &mut Context<Self>) {
        let idx = self.selected_column_index();
        self.worksheet_insert_column_at(idx, Some(name.to_string()), cx);
    }

    pub(crate) fn worksheet_append_column(&mut self, cx: &mut Context<Self>) {
        let idx = self.snapshot.worksheet.columns.len();
        self.worksheet_insert_column_at(idx, None, cx);
    }

    pub(crate) fn worksheet_delete_selected_columns(&mut self, cx: &mut Context<Self>) {
        let cols = self.selected_column_indices();
        if cols.is_empty() {
            return;
        }
        let total = self.snapshot.worksheet.columns.len();
        if cols.len() >= total {
            self.notify_error("Cannot delete all columns — leave at least one", cx);
            return;
        }
        self.push_undo();
        for col in cols.iter().rev() {
            self.bridge_best_effort(
                "worksheet.row_col_op",
                json!({"op": "delete_col", "index": col, "count": 1}),
            );
            if *col < self.snapshot.worksheet.columns.len() {
                self.snapshot.worksheet.columns.remove(*col);
            }
            for row in self.snapshot.worksheet.rows.iter_mut() {
                if *col < row.cells.len() {
                    row.cells.remove(*col);
                }
            }
        }
        for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
            col.letter = column_letter(i);
        }
        let new_col = cols
            .first()
            .copied()
            .unwrap_or(0)
            .min(self.snapshot.worksheet.columns.len().saturating_sub(1))
            as u32;
        let sel = &mut self.snapshot.worksheet.selection;
        sel.column_selection = true;
        sel.selected_columns = vec![new_col];
        sel.col_start = new_col;
        sel.col_end = new_col;
        sel.active_col = new_col;
        sel.row_start = 1;
        sel.row_end = self.snapshot.worksheet.total_rows.max(1);
        self.column_anchor = Some(new_col as usize);
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Deleted {} column(s)", cols.len()));
        cx.notify();
    }

    pub(crate) fn project_sheet_size_sync(&mut self) {
        let name = self.snapshot.worksheet.sheet.clone();
        let rows = self.snapshot.worksheet.total_rows;
        let cols = self.snapshot.worksheet.columns.len() as u32;
        if let Some(sheet) = self
            .snapshot
            .project
            .sheets
            .iter_mut()
            .find(|s| s.name == name)
        {
            sheet.rows = rows;
            sheet.cols = cols;
        }
    }

    pub(crate) fn worksheet_fill_values(
        &mut self,
        start_text: &str,
        stop_text: &str,
        count: Option<usize>,
        cx: &mut Context<Self>,
    ) {
        let start: f64 = start_text.trim().parse().unwrap_or(0.0);
        let stop: f64 = stop_text.trim().parse().unwrap_or(10.0);
        if let Some(cols) = Some(self.selected_column_indices()) {
            let col_idx = cols.first().copied().unwrap_or(0);
            self.snapshot.worksheet.selection.active_col = col_idx as u32;
        }
        {
            let props = &mut self.snapshot.worksheet.column_props;
            props.fill_start = format!("{start}");
            props.fill_stop = format!("{stop}");
        }
        let rows_count = count.unwrap_or(self.snapshot.worksheet.rows.len()).max(1);
        self.worksheet_fill_with_count(rows_count, cx);
    }

    pub(crate) fn worksheet_fill_with_count(&mut self, rows_count: usize, cx: &mut Context<Self>) {
        let col_idx = self.selected_column_index();
        let start: f64 = self
            .snapshot
            .worksheet
            .column_props
            .fill_start
            .parse()
            .unwrap_or(0.0);
        let stop: f64 = self
            .snapshot
            .worksheet
            .column_props
            .fill_stop
            .parse()
            .unwrap_or(10.0);
        let decimals: usize = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse()
            .unwrap_or(4);
        self.push_undo();
        let rows_needed = rows_count.max(1);
        while self.snapshot.worksheet.rows.len() < rows_needed {
            let idx = self.snapshot.worksheet.rows.len() as u32 + 1;
            self.snapshot.worksheet.rows.push(Row {
                index: idx,
                cells: vec![String::new(); self.snapshot.worksheet.columns.len()],
                note: String::new(),
            });
        }
        if rows_needed as u32 > self.snapshot.worksheet.total_rows {
            self.snapshot.worksheet.total_rows = rows_needed as u32;
        }
        let values: Vec<f64> = (0..rows_needed)
            .map(|i| {
                if rows_needed <= 1 {
                    start
                } else {
                    start + (stop - start) * i as f64 / (rows_needed - 1) as f64
                }
            })
            .collect();
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        self.bridge_best_effort(
            "worksheet.fill",
            json!({
                "start": start,
                "stop": stop,
                "count": rows_needed,
                "row": 0,
                "col": col_idx,
                "sheet": sheet_label,
            }),
        );
        for (i, value) in values.iter().enumerate() {
            if let Some(row) = self.snapshot.worksheet.rows.get_mut(i) {
                while row.cells.len() <= col_idx {
                    row.cells.push(String::new());
                }
                row.cells[col_idx] = format!("{value:.decimals$}");
            }
        }
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = false;
        }
        let step = if rows_needed > 1 {
            (stop - start) / (rows_needed - 1) as f64
        } else {
            0.0
        };
        let props = &mut self.snapshot.worksheet.column_props;
        props.fill_step = format!("{step:.4}");
        props.fill_preview = format!(
            "Linear ramp · {rows_needed} values · preview {start:.decimals$} → {stop:.decimals$}"
        );
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!(
            "Filled column with {rows_needed} values ({start} → {stop})"
        ));
        cx.notify();
    }

    pub(crate) fn worksheet_fill_formula(
        &mut self,
        first_text: &str,
        last_text: &str,
        step_text: &str,
        formula: &str,
        cx: &mut Context<Self>,
    ) {
        let start: f64 = match first_text.trim().parse() {
            Ok(v) => v,
            Err(_) => {
                self.notify_error("Formula fill error: first number is invalid", cx);
                return;
            }
        };
        let stop: f64 = match last_text.trim().parse() {
            Ok(v) => v,
            Err(_) => {
                self.notify_error("Formula fill error: last number is invalid", cx);
                return;
            }
        };
        let step: f64 = match step_text.trim().parse() {
            Ok(v) => v,
            Err(_) => {
                self.notify_error("Formula fill error: step is invalid", cx);
                return;
            }
        };
        if !start.is_finite() || !stop.is_finite() || !step.is_finite() {
            self.notify_error("Formula fill error: numbers must be finite", cx);
            return;
        }
        if step == 0.0 {
            self.notify_error("Formula fill error: step must not be zero", cx);
            return;
        }
        let span = (stop - start) / step;
        let count = (span + span.abs() * 1e-12 + 1e-9).floor() as i64 + 1;
        if count <= 0 {
            self.notify_error(
                "Formula fill error: range is empty (step moves away from last number)",
                cx,
            );
            return;
        }
        if count > 1_000_000 {
            self.notify_error("Formula fill error: too many rows requested", cx);
            return;
        }
        let expr = if formula.trim().is_empty() {
            "x"
        } else {
            formula.trim()
        };
        let col_idx = self.selected_column_index();
        let mut values: Vec<f64> = Vec::with_capacity(count as usize);
        for i in 0..count {
            let x = start + step * i as f64;
            let mut cols: std::collections::HashMap<String, f64> =
                std::collections::HashMap::new();
            if let Some(row) = self.snapshot.worksheet.rows.get(i as usize) {
                for (c_idx, col) in self.snapshot.worksheet.columns.iter().enumerate() {
                    let val = row
                        .cells
                        .get(c_idx)
                        .cloned()
                        .unwrap_or_default()
                        .trim()
                        .parse::<f64>()
                        .unwrap_or(0.0);
                    cols.insert(col.name.to_uppercase(), val);
                    cols.insert(col.letter.to_uppercase(), val);
                    cols.insert(format!("C{}", c_idx + 1), val);
                }
            }
            cols.insert("X".into(), x);
            let replaced = match substitute_formula_refs(expr, &cols) {
                Ok(v) => v,
                Err(err) => {
                    self.notify_error(format!("Formula fill error: {err}"), cx);
                    return;
                }
            };
            match eval_expr(&replaced) {
                Some(v) if v.is_finite() => values.push(v),
                Some(_) => {
                    self.notify_error("Formula fill error: formula returned a non-finite value", cx);
                    return;
                }
                None => {
                    self.notify_error("Formula fill error: invalid formula syntax", cx);
                    return;
                }
            }
        }
        let decimals: usize = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse()
            .unwrap_or(4);
        self.push_undo();
        let rows_needed = values.len().max(1);
        while self.snapshot.worksheet.rows.len() < rows_needed {
            let idx = self.snapshot.worksheet.rows.len() as u32 + 1;
            self.snapshot.worksheet.rows.push(Row {
                index: idx,
                cells: vec![String::new(); self.snapshot.worksheet.columns.len()],
                note: String::new(),
            });
        }
        if rows_needed as u32 > self.snapshot.worksheet.total_rows {
            self.snapshot.worksheet.total_rows = rows_needed as u32;
        }
        let formatted: Vec<String> = values
            .iter()
            .map(|v| format!("{v:.decimals$}"))
            .collect();
        for (i, text) in formatted.iter().enumerate() {
            if let Some(row) = self.snapshot.worksheet.rows.get_mut(i) {
                while row.cells.len() <= col_idx {
                    row.cells.push(String::new());
                }
                row.cells[col_idx] = text.clone();
            }
        }
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = false;
        }
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "A".into());
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        let cells_values: Vec<Vec<String>> =
            formatted.iter().map(|v| vec![v.clone()]).collect();
        self.bridge_best_effort(
            "worksheet.set_cells",
            json!({
                "start": format!("{col_letter}1"),
                "values": cells_values,
                "sheet": sheet_label,
            }),
        );
        let props = &mut self.snapshot.worksheet.column_props;
        props.fill_start = format!("{start}");
        props.fill_stop = format!("{stop}");
        props.fill_step = format!("{step}");
        props.fill_preview = format!(
            "Formula {} · {} values · x {} → {} step {}",
            expr,
            values.len(),
            start,
            stop,
            step
        );
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!(
            "Filled column with {} values from formula `{}`",
            values.len(),
            expr
        ));
        cx.notify();
    }

    pub(crate) fn worksheet_context_cell(&mut self, row: u32, col: u32, x: f32, y: f32, cx: &mut Context<Self>) {
        self.select_cell(row, col, cx);
        if col >= self.snapshot.worksheet.selection.col_start && col <= self.snapshot.worksheet.selection.col_end {
            // keep single-cell selection for cell context menu
        }
        let col_name = self
            .snapshot
            .worksheet
            .columns
            .get(col as usize)
            .map(|c| c.name.clone())
            .unwrap_or_default();
        let menu = ContextMenu {
            x,
            y,
            title: format!("Cell {}:{}", column_letter(col as usize), row),
            items: vec![
                ContextMenuItem { label: format!("Plot “{col_name}”"), action: Some("ws.plot_selected".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Copy".into(), action: Some("edit.copy".into()), shortcut: Some("⌘C".into()), danger: false },
                ContextMenuItem { label: "Cut".into(), action: Some("edit.cut".into()), shortcut: Some("⌘X".into()), danger: false },
                ContextMenuItem { label: "Paste".into(), action: Some("edit.paste".into()), shortcut: Some("⌘V".into()), danger: false },
                ContextMenuItem { label: "Delete cell contents".into(), action: Some("edit.delete".into()), shortcut: Some("Del".into()), danger: false },
                ContextMenuItem { label: "Rows".into(), action: None, shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Row(s) Above".into(), action: Some("ws.row_insert_above".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Row(s) Below".into(), action: Some("ws.row_insert_below".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Add Row at End".into(), action: Some("ws.row_append".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Multiple Rows…".into(), action: Some("ws.row_insert_many".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Delete Selected Row(s)".into(), action: Some("ws.row_delete".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Columns".into(), action: None, shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Column Left".into(), action: Some("ws.col_insert_left".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Column Right".into(), action: Some("ws.col_insert_right".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Add Column at End".into(), action: Some("ws.col_append".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Column with Name…".into(), action: Some("ws.col_insert_named".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Delete Selected Column(s)".into(), action: Some("ws.col_delete".into()), shortcut: None, danger: false },
            ],
        };
        self.context_menu = Some(menu);
    }

    pub(crate) fn worksheet_context_row(&mut self, row: u32, x: f32, y: f32, cx: &mut Context<Self>) {
        if self.snapshot.worksheet.selection.column_selection
            || row < self.snapshot.worksheet.selection.row_start
            || row > self.snapshot.worksheet.selection.row_end
        {
            self.select_row(row, "", cx);
        }
        self.context_menu = Some(ContextMenu {
            x,
            y,
            title: format!("Row {row}"),
            items: vec![
                ContextMenuItem { label: "Insert Row(s) Above".into(), action: Some("ws.row_insert_above".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Row(s) Below".into(), action: Some("ws.row_insert_below".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Add Row at End".into(), action: Some("ws.row_append".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Insert Multiple Rows…".into(), action: Some("ws.row_insert_many".into()), shortcut: None, danger: false },
                ContextMenuItem { label: "Delete Selected Row(s)".into(), action: Some("ws.row_delete".into()), shortcut: None, danger: true },
            ],
        });
    }

    pub(crate) fn worksheet_context_col(&mut self, col: u32, x: f32, y: f32, cx: &mut Context<Self>) {
        let selected = self.selected_column_indices();
        if !self.snapshot.worksheet.selection.column_selection || !selected.contains(&(col as usize)) {
            self.select_column(col, "", cx);
        }
        let cols = self.selected_column_indices();
        let name = self
            .snapshot
            .worksheet
            .columns
            .get(col as usize)
            .map(|c| c.name.clone())
            .unwrap_or_default();
        let mut items = Vec::new();
        if cols.len() > 1 {
            items.push(ContextMenuItem { label: format!("Plot {} columns", cols.len()), action: Some("ws.plot_selected".into()), shortcut: None, danger: false });
        } else {
            items.push(ContextMenuItem { label: format!("Plot “{name}”"), action: Some("ws.plot_selected".into()), shortcut: None, danger: false });
        }
        items.extend(vec![
            ContextMenuItem { label: "Rename Column…".into(), action: Some("ws.col_rename".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Set Units…".into(), action: Some("ws.col_units".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Set Comment…".into(), action: Some("ws.col_comment".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Set Type…".into(), action: Some("ws.col_type_modal".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Set Decimal Places…".into(), action: Some("ws.col_decimals".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Set Formula…".into(), action: Some("ws.col_formula".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Fill Column with Values…".into(), action: Some("ws.col_fill".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Fill Column with Formula…".into(), action: Some("ws.col_fill_formula".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Insert Column Left".into(), action: Some("ws.col_insert_left".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Insert Column Right".into(), action: Some("ws.col_insert_right".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Add Column at End".into(), action: Some("ws.col_append".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Insert Column with Name…".into(), action: Some("ws.col_insert_named".into()), shortcut: None, danger: false },
            ContextMenuItem { label: "Delete Column".into(), action: Some("ws.col_delete".into()), shortcut: None, danger: true },
        ]);
        self.context_menu = Some(ContextMenu {
            x,
            y,
            title: format!("Column {name}"),
            items,
        });
    }

    pub(crate) fn worksheet_plot_selected_columns(&mut self, cx: &mut Context<Self>) {
        let cols = self.selected_column_indices();
        if cols.is_empty() {
            return;
        }
        let ws = self.snapshot.worksheet.clone();
        let x_idx = ws
            .columns
            .iter()
            .position(|c| c.role == "X")
            .unwrap_or(0);
        let first_y = ws
            .columns
            .iter()
            .enumerate()
            .find(|(i, c)| *i != x_idx && c.role != "X" && c.role != "-")
            .map(|(i, _)| i)
            .unwrap_or(x_idx);
        let has_numeric = |col: usize| -> bool {
            ws.rows
                .iter()
                .filter(|r| {
                    r.cells
                        .get(col)
                        .and_then(|c| c.trim().parse::<f64>().ok())
                        .map(|v| v.is_finite())
                        .unwrap_or(false)
                })
                .count()
                >= 2
        };
        let mut pairs: Vec<(usize, usize)> = Vec::new();
        for col_idx in cols.iter().copied() {
            if col_idx >= ws.columns.len() {
                continue;
            }
            if col_idx == x_idx {
                if first_y != x_idx && has_numeric(x_idx) && has_numeric(first_y) {
                    pairs.push((x_idx, first_y));
                }
            } else if has_numeric(x_idx) && has_numeric(col_idx) {
                pairs.push((x_idx, col_idx));
            }
        }
        if pairs.is_empty() {
            self.notify_error("Selected column(s) have no numeric data to plot", cx);
            return;
        }
        if self.figures.is_empty() {
            self.new_graph(cx);
        }
        self.push_undo();
        let colors = [
            "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
        ];
        let mut labels: Vec<String> = Vec::new();
        for (x_col_idx, y_col_idx) in pairs {
            let points: Vec<[f64; 2]> = ws
                .rows
                .iter()
                .filter_map(|r| {
                    let x = r.cells.get(x_col_idx)?.trim().parse::<f64>().ok()?;
                    let y = r.cells.get(y_col_idx)?.trim().parse::<f64>().ok()?;
                    if x.is_finite() && y.is_finite() {
                        Some([x, y])
                    } else {
                        None
                    }
                })
                .collect();
            if points.len() < 2 {
                continue;
            }
            let legend = ws.columns[y_col_idx].name.clone();
            let x_name = ws.columns[x_col_idx].name.clone();
            let already = self
                .active_figure()
                .plots
                .iter()
                .any(|p| p.legend == legend && p.name == legend);
            if !already {
                let fig = self.active_figure_mut();
                let color = colors[fig.plots.len() % colors.len()].to_string();
                fig.plots.push(Plot {
                    name: legend.clone(),
                    style: format!("Line + symbols · {} pts", points.len()),
                    style_kind: "line+symbol".into(),
                    legend: legend.clone(),
                    color: color.clone(),
                    symbol: "circle".into(),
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
                    symbol: true,
                });
            }
            labels.push(format!("{legend} vs {x_name}"));
        }
        if labels.is_empty() {
            self.notify_error("Selected column(s) have no numeric data to plot", cx);
            return;
        }
        {
            let fig = self.active_figure_mut();
            let xs: Vec<f64> = fig
                .plots
                .iter()
                .flat_map(|p| p.points.iter().map(|p| p[0]))
                .collect();
            let ys: Vec<f64> = fig
                .plots
                .iter()
                .flat_map(|p| p.points.iter().map(|p| p[1]))
                .collect();
            if !xs.is_empty() && !ys.is_empty() {
                let xmin = xs.iter().cloned().fold(f64::MAX, f64::min);
                let xmax = xs.iter().cloned().fold(f64::MIN, f64::max);
                let ymin = ys.iter().cloned().fold(f64::MAX, f64::min);
                let ymax = ys.iter().cloned().fold(f64::MIN, f64::max);
                let pad = ((ymax - ymin) * 0.08).max(0.01);
                fig.x_range = [xmin, xmax.max(xmin + 1e-6)];
                fig.y_range = [ymin - pad, ymax + pad];
            }
            fig.x_label = ws
                .columns
                .get(x_idx)
                .map(|c| c.name.clone())
                .unwrap_or_else(|| "X".into());
            fig.y_label = labels
                .first()
                .and_then(|l| l.split(" vs ").next())
                .unwrap_or("Y")
                .to_string();
        }
        let sheet = format!("{}/{}", ws.book, ws.sheet);
        let x_name = ws
            .columns
            .get(x_idx)
            .map(|c| c.name.clone())
            .unwrap_or_else(|| "X".into());
        let first_y_name = ws
            .columns
            .get(first_y)
            .map(|c| c.name.clone())
            .unwrap_or_else(|| "Y".into());
        self.bridge_best_effort(
            "graph.add_plot",
            json!({"sheet": sheet, "x": x_name, "y": first_y_name, "legend": first_y_name}),
        );
        self.sync_figures();
        self.mark_dirty();
        self.show_welcome = false;
        self.workspace = Workspace::Figure;
        self.status_message = Some(format!(
            "Plotted {}",
            labels.join(", ")
        ));
        cx.notify();
    }

    pub(crate) fn add_sheet(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let mut n = self.snapshot.project.sheets.len() + 1;
        let mut name = format!("Sheet{n}");
        while self.snapshot.project.sheets.iter().any(|s| s.name == name) {
            n += 1;
            name = format!("Sheet{n}");
        }
        let book = self.snapshot.worksheet.book.clone();
        let ws = self.default_blank_worksheet(&book, &name);
        self.snapshot.project.sheets.push(gm_bridge::SheetRef {
            name: name.clone(),
            rows: 50,
            cols: 2,
        });
        self.snapshot.worksheet.sheet_names.push(name.clone());
        self.sheet_cache.insert(name.clone(), ws);
        let idx = self.snapshot.project.sheets.len() - 1;
        self.switch_sheet(idx, cx);
        self.show_welcome = false;
        self.mark_dirty();
        self.status_message = Some(format!("Added sheet {name}"));
        cx.notify();
    }

    pub(crate) fn add_workbook(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let existing_books = self
            .snapshot
            .explorer
            .tree
            .iter()
            .filter(|r| r.kind == "workbook")
            .count();
        let mut n = existing_books + 1;
        let mut book_name = format!("Book{n}");
        while self
            .snapshot
            .explorer
            .tree
            .iter()
            .any(|r| r.kind == "workbook" && r.label == book_name)
        {
            n += 1;
            book_name = format!("Book{n}");
        }
        let mut sheet_idx = self.snapshot.project.sheets.len() + 1;
        let mut sheet_name = format!("Sheet{sheet_idx}");
        while self.snapshot.project.sheets.iter().any(|s| s.name == sheet_name) {
            sheet_idx += 1;
            sheet_name = format!("Sheet{sheet_idx}");
        }
        let ws = self.default_blank_worksheet(&book_name, &sheet_name);
        self.snapshot.project.sheets.push(gm_bridge::SheetRef {
            name: sheet_name.clone(),
            rows: 50,
            cols: 2,
        });
        self.snapshot.worksheet.sheet_names.push(sheet_name.clone());
        self.sheet_cache.insert(sheet_name.clone(), ws);
        self.snapshot.explorer.tree.push(gm_bridge::TreeRow {
            label: book_name.clone(),
            kind: "workbook".into(),
            depth: 2,
            selected: false,
            expanded: true,
            meta: "1 sheets".into(),
            icon: "book-open".into(),
            accent: false,
        });
        self.snapshot.explorer.tree.push(gm_bridge::TreeRow {
            label: sheet_name.clone(),
            kind: "sheet".into(),
            depth: 3,
            selected: false,
            expanded: false,
            meta: "50 × 2".into(),
            icon: "table-2".into(),
            accent: false,
        });
        let idx = self.snapshot.project.sheets.len() - 1;
        self.switch_sheet(idx, cx);
        self.show_welcome = false;
        self.mark_dirty();
        self.status_message = Some(format!("New workbook {book_name} · {sheet_name}"));
        cx.notify();
    }

    pub(crate) fn delete_active_sheet(&mut self, cx: &mut Context<Self>) {
        if self.snapshot.project.sheets.len() <= 1 {
            self.notify_error("Cannot delete the only worksheet", cx);
            return;
        }
        self.push_undo();
        let name = self.snapshot.worksheet.sheet.clone();
        let idx = self
            .snapshot
            .project
            .sheets
            .iter()
            .position(|s| s.name == name)
            .unwrap_or(self.snapshot.project.active_sheet);
        self.snapshot.project.sheets.remove(idx.min(self.snapshot.project.sheets.len() - 1));
        self.snapshot.worksheet.sheet_names.retain(|s| s != &name);
        self.sheet_cache.remove(&name);
        let next_idx = idx.min(self.snapshot.project.sheets.len() - 1);
        self.snapshot.project.active_sheet = next_idx;
        self.snapshot.worksheet.sheet = self.snapshot.project.sheets[next_idx].name.clone();
        self.snapshot.worksheet = self
            .sheet_cache
            .get(&self.snapshot.project.sheets[next_idx].name)
            .cloned()
            .unwrap_or_else(|| self.synthesize_sheet(&self.snapshot.project.sheets[next_idx].name));
        self.mark_dirty();
        self.status_message = Some(format!("Deleted worksheet {name}"));
        cx.notify();
    }

    pub(crate) fn rename_selected(&mut self, new_name: &str, cx: &mut Context<Self>) {
        let new_name = new_name.trim();
        if new_name.is_empty() {
            self.notify_error("Name cannot be empty", cx);
            return;
        }
        self.push_undo();
        let old = self.explorer_selected_name.clone();
        match self.explorer_selected_kind.as_str() {
            "sheet" => {
                let old_sheet = self.snapshot.worksheet.sheet.clone();
                for s in self.snapshot.project.sheets.iter_mut() {
                    if s.name == old || s.name == old_sheet {
                        s.name = new_name.to_string();
                    }
                }
                for n in self.snapshot.worksheet.sheet_names.iter_mut() {
                    if *n == old || *n == old_sheet {
                        *n = new_name.to_string();
                    }
                }
                if let Some(cached) = self.sheet_cache.remove(&old_sheet) {
                    self.sheet_cache.insert(new_name.to_string(), cached);
                }
                self.snapshot.worksheet.sheet = new_name.to_string();
                self.snapshot.explorer.object.title = new_name.to_string();
                self.explorer_selected_name = new_name.to_string();
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "sheet" && row.label == old {
                        row.label = new_name.to_string();
                    }
                }
                self.snapshot.explorer.selected_footer = format!("Object selected · {new_name}");
            }
            "graph" => {
                if let Some(fig) = self.figures.get_mut(self.active_tab) {
                    fig.name = new_name.to_string();
                    fig.title = new_name.to_string();
                }
                for g in self.snapshot.project.graphs.iter_mut() {
                    if g.name == old {
                        g.name = new_name.to_string();
                    }
                }
                self.explorer_selected_name = new_name.to_string();
                self.snapshot.explorer.object.title = new_name.to_string();
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "graph" && row.label == old {
                        row.label = new_name.to_string();
                    }
                }
            }
            "script" => {
                for card in self.snapshot.console.scripts.iter_mut() {
                    if card.name == old {
                        card.name = new_name.to_string();
                    }
                }
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "script" && row.label == old {
                        row.label = new_name.to_string();
                    }
                }
                self.snapshot.explorer.object.title = new_name.to_string();
                self.explorer_selected_name = new_name.to_string();
            }
            _ => {
                self.snapshot.explorer.object.title = new_name.to_string();
                self.explorer_selected_name = new_name.to_string();
            }
        }
        self.bridge_best_effort("graph.apply", json!({ "fields": { "title": new_name } }));
        self.mark_dirty();
        self.status_message = Some(format!("Renamed {old} → {new_name}"));
        cx.notify();
    }

    pub(crate) fn duplicate_selected(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        match self.explorer_selected_kind.as_str() {
            "graph" => {
                let mut copy = self.active_figure().clone();
                copy.name = format!("{} copy", copy.name);
                copy.title = format!("{} copy", copy.title);
                copy.id = format!("graph-{}", self.figures.len() + 1);
                self.figures.push(copy);
                self.active_tab = self.figures.len() - 1;
                self.sync_figures();
                self.status_message = Some("Duplicated graph".into());
            }
            "script" => {
                if let Some(card) = self.snapshot.console.scripts.get(self.selected_script.unwrap_or(0)).cloned() {
                    let mut copy = card.clone();
                    copy.name = format!("{} copy", card.name);
                    copy.active = false;
                    self.snapshot.console.scripts.push(copy);
                    self.status_message = Some("Duplicated script".into());
                }
            }
            _ => {
                let copy_sheet = format!("{} copy", self.snapshot.worksheet.sheet);
                let ws = self.snapshot.worksheet.clone();
                let ws_clone = {
                    let mut w = ws.clone();
                    w.sheet = copy_sheet.clone();
                    w
                };
                self.snapshot.project.sheets.push(gm_bridge::SheetRef {
                    name: copy_sheet.clone(),
                    rows: ws_clone.total_rows,
                    cols: ws_clone.columns.len() as u32,
                });
                self.snapshot.worksheet.sheet_names.push(copy_sheet.clone());
                self.sheet_cache.insert(copy_sheet.clone(), ws_clone);
                let idx = self.snapshot.project.sheets.len() - 1;
                self.switch_sheet(idx, cx);
                self.status_message = Some(format!("Duplicated worksheet → {copy_sheet}"));
            }
        }
        self.mark_dirty();
        cx.notify();
    }

    pub(crate) fn delete_selected_object(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        if self.explorer_selected_kind == "graph" && self.figures.len() > 1 {
            let idx = self.active_tab.min(self.figures.len() - 1);
            self.figures.remove(idx);
            self.active_tab = idx.min(self.figures.len() - 1);
            self.sync_figures();
            self.status_message = Some("Deleted graph".into());
            cx.notify();
        } else if self.explorer_selected_kind == "script" {
            let old = self.explorer_selected_name.clone();
            self.snapshot.console.scripts.retain(|s| s.name != old);
            self.snapshot
                .explorer
                .tree
                .retain(|r| !(r.kind == "script" && r.label == old));
            if self.selected_script.unwrap_or(0) >= self.snapshot.console.scripts.len() {
                self.selected_script = None;
            }
            self.status_message = Some(format!("Deleted script {old}"));
            cx.notify();
        } else {
            self.delete_active_sheet(cx);
        }
    }

    pub(crate) fn switch_graph(&mut self, index: usize, cx: &mut Context<Self>) {
        if index < self.figures.len() {
            self.active_tab = index;
            self.workspace = Workspace::Figure;
            self.open_menu = None;
            self.zoom = 100;
            self.pan = (0.0, 0.0);
            self.dragging = None;
            self.pan_drag = None;
            self.selected_plot = None;
            self.selected_annotation = false;
            self.annotation_editing = None;
            self.reset_page_view();
            self.show_welcome = false;
            self.sync_figures();
            if let Some(graph) = self.snapshot.project.graphs.get(index) {
                self.bridge_best_effort(
                    "session.set_active_graph",
                    json!({ "graph": graph.name }),
                );
            }
            cx.notify();
        }
    }

    pub(crate) fn blank_figure(&self, idx: usize, graph_name: &str) -> Figure {
        let mut fig = Figure::default();
        fig.id = format!("graph-{}", idx + 1);
        fig.name = graph_name.to_string();
        fig.title = graph_name.to_string();
        fig.subtitle = "New graph".into();
        fig.graph_type = "Simple panel".into();
        fig.journal = "Nature · 1 column".into();
        fig.paper_label = "Light · 180 × 120 mm".into();
        fig.width_mm = 180.0;
        fig.height_mm = 120.0;
        fig.dpi = 300;
        fig.x_label = "X".into();
        fig.y_label = "Y".into();
        fig.x_scale = "Linear".into();
        fig.y_scale = "Linear".into();
        fig.x_range = [0.0, 10.0];
        fig.y_range = [-1.0, 1.0];
        fig.show_title = true;
        fig.show_subtitle = true;
        fig.show_legend = true;
        fig.legend_border = true;
        fig.legend_x = 486.0;
        fig.legend_y = 88.0;
        fig.legend_bg_opacity = self.prefs.legend_bg_opacity;
        fig.show_minor_ticks = true;
        fig.show_y_axis = true;
        fig.layer_name = "Layer 1".into();
        fig.annotation = gm_bridge::Annotation {
            text: String::new(),
            x: 5.0,
            y: 0.5,
            size: 11.0,
            bold: false,
            leader: false,
            color: "18222F".into(),
            leader_x: 5.0,
            leader_y: 0.5,
        };
        fig
    }

    pub(crate) fn new_graph(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let idx = self.figures.len();
        let graph_name = format!("Graph {}", idx + 1);
        let mut fig = self.blank_figure(idx, &graph_name);
        // Pre-populate with the first numeric X/Y pair from the worksheet,
        // like Python's make_default_graph.
        let ws = self.snapshot.worksheet.clone();
        let x_idx = ws
            .columns
            .iter()
            .position(|c| c.role == "X")
            .unwrap_or(0);
        let y_idx = ws
            .columns
            .iter()
            .enumerate()
            .find(|(i, c)| *i != x_idx && c.role != "X" && c.role != "-")
            .map(|(i, _)| i);
        let mut plot_added = false;
        if let Some(y_idx) = y_idx {
            let points: Vec<[f64; 2]> = ws
                .rows
                .iter()
                .filter_map(|r| {
                    let x = r.cells.get(x_idx)?.trim().parse::<f64>().ok()?;
                    let y = r.cells.get(y_idx)?.trim().parse::<f64>().ok()?;
                    if x.is_finite() && y.is_finite() {
                        Some([x, y])
                    } else {
                        None
                    }
                })
                .collect();
            if points.len() >= 2 {
                let x_col = ws.columns.get(x_idx).cloned();
                let y_col = ws.columns.get(y_idx).cloned();
                let y_name = y_col.as_ref().map(|c| c.name.clone()).unwrap_or_else(|| "Y".into());
                let color = "0C8C93".to_string();
                fig.plots.push(Plot {
                    name: y_name.clone(),
                    style: format!("Line + symbols · {} pts", points.len()),
                    style_kind: "line+symbol".into(),
                    legend: y_name.clone(),
                    color: color.clone(),
                    symbol: "circle".into(),
                    points: points.clone(),
line_width: 2.0,
                    symbol_size: 7.0,
                    line_style: "solid".into(),
                    hidden: false,
                    fill: false,
                });
                fig.legend.push(gm_bridge::LegendEntry {
                    name: y_name.clone(),
                    color,
                    symbol: true,
                });
                fig.x_label = x_col
                    .as_ref()
                    .map(|c| c.name.clone())
                    .unwrap_or_else(|| "X".into());
                fig.y_label = y_col
                    .as_ref()
                    .map(|c| c.name.clone())
                    .unwrap_or_else(|| "Y".into());
                let xs: Vec<f64> = points.iter().map(|p| p[0]).collect();
                let ys: Vec<f64> = points.iter().map(|p| p[1]).collect();
                let xmin = xs.iter().cloned().fold(f64::MAX, f64::min);
                let xmax = xs.iter().cloned().fold(f64::MIN, f64::max);
                let ymin = ys.iter().cloned().fold(f64::MAX, f64::min);
                let ymax = ys.iter().cloned().fold(f64::MIN, f64::max);
                let pad = ((ymax - ymin) * 0.08).max(0.01);
                fig.x_range = [xmin, xmax.max(xmin + 1e-6)];
                fig.y_range = [ymin - pad, ymax + pad];
                plot_added = true;
            }
        }
        self.figures.push(fig);
        self.sync_figures();
        let created = self.active_figure().clone();
        self.bridge_best_effort(
            "graph.create",
            json!({
                "name": graph_name,
                "title": graph_name,
                "graph_type": "simple",
                "x_label": created.x_label,
                "y_label": created.y_label,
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
        if plot_added {
            let x_name = self.snapshot.worksheet.columns.get(x_idx).map(|c| c.name.clone()).unwrap_or_else(|| "X".into());
            let y_name = self.snapshot.worksheet.columns.get(y_idx.unwrap_or(1)).map(|c| c.name.clone()).unwrap_or_else(|| "Y".into());
            let sheet = format!("{}/{}", self.snapshot.worksheet.book, self.snapshot.worksheet.sheet);
            self.bridge_best_effort(
                "graph.add_plot",
                json!({"sheet": sheet, "x": x_name, "y": y_name, "legend": y_name}),
            );
        }
        self.switch_graph(idx, cx);
        self.show_welcome = false;
        self.mark_dirty();
        self.status_message = Some(format!("Created {graph_name}"));
        cx.notify();
    }

    pub(crate) fn close_graph(&mut self, index: usize, cx: &mut Context<Self>) {
        if self.figures.is_empty() {
            self.modal = None;
            return;
        }
        self.push_undo();
        let idx = index.min(self.figures.len() - 1);
        let removed = self.figures.remove(idx);
        let name = removed.name.clone();
        self.bridge_best_effort(
            "graph.remove",
            json!({"index": idx, "name": name}),
        );
        if self.figures.is_empty() {
            self.active_tab = 0;
        } else {
            self.active_tab = idx.min(self.figures.len() - 1);
        }
        self.selected_plot = None;
        self.selected_annotation = false;
        self.annotation_editing = None;
        self.editing = None;
        self.sync_figures();
        self.mark_dirty();
        self.modal = None;
        self.status_message = Some(format!("Closed graph {name}"));
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Inline editing
    // ------------------------------------------------------------------
    pub(crate) fn start_edit(&mut self, target: EditTarget, text: String, numeric: bool, mono: bool) {
        if self.editing.as_ref().map(|e| &e.target) != Some(&target) {
            self.editing = None;
        }
        self.editing = Some(InlineEdit {
            target,
            original: text.clone(),
            text,
            numeric,
            mono,
        });
        self.annotation_editing = None;
    }

    pub(crate) fn begin_edit_target(&mut self, target: EditTarget) {
        match &target {
            EditTarget::FigureTitle => self.start_edit(target, self.active_figure().title.clone(), false, false),
            EditTarget::FigureSubtitle => self.start_edit(target, self.active_figure().subtitle.clone(), false, false),
            EditTarget::FigureXLabel => self.start_edit(target, self.active_figure().x_label.clone(), false, false),
            EditTarget::FigureYLabel => self.start_edit(target, self.active_figure().y_label.clone(), false, false),
            EditTarget::FigureXMin => self.start_edit(target, format!("{}", self.active_figure().x_range[0]), true, true),
            EditTarget::FigureXMax => self.start_edit(target, format!("{}", self.active_figure().x_range[1]), true, true),
            EditTarget::FigureYMin => self.start_edit(target, format!("{}", self.active_figure().y_range[0]), true, true),
            EditTarget::FigureYMax => self.start_edit(target, format!("{}", self.active_figure().y_range[1]), true, true),
            EditTarget::AnnotationSize => self.start_edit(target, format!("{}", self.active_figure().annotation.size), true, true),
            EditTarget::AnnotationColor => self.start_edit(target, self.active_figure().annotation.color.clone(), false, true),
            EditTarget::RefLineValue(i) => {
                let text = self
                    .active_figure()
                    .reflines
                    .get(*i)
                    .map(|r| format!("{}", r.value))
                    .unwrap_or_default();
                self.start_edit(target, text, true, true);
            }
            EditTarget::RefLineLabel(i) => {
                let text = self
                    .active_figure()
                    .reflines
                    .get(*i)
                    .map(|r| r.label.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, false);
            }
            EditTarget::PlotLegend(i) => {
                let text = self.active_figure().plots.get(*i).map(|p| p.legend.clone()).unwrap_or_default();
                self.start_edit(target, text, false, false);
            }
            EditTarget::PlotColor(i) => {
                let text = self.active_figure().plots.get(*i).map(|p| p.color.clone()).unwrap_or_default();
                self.start_edit(target, text, false, true);
            }
            EditTarget::ExportWidth => self.start_edit(target, self.snapshot.export.width_mm.clone(), true, true),
            EditTarget::ExportHeight => self.start_edit(target, self.snapshot.export.height_mm.clone(), true, true),
            EditTarget::ExportResolution => self.start_edit(target, self.snapshot.export.resolution.clone(), true, true),
            EditTarget::ExportSaveTo => self.start_edit(target, self.snapshot.export.save_to.clone(), false, true),
            EditTarget::WorksheetFormula => self.start_edit(target, self.snapshot.worksheet.formula_text.clone(), false, true),
            EditTarget::WorksheetCell(row, col) => {
                let text = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter()
                    .find(|r| r.index == *row)
                    .and_then(|r| r.cells.get(*col as usize))
                    .cloned()
                    .unwrap_or_default();
                self.start_edit(target, text, false, true);
            }
            EditTarget::ColumnName => self.start_edit(target, self.snapshot.worksheet.column_props.name.clone(), false, false),
            EditTarget::ColumnUnits => self.start_edit(target, self.snapshot.worksheet.column_props.units.clone(), false, false),
            EditTarget::ColumnDecimals => self.start_edit(target, self.snapshot.worksheet.column_props.decimals.clone(), true, true),
            EditTarget::ColumnComment => self.start_edit(target, self.snapshot.worksheet.column_props.comment.clone(), false, false),
            EditTarget::FillStart => self.start_edit(target, self.snapshot.worksheet.column_props.fill_start.clone(), true, true),
            EditTarget::FillStop => self.start_edit(target, self.snapshot.worksheet.column_props.fill_stop.clone(), true, true),
            EditTarget::FillStep => self.start_edit(target, self.snapshot.worksheet.column_props.fill_step.clone(), true, true),
            EditTarget::AnalysisParam(i) => {
                let text = self
                    .snapshot
                    .analysis
                    .form
                    .get(*i)
                    .map(|f| f.value.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, true, true);
            }
            EditTarget::AnalysisSelect(i) => {
                let field = self.snapshot.analysis.form.get(*i).cloned();
                if let Some(field) = field {
                    self.cycle_analysis_select(*i, &field);
                }
            }
            EditTarget::ConsoleInput => self.start_edit(target, self.snapshot.console.input.clone(), false, true),
            EditTarget::ExplorerFilter => self.start_edit(target, self.explorer_filter.clone(), false, false),
            EditTarget::TimelineFilter => self.start_edit(target, self.timeline_filter.clone(), false, false),
            EditTarget::ConsoleFilter => self.start_edit(target, self.console_filter.clone(), false, false),
        }
    }

    pub(crate) fn cycle_analysis_select_pub(&mut self, idx: usize, field: &gm_bridge::FormItem) {
        self.cycle_analysis_select(idx, field);
    }

    fn cycle_analysis_select(&mut self, idx: usize, field: &gm_bridge::FormItem) {
        let options: Vec<String> = match field.label.as_str() {
            "Sheet" => self
                .analysis_sheet_targets()
                .iter()
                .map(|(b, s)| format!("{b} / {s}"))
                .collect(),
            "X column" => self
                .snapshot
                .worksheet
                .columns
                .iter()
                .filter(|c| c.kind != "Text")
                .map(|c| format!("{} · {}", c.name, c.units))
                .collect(),
            "Y column" => self
                .snapshot
                .worksheet
                .columns
                .iter()
                .filter(|c| c.kind != "Text" && c.name != field.value.split('·').next().unwrap_or("").trim())
                .map(|c| format!("{} · {}", c.name, c.units))
                .collect(),
            "Detect" => vec![
                "Prominence & width".into(),
                "Gaussian".into(),
                "Lorentzian".into(),
                "pseudo-Voigt".into(),
            ],
            "Baseline" => vec![
                "None".into(),
                "SNIP · 32 pts".into(),
                "Linear".into(),
                "Polynomial · 3".into(),
            ],
            "Smoothing" => vec![
                "None".into(),
                "Savitzky–Golay (11, 3)".into(),
                "Moving average · 5".into(),
            ],
            "Method" if matches!(self.analysis_tool.as_str(), "smooth" | "signals") => vec![
                "Savitzky–Golay".into(),
                "Moving Average".into(),
                "Low-pass Filter".into(),
                "High-pass Filter".into(),
                "FFT Spectrum".into(),
            ],
            _ => vec![field.value.clone()],
        };
        if options.is_empty() {
            return;
        }
        let current = options
            .iter()
            .position(|o| o == &field.value)
            .unwrap_or(0);
        let next = options[(current + 1) % options.len()].clone();
        if let Some(item) = self.snapshot.analysis.form.get_mut(idx) {
            item.value = next.clone();
        }
        self.status_message = Some(format!("{} → {}", field.label, next));
    }

    pub(crate) fn set_edit_text(&mut self, text: String) {
        let need_undo = self
            .editing
            .as_ref()
            .map(|e| {
                e.text == e.original
                    && text != e.original
                    && !matches!(e.target, EditTarget::WorksheetFormula)
            })
            .unwrap_or(false);
        if need_undo {
            self.push_undo();
        }
        if let Some(edit) = self.editing.as_mut() {
            edit.text = text;
        }
        self.apply_edit_preview();
    }

    fn apply_edit_preview(&mut self) {
        let Some(edit) = self.editing.clone() else {
            return;
        };
        let text = edit.text.clone();
        match edit.target {
            EditTarget::FigureTitle => {
                let fig = self.active_figure_mut();
                fig.show_title = !text.trim().is_empty();
                fig.title = text;
            }
            EditTarget::FigureSubtitle => {
                let fig = self.active_figure_mut();
                fig.show_subtitle = !text.trim().is_empty();
                fig.subtitle = text;
            }
            EditTarget::FigureXLabel => {
                self.active_figure_mut().x_label = text;
            }
            EditTarget::FigureYLabel => {
                self.active_figure_mut().y_label = text;
            }
            EditTarget::FigureXMin => {
                if let Ok(v) = text.parse::<f64>() {
                    self.active_figure_mut().x_range[0] = v;
                }
            }
            EditTarget::FigureXMax => {
                if let Ok(v) = text.parse::<f64>() {
                    self.active_figure_mut().x_range[1] = v;
                }
            }
            EditTarget::FigureYMin => {
                if let Ok(v) = text.parse::<f64>() {
                    self.active_figure_mut().y_range[0] = v;
                }
            }
            EditTarget::FigureYMax => {
                if let Ok(v) = text.parse::<f64>() {
                    self.active_figure_mut().y_range[1] = v;
                }
            }
            EditTarget::AnnotationSize => {
                if let Ok(v) = text.parse::<f64>() {
                    self.active_figure_mut().annotation.size = v;
                }
            }
            EditTarget::AnnotationColor => {
                let hex = text.trim_start_matches('#');
                if hex.len() == 6 && hex.chars().all(|c| c.is_ascii_hexdigit()) {
                    self.active_figure_mut().annotation.color = hex.to_uppercase();
                }
            }
            EditTarget::RefLineValue(i) => {
                if let Ok(v) = text.parse::<f64>() {
                    if let Some(line) = self.active_figure_mut().reflines.get_mut(i) {
                        line.value = v;
                    }
                }
            }
            EditTarget::RefLineLabel(i) => {
                if let Some(line) = self.active_figure_mut().reflines.get_mut(i) {
                    line.label = text;
                }
            }
            EditTarget::PlotLegend(i) => {
                let fig = self.active_figure_mut();
                if let Some(p) = fig.plots.get_mut(i) {
                    p.legend = text.clone();
                    p.name = text.clone();
                }
                if let Some(entry) = fig.legend.get_mut(i) {
                    entry.name = text;
                }
            }
            EditTarget::PlotColor(i) => {
                let hex = text.trim_start_matches('#');
                if hex.len() == 6 && hex.chars().all(|c| c.is_ascii_hexdigit()) {
                    if let Some(p) = self.active_figure_mut().plots.get_mut(i) {
                        p.color = hex.to_uppercase();
                    }
                }
            }
            EditTarget::ExportWidth => self.snapshot.export.width_mm = text,
            EditTarget::ExportHeight => self.snapshot.export.height_mm = text,
            EditTarget::ExportResolution => self.snapshot.export.resolution = text,
            EditTarget::ExportSaveTo => self.snapshot.export.save_to = text,
            EditTarget::WorksheetFormula => self.snapshot.worksheet.formula_text = text,
            EditTarget::WorksheetCell(row, col) => {
                if let Some(r) = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter_mut()
                    .find(|r| r.index == row)
                {
                    while r.cells.len() <= col as usize {
                        r.cells.push(String::new());
                    }
                    r.cells[col as usize] = text.clone();
                }
                self.snapshot.worksheet.formula_value = text;
            }
            EditTarget::ColumnName => {
                self.snapshot.worksheet.column_props.name = text;
            }
            EditTarget::ColumnUnits => {
                self.snapshot.worksheet.column_props.units = text;
            }
            EditTarget::ColumnDecimals => {
                self.snapshot.worksheet.column_props.decimals = text;
            }
            EditTarget::ColumnComment => {
                self.snapshot.worksheet.column_props.comment = text;
            }
            EditTarget::FillStart => self.snapshot.worksheet.column_props.fill_start = text,
            EditTarget::FillStop => self.snapshot.worksheet.column_props.fill_stop = text,
            EditTarget::FillStep => self.snapshot.worksheet.column_props.fill_step = text,
            EditTarget::AnalysisParam(i) => {
                if let Some(item) = self.snapshot.analysis.form.get_mut(i) {
                    item.value = text;
                }
            }
            EditTarget::AnalysisSelect(_) => {}
            EditTarget::ConsoleInput => {
                self.snapshot.console.input = text;
                self.update_console_suggestions();
            }
            EditTarget::ExplorerFilter => {
                self.explorer_filter = text;
            }
            EditTarget::TimelineFilter => {
                self.timeline_filter = text;
            }
            EditTarget::ConsoleFilter => {
                self.console_filter = text;
            }
        }
    }

    pub(crate) fn commit_edit(&mut self, edit: InlineEdit, cx: &mut Context<Self>) {
        match &edit.target {
            EditTarget::FigureTitle => {
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"title": edit.text, "show_title": !edit.text.trim().is_empty()}}),
                );
            }
            EditTarget::FigureSubtitle => {
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"subtitle": edit.text, "show_subtitle": !edit.text.trim().is_empty()}}),
                );
            }
            EditTarget::PlotLegend(i) => {
                self.bridge_best_effort(
                    "graph.update_plot",
                    json!({"index": i, "legend": edit.text}),
                );
            }
            EditTarget::PlotColor(i) => {
                self.bridge_best_effort(
                    "graph.update_plot",
                    json!({"index": i, "color": edit.text}),
                );
            }
            EditTarget::FigureXLabel => {
                self.bridge_best_effort("graph.apply", json!({"fields": {"x_label": edit.text}}));
            }
            EditTarget::FigureYLabel => {
                self.bridge_best_effort("graph.apply", json!({"fields": {"y_label": edit.text}}));
            }
            EditTarget::FigureXMin | EditTarget::FigureXMax | EditTarget::FigureYMin | EditTarget::FigureYMax => {
                let fields = match edit.target {
                    EditTarget::FigureXMin => json!({"x_min": edit.text.parse::<f64>().unwrap_or(0.0)}),
                    EditTarget::FigureXMax => json!({"x_max": edit.text.parse::<f64>().unwrap_or(10.0)}),
                    EditTarget::FigureYMin => json!({"y_min": edit.text.parse::<f64>().unwrap_or(-1.0)}),
                    _ => json!({"y_max": edit.text.parse::<f64>().unwrap_or(1.0)}),
                };
                self.bridge_best_effort("graph.apply", json!({ "fields": fields }));
            }
            EditTarget::WorksheetCell(row, col) => {
                let cell = format!(
                    "{}{}",
                    column_letter_pub(*col as usize),
                    row
                );
                let _ = self.rpc(
                    "worksheet.set_cells",
                    json!({
                        "a1": cell,
                        "values": [[edit.text.clone()]],
                        "sheet": format!("{}/{}", self.snapshot.worksheet.book, self.snapshot.worksheet.sheet)
                    }),
                );
                self.snapshot.worksheet.formula_value = edit.text.clone();
                self.snapshot.worksheet.formula_text = edit.text.clone();
                self.refresh_sheet_cache();
            }
            EditTarget::WorksheetFormula => {
                let text = edit.text.clone();
                self.worksheet_apply_formula(&text, cx);
                return;
            }
            EditTarget::ColumnName
            | EditTarget::ColumnUnits
            | EditTarget::ColumnDecimals
            | EditTarget::ColumnComment => {
                let field = match edit.target {
                    EditTarget::ColumnName => "name",
                    EditTarget::ColumnUnits => "units",
                    EditTarget::ColumnDecimals => "decimals",
                    _ => "comment",
                };
                self.worksheet_apply_column_field(field, &edit.text, cx);
                return;
            }
            EditTarget::RefLineValue(i) | EditTarget::RefLineLabel(i) => {
                if let Some(line) = self.active_figure().reflines.get(*i).cloned() {
                    self.bridge_best_effort(
                        "graph.remove_refline",
                        json!({"index": i}),
                    );
                    self.bridge_best_effort(
                        "graph.add_refline",
                        json!({"axis": line.axis, "value": line.value, "label": line.label}),
                    );
                }
            }
            EditTarget::ConsoleInput => {
                self.snapshot.console.input = edit.text.clone();
                self.update_console_suggestions();
            }
            EditTarget::AnalysisParam(i) => {
                if edit.numeric && edit.text.trim().parse::<f64>().is_err() {
                    if let Some(field) = self.snapshot.analysis.form.get_mut(*i) {
                        field.value = edit.original.clone();
                    }
                } else if let Some(field) = self.snapshot.analysis.form.get_mut(*i) {
                    field.value = edit.text.clone();
                }
            }
            _ => {}
        }
        self.mark_dirty();
        let _ = cx;
    }

    pub(crate) fn cancel_edit(&mut self) {
        let Some(edit) = self.editing.take() else {
            return;
        };
        let original = edit.original.clone();
        self.editing = Some(InlineEdit {
            text: original.clone(),
            ..edit
        });
        self.apply_edit_preview();
        self.editing = None;
    }

    pub(crate) fn update_console_suggestions(&mut self) {
        let input = self.snapshot.console.input.clone();
        let prefix = input
            .split(|c: char| !c.is_alphanumeric() && c != '.' && c != '_')
            .next_back()
            .unwrap_or("")
            .to_string();
        let candidates = [
            "api.analyze(", "api.add_columns(", "api.plot(", "api.annotate(", "api.export(",
            "api.export_graph(", "api.export_sheet(", "api.export_bundle(", "np.array(",
            "np.linspace(", "np.mean(", "np.std(", "np.sin(",
        ];
        let suggestions: Vec<gm_bridge::Suggestion> = candidates
            .iter()
            .filter(|c| c.starts_with(&prefix))
            .map(|c| gm_bridge::Suggestion {
                name: (*c).to_string(),
                kind: "method".into(),
            })
            .collect();
        self.snapshot.console.suggestions = suggestions;
    }
}

fn substitute_formula_refs(
    expr: &str,
    columns: &std::collections::HashMap<String, f64>,
) -> Result<String, String> {
    let chars: Vec<char> = expr.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < chars.len() {
        let ch = chars[i];
        if ch.is_ascii_alphabetic() || ch == '_' {
            let start = i;
            i += 1;
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '_') {
                i += 1;
            }
            let word: String = chars[start..i].iter().collect();
            let next_non_space = chars[i..].iter().find(|c| !c.is_whitespace()).copied();
            let is_function = next_non_space == Some('(');
            if is_function {
                let lower = word.to_ascii_lowercase();
                if !matches!(
                    lower.as_str(),
                    "exp" | "sin" | "cos" | "tan" | "sqrt" | "log" | "ln" | "log10" | "abs"
                ) {
                    return Err(format!("unknown function: {word}"));
                }
                out.push_str(&word);
                continue;
            }
            let upper = word.to_ascii_uppercase();
            if let Some(value) = columns.get(&upper) {
                out.push_str(&format!("({value})"));
                continue;
            }
            // Include a trailing row number in the same token (A12).
            let letters: String = word.chars().take_while(|c| c.is_ascii_alphabetic()).collect();
            if letters.len() < word.len() {
                if let Some(value) = columns.get(&letters.to_ascii_uppercase()) {
                    out.push_str(&format!("({value})"));
                    continue;
                }
            }
            if upper == "PI" {
                out.push_str(&std::f64::consts::PI.to_string());
                continue;
            }
            if upper == "E" {
                out.push_str(&std::f64::consts::E.to_string());
                continue;
            }
            return Err(format!("unknown name: {word}"));
        }
        out.push(ch);
        i += 1;
    }
    Ok(out)
}

fn eval_expr(expr: &str) -> Option<f64> {
    // Replace function calls with rough math by tokenising recursively.
    // Supported: + - * / ^, parentheses, exp/log/sin/cos/sqrt/abs, numbers.
    let s: String = expr.chars().filter(|c| !c.is_whitespace()).collect();
    let mut parser = ExprParser { s: s.as_bytes(), pos: 0 };
    let v = parser.parse_add()?;
    if parser.pos == parser.s.len() {
        Some(v)
    } else {
        None
    }
}

struct ExprParser<'a> {
    s: &'a [u8],
    pos: usize,
}

impl<'a> ExprParser<'a> {
    fn peek(&self) -> Option<u8> {
        self.s.get(self.pos).copied()
    }
    fn consume(&mut self, ch: u8) -> bool {
        if self.peek() == Some(ch) {
            self.pos += 1;
            true
        } else {
            false
        }
    }
    fn parse_add(&mut self) -> Option<f64> {
        let mut value = self.parse_mul()?;
        loop {
            if self.consume(b'+') {
                value += self.parse_mul()?;
            } else if self.consume(b'-') {
                value -= self.parse_mul()?;
            } else {
                break;
            }
        }
        Some(value)
    }
    fn parse_mul(&mut self) -> Option<f64> {
        let mut value = self.parse_pow()?;
        loop {
            if self.consume(b'*') {
                value *= self.parse_pow()?;
            } else if self.consume(b'/') {
                let rhs = self.parse_pow()?;
                if rhs == 0.0 {
                    return None;
                }
                value /= rhs;
            } else {
                break;
            }
        }
        Some(value)
    }
    fn parse_pow(&mut self) -> Option<f64> {
        let base = self.parse_unary()?;
        let is_pow = if self.consume(b'^') {
            true
        } else {
            let save = self.pos;
            if self.consume(b'*') && self.consume(b'*') {
                true
            } else {
                self.pos = save;
                false
            }
        };
        if is_pow {
            let exponent = self.parse_pow()?;
            Some(base.powf(exponent))
        } else {
            Some(base)
        }
    }
    fn parse_unary(&mut self) -> Option<f64> {
        if self.consume(b'-') {
            Some(-self.parse_unary()?)
        } else if self.consume(b'+') {
            self.parse_unary()
        } else {
            self.parse_primary()
        }
    }
    fn parse_primary(&mut self) -> Option<f64> {
        if self.consume(b'(') {
            let v = self.parse_add()?;
            if !self.consume(b')') {
                return None;
            }
            return Some(v);
        }
        if self.peek().map(|b| b.is_ascii_alphabetic()).unwrap_or(false) {
            let start = self.pos;
            while self.peek().map(|b| b.is_ascii_alphabetic()).unwrap_or(false) {
                self.pos += 1;
            }
            let name = std::str::from_utf8(&self.s[start..self.pos]).ok()?;
            if !self.consume(b'(') {
                return None;
            }
            let arg = self.parse_add()?;
            if !self.consume(b')') {
                return None;
            }
            return Some(match name {
                "exp" => arg.exp(),
                "sin" => arg.sin(),
                "cos" => arg.cos(),
                "tan" => arg.tan(),
                "sqrt" => arg.sqrt(),
                "log" | "ln" => arg.ln(),
                "log10" => arg.log10(),
                "abs" => arg.abs(),
                "pi" => std::f64::consts::PI,
                _ => return None,
            });
        }
        let start = self.pos;
        while self
            .peek()
            .map(|b| b.is_ascii_digit() || b == b'.')
            .unwrap_or(false)
        {
            self.pos += 1;
        }
        if start == self.pos {
            return None;
        }
        std::str::from_utf8(&self.s[start..self.pos]).ok()?.parse::<f64>().ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formula_evaluator_handles_columns_and_functions() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("A".to_string(), 2.0);
        let expr = substitute_formula_refs("0.5*exp(-0.25*A12)+sin(2*A)", &cols).unwrap();
        let value = eval_expr(&expr).expect("formula evaluates");
        let expected = 0.5 * (-0.5_f64).exp() + (4.0_f64).sin();
        assert!((value - expected).abs() < 1e-6);
    }

    #[test]
    fn formula_evaluator_does_not_replace_function_names() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("SIN".to_string(), 3.0);
        cols.insert("A".to_string(), 2.0);
        let expr = substitute_formula_refs("sin(A)", &cols).unwrap();
        assert!(expr.contains("sin("));
    }

    #[test]
    fn formula_resolves_column_names_and_rejects_unknown() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("Y1".to_string(), 3.0);
        cols.insert("A".to_string(), 3.0);
        let by_name = substitute_formula_refs("Y1^2", &cols).unwrap();
        assert_eq!(eval_expr(&by_name), Some(9.0));
        let by_letter = substitute_formula_refs("A^2", &cols).unwrap();
        assert_eq!(eval_expr(&by_letter), Some(9.0));
        assert!(substitute_formula_refs("Z^2", &cols).is_err());
    }

    #[test]
    fn hex_colors_normalise_for_the_picker() {
        assert_eq!(normalize_hex_color("#0c8c93"), Some("0C8C93".into()));
        assert_eq!(normalize_hex_color(" 0C8C93 "), Some("0C8C93".into()));
        assert_eq!(normalize_hex_color("#abc"), Some("AABBCC".into()));
        assert_eq!(normalize_hex_color("#12345"), None);
        assert_eq!(normalize_hex_color("#GGGGGG"), None);
    }

    #[test]
    fn preferences_start_with_ten_empty_color_slots() {
        let prefs = crate::Preferences::default();
        assert_eq!(prefs.color_slots.len(), 10);
        assert!(prefs.color_slots.iter().all(|slot| slot.is_empty()));
    }

    #[test]
    fn palette_filters_commands_case_insensitively() {
        let items = palette_items();
        let matches: Vec<_> = items
            .iter()
            .filter(|i| i.label.to_lowercase().contains("export"))
            .collect();
        assert!(matches.len() >= 2);
    }

    #[test]
    fn column_letters_cover_single_and_extra_columns() {
        assert_eq!(column_letter_pub(0), "A");
        assert_eq!(column_letter_pub(25), "Z");
        assert_eq!(column_letter_pub(26), "Z");
    }
}
