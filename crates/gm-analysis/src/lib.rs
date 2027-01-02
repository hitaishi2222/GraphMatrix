//! Analysis workspace: tool browser, schema-driven form, results and curve
//! preview.

use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, Div, Entity, FontWeight, InteractiveElement, IntoElement, ParentElement, Styled,
    canvas, div, rgb,
};

use gm_bridge::{Analysis, FormItem, Metric, SelectedTool, ToolGroup, Worksheet};
use gm_ui::{
    ActionDispatch, BadgeTone, FONT_MONO, FONT_SANS, TextInputState, Theme, badge, click_action,
    icon, micro_small, one_line, select_box, toggle_row,
};

/// Control rendered for an analysis form row.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FormControlKind {
    Section,
    Number,
    Fixed,
    Select,
}

pub fn form_control_kind(kind: &str) -> FormControlKind {
    match kind.trim() {
        "section" => FormControlKind::Section,
        "number" => FormControlKind::Number,
        "fixed" => FormControlKind::Fixed,
        _ => FormControlKind::Select,
    }
}

pub fn form_control_clickable(kind: &str) -> bool {
    matches!(
        form_control_kind(kind),
        FormControlKind::Number | FormControlKind::Select
    )
}

pub fn unit_suffix(unit: &str) -> Option<&str> {
    let trimmed = unit.trim();
    (!trimmed.is_empty()).then_some(trimmed)
}

pub fn column_option_label(name: &str, units: &str) -> String {
    let name = name.trim();
    match unit_suffix(units) {
        Some(units) => format!("{name} · {units}"),
        None => name.to_string(),
    }
}

pub fn split_column_option(value: &str) -> (&str, Option<&str>) {
    match value.split_once('·') {
        Some((name, units)) => (name.trim(), unit_suffix(units)),
        None => (value.trim(), None),
    }
}

pub fn numeric_column_options(worksheet: &Worksheet) -> Vec<String> {
    worksheet
        .columns
        .iter()
        .filter(|column| column.kind != "Text")
        .map(|column| column_option_label(&column.name, &column.units))
        .collect()
}

pub fn y_column_options(worksheet: &Worksheet, x_value: &str) -> Vec<String> {
    let (x_name, _) = split_column_option(x_value);
    numeric_column_options(worksheet)
        .into_iter()
        .filter(|option| split_column_option(option).0 != x_name)
        .collect()
}

pub fn sheet_option_labels(targets: &[(String, String)]) -> Vec<String> {
    targets
        .iter()
        .map(|(book, sheet)| format!("{book} / {sheet}"))
        .collect()
}

pub fn parse_sheet_option(value: &str) -> Option<(String, String)> {
    let (book, sheet) = value.split_once(" / ").or_else(|| value.split_once('/'))?;
    let book = book.trim();
    let sheet = sheet.trim();
    if book.is_empty() || sheet.is_empty() {
        None
    } else {
        Some((book.to_string(), sheet.to_string()))
    }
}

/// Static select options exposed by a tool's schema, matching the shell's
/// form cycling order.
pub fn select_field_options(tool_id: &str, label: &str) -> Vec<&'static str> {
    let tool = tool_id.trim().to_ascii_lowercase();
    match label {
        "Detect" if tool == "deconv" => vec!["Gaussian", "Lorentzian"],
        "Detect" => vec![
            "Prominence & width",
            "Gaussian",
            "Lorentzian",
            "pseudo-Voigt",
        ],
        "Baseline" => vec!["None", "SNIP · 32 pts", "Linear", "Polynomial · 3"],
        "Smoothing" => vec!["None", "Savitzky–Golay (11, 3)", "Moving average · 5"],
        "Model" if tool == "surface_fit" => vec!["Gaussian + plane"],
        "Model" => vec![
            "Exponential Decay",
            "Exponential Growth",
            "Gaussian",
            "Log-Normal",
            "Lorentzian",
            "Power Law",
            "Pseudo-Voigt",
            "Sigmoid",
            "Sinusoid",
            "Step",
        ],
        "Loss" => vec!["linear", "soft_l1", "huber", "cauchy", "arctan"],
        "Fit" => vec!["Ordinary least squares", "Through origin"],
        "Summary" => vec!["Full statistics", "Summary table", "Basic"],
        "Bins" => vec![
            "Sturges",
            "Scott",
            "Freedman–Diaconis",
            "Manual / bin count",
        ],
        "Window" => vec!["Selected range", "Full range"],
        "Test" => vec!["One-way ANOVA", "Two-sample t-test"],
        "Scope" => vec!["All sheets", "Active sheet", "Current workbook"],
        "Method" if tool == "correlate" => vec!["Pearson", "Spearman"],
        "Method" if matches!(tool.as_str(), "smooth" | "signals") => vec![
            "Smooth (Savitzky-Golay)",
            "Moving Average",
            "Low-pass Filter",
            "High-pass Filter",
            "FFT Spectrum",
            "Derivative",
            "Integrate",
            "Interpolate",
            "Baseline (polynomial)",
            "Baseline (linear)",
            "Baseline (ALS)",
            "Baseline (rolling ball)",
            "Baseline (rubber band)",
            "Baseline (median)",
        ],
        "Method" => vec!["Default"],
        _ => Vec::new(),
    }
}

/// Advance a select field to its next option, wrapping around. Exact matches
/// win, then ASCII-case-insensitive matches; unknown values restart at option
/// zero.
pub fn next_select_option<'a>(current: &str, options: &[&'a str]) -> Option<&'a str> {
    if options.is_empty() {
        return None;
    }
    let current = current.trim();
    let next = options
        .iter()
        .position(|option| *option == current)
        .or_else(|| {
            options
                .iter()
                .position(|option| option.eq_ignore_ascii_case(current))
        })
        .map(|index| (index + 1) % options.len())
        .unwrap_or(0);
    Some(options[next])
}

/// Cycle one select form field in place. Changing X keeps Y distinct from X,
/// matching the shell's analysis form behavior.
pub fn cycle_select_field(
    form: &mut [FormItem],
    index: usize,
    tool_id: &str,
    worksheet: &Worksheet,
) -> Option<String> {
    let field = form.get(index)?;
    let label = field.label.clone();
    let value = field.value.clone();
    let options: Vec<String> = match label.as_str() {
        "X column" => numeric_column_options(worksheet),
        "Y column" => {
            let x_value = form
                .iter()
                .find(|item| item.label == "X column")
                .map(|item| item.value.as_str())
                .unwrap_or("");
            y_column_options(worksheet, x_value)
        }
        _ => select_field_options(tool_id, &label)
            .into_iter()
            .map(str::to_string)
            .collect(),
    };
    let option_refs: Vec<&str> = options.iter().map(String::as_str).collect();
    let next = next_select_option(&value, &option_refs)?.to_string();
    form[index].value = next.clone();
    if label == "X column" {
        let (x_name, _) = split_column_option(&next);
        let y_matches_x = form
            .iter()
            .any(|item| item.label == "Y column" && split_column_option(&item.value).0 == x_name);
        if y_matches_x {
            let replacement = numeric_column_options(worksheet)
                .into_iter()
                .find(|option| split_column_option(option).0 != x_name);
            if let (Some(replacement), Some(y_item)) = (
                replacement,
                form.iter_mut().find(|item| item.label == "Y column"),
            ) {
                y_item.value = replacement;
            }
        }
    }
    Some(next)
}

/// Apply tool selection to the tool groups and build the selected-tool header.
/// Exactly one tool is active when `id` resolves; unknown ids leave all tools
/// inactive and fall back to the id as the title.
pub fn select_tool(groups: &mut [ToolGroup], id: &str) -> SelectedTool {
    let mut title = id.to_string();
    let mut icon = "waves".to_string();
    let mut group_name = String::new();
    for group in groups.iter() {
        for tool in &group.tools {
            if tool.id == id {
                title = tool.name.clone();
                icon = tool.icon.clone();
                group_name = group.label.clone();
            }
        }
    }
    for group in groups.iter_mut() {
        for tool in group.tools.iter_mut() {
            tool.active = tool.id == id;
        }
    }
    let subtitle = if group_name.is_empty() {
        String::new()
    } else {
        format!("{group_name} · schema-driven setup")
    };
    SelectedTool {
        title,
        subtitle,
        badge: id.to_uppercase(),
        icon,
    }
}

pub fn toggle_parameter_key(label: &str) -> String {
    match label {
        "Subtract baseline" => "subtract_baseline".to_string(),
        "Detect negative peaks" => "negative".to_string(),
        "Refine peak centres" => "refine".to_string(),
        other => other.trim().to_lowercase().replace(' ', "_"),
    }
}

pub fn table_is_indexed(columns: &[String]) -> bool {
    columns.first().is_some_and(|column| column.trim() == "#")
}

fn metric_card(metric: &Metric, th: Theme) -> Div {
    div()
        .flex_1()
        .h(px(64.0))
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .px(px(11.0))
        .py(px(9.0))
        .flex()
        .flex_col()
        .justify_between()
        .child(micro_small(&metric.label, th.text_tertiary()))
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(18.0))
                .font_weight(FontWeight(700.0))
                .line_height(px(22.0))
                .text_color(th.text_primary())
                .child(metric.value.clone()),
        )
        .child(one_line(
            metric.caption.clone(),
            9.5,
            400.0,
            th.text_tertiary(),
        ))
}

fn tools_rail(analysis: &Analysis, th: Theme, dispatch: &ActionDispatch) -> Div {
    let mut list = div().flex().flex_col().gap(px(1.0)).pt(px(8.0));
    if !analysis.recipes.is_empty() {
        list = list.child(
            div()
                .h(px(26.0))
                .px(px(16.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(micro_small(
                    &format!("{} RECIPES", analysis.recipes.len()),
                    th.text_tertiary(),
                ))
                .child(
                    div()
                        .id("ana-recipe-list")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ana.recipe.list"))
                        .child(icon("refresh-cw", 11.0, th.text_tertiary())),
                )
                .child(badge(
                    analysis.recipe_badge.clone(),
                    BadgeTone::Amber,
                    th,
                    18.0,
                )),
        );
        for (index, recipe) in analysis.recipes.iter().enumerate() {
            let active = recipe.active
                || analysis
                    .active_recipe
                    .as_ref()
                    .is_some_and(|a| a.name == recipe.name);
            let mut card = div()
                .id(gpui::SharedString::from(format!("ana-recipe-{index}")))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, format!("ana.recipe:{index}")))
                .mx(px(8.0))
                .mb(px(4.0))
                .p(px(8.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(if active {
                    th.accent_border()
                } else {
                    th.border_subtle()
                })
                .bg(if active {
                    th.accent_soft()
                } else {
                    th.bg_card()
                })
                .flex()
                .flex_col()
                .gap(px(3.0))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(5.0))
                        .child(one_line(
                            recipe.name.clone(),
                            10.5,
                            600.0,
                            if active {
                                th.accent_text()
                            } else {
                                th.text_primary()
                            },
                        ))
                        .child(div().flex_1())
                        .when(recipe.saved, |d| {
                            d.child(badge("saved", BadgeTone::Accent, th, 16.0))
                        })
                        .when(recipe.builtin, |d| {
                            d.child(badge("template", BadgeTone::Neutral, th, 16.0))
                        }),
                )
                .child(one_line(
                    recipe.summary.clone(),
                    9.0,
                    400.0,
                    th.text_tertiary(),
                ))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(5.0))
                        .child(one_line(
                            format!(
                                "{} step{}",
                                recipe.steps.len(),
                                if recipe.steps.len() == 1 { "" } else { "s" }
                            ),
                            8.5,
                            400.0,
                            th.text_tertiary(),
                        ))
                        .child(div().size(px(5.0)).rounded_full().bg(if recipe.valid {
                            th.success()
                        } else {
                            th.amber()
                        }))
                        .child(one_line(
                            if recipe.valid { "valid" } else { "check" },
                            8.5,
                            500.0,
                            if recipe.valid {
                                th.success()
                            } else {
                                th.amber()
                            },
                        )),
                );
            if active {
                card = card.border_1().border_color(th.accent_border());
            }
            list = list.child(card);
        }
        list = list.child(div().h(px(1.0)).w_full().bg(th.border_subtle()).my(px(4.0)));
    }
    let mut tool_groups: Vec<ToolGroup> = analysis.groups.clone();
    let has_surface = tool_groups
        .iter()
        .flat_map(|g| g.tools.iter())
        .any(|t| t.id == "surface_fit");
    if !has_surface {
        tool_groups.push(ToolGroup {
            label: "SURFACE & 3D".into(),
            tools: vec![gm_bridge::Tool {
                id: "surface_fit".into(),
                name: "Surface fit".into(),
                icon: "layers".into(),
                active: analysis.selected_tool.badge == "SURFACE_FIT",
            }],
        });
    }
    for ToolGroup { label, tools } in &tool_groups {
        list = list.child(
            div()
                .h(px(26.0))
                .px(px(16.0))
                .flex()
                .items_center()
                .child(micro_small(label, th.text_tertiary())),
        );
        for tool in tools {
            let active = tool.active;
            let (bg, border, fg, icon_color, weight) = if active {
                (
                    Some(th.accent_soft()),
                    Some(th.accent_border()),
                    th.accent_text(),
                    th.accent_text(),
                    600.0,
                )
            } else {
                (None, None, th.text_secondary(), th.text_tertiary(), 500.0)
            };
            let mut row = div()
                .id(gpui::SharedString::from(format!("ana-tool-{}", tool.id)))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, format!("ana.tool:{}", tool.id)))
                .h(px(30.0))
                .mx(px(8.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(9.0))
                .rounded(px(6.0))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(weight))
                .text_color(fg)
                .child(icon(leak_icon(&tool.icon), 14.0, icon_color))
                .child(
                    div()
                        .flex_1()
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .child(tool.name.clone()),
                );
            if active {
                row = row.child(div().size(px(5.0)).rounded_full().bg(th.accent()));
            }
            if let Some(bg) = bg {
                row = row.bg(bg);
            }
            if let Some(border) = border {
                row = row.border_1().border_color(border);
            }
            list = list.child(row);
        }
    }

    div()
        .w(px(244.0))
        .flex_none()
        .h_full()
        .rounded(px(10.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_panel())
        .flex()
        .flex_col()
        .overflow_hidden()
        .child(
            div()
                .h(px(42.0))
                .flex_none()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .px(px(12.0))
                .border_b_1()
                .border_color(th.border_subtle())
                .child(icon("flask-conical", 15.0, th.accent_text()))
                .child(one_line("Recipe library", 12.5, 600.0, th.text_primary()))
                .child(div().flex_1())
                .child(badge(
                    analysis.tool_count.to_string(),
                    BadgeTone::Neutral,
                    th,
                    20.0,
                )),
        )
        .child(
            div()
                .id("ana-left-scroll")
                .flex_1()
                .min_h(px(0.0))
                .overflow_y_scroll()
                .child(list),
        )
        .child(
            div().flex_none().p(px(8.0)).pt(px(0.0)).child(
                div()
                    .id("ana-digitize-card")
                    .cursor_pointer()
                    .on_click(click_action(dispatch, "ana.digitize"))
                    .h(px(54.0))
                    .w_full()
                    .rounded(px(8.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_card())
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(8.0))
                    .px(px(10.0))
                    .child(
                        div()
                            .size(px(26.0))
                            .rounded(px(6.0))
                            .bg(th.bg_elevated())
                            .flex()
                            .items_center()
                            .justify_center()
                            .child(icon("scan-line", 13.0, th.text_secondary())),
                    )
                    .child(
                        div()
                            .flex_1()
                            .flex()
                            .flex_col()
                            .gap(px(2.0))
                            .child(one_line(
                                "Digitize from image",
                                11.0,
                                600.0,
                                th.text_primary(),
                            ))
                            .child(one_line(
                                "Extract (x, y) from a plot",
                                9.5,
                                400.0,
                                th.text_tertiary(),
                            )),
                    )
                    .child(icon("arrow-up-right", 12.0, th.text_tertiary())),
            ),
        )
}

fn leak_icon(name: &str) -> &'static str {
    // DTO strings are short and static in the fixture; map to the embedded set.
    match name {
        "sigma" => "sigma",
        "chart-scatter" => "chart-scatter",
        "chart-column" => "chart-column",
        "chart-line" => "chart-line",
        "chart-spline" => "chart-spline",
        "activity" => "activity",
        "waves" => "waves",
        "layers" => "layers",
        "sliders-horizontal" => "sliders-horizontal",
        "filter" => "filter",
        "flask-conical" => "flask-conical",
        "database" => "database",
        _ => "activity",
    }
}

fn recipe_step_state_color(state: &str, th: Theme) -> gpui::Rgba {
    match state.to_ascii_lowercase().as_str() {
        "done" | "ok" | "valid" => th.success(),
        "running" | "active" => th.accent(),
        "error" | "cancelled" => th.danger(),
        _ => th.text_tertiary(),
    }
}

fn recipe_editor_card(
    recipe: &gm_bridge::ActiveRecipe,
    th: Theme,
    dispatch: &ActionDispatch,
) -> Div {
    let status = if recipe.status.trim().is_empty() {
        "idle".to_string()
    } else {
        recipe.status.clone()
    };
    let percent = if recipe.percent > 0 {
        recipe.percent
    } else {
        (recipe.progress.clamp(0.0, 1.0) * 100.0).round() as u32
    };
    let tone = match status.as_str() {
        "done" => BadgeTone::Accent,
        "validated" => BadgeTone::Accent,
        "running" => BadgeTone::Amber,
        "error" | "cancelled" => BadgeTone::Danger,
        _ => BadgeTone::Neutral,
    };
    let mut steps = div().flex().flex_col().gap(px(3.0));
    for (idx, step) in recipe.steps.iter().enumerate() {
        let color = recipe_step_state_color(&step.state, th);
        steps = steps.child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .h(px(20.0))
                .child(div().size(px(5.0)).rounded_full().bg(color))
                .child(
                    div()
                        .w(px(14.0))
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(th.text_tertiary())
                        .child(format!("{}", idx + 1)),
                )
                .child(
                    div()
                        .flex_1()
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .text_color(if step.state == "done" {
                            th.text_primary()
                        } else {
                            th.text_secondary()
                        })
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .child(if step.label.trim().is_empty() {
                            step.tool.clone()
                        } else {
                            step.label.clone()
                        }),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(color)
                        .child(format!(
                            "{} · {:.0} ms",
                            if step.state.is_empty() {
                                "pending"
                            } else {
                                &step.state
                            },
                            step.elapsed_ms
                        )),
                ),
        );
    }
    let validation = if recipe.validation.checks.is_empty() && recipe.validation.errors.is_empty() {
        div()
    } else {
        let mut checks = div().flex().flex_col().gap(px(2.0));
        for check in &recipe.validation.checks {
            checks = checks.child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(5.0))
                    .child(icon(
                        if check.ok { "check" } else { "x" },
                        11.0,
                        if check.ok { th.success() } else { th.danger() },
                    ))
                    .child(one_line(
                        check.label.clone(),
                        9.5,
                        500.0,
                        th.text_secondary(),
                    ))
                    .child(one_line(
                        check.detail.clone(),
                        9.0,
                        400.0,
                        th.text_tertiary(),
                    )),
            );
        }
        for err in &recipe.validation.errors {
            checks = checks.child(one_line(err.clone(), 9.0, 500.0, th.danger()));
        }
        checks
    };
    let outputs = if recipe.outputs.is_empty() {
        div()
    } else {
        let mut list = div().flex().flex_col().gap(px(2.0));
        for output in &recipe.outputs {
            list = list.child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(5.0))
                    .child(icon("table-2", 11.0, th.accent_text()))
                    .child(one_line(
                        output.label.clone(),
                        9.5,
                        500.0,
                        th.text_primary(),
                    ))
                    .child(one_line(
                        output.detail.clone(),
                        9.0,
                        400.0,
                        th.text_tertiary(),
                    )),
            );
        }
        list
    };
    let batch = if recipe.batch.is_empty() {
        div()
    } else {
        let mut list = div().flex().flex_col().gap(px(2.0));
        for item in &recipe.batch {
            let color = match item.status.as_str() {
                "done" => th.success(),
                "running" => th.accent(),
                "error" => th.danger(),
                _ => th.text_tertiary(),
            };
            list = list.child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(5.0))
                    .child(div().size(px(5.0)).rounded_full().bg(color))
                    .child(one_line(item.sheet.clone(), 9.5, 500.0, th.text_primary()))
                    .child(one_line(item.status.clone(), 8.5, 400.0, color))
                    .child(div().flex_1())
                    .child(one_line(
                        item.detail.clone(),
                        8.5,
                        400.0,
                        th.text_tertiary(),
                    )),
            );
        }
        list
    };
    div()
        .w_full()
        .flex()
        .flex_col()
        .gap(px(7.0))
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .child(icon("book-open", 13.0, th.accent_text()))
                .child(one_line(
                    if recipe.name.trim().is_empty() {
                        "Recipe".into()
                    } else {
                        recipe.name.clone()
                    },
                    11.5,
                    600.0,
                    th.text_primary(),
                ))
                .child(div().flex_1())
                .child(badge(status.clone(), tone, th, 18.0))
                .child(badge(format!("{percent}%"), BadgeTone::Neutral, th, 18.0)),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .flex_wrap()
                .gap(px(4.0))
                .child(badge(recipe.source.clone(), BadgeTone::Neutral, th, 18.0))
                .child(badge(
                    format!("X · {}", recipe.x),
                    BadgeTone::Neutral,
                    th,
                    18.0,
                ))
                .child(badge(
                    format!("Y · {}", recipe.y),
                    BadgeTone::Neutral,
                    th,
                    18.0,
                ))
                .child(badge(
                    if recipe.range.row_start > 0 || recipe.range.row_end > 0 {
                        format!("rows {}–{}", recipe.range.row_start, recipe.range.row_end)
                    } else {
                        "full range".into()
                    },
                    BadgeTone::Neutral,
                    th,
                    18.0,
                )),
        )
        .child(
            div()
                .h(px(6.0))
                .w_full()
                .rounded_full()
                .bg(th.bg_elevated())
                .child(
                    div()
                        .h(px(6.0))
                        .w(px(340.0 * (percent.min(100) as f32 / 100.0)))
                        .rounded_full()
                        .bg(if status == "error" {
                            th.danger()
                        } else {
                            th.accent()
                        }),
                ),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .child(one_line(
                    format!(
                        "Step {} of {} · {:.0} ms",
                        recipe.step_index, recipe.step_count, recipe.elapsed_ms
                    ),
                    9.0,
                    400.0,
                    th.text_tertiary(),
                ))
                .child(div().flex_1())
                .child(action_link(
                    "recipe-validate",
                    "Validate",
                    th,
                    dispatch,
                    "ana.recipe.validate",
                ))
                .child(action_link(
                    "recipe-run",
                    "Run",
                    th,
                    dispatch,
                    "ana.recipe.batch",
                ))
                .child(action_link(
                    "recipe-cancel",
                    "Cancel",
                    th,
                    dispatch,
                    "ana.recipe.cancel",
                ))
                .child(action_link(
                    "recipe-reset",
                    "Reset",
                    th,
                    dispatch,
                    "ana.recipe.reset",
                ))
                .child(action_link(
                    "recipe-edit",
                    "Edit",
                    th,
                    dispatch,
                    "ana.recipe.edit",
                ))
                .child(action_link(
                    "recipe-save",
                    "Save",
                    th,
                    dispatch,
                    "ana.recipe.save",
                ))
                .child(action_link(
                    "recipe-del",
                    "Delete",
                    th,
                    dispatch,
                    "ana.recipe.delete",
                )),
        )
        .child(steps)
        .child(validation)
        .child(outputs)
        .child(batch)
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(icon("terminal", 11.0, th.text_tertiary()))
                .child(
                    div()
                        .id("recipe-reproduce")
                        .flex_1()
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(th.text_tertiary())
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .on_click(click_action(dispatch, "ana.recipe.reproduce"))
                        .child(if recipe.reproduce_command.trim().is_empty() {
                            "graphmatrix pipeline run recipes/recipe.json --project project.gmproj"
                                .into()
                        } else {
                            recipe.reproduce_command.clone()
                        }),
                ),
        )
        .when(!recipe.provenance_note.trim().is_empty(), |d| {
            d.child(one_line(
                recipe.provenance_note.clone(),
                9.0,
                400.0,
                th.text_tertiary(),
            ))
        })
}

fn action_link(
    id: &'static str,
    label: &'static str,
    th: Theme,
    dispatch: &ActionDispatch,
    action: &str,
) -> gpui::Stateful<Div> {
    div()
        .id(id)
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .on_click(click_action(dispatch, action))
        .h(px(22.0))
        .px(px(7.0))
        .rounded(px(5.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .flex()
        .items_center()
        .font_family(FONT_SANS)
        .text_size(px(9.0))
        .font_weight(FontWeight(500.0))
        .text_color(th.text_primary())
        .child(label)
}

fn setup_panel(
    analysis: &Analysis,
    th: Theme,
    dispatch: &ActionDispatch,
    focused_param: Option<usize>,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let tool = &analysis.selected_tool;
    let mut body = div().flex().flex_col();
    if let Some(recipe) = analysis.active_recipe.as_ref() {
        body = body.child(recipe_editor_card(recipe, th, dispatch));
        body = body.child(div().h(px(10.0)));
        body = body.child(div().h(px(1.0)).w_full().bg(th.border_subtle()));
        body = body.child(div().h(px(10.0)));
    }
    for (idx, item) in analysis.form.iter().enumerate() {
        let control_kind = form_control_kind(&item.kind);
        if control_kind == FormControlKind::Section {
            if idx > 0 {
                body = body.child(div().h(px(8.0)));
            }
            body = body.child(
                div()
                    .h(px(14.0))
                    .flex()
                    .items_center()
                    .child(micro_small(&item.label, th.text_tertiary())),
            );
            body = body.child(div().h(px(6.0)));
            continue;
        }
        let control = match control_kind {
            FormControlKind::Number => number_field(
                &item.value,
                &item.unit,
                th,
                focused_param == Some(idx),
                input_state,
            ),
            FormControlKind::Fixed => gm_ui::input_box(item.value.clone(), th, false, false),
            FormControlKind::Select => select_box(item.value.clone(), th),
            FormControlKind::Section => unreachable!(),
        };
        let clickable = form_control_clickable(&item.kind);
        let mut row = div()
            .id(gpui::SharedString::from(format!("ana-field-{idx}")))
            .h(px(36.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0));
        if clickable {
            row = row
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, format!("ana.form:{idx}")));
        }
        body = body.child(
            row.child(
                div()
                    .w(px(76.0))
                    .flex_none()
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .text_color(th.text_secondary())
                    .child(item.label.clone()),
            )
            .child(div().flex_1().child(control)),
        );
    }
    body = body
        .child(div().h(px(10.0)))
        .child(div().h(px(1.0)).w_full().bg(th.border_subtle()))
        .child(div().h(px(10.0)));
    for (ti, t) in analysis.toggles.iter().enumerate() {
        let label = leak_label(&t.label);
        body = body.child(
            div()
                .id(gpui::SharedString::from(format!("ana-toggle-{ti}")))
                .cursor_pointer()
                .on_click(click_action(dispatch, format!("ana.toggle:{ti}")))
                .h(px(20.0))
                .child(toggle_row(label, t.on, th)),
        );
    }
    body = body
        .child(div().h(px(8.0)))
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(9.5))
                .line_height(px(14.0))
                .text_color(th.text_tertiary())
                .child(analysis.form_note.clone()),
        )
        .child(div().h(px(10.0)))
        .child(
            div()
                .flex()
                .flex_row()
                .gap(px(8.0))
                .child(
                    div()
                        .id("ana-run")
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.accent()))
                        .on_click(click_action(dispatch, "ana.run"))
                        .flex_1()
                        .h(px(32.0))
                        .rounded(px(6.0))
                        .bg(th.accent())
                        .flex()
                        .items_center()
                        .justify_center()
                        .gap(px(6.0))
                        .font_family(FONT_SANS)
                        .text_size(px(11.5))
                        .font_weight(FontWeight(600.0))
                        .text_color(th.on_accent())
                        .child(icon("play", 13.0, th.on_accent()))
                        .child("Run analysis"),
                )
                .child(
                    div()
                        .id("ana-reset")
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.bg_hover()))
                        .on_click(click_action(dispatch, "ana.reset"))
                        .h(px(32.0))
                        .px(px(14.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .flex()
                        .items_center()
                        .justify_center()
                        .font_family(FONT_SANS)
                        .text_size(px(11.5))
                        .font_weight(FontWeight(500.0))
                        .text_color(th.text_primary())
                        .child("Reset"),
                ),
        )
        .child(
            div()
                .pt(px(8.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .child(
                    div()
                        .px(px(4.0))
                        .h(px(16.0))
                        .rounded(px(3.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .flex()
                        .items_center()
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(th.text_tertiary())
                        .child("⌘↵"),
                )
                .child(one_line(
                    "to run · results update in place",
                    9.5,
                    400.0,
                    th.text_tertiary(),
                )),
        );

    div()
        .w(px(356.0))
        .flex_none()
        .h_full()
        .rounded(px(10.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_panel())
        .flex()
        .flex_col()
        .overflow_hidden()
        .child(
            div()
                .h(px(50.0))
                .flex_none()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(9.0))
                .px(px(14.0))
                .border_b_1()
                .border_color(th.border_subtle())
                .child(
                    div()
                        .size(px(30.0))
                        .rounded(px(7.0))
                        .bg(th.accent_soft())
                        .border_1()
                        .border_color(th.accent_border())
                        .flex()
                        .items_center()
                        .justify_center()
                        .child(icon(leak_icon(&tool.icon), 15.0, th.accent_text())),
                )
                .child(
                    div()
                        .flex_1()
                        .flex()
                        .flex_col()
                        .gap(px(2.0))
                        .child(one_line(tool.title.clone(), 12.5, 600.0, th.text_primary()))
                        .child(one_line(
                            tool.subtitle.clone(),
                            10.0,
                            400.0,
                            th.text_tertiary(),
                        )),
                )
                .child(badge(tool.badge.clone(), BadgeTone::Neutral, th, 20.0)),
        )
        .child(
            div()
                .id("ana-center-scroll")
                .flex_1()
                .min_h(px(0.0))
                .px(px(14.0))
                .pt(px(10.0))
                .pb(px(8.0))
                .overflow_y_scroll()
                .child(body),
        )
}

fn leak_label(label: &str) -> &'static str {
    match label {
        "Subtract baseline" => "Subtract baseline",
        "Detect negative peaks" => "Detect negative peaks",
        "Refine peak centres" => "Refine peak centres",
        _ => "Toggle",
    }
}

fn number_field(
    value: &str,
    unit: &str,
    th: Theme,
    focused: bool,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    div()
        .h(px(28.0))
        .w_full()
        .rounded(px(6.0))
        .border_1()
        .border_color(if focused {
            th.accent()
        } else {
            th.border_subtle()
        })
        .bg(th.bg_input())
        .flex()
        .flex_row()
        .items_center()
        .px(px(8.0))
        .gap(px(6.0))
        .child(if focused {
            if let Some(state) = input_state {
                gm_ui::active_input(state, th, true, 11.5).into_any_element()
            } else {
                div()
                    .flex_1()
                    .font_family(FONT_MONO)
                    .text_size(px(11.5))
                    .text_color(th.text_primary())
                    .child(value.to_string())
                    .into_any_element()
            }
        } else {
            div()
                .flex_1()
                .font_family(FONT_MONO)
                .text_size(px(11.5))
                .text_color(th.text_primary())
                .child(value.to_string())
                .into_any_element()
        })
        .child(one_line(
            unit_suffix(unit).unwrap_or("").to_string(),
            9.5,
            400.0,
            th.text_tertiary(),
        ))
        .child(icon("chevrons-up-down", 12.0, th.text_tertiary()))
}

fn preview_panel(analysis: &Analysis, th: Theme) -> Div {
    let res = &analysis.results;
    let chart_w = 560.0_f32;
    let chart_h = 146.0_f32;
    let curve = res.preview_curve.clone();
    let fit = res.preview_fit.clone();
    let peaks = res.preview_peaks.clone();
    let x_max = res.preview_x_max;
    let y_min = res.preview_y_min;
    let y_max = res.preview_y_max;
    let accent = th.accent();
    let grid = if th.light { 0xD9E2EC } else { 0x16222F };
    let canvas_el = canvas(
        move |_bounds, _window, _cx| (),
        move |bounds, _state, window, _cx| {
            gm_figure::view::paint_analysis_preview(
                window,
                bounds,
                chart_w,
                chart_h,
                &curve,
                &fit,
                &peaks,
                x_max,
                y_min,
                y_max,
                if accent == rgb(0x46DCC7) {
                    0x46DCC7
                } else {
                    0x0E9F8F
                },
                grid,
                0x607289,
            );
        },
    )
    .absolute()
    .left(px(0.0))
    .top(px(0.0))
    .w(px(chart_w))
    .h(px(chart_h));

    let mut markers: Vec<AnyElement> = Vec::new();
    for (i, peak) in res.preview_peaks.iter().enumerate() {
        let (x, y) = gm_figure::view::analysis_preview_point(
            chart_w, chart_h, peak[0], peak[1], x_max, y_min, y_max,
        );
        markers.push(
            div()
                .absolute()
                .left(px(x - 8.0))
                .top(px(y - 20.0))
                .size(px(16.0))
                .rounded(px(4.0))
                .bg(th.amber())
                .flex()
                .items_center()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(rgb(0x1B1305))
                .child(format!("{}", i + 1))
                .into_any_element(),
        );
    }

    // Y-axis labels.
    for (label, frac) in [("1.0", 0.0_f32), ("0.0", 0.5), ("−1.0", 1.0)] {
        let top = 26.0 + (146.0 - 22.0 - 26.0) * frac - 6.0;
        markers.push(
            div()
                .absolute()
                .left(px(0.0))
                .top(px(top))
                .w(px(28.0))
                .flex()
                .justify_end()
                .font_family(FONT_SANS)
                .text_size(px(8.5))
                .text_color(th.text_tertiary())
                .child(label)
                .into_any_element(),
        );
    }
    for (i, label) in ["0", "2", "4", "6", "8", "10"].iter().enumerate() {
        let frac = match i {
            0 => 0.0,
            1 => 0.2,
            2 => 0.4,
            3 => 0.6,
            4 => 0.8,
            _ => 1.0,
        };
        let x = 14.0 + (560.0 - 28.0) * frac;
        markers.push(
            div()
                .absolute()
                .left(px(x - 10.0))
                .top(px(126.0))
                .w(px(20.0))
                .flex()
                .justify_center()
                .font_family(FONT_SANS)
                .text_size(px(8.5))
                .text_color(th.text_tertiary())
                .child(*label)
                .into_any_element(),
        );
    }

    div()
        .h(px(178.0))
        .w_full()
        .flex_none()
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .p(px(12.0))
        .flex()
        .flex_col()
        .gap(px(4.0))
        .child(
            div()
                .h(px(18.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(one_line(
                    res.preview_title.clone(),
                    11.5,
                    600.0,
                    th.text_primary(),
                ))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(12.0))
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .items_center()
                                .gap(px(5.0))
                                .child(div().w(px(14.0)).h(px(2.0)).bg(th.accent()))
                                .child(one_line(
                                    res.preview_series_label.clone(),
                                    9.0,
                                    400.0,
                                    th.text_secondary(),
                                )),
                        )
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .items_center()
                                .gap(px(5.0))
                                .child(div().w(px(2.0)).h(px(9.0)).bg(th.violet()))
                                .child(div().w(px(2.0)).h(px(9.0)).bg(th.violet()))
                                .child(one_line(
                                    res.preview_fit_label.clone(),
                                    9.0,
                                    400.0,
                                    th.text_secondary(),
                                )),
                        ),
                ),
        )
        .child(
            div()
                .relative()
                .w(px(chart_w))
                .h(px(chart_h))
                .child(canvas_el)
                .children(markers),
        )
}

fn value_text(value: &serde_json::Value) -> String {
    match value {
        serde_json::Value::String(text) => text.clone(),
        serde_json::Value::Number(number) => number
            .as_f64()
            .map(|f| {
                if f.fract() == 0.0 {
                    format!("{f:.0}")
                } else {
                    format!("{f:.4}")
                }
            })
            .unwrap_or_else(|| number.to_string()),
        serde_json::Value::Null => "—".into(),
        other => other.to_string(),
    }
}

fn normalize_recipe_results(base: &gm_bridge::AnalysisResults) -> gm_bridge::AnalysisResults {
    let mut out = base.clone();
    if out.title.trim().is_empty() {
        out.title = "Recipe result".into();
    }
    if out.metrics.is_empty() && !out.summary.is_empty() {
        for (key, value) in out.summary.iter().take(4) {
            out.metrics.push(Metric {
                label: key.to_uppercase(),
                value: value_text(value),
                caption: String::new(),
            });
        }
    }
    if out.rows.is_empty() && !out.tables.is_empty() {
        let table = out
            .tables
            .values()
            .find_map(|value| value.as_array())
            .cloned()
            .unwrap_or_default();
        let mut rows_iter = table.iter().filter_map(|row| row.as_array().cloned());
        if let Some(header) = rows_iter.next() {
            let indexed = header
                .first()
                .map(|v| value_text(v).trim() == "#")
                .unwrap_or(false);
            out.columns = header.iter().map(value_text).collect();
            for (idx, row) in rows_iter.enumerate() {
                let values: Vec<String> = if indexed {
                    row.iter().skip(1).map(value_text).collect()
                } else {
                    row.iter().map(value_text).collect()
                };
                let n = if indexed {
                    row.first()
                        .and_then(|v| v.as_f64().or_else(|| value_text(v).parse::<f64>().ok()))
                        .map(|v| v as u32)
                        .unwrap_or((idx + 1) as u32)
                } else {
                    (idx + 1) as u32
                };
                out.rows.push(gm_bridge::AnalysisRow { n, values });
            }
        }
    }
    out
}

fn results_panel(analysis: &Analysis, th: Theme, dispatch: &ActionDispatch) -> Div {
    let recipe_result = analysis
        .active_recipe
        .as_ref()
        .and_then(|a| a.results.as_ref())
        .map(normalize_recipe_results);
    let base_res = recipe_result.as_ref().unwrap_or(&analysis.results);
    let res = base_res;
    let mut metrics = div().flex().flex_row().gap(px(8.0));
    for metric in &res.metrics {
        metrics = metrics.child(metric_card(metric, th));
    }

    let mut table = div()
        .w_full()
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .overflow_hidden()
        .flex()
        .flex_col();
    // Header.
    let mut head = div()
        .h(px(30.0))
        .flex()
        .flex_row()
        .items_center()
        .px(px(10.0));
    let indexed = table_is_indexed(&res.columns);
    for (i, col) in res.columns.iter().enumerate() {
        let mut cell = div()
            .flex()
            .items_center()
            .font_family(FONT_SANS)
            .text_size(px(9.0))
            .font_weight(FontWeight(700.0))
            .text_color(th.text_tertiary())
            .whitespace_nowrap();
        cell = if indexed && i == 0 {
            cell.w(px(26.0)).child("#")
        } else {
            cell.flex_1().child(col.clone())
        };
        head = head.child(cell);
    }
    head = head.child(div().w(px(30.0)));
    table = table
        .child(head)
        .child(div().h(px(1.0)).w_full().bg(th.border_subtle()));

    for (ri, row) in res.rows.iter().enumerate() {
        let selected = ri == res.selected_row;
        let mut r = div()
            .id(gpui::SharedString::from(format!("ana-row-{ri}")))
            .cursor_pointer()
            .hover(move |s| s.bg(th.bg_hover()))
            .on_click(click_action(dispatch, format!("ana.row:{ri}")))
            .h(px(34.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .px(px(10.0))
            .font_family(FONT_MONO)
            .text_size(px(10.5))
            .text_color(if selected {
                th.accent_text()
            } else {
                th.text_secondary()
            });
        if selected {
            r = r.bg(th.accent_soft());
        }
        if indexed {
            r = r.child(
                div()
                    .w(px(26.0))
                    .font_weight(FontWeight(if selected { 700.0 } else { 400.0 }))
                    .child(format!("{}", row.n)),
            );
        }
        for value in &row.values {
            r = r.child(
                div()
                    .flex_1()
                    .whitespace_nowrap()
                    .font_weight(FontWeight(if selected { 600.0 } else { 400.0 }))
                    .child(value.clone()),
            );
        }
        r = r.child(div().w(px(30.0)).flex().justify_end().child(icon(
            if selected { "target" } else { "circle-dot" },
            13.0,
            if selected {
                th.accent_text()
            } else {
                th.text_tertiary()
            },
        )));
        table = table.child(r);
        table = table.child(div().h(px(1.0)).w_full().bg(th.border_subtle()));
    }

    let mut actions = div().flex().flex_row().items_center().gap(px(8.0));
    actions = actions
        .child(
            div()
                .id("ana-add-columns")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "ana.add_columns"))
                .h(px(28.0))
                .px(px(10.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .flex()
                .items_center()
                .gap(px(6.0))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(500.0))
                .text_color(th.text_primary())
                .child(icon("table-2", 13.0, th.accent_text()))
                .child("Add as columns"),
        )
        .child(
            div()
                .id("ana-plot")
                .cursor_pointer()
                .on_click(click_action(dispatch, "ana.plot"))
                .h(px(28.0))
                .px(px(10.0))
                .rounded(px(6.0))
                .bg(th.accent())
                .flex()
                .items_center()
                .gap(px(6.0))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(600.0))
                .text_color(th.on_accent())
                .child(icon("chart-spline", 13.0, th.on_accent()))
                .child("Plot on active graph"),
        )
        .child(
            div()
                .id("ana-annotate")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "ana.annotate"))
                .h(px(28.0))
                .px(px(10.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .flex()
                .items_center()
                .gap(px(6.0))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(500.0))
                .text_color(th.text_primary())
                .child(icon("type", 13.0, th.text_secondary()))
                .child("Annotate on graph"),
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
        .child(
            div()
                .h(px(58.0))
                .flex_none()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(9.0))
                .px(px(14.0))
                .border_b_1()
                .border_color(th.border_subtle())
                .child(
                    div()
                        .size(px(28.0))
                        .rounded(px(7.0))
                        .bg(th.accent_soft())
                        .flex()
                        .items_center()
                        .justify_center()
                        .child(icon("waves", 15.0, th.accent_text())),
                )
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(7.0))
                        .child(one_line(res.title.clone(), 13.5, 600.0, th.text_primary()))
                        .child(badge(res.badge.clone(), BadgeTone::Neutral, th, 20.0)),
                )
                .child(
                    div()
                        .flex_1()
                        .font_family(FONT_MONO)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .child(res.run_label.clone()),
                )
                .child(
                    div()
                        .id("ana-export-table")
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.bg_hover()))
                        .on_click(click_action(dispatch, "ana.export_table"))
                        .h(px(28.0))
                        .px(px(10.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .flex()
                        .items_center()
                        .gap(px(6.0))
                        .font_family(FONT_SANS)
                        .text_size(px(11.0))
                        .font_weight(FontWeight(500.0))
                        .text_color(th.text_primary())
                        .child(icon("download", 13.0, th.text_secondary()))
                        .child("Export table"),
                )
                .child(
                    div()
                        .id("ana-more")
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.bg_hover()))
                        .on_click(click_action(dispatch, "ana.more"))
                        .child(icon("ellipsis", 15.0, th.text_tertiary())),
                ),
        )
        .child(
            div()
                .flex_1()
                .min_h(px(0.0))
                .px(px(16.0))
                .pt(px(8.0))
                .flex()
                .flex_col()
                .gap(px(10.0))
                .child(one_line(
                    res.subtitle.clone(),
                    11.0,
                    400.0,
                    th.text_tertiary(),
                ))
                .child(metrics)
                .child(preview_panel(analysis, th))
                .child(table)
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .gap(px(8.0))
                        .child(
                            div()
                                .id("ana-curve-select")
                                .cursor_pointer()
                                .on_click(click_action(dispatch, "ana.curve:0"))
                                .flex_1()
                                .child(select_box(res.curve_selector.clone(), th)),
                        )
                        .child(
                            div()
                                .id("ana-sheet-select")
                                .cursor_pointer()
                                .on_click(click_action(dispatch, "ana.sheet:0"))
                                .flex_1()
                                .child(select_box(res.sheet_selector.clone(), th)),
                        )
                        .child(
                            div()
                                .flex()
                                .items_center()
                                .font_family(FONT_SANS)
                                .text_size(px(10.0))
                                .text_color(th.text_tertiary())
                                .child("Curve → sheet"),
                        ),
                )
                .child(actions),
        )
        .child(
            div()
                .h(px(32.0))
                .flex_none()
                .border_t_1()
                .border_color(th.border_subtle())
                .px(px(14.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .child(icon("info", 12.0, th.text_tertiary()))
                        .child(one_line(
                            res.provenance.clone(),
                            9.5,
                            400.0,
                            th.text_tertiary(),
                        )),
                )
                .child(one_line(
                    "Provenance log updated",
                    9.5,
                    400.0,
                    th.text_tertiary(),
                )),
        )
        .when(analysis.active_recipe.is_some(), |d| {
            let recipe = analysis.active_recipe.as_ref().unwrap();
            let mut extras = div().flex().flex_col().gap(px(4.0)).child(one_line(
                "Outputs",
                9.0,
                700.0,
                th.text_tertiary(),
            ));
            for output in &recipe.outputs {
                extras = extras.child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .child(icon("table-2", 11.0, th.accent_text()))
                        .child(one_line(
                            output.label.clone(),
                            10.0,
                            500.0,
                            th.text_primary(),
                        ))
                        .child(one_line(
                            output.detail.clone(),
                            9.0,
                            400.0,
                            th.text_tertiary(),
                        )),
                );
            }
            for item in &recipe.batch {
                extras = extras.child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .child(one_line(
                            format!("Batch · {}", item.sheet),
                            9.5,
                            500.0,
                            th.text_secondary(),
                        ))
                        .child(one_line(
                            item.status.clone(),
                            9.0,
                            400.0,
                            th.text_tertiary(),
                        ))
                        .child(one_line(
                            item.detail.clone(),
                            9.0,
                            400.0,
                            th.text_tertiary(),
                        )),
                );
            }
            if !recipe.reproduce_command.trim().is_empty() {
                extras = extras.child(
                    div()
                        .id("ana-reproduce")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ana.recipe.reproduce"))
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(th.text_tertiary())
                        .child(recipe.reproduce_command.clone()),
                );
            }
            d.child(
                div()
                    .flex_none()
                    .px(px(16.0))
                    .py(px(8.0))
                    .border_t_1()
                    .border_color(th.border_subtle())
                    .child(extras),
            )
        })
}

pub fn render(analysis: &Analysis, th: Theme, dispatch: &ActionDispatch) -> Div {
    render_with_focus(analysis, th, dispatch, None, None)
}

pub fn render_with_focus(
    analysis: &Analysis,
    th: Theme,
    dispatch: &ActionDispatch,
    focused_param: Option<usize>,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let header = div()
        .h(px(54.0))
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
                .child(one_line("Analysis", 16.0, 700.0, th.text_primary()))
                .child(one_line(
                    "Run a method, inspect results, then add curves or annotations to the figure",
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
                .child(badge(
                    analysis.session_badge.clone(),
                    BadgeTone::Neutral,
                    th,
                    20.0,
                ))
                .child(badge(
                    analysis.recipe_badge.clone(),
                    BadgeTone::Amber,
                    th,
                    20.0,
                )),
        );

    let body = div()
        .flex_1()
        .min_h(px(0.0))
        .px(px(18.0))
        .pb(px(16.0))
        .pt(px(10.0))
        .flex()
        .flex_row()
        .gap(px(12.0))
        .overflow_hidden()
        .child(tools_rail(analysis, th, dispatch))
        .child(setup_panel(
            analysis,
            th,
            dispatch,
            focused_param,
            input_state,
        ))
        .child(results_panel(analysis, th, dispatch));

    div()
        .size_full()
        .flex()
        .flex_col()
        .bg(th.bg_base())
        .child(header)
        .child(body)
}

#[cfg(test)]
mod tests {
    use super::*;
    use gm_bridge::demo_snapshot;

    #[test]
    fn form_control_kinds_map_dto_rows_to_the_expected_widgets() {
        assert_eq!(form_control_kind("section"), FormControlKind::Section);
        assert_eq!(form_control_kind(" number "), FormControlKind::Number);
        assert_eq!(form_control_kind("fixed"), FormControlKind::Fixed);
        assert_eq!(form_control_kind("select"), FormControlKind::Select);
        assert_eq!(form_control_kind("unknown"), FormControlKind::Select);

        assert!(!form_control_clickable("section"));
        assert!(!form_control_clickable("fixed"));
        assert!(form_control_clickable("number"));
        assert!(form_control_clickable("select"));
    }

    #[test]
    fn demo_form_rows_have_valid_section_unit_and_value_semantics() {
        let analysis = demo_snapshot().analysis;
        let tool_total: u32 = analysis.groups.iter().map(|g| g.tools.len() as u32).sum();
        assert_eq!(analysis.tool_count, tool_total);
        let active: Vec<&str> = analysis
            .groups
            .iter()
            .flat_map(|g| g.tools.iter())
            .filter(|t| t.active)
            .map(|t| t.id.as_str())
            .collect();
        assert_eq!(active, vec!["peaks"]);
        assert_eq!(analysis.selected_tool.title, "Peak analysis");
        assert_eq!(analysis.selected_tool.icon, "waves");
        assert_eq!(analysis.selected_tool.badge, "PEAKS");

        let mut sections = 0;
        let mut numbers = 0;
        let mut selects = 0;
        for item in &analysis.form {
            assert!(!item.label.trim().is_empty(), "form row needs a label");
            match form_control_kind(&item.kind) {
                FormControlKind::Section => {
                    sections += 1;
                    assert_eq!(item.value, "");
                    assert_eq!(item.unit, "");
                    assert!(!form_control_clickable(&item.kind));
                }
                FormControlKind::Number => {
                    numbers += 1;
                    let parsed: f64 = item.value.parse().expect("numeric field value parses");
                    assert!(parsed.is_finite());
                    assert!(
                        unit_suffix(&item.unit).is_some(),
                        "numeric fields show a unit"
                    );
                    assert!(form_control_clickable(&item.kind));
                }
                FormControlKind::Select => {
                    selects += 1;
                    assert!(!item.value.trim().is_empty());
                    assert!(form_control_clickable(&item.kind));
                }
                FormControlKind::Fixed => {
                    assert!(!form_control_clickable(&item.kind));
                }
            }
        }
        assert_eq!(sections, 3);
        assert_eq!(numbers, 4);
        assert_eq!(selects, 6);
        assert!(
            analysis
                .toggles
                .iter()
                .all(|t| leak_label(&t.label) != "Toggle")
        );
    }

    #[test]
    fn tool_selection_activates_exactly_one_tool_and_updates_header() {
        let analysis = demo_snapshot().analysis;
        let mut groups = analysis.groups.clone();
        let selected = select_tool(&mut groups, "linear");
        let active: Vec<&str> = groups
            .iter()
            .flat_map(|g| g.tools.iter())
            .filter(|t| t.active)
            .map(|t| t.id.as_str())
            .collect();
        assert_eq!(active, vec!["linear"]);
        assert_eq!(selected.title, "Linear regression");
        assert_eq!(selected.icon, "chart-line");
        assert_eq!(selected.badge, "LINEAR");
        assert!(selected.subtitle.contains("FIT & MODEL"));

        let unknown = select_tool(&mut groups, "mystery");
        assert!(
            groups
                .iter()
                .flat_map(|g| g.tools.iter())
                .all(|t| !t.active)
        );
        assert_eq!(unknown.title, "mystery");
        assert_eq!(unknown.icon, "waves");
        assert_eq!(unknown.badge, "MYSTERY");
        assert_eq!(unknown.subtitle, "");
    }

    #[test]
    fn select_options_cycle_through_tool_specific_variants() {
        let detect = select_field_options("peaks", "Detect");
        assert_eq!(detect.len(), 4);
        assert_eq!(detect[0], "Prominence & width");
        assert_eq!(
            select_field_options("deconv", "Detect"),
            vec!["Gaussian", "Lorentzian"]
        );
        assert_eq!(
            select_field_options("correlate", "Method"),
            vec!["Pearson", "Spearman"]
        );
        assert_eq!(select_field_options("signals", "Method").len(), 14);
        assert!(select_field_options("signals", "Method").contains(&"FFT Spectrum"));
        assert_eq!(select_field_options("nls", "Model").len(), 10);
        assert!(select_field_options("nls", "Model").contains(&"Pseudo-Voigt"));
        assert!(select_field_options("peaks", "Unknown").is_empty());

        let options = [
            "Prominence & width",
            "Gaussian",
            "Lorentzian",
            "pseudo-Voigt",
        ];
        assert_eq!(
            next_select_option("pseudo-Voigt", &options),
            Some("Prominence & width")
        );
        assert_eq!(next_select_option("gaussian", &options), Some("Lorentzian"));
        assert_eq!(
            next_select_option("not-an-option", &options),
            Some("Prominence & width")
        );
        assert_eq!(next_select_option("anything", &[]), None);
    }

    #[test]
    fn demo_select_fields_cycle_in_place_without_touching_number_rows() {
        let snapshot = demo_snapshot();
        let mut form = snapshot.analysis.form.clone();
        let original = form.clone();
        let worksheet = snapshot.worksheet;

        for (index, item) in form.clone().iter().enumerate() {
            if item.kind != "select"
                || matches!(item.label.as_str(), "Sheet" | "X column" | "Y column")
            {
                continue;
            }
            let options = select_field_options("peaks", &item.label);
            let mut seen = vec![item.value.clone()];
            for _ in 1..options.len() {
                let previous = form[index].value.clone();
                let next = cycle_select_field(&mut form, index, "peaks", &worksheet)
                    .expect("static select has options");
                assert_ne!(next, previous);
                seen.push(next);
            }
            let wrapped = cycle_select_field(&mut form, index, "peaks", &worksheet).unwrap();
            assert_eq!(wrapped, original[index].value);
            assert_eq!(seen.len(), options.len());
            assert!(seen.windows(2).all(|pair| pair[0] != pair[1]));
        }
        let number_rows: Vec<usize> = original
            .iter()
            .enumerate()
            .filter(|(_, item)| item.kind == "number")
            .map(|(i, _)| i)
            .collect();
        for index in number_rows {
            assert_eq!(form[index].value, original[index].value);
            assert_eq!(
                cycle_select_field(&mut form, index, "peaks", &worksheet),
                None
            );
        }
    }

    #[test]
    fn y_column_options_exclude_x_and_text_columns_and_cycle_keeps_pair_distinct() {
        let snapshot = demo_snapshot();
        let worksheet = &snapshot.worksheet;
        let options = numeric_column_options(worksheet);
        assert_eq!(options.len(), 6);
        assert!(options.contains(&"X · s".to_string()));
        assert!(options.contains(&"Weight".to_string()));
        assert!(options.iter().all(|option| !option.contains("Notes")));

        let y_options = y_column_options(worksheet, "X · s");
        assert_eq!(y_options.len(), 5);
        assert!(
            y_options
                .iter()
                .all(|option| split_column_option(option).0 != "X")
        );
        assert!(
            y_column_options(worksheet, "Signal · a.u.")
                .iter()
                .all(|option| !option.starts_with("Signal"))
        );

        let mut form = snapshot.analysis.form.clone();
        let x_index = form
            .iter()
            .position(|item| item.label == "X column")
            .unwrap();
        let y_index = form
            .iter()
            .position(|item| item.label == "Y column")
            .unwrap();
        assert_eq!(form[x_index].value, "X · s");
        assert_eq!(form[y_index].value, "Signal · a.u.");

        let next_x = cycle_select_field(&mut form, x_index, "peaks", worksheet).unwrap();
        assert_eq!(next_x, "Signal · a.u.");
        assert_eq!(form[x_index].value, "Signal · a.u.");
        assert_ne!(
            split_column_option(&form[y_index].value).0,
            split_column_option(&form[x_index].value).0
        );
        assert_eq!(form[y_index].value, "X · s");

        let next_y = cycle_select_field(&mut form, y_index, "peaks", worksheet).unwrap();
        assert_eq!(next_y, "Reference · a.u.");
    }

    #[test]
    fn column_option_labels_trim_units_and_parse_roundtrip() {
        assert_eq!(unit_suffix(" a.u. "), Some("a.u."));
        assert_eq!(unit_suffix(""), None);
        assert_eq!(unit_suffix("   "), None);
        assert_eq!(column_option_label(" Signal ", " a.u. "), "Signal · a.u.");
        assert_eq!(column_option_label("Weight", ""), "Weight");
        assert_eq!(
            split_column_option(" Signal · a.u. "),
            ("Signal", Some("a.u."))
        );
        assert_eq!(split_column_option("X · "), ("X", None));
        assert_eq!(split_column_option("X"), ("X", None));
        let label = column_option_label("Residual", "mV");
        assert_eq!(split_column_option(&label), ("Residual", Some("mV")));
    }

    #[test]
    fn sheet_options_format_and_parse_book_sheet_pairs() {
        let targets = vec![
            ("Book1".to_string(), "Sheet1".to_string()),
            ("Book2".to_string(), "Data".to_string()),
        ];
        let labels = sheet_option_labels(&targets);
        assert_eq!(labels, vec!["Book1 / Sheet1", "Book2 / Data"]);
        assert_eq!(
            parse_sheet_option("Book1 / Sheet1"),
            Some(("Book1".to_string(), "Sheet1".to_string()))
        );
        assert_eq!(
            parse_sheet_option(" Book1/Sheet1 "),
            Some(("Book1".to_string(), "Sheet1".to_string()))
        );
        assert_eq!(parse_sheet_option("Book1"), None);
        assert_eq!(parse_sheet_option(" / "), None);
        assert_eq!(parse_sheet_option("/Sheet1"), None);
    }

    #[test]
    fn toggles_map_to_stable_parameter_names() {
        let snapshot = demo_snapshot();
        let keys: Vec<String> = snapshot
            .analysis
            .toggles
            .iter()
            .map(|toggle| toggle_parameter_key(&toggle.label))
            .collect();
        assert_eq!(keys, vec!["subtract_baseline", "negative", "refine"]);
        let mut unique = keys.clone();
        unique.sort();
        unique.dedup();
        assert_eq!(unique.len(), keys.len());
        assert_eq!(
            toggle_parameter_key("  Use robust weights "),
            "use_robust_weights"
        );
    }

    #[test]
    fn results_table_index_column_detection_trims_headers() {
        assert!(table_is_indexed(&["#".to_string()]));
        assert!(table_is_indexed(&[" # ".to_string(), "x".to_string()]));
        assert!(!table_is_indexed(&["n".to_string()]));
        assert!(!table_is_indexed(&[]));
        assert!(table_is_indexed(&demo_snapshot().analysis.results.columns));
    }

    #[test]
    fn leak_icon_and_label_fallbacks_are_deterministic() {
        assert_eq!(leak_icon("sigma"), "sigma");
        assert_eq!(leak_icon("chart-spline"), "chart-spline");
        assert_eq!(leak_icon("database"), "database");
        assert_eq!(leak_icon("not-embedded"), "activity");
        assert_eq!(leak_label("Subtract baseline"), "Subtract baseline");
        assert_eq!(leak_label("Detect negative peaks"), "Detect negative peaks");
        assert_eq!(leak_label("Refine peak centres"), "Refine peak centres");
        assert_eq!(leak_label("Something new"), "Toggle");
    }

    #[test]
    fn demo_analysis_results_are_internally_consistent() {
        let results = demo_snapshot().analysis.results;
        assert!(!results.metrics.is_empty());
        assert!(!results.rows.is_empty());
        assert!(results.selected_row < results.rows.len());
        assert!(results.rows.iter().all(|row| !row.values.is_empty()));
        assert!(table_is_indexed(&results.columns));
        assert!(!results.preview_curve.is_empty());
        assert!(!results.preview_fit.is_empty());
        assert!(results.preview_y_max > results.preview_y_min);
    }
}
