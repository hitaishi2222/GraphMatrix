//! Analysis workspace: tool browser, schema-driven form, results and curve
//! preview.

use gpui::prelude::*;
use gpui::{
    AnyElement, Div, Entity, FontWeight, InteractiveElement, IntoElement, ParentElement, Styled,
    canvas, div, rgb,
};
use gm_ui::px;

use gm_bridge::{Analysis, Metric, ToolGroup};
use gm_ui::{
    ActionDispatch, BadgeTone, FONT_MONO, FONT_SANS, TextInputState, Theme, badge, click_action,
    icon, micro_small, one_line, select_box, toggle_row,
};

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
    for ToolGroup { label, tools } in &analysis.groups {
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
        .w(px(228.0))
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
                .child(one_line("Analysis tools", 12.5, 600.0, th.text_primary()))
                .child(div().flex_1())
                .child(badge(
                    analysis.tool_count.to_string(),
                    BadgeTone::Neutral,
                    th,
                    20.0,
                )),
        )
        .child(div().flex_1().overflow_hidden().child(list))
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

fn setup_panel(
    analysis: &Analysis,
    th: Theme,
    dispatch: &ActionDispatch,
    focused_param: Option<usize>,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    let tool = &analysis.selected_tool;
    let mut body = div().flex().flex_col();
    for (idx, item) in analysis.form.iter().enumerate() {
        if item.kind == "section" {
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
        let control = if item.kind == "number" {
            number_field(&item.value, &item.unit, th, focused_param == Some(idx), input_state)
        } else if item.kind == "fixed" {
            gm_ui::input_box(item.value.clone(), th, false, false)
        } else {
            select_box(item.value.clone(), th)
        };
        let clickable = item.kind != "fixed";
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
        .w(px(308.0))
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
                .flex_1()
                .px(px(14.0))
                .pt(px(10.0))
                .pb(px(8.0))
                .overflow_hidden()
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
        .border_color(if focused { th.accent() } else { th.border_subtle() })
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
        .child(one_line(unit.to_string(), 9.5, 400.0, th.text_tertiary()))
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

fn results_panel(analysis: &Analysis, th: Theme, dispatch: &ActionDispatch) -> Div {
    let res = &analysis.results;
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
    let indexed = res
        .columns
        .first()
        .map(|c| c.trim() == "#")
        .unwrap_or(false);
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
        .child(setup_panel(analysis, th, dispatch, focused_param, input_state))
        .child(results_panel(analysis, th, dispatch));

    div()
        .size_full()
        .flex()
        .flex_col()
        .bg(th.bg_base())
        .child(header)
        .child(body)
}
