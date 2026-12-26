//! Console, timeline, modal and inline-edit interaction handlers.

use gpui::{Context, Window};
use gm_bridge::Plot;
use serde_json::{Value, json};

use crate::{
    Act, COLOR_PRESETS, ColorPickerState, ColorTarget, EditTarget, FontPickerState, FormAction,
    FormField, GraphMatrixApp, InfoModal, MarkerPickerState, Modal, ModalForm, PickerAction,
    PickerModal, Workspace,
};
use crate::actions::{normalize_hex_color, palette_items};

impl GraphMatrixApp {
    // ------------------------------------------------------------------
    // Console
    // ------------------------------------------------------------------
    pub(crate) fn clear_console(&mut self, cx: &mut Context<Self>) {
        self.snapshot.console.transcript.clear();
        self.snapshot.console.history.clear();
        self.status_message = Some("Console cleared".into());
        cx.notify();
    }

    pub(crate) fn copy_console_transcript(&mut self, cx: &mut Context<Self>) {
        let mut lines = Vec::new();
        for block in &self.snapshot.console.transcript {
            match block {
                gm_bridge::ConsoleBlock::Command { lines: l, .. } => {
                    lines.push(format!(">>> {}", l.join("\n")))
                }
                gm_bridge::ConsoleBlock::Success { text } => lines.push(format!("✓ {text}")),
                gm_bridge::ConsoleBlock::Comment { text } => lines.push(format!(">>> {text}")),
                gm_bridge::ConsoleBlock::OutputCard { rows, .. } => {
                    for row in rows {
                        lines.push(row.join("\t"));
                    }
                }
                gm_bridge::ConsoleBlock::Blank => {}
            }
        }
        self.clipboard = lines.join("\n");
        self.status_message = Some("Console transcript copied".into());
        cx.notify();
    }

    pub(crate) fn begin_console_input(&mut self) {
        self.begin_edit_target(EditTarget::ConsoleInput);
    }

    pub(crate) fn run_console(&mut self, cx: &mut Context<Self>) {
        let code = self.snapshot.console.input.clone();
        if code.trim().is_empty() {
            self.status_message = Some("Console input is empty".into());
            cx.notify();
            return;
        }
        let result = self.rpc("console.run", json!({"code": code}));
        let (stdout, stderr, error, result_repr, elapsed) = match result {
            Ok(value) => (
                value.get("stdout").and_then(Value::as_str).unwrap_or("").to_string(),
                value.get("stderr").and_then(Value::as_str).unwrap_or("").to_string(),
                value.get("error").and_then(Value::as_str).map(str::to_string),
                value.get("result").and_then(Value::as_str).map(str::to_string),
                value.get("elapsed_ms").and_then(Value::as_f64).unwrap_or(0.0),
            ),
            Err(err) => (String::new(), String::new(), Some(err), None, 0.0),
        };
        let lines: Vec<String> = code.lines().map(str::to_string).collect();
        self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Command {
            lines,
            cont: false,
        });
        if let Some(err) = &error {
            self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Success {
                text: format!("✗ {err}"),
            });
        } else if let Some(repr) = &result_repr {
            self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Command {
                lines: vec![repr.clone()],
                cont: false,
            });
        }
        if !stdout.trim().is_empty() {
            let out_lines: Vec<String> = stdout.lines().map(str::to_string).collect();
            self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Command {
                lines: out_lines,
                cont: false,
            });
        }
        if !stderr.trim().is_empty() {
            let err_lines: Vec<String> = stderr.lines().map(str::to_string).collect();
            self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Comment {
                text: err_lines.join("\n"),
            });
        }
        if error.is_none() && result_repr.is_none() && stdout.trim().is_empty() {
            self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Success {
                text: format!("Ran in {elapsed:.1} ms"),
            });
        }
        self.snapshot.console.history.insert(
            0,
            gm_bridge::HistoryEntry { command: code.clone() },
        );
        if self.snapshot.console.history.len() > 24 {
            self.snapshot.console.history.truncate(24);
        }
        self.snapshot.console.last_run_ms = format!("{elapsed:.0} ms");
        self.snapshot.console.session.last_run = format!("{elapsed:.0} ms");
        self.snapshot.console.last_run_points = format!("{} pts", self.snapshot.worksheet.rows.len());
        if let Ok(result) = self.rpc("console.variables", json!({})) {
            if let Some(vars) = result.get("variables").and_then(Value::as_array) {
                self.snapshot.console.session.variables = vars
                    .iter()
                    .map(|v| gm_bridge::Variable {
                        name: v.get("name").and_then(Value::as_str).unwrap_or("").to_string(),
                        value_type: v.get("type").and_then(Value::as_str).unwrap_or("").to_string(),
                    })
                    .collect();
            }
        }
        self.snapshot.console.input.clear();
        self.update_console_suggestions();
        self.status_message = Some(match error {
            Some(err) => format!("Console error: {err}"),
            None => format!("Console ran in {elapsed:.1} ms"),
        });
        cx.notify();
    }

    pub(crate) fn stop_console(&mut self, cx: &mut Context<Self>) {
        self.bridge_best_effort("console.interrupt", json!({}));
        self.status_message = Some("Console interrupted".into());
        cx.notify();
    }

    pub(crate) fn run_console_history(&mut self, index: usize, cx: &mut Context<Self>) {
        if let Some(entry) = self.snapshot.console.history.get(index).cloned() {
            self.snapshot.console.input = entry.command;
            self.update_console_suggestions();
            self.run_console(cx);
        }
    }

    pub(crate) fn select_console_script(&mut self, index: usize, cx: &mut Context<Self>) {
        if let Some(card) = self.snapshot.console.scripts.get(index).cloned() {
            self.push_undo();
            for (i, s) in self.snapshot.console.scripts.iter_mut().enumerate() {
                s.active = i == index;
            }
            self.selected_script = Some(index);
            self.bridge_best_effort(
                "console.run_script",
                json!({ "path": format!("{}/{}", self.snapshot.console.script_folder, card.name) }),
            );
            if card.kind == "macro" {
                self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Command {
                    lines: vec![format!("# macro: {}", card.name)],
                    cont: false,
                });
                self.snapshot.console.transcript.push(gm_bridge::ConsoleBlock::Success {
                    text: format!("Macro “{}” executed", card.name),
                });
                self.status_message = Some(format!("Ran macro {}", card.name));
            } else {
                let code = format!(
                    "exec(open('{}/{}').read())",
                    self.snapshot.console.script_folder, card.name
                );
                self.snapshot.console.input = code;
                self.run_console(cx);
            }
        }
    }

    pub(crate) fn open_save_macro_modal(&mut self) {
        self.modal = Some(Modal::Form(ModalForm {
            title: "Save macro".into(),
            intro: "Name the recorded macro; it will be saved as a runnable script.".into(),
            fields: vec![
                FormField {
                    label: "Macro name".into(),
                    value: "macro".into(),
                    mono: false,
                },
                FormField {
                    label: "Script path".into(),
                    value: "macro.py".into(),
                    mono: true,
                },
            ],
            active: 0,
            action: FormAction::SaveMacro,
            result: None,
        }));
    }

    pub(crate) fn run_selected_macro(&mut self, cx: &mut Context<Self>) {
        if let Some(idx) = self.selected_script {
            self.select_console_script(idx, cx);
        } else if let Some(first) = self
            .snapshot
            .console
            .scripts
            .iter()
            .position(|s| s.playable || s.kind == "macro")
        {
            self.select_console_script(first, cx);
        } else {
            self.notify_error("No macro or script selected", cx);
        }
    }

    pub(crate) fn toggle_macro_recording(&mut self, cx: &mut Context<Self>) {
        let recording = self.snapshot.console.session.recorder_state.contains("REC");
        if recording {
            self.bridge_best_effort("macro.stop", json!({}));
            self.snapshot.console.session.recorder_state = "IDLE".into();
            self.status_message = Some("Macro recording stopped".into());
        } else {
            self.bridge_best_effort("macro.record", json!({}));
            self.snapshot.console.session.recorder_state = "REC".into();
            self.status_message = Some("Macro recording started".into());
        }
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Timeline
    // ------------------------------------------------------------------
    pub(crate) fn goto_timeline_step(&mut self, number: &str, cx: &mut Context<Self>) {
        self.timeline_selected = number.to_string();
        let _ = self.rpc("timeline.goto", json!({"step": number}));
        let mut selected_step = None;
        for step in self.snapshot.timeline.steps.iter_mut() {
            if step.number == number {
                step.state = "current".into();
                step.tag = "CURRENT".into();
                selected_step = Some(step.clone());
            } else if step.state == "current" {
                step.state = "past".into();
                if step.tag == "CURRENT" {
                    step.tag = String::new();
                }
            }
        }
        for step in self.snapshot.timeline.side_steps.iter_mut() {
            if step.number == number {
                step.state = "current".into();
                step.tag = "CURRENT".into();
                selected_step = Some(step.clone());
            } else if step.state == "current" {
                step.state = "side".into();
                if step.tag == "CURRENT" {
                    step.tag = "SIDE BRANCH".into();
                }
            }
        }
        if let Some(step) = selected_step {
            let parsed_num = step
                .number
                .chars()
                .filter(|c| c.is_ascii_digit())
                .collect::<String>()
                .parse::<u32>()
                .unwrap_or(0);
            let branch = self.snapshot.timeline.branch.clone();
            let details = &mut self.snapshot.timeline.selected;
            details.number = parsed_num;
            details.title = step.title.clone();
            details.time = format!("Current state · {}", step.time);
            details.icon = step.icon.clone();
            details.badges = vec!["CURRENT".into(), "UNDOABLE".into()];
            details.rows = vec![
                gm_bridge::PropertyRow {
                    label: "Step".into(),
                    value: step.number.clone(),
                    mono: true,
                },
                gm_bridge::PropertyRow {
                    label: "Command".into(),
                    value: step.title.clone(),
                    mono: false,
                },
                gm_bridge::PropertyRow {
                    label: "Branch".into(),
                    value: branch,
                    mono: false,
                },
                gm_bridge::PropertyRow {
                    label: "Time".into(),
                    value: step.time.clone(),
                    mono: true,
                },
            ];
            details.affects = vec![gm_bridge::UsedBy {
                title: step.title.clone(),
                subtitle: step.subtitle.clone(),
                icon: step.icon.clone(),
                tone: "accent".into(),
            }];
            details.note = format!(
                "Restoring rewinds the project to step {}; future steps remain on their branch.",
                step.number
            );
            details.undo_snippet = format!(
                "# undo step {}\napi.project.undo_to({})\n",
                step.number, step.number
            );
            self.status_message = Some(format!("Jumped to step {}", step.number));
        } else {
            self.status_message = Some(format!("Step {number} selected"));
        }
        cx.notify();
    }

    pub(crate) fn open_create_version_modal(&mut self) {
        let name = format!("v1.{}", self.snapshot.timeline.versions.len() + 4);
        self.modal = Some(Modal::Form(ModalForm {
            title: "Create version".into(),
            intro: "Name this checkpoint; it can be restored from the timeline.".into(),
            fields: vec![FormField {
                label: "Version name".into(),
                value: name,
                mono: false,
            }],
            active: 0,
            action: FormAction::CreateVersion,
            result: None,
        }));
    }

    pub(crate) fn create_version(&mut self, name: &str, cx: &mut Context<Self>) {
        let step = self
            .timeline_selected
            .parse::<u32>()
            .unwrap_or(self.snapshot.timeline.selected.number);
        let name = name.trim();
        if name.is_empty() {
            self.notify_error("Version name cannot be empty", cx);
            return;
        }
        self.push_undo();
        let _ = self.rpc("versions.create", json!({"name": name, "step": step}));
        for v in self.snapshot.timeline.versions.iter_mut() {
            v.current = false;
        }
        self.snapshot.timeline.versions.insert(
            0,
            gm_bridge::Version {
                name: name.to_string(),
                when: format!("Just now · step {step}"),
                step,
                current: true,
            },
        );
        self.snapshot.timeline.versions_badge =
            format!("{} named versions", self.snapshot.timeline.versions.len());
        self.status_message = Some(format!("Version created · {name}"));
        cx.notify();
    }

    pub(crate) fn restore_version(&mut self, name: &str, cx: &mut Context<Self>) {
        let _ = self.rpc("versions.restore", json!({"name": name}));
        for v in self.snapshot.timeline.versions.iter_mut() {
            v.current = v.name == name;
        }
        self.status_message = Some(format!("Restored version {name}"));
        cx.notify();
    }

    pub(crate) fn restore_timeline_selected(&mut self, cx: &mut Context<Self>) {
        let step = self.snapshot.timeline.selected.number.to_string();
        self.goto_timeline_step(&step, cx);
        self.status_message = Some(format!("Restored to step {step}"));
        cx.notify();
    }

    pub(crate) fn copy_timeline_snippet(&mut self, cx: &mut Context<Self>) {
        let snippet = if self.snapshot.timeline.selected.undo_snippet.is_empty() {
            format!(
                "# undo step {}\napi.project.undo_to({})\n",
                self.snapshot.timeline.selected.number, self.snapshot.timeline.selected.number
            )
        } else {
            self.snapshot.timeline.selected.undo_snippet.clone()
        };
        self.clipboard = snippet;
        self.status_message = Some("Undo snippet copied".into());
        cx.notify();
    }

    pub(crate) fn show_timeline_compare(&mut self) {
        let tl = &self.snapshot.timeline;
        let mut lines = vec![
            format!(
                "Branch {} vs {} ({})",
                tl.branch, tl.side_label, tl.side_detail
            ),
            String::new(),
        ];
        lines.push("MAIN BRANCH".into());
        for step in tl.steps.iter().rev().take(5) {
            lines.push(format!("  {} · {} · {}", step.number, step.title, step.time));
        }
        lines.push(String::new());
        lines.push(tl.side_label.clone());
        for step in &tl.side_steps {
            lines.push(format!("  {} · {} · {}", step.number, step.title, step.time));
        }
        lines.push(String::new());
        lines.push(format!("Current selection: step {}", tl.selected.number));
        self.modal = Some(Modal::Info(InfoModal {
            title: "Compare branches".into(),
            lines,
        }));
    }

    pub(crate) fn switch_timeline_branch(&mut self, cx: &mut Context<Self>) {
        let options = vec![
            self.snapshot.timeline.branch.clone(),
            self.snapshot.timeline.side_label.clone(),
        ];
        self.modal = Some(Modal::Picker(PickerModal {
            title: "Branch".into(),
            options,
            current: 0,
            action: PickerAction::Branch,
        }));
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Modal + inline key handling
    // ------------------------------------------------------------------
    pub(crate) fn filtered_palette_items(&self, query: &str) -> Vec<crate::actions::PaletteItem> {
        let q = query.trim().to_lowercase();
        palette_items()
            .into_iter()
            .filter(|item| q.is_empty() || item.label.to_lowercase().contains(&q))
            .collect()
    }

    pub(crate) fn dispatch_modal_click(&mut self, id: &str, cx: &mut Context<Self>) {
        if let Some(rest) = id.strip_prefix("palette.item:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let query = match &self.modal {
                    Some(Modal::Palette(p)) => p.query.clone(),
                    _ => return,
                };
                let items = self.filtered_palette_items(&query);
                if let Some(item) = items.get(idx) {
                    let act = item.act;
                    self.modal = None;
                    self.apply_act(act, cx);
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("picker.item:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let Some(Modal::Picker(p)) = self.modal.clone() else {
                    return;
                };
                if let Some(choice) = p.options.get(idx).cloned() {
                    self.handle_picker_choice(p.action, choice, idx, cx);
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("form.field:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(Modal::Form(f)) = self.modal.as_mut() {
                    f.active = idx.min(f.fields.len().saturating_sub(1));
                } else if let Some(Modal::Preferences(p)) = self.modal.as_mut() {
                    p.active_field = idx.min(p.fields.len().saturating_sub(1));
                    p.active_toggle = None;
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.toggle:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.toggle_pref(idx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.field:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(Modal::Preferences(p)) = self.modal.as_mut() {
                    p.active_field = idx;
                    p.active_toggle = None;
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.cycle:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(Modal::Preferences(p)) = self.modal.as_mut() {
                    if let Some(field) = p.fields.get_mut(idx) {
                        let options = ["classic-dark", "classic-light", "dark", "light"];
                        let cur = options.iter().position(|o| *o == field.value).unwrap_or(0);
                        field.value = options[(cur + 1) % options.len()].to_string();
                    }
                }
            }
            return;
        }
        match id {
            "modal.cancel" => self.modal = None,
            "modal.submit" => self.submit_current_modal(cx),
            "modal.confirm" => {
                if let Some(Modal::Confirm(c)) = self.modal.clone() {
                    self.confirm_action(c.action, cx);
                }
            }
            "export.choose" => {
                self.export_open = false;
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Export destination".into(),
                    intro: "Enter the file path for the exported figure.".into(),
                    fields: vec![FormField {
                        label: "Path".into(),
                        value: self.snapshot.export.save_to.clone(),
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::ExportDestination,
                    result: None,
                }));
            }
            _ => {}
        }
        cx.notify();
    }

    pub(crate) fn submit_current_modal(&mut self, cx: &mut Context<Self>) {
        let Some(modal) = self.modal.clone() else {
            return;
        };
        match modal {
            Modal::Preferences(_) => self.save_preferences(cx),
            Modal::Palette(p) => {
                let items = self.filtered_palette_items(&p.query);
                if let Some(item) = items.get(p.selected.min(items.len().saturating_sub(1))) {
                    let act = item.act;
                    self.modal = None;
                    self.apply_act(act, cx);
                }
            }
            Modal::Picker(p) => {
                let idx = p.current.min(p.options.len().saturating_sub(1));
                if let Some(choice) = p.options.get(idx).cloned() {
                    self.handle_picker_choice(p.action, choice, idx, cx);
                }
            }
            Modal::Confirm(c) => self.confirm_action(c.action, cx),
            Modal::Info(_) => self.modal = None,
            Modal::Form(form) => {
                let values: Vec<String> = form.fields.iter().map(|f| f.value.clone()).collect();
                match form.action {
                    FormAction::OpenProject => {
                        self.modal = None;
                        self.open_project_path(values.first().map(String::as_str).unwrap_or(""), cx);
                    }
                    FormAction::SaveAs => {
                        self.modal = None;
                        self.save_project_to(values.first().map(String::as_str), cx);
                    }
                    FormAction::ImportData => {
                        self.modal = None;
                        self.run_import(values.first().map(String::as_str).unwrap_or(""), cx);
                    }
                    FormAction::ExportTable => {
                        let path = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.write_analysis_table(&path, cx);
                    }
                    FormAction::ExportWorksheetCsv => {
                        let path = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.write_worksheet_csv(&path, cx);
                    }
                    FormAction::ExportDestination => {
                        let path = values
                            .first()
                            .cloned()
                            .unwrap_or_else(|| self.snapshot.export.save_to.clone());
                        self.snapshot.export.save_to = path;
                        self.export_open = true;
                        self.modal = None;
                    }
                    FormAction::ExportAll => {
                        self.modal = None;
                        self.export_all_graphs(cx);
                    }
                    FormAction::SaveMacro => {
                        let name = values.first().cloned().unwrap_or_else(|| "macro".into());
                        let path = values.get(1).cloned().unwrap_or_else(|| "macro.py".into());
                        let _ = self.rpc(
                            "macro.save",
                            json!({"name": name, "path": path, "commands": []}),
                        );
                        self.snapshot.console.scripts.push(gm_bridge::ScriptCard {
                            name: name.clone(),
                            meta: "macro · saved".into(),
                            kind: "macro".into(),
                            active: false,
                            playable: true,
                        });
                        self.modal = None;
                        self.status_message = Some(format!("Saved macro {name} → {path}"));
                    }
                    FormAction::TemplateSave => {
                        let name = values.first().cloned().unwrap_or_default();
                        let path = values.get(1).cloned().unwrap_or_else(|| "style.gmtemplate".into());
                        match self.rpc("template.save", json!({"name": name, "path": path})) {
                            Ok(_) => self.status_message = Some(format!("Saved style template → {path}")),
                            Err(_) => {
                                let content = format!(
                                    "# GraphMatrix style template\nname: {name}\ngraph_type: {}\njournal: {}\nx_label: {}\ny_label: {}\n",
                                    self.active_figure().graph_type,
                                    self.active_figure().journal,
                                    self.active_figure().x_label,
                                    self.active_figure().y_label
                                );
                                match std::fs::write(&path, content) {
                                    Ok(()) => self.status_message = Some(format!("Saved style template → {path}")),
                                    Err(err) => self.notify_error(format!("Template save failed: {err}"), cx),
                                }
                            }
                        }
                        self.modal = None;
                    }
                    FormAction::TemplateApply => {
                        let path = values.first().cloned().unwrap_or_default();
                        match self.rpc("template.apply", json!({"path": path})) {
                            Ok(_) => self.status_message = Some(format!("Applied style template {path}")),
                            Err(err) => self.notify_error(format!("Apply template failed: {err}"), cx),
                        }
                        self.modal = None;
                    }
                    FormAction::Digitize => {
                        let path = values.first().cloned().unwrap_or_default();
                        let outcome = self.rpc("digitize.run", json!({"path": path}));
                        let message = match outcome {
                            Ok(result) => {
                                let points = result
                                    .get("points")
                                    .and_then(Value::as_array)
                                    .cloned()
                                    .unwrap_or_default();
                                let pts: Vec<[f64; 2]> = points
                                    .iter()
                                    .filter_map(|p| {
                                        let arr = p.as_array()?;
                                        Some([arr.first()?.as_f64()?, arr.get(1)?.as_f64()?])
                                    })
                                    .collect();
                                if pts.len() >= 2 {
                                    self.push_undo();
                                    let fig = self.active_figure_mut();
                                    fig.plots.push(Plot {
                                        name: "Digitized".into(),
                                        style: format!("Line + symbols · {} pts", pts.len()),
                                        style_kind: "line+symbol".into(),
                                        legend: "Digitized".into(),
                                        color: "6B5BE0".into(),
                                        symbol: "circle".into(),
                                        points: pts.clone(),
line_width: 2.0,
                                        symbol_size: 7.0,
                                        line_style: "solid".into(),
                                        hidden: false,
                                        fill: false,
                                    });
                                    fig.legend.push(gm_bridge::LegendEntry {
                                        name: "Digitized".into(),
                                        color: "6B5BE0".into(),
                                        symbol: true,
                                    });
                                    self.mark_dirty();
                                }
                                format!("Digitized {} points from {}", pts.len(), path)
                            }
                            Err(err) => format!("Digitize failed: {err}"),
                        };
                        if let Some(Modal::Form(f)) = self.modal.as_mut() {
                            f.result = Some(message.clone());
                        }
                        self.status_message = Some(message);
                    }
                    FormAction::LiveStart => {
                        let source = values.first().cloned().unwrap_or_default();
                        let target = values.get(1).cloned().unwrap_or_default();
                        let hz = values
                            .get(2)
                            .and_then(|v| v.parse::<f64>().ok())
                            .unwrap_or(2.0);
                        let rows = values
                            .get(3)
                            .and_then(|v| v.parse::<u32>().ok())
                            .unwrap_or(100);
                        let result = self.rpc(
                            "live.start",
                            json!({"source": source, "target": target, "hz": hz, "rows": rows}),
                        );
                        let live = &mut self.snapshot.project.live;
                        live.source = source.clone();
                        live.target = format!("{} · {hz} Hz · {rows} rows", target);
                        live.live = true;
                        live.detail = "live feed".into();
                        self.modal = None;
                        self.status_message = Some(match result {
                            Ok(_) => format!("Live feed started · {source}"),
                            Err(err) => format!("Live feed started locally · {err}"),
                        });
                    }
                    FormAction::BatchImport => {
                        let files: Vec<String> = values
                            .first()
                            .cloned()
                            .unwrap_or_default()
                            .split([',', '\n'])
                            .map(str::trim)
                            .filter(|s| !s.is_empty())
                            .map(str::to_string)
                            .collect();
                        let outcome = self.rpc("batch.import", json!({"files": files}));
                        let message = match outcome {
                            Ok(result) => format!(
                                "Batch import · {} of {} files imported",
                                result.get("imported").and_then(Value::as_u64).unwrap_or(0),
                                files.len()
                            ),
                            Err(err) => format!("Batch import failed: {err}"),
                        };
                        if let Some(Modal::Form(f)) = self.modal.as_mut() {
                            f.result = Some(message.clone());
                        }
                        self.status_message = Some(message);
                    }
                    FormAction::BatchAnalysis => {
                        let sheets: Vec<String> = values
                            .first()
                            .cloned()
                            .unwrap_or_default()
                            .split(',')
                            .map(str::trim)
                            .filter(|s| !s.is_empty())
                            .map(str::to_string)
                            .collect();
                        let tool = values.get(1).cloned().unwrap_or_else(|| "peaks".into());
                        let outcome = self
                            .rpc("batch.analysis", json!({"sheets": sheets, "tool": tool}));
                        let message = match outcome {
                            Ok(result) => {
                                let count = result
                                    .get("results")
                                    .and_then(Value::as_array)
                                    .map(|a| a.len())
                                    .unwrap_or(0);
                                format!("Batch analysis · {count} sheet(s) processed with {tool}")
                            }
                            Err(err) => format!("Batch analysis failed: {err}"),
                        };
                        if let Some(Modal::Form(f)) = self.modal.as_mut() {
                            f.result = Some(message.clone());
                        }
                        self.status_message = Some(message);
                    }
                    FormAction::CreateVersion => {
                        let name = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.create_version(&name, cx);
                    }
                    FormAction::RenameObject => {
                        let name = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.rename_selected(&name, cx);
                    }
                    FormAction::AddPlot => {
                        self.modal = None;
                        self.add_plot_from_form(&values, cx);
                    }
                    FormAction::NewProjectName => {
                        self.modal = None;
                        self.new_project(cx);
                    }
                    FormAction::ColumnName => {
                        let name = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.worksheet_apply_column_field("name", &name, cx);
                    }
                    FormAction::ColumnUnits => {
                        let units = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.worksheet_apply_column_field("units", &units, cx);
                    }
                    FormAction::ColumnComment => {
                        let comment = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.worksheet_apply_column_field("comment", &comment, cx);
                    }
                    FormAction::ColumnType => {
                        let value = values.first().cloned().unwrap_or_else(|| "Y".into());
                        self.modal = None;
                        let t = match value.trim().to_lowercase().as_str() {
                            "x" => "x",
                            "text" | "label" => "text",
                            "-" | "disregard" => "-",
                            _ => "y",
                        };
                        self.worksheet_apply_column_field("col_type", t, cx);
                    }
                    FormAction::ColumnDecimals => {
                        let value = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.worksheet_apply_column_field("decimals", &value, cx);
                    }
                    FormAction::ColumnFormula => {
                        let expr = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.worksheet_apply_formula(&expr, cx);
                    }
                    FormAction::ColumnFill => {
                        let start = values.first().cloned().unwrap_or_else(|| "0".into());
                        let stop = values.get(1).cloned().unwrap_or_else(|| "10".into());
                        let count = values.get(2).and_then(|v| v.parse::<usize>().ok());
                        self.modal = None;
                        self.worksheet_fill_values(&start, &stop, count, cx);
                    }
                    FormAction::ColumnFillFormula => {
                        let first = values.first().cloned().unwrap_or_else(|| "0".into());
                        let last = values.get(1).cloned().unwrap_or_else(|| "10".into());
                        let step = values.get(2).cloned().unwrap_or_else(|| "1".into());
                        let formula = values.get(3).cloned().unwrap_or_else(|| "x".into());
                        self.modal = None;
                        self.worksheet_fill_formula(&first, &last, &step, &formula, cx);
                    }
                    FormAction::InsertColumnNamed => {
                        let name = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.worksheet_insert_named_column(&name, cx);
                    }
                    FormAction::InsertRowsCount => {
                        let count = values
                            .first()
                            .and_then(|v| v.parse::<u32>().ok())
                            .unwrap_or(1)
                            .max(1);
                        self.modal = None;
                        self.worksheet_insert_rows(count, cx);
                    }
                    FormAction::AddHRefLine | FormAction::AddVRefLine => {
                        let axis = if matches!(form.action, FormAction::AddHRefLine) {
                            "h"
                        } else {
                            "v"
                        };
                        let value = values
                            .first()
                            .and_then(|v| v.trim().parse::<f64>().ok());
                        let Some(value) = value else {
                            if let Some(Modal::Form(f)) = self.modal.as_mut() {
                                f.result = Some("Enter a valid numeric value".into());
                            }
                            return;
                        };
                        let label = values.get(1).cloned().unwrap_or_default();
                        self.modal = None;
                        self.add_refline_with(axis, value, &label, cx);
                    }
                }
            }
        }
        cx.notify();
    }

    pub(crate) fn handle_modal_key(
        &mut self,
        key: &str,
        mods: gpui::Modifiers,
        ch: Option<&str>,
        cx: &mut Context<Self>,
    ) -> bool {
        let Some(modal) = self.modal.clone() else {
            return false;
        };
        match modal {
            Modal::Palette(mut p) => {
                let items = self.filtered_palette_items(&p.query);
                match key {
                    "escape" => {
                        self.modal = None;
                        return true;
                    }
                    "enter" => {
                        if let Some(item) = items.get(p.selected.min(items.len().saturating_sub(1))) {
                            let act = item.act;
                            self.modal = None;
                            self.apply_act(act, cx);
                        }
                        return true;
                    }
                    "up" => {
                        if !items.is_empty() {
                            p.selected = if p.selected == 0 {
                                items.len() - 1
                            } else {
                                p.selected - 1
                            };
                        }
                    }
                    "down" => {
                        if !items.is_empty() {
                            p.selected = (p.selected + 1) % items.len();
                        }
                    }
                    "backspace" => {
                        p.query.pop();
                        p.selected = 0;
                    }
                    "space" => {
                        p.query.push(' ');
                        p.selected = 0;
                    }
                    _ => {
                        if !mods.control && !mods.alt {
                            let text = ch.map(str::to_string).or_else(|| {
                                if key.chars().count() == 1 {
                                    Some(key.to_string())
                                } else {
                                    None
                                }
                            });
                            if let Some(text) = text {
                                p.query.push_str(&text);
                                p.selected = 0;
                            }
                        }
                    }
                }
                if let Some(Modal::Palette(slot)) = self.modal.as_mut() {
                    *slot = p;
                }
                cx.notify();
                true
            }
            Modal::Picker(mut p) => {
                match key {
                    "escape" => {
                        self.modal = None;
                        return true;
                    }
                    "enter" => {
                        let idx = p.current.min(p.options.len().saturating_sub(1));
                        if let Some(choice) = p.options.get(idx).cloned() {
                            self.handle_picker_choice(p.action, choice, idx, cx);
                        }
                        return true;
                    }
                    "up" | "left" => {
                        if !p.options.is_empty() {
                            p.current = if p.current == 0 {
                                p.options.len() - 1
                            } else {
                                p.current - 1
                            };
                        }
                    }
                    "down" | "right" => {
                        if !p.options.is_empty() {
                            p.current = (p.current + 1) % p.options.len();
                        }
                    }
                    _ => {}
                }
                if let Some(Modal::Picker(slot)) = self.modal.as_mut() {
                    *slot = p;
                }
                cx.notify();
                true
            }
            Modal::Confirm(_) => {
                match key {
                    "escape" => self.modal = None,
                    "enter" => self.submit_current_modal(cx),
                    _ => {}
                }
                cx.notify();
                true
            }
            Modal::Info(_) => {
                if matches!(key, "escape" | "enter" | "space") {
                    self.modal = None;
                    cx.notify();
                }
                true
            }
            Modal::Form(mut form) => {
                match key {
                    "escape" => self.modal = None,
                    "enter" => self.submit_current_modal(cx),
                    "tab" => {
                        if !form.fields.is_empty() {
                            form.active = if mods.shift {
                                if form.active == 0 {
                                    form.fields.len() - 1
                                } else {
                                    form.active - 1
                                }
                            } else {
                                (form.active + 1) % form.fields.len()
                            };
                        }
                    }
                    "up" => {
                        if !form.fields.is_empty() {
                            form.active = if form.active == 0 {
                                form.fields.len() - 1
                            } else {
                                form.active - 1
                            };
                        }
                    }
                    "down" => {
                        if !form.fields.is_empty() {
                            form.active = (form.active + 1) % form.fields.len();
                        }
                    }
                    "backspace" => {
                        if let Some(field) = form.fields.get_mut(form.active) {
                            field.value.pop();
                        }
                    }
                    "space" => {
                        if let Some(field) = form.fields.get_mut(form.active) {
                            field.value.push(' ');
                        }
                    }
                    _ => {
                        if !mods.control && !mods.alt {
                            let text = ch.map(str::to_string).or_else(|| {
                                if key.chars().count() == 1 {
                                    Some(key.to_string())
                                } else {
                                    None
                                }
                            });
                            if let Some(text) = text {
                                if let Some(field) = form.fields.get_mut(form.active) {
                                    field.value.push_str(&text);
                                }
                            }
                        }
                    }
                }
                if !matches!(key, "enter" | "escape") {
                    if let Some(Modal::Form(slot)) = self.modal.as_mut() {
                        *slot = form;
                    }
                }
                cx.notify();
                true
            }
            Modal::Preferences(mut p) => {
                match key {
                    "escape" => self.modal = None,
                    "enter" => self.save_preferences(cx),
                    "tab" => {
                        if let Some(idx) = p.active_toggle {
                            if idx + 1 < p.toggles.len() {
                                p.active_toggle = Some(idx + 1);
                            } else {
                                p.active_toggle = None;
                                p.active_field = 0;
                            }
                        } else if p.active_field + 1 < p.fields.len()
                            && !(p.active_field + 1 == 3 && !self.prefs.autosave)
                        {
                            p.active_field += 1;
                        } else {
                            p.active_field = 0;
                            p.active_toggle = Some(0);
                        }
                    }
                    "space" => {
                        if let Some(idx) = p.active_toggle {
                            self.toggle_pref(idx);
                            if let Some((_, value)) = p.toggles.get_mut(idx) {
                                *value = match idx {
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
                        } else if let Some(field) = p.fields.get_mut(p.active_field) {
                            field.value.push(' ');
                        }
                    }
                    "backspace" => {
                        if p.active_toggle.is_none() {
                            if let Some(field) = p.fields.get_mut(p.active_field) {
                                field.value.pop();
                            }
                        }
                    }
                    _ => {
                        if p.active_toggle.is_none() && !mods.control && !mods.alt {
                            let text = ch.map(str::to_string).or_else(|| {
                                if key.chars().count() == 1 {
                                    Some(key.to_string())
                                } else {
                                    None
                                }
                            });
                            if let Some(text) = text {
                                if let Some(field) = p.fields.get_mut(p.active_field) {
                                    field.value.push_str(&text);
                                }
                            }
                        }
                    }
                }
                if !matches!(key, "enter" | "escape") {
                    if let Some(Modal::Preferences(slot)) = self.modal.as_mut() {
                        *slot = p;
                    }
                }
                cx.notify();
                true
            }
        }
    }

    pub(crate) fn desired_input_state(&self) -> Option<(String, String)> {
        if let Some(modal) = &self.modal {
            return match modal {
                Modal::Palette(p) => Some(("palette.query".into(), p.query.clone())),
                Modal::Form(f) => f
                    .fields
                    .get(f.active)
                    .map(|field| (format!("form.{}", f.active), field.value.clone())),
                Modal::Preferences(p) if p.active_toggle.is_none() => p
                    .fields
                    .get(p.active_field)
                    .map(|field| (format!("prefs.{}", p.active_field), field.value.clone())),
                _ => None,
            };
        }
        if let Some(picker) = &self.font_picker {
            return Some(("font.query".into(), picker.query.clone()));
        }
        if let Some(picker) = &self.color_picker {
            return Some(("color.hex".into(), picker.hex.clone()));
        }
        if let Some(text) = &self.annotation_editing {
            return Some(("annotation".into(), text.clone()));
        }
        self.editing
            .as_ref()
            .map(|edit| (format!("edit:{:?}", edit.target), edit.text.clone()))
    }

    pub(crate) fn sync_text_input(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if let Some((key, text)) = self.desired_input_state() {
            let key_changed = self.input_key.as_deref() != Some(key.as_str());
            let current = self.text_input.read(cx).value().to_string();
            if key_changed || current != text {
                self.input_key = Some(key);
                self.text_input.update(cx, |state, cx| {
                    state.set_value(text, window, cx);
                });
            }
            let focus_handle = gpui::Focusable::focus_handle(self.text_input.read(cx), cx);
            self.input_active = true;
            if !focus_handle.is_focused(window) {
                self.text_input
                    .update(cx, |state, cx| state.focus(window, cx));
            }
        } else if self.input_active {
            self.input_active = false;
            self.input_key = None;
            window.focus(&self.focus_handle);
        }
    }

    pub(crate) fn commit_annotation_edit(&mut self, cx: &mut Context<Self>) {
        if let Some(buffer) = self.annotation_editing.take() {
            let text = buffer.trim().to_string();
            if !text.is_empty() {
                let fig = self.active_figure_mut();
                fig.annotation.text = text.clone();
                let ann = fig.annotation.clone();
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"annotation": {"text": ann.text, "x": ann.x, "y": ann.y, "size": ann.size, "bold": ann.bold, "leader": ann.leader, "color": ann.color}}}),
                );
                self.mark_dirty();
            }
            self.status_message = Some("Annotation text committed".into());
        }
        cx.notify();
    }

    pub(crate) fn on_text_input_event(
        &mut self,
        event: &gm_ui::TextInputEvent,
        cx: &mut Context<Self>,
    ) {
        match event {
            gm_ui::TextInputEvent::Change => {
                let value = self.text_input.read(cx).value().to_string();
                if let Some(modal) = self.modal.as_mut() {
                    match modal {
                        Modal::Palette(p) => {
                            if p.query != value {
                                p.query = value;
                                p.selected = 0;
                            }
                        }
                        Modal::Form(f) => {
                            if let Some(field) = f.fields.get_mut(f.active) {
                                field.value = value;
                            }
                        }
                        Modal::Preferences(p) => {
                            if p.active_toggle.is_none() {
                                if let Some(field) = p.fields.get_mut(p.active_field) {
                                    field.value = value;
                                }
                            }
                        }
                        _ => {}
                    }
                } else if let Some(picker) = self.font_picker.as_mut() {
                    if picker.query != value {
                        picker.query = value;
                        picker.scroll = 0;
                    }
                } else if let Some(picker) = self.color_picker.as_mut() {
                    if picker.hex != value {
                        picker.hex = value;
                    }
                } else if self.annotation_editing.is_some() {
                    if let Some(buffer) = self.annotation_editing.as_mut() {
                        if *buffer != value {
                            *buffer = value;
                        }
                    }
                } else if self
                    .editing
                    .as_ref()
                    .is_some_and(|edit| edit.text != value)
                {
                    self.set_edit_text(value);
                }
                cx.notify();
            }
            gm_ui::TextInputEvent::PressEnter { .. } => {
                if self.modal.is_some() {
                    self.submit_current_modal(cx);
                } else if self.font_picker.is_some() {
                    self.pick_first_font();
                    cx.notify();
                } else if self.color_picker.is_some() {
                    self.commit_color_picker(cx);
                } else if self.annotation_editing.is_some() {
                    self.commit_annotation_edit(cx);
                } else if self.editing.is_some() {
                    self.handle_inline_key("enter", gpui::Modifiers::default(), None, cx);
                }
            }
            gm_ui::TextInputEvent::Focus | gm_ui::TextInputEvent::Blur => {}
        }
    }

    pub(crate) fn handle_inline_key(
        &mut self,
        key: &str,
        mods: gpui::Modifiers,
        ch: Option<&str>,
        cx: &mut Context<Self>,
    ) -> bool {
        let Some(edit) = self.editing.clone() else {
            return false;
        };
        if mods.control || mods.platform {
            match key {
                "c" => {
                    self.clipboard = edit.text.clone();
                    self.status_message = Some("Copied".into());
                    cx.notify();
                    return true;
                }
                "x" => {
                    self.clipboard = edit.text.clone();
                    self.set_edit_text(String::new());
                    self.status_message = Some("Cut".into());
                    cx.notify();
                    return true;
                }
                "v" => {
                    let mut text = edit.text.clone();
                    text.push_str(&self.clipboard);
                    self.set_edit_text(text);
                    cx.notify();
                    return true;
                }
                _ => {}
            }
        }
        let mut text = edit.text.clone();
        match key {
            "escape" => {
                self.cancel_edit();
                self.status_message = Some("Edit cancelled".into());
                cx.notify();
                return true;
            }
            "enter" | "tab" => {
                self.editing = Some(edit.clone());
                match &edit.target {
                    EditTarget::WorksheetFormula => {
                        self.editing = None;
                        self.worksheet_apply_formula(&text, cx);
                    }
                    EditTarget::WorksheetCell(row, col) => {
                        self.editing = None;
                        let cell = format!(
                            "{}{}",
                            crate::actions::column_letter_pub(*col as usize),
                            row
                        );
                        let _ = self.rpc(
                            "worksheet.set_cells",
                            json!({
                                "a1": cell,
                                "values": [[text.clone()]],
                                "sheet": format!("{}/{}", self.snapshot.worksheet.book, self.snapshot.worksheet.sheet)
                            }),
                        );
                        self.snapshot.worksheet.formula_value = text.clone();
                        self.snapshot.worksheet.formula_text = text.clone();
                        self.refresh_sheet_cache();
                        self.mark_dirty();
                        self.status_message = Some(format!("Updated {cell}"));
                    }
                    EditTarget::ColumnName
                    | EditTarget::ColumnUnits
                    | EditTarget::ColumnDecimals
                    | EditTarget::ColumnComment => {
                        self.editing = None;
                        let field = match edit.target {
                            EditTarget::ColumnName => "name",
                            EditTarget::ColumnUnits => "units",
                            EditTarget::ColumnDecimals => "decimals",
                            _ => "comment",
                        };
                        self.worksheet_apply_column_field(field, &text, cx);
                    }
                    EditTarget::ConsoleInput => {
                        self.editing = None;
                        self.snapshot.console.input = text.clone();
                        self.run_console(cx);
                    }
                    EditTarget::AnalysisParam(i) => {
                        self.editing = None;
                        if edit.numeric && text.trim().parse::<f64>().is_err() {
                            if let Some(field) = self.snapshot.analysis.form.get_mut(*i) {
                                field.value = edit.original.clone();
                            }
                            self.notify_error("Enter a valid number", cx);
                        } else if let Some(field) = self.snapshot.analysis.form.get_mut(*i) {
                            field.value = text.clone();
                        }
                    }
                    _ => {
                        self.editing = None;
                        self.commit_edit(edit.clone(), cx);
                    }
                }
                cx.notify();
                return true;
            }
            "backspace" => {
                text.pop();
                self.set_edit_text(text);
                cx.notify();
                return true;
            }
            "space" => {
                text.push(' ');
                self.set_edit_text(text);
                cx.notify();
                return true;
            }
            _ => {}
        }
        if !mods.control && !mods.alt {
            let addition = ch.map(str::to_string).or_else(|| {
                if key.chars().count() == 1 {
                    Some(key.to_string())
                } else {
                    None
                }
            });
            if let Some(add) = addition {
                if edit.numeric && !add.chars().all(|c| c.is_ascii_digit() || ".+-eE".contains(c)) {
                    return true;
                }
                if !edit.numeric && add.chars().next().map(|c| c.is_control()).unwrap_or(false) {
                    return true;
                }
                text.push_str(&add);
                self.set_edit_text(text);
                cx.notify();
                return true;
            }
        }
        false
    }

    pub(crate) fn handle_ui_action(
        &mut self,
        id: &str,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        self.handle_ui_action_at(id, None, window, cx);
    }

    pub(crate) fn handle_ui_action_at(
        &mut self,
        id: &str,
        click_pos: Option<(f32, f32)>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        window.focus(&self.focus_handle);
        if id == "color.close" {
            self.color_picker = None;
            cx.notify();
            return;
        }
        if id.starts_with("color.") {
            self.handle_color_action(id, cx);
            cx.notify();
            return;
        }
        if id == "font.close" {
            self.font_picker = None;
            cx.notify();
            return;
        }
        if id.starts_with("font.") {
            self.handle_font_action(id, cx);
            cx.notify();
            return;
        }
        if id == "marker.close" {
            self.marker_picker = None;
            cx.notify();
            return;
        }
        if id.starts_with("marker.") {
            self.handle_marker_action(id, cx);
            cx.notify();
            return;
        }
        if id == "ctx.close" {
            self.context_menu = None;
            cx.notify();
            return;
        }
        if id == "quick.close" {
            self.quick_settings = None;
            cx.notify();
            return;
        }
        if id.starts_with("quick.") {
            self.handle_quick_action(id, cx);
            cx.notify();
            return;
        }
        self.context_menu = None;
        if let Some(edit) = self.editing.take() {
            self.commit_edit(edit, cx);
        }
        if id.starts_with("palette.")
            || id.starts_with("picker.")
            || id.starts_with("form.")
            || id.starts_with("prefs.")
            || id.starts_with("modal.")
            || id.starts_with("export.choose")
        {
            self.dispatch_modal_click(id, cx);
            return;
        }
        match id {
            "ws.save" | "fig.save" | "exp.save" | "ana.save" | "con.save" | "tl.save" => {
                self.save_project_to(None, cx);
                return;
            }
            "ws.undo" | "fig.undo" | "exp.undo" | "ana.undo" | "con.undo" | "tl.undo" => {
                self.do_undo(cx);
                return;
            }
            "ws.redo" | "fig.redo" | "exp.redo" | "ana.redo" | "con.redo" | "tl.redo" => {
                self.do_redo(cx);
                return;
            }
            _ => {}
        }
        if let Some(rest) = id.strip_prefix("ws.cell:") {
            let mut parts = rest.split(':');
            if let (Some(r), Some(c)) = (parts.next(), parts.next()) {
                if let (Ok(r), Ok(c)) = (r.parse::<u32>(), c.parse::<u32>()) {
                    self.select_cell(r, c, cx);
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.cell_edit:") {
            let mut parts = rest.split(':');
            if let (Some(r), Some(c)) = (parts.next(), parts.next()) {
                if let (Ok(r), Ok(c)) = (r.parse::<u32>(), c.parse::<u32>()) {
                    self.select_cell(r, c, cx);
                    self.begin_edit_target(EditTarget::WorksheetCell(r, c));
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.tab:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.switch_sheet(idx, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.context_cell:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 4 {
                if let (Ok(row), Ok(col), Ok(x), Ok(y)) = (
                    parts[0].parse::<u32>(),
                    parts[1].parse::<u32>(),
                    parts[2].parse::<f32>(),
                    parts[3].parse::<f32>(),
                ) {
                    self.worksheet_context_cell(row, col, x, y, cx);
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.context_row:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 3 {
                if let (Ok(row), Ok(x), Ok(y)) = (
                    parts[0].parse::<u32>(),
                    parts[1].parse::<f32>(),
                    parts[2].parse::<f32>(),
                ) {
                    self.worksheet_context_row(row, x, y, cx);
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.context_col:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 3 {
                if let (Ok(col), Ok(x), Ok(y)) = (
                    parts[0].parse::<u32>(),
                    parts[1].parse::<f32>(),
                    parts[2].parse::<f32>(),
                ) {
                    self.worksheet_context_col(col, x, y, cx);
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.col_click:") {
            let mut parts = rest.splitn(2, ':');
            if let Some(col) = parts.next().and_then(|v| v.parse::<u32>().ok()) {
                let mode = parts.next().unwrap_or("");
                self.select_column(col, mode, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.row_click:") {
            let mut parts = rest.splitn(2, ':');
            if let Some(row) = parts.next().and_then(|v| v.parse::<u32>().ok()) {
                let mode = parts.next().unwrap_or("");
                self.select_row(row, mode, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.col:") {
            if let Ok(idx) = rest.parse::<u32>() {
                self.select_column(idx, "", cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.field:") {
            match rest {
                "formula" => self.begin_edit_target(EditTarget::WorksheetFormula),
                "name" => self.begin_edit_target(EditTarget::ColumnName),
                "units" => self.begin_edit_target(EditTarget::ColumnUnits),
                "decimals" => self.begin_edit_target(EditTarget::ColumnDecimals),
                "comment" => self.begin_edit_target(EditTarget::ColumnComment),
                "fill_start" => self.begin_edit_target(EditTarget::FillStart),
                "fill_stop" => self.begin_edit_target(EditTarget::FillStop),
                "fill_step" => self.begin_edit_target(EditTarget::FillStep),
                "cell" => {
                    let row = self.snapshot.worksheet.selection.active_row;
                    let col = self.snapshot.worksheet.selection.active_col;
                    self.begin_edit_target(EditTarget::WorksheetCell(row, col));
                }
                _ => {}
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("export.field:") {
            self.export_open = false;
            let target = match rest {
                "width" => EditTarget::ExportWidth,
                "height" => EditTarget::ExportHeight,
                "resolution" => EditTarget::ExportResolution,
                "save_to" => EditTarget::ExportSaveTo,
                _ => return,
            };
            self.begin_edit_target(target);
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.field:") {
            let target = match rest {
                "title" => EditTarget::FigureTitle,
                "subtitle" => EditTarget::FigureSubtitle,
                "x_label" => EditTarget::FigureXLabel,
                "y_label" => EditTarget::FigureYLabel,
                "x_min" => EditTarget::FigureXMin,
                "x_max" => EditTarget::FigureXMax,
                "y_min" => EditTarget::FigureYMin,
                "y_max" => EditTarget::FigureYMax,
                "ann_size" => EditTarget::AnnotationSize,
                "ann_text" => {
                    self.selected_annotation = true;
                    self.selected_plot = None;
                    self.annotation_editing = Some(self.active_figure().annotation.text.clone());
                    self.editing = None;
                    cx.notify();
                    return;
                }
                "ann_color" => {
                    self.open_color_picker(ColorTarget::Annotation, click_pos);
                    cx.notify();
                    return;
                }
                _ => return,
            };
            self.begin_edit_target(target);
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.selected_plot = Some(idx);
                self.selected_annotation = false;
                self.begin_edit_target(EditTarget::PlotLegend(idx));
                self.status_message = Some(format!(
                    "Editing plot {}",
                    self.active_figure()
                        .plots
                        .get(idx)
                        .map(|p| p.legend.clone())
                        .unwrap_or_default()
                ));
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_color:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.open_color_picker(ColorTarget::Plot(idx), click_pos);
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_symbol:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.open_marker_picker(idx, click_pos);
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_fill:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let mut fill = false;
                if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                    plot.fill = !plot.fill;
                    fill = plot.fill;
                }
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Area fill {}",
                    if fill { "on" } else { "off" }
                ));
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_toggle:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                    plot.hidden = !plot.hidden;
                }
                self.mark_dirty();
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.section:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if idx < self.fig_sections.len() {
                    self.fig_sections[idx] = !self.fig_sections[idx];
                }
                cx.notify();
            }
            return;
        }
        if id == "fig.layer_eye" {
            let any_visible = self.active_figure().plots.iter().any(|p| !p.hidden);
            for plot in self.active_figure_mut().plots.iter_mut() {
                plot.hidden = any_visible;
            }
            self.mark_dirty();
            self.status_message = Some(format!(
                "Layer {} {}",
                self.active_figure().layer_name,
                if any_visible { "hidden" } else { "shown" }
            ));
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.refline_value:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.begin_edit_target(EditTarget::RefLineValue(idx));
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.refline_label:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.begin_edit_target(EditTarget::RefLineLabel(idx));
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.refline_delete:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.delete_refline(idx, cx);
            }
            return;
        }
        if id == "fig.title_delete" {
            if self.has_graph() {
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.title.clear();
                fig.show_title = false;
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"title": "", "show_title": false}}),
                );
                self.mark_dirty();
                self.status_message = Some("Title removed".into());
            }
            cx.notify();
            return;
        }
        if id == "fig.subtitle_delete" {
            if self.has_graph() {
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.subtitle.clear();
                fig.show_subtitle = false;
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"subtitle": "", "show_subtitle": false}}),
                );
                self.mark_dirty();
                self.status_message = Some("Subtitle removed".into());
            }
            cx.notify();
            return;
        }
        if id == "fig.legend_reset_pos" {
            if self.has_graph() {
                self.push_undo();
                let fig = self.active_figure_mut();
                fig.legend_x = 486.0;
                fig.legend_y = 88.0;
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"legend_x": 486.0, "legend_y": 88.0}}),
                );
                self.mark_dirty();
                self.status_message = Some("Legend position reset".into());
            }
            cx.notify();
            return;
        }
        if id == "fig.add_plot" {
            self.open_add_plot_modal();
            cx.notify();
            return;
        }
        if id == "fig.add_layer" {
            self.add_layer(cx);
            return;
        }
        if id == "fig.remove_layer" {
            let name = self.active_figure().layer_name.clone();
            let plots = self.active_figure().plots.len();
            self.modal = Some(Modal::Info(InfoModal {
                title: "Layer actions".into(),
                lines: vec![
                    format!("Active layer: {name}"),
                    format!("{plots} plots on this layer"),
                    "Use Add layer (toolbar or inspector +) to create another layer.".into(),
                    "Use the eye icon to show or hide every plot on the layer.".into(),
                ],
            }));
            cx.notify();
            return;
        }
        if id == "fig.ann_copy" {
            self.edit_copy(cx);
            return;
        }
        if id == "fig.ann_delete" {
            self.selected_annotation = true;
            self.selected_plot = None;
            self.delete_selection(cx);
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.tree:") {
            let mut parts = rest.splitn(2, ':');
            if let (Some(kind), Some(label)) = (parts.next(), parts.next()) {
                self.select_explorer_object(kind, label, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.recent:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.apply_act(Act::OpenRecent(idx), cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.field:") {
            match rest {
                "name" => self.open_rename_modal(),
                "filter" => self.begin_edit_target(EditTarget::ExplorerFilter),
                _ => {}
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.sheet:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.switch_sheet(idx, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ana.tool:") {
            self.select_analysis_tool(rest);
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ana.toggle:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(t) = self.snapshot.analysis.toggles.get_mut(idx) {
                    t.on = !t.on;
                    self.status_message = Some(format!(
                        "{} {}",
                        t.label,
                        if t.on { "on" } else { "off" }
                    ));
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ana.form:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let field = self.snapshot.analysis.form.get(idx).cloned();
                if let Some(field) = field {
                    if field.kind == "number" {
                        self.begin_edit_target(EditTarget::AnalysisParam(idx));
                    } else {
                        if let Some(f) = self.snapshot.analysis.form.get(idx) {
                            let field = f.clone();
                            self.cycle_analysis_select_pub(idx, &field);
                        }
                    }
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ana.row:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.snapshot.analysis.results.selected_row = idx;
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ana.curve:") {
            if rest.parse::<usize>().is_ok() {
                let names = self.analysis_curve_names();
                if !names.is_empty() {
                    let current = self.snapshot.analysis.results.curve_selector.clone();
                    let pos = names.iter().position(|n| n == &current).unwrap_or(0);
                    let next = names[(pos + 1) % names.len()].clone();
                    self.snapshot.analysis.results.curve_selector = next;
                    if let Some((_, xs, ys)) = self.selected_analysis_curve() {
                        let points: Vec<[f64; 2]> = xs
                            .iter()
                            .zip(ys.iter())
                            .map(|(x, y)| [*x, *y])
                            .collect();
                        self.snapshot.analysis.results.preview_curve = points.clone();
                        let x_max = xs.iter().cloned().fold(0.0_f64, f64::max).max(1.0);
                        self.snapshot.analysis.results.preview_x_max = x_max;
                        let y_min = ys.iter().cloned().fold(0.0_f64, f64::min).min(-1.0);
                        let y_max = ys.iter().cloned().fold(0.0_f64, f64::max).max(1.0);
                        self.snapshot.analysis.results.preview_y_min = y_min;
                        self.snapshot.analysis.results.preview_y_max = y_max;
                    }
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ana.sheet:") {
            if rest.parse::<usize>().is_ok() {
                let targets = self.analysis_sheet_targets();
                if !targets.is_empty() {
                    let labels: Vec<String> = targets
                        .iter()
                        .map(|(b, s)| format!("{b} / {s}"))
                        .collect();
                    let current = self.snapshot.analysis.results.sheet_selector.clone();
                    let pos = labels.iter().position(|l| l == &current).unwrap_or(0);
                    self.snapshot.analysis.results.sheet_selector =
                        labels[(pos + 1) % labels.len()].clone();
                }
            }
            cx.notify();
            return;
        }
        match id {
            "edit.copy" => self.edit_copy(cx),
            "edit.cut" => self.edit_cut(cx),
            "edit.paste" => self.edit_paste(cx),
            "edit.delete" => self.delete_selection(cx),
            "ws.plot_selected" => self.worksheet_plot_selected_columns(cx),
            "ws.row_insert_above" => {
                let span = self
                    .snapshot
                    .worksheet
                    .selection
                    .row_end
                    .saturating_sub(self.snapshot.worksheet.selection.row_start)
                    + 1;
                self.worksheet_insert_rows(span.max(1), cx);
            }
            "ws.row_insert_below" => {
                let span = self
                    .snapshot
                    .worksheet
                    .selection
                    .row_end
                    .saturating_sub(self.snapshot.worksheet.selection.row_start)
                    + 1;
                self.worksheet_insert_rows_below(span.max(1), cx);
            }
            "ws.row_append" => self.worksheet_append_row(cx),
            "ws.row_insert_many" => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Insert multiple rows".into(),
                    intro: "How many rows should be inserted above the selection?".into(),
                    fields: vec![FormField {
                        label: "Rows".into(),
                        value: "1".into(),
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::InsertRowsCount,
                    result: None,
                }));
            }
            "ws.row_delete" => self.worksheet_delete_selected_rows(cx),
            "ws.col_insert_left" => {
                let idx = self.selected_column_indices().first().copied().unwrap_or(0);
                self.worksheet_insert_column_at(idx, None, cx);
            }
            "ws.col_insert_right" => {
                let idx = self
                    .selected_column_indices()
                    .last()
                    .copied()
                    .map(|i| i + 1)
                    .unwrap_or_else(|| self.snapshot.worksheet.columns.len());
                self.worksheet_insert_column_at(idx, None, cx);
            }
            "ws.col_append" => self.worksheet_append_column(cx),
            "ws.col_insert_named" => {
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Insert column with name".into(),
                    intro: "Name for the new Y column.".into(),
                    fields: vec![FormField {
                        label: "Name".into(),
                        value: "Column".into(),
                        mono: false,
                    }],
                    active: 0,
                    action: FormAction::InsertColumnNamed,
                    result: None,
                }));
            }
            "ws.col_delete" => self.worksheet_delete_selected_columns(cx),
            "ws.col_rename" => {
                let current = self.snapshot.worksheet.column_props.name.clone();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Rename column".into(),
                    intro: "Enter a new column name.".into(),
                    fields: vec![FormField { label: "Name".into(), value: current, mono: false }],
                    active: 0,
                    action: FormAction::ColumnName,
                    result: None,
                }));
            }
            "ws.col_units" => {
                let current = self.snapshot.worksheet.column_props.units.clone();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Column units".into(),
                    intro: "Units shown in the column header and tooltips.".into(),
                    fields: vec![FormField { label: "Units".into(), value: current, mono: false }],
                    active: 0,
                    action: FormAction::ColumnUnits,
                    result: None,
                }));
            }
            "ws.col_comment" => {
                let current = self.snapshot.worksheet.column_props.comment.clone();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Column comment".into(),
                    intro: "Describe what this column holds.".into(),
                    fields: vec![FormField { label: "Comment".into(), value: current, mono: false }],
                    active: 0,
                    action: FormAction::ColumnComment,
                    result: None,
                }));
            }
            "ws.col_type_modal" => {
                let current = self
                    .snapshot
                    .worksheet
                    .columns
                    .get(self.selected_column_index())
                    .map(|c| c.role.clone())
                    .unwrap_or_else(|| "Y".into());
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Column type".into(),
                    intro: "Enter X, Y, Text or - (disregard).".into(),
                    fields: vec![FormField { label: "Type".into(), value: current, mono: false }],
                    active: 0,
                    action: FormAction::ColumnType,
                    result: None,
                }));
            }
            "ws.col_decimals" => {
                let current = self.snapshot.worksheet.column_props.decimals.clone();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Decimal places".into(),
                    intro: "Number of decimals shown for values in this column.".into(),
                    fields: vec![FormField { label: "Decimals".into(), value: current, mono: true }],
                    active: 0,
                    action: FormAction::ColumnDecimals,
                    result: None,
                }));
            }
            "ws.col_formula" => {
                let current = self
                    .snapshot
                    .worksheet
                    .column_props
                    .formula_display
                    .trim_start_matches('=')
                    .trim()
                    .to_string();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Column formula".into(),
                    intro: "Expression evaluated over each row, e.g. =0.9*exp(-0.25*A)*sin(2.2*A)".into(),
                    fields: vec![FormField {
                        label: "Formula".into(),
                        value: if current.is_empty() {
                            "=A*2".into()
                        } else {
                            current
                        },
                        mono: true,
                    }],
                    active: 0,
                    action: FormAction::ColumnFormula,
                    result: None,
                }));
            }
            "ws.col_fill" => {
                let props = self.snapshot.worksheet.column_props.clone();
                let count = self.snapshot.worksheet.rows.len().max(1).to_string();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Fill column with values".into(),
                    intro: "Linear ramp from Start to Stop across the sheet rows.".into(),
                    fields: vec![
                        FormField { label: "Start".into(), value: props.fill_start, mono: true },
                        FormField { label: "Stop".into(), value: props.fill_stop, mono: true },
                        FormField { label: "Values".into(), value: count, mono: true },
                    ],
                    active: 0,
                    action: FormAction::ColumnFill,
                    result: None,
                }));
            }
            "ws.col_fill_formula" => {
                let props = self.snapshot.worksheet.column_props.clone();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Fill column with formula".into(),
                    intro: "Generate values from the first number to the last number (inclusive) by step, then apply the formula of x. Example: 0, 10, 1, x**2 or sin(x).".into(),
                    fields: vec![
                        FormField {
                            label: "First number".into(),
                            value: if props.fill_start.trim().is_empty() { "0".into() } else { props.fill_start },
                            mono: true,
                        },
                        FormField {
                            label: "Last number (inclusive)".into(),
                            value: if props.fill_stop.trim().is_empty() { "10".into() } else { props.fill_stop },
                            mono: true,
                        },
                        FormField { label: "Step".into(), value: "1".into(), mono: true },
                        FormField { label: "Formula of x".into(), value: "x".into(), mono: true },
                    ],
                    active: 0,
                    action: FormAction::ColumnFillFormula,
                    result: None,
                }));
            }
            "ws.formula.apply" | "ws.apply_formula" => {
                let expr = self.snapshot.worksheet.formula_text.clone();
                self.worksheet_apply_formula(&expr, cx);
            }
            "ws.formula.cancel" => {
                let val = self.snapshot.worksheet.formula_value.clone();
                self.snapshot.worksheet.formula_text = val;
                cx.notify();
            }
            "ws.formula.preview" => {
                let expr = self.snapshot.worksheet.formula_text.clone();
                match self.eval_formula_local(&expr) {
                    Ok(values) => {
                        let preview = values
                            .iter()
                            .take(3)
                            .map(|v| format!("{v:.4}"))
                            .collect::<Vec<_>>()
                            .join(", ");
                        self.status_message = Some(format!(
                            "Formula preview · {} values · first: {preview}",
                            values.len()
                        ));
                    }
                    Err(err) => {
                        self.status_message = Some(format!("Formula error: {err}"));
                    }
                }
                cx.notify();
            }
            "ws.fill" => self.worksheet_fill_column(cx),
            "ws.insert_col" => self.worksheet_row_op("insert_col", Some(0), cx),
            "ws.insert_col_right" => self.worksheet_row_op("insert_col", Some(1), cx),
            "ws.delete_col" => self.worksheet_row_op("delete_col", None, cx),
            "ws.move_col_left" => {
                let idx = self.selected_column_index();
                if idx > 0 {
                    self.push_undo();
                    self.snapshot.worksheet.columns.swap(idx, idx - 1);
                    for row in self.snapshot.worksheet.rows.iter_mut() {
                        if row.cells.len() > idx {
                            row.cells.swap(idx, idx - 1);
                        }
                    }
                    let new_idx = (idx - 1) as u32;
                    self.snapshot.worksheet.selection.active_col = new_idx;
                    self.snapshot.worksheet.selection.col_start = new_idx;
                    self.snapshot.worksheet.selection.col_end = new_idx;
                    self.worksheet_recompute_counts();
                    self.mark_dirty();
                    self.refresh_sheet_cache();
                }
                cx.notify();
            }
            "ws.move_col_right" => {
                let idx = self.selected_column_index();
                if idx + 1 < self.snapshot.worksheet.columns.len() {
                    self.push_undo();
                    self.snapshot.worksheet.columns.swap(idx, idx + 1);
                    for row in self.snapshot.worksheet.rows.iter_mut() {
                        if row.cells.len() > idx + 1 {
                            row.cells.swap(idx, idx + 1);
                        }
                    }
                    let new_idx = (idx + 1) as u32;
                    self.snapshot.worksheet.selection.active_col = new_idx;
                    self.snapshot.worksheet.selection.col_start = new_idx;
                    self.snapshot.worksheet.selection.col_end = new_idx;
                    self.worksheet_recompute_counts();
                    self.mark_dirty();
                    self.refresh_sheet_cache();
                }
                cx.notify();
            }
            "ws.col_type" => {
                let idx = self.selected_column_index();
                let next = self
                    .snapshot
                    .worksheet
                    .columns
                    .get(idx)
                    .map(|c| if c.role == "X" { "y" } else { "x" })
                    .unwrap_or("x");
                self.worksheet_apply_column_field("col_type", next, cx);
            }
            "ws.inspector.close" => {
                self.inspector_open = false;
                cx.notify();
            }
            "ws.add_sheet" => self.add_sheet(cx),
            "ws.add_workbook" => self.add_workbook(cx),
            "ws.linked" => {
                self.snapshot.worksheet.linked = !self.snapshot.worksheet.linked;
                self.status_message = Some(format!(
                    "Linked brushing {}",
                    if self.snapshot.worksheet.linked { "on" } else { "off" }
                ));
                cx.notify();
            }
            "ws.more" => {
                self.modal = Some(Modal::Info(InfoModal {
                    title: format!("Sheet · {}", self.snapshot.worksheet.sheet),
                    lines: vec![
                        format!(
                            "{} rows × {} columns",
                            self.snapshot.worksheet.total_rows,
                            self.snapshot.worksheet.columns.len()
                        ),
                        format!("Book: {}", self.snapshot.worksheet.book),
                        format!(
                            "Linked brushing: {}",
                            if self.snapshot.worksheet.linked { "on" } else { "off" }
                        ),
                        "Right-click or use the toolbar for row/column operations.".into(),
                    ],
                }));
                cx.notify();
            }
            "ws.delete_sheet" => self.delete_active_sheet(cx),
            "exp.next_sheet" => {
                let len = self.snapshot.project.sheets.len();
                if len > 0 {
                    let next = (self.snapshot.project.active_sheet + 1) % len;
                    self.switch_sheet(next, cx);
                    self.workspace = Workspace::Explorer;
                    self.refresh_explorer_object();
                }
            }
            "ana.run" => self.run_analysis(cx),
            "ana.reset" => self.reset_analysis_form(cx),
            "ana.add_columns" => self.analysis_add_columns(cx),
            "ana.plot" => self.analysis_plot_curve(cx),
            "ana.annotate" => self.analysis_annotate(cx),
            "ana.export_table" => self.open_export_table_modal(),
            "ana.digitize" => self.apply_act(Act::ShowDigitize, cx),
            "ana.more" => self.apply_act(Act::AnalysisMethods, cx),
            "con.input" => self.begin_console_input(),
            "con.folder" => self.apply_act(Act::ConsoleOpenFolder, cx),
            "con.field:filter" => self.begin_edit_target(EditTarget::ConsoleFilter),
            "con.run" => self.run_console(cx),
            "con.copy" => self.copy_console_transcript(cx),
            "con.trash" => self.clear_console(cx),
            "con.record" => self.toggle_macro_recording(cx),
            "con.run_script_dialog" => self.run_selected_macro(cx),
            "con.script.add" => {
                self.push_undo();
                let name = format!("script_{}.py", self.snapshot.console.scripts.len() + 1);
                self.snapshot.console.scripts.push(gm_bridge::ScriptCard {
                    name: name.clone(),
                    meta: "new script · empty".into(),
                    kind: "script".into(),
                    active: false,
                    playable: false,
                });
                self.status_message = Some(format!("Created {name}"));
                cx.notify();
            }
            "tl.create_version" => self.open_create_version_modal(),
            "tl.copy_snippet" => self.copy_timeline_snippet(cx),
            "tl.restore" => self.restore_timeline_selected(cx),
            "tl.branch" => self.switch_timeline_branch(cx),
            "tl.compare" => self.show_timeline_compare(),
            "tl.field:filter" => self.begin_edit_target(EditTarget::TimelineFilter),
            "export.all" => self.export_all_graphs(cx),
            _ => {}
        }
        if let Some(rest) = id.strip_prefix("con.script:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.select_console_script(idx, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("con.history:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.run_console_history(idx, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("con.suggest:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(s) = self.snapshot.console.suggestions.get(idx).cloned() {
                    self.snapshot.console.input = s.name;
                    self.update_console_suggestions();
                }
                self.begin_console_input();
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("con.api:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(r) = self.snapshot.console.api_refs.get(idx).cloned() {
                    self.snapshot.console.input = r.call;
                    self.begin_console_input();
                    cx.notify();
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("tl.step:") {
            self.goto_timeline_step(rest, cx);
            return;
        }
        if let Some(rest) = id.strip_prefix("tl.version:") {
            let name = rest.replace("%20", " ");
            self.restore_version(&name, cx);
            return;
        }
        if let Some(rest) = id.strip_prefix("tl.affect:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(item) = self.snapshot.timeline.selected.affects.get(idx).cloned() {
                    if item.tone == "amber" || item.icon == "chart-spline" {
                        self.workspace = Workspace::Figure;
                    } else {
                        self.workspace = Workspace::Worksheet;
                    }
                    self.status_message = Some(format!("Opened {}", item.title));
                    cx.notify();
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("tl.branch_step:") {
            self.goto_timeline_step(rest, cx);
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.used_by:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(item) = self.snapshot.explorer.used_by.get(idx).cloned() {
                    if item.tone == "violet" {
                        self.workspace = Workspace::Analysis;
                    } else {
                        self.workspace = Workspace::Figure;
                    }
                    self.status_message = Some(format!("Opened {}", item.title));
                    cx.notify();
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.context:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 4 {
                let kind = parts[0].to_string();
                let label = parts[1..parts.len() - 3].join(":");
                let x: f32 = parts[parts.len() - 2].parse().unwrap_or(320.0);
                let y: f32 = parts[parts.len() - 1].parse().unwrap_or(220.0);
                if matches!(kind.as_str(), "graph" | "sheet" | "script") {
                    self.explorer_selected_kind = kind.clone();
                    self.explorer_selected_name = label.clone();
                    for row in self.snapshot.explorer.tree.iter_mut() {
                        row.selected = row.kind == kind && row.label == label;
                    }
                    self.refresh_explorer_object();
                }
                let mut items = Vec::new();
                if matches!(kind.as_str(), "graph" | "sheet" | "script" | "workbook") {
                    items.push(crate::ContextMenuItem {
                        label: "Open".into(),
                        action: Some("exp.action:open".into()),
                        shortcut: None,
                        danger: false,
                    });
                }
                if kind != "project" {
                    items.push(crate::ContextMenuItem {
                        label: "Rename…".into(),
                        action: Some("exp.action:rename".into()),
                        shortcut: Some("F2".into()),
                        danger: false,
                    });
                }
                items.push(crate::ContextMenuItem {
                    label: "Duplicate".into(),
                    action: Some("exp.action:duplicate".into()),
                    shortcut: None,
                    danger: false,
                });
                items.push(crate::ContextMenuItem {
                    label: "Add".into(),
                    action: None,
                    shortcut: None,
                    danger: false,
                });
                items.push(crate::ContextMenuItem {
                    label: "New Workbook".into(),
                    action: Some("exp.action:add_workbook".into()),
                    shortcut: None,
                    danger: false,
                });
                items.push(crate::ContextMenuItem {
                    label: "New Worksheet".into(),
                    action: Some("exp.action:add_sheet".into()),
                    shortcut: None,
                    danger: false,
                });
                items.push(crate::ContextMenuItem {
                    label: "New Graph".into(),
                    action: Some("exp.action:add_graph".into()),
                    shortcut: None,
                    danger: false,
                });
                if kind != "project" {
                    items.push(crate::ContextMenuItem {
                        label: "Delete…".into(),
                        action: Some("exp.action:delete".into()),
                        shortcut: None,
                        danger: true,
                    });
                }
                self.context_menu = Some(crate::ContextMenu {
                    x,
                    y,
                    title: format!("{} · {label}", kind.to_uppercase()),
                    items,
                });
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.action:") {
            match rest {
                "open" => {
                    match self.explorer_selected_kind.as_str() {
                        "graph" => {
                            if let Some(idx) = self
                                .snapshot
                                .project
                                .graphs
                                .iter()
                                .position(|g| g.name == self.explorer_selected_name)
                            {
                                self.switch_graph(idx, cx);
                            }
                        }
                        "sheet" => {
                            if let Some(idx) = self
                                .snapshot
                                .project
                                .sheets
                                .iter()
                                .position(|s| s.name == self.explorer_selected_name)
                            {
                                self.switch_sheet(idx, cx);
                            }
                            self.workspace = Workspace::Worksheet;
                            self.show_welcome = false;
                        }
                        "script" => {
                            self.workspace = Workspace::Console;
                            self.show_welcome = false;
                        }
                        "workbook" => {
                            self.workspace = Workspace::Explorer;
                        }
                        _ => {}
                    }
                }
                "rename" => self.open_rename_modal(),
                "duplicate" => self.duplicate_selected(cx),
                "delete" => self.open_delete_confirm(),
                "more" => self.open_object_actions(),
                "add_workbook" => self.add_workbook(cx),
                "add_sheet" => self.add_sheet(cx),
                "add_graph" => self.new_graph(cx),
                _ => {}
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.plot_col:") {
            let _ = rest;
            self.worksheet_plot_selected_columns(cx);
            return;
        }
    }

    pub(crate) fn open_font_picker(&mut self, target: crate::QuickTarget, position: Option<(f32, f32)>) {
        self.editing = None;
        self.annotation_editing = None;
        self.quick_settings = None;
        self.context_menu = None;
        self.color_picker = None;
        self.marker_picker = None;
        self.font_picker = Some(FontPickerState {
            position,
            target,
            query: String::new(),
            scroll: 0,
        });
        self.status_message = Some("Pick a font".into());
    }

    pub(crate) fn apply_font(&mut self, target: &crate::QuickTarget, family: &str) {
        let key = match target {
            crate::QuickTarget::Title => "title_font",
            crate::QuickTarget::Subtitle => "subtitle_font",
            crate::QuickTarget::XTicks | crate::QuickTarget::YTicks => "tick_font",
            crate::QuickTarget::XLabel | crate::QuickTarget::YLabel => "label_font",
            _ => return,
        };
        {
            let fig = self.active_figure_mut();
            match target {
                crate::QuickTarget::Title => fig.title_font = family.to_string(),
                crate::QuickTarget::Subtitle => fig.subtitle_font = family.to_string(),
                crate::QuickTarget::XTicks | crate::QuickTarget::YTicks => {
                    fig.tick_font = family.to_string()
                }
                crate::QuickTarget::XLabel | crate::QuickTarget::YLabel => {
                    fig.label_font = family.to_string()
                }
                _ => return,
            }
        }
        self.bridge_best_effort("graph.apply", json!({"fields": {key: family}}));
        self.mark_dirty();
        self.status_message = Some(format!("Font → {family}"));
    }

    pub(crate) fn handle_font_action(&mut self, id: &str, cx: &mut Context<Self>) {
        if let Some(rest) = id.strip_prefix("font.pick:") {
            let Ok(index) = rest.parse::<usize>() else {
                return;
            };
            let Some(family) = self.available_fonts.get(index).cloned() else {
                return;
            };
            let Some(target) = self.font_picker.as_ref().map(|p| p.target.clone()) else {
                return;
            };
            self.apply_font(&target, &family);
            self.font_picker = None;
            cx.notify();
        }
    }

    pub(crate) fn pick_first_font(&mut self) {
        let Some(picker) = self.font_picker.clone() else {
            return;
        };
        let query = picker.query.trim().to_lowercase();
        let Some(index) = self
            .available_fonts
            .iter()
            .position(|name| query.is_empty() || name.to_lowercase().contains(&query))
        else {
            return;
        };
        if let Some(family) = self.available_fonts.get(index).cloned() {
            self.apply_font(&picker.target, &family);
            self.font_picker = None;
        }
    }

    pub(crate) fn open_color_picker(
        &mut self,
        target: ColorTarget,
        position: Option<(f32, f32)>,
    ) {
        if self.prefs.color_slots.len() != 10 {
            self.prefs.color_slots.resize(10, String::new());
            self.prefs.color_slots.truncate(10);
        }
        let current = match &target {
            ColorTarget::Plot(idx) => self
                .active_figure()
                .plots
                .get(*idx)
                .map(|p| p.color.clone()),
            ColorTarget::Annotation => Some(self.active_figure().annotation.color.clone()),
        }
        .unwrap_or_default();
        let hex = normalize_hex_color(&current)
            .map(|c| format!("#{c}"))
            .unwrap_or_else(|| format!("#{}", COLOR_PRESETS[0]));
        self.editing = None;
        self.annotation_editing = None;
        self.quick_settings = None;
        self.context_menu = None;
        self.marker_picker = None;
        self.font_picker = None;
        self.color_picker = Some(ColorPickerState {
            position,
            target,
            hex,
            save_mode: false,
        });
        self.status_message = Some("Pick a color".into());
    }

    pub(crate) fn commit_color_picker(&mut self, cx: &mut Context<Self>) {
        let Some(picker) = self.color_picker.clone() else {
            return;
        };
        let Some(hex) = normalize_hex_color(&picker.hex) else {
            self.notify_error("Invalid hex color — use #RRGGBB", cx);
            return;
        };
        self.apply_color(&picker.target, &hex);
        self.color_picker = None;
        self.status_message = Some(format!("Color → #{hex}"));
        cx.notify();
    }

    pub(crate) fn apply_color(&mut self, target: &ColorTarget, hex: &str) {
        match target {
            ColorTarget::Plot(idx) => {
                if let Some(plot) = self.active_figure_mut().plots.get_mut(*idx) {
                    plot.color = hex.to_string();
                }
                if let Some(entry) = self.active_figure_mut().legend.get_mut(*idx) {
                    entry.color = hex.to_string();
                }
                self.bridge_best_effort(
                    "graph.update_plot",
                    json!({"index": idx, "color": hex}),
                );
            }
            ColorTarget::Annotation => {
                let fig = self.active_figure_mut();
                fig.annotation.color = hex.to_string();
                let ann = fig.annotation.clone();
                self.bridge_best_effort(
                    "graph.apply",
                    json!({"fields": {"annotation": {"text": ann.text, "x": ann.x, "y": ann.y, "size": ann.size, "bold": ann.bold, "leader": ann.leader, "color": ann.color}}}),
                );
            }
        }
        self.mark_dirty();
    }

    pub(crate) fn handle_color_action(&mut self, id: &str, cx: &mut Context<Self>) {
        let Some(picker) = self.color_picker.clone() else {
            return;
        };
        if id == "color.apply" {
            self.commit_color_picker(cx);
            return;
        }
        if id == "color.save" {
            let save_mode = !picker.save_mode;
            if let Some(p) = self.color_picker.as_mut() {
                p.save_mode = save_mode;
            }
            self.status_message = Some(if save_mode {
                "Click a slot to save the current color".into()
            } else {
                "Pick a color".into()
            });
            return;
        }
        if let Some(rest) = id.strip_prefix("color.preset:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(hex) = COLOR_PRESETS.get(idx) {
                    self.apply_color(&picker.target, hex);
                    self.color_picker = None;
                    self.status_message = Some(format!("Color → #{hex}"));
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("color.slot:") {
            let Ok(idx) = rest.parse::<usize>() else {
                return;
            };
            if idx >= 10 {
                return;
            }
            if self.prefs.color_slots.len() != 10 {
                self.prefs.color_slots.resize(10, String::new());
                self.prefs.color_slots.truncate(10);
            }
            if picker.save_mode {
                let Some(hex) = normalize_hex_color(&picker.hex) else {
                    self.notify_error("Invalid hex color — use #RRGGBB", cx);
                    return;
                };
                self.prefs.color_slots[idx] = hex.clone();
                crate::actions::save_preferences(&self.prefs);
                if let Some(p) = self.color_picker.as_mut() {
                    p.save_mode = false;
                    p.hex = format!("#{hex}");
                }
                self.status_message = Some(format!("Saved #{} to slot {}", hex, idx + 1));
            } else if let Some(slot) = self.prefs.color_slots.get(idx).cloned() {
                if let Some(hex) = normalize_hex_color(&slot) {
                    self.apply_color(&picker.target, &hex);
                    self.color_picker = None;
                    self.status_message = Some(format!("Color → #{hex}"));
                } else {
                    self.status_message = Some(
                        "Slot is empty — click Save current, then pick a slot".into(),
                    );
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("color.clear:") {
            if let Ok(idx) = rest.parse::<usize>() {
                if let Some(slot) = self.prefs.color_slots.get_mut(idx) {
                    slot.clear();
                    crate::actions::save_preferences(&self.prefs);
                    self.status_message = Some(format!("Cleared slot {}", idx + 1));
                }
            }
        }
    }

    pub(crate) fn open_marker_picker(&mut self, plot_index: usize, position: Option<(f32, f32)>) {
        self.editing = None;
        self.annotation_editing = None;
        self.quick_settings = None;
        self.context_menu = None;
        self.color_picker = None;
        self.font_picker = None;
        self.marker_picker = Some(MarkerPickerState {
            position,
            plot_index,
        });
        self.status_message = Some("Pick a marker".into());
    }

    pub(crate) fn apply_plot_symbol(&mut self, idx: usize, symbol: &str) {
        let token = gm_figure::marker_token(symbol).to_string();
        if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
            plot.symbol = token.clone();
            plot.style_kind = if token.is_empty() {
                "line".into()
            } else {
                "line+symbol".into()
            };
            let n = plot.points.len();
            plot.style = if token.is_empty() {
                format!("Line · {n} pts")
            } else {
                format!("Line + symbols · {n} pts")
            };
        }
        if let Some(entry) = self.active_figure_mut().legend.get_mut(idx) {
            entry.symbol = !token.is_empty();
        }
        self.bridge_best_effort(
            "graph.update_plot",
            json!({"index": idx, "symbol": token}),
        );
        self.mark_dirty();
        self.status_message = Some(format!(
            "Marker → {}",
            if token.is_empty() { "none" } else { &token }
        ));
    }

    pub(crate) fn apply_plot_line_style(&mut self, idx: usize, style: &str) {
        let Some((token, label)) = gm_figure::LINE_STYLE_OPTIONS
            .iter()
            .find(|(token, _)| *token == style)
            .copied()
        else {
            return;
        };
        if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
            plot.line_style = token.to_string();
        }
        self.bridge_best_effort(
            "graph.update_plot",
            json!({"index": idx, "line_style": token}),
        );
        self.mark_dirty();
        self.status_message = Some(format!("Line style → {label}"));
    }

    pub(crate) fn handle_marker_action(&mut self, id: &str, _cx: &mut Context<Self>) {
        let Some(picker) = self.marker_picker.clone() else {
            return;
        };
        if let Some(rest) = id.strip_prefix("marker.pick:") {
            if let Ok(index) = rest.parse::<usize>() {
                if let Some(token) = gm_figure::MARKER_TOKENS.get(index).copied() {
                    self.apply_plot_symbol(picker.plot_index, token);
                    self.marker_picker = None;
                }
            }
        }
    }

    pub(crate) fn handle_quick_action(&mut self, action: &str, cx: &mut Context<Self>) {
        let Some(qs) = self.quick_settings.clone() else {
            return;
        };
        let target = qs.target;
        if action == "quick.series_line_menu" {
            if matches!(target, crate::QuickTarget::PlotSeries(_)) {
                if let Some(open) = self.quick_settings.as_mut() {
                    open.line_menu_open = !open.line_menu_open;
                }
            }
            return;
        }
        if let Some(token) = action.strip_prefix("quick.series_line:") {
            if let crate::QuickTarget::PlotSeries(idx) = target {
                self.apply_plot_line_style(idx, token);
                if let Some(open) = self.quick_settings.as_mut() {
                    open.line_menu_open = false;
                }
            }
            return;
        }
        match action {
            "quick.font_picker" => {
                self.open_font_picker(target, Some((qs.x + 258.0, qs.y + 34.0)));
            }
            "quick.size_down" | "quick.size_up" => {
                let style = gm_figure::figure_style(self.active_figure());
                let delta = if action == "quick.size_up" { 1.0 } else { -1.0 };
                let (key, value) = match target {
                    crate::QuickTarget::Title => {
                        let value = (style.title_pt + delta).clamp(4.0, 72.0);
                        self.active_figure_mut().title_size = value;
                        ("title_size", value)
                    }
                    crate::QuickTarget::Subtitle => {
                        let value = (style.subtitle_pt + delta).clamp(4.0, 48.0);
                        self.active_figure_mut().subtitle_size = value;
                        ("subtitle_size", value)
                    }
                    crate::QuickTarget::XTicks | crate::QuickTarget::YTicks => {
                        let value = (style.tick_pt + delta).clamp(4.0, 32.0);
                        self.active_figure_mut().tick_size = value;
                        ("tick_size", value)
                    }
                    crate::QuickTarget::XLabel | crate::QuickTarget::YLabel => {
                        let value = (style.label_pt + delta).clamp(4.0, 48.0);
                        self.active_figure_mut().label_size = value;
                        ("label_size", value)
                    }
                    _ => return,
                };
                self.bridge_best_effort("graph.apply", json!({"fields": {key: value}}));
                self.mark_dirty();
            }
            "quick.ticks_down" | "quick.ticks_up" => {
                let is_x = matches!(target, crate::QuickTarget::XTicks);
                let delta: i32 = if action == "quick.ticks_up" { 1 } else { -1 };
                let base = {
                    let fig = self.active_figure();
                    if is_x {
                        if fig.x_tick_count == 0 { 5 } else { fig.x_tick_count }
                    } else if fig.y_tick_count == 0 {
                        4
                    } else {
                        fig.y_tick_count
                    }
                };
                let value = (base as i32 + delta).clamp(2, 12) as u32;
                let key = if is_x { "x_tick_count" } else { "y_tick_count" };
                {
                    let fig = self.active_figure_mut();
                    if is_x {
                        fig.x_tick_count = value;
                    } else {
                        fig.y_tick_count = value;
                    }
                }
                self.bridge_best_effort("graph.apply", json!({"fields": {key: value}}));
                self.mark_dirty();
            }
            "quick.toggle_minor" => self.apply_act(Act::ToggleMinorTicks, cx),
            "quick.toggle_grid" => self.apply_act(Act::TogglePlotGrid, cx),
            "quick.toggle_yaxis" => self.apply_act(Act::ToggleYAxis, cx),
            "quick.toggle_xscale" => self.apply_act(Act::ToggleXScale, cx),
            "quick.toggle_yscale" => self.apply_act(Act::ToggleYScale, cx),
            "quick.series_color" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    self.open_color_picker(
                        ColorTarget::Plot(idx),
                        Some((qs.x + 258.0, qs.y + 34.0)),
                    );
                }
            }
            "quick.series_symbol" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    self.open_marker_picker(idx, Some((qs.x + 258.0, qs.y + 34.0)));
                }
            }
            "quick.series_size_down" | "quick.series_size_up" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    let delta = if action == "quick.series_size_up" { 1.0 } else { -1.0 };
                    let Some(value) = self
                        .active_figure_mut()
                        .plots
                        .get_mut(idx)
                        .map(|plot| {
                            plot.symbol_size = (plot.symbol_size + delta).clamp(1.0, 40.0);
                            plot.symbol_size
                        })
                    else {
                        return;
                    };
                    self.bridge_best_effort(
                        "graph.update_plot",
                        json!({"index": idx, "symbol_size": value}),
                    );
                    self.mark_dirty();
                    self.status_message = Some(format!("Marker size → {value:.1}"));
                }
            }
            "quick.series_width_down" | "quick.series_width_up" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    let delta = if action == "quick.series_width_up" { 0.5 } else { -0.5 };
                    let Some(value) = self
                        .active_figure_mut()
                        .plots
                        .get_mut(idx)
                        .map(|plot| {
                            plot.line_width = (plot.line_width + delta).clamp(0.5, 20.0);
                            plot.line_width
                        })
                    else {
                        return;
                    };
                    self.bridge_best_effort(
                        "graph.update_plot",
                        json!({"index": idx, "line_width": value}),
                    );
                    self.mark_dirty();
                    self.status_message = Some(format!("Line width → {value:.1}"));
                }
            }
            "quick.series_toggle" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                        plot.hidden = !plot.hidden;
                    }
                    self.mark_dirty();
                }
            }
            "quick.series_fill" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                        plot.fill = !plot.fill;
                    }
                    self.mark_dirty();
                }
            }
            "quick.series_select" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    self.selected_plot = Some(idx);
                    self.selected_annotation = false;
                    self.quick_settings = None;
                }
            }
            _ => {}
        }
    }
}
