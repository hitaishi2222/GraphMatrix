//! Figure and Worksheet workspaces plus the figure/column inspectors.

use gpui::prelude::*;
use gpui::{
    AnyElement, Div, FontWeight, Hsla, IntoElement, MouseButton, ParentElement, SharedString,
    Stateful, Styled, div, px, rgb,
};

use gm_bridge::{Figure, Plot};
use gm_figure::{FigureLayout, FigureRenderOptions, PAPER_H, PAPER_W, render_paper};
use gm_ui::{
    BadgeTone, FONT_MONO, FONT_SANS, Theme, badge, icon, input_box, kbd, one_line, section_header,
    segmented, select_box, toggle,
};

use crate::chrome::on;
use crate::{Act, GraphMatrixApp};

fn parse_hex(value: &str, fallback: u32) -> u32 {
    u32::from_str_radix(value.trim_start_matches('#'), 16).unwrap_or(fallback)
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

fn range_row(label: &'static str, a: String, b: String, th: Theme) -> Div {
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
                .child(div().w(px(100.0)).child(input_box(a, th, false, true)))
                .child(div().w(px(100.0)).child(input_box(b, th, false, true))),
        )
}

fn inspector_section_fields() -> Div {
    div().flex().flex_col().gap(px(5.0)).pt(px(7.0)).pb(px(6.0))
}

impl GraphMatrixApp {
    pub(crate) fn render_figure_workspace(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
        let fig = self.active_figure().clone();
        let layout = FigureLayout::compute(&fig);
        let opts = FigureRenderOptions {
            selected: self.selected_annotation,
            show_readout: self.show_readout && self.active_tab == 0,
            editing: self.annotation_editing.is_some(),
            edit_text: self.annotation_editing.clone(),
            handle_labels: false,
        };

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
        for (i, graph) in self.snapshot.project.graphs.iter().enumerate() {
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
                        .child(graph.name.clone()),
                );
            if active {
                tab = tab
                    .child(div().size(px(5.0)).rounded_full().bg(th.amber()))
                    .child(icon("x", 10.0, th.text_tertiary()));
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
                    .on_click(on(cx, Act::Status("New graph from data")))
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
                            .child(format!(
                                "{} × {} mm",
                                fig.width_mm as i32, fig.height_mm as i32
                            )),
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
            .flex_1()
            .min_h(px(0.0))
            .w_full()
            .relative()
            .overflow_hidden()
            .bg(th.canvas_bg());

        if self.show_grid {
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
            .relative()
            .mt(px(13.0))
            .w(px(PAPER_W))
            .h(px(PAPER_H))
            .child(render_paper(&fig, th, &opts))
            .child(
                div()
                    .id("figure-paper-overlay")
                    .absolute()
                    .left(px(0.0))
                    .top(px(0.0))
                    .w(px(PAPER_W))
                    .h(px(PAPER_H))
                    .cursor_default()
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
                    ),
            );

        let _ = layout;
        canvas_area = canvas_area.child(
            div()
                .absolute()
                .left(px(0.0))
                .right(px(0.0))
                .top(px(116.0))
                .flex()
                .flex_col()
                .items_center()
                .child(
                    div()
                        .w(px(PAPER_W))
                        .flex()
                        .flex_row()
                        .items_center()
                        .justify_between()
                        .font_family(FONT_MONO)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .child(format!(
                            "FIGURE {} · PAPER",
                            if self.active_tab == 0 { 1 } else { 2 }
                        ))
                        .child(format!(
                            "{} × {} mm · {} DPI",
                            fig.width_mm as i32, fig.height_mm as i32, fig.dpi
                        )),
                )
                .child(paper),
        );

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
                if self.active_tab == 0 {
                    "Graph 1"
                } else {
                    "Graph 2"
                },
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
        let figure_fields = inspector_section_fields()
            .child(field_row(
                "Title",
                input_box(fig.title.clone(), th, false, false),
                th,
            ))
            .child(field_row(
                "Type",
                select_box(fig.graph_type.clone(), th),
                th,
            ))
            .child(field_row(
                "Journal",
                select_box(fig.journal.clone(), th),
                th,
            ))
            .child(field_row(
                "Paper",
                select_box(fig.paper_label.clone(), th),
                th,
            ));

        // AXES section.
        let x_linear = fig.x_scale != "Log";
        let y_linear = fig.y_scale != "Log";
        let axes_fields = inspector_section_fields()
            .child(field_row(
                "X label",
                input_box(fig.x_label.clone(), th, false, false),
                th,
            ))
            .child(field_row(
                "Y label",
                input_box(fig.y_label.clone(), th, false, false),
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
            .child(range_row(
                "X range",
                format!("{}", fig.x_range[0]),
                format!("{}", fig.x_range[1]),
                th,
            ))
            .child(range_row(
                "Y range",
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
            .child(icon("copy", 13.0, th.text_tertiary()))
            .child(icon("trash-2", 13.0, th.danger()));

        let text_input = div()
            .h(px(28.0))
            .w_full()
            .px(px(8.0))
            .flex()
            .items_center()
            .rounded(px(6.0))
            .border(px(1.25))
            .border_color(th.accent())
            .bg(th.bg_input())
            .font_family(FONT_SANS)
            .text_size(px(11.5))
            .text_color(th.text_primary())
            .child(annotation.text.clone());

        let style_row = div()
            .h(px(28.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(6.0))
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
                            .flex_1()
                            .font_family(FONT_MONO)
                            .text_size(px(11.5))
                            .text_color(th.text_primary())
                            .child(format!("{}", annotation.size as i32)),
                    )
                    .child(one_line("pt", 10.0, 400.0, th.text_tertiary()))
                    .child(icon("chevrons-up-down", 12.0, th.text_tertiary())),
            )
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
            .child(icon("eye", 13.0, th.text_secondary()))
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
            .child(icon("plus", 14.0, th.text_secondary()))
            .child(icon("ellipsis", 14.0, th.text_tertiary()));
        let _ = &mut layer_header;

        let mut layers_fields = inspector_section_fields()
            .child(layer_header)
            .child(div().h(px(0.0)));
        for (i, plot) in fig.plots.iter().enumerate() {
            let color = rgb(parse_hex(&plot.color, 0x0C8C93));
            let symbol = plot.style_kind == "line+symbol";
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
            if symbol {
                glyph = glyph.child(
                    div()
                        .absolute()
                        .left(px(7.0))
                        .top(px(4.5))
                        .size(px(5.0))
                        .rounded_full()
                        .bg(th.paper())
                        .border_1()
                        .border_color(color),
                );
            }
            layers_fields = layers_fields.child(
                div()
                    .id(SharedString::from(format!("plot-{}", i)))
                    .h(px(32.0))
                    .w_full()
                    .rounded(px(6.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_input())
                    .px(px(8.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(8.0))
                    .cursor_pointer()
                    .on_click(on(cx, Act::Status("Plot selected")))
                    .child(glyph)
                    .child(
                        div()
                            .flex_1()
                            .min_w(px(0.0))
                            .flex()
                            .flex_col()
                            .gap(px(0.0))
                            .child(one_line(plot.name.clone(), 11.5, 600.0, th.text_primary()))
                            .child(one_line(plot.style.clone(), 9.0, 400.0, th.text_tertiary())),
                    )
                    .child(icon("eye", 13.0, th.text_tertiary())),
            );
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
                .on_click(on(cx, Act::Status("Add plot or layer")))
                .font_family(FONT_SANS)
                .text_size(px(11.5))
                .font_weight(FontWeight(500.0))
                .text_color(th.text_primary())
                .child(icon("plus", 14.0, th.text_primary()))
                .child("Add plot or layer"),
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
                    .child(section_header("FIGURE", true, th))
                    .child(figure_fields),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(section_header("AXES", true, th))
                    .child(axes_fields),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(section_header("SELECTION", true, th))
                    .child(selection_fields),
            )
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(
                div()
                    .px(px(14.0))
                    .child(section_header("LAYERS & PLOTS", true, th))
                    .child(layers_fields),
            )
    }

    pub(crate) fn render_worksheet_workspace(
        &mut self,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let _ = cx;
        let th = self.theme();
        let main = gm_worksheet::render_main(&self.snapshot.worksheet, th);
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
                        .child(gm_worksheet::render_inspector(&self.snapshot.worksheet, th)),
                )
                .into_any_element()
        } else {
            div()
                .flex_1()
                .min_w(px(0.0))
                .h_full()
                .flex()
                .flex_row()
                .overflow_hidden()
                .child(main)
                .into_any_element()
        }
    }
}

#[allow(dead_code)]
fn _unused(_: &FigureLayout, _: &Theme, _: &Hsla, _: &Div, _: Stateful<Div>) {}
