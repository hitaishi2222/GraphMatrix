//! Virtualized worksheet workspace view (presentational components composed by
//! the shell).

use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, Div, FontWeight, IntoElement, ParentElement, SharedString, Stateful, Styled, div,
    rgb,
};

use gm_bridge::{Metric, Worksheet};
use gm_ui::{
    ActionDispatch, BadgeTone, FONT_MONO, FONT_SANS, TextInputState, Theme, badge, click_action,
    icon, micro_small, one_line, select_box,
};

const ROW_H: f32 = 24.0;
const HEADER_H: f32 = 45.0;
const ROW_HEADER_W: f32 = 52.0;

fn column_width(w: &Worksheet, index: usize) -> f32 {
    w.columns
        .get(index)
        .map(|c| c.width.max(60.0))
        .unwrap_or(100.0)
}

pub fn column_left(w: &Worksheet, index: usize) -> f32 {
    ROW_HEADER_W + (0..index).map(|i| column_width(w, i)).sum::<f32>()
}

fn role_color(role: &str, th: Theme) -> (gpui::Rgba, gpui::Rgba) {
    match role {
        "X" => (th.accent_text(), th.accent_soft()),
        "Y" => (th.violet(), th.violet_soft()),
        _ => (th.text_secondary(), th.bg_elevated()),
    }
}

pub fn render_main(w: &Worksheet, th: Theme, dispatch: &ActionDispatch) -> Div {
    render_main_with_focus(w, th, dispatch, false, None, None)
}

pub fn render_main_with_focus(
    w: &Worksheet,
    th: Theme,
    dispatch: &ActionDispatch,
    formula_focused: bool,
    editing_cell: Option<(u32, u32)>,
    input_state: Option<&gpui::Entity<TextInputState>>,
) -> Div {
    render_main_scrolled(
        w,
        th,
        dispatch,
        formula_focused,
        editing_cell,
        input_state,
        0.0,
        0.0,
        600.0,
    )
}

pub fn render_main_scrolled(
    w: &Worksheet,
    th: Theme,
    dispatch: &ActionDispatch,
    formula_focused: bool,
    editing_cell: Option<(u32, u32)>,
    input_state: Option<&gpui::Entity<TextInputState>>,
    scroll_y: f32,
    scroll_x: f32,
    view_h: f32,
) -> Div {
    let sel = &w.selection;
    let linked_badge = badge(
        if w.linked {
            "Linked brushing on"
        } else {
            "Linked brushing off"
        },
        if w.linked {
            BadgeTone::Accent
        } else {
            BadgeTone::Neutral
        },
        th,
        20.0,
    );

    // Sheet header.
    let header = div()
        .h(px(44.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .px(px(16.0))
        .gap(px(8.0))
        .child(icon("table-2", 15.0, th.accent_text()))
        .child(one_line(w.book.clone(), 12.5, 500.0, th.text_secondary()))
        .child(icon("chevron-right", 12.0, th.text_muted()))
        .child(one_line(w.sheet.clone(), 12.5, 600.0, th.text_primary()))
        .child(badge(
            format!("{} numeric · {} formula", w.numeric_count, w.formula_count),
            BadgeTone::Neutral,
            th,
            20.0,
        ))
        .child(badge(
            format!("{} rows", w.total_rows),
            BadgeTone::Neutral,
            th,
            20.0,
        ))
        .child(div().flex_1())
        .child(
            div()
                .id("ws-linked")
                .cursor_pointer()
                .on_click(click_action(dispatch, "ws.linked"))
                .child(if w.linked {
                    div()
                        .h(px(20.0))
                        .px(px(7.0))
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(5.0))
                        .rounded(px(5.0))
                        .bg(th.accent_soft())
                        .border_1()
                        .border_color(th.accent_border())
                        .child(div().size(px(5.0)).rounded_full().bg(th.accent()))
                        .child(one_line(
                            "Linked brushing on",
                            10.0,
                            600.0,
                            th.accent_text(),
                        ))
                } else {
                    linked_badge
                }),
        )
        .child(
            div()
                .id("ws-more")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .rounded(px(6.0))
                .on_click(click_action(dispatch, "ws.more"))
                .size(px(28.0))
                .flex()
                .items_center()
                .justify_center()
                .rounded(px(6.0))
                .child(icon("more-horizontal", 15.0, th.text_tertiary())),
        );

    // Formula bar.
    let formula_value = w.formula_value.clone();
    let formula_bar = div()
        .h(px(44.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .px(px(16.0))
        .gap(px(8.0))
        .bg(th.bg_chrome())
        .border_t_1()
        .border_b_1()
        .border_color(th.border_subtle())
        .child(
            div()
                .id("ws-active-cell")
                .cursor_pointer()
                .on_click(click_action(dispatch, "ws.field:cell"))
                .w(px(64.0))
                .h(px(28.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_input())
                .flex()
                .items_center()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(11.0))
                .font_weight(FontWeight(600.0))
                .text_color(th.text_primary())
                .child(w.active_cell.clone()),
        )
        .child(
            div()
                .id("ws-fx")
                .cursor_pointer()
                .on_click(click_action(dispatch, "ws.field:formula"))
                .w(px(30.0))
                .h(px(28.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_card())
                .flex()
                .items_center()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(11.5))
                .font_weight(FontWeight(700.0))
                .text_color(th.accent_text())
                .child("fx"),
        )
        .child(
            div()
                .id("ws-formula-input")
                .cursor_pointer()
                .on_click(click_action(dispatch, "ws.field:formula"))
                .flex_1()
                .h(px(28.0))
                .rounded(px(6.0))
                .border(px(if formula_focused { 1.5 } else { 1.0 }))
                .border_color(if formula_focused {
                    th.accent()
                } else {
                    th.border_subtle()
                })
                .bg(th.bg_input())
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .px(px(10.0))
                .overflow_hidden()
                .child(if formula_focused {
                    if let Some(state) = input_state {
                        gm_ui::active_input(state, th, true, 11.5).into_any_element()
                    } else {
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(11.5))
                            .text_color(th.text_primary())
                            .whitespace_nowrap()
                            .child(w.formula_text.clone())
                            .into_any_element()
                    }
                } else {
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(11.5))
                        .text_color(th.text_primary())
                        .whitespace_nowrap()
                        .child(w.formula_text.clone())
                        .into_any_element()
                })
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(9.0))
                        .text_color(th.text_muted())
                        .whitespace_nowrap()
                        .child("↑↓ history"),
                ),
        )
        .child(
            div()
                .id("ws-value-box")
                .cursor_pointer()
                .on_click(click_action(dispatch, "ws.field:cell"))
                .w(px(84.0))
                .h(px(28.0))
                .rounded(px(6.0))
                .border_1()
                .border_color(th.border_subtle())
                .bg(th.bg_card())
                .flex()
                .flex_row()
                .items_center()
                .justify_center()
                .gap(px(5.0))
                .child(one_line("value", 9.5, 400.0, th.text_tertiary()))
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(10.5))
                        .text_color(th.text_primary())
                        .child(formula_value),
                ),
        )
        .child(
            div()
                .id("ws-formula-cancel")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "ws.formula.cancel"))
                .size(px(28.0))
                .rounded(px(6.0))
                .flex()
                .items_center()
                .justify_center()
                .child(icon("x", 14.0, th.text_tertiary())),
        )
        .child(
            div()
                .id("ws-formula-apply")
                .cursor_pointer()
                .hover(move |s| s.bg(th.accent_soft()))
                .on_click(click_action(dispatch, "ws.cell_formula.apply"))
                .size(px(28.0))
                .rounded(px(6.0))
                .bg(th.accent_soft())
                .border_1()
                .border_color(th.accent_border())
                .flex()
                .items_center()
                .justify_center()
                .child(icon("check", 15.0, th.accent_text())),
        );

    // Column metadata strip.
    let meta = div()
        .h(px(28.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .px(px(16.0))
        .bg(th.bg_panel())
        .child(div().size(px(6.0)).rounded_full().bg(th.accent()))
        .child(one_line(
            w.meta_title.clone(),
            11.0,
            600.0,
            th.text_primary(),
        ))
        .child(one_line(
            w.meta_detail.clone(),
            10.5,
            400.0,
            th.text_tertiary(),
        ))
        .child(div().flex_1())
        .child(icon("corner-down-right", 12.0, th.amber()))
        .child(one_line(w.range_hint.clone(), 10.5, 400.0, th.amber()));

    // Grid.
    let mut header_cells: Vec<AnyElement> = Vec::new();
    let grid_bg = if th.light {
        th.border_subtle()
    } else {
        rgb(0x1C2837)
    };
    let mut header_row: Vec<AnyElement> = Vec::new();
    header_row.push(
        div()
            .w(px(ROW_HEADER_W))
            .h(px(HEADER_H))
            .flex_none()
            .bg(th.bg_column_header())
            .flex()
            .items_center()
            .justify_center()
            .child(icon("table-2", 13.0, th.text_tertiary()))
            .into_any_element(),
    );
    for (index, column) in w.columns.iter().enumerate() {
        let width = column_width(w, index);
        let selected_col = if sel.column_selection {
            if sel.selected_columns.is_empty() {
                index >= sel.col_start as usize && index <= sel.col_end as usize
            } else {
                sel.selected_columns.contains(&(index as u32))
            }
        } else {
            index == sel.active_col as usize
        };
        let bg = if selected_col {
            if th.light {
                th.accent_soft()
            } else {
                rgb(0x16222F)
            }
        } else if th.light {
            th.bg_column_header()
        } else {
            th.bg_column_header()
        };
        let (role_fg, role_bg) = role_color(&column.role, th);
        let name_color = if selected_col {
            th.accent_text()
        } else {
            th.text_primary()
        };
        let role_chip = if column.role == "-" {
            div()
        } else {
            div()
                .size(px(13.0))
                .rounded(px(3.0))
                .bg(role_bg)
                .flex()
                .items_center()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(8.0))
                .font_weight(FontWeight(700.0))
                .text_color(role_fg)
                .child(column.role.clone())
        };
        let letter = column.letter.clone();
        let name = column.name.clone();
        let units = column.units.clone();
        let dispatch_left = dispatch.clone();
        let dispatch_right = dispatch.clone();
        header_row.push(
            div()
                .id(SharedString::from(format!("ws-col-header-{index}")))
                .cursor_pointer()
                .on_click(move |event: &gpui::ClickEvent, window, cx| {
                    let mods = event.modifiers();
                    let mode = if mods.shift {
                        "shift"
                    } else if mods.control || mods.platform {
                        "ctrl"
                    } else {
                        ""
                    };
                    dispatch_left(&format!("ws.col_click:{index}:{mode}"), window, cx);
                    cx.stop_propagation();
                })
                .on_mouse_down(
                    gpui::MouseButton::Right,
                    move |event: &gpui::MouseDownEvent, window, cx| {
                        let scale = gm_ui::ui_scale() as f64;
                        let x = event.position.x.to_f64() / scale;
                        let y = event.position.y.to_f64() / scale;
                        dispatch_right(
                            &format!("ws.context_col:{index}:{x:.0}:{y:.0}"),
                            window,
                            cx,
                        );
                        cx.stop_propagation();
                    },
                )
                .w(px(width))
                .h(px(HEADER_H))
                .flex_none()
                .bg(bg)
                .flex()
                .flex_col()
                .justify_center()
                .px(px(10.0))
                .gap(px(2.0))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(5.0))
                        .h(px(13.0))
                        .child(
                            div()
                                .font_family(FONT_MONO)
                                .text_size(px(8.5))
                                .text_color(th.text_tertiary())
                                .child(letter),
                        )
                        .child(role_chip)
                        .child(div().flex_1().h(px(1.0)).bg(th.border_subtle()))
                        .child(icon(
                            if column.has_formula {
                                "square-function"
                            } else {
                                "hash"
                            },
                            10.0,
                            if column.has_formula {
                                th.text_tertiary()
                            } else {
                                th.text_muted()
                            },
                        )),
                )
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .justify_between()
                        .h(px(15.0))
                        .child(one_line(name, 11.5, 600.0, name_color))
                        .child(one_line(units, 9.5, 400.0, th.text_tertiary())),
                )
                .into_any_element(),
        );
    }
    header_cells.push(
        div()
            .w_full()
            .flex()
            .flex_row()
            .h(px(HEADER_H))
            .children(header_row)
            .into_any_element(),
    );

    // Visible rows.
    let brushed_rows: std::collections::HashSet<u32> = w.brushed_rows.iter().copied().collect();
    let mut row_els: Vec<AnyElement> = Vec::new();
    for row in &w.rows {
        let r = row.index;
        let row_selected = !sel.column_selection && r >= sel.row_start && r <= sel.row_end;
        let row_header_selected = row_selected && sel.row_start == sel.row_end;
        let row_brushed = w.linked
            && (brushed_rows.contains(&r)
                || (!sel.column_selection && r >= sel.row_start && r <= sel.row_end));
        let r_idx = row.index;
        let row_num_color = if row_brushed {
            th.amber()
        } else if row_selected {
            th.accent_text()
        } else {
            th.text_muted()
        };
        let row_num_bg = if row_brushed {
            th.amber_soft()
        } else if row_selected {
            th.bg_selection_row()
        } else {
            th.bg_row_header()
        };
        let dispatch_row_left = dispatch.clone();
        let dispatch_row_right = dispatch.clone();
        let mut cells: Vec<AnyElement> = Vec::new();
        cells.push(
            div()
                .id(SharedString::from(format!("ws-row-{r}")))
                .cursor_pointer()
                .on_click(move |event: &gpui::ClickEvent, window, cx| {
                    let mods = event.modifiers();
                    let mode = if mods.shift {
                        "shift"
                    } else if mods.control || mods.platform {
                        "ctrl"
                    } else {
                        ""
                    };
                    dispatch_row_left(&format!("ws.row_click:{r}:{mode}"), window, cx);
                    cx.stop_propagation();
                })
                .on_mouse_down(
                    gpui::MouseButton::Right,
                    move |event: &gpui::MouseDownEvent, window, cx| {
                        let scale = gm_ui::ui_scale() as f64;
                        let x = event.position.x.to_f64() / scale;
                        let y = event.position.y.to_f64() / scale;
                        dispatch_row_right(
                            &format!("ws.context_row:{r}:{x:.0}:{y:.0}"),
                            window,
                            cx,
                        );
                        cx.stop_propagation();
                    },
                )
                .w(px(ROW_HEADER_W))
                .h(px(23.0))
                .flex_none()
                .bg(row_num_bg)
                .flex()
                .items_center()
                .justify_end()
                .pr(px(8.0))
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .font_weight(FontWeight(if row_header_selected { 600.0 } else { 400.0 }))
                .text_color(row_num_color)
                .child(format!("{r_idx}"))
                .into_any_element(),
        );
        for (c_index, column) in w.columns.iter().enumerate() {
            let width = column_width(w, c_index);
            let in_cols = if sel.column_selection && !sel.selected_columns.is_empty() {
                sel.selected_columns.contains(&(c_index as u32))
            } else {
                c_index >= sel.col_start as usize && c_index <= sel.col_end as usize
            };
            let active = r == sel.active_row && c_index == sel.active_col as usize;
            let tinted = !active && in_cols && (sel.column_selection || row_selected);
            let dispatch_cell_right = dispatch.clone();
            let mut cell = div()
                .id(SharedString::from(format!("ws-cell-{r}-{c_index}")))
                .cursor_pointer()
                .on_click(click_action(dispatch, format!("ws.cell:{r}:{c_index}")))
                .on_mouse_down(
                    gpui::MouseButton::Right,
                    move |event: &gpui::MouseDownEvent, window, cx| {
                        let scale = gm_ui::ui_scale() as f64;
                        let x = event.position.x.to_f64() / scale;
                        let y = event.position.y.to_f64() / scale;
                        dispatch_cell_right(
                            &format!("ws.context_cell:{r}:{c_index}:{x:.0}:{y:.0}"),
                            window,
                            cx,
                        );
                        cx.stop_propagation();
                    },
                )
                .w(px(width))
                .h(px(23.0))
                .flex_none()
                .flex()
                .flex_row()
                .items_center()
                .px(px(8.0))
                .overflow_hidden()
                .font_family(if column.role == "-" {
                    FONT_SANS
                } else {
                    FONT_MONO
                })
                .text_size(px(if column.role == "-" { 10.5 } else { 10.5 }))
                .line_height(px(14.0))
                .whitespace_nowrap();
            if active {
                cell = cell
                    .bg(th.bg_selected_cell())
                    .border(px(1.5))
                    .border_color(th.accent())
                    .font_weight(FontWeight(600.0))
                    .text_color(th.text_primary());
            } else if row_brushed {
                cell = cell
                    .bg(th.amber_soft())
                    .text_color(th.text_primary());
            } else if tinted {
                cell = cell
                    .bg(th.bg_selection_tint())
                    .text_color(th.text_primary());
            } else {
                let bg = if th.light {
                    th.bg_cell()
                } else {
                    rgb(0x0C121B)
                };
                cell = cell.bg(bg);
                if column.role == "-" {
                    cell = cell.text_color(th.text_secondary());
                } else {
                    cell = cell.text_color(if th.light {
                        th.text_secondary()
                    } else {
                        rgb(0xC5D0DD)
                    });
                }
            }
            let text = row.cells.get(c_index).cloned().unwrap_or_default();
            let editing_this = editing_cell == Some((r, c_index as u32));
            if editing_this {
                if let Some(state) = input_state {
                    cell = cell.child(gm_ui::active_input(state, th, true, 10.5));
                } else {
                    cell = cell.child(text);
                }
            } else {
                cell = cell.child(text);
            }
            cells.push(cell.into_any_element());
        }
        row_els.push(
            div()
                .w_full()
                .h(px(ROW_H))
                .flex_none()
                .flex()
                .flex_row()
                .pb(px(1.0))
                .bg(grid_bg)
                .children(cells)
                .into_any_element(),
        );
    }

    let header_strip = div()
        .relative()
        .w_full()
        .h(px(HEADER_H))
        .flex_none()
        .overflow_hidden()
        .bg(grid_bg)
        .child(
            div()
                .absolute()
                .left(px(-scroll_x))
                .top(px(0.0))
                .w_full()
                .h(px(HEADER_H))
                .flex()
                .flex_row()
                .children(header_cells),
        );
    let rows_strip = div()
        .relative()
        .flex_1()
        .w_full()
        .min_h(px(0.0))
        .overflow_hidden()
        .bg(grid_bg)
        .child(
            div()
                .absolute()
                .left(px(-scroll_x))
                .top(px(-scroll_y))
                .w_full()
                .flex()
                .flex_col()
                .children(row_els),
        );
    let content_h = (w.rows.len() as f32 * ROW_H).max(0.0);
    let view_h = view_h.max(40.0);
    let max_scroll = (content_h - view_h).max(0.0);
    let scroll_thumb = if max_scroll > 0.5 && content_h > view_h {
        let track_h = (view_h - 8.0).max(24.0);
        let thumb_h = (view_h / content_h * track_h).clamp(28.0, track_h);
        let progress = (scroll_y / max_scroll).clamp(0.0, 1.0);
        let top = HEADER_H + 4.0 + progress * (track_h - thumb_h);
        Some((top, thumb_h))
    } else {
        None
    };
    let mut grid = div()
        .flex_1()
        .w_full()
        .relative()
        .overflow_hidden()
        .bg(grid_bg)
        .flex()
        .flex_col()
        .child(header_strip)
        .child(rows_strip);
    if let Some((top, thumb_h)) = scroll_thumb {
        grid = grid.child(
            div()
                .absolute()
                .right(px(2.0))
                .top(px(top))
                .w(px(5.0))
                .h(px(thumb_h))
                .rounded(px(3.0))
                .bg(th.scrollbar()),
        );
    }

    // Sheet tabs.
    let tab = |name: &str, active: bool, _extra: Option<&'static str>| -> Div {
        let mut t = div()
            .h(px(32.0))
            .px(px(12.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(7.0))
            .font_family(FONT_SANS)
            .text_size(px(11.5))
            .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
            .text_color(if active {
                th.text_primary()
            } else {
                th.text_secondary()
            });
        if active {
            t = t.bg(th.bg_workspace());
        }
        t.child(icon(
            "table-2",
            13.0,
            if active {
                th.accent_text()
            } else {
                th.text_secondary()
            },
        ))
        .child(name.to_string())
        .child(if active {
            div().size(px(5.0)).rounded_full().bg(th.amber())
        } else {
            div()
        })
        .when(active, |el| {
            el.child(
                div()
                    .id(SharedString::from(format!("ws-tab-close-{name}")))
                    .cursor_pointer()
                    .on_click(click_action(dispatch, "ws.delete_sheet"))
                    .child(icon("x", 10.0, th.text_tertiary())),
            )
        })
    };

    let mut tabs = div()
        .h(px(32.0))
        .w_full()
        .flex_none()
        .flex()
        .flex_row()
        .items_center()
        .bg(th.bg_chrome())
        .border_t_1()
        .border_color(th.border_subtle());
    for (i, name) in w.sheet_names.iter().enumerate() {
        let active = i
            == w.sheet_names
                .iter()
                .position(|s| s == &w.sheet)
                .unwrap_or(0);
        tabs = tabs.child(
            div()
                .id(SharedString::from(format!("ws-tab-{i}")))
                .cursor_pointer()
                .on_click(click_action(dispatch, format!("ws.tab:{i}")))
                .child(tab(name, active, None)),
        );
    }
    tabs = tabs
        .child(
            div()
                .id("ws-tab-add")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "ws.add_sheet"))
                .h(px(32.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(icon("plus", 12.0, th.text_secondary()))
                .child(one_line("Add New sheet", 11.0, 500.0, th.text_secondary())),
        )
        .child(
            div()
                .id("ws-tab-add-book")
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(click_action(dispatch, "ws.add_workbook"))
                .h(px(32.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(icon("book-open", 12.0, th.text_secondary()))
                .child(one_line("New book", 11.0, 500.0, th.text_secondary())),
        )
        .child(div().flex_1())
        .child(
            div()
                .pr(px(14.0))
                .font_family(FONT_MONO)
                .text_size(px(9.5))
                .text_color(th.text_tertiary())
                .child(format!(
                    "Cell {} · {}  |  {} cols × {} rows",
                    w.active_cell, w.formula_value, w.numeric_count, w.total_rows
                )),
        );

    div()
        .flex()
        .flex_col()
        .flex_1()
        .h_full()
        .min_w(px(0.0))
        .bg(th.bg_workspace())
        .child(header)
        .child(formula_bar)
        .child(meta)
        .child(grid)
        .child(tabs)
}

fn metric_tile(metric: &Metric, th: Theme) -> Div {
    div()
        .flex_1()
        .h(px(42.0))
        .rounded(px(6.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .px(px(10.0))
        .flex()
        .flex_col()
        .justify_center()
        .gap(px(2.0))
        .child(micro_small(&metric.label, th.text_tertiary()))
        .child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(12.0))
                .font_weight(FontWeight(600.0))
                .text_color(th.text_primary())
                .child(metric.value.clone()),
        )
}

pub fn render_inspector(w: &Worksheet, th: Theme, dispatch: &ActionDispatch) -> Div {
    render_inspector_with_focus(w, th, dispatch, None, None)
}

pub fn render_inspector_with_focus(
    w: &Worksheet,
    th: Theme,
    dispatch: &ActionDispatch,
    focused_field: Option<&str>,
    input_state: Option<&gpui::Entity<TextInputState>>,
) -> Div {
    let p = &w.column_props;
    let section_label = |label: &'static str| -> Div {
        div()
            .h(px(20.0))
            .flex()
            .items_center()
            .child(micro_small(label, th.text_tertiary()))
    };
    let mut form = div().flex().flex_col().gap(px(5.0));
    form = form
        .child(
            div()
                .flex()
                .flex_row()
                .gap(px(8.0))
                .child(
                    div()
                        .w(px(66.0))
                        .flex_none()
                        .flex()
                        .items_center()
                        .font_family(FONT_SANS)
                        .text_size(px(11.0))
                        .text_color(th.text_secondary())
                        .child("Name"),
                )
                .child(
                    div()
                        .id("ws-col-name")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ws.field:name"))
                        .flex_1()
                        .child(gm_ui::input_box_with_state(
                            p.name.clone(),
                            th,
                            focused_field == Some("name"),
                            false,
                            if focused_field == Some("name") {
                                input_state
                            } else {
                                None
                            },
                        )),
                ),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .child(
                    div()
                        .w(px(66.0))
                        .flex_none()
                        .font_family(FONT_SANS)
                        .text_size(px(11.0))
                        .text_color(th.text_secondary())
                        .child("Type"),
                )
                .child(
                    div()
                        .id("ws-col-type")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ws.col_type_modal"))
                        .flex_1()
                        .child(select_box(
                            {
                                let raw = if p.role.trim().is_empty() {
                                    w.columns
                                        .get(w.selection.active_col as usize)
                                        .map(|c| c.role.clone())
                                        .unwrap_or_else(|| "-".into())
                                } else {
                                    p.role.clone()
                                };
                                let role = raw.trim();
                                if role.is_empty() || role == "Disregard" {
                                    "-".to_string()
                                } else {
                                    role.to_string()
                                }
                            },
                            th,
                        )),
                ),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .child(
                    div()
                        .w(px(66.0))
                        .flex_none()
                        .font_family(FONT_SANS)
                        .text_size(px(11.0))
                        .text_color(th.text_secondary())
                        .child("Units"),
                )
                .child(
                    div()
                        .id("ws-col-units")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ws.field:units"))
                        .flex_1()
                        .child(gm_ui::input_box_with_state(
                            p.units.clone(),
                            th,
                            focused_field == Some("units"),
                            false,
                            if focused_field == Some("units") {
                                input_state
                            } else {
                                None
                            },
                        )),
                ),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .child(
                    div()
                        .w(px(66.0))
                        .flex_none()
                        .font_family(FONT_SANS)
                        .text_size(px(11.0))
                        .text_color(th.text_secondary())
                        .child("Decimals"),
                )
                .child(
                    div()
                        .id("ws-col-decimals")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ws.field:decimals"))
                        .flex_1()
                        .h(px(28.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .flex()
                        .flex_row()
                        .items_center()
                        .justify_between()
                        .px(px(8.0))
                        .child(if focused_field == Some("decimals") {
                            if let Some(state) = input_state {
                                gm_ui::active_input(state, th, true, 11.5).into_any_element()
                            } else {
                                div()
                                    .font_family(FONT_MONO)
                                    .text_size(px(11.5))
                                    .text_color(th.text_primary())
                                    .child(p.decimals.clone())
                                    .into_any_element()
                            }
                        } else {
                            div()
                                .font_family(FONT_MONO)
                                .text_size(px(11.5))
                                .text_color(th.text_primary())
                                .child(p.decimals.clone())
                                .into_any_element()
                        })
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .items_center()
                                .gap(px(4.0))
                                .child(one_line("dp", 10.0, 400.0, th.text_tertiary()))
                                .child(icon("chevrons-up-down", 12.0, th.text_tertiary())),
                        ),
                ),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .child(
                    div()
                        .w(px(66.0))
                        .flex_none()
                        .font_family(FONT_SANS)
                        .text_size(px(11.0))
                        .text_color(th.text_secondary())
                        .child("Comment"),
                )
                .child(
                    div()
                        .id("ws-col-comment")
                        .cursor_pointer()
                        .on_click(click_action(dispatch, "ws.field:comment"))
                        .flex_1()
                        .child(gm_ui::input_box_with_state(
                            p.comment.clone(),
                            th,
                            focused_field == Some("comment"),
                            false,
                            if focused_field == Some("comment") {
                                input_state
                            } else {
                                None
                            },
                        )),
                ),
        );

    let mut summary = div().flex().flex_col().gap(px(5.0));
    for chunk in w.metrics.chunks(2) {
        let mut row = div().flex().flex_row().gap(px(5.0));
        for metric in chunk {
            row = row.child(metric_tile(metric, th));
        }
        if chunk.len() == 1 {
            row = row.child(div().flex_1());
        }
        summary = summary.child(row);
    }

    div()
        .flex()
        .flex_col()
        .w_full()
        .h_full()
        .bg(th.bg_panel())
        .child(
            div()
                .h(px(42.0))
                .flex_none()
                .flex()
                .flex_row()
                .items_center()
                .px(px(14.0))
                .gap(px(8.0))
                .border_b_1()
                .border_color(th.border_subtle())
                .child(icon("sliders-horizontal", 15.0, th.text_secondary()))
                .child(one_line(
                    "Column properties",
                    12.5,
                    600.0,
                    th.text_primary(),
                ))
                .child(
                    div()
                        .h(px(20.0))
                        .px(px(7.0))
                        .flex()
                        .items_center()
                        .rounded(px(5.0))
                        .bg(th.accent_soft())
                        .font_family(FONT_SANS)
                        .text_size(px(10.0))
                        .font_weight(FontWeight(600.0))
                        .text_color(th.accent_text())
                        .child({
                            let letter = w
                                .columns
                                .get(w.selection.active_col as usize)
                                .map(|c| c.letter.clone())
                                .unwrap_or_else(|| "A".into());
                            let name = if p.name.trim().is_empty() {
                                w.columns
                                    .get(w.selection.active_col as usize)
                                    .map(|c| c.name.clone())
                                    .unwrap_or_else(|| "COLUMN".into())
                            } else {
                                p.name.clone()
                            };
                            format!("{} · {}", letter, name.to_uppercase())
                        }),
                )
                .child(div().flex_1())
                .child(
                    div()
                        .id("ws-inspector-close")
                        .cursor_pointer()
                        .hover(move |s| s.bg(th.bg_hover()))
                        .on_click(click_action(dispatch, "ws.inspector.close"))
                        .child(icon("panel-right-close", 15.0, th.text_tertiary())),
                ),
        )
        .child(
            div()
                .id("ws-inspector-scroll")
                .flex_1()
                .min_h(px(0.0))
                .w_full()
                .overflow_y_scroll()
                .child(
                    div()
                        .px(px(14.0))
                        .pt(px(10.0))
                        .flex()
                        .flex_col()
                        .child(section_label("COLUMN"))
                        .child(form)
                        .child(div().h(px(8.0)))
                        .child(section_label("FORMULA"))
                        .child(
                            div()
                                .id("ws-formula-display")
                                .cursor_pointer()
                                .on_click(click_action(dispatch, "ws.col_formula"))
                                .rounded(px(6.0))
                                .border_1()
                                .border_color(th.border_subtle())
                                .bg(th.bg_input())
                                .px(px(10.0))
                                .py(px(6.0))
                                .font_family(FONT_MONO)
                                .text_size(px(9.5))
                                .line_height(px(13.0))
                                .text_color(th.text_secondary())
                                .child(p.formula_display.clone()),
                        )
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .items_center()
                                .gap(px(6.0))
                                .py(px(4.0))
                                .child(icon("sparkles", 12.0, th.text_tertiary()))
                                .child(one_line(
                                    format!(
                                        "Sandboxed NumPy · broadcasts over A1:A{}",
                                        w.total_rows.max(1)
                                    ),
                                    10.0,
                                    400.0,
                                    th.text_tertiary(),
                                )),
                        )
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .gap(px(6.0))
                                .child(
                                    div()
                                        .id("ws-formula-preview")
                                        .cursor_pointer()
                                        .hover(move |s| s.bg(th.bg_hover()))
                                        .on_click(click_action(dispatch, "ws.formula.preview"))
                                        .h(px(28.0))
                                        .px(px(14.0))
                                        .flex()
                                        .items_center()
                                        .gap(px(6.0))
                                        .rounded(px(6.0))
                                        .border_1()
                                        .border_color(th.border_subtle())
                                        .font_family(FONT_SANS)
                                        .text_size(px(11.5))
                                        .font_weight(FontWeight(500.0))
                                        .text_color(th.text_primary())
                                        .child(icon("play", 12.0, th.text_secondary()))
                                        .child("Preview"),
                                )
                                .child(
                                    div()
                                        .id("ws-formula-commit")
                                        .cursor_pointer()
                                        .hover(move |s| s.bg(th.accent_soft()))
                                        .on_click(click_action(dispatch, "ws.formula.apply"))
                                        .h(px(28.0))
                                        .px(px(14.0))
                                        .flex()
                                        .items_center()
                                        .gap(px(6.0))
                                        .rounded(px(6.0))
                                        .bg(th.accent_soft())
                                        .border_1()
                                        .border_color(th.accent_border())
                                        .font_family(FONT_SANS)
                                        .text_size(px(11.5))
                                        .font_weight(FontWeight(600.0))
                                        .text_color(th.accent_text())
                                        .child(icon("check", 13.0, th.accent_text()))
                                        .child("Apply formula"),
                                ),
                        )
                        .child(div().h(px(10.0)))
                        .child(section_label("FILL VALUES"))
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .gap(px(6.0))
                                .child(fill_box(
                                    "Start",
                                    &p.fill_start,
                                    th,
                                    dispatch,
                                    "ws.field:fill_start",
                                    focused_field == Some("fill_start"),
                                    input_state,
                                ))
                                .child(fill_box(
                                    "Stop",
                                    &p.fill_stop,
                                    th,
                                    dispatch,
                                    "ws.field:fill_stop",
                                    focused_field == Some("fill_stop"),
                                    input_state,
                                ))
                                .child(fill_box(
                                    "Step",
                                    &p.fill_step,
                                    th,
                                    dispatch,
                                    "ws.field:fill_step",
                                    focused_field == Some("fill_step"),
                                    input_state,
                                )),
                        )
                        .child(
                            div()
                                .pt(px(4.0))
                                .font_family(FONT_SANS)
                                .text_size(px(9.5))
                                .text_color(th.text_tertiary())
                                .child(p.fill_preview.clone()),
                        )
                        .child(
                            div()
                                .id("ws-fill-column")
                                .cursor_pointer()
                                .hover(move |s| s.bg(th.bg_hover()))
                                .on_click(click_action(dispatch, "ws.fill"))
                                .mt(px(6.0))
                                .h(px(28.0))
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
                                .child(icon("paint-bucket", 13.0, th.text_secondary()))
                                .child("Fill column"),
                        )
                        .child(div().h(px(10.0)))
                        .child(section_label("COLUMN ACTIONS"))
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .gap(px(6.0))
                                .child(panel_action(
                                    "arrow-left",
                                    "Insert left",
                                    th,
                                    dispatch,
                                    "ws.insert_col",
                                ))
                                .child(panel_action(
                                    "arrow-right",
                                    "Insert right",
                                    th,
                                    dispatch,
                                    "ws.insert_col_right",
                                )),
                        )
                        .child(div().h(px(6.0)))
                        .child(
                            div()
                                .flex()
                                .flex_row()
                                .gap(px(6.0))
                                .child(panel_action(
                                    "move",
                                    "Move left",
                                    th,
                                    dispatch,
                                    "ws.move_col_left",
                                ))
                                .child(panel_action(
                                    "move",
                                    "Move right",
                                    th,
                                    dispatch,
                                    "ws.move_col_right",
                                )),
                        )
                        .child(div().h(px(6.0)))
                        .child(
                            div()
                                .id("ws-delete-column")
                                .cursor_pointer()
                                .hover(move |s| s.bg(th.danger_soft()))
                                .on_click(click_action(dispatch, "ws.delete_col"))
                                .h(px(28.0))
                                .w_full()
                                .rounded(px(6.0))
                                .bg(th.danger_soft())
                                .border_1()
                                .border_color(th.danger())
                                .flex()
                                .items_center()
                                .justify_center()
                                .gap(px(6.0))
                                .font_family(FONT_SANS)
                                .text_size(px(11.5))
                                .font_weight(FontWeight(500.0))
                                .text_color(th.danger())
                                .child(icon("trash-2", 13.0, th.danger()))
                                .child("Delete column"),
                        )
                        .child(div().h(px(10.0)))
                        .child(section_label("SUMMARY"))
                        .child(summary),
                ),
        )
}

fn fill_box(
    label: &'static str,
    value: &str,
    th: Theme,
    dispatch: &ActionDispatch,
    action: &'static str,
    focused: bool,
    input_state: Option<&gpui::Entity<TextInputState>>,
) -> Stateful<Div> {
    div()
        .id(SharedString::from(format!("fill-{action}")))
        .cursor_pointer()
        .on_click(click_action(dispatch, action))
        .flex_1()
        .h(px(38.0))
        .rounded(px(6.0))
        .border_1()
        .border_color(if focused {
            th.accent()
        } else {
            th.border_subtle()
        })
        .bg(th.bg_input())
        .px(px(8.0))
        .flex()
        .flex_col()
        .justify_center()
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(9.0))
                .text_color(th.text_tertiary())
                .child(label),
        )
        .child(if focused {
            if let Some(state) = input_state {
                gm_ui::active_input(state, th, true, 10.0).into_any_element()
            } else {
                div()
                    .font_family(FONT_MONO)
                    .text_size(px(10.0))
                    .text_color(th.text_primary())
                    .child(value.to_string())
                    .into_any_element()
            }
        } else {
            div()
                .font_family(FONT_MONO)
                .text_size(px(10.0))
                .text_color(th.text_primary())
                .child(value.to_string())
                .into_any_element()
        })
}

fn panel_action(
    icon_name: &'static str,
    label: &'static str,
    th: Theme,
    dispatch: &ActionDispatch,
    action: &'static str,
) -> Stateful<Div> {
    div()
        .id(SharedString::from(format!("panel-{action}")))
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .on_click(click_action(dispatch, action))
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
        .child(icon(icon_name, 12.0, th.text_secondary()))
        .child(label)
}
