//! Embedded Python console workspace: scripts/macros, transcript, prompt with
//! completions and the live session inspector.

use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, Div, Entity, FontWeight, IntoElement, ParentElement, Rgba, SharedString, Styled,
    div, rgb,
};

use gm_bridge::{Console, ConsoleBlock, ScriptCard};
use gm_ui::{
    ActionDispatch, BadgeTone, FONT_MONO, FONT_SANS, TextInputState, Theme, badge, click_action,
    icon, micro_small, one_line,
};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum ConsoleRunPhase {
    #[default]
    Idle,
    Running,
    Stopping,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum RunAction {
    Started { code: String },
    EmptyInput,
    Busy,
    InterruptRequested { code: String },
    NothingToStop,
    Completed { code: String, interrupted: bool },
    NoCompletion,
}

/// Pure state machine for one embedded-console command request.
///
/// A request stays pending while an interrupt is requested so the response
/// still pairs with the code that produced it; a second run is rejected until
/// the pending response is consumed.
#[derive(Clone, Debug, Default)]
pub struct ConsoleRunState {
    phase: ConsoleRunPhase,
    pending_code: Option<String>,
}

impl ConsoleRunState {
    pub fn phase(&self) -> ConsoleRunPhase {
        self.phase
    }

    pub fn pending_code(&self) -> Option<&str> {
        self.pending_code.as_deref()
    }

    pub fn is_running(&self) -> bool {
        self.phase == ConsoleRunPhase::Running
    }

    pub fn request_run(&mut self, code: &str) -> RunAction {
        if code.trim().is_empty() {
            return RunAction::EmptyInput;
        }
        if self.pending_code.is_some() {
            return RunAction::Busy;
        }
        self.phase = ConsoleRunPhase::Running;
        self.pending_code = Some(code.to_string());
        RunAction::Started {
            code: code.to_string(),
        }
    }

    pub fn request_interrupt(&mut self) -> RunAction {
        match (&self.phase, &self.pending_code) {
            (ConsoleRunPhase::Running, Some(code)) => {
                self.phase = ConsoleRunPhase::Stopping;
                RunAction::InterruptRequested { code: code.clone() }
            }
            _ => RunAction::NothingToStop,
        }
    }

    pub fn finish(&mut self) -> RunAction {
        let Some(code) = self.pending_code.take() else {
            self.phase = ConsoleRunPhase::Idle;
            return RunAction::NoCompletion;
        };
        let interrupted = self.phase == ConsoleRunPhase::Stopping;
        self.phase = ConsoleRunPhase::Idle;
        RunAction::Completed { code, interrupted }
    }
}

pub fn script_matches_filter(card: &ScriptCard, filter: &str) -> bool {
    let q = filter.trim().to_lowercase();
    q.is_empty() || card.name.to_lowercase().contains(&q) || card.meta.to_lowercase().contains(&q)
}

pub fn script_group(card: &ScriptCard) -> &'static str {
    if card.kind == "macro" {
        "MACROS"
    } else {
        "SCRIPTS"
    }
}

pub fn output_title(title: &str) -> &str {
    title.trim_start_matches("RESULT").trim()
}

pub fn recorder_is_active(state: &str) -> bool {
    state.contains("REC")
}

pub fn recorder_button_label(state: &str) -> &'static str {
    if recorder_is_active(state) {
        "Stop"
    } else {
        "Record"
    }
}

fn panel_header(
    icon_name: &'static str,
    title: impl Into<SharedString>,
    th: Theme,
    right: Option<AnyElement>,
) -> Div {
    let title: SharedString = title.into();
    let mut row = div()
        .h(px(42.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(12.0))
        .bg(th.bg_chrome())
        .border_b_1()
        .border_color(th.border_subtle())
        .child(icon(icon_name, 15.0, th.accent_text()))
        .child(one_line(title, 12.5, 600.0, th.text_primary()));
    if let Some(right) = right {
        row = row.child(div().flex_1()).child(right);
    }
    row
}

fn scripts_panel(
    c: &Console,
    th: Theme,
    dispatch: &ActionDispatch,
    filter: &str,
    filter_focused: bool,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let mut list = div().flex().flex_col().pt(px(4.0));
    let mut current_group = "";
    for (idx, card) in c.scripts.iter().enumerate() {
        if !script_matches_filter(card, filter) {
            continue;
        }
        let group = script_group(card);
        if group != current_group {
            current_group = group;
            if group == "SCRIPTS" {
                list = list.child(div().h(px(10.0)));
            }
            list = list.child(
                div()
                    .h(px(26.0))
                    .px(px(16.0))
                    .flex()
                    .items_center()
                    .child(micro_small(group, th.text_tertiary())),
            );
        }
        let active = card.active;
        let (bg, border, title_color, icon_color, meta_color): (
            Option<Rgba>,
            Option<Rgba>,
            Rgba,
            Rgba,
            Rgba,
        ) = if active {
            (
                Some(th.accent_soft()),
                Some(th.accent_border()),
                th.text_primary(),
                th.accent_text(),
                th.text_tertiary(),
            )
        } else {
            (
                None,
                None,
                th.text_secondary(),
                th.text_tertiary(),
                th.text_tertiary(),
            )
        };
        let mut row = div()
            .id(SharedString::from(format!("con-script-{}", idx)))
            .cursor_pointer()
            .hover(move |s| s.bg(th.bg_hover()))
            .on_click(click_action(dispatch, format!("con.script:{idx}")))
            .h(px(42.0))
            .mx(px(8.0))
            .mb(px(1.0))
            .px(px(8.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .rounded(px(7.0))
            .child(icon(
                if card.kind == "macro" {
                    "bookmark"
                } else {
                    "file-code"
                },
                14.0,
                icon_color,
            ))
            .child(
                div()
                    .flex_1()
                    .min_w(px(0.0))
                    .flex()
                    .flex_col()
                    .gap(px(2.0))
                    .child(one_line(card.name.clone(), 11.5, 600.0, title_color))
                    .child(one_line(card.meta.clone(), 9.5, 400.0, meta_color)),
            );
        if card.playable {
            row = row.child(icon("play", 12.0, th.accent_text()));
        }
        if let Some(bg) = bg {
            row = row.bg(bg);
        }
        if let Some(border) = border {
            row = row.border_1().border_color(border);
        }
        list = list.child(row);
    }

    // History.
    list = list.child(
        div()
            .h(px(26.0))
            .px(px(16.0))
            .flex()
            .items_center()
            .child(micro_small("HISTORY", th.text_tertiary())),
    );
    for (i, entry) in c.history.iter().enumerate() {
        let selected = i == 0;
        let mut row = div()
            .id(SharedString::from(format!("con-history-{i}")))
            .cursor_pointer()
            .hover(move |s| s.bg(th.bg_hover()))
            .on_click(click_action(dispatch, format!("con.history:{i}")))
            .h(px(24.0))
            .mx(px(8.0))
            .px(px(8.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .rounded(px(5.0))
            .child(icon(
                "corner-down-right",
                11.0,
                if selected {
                    th.text_secondary()
                } else {
                    th.text_muted()
                },
            ))
            .child(
                div()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5))
                    .text_color(if selected {
                        th.text_secondary()
                    } else {
                        th.text_tertiary()
                    })
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(entry.command.clone()),
            );
        if selected {
            row = row.bg(th.bg_card());
        }
        list = list.child(row);
    }

    let folder = div()
        .mx(px(10.0))
        .mb(px(10.0))
        .h(px(87.0))
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_card())
        .px(px(10.0))
        .py(px(10.0))
        .flex()
        .flex_col()
        .gap(px(5.0))
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .child(icon("folder-open", 13.0, th.text_secondary()))
                .child(one_line("Script folder", 11.0, 600.0, th.text_primary()))
                .child(div().flex_1())
                .child(badge(
                    format!("{} FILES", c.script_files),
                    BadgeTone::Neutral,
                    th,
                    20.0,
                )),
        )
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .text_color(th.text_tertiary())
                .child(c.script_folder.clone()),
        )
        .child(
            div()
                .id("con-open-folder")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "con.folder"))
                .mt(px(2.0))
                .h(px(26.0))
                .w_full()
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .flex()
                .items_center()
                .justify_center()
                .gap(px(6.0))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(500.0))
                .text_color(th.text_primary())
                .child(icon("folder-open", 14.0, th.text_primary()))
                .child("Open scripts folder"),
        );

    div()
        .w(px(244.0))
        .h_full()
        .flex_none()
        .bg(th.bg_panel())
        .border_r_1()
        .border_color(th.border_subtle())
        .flex()
        .flex_col()
        .child(panel_header(
            "braces",
            "Scripts & macros",
            th,
            Some(
                div()
                    .size(px(24.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(
                        div()
                            .id("con-script-add")
                            .cursor_pointer()
                            .on_click(click_action(dispatch, "con.script.add"))
                            .child(icon("plus", 14.0, th.text_tertiary())),
                    )
                    .into_any_element(),
            ),
        ))
        .child(
            div()
                .h(px(44.0))
                .px(px(10.0))
                .py(px(8.0))
                .flex_none()
                .child(
                    div()
                        .h(px(28.0))
                        .w_full()
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(7.0))
                        .px(px(8.0))
                        .child(icon("search", 13.0, th.text_tertiary()))
                        .child({
                            let mut field = div()
                                .id("con-filter")
                                .cursor_pointer()
                                .on_click(click_action(dispatch, "con.field:filter"))
                                .flex()
                                .flex_row()
                                .items_center()
                                .gap(px(1.0));
                            if filter_focused {
                                if let Some(state) = input_state {
                                    field =
                                        field.child(gm_ui::active_input(state, th, false, 11.0));
                                } else {
                                    field = field
                                        .font_family(FONT_SANS)
                                        .text_size(px(11.0))
                                        .text_color(th.text_primary())
                                        .child(filter.to_string());
                                }
                            } else if filter.is_empty() {
                                field = field
                                    .font_family(FONT_SANS)
                                    .text_size(px(11.0))
                                    .font_weight(FontWeight(400.0))
                                    .text_color(th.text_tertiary())
                                    .child("Filter scripts…");
                            } else {
                                field = field
                                    .font_family(FONT_SANS)
                                    .text_size(px(11.0))
                                    .font_weight(FontWeight(400.0))
                                    .text_color(th.text_primary())
                                    .child(filter.to_string());
                            }
                            field
                        }),
                ),
        )
        .child(div().flex_1().min_h(px(0.0)).overflow_hidden().child(list))
        .child(folder)
}

fn command_row(
    prompt: &'static str,
    text: &str,
    prompt_color: Rgba,
    text_color: Rgba,
    th: Theme,
) -> Div {
    div()
        .h(px(21.0))
        .flex()
        .flex_row()
        .items_start()
        .child(
            div()
                .w(px(24.0))
                .flex_none()
                .font_family(FONT_MONO)
                .text_size(px(11.5))
                .line_height(px(18.0))
                .text_color(prompt_color)
                .child(prompt),
        )
        .child(
            div()
                .flex_1()
                .font_family(FONT_MONO)
                .text_size(px(11.5))
                .line_height(px(18.0))
                .text_color(text_color)
                .whitespace_nowrap()
                .overflow_hidden()
                .child(text.to_string()),
        )
        .child(div().w(px(1.0)).h(px(1.0)).bg(th.bg_base()))
}

fn output_card(block: &ConsoleBlock, th: Theme) -> Div {
    if let ConsoleBlock::OutputCard {
        title,
        rows,
        footer,
        ..
    } = block
    {
        let title_text = output_title(title).to_string();
        let mut card = div()
            .my(px(4.0))
            .ml(px(22.0))
            .mr(px(22.0))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(if th.light {
                th.code_bg()
            } else {
                rgb(0x0C141E)
            })
            .px(px(10.0))
            .py(px(9.0))
            .flex()
            .flex_col()
            .gap(px(3.0))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(7.0))
                    .child(
                        div()
                            .h(px(20.0))
                            .px(px(7.0))
                            .rounded(px(5.0))
                            .bg(th.accent_soft())
                            .flex()
                            .items_center()
                            .font_family(FONT_SANS)
                            .text_size(px(10.0))
                            .font_weight(FontWeight(700.0))
                            .text_color(th.accent_text())
                            .child("RESULT"),
                    )
                    .child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(10.5))
                            .text_color(th.text_primary())
                            .child(title_text),
                    ),
            );
        if let Some(header) = rows.first() {
            card = card.child(mono_table_row(header, true, th));
        }
        for row in rows.iter().skip(1) {
            card = card.child(mono_table_row(row, false, th));
        }
        if !footer.is_empty() {
            card = card.child(
                div()
                    .pt(px(3.0))
                    .font_family(FONT_MONO)
                    .text_size(px(9.5))
                    .line_height(px(13.0))
                    .text_color(th.text_tertiary())
                    .child(footer.clone()),
            );
        }
        card
    } else {
        div()
    }
}

fn mono_table_row(cells: &[String], header: bool, th: Theme) -> Div {
    let widths = [28.0, 66.0, 68.0, 68.0, 86.0, 78.0];
    let mut row = div().h(px(16.0)).flex().flex_row().items_center();
    for (i, cell) in cells.iter().enumerate() {
        let w = widths.get(i).copied().unwrap_or(70.0);
        row = row.child(
            div()
                .w(px(w))
                .flex_none()
                .font_family(FONT_MONO)
                .text_size(px(if header { 9.5 } else { 10.0 }))
                .text_color(if header {
                    th.text_tertiary()
                } else {
                    th.text_primary()
                })
                .whitespace_nowrap()
                .child(cell.clone()),
        );
    }
    row
}

fn console_pane(
    c: &Console,
    th: Theme,
    dispatch: &ActionDispatch,
    input_focused: bool,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let header = div()
        .h(px(42.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(14.0))
        .bg(th.bg_chrome())
        .border_b_1()
        .border_color(th.border_subtle())
        .child(icon("square-terminal", 15.0, th.accent_text()))
        .child(one_line(
            "Console · live project",
            12.5,
            600.0,
            th.text_primary(),
        ))
        .child(badge(
            c.session.interpreter.clone(),
            BadgeTone::Neutral,
            th,
            20.0,
        ))
        .child(badge("GraphMatrixAPI", BadgeTone::Accent, th, 20.0))
        .child(div().flex_1())
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .text_color(th.text_tertiary())
                .child(format!("{} entries", c.history.len())),
        )
        .child(
            div()
                .id("con-copy")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "con.copy"))
                .size(px(26.0))
                .flex()
                .items_center()
                .justify_center()
                .rounded(px(6.0))
                .child(icon("copy", 14.0, th.text_tertiary())),
        )
        .child(
            div()
                .id("con-trash")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "con.trash"))
                .size(px(26.0))
                .flex()
                .items_center()
                .justify_center()
                .rounded(px(6.0))
                .child(icon("trash-2", 14.0, th.text_tertiary())),
        );

    let mut output = div()
        .flex_1()
        .min_h(px(0.0))
        .overflow_hidden()
        .px(px(16.0))
        .pt(px(12.0))
        .flex()
        .flex_col();
    for block in &c.transcript {
        match block {
            ConsoleBlock::Blank => {}
            ConsoleBlock::Command { lines, cont } => {
                for (i, line) in lines.iter().enumerate() {
                    if i == 0 {
                        output = output.child(command_row(
                            ">>>",
                            line,
                            th.accent_text(),
                            th.text_primary(),
                            th,
                        ));
                    } else {
                        output = output.child(command_row(
                            "...",
                            line,
                            th.text_tertiary(),
                            th.text_secondary(),
                            th,
                        ));
                    }
                }
                let _ = cont;
            }
            ConsoleBlock::OutputCard { .. } => {
                output = output.child(output_card(block, th));
            }
            ConsoleBlock::Success { text } => {
                output = output.child(
                    div()
                        .h(px(21.0))
                        .flex()
                        .flex_row()
                        .items_center()
                        .child(div().w(px(24.0)))
                        .child(
                            div()
                                .flex_1()
                                .font_family(FONT_MONO)
                                .text_size(px(11.5))
                                .line_height(px(18.0))
                                .text_color(th.text_primary())
                                .whitespace_nowrap()
                                .child(format!("✓ {text}")),
                        ),
                );
            }
            ConsoleBlock::Error { text } => {
                output = output.child(command_row("!!", text, th.danger(), th.danger(), th));
            }
            ConsoleBlock::Comment { text } => {
                output = output.child(command_row(
                    ">>>",
                    text,
                    th.accent_text(),
                    th.text_tertiary(),
                    th,
                ));
            }
        }
    }

    // Prompt area (autocomplete popover + input + hint).
    let mut suggestions = div()
        .absolute()
        .left(px(38.0))
        .top(px(0.0))
        .w(px(304.0))
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_strong())
        .bg(th.bg_popover())
        .shadow_lg()
        .p(px(6.0))
        .flex()
        .flex_col()
        .child(
            div()
                .h(px(20.0))
                .px(px(8.0))
                .flex()
                .items_center()
                .child(micro_small(
                    "SUGGESTIONS · TAB TO ACCEPT · ESC DISMISS",
                    th.text_tertiary(),
                )),
        );
    for (i, s) in c.suggestions.iter().enumerate() {
        let active = i == 0;
        let mut row = div()
            .id(SharedString::from(format!("con-suggest-{i}")))
            .cursor_pointer()
            .on_click(click_action(dispatch, format!("con.suggest:{i}")))
            .h(px(26.0))
            .px(px(8.0))
            .rounded(px(5.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(7.0))
            .child(icon(
                "square-function",
                13.0,
                if active {
                    th.accent_text()
                } else {
                    th.text_secondary()
                },
            ))
            .child(
                div()
                    .flex_1()
                    .font_family(FONT_MONO)
                    .text_size(px(11.0))
                    .text_color(if active {
                        th.accent_text()
                    } else {
                        th.text_primary()
                    })
                    .child(s.name.clone()),
            )
            .child(
                div()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5))
                    .text_color(th.text_tertiary())
                    .child(s.kind.clone()),
            );
        if active {
            row = row.bg(th.accent_soft());
        }
        suggestions = suggestions.child(row);
    }

    let input_el = div()
        .id("con-input")
        .cursor_pointer()
        .on_click(click_action(dispatch, "con.input"))
        .absolute()
        .left(px(14.0))
        .right(px(14.0))
        .top(px(119.0))
        .h(px(52.0))
        .rounded(px(10.0))
        .border(px(1.5))
        .border_color(th.accent())
        .bg(if th.light {
            th.bg_input()
        } else {
            rgb(0x0C1621)
        })
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(12.0))
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(12.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.accent_text())
                .child(">>>"),
        )
        .child(if input_focused {
            if let Some(state) = input_state {
                gm_ui::active_input(state, th, true, 12.0).into_any_element()
            } else {
                div()
                    .flex_1()
                    .font_family(FONT_MONO)
                    .text_size(px(12.0))
                    .text_color(th.text_primary())
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(c.input.clone())
                    .into_any_element()
            }
        } else {
            div()
                .flex_1()
                .font_family(FONT_MONO)
                .text_size(px(12.0))
                .text_color(th.text_primary())
                .whitespace_nowrap()
                .overflow_hidden()
                .child(c.input.clone())
                .into_any_element()
        })
        .child(
            div()
                .id("con-run")
                .cursor_pointer()
                .on_click(click_action(dispatch, "con.run"))
                .h(px(32.0))
                .px(px(12.0))
                .rounded(px(6.0))
                .bg(th.accent())
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(600.0))
                .text_color(th.on_accent())
                .child(icon("play", 14.0, th.on_accent()))
                .child("Run"),
        )
        .child(
            div()
                .h(px(18.0))
                .px(px(6.0))
                .rounded(px(4.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_input())
                .flex()
                .items_center()
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .text_color(th.text_tertiary())
                .child("⌘↵"),
        );

    let hint = div()
        .absolute()
        .left(px(14.0))
        .right(px(14.0))
        .top(px(177.0))
        .h(px(16.0))
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .child(one_line(
            "Shift+Enter newline · ↑↓ history · Tab complete · Ctrl+L clear",
            10.0,
            400.0,
            th.text_tertiary(),
        ))
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .text_color(th.text_tertiary())
                .child(format!("Ln {}, Col {}", c.cursor_line, c.cursor_col)),
        );

    let prompt_area = div()
        .relative()
        .h(px(205.0))
        .w_full()
        .flex_none()
        .child(suggestions)
        .child(input_el)
        .child(hint);

    div()
        .flex_1()
        .min_w(px(0.0))
        .h_full()
        .bg(if th.light {
            th.bg_base()
        } else {
            rgb(0x070B11)
        })
        .flex()
        .flex_col()
        .child(header)
        .child(output)
        .child(prompt_area)
}

fn session_panel(c: &Console, th: Theme, dispatch: &ActionDispatch) -> Div {
    let s = &c.session;
    let mut runtime = div()
        .w_full()
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .flex()
        .flex_col();
    for (label, value, mono) in [
        ("Interpreter", s.interpreter.clone(), true),
        ("Namespace", s.namespace.clone(), true),
        ("Project", s.project.clone(), false),
        ("Undo step", s.undo_step.clone(), true),
        ("Last run", s.last_run.clone(), true),
    ] {
        runtime = runtime.child(
            div()
                .h(px(32.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .border_b_1()
                .border_color(th.border_subtle())
                .child(one_line(label, 10.5, 400.0, th.text_tertiary()))
                .child(
                    div()
                        .font_family(if mono { FONT_MONO } else { FONT_SANS })
                        .text_size(px(10.5))
                        .text_color(th.text_primary())
                        .child(value),
                ),
        );
    }

    let mut variables = div()
        .w_full()
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .flex()
        .flex_col();
    for v in &s.variables {
        variables = variables.child(
            div()
                .h(px(27.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .border_b_1()
                .border_color(th.border_subtle())
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(10.5))
                        .text_color(th.text_primary())
                        .child(v.name.clone()),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .child(v.value_type.clone()),
                ),
        );
    }

    let mut api_refs = div()
        .w_full()
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .flex()
        .flex_col();
    for (ri, r) in c.api_refs.iter().enumerate() {
        api_refs = api_refs.child(
            div()
                .id(SharedString::from(format!("con-api-{ri}")))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, format!("con.api:{ri}")))
                .h(px(27.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(10.0))
                        .text_color(th.accent_text())
                        .child(r.call.clone()),
                )
                .child(one_line(
                    r.description.clone(),
                    10.0,
                    400.0,
                    th.text_secondary(),
                )),
        );
    }

    let mut last_run = div().flex().flex_row().gap(px(6.0));
    for (label, value) in [
        ("DURATION", c.last_run_ms.as_str()),
        ("COMMANDS", c.last_run_points.as_str()),
    ] {
        last_run = last_run.child(
            div()
                .flex_1()
                .h(px(44.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_input())
                .px(px(10.0))
                .flex()
                .flex_col()
                .justify_center()
                .gap(px(2.0))
                .child(micro_small(label, th.text_tertiary()))
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(11.0))
                        .font_weight(FontWeight(600.0))
                        .text_color(th.text_primary())
                        .child(value.to_string()),
                ),
        );
    }

    div()
        .w(px(264.0))
        .h_full()
        .flex_none()
        .bg(th.bg_panel())
        .border_l_1()
        .border_color(th.border_subtle())
        .flex()
        .flex_col()
        .child(panel_header(
            "activity",
            "Session",
            th,
            Some(
                badge(
                    if s.connected {
                        "● CONNECTED"
                    } else {
                        "○ OFFLINE"
                    },
                    if s.connected {
                        BadgeTone::Accent
                    } else {
                        BadgeTone::Neutral
                    },
                    th,
                    20.0,
                )
                .into_any_element(),
            ),
        ))
        .child(
            div()
                .flex_1()
                .overflow_hidden()
                .px(px(12.0))
                .pt(px(12.0))
                .flex()
                .flex_col()
                .gap(px(6.0))
                .child(micro_small("RUNTIME", th.text_tertiary()))
                .child(runtime)
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .justify_between()
                        .child(micro_small("VARIABLES", th.text_tertiary()))
                        .child(
                            div()
                                .font_family(FONT_MONO)
                                .text_size(px(9.0))
                                .text_color(th.text_tertiary())
                                .child(format!("{}", s.variables.len())),
                        ),
                )
                .child(variables)
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .justify_between()
                        .child(micro_small("MACRO RECORDER", th.text_tertiary()))
                        .child(badge(
                            s.recorder_state.clone(),
                            BadgeTone::Neutral,
                            th,
                            20.0,
                        )),
                )
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .line_height(px(14.0))
                        .text_color(th.text_secondary())
                        .child(c.macro_note.clone()),
                )
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .gap(px(6.0))
                        .child(
                            div()
                                .id("con-record-session")
                                .cursor_pointer()
                                .on_click(click_action(dispatch, "con.record"))
                                .h(px(28.0))
                                .px(px(10.0))
                                .rounded(px(6.0))
                                .bg(th.amber_soft())
                                .border_1()
                                .border_color(th.amber())
                                .flex()
                                .items_center()
                                .gap(px(6.0))
                                .font_family(FONT_SANS)
                                .text_size(px(11.0))
                                .font_weight(FontWeight(600.0))
                                .text_color(th.amber())
                                .child(icon("circle-dot", 13.0, th.amber()))
                                .child(recorder_button_label(&s.recorder_state)),
                        )
                        .child(
                            div()
                                .id("con-run-script")
                                .cursor_pointer()
                                .hover(move |s| s.bg(th.bg_hover()))
                                .on_click(click_action(dispatch, "con.run_script_dialog"))
                                .flex_1()
                                .h(px(28.0))
                                .rounded(px(6.0))
                                .border_1()
                                .border_color(th.border_subtle())
                                .flex()
                                .items_center()
                                .justify_center()
                                .gap(px(6.0))
                                .font_family(FONT_SANS)
                                .text_size(px(11.0))
                                .font_weight(FontWeight(500.0))
                                .text_color(th.text_primary())
                                .child(icon("folder-open", 13.0, th.text_secondary()))
                                .child("Run script…"),
                        ),
                )
                .child(div().h(px(2.0)))
                .child(micro_small("LAST RUN", th.text_tertiary()))
                .child(last_run)
                .child(div().h(px(2.0)))
                .child(micro_small("API QUICK REFERENCE", th.text_tertiary()))
                .child(api_refs),
        )
}

pub fn render(c: &Console, th: Theme, dispatch: &ActionDispatch, filter: &str) -> Div {
    render_with_focus(c, th, dispatch, filter, false, false, None)
}

pub fn render_with_focus(
    c: &Console,
    th: Theme,
    dispatch: &ActionDispatch,
    filter: &str,
    filter_focused: bool,
    input_focused: bool,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    div()
        .size_full()
        .flex()
        .flex_row()
        .overflow_hidden()
        .bg(th.bg_base())
        .child(scripts_panel(
            c,
            th,
            dispatch,
            filter,
            filter_focused,
            input_state,
        ))
        .child(console_pane(c, th, dispatch, input_focused, input_state))
        .child(session_panel(c, th, dispatch))
}

#[cfg(test)]
mod tests {
    use super::*;
    use gm_bridge::demo_snapshot;

    #[test]
    fn empty_or_whitespace_console_input_does_not_start_a_run() {
        let mut state = ConsoleRunState::default();
        assert_eq!(state.phase(), ConsoleRunPhase::Idle);
        assert_eq!(state.request_run(""), RunAction::EmptyInput);
        assert_eq!(state.request_run("  \n\t "), RunAction::EmptyInput);
        assert_eq!(state.phase(), ConsoleRunPhase::Idle);
        assert_eq!(state.pending_code(), None);
        assert!(!state.is_running());
    }

    #[test]
    fn run_starts_pending_and_rejects_reentrant_runs_until_response() {
        let mut state = ConsoleRunState::default();
        assert_eq!(
            state.request_run("print(1)"),
            RunAction::Started {
                code: "print(1)".into()
            }
        );
        assert_eq!(state.phase(), ConsoleRunPhase::Running);
        assert!(state.is_running());
        assert_eq!(state.pending_code(), Some("print(1)"));

        assert_eq!(state.request_run("print(2)"), RunAction::Busy);
        assert_eq!(state.phase(), ConsoleRunPhase::Running);
        assert_eq!(state.pending_code(), Some("print(1)"));

        assert_eq!(
            state.finish(),
            RunAction::Completed {
                code: "print(1)".into(),
                interrupted: false
            }
        );
        assert_eq!(state.phase(), ConsoleRunPhase::Idle);
        assert_eq!(state.pending_code(), None);
        assert_eq!(state.finish(), RunAction::NoCompletion);
    }

    #[test]
    fn pending_code_is_preserved_verbatim_for_execution() {
        let code = "for i in range(3):\n    print(i)\n";
        let mut state = ConsoleRunState::default();
        assert_eq!(
            state.request_run(code),
            RunAction::Started { code: code.into() }
        );
        assert_eq!(state.pending_code(), Some(code));
    }

    #[test]
    fn interrupt_keeps_request_pending_until_response_arrives() {
        let mut state = ConsoleRunState::default();
        state.request_run("import time; time.sleep(10)");
        assert_eq!(
            state.request_interrupt(),
            RunAction::InterruptRequested {
                code: "import time; time.sleep(10)".into()
            }
        );
        assert_eq!(state.phase(), ConsoleRunPhase::Stopping);
        assert!(!state.is_running());
        assert_eq!(state.pending_code(), Some("import time; time.sleep(10)"));
        assert_eq!(state.request_run("next()"), RunAction::Busy);

        assert_eq!(
            state.finish(),
            RunAction::Completed {
                code: "import time; time.sleep(10)".into(),
                interrupted: true
            }
        );
        assert_eq!(state.phase(), ConsoleRunPhase::Idle);
        assert_eq!(state.pending_code(), None);
    }

    #[test]
    fn interrupt_without_pending_run_and_repeated_interrupt_are_noops() {
        let mut state = ConsoleRunState::default();
        assert_eq!(state.request_interrupt(), RunAction::NothingToStop);
        assert_eq!(state.phase(), ConsoleRunPhase::Idle);

        state.request_run("sleep(1)");
        assert_eq!(
            state.request_interrupt(),
            RunAction::InterruptRequested {
                code: "sleep(1)".into()
            }
        );
        assert_eq!(state.request_interrupt(), RunAction::NothingToStop);
        assert_eq!(state.phase(), ConsoleRunPhase::Stopping);
        assert_eq!(state.pending_code(), Some("sleep(1)"));
    }

    #[test]
    fn completed_run_allows_a_fresh_request() {
        let mut state = ConsoleRunState::default();
        state.request_run("first()");
        state.request_interrupt();
        state.finish();
        assert_eq!(state.phase(), ConsoleRunPhase::Idle);
        assert_eq!(
            state.request_run("second()"),
            RunAction::Started {
                code: "second()".into()
            }
        );
        assert_eq!(state.phase(), ConsoleRunPhase::Running);
        assert_eq!(state.pending_code(), Some("second()"));
    }

    #[test]
    fn recorder_state_detects_active_recording_and_labels_button() {
        assert!(recorder_is_active("REC"));
        assert!(recorder_is_active("RECORDING"));
        assert!(!recorder_is_active("IDLE"));
        assert!(!recorder_is_active(""));
        assert_eq!(recorder_button_label("REC · 3 commands"), "Stop");
        assert_eq!(recorder_button_label("IDLE"), "Record");
    }

    #[test]
    fn script_filter_matches_name_and_meta_case_insensitively() {
        let card = ScriptCard {
            name: "Peak fit + annotate".into(),
            meta: "6 commands · macro".into(),
            kind: "macro".into(),
            ..ScriptCard::default()
        };
        assert!(script_matches_filter(&card, ""));
        assert!(script_matches_filter(&card, "   "));
        assert!(script_matches_filter(&card, "  PEAK "));
        assert!(script_matches_filter(&card, "COMMANDS"));
        assert!(script_matches_filter(&card, "macro"));
        assert!(!script_matches_filter(&card, "export"));
        assert_eq!(script_group(&card), "MACROS");
        let script = ScriptCard {
            kind: "script".into(),
            ..ScriptCard::default()
        };
        assert_eq!(script_group(&script), "SCRIPTS");
    }

    #[test]
    fn demo_scripts_filter_by_name_meta_and_group() {
        let console = demo_snapshot().console;
        let matched: Vec<&str> = console
            .scripts
            .iter()
            .filter(|card| script_matches_filter(card, "peak"))
            .map(|card| card.name.as_str())
            .collect();
        assert_eq!(matched, vec!["Peak fit + annotate", "peak_fit.py"]);
        assert!(
            console
                .scripts
                .iter()
                .any(|card| script_group(card) == "MACROS" && card.kind == "macro")
        );
        assert!(
            console
                .scripts
                .iter()
                .any(|card| script_group(card) == "SCRIPTS" && card.kind != "macro")
        );
    }

    #[test]
    fn output_card_title_strips_result_prefix_and_trims() {
        assert_eq!(
            output_title("RESULT  peak result · 4 peaks"),
            "peak result · 4 peaks"
        );
        assert_eq!(output_title("RESULT"), "");
        assert_eq!(output_title("  raw title  "), "raw title");
        let console = demo_snapshot().console;
        let title = console
            .transcript
            .iter()
            .find_map(|block| match block {
                ConsoleBlock::OutputCard { title, .. } => Some(output_title(title)),
                _ => None,
            })
            .expect("demo transcript has an output card");
        assert_eq!(title, "peak result · 4 peaks · R² 0.994");
    }
}
