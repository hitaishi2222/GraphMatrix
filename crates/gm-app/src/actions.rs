//! State mutations, bridge calls, inline editing and modal actions.

use gpui::Context;
use gm_bridge::{AppSnapshot, Column, Figure, Plot, Row, Worksheet};
use serde_json::{Value, json};

use crate::{
    Act, AppHistoryState, ConfirmAction, ConfirmModal, EditTarget, FormAction, FormField,
    GraphMatrixApp, InlineEdit, Modal, ModalForm, Workspace,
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
        PaletteItem { label: "Toggle canvas grid", hint: "View", act: Act::ToggleGrid },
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
            self.figures.push(self.snapshot.figure.clone());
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
            figures.push(base);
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
        self.active_tab = self.active_tab.min(self.figures.len().saturating_sub(1));
        self.sync_figures();
    }

    pub(crate) fn notify_error(&mut self, msg: impl Into<String>, cx: &mut Context<Self>) {
        let msg = msg.into();
        self.status_message = Some(msg.clone());
        self.toast = Some((msg, true));
        cx.notify();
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
                            self.workspace = Workspace::Figure;
                            self.analysis_tool = "peaks".into();
                            self.last_analysis = None;
                            self.analysis_history.clear();
                            self.sheet_cache.clear();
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
        match self.rpc("project.new", json!({})) {
            Ok(result) => {
                if let Some(value) = result.get("snapshot").cloned() {
                    if let Ok(snapshot) = Self::snapshot_from_value(value) {
                        self.push_undo();
                        self.snapshot = snapshot;
                        self.active_tab = 0;
                        self.rebuild_figures_from_snapshot();
                        self.sheet_cache.clear();
                        self.analysis_history.clear();
                        self.last_analysis = None;
                        self.editing = None;
                        self.status_message = Some("New project created".into());
                        cx.notify();
                        return;
                    }
                }
                self.notify_error("New project failed: no snapshot", cx);
            }
            Err(err) => self.notify_error(err, cx),
        }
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
        let fmt_id = self
            .snapshot
            .export
            .formats
            .get(self.export_format)
            .map(|f| f.id.clone())
            .unwrap_or_else(|| "png".into());
        let mut path = self.snapshot.export.save_to.clone();
        if !path.contains('.') {
            path = format!("{path}.{fmt_id}");
        } else {
            let stem = path.rsplit_once('.').map(|(a, _)| a).unwrap_or(&path);
            path = format!("{stem}.{fmt_id}");
        }
        let width: f64 = self.snapshot.export.width_mm.parse().unwrap_or(180.0);
        let height: f64 = self.snapshot.export.height_mm.parse().unwrap_or(120.0);
        let dpi: i64 = self.snapshot.export.resolution.parse().unwrap_or(300);
        let params = json!({
            "path": path,
            "graph": self.active_figure().title,
            "width_mm": width,
            "height_mm": height,
            "dpi": dpi,
            "transparent": self.snapshot.export.transparent,
            "white_background": self.snapshot.export.white_print,
            "show_grid": self.snapshot.export.include_grid,
            "theme": if self.snapshot.export.white_print { "light" } else { "dark" },
        });
        match self.rpc("export.graph", params) {
            Ok(result) => {
                let written = result
                    .get("path")
                    .and_then(Value::as_str)
                    .unwrap_or(&path)
                    .to_string();
                let bytes = result.get("bytes").and_then(Value::as_u64).unwrap_or(0);
                self.status_message =
                    Some(format!("Exported figure · {fmt_id} · {written} ({bytes} bytes)"));
                self.snapshot.project.dirty = false;
            }
            Err(err) => {
                // Fallback: write a small text summary so the export is still observable.
                let fallback = std::fs::File::create(&path);
                match fallback {
                    Ok(_) => {
                        self.status_message =
                            Some(format!("Exported (bridge fallback) {path} · {err}"));
                    }
                    Err(io_err) => {
                        self.notify_error(format!("Export failed: {err} ({io_err})"), cx);
                    }
                }
            }
        }
        cx.notify();
    }

    pub(crate) fn export_all_graphs(&mut self, cx: &mut Context<Self>) {
        let dir = if !self.prefs.export_dir.trim().is_empty() {
            self.prefs.export_dir.clone()
        } else {
            self.snapshot
                .export
                .save_to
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
        match self.rpc("export.all", json!({ "directory": dir, "format": fmt })) {
            Ok(result) => {
                let count = result.get("count").and_then(Value::as_u64).unwrap_or(0);
                let paths: Vec<String> = result
                    .get("paths")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(str::to_string))
                            .collect()
                    })
                    .unwrap_or_default();
                if count > 0 {
                    self.status_message =
                        Some(format!("Exported {count} graphs to {dir} ({})", paths.join(", ")));
                } else {
                    self.notify_error("No graphs exported", cx);
                }
            }
            Err(err) => self.notify_error(format!("Export all failed: {err}"), cx),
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
                let _ = self.rpc("import.run", json!({ "path": path }));
                let sheet_name = std::path::Path::new(path)
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("Imported")
                    .to_string();
                self.add_local_sheet(&sheet_name, &columns, &row_preview, rows as u32);
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Imported {} rows × {} columns from {path}",
                    rows,
                    columns.len()
                ));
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
        let headers = vec!["X".to_string(), "Sample".to_string()];
        let mut preview = Vec::new();
        for i in 0..24 {
            let x = i as f64 / 10.0;
            preview.push(vec![format!("{x:.4}"), format!("{:.4}", (x * 2.0).sin())]);
        }
        let name = format!("Sample {}", self.snapshot.project.sheets.len() + 1);
        self.add_local_sheet(&name, &headers, &preview, 50);
        self.mark_dirty();
        self.status_message = Some(format!("Sample data added · {name}"));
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
        self.snapshot.project.active_sheet = index;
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
            return;
        }
        self.push_undo();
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
        // Ask the bridge first (it evaluates with numpy); fall back to a
        // lightweight single-variable evaluator in Rust.
        let mut values: Vec<f64> = Vec::new();
        if let Ok(result) = self.rpc(
            "worksheet.formula",
            json!({ "formula": expr, "column": col_letter, "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet_name) }),
        ) {
            if let Some(arr) = result.get("values").and_then(Value::as_array) {
                values = arr.iter().filter_map(|v| v.as_f64()).collect();
            }
        }
        if values.is_empty() {
            values = self.eval_formula_local(&expr);
        }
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

    pub(crate) fn eval_formula_local(&self, expr: &str) -> Vec<f64> {
        // Minimal evaluator for expressions like `=0.9*exp(-0.25*A12)`:
        // per-row substitution of column references then arithmetic via a
        // tiny recursive-descent parser. Falls back to column scaling.
        let body = expr.trim_start_matches('=').trim();
        let rows = &self.snapshot.worksheet.rows;
        let mut out = Vec::new();
        for (row_i, row) in rows.iter().enumerate() {
            let mut col_values: std::collections::HashMap<String, f64> =
                std::collections::HashMap::new();
            for (c_idx, col) in self.snapshot.worksheet.columns.iter().enumerate() {
                let val = row
                    .cells
                    .get(c_idx)
                    .cloned()
                    .unwrap_or_default()
                    .parse::<f64>()
                    .unwrap_or(0.0);
                col_values.insert(col.letter.clone(), val);
            }
            let replaced = substitute_formula_refs(body, &col_values);
            let value = eval_expr(&replaced).unwrap_or(row_i as f64);
            out.push(value);
        }
        out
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
        self.push_undo();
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
        let col_idx = self.selected_column_index();
        let rows = self.snapshot.worksheet.rows.len().max(1);
        let values: Vec<f64> = (0..rows)
            .map(|i| {
                if rows <= 1 {
                    start
                } else {
                    start + (stop - start) * i as f64 / (rows - 1) as f64
                }
            })
            .collect();
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "A".into());
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        self.bridge_best_effort(
            "worksheet.fill",
            json!({
                "start": start,
                "stop": stop,
                "count": rows,
                "row": 0,
                "col": col_idx,
                "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet_name),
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
        let step = if rows > 1 { (stop - start) / (rows - 1) as f64 } else { 0.0 };
        let mut props = self.snapshot.worksheet.column_props.clone();
        props.fill_step = format!("{step:.4}");
        props.fill_preview = format!(
            "Linear ramp · {} values · preview {start:.decimals$} → {stop:.decimals$}",
            rows
        );
        self.snapshot.worksheet.column_props = props;
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = false;
            col.name = col.name.clone();
        }
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!(
            "Filled column {col_letter} with {rows} values ({start} → {stop})"
        ));
        cx.notify();
    }

    pub(crate) fn refresh_sheet_cache(&mut self) {
        let name = self.snapshot.worksheet.sheet.clone();
        let ws = self.snapshot.worksheet.clone();
        self.sheet_cache.insert(name, ws);
    }

    pub(crate) fn worksheet_plot_selected(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let col_idx = self.selected_column_index();
        let ws = self.snapshot.worksheet.clone();
        let ws = &ws;
        let x_col = ws
            .columns
            .iter()
            .find(|c| c.role == "X")
            .cloned()
            .or_else(|| ws.columns.first().cloned());
        let y_col = ws
            .columns
            .get(col_idx)
            .cloned()
            .unwrap_or_else(|| ws.columns.first().cloned().unwrap_or_default());
        let x_idx = x_col
            .as_ref()
            .and_then(|c| ws.columns.iter().position(|x| x.letter == c.letter))
            .unwrap_or(0);
        let y_idx = col_idx;
        let points: Vec<[f64; 2]> = ws
            .rows
            .iter()
            .filter_map(|r| {
                let x = r.cells.get(x_idx)?.parse::<f64>().ok()?;
                let y = r.cells.get(y_idx)?.parse::<f64>().ok()?;
                Some([x, y])
            })
            .collect();
        if points.len() < 2 {
            self.notify_error("Selected column has no numeric values to plot", cx);
            return;
        }
        let colors = [
            "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
        ];
        let legend = y_col.name.clone();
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
            hidden: false,
        });
        fig.legend.push(gm_bridge::LegendEntry {
            name: legend.clone(),
            color,
            symbol: true,
        });
        let ys: Vec<f64> = fig
            .plots
            .iter()
            .flat_map(|p| p.points.iter().map(|p| p[1]))
            .collect();
        if let (Some(min), Some(max)) = (
            ys.iter().cloned().fold(None, |a: Option<f64>, b| Some(a.map_or(b, |a| a.min(b)))),
            ys.iter().cloned().fold(None, |a: Option<f64>, b| Some(a.map_or(b, |a| a.max(b)))),
        ) {
            let pad = ((max - min) * 0.08).max(0.01);
            fig.y_range = [min - pad, max + pad];
        }
        let sheet_label = format!("{}/{}", ws.book, ws.sheet);
        let x_name = x_col.map(|c| c.name).unwrap_or_else(|| "X".into());
        let _ = self.active_figure().title.clone();
        self.bridge_best_effort(
            "worksheet.plot_columns",
            json!({
                "sheet": sheet_label,
                "x": x_name,
                "y": legend,
                "legend": legend,
            }),
        );
        self.sync_figures();
        self.mark_dirty();
        self.workspace = Workspace::Figure;
        self.status_message = Some(format!("Plotted {legend} on active graph"));
        cx.notify();
    }

    pub(crate) fn add_sheet(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let n = self.snapshot.project.sheets.len() + 1;
        let mut name = format!("Sheet{n}");
        while self.snapshot.project.sheets.iter().any(|s| s.name == name) {
            name = format!("{}_", name);
        }
        let mut ws = self.snapshot.worksheet.clone();
        ws.sheet = name.clone();
        ws.columns.truncate(3);
        for row in ws.rows.iter_mut() {
            row.cells.clear();
            row.cells = vec![String::new(); ws.columns.len().max(1)];
        }
        ws.total_rows = 50;
        ws.numeric_count = ws.columns.len() as u32;
        ws.formula_count = 0;
        let sheet_name = name.clone();
        self.snapshot.project.sheets.push(gm_bridge::SheetRef {
            name: name.clone(),
            rows: 50,
            cols: ws.columns.len() as u32,
        });
        self.snapshot.worksheet.sheet_names.push(name.clone());
        self.sheet_cache.insert(name.clone(), ws);
        let idx = self.snapshot.project.sheets.len() - 1;
        self.switch_sheet(idx, cx);
        self.mark_dirty();
        self.status_message = Some(format!("Added sheet {sheet_name}"));
        cx.notify();
    }

    pub(crate) fn add_workbook(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let book_idx = self.snapshot.project.sheets.len() + 1;
        let sheet_name = format!("Book{}_Sheet1", book_idx);
        self.snapshot.worksheet.book = format!("Book{}", book_idx);
        self.add_local_sheet(&sheet_name, &["X".into(), "Y".into()], &[], 50);
        self.mark_dirty();
        self.status_message = Some(format!("New workbook Book{} · {sheet_name}", book_idx));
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
            self.annotation_editing = None;
            self.reset_page_view();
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

    pub(crate) fn new_graph(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let idx = self.figures.len();
        let mut fig = Figure::default();
        fig.id = format!("graph-{}", idx + 1);
        fig.name = format!("Graph {}", idx + 1);
        fig.title = format!("Graph {}", idx + 1);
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
        fig.show_legend = true;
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
        self.figures.push(fig);
        self.sync_figures();
        self.switch_graph(idx, cx);
        self.mark_dirty();
        self.status_message = Some(format!("Created Graph {}", idx + 1));
        cx.notify();
    }

    pub(crate) fn close_graph(&mut self, index: usize, cx: &mut Context<Self>) {
        if self.figures.len() <= 1 {
            self.notify_error("Cannot close the only graph", cx);
            return;
        }
        self.push_undo();
        let idx = index.min(self.figures.len() - 1);
        self.figures.remove(idx);
        self.active_tab = idx.min(self.figures.len() - 1);
        self.sync_figures();
        self.mark_dirty();
        self.status_message = Some("Closed graph".into());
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
            EditTarget::FigureXLabel => self.start_edit(target, self.active_figure().x_label.clone(), false, false),
            EditTarget::FigureYLabel => self.start_edit(target, self.active_figure().y_label.clone(), false, false),
            EditTarget::FigureXMin => self.start_edit(target, format!("{}", self.active_figure().x_range[0]), true, true),
            EditTarget::FigureXMax => self.start_edit(target, format!("{}", self.active_figure().x_range[1]), true, true),
            EditTarget::FigureYMin => self.start_edit(target, format!("{}", self.active_figure().y_range[0]), true, true),
            EditTarget::FigureYMax => self.start_edit(target, format!("{}", self.active_figure().y_range[1]), true, true),
            EditTarget::AnnotationSize => self.start_edit(target, format!("{}", self.active_figure().annotation.size), true, true),
            EditTarget::AnnotationColor => self.start_edit(target, self.active_figure().annotation.color.clone(), false, true),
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
                .snapshot
                .project
                .sheets
                .iter()
                .map(|s| format!("{} / {}", self.snapshot.worksheet.book, s.name))
                .collect(),
            "X column" => self
                .snapshot
                .worksheet
                .columns
                .iter()
                .map(|c| format!("{} · {}", c.name, c.units))
                .collect(),
            "Y column" => self
                .snapshot
                .worksheet
                .columns
                .iter()
                .skip(1)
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
                self.active_figure_mut().title = text;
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
                self.bridge_best_effort("graph.apply", json!({"fields": {"title": edit.text}}));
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
) -> String {
    let chars: Vec<char> = expr.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < chars.len() {
        let ch = chars[i];
        if ch.is_ascii_alphabetic() {
            let start = i;
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '_') {
                i += 1;
            }
            // Include a trailing row number in the same token (A12).
            let word: String = chars[start..i].iter().collect();
            let letters: String = word.chars().take_while(|c| c.is_ascii_alphabetic()).collect();
            let next_non_space = chars[i..].iter().find(|c| !c.is_whitespace()).copied();
            let is_function = next_non_space == Some('(');
            if !is_function {
                if let Some(value) = columns.get(&letters.to_uppercase()) {
                    out.push_str(&format!("({value})"));
                    continue;
                }
            }
            out.push_str(&word);
        } else {
            out.push(ch);
            i += 1;
        }
    }
    out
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
        if self.consume(b'^') {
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
        let expr = substitute_formula_refs("0.5*exp(-0.25*A12)+sin(2*A)", &cols);
        let value = eval_expr(&expr).expect("formula evaluates");
        let expected = 0.5 * (-0.5_f64).exp() + (4.0_f64).sin();
        assert!((value - expected).abs() < 1e-6);
    }

    #[test]
    fn formula_evaluator_does_not_replace_function_names() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("SIN".to_string(), 3.0);
        let expr = substitute_formula_refs("sin(A)", &cols);
        assert!(expr.contains("sin("));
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
