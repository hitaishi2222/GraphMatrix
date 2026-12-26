//! Figure and Worksheet workspaces plus the figure/column inspectors.

use gpui::prelude::*;
use gpui::{
    AnyElement, Div, FontWeight, Hsla, IntoElement, MouseButton, ParentElement, SharedString,
    Stateful, Styled, div, relative, rgb,
};
use gm_ui::px;
use std::rc::Rc;
use gm_ui::ActionDispatch;

use gm_bridge::{Figure, Plot};
use gm_figure::{FigureLayout, FigureRenderOptions, render_paper};
use gm_ui::{
    BadgeTone, ButtonKind, FONT_MONO, FONT_SANS, Theme, badge, button, icon, kbd, one_line,
    section_header, segmented, select_box, toggle,
};

use crate::chrome::{on, on_ui, on_ui_at};
use crate::{Act, EditTarget, GraphMatrixApp};

fn boxed_input(
    app: &GraphMatrixApp,
    text: String,
    th: Theme,
    focused: bool,
    mono: bool,
) -> Div {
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

fn tick_value(v: f64) -> String {
    if v < 0.0 {
        format!("−{:.1}", -v)
    } else {
        format!("{v:.1}")
    }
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
        .child(div().flex_1().min_w(px(0.0)).child(control))
}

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
                        .child(boxed_input(app, b_val, th, editing(app, right_target), true)),
                ),
        )
}


fn inspector_section_fields() -> Div {
    div().flex().flex_col().gap(px(5.0)).pt(px(7.0)).pb(px(6.0))
}

fn edit_value(app: &GraphMatrixApp, target: &EditTarget, fallback: String) -> String {
    if let Some(edit) = app.editing.as_ref() {
        if &edit.target == target {
            return edit.text.clone();
        }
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
    if (v - v.round()).abs() < 1e-9 {
        format!("{}", v.round() as i64)
    } else {
        format!("{v:.3}")
    }
}

impl GraphMatrixApp {
    pub(crate) fn render_figure_workspace(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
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
        let page_z = self.page_scale();
        let opts = FigureRenderOptions {
            selected: self.selected_annotation,
            show_readout: self.show_readout,
            editing: self.annotation_editing.is_some(),
            edit_text: self.annotation_editing.clone(),
            handle_labels: false,
            page_scale: page_z,
            transparent: false,
        };
        let (paper_px_w, paper_px_h) = gm_figure::paper_size(&fig);
        let page_w = paper_px_w * page_z;
        let page_h = paper_px_h * page_z;
        let page_left = (self.canvas_width - page_w) * 0.5 + self.page_pan.0;
        let page_top = (self.canvas_height - page_h) * 0.5 + self.page_pan.1;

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
        for (i, fig_item) in self.figures.iter().enumerate() {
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
                                    .child(fig.graph_type.to_lowercase()),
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
            .bg(th.canvas_bg())
            .on_mouse_down(
                MouseButton::Left,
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
            .on_scroll_wheel(cx.listener(|this, event, window, cx| {
                this.handle_scroll(event, window, cx);
            }));

        if self.show_bg_grid {
            canvas_area = canvas_area.child(
                div()
                    .absolute()
                    .left(px(0.0))
                    .top(px(0.0))
                    .size_full()
                    .child(gm_figure::view::workspace_grid_canvas(th)),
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
        canvas_area = canvas_area.child(paper);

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
        canvas_area = canvas_area.child(hints);

        let main = div()
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .flex()
            .flex_col()
            .bg(th.bg_workspace())
            .child(tabs)
            .child(canvas_area);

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
        let plot_count = fig.plots.len();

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
        let title_focus = editing(self, &EditTarget::FigureTitle);
        let subtitle_focus = editing(self, &EditTarget::FigureSubtitle);
        let figure_fields = inspector_section_fields()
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
                    .on_click(on(cx, Act::OpenGraphTypePicker))
                    .child(select_box(fig.graph_type.clone(), th)),
                th,
            ))
            .child(field_row(
                "Journal",
                div()
                    .id("fig-journal")
                    .cursor_pointer()
                    .on_click(on(cx, Act::OpenJournalPicker))
                    .child(select_box(fig.journal.clone(), th)),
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

        // AXES section.
        let x_linear = fig.x_scale != "Log";
        let y_linear = fig.y_scale != "Log";
        let xlabel_focus = editing(self, &EditTarget::FigureXLabel);
        let ylabel_focus = editing(self, &EditTarget::FigureYLabel);
        let axes_fields = inspector_section_fields()
            .child(field_row(
                "X label",
                div()
                    .id("fig-xlabel")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.field:x_label"))
                    .child(boxed_input(
                        self,
                        edit_value(self, &EditTarget::FigureXLabel, fig.x_label.clone()),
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
                    .on_click(on_ui(cx, "fig.field:y_label"))
                    .child(boxed_input(
                        self,
                        edit_value(self, &EditTarget::FigureYLabel, fig.y_label.clone()),
                        th,
                        ylabel_focus,
                        false,
                    )),
                th,
            ))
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
            ))
            .child(editable_range_row(
                "X range",
                cx,
                self,
                &EditTarget::FigureXMin,
                &EditTarget::FigureXMax,
                fmt_num(fig.x_range[0]),
                fmt_num(fig.x_range[1]),
                th,
            ))
            .child(editable_range_row(
                "Y range",
                cx,
                self,
                &EditTarget::FigureYMin,
                &EditTarget::FigureYMax,
                tick_value(fig.y_range[0]),
                tick_value(fig.y_range[1]),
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
        let annotation = if self.selected_annotation && !(self.active_tab == 1) {
            ann
        } else {
            ann
        };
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
        let mut layer_header = div()
            .h(px(22.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(6.0))
            .child(
                div()
                    .id("fig-layer-eye")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.layer_eye"))
                    .child(icon("eye", 13.0, th.text_secondary())),
            )
            .child(one_line(
                fig.layer_name.clone(),
                11.5,
                600.0,
                th.text_primary(),
            ))
            .child(div().flex_1())
            .child(badge(
                format!("{plot_count} plots"),
                BadgeTone::Neutral,
                th,
                20.0,
            ))
            .child(
                div()
                    .id("layer-add")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.add_layer"))
                    .child(icon("plus", 14.0, th.text_secondary())),
            )
            .child(
                div()
                    .id("layer-more")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "fig.remove_layer"))
                    .child(icon("ellipsis", 14.0, th.text_tertiary())),
            );
        let _ = &mut layer_header;

        let mut layers_fields = inspector_section_fields()
            .child(layer_header)
            .child(div().h(px(0.0)));
        for (i, plot) in fig.plots.iter().enumerate() {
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
                            gm_figure::paint_marker_in_bounds(bounds, shape, color, fill, 1.4, window);
                        },
                    )
                    .absolute()
                    .left(px(3.0))
                    .top(px(0.0))
                    .w(px(14.0))
                    .h(px(14.0)),
                );
            }
            let legend_display = edit_value(
                self,
                &EditTarget::PlotLegend(i),
                plot.name.clone(),
            );
            let selected_plot = self.selected_plot == Some(i);
            let mut row = div()
                .id(SharedString::from(format!("plot-{}", i)))
                .h(px(32.0))
                .w_full()
                .rounded(px(6.0))
                .border_1()
                .border_color(if selected_plot {
                    th.accent_border()
                } else {
                    th.border_subtle()
                })
                .when(selected_plot, |d| d.bg(th.accent_soft()))
                .bg(if selected_plot {
                    th.accent_soft()
                } else {
                    th.bg_input()
                })
                .px(px(8.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .cursor_pointer()
                .on_click(on_ui(cx, format!("fig.plot:{i}")))
                .child(
                    div()
                        .id(SharedString::from(format!("plot-color-{i}")))
                        .cursor_pointer()
                        .on_click(on_ui_at(cx, format!("fig.plot_color:{i}")))
                        .child(glyph),
                )
                .child(
                    div()
                        .flex_1()
                        .min_w(px(0.0))
                        .flex()
                        .flex_col()
                        .gap(px(0.0))
                        .child(
                            one_line(legend_display, 11.5, 600.0, th.text_primary())
                                .whitespace_nowrap()
                                .overflow_hidden(),
                        )
                        .child(one_line(plot.style.clone(), 9.0, 400.0, th.text_tertiary())),
                )
                .child(
                    div()
                        .id(SharedString::from(format!("plot-eye-{i}")))
                        .cursor_pointer()
                        .on_click(on_ui(cx, format!("fig.plot_toggle:{i}")))
                        .child(icon(
                            if plot.hidden { "eye-off" } else { "eye" },
                            13.0,
                            if plot.hidden {
                                th.text_muted()
                            } else {
                                th.text_tertiary()
                            },
                        )),
                );
            let _ = &mut row;
            layers_fields = layers_fields.child(row);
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
        let reflines_fields = inspector_section_fields()
            .child(refline_rows)
            .child(
                div()
                    .flex()
                    .flex_row()
                    .gap(px(6.0))
                    .pt(px(2.0))
                    .child(
                        button("ref-add-h", "Add H-Line", Some("minus"), ButtonKind::Outline, th)
                            .flex_1()
                            .justify_center()
                            .on_click(on(cx, Act::AddHLine)),
                    )
                    .child(
                        button("ref-add-v", "Add V-Line", Some("move-vertical"), ButtonKind::Outline, th)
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
            let label_text = edit_value(
                self,
                &EditTarget::PlotLegend(plot_idx),
                entry.name.clone(),
            );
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
                            .border_color(if fig.plots.get(plot_idx).map(|p| p.fill).unwrap_or(false) {
                                th.accent_border()
                            } else {
                                th.border_subtle()
                            })
                            .bg(if fig.plots.get(plot_idx).map(|p| p.fill).unwrap_or(false) {
                                th.accent_soft()
                            } else {
                                th.bg_input()
                            })
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("fig.plot_fill:{plot_idx}")))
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
                    .on_mouse_move(cx.listener(move |this, _: &gpui::MouseMoveEvent, _window, cx| {
                        if this.opacity_drag {
                            this.set_legend_opacity(value, cx);
                        }
                    })),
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
        let ws_view_h = (self.canvas_height + gm_ui::tokens::CANVAS_TAB_BAR
            - 44.0
            - 44.0
            - 28.0
            - 32.0
            - 45.0)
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
