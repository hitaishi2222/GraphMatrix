//! Menu dropdowns, Graph type submenu and the Export figure dialog overlay.

use gm_ui::px;
use gpui::prelude::*;
use gpui::{
    AnyElement, Bounds, Div, Entity, FontWeight, IntoElement, MouseButton, MouseDownEvent,
    ParentElement, PathBuilder, Pixels, Point, SharedString, Stateful, Styled, Window, div, point,
    relative, rgb, rgba,
};

use gm_ui::{
    ButtonKind, FONT_MONO, FONT_SANS, TextInputState, Theme, button, icon, micro, micro_small,
    one_line, toggle,
};

use crate::chrome::{on, on_ui};
use crate::{
    Act, COLOR_PRESETS, ColorTarget, ConfirmAction, EditTarget, FormAction, GraphMatrixApp, MenuId,
    Modal,
};

fn menu_base(th: Theme, left: f32, top: f32, width: f32) -> Div {
    div()
        .occlude()
        .absolute()
        .left(px(left))
        .top(px(top))
        .w(px(width))
        .bg(th.bg_popover())
        .border_1()
        .border_color(th.border_strong())
        .shadow_lg()
        .flex()
        .flex_col()
}

fn menu_heading(text: &str, th: Theme) -> Div {
    div()
        .h(px(24.0))
        .px(px(10.0))
        .flex()
        .items_center()
        .child(micro_small(text, th.text_tertiary()))
}

fn prefs_reset_button(
    id: String,
    action: String,
    th: Theme,
    cx: &mut gpui::Context<GraphMatrixApp>,
) -> Stateful<Div> {
    div()
        .id(SharedString::from(id))
        .size(px(28.0))
        .rounded(px(6.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .on_click(on_ui(cx, action))
        .flex()
        .items_center()
        .justify_center()
        .child(icon("rotate-ccw", 14.0, th.text_secondary()))
}

fn menu_separator(th: Theme) -> Div {
    div()
        .h(px(9.0))
        .px(px(8.0))
        .flex()
        .items_center()
        .child(div().h(px(1.0)).w_full().bg(th.border_subtle()))
}

#[allow(clippy::too_many_arguments)]
fn menu_item(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: impl Into<SharedString>,
    label: &'static str,
    icon_name: Option<&'static str>,
    shortcut: Option<&'static str>,
    active: bool,
    th: Theme,
    act: Act,
) -> Stateful<Div> {
    let fg = if active {
        th.accent_text()
    } else {
        th.text_primary()
    };
    let mut row = div()
        .id(id.into())
        .h(px(30.0))
        .w_full()
        .px(px(8.0))
        .flex()
        .flex_row()
        .items_center()
        .gap(px(8.0))
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .on_click(on(cx, act));
    if active {
        row = row.bg(th.accent_soft());
    }
    row = row.child(
        div()
            .size(px(14.0))
            .flex_none()
            .flex()
            .items_center()
            .justify_center()
            .when_some(icon_name, |d, name| d.child(icon(name, 14.0, fg))),
    );
    row = row.child(
        div()
            .flex_1()
            .min_w(px(0.0))
            .font_family(FONT_SANS)
            .text_size(px(12.0))
            .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
            .text_color(fg)
            .whitespace_nowrap()
            .child(label),
    );
    if let Some(shortcut) = shortcut {
        row = row.child(
            div()
                .font_family(FONT_MONO)
                .text_size(px(10.0))
                .text_color(th.text_tertiary())
                .child(shortcut),
        );
    }
    row
}

fn graph_glyph(kind: usize, active: bool, th: Theme) -> Div {
    let teal = th.accent();
    let dark = if active {
        th.accent_text()
    } else {
        th.accent()
    };
    let soft = th.accent_soft();
    let base = div().w(px(16.0)).h(px(11.0)).relative().flex_none();
    match kind {
        0 => base.child(
            div()
                .absolute()
                .left(px(1.0))
                .top(px(1.0))
                .w(px(14.0))
                .h(px(9.0))
                .bg(soft)
                .border_1()
                .border_color(dark)
                .child(
                    div()
                        .absolute()
                        .left(px(2.0))
                        .top(px(2.0))
                        .w(px(8.0))
                        .h(px(3.0))
                        .bg(teal),
                ),
        ),
        1 => base
            .child(
                div()
                    .absolute()
                    .left(px(1.0))
                    .top(px(0.0))
                    .w(px(14.0))
                    .h(px(4.0))
                    .bg(teal),
            )
            .child(
                div()
                    .absolute()
                    .left(px(1.0))
                    .top(px(6.0))
                    .w(px(14.0))
                    .h(px(4.0))
                    .bg(soft)
                    .border_1()
                    .border_color(dark),
            ),
        2 => base
            .child(
                div()
                    .absolute()
                    .left(px(1.0))
                    .top(px(0.0))
                    .w(px(14.0))
                    .h(px(2.0))
                    .bg(teal),
            )
            .child(
                div()
                    .absolute()
                    .left(px(1.0))
                    .top(px(4.0))
                    .w(px(14.0))
                    .h(px(2.0))
                    .bg(teal),
            )
            .child(
                div()
                    .absolute()
                    .left(px(1.0))
                    .top(px(8.0))
                    .w(px(14.0))
                    .h(px(2.0))
                    .bg(teal),
            ),
        3 => base
            .child(
                div()
                    .absolute()
                    .left(px(0.0))
                    .top(px(1.0))
                    .w(px(7.0))
                    .h(px(9.0))
                    .bg(teal),
            )
            .child(
                div()
                    .absolute()
                    .left(px(9.0))
                    .top(px(1.0))
                    .w(px(7.0))
                    .h(px(9.0))
                    .bg(soft)
                    .border_1()
                    .border_color(dark),
            ),
        4 => base
            .child(
                div()
                    .absolute()
                    .left(px(0.0))
                    .top(px(1.0))
                    .w(px(7.0))
                    .h(px(9.0))
                    .bg(teal),
            )
            .child(
                div()
                    .absolute()
                    .left(px(9.0))
                    .top(px(1.0))
                    .w(px(7.0))
                    .h(px(9.0))
                    .bg(teal),
            ),
        _ => base
            .child(
                div()
                    .absolute()
                    .left(px(0.0))
                    .top(px(0.0))
                    .w(px(7.0))
                    .h(px(4.0))
                    .bg(teal),
            )
            .child(
                div()
                    .absolute()
                    .left(px(9.0))
                    .top(px(0.0))
                    .w(px(7.0))
                    .h(px(4.0))
                    .bg(soft)
                    .border_1()
                    .border_color(dark),
            )
            .child(
                div()
                    .absolute()
                    .left(px(0.0))
                    .top(px(6.0))
                    .w(px(7.0))
                    .h(px(4.0))
                    .bg(soft)
                    .border_1()
                    .border_color(dark),
            )
            .child(
                div()
                    .absolute()
                    .left(px(9.0))
                    .top(px(6.0))
                    .w(px(7.0))
                    .h(px(4.0))
                    .bg(teal),
            ),
    }
}

impl GraphMatrixApp {
    fn render_graph_menu(&self, cx: &mut gpui::Context<Self>, th: Theme) -> Vec<AnyElement> {
        let mut panel = div()
            .occlude()
            .absolute()
            .left(px(self.menu_left_for(MenuId::Graph) - 3.0))
            .top(px(41.0))
            .w(px(304.0))
            .py(px(6.0))
            .bg(th.bg_popover())
            .border_1()
            .border_color(th.border_strong())
            .shadow_lg()
            .flex()
            .flex_col();
        panel = panel
            .child(menu_heading("ADD TO FIGURE", th))
            .child(menu_item(
                cx,
                "m-add-plot",
                "Add plot…",
                Some("plus"),
                Some("⌘⇧P"),
                false,
                th,
                Act::AddPlot,
            ))
            .child(menu_item(
                cx,
                "m-add-layer",
                "Add layer",
                Some("layers"),
                Some("⌘L"),
                false,
                th,
                Act::AddLayer,
            ))
            .child(menu_item(
                cx,
                "m-new-graph",
                "New graph from data",
                Some("chart-spline"),
                None,
                false,
                th,
                Act::NewGraph,
            ))
            .child(menu_separator(th))
            .child(menu_heading("LAYOUT & STYLE", th))
            .child(menu_item(
                cx,
                "m-graph-type",
                "Graph type",
                Some("layout-grid"),
                None,
                true,
                th,
                Act::OpenGraphTypePicker,
            ))
            .child(menu_item(
                cx,
                "m-plot-style",
                "Plot style",
                Some("chart-spline"),
                None,
                false,
                th,
                Act::OpenPlotStylePicker,
            ))
            .child(menu_item(
                cx,
                "m-journal",
                "Journal preset",
                Some("book-open"),
                None,
                false,
                th,
                Act::OpenJournalPicker,
            ))
            .child(menu_item(
                cx,
                "m-theme",
                "Plot theme",
                Some("palette"),
                None,
                false,
                th,
                Act::OpenThemePicker,
            ))
            .child(menu_separator(th))
            .child(menu_heading("VIEW", th))
            .child(menu_item(
                cx,
                "m-grid",
                "Plot grid",
                if self.active_figure().show_grid {
                    Some("check")
                } else {
                    None
                },
                None,
                false,
                th,
                Act::TogglePlotGrid,
            ))
            .child(menu_item(
                cx,
                "m-bg-grid",
                "Background grid",
                if self.show_bg_grid {
                    Some("check")
                } else {
                    None
                },
                None,
                false,
                th,
                Act::ToggleBackgroundGrid,
            ))
            .child(menu_item(
                cx,
                "m-readout",
                "Data readout (hover)",
                if self.show_readout {
                    Some("check")
                } else {
                    None
                },
                None,
                false,
                th,
                Act::ToggleReadout,
            ))
            .child(menu_item(
                cx,
                "m-zoom-in",
                "Zoom in",
                Some("zoom-in"),
                Some("⌘+"),
                false,
                th,
                Act::ZoomIn,
            ))
            .child(menu_item(
                cx,
                "m-zoom-out",
                "Zoom out",
                Some("zoom-out"),
                Some("⌘−"),
                false,
                th,
                Act::ZoomOut,
            ))
            .child(menu_item(
                cx,
                "m-fit",
                "Fit figure",
                Some("maximize"),
                Some("⌘0"),
                false,
                th,
                Act::ZoomFit,
            ))
            .child(menu_separator(th))
            .child(menu_heading("TEMPLATES", th))
            .child(menu_item(
                cx,
                "m-save-tpl",
                "Save style template…",
                Some("bookmark"),
                None,
                false,
                th,
                Act::SaveTemplate,
            ))
            .child(menu_item(
                cx,
                "m-apply-tpl",
                "Apply style template…",
                Some("copy"),
                None,
                false,
                th,
                Act::ApplyTemplate,
            ))
            .child(menu_item(
                cx,
                "m-palette",
                "Plot colour palette…",
                Some("pipette"),
                None,
                false,
                th,
                Act::OpenPalettePicker,
            ));

        // Submenu.
        let graph_types = [
            "Simple",
            "Stack (vertical)",
            "Stacked line",
            "Double Y (2Y)",
            "X-Twin",
            "Grid (m × n)",
        ];
        let mut sub = div()
            .occlude()
            .absolute()
            .left(px(582.0))
            .top(px(188.0))
            .w(px(248.0))
            .bg(th.bg_popover())
            .border_1()
            .border_color(th.border_strong())
            .shadow_lg()
            .flex()
            .flex_col()
            .child(
                div()
                    .h(px(28.0))
                    .px(px(12.0))
                    .flex()
                    .items_center()
                    .child(micro_small("GRAPH TYPE", th.text_tertiary())),
            )
            .child(div().px(px(6.0)).pb(px(6.0)).flex().flex_col().gap(px(1.0)));
        let mut list = div().px(px(6.0)).pb(px(6.0)).flex().flex_col().gap(px(1.0));
        for (i, label) in graph_types.iter().enumerate() {
            let graph_type = &self.active_figure().graph_type;
            let gid = crate::actions::graph_type_id(graph_type);
            let ids = [
                "simple",
                "stack",
                "stack-line",
                "double-y",
                "x-twin",
                "grid",
            ];
            let active = ids.get(i).copied() == Some(gid)
                || (i == 0 && (graph_type == "Simple panel" || graph_type == "Simple"))
                || (i == 1 && graph_type == "Stack (vertical)")
                || (i == 2 && graph_type == "Stacked line")
                || (i == 3 && graph_type == "Double Y (2Y)")
                || (i == 4 && graph_type == "X-Twin")
                || (i == 5 && graph_type == "Grid (m × n)");
            let mut row = div()
                .id(SharedString::from(format!("gtype-{}", i)))
                .h(px(36.0))
                .w_full()
                .px(px(8.0))
                .rounded(px(6.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(10.0))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(on(cx, Act::GraphType(i)))
                .child(graph_glyph(i, active, th))
                .child(
                    div()
                        .flex_1()
                        .font_family(FONT_SANS)
                        .text_size(px(11.5))
                        .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
                        .text_color(if active {
                            th.accent_text()
                        } else {
                            th.text_primary()
                        })
                        .child(*label),
                );
            if active {
                row = row
                    .bg(th.accent_soft())
                    .border_1()
                    .border_color(th.accent_border())
                    .child(icon("check", 13.0, th.accent_text()));
            }
            list = list.child(row);
        }
        list = list.child(
            div()
                .h(px(26.0))
                .px(px(8.0))
                .flex()
                .items_center()
                .child(micro_small("PLOT STYLE", th.text_tertiary())),
        );
        let fig = self.active_figure();
        let selected_idx = self
            .selected_plot
            .filter(|i| *i < fig.plots.len())
            .unwrap_or(0);
        let current_style = fig
            .plots
            .get(selected_idx)
            .map(crate::actions::plot_kind_for_plot)
            .unwrap_or("");
        for (i, label) in crate::actions::PLOT_STYLE_LABELS.iter().enumerate() {
            let active = crate::actions::PLOT_STYLE_IDS
                .get(i)
                .copied()
                .is_some_and(|id| id == current_style);
            let mut row = div()
                .id(SharedString::from(format!("pstyle-{}", i)))
                .h(px(32.0))
                .w_full()
                .px(px(8.0))
                .rounded(px(6.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(10.0))
                .cursor_pointer()
                .hover(move |s| s.bg(th.bg_hover()))
                .on_click(on(cx, Act::PlotStyle(i)))
                .child(icon(
                    "chart-spline",
                    13.0,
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
                        .text_size(px(11.5))
                        .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
                        .text_color(if active {
                            th.accent_text()
                        } else {
                            th.text_primary()
                        })
                        .child(*label),
                );
            if active {
                row = row
                    .bg(th.accent_soft())
                    .border_1()
                    .border_color(th.accent_border())
                    .child(icon("check", 13.0, th.accent_text()));
            }
            list = list.child(row);
        }
        sub = sub.child(list);
        let _ = &mut panel;
        vec![panel.into_any_element(), sub.into_any_element()]
    }

    fn render_generic_menu(
        &self,
        cx: &mut gpui::Context<Self>,
        th: Theme,
        menu: MenuId,
    ) -> AnyElement {
        let mut panel = menu_base(th, self.menu_left_for(menu) - 3.0, 41.0, 280.0).py(px(6.0));
        let entries: Vec<(
            &'static str,
            Option<&'static str>,
            Option<&'static str>,
            Act,
        )> = match menu {
            MenuId::File => vec![
                ("New project…", Some("plus"), Some("⌘N"), Act::NewProject),
                (
                    "Open project…",
                    Some("folder-open"),
                    Some("⌘O"),
                    Act::OpenProject,
                ),
                ("Save", Some("save"), Some("⌘S"), Act::SaveProject),
                ("Save as…", None, Some("⌘⇧S"), Act::SaveProjectAs),
                (
                    "Export figure…",
                    Some("download"),
                    Some("⌘E"),
                    Act::OpenExport,
                ),
                ("Origin export…", Some("file-down"), None, Act::ExportOrigin),
                (
                    "Preferences…",
                    Some("sliders-horizontal"),
                    Some("⌘,"),
                    Act::ShowPreferences,
                ),
            ],
            MenuId::Edit => vec![
                ("Undo", Some("undo-2"), Some("⌘Z"), Act::Undo),
                ("Redo", Some("redo-2"), Some("⌘⇧Z"), Act::Redo),
                ("Cut", None, Some("⌘X"), Act::Cut),
                ("Copy", None, Some("⌘C"), Act::Copy),
                ("Paste", None, Some("⌘V"), Act::Paste),
                ("Rename…", Some("square-pen"), Some("F2"), Act::RenameObject),
                ("Delete", Some("trash-2"), Some("Del"), Act::DeleteSelection),
            ],
            MenuId::Data => vec![
                ("Add workbook", Some("book-open"), None, Act::AddWorkbook),
                ("Add worksheet", Some("table-2"), None, Act::AddSheet),
                ("Import data…", Some("upload"), None, Act::ImportData),
                (
                    "Export worksheet CSV…",
                    Some("download"),
                    None,
                    Act::ExportCsv,
                ),
                ("Sample data", Some("sparkles"), None, Act::AddSampleData),
                (
                    "Add Row at End",
                    Some("plus"),
                    Some("⌘⌥N"),
                    Act::WorksheetAddRow,
                ),
                (
                    "Add Column at End",
                    Some("columns-3"),
                    Some("⌘⌥C"),
                    Act::WorksheetAddColumn,
                ),
                (
                    "Insert Row Above",
                    Some("rows-3"),
                    Some("⌘⌥="),
                    Act::WorksheetInsertRow,
                ),
                ("Insert Row Below", None, None, Act::WorksheetInsertRowBelow),
                (
                    "Delete Selected Rows",
                    Some("trash-2"),
                    Some("⌘⌥−"),
                    Act::WorksheetDeleteRow,
                ),
                (
                    "Delete Selected Columns",
                    Some("trash-2"),
                    Some("⇧⌘⌥−"),
                    Act::WorksheetDeleteColumn,
                ),
            ],
            MenuId::Analyze => vec![
                (
                    "Peak analysis",
                    Some("waves"),
                    None,
                    Act::AnalysisTool("peaks"),
                ),
                (
                    "Descriptive statistics",
                    Some("sigma"),
                    None,
                    Act::AnalysisTool("describe"),
                ),
                (
                    "Linear regression",
                    Some("chart-line"),
                    None,
                    Act::AnalysisTool("linear"),
                ),
                (
                    "Nonlinear least squares",
                    Some("chart-spline"),
                    None,
                    Act::AnalysisTool("nls"),
                ),
                (
                    "Smoothing",
                    Some("filter"),
                    None,
                    Act::AnalysisTool("smooth"),
                ),
            ],
            MenuId::Export => vec![
                (
                    "Export figure…",
                    Some("download"),
                    Some("⌘E"),
                    Act::OpenExport,
                ),
                (
                    "Export all graphs…",
                    Some("layers"),
                    None,
                    Act::ShowExportAll,
                ),
                (
                    "Export worksheet CSV…",
                    Some("table-2"),
                    None,
                    Act::ExportCsv,
                ),
                (
                    "Export Python script…",
                    Some("file-code"),
                    None,
                    Act::ExportScript,
                ),
                (
                    "Export analysis bundle…",
                    Some("database"),
                    None,
                    Act::ExportBundle,
                ),
                ("Origin export…", Some("file-down"), None, Act::ExportOrigin),
            ],
            MenuId::View => vec![
                (
                    "Figure workspace",
                    Some("chart-spline"),
                    Some("⌘1"),
                    Act::Workspace(crate::Workspace::Figure),
                ),
                (
                    "Worksheet workspace",
                    Some("table-2"),
                    Some("⌘2"),
                    Act::Workspace(crate::Workspace::Worksheet),
                ),
                (
                    "Explorer",
                    Some("folder-tree"),
                    Some("⌘3"),
                    Act::Workspace(crate::Workspace::Explorer),
                ),
                (
                    "Analysis",
                    Some("flask-conical"),
                    Some("⌘4"),
                    Act::Workspace(crate::Workspace::Analysis),
                ),
                (
                    "Console",
                    Some("square-terminal"),
                    Some("⌘5"),
                    Act::Workspace(crate::Workspace::Console),
                ),
                (
                    "Timeline",
                    Some("git-branch"),
                    Some("⌘6"),
                    Act::Workspace(crate::Workspace::Timeline),
                ),
                if self.light {
                    ("Dark chrome", None, None, Act::SetTheme(false))
                } else {
                    ("Light chrome", None, None, Act::SetTheme(true))
                },
                (
                    "Properties panel",
                    Some("panel-right-close"),
                    None,
                    Act::ToggleInspector,
                ),
                ("Data readout", Some("crosshair"), None, Act::ToggleReadout),
                ("Plot grid", Some("grid-3x3"), None, Act::TogglePlotGrid),
                (
                    "Background grid",
                    Some("layout-grid"),
                    None,
                    Act::ToggleBackgroundGrid,
                ),
                (
                    "Maximize figure (Zen)",
                    Some("maximize"),
                    Some("F11"),
                    Act::ToggleZen,
                ),
                ("Welcome", Some("sparkles"), None, Act::ShowWelcome),
            ],
            MenuId::Tools => vec![
                (
                    "Digitize from image…",
                    Some("scan-line"),
                    None,
                    Act::ShowDigitize,
                ),
                ("Live data…", Some("activity"), None, Act::ShowLiveData),
                (
                    "Batch import…",
                    Some("list-restart"),
                    None,
                    Act::ShowBatchImport,
                ),
                (
                    "Batch analysis…",
                    Some("list-restart"),
                    None,
                    Act::ShowBatchAnalysis,
                ),
                ("Origin export…", Some("file-down"), None, Act::ExportOrigin),
                ("Record macro", Some("circle-dot"), None, Act::RecordMacro),
                (
                    "Command palette…",
                    Some("command"),
                    Some("⌘K"),
                    Act::ShowCommandPalette,
                ),
            ],
            MenuId::Help => vec![
                (
                    "Keyboard shortcuts",
                    Some("command"),
                    None,
                    Act::ShowShortcuts,
                ),
                ("Documentation", Some("book-open"), None, Act::ShowDocs),
                (
                    "Check for updates",
                    Some("download"),
                    None,
                    Act::CheckForUpdates,
                ),
                ("About GraphMatrix", Some("info"), None, Act::ShowAbout),
            ],
            MenuId::Graph => vec![],
        };
        for (i, (label, icon_name, shortcut, act)) in entries.into_iter().enumerate() {
            // Insert a separator between logical groups.
            if i > 0 && matches!(menu, MenuId::File) && i == 6 {
                panel = panel.child(menu_separator(th));
            }
            if i > 0 && matches!(menu, MenuId::Edit) && (i == 2 || i == 5 || i == 7) {
                panel = panel.child(menu_separator(th));
            }
            if i > 0 && matches!(menu, MenuId::Data) && (i == 5 || i == 8) {
                panel = panel.child(menu_separator(th));
            }
            if i > 0 && matches!(menu, MenuId::View) && (i == 6 || i == 8) {
                panel = panel.child(menu_separator(th));
            }
            let is_active = matches!(
                (menu, label, act),
                (MenuId::View, "Light chrome", Act::SetTheme(true)) if self.light
            ) || matches!(
                (menu, label, act),
                (MenuId::View, "Dark chrome", Act::SetTheme(false)) if !self.light
            );
            panel = panel.child(menu_item(
                cx,
                format!("gen-{}-{}", menu.index(), i),
                label,
                icon_name,
                shortcut,
                is_active,
                th,
                act,
            ));
        }
        panel.into_any_element()
    }

    pub(crate) fn render_menu_overlay(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
        let menu = match self.open_menu {
            Some(menu) => menu,
            None => return div().into_any_element(),
        };
        let backdrop = div()
            .id("menu-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(40.0))
            .w_full()
            .h_full()
            .on_click(on(cx, Act::CloseMenu));
        let mut overlay = div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .child(backdrop);
        if menu == MenuId::Graph {
            for child in self.render_graph_menu(cx, th) {
                overlay = overlay.child(child);
            }
        } else {
            overlay = overlay.child(self.render_generic_menu(cx, th, menu));
        }
        overlay.into_any_element()
    }

    fn render_export_dialog(&self, cx: &mut gpui::Context<Self>, th: Theme) -> Div {
        let ex = &self.snapshot.export;
        let active_format = ex
            .formats
            .get(self.export_format)
            .map(|f| f.name.clone())
            .unwrap_or_else(|| "PNG".into());
        let width_mm_v: f64 = ex.width_mm.parse().unwrap_or(180.0);
        let mut height_mm_v: f64 = ex.height_mm.parse().unwrap_or(120.0);
        if ex.match_aspect {
            let fig = self.active_figure();
            if fig.width_mm > 0.0 && fig.height_mm > 0.0 {
                height_mm_v = (width_mm_v * fig.height_mm / fig.width_mm * 1000.0).round() / 1000.0;
            }
        }
        let dpi_v: f64 = ex.resolution.parse().unwrap_or(300.0);
        let px_w = (width_mm_v / 25.4 * dpi_v).round() as i64;
        let px_h = (height_mm_v / 25.4 * dpi_v).round() as i64;
        let dimensions = format!(
            "{} × {} mm at {} DPI · {} × {} px",
            width_mm_v, height_mm_v, ex.resolution, px_w, px_h
        );

        // Header.
        let header = div()
            .h(px(68.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(10.0))
            .px(px(20.0))
            .child(
                div()
                    .size(px(36.0))
                    .rounded(px(9.0))
                    .bg(th.accent_soft())
                    .border_1()
                    .border_color(th.accent_border())
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(icon("download", 17.0, th.accent_text())),
            )
            .child(div().w(px(2.0)))
            .child(
                div()
                    .flex_1()
                    .flex()
                    .flex_col()
                    .gap(px(2.0))
                    .child(one_line("Export figure", 16.0, 700.0, th.text_primary()))
                    .child(one_line(
                        {
                            let fig = self.active_figure();
                            let name = if fig.name.trim().is_empty() {
                                fig.title.clone()
                            } else {
                                fig.name.clone()
                            };
                            if fig.layer_name.trim().is_empty() {
                                name
                            } else {
                                format!("{} · {}", name, fig.layer_name)
                            }
                        },
                        11.5,
                        400.0,
                        th.text_secondary(),
                    )),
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
                    .child("Esc"),
            )
            .child(
                div()
                    .id("export-close")
                    .size(px(28.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .on_click(on(cx, Act::CloseExport))
                    .child(icon("x", 16.0, th.text_tertiary())),
            );

        // Preview strip.
        let preview = div()
            .h(px(104.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .gap(px(14.0))
            .child(render_export_preview(
                &self.export_ready_figure(),
                &self.snapshot.export,
                th,
            ))
            .child(
                div()
                    .flex_1()
                    .flex()
                    .flex_col()
                    .justify_center()
                    .gap(px(4.0))
                    .child(micro("PREVIEW", th.text_tertiary()))
                    .child(one_line(
                        "Publication-ready, WYSIWYG output",
                        12.0,
                        600.0,
                        th.text_primary(),
                    ))
                    .child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(10.0))
                            .text_color(th.text_tertiary())
                            .child(dimensions),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .gap(px(6.0))
                            .pt(px(2.0))
                            .child(
                                div()
                                    .h(px(20.0))
                                    .px(px(7.0))
                                    .rounded(px(5.0))
                                    .border_1()
                                    .border_color(th.border_subtle())
                                    .bg(th.bg_input())
                                    .flex()
                                    .items_center()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.0))
                                    .font_weight(FontWeight(500.0))
                                    .text_color(th.text_secondary())
                                    .child("Layout overrides"),
                            )
                            .child(
                                div()
                                    .h(px(20.0))
                                    .px(px(7.0))
                                    .rounded(px(5.0))
                                    .border_1()
                                    .border_color(th.border_subtle())
                                    .bg(th.bg_input())
                                    .flex()
                                    .items_center()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.0))
                                    .font_weight(FontWeight(500.0))
                                    .text_color(th.text_secondary())
                                    .child("Annotations + drawings"),
                            ),
                    ),
            );

        // Format cards.
        let mut formats = div().h(px(52.0)).w_full().flex().flex_row().gap(px(8.0));
        for (i, fmt) in ex.formats.iter().enumerate() {
            let active = i == self.export_format;
            let mut card = div()
                .id(SharedString::from(format!("export-format-{}", i)))
                .flex_1()
                .h(px(52.0))
                .rounded(px(8.0))
                .border_1()
                .border_color(if active {
                    th.accent_border()
                } else {
                    th.border_subtle()
                })
                .bg(if active {
                    th.accent_soft()
                } else {
                    th.bg_input()
                })
                .flex()
                .flex_col()
                .items_center()
                .justify_center()
                .gap(px(2.0))
                .cursor_pointer()
                .on_click(on(cx, Act::SetExportFormat(i)))
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(11.5))
                        .font_weight(FontWeight(600.0))
                        .text_color(if active {
                            th.accent_text()
                        } else {
                            th.text_primary()
                        })
                        .child(fmt.name.clone()),
                )
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .child(fmt.kind.clone()),
                );
            if active {
                card = card.border_color(th.accent());
            }
            formats = formats.child(card);
        }

        let format_header = div()
            .h(px(18.0))
            .w_full()
            .flex()
            .flex_row()
            .items_center()
            .justify_between()
            .child(one_line("Format", 11.0, 600.0, th.text_secondary()))
            .child(one_line(
                "Export all graphs...",
                10.5,
                500.0,
                th.accent_text(),
            ));

        // Size inputs.
        let width_focus = matches!(
            self.editing.as_ref().map(|e| &e.target),
            Some(crate::EditTarget::ExportWidth)
        );
        let height_focus = matches!(
            self.editing.as_ref().map(|e| &e.target),
            Some(crate::EditTarget::ExportHeight)
        );
        let resolution_focus = matches!(
            self.editing.as_ref().map(|e| &e.target),
            Some(crate::EditTarget::ExportResolution)
        );
        let size_row = div()
            .h(px(48.0))
            .w_full()
            .flex()
            .flex_row()
            .gap(px(10.0))
            .child(
                div()
                    .id("export-width")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "export.field:width"))
                    .child(size_field(
                        "Width",
                        &ex.width_mm,
                        "mm",
                        150.0,
                        th,
                        if width_focus {
                            Some(&self.text_input)
                        } else {
                            None
                        },
                    )),
            )
            .child(
                div()
                    .id("export-height")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "export.field:height"))
                    .child(size_field(
                        "Height",
                        &ex.height_mm,
                        "mm",
                        150.0,
                        th,
                        if height_focus {
                            Some(&self.text_input)
                        } else {
                            None
                        },
                    )),
            )
            .child(
                div()
                    .id("export-resolution")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "export.field:resolution"))
                    .child(size_field(
                        "Resolution",
                        &ex.resolution,
                        "DPI",
                        150.0,
                        th,
                        if resolution_focus {
                            Some(&self.text_input)
                        } else {
                            None
                        },
                    )),
            )
            .child(
                div()
                    .flex_1()
                    .flex()
                    .flex_col()
                    .gap(px(5.0))
                    .child(one_line(
                        "Preserve zoom / pan",
                        10.5,
                        400.0,
                        th.text_secondary(),
                    ))
                    .child(
                        div()
                            .h(px(28.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(8.0))
                            .child(
                                div()
                                    .id("export-preserve-zoom")
                                    .cursor_pointer()
                                    .on_click(on(cx, Act::ToggleExportFlag(0)))
                                    .child(toggle(ex.preserve_zoom, th)),
                            )
                            .child(one_line(
                                if ex.preserve_zoom { "On" } else { "Off" },
                                10.5,
                                400.0,
                                th.text_secondary(),
                            )),
                    ),
            );

        // Options checkboxes.
        let options = div()
            .w_full()
            .flex()
            .flex_col()
            .gap(px(6.0))
            .child(one_line("Options", 11.0, 600.0, th.text_secondary()))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .gap(px(8.0))
                    .child(checkbox(
                        cx,
                        "exp-transparent",
                        "Transparent background",
                        ex.transparent,
                        th,
                        Act::ToggleExportFlag(1),
                    ))
                    .child(checkbox(
                        cx,
                        "exp-whiteprint",
                        "White print background",
                        ex.white_print,
                        th,
                        Act::ToggleExportFlag(2),
                    )),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .gap(px(8.0))
                    .child(checkbox(
                        cx,
                        "exp-grid",
                        "Include grid lines",
                        ex.include_grid,
                        th,
                        Act::ToggleExportFlag(3),
                    ))
                    .child(checkbox(
                        cx,
                        "exp-aspect",
                        "Match on-screen proportions",
                        ex.match_aspect,
                        th,
                        Act::ToggleExportFlag(4),
                    )),
            );

        // Save to.
        let save_to = div()
            .w_full()
            .flex()
            .flex_col()
            .gap(px(5.0))
            .child(one_line("Save to", 10.5, 400.0, th.text_secondary()))
            .child(
                div()
                    .h(px(28.0))
                    .w_full()
                    .flex()
                    .flex_row()
                    .gap(px(8.0))
                    .child(
                        div()
                            .id("export-save-to")
                            .cursor_pointer()
                            .on_click(on_ui(cx, "export.field:save_to"))
                            .flex_1()
                            .min_w(px(0.0))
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
                            .child(icon("folder-open", 13.0, th.text_tertiary()))
                            .child(
                                if matches!(
                                    self.editing.as_ref().map(|e| &e.target),
                                    Some(crate::EditTarget::ExportSaveTo)
                                ) {
                                    gm_ui::active_input(&self.text_input, th, true, 10.5)
                                        .into_any_element()
                                } else {
                                    div()
                                        .font_family(FONT_MONO)
                                        .text_size(px(10.5))
                                        .text_color(th.text_primary())
                                        .whitespace_nowrap()
                                        .overflow_hidden()
                                        .child(ex.save_to.clone())
                                        .into_any_element()
                                },
                            ),
                    )
                    .child(
                        div()
                            .id("export-choose")
                            .h(px(28.0))
                            .px(px(10.0))
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .flex()
                            .items_center()
                            .cursor_pointer()
                            .font_family(FONT_SANS)
                            .text_size(px(11.5))
                            .font_weight(FontWeight(500.0))
                            .text_color(th.text_primary())
                            .on_click(on_ui(cx, "export.choose"))
                            .child("Choose..."),
                    ),
            );

        let body = div()
            .flex_1()
            .min_h(px(0.0))
            .w_full()
            .px(px(20.0))
            .pt(px(16.0))
            .flex()
            .flex_col()
            .gap(px(14.0))
            .child(preview)
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap(px(6.0))
                    .child(format_header)
                    .child(formats),
            )
            .child(size_row)
            .child(options)
            .child(save_to);

        // Footer.
        let footer = div()
            .h(px(54.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .px(px(20.0))
            .rounded_b(px(14.0))
            .bg(if th.light {
                th.bg_card()
            } else {
                rgb(0x101823)
            })
            .border_t_1()
            .border_color(th.border_subtle())
            .child(icon("info", 13.0, th.text_tertiary()))
            .child(
                div()
                    .flex_1()
                    .font_family(FONT_SANS)
                    .text_size(px(11.0))
                    .text_color(th.text_tertiary())
                    .child("Honours export defaults & WYSIWYG overrides"),
            )
            .child(
                button("export-cancel", "Cancel", None, ButtonKind::Outline, th)
                    .on_click(on(cx, Act::CloseExport)),
            )
            .child(
                button(
                    "export-confirm",
                    format!("Export {}", active_format),
                    Some("download"),
                    ButtonKind::Filled,
                    th,
                )
                .on_click(on(cx, Act::ConfirmExport)),
            );

        div()
            .occlude()
            .w(px(684.0))
            .h(px(558.0))
            .rounded(px(14.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(if th.light {
                th.bg_panel()
            } else {
                rgb(0x141E2B)
            })
            .shadow_lg()
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(header)
            .child(div().h(px(1.0)).w_full().flex_none().bg(th.border_subtle()))
            .child(body)
            .child(footer)
    }

    pub(crate) fn render_export_overlay(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
        let backdrop = div()
            .id("export-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .bg(rgba(0x04080EB8))
            .on_click(on(cx, Act::CloseExport));
        let dialog = self.render_export_dialog(cx, th);
        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .flex()
            .items_center()
            .justify_center()
            .child(backdrop)
            .child(dialog)
            .into_any_element()
    }

    pub(crate) fn menu_left_for(&self, menu: MenuId) -> f32 {
        match menu {
            MenuId::File => 146.0,
            MenuId::Edit => 188.0,
            MenuId::Data => 231.0,
            MenuId::Graph => 279.0,
            MenuId::Analyze => 336.0,
            MenuId::Export => 405.0,
            MenuId::View => 465.0,
            MenuId::Tools => 515.0,
            MenuId::Help => 568.0,
        }
    }
}

fn size_field(
    label: &'static str,
    value: &str,
    unit: &'static str,
    width: f32,
    th: Theme,
    input_state: Option<&Entity<TextInputState>>,
) -> Div {
    div()
        .w(px(width))
        .flex_none()
        .flex()
        .flex_col()
        .gap(px(5.0))
        .child(one_line(label, 10.5, 400.0, th.text_secondary()))
        .child(
            div()
                .h(px(28.0))
                .w_full()
                .rounded(px(6.0))
                .border_1()
                .border_color(if input_state.is_some() {
                    th.accent()
                } else {
                    th.border_subtle()
                })
                .bg(th.bg_input())
                .px(px(8.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(if let Some(state) = input_state {
                    gm_ui::active_input(state, th, true, 11.5).into_any_element()
                } else {
                    div()
                        .font_family(FONT_MONO)
                        .text_size(px(11.5))
                        .text_color(th.text_primary())
                        .child(value.to_string())
                        .into_any_element()
                })
                .child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(10.0))
                        .text_color(th.text_tertiary())
                        .child(unit),
                ),
        )
}

fn checkbox(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: &'static str,
    label: &'static str,
    checked: bool,
    th: Theme,
    act: Act,
) -> Stateful<Div> {
    let mut box_el = div()
        .size(px(14.0))
        .rounded(px(3.0))
        .border_1()
        .border_color(if checked {
            th.accent()
        } else {
            th.border_strong()
        })
        .flex()
        .items_center()
        .justify_center();
    if checked {
        box_el = box_el
            .bg(th.accent())
            .child(icon("check", 11.0, th.on_accent()));
    } else {
        box_el = box_el.bg(th.bg_input());
    }
    div()
        .id(id)
        .flex_1()
        .h(px(24.0))
        .flex()
        .flex_row()
        .items_center()
        .gap(px(7.0))
        .cursor_pointer()
        .on_click(on(cx, act))
        .child(box_el)
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .text_color(th.text_secondary())
                .child(label),
        )
}

fn render_export_preview(fig: &gm_bridge::Figure, ex: &gm_bridge::ExportDialog, th: Theme) -> Div {
    let mut preview_fig = fig.clone();
    if let Ok(width) = ex.width_mm.parse::<f64>()
        && width > 0.0
    {
        preview_fig.width_mm = width;
    }
    if !ex.match_aspect
        && let Ok(height) = ex.height_mm.parse::<f64>()
        && height > 0.0
    {
        preview_fig.height_mm = height;
    }
    preview_fig.show_grid = ex.include_grid;
    if ex.white_print {
        preview_fig.paper_label = format!(
            "White · {:.0} × {:.0} mm",
            preview_fig.width_mm, preview_fig.height_mm
        );
    }
    let (paper_w, paper_h) = gm_figure::paper_size(&preview_fig);
    let scale = (156.0 / paper_w.max(1.0))
        .min(92.0 / paper_h.max(1.0))
        .clamp(0.05, 4.0);
    let opts = gm_figure::FigureRenderOptions {
        selected: false,
        show_readout: false,
        editing: false,
        edit_text: None,
        handle_labels: false,
        page_scale: scale,
        transparent: ex.transparent,
    };
    let paper = gm_figure::render_paper(&preview_fig, th, &opts);
    div()
        .w(px(172.0))
        .h(px(104.0))
        .flex_none()
        .rounded(px(4.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(if ex.transparent {
            th.bg_input()
        } else {
            rgb(if ex.white_print { 0xFFFFFF } else { 0xFCFCF8 })
        })
        .relative()
        .overflow_hidden()
        .flex()
        .items_center()
        .justify_center()
        .child(paper)
}

#[allow(dead_code)]
fn _unused(_: Bounds<Pixels>, _: &mut Window, _: &[f32; 2], _: Point<Pixels>) {}

pub(crate) fn render_custom_modal(
    cx: &mut gpui::Context<GraphMatrixApp>,
    title: &str,
    body: AnyElement,
    footer: AnyElement,
    backdrop_action: &str,
    subtitle: &str,
    th: Theme,
) -> AnyElement {
    let backdrop_action = backdrop_action.to_string();
    let backdrop = div()
        .id("custom-modal-backdrop")
        .occlude()
        .absolute()
        .left(px(0.0))
        .top(px(0.0))
        .size_full()
        .bg(rgba(0x04080EB8))
        .on_click(on_ui(cx, backdrop_action));
    let panel = div()
        .absolute()
        .left(relative(0.5))
        .top(px(110.0))
        .w(px(760.0))
        .ml(px(-380.0))
        .max_h(px(620.0))
        .rounded(px(12.0))
        .border_1()
        .border_color(th.border_strong())
        .bg(th.bg_popover())
        .shadow_lg()
        .flex()
        .flex_col()
        .overflow_hidden()
        .child(
            div()
                .h(px(48.0))
                .flex_none()
                .px(px(16.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(8.0))
                .border_b_1()
                .border_color(th.border_subtle())
                .child(one_line(title.to_string(), 13.0, 600.0, th.text_primary()))
                .child(one_line(
                    subtitle.to_string(),
                    10.0,
                    400.0,
                    th.text_tertiary(),
                ))
                .child(div().flex_1())
                .child(
                    div()
                        .id("custom-modal-close")
                        .cursor_pointer()
                        .on_click(on_ui(cx, "netcdf.cancel"))
                        .child(icon("x", 14.0, th.text_tertiary())),
                ),
        )
        .child(
            div()
                .flex_1()
                .min_h(px(0.0))
                .px(px(16.0))
                .py(px(12.0))
                .overflow_hidden()
                .child(body),
        )
        .child(
            div()
                .h(px(48.0))
                .flex_none()
                .px(px(16.0))
                .flex()
                .flex_row()
                .items_center()
                .border_t_1()
                .border_color(th.border_subtle())
                .child(footer),
        );
    div()
        .absolute()
        .left(px(0.0))
        .top(px(0.0))
        .size_full()
        .child(backdrop)
        .child(panel)
        .into_any_element()
}

impl GraphMatrixApp {
    pub(crate) fn render_modal_overlay(&mut self, cx: &mut gpui::Context<Self>) -> AnyElement {
        let th = self.theme();
        let Some(modal) = self.modal.clone() else {
            return div().into_any_element();
        };
        let backdrop = div()
            .id("modal-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .bg(rgba(0x04080EB8))
            .on_click(on_ui(cx, "modal.cancel"));

        let (title, body, footer): (String, AnyElement, AnyElement) = match modal {
            Modal::Palette(p) => {
                let items = self.filtered_palette_items(&p.query);
                let shown: Vec<AnyElement> = items
                    .iter()
                    .enumerate()
                    .take(14)
                    .map(|(i, item)| {
                        let selected = i == p.selected.min(items.len().saturating_sub(1));
                        let mut row = div()
                            .id(SharedString::from(format!("pal-item-{i}")))
                            .h(px(32.0))
                            .w_full()
                            .px(px(10.0))
                            .rounded(px(6.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(8.0))
                            .cursor_pointer()
                            .hover(move |s| s.bg(th.bg_hover()))
                            .on_click(on_ui(cx, format!("palette.item:{i}")))
                            .child(icon(
                                "chevron-right",
                                12.0,
                                if selected {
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
                                    .font_weight(FontWeight(if selected { 600.0 } else { 500.0 }))
                                    .text_color(if selected {
                                        th.accent_text()
                                    } else {
                                        th.text_primary()
                                    })
                                    .child(item.label),
                            )
                            .child(
                                div()
                                    .font_family(FONT_MONO)
                                    .text_size(px(9.5))
                                    .text_color(th.text_tertiary())
                                    .child(item.hint),
                            );
                        if selected {
                            row = row
                                .bg(th.accent_soft())
                                .border_1()
                                .border_color(th.accent_border());
                        }
                        row.into_any_element()
                    })
                    .collect();
                let body = div()
                    .flex()
                    .flex_col()
                    .gap(px(6.0))
                    .child(
                        div()
                            .h(px(32.0))
                            .w_full()
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(th.accent())
                            .bg(th.bg_input())
                            .px(px(9.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(6.0))
                            .child(icon("search", 13.0, th.text_tertiary()))
                            .child(if self.input_active {
                                div()
                                    .flex_1()
                                    .min_w(px(0.0))
                                    .child(gm_ui::active_input(&self.text_input, th, true, 11.5))
                                    .into_any_element()
                            } else {
                                div()
                                    .font_family(FONT_MONO)
                                    .text_size(px(11.5))
                                    .text_color(if p.query.is_empty() {
                                        th.text_tertiary()
                                    } else {
                                        th.text_primary()
                                    })
                                    .child(if p.query.is_empty() {
                                        "Type a command…".to_string()
                                    } else {
                                        p.query.clone()
                                    })
                                    .into_any_element()
                            }),
                    )
                    .child(div().h(px(1.0)).w_full().bg(th.border_subtle()))
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .gap(px(2.0))
                            .max_h(px(360.0))
                            .overflow_hidden()
                            .children(shown),
                    )
                    .child(
                        div()
                            .pt(px(4.0))
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child(format!(
                                "{} commands · ↑↓ navigate · Enter run · Esc close",
                                items.len()
                            )),
                    )
                    .into_any_element();
                let footer = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_end()
                    .child(
                        button("palette-close", "Close", None, ButtonKind::Outline, th)
                            .on_click(on_ui(cx, "modal.cancel")),
                    )
                    .into_any_element();
                ("Command palette".to_string(), body, footer)
            }
            Modal::Picker(p) => {
                let options: Vec<AnyElement> = p
                    .options
                    .iter()
                    .enumerate()
                    .map(|(i, option)| {
                        let active = i == p.current;
                        let mut row = div()
                            .id(SharedString::from(format!("picker-{i}")))
                            .h(px(32.0))
                            .w_full()
                            .px(px(10.0))
                            .rounded(px(6.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .gap(px(8.0))
                            .cursor_pointer()
                            .hover(move |s| s.bg(th.bg_hover()))
                            .on_click(on_ui(cx, format!("picker.item:{i}")))
                            .child(
                                div()
                                    .size(px(12.0))
                                    .rounded_full()
                                    .border_1()
                                    .border_color(if active {
                                        th.accent()
                                    } else {
                                        th.border_strong()
                                    })
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .when(active, |d| {
                                        d.child(div().size(px(6.0)).rounded_full().bg(th.accent()))
                                    }),
                            )
                            .child(
                                div()
                                    .flex_1()
                                    .font_family(FONT_SANS)
                                    .text_size(px(12.0))
                                    .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
                                    .text_color(if active {
                                        th.accent_text()
                                    } else {
                                        th.text_primary()
                                    })
                                    .child(option.clone()),
                            );
                        if active {
                            row = row.bg(th.accent_soft());
                        }
                        row.into_any_element()
                    })
                    .collect();
                let body = div()
                    .flex()
                    .flex_col()
                    .gap(px(3.0))
                    .max_h(px(340.0))
                    .overflow_hidden()
                    .children(options)
                    .into_any_element();
                let footer = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_end()
                    .gap(px(8.0))
                    .child(
                        button("picker-cancel", "Cancel", None, ButtonKind::Outline, th)
                            .on_click(on_ui(cx, "modal.cancel")),
                    )
                    .child(
                        button("picker-ok", "Apply", Some("check"), ButtonKind::Filled, th)
                            .on_click(on_ui(cx, "modal.submit")),
                    )
                    .into_any_element();
                (p.title, body, footer)
            }
            Modal::Form(form) => {
                let mut fields = div().flex().flex_col().gap(px(8.0));
                for (i, field) in form.fields.iter().enumerate() {
                    let active = i == form.active;
                    let border = if active {
                        th.accent()
                    } else {
                        th.border_subtle()
                    };
                    let is_select = !field.options.is_empty();
                    let control: AnyElement = if is_select {
                        div()
                            .id(SharedString::from(format!("form-field-{i}")))
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("form.field:{i}")))
                            .child(
                                div()
                                    .h(px(30.0))
                                    .w_full()
                                    .rounded(px(6.0))
                                    .border_1()
                                    .border_color(border)
                                    .bg(th.bg_input())
                                    .px(px(9.0))
                                    .flex()
                                    .flex_row()
                                    .items_center()
                                    .justify_between()
                                    .font_family(FONT_SANS)
                                    .text_size(px(11.5))
                                    .text_color(th.text_primary())
                                    .child(field.value.clone())
                                    .child(icon("chevrons-up-down", 13.0, th.text_tertiary())),
                            )
                            .into_any_element()
                    } else {
                        div()
                            .id(SharedString::from(format!("form-field-{i}")))
                            .cursor_pointer()
                            .on_click(on_ui(cx, format!("form.field:{i}")))
                            .child({
                                let value_el: AnyElement = if active {
                                    gm_ui::active_input(&self.text_input, th, field.mono, 11.5)
                                        .into_any_element()
                                } else {
                                    div()
                                        .flex()
                                        .flex_row()
                                        .items_center()
                                        .gap(px(1.0))
                                        .whitespace_nowrap()
                                        .child(if field.value.is_empty() {
                                            "—".to_string()
                                        } else {
                                            field.value.clone()
                                        })
                                        .into_any_element()
                                };
                                div()
                                    .h(px(30.0))
                                    .w_full()
                                    .rounded(px(6.0))
                                    .border_1()
                                    .border_color(border)
                                    .bg(th.bg_input())
                                    .px(px(9.0))
                                    .flex()
                                    .flex_row()
                                    .items_center()
                                    .font_family(if field.mono { FONT_MONO } else { FONT_SANS })
                                    .text_size(px(11.5))
                                    .text_color(if field.value.is_empty() {
                                        th.text_tertiary()
                                    } else {
                                        th.text_primary()
                                    })
                                    .whitespace_nowrap()
                                    .overflow_hidden()
                                    .child(value_el)
                            })
                            .into_any_element()
                    };
                    let mut field_el = div()
                        .flex()
                        .flex_col()
                        .gap(px(4.0))
                        .child(
                            div()
                                .font_family(FONT_SANS)
                                .text_size(px(10.5))
                                .text_color(th.text_secondary())
                                .child(field.label.clone()),
                        )
                        .child(control);
                    if is_select {
                        let mut choices = div().flex().flex_row().flex_wrap().gap(px(4.0));
                        for (opt_idx, option) in field.options.iter().enumerate() {
                            let selected = option == &field.value;
                            choices = choices.child(
                                div()
                                    .id(SharedString::from(format!("form-choice-{i}-{opt_idx}")))
                                    .cursor_pointer()
                                    .on_click(on_ui(cx, format!("form.pick:{i}:{opt_idx}")))
                                    .h(px(23.0))
                                    .px(px(7.0))
                                    .rounded(px(5.0))
                                    .border_1()
                                    .border_color(if selected {
                                        th.accent()
                                    } else {
                                        th.border_subtle()
                                    })
                                    .bg(if selected {
                                        th.accent_soft()
                                    } else {
                                        th.bg_card()
                                    })
                                    .flex()
                                    .items_center()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.0))
                                    .font_weight(FontWeight(if selected { 600.0 } else { 400.0 }))
                                    .text_color(if selected {
                                        th.accent_text()
                                    } else {
                                        th.text_secondary()
                                    })
                                    .child(option.clone()),
                            );
                        }
                        field_el = field_el.child(choices);
                    }
                    fields = fields.child(field_el);
                }
                let submit_label = match form.action {
                    FormAction::OpenProject => "Open project",
                    FormAction::SaveAs => "Save project",
                    FormAction::ImportData => "Import",
                    FormAction::ExportTable | FormAction::ExportWorksheetCsv => "Export CSV",
                    FormAction::ExportOrigin => "Export Origin project",
                    FormAction::TemplateSave => "Save template",
                    FormAction::TemplateApply => "Apply template",
                    FormAction::Digitize => "Digitize",
                    FormAction::LiveStart => "Start live feed",
                    FormAction::BatchImport => "Import files",
                    FormAction::BatchAnalysis => "Run batch",
                    FormAction::CreateVersion => "Create version",
                    FormAction::RenameObject => "Rename",
                    FormAction::AddPlot => "Add plot",
                    FormAction::ExportDestination => "Use path",
                    FormAction::SaveMacro => "Save macro",
                    FormAction::ExportAll => "Export all",
                    FormAction::NewProjectName => "Create project",
                    FormAction::ColumnName => "Rename column",
                    FormAction::ColumnUnits => "Set units",
                    FormAction::ColumnComment => "Set comment",
                    FormAction::ColumnType => "Set type",
                    FormAction::ColumnDecimals => "Set decimals",
                    FormAction::ColumnFormula => "Apply formula",
                    FormAction::ColumnFill => "Fill column",
                    FormAction::ColumnFillFormula => "Fill column",
                    FormAction::InsertColumnNamed => "Insert column",
                    FormAction::InsertRowsCount => "Insert rows",
                    FormAction::AddHRefLine | FormAction::AddVRefLine => "Add reference line",
                    FormAction::AxisWidth => "Apply thickness",
                    FormAction::ColumnTimezone
                    | FormAction::ColumnDateFormat
                    | FormAction::ColumnDateLocale
                    | FormAction::DateAxisTimezone
                    | FormAction::DateAxisFormat
                    | FormAction::DateAxisLocale
                    | FormAction::DateRange
                    | FormAction::InsetTitle
                    | FormAction::CompositionField(_) => "Apply",
                    FormAction::ComposeFigure => "Compose figure",
                    FormAction::RecipeEdit => "Save recipe",
                };
                let mut body = div()
                    .flex()
                    .flex_col()
                    .gap(px(10.0))
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(11.0))
                            .line_height(px(16.0))
                            .text_color(th.text_secondary())
                            .child(form.intro.clone()),
                    )
                    .children(if form.fields.is_empty() {
                        None
                    } else {
                        Some(fields)
                    });
                if let Some(result) = &form.result {
                    body = body.child(
                        div()
                            .w_full()
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(th.accent_border())
                            .bg(th.accent_soft())
                            .px(px(10.0))
                            .py(px(8.0))
                            .font_family(FONT_MONO)
                            .text_size(px(10.5))
                            .text_color(th.accent_text())
                            .child(result.clone()),
                    );
                }
                body = body.child(
                    div()
                        .font_family(FONT_SANS)
                        .text_size(px(9.5))
                        .text_color(th.text_tertiary())
                        .child("Tab / ↑↓ switch fields · Enter submit · Esc cancel"),
                );
                let footer = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_end()
                    .gap(px(8.0))
                    .child(
                        button("form-cancel", "Cancel", None, ButtonKind::Outline, th)
                            .on_click(on_ui(cx, "modal.cancel")),
                    )
                    .child(
                        button(
                            "form-submit",
                            submit_label,
                            Some("check"),
                            ButtonKind::Filled,
                            th,
                        )
                        .on_click(on_ui(cx, "modal.submit")),
                    )
                    .into_any_element();
                (form.title, body.into_any_element(), footer)
            }
            Modal::Confirm(c) => {
                let body = div()
                    .flex()
                    .flex_col()
                    .gap(px(10.0))
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(12.0))
                            .line_height(px(18.0))
                            .text_color(th.text_secondary())
                            .child(c.message.clone()),
                    )
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child("Enter confirm · Esc cancel"),
                    )
                    .into_any_element();
                let variant = matches!(c.action, ConfirmAction::DeleteObject);
                let confirm_label = match c.action {
                    ConfirmAction::DeleteObject => "Delete",
                    ConfirmAction::InstallUpdate { .. } => "Install update",
                    _ => "Confirm",
                };
                let footer = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_end()
                    .gap(px(8.0))
                    .child(
                        button("confirm-cancel", "Cancel", None, ButtonKind::Outline, th)
                            .on_click(on_ui(cx, "modal.cancel")),
                    )
                    .child(
                        button(
                            "confirm-ok",
                            confirm_label,
                            Some("check"),
                            if variant {
                                ButtonKind::Danger
                            } else {
                                ButtonKind::Filled
                            },
                            th,
                        )
                        .on_click(on_ui(cx, "modal.confirm")),
                    )
                    .into_any_element();
                (c.title, body, footer)
            }
            Modal::Info(info) => {
                let mut body = div().flex().flex_col().gap(px(5.0));
                for line in &info.lines {
                    body = body.child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(11.0))
                            .line_height(px(16.0))
                            .text_color(th.text_secondary())
                            .child(line.clone()),
                    );
                }
                let footer = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_end()
                    .child(
                        button("info-close", "Close", Some("check"), ButtonKind::Filled, th)
                            .on_click(on_ui(cx, "modal.cancel")),
                    )
                    .into_any_element();
                (info.title, body.into_any_element(), footer)
            }
            Modal::Preferences(p) => {
                let mut fields = div().flex().flex_col().gap(px(8.0));
                for (i, field) in p.fields.iter().enumerate() {
                    if field.label == "Autosave interval (minutes)" && !self.prefs.autosave {
                        continue;
                    }
                    let active = p.active_toggle.is_none() && i == p.active_field;
                    let label = field.label.clone();
                    if label == "UI refresh rate (Hz)" {
                        let options = ["Native", "30", "60", "90"];
                        let mut choices = div().flex().flex_row().items_center().gap(px(4.0));
                        for (opt_idx, option) in options.iter().enumerate() {
                            let selected = field.value == *option;
                            choices = choices.child(
                                div()
                                    .id(SharedString::from(format!("prefs-refresh-{opt_idx}")))
                                    .h(px(26.0))
                                    .flex_1()
                                    .rounded(px(6.0))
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
                                    .cursor_pointer()
                                    .on_click(on_ui(cx, format!("prefs.pick:{i}:{opt_idx}")))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .font_family(FONT_SANS)
                                    .text_size(px(11.0))
                                    .text_color(if selected {
                                        th.accent_text()
                                    } else {
                                        th.text_primary()
                                    })
                                    .child(*option),
                            );
                        }
                        fields = fields.child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(4.0))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(th.text_secondary())
                                        .child(label),
                                )
                                .child(choices),
                        );
                    } else if label == "Date format" {
                        let options: Vec<String> = if field.options.is_empty() {
                            crate::actions::DATE_FORMAT_OPTIONS
                                .iter()
                                .map(|s| (*s).to_string())
                                .collect()
                        } else {
                            field.options.clone()
                        };
                        let mut choices = div()
                            .flex()
                            .flex_row()
                            .flex_wrap()
                            .items_center()
                            .gap(px(4.0));
                        for (opt_idx, option) in options.iter().enumerate() {
                            let selected = field.value == *option;
                            choices = choices.child(
                                div()
                                    .id(SharedString::from(format!("prefs-datefmt-{opt_idx}")))
                                    .h(px(24.0))
                                    .px(px(7.0))
                                    .rounded(px(6.0))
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
                                    .cursor_pointer()
                                    .on_click(on_ui(cx, format!("prefs.pick:{i}:{opt_idx}")))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.5))
                                    .text_color(if selected {
                                        th.accent_text()
                                    } else {
                                        th.text_primary()
                                    })
                                    .child(option.clone()),
                            );
                        }
                        fields = fields.child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(4.0))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(th.text_secondary())
                                        .child(label),
                                )
                                .child(choices),
                        );
                    } else if label == "Canvas theme" {
                        fields = fields.child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(4.0))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(th.text_secondary())
                                        .child(label),
                                )
                                .child(
                                    div()
                                        .id("prefs-canvas-theme")
                                        .cursor_pointer()
                                        .on_click(on_ui(cx, format!("prefs.cycle:{i}")))
                                        .child(gm_ui::input_box_with_state(
                                            field.value.clone(),
                                            th,
                                            active,
                                            false,
                                            if active { Some(&self.text_input) } else { None },
                                        )),
                                ),
                        );
                    } else if label == "Axis label gap (px)" {
                        fields = fields.child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(4.0))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(th.text_secondary())
                                        .child(label),
                                )
                                .child(
                                    div()
                                        .flex()
                                        .flex_row()
                                        .items_center()
                                        .gap(px(6.0))
                                        .child(
                                            div()
                                                .flex_1()
                                                .id(SharedString::from(format!("prefs-field-{i}")))
                                                .cursor_pointer()
                                                .on_click(on_ui(cx, format!("prefs.field:{i}")))
                                                .child(gm_ui::input_box_with_state(
                                                    field.value.clone(),
                                                    th,
                                                    active,
                                                    field.mono,
                                                    if active {
                                                        Some(&self.text_input)
                                                    } else {
                                                        None
                                                    },
                                                )),
                                        )
                                        .child(prefs_reset_button(
                                            "prefs-reset-axis-gap".into(),
                                            "prefs.reset_gap".into(),
                                            th,
                                            cx,
                                        )),
                                ),
                        );
                    } else {
                        fields = fields.child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(4.0))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(th.text_secondary())
                                        .child(label),
                                )
                                .child(
                                    div()
                                        .id(SharedString::from(format!("prefs-field-{i}")))
                                        .cursor_pointer()
                                        .on_click(on_ui(cx, format!("prefs.field:{i}")))
                                        .child(gm_ui::input_box_with_state(
                                            field.value.clone(),
                                            th,
                                            active,
                                            field.mono,
                                            if active { Some(&self.text_input) } else { None },
                                        )),
                                ),
                        );
                    }
                }
                let mut toggles = div().flex().flex_col().gap(px(6.0));
                for (i, (label, on)) in p.toggles.iter().enumerate() {
                    let active = p.active_toggle == Some(i);
                    let mut row = div()
                        .id(SharedString::from(format!("prefs-toggle-{i}")))
                        .h(px(28.0))
                        .px(px(8.0))
                        .rounded(px(6.0))
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(8.0))
                        .cursor_pointer()
                        .on_click(on_ui(cx, format!("prefs.toggle:{i}")))
                        .child(toggle(*on, th))
                        .child(
                            div()
                                .font_family(FONT_SANS)
                                .text_size(px(11.5))
                                .text_color(th.text_primary())
                                .child(label.clone()),
                        );
                    if active {
                        row = row.bg(th.accent_soft());
                    }
                    toggles = toggles.child(row);
                }
                let body = div()
                    .flex()
                    .flex_col()
                    .gap(px(10.0))
                    .child(div().flex().flex_col().gap(px(6.0)).child(micro_small("GENERAL", th.text_tertiary())).child(fields))
                    .child(div().flex().flex_col().gap(px(4.0)).child(micro_small("APPEARANCE & BEHAVIOUR", th.text_tertiary())).child(toggles))
                    .child(
                        div()
                            .font_family(FONT_SANS)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child("Click a switch to toggle · click the theme to cycle · UI zoom 50–200% · Axis gap 0–40 px · Enter saves · Esc cancels"),
                    )
                    .into_any_element();
                let footer = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_end()
                    .gap(px(8.0))
                    .child(
                        button(
                            "prefs-reset",
                            "Reset defaults",
                            None,
                            ButtonKind::Outline,
                            th,
                        )
                        .on_click(on_ui(cx, "prefs.reset")),
                    )
                    .child(
                        button("prefs-cancel", "Cancel", None, ButtonKind::Outline, th)
                            .on_click(on_ui(cx, "modal.cancel")),
                    )
                    .child(
                        button(
                            "prefs-save",
                            "Save preferences",
                            Some("check"),
                            ButtonKind::Filled,
                            th,
                        )
                        .on_click(on_ui(cx, "modal.submit")),
                    )
                    .into_any_element();
                ("Preferences".to_string(), body, footer)
            }
        };

        let header = div()
            .h(px(50.0))
            .w_full()
            .flex_none()
            .flex()
            .flex_row()
            .items_center()
            .gap(px(8.0))
            .px(px(18.0))
            .border_b_1()
            .border_color(th.border_subtle())
            .child(
                div()
                    .size(px(26.0))
                    .rounded(px(6.0))
                    .bg(th.accent_soft())
                    .border_1()
                    .border_color(th.accent_border())
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(icon("command", 13.0, th.accent_text())),
            )
            .child(one_line(title, 13.5, 600.0, th.text_primary()))
            .child(div().flex_1())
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
                    .child("Esc"),
            )
            .child(
                div()
                    .id("modal-close")
                    .size(px(26.0))
                    .rounded(px(6.0))
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .on_click(on_ui(cx, "modal.cancel"))
                    .child(icon("x", 15.0, th.text_tertiary())),
            );

        let focus_ring = div()
            .occlude()
            .w(px(580.0))
            .rounded(px(12.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(th.bg_popover())
            .shadow_lg()
            .flex()
            .flex_col()
            .overflow_hidden()
            .child(header)
            .child(
                div()
                    .px(px(18.0))
                    .py(px(14.0))
                    .flex()
                    .flex_col()
                    .gap(px(10.0))
                    .child(body),
            )
            .child(
                div()
                    .px(px(18.0))
                    .py(px(12.0))
                    .border_t_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_card())
                    .child(footer),
            );

        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .flex()
            .items_center()
            .justify_center()
            .child(backdrop)
            .child(focus_ring)
            .into_any_element()
    }
}

impl GraphMatrixApp {
    pub(crate) fn render_context_overlay(
        &mut self,
        window: &Window,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let Some(menu) = self.context_menu.clone() else {
            return div().into_any_element();
        };
        let vp = window.viewport_size();
        let scale = gm_ui::ui_scale();
        let vw = vp.width.to_f64() as f32 / scale;
        let vh = vp.height.to_f64() as f32 / scale;
        let estimated_h = 44.0
            + menu
                .items
                .iter()
                .map(|item| if item.action.is_some() { 28.0 } else { 22.0 })
                .sum::<f32>();
        let x = menu.x.min(vw - 264.0).max(8.0);
        let y = menu.y.min(vh - estimated_h - 8.0).max(44.0);
        let backdrop = div()
            .id("ctx-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .on_click(on_ui(cx, "ctx.close"));
        let mut panel = div()
            .occlude()
            .absolute()
            .left(px(x))
            .top(px(y))
            .w(px(252.0))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(th.bg_popover())
            .shadow_lg()
            .py(px(5.0))
            .flex()
            .flex_col()
            .child(
                div()
                    .h(px(24.0))
                    .px(px(10.0))
                    .flex()
                    .items_center()
                    .child(micro_small(&menu.title, th.text_tertiary())),
            );
        for (i, item) in menu.items.iter().enumerate() {
            if let Some(action) = item.action.clone() {
                let color = if item.danger {
                    th.danger()
                } else {
                    th.text_primary()
                };
                let mut row = div()
                    .id(SharedString::from(format!("ctx-item-{i}")))
                    .h(px(28.0))
                    .w_full()
                    .px(px(10.0))
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(8.0))
                    .cursor_pointer()
                    .hover(move |s| s.bg(th.bg_hover()))
                    .on_click(on_ui(cx, action))
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_SANS)
                            .text_size(px(11.5))
                            .text_color(color)
                            .child(item.label.clone()),
                    );
                if let Some(shortcut) = &item.shortcut {
                    row = row.child(
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(9.5))
                            .text_color(th.text_tertiary())
                            .child(shortcut.clone()),
                    );
                }
                panel = panel.child(row);
            } else {
                panel = panel.child(
                    div()
                        .h(px(22.0))
                        .px(px(10.0))
                        .pt(px(5.0))
                        .flex()
                        .items_center()
                        .child(micro_small(&item.label, th.text_tertiary())),
                );
            }
        }
        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .child(backdrop)
            .child(panel)
            .into_any_element()
    }

    pub(crate) fn render_quick_settings_overlay(
        &mut self,
        window: &Window,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let Some(qs) = self.quick_settings.clone() else {
            return div().into_any_element();
        };
        let fig = self.active_figure().clone();
        let style = gm_figure::figure_style(&fig);
        let vp = window.viewport_size();
        let scale = gm_ui::ui_scale();
        let vw = vp.width.to_f64() as f32 / scale;
        let vh = vp.height.to_f64() as f32 / scale;
        let width = 248.0;
        let x = qs.x.min(vw - width - 8.0).max(8.0);
        let y = qs.y.min((vh - 360.0).max(48.0)).max(48.0);

        let title = match &qs.target {
            crate::QuickTarget::Title => "QUICK SETTINGS · TITLE".to_string(),
            crate::QuickTarget::Subtitle => "QUICK SETTINGS · SUBTITLE".to_string(),
            crate::QuickTarget::XTicks => "QUICK SETTINGS · X AXIS TICKS".to_string(),
            crate::QuickTarget::YTicks => "QUICK SETTINGS · Y AXIS TICKS".to_string(),
            crate::QuickTarget::XLabel => "QUICK SETTINGS · X AXIS LABEL".to_string(),
            crate::QuickTarget::YLabel => "QUICK SETTINGS · Y AXIS LABEL".to_string(),
            crate::QuickTarget::PlotArea => "QUICK SETTINGS · PLOT AREA".to_string(),
            crate::QuickTarget::Axes => "QUICK SETTINGS · AXES".to_string(),
            crate::QuickTarget::PlotSeries(index) => {
                let name = fig
                    .plots
                    .get(*index)
                    .map(|p| p.legend.clone())
                    .unwrap_or_default();
                format!("QUICK SETTINGS · SERIES · {name}")
            }
        };

        let mut panel = div()
            .occlude()
            .absolute()
            .left(px(x))
            .top(px(y))
            .w(px(width))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(th.bg_popover())
            .shadow_lg()
            .py(px(5.0))
            .flex()
            .flex_col()
            .child(
                div()
                    .h(px(24.0))
                    .px(px(10.0))
                    .flex()
                    .items_center()
                    .child(micro_small(&title, th.text_tertiary())),
            );

        match &qs.target {
            crate::QuickTarget::Title
            | crate::QuickTarget::Subtitle
            | crate::QuickTarget::XLabel
            | crate::QuickTarget::YLabel => {
                let (font_value, size_value) = match &qs.target {
                    crate::QuickTarget::Title => (fig.title_font.clone(), style.title_pt),
                    crate::QuickTarget::Subtitle => (fig.subtitle_font.clone(), style.subtitle_pt),
                    _ => (fig.label_font.clone(), style.label_pt),
                };
                panel = panel
                    .child(qs_row(
                        "Font",
                        qs_button(
                            cx,
                            "quick-font-toggle",
                            font_display(&font_value),
                            "quick.font_picker",
                            false,
                            th,
                        ),
                        th,
                    ))
                    .child(qs_row("Size", qs_size_control(cx, size_value, th), th));
            }
            crate::QuickTarget::XTicks | crate::QuickTarget::YTicks => {
                let is_x = matches!(qs.target, crate::QuickTarget::XTicks);
                let count = if is_x {
                    if fig.x_tick_count == 0 {
                        5
                    } else {
                        fig.x_tick_count
                    }
                } else if fig.y_tick_count == 0 {
                    4
                } else {
                    fig.y_tick_count
                };
                panel = panel
                    .child(qs_row(
                        "Font",
                        qs_button(
                            cx,
                            "quick-font-toggle",
                            font_display(&fig.tick_font),
                            "quick.font_picker",
                            false,
                            th,
                        ),
                        th,
                    ))
                    .child(qs_row("Size", qs_size_control(cx, style.tick_pt, th), th))
                    .child(qs_row(
                        "Major ticks",
                        qs_step_control(
                            cx,
                            "major-ticks",
                            count as f32,
                            "quick.ticks_down",
                            "quick.ticks_up",
                            th,
                        ),
                        th,
                    ))
                    .child(
                        div()
                            .h(px(30.0))
                            .px(px(10.0))
                            .flex()
                            .flex_row()
                            .items_center()
                            .justify_between()
                            .gap(px(8.0))
                            .child(
                                div()
                                    .font_family(FONT_SANS)
                                    .text_size(px(11.0))
                                    .text_color(th.text_secondary())
                                    .child("Minor ticks"),
                            )
                            .child(
                                div()
                                    .flex()
                                    .flex_row()
                                    .items_center()
                                    .gap(px(6.0))
                                    .child(qs_step_control(
                                        cx,
                                        "minor-ticks",
                                        if is_x {
                                            fig.x_minor_tick_count.clamp(1, 12) as f32
                                        } else {
                                            fig.y_minor_tick_count.clamp(1, 12) as f32
                                        },
                                        "quick.minor_ticks_down",
                                        "quick.minor_ticks_up",
                                        th,
                                    ))
                                    .child(
                                        div()
                                            .id("quick-minor-toggle")
                                            .cursor_pointer()
                                            .on_click(on_ui(cx, "quick.toggle_minor"))
                                            .child(toggle(fig.show_minor_ticks, th)),
                                    ),
                            ),
                    )
                    .child(qs_toggle_row(
                        cx,
                        "quick-plot-grid",
                        "Plot grid",
                        fig.show_grid,
                        "quick.toggle_grid",
                        th,
                    ));
                if is_x {
                    panel = panel.child(qs_row(
                        "Scale",
                        qs_button(
                            cx,
                            "quick-scale-toggle",
                            if fig.x_scale == "Log" {
                                "Log"
                            } else {
                                "Linear"
                            },
                            "quick.toggle_xscale",
                            fig.x_scale == "Log",
                            th,
                        ),
                        th,
                    ));
                } else {
                    panel = panel
                        .child(qs_toggle_row(
                            cx,
                            "quick-y-axis",
                            "Y axis",
                            fig.show_y_axis,
                            "quick.toggle_yaxis",
                            th,
                        ))
                        .child(qs_row(
                            "Scale",
                            qs_button(
                                cx,
                                "quick-scale-toggle",
                                if fig.y_scale == "Log" {
                                    "Log"
                                } else {
                                    "Linear"
                                },
                                "quick.toggle_yscale",
                                fig.y_scale == "Log",
                                th,
                            ),
                            th,
                        ));
                }
            }
            crate::QuickTarget::PlotArea => {
                panel = panel
                    .child(qs_toggle_row(
                        cx,
                        "quick-plot-grid",
                        "Plot grid",
                        fig.show_grid,
                        "quick.toggle_grid",
                        th,
                    ))
                    .child(qs_toggle_row(
                        cx,
                        "quick-minor-ticks",
                        "Minor ticks",
                        fig.show_minor_ticks,
                        "quick.toggle_minor",
                        th,
                    ))
                    .child(qs_row(
                        "X scale",
                        qs_button(
                            cx,
                            "quick-xscale-toggle",
                            if fig.x_scale == "Log" {
                                "Log"
                            } else {
                                "Linear"
                            },
                            "quick.toggle_xscale",
                            fig.x_scale == "Log",
                            th,
                        ),
                        th,
                    ))
                    .child(qs_row(
                        "Y scale",
                        qs_button(
                            cx,
                            "quick-yscale-toggle",
                            if fig.y_scale == "Log" {
                                "Log"
                            } else {
                                "Linear"
                            },
                            "quick.toggle_yscale",
                            fig.y_scale == "Log",
                            th,
                        ),
                        th,
                    ))
                    .child(qs_hint(
                        "Click a plotted line or point to edit that series.",
                        th,
                    ));
            }
            crate::QuickTarget::Axes => {
                let style_value = if fig.axis_style.eq_ignore_ascii_case("two-line") {
                    "two-line"
                } else if fig.axis_style.eq_ignore_ascii_case("box") {
                    "box"
                } else {
                    "l"
                };
                let style_label = match style_value {
                    "two-line" => "Two-line axes",
                    "box" => "Rectangle axes",
                    _ => "Default",
                };
                let tick_value = match fig.tick_direction.to_ascii_lowercase().as_str() {
                    "in" => "in",
                    "inout" | "middle" => "inout",
                    _ => "out",
                };
                let tick_label = match tick_value {
                    "in" => "In",
                    "inout" => "Middle",
                    _ => "Out",
                };
                let axis_hex = if fig.axis_color.trim().is_empty() {
                    "18222F".to_string()
                } else {
                    fig.axis_color.trim_start_matches('#').to_uppercase()
                };
                let axis_rgb = rgb(parse_hex_color(&axis_hex, 0x18222F));
                let color_control = div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(px(5.0))
                    .child(div().size(px(12.0)).rounded(px(3.0)).bg(axis_rgb))
                    .child(qs_button(
                        cx,
                        "quick-axis-color",
                        format!("#{axis_hex}"),
                        "quick.axis_color",
                        false,
                        th,
                    ));
                let editing_width = self
                    .editing
                    .as_ref()
                    .is_some_and(|e| matches!(e.target, EditTarget::AxisWidth));
                let width_text = self
                    .editing
                    .as_ref()
                    .filter(|e| matches!(e.target, EditTarget::AxisWidth))
                    .map(|e| e.text.clone())
                    .unwrap_or_else(|| format!("{:.1}", fig.axis_width));
                let width_control = div()
                    .id("quick-axis-width")
                    .cursor_pointer()
                    .on_click(on_ui(cx, "quick.axis_width"))
                    .w(px(76.0))
                    .h(px(22.0))
                    .rounded(px(5.0))
                    .border_1()
                    .border_color(if editing_width {
                        th.accent_border()
                    } else {
                        th.border_subtle()
                    })
                    .bg(th.bg_input())
                    .px(px(7.0))
                    .flex()
                    .items_center()
                    .child(if editing_width {
                        gm_ui::active_input(&self.text_input, th, true, 10.5).into_any_element()
                    } else {
                        div()
                            .font_family(FONT_MONO)
                            .text_size(px(10.5))
                            .text_color(th.text_primary())
                            .child(width_text)
                            .into_any_element()
                    });
                panel = panel.child(qs_row(
                    "Border style",
                    qs_button(
                        cx,
                        "quick-axis-style",
                        style_label,
                        "quick.axis_style_menu",
                        qs.axis_style_menu_open,
                        th,
                    ),
                    th,
                ));
                if qs.axis_style_menu_open {
                    let mut menu = div()
                        .flex()
                        .flex_col()
                        .mx(px(10.0))
                        .mb(px(4.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .py(px(2.0));
                    for (value, label) in [
                        ("l", "Default"),
                        ("two-line", "Two-line axes"),
                        ("box", "Rectangle axes"),
                    ] {
                        let active = style_value == value;
                        menu = menu.child(
                            div()
                                .id(SharedString::from(format!("quick-axis-style-{value}")))
                                .h(px(26.0))
                                .w_full()
                                .px(px(6.0))
                                .rounded(px(4.0))
                                .flex()
                                .flex_row()
                                .items_center()
                                .justify_between()
                                .gap(px(8.0))
                                .cursor_pointer()
                                .when(active, |d| d.bg(th.accent_soft()))
                                .on_click(on_ui(cx, format!("quick.axis_style:{value}")))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(if active {
                                            th.accent_text()
                                        } else {
                                            th.text_primary()
                                        })
                                        .child(label),
                                )
                                .child(if active {
                                    icon("check", 12.0, th.accent_text()).into_any_element()
                                } else {
                                    div().size(px(12.0)).into_any_element()
                                }),
                        );
                    }
                    panel = panel.child(menu);
                }
                panel = panel.child(qs_row(
                    "Tick direction",
                    qs_button(
                        cx,
                        "quick-tick-direction",
                        tick_label,
                        "quick.tick_menu",
                        qs.tick_menu_open,
                        th,
                    ),
                    th,
                ));
                if qs.tick_menu_open {
                    let mut menu = div()
                        .flex()
                        .flex_col()
                        .mx(px(10.0))
                        .mb(px(4.0))
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.border_subtle())
                        .bg(th.bg_input())
                        .py(px(2.0));
                    for (value, label) in [("out", "Out"), ("in", "In"), ("inout", "Middle")] {
                        let active = tick_value == value;
                        menu = menu.child(
                            div()
                                .id(SharedString::from(format!("quick-tick-{value}")))
                                .h(px(26.0))
                                .w_full()
                                .px(px(6.0))
                                .rounded(px(4.0))
                                .flex()
                                .flex_row()
                                .items_center()
                                .justify_between()
                                .gap(px(8.0))
                                .cursor_pointer()
                                .when(active, |d| d.bg(th.accent_soft()))
                                .on_click(on_ui(cx, format!("quick.tick_direction:{value}")))
                                .child(
                                    div()
                                        .font_family(FONT_SANS)
                                        .text_size(px(10.5))
                                        .text_color(if active {
                                            th.accent_text()
                                        } else {
                                            th.text_primary()
                                        })
                                        .child(label),
                                )
                                .child(if active {
                                    icon("check", 12.0, th.accent_text()).into_any_element()
                                } else {
                                    div().size(px(12.0)).into_any_element()
                                }),
                        );
                    }
                    panel = panel.child(menu);
                }
                panel = panel
                    .child(qs_row("Axis color", color_control, th))
                    .child(qs_row("Thickness", width_control, th));
            }
            crate::QuickTarget::PlotSeries(index) => {
                if let Some(plot) = fig.plots.get(*index) {
                    let color = rgb(parse_hex_color(&plot.color, 0x0C8C93));
                    let color_control = div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(5.0))
                        .child(div().size(px(12.0)).rounded(px(3.0)).bg(color))
                        .child(qs_button(
                            cx,
                            "quick-series-color",
                            format!("#{}", plot.color.trim_start_matches('#').to_uppercase()),
                            "quick.series_color",
                            false,
                            th,
                        ));
                    let line_sample = line_style_preview(&plot.line_style, color, 52.0, 14.0, 2.0);
                    let line_control = div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(px(5.0))
                        .child(line_sample)
                        .child(qs_button(
                            cx,
                            "quick-series-line",
                            gm_figure::line_style_label(&plot.line_style),
                            "quick.series_line_menu",
                            qs.line_menu_open,
                            th,
                        ));
                    panel = panel
                        .child(qs_row("Color", color_control, th))
                        .child(qs_row(
                            "Marker",
                            qs_button(
                                cx,
                                "quick-series-symbol",
                                marker_display(&plot.symbol),
                                "quick.series_symbol",
                                gm_figure::marker_shape(&plot.symbol).is_some(),
                                th,
                            ),
                            th,
                        ))
                        .child(qs_row(
                            "Size",
                            qs_float_control(
                                cx,
                                "series-size",
                                plot.symbol_size as f32,
                                "quick.series_size_down",
                                "quick.series_size_up",
                                th,
                            ),
                            th,
                        ))
                        .child(qs_row(
                            "Line width",
                            qs_float_control(
                                cx,
                                "series-width",
                                plot.line_width as f32,
                                "quick.series_width_down",
                                "quick.series_width_up",
                                th,
                            ),
                            th,
                        ))
                        .child(qs_row("Line", line_control, th));
                    if qs.line_menu_open {
                        let mut menu = div()
                            .flex()
                            .flex_col()
                            .mx(px(10.0))
                            .mb(px(4.0))
                            .rounded(px(6.0))
                            .border_1()
                            .border_color(th.border_subtle())
                            .bg(th.bg_input())
                            .py(px(2.0));
                        for (token, label) in gm_figure::LINE_STYLE_OPTIONS {
                            let active = plot.line_style == token;
                            menu = menu.child(
                                div()
                                    .id(SharedString::from(format!("quick-line-{token}")))
                                    .h(px(26.0))
                                    .w_full()
                                    .px(px(6.0))
                                    .rounded(px(4.0))
                                    .flex()
                                    .flex_row()
                                    .items_center()
                                    .justify_between()
                                    .gap(px(8.0))
                                    .cursor_pointer()
                                    .when(active, |d| d.bg(th.accent_soft()))
                                    .on_click(on_ui(cx, format!("quick.series_line:{token}")))
                                    .child(line_style_preview(token, color, 72.0, 14.0, 2.0))
                                    .child(
                                        div()
                                            .font_family(FONT_SANS)
                                            .text_size(px(10.5))
                                            .text_color(if active {
                                                th.accent_text()
                                            } else {
                                                th.text_primary()
                                            })
                                            .child(label),
                                    ),
                            );
                        }
                        panel = panel.child(menu);
                    }
                    panel = panel
                        .child(qs_toggle_row(
                            cx,
                            "quick-series-fill",
                            "Area fill",
                            plot.fill,
                            "quick.series_fill",
                            th,
                        ))
                        .child(qs_toggle_row(
                            cx,
                            "quick-series-visible",
                            "Visible",
                            !plot.hidden,
                            "quick.series_toggle",
                            th,
                        ))
                        .child(qs_row(
                            "Inspector",
                            qs_button(
                                cx,
                                "quick-series-select",
                                "Select plot",
                                "quick.series_select",
                                false,
                                th,
                            ),
                            th,
                        ));
                }
            }
        }

        let backdrop = div()
            .id("quick-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .on_click(on_ui(cx, "quick.close"));
        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .child(backdrop)
            .child(panel)
            .into_any_element()
    }

    pub(crate) fn render_color_picker_overlay(
        &mut self,
        window: &Window,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let Some(picker) = self.color_picker.clone() else {
            return div().into_any_element();
        };
        let fig = self.active_figure().clone();
        let vp = window.viewport_size();
        let scale = gm_ui::ui_scale();
        let vw = vp.width.to_f64() as f32 / scale;
        let vh = vp.height.to_f64() as f32 / scale;
        let width = 264.0;
        let (raw_x, raw_y) = picker
            .position
            .map(|(x, y)| (x + 12.0, y + 12.0))
            .unwrap_or((vw - width - 24.0, 150.0));
        let x = raw_x.min(vw - width - 8.0).max(8.0);
        let y = raw_y.min((vh - 300.0).max(48.0)).max(48.0);

        let title = match &picker.target {
            ColorTarget::Plot(idx) => fig
                .plots
                .get(*idx)
                .map(|p| format!("COLOR · {}", p.legend))
                .unwrap_or_else(|| "COLOR".into()),
            ColorTarget::Annotation => "COLOR · ANNOTATION".into(),
            ColorTarget::Axis => "COLOR · AXIS".into(),
        };
        let current_rgb = parse_hex_color(picker.hex.trim_start_matches('#'), 0x0C8C93);
        let current_hex = picker.hex.trim_start_matches('#').to_uppercase();

        let mut panel = div()
            .id("color-picker-panel")
            .occlude()
            .absolute()
            .left(px(x))
            .top(px(y))
            .w(px(width))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(th.bg_popover())
            .shadow_lg()
            .py(px(6.0))
            .flex()
            .flex_col();

        // Header.
        panel = panel.child(
            div()
                .h(px(24.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(micro_small(&title, th.text_tertiary()))
                .child(
                    div()
                        .id("color-close-btn")
                        .cursor_pointer()
                        .on_click(on_ui(cx, "color.close"))
                        .child(icon("x", 12.0, th.text_tertiary())),
                ),
        );

        // Current colour preview + hex input + Apply.
        panel = panel.child(
            div()
                .px(px(10.0))
                .pb(px(4.0))
                .flex()
                .flex_row()
                .items_center()
                .gap(px(6.0))
                .child(
                    div()
                        .size(px(26.0))
                        .flex_none()
                        .rounded(px(5.0))
                        .bg(rgb(current_rgb))
                        .border_1()
                        .border_color(th.border_strong()),
                )
                .child(
                    div()
                        .flex_1()
                        .min_w(px(0.0))
                        .child(gm_ui::input_box_with_state(
                            picker.hex.clone(),
                            th,
                            true,
                            true,
                            Some(&self.text_input),
                        )),
                )
                .child(
                    div()
                        .id("color-apply-btn")
                        .h(px(28.0))
                        .px(px(9.0))
                        .flex_none()
                        .rounded(px(6.0))
                        .border_1()
                        .border_color(th.accent_border())
                        .bg(th.accent_soft())
                        .flex()
                        .items_center()
                        .cursor_pointer()
                        .font_family(FONT_SANS)
                        .text_size(px(10.5))
                        .font_weight(FontWeight(600.0))
                        .text_color(th.accent_text())
                        .on_click(on_ui(cx, "color.apply"))
                        .child("Apply"),
                ),
        );

        // Preset palette.
        panel = panel.child(
            div()
                .px(px(10.0))
                .pt(px(4.0))
                .pb(px(2.0))
                .child(micro_small("PRESETS", th.text_tertiary())),
        );
        let mut presets = div()
            .flex()
            .flex_row()
            .gap(px(6.0))
            .px(px(10.0))
            .pb(px(2.0));
        for (i, color) in COLOR_PRESETS.iter().enumerate() {
            let selected = current_hex.eq_ignore_ascii_case(color);
            presets = presets.child(
                div()
                    .id(SharedString::from(format!("color-preset-{i}")))
                    .size(px(21.0))
                    .rounded(px(4.0))
                    .bg(rgb(parse_hex_color(color, 0x0C8C93)))
                    .border_1()
                    .border_color(if selected {
                        th.accent()
                    } else {
                        th.border_subtle()
                    })
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("color.preset:{i}"))),
            );
        }
        panel = panel.child(presets);

        if let crate::ColorTarget::Plot(plot_idx) = picker.target {
            let opacity = fig
                .plots
                .get(plot_idx)
                .map(|p| p.fill_opacity)
                .unwrap_or(0.15)
                .clamp(0.0, 1.0);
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
                        .id(SharedString::from(format!(
                            "color-fill-opacity-step-{step}"
                        )))
                        .flex_1()
                        .h(px(18.0))
                        .cursor_pointer()
                        .on_mouse_down(
                            MouseButton::Left,
                            cx.listener(move |this, _: &gpui::MouseDownEvent, _window, cx| {
                                this.begin_plot_fill_opacity(plot_idx, value, cx);
                            }),
                        )
                        .on_mouse_move(cx.listener(
                            move |this, _: &gpui::MouseMoveEvent, _window, cx| {
                                if this.fill_opacity_drag {
                                    this.set_plot_fill_opacity(plot_idx, value, cx);
                                }
                            },
                        )),
                );
            }
            panel = panel.child(
                div()
                    .px(px(10.0))
                    .pt(px(6.0))
                    .pb(px(2.0))
                    .child(micro_small("AREA OPACITY", th.text_tertiary()))
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .justify_between()
                            .pt(px(2.0))
                            .child(
                                div()
                                    .font_family(FONT_SANS)
                                    .text_size(px(10.5))
                                    .text_color(th.text_secondary())
                                    .child("Fill opacity"),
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
                    ),
            );
        }

        // Saved slots header + Save current toggle.
        panel = panel.child(
            div()
                .px(px(10.0))
                .pt(px(6.0))
                .pb(px(2.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(micro_small("SAVED · 10 SLOTS", th.text_tertiary()))
                .child(
                    div()
                        .id("color-save-btn")
                        .h(px(20.0))
                        .px(px(7.0))
                        .rounded(px(4.0))
                        .border_1()
                        .border_color(if picker.save_mode {
                            th.accent_border()
                        } else {
                            th.border_subtle()
                        })
                        .bg(if picker.save_mode {
                            th.accent_soft()
                        } else {
                            th.bg_input()
                        })
                        .flex()
                        .items_center()
                        .cursor_pointer()
                        .font_family(FONT_SANS)
                        .text_size(px(10.0))
                        .font_weight(FontWeight(500.0))
                        .text_color(if picker.save_mode {
                            th.accent_text()
                        } else {
                            th.text_secondary()
                        })
                        .on_click(on_ui(cx, "color.save"))
                        .child(if picker.save_mode {
                            "Pick a slot…"
                        } else {
                            "Save current"
                        }),
                ),
        );

        // 10 saveable slots, 2 rows of 5.
        for row in 0..2 {
            let mut slot_row = div()
                .flex()
                .flex_row()
                .gap(px(6.0))
                .px(px(10.0))
                .py(px(2.0));
            for col in 0..5 {
                let idx = row * 5 + col;
                let slot_color = self.prefs.color_slots.get(idx).cloned().unwrap_or_default();
                let filled = !slot_color.trim().is_empty();
                let mut slot = div()
                    .id(SharedString::from(format!("color-slot-{idx}")))
                    .size(px(26.0))
                    .rounded(px(5.0))
                    .border_1()
                    .border_color(if filled {
                        th.border_strong()
                    } else {
                        th.border_subtle()
                    })
                    .bg(if filled {
                        rgb(parse_hex_color(&slot_color, 0x0C8C93))
                    } else {
                        th.bg_input()
                    })
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("color.slot:{idx}")));
                if !filled {
                    slot = slot.child(icon("plus", 10.0, th.text_muted()));
                }
                slot = slot.on_mouse_down(
                    MouseButton::Right,
                    cx.listener(move |this, _: &MouseDownEvent, _window, cx| {
                        this.handle_color_action(&format!("color.clear:{idx}"), cx);
                        cx.notify();
                    }),
                );
                slot_row = slot_row.child(slot);
            }
            panel = panel.child(slot_row);
        }

        let hint = if picker.save_mode {
            format!("Click a slot to save {}", picker.hex)
        } else {
            "Click a slot to apply · right-click clears".into()
        };
        panel = panel.child(qs_hint(&hint, th));

        let backdrop = div()
            .id("color-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .on_click(on_ui(cx, "color.close"));
        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .child(backdrop)
            .child(panel)
            .into_any_element()
    }

    pub(crate) fn render_font_picker_overlay(
        &mut self,
        window: &Window,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let Some(picker) = self.font_picker.clone() else {
            return div().into_any_element();
        };
        let fig = self.active_figure().clone();
        let vp = window.viewport_size();
        let scale = gm_ui::ui_scale();
        let vw = vp.width.to_f64() as f32 / scale;
        let vh = vp.height.to_f64() as f32 / scale;
        let width = 272.0;
        let list_rows = 10usize;
        let row_h = 24.0;
        let height = 24.0 + 34.0 + list_rows as f32 * row_h + 28.0;
        let (raw_x, raw_y) = picker
            .position
            .map(|(x, y)| (x + 12.0, y + 12.0))
            .unwrap_or((vw - width - 24.0, 150.0));
        let x = raw_x.min(vw - width - 8.0).max(8.0);
        let y = raw_y.min((vh - height).max(48.0)).max(48.0);
        let current = match picker.target {
            crate::QuickTarget::Title => fig.title_font.clone(),
            crate::QuickTarget::Subtitle => fig.subtitle_font.clone(),
            crate::QuickTarget::XTicks | crate::QuickTarget::YTicks => fig.tick_font.clone(),
            _ => fig.label_font.clone(),
        };
        let current = if current.trim().is_empty() {
            "Inter".to_string()
        } else {
            current
        };
        let target_label = match picker.target {
            crate::QuickTarget::Title => "TITLE",
            crate::QuickTarget::Subtitle => "SUBTITLE",
            crate::QuickTarget::XTicks | crate::QuickTarget::YTicks => "TICKS",
            _ => "AXIS LABEL",
        };
        let query = picker.query.trim().to_lowercase();
        let matches: Vec<usize> = self
            .available_fonts
            .iter()
            .enumerate()
            .filter(|(_, name)| query.is_empty() || name.to_lowercase().contains(&query))
            .map(|(index, _)| index)
            .collect();
        let max_scroll = matches.len().saturating_sub(list_rows);
        let scroll = picker.scroll.min(max_scroll);

        let mut panel = div()
            .id("font-picker-panel")
            .occlude()
            .absolute()
            .left(px(x))
            .top(px(y))
            .w(px(width))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(th.bg_popover())
            .shadow_lg()
            .py(px(6.0))
            .flex()
            .flex_col();
        panel = panel.child(
            div()
                .h(px(24.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(micro_small(
                    &format!("FONT · {target_label}"),
                    th.text_tertiary(),
                ))
                .child(
                    div()
                        .id("font-close-btn")
                        .cursor_pointer()
                        .on_click(on_ui(cx, "font.close"))
                        .child(icon("x", 12.0, th.text_tertiary())),
                ),
        );
        panel = panel.child(
            div()
                .px(px(10.0))
                .pb(px(4.0))
                .child(gm_ui::input_box_with_state(
                    picker.query.clone(),
                    th,
                    true,
                    false,
                    Some(&self.text_input),
                )),
        );
        let mut list = div()
            .id("font-picker-list")
            .h(px(list_rows as f32 * row_h))
            .w_full()
            .flex()
            .flex_col()
            .overflow_hidden()
            .on_scroll_wheel(
                cx.listener(|this, event: &gpui::ScrollWheelEvent, _window, cx| {
                    let Some(picker) = this.font_picker.as_ref() else {
                        return;
                    };
                    let query = picker.query.trim().to_lowercase();
                    let count = this
                        .available_fonts
                        .iter()
                        .filter(|name| query.is_empty() || name.to_lowercase().contains(&query))
                        .count();
                    let max_scroll = count.saturating_sub(10);
                    let delta = match event.delta {
                        gpui::ScrollDelta::Pixels(point) => point.y.to_f64() as f32 / 24.0,
                        gpui::ScrollDelta::Lines(point) => point.y,
                    };
                    let next = (picker.scroll as f32 - delta).round() as i32;
                    if let Some(picker) = this.font_picker.as_mut() {
                        picker.scroll = next.clamp(0, max_scroll as i32) as usize;
                    }
                    cx.notify();
                }),
            );
        if matches.is_empty() {
            list = list.child(
                div()
                    .h(px(30.0))
                    .px(px(10.0))
                    .flex()
                    .items_center()
                    .font_family(FONT_SANS)
                    .text_size(px(10.5))
                    .text_color(th.text_tertiary())
                    .child("No installed fonts match this search."),
            );
        }
        for index in matches.iter().skip(scroll).take(list_rows) {
            let name = self.available_fonts[*index].clone();
            let selected = name.eq_ignore_ascii_case(&current);
            list = list.child(
                div()
                    .id(SharedString::from(format!("font-choice-{index}")))
                    .h(px(row_h))
                    .w_full()
                    .px(px(10.0))
                    .flex()
                    .items_center()
                    .justify_between()
                    .cursor_pointer()
                    .when(selected, |d| d.bg(th.accent_soft()))
                    .on_click(on_ui(cx, format!("font.pick:{index}")))
                    .child(
                        div()
                            .font_family(name.clone())
                            .text_size(px(11.5))
                            .text_color(if selected {
                                th.accent_text()
                            } else {
                                th.text_primary()
                            })
                            .child(name.clone()),
                    )
                    .when(selected, |d| d.child(icon("check", 12.0, th.accent_text()))),
            );
        }
        panel = panel.child(list);
        panel = panel.child(qs_hint(
            &format!(
                "{} installed fonts · type to filter · Enter picks first",
                self.available_fonts.len()
            ),
            th,
        ));

        let backdrop = div()
            .id("font-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .on_click(on_ui(cx, "font.close"));
        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .child(backdrop)
            .child(panel)
            .into_any_element()
    }

    pub(crate) fn render_marker_picker_overlay(
        &mut self,
        window: &Window,
        cx: &mut gpui::Context<Self>,
    ) -> AnyElement {
        let th = self.theme();
        let Some(picker) = self.marker_picker.clone() else {
            return div().into_any_element();
        };
        let fig = self.active_figure().clone();
        let vp = window.viewport_size();
        let scale = gm_ui::ui_scale();
        let vw = vp.width.to_f64() as f32 / scale;
        let vh = vp.height.to_f64() as f32 / scale;
        let cell = 34.0;
        let gap = 6.0;
        let cols = 6usize;
        let width = 20.0 + cols as f32 * cell + (cols as f32 - 1.0) * gap;
        let rows = gm_figure::MARKER_TOKENS.len().div_ceil(cols);
        let height = 34.0 + rows as f32 * (cell + gap) + 18.0;
        let (raw_x, raw_y) = picker
            .position
            .map(|(x, y)| (x + 12.0, y + 12.0))
            .unwrap_or((vw - width - 24.0, 150.0));
        let x = raw_x.min(vw - width - 8.0).max(8.0);
        let y = raw_y.min((vh - height).max(48.0)).max(48.0);

        let plot = fig.plots.get(picker.plot_index).cloned();
        let title = plot
            .as_ref()
            .map(|p| format!("MARKER · {}", p.legend))
            .unwrap_or_else(|| "MARKER".into());
        let current = plot
            .as_ref()
            .map(|p| gm_figure::marker_token(&p.symbol))
            .unwrap_or("");
        let color = rgb(parse_hex_color(
            plot.as_ref().map(|p| p.color.as_str()).unwrap_or(""),
            0x0C8C93,
        ));
        let marker_fill = th.paper();

        let mut panel = div()
            .id("marker-picker-panel")
            .occlude()
            .absolute()
            .left(px(x))
            .top(px(y))
            .w(px(width))
            .rounded(px(8.0))
            .border_1()
            .border_color(th.border_strong())
            .bg(th.bg_popover())
            .shadow_lg()
            .py(px(6.0))
            .flex()
            .flex_col();
        panel = panel.child(
            div()
                .h(px(24.0))
                .px(px(10.0))
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .child(micro_small(&title, th.text_tertiary()))
                .child(
                    div()
                        .id("marker-close-btn")
                        .cursor_pointer()
                        .on_click(on_ui(cx, "marker.close"))
                        .child(icon("x", 12.0, th.text_tertiary())),
                ),
        );
        for row in 0..rows {
            let mut row_el = div()
                .flex()
                .flex_row()
                .gap(px(gap))
                .px(px(10.0))
                .py(px(3.0));
            for col in 0..cols {
                let idx = row * cols + col;
                let Some(token) = gm_figure::MARKER_TOKENS.get(idx).copied() else {
                    continue;
                };
                let selected = current == token;
                let mut cell_el = div()
                    .id(SharedString::from(format!("marker-choice-{idx}")))
                    .size(px(cell))
                    .rounded(px(6.0))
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
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("marker.pick:{idx}")));
                if let Some(shape) = gm_figure::marker_shape(token) {
                    cell_el = cell_el.child(
                        gpui::canvas(
                            |_bounds, _window, _cx| (),
                            move |bounds, _state, window, _cx| {
                                gm_figure::paint_marker_in_bounds(
                                    bounds,
                                    shape,
                                    color,
                                    marker_fill,
                                    1.4,
                                    window,
                                );
                            },
                        )
                        .size(px(24.0)),
                    );
                } else {
                    cell_el = cell_el.child(icon("minus", 14.0, th.text_tertiary()));
                }
                row_el = row_el.child(cell_el);
            }
            panel = panel.child(row_el);
        }
        panel = panel.child(qs_hint("Click a marker to apply it to this series", th));

        let backdrop = div()
            .id("marker-backdrop")
            .occlude()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .on_click(on_ui(cx, "marker.close"));
        div()
            .absolute()
            .left(px(0.0))
            .top(px(0.0))
            .size_full()
            .child(backdrop)
            .child(panel)
            .into_any_element()
    }
}

fn parse_hex_color(value: &str, fallback: u32) -> u32 {
    u32::from_str_radix(value.trim_start_matches('#'), 16).unwrap_or(fallback)
}

fn font_display(font: &str) -> String {
    let trimmed = font.trim();
    let name = if trimmed.is_empty() { "Inter" } else { trimmed };
    if name.chars().count() > 20 {
        let short: String = name.chars().take(19).collect();
        format!("{short}…")
    } else {
        name.to_string()
    }
}

fn marker_display(symbol: &str) -> &'static str {
    match gm_figure::marker_shape(symbol) {
        Some(gm_figure::MarkerShape::Circle) => "Circle",
        Some(gm_figure::MarkerShape::Square) => "Square",
        Some(gm_figure::MarkerShape::TriangleUp) => "Triangle up",
        Some(gm_figure::MarkerShape::TriangleDown) => "Triangle down",
        Some(gm_figure::MarkerShape::TriangleLeft) => "Triangle left",
        Some(gm_figure::MarkerShape::TriangleRight) => "Triangle right",
        Some(gm_figure::MarkerShape::Diamond) => "Diamond",
        Some(gm_figure::MarkerShape::ThinDiamond) => "Thin diamond",
        Some(gm_figure::MarkerShape::Pentagon) => "Pentagon",
        Some(gm_figure::MarkerShape::Hexagon) => "Hexagon",
        Some(gm_figure::MarkerShape::HexagonRotated) => "Hexagon rotated",
        Some(gm_figure::MarkerShape::Octagon) => "Octagon",
        Some(gm_figure::MarkerShape::Star) => "Star",
        Some(gm_figure::MarkerShape::Plus) => "Plus",
        Some(gm_figure::MarkerShape::Cross) => "Cross",
        Some(gm_figure::MarkerShape::FilledPlus) => "Filled plus",
        Some(gm_figure::MarkerShape::FilledCross) => "Filled X",
        Some(gm_figure::MarkerShape::Point) => "Point",
        Some(gm_figure::MarkerShape::Pixel) => "Pixel",
        Some(gm_figure::MarkerShape::VLine) => "Vertical line",
        Some(gm_figure::MarkerShape::HLine) => "Horizontal line",
        Some(gm_figure::MarkerShape::TriDownLine) => "Tri down",
        Some(gm_figure::MarkerShape::TriUpLine) => "Tri up",
        Some(gm_figure::MarkerShape::TriLeftLine) => "Tri left",
        Some(gm_figure::MarkerShape::TriRightLine) => "Tri right",
        None => "None",
    }
}

fn qs_row(label: &str, control: impl IntoElement, th: Theme) -> Div {
    div()
        .h(px(30.0))
        .px(px(10.0))
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .gap(px(8.0))
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .text_color(th.text_secondary())
                .child(label.to_string()),
        )
        .child(control)
}

fn qs_hint(label: &str, th: Theme) -> Div {
    div()
        .px(px(10.0))
        .pt(px(2.0))
        .pb(px(4.0))
        .font_family(FONT_SANS)
        .text_size(px(9.5))
        .text_color(th.text_tertiary())
        .child(label.to_string())
}

fn qs_button(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: &str,
    label: impl Into<SharedString>,
    action: &str,
    active: bool,
    th: Theme,
) -> Stateful<Div> {
    div()
        .id(SharedString::from(format!("qs-btn-{id}")))
        .h(px(22.0))
        .px(px(8.0))
        .rounded(px(5.0))
        .border_1()
        .border_color(if active {
            th.accent_border()
        } else {
            th.border_subtle()
        })
        .bg(if active {
            th.accent_soft()
        } else {
            th.bg_input()
        })
        .flex()
        .items_center()
        .cursor_pointer()
        .font_family(FONT_SANS)
        .text_size(px(10.5))
        .text_color(if active {
            th.accent_text()
        } else {
            th.text_primary()
        })
        .on_click(on_ui(cx, action))
        .child(label.into())
}

fn qs_toggle_row(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: &str,
    label: &str,
    on: bool,
    action: &str,
    th: Theme,
) -> Stateful<Div> {
    div()
        .id(SharedString::from(format!("qs-row-{id}")))
        .h(px(30.0))
        .px(px(10.0))
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .cursor_pointer()
        .on_click(on_ui(cx, action))
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .text_color(th.text_secondary())
                .child(label.to_string()),
        )
        .child(toggle(on, th))
}

fn qs_step_control(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: &str,
    value: f32,
    down_action: &str,
    up_action: &str,
    th: Theme,
) -> Div {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(4.0))
        .child(qs_button(
            cx,
            &format!("{id}-down"),
            "−",
            down_action,
            false,
            th,
        ))
        .child(
            div()
                .w(px(36.0))
                .flex()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(10.5))
                .text_color(th.text_primary())
                .child(format!("{:.0}", value)),
        )
        .child(qs_button(
            cx,
            &format!("{id}-up"),
            "+",
            up_action,
            false,
            th,
        ))
}

fn qs_float_control(
    cx: &mut gpui::Context<GraphMatrixApp>,
    id: &str,
    value: f32,
    down_action: &str,
    up_action: &str,
    th: Theme,
) -> Div {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(4.0))
        .child(qs_button(
            cx,
            &format!("{id}-down"),
            "−",
            down_action,
            false,
            th,
        ))
        .child(
            div()
                .w(px(42.0))
                .flex()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(10.5))
                .text_color(th.text_primary())
                .child(format!("{value:.1}")),
        )
        .child(qs_button(
            cx,
            &format!("{id}-up"),
            "+",
            up_action,
            false,
            th,
        ))
}

fn line_style_preview(
    style: &str,
    color: gpui::Rgba,
    width: f32,
    height: f32,
    stroke_width: f32,
) -> impl IntoElement {
    let dashes = gm_figure::line_style_dashes(style).map(|pattern| pattern.to_vec());
    gpui::canvas(
        |_bounds, _window, _cx| (),
        move |bounds, _state, window, _cx| {
            let scale = gm_ui::ui_scale();
            let w = bounds.size.width.to_f64() as f32 / scale;
            let h = bounds.size.height.to_f64() as f32 / scale;
            let y = bounds.origin.y + px(h * 0.5);
            let mut builder = PathBuilder::stroke(px(stroke_width));
            if let Some(pattern) = &dashes {
                let pixels: Vec<Pixels> = pattern.iter().map(|value| px(*value)).collect();
                builder = builder.dash_array(&pixels);
            }
            builder.move_to(point(bounds.origin.x, y));
            builder.line_to(point(bounds.origin.x + px(w), y));
            if let Ok(path) = builder.build() {
                window.paint_path(path, color);
            }
        },
    )
    .w(px(width))
    .h(px(height))
}

fn qs_size_control(cx: &mut gpui::Context<GraphMatrixApp>, size: f32, th: Theme) -> Div {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(4.0))
        .child(qs_button(
            cx,
            "size-down",
            "−",
            "quick.size_down",
            false,
            th,
        ))
        .child(
            div()
                .w(px(44.0))
                .flex()
                .justify_center()
                .font_family(FONT_MONO)
                .text_size(px(10.5))
                .text_color(th.text_primary())
                .child(format!("{:.0} pt", size)),
        )
        .child(qs_button(cx, "size-up", "+", "quick.size_up", false, th))
}
