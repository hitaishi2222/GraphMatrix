//! Figure and Worksheet workspaces plus the figure/column inspectors.

use gm_ui::ActionDispatch;
use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, Div, FontWeight, Hsla, IntoElement, MouseButton, ParentElement, SharedString,
    Stateful, Styled, div, relative, rgb,
};
use gpui_component::scroll::ScrollableElement;
use std::rc::Rc;

use gm_bridge::{Figure, Plot};
use gm_figure::{FigureLayout, FigureRenderOptions, render_paper};
use gm_ui::{
    BadgeTone, ButtonKind, FONT_MONO, FONT_SANS, Theme, badge, button, icon, kbd, one_line,
    section_header, segmented, select_box, toggle,
};

use crate::chrome::{on, on_ui, on_ui_at};
use crate::{Act, ColorTarget, EditTarget, GraphMatrixApp};

fn boxed_input(app: &GraphMatrixApp, text: String, th: Theme, focused: bool, mono: bool) -> Div {
    gm_ui::input_box_with_state(
        text,
        th,
        focused,
        mono,
        if focused { Some(&app.text_input) } else { None },
    )
}

fn parse_hex(value: &str, fallback: u32) -> u32 {
    u32::from_str_radix(value.trim_start_matches('#'), 16).unwrap_or(fallback)
}

fn marker_icon(symbol: &str, color: gpui::Rgba, bg: gpui::Rgba) -> AnyElement {
    match gm_figure::marker_shape(symbol) {
        Some(shape) => gpui::canvas(
            |_bounds, _window, _cx| (),
            move |bounds, _state, window, _cx| {
                gm_figure::paint_marker_in_bounds(bounds, shape, color, bg, 1.4, window);
            },
        )
        .w(px(14.0))
        .h(px(14.0))
        .flex_none()
        .into_any_element(),
        None => div().w(px(14.0)).h(px(2.0)).bg(color).into_any_element(),
    }
}

pub(crate) fn calibration_figure(base: &Figure) -> Figure {
    let mut fig = base.clone();
    fig.id = "graph-2".into();
    fig.name = "Calibration curve".into();
    fig.title = "Calibration curve".into();
    fig.subtitle = "Peak height, FWHM and area · 48 points per series".into();
    fig.x_label = "Concentration (a.u.)".into();
    fig.y_label = "Response".into();
    fig.x_range = [0.0, 10.0];
    fig.y_range = [0.0, 6.0];
    fig.reflines.clear();
    fig.hover.active = false;
    fig.annotation.text = "Linear region".into();
    fig.annotation.x = 6.4;
    fig.annotation.y = 4.9;
    fig.annotation.leader = true;
    fig.annotation.leader_x = 4.4;
    fig.annotation.leader_y = 4.4;
    fig.annotation.bold = true;
    fig.annotation.color = "18222F".into();

    let make =
        |color: &str, symbol: &str, style: &str, f: &dyn Fn(f64) -> f64, legend: &str| Plot {
            name: legend.to_string(),
            style: style.to_string(),
            style_kind: if symbol.is_empty() {
                "line"
            } else {
                "line+symbol"
            }
            .into(),
            legend: legend.to_string(),
            color: color.to_string(),
            symbol: symbol.to_string(),
            points: (0..48)
                .map(|i| {
                    let x = i as f64 * 10.0 / 47.0;
                    [x, f(x)]
                })
                .collect(),
            line_width: 2.0,
            symbol_size: 7.0,
            line_style: "solid".into(),
            hidden: false,
            fill: false,
            panel: 0,
            ..Plot::default()
        };
    fig.plots = vec![
        make(
            "0C8C93",
            "circle",
            "Line + symbols · 48 pts",
            &|x| 1.1 + 0.45 * x + 0.05 * (1.3 * x).sin(),
            "Height",
        ),
        make(
            "D8524F",
            "square",
            "Line + symbols · 48 pts",
            &|x| 0.6 + 0.27 * x + 0.04 * (1.9 * x).cos(),
            "FWHM",
        ),
        make(
            "6B5BE0",
            "triangle",
            "Line + symbols · 48 pts",
            &|x| 1.5 + 0.38 * x + 0.07 * (0.9 * x).sin(),
            "Area",
        ),
    ];
    fig.legend = fig
        .plots
        .iter()
        .map(|p| gm_bridge::LegendEntry {
            name: p.legend.clone(),
            color: p.color.clone(),
            symbol: true,
        })
        .collect();
    fig
}

fn toggle_btn(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: impl Into<SharedString>,
    label: &'static str,
    on_state: bool,
    th: Theme,
    act: Act,
) -> Stateful<Div> {
    div()
        .id(id.into())
        .flex()
        .flex_row()
        .items_center()
        .gap(px(6.0))
        .h(px(16.0))
        .cursor_pointer()
        .on_click(on(cx, act))
        .child(toggle(on_state, th))
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(10.5))
                .line_height(px(13.0))
                .text_color(th.text_secondary())
                .child(label),
        )
}

fn field_row(label: &'static str, control: impl IntoElement, th: Theme) -> Div {
    div()
        .min_h(px(28.0))
        .w_full()
        .flex()
        .flex_row()
        .items_center()
        .child(
            div()
                .w(px(74.0))
                .flex_none()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .line_height(px(13.0))
                .text_color(th.text_secondary())
                .child(label),
        )
        .child(div().flex_1().min_w(px(0.0)).child(control))
}

#[allow(clippy::too_many_arguments)]
fn editable_fig_field(
    label: &'static str,
    id: &'static str,
    action: &'static str,
    target: &EditTarget,
    value: String,
    app: &GraphMatrixApp,
    th: Theme,
    cx: &mut gpui::Context<GraphMatrixApp>,
) -> Div {
    let focused = editing(app, target);
    let text = edit_value(app, target, value);
    field_row(
        label,
        div()
            .id(SharedString::from(id.to_string()))
            .cursor_pointer()
            .on_click(on_ui(cx, action))
            .child(boxed_input(app, text, th, focused, true)),
        th,
    )
}

#[allow(clippy::too_many_arguments)]
fn editable_range_row(
    label: &'static str,
    cx: &mut gpui::Context<GraphMatrixApp>,
    app: &GraphMatrixApp,
    left_target: &EditTarget,
    right_target: &EditTarget,
    a: String,
    b: String,
    th: Theme,
) -> Div {
    let left_action = match left_target {
        EditTarget::FigureXMin => "fig.field:x_min",
        EditTarget::FigureYMin => "fig.field:y_min",
        _ => "fig.field:x_min",
    };
    let right_action = match right_target {
        EditTarget::FigureXMax => "fig.field:x_max",
        EditTarget::FigureYMax => "fig.field:y_max",
        _ => "fig.field:x_max",
    };
    let a_val = edit_value(app, left_target, a);
    let b_val = edit_value(app, right_target, b);
    div()
        .h(px(28.0))
        .w_full()
        .flex()
        .flex_row()
        .items_center()
        .child(
            div()
                .w(px(74.0))
                .flex_none()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .line_height(px(13.0))
                .text_color(th.text_secondary())
                .child(label),
        )
        .child(
            div()
                .flex_1()
                .flex()
                .flex_row()
                .child(
                    div()
                        .id(SharedString::from(format!("{label}-min")))
                        .w(px(100.0))
                        .cursor_pointer()
                        .on_click(on_ui(cx, left_action))
                        .child(boxed_input(app, a_val, th, editing(app, left_target), true)),
                )
                .child(
                    div()
                        .id(SharedString::from(format!("{label}-max")))
                        .w(px(100.0))
                        .cursor_pointer()
                        .on_click(on_ui(cx, right_action))
                        .child(boxed_input(
                            app,
                            b_val,
                            th,
                            editing(app, right_target),
                            true,
                        )),
                ),
        )
}

fn date_range_row(
    label: &'static str,
    cx: &mut gpui::Context<GraphMatrixApp>,
    app: &GraphMatrixApp,
    a: String,
    b: String,
    th: Theme,
) -> Div {
    div()
        .h(px(28.0))
        .w_full()
        .flex()
        .flex_row()
        .items_center()
        .child(
            div()
                .w(px(74.0))
                .flex_none()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .line_height(px(13.0))
                .text_color(th.text_secondary())
                .child(label),
        )
        .child(
            div()
                .flex_1()
                .flex()
                .flex_row()
                .child(
                    div()
                        .id(SharedString::from(format!("{label}-date-min")))
                        .w(px(100.0))
                        .cursor_pointer()
                        .on_click(on_ui(cx, "fig.date_range_edit"))
                        .child(boxed_input(app, a, th, false, true)),
                )
                .child(
                    div()
                        .id(SharedString::from(format!("{label}-date-max")))
                        .w(px(100.0))
                        .cursor_pointer()
                        .on_click(on_ui(cx, "fig.date_range_edit"))
                        .child(boxed_input(app, b, th, false, true)),
                ),
        )
}

fn inspector_section_fields() -> Div {
    div().flex().flex_col().gap(px(5.0)).pt(px(7.0)).pb(px(6.0))
}

fn edit_value(app: &GraphMatrixApp, target: &EditTarget, fallback: String) -> String {
    if let Some(edit) = app.editing.as_ref()
        && &edit.target == target
    {
        return edit.text.clone();
    }
    fallback
}

fn editing(app: &GraphMatrixApp, target: &EditTarget) -> bool {
    app.editing
        .as_ref()
        .map(|e| &e.target == target)
        .unwrap_or(false)
}

fn fmt_num(v: f64) -> String {
    if !v.is_finite() {
        return "—".into();
    }
    if (v - v.round()).abs() < 1e-9 {
        return format!("{}", v.round() as i64);
    }
    let abs = v.abs();
    if !(1e-3..1000.0).contains(&abs) {
        return format!("{v:.4e}");
    }
    let text = format!("{v:.4}");
    text.trim_end_matches('0').trim_end_matches('.').to_string()
}

impl GraphMatrixApp {
    pub(crate) fn render_figure_workspace(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
        let canvas_th = self.canvas_theme();
        if self.figures.is_empty() {
            return div()
                .flex_1()
                .min_w(px(0.0))
                .h_full()
                .bg(th.bg_workspace())
                .flex()
                .items_center()
                .justify_center()
                .child(
                    div()
                        .w(px(420.0))
                        .rounded(px(12.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_panel())
                        .px(px(22.0))
                        .py(px(22.0))
                        .flex()
                        .flex_col()
                        .items_center()
                        .gap(px(10.0))
                        .child(
                            div()
                                .size(px(42.0))
                                .rounded(px(10.0))
                                .bg(th.accent_soft())
                                .border_1()
                                .border_color(th.accent_border())
                                .flex()
                                .items_center()
                                .justify_center()
                                .child(icon("chart-spline", 20.0, th.accent_text())),
                        )
                        .child(one_line("No graph yet", 15.0, 600.0, th.text_primary()))
                        .child(
                            div()
                                .font_family(FONT_SANS)
                                .text_size(px(11.5))
                                .line_height(px(17.0))
                                .text_color(th.text_secondary())
                                .child(
                                    "Add a graph from your worksheet data, import a data file, or open an existing project.",
                                ),
                        )
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .items_center()
                                .gap(px(8.0))
                                .pt(px(4.0))
                                .child(
                                    button("empty-add-graph", "Add Graph", Some("plus"), ButtonKind::Filled, th)
                                        .on_click(on(cx, Act::NewGraph)),
                                )
                                .child(
                                    button("empty-import", "Import Data", Some("upload"), ButtonKind::Outline, th)
                                        .on_click(on(cx, Act::ImportData)),
                                )
                                .child(
                                    button("empty-open", "Open Project", Some("folder-open"), ButtonKind::Outline, th)
                                        .on_click(on(cx, Act::OpenProject)),
                                ),
                        ),
                )
                .into_any_element();
        }
        let fig = self.display_figure();
        let zen = self.zen_mode;
        let page_z = self.page_scale();
        let opts = FigureRenderOptions {
            selected: self.selected_annotation && !zen,
            show_readout: self.show_readout,
            editing: self.annotation_editing.is_some(),
            edit_text: self.annotation_editing.clone(),
            handle_labels: false,
            page_scale: page_z,
            transparent: false,
        };
        let (page_w, page_h, page_left, page_top) = self.page_frame();

        // Graph tabs.
        let mut tabs = div()
            .h(px(36.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(2.0))
            .pl(px(10.0))
            .bg(th.bg_chrome())
            .border_b_1()
            .border_color(th.border_subtle());
        let total_figs = self.figures.len();
        let tab_width_budget = (self.canvas_width - 220.0).max(110.0);
        let max_visible_tabs = ((tab_width_budget / 112.0).floor() as usize).clamp(1, 8);
        let (tab_start, tab_end) = if total_figs <= max_visible_tabs {
            (0, total_figs)
        } else {
            let mut start = self.active_tab.min(total_figs - 1);
            if start + max_visible_tabs > total_figs {
                start = total_figs - max_visible_tabs;
            }
            (start, start + max_visible_tabs)
        };
        if tab_start > 0 {
            tabs = tabs.child(
                div()
                    .id("graph-tab-scroll-left")
                    .size(px(24.0))
                    .rounded(px(5.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .on_click(on(cx, Act::SelectTab(tab_start - 1)))
                    .child(icon("chevron-left", 13.0, th.text_secondary())),
            );
        }
        for (i, fig_item) in self
            .figures
            .iter()
            .enumerate()
            .skip(tab_start)
            .take(tab_end - tab_start)
        {
            let active = i == self.active_tab;
            let mut tab = div()
                .id(SharedString::from(format!("graph-tab-{}", i)))
                .h(px(36.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(7.0))
                .cursor_pointer()
                .when(active, |el| el.bg(th.bg_workspace()))
                .on_click(on(cx, Act::SelectTab(i)))
                .child(icon(
                    "chart-spline",
                    14.0,
                    if active {
                        th.accent_text()
                    } else {
                        th.text_secondary()
                    },
                ))
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(11.5))
                        .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
                        .text_color(if active {
                            th.text_primary()
                        } else {
                            th.text_secondary()
                        })
                        .child(fig_item.name.clone()),
                );
            if active {
                tab = tab
                    .child(div().size(px(5.0)).rounded_full().bg(th.amber()))
                    .child(
                        div()
                            .id(SharedString::from(format!("graph-tab-close-{i}")))
                            .cursor_pointer()
                            .on_click(on(cx, Act::CloseTab(i)))
                            .child(icon("x", 10.0, th.text_tertiary())),
                    );
            } else {
                tab = tab.child(
                    div()
                        .id(SharedString::from(format!("graph-tab-x-{i}")))
                        .cursor_pointer()
                        .on_click(on(cx, Act::CloseTab(i)))
                        .child(icon("x", 10.0, th.text_tertiary())),
                );
            }
            tabs = tabs.child(tab);
        }
        if tab_end < total_figs {
            tabs = tabs.child(
                div()
                    .id("graph-tab-scroll-right")
                    .size(px(24.0))
                    .rounded(px(5.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .on_click(on(cx, Act::SelectTab(tab_end)))
                    .child(icon("chevron-right", 13.0, th.text_secondary())),
            );
        }
        tabs = tabs
            .child(
                div()
                    .id("graph-tab-add")
                    .size(px(26.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .on_click(on(cx, Act::NewGraph))
                    .child(icon("plus", 13.0, th.text_tertiary())),
            )
            .child(div().flex_1())
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .pr(px(10.0))
                    .child(
                        div()
                            .id("fig-type-chip")
                            .cursor_pointer()
                            .on_click(on(cx, Act::OpenGraphTypePicker))
                            .child(
                                div()
                                    .h(px(22.0))
                                    .px(px(8.0))
                                    .rounded(px(5.0))
                                    .border_1()
                                    .border_color(th.border_subtle())
                                    .bg(th.bg_input())
                                    .flex()
                                    .items_center()
                                    .font_family(FONT_MONO)
                                    .text_size(px(9.5))
                                    .text_color(th.text_tertiary())
                                    .child(
                                        crate::actions::graph_type_label(&fig.graph_type)
                                            .to_lowercase(),
                                    ),
                            ),
                    )
                    .child(
                        div()
                            .id("fig-paper-chip")
                            .cursor_pointer()
                            .on_click(on(cx, Act::OpenPaperPicker))
                            .child(
                                div()
                                    .h(px(22.0))
                                    .px(px(8.0))
                                    .rounded(px(5.0))
                                    .border_1()
                                    .border_color(th.border_subtle())
                                    .bg(th.bg_input())
                                    .flex()
                                    .items_center()
                                    .font_family(FONT_MONO)
                                    .text_size(px(9.5))
                                    .text_color(th.text_tertiary())
                                    .child(format!(
                                        "{} × {} mm",
                                        fig.width_mm as i32, fig.height_mm as i32
                                    )),
                            ),
                    )
                    .child(
                        div()
                            .h(px(22.0))
                            .px(px(8.0))
                            .rounded(px(5.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .bg(th.bg_input())
                            .flex()
                            .items_center()
                            .font_family(FONT_MONO)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child(format!("{} DPI", fig.dpi)),
                    ),
            );

        // Canvas.
        let mut canvas_area = div()
            .id("figure-canvas")
            .flex_1()
            .min_h(px(0.0))
            .w_full()
            .relative()
            .overflow_hidden()
            .bg(canvas_th.canvas_bg())
            .on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, event, window, cx| {
                    this.paper_mouse_down(event, window, cx);
                }),
            )
            .on_mouse_down(
                MouseButton::Right,
                cx.listener(|this, event, _window, cx| {
                    this.paper_right_click(event, cx);
                }),
            )
            .on_mouse_down(
                MouseButton::Middle,
                cx.listener(|this, event, window, cx| {
                    this.paper_mouse_down(event, window, cx);
                }),
            )
            .on_mouse_move(cx.listener(|this, event, _window, cx| {
                this.paper_mouse_move(event, cx);
            }))
            .on_mouse_up(
                MouseButton::Left,
                cx.listener(|this, event, _window, cx| {
                    this.paper_mouse_up(event, cx);
                }),
            )
            .on_mouse_up(
                MouseButton::Right,
                cx.listener(|this, event, _window, cx| {
                    this.paper_mouse_up(event, cx);
                }),
            )
            .on_mouse_up(
                MouseButton::Middle,
                cx.listener(|this, event, _window, cx| {
                    this.paper_mouse_up(event, cx);
                }),
            )
            .on_scroll_wheel(cx.listener(|this, event, window, cx| {
                this.handle_scroll(event, window, cx);
            }));

        if self.show_bg_grid && !zen {
            canvas_area = canvas_area.child(
                div()
                    .absolute()
                    .left(px(0.0))
                    .top(px(0.0))
                    .size_full()
                    .child(gm_figure::view::workspace_grid_canvas(canvas_th)),
            );
        }

        let paper = div()
            .absolute()
            .left(px(page_left))
            .top(px(page_top))
            .w(px(page_w))
            .h(px(page_h))
            .overflow_hidden()
            .child(render_paper(&fig, th, &opts));

        if !zen {
            canvas_area = canvas_area.child(
                div()
                    .absolute()
                    .left(px(page_left))
                    .top(px(page_top - 26.0 * page_z))
                    .w(px(page_w))
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_between()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5 * page_z))
                    .line_height(px(12.0 * page_z))
                    .text_color(th.text_tertiary())
                    .whitespace_nowrap()
                    .child(format!("FIGURE {} · PAPER", self.active_tab + 1))
                    .child(format!(
                        "{} × {} mm · {} DPI",
                        fig.width_mm as i32, fig.height_mm as i32, fig.dpi
                    )),
            );
        }
        canvas_area = canvas_area.child(paper);
        if let Some(selection_bar) = self.render_selection_bar(cx, th) {
            canvas_area = canvas_area.child(selection_bar);
        }

        let hints = div()
            .absolute()
            .left(px(0.0))
            .right(px(0.0))
            .bottom(px(18.0))
            .flex()
            .justify_center()
            .child(
                div()
                    .h(px(28.0))
                    .px(px(10.0))
                    .rounded(px(7.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_chrome())
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(7.0))
                    .child(kbd("Space", th))
                    .child(one_line("drag to pan", 9.5, 400.0, th.text_tertiary()))
                    .child(div().w(px(3.0)))
                    .child(kbd("Scroll", th))
                    .child(one_line("zoom", 9.5, 400.0, th.text_tertiary()))
                    .child(div().w(px(3.0)))
                    .child(kbd("F2", th))
                    .child(one_line("edit label", 9.5, 400.0, th.text_tertiary())),
            );
        if !zen {
            canvas_area = canvas_area.child(hints);
        } else {
            canvas_area = canvas_area.child(
                div()
                    .id("zen-exit")
                    .absolute()
                    .top(px(8.0))
                    .right(px(12.0))
                    .h(px(28.0))
                    .px(px(9.0))
                    .rounded(px(7.0))
                    .border_1()
                    .border_color(th.border_strong())
                    .bg(th.bg_popover())
                    .shadow_lg()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .cursor_pointer()
                    .on_click(on(cx, Act::ToggleZen))
                    .child(icon("maximize", 13.0, th.text_secondary()))
                    .child(one_line("Exit Zen", 11.0, 600.0, th.text_primary()))
                    .child(kbd("Esc", th)),
            );
        }

        let mut main = div()
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .flex()
            .flex_col()
            .bg(th.bg_workspace());
        if !zen {
            main = main.child(tabs);
        }
        let main = main.child(canvas_area);

        if zen {
            return main.into_any_element();
        }

        let inspector = if self.inspector_open {
            self.render_figure_inspector(cx)
        } else {
            self.render_inspector_rail(cx)
        };

        div()
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .flex()
            .flex_row()
            .overflow_hidden()
            .child(main)
            .child(inspector)
            .into_any_element()
    }

    fn render_inspector_rail(&self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let mut letters = div().flex().flex_col().items_center().mt(px(8.0));
        for ch in "PROPERTIES".chars() {
            letters = letters.child(
                div()
                    .h(px(10.5))
                    .font_family(FONT_SANS)
                    .text_size(px(8.5))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child(ch.to_string()),
            );
        }
        div()
            .w(px(42.0))
            .flex_none()
            .h_full()
            .bg(th.bg_panel())
            .border_l_1()
            .border_color(th.border_subtle())
            .flex()
            .flex_col()
            .items_center()
            .pt(px(7.0))
            .child(
                div()
                    .id("inspector-expand")
                    .size(px(26.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .on_click(on(cx, Act::ToggleInspector))
                    .child(icon("panel-right-open", 15.0, th.accent_text())),
            )
            .child(letters)
    }

    fn render_figure_inspector(&mut self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let fig = self.active_figure().clone();

        let header = div()
            .h(px(42.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .px(px(14.0))
            .gap(px(8.0))
            .child(icon("sliders-horizontal", 15.0, th.text_secondary()))
            .child(one_line("Properties", 12.5, 600.0, th.text_primary()))
            .child(one_line(
                self.active_figure().name.clone(),
                10.5,
                400.0,
                th.text_tertiary(),
            ))
            .child(div().flex_1())
            .child(
                div()
                    .id("inspector-collapse")
                    .size(px(26.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .on_click(on(cx, Act::ToggleInspector))
                    .child(icon("panel-right-close", 15.0, th.text_tertiary())),
            );

        // FIGURE section.
        let plot_index = self
            .selected_plot
            .filter(|i| *i < fig.plots.len())
            .unwrap_or(0);
        let plot_style_text = if fig.plots.is_empty() {
            "No plot".to_string()
        } else {
            fig.plots
                .get(plot_index)
                .map(|p| {
                    crate::actions::plot_style_label(crate::actions::plot_kind_for_plot(p))
                        .to_string()
                })
                .unwrap_or_else(|| "No plot".to_string())
        };
        let title_focus = editing(self, &EditTarget::FigureTitle);
        let subtitle_focus = editing(self, &EditTarget::FigureSubtitle);
        let mut figure_fields = inspector_section_fields()
            .child(field_row(
                "Title",
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .child(
                        div()
                            .id("fig-title")
                            .cursor_pointer()
                            .flex_1()
                            .min_w(px(0.0))
                            .on_click(on_ui(cx, "fig.field:title"))
                            .child(boxed_input(
                                self,
                                edit_value(self, &EditTarget::FigureTitle, fig.title.clone()),
                                th,
                                title_focus,
                                false,
                            )),
                    )
                    .child(
                        div()
                            .id("fig-title-delete")
                            .size(px(24.0))
                            .rounded(px(5.0))
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .hover(move |s| s.bg(th.danger_soft()))
                            .on_click(on_ui(cx, "fig.title_delete"))
                            .child(icon("trash-2", 13.0, th.danger())),
                    ),
                th,
            ))
            .child(field_row(
                "Subtitle",
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .child(
                        div()
                            .id("fig-subtitle")
                            .cursor_pointer()
                            .flex_1()
                            .min_w(px(0.0))
                            .on_click(on_ui(cx, "fig.field:subtitle"))
                            .child(boxed_input(
                                self,
                                edit_value(self, &EditTarget::FigureSubtitle, fig.subtitle.clone()),
                                th,
                                subtitle_focus,
                                false,
                            )),
                    )
                    .child(
                        div()
                            .id("fig-subtitle-delete")
                            .size(px(24.0))
                            .rounded(px(5.0))
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .hover(move |s| s.bg(th.danger_soft()))
                            .on_click(on_ui(cx, "fig.subtitle_delete"))
                            .child(icon("trash-2", 13.0, th.danger())),
                    ),
                th,
            ))
            .child(field_row(
                "Type",
                div()
                    .id("fig-type")
                    .cursor_pointer()
                    .on_click(on(cx, Act::OpenPlotStylePicker))
                    .child(select_box(plot_style_text, th)),
                th,
            ))
            .child(field_row(
                "Layout",
                div()
                    .id("fig-layout")
                    .cursor_pointer()
                    .on_click(on(cx, Act::OpenGraphTypePicker))
                    .child(select_box(
                        crate::actions::graph_type_label(&fig.graph_type).to_string(),
                        th,
                    )),
                th,
            ))
            .child(field_row(
                "Journal",
                div()
                    .id("fig-journal")
                    .cursor_pointer()
                    .on_click(on(cx, Act::OpenJournalPicker))
                    .child(select_box(
                        crate::actions::journal_display_label(&fig.journal),
                        th,
                    )),
                th,
            ))
            .child(field_row(
                "Paper",
                div()
                    .id("fig-paper")
                    .cursor_pointer()
                    .on_click(on(cx, Act::OpenPaperPicker))
                    .child(select_box(fig.paper_label.clone(), th)),
                th,
            ));
        let layout_kind = fig.graph_type.trim().to_ascii_lowercase();
        let layout_panel_count = fig.panels.len().max(fig.layer_count as usize).max(1);
        let layout_active_panel = self.active_panel.min(layout_panel_count - 1);
        if layout_kind == "grid" {
            figure_fields = figure_fields
                .child(editable_fig_field(
                    "Grid rows",
                    "fig-layout-rows",
                    "fig.field:layout_rows",
                    &EditTarget::FigureLayoutRows,
                    fig.layout_rows.max(1).to_string(),
                    self,
                    th,
                    cx,
                ))
                .child(editable_fig_field(
                    "Grid cols",
                    "fig-layout-cols",
                    "fig.field:layout_cols",
                    &EditTarget::FigureLayoutCols,
                    fig.layout_cols.max(1).to_string(),
                    self,
                    th,
                    cx,
                ));
            // Span-grid spot selector: click a start spot then an end spot to
            // allot a filled rectangle to the active panel.
            let grid_rows = fig.layout_rows.max(1) as usize;
            let grid_cols = fig.layout_cols.max(1) as usize;
            let explicit_grid = fig
                .panels
                .iter()
                .any(|p| p.grid_row != 0 || p.grid_col != 0 || p.row_span > 1 || p.col_span > 1);
            let placement_for = |idx: usize, panel: &gm_bridge::FigurePanel| {
                if explicit_grid {
                    (
                        panel.grid_row as usize,
                        panel.grid_col as usize,
                        panel.row_span.max(1) as usize,
                        panel.col_span.max(1) as usize,
                    )
                } else {
                    (
                        (idx / grid_cols.max(1)).min(grid_rows.saturating_sub(1)),
                        idx % grid_cols.max(1),
                        1usize,
                        1usize,
                    )
                }
            };
            let panel_total = fig.panels.len().max(fig.layer_count as usize).max(1);
            let active_idx = self.active_panel.min(panel_total - 1);
            let active_placement = fig
                .panels
                .get(active_idx)
                .map(|p| placement_for(active_idx, p))
                .unwrap_or((0, 0, 1, 1));
            let cell_px = (132.0 / grid_cols.max(1) as f32).clamp(10.0, 24.0);
            let gap_px = 3.0_f32;
            let mut grid_map = div().flex().flex_col().gap(px(gap_px)).flex_none();
            for r in 0..grid_rows {
                let mut row_el = div().flex().flex_row().gap(px(gap_px));
                for c in 0..grid_cols {
                    let spot = r * grid_cols + c + 1;
                    let (ar, ac, ars, acs) = active_placement;
                    let in_active = r >= ar && r < ar + ars && c >= ac && c < ac + acs;
                    let pending = self.grid_anchor == Some((r, c));
                    // Only the selected plot's occupied rectangle is highlighted;
                    // other cells stay neutral so the selection rectangle is clear.
                    let bg = if in_active {
                        th.accent_soft()
                    } else {
                        th.bg_input()
                    };
                    let border = if pending {
                        th.accent()
                    } else if in_active {
                        th.accent_border()
                    } else {
                        th.border_subtle()
                    };
                    let text_color = if in_active {
                        th.accent_text()
                    } else {
                        th.text_tertiary()
                    };
                    let cell = div()
                        .id(SharedString::from(format!("grid-spot-{}", spot)))
                        .size(px(cell_px))
                        .rounded(px(4.0))
                        .border_1()
                        .border_color(border)
                        .bg(bg)
                        .flex()
                        .items_center()
                        .justify_center()
                        .cursor_pointer()
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(text_color)
                        .on_click(on_ui(cx, format!("fig.gridspot:{}", spot)))
                        .child(format!("{spot}"));
                    row_el = row_el.child(cell);
                }
                grid_map = grid_map.child(row_el);
            }
            // Plot selection to the right of the grid, using the same P-chip
            // design as the panel selector but arranged as a grid.
            let mut plot_list = div()
                .flex_1()
                .min_w(px(0.0))
                .grid()
                .grid_cols(3)
                .gap(px(4.0));
            let mut panel_plot_totals: std::collections::HashMap<usize, usize> =
                std::collections::HashMap::new();
            for plot in fig.plots.iter() {
                *panel_plot_totals.entry(plot.panel as usize).or_insert(0) += 1;
            }
            let mut seen_per_panel: std::collections::HashMap<usize, usize> =
                std::collections::HashMap::new();
            for (plot_idx, plot) in fig.plots.iter().enumerate() {
                let panel_idx = plot.panel as usize;
                let within = seen_per_panel.entry(panel_idx).or_insert(0);
                let suffix = if panel_plot_totals.get(&panel_idx).copied().unwrap_or(0) > 1 {
                    *within += 1;
                    format!(".{}", *within)
                } else {
                    String::new()
                };
                let selected = panel_idx == active_idx;
                let label = format!("P{}{}", panel_idx + 1, suffix);
                let chip = div()
                    .id(SharedString::from(format!("grid-plot-{}", plot_idx)))
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("fig.gridplot:{}", plot_idx)))
                    .child(
                        div()
                            .h(px(22.0))
                            .w_full()
                            .rounded(px(5.0))
                            .border_1()
                            .border_color(if selected {
                                th.accent_border()
                            } else {
                                th.border_subtle()
                            })
                            .bg(if selected {
                                th.accent_soft()
                            } else {
                                th.bg_input()
                            })
                            .flex()
                            .items_center()
                            .justify_center()
                            .font_family(FONT_MONO)
                            .text_size(px(9.5))
                            .text_color(if selected {
                                th.accent_text()
                            } else {
                                th.text_secondary()
                            })
                            .child(label),
                    );
                plot_list = plot_list.child(chip);
            }
            let grid_and_plots = div()
                .w_full()
                .flex()
                .flex_row()
                .items_start()
                .gap(px(8.0))
                .child(grid_map)
                .child(plot_list);
            let placement_text = format!(
                "Panel {} → r{} c{} ({}×{}){}",
                active_idx + 1,
                active_placement.0 + 1,
                active_placement.1 + 1,
                active_placement.2,
                active_placement.3,
                if self.grid_anchor.is_some() {
                    " · pick end spot"
                } else {
                    ""
                }
            );
            let grid_title = div()
                .h(px(20.0))
                .w_full()
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(10.5))
                        .font_weight(FontWeight(500.0))
                        .text_color(th.text_secondary())
                        .child("Grid placement"),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(9.0))
                        .text_color(th.text_tertiary())
                        .child(placement_text),
                );
            let grid_actions = div()
                .h(px(26.0))
                .w_full()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .child(
                    button(
                        "grid-add-row",
                        "+ Row",
                        Some("plus"),
                        ButtonKind::Outline,
                        th,
                    )
                    .flex_1()
                    .justify_center()
                    .on_click(on_ui(cx, "fig.grid_add_row")),
                )
                .child(
                    button(
                        "grid-add-col",
                        "+ Col",
                        Some("plus"),
                        ButtonKind::Outline,
                        th,
                    )
                    .flex_1()
                    .justify_center()
                    .on_click(on_ui(cx, "fig.grid_add_col")),
                )
                .child(
                    button("grid-trim", "Trim", Some("minus"), ButtonKind::Outline, th)
                        .flex_1()
                        .justify_center()
                        .on_click(on_ui(cx, "fig.grid_trim")),
                );
            let grid_hint = div()
                .font_family(FONT_SANS)
                .text_size(px(9.0))
                .text_color(th.text_tertiary())
                .child(if self.grid_anchor.is_some() {
                    "Click the opposite corner spot (same spot = 1×1) to allot the region."
                } else {
                    "Pick a plot on the right, then click a spot — only its rectangle stays highlighted."
                });
            figure_fields = figure_fields.child(
                div()
                    .w_full()
                    .flex()
                    .flex_col()
                    .gap(px(5.0))
                    .pt(px(2.0))
                    .child(grid_title)
                    .child(grid_and_plots)
                    .child(grid_actions)
                    .child(grid_hint),
            );
        }
        if matches!(layout_kind.as_str(), "stack" | "x-twin") {
            figure_fields = figure_fields.child(editable_fig_field(
                if layout_kind == "stack" {
                    "Stack y delta"
                } else {
                    "Panel y delta"
                },
                "fig-layout-y-delta",
                "fig.field:y_delta",
                &EditTarget::FigureYDelta,
                fmt_num(fig.y_delta),
                self,
                th,
                cx,
            ));
        }
        if layout_kind == "stack-line" {
            figure_fields = figure_fields.child(editable_fig_field(
                "Stack pitch",
                "fig-layout-stack-offset",
                "fig.field:stack_offset",
                &EditTarget::FigureStackOffset,
                fmt_num(fig.stack_offset),
                self,
                th,
                cx,
            ));
        }
        if matches!(layout_kind.as_str(), "grid" | "stack" | "x-twin") {
            figure_fields = figure_fields
                .child(editable_fig_field(
                    "Panel gap X",
                    "fig-layout-gap-x",
                    "fig.field:panel_gap_x",
                    &EditTarget::FigurePanelGapX,
                    fmt_num(fig.panel_gap_x),
                    self,
                    th,
                    cx,
                ))
                .child(editable_fig_field(
                    "Panel gap Y",
                    "fig-layout-gap-y",
                    "fig.field:panel_gap_y",
                    &EditTarget::FigurePanelGapY,
                    fmt_num(fig.panel_gap_y),
                    self,
                    th,
                    cx,
                ));
        }
        let layer_mode = fig
            .layer_y_modes
            .get(layout_active_panel)
            .filter(|m| !m.trim().is_empty())
            .cloned()
            .or_else(|| {
                fig.panels
                    .get(layout_active_panel)
                    .map(|p| p.y_mode.clone())
                    .filter(|m| !m.trim().is_empty())
            })
            .unwrap_or_else(|| {
                if fig.y_mode.trim().is_empty() {
                    "absolute".into()
                } else {
                    fig.y_mode.clone()
                }
            });
        figure_fields = figure_fields.child(field_row(
            "Layer Y mode",
            div()
                .id("fig-layer-y-mode")
                .cursor_pointer()
                .on_click(on_ui(cx, "fig.field:layer_y_mode"))
                .child(select_box(layer_mode, th)),
            th,
        ));

        // AXES section.
        let x_linear = fig.x_scale != "Log";
        let y_linear = fig.y_scale != "Log";
        let panel_count = fig.panels.len().max(fig.layer_count as usize).max(1);
        let has_panel_labels = panel_count > 1
            || fig.graph_type.eq_ignore_ascii_case("double-y")
            || fig.panels.iter().any(|p| p.has_y2);
        let active_panel = self.active_panel.min(panel_count.saturating_sub(1));
        let panel_meta = fig.panels.get(active_panel);
        let panel_x = panel_meta
            .map(|p| p.x_label.clone())
            .unwrap_or_else(|| fig.x_label.clone());
        let panel_y = panel_meta
            .map(|p| p.y_label.clone())
            .unwrap_or_else(|| fig.y_label.clone());
        let panel_y2 = panel_meta
            .map(|p| p.y2_label.clone())
            .unwrap_or_else(|| fig.y2_label.clone());
        let panel_title_text = panel_meta.map(|p| p.title.clone()).unwrap_or_default();
        let panel_subtitle_text = panel_meta.map(|p| p.subtitle.clone()).unwrap_or_default();
        let x_target = if has_panel_labels {
            EditTarget::PanelXLabel(active_panel)
        } else {
            EditTarget::FigureXLabel
        };
        let y_target = if has_panel_labels {
            EditTarget::PanelYLabel(active_panel)
        } else {
            EditTarget::FigureYLabel
        };
        let y2_target = EditTarget::PanelY2Label(active_panel);
        let xlabel_focus = editing(self, &x_target);
        let ylabel_focus = editing(self, &y_target);
        let y2label_focus = editing(self, &y2_target);
        let mut axes_fields = inspector_section_fields();
        if has_panel_labels {
            // A wrapping 6-column chip grid keeps every panel visible even
            // when the figure has more than 6 panels.
            let mut chips = div().w_full().grid().grid_cols(6).gap(px(4.0));
            for idx in 0..panel_count {
                let selected = idx == active_panel;
                chips = chips.child(
                    div()
                        .id(SharedString::from(format!("fig-panel-{}", idx)))
                        .cursor_pointer()
                        .on_click(on_ui(cx, format!("fig.panel:{}", idx)))
                        .child(
                            div()
                                .h(px(22.0))
                                .w_full()
                                .rounded(px(5.0))
                                .border_1()
                                .border_color(if selected {
                                    th.accent_border()
                                } else {
                                    th.border_subtle()
                                })
                                .bg(if selected {
                                    th.accent_soft()
                                } else {
                                    th.bg_input()
                                })
                                .flex()
                                .items_center()
                                .justify_center()
                                .font_family(FONT_MONO)
                                .text_size(px(9.5))
                                .text_color(if selected {
                                    th.accent_text()
                                } else {
                                    th.text_secondary()
                                })
                                .child(format!("P{}", idx + 1)),
                        ),
                );
            }
            axes_fields = axes_fields.child(field_row("Panel", chips, th));
        }
        if layout_kind == "grid" || panel_count > 1 {
            let title_target = EditTarget::PanelTitle(active_panel);
            let subtitle_target = EditTarget::PanelSubtitle(active_panel);
            let title_focus = editing(self, &title_target);
            let subtitle_focus = editing(self, &subtitle_target);
            axes_fields = axes_fields
                .child(field_row(
                    "Panel title",
                    div()
                        .id("fig-panel-title")
                        .cursor_pointer()
                        .on_click(on_ui(cx, "fig.field:panel_title"))
                        .child(boxed_input(
                            self,
                            edit_value(self, &title_target, panel_title_text),
                            th,
                            title_focus,
                            false,
                        )),
                    th,
                ))
                .child(field_row(
                    "Panel subtitle",
                    div()
                        .id("fig-panel-subtitle")
                        .cursor_pointer()
                        .on_click(on_ui(cx, "fig.field:panel_subtitle"))
                        .child(boxed_input(
                            self,
                            edit_value(self, &subtitle_target, panel_subtitle_text),
                            th,
                            subtitle_focus,
                            false,
                        )),
                    th,
                ));
        }
        axes_fields = axes_fields
            .child(field_row(
                "X label",
                div()
                    .id("fig-xlabel")
                    .cursor_pointer()
                    .on_click(on_ui(
                        cx,
                        if has_panel_labels {
                            "fig.field:panel_x"
                        } else {
                            "fig.field:x_label"
                        },
                    ))
                    .child(boxed_input(
                        self,
                        edit_value(self, &x_target, panel_x),
                        th,
                        xlabel_focus,
                        false,
                    )),
                th,
            ))
            .child(field_row(
                "Y label",
                div()
                    .id("fig-ylabel")
                    .cursor_pointer()
                    .on_click(on_ui(
                        cx,
                        if has_panel_labels {
                            "fig.field:panel_y"
                        } else {
                            "fig.field:y_label"
                        },
                    ))
                    .child(boxed_input(
                        self,
                        edit_value(self, &y_target, panel_y),
                        th,
                        ylabel_focus,
                        false,
                    )),
                th,
            ));
        if has_panel_labels {
            axes_fields = axes_fields.child(field_row(
                "Y2 label",
                div()
                    .id("fig-y2label")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.field:panel_y2"))
                    .child(boxed_input(
                        self,
                        edit_value(self, &y2_target, panel_y2),
                        th,
                        y2label_focus,
                        false,
                    )),
                th,
            ));
        }
        axes_fields = axes_fields
            .child(field_row(
                "X scale",
                div()
                    .id("x-scale")
                    .cursor_pointer()
                    .on_click(on(cx, Act::ToggleXScale))
                    .child(segmented("Linear", "Log", x_linear, th)),
                th,
            ))
            .child(field_row(
                "Y scale",
                div()
                    .id("y-scale")
                    .cursor_pointer()
                    .on_click(on(cx, Act::ToggleYScale))
                    .child(segmented("Linear", "Log", y_linear, th)),
                th,
            ));
        let date_axis_active = fig.date_axis.active || panel_meta.is_some_and(|p| p.x_datetime);
        if date_axis_active {
            let date_min = if fig.date_axis.range_min_text.trim().is_empty() {
                fmt_num(fig.x_range[0])
            } else {
                fig.date_axis.range_min_text.clone()
            };
            let date_max = if fig.date_axis.range_max_text.trim().is_empty() {
                fmt_num(fig.x_range[1])
            } else {
                fig.date_axis.range_max_text.clone()
            };
            axes_fields =
                axes_fields.child(date_range_row("X range", cx, self, date_min, date_max, th));
        } else {
            axes_fields = axes_fields.child(editable_range_row(
                "X range",
                cx,
                self,
                &EditTarget::FigureXMin,
                &EditTarget::FigureXMax,
                fmt_num(fig.x_range[0]),
                fmt_num(fig.x_range[1]),
                th,
            ));
        }
        axes_fields = axes_fields
            .child(editable_range_row(
                "Y range",
                cx,
                self,
                &EditTarget::FigureYMin,
                &EditTarget::FigureYMax,
                fmt_num(fig.y_range[0]),
                fmt_num(fig.y_range[1]),
                th,
            ))
            .child(
                div()
                    .h(px(22.0))
                    .w_full()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_between()
                    .child(toggle_btn(
                        cx,
                        "tog-legend",
                        "Legend",
                        fig.show_legend,
                        th,
                        Act::ToggleLegend,
                    ))
                    .child(toggle_btn(
                        cx,
                        "tog-minor",
                        "Minor ticks",
                        fig.show_minor_ticks,
                        th,
                        Act::ToggleMinorTicks,
                    ))
                    .child(toggle_btn(
                        cx,
                        "tog-yaxis",
                        "Y axis",
                        fig.show_y_axis,
                        th,
                        Act::ToggleYAxis,
                    )),
            );

        // SELECTION section.
        let ann = &fig.annotation;
        let color_hex = ann.color.to_uppercase();
        let annotation = ann;
        let selection_header = div()
            .h(px(22.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(6.0))
            .child(badge("ANNOTATION", BadgeTone::Neutral, th, 20.0))
            .child(div().flex_1().h(px(1.0)).bg(th.border_subtle()))
            .child(one_line(
                annotation.text.clone(),
                10.5,
                400.0,
                th.text_tertiary(),
            ))
            .child(
                div()
                    .id("ann-copy")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.ann_copy"))
                    .child(icon("copy", 13.0, th.text_tertiary())),
            )
            .child(
                div()
                    .id("ann-delete")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.ann_delete"))
                    .child(icon("trash-2", 13.0, th.danger())),
            );

        let ann_text_display = if let Some(buf) = &self.annotation_editing {
            buf.clone()
        } else {
            annotation.text.clone()
        };
        let ann_text_focus = self.annotation_editing.is_some();
        let ann_text_value: AnyElement = if ann_text_focus {
            gm_ui::active_input(&self.text_input, th, false, 11.5).into_any_element()
        } else {
            div()
                .flex()
                .flex_row()
                .items_center()
                .whitespace_nowrap()
                .child(ann_text_display)
                .into_any_element()
        };
        let text_input = div()
            .id("ann-text")
            .cursor_pointer()
            .on_click(on_ui(cx, "fig.field:ann_text"))
            .child(
                div()
                    .h(px(28.0))
                    .w_full()
                    .px(px(8.0))
                    .flex()
                    .items_center()
                    .rounded(px(6.0))
                    .border(px(if ann_text_focus { 2.0 } else { 1.25 }))
                    .border_color(th.accent())
                    .bg(th.bg_input())
                    .font_family(FONT_SANS)
                    .text_size(px(11.5))
                    .text_color(th.text_primary())
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(ann_text_value),
            );

        let size_val = edit_value(
            self,
            &EditTarget::AnnotationSize,
            format!("{}", annotation.size as i32),
        );
        let style_row = div()
            .h(px(28.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(6.0))
            .child(
                div()
                    .id("ann-size")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.field:ann_size"))
                    .child(
                        div()
                            .w(px(100.0))
                            .h(px(28.0))
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(if editing(self, &EditTarget::AnnotationSize) {
                                th.accent()
                            } else {
                                th.border_subtle()
                            })
                            .bg(th.bg_input())
                            .px(px(8.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(6.0))
                            .child(if editing(self, &EditTarget::AnnotationSize) {
                                gm_ui::active_input(&self.text_input, th, true, 11.5)
                                    .into_any_element()
                            } else {
                                div()
                                    .flex_1()
                                    .font_family(FONT_MONO)
                                    .text_size(px(11.5))
                                    .text_color(th.text_primary())
                                    .child(size_val)
                                    .into_any_element()
                            })
                            .child(one_line("pt", 10.0, 400.0, th.text_tertiary()))
                            .child(icon("chevrons-up-down", 12.0, th.text_tertiary())),
                    ),
            )
            .child(
                div()
                    .id("ann-color")
                    .cursor_pointer()
                    .on_click(on_ui_at(cx, "fig.field:ann_color"))
                    .child(
                        div()
                            .w(px(100.0))
                            .h(px(28.0))
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .bg(th.bg_input())
                            .px(px(8.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(6.0))
                            .child(
                                div()
                                    .size(px(14.0))
                                    .rounded(px(3.0))
                                    .bg(rgb(parse_hex(&annotation.color, 0x18222F)))
                                    .border_1()
                                    .border_color(th.border_strong()),
                            )
                            .child(
                                div()
                                    .font_family(FONT_MONO)
                                    .text_size(px(10.5))
                                    .text_color(th.text_secondary())
                                    .child(color_hex),
                            ),
                    ),
            );

        let selection_fields = inspector_section_fields()
            .child(self.render_range_selection_fields(cx, th))
            .child(div().h(px(1.0)).w_full().bg(th.border_subtle()))
            .child(selection_header)
            .child(field_row("Text", text_input, th))
            .child(field_row("Style", style_row, th))
            .child(
                div()
                    .h(px(20.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(22.0))
                    .child(toggle_btn(
                        cx,
                        "tog-bold",
                        "Bold",
                        annotation.bold,
                        th,
                        Act::ToggleBold,
                    ))
                    .child(toggle_btn(
                        cx,
                        "tog-leader",
                        "Leader line",
                        annotation.leader,
                        th,
                        Act::ToggleLeader,
                    )),
            );

        // LAYERS & PLOTS section.
        let layer_count = fig.layer_count.max(fig.panels.len() as u32).max(1);
        let mut layers_fields = inspector_section_fields();
        for layer_idx in 0..layer_count as usize {
            let layer_plots: Vec<usize> = fig
                .plots
                .iter()
                .enumerate()
                .filter(|(_, p)| p.panel as usize == layer_idx)
                .map(|(i, _)| i)
                .collect();
            let layer_hidden =
                !layer_plots.is_empty() && layer_plots.iter().all(|&i| fig.plots[i].hidden);
            let placement_badge = if fig.graph_type.eq_ignore_ascii_case("grid") {
                let rows = fig.layout_rows.max(1) as usize;
                let cols = fig.layout_cols.max(1) as usize;
                let explicit = fig.panels.iter().any(|p| {
                    p.grid_row != 0 || p.grid_col != 0 || p.row_span > 1 || p.col_span > 1
                });
                let (r, c, rs, cs) = if let Some(panel) = fig.panels.get(layer_idx) {
                    if explicit {
                        (
                            panel.grid_row as usize,
                            panel.grid_col as usize,
                            panel.row_span.max(1) as usize,
                            panel.col_span.max(1) as usize,
                        )
                    } else {
                        (
                            (layer_idx / cols.max(1)).min(rows.saturating_sub(1)),
                            layer_idx % cols.max(1),
                            1,
                            1,
                        )
                    }
                } else {
                    (0, 0, 1, 1)
                };
                format!("r{} c{} ({}x{})", r + 1, c + 1, rs, cs)
            } else {
                String::new()
            };
            let layer_selected = self.active_panel == layer_idx;
            let mut header = div()
                .id(SharedString::from(format!("layer-header-{}", layer_idx)))
                .h(px(26.0))
                .w_full()
                .rounded(px(5.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .px(px(4.0))
                .cursor_pointer()
                .on_click(on_ui(cx, format!("fig.panel:{}", layer_idx)))
                .font_family(FONT_SANS)
                .text_size(px(10.5))
                .font_weight(FontWeight(600.0))
                .text_color(if layer_selected {
                    th.accent_text()
                } else {
                    th.text_secondary()
                })
                .child(
                    div()
                        .id(SharedString::from(format!("fig-layer-eye-{}", layer_idx)))
                        .cursor_pointer()
                        .on_click(on_ui(cx, format!("fig.layer_eye:{}", layer_idx)))
                        .child(icon(
                            if layer_hidden { "eye-off" } else { "eye" },
                            13.0,
                            if layer_hidden {
                                th.text_muted()
                            } else {
                                th.text_tertiary()
                            },
                        )),
                )
                .child(format!(
                    "Panel {} · {} series",
                    layer_idx + 1,
                    layer_plots.len()
                ));
            if !placement_badge.is_empty() {
                header = header.child(div().flex_1()).child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(8.5))
                        .text_color(th.text_tertiary())
                        .child(placement_badge),
                );
            }
            if layer_count > 1 {
                header = header.child(
                    div()
                        .id(SharedString::from(format!("layer-delete-{}", layer_idx)))
                        .cursor_pointer()
                        .on_click(on_ui(cx, format!("fig.remove_layer:{}", layer_idx)))
                        .child(icon("trash-2", 12.0, th.text_tertiary())),
                );
            }
            layers_fields = layers_fields.child(header);
            if layer_plots.is_empty() {
                layers_fields = layers_fields.child(
                    div()
                        .h(px(22.0))
                        .w_full()
                        .flex()
                        .items_center()
                        .px(px(8.0))
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .child("No plots in this panel yet"),
                );
                continue;
            }
            for (pos, &i) in layer_plots.iter().enumerate() {
                let plot = &fig.plots[i];
                let color = rgb(parse_hex(&plot.color, 0x0C8C93));
                let symbol_shape = gm_figure::marker_shape(&plot.symbol);
                let mut glyph = div().relative().w(px(20.0)).h(px(14.0));
                glyph = glyph.child(
                    div()
                        .absolute()
                        .left(px(0.0))
                        .top(px(6.0))
                        .w(px(18.0))
                        .h(px(2.0))
                        .bg(color),
                );
                if let Some(shape) = symbol_shape {
                    let fill = th.paper();
                    glyph = glyph.child(
                        gpui::canvas(
                            |_bounds, _window, _cx| (),
                            move |bounds, _state, window, _cx| {
                                gm_figure::paint_marker_in_bounds(
                                    bounds, shape, color, fill, 1.4, window,
                                );
                            },
                        )
                        .absolute()
                        .left(px(3.0))
                        .top(px(0.0))
                        .w(px(14.0))
                        .h(px(14.0)),
                    );
                }
                let fallback_label = if plot.name.trim().is_empty() {
                    format!("Series {}", pos + 1)
                } else {
                    plot.name.clone()
                };
                let legend_display = edit_value(self, &EditTarget::PlotLegend(i), fallback_label);
                let selected_plot = self.selected_plot == Some(i);
                let eye_id = format!("plot-eye-{}", i);
                let eye_action = format!("fig.plot_toggle:{}", i);
                let eye_hidden = plot.hidden;
                let (delete_id, delete_action) = (
                    format!("plot-delete-{}", i),
                    format!("fig.plot_delete:{}", i),
                );
                let row = div()
                    .id(SharedString::from(format!("plot-{}", i)))
                    .h(px(28.0))
                    .w_full()
                    .rounded(px(5.0))
                    .border_1()
                    .border_color(if selected_plot {
                        th.accent_border()
                    } else {
                        th.border_subtle()
                    })
                    .bg(if selected_plot {
                        th.accent_soft()
                    } else {
                        th.bg_input()
                    })
                    .px(px(6.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("fig.plot:{}", i)))
                    .child(
                        div()
                            .id(SharedString::from(eye_id))
                            .cursor_pointer()
                            .on_click(on_ui(cx, eye_action))
                            .child(icon(
                                if eye_hidden { "eye-off" } else { "eye" },
                                13.0,
                                if eye_hidden {
                                    th.text_muted()
                                } else {
                                    th.text_tertiary()
                                },
                            )),
                    )
                    .child(
                        div()
                            .id(SharedString::from(format!("plot-color-{}", i)))
                            .cursor_pointer()
                            .on_click(on_ui_at(cx, format!("fig.plot_color:{}", i)))
                            .child(glyph),
                    )
                    .child(
                        div().flex_1().min_w(px(0.0)).child(
                            one_line(legend_display, 11.5, 500.0, th.text_primary())
                                .whitespace_nowrap()
                                .overflow_hidden(),
                        ),
                    )
                    .child(
                        div()
                            .id(SharedString::from(format!("plot-fill-{}", i)))
                            .size(px(22.0))
                            .rounded(px(4.0))
                            .border_1()
                            .border_color(if plot.fill {
                                th.accent_border()
                            } else {
                                th.border_subtle()
                            })
                            .bg(if plot.fill {
                                th.accent_soft()
                            } else {
                                th.bg_input()
                            })
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("fig.plot_fill:{}", i)))
                            .on_mouse_down(
                                MouseButton::Right,
                                cx.listener(
                                    move |this, event: &gpui::MouseDownEvent, _window, cx| {
                                        let scale = gm_ui::ui_scale();
                                        let x = event.position.x.to_f64() as f32 / scale;
                                        let y = event.position.y.to_f64() as f32 / scale;
                                        this.open_color_picker(ColorTarget::Plot(i), Some((x, y)));
                                        cx.notify();
                                        cx.stop_propagation();
                                    },
                                ),
                            )
                            .child(icon(
                                "paint-bucket",
                                12.0,
                                if plot.fill {
                                    th.accent_text()
                                } else {
                                    th.text_tertiary()
                                },
                            )),
                    )
                    .child(
                        div()
                            .id(SharedString::from(delete_id))
                            .cursor_pointer()
                            .on_click(on_ui(cx, delete_action))
                            .child(icon("trash-2", 13.0, th.text_tertiary())),
                    );
                layers_fields = layers_fields.child(row);
            }
        }
        layers_fields = layers_fields.child(
            div()
                .id("add-plot-layer")
                .h(px(26.0))
                .w_full()
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .flex()
                .items_center()
                .justify_center()
                .gap(px(6.0))
                .cursor_pointer()
                .on_click(on_ui(cx, "fig.add_plot"))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(500.0))
                .text_color(th.text_primary())
                .child(icon("plus", 14.0, th.text_primary()))
                .child("Add plot or layer"),
        );

        // REFERENCE LINES section.
        let mut refline_rows = div().flex().flex_col().gap(px(5.0));
        if fig.reflines.is_empty() {
            refline_rows = refline_rows.child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(px(10.0))
                    .text_color(th.text_tertiary())
                    .child("No reference lines yet — add one with H-Line / V-Line."),
            );
        }
        for (i, line) in fig.reflines.iter().enumerate() {
            let is_h = line.axis == "h";
            let value_text = edit_value(
                self,
                &EditTarget::RefLineValue(i),
                format!("{}", line.value),
            );
            let label_text = edit_value(self, &EditTarget::RefLineLabel(i), line.label.clone());
            let value_focus = editing(self, &EditTarget::RefLineValue(i));
            let label_focus = editing(self, &EditTarget::RefLineLabel(i));
            refline_rows = refline_rows.child(
                div()
                    .id(SharedString::from(format!("refline-row-{i}")))
                    .flex()
                    .flex_col()
                    .gap(px(4.0))
                    .rounded(px(6.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_input())
                    .p(px(6.0))
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(6.0))
                            .child(
                                div()
                                    .h(px(17.0))
                                    .px(px(5.0))
                                    .rounded(px(4.0))
                                    .bg(th.accent_soft())
                                    .border_1()
                                    .border_color(th.accent_border())
                                    .flex()
                                    .items_center()
                                    .font_family(FONT_MONO)
                                    .text_size(px(9.0))
                                    .font_weight(FontWeight(700.0))
                                    .text_color(th.accent_text())
                                    .child(if is_h { "H" } else { "V" }),
                            )
                            .child(
                                div()
                                    .flex_1()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.0))
                                    .text_color(th.text_tertiary())
                                    .child(if is_h {
                                        "Horizontal (Y value)"
                                    } else {
                                        "Vertical (X value)"
                                    }),
                            )
                            .child(
                                div()
                                    .id(SharedString::from(format!("refline-delete-{i}")))
                                    .cursor_pointer()
                                    .hover(move |s| s.bg(th.danger_soft()))
                                    .on_click(on_ui(cx, format!("fig.refline_delete:{i}")))
                                    .child(icon("trash-2", 13.0, th.danger())),
                            ),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(6.0))
                            .child(
                                div()
                                    .id(SharedString::from(format!("refline-value-{i}")))
                                    .cursor_pointer()
                                    .on_click(on_ui(cx, format!("fig.refline_value:{i}")))
                                    .flex_1()
                                    .child(div().h(px(24.0)).child(boxed_input(
                                        self,
                                        value_text,
                                        th,
                                        value_focus,
                                        true,
                                    ))),
                            )
                            .child(
                                div()
                                    .id(SharedString::from(format!("refline-label-{i}")))
                                    .cursor_pointer()
                                    .on_click(on_ui(cx, format!("fig.refline_label:{i}")))
                                    .flex_1()
                                    .child(div().h(px(24.0)).child(boxed_input(
                                        self,
                                        if label_text.is_empty() && !label_focus {
                                            "Label (optional)".into()
                                        } else {
                                            label_text
                                        },
                                        th,
                                        label_focus,
                                        false,
                                    ))),
                            ),
                    ),
            );
        }
        let reflines_fields = inspector_section_fields().child(refline_rows).child(
            div()
                .flex()
                .flex_row()
                .gap(px(6.0))
                .pt(px(2.0))
                .child(
                    button(
                        "ref-add-h",
                        "Add H-Line",
                        Some("minus"),
                        ButtonKind::Outline,
                        th,
                    )
                    .flex_1()
                    .justify_center()
                    .on_click(on(cx, Act::AddHLine)),
                )
                .child(
                    button(
                        "ref-add-v",
                        "Add V-Line",
                        Some("move-vertical"),
                        ButtonKind::Outline,
                        th,
                    )
                    .flex_1()
                    .justify_center()
                    .on_click(on(cx, Act::AddVLine)),
                ),
        );

        // LEGEND section.
        let mut legend_rows = div().flex().flex_col().gap(px(5.0));
        if fig.legend.is_empty() {
            legend_rows = legend_rows.child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(px(10.0))
                    .text_color(th.text_tertiary())
                    .child("No legend entries yet — add a plot first."),
            );
        }
        for (i, entry) in fig.legend.iter().enumerate() {
            let plot_idx = fig
                .plots
                .iter()
                .position(|p| p.legend == entry.name || p.name == entry.name)
                .unwrap_or(i);
            let hidden = fig.plots.get(plot_idx).map(|p| p.hidden).unwrap_or(false);
            let symbol = fig
                .plots
                .get(plot_idx)
                .map(|p| p.symbol.clone())
                .unwrap_or_default();
            let color = rgb(parse_hex(&entry.color, 0x0C8C93));
            let label_text =
                edit_value(self, &EditTarget::PlotLegend(plot_idx), entry.name.clone());
            let label_focus = editing(self, &EditTarget::PlotLegend(plot_idx));
            legend_rows = legend_rows.child(
                div()
                    .id(SharedString::from(format!("legend-entry-{i}")))
                    .h(px(28.0))
                    .w_full()
                    .rounded(px(6.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_input())
                    .px(px(6.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .child(
                        div()
                            .id(SharedString::from(format!("legend-color-{i}")))
                            .cursor_pointer()
                            .on_click(on_ui_at(cx, format!("fig.plot_color:{plot_idx}")))
                            .child(div().size(px(13.0)).rounded(px(3.0)).bg(color)),
                    )
                    .child(
                        div()
                            .id(SharedString::from(format!("legend-symbol-{i}")))
                            .size(px(22.0))
                            .rounded(px(4.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .on_click(on_ui_at(cx, format!("fig.plot_symbol:{plot_idx}")))
                            .child(marker_icon(&symbol, color, th.paper())),
                    )
                    .child(
                        div()
                            .id(SharedString::from(format!("legend-fill-{i}")))
                            .size(px(22.0))
                            .rounded(px(4.0))
                            .border_1()
                            .border_color(
                                if fig.plots.get(plot_idx).map(|p| p.fill).unwrap_or(false) {
                                    th.accent_border()
                                } else {
                                    th.border_subtle()
                                },
                            )
                            .bg(
                                if fig.plots.get(plot_idx).map(|p| p.fill).unwrap_or(false) {
                                    th.accent_soft()
                                } else {
                                    th.bg_input()
                                },
                            )
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("fig.plot_fill:{plot_idx}")))
                            .on_mouse_down(
                                MouseButton::Right,
                                cx.listener(
                                    move |this, event: &gpui::MouseDownEvent, _window, cx| {
                                        let scale = gm_ui::ui_scale();
                                        let x = event.position.x.to_f64() as f32 / scale;
                                        let y = event.position.y.to_f64() as f32 / scale;
                                        this.open_color_picker(
                                            ColorTarget::Plot(plot_idx),
                                            Some((x, y)),
                                        );
                                        cx.notify();
                                        cx.stop_propagation();
                                    },
                                ),
                            )
                            .child(icon(
                                "paint-bucket",
                                12.0,
                                if fig.plots.get(plot_idx).map(|p| p.fill).unwrap_or(false) {
                                    th.accent_text()
                                } else {
                                    th.text_tertiary()
                                },
                            )),
                    )
                    .child(
                        div()
                            .id(SharedString::from(format!("legend-label-{i}")))
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("fig.plot:{plot_idx}")))
                            .flex_1()
                            .child(boxed_input(self, label_text, th, label_focus, false)),
                    )
                    .child(
                        div()
                            .id(SharedString::from(format!("legend-eye-{i}")))
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("fig.plot_toggle:{plot_idx}")))
                            .child(icon(
                                if hidden { "eye-off" } else { "eye" },
                                13.0,
                                if hidden {
                                    th.text_muted()
                                } else {
                                    th.text_tertiary()
                                },
                            )),
                    ),
            );
        }
        let opacity = fig.legend_bg_opacity.clamp(0.0, 1.0);
        let opacity_pct = (opacity * 100.0).round() as u32;
        let mut slider_segments = div()
            .absolute()
            .left(px(0.0))
            .right(px(0.0))
            .top(px(0.0))
            .h(px(18.0))
            .flex()
            .flex_row()
            .items_center();
        for step in 0..=20u32 {
            let pct_val = step * 5;
            let value = pct_val as f64 / 100.0;
            slider_segments = slider_segments.child(
                div()
                    .id(SharedString::from(format!("legend-opacity-step-{step}")))
                    .flex_1()
                    .h(px(18.0))
                    .cursor_pointer()
                    .on_mouse_down(
                        MouseButton::Left,
                        cx.listener(move |this, _: &gpui::MouseDownEvent, _window, cx| {
                            this.begin_legend_opacity(value, cx);
                        }),
                    )
                    .on_mouse_move(cx.listener(
                        move |this, _: &gpui::MouseMoveEvent, _window, cx| {
                            if this.opacity_drag {
                                this.set_legend_opacity(value, cx);
                            }
                        },
                    )),
            );
        }
        let opacity_control = div()
            .flex()
            .flex_col()
            .gap(px(4.0))
            .w_full()
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_between()
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(10.5))
                            .text_color(th.text_secondary())
                            .child("Background opacity"),
                    )
                    .child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(10.0))
                            .text_color(th.text_tertiary())
                            .child(format!("{opacity_pct}%")),
                    ),
            )
            .child(
                div()
                    .relative()
                    .w_full()
                    .h(px(18.0))
                    .child(
                        div()
                            .absolute()
                            .left(px(0.0))
                            .right(px(0.0))
                            .top(px(6.0))
                            .h(px(4.0))
                            .rounded(px(2.0))
                            .bg(th.bg_elevated()),
                    )
                    .child(
                        div()
                            .absolute()
                            .left(relative((opacity * 0.94).clamp(0.0, 1.0) as f32))
                            .top(px(2.0))
                            .size(px(12.0))
                            .rounded_full()
                            .bg(th.accent())
                            .border_1()
                            .border_color(th.accent_border()),
                    )
                    .child(slider_segments),
            );
        let legend_fields = inspector_section_fields()
            .child(
                div()
                    .h(px(24.0))
                    .w_full()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_between()
                    .child(toggle_btn(
                        cx,
                        "tog-legend-box",
                        "Legend",
                        fig.show_legend,
                        th,
                        Act::ToggleLegend,
                    ))
                    .child(toggle_btn(
                        cx,
                        "tog-legend-border",
                        "Border",
                        fig.legend_border,
                        th,
                        Act::ToggleLegendBorder,
                    )),
            )
            .child(field_row("Opacity", opacity_control, th))
            .child(legend_rows)
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .pt(px(1.0))
                    .child(
                        icon("info", 12.0, th.text_tertiary()),
                    )
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child("Drag the legend on the figure to move it. Edit labels above; use the eye to hide/show entries."),
                    ),
            )
            .child(
                button("legend-reset-pos", "Reset position", Some("rotate-ccw"), ButtonKind::Outline, th)
                    .w_full()
                    .justify_center()
                    .on_click(on_ui(cx, "fig.legend_reset_pos")),
            );

        let sections = div()
            .flex()
            .flex_col()
            .w_full()
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-0")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:0"))
                            .child(section_header("FIGURE", self.fig_sections[0], th)),
                    )
                    .when(self.fig_sections[0], |d| d.child(figure_fields)),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-1")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:1"))
                            .child(section_header("AXES", self.fig_sections[1], th)),
                    )
                    .when(self.fig_sections[1], |d| d.child(axes_fields)),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-2")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:2"))
                            .child(section_header("SELECTION", self.fig_sections[2], th)),
                    )
                    .when(self.fig_sections[2], |d| d.child(selection_fields)),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-3")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:3"))
                            .child(section_header("LAYERS & PLOTS", self.fig_sections[3], th)),
                    )
                    .when(self.fig_sections[3], |d| d.child(layers_fields)),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-4")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:4"))
                            .child(section_header("REFERENCE LINES", self.fig_sections[4], th)),
                    )
                    .when(self.fig_sections[4], |d| d.child(reflines_fields)),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-5")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:5"))
                            .child(section_header("LEGEND", self.fig_sections[5], th)),
                    )
                    .when(self.fig_sections[5], |d| d.child(legend_fields)),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-6")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:6"))
                            .child(section_header(
                                "COMPOSITION & INSETS",
                                self.fig_sections[6],
                                th,
                            )),
                    )
                    .when(self.fig_sections[6], |d| {
                        d.child(self.render_composition_inspector(cx, th))
                    }),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-7")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:7"))
                            .child(section_header(
                                "GROUPED STATS & 3D FIT",
                                self.fig_sections[7],
                                th,
                            )),
                    )
                    .when(self.fig_sections[7], |d| {
                        d.child(self.render_grouped_inspector(cx, th))
                            .child(div().h(px(8.0)))
                            .child(self.render_surface_inspector(cx, th))
                    }),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-8")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:8"))
                            .child(section_header("MATRIX HEATMAP", self.fig_sections[8], th)),
                    )
                    .when(self.fig_sections[8], |d| {
                        d.child(self.render_matrix_inspector(cx, th))
                    }),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(
                        div()
                            .id("fig-sec-9")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "fig.section:9"))
                            .child(section_header("DATE / TIME AXES", self.fig_sections[9], th)),
                    )
                    .when(self.fig_sections[9], |d| {
                        d.child(self.render_date_axes_inspector(cx, th))
                    }),
            );

        div()
            .w(px(308.0))
            .flex_none()
            .h_full()
            .bg(th.bg_panel())
            .border_l_1()
            .border_color(th.border_subtle())
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(header)
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .id("fig-inspector-scroll")
                    .flex_1()
                    .min_h(px(0.0))
                    .w_full()
                    .overflow_y_scrollbar()
                    .child(sections),
            )
    }

    pub(crate) fn render_worksheet_workspace(
        &mut self,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let view = cx.entity().downgrade();
        let dispatch: ActionDispatch = Rc::new(move |id, window, cx| {
            view.update(cx, |this, cx| {
                this.handle_ui_action(id, window, cx);
            })
            .ok();
        });
        let target = self.editing.as_ref().map(|edit| &edit.target);
        let formula_focused = target == Some(&EditTarget::WorksheetFormula);
        let editing_cell = match target {
            Some(EditTarget::WorksheetCell(row, col)) => Some((*row, *col)),
            _ => None,
        };
        let focused_field = match target {
            Some(EditTarget::ColumnName) => Some("name"),
            Some(EditTarget::ColumnUnits) => Some("units"),
            Some(EditTarget::ColumnDecimals) => Some("decimals"),
            Some(EditTarget::ColumnComment) => Some("comment"),
            Some(EditTarget::FillStart) => Some("fill_start"),
            Some(EditTarget::FillStop) => Some("fill_stop"),
            Some(EditTarget::FillStep) => Some("fill_step"),
            _ => None,
        };
        let ws_view_h =
            (self.canvas_height + gm_ui::tokens::CANVAS_TAB_BAR - 44.0 - 44.0 - 28.0 - 32.0 - 45.0)
                .max(80.0);
        let main = gm_worksheet::render_main_scrolled(
            &self.snapshot.worksheet,
            th,
            &dispatch,
            formula_focused,
            editing_cell,
            Some(&self.text_input),
            self.ws_scroll_y,
            self.ws_scroll_x,
            ws_view_h,
        );
        let main = div()
            .id("worksheet-main")
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .flex()
            .flex_col()
            .on_scroll_wheel(cx.listener(|this, event, window, cx| {
                this.handle_worksheet_scroll(event, window, cx);
            }))
            .child(main);
        if self.inspector_open {
            div()
                .flex_1()
                .min_w(px(0.0))
                .h_full()
                .flex()
                .flex_row()
                .overflow_hidden()
                .child(main)
                .child(
                    div()
                        .w(px(308.0))
                        .flex_none()
                        .h_full()
                        .border_l_1()
                        .border_color(th.border_subtle())
                        .child(gm_worksheet::render_inspector_with_focus(
                            &self.snapshot.worksheet,
                            th,
                            &dispatch,
                            focused_field,
                            Some(&self.text_input),
                        )),
                )
                .into_any_element()
        } else {
            let rail = div()
                .w(px(42.0))
                .flex_none()
                .h_full()
                .bg(th.bg_panel())
                .border_l_1()
                .border_color(th.border_subtle())
                .flex()
                .flex_col()
                .items_center()
                .pt(px(7.0))
                .child(
                    div()
                        .id("ws-inspector-expand")
                        .size(px(26.0))
                        .rounded(px(6.0))
                        .flex()
                        .items_center()
                        .justify_center()
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.bg_hover()))
                        .on_click(on(cx, Act::ToggleInspector))
                        .child(icon("panel-right-open", 15.0, th.accent_text())),
                );
            div()
                .flex_1()
                .min_w(px(0.0))
                .h_full()
                .flex()
                .flex_row()
                .overflow_hidden()
                .child(main)
                .child(rail)
                .into_any_element()
        }
    }
}

#[allow(dead_code)]
fn _unused(_: &FigureLayout, _: &Theme, _: &Hsla, _: &Div, _: Stateful<Div>) {}
