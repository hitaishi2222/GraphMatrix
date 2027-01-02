//! Console, timeline, modal and inline-edit interaction handlers.

use gm_bridge::Plot;
use gpui::{Context, Window};
use serde_json::{Value, json};

use crate::actions::{normalize_hex_color, palette_items};
use crate::{
    Act, COLOR_PRESETS, ColorPickerState, ColorTarget, EditTarget, FontPickerState, FormAction,
    FormField, GraphMatrixApp, InfoModal, MarkerPickerState, Modal, ModalForm, PickerAction,
    PickerModal, Workspace,
};

impl GraphMatrixApp {
    // ------------------------------------------------------------------
    // Console
    // ------------------------------------------------------------------
    pub(crate) fn clear_console(&mut self, cx: &mut Context<Self>) {
        self.snapshot.console.transcript.clear();
        self.snapshot.console.history.clear();
        self.snapshot.console.suggestions.clear();
        self.snapshot.console.input.clear();
        self.snapshot.console.cursor_line = 1;
        self.snapshot.console.cursor_col = 0;
        self.bridge_notify("console.clear", json!({}));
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
                gm_bridge::ConsoleBlock::Error { text } => lines.push(format!("✗ {text}")),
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

    pub(crate) fn apply_console_response(&mut self, code: &str, value: Result<Value, String>) {
        let (stdout, stderr, error, result_repr, elapsed, points) = match value {
            Ok(value) => (
                value
                    .get("stdout")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                value
                    .get("stderr")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                value
                    .get("error")
                    .and_then(Value::as_str)
                    .map(str::to_string),
                value
                    .get("result")
                    .and_then(Value::as_str)
                    .map(str::to_string),
                value
                    .get("elapsed_ms")
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0),
                value
                    .get("points")
                    .and_then(Value::as_str)
                    .map(str::to_string),
            ),
            Err(err) => (String::new(), String::new(), Some(err), None, 0.0, None),
        };
        let lines: Vec<String> = code.lines().map(str::to_string).collect();
        self.snapshot
            .console
            .transcript
            .push(gm_bridge::ConsoleBlock::Command { lines, cont: false });
        if let Some(err) = &error {
            self.snapshot
                .console
                .transcript
                .push(gm_bridge::ConsoleBlock::Error { text: err.clone() });
        } else if let Some(repr) = &result_repr
            && stdout.trim() != repr.trim()
        {
            self.snapshot
                .console
                .transcript
                .push(gm_bridge::ConsoleBlock::Command {
                    lines: vec![repr.clone()],
                    cont: false,
                });
        }
        if !stdout.trim().is_empty() && Some(stdout.trim()) != result_repr.as_deref().map(str::trim)
        {
            let out_lines: Vec<String> = stdout.lines().map(str::to_string).collect();
            self.snapshot
                .console
                .transcript
                .push(gm_bridge::ConsoleBlock::Command {
                    lines: out_lines,
                    cont: false,
                });
        }
        if !stderr.trim().is_empty() {
            let err_lines: Vec<String> = stderr.lines().map(str::to_string).collect();
            self.snapshot
                .console
                .transcript
                .push(gm_bridge::ConsoleBlock::Comment {
                    text: err_lines.join("\n"),
                });
        }
        if error.is_none() && result_repr.is_none() && stdout.trim().is_empty() {
            self.snapshot
                .console
                .transcript
                .push(gm_bridge::ConsoleBlock::Success {
                    text: format!("Ran in {elapsed:.1} ms"),
                });
        }
        if !code.trim().is_empty() {
            self.snapshot.console.history.insert(
                0,
                gm_bridge::HistoryEntry {
                    command: code.to_string(),
                },
            );
            if self.snapshot.console.history.len() > 24 {
                self.snapshot.console.history.truncate(24);
            }
        }
        self.snapshot.console.last_run_ms = format!("{elapsed:.0} ms");
        self.snapshot.console.session.last_run = format!("{elapsed:.0} ms");
        self.snapshot.console.last_run_points = points.unwrap_or_else(|| "–".into());
        self.snapshot.console.cursor_line = 1;
        self.snapshot.console.cursor_col = 0;
        if let Ok(result) = self.rpc("console.variables", json!({}))
            && let Some(vars) = result.get("variables").and_then(Value::as_array)
        {
            self.snapshot.console.session.variables = vars
                .iter()
                .map(|v| gm_bridge::Variable {
                    name: v
                        .get("name")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string(),
                    value_type: v
                        .get("type")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string(),
                })
                .collect();
        }
        self.snapshot.console.input.clear();
        self.update_console_suggestions();
        self.status_message = Some(match error {
            Some(err) => format!("Console error: {err}"),
            None => format!("Console ran in {elapsed:.1} ms"),
        });
    }

    pub(crate) fn run_console(&mut self, cx: &mut Context<Self>) {
        let code = self.snapshot.console.input.clone();
        if code.trim().is_empty() {
            self.status_message = Some("Console input is empty".into());
            cx.notify();
            return;
        }
        if self.pending_console.is_some() {
            self.status_message = Some("Console is busy — press Stop first".into());
            cx.notify();
            return;
        }
        if self.bridge.is_none() {
            self.apply_console_response(&code, Err("Python bridge unavailable".into()));
            cx.notify();
            return;
        }
        match self.rpc_start("console.run", json!({"code": code})) {
            Ok(id) => {
                self.pending_console = Some((id, code));
                self.status_message = Some("Console running…".into());
            }
            Err(err) => {
                self.notify_error(format!("Console request failed: {err}"), cx);
            }
        }
        cx.notify();
    }

    pub(crate) fn finish_pending_console(&mut self, cx: &mut Context<Self>) {
        let Some((id, code)) = self.pending_console.clone() else {
            return;
        };
        let response = match self.bridge.as_mut() {
            Some(bridge) => bridge.poll_response(id),
            None => Some(Err("Python bridge unavailable".into())),
        };
        let Some(result) = response else {
            return;
        };
        self.pending_console = None;
        self.apply_console_response(&code, result);
        let status = self.status_message.clone();
        if self.refresh_snapshot_from_bridge(cx) {
            self.snapshot.console.input.clear();
            self.status_message = status;
            self.update_console_suggestions();
        }
        cx.notify();
    }

    pub(crate) fn stop_console(&mut self, cx: &mut Context<Self>) {
        self.bridge_notify("console.interrupt", json!({}));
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
            let folder = self.snapshot.console.script_folder.clone();
            let path = if !card.path.trim().is_empty() {
                card.path.clone()
            } else if folder.ends_with('/') {
                format!("{folder}{}", card.name)
            } else {
                format!("{folder}/{}", card.name)
            };
            let outcome = if card.kind == "macro" {
                self.rpc("macro.run", json!({"path": path}))
            } else {
                self.rpc("console.run_script", json!({"path": path}))
            };
            match outcome {
                Ok(result) => {
                    let code = format!("# {}: {}", card.kind, card.name);
                    self.apply_console_response(&code, Ok(result));
                    let status = format!(
                        "Ran {} {}",
                        if card.kind == "macro" {
                            "macro"
                        } else {
                            "script"
                        },
                        card.name
                    );
                    if self.refresh_snapshot_from_bridge(cx) {
                        self.snapshot.console.input.clear();
                    }
                    self.status_message = Some(status);
                }
                Err(err) => {
                    self.notify_error(format!("Run script failed: {err}"), cx);
                }
            }
        }
    }

    pub(crate) fn open_save_macro_modal(&mut self) {
        let folder = self
            .snapshot
            .console
            .script_folder
            .trim()
            .trim_end_matches('/')
            .to_string();
        let default_path = if folder.is_empty() {
            "macro.py".to_string()
        } else {
            format!("{folder}/macro.py")
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: "Save macro".into(),
            intro: "Name the recorded macro; it will be saved as a runnable script.".into(),
            fields: vec![
                FormField {
                    label: "Macro name".into(),
                    value: "macro".into(),
                    mono: false,
                    options: Vec::new(),
                },
                FormField {
                    label: "Script path".into(),
                    value: default_path,
                    mono: true,
                    options: Vec::new(),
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
            match self.rpc("macro.stop", json!({})) {
                Ok(result) => {
                    let count = result
                        .get("commands")
                        .and_then(Value::as_array)
                        .map(|a| a.len())
                        .unwrap_or(0);
                    self.snapshot.console.session.recorder_state = "IDLE".into();
                    self.snapshot.console.macro_note = format!("Stopped · {count} commands");
                    self.status_message =
                        Some(format!("Macro recording stopped · {count} commands"));
                }
                Err(err) if self.bridge.is_some() => {
                    self.notify_error(format!("Stop macro failed: {err}"), cx);
                    return;
                }
                Err(_) => {
                    self.snapshot.console.session.recorder_state = "IDLE".into();
                    self.status_message = Some("Macro recording stopped".into());
                }
            }
        } else {
            match self.rpc("macro.record", json!({})) {
                Ok(_) => {
                    self.snapshot.console.session.recorder_state = "REC".into();
                    self.snapshot.console.macro_note = "Recording…".into();
                    self.status_message = Some("Macro recording started".into());
                }
                Err(err) if self.bridge.is_some() => {
                    self.notify_error(format!("Record macro failed: {err}"), cx);
                    return;
                }
                Err(_) => {
                    self.snapshot.console.session.recorder_state = "REC".into();
                    self.status_message = Some("Macro recording started".into());
                }
            }
        }
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Timeline
    // ------------------------------------------------------------------
    pub(crate) fn goto_timeline_step(&mut self, number: &str, cx: &mut Context<Self>) {
        self.timeline_selected = number.to_string();
        if let Ok(result) = self.rpc("timeline.goto", json!({"step": number})) {
            if let Some(timeline) = result.get("timeline")
                && let Ok(parsed) = serde_json::from_value::<gm_bridge::Timeline>(timeline.clone())
            {
                self.snapshot.timeline = parsed;
            }
            // Pull the rewound project state when available.
            if let Ok(snap) = self.rpc("snapshot.full", json!({}))
                && let Ok(snapshot) = Self::snapshot_from_value(snap)
            {
                let open = Vec::new();
                self.apply_live_snapshot(snapshot, open, cx);
            }
        }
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
                "# undo step {}\napi.undo_to({})\n",
                step.number, step.number
            );
            self.status_message = Some(format!("Jumped to step {}", step.number));
        } else {
            self.status_message = Some(format!("Step {number} selected"));
        }
        cx.notify();
    }

    pub(crate) fn open_create_version_modal(&mut self) {
        let name = format!("v1.{}", self.snapshot.timeline.versions.len());
        self.modal = Some(Modal::Form(ModalForm {
            title: "Create version".into(),
            intro: "Name this checkpoint; it can be restored from the timeline.".into(),
            fields: vec![FormField {
                label: "Version name".into(),
                value: name,
                mono: false,
                options: Vec::new(),
            }],
            active: 0,
            action: FormAction::CreateVersion,
            result: None,
        }));
    }

    pub(crate) fn create_version(&mut self, name: &str, cx: &mut Context<Self>) {
        let step = self.snapshot.timeline.selected.number;
        let name = name.trim();
        if name.is_empty() {
            self.notify_error("Version name cannot be empty", cx);
            return;
        }
        self.push_undo();
        match self.rpc("versions.create", json!({"name": name, "step": step})) {
            Ok(result) => {
                let version = result
                    .get("version")
                    .cloned()
                    .and_then(|v| serde_json::from_value::<gm_bridge::Version>(v).ok())
                    .unwrap_or(gm_bridge::Version {
                        name: name.to_string(),
                        when: format!("Just now · step {step}"),
                        step,
                        current: true,
                    });
                for v in self.snapshot.timeline.versions.iter_mut() {
                    v.current = false;
                }
                self.snapshot.timeline.versions.insert(0, version);
                self.snapshot.timeline.versions_badge =
                    format!("{} named versions", self.snapshot.timeline.versions.len());
                self.status_message = Some(format!("Version created · {name}"));
            }
            Err(err) if self.bridge.is_some() => {
                self.notify_error(format!("Create version failed: {err}"), cx);
                return;
            }
            Err(_) => {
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
                self.status_message = Some(format!("Version created · {name}"));
            }
        }
        cx.notify();
    }

    pub(crate) fn restore_version(&mut self, name: &str, cx: &mut Context<Self>) {
        match self.rpc("versions.restore", json!({"name": name})) {
            Ok(_) => {
                if let Ok(snap) = self.rpc("snapshot.full", json!({}))
                    && let Ok(snapshot) = Self::snapshot_from_value(snap)
                {
                    let open = Vec::new();
                    self.apply_live_snapshot(snapshot, open, cx);
                }
                for v in self.snapshot.timeline.versions.iter_mut() {
                    v.current = v.name == name;
                }
                self.status_message = Some(format!("Restored version {name}"));
            }
            Err(err) if self.bridge.is_some() => {
                self.notify_error(format!("Restore version failed: {err}"), cx);
                return;
            }
            Err(_) => {
                for v in self.snapshot.timeline.versions.iter_mut() {
                    v.current = v.name == name;
                }
                self.status_message = Some(format!("Restored version {name}"));
            }
        }
        cx.notify();
    }

    pub(crate) fn restore_timeline_selected(&mut self, cx: &mut Context<Self>) {
        let step = self.snapshot.timeline.selected.number.to_string();
        self.goto_timeline_step(&step, cx);
        self.status_message = Some(format!("Restored to step {step}"));
        cx.notify();
    }

    pub(crate) fn copy_timeline_snippet(&mut self, cx: &mut Context<Self>) {
        let raw = if self.snapshot.timeline.selected.undo_snippet.is_empty() {
            format!(
                "# undo step {}\napi.undo_to({})\n",
                self.snapshot.timeline.selected.number, self.snapshot.timeline.selected.number
            )
        } else {
            self.snapshot.timeline.selected.undo_snippet.clone()
        };
        let snippet = raw
            .replace("api.project.undo_to(", "api.undo_to(")
            .replace("api.commands.goto(", "api.undo_to(");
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
            lines.push(format!(
                "  {} · {} · {}",
                step.number, step.title, step.time
            ));
        }
        lines.push(String::new());
        lines.push(tl.side_label.clone());
        for step in &tl.side_steps {
            lines.push(format!(
                "  {} · {} · {}",
                step.number, step.title, step.time
            ));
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
        if let Some(rest) = id.strip_prefix("form.cycle:") {
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(Modal::Form(f)) = self.modal.as_mut()
                && let Some(field) = f.fields.get_mut(idx)
            {
                f.active = idx;
                if !field.options.is_empty() {
                    let pos = field
                        .options
                        .iter()
                        .position(|o| o == &field.value)
                        .unwrap_or(0);
                    field.value = field.options[(pos + 1) % field.options.len()].clone();
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("form.pick:") {
            let mut parts = rest.splitn(2, ':');
            if let (Some(idx), Some(opt)) = (parts.next(), parts.next())
                && let (Ok(idx), Ok(opt_idx)) = (idx.parse::<usize>(), opt.parse::<usize>())
                && let Some(Modal::Form(f)) = self.modal.as_mut()
                && let Some(field) = f.fields.get_mut(idx)
                && let Some(value) = field.options.get(opt_idx).cloned()
            {
                f.active = idx;
                field.value = value;
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.toggle:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.toggle_pref(idx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.field:") {
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(Modal::Preferences(p)) = self.modal.as_mut()
            {
                p.active_field = idx;
                p.active_toggle = None;
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.cycle:") {
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(Modal::Preferences(p)) = self.modal.as_mut()
                && let Some(field) = p.fields.get_mut(idx)
            {
                let options: &[&str] = match field.label.as_str() {
                    "UI refresh rate (Hz)" => &["Native", "30", "60", "90"],
                    _ => &["classic-dark", "classic-light"],
                };
                let cur = options.iter().position(|o| *o == field.value).unwrap_or(0);
                field.value = options[(cur + 1) % options.len()].to_string();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("prefs.pick:") {
            let mut parts = rest.splitn(2, ':');
            if let (Some(idx), Some(opt)) = (parts.next(), parts.next())
                && let (Ok(idx), Ok(opt_idx)) = (idx.parse::<usize>(), opt.parse::<usize>())
                && let Some(Modal::Preferences(p)) = self.modal.as_mut()
                && let Some(field) = p.fields.get_mut(idx)
            {
                if field.label == "UI refresh rate (Hz)" {
                    let options = ["Native", "30", "60", "90"];
                    if let Some(value) = options.get(opt_idx) {
                        field.value = (*value).to_string();
                    }
                } else if field.label == "Date format"
                    && let Some(value) = crate::actions::DATE_FORMAT_OPTIONS.get(opt_idx)
                {
                    field.value = (*value).to_string();
                }
            }
            cx.notify();
            return;
        }
        match id {
            "modal.cancel" => self.modal = None,
            "prefs.reset_gap" => {
                if let Some(Modal::Preferences(p)) = self.modal.as_mut()
                    && let Some(field) = p
                        .fields
                        .iter_mut()
                        .find(|field| field.label == "Axis label gap (px)")
                {
                    field.value = format!("{:.1}", gm_figure::DEFAULT_AXIS_LABEL_GAP);
                }
            }
            "prefs.reset" => {
                self.prefs = crate::Preferences::default();
                self.light = false;
                self.show_readout = self.prefs.show_readout;
                gm_ui::set_ui_zoom_percent(self.prefs.ui_zoom);
                gm_ui::set_high_contrast(self.prefs.high_contrast);
                gm_ui::set_reduced_motion(self.prefs.reduced_motion);
                gpui::set_target_frame_rate(self.prefs.ui_refresh_rate_hz);
                gm_figure::set_axis_label_gap(self.prefs.axis_label_gap as f32);
                self.open_preferences_modal();
            }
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
                        options: Vec::new(),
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
        let mutating_form = match &modal {
            Modal::Form(form) => !matches!(
                form.action,
                FormAction::OpenProject
                    | FormAction::NewProjectName
                    | FormAction::SaveAs
                    | FormAction::ImportData
                    | FormAction::TemplateApply
            ),
            _ => false,
        };
        if mutating_form && !self.mutations_enabled() {
            self.notify_error(
                "Project edits are disabled while the Python sidecar is disconnected. Reconnect first.",
                cx,
            );
            return;
        }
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
                if self.apply_v020_form(&form.action, &values, cx) {
                    self.modal = None;
                    cx.notify();
                    return;
                }
                match form.action {
                    FormAction::ColumnTimezone
                    | FormAction::ColumnDateFormat
                    | FormAction::ColumnDateLocale
                    | FormAction::DateAxisTimezone
                    | FormAction::DateAxisFormat
                    | FormAction::DateAxisLocale
                    | FormAction::DateRange
                    | FormAction::InsetTitle
                    | FormAction::CompositionField(_)
                    | FormAction::ComposeFigure
                    | FormAction::RecipeEdit => {}
                    FormAction::OpenProject => {
                        self.modal = None;
                        self.open_project_path(
                            values.first().map(String::as_str).unwrap_or(""),
                            cx,
                        );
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
                    FormAction::ExportOrigin => {
                        let path = values.first().cloned().unwrap_or_default();
                        self.modal = None;
                        self.write_origin_project(&path, cx);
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
                        match self.rpc("macro.save", json!({"name": name, "path": path})) {
                            Ok(result) => {
                                let saved_path = result
                                    .get("path")
                                    .and_then(Value::as_str)
                                    .unwrap_or(&path)
                                    .to_string();
                                let count =
                                    result.get("commands").and_then(Value::as_u64).unwrap_or(0);
                                self.snapshot.console.scripts.push(gm_bridge::ScriptCard {
                                    name: name.clone(),
                                    meta: format!("macro · {count} commands"),
                                    kind: "macro".into(),
                                    active: false,
                                    playable: true,
                                    path: saved_path.clone(),
                                });
                                if let Ok(entries) =
                                    std::fs::read_dir(&self.snapshot.console.script_folder)
                                {
                                    self.snapshot.console.script_files = entries
                                        .filter_map(|entry| entry.ok())
                                        .filter(|entry| {
                                            entry.path().extension().is_some_and(|ext| ext == "py")
                                        })
                                        .count()
                                        as u32;
                                }
                                self.modal = None;
                                self.status_message =
                                    Some(format!("Saved macro {name} → {saved_path}"));
                            }
                            Err(err) => self.notify_error(format!("Save macro failed: {err}"), cx),
                        }
                    }
                    FormAction::TemplateSave => {
                        let name = values.first().cloned().unwrap_or_default();
                        let path = values
                            .get(1)
                            .cloned()
                            .unwrap_or_else(|| "style.gmtemplate".into());
                        match self.rpc("template.save", json!({"name": name, "path": path})) {
                            Ok(_) => {
                                self.status_message = Some(format!("Saved style template → {path}"))
                            }
                            Err(_) => {
                                let content = format!(
                                    "# GraphMatrix style template\nname: {name}\ngraph_type: {}\njournal: {}\nx_label: {}\ny_label: {}\n",
                                    self.active_figure().graph_type,
                                    self.active_figure().journal,
                                    self.active_figure().x_label,
                                    self.active_figure().y_label
                                );
                                match std::fs::write(&path, content) {
                                    Ok(()) => {
                                        self.status_message =
                                            Some(format!("Saved style template → {path}"))
                                    }
                                    Err(err) => self
                                        .notify_error(format!("Template save failed: {err}"), cx),
                                }
                            }
                        }
                        self.modal = None;
                    }
                    FormAction::TemplateApply => {
                        let path = values.first().cloned().unwrap_or_default();
                        match self.rpc("template.apply", json!({"path": path})) {
                            Ok(_) => {
                                self.status_message = Some(format!("Applied style template {path}"))
                            }
                            Err(err) => {
                                self.notify_error(format!("Apply template failed: {err}"), cx)
                            }
                        }
                        self.modal = None;
                    }
                    FormAction::Digitize => {
                        let path = values.first().cloned().unwrap_or_default();
                        let parse_anchor = |idx: usize, default: f64| -> f64 {
                            values
                                .get(idx)
                                .and_then(|v| v.trim().parse::<f64>().ok())
                                .unwrap_or(default)
                        };
                        let mut params = json!({"path": path});
                        let x_min = parse_anchor(1, 0.0);
                        let x_max = parse_anchor(2, 1.0);
                        let y_min = parse_anchor(3, 0.0);
                        let y_max = parse_anchor(4, 1.0);
                        if values.len() > 1 {
                            params["x_min"] = json!(x_min);
                            params["x_max"] = json!(x_max);
                            params["y_min"] = json!(y_min);
                            params["y_max"] = json!(y_max);
                        }
                        let outcome = self.rpc("digitize.run", params);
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
                                    if !self.ensure_analysis_graph() {
                                        self.notify_error("Could not create analysis graph", cx);
                                        return;
                                    }
                                    let xs: Vec<f64> = pts.iter().map(|p| p[0]).collect();
                                    let ys: Vec<f64> = pts.iter().map(|p| p[1]).collect();
                                    let book = self.snapshot.worksheet.book.clone();
                                    let sheet = self.snapshot.worksheet.sheet.clone();
                                    let (x_name, y_name) = self.add_curve_columns(
                                        "Digitized",
                                        &xs,
                                        &ys,
                                        &book,
                                        &sheet,
                                    );
                                    let color = "6B5BE0".to_string();
                                    {
                                        let fig = self.active_figure_mut();
                                        fig.plots.push(Plot {
                                            name: "Digitized".into(),
                                            style: format!("Line + symbols · {} pts", pts.len()),
                                            style_kind: "line+symbol".into(),
                                            legend: "Digitized".into(),
                                            color: color.clone(),
                                            symbol: "o".into(),
                                            points: pts.clone(),
                                            line_width: 2.0,
                                            symbol_size: 7.0,
                                            line_style: "solid".into(),
                                            hidden: false,
                                            fill: false,
                                            panel: 0,
                                            ..Plot::default()
                                        });
                                        fig.legend.push(gm_bridge::LegendEntry {
                                            name: "Digitized".into(),
                                            color: color.clone(),
                                            symbol: true,
                                        });
                                    }
                                    self.sync_figures();
                                    if !self.mutate(
                                        "graph.add_plot",
                                        json!({
                                            "sheet": format!("{book}/{sheet}"),
                                            "x": x_name,
                                            "y": y_name,
                                            "legend": "Digitized",
                                            "x_label": x_name,
                                            "y_label": y_name,
                                            "style": "line+symbol",
                                            "color": color,
                                            "symbol": "o",
                                        }),
                                        "Add digitized plot",
                                        cx,
                                    ) {
                                        return;
                                    }
                                    self.mark_dirty();
                                    self.workspace = Workspace::Figure;
                                    self.show_welcome = false;
                                }
                                format!("Digitized {} points from {}", pts.len(), path)
                            }
                            Err(err) => {
                                let clean = err
                                    .strip_prefix("digitize failed: ")
                                    .or_else(|| err.strip_prefix("Digitize failed: "))
                                    .unwrap_or(&err)
                                    .to_string();
                                format!("Digitize failed: {clean}")
                            }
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
                        match result {
                            Ok(res) => {
                                let live_data =
                                    res.get("live").cloned().unwrap_or_else(|| json!({}));
                                let actual_rows = live_data
                                    .get("rows")
                                    .and_then(Value::as_u64)
                                    .unwrap_or(rows as u64);
                                if let Ok(snap) = self.rpc("snapshot.full", json!({}))
                                    && let Ok(snapshot) = Self::snapshot_from_value(snap)
                                {
                                    self.apply_live_snapshot(snapshot, Vec::new(), cx);
                                }
                                let live = &mut self.snapshot.project.live;
                                live.source = source.clone();
                                live.target = format!("{} · {hz} Hz · {actual_rows} rows", target);
                                live.live = true;
                                live.detail = "live feed".into();
                                self.modal = None;
                                self.status_message = Some(format!("Live feed started · {source}"));
                            }
                            Err(err) => {
                                self.notify_error(format!("Live feed failed: {err}"), cx);
                            }
                        }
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
                        let outcome =
                            self.rpc("batch.analysis", json!({"sheets": sheets, "tool": tool}));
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
                        let Some(role) = crate::actions::canonical_column_role(&value) else {
                            if let Some(Modal::Form(f)) = self.modal.as_mut() {
                                f.result = Some(format!("Unknown column type: {value}"));
                            }
                            return;
                        };
                        self.modal = None;
                        self.worksheet_apply_column_field("col_type", role, cx);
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
                        let value = values.first().and_then(|v| v.trim().parse::<f64>().ok());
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
                    FormAction::AxisWidth => {
                        let parsed = values.first().and_then(|v| v.trim().parse::<f64>().ok());
                        let Some(width) = parsed.filter(|w| w.is_finite() && *w > 0.0) else {
                            if let Some(Modal::Form(f)) = self.modal.as_mut() {
                                f.result = Some("Enter a positive number".into());
                            }
                            return;
                        };
                        let width = width.clamp(0.2, 20.0);
                        self.modal = None;
                        if self.has_graph() {
                            self.active_figure_mut().axis_width = width;
                            if !self.mutate(
                                "graph.apply",
                                json!({"fields": {"axis_width": width}}),
                                "Edit axis thickness",
                                cx,
                            ) {
                                return;
                            }
                            self.mark_dirty();
                            self.status_message = Some(format!("Axis thickness → {width:.2}"));
                        }
                        cx.notify();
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
                        if let Some(item) = items.get(p.selected.min(items.len().saturating_sub(1)))
                        {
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
                    "up" | "left" if !p.options.is_empty() => {
                        p.current = if p.current == 0 {
                            p.options.len() - 1
                        } else {
                            p.current - 1
                        };
                    }
                    "down" | "right" if !p.options.is_empty() => {
                        p.current = (p.current + 1) % p.options.len();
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
                    "left" | "right" => {
                        if let Some(field) = form.fields.get_mut(form.active)
                            && !field.options.is_empty()
                        {
                            let pos = field
                                .options
                                .iter()
                                .position(|o| o == &field.value)
                                .unwrap_or(0);
                            let len = field.options.len();
                            let next = if key == "left" {
                                (pos + len - 1) % len
                            } else {
                                (pos + 1) % len
                            };
                            field.value = field.options[next].clone();
                        }
                    }
                    "backspace" => {
                        if let Some(field) = form.fields.get_mut(form.active)
                            && field.options.is_empty()
                        {
                            field.value.pop();
                        }
                    }
                    "space" => {
                        if let Some(field) = form.fields.get_mut(form.active)
                            && field.options.is_empty()
                        {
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
                            if let Some(text) = text
                                && let Some(field) = form.fields.get_mut(form.active)
                                && field.options.is_empty()
                            {
                                field.value.push_str(&text);
                            }
                        }
                    }
                }
                if !matches!(key, "enter" | "escape")
                    && let Some(Modal::Form(slot)) = self.modal.as_mut()
                {
                    *slot = form;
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
                            && (self.prefs.autosave || p.active_field + 1 != 3)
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
                        } else if let Some(field) = p.fields.get_mut(p.active_field) {
                            field.value.push(' ');
                        }
                    }
                    "backspace" => {
                        if p.active_toggle.is_none()
                            && let Some(field) = p.fields.get_mut(p.active_field)
                        {
                            field.value.pop();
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
                            if let Some(text) = text
                                && let Some(field) = p.fields.get_mut(p.active_field)
                            {
                                field.value.push_str(&text);
                            }
                        }
                    }
                }
                if !matches!(key, "enter" | "escape")
                    && let Some(Modal::Preferences(slot)) = self.modal.as_mut()
                {
                    *slot = p;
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
                Modal::Form(f) => f.fields.get(f.active).and_then(|field| {
                    if field.options.is_empty() {
                        Some((format!("form.{}", f.active), field.value.clone()))
                    } else {
                        None
                    }
                }),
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
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"annotation": {"text": ann.text, "x": ann.x, "y": ann.y, "size": ann.size, "bold": ann.bold, "leader": ann.leader, "color": ann.color}}}),
                    "Edit annotation",
                    cx,
                ) {
                    return;
                }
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
                        Modal::Palette(p) if p.query != value => {
                            p.query = value;
                            p.selected = 0;
                        }
                        Modal::Form(f) => {
                            if let Some(field) = f.fields.get_mut(f.active) {
                                field.value = value;
                            }
                        }
                        Modal::Preferences(p) => {
                            if p.active_toggle.is_none()
                                && let Some(field) = p.fields.get_mut(p.active_field)
                            {
                                field.value = value;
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
                    if let Some(buffer) = self.annotation_editing.as_mut()
                        && *buffer != value
                    {
                        *buffer = value;
                    }
                } else if self.editing.as_ref().is_some_and(|edit| edit.text != value) {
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
                        self.worksheet_apply_cell_formula(&text, cx);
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
                        self.worksheet_recompute_counts();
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
                if edit.numeric
                    && !add
                        .chars()
                        .all(|c| c.is_ascii_digit() || ".+-eE".contains(c))
                {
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
        if matches!(id, "fig.zen" | "zen.exit" | "fig-zen" | "zen-exit") {
            self.apply_act(Act::ToggleZen, cx);
            return;
        }
        if !self.mutations_enabled() && ui_click_requires_sidecar(id) {
            self.notify_error(
                "This edit is disabled while the Python sidecar is disconnected. Use Reconnect in the banner to continue.",
                cx,
            );
            return;
        }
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
        if self.handle_v020_ui(id, window, cx) {
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.cell:") {
            let mut parts = rest.split(':');
            if let (Some(r), Some(c)) = (parts.next(), parts.next())
                && let (Ok(r), Ok(c)) = (r.parse::<u32>(), c.parse::<u32>())
            {
                self.select_cell(r, c, cx);
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.cell_edit:") {
            let mut parts = rest.split(':');
            if let (Some(r), Some(c)) = (parts.next(), parts.next())
                && let (Ok(r), Ok(c)) = (r.parse::<u32>(), c.parse::<u32>())
            {
                self.select_cell(r, c, cx);
                self.begin_edit_target(EditTarget::WorksheetCell(r, c));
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
            if parts.len() >= 4
                && let (Ok(row), Ok(col), Ok(x), Ok(y)) = (
                    parts[0].parse::<u32>(),
                    parts[1].parse::<u32>(),
                    parts[2].parse::<f32>(),
                    parts[3].parse::<f32>(),
                )
            {
                self.worksheet_context_cell(row, col, x, y, cx);
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.context_row:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 3
                && let (Ok(row), Ok(x), Ok(y)) = (
                    parts[0].parse::<u32>(),
                    parts[1].parse::<f32>(),
                    parts[2].parse::<f32>(),
                )
            {
                self.worksheet_context_row(row, x, y, cx);
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("ws.context_col:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 3
                && let (Ok(col), Ok(x), Ok(y)) = (
                    parts[0].parse::<u32>(),
                    parts[1].parse::<f32>(),
                    parts[2].parse::<f32>(),
                )
            {
                self.worksheet_context_col(col, x, y, cx);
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
        if let Some(rest) = id.strip_prefix("fig.panel:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let count = self
                    .active_figure()
                    .panels
                    .len()
                    .max(self.active_figure().layer_count as usize)
                    .max(1);
                self.active_panel = idx.min(count - 1);
                self.status_message = Some(format!("Editing panel {}", self.active_panel + 1));
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.gridplot:")
            && let Ok(idx) = rest.parse::<usize>()
            && let Some(plot) = self.active_figure().plots.get(idx)
        {
            let panel = plot.panel as usize;
            let name = plot.name.clone();
            self.selected_plot = Some(idx);
            self.selected_annotation = false;
            self.active_panel = panel;
            self.grid_anchor = None;
            self.status_message = Some(format!(
                "Selected plot {} for grid placement (Panel {})",
                if name.trim().is_empty() {
                    format!("#{}", idx + 1)
                } else {
                    name
                },
                panel + 1
            ));
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.gridspot:") {
            if let Ok(spot) = rest.parse::<usize>() {
                let fig = self.active_figure();
                let rows = fig.layout_rows.max(1) as usize;
                let cols = fig.layout_cols.max(1) as usize;
                if spot >= 1 && spot <= rows * cols {
                    let r = (spot - 1) / cols;
                    let c = (spot - 1) % cols;
                    if let Some((ar, ac)) = self.grid_anchor {
                        let r0 = ar.min(r);
                        let r1 = ar.max(r);
                        let c0 = ac.min(c);
                        let c1 = ac.max(c);
                        let rs = r1 - r0 + 1;
                        let cs = c1 - c0 + 1;
                        let total = fig.panels.len().max(fig.layer_count as usize).max(1);
                        let active = self.active_panel.min(total - 1);
                        let explicit = fig.panels.iter().any(|p| {
                            p.grid_row != 0 || p.grid_col != 0 || p.row_span > 1 || p.col_span > 1
                        });
                        let mut conflict: Option<usize> = None;
                        for (idx, panel) in fig.panels.iter().enumerate() {
                            if idx == active {
                                continue;
                            }
                            let (pr, pc, prs, pcs) = if explicit {
                                (
                                    panel.grid_row as usize,
                                    panel.grid_col as usize,
                                    panel.row_span.max(1) as usize,
                                    panel.col_span.max(1) as usize,
                                )
                            } else {
                                (
                                    (idx / cols.max(1)).min(rows.saturating_sub(1)),
                                    idx % cols.max(1),
                                    1,
                                    1,
                                )
                            };
                            let overlaps =
                                r0 < pr + prs && pr < r0 + rs && c0 < pc + pcs && pc < c0 + cs;
                            if overlaps {
                                conflict = Some(idx + 1);
                                break;
                            }
                        }
                        if let Some(other) = conflict {
                            self.notify_error(
                                format!(
                                    "Grid region r{} c{} ({}×{}) overlaps Panel {}",
                                    r0 + 1,
                                    c0 + 1,
                                    rs,
                                    cs,
                                    other
                                ),
                                cx,
                            );
                            self.grid_anchor = None;
                            cx.notify();
                            return;
                        }
                        self.push_undo();
                        {
                            let fig_mut = self.active_figure_mut();
                            while fig_mut.panels.len() <= active {
                                fig_mut.panels.push(gm_bridge::FigurePanel::default());
                            }
                            let panel = &mut fig_mut.panels[active];
                            panel.grid_row = r0 as u32;
                            panel.grid_col = c0 as u32;
                            panel.row_span = rs as u32;
                            panel.col_span = cs as u32;
                        }
                        if !self.mutate(
                            "graph.apply",
                            json!({
                                "layer": active,
                                "fields": {
                                    "grid_row": r0,
                                    "grid_col": c0,
                                    "grid_row_span": rs,
                                    "grid_col_span": cs,
                                }
                            }),
                            "Place panel on grid",
                            cx,
                        ) {
                            self.grid_anchor = None;
                            return;
                        }
                        self.grid_anchor = None;
                        self.mark_dirty();
                        self.status_message = Some(format!(
                            "Panel {} → r{} c{} ({}×{})",
                            active + 1,
                            r0 + 1,
                            c0 + 1,
                            rs,
                            cs
                        ));
                    } else {
                        self.grid_anchor = Some((r, c));
                        self.active_panel = self.active_panel.min(
                            self.active_figure()
                                .panels
                                .len()
                                .max(self.active_figure().layer_count as usize)
                                .max(1)
                                - 1,
                        );
                        self.status_message = Some(format!(
                            "Grid start spot {} selected — click the end spot",
                            spot
                        ));
                    }
                }
            }
            cx.notify();
            return;
        }
        if id == "fig.grid_add_row" || id == "fig.grid_add_col" {
            let is_row = id == "fig.grid_add_row";
            let (rows, cols) = {
                let fig = self.active_figure();
                (fig.layout_rows.max(1), fig.layout_cols.max(1))
            };
            let (new_rows, new_cols) = if is_row {
                (rows.saturating_add(1).min(32), cols)
            } else {
                (rows, cols.saturating_add(1).min(32))
            };
            self.push_undo();
            {
                let fig_mut = self.active_figure_mut();
                fig_mut.layout_rows = new_rows;
                fig_mut.layout_cols = new_cols;
            }
            if !self.mutate(
                "graph.apply",
                json!({"fields": {"layout_rows": new_rows, "layout_cols": new_cols}}),
                "Grow grid",
                cx,
            ) {
                return;
            }
            self.grid_anchor = None;
            self.mark_dirty();
            self.status_message = Some(format!("Grid → {} × {}", new_rows, new_cols));
            cx.notify();
            return;
        }
        if id == "fig.grid_trim" {
            if !self.mutate("graph.trim_grid", json!({}), "Trim empty grid tracks", cx) {
                return;
            }
            self.grid_anchor = None;
            self.mark_dirty();
            self.status_message = Some("Trimmed empty grid rows/columns".into());
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.field:") {
            let target = match rest {
                "title" => EditTarget::FigureTitle,
                "subtitle" => EditTarget::FigureSubtitle,
                "x_label" => EditTarget::FigureXLabel,
                "y_label" => EditTarget::FigureYLabel,
                "panel_x" => {
                    let count = self
                        .active_figure()
                        .panels
                        .len()
                        .max(self.active_figure().layer_count as usize)
                        .max(1);
                    EditTarget::PanelXLabel(self.active_panel.min(count - 1))
                }
                "panel_y" => {
                    let count = self
                        .active_figure()
                        .panels
                        .len()
                        .max(self.active_figure().layer_count as usize)
                        .max(1);
                    EditTarget::PanelYLabel(self.active_panel.min(count - 1))
                }
                "panel_y2" => {
                    let count = self
                        .active_figure()
                        .panels
                        .len()
                        .max(self.active_figure().layer_count as usize)
                        .max(1);
                    EditTarget::PanelY2Label(self.active_panel.min(count - 1))
                }
                "panel_title" => {
                    let count = self
                        .active_figure()
                        .panels
                        .len()
                        .max(self.active_figure().layer_count as usize)
                        .max(1);
                    EditTarget::PanelTitle(self.active_panel.min(count - 1))
                }
                "panel_subtitle" => {
                    let count = self
                        .active_figure()
                        .panels
                        .len()
                        .max(self.active_figure().layer_count as usize)
                        .max(1);
                    EditTarget::PanelSubtitle(self.active_panel.min(count - 1))
                }
                "x_min" => EditTarget::FigureXMin,
                "x_max" => EditTarget::FigureXMax,
                "y_min" => EditTarget::FigureYMin,
                "y_max" => EditTarget::FigureYMax,
                "layout_rows" => EditTarget::FigureLayoutRows,
                "layout_cols" => EditTarget::FigureLayoutCols,
                "panel_gap_x" => EditTarget::FigurePanelGapX,
                "panel_gap_y" => EditTarget::FigurePanelGapY,
                "y_delta" => EditTarget::FigureYDelta,
                "stack_offset" => EditTarget::FigureStackOffset,
                "layer_y_mode" => {
                    let count = self
                        .active_figure()
                        .panels
                        .len()
                        .max(self.active_figure().layer_count as usize)
                        .max(1);
                    EditTarget::LayerYMode(self.active_panel.min(count - 1))
                }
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
            let is_layer_mode = matches!(target, EditTarget::LayerYMode(_));
            self.begin_edit_target(target);
            if is_layer_mode && self.bridge.is_some() {
                let status = self.status_message.clone();
                if self.refresh_snapshot_from_bridge(cx) {
                    self.status_message = status;
                }
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.selected_plot = Some(idx);
                if let Some(plot) = self.active_figure().plots.get(idx) {
                    self.active_panel = plot.panel as usize;
                }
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
                let (layer, within) = self.plot_bridge_index(idx);
                let mut fill = false;
                if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                    plot.fill = !plot.fill;
                    fill = plot.fill;
                }
                if !self.mutate(
                    "graph.update_plot",
                    json!({"layer": layer, "index": within, "fill": fill}),
                    "Toggle area fill",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message =
                    Some(format!("Area fill {}", if fill { "on" } else { "off" }));
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_delete:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.selected_plot = Some(idx);
                self.selected_annotation = false;
                self.delete_selection(cx);
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_toggle:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let (layer, within) = self.plot_bridge_index(idx);
                let mut hidden = false;
                if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                    plot.hidden = !plot.hidden;
                    hidden = plot.hidden;
                }
                if !self.mutate(
                    "graph.update_plot",
                    json!({"layer": layer, "index": within, "hidden": hidden}),
                    "Toggle series visibility",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Series {}",
                    if hidden { "hidden" } else { "shown" }
                ));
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
        if id == "fig.layer_eye" || id.starts_with("fig.layer_eye:") {
            let layer_idx = id
                .strip_prefix("fig.layer_eye:")
                .and_then(|s| s.parse::<usize>().ok());
            let plot_indices: Vec<usize> = self
                .active_figure()
                .plots
                .iter()
                .enumerate()
                .filter(|(_, p)| layer_idx.is_none_or(|li| p.panel as usize == li))
                .map(|(i, _)| i)
                .collect();
            let any_visible = plot_indices
                .iter()
                .any(|&i| !self.active_figure().plots[i].hidden);
            for &i in &plot_indices {
                self.active_figure_mut().plots[i].hidden = any_visible;
            }
            for &i in &plot_indices {
                let (layer, within) = {
                    let fig = self.active_figure();
                    let li = fig.plots[i].panel as usize;
                    let within = fig
                        .plots
                        .iter()
                        .take(i)
                        .filter(|p| p.panel as usize == li)
                        .count();
                    (li, within)
                };
                if !self.mutate(
                    "graph.update_plot",
                    json!({"layer": layer, "index": within, "hidden": any_visible}),
                    "Toggle layer visibility",
                    cx,
                ) {
                    return;
                }
            }
            self.mark_dirty();
            let layer_name = layer_idx
                .and_then(|li| self.active_figure().panels.get(li).map(|p| p.name.clone()))
                .filter(|name| !name.trim().is_empty())
                .unwrap_or_else(|| self.active_figure().layer_name.clone());
            self.status_message = Some(format!(
                "Layer {layer_name} {}",
                if any_visible { "hidden" } else { "shown" }
            ));
            cx.notify();
            return;
        }
        if id == "fig.axis_style_l" || id == "fig.axis_style_box" || id == "fig.axis_style_two_line"
        {
            if self.has_graph() {
                self.push_undo();
                let style = if id.ends_with("_box") {
                    "box"
                } else if id.ends_with("_two_line") {
                    "two-line"
                } else {
                    "l"
                };
                self.active_figure_mut().axis_style = style.to_string();
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"axis_style": style}}),
                    "Change axis border",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                let label = match style {
                    "box" => "Rectangle axes",
                    "two-line" => "Two-line axes",
                    _ => "Default",
                };
                self.status_message = Some(format!("Axis border → {label}"));
            }
            self.context_menu = None;
            cx.notify();
            return;
        }
        if id == "fig.axis_color" {
            if self.has_graph() {
                self.open_color_picker(ColorTarget::Axis, click_pos);
            }
            self.context_menu = None;
            cx.notify();
            return;
        }
        if id == "fig.axis_width" {
            if self.has_graph() {
                let current = format!("{}", self.active_figure().axis_width);
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Axis thickness".into(),
                    intro: "Stroke width for axes and spines (0.2–20).".into(),
                    fields: vec![FormField {
                        label: "Thickness".into(),
                        value: current,
                        mono: true,
                        options: Vec::new(),
                    }],
                    active: 0,
                    action: FormAction::AxisWidth,
                    result: None,
                }));
            }
            self.context_menu = None;
            cx.notify();
            return;
        }
        if id.starts_with("fig.tick_direction_") {
            if self.has_graph() {
                self.push_undo();
                let direction = id.trim_start_matches("fig.tick_direction_");
                let direction = match direction {
                    "in" => "in",
                    "inout" => "inout",
                    _ => "out",
                };
                self.active_figure_mut().tick_direction = direction.to_string();
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"tick_direction": direction}}),
                    "Change tick direction",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!("Tick direction → {direction}"));
            }
            self.context_menu = None;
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
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"title": "", "show_title": false}}),
                    "Remove title",
                    cx,
                ) {
                    return;
                }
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
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"subtitle": "", "show_subtitle": false}}),
                    "Remove subtitle",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some("Subtitle removed".into());
            }
            cx.notify();
            return;
        }
        if id == "fig.legend_reset_pos" {
            if self.has_graph() {
                self.push_undo();
                let multi_layout = self.active_figure().panels.len() > 1
                    || self.active_figure().graph_type.eq_ignore_ascii_case("grid")
                    || self
                        .active_figure()
                        .graph_type
                        .eq_ignore_ascii_case("stack")
                    || self
                        .active_figure()
                        .graph_type
                        .eq_ignore_ascii_case("x-twin");
                if multi_layout {
                    let total = self.active_figure().panels.len().max(1);
                    let active = self.active_panel.min(total - 1);
                    {
                        let fig = self.active_figure_mut();
                        while fig.panels.len() <= active {
                            fig.panels.push(gm_bridge::FigurePanel::default());
                        }
                        fig.panels[active].legend_x = None;
                        fig.panels[active].legend_y = None;
                        fig.panels[active].legend_anchor = "auto".into();
                    }
                    if !self.mutate(
                        "graph.apply",
                        json!({
                            "layer": active,
                            "fields": {
                                "legend_x": null,
                                "legend_y": null,
                                "legend_anchor": "auto"
                            }
                        }),
                        "Reset legend position",
                        cx,
                    ) {
                        return;
                    }
                } else {
                    let fig = self.active_figure_mut();
                    fig.legend_x = 486.0;
                    fig.legend_y = 88.0;
                    if !self.mutate(
                        "graph.apply",
                        json!({"fields": {"legend_x": 486.0, "legend_y": 88.0}}),
                        "Reset legend position",
                        cx,
                    ) {
                        return;
                    }
                }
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
        if let Some(rest) = id.strip_prefix("fig.move_layer:") {
            let mut parts = rest.splitn(2, ':');
            if let (Some(from), Some(to)) = (parts.next(), parts.next())
                && let (Ok(from), Ok(to)) = (from.parse::<usize>(), to.parse::<usize>())
            {
                self.move_layer(from, to, cx);
            }
            cx.notify();
            return;
        }
        if id == "fig.remove_layer" || id.starts_with("fig.remove_layer:") {
            let fig = self.active_figure();
            let count = fig.layer_count.max(fig.panels.len() as u32).max(1);
            let requested = id
                .strip_prefix("fig.remove_layer:")
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(count as usize - 1);
            let idx = requested.min(count as usize - 1);
            if count <= 1 {
                self.modal = Some(Modal::Info(InfoModal {
                    title: "Layer actions".into(),
                    lines: vec![
                        "This graph has only one layer; a layer cannot be removed.".into(),
                        "Use Add layer to create another layer first.".into(),
                    ],
                }));
            } else {
                self.modal = Some(Modal::Confirm(crate::ConfirmModal {
                    title: "Remove layer".into(),
                    message: "Remove this layer and its plots from the graph?".into(),
                    action: crate::ConfirmAction::RemoveLayer(idx),
                }));
            }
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
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(t) = self.snapshot.analysis.toggles.get_mut(idx)
            {
                t.on = !t.on;
                self.status_message =
                    Some(format!("{} {}", t.label, if t.on { "on" } else { "off" }));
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
                    } else if field.kind == "select"
                        && let Some(f) = self.snapshot.analysis.form.get(idx)
                    {
                        let field = f.clone();
                        self.cycle_analysis_select_pub(idx, &field);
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
                        let points: Vec<[f64; 2]> =
                            xs.iter().zip(ys.iter()).map(|(x, y)| [*x, *y]).collect();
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
                    let labels: Vec<String> =
                        targets.iter().map(|(b, s)| format!("{b} / {s}")).collect();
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
                        options: Vec::new(),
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
                        options: Vec::new(),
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
                    fields: vec![FormField {
                        label: "Name".into(),
                        value: current,
                        mono: false,
                        options: Vec::new(),
                    }],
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
                    fields: vec![FormField {
                        label: "Units".into(),
                        value: current,
                        mono: false,
                        options: Vec::new(),
                    }],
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
                    fields: vec![FormField {
                        label: "Comment".into(),
                        value: current,
                        mono: false,
                        options: Vec::new(),
                    }],
                    active: 0,
                    action: FormAction::ColumnComment,
                    result: None,
                }));
            }
            "ws.col_type_modal" => {
                let raw = self
                    .snapshot
                    .worksheet
                    .columns
                    .get(self.selected_column_index())
                    .map(|c| c.role.clone())
                    .or_else(|| {
                        let role = self.snapshot.worksheet.column_props.role.clone();
                        (!role.trim().is_empty()).then_some(role)
                    })
                    .unwrap_or_else(|| "Y".into());
                let current = crate::actions::canonical_column_role(&raw)
                    .unwrap_or("Y")
                    .to_string();
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Column type".into(),
                    intro: "Choose the column role. Use - to disregard this column in analyses."
                        .into(),
                    fields: vec![FormField {
                        label: "Type".into(),
                        value: current,
                        mono: false,
                        options: crate::actions::COLUMN_ROLE_OPTIONS
                            .iter()
                            .map(|s| s.to_string())
                            .collect(),
                    }],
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
                    fields: vec![FormField {
                        label: "Decimals".into(),
                        value: current,
                        mono: true,
                        options: Vec::new(),
                    }],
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
                    intro: "Expression evaluated over each row, e.g. =0.9*exp(-0.25*A)*sin(2.2*A)"
                        .into(),
                    fields: vec![FormField {
                        label: "Formula".into(),
                        value: if current.is_empty() {
                            "=A*2".into()
                        } else {
                            current
                        },
                        mono: true,
                        options: Vec::new(),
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
                        FormField {
                            label: "Start".into(),
                            value: props.fill_start,
                            mono: true,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Stop".into(),
                            value: props.fill_stop,
                            mono: true,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Values".into(),
                            value: count,
                            mono: true,
                            options: Vec::new(),
                        },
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
                options: Vec::new(),
            },
                        FormField {
                            label: "Last number (inclusive)".into(),
                            value: if props.fill_stop.trim().is_empty() { "10".into() } else { props.fill_stop },
                            mono: true,
                options: Vec::new(),
            },
                        FormField { label: "Step".into(), value: "1".into(), mono: true,
                options: Vec::new(),
            },
                        FormField { label: "Formula of x".into(), value: "x".into(), mono: true,
                options: Vec::new(),
            },
                    ],
                    active: 0,
                    action: FormAction::ColumnFillFormula,
                    result: None,
                }));
            }
            "ws.formula.apply" => {
                let expr = self
                    .snapshot
                    .worksheet
                    .column_props
                    .formula_display
                    .trim()
                    .trim_start_matches('=')
                    .trim()
                    .to_string();
                if expr.is_empty() {
                    self.status_message = Some("No column formula to apply".into());
                    cx.notify();
                } else {
                    self.worksheet_apply_formula(&expr, cx);
                }
            }
            "ws.cell_formula.apply" | "ws.apply_formula" => {
                let expr = self.snapshot.worksheet.formula_text.clone();
                self.worksheet_apply_cell_formula(&expr, cx);
            }
            "ws.formula.cancel" => {
                let val = self.snapshot.worksheet.formula_value.clone();
                self.snapshot.worksheet.formula_text = val;
                cx.notify();
            }
            "ws.formula.preview" => {
                let expr = self
                    .snapshot
                    .worksheet
                    .column_props
                    .formula_display
                    .trim()
                    .trim_start_matches('=')
                    .trim()
                    .to_string();
                if expr.is_empty() {
                    self.status_message = Some("No column formula to preview".into());
                    cx.notify();
                    return;
                }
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
                self.move_selected_column(-1, cx);
            }
            "ws.move_col_right" => {
                self.move_selected_column(1, cx);
            }
            "ws.col_type" => {
                let idx = self.selected_column_index();
                let current = self
                    .snapshot
                    .worksheet
                    .columns
                    .get(idx)
                    .map(|c| c.role.clone())
                    .unwrap_or_else(|| "Y".into());
                let current = crate::actions::canonical_column_role(&current).unwrap_or("Y");
                let pos = crate::actions::COLUMN_ROLE_OPTIONS
                    .iter()
                    .position(|r| *r == current)
                    .unwrap_or(1);
                let next = crate::actions::COLUMN_ROLE_OPTIONS
                    [(pos + 1) % crate::actions::COLUMN_ROLE_OPTIONS.len()];
                self.worksheet_apply_column_field("col_type", next, cx);
            }
            "ws.inspector.close" => {
                self.inspector_open = false;
                cx.notify();
            }
            "ws.add_sheet" => self.add_sheet(cx),
            "ws.add_workbook" => self.add_workbook(cx),
            "ws.linked" => {
                let linked = !self.snapshot.worksheet.linked;
                self.snapshot.worksheet.linked = linked;
                self.view_sync("worksheet.set_linked", json!({"linked": linked}));
                if linked {
                    let sel = self.snapshot.worksheet.selection.clone();
                    let sheet = format!(
                        "{}/{}",
                        self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
                    );
                    let selected_cols = self.selected_column_indices();
                    self.view_sync(
                        "worksheet.select",
                        json!({
                            "sheet": sheet,
                            "active_row": sel.active_row,
                            "active_col": sel.active_col,
                            "row_start": sel.row_start,
                            "row_end": sel.row_end,
                            "col_start": sel.col_start,
                            "col_end": sel.col_end,
                            "column_selection": sel.column_selection,
                            "selected_columns": selected_cols,
                        }),
                    );
                    self.refresh_snapshot_from_bridge(cx);
                    self.snapshot.worksheet.linked = true;
                } else {
                    self.snapshot.worksheet.brushed_rows.clear();
                    for fig in self.figures.iter_mut() {
                        for plot in fig.plots.iter_mut() {
                            plot.brushed_points.clear();
                        }
                    }
                    if self.bridge.is_some() {
                        self.refresh_snapshot_from_bridge(cx);
                    }
                    self.snapshot.worksheet.linked = false;
                }
                self.status_message = Some(format!(
                    "Linked brushing {}",
                    if linked { "on" } else { "off" }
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
                            if self.snapshot.worksheet.linked {
                                "on"
                            } else {
                                "off"
                            }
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
                match self.rpc("console.script.create", json!({})) {
                    Ok(result) => {
                        let name = result
                            .get("name")
                            .and_then(Value::as_str)
                            .unwrap_or("script.py")
                            .to_string();
                        let path = result
                            .get("path")
                            .and_then(Value::as_str)
                            .unwrap_or("")
                            .to_string();
                        self.snapshot.console.scripts.push(gm_bridge::ScriptCard {
                            name: name.clone(),
                            meta: "new script · empty".into(),
                            kind: "script".into(),
                            active: false,
                            playable: true,
                            path,
                        });
                        self.snapshot.console.script_files =
                            self.snapshot.console.script_files.max(1) + 1;
                        self.status_message = Some(format!("Created {name}"));
                    }
                    Err(err) if self.bridge.is_some() => {
                        self.notify_error(format!("Create script failed: {err}"), cx);
                    }
                    Err(_) => {
                        let name = format!("script_{}.py", self.snapshot.console.scripts.len() + 1);
                        self.snapshot.console.scripts.push(gm_bridge::ScriptCard {
                            name: name.clone(),
                            meta: "new script · empty".into(),
                            kind: "script".into(),
                            active: false,
                            playable: false,
                            path: String::new(),
                        });
                        self.status_message = Some(format!("Created {name}"));
                    }
                }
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
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(r) = self.snapshot.console.api_refs.get(idx).cloned()
            {
                self.snapshot.console.input = r.call;
                self.begin_console_input();
                cx.notify();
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
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(item) = self.snapshot.timeline.selected.affects.get(idx).cloned()
            {
                if item.tone == "amber" || item.icon == "chart-spline" {
                    self.workspace = Workspace::Figure;
                } else {
                    self.workspace = Workspace::Worksheet;
                }
                self.status_message = Some(format!("Opened {}", item.title));
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("tl.branch_step:") {
            self.goto_timeline_step(rest, cx);
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.used_by:") {
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(item) = self.snapshot.explorer.used_by.get(idx).cloned()
            {
                if item.tone == "violet" {
                    self.workspace = Workspace::Analysis;
                } else {
                    self.workspace = Workspace::Figure;
                }
                self.status_message = Some(format!("Opened {}", item.title));
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("graph.rename:") {
            if let Ok(index) = rest.parse::<usize>()
                && let Some(graph) = self.snapshot.project.graphs.get(index).cloned()
            {
                self.explorer_selected_kind = "graph".into();
                self.explorer_selected_name = graph.name;
                self.open_rename_modal();
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("graph.delete:") {
            if let Ok(index) = rest.parse::<usize>()
                && let Some(graph) = self.snapshot.project.graphs.get(index).cloned()
            {
                self.explorer_selected_kind = "graph".into();
                self.explorer_selected_name = graph.name;
                self.open_delete_confirm();
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("exp.context:") {
            let parts: Vec<&str> = rest.split(':').collect();
            if parts.len() >= 4 {
                let kind = parts[0].to_string();
                let label = parts[1..parts.len() - 2].join(":");
                let x: f32 = parts[parts.len() - 2].parse().unwrap_or(320.0);
                let y: f32 = parts[parts.len() - 1].parse().unwrap_or(220.0);
                self.explorer_selected_kind = kind.clone();
                self.explorer_selected_name = label.clone();
                for row in self.snapshot.explorer.tree.iter_mut() {
                    row.selected = row.kind == kind && row.label == label;
                }
                match kind.as_str() {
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
                    }
                    "sheet" | "workbook" | "project" | "group" | "script" => {}
                    _ => {}
                }
                self.refresh_explorer_object();
                let mut items = Vec::new();
                let renameable = matches!(kind.as_str(), "graph" | "sheet" | "script" | "workbook");
                let duplicateable = matches!(kind.as_str(), "graph" | "sheet" | "script");
                let deleteable = matches!(kind.as_str(), "graph" | "sheet" | "script" | "workbook");
                if matches!(kind.as_str(), "graph" | "sheet" | "script" | "workbook") {
                    items.push(crate::ContextMenuItem {
                        label: match kind.as_str() {
                            "graph" => "Open graph".into(),
                            "sheet" => "Open sheet".into(),
                            "workbook" => "Open workbook".into(),
                            "script" => "Open script".into(),
                            _ => "Open".into(),
                        },
                        action: Some("exp.action:open".into()),
                        shortcut: None,
                        danger: false,
                    });
                }
                if renameable {
                    items.push(crate::ContextMenuItem {
                        label: "Rename…".into(),
                        action: Some("exp.action:rename".into()),
                        shortcut: Some("F2".into()),
                        danger: false,
                    });
                }
                if duplicateable {
                    items.push(crate::ContextMenuItem {
                        label: "Duplicate".into(),
                        action: Some("exp.action:duplicate".into()),
                        shortcut: None,
                        danger: false,
                    });
                }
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
                if deleteable {
                    items.push(crate::ContextMenuItem {
                        label: format!(
                            "Delete {}…",
                            match kind.as_str() {
                                "graph" => "graph",
                                "sheet" => "worksheet",
                                "workbook" => "workbook",
                                _ => "script",
                            }
                        ),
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
                "open" => match self.explorer_selected_kind.as_str() {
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
                        if let Some(idx) = self
                            .snapshot
                            .console
                            .scripts
                            .iter()
                            .position(|s| s.name == self.explorer_selected_name)
                        {
                            self.selected_script = Some(idx);
                        }
                        self.workspace = Workspace::Console;
                        self.show_welcome = false;
                    }
                    "workbook" => {
                        self.workspace = Workspace::Explorer;
                    }
                    _ => {}
                },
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
        }
    }

    pub(crate) fn open_font_picker(
        &mut self,
        target: crate::QuickTarget,
        position: Option<(f32, f32)>,
    ) {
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
        if !self.require_mutations_silent("Change font") {
            return;
        }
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
        if !self.mutate_silent(
            "graph.apply",
            json!({"fields": {key: family}}),
            "Change font",
        ) {
            return;
        }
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

    pub(crate) fn open_color_picker(&mut self, target: ColorTarget, position: Option<(f32, f32)>) {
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
            ColorTarget::Axis => Some(self.active_figure().axis_color.clone())
                .filter(|c| !c.trim().is_empty())
                .or_else(|| Some("18222F".into())),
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
        if !self.apply_color(&picker.target, &hex) {
            return;
        }
        self.color_picker = None;
        self.status_message = Some(format!("Color → #{hex}"));
        cx.notify();
    }

    pub(crate) fn apply_color(&mut self, target: &ColorTarget, hex: &str) -> bool {
        if !self.require_mutations_silent("Change color") {
            return false;
        }
        let ok = match target {
            ColorTarget::Plot(idx) => {
                let (layer, within) = self.plot_bridge_index(*idx);
                if let Some(plot) = self.active_figure_mut().plots.get_mut(*idx) {
                    plot.color = hex.to_string();
                }
                if let Some(entry) = self.active_figure_mut().legend.get_mut(*idx) {
                    entry.color = hex.to_string();
                }
                self.mutate_silent(
                    "graph.update_plot",
                    json!({"layer": layer, "index": within, "color": hex}),
                    "Change plot color",
                )
            }
            ColorTarget::Annotation => {
                let fig = self.active_figure_mut();
                fig.annotation.color = hex.to_string();
                let ann = fig.annotation.clone();
                self.mutate_silent(
                    "graph.apply",
                    json!({"fields": {"annotation": {"text": ann.text, "x": ann.x, "y": ann.y, "size": ann.size, "bold": ann.bold, "leader": ann.leader, "color": ann.color, "leader_x": ann.leader_x, "leader_y": ann.leader_y}}}),
                    "Change annotation color",
                )
            }
            ColorTarget::Axis => {
                self.active_figure_mut().axis_color = hex.to_string();
                self.mutate_silent(
                    "graph.apply",
                    json!({"fields": {"axis_color": hex}}),
                    "Change axis color",
                )
            }
        };
        if ok {
            self.mark_dirty();
        }
        ok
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
            if let Ok(idx) = rest.parse::<usize>()
                && let Some(hex) = COLOR_PRESETS.get(idx)
            {
                if !self.apply_color(&picker.target, hex) {
                    return;
                }
                self.color_picker = None;
                self.status_message = Some(format!("Color → #{hex}"));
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
                    if !self.apply_color(&picker.target, &hex) {
                        return;
                    }
                    self.color_picker = None;
                    self.status_message = Some(format!("Color → #{hex}"));
                } else {
                    self.status_message =
                        Some("Slot is empty — click Save current, then pick a slot".into());
                }
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("color.clear:")
            && let Ok(idx) = rest.parse::<usize>()
            && let Some(slot) = self.prefs.color_slots.get_mut(idx)
        {
            slot.clear();
            crate::actions::save_preferences(&self.prefs);
            self.status_message = Some(format!("Cleared slot {}", idx + 1));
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

    pub(crate) fn apply_plot_symbol(&mut self, idx: usize, symbol: &str) -> bool {
        if !self.require_mutations_silent("Change marker") {
            return false;
        }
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
        let (layer, within) = self.plot_bridge_index(idx);
        if let Some(entry) = self.active_figure_mut().legend.get_mut(idx) {
            entry.symbol = !token.is_empty();
        }
        if !self.mutate_silent(
            "graph.update_plot",
            json!({"layer": layer, "index": within, "symbol": token}),
            "Change marker",
        ) {
            return false;
        }
        self.mark_dirty();
        self.status_message = Some(format!(
            "Marker → {}",
            if token.is_empty() { "none" } else { &token }
        ));
        true
    }

    pub(crate) fn apply_plot_line_style(&mut self, idx: usize, style: &str) -> bool {
        if !self.require_mutations_silent("Change line style") {
            return false;
        }
        let Some((token, label)) = gm_figure::LINE_STYLE_OPTIONS
            .iter()
            .find(|(token, _)| *token == style)
            .copied()
        else {
            return false;
        };
        let (layer, within) = self.plot_bridge_index(idx);
        if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
            plot.line_style = token.to_string();
        }
        if !self.mutate_silent(
            "graph.update_plot",
            json!({"layer": layer, "index": within, "line_style": token}),
            "Change line style",
        ) {
            return false;
        }
        self.mark_dirty();
        self.status_message = Some(format!("Line style → {label}"));
        true
    }

    pub(crate) fn handle_marker_action(&mut self, id: &str, _cx: &mut Context<Self>) {
        let Some(picker) = self.marker_picker.clone() else {
            return;
        };
        if let Some(rest) = id.strip_prefix("marker.pick:")
            && let Ok(index) = rest.parse::<usize>()
            && let Some(token) = gm_figure::MARKER_TOKENS.get(index).copied()
        {
            if !self.apply_plot_symbol(picker.plot_index, token) {
                return;
            }
            self.marker_picker = None;
        }
    }

    pub(crate) fn handle_quick_action(&mut self, action: &str, cx: &mut Context<Self>) {
        let Some(qs) = self.quick_settings.clone() else {
            return;
        };
        let target = qs.target;
        if action == "quick.series_line_menu" {
            if matches!(target, crate::QuickTarget::PlotSeries(_))
                && let Some(open) = self.quick_settings.as_mut()
            {
                open.line_menu_open = !open.line_menu_open;
            }
            return;
        }
        if let Some(token) = action.strip_prefix("quick.series_line:") {
            if let crate::QuickTarget::PlotSeries(idx) = target {
                if !self.apply_plot_line_style(idx, token) {
                    return;
                }
                if let Some(open) = self.quick_settings.as_mut() {
                    open.line_menu_open = false;
                }
            }
            return;
        }
        if action == "quick.axis_style_menu" {
            if let Some(open) = self.quick_settings.as_mut() {
                open.axis_style_menu_open = !open.axis_style_menu_open;
                open.tick_menu_open = false;
            }
            return;
        }
        if action == "quick.tick_menu" {
            if let Some(open) = self.quick_settings.as_mut() {
                open.tick_menu_open = !open.tick_menu_open;
                open.axis_style_menu_open = false;
            }
            return;
        }
        if let Some(raw) = action.strip_prefix("quick.axis_style:") {
            let (value, label) = match raw {
                "two-line" | "two_line" => ("two-line", "Two-line axes"),
                "box" | "rectangle" => ("box", "Rectangle axes"),
                _ => ("l", "Default"),
            };
            if self.has_graph() {
                self.push_undo();
                self.active_figure_mut().axis_style = value.to_string();
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"axis_style": value}}),
                    "Change axis border",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!("Border style → {label}"));
            }
            if let Some(open) = self.quick_settings.as_mut() {
                open.axis_style_menu_open = false;
            }
            return;
        }
        if let Some(raw) = action.strip_prefix("quick.tick_direction:") {
            let value = match raw {
                "in" => "in",
                "inout" | "middle" => "inout",
                _ => "out",
            };
            let label = match value {
                "in" => "In",
                "inout" => "Middle",
                _ => "Out",
            };
            if self.has_graph() {
                self.push_undo();
                self.active_figure_mut().tick_direction = value.to_string();
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"tick_direction": value}}),
                    "Change tick direction",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!("Tick direction → {label}"));
            }
            if let Some(open) = self.quick_settings.as_mut() {
                open.tick_menu_open = false;
            }
            return;
        }
        match action {
            "quick.axis_color" => {
                self.open_color_picker(ColorTarget::Axis, Some((qs.x + 258.0, qs.y + 34.0)));
            }
            "quick.axis_width" => {
                self.begin_edit_target(EditTarget::AxisWidth);
                self.status_message = Some("Edit axis thickness and press Enter".into());
            }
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
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {key: value}}),
                    "Change font size",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
            }
            "quick.minor_ticks_down" | "quick.minor_ticks_up" => {
                let is_x = matches!(target, crate::QuickTarget::XTicks);
                let delta: i32 = if action == "quick.minor_ticks_up" {
                    1
                } else {
                    -1
                };
                let base = {
                    let fig = self.active_figure();
                    if is_x {
                        fig.x_minor_tick_count.clamp(1, 12)
                    } else {
                        fig.y_minor_tick_count.clamp(1, 12)
                    }
                };
                let value = (base as i32 + delta).clamp(1, 12) as u32;
                let key = if is_x {
                    "x_minor_tick_count"
                } else {
                    "y_minor_tick_count"
                };
                {
                    let fig = self.active_figure_mut();
                    if is_x {
                        fig.x_minor_tick_count = value;
                    } else {
                        fig.y_minor_tick_count = value;
                    }
                }
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {key: value}}),
                    "Change minor ticks",
                    cx,
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!("Minor ticks → {value}"));
            }
            "quick.ticks_down" | "quick.ticks_up" => {
                let is_x = matches!(target, crate::QuickTarget::XTicks);
                let delta: i32 = if action == "quick.ticks_up" { 1 } else { -1 };
                let base = {
                    let fig = self.active_figure();
                    if is_x {
                        if fig.x_tick_count == 0 {
                            5
                        } else {
                            fig.x_tick_count
                        }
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
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {key: value}}),
                    "Change tick count",
                    cx,
                ) {
                    return;
                }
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
                    let (layer, within) = self.plot_bridge_index(idx);
                    let delta = if action == "quick.series_size_up" {
                        1.0
                    } else {
                        -1.0
                    };
                    let Some(value) = self.active_figure_mut().plots.get_mut(idx).map(|plot| {
                        plot.symbol_size = (plot.symbol_size + delta).clamp(1.0, 40.0);
                        plot.symbol_size
                    }) else {
                        return;
                    };
                    if !self.mutate(
                        "graph.update_plot",
                        json!({"layer": layer, "index": within, "symbol_size": value}),
                        "Change marker size",
                        cx,
                    ) {
                        return;
                    }
                    self.mark_dirty();
                    self.status_message = Some(format!("Marker size → {value:.1}"));
                }
            }
            "quick.series_width_down" | "quick.series_width_up" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    let (layer, within) = self.plot_bridge_index(idx);
                    let delta = if action == "quick.series_width_up" {
                        0.5
                    } else {
                        -0.5
                    };
                    let Some(value) = self.active_figure_mut().plots.get_mut(idx).map(|plot| {
                        plot.line_width = (plot.line_width + delta).clamp(0.5, 20.0);
                        plot.line_width
                    }) else {
                        return;
                    };
                    if !self.mutate(
                        "graph.update_plot",
                        json!({"layer": layer, "index": within, "line_width": value}),
                        "Change line width",
                        cx,
                    ) {
                        return;
                    }
                    self.mark_dirty();
                    self.status_message = Some(format!("Line width → {value:.1}"));
                }
            }
            "quick.series_toggle" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    let (layer, within) = self.plot_bridge_index(idx);
                    let mut hidden = false;
                    if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                        plot.hidden = !plot.hidden;
                        hidden = plot.hidden;
                    }
                    if !self.mutate(
                        "graph.update_plot",
                        json!({"layer": layer, "index": within, "hidden": hidden}),
                        "Toggle series visibility",
                        cx,
                    ) {
                        return;
                    }
                    self.mark_dirty();
                }
            }
            "quick.series_fill" => {
                if let crate::QuickTarget::PlotSeries(idx) = target {
                    let (layer, within) = self.plot_bridge_index(idx);
                    let mut fill = false;
                    if let Some(plot) = self.active_figure_mut().plots.get_mut(idx) {
                        plot.fill = !plot.fill;
                        fill = plot.fill;
                    }
                    if !self.mutate(
                        "graph.update_plot",
                        json!({"layer": layer, "index": within, "fill": fill}),
                        "Toggle area fill",
                        cx,
                    ) {
                        return;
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

fn ui_click_requires_sidecar(id: &str) -> bool {
    id == "fig.add_layer"
        || id == "fig.add_plot"
        || id == "fig.ann_delete"
        || id == "fig.ann_copy"
        || id == "fig.remove_layer"
        || id == "fig.axis_style_l"
        || id == "fig.axis_style_box"
        || id == "fig.axis_style_two_line"
        || id == "fig.title_delete"
        || id == "fig.subtitle_delete"
        || id == "fig.legend_reset_pos"
        || id == "fig.layer_eye"
        || id.starts_with("fig.layer_eye:")
        || id.starts_with("fig.plot_fill:")
        || id.starts_with("fig.plot_delete:")
        || id.starts_with("fig.plot_toggle:")
        || id.starts_with("fig.move_layer:")
        || id.starts_with("fig.remove_layer:")
        || id.starts_with("fig.refline_delete:")
        || id.starts_with("fig.tick_direction_")
        || id.starts_with("fig.panel:")
        || id.starts_with("fig.gridspot:")
        || id == "fig.grid_add_row"
        || id == "fig.grid_add_col"
        || id == "fig.grid_trim"
        || id.starts_with("quick.axis_style:")
        || id.starts_with("quick.tick_direction:")
        || id.starts_with("quick.series_line:")
        || id.starts_with("sel.")
        || id.starts_with("fig.plot_style:")
        || id.starts_with("fig.plot_opt:")
        || id.starts_with("fig.inset_")
        || id.starts_with("fig.comp_")
        || id.starts_with("fig.date_axis_")
        || id == "ws.formula.edit"
        || id == "ws.formula.revert"
        || id == "ws.formula.auto"
        || id == "ws.formula.policy"
        || id.starts_with("ws.col_date:")
        || id.starts_with("ana.recipe.validate")
        || id.starts_with("ana.recipe.run")
        || id.starts_with("ana.recipe.batch")
        || id.starts_with("ana.recipe.cancel")
        || id.starts_with("ana.recipe.save")
        || id.starts_with("ana.recipe.edit")
        || id == "netcdf.import"
        || id == "ws.linked"
        || id.starts_with("ws.col:")
        || id.starts_with("ws.field:")
        || id.starts_with("exp.action:")
        || id.starts_with("exp.context:")
        || id.starts_with("graph.rename:")
        || id.starts_with("graph.delete:")
        || id.starts_with("exp.field:")
        || id.starts_with("exp.plot_col:")
}

#[cfg(test)]
mod click_guard_tests {
    use super::ui_click_requires_sidecar;

    #[test]
    fn mutating_click_ids_are_blocked_while_disconnected() {
        for id in [
            "fig.plot_fill:0",
            "fig.plot_toggle:2",
            "fig.layer_eye",
            "fig.title_delete",
            "ws.linked",
            "exp.action:delete",
        ] {
            assert!(ui_click_requires_sidecar(id), "{id}");
        }
        for id in [
            "workspace:timeline",
            "ws.tab:1",
            "fig.section:2",
            "quick.close",
            "banner-reconnect",
        ] {
            assert!(!ui_click_requires_sidecar(id), "{id}");
        }
    }
}
