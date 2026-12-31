//! Explorer workspace: project tree, object summary, recent projects and
//! object-properties inspector.

use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, Div, FontWeight, IntoElement, ParentElement, SharedString, Stateful, Styled, div,
};

use gm_bridge::Metric;
use gm_ui::{
    BadgeTone, ButtonKind, FONT_MONO, FONT_SANS, Theme, badge, button, icon, input_box,
    micro_small, one_line, select_box,
};

use crate::chrome::on;
use crate::{Act, GraphMatrixApp, Workspace};
use gm_ui::{ActionDispatch, click_action};
use gpui::{App, MouseButton, MouseDownEvent, Window};
use std::rc::Rc;

fn tree_context_listener(
    dispatch: ActionDispatch,
    kind: String,
    label: String,
) -> impl Fn(&MouseDownEvent, &mut Window, &mut App) + 'static {
    move |event: &MouseDownEvent, window, cx| {
        let scale = gm_ui::ui_scale() as f64;
        let x = event.position.x.to_f64() / scale;
        let y = event.position.y.to_f64() / scale;
        dispatch(
            &format!("exp.context:{kind}:{label}:{x:.0}:{y:.0}"),
            window,
            cx,
        );
        cx.stop_propagation();
    }
}

fn metric_tile(metric: &Metric, th: Theme) -> Div {
    div()
        .flex_1()
        .h(px(64.0))
        .rounded(px(8.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .px(px(10.0))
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

fn action_btn(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: &'static str,
    label: &'static str,
    icon_name: Option<&'static str>,
    kind: ButtonKind,
    th: Theme,
    act: Act,
) -> Stateful<Div> {
    button(id, label, icon_name, kind, th)
        .flex_none()
        .on_click(on(cx, act))
}

impl GraphMatrixApp {
    pub(crate) fn render_explorer_workspace(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
        let snapshot = self.snapshot.clone();
        let view = cx.entity().downgrade();
        let dispatch: ActionDispatch = Rc::new(move |id, window, cx| {
            view.update(cx, |this, cx| {
                this.handle_ui_action(id, window, cx);
            })
            .ok();
        });

        // Header.
        let header = div()
            .h(px(62.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .justify_between()
            .px(px(18.0))
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap(px(2.0))
                    .child(one_line("Explorer", 16.0, 700.0, th.text_primary()))
                    .child(one_line(
                        "Project structure, objects and recent work",
                        11.5,
                        400.0,
                        th.text_tertiary(),
                    )),
            )
            .child(
                div()
                    .id("exp-filter")
                    .cursor_pointer()
                    .on_click(click_action(&dispatch, "exp.field:filter"))
                    .w(px(236.0))
                    .h(px(30.0))
                    .rounded(px(7.0))
                    .border_1()
                    .border_color(
                        if self.editing.as_ref().map(|e| &e.target)
                            == Some(&crate::EditTarget::ExplorerFilter)
                        {
                            th.accent()
                        } else {
                            th.border_subtle()
                        },
                    )
                    .bg(th.bg_input())
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(7.0))
                    .px(px(9.0))
                    .child(icon("search", 13.0, th.text_tertiary()))
                    .child({
                        let focused = self.editing.as_ref().map(|e| &e.target)
                            == Some(&crate::EditTarget::ExplorerFilter);
                        let mut field = div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(1.0))
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(11.5))
                            .text_color(if self.explorer_filter.is_empty() {
                                th.text_tertiary()
                            } else {
                                th.text_primary()
                            });
                        if focused {
                            field =
                                field.child(gm_ui::active_input(&self.text_input, th, false, 11.5));
                        } else if self.explorer_filter.is_empty() {
                            field = field.child("Filter project…".to_string());
                        } else {
                            field = field.child(self.explorer_filter.clone());
                        }
                        field
                    })
                    .child(
                        div()
                            .h(px(18.0))
                            .px(px(5.0))
                            .rounded(px(4.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .bg(th.bg_input())
                            .flex()
                            .items_center()
                            .font_family(FONT_MONO)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child("⌘F"),
                    ),
            );

        // Project tree card.
        let mut tree_rows: Vec<AnyElement> = Vec::new();
        let filter_q = self.explorer_filter.trim().to_lowercase();
        let mut visible_tree: Vec<gm_bridge::TreeRow> = Vec::new();
        let mut skip_depth: Option<u32> = None;
        for row in &snapshot.explorer.tree {
            if let Some(depth) = skip_depth {
                if row.depth > depth {
                    continue;
                }
                skip_depth = None;
            }
            if !filter_q.is_empty()
                && !row.label.to_lowercase().contains(&filter_q)
                && !matches!(row.kind.as_str(), "project" | "group" | "workbook")
            {
                continue;
            }
            if matches!(row.kind.as_str(), "project" | "group" | "workbook") && !row.expanded {
                skip_depth = Some(row.depth);
            }
            visible_tree.push(row.clone());
        }
        for row in &visible_tree {
            let kind = row.kind.as_str();
            let selected = row.selected;
            let made: AnyElement = match kind {
                "project" => div()
                    .id(SharedString::from(format!("tree-project-{}", row.label)))
                    .h(px(32.0))
                    .mx(px(8.0))
                    .mt(px(6.0))
                    .px(px(6.0))
                    .rounded(px(6.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .cursor_pointer()
                    .on_click(click_action(
                        &dispatch,
                        format!("exp.tree:project:{}", row.label),
                    ))
                    .on_mouse_down(
                        MouseButton::Right,
                        tree_context_listener(
                            dispatch.clone(),
                            "project".into(),
                            row.label.clone(),
                        ),
                    )
                    .child(icon(
                        if row.expanded {
                            "chevron-down"
                        } else {
                            "chevron-right"
                        },
                        12.0,
                        th.text_tertiary(),
                    ))
                    .child(icon("folder", 13.0, th.text_secondary()))
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(12.0))
                            .font_weight(FontWeight(600.0))
                            .text_color(th.text_primary())
                            .child(row.label.clone()),
                    )
                    .child(
                        div()
                            .id("exp-tree-more")
                            .cursor_pointer()
                            .on_click(click_action(&dispatch, "exp.action:more"))
                            .child(icon("ellipsis", 12.0, th.text_tertiary())),
                    )
                    .into_any_element(),
                "group" => div()
                    .id(SharedString::from(format!("tree-group-{}", row.label)))
                    .h(px(26.0))
                    .mx(px(16.0))
                    .px(px(4.0))
                    .rounded(px(6.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_between()
                    .cursor_pointer()
                    .on_click(click_action(
                        &dispatch,
                        format!("exp.tree:group:{}", row.label),
                    ))
                    .on_mouse_down(
                        MouseButton::Right,
                        tree_context_listener(dispatch.clone(), "group".into(), row.label.clone()),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(6.0))
                            .child(icon(
                                if row.expanded {
                                    "chevron-down"
                                } else {
                                    "chevron-right"
                                },
                                10.0,
                                th.text_muted(),
                            ))
                            .child(micro_small(&row.label, th.text_tertiary())),
                    )
                    .child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(9.0))
                            .text_color(th.text_muted())
                            .child(row.meta.clone()),
                    )
                    .into_any_element(),
                "graph" | "sheet" | "script" => {
                    let _ = snapshot;
                    let icon_color = if selected {
                        th.accent_text()
                    } else if kind == "script" {
                        th.text_tertiary()
                    } else {
                        th.text_secondary()
                    };
                    let mut d = div()
                        .id(SharedString::from(format!("tree-{}-{}", kind, row.label)))
                        .h(px(28.0))
                        .mx(px(16.0))
                        .px(px(8.0))
                        .rounded(px(6.0))
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .cursor_pointer()
                        .on_click(click_action(
                            &dispatch,
                            format!("exp.tree:{kind}:{}", row.label),
                        ))
                        .on_mouse_down(
                            MouseButton::Right,
                            tree_context_listener(
                                dispatch.clone(),
                                kind.to_string(),
                                row.label.clone(),
                            ),
                        )
                        .child(icon(
                            match kind {
                                "graph" => "chart-spline",
                                "sheet" => "table-2",
                                _ => "file-code",
                            },
                            13.0,
                            icon_color,
                        ))
                        .child(
                            div()
                                .flex_1()
                                .font_family(FONT_SANS)
                                .text_size(px(11.5))
                                .font_weight(FontWeight(500.0))
                                .text_color(if selected {
                                    th.text_primary()
                                } else {
                                    th.text_secondary()
                                })
                                .whitespace_nowrap()
                                .overflow_hidden()
                                .child(row.label.clone()),
                        )
                        .child(
                            div()
                                .font_family(if kind == "sheet" {
                                    FONT_MONO
                                } else {
                                    FONT_SANS
                                })
                                .text_size(px(9.5))
                                .text_color(if kind == "sheet" {
                                    th.text_muted()
                                } else {
                                    th.text_tertiary()
                                })
                                .child(row.meta.clone()),
                        );
                    if selected {
                        d = d
                            .bg(th.accent_soft())
                            .border_1()
                            .border_color(th.accent_border());
                    }
                    d.into_any_element()
                }
                "workbook" => div()
                    .id(SharedString::from(format!("tree-workbook-{}", row.label)))
                    .h(px(28.0))
                    .mx(px(16.0))
                    .px(px(8.0))
                    .rounded(px(6.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .cursor_pointer()
                    .on_click(click_action(
                        &dispatch,
                        format!("exp.tree:workbook:{}", row.label),
                    ))
                    .on_mouse_down(
                        MouseButton::Right,
                        tree_context_listener(
                            dispatch.clone(),
                            "workbook".into(),
                            row.label.clone(),
                        ),
                    )
                    .child(icon(
                        if row.expanded {
                            "chevron-down"
                        } else {
                            "chevron-right"
                        },
                        10.0,
                        th.text_tertiary(),
                    ))
                    .child(icon("book-open", 13.0, th.text_secondary()))
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(11.5))
                            .font_weight(FontWeight(500.0))
                            .text_color(th.text_primary())
                            .child(row.label.clone()),
                    )
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child(row.meta.clone()),
                    )
                    .into_any_element(),
                _ => div()
                    .h(px(28.0))
                    .mx(px(16.0))
                    .px(px(8.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .child(one_line(
                        row.label.clone(),
                        11.5,
                        500.0,
                        th.text_secondary(),
                    ))
                    .into_any_element(),
            };
            tree_rows.push(made);
        }

        let tree = div()
            .w(px(300.0))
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
                    .child(icon("folder-tree", 15.0, th.accent_text()))
                    .child(one_line("Project tree", 12.5, 600.0, th.text_primary()))
                    .child(div().flex_1())
                    .child(badge(
                        format!(
                            "{} graphs · {} workbooks",
                            snapshot.project.graphs.len(),
                            snapshot.project.sheets.len()
                        ),
                        BadgeTone::Neutral,
                        th,
                        20.0,
                    )),
            )
            .child(
                div()
                    .id("exp-tree-scroll")
                    .flex_1()
                    .min_h(px(0.0))
                    .w_full()
                    .flex()
                    .flex_col()
                    .gap(px(1.0))
                    .pt(px(2.0))
                    .overflow_y_scroll()
                    .children(tree_rows),
            )
            .child(
                div()
                    .h(px(56.0))
                    .flex_none()
                    .border_t_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_card())
                    .px(px(12.0))
                    .flex()
                    .flex_col()
                    .justify_center()
                    .gap(px(3.0))
                    .child(one_line(
                        snapshot.explorer.selected_footer.clone(),
                        10.5,
                        600.0,
                        th.text_secondary(),
                    ))
                    .child(one_line(
                        "Right-click for rename, duplicate, delete or reorder",
                        9.5,
                        400.0,
                        th.text_tertiary(),
                    )),
            );

        // Object detail card.
        let obj = &snapshot.explorer.object;
        let mut metrics = div().flex().flex_row().gap(px(8.0));
        for metric in &obj.metrics {
            metrics = metrics.child(metric_tile(metric, th));
        }

        let mut columns_table = div()
            .w_full()
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_input())
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(
                div()
                    .h(px(24.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .px(px(10.0))
                    .border_b_1()
                    .border_color(th.border_subtle())
                    .child(
                        div()
                            .w(px(20.0))
                            .child(micro_small("#", th.text_tertiary())),
                    )
                    .child(
                        div()
                            .flex_1()
                            .child(micro_small("NAME", th.text_tertiary())),
                    )
                    .child(
                        div()
                            .w(px(44.0))
                            .child(micro_small("ROLE", th.text_tertiary())),
                    )
                    .child(
                        div()
                            .w(px(50.0))
                            .child(micro_small("UNITS", th.text_tertiary())),
                    )
                    .child(
                        div()
                            .w(px(58.0))
                            .child(micro_small("VALUES", th.text_tertiary())),
                    )
                    .child(
                        div()
                            .flex_1()
                            .child(micro_small("SOURCE", th.text_tertiary())),
                    ),
            );
        for col in &obj.columns {
            let (role_fg, role_bg) = match col.role.as_str() {
                "X" => (th.accent_text(), th.accent_soft()),
                "Y" => (th.violet(), th.violet_soft()),
                _ => (th.text_secondary(), th.bg_elevated()),
            };
            columns_table = columns_table.child(
                div()
                    .h(px(34.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .px(px(10.0))
                    .border_b_1()
                    .border_color(th.border_subtle())
                    .child(
                        div().w(px(20.0)).child(
                            div()
                                .size(px(18.0))
                                .rounded(px(4.0))
                                .border_1()
                                .border_color(th.border_subtle())
                                .bg(th.bg_panel())
                                .flex()
                                .items_center()
                                .justify_center()
                                .font_family(FONT_MONO)
                                .text_size(px(9.0))
                                .text_color(th.text_tertiary())
                                .child(col.letter.clone()),
                        ),
                    )
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(11.5))
                            .font_weight(FontWeight(600.0))
                            .text_color(th.text_primary())
                            .child(col.name.clone()),
                    )
                    .child(
                        div().w(px(44.0)).child(
                            div()
                                .size(px(18.0))
                                .rounded(px(4.0))
                                .bg(role_bg)
                                .flex()
                                .items_center()
                                .justify_center()
                                .font_family(FONT_MONO)
                                .text_size(px(9.0))
                                .font_weight(FontWeight(700.0))
                                .text_color(role_fg)
                                .child(col.role.clone()),
                        ),
                    )
                    .child(
                        div()
                            .w(px(50.0))
                            .font_family(FONT_SANS)
                            .text_size(px(10.5))
                            .text_color(th.text_secondary())
                            .child(col.units.clone()),
                    )
                    .child(
                        div()
                            .w(px(58.0))
                            .font_family(FONT_MONO)
                            .text_size(px(10.5))
                            .text_color(th.text_secondary())
                            .child(col.values.clone()),
                    )
                    .child(
                        div()
                            .flex_1()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(5.0))
                            .child(icon(
                                if col.is_formula {
                                    "square-function"
                                } else {
                                    "upload"
                                },
                                12.0,
                                th.text_tertiary(),
                            ))
                            .child(
                                div()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.5))
                                    .text_color(th.text_secondary())
                                    .whitespace_nowrap()
                                    .overflow_hidden()
                                    .child(col.source.clone()),
                            ),
                    ),
            );
        }

        let selected_kind = self.explorer_selected_kind.as_str();
        let is_graph = selected_kind == "graph" || obj.kind == "GRAPH";
        let is_sheet = selected_kind == "sheet" || obj.kind == "WORKSHEET";
        let is_workbook = selected_kind == "workbook" || obj.kind == "WORKBOOK";
        let is_script = selected_kind == "script" || obj.kind == "SCRIPT";
        let can_rename = is_graph || is_sheet || is_workbook || is_script;
        let can_duplicate = is_graph || is_sheet || is_script;
        let can_delete = is_graph || is_sheet || is_workbook || is_script;
        let object_icon = if is_graph {
            "chart-spline"
        } else if is_sheet {
            "table-2"
        } else if is_workbook {
            "book-open"
        } else if is_script {
            "file-code"
        } else {
            "folder"
        };
        let object_card = div()
            .h(px(345.0))
            .flex_none()
            .w_full()
            .rounded(px(10.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_panel())
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(
                div()
                    .h(px(46.0))
                    .flex_none()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(8.0))
                    .px(px(14.0))
                    .border_b_1()
                    .border_color(th.border_subtle())
                    .child(
                        div()
                            .size(px(28.0))
                            .rounded(px(7.0))
                            .bg(th.accent_soft())
                            .border_1()
                            .border_color(th.accent_border())
                            .flex()
                            .items_center()
                            .justify_center()
                            .child(icon(object_icon, 14.0, th.accent_text())),
                    )
                    .child(one_line(obj.title.clone(), 13.5, 600.0, th.text_primary()))
                    .child(badge(obj.kind.clone(), BadgeTone::Neutral, th, 20.0))
                    .child(one_line(obj.book.clone(), 11.0, 400.0, th.text_tertiary()))
                    .child(div().flex_1())
                    .when(is_graph, |d| {
                        d.child(
                            button(
                                "exp-open-fig",
                                "Open in Figure",
                                Some("chart-spline"),
                                ButtonKind::Active,
                                th,
                            )
                            .flex_none()
                            .on_click(click_action(&dispatch, "exp.action:open")),
                        )
                    })
                    .when(is_sheet, |d| {
                        d.child(action_btn(
                            cx,
                            "exp-open-ws",
                            "Open in Worksheet",
                            Some("table-2"),
                            ButtonKind::Active,
                            th,
                            Act::Workspace(Workspace::Worksheet),
                        ))
                        .child(
                            button(
                                "exp-plot",
                                "Plot",
                                Some("chart-spline"),
                                ButtonKind::Outline,
                                th,
                            )
                            .flex_none()
                            .on_click(click_action(&dispatch, "exp.plot_col:0")),
                        )
                    })
                    .child(
                        div()
                            .id("exp-more")
                            .size(px(28.0))
                            .rounded(px(6.0))
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .on_click(click_action(&dispatch, "exp.action:more"))
                            .child(icon("ellipsis", 14.0, th.text_tertiary())),
                    ),
            )
            .child(
                div()
                    .flex_1()
                    .min_h(px(0.0))
                    .px(px(14.0))
                    .pt(px(12.0))
                    .pb(px(10.0))
                    .flex()
                    .flex_col()
                    .gap(px(9.0))
                    .child(metrics)
                    .when(is_sheet, |d| {
                        d.child(
                            div()
                                .h(px(14.0))
                                .flex()
                                .flex_row()
                                .items_center()
                                .justify_between()
                                .child(micro_small("COLUMNS", th.text_tertiary()))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(9.5))
                                        .text_color(th.text_tertiary())
                                        .child(format!(
                                            "{} columns · {} values",
                                            obj.columns.len(),
                                            obj.columns
                                                .iter()
                                                .filter_map(|c| c.values.parse::<u64>().ok())
                                                .sum::<u64>()
                                        )),
                                ),
                        )
                        .child(columns_table)
                    })
                    .child({
                        let mut row = div().flex().flex_row().items_center().gap(px(8.0));
                        if is_graph {
                            row = row.child(
                                button(
                                    "exp-open-graph",
                                    "Open graph",
                                    Some("chart-spline"),
                                    ButtonKind::Active,
                                    th,
                                )
                                .flex_none()
                                .on_click(click_action(&dispatch, "exp.action:open")),
                            );
                        } else if is_sheet {
                            row = row
                                .child(action_btn(
                                    cx,
                                    "exp-open-ws-2",
                                    "Open in Worksheet",
                                    Some("table-2"),
                                    ButtonKind::Active,
                                    th,
                                    Act::Workspace(Workspace::Worksheet),
                                ))
                                .child(action_btn(
                                    cx,
                                    "exp-open-fig",
                                    "Open in Figure",
                                    Some("chart-spline"),
                                    ButtonKind::Outline,
                                    th,
                                    Act::Workspace(Workspace::Figure),
                                ));
                        } else if is_workbook {
                            row = row.child(
                                button(
                                    "exp-open-book",
                                    "Open workbook",
                                    Some("book-open"),
                                    ButtonKind::Active,
                                    th,
                                )
                                .flex_none()
                                .on_click(click_action(&dispatch, "exp.action:open")),
                            );
                        } else if is_script {
                            row = row.child(
                                button(
                                    "exp-open-script",
                                    "Open script",
                                    Some("file-code"),
                                    ButtonKind::Active,
                                    th,
                                )
                                .flex_none()
                                .on_click(click_action(&dispatch, "exp.action:open")),
                            );
                        }
                        if can_rename {
                            row = row.child(
                                button(
                                    "exp-rename",
                                    "Rename",
                                    Some("square-pen"),
                                    ButtonKind::Outline,
                                    th,
                                )
                                .flex_none()
                                .on_click(click_action(&dispatch, "exp.action:rename")),
                            );
                        }
                        if can_duplicate {
                            row = row.child(
                                button(
                                    "exp-duplicate",
                                    "Duplicate",
                                    Some("copy"),
                                    ButtonKind::Outline,
                                    th,
                                )
                                .flex_none()
                                .on_click(click_action(&dispatch, "exp.action:duplicate")),
                            );
                        }
                        row = row.child(div().flex_1());
                        if can_delete {
                            let (delete_label, delete_icon) = if is_graph {
                                ("Delete graph…", "trash-2")
                            } else if is_workbook {
                                ("Delete workbook…", "trash-2")
                            } else if is_script {
                                ("Delete script…", "trash-2")
                            } else {
                                ("Delete worksheet…", "trash-2")
                            };
                            row = row.child(
                                button(
                                    "exp-delete",
                                    delete_label,
                                    Some(delete_icon),
                                    ButtonKind::Danger,
                                    th,
                                )
                                .flex_none()
                                .on_click(click_action(&dispatch, "exp.action:delete")),
                            );
                        }
                        row
                    }),
            );

        // Recent projects card.
        let mut recent_rows: Vec<AnyElement> = Vec::new();
        for (i, recent) in snapshot.explorer.recent.iter().enumerate() {
            let mut row = div()
                .id(SharedString::from(format!("exp-recent-{i}")))
                .cursor_pointer()
                .on_click(click_action(&dispatch, format!("exp.recent:{i}")))
                .h(px(58.0))
                .w_full()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(10.0))
                .px(px(14.0))
                .border_b_1()
                .border_color(th.border_subtle())
                .when(i == 0, |d| d.bg(th.bg_card()))
                .when(i == 1 || i == 2, |d| d)
                .child(
                    div()
                        .size(px(28.0))
                        .rounded(px(7.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_panel())
                        .flex()
                        .items_center()
                        .justify_center()
                        .child(icon(
                            match recent.icon.as_str() {
                                "activity" => "activity",
                                _ => "chart-spline",
                            },
                            14.0,
                            if recent.open {
                                th.accent_text()
                            } else {
                                th.text_tertiary()
                            },
                        )),
                )
                .child(
                    div()
                        .flex_1()
                        .min_w(px(0.0))
                        .flex()
                        .flex_col()
                        .gap(px(2.0))
                        .child(one_line(
                            recent.name.clone(),
                            12.0,
                            600.0,
                            if recent.open {
                                th.text_primary()
                            } else {
                                th.text_secondary()
                            },
                        ))
                        .child(
                            div()
                                .font_family(FONT_MONO)
                                .text_size(px(9.5))
                                .text_color(th.text_tertiary())
                                .whitespace_nowrap()
                                .overflow_hidden()
                                .child(recent.path.clone()),
                        ),
                )
                .child(
                    div()
                        .flex()
                        .flex_col()
                        .items_end()
                        .gap(px(3.0))
                        .child(
                            div()
                                .font_family(FONT_SANS)
                                .text_size(px(9.5))
                                .text_color(th.text_tertiary())
                                .child(recent.when.clone()),
                        )
                        .child(if recent.open {
                            div()
                                .h(px(17.0))
                                .px(px(6.0))
                                .rounded(px(4.0))
                                .bg(th.accent_soft())
                                .flex()
                                .items_center()
                                .font_family(FONT_SANS)
                                .text_size(px(9.0))
                                .font_weight(FontWeight(700.0))
                                .text_color(th.accent_text())
                                .child("OPEN")
                        } else {
                            div().child(icon("chevron-right", 12.0, th.text_tertiary()))
                        }),
                );
            let _ = &mut row;
            recent_rows.push(row.into_any_element());
        }

        let recent_card = div()
            .flex_1()
            .min_h(px(0.0))
            .w_full()
            .rounded(px(10.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_panel())
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(
                div()
                    .h(px(44.0))
                    .flex_none()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(8.0))
                    .px(px(14.0))
                    .border_b_1()
                    .border_color(th.border_subtle())
                    .child(icon("clock", 15.0, th.text_secondary()))
                    .child(one_line("Recent projects", 12.5, 600.0, th.text_primary()))
                    .child(div().flex_1())
                    .child(one_line(
                        format!("{} recent", snapshot.explorer.recent.len()),
                        10.5,
                        400.0,
                        th.text_tertiary(),
                    ))
                    .child(
                        div()
                            .id("exp-clear-recent")
                            .cursor_pointer()
                            .hover(move |s| s.bg(th.bg_hover()))
                            .on_click(on(cx, Act::ClearRecent))
                            .h(px(24.0))
                            .px(px(8.0))
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .flex()
                            .items_center()
                            .font_family(FONT_SANS)
                            .text_size(px(10.5))
                            .font_weight(FontWeight(500.0))
                            .text_color(th.text_primary())
                            .child("Clear"),
                    ),
            )
            .child(if recent_rows.is_empty() {
                div()
                    .px(px(14.0))
                    .py(px(18.0))
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .text_color(th.text_tertiary())
                    .child("No recent projects.")
                    .into_any_element()
            } else {
                div()
                    .flex()
                    .flex_col()
                    .children(recent_rows)
                    .into_any_element()
            })
            .child(div().flex_1())
            .child(
                div()
                    .px(px(14.0))
                    .pb(px(14.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(7.0))
                    .child(icon("info", 12.0, th.text_muted()))
                    .child(one_line(
                        "Projects reopen with graphs, sheets, scripts and versions intact.",
                        10.0,
                        400.0,
                        th.text_muted(),
                    )),
            );

        let detail = div()
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .flex()
            .flex_col()
            .gap(px(12.0))
            .overflow_hidden()
            .child(object_card)
            .child(recent_card);

        let main = div()
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .flex()
            .flex_col()
            .bg(th.bg_base())
            .child(header)
            .child(
                div()
                    .flex_1()
                    .min_h(px(0.0))
                    .flex()
                    .flex_row()
                    .gap(px(12.0))
                    .px(px(16.0))
                    .pb(px(10.0))
                    .pt(px(0.0))
                    .overflow_hidden()
                    .child(tree)
                    .child(detail),
            );

        // Object properties inspector (right).
        let mut props = div()
            .w_full()
            .h(px(244.0))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_input())
            .flex()
            .flex_col()
            .overflow_hidden();
        for row in &obj.properties {
            props = props.child(
                div()
                    .h(px(34.0))
                    .w_full()
                    .flex()
                    .flex_row()
                    .items_center()
                    .px(px(10.0))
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
                            .text_size(px(if row.mono { 10.5 } else { 11.0 }))
                            .font_weight(FontWeight(500.0))
                            .text_color(th.text_primary())
                            .child(row.value.clone()),
                    ),
            );
        }

        let mut used_by = div().flex().flex_col().gap(px(6.0));
        for (ui, item) in snapshot.explorer.used_by.iter().enumerate() {
            let (fg, bg) = if item.tone == "violet" {
                (th.violet(), th.violet_soft())
            } else {
                (th.accent_text(), th.accent_soft())
            };
            used_by = used_by.child(
                div()
                    .id(SharedString::from(format!("exp-used-by-{ui}")))
                    .cursor_pointer()
                    .on_click(click_action(&dispatch, format!("exp.used_by:{ui}")))
                    .h(px(42.0))
                    .w_full()
                    .rounded(px(8.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_input())
                    .px(px(10.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(8.0))
                    .child(
                        div()
                            .size(px(24.0))
                            .rounded(px(6.0))
                            .bg(bg)
                            .flex()
                            .items_center()
                            .justify_center()
                            .child(icon(
                                if item.tone == "violet" {
                                    "flask-conical"
                                } else {
                                    "chart-spline"
                                },
                                13.0,
                                fg,
                            )),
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
                    .child(icon("arrow-up-right", 13.0, th.text_tertiary())),
            );
        }

        let inspector = div()
            .w(px(308.0))
            .flex_none()
            .h_full()
            .bg(th.bg_panel())
            .border_l_1()
            .border_color(th.border_subtle())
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
                    .px(px(14.0))
                    .border_b_1()
                    .border_color(th.border_subtle())
                    .child(icon("sliders-horizontal", 15.0, th.text_secondary()))
                    .child(one_line(
                        "Object properties",
                        12.5,
                        600.0,
                        th.text_primary(),
                    ))
                    .child(div().flex_1())
                    .child(
                        div()
                            .id("exp-inspector-collapse")
                            .size(px(26.0))
                            .rounded(px(6.0))
                            .flex()
                            .items_center()
                            .justify_center()
                            .cursor_pointer()
                            .on_click(on(cx, Act::ToggleInspector))
                            .child(icon("panel-right-close", 15.0, th.text_tertiary())),
                    ),
            )
            .child(
                div()
                    .flex_1()
                    .min_h(px(0.0))
                    .px(px(14.0))
                    .pt(px(12.0))
                    .flex()
                    .flex_col()
                    .overflow_hidden()
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(10.0))
                            .h(px(42.0))
                            .child(
                                div()
                                    .size(px(38.0))
                                    .rounded(px(9.0))
                                    .bg(th.accent_soft())
                                    .border_1()
                                    .border_color(th.accent_border())
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .child(icon(
                                        if obj.kind == "GRAPH" {
                                            "chart-spline"
                                        } else {
                                            "table-2"
                                        },
                                        18.0,
                                        th.accent_text(),
                                    )),
                            )
                            .child(
                                div()
                                    .flex()
                                    .flex_col()
                                    .gap(px(2.0))
                                    .child(one_line(
                                        obj.title.clone(),
                                        13.0,
                                        600.0,
                                        th.text_primary(),
                                    ))
                                    .child(one_line(
                                        format!("{} · {} · selected object", obj.kind, obj.book),
                                        10.5,
                                        400.0,
                                        th.text_tertiary(),
                                    )),
                            ),
                    )
                    .child(div().h(px(8.0)))
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .child(
                                div()
                                    .w(px(66.0))
                                    .font_family(FONT_SANS)
                                    .text_size(px(11.0))
                                    .text_color(th.text_secondary())
                                    .child("Name"),
                            )
                            .child({
                                let mut name_el =
                                    div().id("exp-name-input").flex_1().child(input_box(
                                        snapshot.explorer.object.title.clone(),
                                        th,
                                        false,
                                        false,
                                    ));
                                if can_rename {
                                    name_el = name_el
                                        .cursor_pointer()
                                        .on_click(click_action(&dispatch, "exp.field:name"));
                                }
                                name_el
                            }),
                    )
                    .child(div().h(px(6.0)))
                    .when(is_sheet, |d| {
                        d.child(
                            div()
                                .flex()
                                .flex_row()
                                .items_center()
                                .child(
                                    div()
                                        .w(px(66.0))
                                        .font_family(FONT_SANS)
                                        .text_size(px(11.0))
                                        .text_color(th.text_secondary())
                                        .child("Sheet id"),
                                )
                                .child(
                                    div()
                                        .id("exp-sheet-select")
                                        .cursor_pointer()
                                        .on_click(click_action(&dispatch, "exp.next_sheet"))
                                        .flex_1()
                                        .font_family(FONT_MONO)
                                        .child(select_box(
                                            format!(
                                                "{}/{}",
                                                snapshot.worksheet.book, snapshot.worksheet.sheet
                                            ),
                                            th,
                                        )),
                                ),
                        )
                    })
                    .child(div().h(px(8.0)))
                    .child(props)
                    .child(div().h(px(12.0)))
                    .child(micro_small("QUICK ACTIONS", th.text_tertiary()))
                    .child(div().h(px(7.0)))
                    .child({
                        let mut qa = div().flex().flex_col().gap(px(6.0));
                        if is_graph {
                            qa = qa.child(
                                div().flex().flex_row().gap(px(6.0)).child(
                                    button(
                                        "exp-qa-open",
                                        "Open graph",
                                        Some("chart-spline"),
                                        ButtonKind::Active,
                                        th,
                                    )
                                    .flex_1()
                                    .justify_center()
                                    .on_click(click_action(&dispatch, "exp.action:open")),
                                ),
                            );
                        } else if is_sheet {
                            qa = qa.child(
                                div()
                                    .flex()
                                    .flex_row()
                                    .gap(px(6.0))
                                    .child(
                                        button(
                                            "exp-qa-open",
                                            "Open sheet",
                                            Some("table-2"),
                                            ButtonKind::Active,
                                            th,
                                        )
                                        .flex_1()
                                        .justify_center()
                                        .on_click(on(cx, Act::Workspace(Workspace::Worksheet))),
                                    )
                                    .child(
                                        button(
                                            "exp-qa-plot",
                                            "Plot column",
                                            Some("chart-spline"),
                                            ButtonKind::Outline,
                                            th,
                                        )
                                        .flex_1()
                                        .justify_center()
                                        .on_click(click_action(&dispatch, "exp.plot_col:0")),
                                    ),
                            );
                        } else if is_workbook {
                            qa = qa.child(
                                button(
                                    "exp-qa-open",
                                    "Open workbook",
                                    Some("book-open"),
                                    ButtonKind::Active,
                                    th,
                                )
                                .w_full()
                                .justify_center()
                                .on_click(click_action(&dispatch, "exp.action:open")),
                            );
                        } else if is_script {
                            qa = qa.child(
                                button(
                                    "exp-qa-open",
                                    "Open script",
                                    Some("file-code"),
                                    ButtonKind::Active,
                                    th,
                                )
                                .w_full()
                                .justify_center()
                                .on_click(click_action(&dispatch, "exp.action:open")),
                            );
                        }
                        if can_rename || can_duplicate {
                            let mut row = div().flex().flex_row().gap(px(6.0));
                            if can_rename {
                                row = row.child(
                                    button(
                                        "exp-qa-rename",
                                        "Rename",
                                        Some("square-pen"),
                                        ButtonKind::Outline,
                                        th,
                                    )
                                    .flex_1()
                                    .justify_center()
                                    .on_click(click_action(&dispatch, "exp.action:rename")),
                                );
                            }
                            if can_duplicate {
                                row = row.child(
                                    button(
                                        "exp-qa-dup",
                                        "Duplicate",
                                        Some("copy"),
                                        ButtonKind::Outline,
                                        th,
                                    )
                                    .flex_1()
                                    .justify_center()
                                    .on_click(click_action(&dispatch, "exp.action:duplicate")),
                                );
                            }
                            qa = qa.child(row);
                        }
                        if can_delete {
                            let label = if is_graph {
                                "Delete graph…"
                            } else if is_workbook {
                                "Delete workbook…"
                            } else if is_script {
                                "Delete script…"
                            } else {
                                "Delete worksheet…"
                            };
                            qa = qa.child(
                                button(
                                    "exp-qa-delete",
                                    label,
                                    Some("trash-2"),
                                    ButtonKind::Danger,
                                    th,
                                )
                                .w_full()
                                .justify_center()
                                .on_click(click_action(&dispatch, "exp.action:delete")),
                            );
                        }
                        qa
                    })
                    .when(is_sheet, |d| {
                        d.child(div().h(px(10.0)))
                            .child(div().h(px(1.0)).w_full().bg(th.border_subtle()))
                            .child(div().h(px(10.0)))
                            .child(micro_small("USED BY", th.text_tertiary()))
                            .child(div().h(px(6.0)))
                            .child(used_by)
                    }),
            );

        if self.inspector_open {
            div()
                .flex_1()
                .min_w(px(0.0))
                .h_full()
                .flex()
                .flex_row()
                .overflow_hidden()
                .bg(th.bg_base())
                .child(main)
                .child(inspector)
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
                        .id("exp-inspector-expand")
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
                .bg(th.bg_base())
                .child(main)
                .child(rail)
                .into_any_element()
        }
    }
}
