#![recursion_limit = "256"]
//! Bridge protocol DTOs, embedded design fixture and sidecar client.

pub mod client;
pub mod dto;

pub use client::BridgeClient;
pub use dto::*;

use std::sync::OnceLock;

/// The golden demo snapshot that mirrors `ui_plan.fig`.
pub fn demo_snapshot() -> AppSnapshot {
    static SNAPSHOT: OnceLock<AppSnapshot> = OnceLock::new();
    SNAPSHOT
        .get_or_init(|| {
            serde_json::from_str(include_str!("../../../contracts/demo_snapshot.json"))
                .expect("embedded demo snapshot is valid")
        })
        .clone()
}

pub const PROTOCOL_VERSION: u32 = 1;

/// A fresh empty project matching the Python GUI's "New Project" default:
/// Book1/Sheet1 with blank X and Y columns and no graphs yet.
pub fn empty_snapshot() -> AppSnapshot {
    let mut snap = demo_snapshot();
    snap.revision = 1;
    snap.project.name = "Untitled".into();
    snap.project.file_name = "untitled.rsproj".into();
    snap.project.path = String::new();
    snap.project.dirty = false;
    snap.project.active_graph = 0;
    snap.project.active_sheet = 0;
    snap.project.graphs.clear();
    snap.project.sheets = vec![SheetRef {
        book: "Book1".into(),
        name: "Sheet1".into(),
        rows: 50,
        cols: 2,
    }];
    snap.project.recent.clear();
    snap.project.live = LiveFeed {
        source: String::new(),
        target: String::new(),
        detail: "paused".into(),
        live: false,
    };
    snap.project.scripts.clear();
    snap.project.modified = "Now".into();

    snap.figure = Figure {
        id: String::new(),
        name: String::new(),
        title: String::new(),
        subtitle: String::new(),
        show_title: false,
        show_subtitle: false,
        graph_type: "simple".into(),
        layout_rows: 1,
        layout_cols: 1,
        panel_gap_x: 12.0,
        panel_gap_y: 12.0,
        y_delta: 0.0,
        stack_offset: 1.2,
        y_mode: "absolute".into(),
        layer_y_modes: Vec::new(),
        panels: Vec::new(),
        journal: "Default".into(),
        plot_theme: String::new(),
        view3d: View3D::default(),
        paper_label: "Light · 100 × 75 mm".into(),
        width_mm: 100.0,
        height_mm: 75.0,
        dpi: 300,
        x_label: "X".into(),
        y_label: "Y".into(),
        y2_label: String::new(),
        x_scale: "Linear".into(),
        y_scale: "Linear".into(),
        x_range: [0.0, 1.0],
        y_range: [0.0, 1.0],
        show_legend: false,
        legend_border: true,
        legend_x: 486.0,
        legend_y: 88.0,
        legend_bg_opacity: 0.8,
        show_grid: true,
        tick_font: String::new(),
        tick_size: 0.0,
        label_font: String::new(),
        label_size: 0.0,
        title_font: String::new(),
        title_size: 0.0,
        subtitle_font: String::new(),
        subtitle_size: 0.0,
        x_tick_count: 0,
        y_tick_count: 0,
        x_minor_tick_count: 4,
        y_minor_tick_count: 4,
        show_minor_ticks: true,
        show_x_axis: true,
        show_y_axis: true,
        tick_direction: "out".into(),
        axis_style: "l".into(),
        axis_color: String::new(),
        axis_width: 1.4,
        annotation: Annotation {
            text: String::new(),
            x: 0.5,
            y: 0.5,
            size: 11.0,
            bold: false,
            leader: false,
            color: "18222F".into(),
            leader_x: 0.5,
            leader_y: 0.5,
            panel: 0,
            background: String::new(),
            wrap: true,
            align: "left".into(),
        },
        annotations: Vec::new(),
        drawings: Vec::new(),
        layer_name: "Layer 1".into(),
        layer_count: 1,
        plots: Vec::new(),
        reflines: Vec::new(),
        hover: Hover::default(),
        legend: Vec::new(),
        selection: Default::default(),
        date_axis: Default::default(),
        insets: Vec::new(),
        composition: Default::default(),
        show_panel_labels: false,
    };

    let blank_rows: Vec<Row> = (0..50)
        .map(|i| Row {
            index: i + 1,
            cells: vec![String::new(), String::new()],
            note: String::new(),
        })
        .collect();
    snap.worksheet = Worksheet {
        book: "Book1".into(),
        sheet: "Sheet1".into(),
        sheet_names: vec!["Sheet1".into()],
        columns: vec![
            Column {
                letter: "A".into(),
                name: "X".into(),
                role: "X".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                decimals: "4".into(),
                comment: String::new(),
                fill_start: "0".into(),
                fill_stop: "10".into(),
                fill_step: "1".into(),
                formula: String::new(),
                ..Default::default()
            },
            Column {
                letter: "B".into(),
                name: "Y".into(),
                role: "Y".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                decimals: "4".into(),
                comment: String::new(),
                fill_start: "0".into(),
                fill_stop: "10".into(),
                fill_step: "1".into(),
                formula: String::new(),
                ..Default::default()
            },
        ],
        rows: blank_rows,
        total_rows: 50,
        active_cell: "A1".into(),
        formula_text: String::new(),
        formula_value: String::new(),
        meta_title: "Column A · X".into(),
        meta_detail: "Float64 · 50 values".into(),
        range_hint: String::new(),
        linked: false,
        brushed_rows: Vec::new(),
        numeric_count: 2,
        formula_count: 0,
        column_props: ColumnProps {
            name: "X".into(),
            role: "X".into(),
            kind: "numeric".into(),
            units: String::new(),
            decimals: "4".into(),
            comment: String::new(),
            formula_display: String::new(),
            fill_start: "0".into(),
            fill_stop: "10".into(),
            fill_step: "0.0418".into(),
            fill_preview: "Linear ramp".into(),
        },
        metrics: vec![
            Metric {
                label: "MIN".into(),
                value: "–".into(),
                caption: String::new(),
            },
            Metric {
                label: "MAX".into(),
                value: "–".into(),
                caption: String::new(),
            },
            Metric {
                label: "MEAN".into(),
                value: "–".into(),
                caption: String::new(),
            },
            Metric {
                label: "STD DEV".into(),
                value: "–".into(),
                caption: String::new(),
            },
        ],
        selection: CellSelection {
            row_start: 1,
            row_end: 1,
            col_start: 0,
            col_end: 0,
            active_row: 1,
            active_col: 0,
            column_selection: false,
            selected_columns: Vec::new(),
        },
        ..Default::default()
    };

    let tree_row =
        |label: &str, kind: &str, depth: u32, expanded: bool, meta: &str, icon: &str| TreeRow {
            label: label.into(),
            kind: kind.into(),
            depth,
            selected: kind == "sheet",
            expanded,
            meta: meta.into(),
            icon: icon.into(),
            accent: kind == "sheet",
        };
    snap.explorer = Explorer {
        tree: vec![
            tree_row("Untitled", "project", 0, true, "", "folder"),
            tree_row("GRAPHS", "group", 1, true, "0", ""),
            tree_row("WORKBOOKS", "group", 1, true, "1", ""),
            tree_row("Book1", "workbook", 2, true, "1 sheets", "book-open"),
            tree_row("Sheet1", "sheet", 3, false, "50 × 2", "table-2"),
        ],
        object: ObjectDetail {
            title: "Sheet1".into(),
            kind: "WORKSHEET".into(),
            book: "Book1".into(),
            metrics: vec![
                Metric {
                    label: "ROWS".into(),
                    value: "50".into(),
                    caption: String::new(),
                },
                Metric {
                    label: "COLUMNS".into(),
                    value: "2".into(),
                    caption: String::new(),
                },
                Metric {
                    label: "NUMERIC".into(),
                    value: "2".into(),
                    caption: String::new(),
                },
                Metric {
                    label: "FORMULAS".into(),
                    value: "0".into(),
                    caption: String::new(),
                },
            ],
            columns: vec![
                ObjectColumn {
                    letter: "A".into(),
                    name: "X".into(),
                    role: "X".into(),
                    units: String::new(),
                    values: "50".into(),
                    source: "Worksheet data".into(),
                    is_formula: false,
                },
                ObjectColumn {
                    letter: "B".into(),
                    name: "Y".into(),
                    role: "Y".into(),
                    units: String::new(),
                    values: "50".into(),
                    source: "Worksheet data".into(),
                    is_formula: false,
                },
            ],
            properties: vec![
                PropertyRow {
                    label: "Type".into(),
                    value: "Worksheet".into(),
                    mono: false,
                },
                PropertyRow {
                    label: "Workbook".into(),
                    value: "Book1".into(),
                    mono: false,
                },
                PropertyRow {
                    label: "Rows".into(),
                    value: "50".into(),
                    mono: true,
                },
                PropertyRow {
                    label: "Columns".into(),
                    value: "2".into(),
                    mono: true,
                },
                PropertyRow {
                    label: "Formulas".into(),
                    value: "0".into(),
                    mono: true,
                },
            ],
        },
        recent: Vec::new(),
        used_by: Vec::new(),
        selected_footer: "Object selected · Sheet1".into(),
    };

    snap.analysis.session_badge = "No results yet".into();
    snap.analysis.recipe_badge = "No recipe".into();
    snap.analysis.results = AnalysisResults {
        title: "Analysis".into(),
        badge: "READY".into(),
        subtitle: "Run a method to see results here".into(),
        curve_selector: "Signal".into(),
        sheet_selector: "Book1 / Sheet1".into(),
        ..Default::default()
    };
    snap.analysis.form = {
        let mut form = snap.analysis.form.clone();
        for item in &mut form {
            match item.label.as_str() {
                "Sheet" => item.value = "Book1 / Sheet1".into(),
                "X column" => item.value = "X".into(),
                "Y column" => item.value = "Y".into(),
                _ => {}
            }
        }
        form
    };

    snap.console.scripts.clear();
    snap.console.history.clear();
    snap.console.transcript.clear();
    snap.console.suggestions.clear();
    snap.console.input.clear();
    snap.console.script_files = 0;
    snap.console.last_run_ms = "–".into();
    snap.console.last_run_points = "–".into();
    snap.console.session = ConsoleSession {
        interpreter: "Python 3.12".into(),
        namespace: "api, np".into(),
        project: "Untitled".into(),
        undo_step: "0 of 0".into(),
        last_run: "–".into(),
        variables: Vec::new(),
        recorder_state: "IDLE".into(),
        connected: true,
    };

    snap.timeline = Timeline {
        steps_badge: "0 steps · 1 branch".into(),
        versions_badge: "0 named versions".into(),
        branch: "main".into(),
        steps: Vec::new(),
        side_label: "SIDE BRANCH".into(),
        side_detail: String::new(),
        side_steps: Vec::new(),
        selected: StepDetails {
            number: 0,
            title: "No history yet".into(),
            icon: "activity".into(),
            note: "Run a command to start the history timeline.".into(),
            ..Default::default()
        },
        versions: Vec::new(),
        footer: "Click any step to jump — future steps stay on their branch.".into(),
    };
    snap.export.save_to = "untitled_figure.png".into();
    snap
}

#[cfg(test)]
mod empty_snapshot_tests {
    use super::*;

    #[test]
    fn empty_snapshot_starts_with_blank_xy_sheet_and_no_graphs() {
        let snap = empty_snapshot();
        assert_eq!(snap.project.name, "Untitled");
        assert!(snap.project.graphs.is_empty());
        assert_eq!(snap.project.sheets.len(), 1);
        assert_eq!(snap.project.sheets[0].name, "Sheet1");
        assert_eq!(snap.worksheet.columns.len(), 2);
        assert_eq!(snap.worksheet.columns[0].name, "X");
        assert_eq!(snap.worksheet.columns[1].name, "Y");
        assert_eq!(snap.worksheet.rows.len(), 50);
        assert!(
            snap.worksheet
                .rows
                .iter()
                .all(|r| r.cells.iter().all(String::is_empty))
        );
        assert!(snap.figure.plots.is_empty());
    }
}
