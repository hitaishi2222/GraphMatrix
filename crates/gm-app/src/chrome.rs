//! Window chrome: menu bar, context toolbar, navigation sidebar, workspace
//! composition and status bar.

use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, ClickEvent, Div, FontWeight, IntoElement, ParentElement, SharedString, Stateful,
    Styled, Window, div,
};

use gm_ui::{
    BadgeTone, ButtonKind, FONT_MONO, FONT_SANS, Theme, badge, button, icon, kbd, micro,
    micro_small, one_line, vline,
};

use crate::{Act, GraphMatrixApp, MenuId, Tool, Workspace};

pub(crate) fn on(
    cx: &mut gpui::Context<GraphMatrixApp>,
    act: Act,
) -> impl Fn(&ClickEvent, &mut Window, &mut gpui::App) + 'static {
    cx.listener(
        move |this: &mut GraphMatrixApp, _: &ClickEvent, window, cx| {
            this.apply_with_window(act, window, cx);
            cx.stop_propagation();
        },
    )
}

pub(crate) fn on_ui(
    cx: &mut gpui::Context<GraphMatrixApp>,
    action: impl Into<String>,
) -> impl Fn(&ClickEvent, &mut Window, &mut gpui::App) + 'static {
    let action = action.into();
    cx.listener(
        move |this: &mut GraphMatrixApp, _: &ClickEvent, window, cx| {
            this.handle_ui_action(&action, window, cx);
            cx.stop_propagation();
        },
    )
}

pub(crate) fn on_ui_at(
    cx: &mut gpui::Context<GraphMatrixApp>,
    action: impl Into<String>,
) -> impl Fn(&ClickEvent, &mut Window, &mut gpui::App) + 'static {
    let action = action.into();
    cx.listener(
        move |this: &mut GraphMatrixApp, event: &ClickEvent, window, cx| {
            let pos = event.position();
            let scale = gm_ui::ui_scale();
            let x = pos.x.to_f64() as f32 / scale;
            let y = pos.y.to_f64() as f32 / scale;
            this.handle_ui_action_at(&action, Some((x, y)), window, cx);
            cx.stop_propagation();
        },
    )
}

pub(crate) fn icon_btn(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: impl Into<SharedString>,
    icon_name: &'static str,
    th: Theme,
    act: Act,
    enabled: bool,
) -> Stateful<Div> {
    let color = if enabled {
        th.text_secondary()
    } else {
        th.text_muted()
    };
    div()
        .id(id.into())
        .flex()
        .items_center()
        .justify_center()
        .size(px(28.0))
        .rounded(px(6.0))
        .flex_none()
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .on_click(on(cx, act))
        .child(icon(icon_name, 15.0, color))
}

pub(crate) fn tool_btn(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: impl Into<SharedString>,
    label: impl Into<SharedString>,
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
    pub(crate) fn menu_width(menu: MenuId) -> f32 {
        match menu {
            MenuId::File => 40.0,
            MenuId::Edit => 41.0,
            MenuId::Data => 46.0,
            MenuId::Graph => 55.0,
            MenuId::Analyze => 67.0,
            MenuId::Export => 58.0,
            MenuId::View => 48.0,
            MenuId::Tools => 51.0,
            MenuId::Help => 46.0,
        }
    }

    pub(crate) fn render_menu_bar(&self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let brand = div()
            .w(px(146.0))
            .h_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .pl(px(14.0))
            .gap(px(8.0))
            .child(
                div()
                    .size(px(22.0))
                    .rounded(px(6.0))
                    .bg(th.accent_soft())
                    .border_1()
                    .border_color(th.accent_border())
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(icon("chart-spline", 13.0, th.accent_text())),
            )
            .child(one_line("GraphMatrix", 13.5, 700.0, th.text_primary()));

        let mut menus = div().h_full().flex().flex_row().items_center();
        for menu in [
            MenuId::File,
            MenuId::Edit,
            MenuId::Data,
            MenuId::Graph,
            MenuId::Analyze,
            MenuId::Export,
            MenuId::View,
            MenuId::Tools,
            MenuId::Help,
        ] {
            let active = self.open_menu == Some(menu);
            let (fg, bg) = if active {
                (th.accent_text(), Some(th.accent_soft()))
            } else {
                (th.text_primary(), None)
            };
            let mut item = div()
                .id(SharedString::from(format!("menubar-{:?}", menu)))
                .w(px(Self::menu_width(menu)))
                .h(px(28.0))
                .rounded(px(5.0))
                .flex()
                .items_center()
                .justify_center()
                .cursor_pointer()
                .font_family(FONT_SANS)
                .text_size(px(12.5))
                .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
                .text_color(fg)
                .on_click(on(cx, Act::ToggleMenu(menu)))
                .child(menu.label());
            if let Some(bg) = bg {
                item = item.bg(bg);
            }
            menus = menus.child(item);
        }

        let search_pill = div()
            .id("command-palette-trigger")
            .w(px(196.0))
            .h(px(28.0))
            .rounded(px(6.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_input())
            .flex()
            .flex_row()
            .items_center()
            .gap(px(6.0))
            .pl(px(8.0))
            .pr(px(4.0))
            .cursor_pointer()
            .on_click(on(cx, Act::ShowCommandPalette))
            .child(icon("search", 13.0, th.text_tertiary()))
            .child(
                div()
                    .flex_1()
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .text_color(th.text_tertiary())
                    .child("Search commands…"),
            )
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
                    .child("⌘K"),
            );

        let mut right = div()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(2.0))
            .pr(px(12.0))
            .child(search_pill)
            .child(div().w(px(6.0)))
            .child(icon_btn(
                cx,
                "help-window",
                "circle-help",
                th,
                Act::ToggleMenu(MenuId::Help),
                true,
            ));
        for (id, name, act) in [
            ("win-min", "minus", Act::MinimizeWindow),
            ("win-max", "square", Act::MaximizeWindow),
            ("win-close", "x", Act::CloseWindow),
        ] {
            right = right.child(icon_btn(cx, id, name, th, act, true));
        }

        div()
            .h(px(40.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .bg(th.bg_chrome())
            .border_b_1()
            .border_color(th.border_subtle())
            .child(brand)
            .child(menus)
            .child(div().flex_1())
            .child(right)
    }

    fn render_figure_toolbar(&self, cx: &mut gpui::Context<Self>, th: Theme) -> Vec<AnyElement> {
        let mut items: Vec<AnyElement> = vec![
            icon_btn(cx, "fig-save", "save", th, Act::SaveProject, true).into_any_element(),
            icon_btn(cx, "fig-undo", "undo-2", th, Act::Undo, true).into_any_element(),
            icon_btn(cx, "fig-redo", "redo-2", th, Act::Redo, true).into_any_element(),
            vline(20.0, th.border_subtle()).into_any_element(),
        ];
        for (tool, label, icon_name) in [
            (Tool::Select, "Select", "mouse-pointer-2"),
            (Tool::Pan, "Pan", "hand"),
            (Tool::Text, "Text", "type"),
            (Tool::Range, "Range", "scan-line"),
        ] {
            let active = self.active_tool == tool;
            items.push(
                tool_btn(
                    cx,
                    format!("fig-tool-{}", label),
                    label,
                    Some(icon_name),
                    if active {
                        ButtonKind::Active
                    } else {
                        ButtonKind::Ghost
                    },
                    th,
                    Act::Tool(tool),
                )
                .into_any_element(),
            );
        }
        items.push(vline(20.0, th.border_subtle()).into_any_element());
        items.push(
            tool_btn(
                cx,
                "fig-add-plot",
                "Add plot",
                Some("plus"),
                ButtonKind::Filled,
                th,
                Act::AddPlot,
            )
            .into_any_element(),
        );
        items.push(
            tool_btn(
                cx,
                "fig-add-layer",
                "Add layer",
                Some("layers"),
                ButtonKind::Ghost,
                th,
                Act::AddLayer,
            )
            .into_any_element(),
        );
        items.push(
            tool_btn(
                cx,
                "fig-annotate",
                "Annotate",
                Some("pen-line"),
                ButtonKind::Ghost,
                th,
                Act::AddAnnotation,
            )
            .into_any_element(),
        );
        items.push(
            tool_btn(
                cx,
                "fig-hline",
                "H-Line",
                Some("minus"),
                ButtonKind::Ghost,
                th,
                Act::AddHLine,
            )
            .into_any_element(),
        );
        items.push(
            tool_btn(
                cx,
                "fig-vline",
                "V-Line",
                Some("move-vertical"),
                ButtonKind::Ghost,
                th,
                Act::AddVLine,
            )
            .into_any_element(),
        );
        items.push(vline(20.0, th.border_subtle()).into_any_element());
        // Zoom control cluster.
        let zoom_cluster = div()
            .h(px(28.0))
            .rounded(px(6.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_input())
            .flex()
            .flex_row()
            .items_center()
            .flex_none()
            .child(
                div()
                    .id("fig-zoom-out")
                    .size(px(24.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .on_click(on(cx, Act::ZoomOut))
                    .child(icon("minus", 13.0, th.text_secondary())),
            )
            .child(
                div()
                    .w(px(42.0))
                    .flex()
                    .justify_center()
                    .font_family(FONT_MONO)
                    .text_size(px(10.5))
                    .text_color(th.text_primary())
                    .child(format!("{}%", self.display_zoom_percent())),
            )
            .child(
                div()
                    .id("fig-zoom-in")
                    .size(px(24.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .on_click(on(cx, Act::ZoomIn))
                    .child(icon("plus", 13.0, th.text_secondary())),
            )
            .child(div().w(px(1.0)).h(px(14.0)).bg(th.border_subtle()))
            .child(
                div()
                    .id("fig-zoom-fit")
                    .w(px(27.0))
                    .h(px(24.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .font_weight(FontWeight(500.0))
                    .text_color(th.text_secondary())
                    .on_click(on(cx, Act::ZoomFit))
                    .child("Fit"),
            );
        items.push(zoom_cluster.into_any_element());
        items.push(vline(20.0, th.border_subtle()).into_any_element());
        items.push(
            tool_btn(
                cx,
                "fig-grid",
                "Grid",
                Some("grid-3x3"),
                if self.active_figure().show_grid {
                    ButtonKind::Active
                } else {
                    ButtonKind::Ghost
                },
                th,
                Act::TogglePlotGrid,
            )
            .into_any_element(),
        );
        items.push(
            tool_btn(
                cx,
                "fig-bg-grid",
                "Bg grid",
                Some("layout-grid"),
                if self.show_bg_grid {
                    ButtonKind::Active
                } else {
                    ButtonKind::Ghost
                },
                th,
                Act::ToggleBackgroundGrid,
            )
            .into_any_element(),
        );
        items.push(
            tool_btn(
                cx,
                "fig-readout",
                "Readout",
                Some("crosshair"),
                if self.show_readout {
                    ButtonKind::Active
                } else {
                    ButtonKind::Ghost
                },
                th,
                Act::ToggleReadout,
            )
            .into_any_element(),
        );
        items.push(vline(20.0, th.border_subtle()).into_any_element());
        items.push(
            tool_btn(
                cx,
                "fig-zen",
                "Zen",
                Some("maximize"),
                ButtonKind::Ghost,
                th,
                Act::ToggleZen,
            )
            .into_any_element(),
        );
        items
    }

    pub(crate) fn render_toolbar(&self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let mut items: Vec<AnyElement> = Vec::new();
        match self.workspace {
            Workspace::Figure => {
                items = self.render_figure_toolbar(cx, th);
            }
            Workspace::Worksheet => {
                items.push(
                    icon_btn(cx, "ws-save", "save", th, Act::SaveProject, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "ws-undo", "undo-2", th, Act::Undo, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "ws-redo", "redo-2", th, Act::Redo, true).into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                for (id, label, icon_name, act) in [
                    ("ws-add-row", "Add row", "plus", Act::WorksheetAddRow),
                    (
                        "ws-add-col",
                        "Add column",
                        "columns-3",
                        Act::WorksheetAddColumn,
                    ),
                    (
                        "ws-insert-row",
                        "Insert row",
                        "rows-3",
                        Act::WorksheetInsertRow,
                    ),
                    ("ws-delete", "Delete", "trash-2", Act::WorksheetDeleteRow),
                ] {
                    items.push(
                        tool_btn(cx, id, label, Some(icon_name), ButtonKind::Ghost, th, act)
                            .into_any_element(),
                    );
                }
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "ws-fill",
                        "Fill column",
                        Some("paint-bucket"),
                        ButtonKind::Ghost,
                        th,
                        Act::WorksheetFillColumn,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "ws-formula",
                        "Formula",
                        Some("square-function"),
                        ButtonKind::Ghost,
                        th,
                        Act::WorksheetFormulaFocus,
                    )
                    .into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "ws-plot",
                        "Plot selected",
                        Some("chart-spline"),
                        ButtonKind::Filled,
                        th,
                        Act::WorksheetPlotSelected,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "ws-csv",
                        "Export CSV",
                        Some("download"),
                        ButtonKind::Ghost,
                        th,
                        Act::ExportCsv,
                    )
                    .into_any_element(),
                );
            }
            Workspace::Explorer => {
                items.push(
                    icon_btn(cx, "exp-save", "save", th, Act::SaveProject, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "exp-undo", "undo-2", th, Act::Undo, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "exp-redo", "redo-2", th, Act::Redo, true).into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "exp-workbook",
                        "New workbook",
                        Some("folder-plus"),
                        ButtonKind::Ghost,
                        th,
                        Act::AddWorkbook,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "exp-sheet",
                        "New sheet",
                        Some("table-2"),
                        ButtonKind::Ghost,
                        th,
                        Act::AddSheet,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "exp-graph",
                        "New graph",
                        Some("chart-spline"),
                        ButtonKind::Filled,
                        th,
                        Act::NewGraph,
                    )
                    .into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "exp-sample",
                        "Sample data",
                        Some("sparkles"),
                        ButtonKind::Ghost,
                        th,
                        Act::AddSampleData,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "exp-import",
                        "Import",
                        Some("upload"),
                        ButtonKind::Ghost,
                        th,
                        Act::ImportData,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "exp-export",
                        "Export",
                        Some("download"),
                        ButtonKind::Ghost,
                        th,
                        Act::OpenExport,
                    )
                    .into_any_element(),
                );
                items.push(div().flex_1().into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "exp-versions",
                        "Versions",
                        Some("history"),
                        ButtonKind::Ghost,
                        th,
                        Act::Workspace(Workspace::Timeline),
                    )
                    .into_any_element(),
                );
            }
            Workspace::Analysis => {
                items.push(
                    icon_btn(cx, "ana-save", "save", th, Act::SaveProject, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "ana-undo", "undo-2", th, Act::Undo, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "ana-redo", "redo-2", th, Act::Redo, true).into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "ana-methods",
                        "Methods",
                        Some("book-open"),
                        ButtonKind::Ghost,
                        th,
                        Act::AnalysisMethods,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "ana-digitize",
                        "Digitize",
                        Some("scan-line"),
                        ButtonKind::Ghost,
                        th,
                        Act::AnalysisDigitize,
                    )
                    .into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "ana-batch",
                        "Batch analysis",
                        Some("list-restart"),
                        ButtonKind::Ghost,
                        th,
                        Act::AnalysisBatch,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "ana-log",
                        "Results log",
                        Some("history"),
                        ButtonKind::Ghost,
                        th,
                        Act::ShowResultsLog,
                    )
                    .into_any_element(),
                );
                items.push(div().flex_1().into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "ana-export",
                        "Export results",
                        Some("download"),
                        ButtonKind::Ghost,
                        th,
                        Act::AnalysisExportResults,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "ana-bar-annotate",
                        "Annotate on graph",
                        Some("type"),
                        ButtonKind::Ghost,
                        th,
                        Act::AnalysisAnnotate,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "ana-bar-plot",
                        "Plot on active graph",
                        Some("chart-spline"),
                        ButtonKind::Filled,
                        th,
                        Act::AnalysisPlot,
                    )
                    .into_any_element(),
                );
            }
            Workspace::Console => {
                items.push(
                    icon_btn(cx, "con-save", "save", th, Act::SaveProject, true).into_any_element(),
                );
                items.push(
                    icon_btn(
                        cx,
                        "con-folder",
                        "folder-open",
                        th,
                        Act::ConsoleOpenFolder,
                        true,
                    )
                    .into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "con-run",
                        "Run script",
                        Some("play"),
                        ButtonKind::Filled,
                        th,
                        Act::ConsoleRun,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "con-stop",
                        "Stop",
                        Some("square"),
                        ButtonKind::Ghost,
                        th,
                        Act::ConsoleStop,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "con-clear",
                        "Clear",
                        Some("eraser"),
                        ButtonKind::Ghost,
                        th,
                        Act::ClearConsole,
                    )
                    .into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    div()
                        .id("con-record")
                        .h(px(28.0))
                        .px(px(10.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .flex_none()
                        .cursor_pointer()
                        .on_click(on(cx, Act::RecordMacro))
                        .child(icon("circle-dot", 14.0, th.amber()))
                        .child(one_line("Record macro", 11.5, 500.0, th.text_secondary()))
                        .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "con-save-macro",
                        "Save macro",
                        Some("bookmark"),
                        ButtonKind::Ghost,
                        th,
                        Act::ConsoleSaveMacro,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "con-run-macro",
                        "Run macro",
                        Some("circle-play"),
                        ButtonKind::Ghost,
                        th,
                        Act::ConsoleRunMacro,
                    )
                    .into_any_element(),
                );
                items.push(div().flex_1().into_any_element());
                items.push(
                    div()
                        .h(px(24.0))
                        .px(px(8.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .flex_none()
                        .child(icon("square-terminal", 12.0, th.text_tertiary()))
                        .child(one_line(
                            self.snapshot.console.session.interpreter.clone(),
                            10.0,
                            400.0,
                            th.text_secondary(),
                        ))
                        .into_any_element(),
                );
            }
            Workspace::Timeline => {
                items.push(
                    icon_btn(cx, "tl-save", "save", th, Act::SaveProject, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "tl-undo", "undo-2", th, Act::Undo, true).into_any_element(),
                );
                items.push(
                    icon_btn(cx, "tl-redo", "redo-2", th, Act::Redo, true).into_any_element(),
                );
                items.push(vline(20.0, th.border_subtle()).into_any_element());
                items.push(
                    tool_btn(
                        cx,
                        "tl-restore",
                        "Restore step",
                        Some("rotate-ccw"),
                        ButtonKind::Ghost,
                        th,
                        Act::TimelineRestore,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "tl-create",
                        "Create version",
                        Some("bookmark"),
                        ButtonKind::Filled,
                        th,
                        Act::TimelineCreateVersion,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "tl-copy",
                        "Copy snippet",
                        Some("copy"),
                        ButtonKind::Ghost,
                        th,
                        Act::TimelineCopySnippet,
                    )
                    .into_any_element(),
                );
                items.push(
                    tool_btn(
                        cx,
                        "tl-compare",
                        "Compare",
                        Some("split"),
                        ButtonKind::Ghost,
                        th,
                        Act::TimelineCompare,
                    )
                    .into_any_element(),
                );
                items.push(div().flex_1().into_any_element());
                items.push(
                    div()
                        .id("tl-branch-picker")
                        .h(px(28.0))
                        .px(px(8.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(6.0))
                        .flex_none()
                        .cursor_pointer()
                        .on_click(on_ui(cx, "tl.branch"))
                        .child(icon("git-branch", 13.0, th.text_secondary()))
                        .child(one_line(
                            self.snapshot.timeline.branch.clone(),
                            11.5,
                            500.0,
                            th.text_primary(),
                        ))
                        .child(icon("chevron-down", 12.0, th.text_tertiary()))
                        .into_any_element(),
                );
            }
        }

        // Right-hand tail: Properties toggle (Figure/Worksheet/Explorer) + Commands.
        if matches!(
            self.workspace,
            Workspace::Figure | Workspace::Worksheet | Workspace::Explorer
        ) {
            items.push(div().flex_1().into_any_element());
            items.push(
                tool_btn(
                    cx,
                    "fig-properties",
                    "Properties",
                    Some(if self.inspector_open {
                        "panel-right-close"
                    } else {
                        "panel-right-open"
                    }),
                    if self.inspector_open {
                        ButtonKind::Active
                    } else {
                        ButtonKind::Ghost
                    },
                    th,
                    Act::ToggleInspector,
                )
                .into_any_element(),
            );
        } else if matches!(self.workspace, Workspace::Console | Workspace::Timeline) {
            items.push(div().flex_1().into_any_element());
        }
        if !(self.workspace == Workspace::Analysis) {
            items.push(
                tool_btn(
                    cx,
                    "tb-commands",
                    "Commands",
                    Some("command"),
                    ButtonKind::Ghost,
                    th,
                    Act::ShowCommandPalette,
                )
                .into_any_element(),
            );
        }

        div()
            .h(px(46.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(6.0))
            .px(px(12.0))
            .bg(th.bg_chrome())
            .border_b_1()
            .border_color(th.border_subtle())
            .children(items)
    }

    pub(crate) fn render_welcome_page(&self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let mut col = div()
            .w(px(720.0))
            .flex()
            .flex_col()
            .gap(px(14.0))
            .pt(px(56.0))
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap(px(6.0))
                    .child(one_line("GraphMatrix", 28.0, 700.0, th.text_primary()))
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(12.5))
                            .line_height(px(18.0))
                            .text_color(th.text_secondary())
                            .child(
                                "Scientific data analysis and graphing. Start with a data file, a sample dataset, or an empty graph.",
                            ),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .items_center()
                    .gap(px(8.0))
                    .pt(px(4.0))
                    .child(
                        button("welcome-import", "Import Data…", Some("upload"), ButtonKind::Filled, th)
                            .on_click(on(cx, Act::ImportData)),
                    )
                    .child(
                        button("welcome-sample", "Add Sample Data", Some("sparkles"), ButtonKind::Outline, th)
                            .on_click(on(cx, Act::AddSampleData)),
                    )
                    .child(
                        button("welcome-graph", "Add Graph", Some("chart-spline"), ButtonKind::Outline, th)
                            .on_click(on(cx, Act::NewGraph)),
                    )
                    .child(
                        button("welcome-open", "Open Project…", Some("folder-open"), ButtonKind::Outline, th)
                            .on_click(on(cx, Act::OpenProject)),
                    )
                    .child(
                        button("welcome-palette", "Command Palette…", Some("command"), ButtonKind::Ghost, th)
                            .on_click(on(cx, Act::ShowCommandPalette)),
                    ),
            );

        if !self.recent_projects.is_empty() {
            col =
                col.child(
                    div()
                        .flex()
                        .flex_col()
                        .gap(px(6.0))
                        .pt(px(14.0))
                        .child(micro("RECENT PROJECTS", th.text_tertiary()))
                        .children(self.recent_projects.iter().take(5).enumerate().map(
                            |(i, path)| {
                                let name = std::path::Path::new(path)
                                    .file_name()
                                    .and_then(|n| n.to_str())
                                    .unwrap_or(path.as_str())
                                    .to_string();
                                let path_clone = path.clone();
                                div()
                                    .id(SharedString::from(format!("welcome-recent-{i}")))
                                    .cursor_pointer()
                                    .hover(move |s| s.bg(th.bg_hover()))
                                    .on_click(on(cx, Act::OpenRecent(i)))
                                    .h(px(34.0))
                                    .px(px(10.0))
                                    .rounded(px(6.0))
                                    .border_1()
                                    .border_color(th.border_subtle())
                                    .bg(th.bg_card())
                                    .flex()
                                    .flex_row()
                                    .items_center()
                                    .gap(px(8.0))
                                    .child(icon("chart-spline", 14.0, th.accent_text()))
                                    .child(
                                        div()
                                            .flex_1()
                                            .min_w(px(0.0))
                                            .font_family(FONT_SANS)
                                            .text_size(px(12.0))
                                            .font_weight(FontWeight(600.0))
                                            .text_color(th.text_primary())
                                            .whitespace_nowrap()
                                            .overflow_hidden()
                                            .child(name),
                                    )
                                    .child(
                                        div()
                                            .font_family(FONT_MONO)
                                            .text_size(px(9.5))
                                            .text_color(th.text_tertiary())
                                            .child(path_clone),
                                    )
                                    .into_any_element()
                            },
                        )),
                );
        }

        let shortcuts = [
            ("Ctrl+N", "New project"),
            ("Ctrl+O", "Open project"),
            ("Ctrl+S", "Save project"),
            ("Ctrl+Z", "Undo"),
            ("Ctrl+Shift+P", "Command palette"),
            ("F1", "All shortcuts"),
            ("F2", "Rename"),
            ("Ctrl+Alt+N / C", "Add row / column"),
        ];
        let mut shortcut_rows: Vec<AnyElement> = Vec::new();
        for chunk in shortcuts.chunks(2) {
            let mut row = div().flex().flex_row().items_center().gap(px(24.0));
            for (key, desc) in chunk {
                row = row.child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(8.0))
                        .w(px(300.0))
                        .child(kbd(key, th))
                        .child(one_line(*desc, 11.0, 400.0, th.text_secondary())),
                );
            }
            shortcut_rows.push(row.into_any_element());
        }
        col = col.child(
            div()
                .flex()
                .flex_col()
                .gap(px(7.0))
                .pt(px(14.0))
                .child(micro("SHORTCUTS", th.text_tertiary()))
                .children(shortcut_rows),
        );
        col = col.child(
            div()
                .pt(px(8.0))
                .font_family(FONT_SANS)
                .text_size(px(10.5))
                .text_color(th.text_tertiary())
                .child("New projects start with Book1 / Sheet1 and blank X and Y columns — type data directly or import a file."),
        );

        div()
            .flex_1()
            .min_w(px(0.0))
            .h_full()
            .overflow_hidden()
            .bg(th.bg_base())
            .flex()
            .justify_center()
            .child(col)
    }

    fn render_sidebar(&self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let project = &self.snapshot.project;

        let switcher = div()
            .id("project-switcher")
            .cursor_pointer()
            .on_click(on(cx, Act::ToggleProjectSwitcher))
            .mx(px(10.0))
            .mt(px(10.0))
            .h(px(50.0))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_card())
            .px(px(10.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(9.0))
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
                    .child(icon("chart-spline", 15.0, th.accent_text())),
            )
            .child(
                div()
                    .flex_1()
                    .min_w(px(0.0))
                    .flex()
                    .flex_col()
                    .gap(px(1.0))
                    .child(one_line(
                        project.name.clone(),
                        12.5,
                        600.0,
                        th.text_primary(),
                    ))
                    .child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .whitespace_nowrap()
                            .overflow_hidden()
                            .child(project.file_name.clone()),
                    ),
            )
            .child(icon("chevrons-up-down", 13.0, th.text_tertiary()));

        let mut nav = div().px(px(8.0)).flex().flex_col().gap(px(2.0));
        for ws in Workspace::ALL {
            let active = self.workspace == ws;
            let (fg, weight, num_color) = if active {
                (th.text_primary(), 600.0, th.accent_text())
            } else {
                (th.text_secondary(), 500.0, th.text_muted())
            };
            let mut row = div()
                .id(SharedString::from(format!("nav-{}", ws.label())))
                .h(px(34.0))
                .w_full()
                .rounded(px(7.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(10.0))
                .px(px(10.0))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(on(cx, Act::Workspace(ws)))
                .child(icon(
                    ws.icon(),
                    15.0,
                    if active {
                        th.accent_text()
                    } else {
                        th.text_secondary()
                    },
                ))
                .child(
                    div()
                        .flex_1()
                        .font_family(FONT_SANS)
                        .text_size(px(12.5))
                        .font_weight(FontWeight(weight))
                        .text_color(fg)
                        .child(ws.label()),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(9.5))
                        .text_color(num_color)
                        .child(format!("{}", ws.number())),
                );
            if active {
                row = row
                    .bg(th.accent_soft())
                    .border_1()
                    .border_color(th.accent_border());
            }
            nav = nav.child(row);
        }

        let divider = div()
            .h(px(25.0))
            .flex()
            .items_center()
            .px(px(16.0))
            .child(div().h(px(1.0)).w_full().bg(th.border_subtle()));

        let project_label = div()
            .h(px(28.0))
            .px(px(16.0))
            .flex()
            .flex_row()
            .items_center()
            .justify_between()
            .child(micro("PROJECT", th.text_tertiary()))
            .child(
                div()
                    .id("project-add-workbook")
                    .cursor_pointer()
                    .on_click(on(cx, Act::AddWorkbook))
                    .child(icon("plus", 13.0, th.text_tertiary())),
            );

        let graphs_label = div()
            .h(px(24.0))
            .px(px(16.0))
            .flex()
            .items_center()
            .child(micro_small("GRAPHS", th.text_muted()));
        let mut graphs = div().px(px(8.0)).flex().flex_col().gap(px(1.0));
        for (i, g) in project.graphs.iter().enumerate() {
            let active = i == self.active_tab;
            let display_name = self.graph_sidebar_label(i);
            let mut row = div()
                .id(SharedString::from(format!("graph-{}", i)))
                .h(px(30.0))
                .w_full()
                .rounded(px(6.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .px(px(8.0))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(on(cx, Act::OpenGraph(i)))
                .on_mouse_down(
                    gpui::MouseButton::Right,
                    cx.listener(move |this, event: &gpui::MouseDownEvent, _window, cx| {
                        let scale = gm_ui::ui_scale();
                        let x = event.position.x.to_f64() as f32 / scale;
                        let y = event.position.y.to_f64() as f32 / scale;
                        this.open_sidebar_graph_context(i, x, y, cx);
                        cx.stop_propagation();
                    }),
                )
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
                        .flex_1()
                        .font_family(FONT_SANS)
                        .text_size(px(12.0))
                        .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
                        .text_color(if active {
                            th.text_primary()
                        } else {
                            th.text_secondary()
                        })
                        .whitespace_nowrap()
                        .overflow_hidden()
                        .child(display_name),
                )
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .whitespace_nowrap()
                        .child(format!("{} plots", g.plots)),
                );
            if active {
                row = row
                    .bg(th.bg_elevated())
                    .border_1()
                    .border_color(th.border_subtle());
            }
            graphs = graphs.child(row);
        }
        if project.graphs.is_empty() {
            graphs = graphs.child(
                div()
                    .id("sidebar-add-graph-hint")
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .on_click(on(cx, Act::NewGraph))
                    .h(px(28.0))
                    .px(px(8.0))
                    .rounded(px(6.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(7.0))
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .text_color(th.text_tertiary())
                    .child(icon("plus", 13.0, th.text_tertiary()))
                    .child("No graphs yet · Add Graph"),
            );
        }

        let sheets_label = div()
            .h(px(32.0))
            .px(px(16.0))
            .flex()
            .flex_row()
            .items_center()
            .justify_between()
            .child(micro_small("SHEETS", th.text_muted()))
            .child(
                div()
                    .id("sidebar-add-sheet")
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .rounded(px(4.0))
                    .on_click(on(cx, Act::AddSheet))
                    .child(icon("plus", 13.0, th.text_tertiary())),
            );
        let mut sheets = div().px(px(8.0)).flex().flex_col().gap(px(1.0));
        for (i, s) in project.sheets.iter().enumerate() {
            let active = i == project.active_sheet;
            let row = div()
                .id(SharedString::from(format!("sheet-{}", i)))
                .h(px(30.0))
                .w_full()
                .rounded(px(6.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .px(px(8.0))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(on(cx, Act::OpenSheet(i)))
                .child(icon(
                    "table-2",
                    14.0,
                    if active {
                        th.accent_text()
                    } else {
                        th.text_tertiary()
                    },
                ))
                .child(
                    div()
                        .flex_1()
                        .font_family(FONT_SANS)
                        .text_size(px(12.0))
                        .font_weight(FontWeight(if active { 500.0 } else { 400.0 }))
                        .text_color(if active {
                            th.text_primary()
                        } else {
                            th.text_secondary()
                        })
                        .child(s.name.clone()),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(9.5))
                        .text_color(th.text_muted())
                        .child(format!("{}×{}", s.rows, s.cols)),
                );
            sheets = sheets.child(row);
        }

        let live = &project.live;
        let live_card = div()
            .mx(px(10.0))
            .mb(px(10.0))
            .h(px(73.0))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_subtle())
            .bg(th.bg_card())
            .px(px(10.0))
            .py(px(8.0))
            .flex()
            .flex_col()
            .gap(px(3.0))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(6.0))
                    .child(div().size(px(6.0)).rounded_full().bg(th.amber()))
                    .child(one_line("Live feed", 11.5, 600.0, th.text_primary()))
                    .child(div().flex_1())
                    .child(badge("LIVE", BadgeTone::Amber, th, 17.0)),
            )
            .child(
                div()
                    .font_family(FONT_MONO)
                    .text_size(px(9.5))
                    .text_color(th.text_secondary())
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(live.source.clone()),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .whitespace_nowrap()
                            .overflow_hidden()
                            .child(live.target.clone()),
                    )
                    .child(
                        div()
                            .id("live-toggle")
                            .cursor_pointer()
                            .on_click(on(cx, Act::ToggleLiveFeed))
                            .child(icon(
                                if live.live { "pause" } else { "play" },
                                12.0,
                                th.text_tertiary(),
                            )),
                    ),
            );

        div()
            .w(px(216.0))
            .flex_none()
            .h_full()
            .bg(th.bg_panel())
            .border_r_1()
            .border_color(th.border_subtle())
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(div().h(px(66.0)).flex_none().child(switcher))
            .child(
                div()
                    .h(px(26.0))
                    .flex_none()
                    .px(px(16.0))
                    .flex()
                    .items_center()
                    .child(micro("WORKSPACE", th.text_tertiary())),
            )
            .child(
                div()
                    .id("sidebar-scroll")
                    .flex_1()
                    .min_h(px(0.0))
                    .w_full()
                    .overflow_y_scroll()
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .w_full()
                            .child(div().h(px(214.0)).flex_none().child(nav))
                            .child(divider)
                            .child(project_label)
                            .child(graphs_label)
                            .child(graphs)
                            .child(sheets_label)
                            .child(sheets)
                            .when(self.prefs.show_live_feed, |el| el.child(live_card)),
                    ),
            )
    }

    pub(crate) fn render_workspace(
        &mut self,
        _window: &mut Window,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let zen = self.zen_mode;
        let sidebar = if zen {
            div().into_any_element()
        } else {
            self.render_sidebar(cx).into_any_element()
        };
        let body: AnyElement = if self.show_welcome {
            self.render_welcome_page(cx).into_any_element()
        } else {
            match self.workspace {
                Workspace::Figure => self.render_figure_workspace(cx),
                Workspace::Worksheet => self.render_worksheet_workspace(cx),
                Workspace::Explorer => self.render_explorer_workspace(cx),
                Workspace::Analysis => {
                    let view = cx.entity().downgrade();
                    let dispatch: gm_ui::ActionDispatch =
                        std::rc::Rc::new(move |id, window, cx| {
                            view.update(cx, |this, cx| {
                                this.handle_ui_action(id, window, cx);
                            })
                            .ok();
                        });
                    let focused_param = match self.editing.as_ref().map(|e| &e.target) {
                        Some(crate::EditTarget::AnalysisParam(i)) => Some(*i),
                        _ => None,
                    };
                    gm_analysis::render_with_focus(
                        &self.snapshot.analysis,
                        th,
                        &dispatch,
                        focused_param,
                        Some(&self.text_input),
                    )
                    .into_any_element()
                }
                Workspace::Console => {
                    let view = cx.entity().downgrade();
                    let dispatch: gm_ui::ActionDispatch =
                        std::rc::Rc::new(move |id, window, cx| {
                            view.update(cx, |this, cx| {
                                this.handle_ui_action(id, window, cx);
                            })
                            .ok();
                        });
                    let target = self.editing.as_ref().map(|e| &e.target);
                    gm_console::render_with_focus(
                        &self.snapshot.console,
                        th,
                        &dispatch,
                        &self.console_filter,
                        target == Some(&crate::EditTarget::ConsoleFilter),
                        target == Some(&crate::EditTarget::ConsoleInput),
                        Some(&self.text_input),
                    )
                    .into_any_element()
                }
                Workspace::Timeline => {
                    let view = cx.entity().downgrade();
                    let dispatch: gm_ui::ActionDispatch =
                        std::rc::Rc::new(move |id, window, cx| {
                            view.update(cx, |this, cx| {
                                this.handle_ui_action(id, window, cx);
                            })
                            .ok();
                        });
                    let filter_focused = self.editing.as_ref().map(|e| &e.target)
                        == Some(&crate::EditTarget::TimelineFilter);
                    gm_timeline::render_with_focus(
                        &self.snapshot.timeline,
                        th,
                        &dispatch,
                        &self.timeline_filter,
                        filter_focused,
                        Some(&self.text_input),
                    )
                    .into_any_element()
                }
            }
        };
        let mut row = div()
            .flex_1()
            .min_h(px(0.0))
            .w_full()
            .flex()
            .flex_row()
            .overflow_hidden()
            .bg(th.bg_base());
        if !zen {
            row = row.child(sidebar);
        }
        row.child(body).into_any_element()
    }

    pub(crate) fn render_toast_overlay(
        &self,
        message: String,
        is_error: bool,
        cx: &mut gpui::Context<GraphMatrixApp>,
    ) -> AnyElement {
        let th = self.theme();
        div()
            .id("gm-toast")
            .absolute()
            .right(px(18.0))
            .bottom(px(44.0))
            .max_w(px(420.0))
            .cursor_pointer()
            .on_click(cx.listener(|this, _: &ClickEvent, _window, cx| {
                this.toast = None;
                cx.notify();
            }))
            .rounded(px(9.0))
            .border_1()
            .border_color(if is_error {
                th.danger()
            } else {
                th.border_strong()
            })
            .bg(th.bg_popover())
            .shadow_lg()
            .px(px(12.0))
            .py(px(9.0))
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .child(div().size(px(7.0)).rounded_full().bg(if is_error {
                th.danger()
            } else {
                th.accent()
            }))
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .text_color(if is_error {
                        th.danger()
                    } else {
                        th.text_primary()
                    })
                    .child(message),
            )
            .into_any_element()
    }

    pub(crate) fn render_connection_banner(&self, cx: &mut gpui::Context<Self>) -> Div {
        let th = self.theme();
        let msg = self
            .connection_error
            .clone()
            .unwrap_or_else(|| "Python sidecar disconnected".into());
        let mut row = div()
            .h(px(36.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(10.0))
            .px(px(14.0))
            .bg(th.danger_soft())
            .border_b_1()
            .border_color(th.danger())
            .child(icon("activity", 14.0, th.danger()))
            .child(
                div()
                    .flex_1()
                    .min_w(px(0.0))
                    .child(one_line(msg, 11.5, 500.0, th.danger())),
            );
        let recovery = self.recovery_info.as_ref().and_then(|info| {
            if info
                .get("available")
                .and_then(|v| v.as_bool())
                .unwrap_or(false)
            {
                let rev = info
                    .get("recovery_revision")
                    .and_then(|v| v.as_u64())
                    .unwrap_or(0);
                Some(format!("Recover autosave (rev {rev})"))
            } else {
                None
            }
        });
        if let Some(label) = recovery {
            row = row.child(
                button("banner-recover", label, None, ButtonKind::Outline, th)
                    .on_click(on(cx, Act::RecoverAutosave)),
            );
        }
        row.child(
            button(
                "banner-reconnect",
                "Reconnect",
                Some("activity"),
                ButtonKind::Filled,
                th,
            )
            .on_click(on(cx, Act::ReconnectBridge)),
        )
    }

    pub(crate) fn render_demo_banner(&self) -> Div {
        let th = self.theme();
        div()
            .h(px(30.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .px(px(14.0))
            .bg(th.amber_soft())
            .border_b_1()
            .border_color(th.amber())
            .child(icon("activity", 13.0, th.amber()))
            .child(one_line(
                "DEMO MODE — embedded snapshot only; edits stay local and are not saved to a project",
                11.0,
                500.0,
                th.amber(),
            ))
    }

    pub(crate) fn render_status_bar(&self) -> Div {
        let th = self.theme();
        let info = self.workspace_info();
        let message = if let Some(msg) = &self.status_message {
            msg.clone()
        } else {
            match self.workspace {
                Workspace::Figure => {
                    let fig = self.active_figure();
                    if fig.name.trim().is_empty() {
                        "No graph open — create a graph or plot a column".to_string()
                    } else if self.selected_annotation && !fig.annotation.text.trim().is_empty() {
                        format!(
                            "Annotation '{}' selected — drag to move, F2 to edit",
                            fig.annotation.text
                        )
                    } else if let Some(idx) = self.selected_plot {
                        fig.plots
                            .get(idx)
                            .map(|p| {
                                format!("Plot '{}' selected · {} points", p.legend, p.points.len())
                            })
                            .unwrap_or_else(|| "Figure ready".into())
                    } else {
                        "Figure ready — right-click axes for style, click a series for quick settings"
                            .to_string()
                    }
                }
                Workspace::Worksheet => {
                    let ws = &self.snapshot.worksheet;
                    let sel = &ws.selection;
                    if ws.columns.is_empty() {
                        "Worksheet has no columns".to_string()
                    } else if sel.column_selection {
                        let names: Vec<String> = self
                            .selected_column_indices()
                            .iter()
                            .filter_map(|i| ws.columns.get(*i).map(|c| c.name.clone()))
                            .collect();
                        format!(
                            "Column {} selected · {} rows",
                            names.join(", "),
                            sel.row_end.saturating_sub(sel.row_start) + 1
                        )
                    } else if sel.row_start == sel.row_end && sel.col_start == sel.col_end {
                        format!(
                            "Cell {} selected — type to edit · F2 formula · right-click for rows/columns",
                            ws.active_cell
                        )
                    } else {
                        format!(
                            "Range {}{}:{}{} selected — {} rows × {} cols · ⌘C copy · ⌘V paste · Del clear",
                            crate::actions::column_letter_pub(sel.col_start as usize),
                            sel.row_start,
                            crate::actions::column_letter_pub(sel.col_end as usize),
                            sel.row_end,
                            sel.row_end.saturating_sub(sel.row_start) + 1,
                            sel.col_end.saturating_sub(sel.col_start) + 1
                        )
                    }
                }
                Workspace::Explorer => {
                    let name = self.explorer_selected_name.clone();
                    let obj = &self.snapshot.explorer.object;
                    let kind = self.explorer_selected_kind.clone();
                    if kind == "sheet" {
                        let rows = obj
                            .metrics
                            .iter()
                            .find(|m| m.label == "ROWS")
                            .map(|m| m.value.clone())
                            .unwrap_or_else(|| self.snapshot.worksheet.total_rows.to_string());
                        let cols = obj.columns.len();
                        let formulas = self.snapshot.worksheet.formula_count;
                        format!(
                            "{} selected — {} rows · {} columns · {} formula{}",
                            if name.is_empty() {
                                obj.title.clone()
                            } else {
                                name
                            },
                            rows,
                            cols,
                            formulas,
                            if formulas == 1 { "" } else { "s" }
                        )
                    } else if name.is_empty() {
                        format!("{} selected", obj.title)
                    } else {
                        format!("{} selected · {}", kind, name)
                    }
                }
                Workspace::Analysis => {
                    let res = &self.snapshot.analysis.results;
                    if self.last_analysis.is_none() {
                        "No analysis yet — choose a method and press Run analysis".to_string()
                    } else {
                        let metrics: Vec<String> = res
                            .metrics
                            .iter()
                            .take(3)
                            .map(|m| format!("{} {}", m.label.to_lowercase(), m.value))
                            .collect();
                        format!("{} complete — {}", res.title, metrics.join(" · "))
                    }
                }
                Workspace::Console => {
                    let c = &self.snapshot.console;
                    format!(
                        "Console ready — namespace {} · {} history entries · last run {}",
                        c.session.namespace,
                        c.history.len(),
                        c.last_run_ms
                    )
                }
                Workspace::Timeline => {
                    let tl = &self.snapshot.timeline;
                    let current = tl.selected.number;
                    if tl.steps.is_empty() && tl.versions.is_empty() {
                        "No history yet — run a command to start the timeline".to_string()
                    } else {
                        format!(
                            "Step {} of {} · {} branch · {} side-branch step{}",
                            current,
                            tl.steps.len(),
                            tl.branch,
                            tl.side_steps.len(),
                            if tl.side_steps.len() == 1 { "" } else { "s" }
                        )
                    }
                }
            }
        };
        let is_error = message.starts_with("Formula error")
            || message.starts_with("Error:")
            || message.starts_with("Failed")
            || message.contains(" failed:");
        let mut right = div().flex().flex_row().items_center().gap(px(8.0));
        if self.workspace == Workspace::Figure {
            right = right
                .child(one_line(info, 10.5, 400.0, th.text_tertiary()))
                .child(vline(10.0, th.border_subtle()))
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(10.0))
                        .text_color(th.text_tertiary())
                        .child(format!("Zoom {}%", self.display_zoom_percent())),
                );
        } else {
            right = right.child(one_line(info, 10.5, 400.0, th.text_tertiary()));
        }
        let dirty = self.snapshot.project.dirty;
        right = right.child(vline(10.0, th.border_subtle())).child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(px(5.0))
                .child(div().size(px(5.0)).rounded_full().bg(if dirty {
                    th.amber()
                } else {
                    th.success()
                }))
                .child(one_line(
                    if dirty { "Unsaved changes" } else { "Saved" },
                    10.5,
                    400.0,
                    if dirty {
                        th.amber()
                    } else {
                        th.text_tertiary()
                    },
                )),
        );

        div()
            .h(px(26.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .px(px(12.0))
            .bg(th.bg_chrome())
            .border_t_1()
            .border_color(th.border_subtle())
            .child(div().size(px(6.0)).rounded_full().bg(if is_error {
                th.danger()
            } else {
                th.accent()
            }))
            .child(one_line(
                if is_error { "Error" } else { "Ready" },
                10.5,
                600.0,
                if is_error {
                    th.danger()
                } else {
                    th.text_secondary()
                },
            ))
            .child(vline(10.0, th.border_subtle()))
            .child(
                div()
                    .flex_1()
                    .min_w(px(0.0))
                    .font_family(FONT_SANS)
                    .text_size(px(10.5))
                    .text_color(if is_error {
                        th.danger()
                    } else {
                        th.text_tertiary()
                    })
                    .whitespace_nowrap()
                    .overflow_hidden()
                    .child(message),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(5.0))
                    .child(
                        div()
                            .size(px(5.0))
                            .rounded_full()
                            .bg(if self.prefs.autosave {
                                th.success()
                            } else {
                                th.text_muted()
                            }),
                    )
                    .child(one_line(
                        if self.prefs.autosave {
                            "Autosave on"
                        } else {
                            "Autosave off"
                        },
                        10.5,
                        400.0,
                        th.text_tertiary(),
                    )),
            )
            .child(vline(10.0, th.border_subtle()))
            .child(right)
    }

    fn workspace_info(&self) -> String {
        match self.workspace {
            Workspace::Figure => {
                let fig = self.active_figure();
                if fig.name.trim().is_empty() {
                    "No graph".to_string()
                } else {
                    format!("{} · {}", fig.name, fig.layer_name)
                }
            }
            Workspace::Worksheet => {
                let ws = &self.snapshot.worksheet;
                format!(
                    "{} / {}    R{} C{}",
                    ws.book,
                    ws.sheet,
                    ws.selection.active_row.max(1),
                    ws.selection.active_col + 1
                )
            }
            Workspace::Explorer => {
                let graphs = self.snapshot.project.graphs.len();
                let books = self
                    .snapshot
                    .explorer
                    .tree
                    .iter()
                    .filter(|r| r.kind == "workbook")
                    .count()
                    .max(1);
                let file = if self.snapshot.project.file_name.trim().is_empty() {
                    "untitled.rsproj"
                } else {
                    self.snapshot.project.file_name.as_str()
                };
                format!(
                    "{file}    {graphs} graph{} · {books} workbook{}",
                    if graphs == 1 { "" } else { "s" },
                    if books == 1 { "" } else { "s" }
                )
            }
            Workspace::Analysis => {
                let title = self.snapshot.analysis.selected_tool.title.clone();
                let sheet = self.snapshot.analysis.results.sheet_selector.clone();
                format!("Analysis · {title}    {sheet}")
            }
            Workspace::Console => {
                format!(
                    "{}    Project {}",
                    self.snapshot.console.session.interpreter, self.snapshot.project.name
                )
            }
            Workspace::Timeline => {
                let tl = &self.snapshot.timeline;
                format!(
                    "Branch {}    {} undoable step{}",
                    tl.branch,
                    tl.steps.len(),
                    if tl.steps.len() == 1 { "" } else { "s" }
                )
            }
        }
    }
}
