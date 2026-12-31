//! Timeline workspace: branching undo history tree and selected step details.

use gm_ui::px;
use gpui::prelude::*;
use gpui::{AnyElement, Div, Entity, FontWeight, IntoElement, ParentElement, Styled, div};

use gm_bridge::{Timeline, TimelineStep, UsedBy};
use gm_ui::{
    ActionDispatch, BadgeTone, FONT_MONO, FONT_SANS, TextInputState, Theme, badge, click_action,
    icon, micro_small, one_line,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct StepFlags {
    pub side: bool,
    pub current: bool,
    pub future: bool,
}

pub fn step_flags(state: &str, branch: bool) -> StepFlags {
    StepFlags {
        side: state == "side" || branch,
        current: state == "current",
        future: state == "future",
    }
}

pub fn tag_tone(tag: &str) -> BadgeTone {
    match tag {
        "BRANCH" | "SIDE BRANCH" => BadgeTone::Violet,
        "CURRENT" => BadgeTone::Accent,
        _ => BadgeTone::Neutral,
    }
}

pub fn main_branch_heading(count: usize) -> String {
    format!(
        "MAIN BRANCH · {} {}",
        count,
        if count == 1 { "STEP" } else { "STEPS" }
    )
}

pub fn side_branch_badge(count: usize) -> String {
    format!("{} {}", count, if count == 1 { "step" } else { "steps" })
}

pub fn step_matches_filter(step: &TimelineStep, filter: &str) -> bool {
    let q = filter.trim().to_lowercase();
    q.is_empty()
        || step.title.to_lowercase().contains(&q)
        || step.subtitle.to_lowercase().contains(&q)
        || step.number.to_lowercase().contains(&q)
}

/// Select a step on either branch, moving the previous current step back to
/// past/main or side/side-branch state and returning the newly selected step.
pub fn select_step(tl: &mut Timeline, number: &str) -> Option<TimelineStep> {
    let mut selected = None;
    for step in tl.steps.iter_mut() {
        if step.number == number {
            step.state = "current".into();
            step.tag = "CURRENT".into();
            selected = Some(step.clone());
        } else if step.state == "current" {
            step.state = "past".into();
            if step.tag == "CURRENT" {
                step.tag.clear();
            }
        }
    }
    for step in tl.side_steps.iter_mut() {
        if step.number == number {
            step.state = "current".into();
            step.tag = "CURRENT".into();
            selected = Some(step.clone());
        } else if step.state == "current" {
            step.state = "side".into();
            if step.tag == "CURRENT" {
                step.tag = "SIDE BRANCH".into();
            }
        }
    }
    selected
}

/// Swap the main and side branches, mirroring the branch picker. Returns
/// false when there is no distinct side branch to activate.
pub fn switch_active_branch(tl: &mut Timeline) -> bool {
    if tl.side_label.trim().is_empty() || tl.side_label == tl.branch {
        return false;
    }
    let old_branch = std::mem::replace(&mut tl.branch, tl.side_label.clone());
    tl.side_label = old_branch;
    std::mem::swap(&mut tl.steps, &mut tl.side_steps);
    let main_count = tl.steps.len();
    tl.side_detail = format!(
        "{} step{}",
        main_count,
        if main_count == 1 { "" } else { "s" }
    );
    tl.steps_badge = format!(
        "{} step{} · 2 branches",
        main_count,
        if main_count == 1 { "" } else { "s" }
    );
    true
}

fn step_icon(name: &str) -> &'static str {
    match name {
        "type" => "type",
        "move" => "move",
        "table-2" => "table-2",
        "waves" => "waves",
        "plus" => "plus",
        "chart-spline" => "chart-spline",
        "crosshair" => "crosshair",
        "sliders-horizontal" => "sliders-horizontal",
        "activity" => "activity",
        "clipboard-list" => "clipboard-list",
        _ => "activity",
    }
}

fn pluralize_step_count(text: &str) -> String {
    text.replace("1 steps", "1 step")
        .replace("1 branches", "1 branch")
}

fn step_row(
    step: &TimelineStep,
    th: Theme,
    is_first: bool,
    is_last: bool,
    branch: bool,
    timelineless: bool,
    dispatch: &ActionDispatch,
) -> gpui::Stateful<Div> {
    let StepFlags {
        side,
        current,
        future,
    } = step_flags(&step.state, branch);
    let line_color = if side {
        th.violet()
    } else {
        th.border_subtle()
    };
    let mut rail = div().relative().w(px(44.0)).h(px(44.0)).flex_none();
    if !is_last {
        rail = rail.child(
            div()
                .absolute()
                .left(px(21.0))
                .top(if is_first { px(20.0) } else { px(0.0) })
                .w(px(2.0))
                .h(if is_first { px(24.0) } else { px(44.0) })
                .bg(line_color),
        );
    }
    if is_last || current {
        // Top half line for the final node.
        if is_first || step.state == "future" {
            rail = rail.child(
                div()
                    .absolute()
                    .left(px(21.0))
                    .top(px(0.0))
                    .w(px(2.0))
                    .h(px(20.0))
                    .bg(line_color),
            );
        }
    }
    if current {
        rail = rail.child(
            div()
                .absolute()
                .left(px(12.0))
                .top(px(16.0))
                .size(px(20.0))
                .rounded_full()
                .bg(th.accent_soft())
                .border_1()
                .border_color(th.accent_border())
                .flex()
                .items_center()
                .justify_center()
                .child(div().size(px(7.0)).rounded_full().bg(th.accent())),
        );
    } else {
        let border = if side {
            th.violet()
        } else {
            th.border_strong()
        };
        rail = rail.child(
            div()
                .absolute()
                .left(px(16.0))
                .top(px(20.0))
                .size(px(12.0))
                .rounded_full()
                .bg(th.bg_panel())
                .border_2()
                .border_color(border),
        );
    }

    let number_color = if side {
        th.violet()
    } else if current {
        th.accent_text()
    } else {
        th.text_tertiary()
    };
    let title_color = if future {
        th.text_tertiary()
    } else {
        th.text_primary()
    };
    let mut card = div()
        .relative()
        .flex_1()
        .min_w(px(0.0))
        .h(px(38.0))
        .rounded(px(7.0))
        .border_1()
        .px(px(10.0))
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0));
    if current {
        card = card.bg(th.accent_soft()).border_color(th.accent_border());
    } else if future {
        card = card.border_color(th.border_subtle());
    } else {
        card = card.bg(th.bg_card()).border_color(th.border_subtle());
    }

    let badge_tone = tag_tone(&step.tag);
    let tag = if step.tag.is_empty() {
        div()
    } else if step.tag == "CURRENT" {
        div()
            .h(px(20.0))
            .px(px(7.0))
            .rounded(px(5.0))
            .bg(th.accent())
            .flex()
            .items_center()
            .font_family(FONT_SANS)
            .text_size(px(10.0))
            .font_weight(FontWeight(600.0))
            .text_color(th.on_accent())
            .child(step.tag.clone())
    } else {
        badge(step.tag.clone(), badge_tone, th, 20.0)
    };
    let time_color = if current {
        th.accent_text()
    } else {
        th.text_tertiary()
    };
    let row = div()
        .id(gpui::SharedString::from(format!(
            "tl-step-{}-{}",
            if branch { "side" } else { "main" },
            step.number
        )))
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .on_click(click_action(
            dispatch,
            format!(
                "{}:{}",
                if branch { "tl.branch_step" } else { "tl.step" },
                step.number
            ),
        ))
        .h(px(44.0))
        .w_full()
        .flex()
        .flex_row()
        .items_center()
        .child(rail)
        .child(
            card.child(
                div()
                    .w(px(20.0))
                    .font_family(FONT_MONO)
                    .text_size(px(9.5))
                    .font_weight(FontWeight(if current { 600.0 } else { 400.0 }))
                    .text_color(number_color)
                    .child(step.number.clone()),
            )
            .child(icon(
                step_icon(&step.icon),
                13.0,
                if current {
                    th.accent_text()
                } else if future {
                    th.text_muted()
                } else {
                    th.text_secondary()
                },
            ))
            .child(
                div()
                    .flex_1()
                    .min_w(px(0.0))
                    .flex()
                    .flex_col()
                    .gap(px(1.0))
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(11.5))
                            .font_weight(FontWeight(600.0))
                            .line_height(px(14.0))
                            .text_color(if future {
                                th.text_secondary()
                            } else {
                                title_color
                            })
                            .whitespace_nowrap()
                            .overflow_hidden()
                            .child(step.title.clone()),
                    )
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .line_height(px(12.0))
                            .text_color(th.text_tertiary())
                            .whitespace_nowrap()
                            .overflow_hidden()
                            .child(step.subtitle.clone()),
                    ),
            )
            .child(tag)
            .child(
                div()
                    .w(px(32.0))
                    .flex()
                    .justify_end()
                    .font_family(FONT_MONO)
                    .text_size(px(9.0))
                    .text_color(time_color)
                    .child(step.time.clone()),
            ),
        );
    let _ = timelineless;
    let _ = badge_tone;
    row
}

fn history_card(
    tl: &Timeline,
    th: Theme,
    dispatch: &ActionDispatch,
    filter: &str,
    filter_focused: bool,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let header = div()
        .h(px(44.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(9.0))
        .px(px(14.0))
        .border_b_1()
        .border_color(th.border_subtle())
        .child(icon("git-branch", 15.0, th.accent_text()))
        .child(one_line("History", 12.5, 600.0, th.text_primary()))
        .child(div().flex_1())
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(div().size(px(7.0)).rounded_full().bg(th.accent()))
                .child(one_line("Current", 10.0, 400.0, th.text_tertiary())),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(div().size(px(7.0)).rounded_full().bg(th.border_strong()))
                .child(one_line("Command", 10.0, 400.0, th.text_tertiary())),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(div().size(px(7.0)).rounded_full().bg(th.violet()))
                .child(one_line("Branch", 10.0, 400.0, th.text_tertiary())),
        )
        .child(div().w(px(1.0)).h(px(14.0)).bg(th.border_subtle()))
        .child(
            div()
                .h(px(24.0))
                .w(px(94.0))
                .rounded(px(5.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_input())
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .px(px(6.0))
                .child(icon("search", 12.0, th.text_tertiary()))
                .child({
                    let mut field = div()
                        .id("tl-filter")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "tl.field:filter"))
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(1.0))
                        .font_family(FONT_SANS)
                        .text_size(px(10.5))
                        .font_weight(FontWeight(400.0))
                        .text_color(if filter.is_empty() {
                            th.text_tertiary()
                        } else {
                            th.text_primary()
                        });
                    if filter_focused {
                        if let Some(state) = input_state {
                            field = field.child(gm_ui::active_input(state, th, false, 10.5));
                        } else {
                            field = field.child(filter.to_string());
                        }
                    } else if filter.is_empty() {
                        field = field.child("Filter steps…");
                    } else {
                        field = field.child(filter.to_string());
                    }
                    field
                }),
        );

    let shown_count = tl
        .steps
        .iter()
        .chain(tl.side_steps.iter())
        .filter(|s| step_matches_filter(s, filter))
        .count();
    let main_steps: Vec<&TimelineStep> = tl
        .steps
        .iter()
        .filter(|s| step_matches_filter(s, filter))
        .collect();
    let side_steps: Vec<&TimelineStep> = tl
        .side_steps
        .iter()
        .filter(|s| step_matches_filter(s, filter))
        .collect();
    let main_label = main_branch_heading(main_steps.len());
    let mut rows: Vec<AnyElement> = Vec::new();
    rows.push(
        div()
            .h(px(24.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .justify_between()
            .child(
                div()
                    .pl(px(52.0))
                    .child(micro_small(&main_label, th.text_tertiary())),
            )
            .child(
                div()
                    .pr(px(6.0))
                    .font_family(FONT_MONO)
                    .text_size(px(9.0))
                    .text_color(th.text_muted())
                    .child(format!("{shown_count} shown")),
            )
            .into_any_element(),
    );
    for (i, step) in main_steps.iter().enumerate() {
        let is_first = i == 0;
        let is_last = i + 1 == main_steps.len();
        rows.push(step_row(step, th, is_first, is_last, false, false, dispatch).into_any_element());
    }
    if !side_steps.is_empty() {
        rows.push(
            div()
                .h(px(30.0))
                .w_full()
                .flex()
                .flex_row()
                .items_center()
                .child(div().w(px(52.0)))
                .child(icon("git-branch", 12.0, th.violet()))
                .child(div().w(px(8.0)))
                .child(micro_small(&tl.side_label, th.violet()))
                .child(div().w(px(10.0)))
                .child(one_line(
                    tl.side_detail.clone(),
                    10.0,
                    400.0,
                    th.text_tertiary(),
                ))
                .child(div().flex_1())
                .child(badge(
                    side_branch_badge(side_steps.len()),
                    BadgeTone::Violet,
                    th,
                    20.0,
                ))
                .child(div().w(px(6.0)))
                .into_any_element(),
        );
        for (i, step) in side_steps.iter().enumerate() {
            let is_first = i == 0;
            let is_last = i + 1 == side_steps.len();
            rows.push(
                step_row(step, th, is_first, is_last, true, false, dispatch).into_any_element(),
            );
        }
    }

    let footer = div()
        .h(px(38.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(14.0))
        .bg(th.bg_card())
        .border_t_1()
        .border_color(th.border_subtle())
        .child(icon("info", 12.0, th.text_tertiary()))
        .child(one_line(tl.footer.clone(), 10.5, 400.0, th.text_tertiary()))
        .child(div().flex_1())
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .text_color(th.text_muted())
                .child(pluralize_step_count(&tl.steps_badge)),
        );

    div()
        .flex_1()
        .min_w(px(0.0))
        .h_full()
        .rounded(px(10.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_panel())
        .flex()
        .flex_col()
        .overflow_hidden()
        .child(header)
        .child(
            div()
                .flex_1()
                .min_h(px(0.0))
                .overflow_hidden()
                .px(px(12.0))
                .pt(px(8.0))
                .child(div().flex().flex_col().children(rows)),
        )
        .child(footer)
}

fn tone_colors(tone: &str, th: Theme) -> (gpui::Rgba, gpui::Rgba) {
    match tone {
        "amber" => (th.amber(), th.amber_soft()),
        "violet" => (th.violet(), th.violet_soft()),
        _ => (th.accent_text(), th.accent_soft()),
    }
}

fn affects_card(item: &UsedBy, th: Theme) -> Div {
    let (fg, bg) = tone_colors(&item.tone, th);
    div()
        .h(px(38.0))
        .w_full()
        .rounded(px(7.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(10.0))
        .child(
            div()
                .size(px(24.0))
                .rounded(px(6.0))
                .bg(bg)
                .flex()
                .items_center()
                .justify_center()
                .child(icon(step_icon(&item.icon), 13.0, fg)),
        )
        .child(
            div()
                .flex_1()
                .min_w(px(0.0))
                .flex()
                .flex_col()
                .gap(px(1.0))
                .child(one_line(item.title.clone(), 11.5, 600.0, th.text_primary()))
                .child(one_line(
                    item.subtitle.clone(),
                    9.5,
                    400.0,
                    th.text_tertiary(),
                )),
        )
        .child(icon("arrow-up-right", 12.0, th.text_tertiary()))
}

fn details_card(tl: &Timeline, th: Theme, dispatch: &ActionDispatch) -> Div {
    let d = &tl.selected;
    let header = div()
        .h(px(44.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(14.0))
        .border_b_1()
        .border_color(th.border_subtle())
        .child(icon("clock", 15.0, th.text_secondary()))
        .child(one_line("Step details", 12.5, 600.0, th.text_primary()))
        .child(div().flex_1())
        .child(badge(
            format!("STEP {}", d.number),
            BadgeTone::Accent,
            th,
            20.0,
        ));

    let mut badges = div().flex().flex_row().items_center().gap(px(6.0));
    for (i, b) in d.badges.iter().enumerate() {
        if i == 0 {
            badges = badges.child(
                div()
                    .h(px(20.0))
                    .px(px(7.0))
                    .rounded(px(5.0))
                    .bg(th.accent())
                    .flex()
                    .items_center()
                    .font_family(FONT_SANS)
                    .text_size(px(10.0))
                    .font_weight(FontWeight(600.0))
                    .text_color(th.on_accent())
                    .child(b.clone()),
            );
        } else {
            badges = badges.child(badge(b.clone(), BadgeTone::Neutral, th, 20.0));
        }
    }

    let mut props = div()
        .w_full()
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .flex()
        .flex_col();
    for row in &d.rows {
        props = props.child(
            div()
                .h(px(29.0))
                .w_full()
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .border_b_1()
                .border_color(th.border_subtle())
                .child(
                    div()
                        .w(px(104.0))
                        .font_family(FONT_SANS)
                        .text_size(px(10.5))
                        .text_color(th.text_tertiary())
                        .child(row.label.clone()),
                )
                .child(
                    div()
                        .flex_1()
                        .font_family(if row.mono { FONT_MONO } else { FONT_SANS })
                        .text_size(px(10.5))
                        .text_color(th.text_primary())
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .child(row.value.clone()),
                ),
        );
    }

    let mut affects = div().flex().flex_col().gap(px(6.0));
    for (ai, item) in d.affects.iter().enumerate() {
        affects = affects.child(
            div()
                .id(gpui::SharedString::from(format!("tl-affect-{ai}")))
                .cursor_pointer()
                .on_click(click_action(dispatch, format!("tl.affect:{ai}")))
                .child(affects_card(item, th)),
        );
    }

    let mut versions = div().flex().flex_col().gap(px(6.0));
    for v in &tl.versions {
        versions = versions.child(
            div()
                .id(gpui::SharedString::from(format!(
                    "tl-version-{}",
                    v.name.replace(' ', "-")
                )))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(
                    dispatch,
                    format!("tl.version:{}", v.name.replace(' ', "%20")),
                ))
                .h(px(38.0))
                .w_full()
                .rounded(px(7.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_input())
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .px(px(10.0))
                .child(icon(
                    "bookmark",
                    13.0,
                    if v.current {
                        th.accent_text()
                    } else {
                        th.text_tertiary()
                    },
                ))
                .child(
                    div()
                        .flex_1()
                        .min_w(px(0.0))
                        .flex()
                        .flex_col()
                        .gap(px(1.0))
                        .child(one_line(
                            v.name.clone(),
                            11.0,
                            600.0,
                            if v.current {
                                th.text_primary()
                            } else {
                                th.text_secondary()
                            },
                        ))
                        .child(one_line(v.when.clone(), 9.5, 400.0, th.text_tertiary())),
                )
                .child(one_line(
                    "Restore",
                    10.0,
                    500.0,
                    if v.current {
                        th.accent_text()
                    } else {
                        th.text_tertiary()
                    },
                )),
        );
    }

    div()
        .w(px(320.0))
        .flex_none()
        .h_full()
        .rounded(px(10.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_panel())
        .flex()
        .flex_col()
        .overflow_hidden()
        .child(header)
        .child(
            div()
                .flex_1()
                .px(px(14.0))
                .pt(px(12.0))
                .flex()
                .flex_col()
                .gap(px(8.0))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(10.0))
                        .child(
                            div()
                                .size(px(34.0))
                                .rounded(px(8.0))
                                .bg(th.accent_soft())
                                .border_1()
                                .border_color(th.accent_border())
                                .flex()
                                .items_center()
                                .justify_center()
                                .child(icon(step_icon(&d.icon), 16.0, th.accent_text())),
                        )
                        .child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(2.0))
                                .child(one_line(d.title.clone(), 13.0, 600.0, th.text_primary()))
                                .child(one_line(d.time.clone(), 10.5, 400.0, th.text_tertiary())),
                        ),
                )
                .child(badges)
                .child(div().h(px(2.0)))
                .child(micro_small("COMMAND", th.text_tertiary()))
                .child(props)
                .child(micro_small("AFFECTS", th.text_tertiary()))
                .child(affects)
                .child(micro_small("NAMED VERSIONS", th.text_tertiary()))
                .child(versions)
                .child(div().h(px(4.0)))
                .child(
                    div()
                        .id("tl-create-version")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "tl.create_version"))
                        .h(px(30.0))
                        .w_full()
                        .rounded(px(6.0))
                        .bg(th.accent_soft())
                        .border_1()
                        .border_color(th.accent_border())
                        .flex()
                        .items_center()
                        .justify_center()
                        .gap(px(6.0))
                        .font_family(FONT_SANS)
                        .text_size(px(11.5))
                        .font_weight(FontWeight(600.0))
                        .text_color(th.accent_text())
                        .child(icon("bookmark", 14.0, th.accent_text()))
                        .child("Create version from here"),
                )
                .child(
                    div()
                        .id("tl-copy-snippet")
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.bg_hover()))
                        .on_click(click_action(dispatch, "tl.copy_snippet"))
                        .h(px(30.0))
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
                        .child(icon("copy", 14.0, th.text_secondary()))
                        .child("Copy undo snippet"),
                )
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .line_height(px(14.0))
                        .text_color(th.text_tertiary())
                        .child(d.note.clone()),
                ),
        )
}

pub fn render(tl: &Timeline, th: Theme, dispatch: &ActionDispatch, filter: &str) -> Div {
    render_with_focus(tl, th, dispatch, filter, false, None)
}

pub fn render_with_focus(
    tl: &Timeline,
    th: Theme,
    dispatch: &ActionDispatch,
    filter: &str,
    filter_focused: bool,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let header = div()
        .h(px(56.0))
        .w_full()
        .flex_none()
        .px(px(18.0))
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .child(
            div()
                .flex()
                .flex_col()
                .gap(px(2.0))
                .child(one_line("Timeline", 16.0, 700.0, th.text_primary()))
                .child(one_line(
                    "Branching undo history — click any step to jump; future steps stay on their branch",
                    11.5,
                    400.0,
                    th.text_tertiary(),
                )),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .child(badge(pluralize_step_count(&tl.steps_badge), BadgeTone::Neutral, th, 20.0))
                .child(badge(tl.versions_badge.clone(), BadgeTone::Violet, th, 20.0)),
        );

    div()
        .size_full()
        .flex()
        .flex_col()
        .bg(th.bg_base())
        .child(header)
        .child(
            div()
                .flex_1()
                .min_h(px(0.0))
                .px(px(18.0))
                .pb(px(16.0))
                .flex()
                .flex_row()
                .gap(px(12.0))
                .overflow_hidden()
                .child(history_card(
                    tl,
                    th,
                    dispatch,
                    filter,
                    filter_focused,
                    input_state,
                ))
                .child(details_card(tl, th, dispatch)),
        )
}

#[cfg(test)]
mod tests {
    use super::*;
    use gm_bridge::demo_snapshot;

    #[test]
    fn step_flags_distinguish_past_current_future_and_side_branch() {
        assert_eq!(
            step_flags("past", false),
            StepFlags {
                side: false,
                current: false,
                future: false
            }
        );
        assert_eq!(
            step_flags("current", false),
            StepFlags {
                side: false,
                current: true,
                future: false
            }
        );
        assert_eq!(
            step_flags("future", false),
            StepFlags {
                side: false,
                current: false,
                future: true
            }
        );
        assert_eq!(
            step_flags("side", false),
            StepFlags {
                side: true,
                current: false,
                future: false
            }
        );
        assert_eq!(
            step_flags("past", true),
            StepFlags {
                side: true,
                current: false,
                future: false
            }
        );
        assert_eq!(
            step_flags("current", true),
            StepFlags {
                side: true,
                current: true,
                future: false
            }
        );
    }

    #[test]
    fn tag_tone_maps_branch_current_and_neutral_badges() {
        assert_eq!(tag_tone("BRANCH"), BadgeTone::Violet);
        assert_eq!(tag_tone("SIDE BRANCH"), BadgeTone::Violet);
        assert_eq!(tag_tone("CURRENT"), BadgeTone::Accent);
        assert_eq!(tag_tone("REDO"), BadgeTone::Neutral);
        assert_eq!(tag_tone(""), BadgeTone::Neutral);
    }

    #[test]
    fn branch_headings_and_step_badges_pluralize_one_vs_many() {
        assert_eq!(main_branch_heading(0), "MAIN BRANCH · 0 STEPS");
        assert_eq!(main_branch_heading(1), "MAIN BRANCH · 1 STEP");
        assert_eq!(main_branch_heading(2), "MAIN BRANCH · 2 STEPS");
        assert_eq!(side_branch_badge(0), "0 steps");
        assert_eq!(side_branch_badge(1), "1 step");
        assert_eq!(side_branch_badge(2), "2 steps");

        assert_eq!(
            pluralize_step_count("19 steps · 2 branches"),
            "19 steps · 2 branches"
        );
        assert_eq!(
            pluralize_step_count("1 steps · 2 branches"),
            "1 step · 2 branches"
        );
        assert_eq!(
            pluralize_step_count("1 steps · 1 branches"),
            "1 step · 1 branch"
        );
        assert_eq!(
            pluralize_step_count("0 steps · 2 branches"),
            "0 steps · 2 branches"
        );
    }

    #[test]
    fn step_icons_cover_demo_steps_and_fall_back_to_activity() {
        for icon in [
            "type",
            "move",
            "table-2",
            "waves",
            "plus",
            "chart-spline",
            "crosshair",
            "sliders-horizontal",
            "activity",
            "clipboard-list",
        ] {
            assert_eq!(step_icon(icon), icon);
        }
        assert_eq!(step_icon("not-embedded"), "activity");
        let timeline = demo_snapshot().timeline;
        assert!(
            timeline
                .steps
                .iter()
                .chain(timeline.side_steps.iter())
                .all(|step| !step_icon(&step.icon).is_empty())
        );
    }

    #[test]
    fn filter_matches_title_subtitle_and_step_number_across_branches() {
        let timeline = demo_snapshot().timeline;
        let count = timeline
            .steps
            .iter()
            .chain(timeline.side_steps.iter())
            .filter(|step| step_matches_filter(step, "peak"))
            .count();
        assert!(count >= 2);
        assert!(
            timeline
                .steps
                .iter()
                .any(|step| step_matches_filter(step, "PEAK"))
        );
        assert!(
            timeline
                .side_steps
                .iter()
                .any(|step| step_matches_filter(step, "refit peaks"))
        );
        assert!(
            timeline
                .side_steps
                .iter()
                .any(|step| step_matches_filter(step, " b1 "))
        );
        assert!(
            timeline
                .steps
                .iter()
                .any(|step| step_matches_filter(step, "book1 / sheet1"))
        );
        assert!(
            timeline
                .steps
                .iter()
                .chain(timeline.side_steps.iter())
                .all(|step| step_matches_filter(step, "   "))
        );
        assert!(
            !timeline
                .steps
                .iter()
                .chain(timeline.side_steps.iter())
                .any(|step| step_matches_filter(step, "no-such-step"))
        );
    }

    #[test]
    fn select_step_moves_current_state_between_main_and_side_branches() {
        let mut timeline = demo_snapshot().timeline;
        let current_before: Vec<&str> = timeline
            .steps
            .iter()
            .filter(|step| step.state == "current")
            .map(|step| step.number.as_str())
            .collect();
        assert_eq!(current_before, vec!["18"]);

        let selected = select_step(&mut timeline, "12").expect("step 12 exists");
        assert_eq!(selected.number, "12");
        assert_eq!(selected.state, "current");
        assert_eq!(selected.tag, "CURRENT");
        let previous = timeline
            .steps
            .iter()
            .find(|step| step.number == "18")
            .unwrap();
        assert_eq!(previous.state, "past");
        assert_eq!(previous.tag, "");

        let side_selected = select_step(&mut timeline, "B2").expect("side step B2 exists");
        assert_eq!(side_selected.state, "current");
        assert_eq!(side_selected.tag, "CURRENT");
        assert_eq!(
            timeline
                .steps
                .iter()
                .find(|step| step.number == "12")
                .unwrap()
                .state,
            "past"
        );

        let other_side = select_step(&mut timeline, "B1").expect("side step B1 exists");
        assert_eq!(other_side.state, "current");
        let b2 = timeline
            .side_steps
            .iter()
            .find(|step| step.number == "B2")
            .unwrap();
        assert_eq!(b2.state, "side");
        assert_eq!(b2.tag, "SIDE BRANCH");

        let main_future = select_step(&mut timeline, "19").expect("step 19 exists");
        assert_eq!(main_future.state, "current");
        assert_eq!(main_future.tag, "CURRENT");
        let b1 = timeline
            .side_steps
            .iter()
            .find(|step| step.number == "B1")
            .unwrap();
        assert_eq!(b1.state, "side");
        assert_eq!(b1.tag, "SIDE BRANCH");
    }

    #[test]
    fn switching_branches_swaps_step_lists_and_updates_labels_and_badge() {
        let original = demo_snapshot().timeline;
        let mut timeline = original.clone();
        assert!(switch_active_branch(&mut timeline));
        assert_eq!(timeline.branch, original.side_label);
        assert_eq!(timeline.side_label, "main");
        let side_numbers: Vec<&str> = timeline
            .steps
            .iter()
            .map(|step| step.number.as_str())
            .collect();
        assert_eq!(side_numbers, vec!["B1", "B2"]);
        let old_main_numbers: Vec<String> = original
            .steps
            .iter()
            .map(|step| step.number.clone())
            .collect();
        let new_side_numbers: Vec<String> = timeline
            .side_steps
            .iter()
            .map(|step| step.number.clone())
            .collect();
        assert_eq!(new_side_numbers, old_main_numbers);
        assert_eq!(timeline.side_detail, "2 steps");
        assert_eq!(timeline.steps_badge, "2 steps · 2 branches");

        assert!(switch_active_branch(&mut timeline));
        assert_eq!(timeline.branch, "main");
        assert_eq!(timeline.side_label, original.side_label);
        assert_eq!(timeline.steps.len(), original.steps.len());
        assert_eq!(timeline.side_steps.len(), original.side_steps.len());
        assert_eq!(
            timeline.side_detail,
            format!("{} steps", original.steps.len())
        );

        let mut empty_side = demo_snapshot().timeline;
        empty_side.side_label.clear();
        let before = empty_side.branch.clone();
        assert!(!switch_active_branch(&mut empty_side));
        assert_eq!(empty_side.branch, before);

        let mut same_label = demo_snapshot().timeline;
        same_label.side_label = same_label.branch.clone();
        assert!(!switch_active_branch(&mut same_label));
    }

    #[test]
    fn tone_colors_follow_theme_palette_and_default_to_accent() {
        for theme in [Theme::dark(), Theme::light()] {
            assert_eq!(
                tone_colors("amber", theme),
                (theme.amber(), theme.amber_soft())
            );
            assert_eq!(
                tone_colors("violet", theme),
                (theme.violet(), theme.violet_soft())
            );
            assert_eq!(
                tone_colors("accent", theme),
                (theme.accent_text(), theme.accent_soft())
            );
            assert_eq!(
                tone_colors("unknown", theme),
                (theme.accent_text(), theme.accent_soft())
            );
        }
        assert_ne!(
            tone_colors("violet", Theme::dark()),
            tone_colors("violet", Theme::light())
        );
    }

    #[test]
    fn demo_timeline_has_one_current_step_and_active_side_branch() {
        let timeline = demo_snapshot().timeline;
        let current: Vec<&TimelineStep> = timeline
            .steps
            .iter()
            .filter(|step| step.state == "current")
            .collect();
        assert_eq!(current.len(), 1);
        assert_eq!(current[0].number, "18");
        assert_eq!(timeline.selected.number, 18);
        assert_eq!(timeline.selected.title, current[0].title);
        assert!(
            timeline
                .side_steps
                .iter()
                .all(|step| step.state == "side" && step.tag == "SIDE BRANCH")
        );
        assert_eq!(
            timeline
                .versions
                .iter()
                .filter(|version| version.current)
                .count(),
            1
        );
    }
}
