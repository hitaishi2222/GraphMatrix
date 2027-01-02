//! State mutations, bridge calls, inline editing and modal actions.

use std::collections::HashMap;

use gm_bridge::{AppSnapshot, Column, Figure, Plot, Row, Worksheet};
use gpui::Context;
use serde_json::{Value, json};

use crate::{
    Act, AppHistoryState, ConfirmAction, ConfirmModal, ContextMenu, ContextMenuItem, EditTarget,
    FormAction, FormField, GraphMatrixApp, InlineEdit, Modal, ModalForm, Workspace,
};

/// Flat list of commands shown in the command palette.
pub struct PaletteItem {
    pub label: &'static str,
    pub hint: &'static str,
    pub act: Act,
}

pub fn palette_items() -> Vec<PaletteItem> {
    vec![
        PaletteItem {
            label: "Go to Figure",
            hint: "Workspace",
            act: Act::Workspace(Workspace::Figure),
        },
        PaletteItem {
            label: "Go to Worksheet",
            hint: "Workspace",
            act: Act::Workspace(Workspace::Worksheet),
        },
        PaletteItem {
            label: "Go to Explorer",
            hint: "Workspace",
            act: Act::Workspace(Workspace::Explorer),
        },
        PaletteItem {
            label: "Go to Analysis",
            hint: "Workspace",
            act: Act::Workspace(Workspace::Analysis),
        },
        PaletteItem {
            label: "Go to Console",
            hint: "Workspace",
            act: Act::Workspace(Workspace::Console),
        },
        PaletteItem {
            label: "Go to Timeline",
            hint: "Workspace",
            act: Act::Workspace(Workspace::Timeline),
        },
        PaletteItem {
            label: "Save project",
            hint: "⌘S",
            act: Act::SaveProject,
        },
        PaletteItem {
            label: "Save project as…",
            hint: "⌘⇧S",
            act: Act::SaveProjectAs,
        },
        PaletteItem {
            label: "Open project…",
            hint: "⌘O",
            act: Act::OpenProject,
        },
        PaletteItem {
            label: "New project…",
            hint: "⌘N",
            act: Act::NewProject,
        },
        PaletteItem {
            label: "Export figure…",
            hint: "⌘E",
            act: Act::OpenExport,
        },
        PaletteItem {
            label: "Export all graphs",
            hint: "Export",
            act: Act::ShowExportAll,
        },
        PaletteItem {
            label: "Import data…",
            hint: "Data",
            act: Act::ImportData,
        },
        PaletteItem {
            label: "Add sample data",
            hint: "Data",
            act: Act::AddSampleData,
        },
        PaletteItem {
            label: "Add graph",
            hint: "Graph",
            act: Act::NewGraph,
        },
        PaletteItem {
            label: "New workbook",
            hint: "Data",
            act: Act::AddWorkbook,
        },
        PaletteItem {
            label: "New worksheet",
            hint: "Data",
            act: Act::AddSheet,
        },
        PaletteItem {
            label: "Show welcome screen",
            hint: "View",
            act: Act::ShowWelcome,
        },
        PaletteItem {
            label: "Export worksheet CSV",
            hint: "Data",
            act: Act::ExportCsv,
        },
        PaletteItem {
            label: "Add plot…",
            hint: "Graph",
            act: Act::AddPlot,
        },
        PaletteItem {
            label: "Add layer",
            hint: "Graph",
            act: Act::AddLayer,
        },
        PaletteItem {
            label: "Add annotation",
            hint: "Graph",
            act: Act::AddAnnotation,
        },
        PaletteItem {
            label: "Add horizontal reference line",
            hint: "Graph",
            act: Act::AddHLine,
        },
        PaletteItem {
            label: "Add vertical reference line",
            hint: "Graph",
            act: Act::AddVLine,
        },
        PaletteItem {
            label: "Undo",
            hint: "⌘Z",
            act: Act::Undo,
        },
        PaletteItem {
            label: "Redo",
            hint: "⌘⇧Z",
            act: Act::Redo,
        },
        PaletteItem {
            label: "Toggle properties panel",
            hint: "View",
            act: Act::ToggleInspector,
        },
        PaletteItem {
            label: "Toggle data readout",
            hint: "View",
            act: Act::ToggleReadout,
        },
        PaletteItem {
            label: "Toggle plot grid",
            hint: "View",
            act: Act::TogglePlotGrid,
        },
        PaletteItem {
            label: "Toggle background grid",
            hint: "View",
            act: Act::ToggleBackgroundGrid,
        },
        PaletteItem {
            label: "Toggle light/dark chrome",
            hint: "View",
            act: Act::ToggleTheme,
        },
        PaletteItem {
            label: "Fit figure to window",
            hint: "⌘0",
            act: Act::ZoomFit,
        },
        PaletteItem {
            label: "Maximize figure (Zen)",
            hint: "F11",
            act: Act::ToggleZen,
        },
        PaletteItem {
            label: "Run analysis",
            hint: "Analysis",
            act: Act::AnalysisRun,
        },
        PaletteItem {
            label: "Clear console",
            hint: "Console",
            act: Act::ClearConsole,
        },
        PaletteItem {
            label: "Record macro",
            hint: "Console",
            act: Act::RecordMacro,
        },
        PaletteItem {
            label: "Create version…",
            hint: "Timeline",
            act: Act::TimelineCreateVersion,
        },
        PaletteItem {
            label: "Compare branches",
            hint: "Timeline",
            act: Act::TimelineCompare,
        },
        PaletteItem {
            label: "Preferences…",
            hint: "⌘,",
            act: Act::ShowPreferences,
        },
        PaletteItem {
            label: "Keyboard shortcuts",
            hint: "Help",
            act: Act::ShowShortcuts,
        },
        PaletteItem {
            label: "About GraphMatrix",
            hint: "Help",
            act: Act::ShowAbout,
        },
        PaletteItem {
            label: "Check for updates",
            hint: "Help",
            act: Act::CheckForUpdates,
        },
    ]
}

pub(crate) fn column_letter_pub(idx: usize) -> String {
    let idx = idx.min(25);
    ((b'A' + idx as u8) as char).to_string()
}

fn column_letter(idx: usize) -> String {
    const LETTERS: &[char] = &[
        'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R',
        'S', 'T', 'U', 'V', 'W', 'X', 'Y', 'Z',
    ];
    if idx < 26 {
        LETTERS[idx].to_string()
    } else {
        format!("A{}", idx - 25)
    }
}

pub(crate) fn home_dir() -> Option<std::path::PathBuf> {
    std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .map(std::path::PathBuf::from)
}

fn config_dir() -> Option<std::path::PathBuf> {
    if let Some(config) = std::env::var_os("XDG_CONFIG_HOME")
        && !config.is_empty()
    {
        return Some(std::path::PathBuf::from(config));
    }
    if cfg!(windows)
        && let Some(appdata) = std::env::var_os("APPDATA")
    {
        return Some(std::path::PathBuf::from(appdata));
    }
    home_dir().map(|home| home.join(".config"))
}

fn expand_home(path: &str) -> String {
    if let Some(rest) = path.strip_prefix("~/").or_else(|| path.strip_prefix("~\\"))
        && let Some(home) = home_dir()
    {
        return home.join(rest).to_string_lossy().into_owned();
    }
    path.to_string()
}

pub(crate) fn recent_store_path() -> Option<std::path::PathBuf> {
    Some(config_dir()?.join("graphmatrix").join("recent.json"))
}

pub(crate) fn preferences_store_path() -> Option<std::path::PathBuf> {
    Some(config_dir()?.join("graphmatrix").join("preferences.json"))
}

pub(crate) fn shortcuts_store_path() -> Option<std::path::PathBuf> {
    Some(config_dir()?.join("graphmatrix").join("shortcuts.json"))
}

pub(crate) fn load_shortcut_overrides() -> HashMap<String, String> {
    let Some(path) = shortcuts_store_path() else {
        return HashMap::new();
    };
    let Ok(text) = std::fs::read_to_string(path) else {
        return HashMap::new();
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&text) else {
        return HashMap::new();
    };
    let mut out = HashMap::new();
    if let Some(obj) = value.as_object() {
        for (key, val) in obj {
            let text = match val {
                serde_json::Value::String(s) => s.clone(),
                serde_json::Value::Array(items) => items
                    .first()
                    .and_then(serde_json::Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                _ => continue,
            };
            out.insert(key.clone(), text);
        }
    }
    out
}

pub(crate) fn save_shortcut_overrides(overrides: &HashMap<String, String>) {
    let Some(path) = shortcuts_store_path() else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let mut obj = serde_json::Map::new();
    for (key, value) in overrides {
        let arr = if value.trim().is_empty() {
            Vec::new()
        } else {
            vec![serde_json::Value::String(value.clone())]
        };
        obj.insert(key.clone(), serde_json::Value::Array(arr));
    }
    if let Ok(text) = serde_json::to_string_pretty(&serde_json::Value::Object(obj)) {
        let _ = std::fs::write(path, text);
    }
}

pub(crate) fn shortcut_defaults() -> Vec<(&'static str, Vec<String>)> {
    vec![
        ("file.save", vec!["Ctrl+S".into()]),
        ("file.open", vec!["Ctrl+O".into()]),
        ("edit.undo", vec!["Ctrl+Z".into()]),
        ("edit.redo", vec!["Ctrl+Shift+Z".into(), "Ctrl+Y".into()]),
        ("tools.palette", vec!["Ctrl+K".into()]),
        ("tools.preferences", vec!["Ctrl+,".into()]),
        ("export.graph", vec!["Ctrl+E".into()]),
        ("view.zen", vec!["F11".into(), "Ctrl+Shift+M".into()]),
    ]
}

pub(crate) fn canonical_combo(key: &str, mods: &gpui::Modifiers) -> String {
    let mut parts: Vec<String> = Vec::new();
    if mods.control || mods.platform {
        parts.push("Ctrl".into());
    }
    if mods.alt {
        parts.push("Alt".into());
    }
    if mods.shift {
        parts.push("Shift".into());
    }
    parts.push(key.to_string());
    parts.join("+")
}

pub(crate) fn graph_type_id(label: &str) -> &'static str {
    let lower = label.trim().to_lowercase();
    if lower.contains("stack") && lower.contains("line") {
        "stack-line"
    } else if lower.contains("stack") {
        "stack"
    } else if lower.contains("double") || lower.contains("2y") {
        "double-y"
    } else if lower.contains("twin") {
        "x-twin"
    } else if lower.contains("grid") {
        "grid"
    } else {
        "simple"
    }
}

pub(crate) fn graph_type_label(id: &str) -> &'static str {
    match id.trim().to_lowercase().as_str() {
        "stack" => "Stack (vertical)",
        "stack-line" => "Stacked line",
        "double-y" => "Double Y (2Y)",
        "x-twin" => "X-Twin",
        "grid" => "Grid (m × n)",
        _ => "Simple panel",
    }
}

pub(crate) const GRAPH_TYPE_IDS: [&str; 6] = [
    "simple",
    "stack",
    "stack-line",
    "double-y",
    "x-twin",
    "grid",
];

pub(crate) const GRAPH_TYPE_LABELS: [&str; 6] = [
    "Simple panel",
    "Stack (vertical)",
    "Stacked line",
    "Double Y (2Y)",
    "X-Twin",
    "Grid (m × n)",
];

/// Canonical core journal presets (must match `core.journals.journal_names()`).
pub(crate) const JOURNAL_NAMES: [&str; 8] = [
    "Default",
    "Nature (single column)",
    "Nature (double column)",
    "Science (single column)",
    "Science (double column)",
    "APS (single column)",
    "IEEE (single column)",
    "IEEE (double column)",
];

pub(crate) fn journal_canonical(value: &str) -> Option<&'static str> {
    let raw = value.trim();
    if raw.is_empty() {
        return Some("Default");
    }
    let lower = raw.to_lowercase().replace('_', " ");
    if lower.starts_with("default") || lower == "none" {
        return Some("Default");
    }
    if lower.contains("nature") {
        let double =
            lower.contains("double") || lower.contains("2 column") || lower.contains("· 2");
        return Some(if double {
            "Nature (double column)"
        } else {
            "Nature (single column)"
        });
    }
    if lower.contains("science") {
        let double =
            lower.contains("double") || lower.contains("2 column") || lower.contains("· 2");
        return Some(if double {
            "Science (double column)"
        } else {
            "Science (single column)"
        });
    }
    if lower.contains("aps") || lower.contains("american physical") {
        return Some("APS (single column)");
    }
    if lower.contains("ieee") {
        let double =
            lower.contains("double") || lower.contains("2 column") || lower.contains("· 2");
        return Some(if double {
            "IEEE (double column)"
        } else {
            "IEEE (single column)"
        });
    }
    None
}

/// Display label for a stored/snapshot journal value: canonical names are kept
/// consistent across the picker, inspector and status line.
pub(crate) fn journal_display_label(value: &str) -> String {
    match journal_canonical(value) {
        Some(canonical) => canonical.to_string(),
        None => value.trim().to_string(),
    }
}

pub(crate) fn journal_preset_metrics(canonical: &str) -> Option<(f64, f64, u32)> {
    match canonical {
        "Default" => Some((100.0, 75.0, 300)),
        "Nature (single column)" => Some((89.0, 70.0, 600)),
        "Nature (double column)" => Some((183.0, 120.0, 600)),
        "Science (single column)" => Some((55.0, 45.0, 600)),
        "Science (double column)" => Some((120.0, 90.0, 600)),
        "APS (single column)" => Some((85.0, 65.0, 600)),
        "IEEE (single column)" => Some((88.0, 66.0, 600)),
        "IEEE (double column)" => Some((181.0, 120.0, 600)),
        _ => None,
    }
}

pub(crate) const PAPER_OPTIONS: [&str; 10] = [
    "Light · 100 × 75 mm",
    "Dark · 100 × 75 mm",
    "Light · 180 × 120 mm",
    "Dark · 180 × 120 mm",
    "White · 180 × 120 mm",
    "Light · 90 × 60 mm",
    "Dark · 90 × 60 mm",
    "A4 portrait · 210 × 297 mm",
    "A4 landscape · 297 × 210 mm",
    "Letter · 216 × 279 mm",
];

pub(crate) fn paper_dimensions(label: &str) -> (f64, f64) {
    match label {
        l if l.contains("100 × 75") || l.contains("100 x 75") => (100.0, 75.0),
        l if l.contains("90 × 60") || l.contains("90 x 60") => (90.0, 60.0),
        l if l.contains("A4") => {
            if l.to_lowercase().contains("landscape") {
                (297.0, 210.0)
            } else {
                (210.0, 297.0)
            }
        }
        l if l.contains("Letter") => (216.0, 279.0),
        _ => (180.0, 120.0),
    }
}

pub(crate) const COLUMN_ROLE_OPTIONS: [&str; 10] = [
    "X", "Y", "YErr", "XErr", "Z", "Label", "Group", "Date", "Text", "-",
];

pub(crate) fn canonical_column_role(value: &str) -> Option<&'static str> {
    match value.trim().to_ascii_lowercase().as_str() {
        "x" => Some("X"),
        "y" => Some("Y"),
        "yerr" | "y_err" | "y error" | "y-error" => Some("YErr"),
        "xerr" | "x_err" | "x error" | "x-error" => Some("XErr"),
        "z" => Some("Z"),
        "label" => Some("Label"),
        "group" => Some("Group"),
        "date" | "datetime" | "date/time" => Some("Date"),
        "text" => Some("Text"),
        "-" | "disregard" | "none" | "" => Some("-"),
        _ => None,
    }
}

/// The 14 signal operations exposed by `core.analysis.signal.operations()`.
pub(crate) const SIGNAL_OPERATIONS: [&str; 14] = [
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
];

pub(crate) const NLS_MODELS: [&str; 10] = [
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
];

/// Map stored/snapshot journal display labels onto canonical core preset names.
pub(crate) fn normalize_snapshot_journals(snapshot: &mut AppSnapshot) {
    if let Some(canonical) = journal_canonical(&snapshot.figure.journal) {
        snapshot.figure.journal = canonical.to_string();
    }
    for fig in snapshot.figures.iter_mut() {
        if let Some(canonical) = journal_canonical(&fig.journal) {
            fig.journal = canonical.to_string();
        }
    }
}

/// Upgrade legacy demo API quick-reference entries to real GraphMatrixAPI calls.
pub(crate) fn ensure_console_api_refs(snapshot: &mut AppSnapshot) {
    let legacy = snapshot.console.api_refs.is_empty()
        || snapshot.console.api_refs.iter().any(|r| {
            matches!(
                r.call.as_str(),
                "api.project" | "api.analyze()" | "api.add_columns()" | "api.plot()"
            )
        }) && snapshot.console.api_refs.len() <= 4;
    if !legacy {
        return;
    }
    let refs = [
        ("api.analyze(\"linear\")", "Run analysis"),
        ("api.describe_project()", "Inspect project"),
        ("api.create_graph(\"Graph\")", "Create graph"),
        (
            "api.add_plot(\"Graph 1\", \"Book1/Sheet1\", \"X\", \"Y\")",
            "Add plot",
        ),
        (
            "api.set_property(\"Graph 1\", \"x_label\", \"X\")",
            "Edit graph property",
        ),
        ("api.project", "Current project"),
        ("api.undo_to(0)", "Jump timeline"),
        (
            "api.add_columns(\"Book1/Sheet1\", {\"Fit\": [1, 2]})",
            "Add result columns",
        ),
        (
            "api.export_graph(\"Graph 1\", \"figure.png\")",
            "Export figure",
        ),
    ];
    snapshot.console.api_refs = refs
        .into_iter()
        .map(|(call, description)| gm_bridge::ApiRef {
            call: call.into(),
            description: description.into(),
        })
        .collect();
}

pub(crate) const PLOT_STYLE_IDS: [&str; 14] = [
    "line",
    "scatter",
    "line+symbol",
    "bar",
    "area",
    "step",
    "errorbar",
    "color-mapped scatter",
    "heatmap",
    "contour",
    "3d scatter",
    "3d surface",
    "box",
    "violin",
];

pub(crate) const PLOT_STYLE_LABELS: [&str; 14] = [
    "Line",
    "Scatter",
    "Line + symbols",
    "Bar",
    "Area",
    "Step",
    "Errorbar",
    "Color-mapped scatter",
    "Heatmap",
    "Contour",
    "3D scatter",
    "3D surface",
    "Box + points",
    "Violin",
];

pub(crate) fn plot_style_id(label: &str) -> &'static str {
    let lower = label.trim().to_lowercase();
    if lower.starts_with("violin") {
        "violin"
    } else if lower.starts_with("box") || lower == "box + points" {
        "box"
    } else if lower.contains("3d") && lower.contains("surface") {
        "3d surface"
    } else if lower.contains("3d") && lower.contains("scatter") {
        "3d scatter"
    } else if lower.contains("color") && lower.contains("scatter") {
        "color-mapped scatter"
    } else if lower.contains("heatmap") {
        "heatmap"
    } else if lower.contains("contour") {
        "contour"
    } else if lower.contains("error") {
        "errorbar"
    } else if lower.contains("step") {
        "step"
    } else if lower.contains("area") {
        "area"
    } else if lower.contains("bar") {
        "bar"
    } else if lower.contains("scatter") {
        "scatter"
    } else if lower.contains("symbol") {
        "line+symbol"
    } else {
        "line"
    }
}

pub(crate) fn plot_style_label(kind: &str) -> &'static str {
    match plot_style_id(kind) {
        "scatter" => "Scatter",
        "line+symbol" => "Line + symbols",
        "bar" => "Bar",
        "area" => "Area",
        "step" => "Step",
        "errorbar" => "Errorbar",
        "color-mapped scatter" => "Color-mapped scatter",
        "heatmap" => "Heatmap",
        "contour" => "Contour",
        "3d scatter" => "3D scatter",
        "3d surface" => "3D surface",
        "box" => "Box + points",
        "violin" => "Violin",
        _ => "Line",
    }
}

pub(crate) fn plot_kind_for_plot(plot: &gm_bridge::Plot) -> &'static str {
    if !plot.style_kind.trim().is_empty() {
        plot_style_id(&plot.style_kind)
    } else if !plot.symbol.trim().is_empty() {
        "line+symbol"
    } else {
        "line"
    }
}

pub(crate) const DATE_FORMAT_OPTIONS: [&str; 8] = [
    "DD-MM-YYYY",
    "YYYY-MM-DD",
    "MM-DD-YYYY",
    "DD/MM/YYYY",
    "MM/DD/YYYY",
    "DD MMM YYYY",
    "MMM DD, YYYY",
    "MMM dd",
];

pub(crate) fn normalize_date_format(value: &str) -> String {
    let trimmed = value.trim();
    if trimmed.is_empty() {
        "DD-MM-YYYY".into()
    } else {
        trimmed.to_string()
    }
}

pub(crate) fn load_preferences() -> crate::Preferences {
    let mut prefs: crate::Preferences = preferences_store_path()
        .and_then(|path| std::fs::read_to_string(path).ok())
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default();
    prefs.color_slots.resize(10, String::new());
    prefs.color_slots.truncate(10);
    if prefs.plot_theme.trim().is_empty() {
        prefs.plot_theme = "Precision Instrument".into();
    }
    prefs.canvas_theme = match prefs.canvas_theme.trim().to_ascii_lowercase().as_str() {
        "classic-light" | "light" => "classic-light".into(),
        _ => "classic-dark".into(),
    };
    if !prefs.axis_label_gap.is_finite() {
        prefs.axis_label_gap = gm_figure::DEFAULT_AXIS_LABEL_GAP as f64;
    }
    prefs.axis_label_gap = prefs.axis_label_gap.clamp(0.0, 40.0);
    prefs.date_format = normalize_date_format(&prefs.date_format);
    if !matches!(prefs.ui_refresh_rate_hz, 0 | 30 | 60 | 90) {
        prefs.ui_refresh_rate_hz = 0;
    }
    prefs
}

pub(crate) fn refresh_rate_label(hz: u32) -> String {
    if hz == 0 {
        "Native".into()
    } else {
        hz.to_string()
    }
}

pub(crate) fn parse_refresh_rate(value: &str) -> u32 {
    match value.trim().to_lowercase().as_str() {
        "30" => 30,
        "60" => 60,
        "90" => 90,
        _ => 0,
    }
}

/// Normalise a hex colour to uppercase `RRGGBB` (accepts `#rgb`/`#rrggbb`).
pub(crate) fn normalize_hex_color(text: &str) -> Option<String> {
    let raw = text.trim().trim_start_matches('#');
    if !raw.chars().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    match raw.len() {
        3 => Some(
            raw.chars()
                .flat_map(|c| [c, c])
                .collect::<String>()
                .to_uppercase(),
        ),
        6 => Some(raw.to_uppercase()),
        _ => None,
    }
}

pub(crate) fn save_preferences(prefs: &crate::Preferences) {
    let Some(path) = preferences_store_path() else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Ok(text) = serde_json::to_string_pretty(prefs) {
        let _ = std::fs::write(path, text);
    }
}

pub(crate) fn load_recent_projects() -> Vec<String> {
    let Some(path) = recent_store_path() else {
        return Vec::new();
    };
    let Ok(text) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    let mut paths: Vec<String> = serde_json::from_str(&text).unwrap_or_default();
    paths.retain(|p| std::path::Path::new(&expand_home(p)).exists());
    paths.truncate(5);
    paths
}

pub(crate) fn rpc_method_is_project_mutation(method: &str) -> bool {
    matches!(
        method,
        "project.new"
            | "project.open"
            | "project.save"
            | "project.save_as"
            | "project.recover_autosave"
            | "editor.undo"
            | "editor.redo"
            | "graph.create"
            | "graph.remove"
            | "graph.apply"
            | "graph.rename"
            | "graph.duplicate"
            | "graph.add_layer"
            | "graph.remove_layer"
            | "graph.move_layer"
            | "graph.add_plot"
            | "graph.update_plot"
            | "graph.remove_plot"
            | "graph.add_annotation"
            | "graph.remove_annotation"
            | "graph.add_refline"
            | "graph.remove_refline"
            | "graph.update_refline"
            | "graph.reset_layout"
            | "graph.trim_grid"
            | "drawing.add"
            | "drawing.update"
            | "drawing.remove"
            | "worksheet.set_cells"
            | "worksheet.formula"
            | "worksheet.row_col_op"
            | "worksheet.column_field"
            | "worksheet.fill"
            | "worksheet.move_column"
            | "worksheet.add"
            | "worksheet.remove"
            | "worksheet.rename"
            | "worksheet.duplicate"
            | "workbook.add"
            | "workbook.remove"
            | "workbook.rename"
            | "analysis.add_columns"
            | "analysis.plot_curve"
            | "analysis.annotate"
            | "selection.set_rows"
            | "worksheet.formula_options"
            | "worksheet.set_date_column"
            | "graph.add_inset"
            | "graph.update_inset"
            | "graph.remove_inset"
            | "graph.compose"
            | "graph.set_date_axis"
            | "recipe.save"
            | "recipe.delete"
            | "recipe.run"
            | "timeline.goto"
            | "versions.create"
            | "versions.restore"
            | "versions.delete"
            | "import.run"
            | "template.save"
            | "template.apply"
            | "journal.apply"
            | "live.start"
            | "live.stop"
            | "batch.import"
            | "batch.analysis"
            | "digitize.run"
    )
}

pub(crate) fn snapshot_is_stale(current_revision: u64, incoming_revision: u64) -> bool {
    incoming_revision < current_revision
}

pub(crate) fn bridge_error_is_disconnect(message: &str) -> bool {
    let lower = message.to_lowercase();
    lower.contains("disconnected")
        || lower.contains("eof")
        || lower.contains("exited")
        || lower.contains("timed out")
        || lower.contains("write bridge request")
        || lower.contains("broken pipe")
        || lower.contains("pipeline")
}

impl GraphMatrixApp {
    // ------------------------------------------------------------------
    // Bridge + history helpers
    // ------------------------------------------------------------------
    /// Local-only demo state is available only in explicit demo mode with no
    /// sidecar; a real project never silently degrades to local demo edits.
    pub(crate) fn local_demo(&self) -> bool {
        self.bridge.is_none() && self.demo_mode
    }

    pub(crate) fn mutations_enabled(&self) -> bool {
        self.bridge.is_some() || self.demo_mode
    }

    pub(crate) fn ensure_writable(&mut self, context: &str, cx: &mut Context<Self>) -> bool {
        if self.mutations_enabled() {
            return true;
        }
        let reason = self
            .connection_error
            .clone()
            .unwrap_or_else(|| "Python sidecar is not connected".into());
        self.notify_error(format!("{context} is unavailable: {reason}"), cx);
        false
    }

    pub(crate) fn note_revision(&mut self, result: &Value) {
        if let Some(revision) = result.get("revision").and_then(Value::as_u64)
            && revision >= self.snapshot.revision
        {
            self.snapshot.revision = revision;
            self.last_ack_revision = revision;
        }
    }

    pub(crate) fn rpc(&mut self, method: &str, mut params: Value) -> Result<Value, String> {
        if rpc_method_is_project_mutation(method)
            && let Some(obj) = params.as_object_mut()
        {
            self.bridge_request_seq += 1;
            let request_id = self.bridge_request_seq;
            obj.insert("request_id".into(), json!(request_id));
            obj.insert("base_revision".into(), json!(self.snapshot.revision));
        }
        let result = match self.bridge.as_mut() {
            Some(bridge) => bridge.request(method, params),
            None => Err("Python bridge unavailable".into()),
        };
        match result {
            Ok(result) => {
                self.note_revision(&result);
                Ok(result)
            }
            Err(err) => {
                if err.contains("stale revision") {
                    self.resync_pending = true;
                }
                Err(err)
            }
        }
    }

    pub(crate) fn rpc_start(&mut self, method: &str, params: Value) -> Result<u64, String> {
        match self.bridge.as_mut() {
            Some(bridge) => bridge.send_request(method, params),
            None => Err("Python bridge unavailable".into()),
        }
    }

    /// Submit a long-running request through the sidecar's cancellable
    /// scheduler. Progress/completion arrive as sidecar events; the UI keeps
    /// rendering and accepts keyboard input while the request runs.
    pub(crate) fn start_async_request(
        &mut self,
        method: &str,
        mut params: Value,
        kind: crate::PendingKind,
        context: &str,
        cx: &mut Context<Self>,
    ) -> bool {
        if self.bridge.is_none() {
            self.notify_error(
                format!("{context} requires the Python sidecar. Reconnect first."),
                cx,
            );
            return false;
        }
        let mut request_id = 0u64;
        if rpc_method_is_project_mutation(method) {
            self.bridge_request_seq += 1;
            request_id = self.bridge_request_seq;
            if let Some(obj) = params.as_object_mut() {
                obj.insert("request_id".into(), json!(request_id));
                obj.insert("base_revision".into(), json!(self.snapshot.revision));
            }
        }
        if let Some(obj) = params.as_object_mut() {
            obj.insert("async".into(), json!(true));
            obj.insert("timeout".into(), json!(120.0));
        }
        let base_revision = self.snapshot.revision;
        let frame_id = match self.bridge.as_mut() {
            Some(bridge) => match bridge.send_request(method, params) {
                Ok(id) => id,
                Err(err) => {
                    if let Some(reason) = self.bridge_disconnect_reason(&err) {
                        self.mark_disconnected(reason);
                    }
                    self.notify_error(format!("{context} failed to start: {err}"), cx);
                    return false;
                }
            },
            None => return false,
        };
        self.pending_requests.push(crate::PendingRequest {
            id: frame_id,
            method: method.to_string(),
            kind,
            context: context.to_string(),
            request_id,
            base_revision,
            task_id: None,
            started: std::time::Instant::now(),
        });
        self.status_message = Some(format!("{context}…"));
        cx.notify();
        true
    }

    pub(crate) fn cancel_pending_analysis(&mut self, cx: &mut Context<Self>) {
        let has_analysis = self
            .pending_requests
            .iter()
            .any(|p| matches!(p.kind, crate::PendingKind::Analysis));
        if !has_analysis {
            return;
        }
        if let Some(bridge) = self.bridge.as_mut() {
            let mut params = json!({});
            if let Some(task_id) = self
                .pending_requests
                .iter()
                .find(|p| matches!(p.kind, crate::PendingKind::Analysis))
                .and_then(|request| request.task_id)
            {
                params = json!({"task_id": task_id});
            }
            let _ = bridge.send_request("analysis.cancel", params);
        }
        self.status_message = Some("Cancelling analysis…".into());
        cx.notify();
    }

    pub(crate) fn poll_pending_requests(&mut self, cx: &mut Context<Self>) {
        if self.bridge.is_none() {
            return;
        }
        let mut responses: Vec<(usize, Result<Value, String>)> = Vec::new();
        for (idx, pending) in self.pending_requests.iter().enumerate() {
            let Some(bridge) = self.bridge.as_mut() else {
                break;
            };
            if let Some(result) = bridge.poll_response(pending.id) {
                responses.push((idx, result));
            }
        }
        for (idx, result) in responses.into_iter().rev() {
            if idx >= self.pending_requests.len() {
                continue;
            }
            match result {
                Ok(value) => {
                    if let Some(task_id) = value.get("task_id").and_then(Value::as_u64) {
                        self.pending_requests[idx].task_id = Some(task_id);
                        if let Some(event) = self.buffered_task_events.remove(&task_id) {
                            self.handle_task_completed_event(event, cx);
                        }
                    } else {
                        self.complete_pending_request(idx, Ok(value), cx);
                    }
                }
                Err(err) => {
                    if let Some(reason) = self.bridge_disconnect_reason(&err) {
                        self.mark_disconnected(reason);
                    } else {
                        self.resync_pending = true;
                    }
                    self.complete_pending_request(idx, Err(err), cx);
                }
            }
        }
        // Client-side timeout/cancel safety net for tasks that stop responding.
        let stale: Vec<(usize, Option<u64>)> = self
            .pending_requests
            .iter()
            .enumerate()
            .filter(|(_, p)| p.started.elapsed().as_secs_f64() > 90.0)
            .map(|(idx, p)| (idx, p.task_id))
            .collect();
        for (idx, task_id) in stale.into_iter().rev() {
            if let Some(bridge) = self.bridge.as_mut() {
                let _ = bridge.send_request("task.cancel", json!({"task_id": task_id}));
            }
            if idx < self.pending_requests.len() {
                self.complete_pending_request(
                    idx,
                    Err("request timed out in the UI after 90s".into()),
                    cx,
                );
            }
        }
    }

    pub(crate) fn handle_task_completed_event(&mut self, event: Value, cx: &mut Context<Self>) {
        let Some(task_id) = event.get("task_id").and_then(Value::as_u64) else {
            return;
        };
        let Some(idx) = self
            .pending_requests
            .iter()
            .position(|p| p.task_id == Some(task_id))
        else {
            // Completion can race ahead of the accepted response; keep the
            // event until the response reveals the task id.
            self.buffered_task_events.insert(task_id, event);
            return;
        };
        let ok = event.get("ok").and_then(Value::as_bool).unwrap_or(false);
        if ok {
            let result = event.get("result").cloned().unwrap_or(Value::Null);
            self.complete_pending_request(idx, Ok(result), cx);
        } else {
            let err = event
                .get("error")
                .and_then(Value::as_str)
                .unwrap_or("request failed")
                .to_string();
            self.complete_pending_request(idx, Err(err), cx);
        }
    }

    pub(crate) fn complete_pending_request(
        &mut self,
        idx: usize,
        outcome: Result<Value, String>,
        cx: &mut Context<Self>,
    ) {
        if idx >= self.pending_requests.len() {
            return;
        }
        let pending = self.pending_requests.remove(idx);
        let context = pending.context.clone();
        let result = match outcome {
            Ok(result) => result,
            Err(err) => {
                let already_disconnected = self.connection_error.is_some() && self.bridge.is_none();
                if !already_disconnected {
                    if let Some(reason) = self.bridge_disconnect_reason(&err) {
                        self.mark_disconnected(reason);
                    } else {
                        self.resync_pending = true;
                    }
                }
                self.notify_error(format!("{context} failed: {err}"), cx);
                self.status_message = Some(format!("{context} failed"));
                cx.notify();
                return;
            }
        };
        let incoming_revision = result
            .get("revision")
            .and_then(Value::as_u64)
            .unwrap_or(pending.base_revision);
        if incoming_revision < self.snapshot.revision {
            self.resync_pending = true;
            self.notify_error(
                format!(
                    "{context}: stale response revision {incoming_revision} is older than UI revision {}; response discarded",
                    self.snapshot.revision
                ),
                cx,
            );
            cx.notify();
            return;
        }
        self.note_revision(&result);
        match pending.kind {
            crate::PendingKind::Analysis => {
                self.last_analysis = Some(result.clone());
                self.analysis_history.push(result.clone());
                self.apply_analysis_result(&result);
                self.status_message = Some(format!(
                    "{} complete · {} result rows",
                    self.snapshot.analysis.results.title,
                    self.snapshot.analysis.results.rows.len()
                ));
                cx.notify();
            }
            crate::PendingKind::Import {
                path,
                rows,
                columns,
            } => {
                let rows = result.get("rows").and_then(Value::as_u64).unwrap_or(rows);
                let columns = result
                    .get("columns")
                    .and_then(Value::as_u64)
                    .unwrap_or(columns as u64) as usize;
                let success = if rows > 0 || columns > 0 {
                    format!("Imported {rows} rows × {columns} columns from {path}")
                } else if let Some(sheet) = result.get("sheet").and_then(Value::as_str) {
                    format!("Imported {sheet} from {path}")
                } else {
                    format!("Imported {path}")
                };
                self.start_async_request(
                    "snapshot.full",
                    json!({}),
                    crate::PendingKind::ApplySnapshot {
                        success,
                        workspace: Some(Workspace::Worksheet),
                        mark_dirty: true,
                        select_sheet: true,
                    },
                    "Refresh imported project",
                    cx,
                );
            }
            crate::PendingKind::Open { path } => {
                if let Some(value) = result.get("snapshot").cloned() {
                    match Self::snapshot_from_value(value) {
                        Ok(snapshot) => {
                            self.snapshot = snapshot;
                            self.last_ack_revision = self.snapshot.revision;
                            self.rebuild_figures_from_snapshot();
                            self.active_tab = 0;
                            self.show_welcome = false;
                            self.workspace = if self.figures.is_empty() {
                                Workspace::Worksheet
                            } else {
                                Workspace::Figure
                            };
                            self.analysis_tool = "peaks".into();
                            self.last_analysis = None;
                            self.analysis_history.clear();
                            self.sheet_cache.clear();
                            self.startup_path = Some(path.clone());
                            self.remember_recent(&path);
                            self.status_message = Some(format!("Opened {path}"));
                            self.refresh_recovery_info();
                            cx.notify();
                        }
                        Err(err) => self.notify_error(err, cx),
                    }
                } else {
                    self.notify_error("Bridge returned no snapshot", cx);
                }
            }
            crate::PendingKind::Save { target } => {
                let saved = result
                    .get("path")
                    .and_then(Value::as_str)
                    .unwrap_or(&target)
                    .to_string();
                self.snapshot.project.path = saved.clone();
                self.snapshot.project.file_name =
                    saved.rsplit('/').next().unwrap_or(&saved).to_string();
                self.snapshot.project.dirty = false;
                self.startup_path = Some(saved.clone());
                self.recovery_info = None;
                self.remember_recent(&saved);
                self.toast = None;
                self.status_message = Some(format!("Saved {saved}"));
                cx.notify();
            }
            crate::PendingKind::Recipe { name } => {
                let message = result
                    .get("message")
                    .and_then(Value::as_str)
                    .map(str::to_string)
                    .unwrap_or_else(|| format!("Recipe {name} complete"));
                if self.refresh_snapshot_from_bridge(cx) {
                    self.status_message = Some(message);
                } else {
                    self.status_message = Some(format!("Recipe {name} finished"));
                }
                cx.notify();
            }
            crate::PendingKind::ApplySnapshot {
                success,
                workspace,
                mark_dirty,
                select_sheet,
            } => match Self::snapshot_from_value(result) {
                Ok(snapshot) => {
                    self.apply_live_snapshot(snapshot, Vec::new(), cx);
                    if select_sheet {
                        if let Some(idx) = self
                            .snapshot
                            .project
                            .sheets
                            .iter()
                            .position(|s| s.name == self.snapshot.worksheet.sheet)
                        {
                            self.snapshot.project.active_sheet = idx;
                        }
                        self.explorer_selected_kind = "sheet".into();
                        self.explorer_selected_name = self.snapshot.worksheet.sheet.clone();
                    }
                    if let Some(workspace) = workspace {
                        self.workspace = workspace;
                    }
                    self.show_welcome = false;
                    if mark_dirty {
                        self.mark_dirty();
                    }
                    self.status_message = Some(success);
                    cx.notify();
                }
                Err(err) => self.notify_error(err, cx),
            },
        }
    }

    /// Non-project notifications (console interrupt/clear, IPC handshake ACKs)
    /// where discarding a failure cannot lose project data.
    pub(crate) fn bridge_notify(&mut self, method: &str, params: Value) {
        if let Err(err) = self.rpc(method, params)
            && let Some(reason) = self.bridge_disconnect_reason(&err)
        {
            self.mark_disconnected(reason);
        }
    }

    fn bridge_disconnect_reason(&mut self, err: &str) -> Option<String> {
        let dead = match self.bridge.as_mut() {
            Some(bridge) => bridge.is_alive().err(),
            None => Some("Python sidecar is not connected".to_string()),
        };
        if let Some(reason) = dead {
            return Some(reason);
        }
        if bridge_error_is_disconnect(err) {
            return Some(err.to_string());
        }
        None
    }

    pub(crate) fn mark_disconnected(&mut self, reason: String) {
        if let Some(mut bridge) = self.bridge.take() {
            bridge.shutdown();
        }
        if self.snapshot.project.dirty {
            self.lost_unsaved_work = true;
        }
        self.connection_error = Some(format!(
            "Python sidecar disconnected: {reason}. Project edits are disabled until you reconnect."
        ));
        self.resync_pending = false;
        self.pending_console = None;
        self.pending_requests.clear();
        self.buffered_task_events.clear();
    }

    /// Send a project mutation with request id + base revision and reject
    /// stale or unsuccessful responses. Returns the bridge result on success.
    pub(crate) fn bridge_mutate(&mut self, method: &str, params: Value) -> Result<Value, String> {
        if self.bridge.is_none() {
            if self.demo_mode {
                return Ok(Value::Null);
            }
            if self.connection_error.is_none() {
                self.connection_error = Some(
                    "Python sidecar is not connected. Project edits are disabled until you reconnect."
                        .into(),
                );
            }
            return Err("Python sidecar is not connected".into());
        }
        let request_id = self.bridge_request_seq + 1;
        self.bridge_request_seq = request_id;
        let base_revision = self.snapshot.revision;
        let mut params = if params.is_null() { json!({}) } else { params };
        if let Some(obj) = params.as_object_mut() {
            obj.insert("request_id".into(), json!(request_id));
            obj.insert("base_revision".into(), json!(base_revision));
        } else {
            return Err(format!("{method} params must be an object"));
        }
        let outcome = match self.bridge.as_mut() {
            Some(bridge) => bridge.request(method, params),
            None => Err("Python sidecar is not connected".into()),
        };
        match outcome {
            Ok(result) => {
                if !result.is_null() {
                    let revision = result.get("revision").and_then(Value::as_u64);
                    let Some(revision) = revision else {
                        return Err(format!(
                            "{method} succeeded without a project revision; response discarded"
                        ));
                    };
                    if snapshot_is_stale(self.snapshot.revision, revision) {
                        self.resync_pending = true;
                        return Err(format!(
                            "stale response revision {revision} is older than UI revision {}; response discarded",
                            self.snapshot.revision
                        ));
                    }
                    self.snapshot.revision = revision;
                    self.last_ack_revision = revision;
                }
                Ok(result)
            }
            Err(err) => {
                if let Some(reason) = self.bridge_disconnect_reason(&err) {
                    self.mark_disconnected(reason);
                } else {
                    self.resync_pending = true;
                }
                Err(err)
            }
        }
    }

    /// Truthful project mutation helper: success only when the sidecar
    /// acknowledged the edit at a non-stale revision; failures surface in the
    /// active workspace and trigger an authoritative resync/retry path.
    pub(crate) fn mutate(
        &mut self,
        method: &str,
        params: Value,
        context: &str,
        cx: &mut Context<Self>,
    ) -> bool {
        match self.bridge_mutate(method, params) {
            Ok(_) => true,
            Err(err) => {
                let msg = if self.connection_error.is_some() {
                    format!(
                        "{context} failed: {err}. Sidecar disconnected — reconnect to continue."
                    )
                } else {
                    format!("{context} failed: {err}")
                };
                self.notify_error(msg, cx);
                false
            }
        }
    }

    pub(crate) fn require_mutations_silent(&mut self, context: &str) -> bool {
        if self.mutations_enabled() {
            return true;
        }
        let reason = self
            .connection_error
            .clone()
            .unwrap_or_else(|| "Python sidecar is not connected".into());
        let msg = format!("{context} is unavailable: {reason}. Reconnect to continue.");
        self.status_message = Some(msg.clone());
        self.toast = Some((msg, true));
        false
    }

    pub(crate) fn mutate_silent(&mut self, method: &str, params: Value, context: &str) -> bool {
        match self.bridge_mutate(method, params) {
            Ok(_) => true,
            Err(err) => {
                let msg = if self.connection_error.is_some() {
                    format!(
                        "{context} failed: {err}. Sidecar disconnected — reconnect to continue."
                    )
                } else {
                    format!("{context} failed: {err}")
                };
                self.status_message = Some(msg.clone());
                self.toast = Some((msg, true));
                false
            }
        }
    }

    /// Ephemeral view-state sync (selection, active graph/sheet, prefs). These
    /// are not project edits and may be skipped while disconnected.
    pub(crate) fn view_sync(&mut self, method: &str, params: Value) {
        if self.bridge.is_none() {
            return;
        }
        if let Err(err) = self.rpc(method, params)
            && let Some(reason) = self.bridge_disconnect_reason(&err)
        {
            self.mark_disconnected(reason);
        }
    }

    pub(crate) fn refresh_recovery_info(&mut self) {
        let path = {
            let current = self.snapshot.project.path.trim();
            if current.is_empty() {
                self.startup_path.clone().unwrap_or_default()
            } else {
                current.to_string()
            }
        };
        if path.is_empty() || self.bridge.is_none() {
            self.recovery_info = None;
            return;
        }
        self.recovery_info = self
            .rpc("project.recovery_info", json!({"path": path}))
            .ok();
    }

    pub(crate) fn reconnect_bridge(&mut self, cx: &mut Context<Self>) {
        if let Some(mut old) = self.bridge.take() {
            old.shutdown();
        }
        let target = {
            let current = self.snapshot.project.path.trim();
            if current.is_empty() {
                self.startup_path.clone().unwrap_or_default()
            } else {
                current.to_string()
            }
        };
        let lost_work = self.lost_unsaved_work || self.snapshot.project.dirty;
        let mut client = match gm_bridge::BridgeClient::spawn() {
            Ok(client) => client,
            Err(err) => {
                let msg = format!("Reconnect failed: {err}");
                self.connection_error = Some(msg.clone());
                self.notify_error(msg, cx);
                return;
            }
        };
        if let Err(err) = client.handshake() {
            client.shutdown();
            let msg = format!("Reconnect failed: {err}");
            self.connection_error = Some(msg.clone());
            self.notify_error(msg, cx);
            return;
        }
        let result = if !target.trim().is_empty() {
            client.request("project.open", json!({"path": target}))
        } else {
            client.request("project.new", json!({}))
        };
        match result {
            Ok(response) => {
                self.bridge = Some(client);
                self.connection_error = None;
                self.lost_unsaved_work = false;
                let snapshot = response
                    .get("snapshot")
                    .cloned()
                    .and_then(|value| Self::snapshot_from_value(value).ok());
                if let Some(snapshot) = snapshot {
                    let old_tab = self.active_tab;
                    let old_workspace = self.workspace;
                    self.apply_live_snapshot(snapshot, Vec::new(), cx);
                    if old_workspace != Workspace::Timeline {
                        self.workspace = old_workspace;
                    }
                    self.active_tab = old_tab.min(self.figures.len().saturating_sub(1));
                    if let Some(fig) = self.figures.get(self.active_tab) {
                        self.snapshot.figure = fig.clone();
                    }
                }
                self.startup_path = if target.trim().is_empty() {
                    None
                } else {
                    Some(target.clone())
                };
                self.refresh_recovery_info();
                let recovery_available = self
                    .recovery_info
                    .as_ref()
                    .and_then(|v| v.get("available"))
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let mut msg = if target.trim().is_empty() {
                    format!(
                        "Reconnected · new project (revision {})",
                        self.snapshot.revision
                    )
                } else {
                    format!(
                        "Reconnected to {target} (revision {})",
                        self.snapshot.revision
                    )
                };
                if lost_work {
                    msg.push_str(
                        "; unsaved in-memory changes after the last explicit save/autosave were not preserved",
                    );
                }
                if recovery_available {
                    let rev = self
                        .recovery_info
                        .as_ref()
                        .and_then(|v| v.get("recovery_revision"))
                        .and_then(Value::as_u64)
                        .unwrap_or(0);
                    msg.push_str(&format!(
                        ". Autosave recovery is available (revision {rev})"
                    ));
                }
                self.status_message = Some(msg);
                cx.notify();
            }
            Err(err) => {
                client.shutdown();
                let msg = format!("Reconnect failed: {err}");
                self.connection_error = Some(msg.clone());
                self.notify_error(msg, cx);
            }
        }
    }

    pub(crate) fn recover_autosave(&mut self, cx: &mut Context<Self>) {
        if !self.ensure_writable("Recover autosave", cx) {
            return;
        }
        let path = {
            let current = self.snapshot.project.path.trim();
            if current.is_empty() {
                self.startup_path.clone().unwrap_or_default()
            } else {
                current.to_string()
            }
        };
        if path.is_empty() {
            self.notify_error("No project path is available for autosave recovery", cx);
            return;
        }
        let result = self.bridge_mutate("project.recover_autosave", json!({"path": path}));
        match result {
            Ok(value) => {
                if let Some(snapshot) = value
                    .get("snapshot")
                    .cloned()
                    .and_then(|v| Self::snapshot_from_value(v).ok())
                {
                    self.apply_live_snapshot(snapshot, Vec::new(), cx);
                    self.recovery_info = None;
                    self.lost_unsaved_work = false;
                    self.status_message = Some(format!(
                        "Recovered autosave for {path} (revision {})",
                        self.snapshot.revision
                    ));
                } else {
                    self.notify_error("Autosave recovery returned no snapshot", cx);
                }
            }
            Err(err) => {
                self.notify_error(format!("Recover autosave failed: {err}"), cx);
            }
        }
        cx.notify();
    }

    pub(crate) fn effective_shortcuts(&self, action_id: &str) -> Vec<String> {
        if let Some(value) = self.shortcut_overrides.get(action_id) {
            if value.trim().is_empty() {
                return Vec::new();
            }
            return vec![value.clone()];
        }
        shortcut_defaults()
            .into_iter()
            .find(|(id, _)| *id == action_id)
            .map(|(_, values)| values)
            .unwrap_or_default()
    }

    pub(crate) fn shortcut_matches(&self, action_id: &str, combo: &str) -> bool {
        let wanted = combo.trim().to_lowercase();
        self.effective_shortcuts(action_id)
            .iter()
            .any(|value| value.trim().to_lowercase() == wanted)
    }

    pub(crate) fn shortcut_action_for(&self, combo: &str) -> Option<&'static str> {
        let wanted = combo.trim().to_lowercase();
        for (action_id, defaults) in shortcut_defaults() {
            let values = if let Some(override_value) = self.shortcut_overrides.get(action_id) {
                if override_value.trim().is_empty() {
                    Vec::new()
                } else {
                    vec![override_value.clone()]
                }
            } else {
                defaults
            };
            if values
                .iter()
                .any(|value| value.trim().to_lowercase() == wanted)
            {
                return Some(action_id);
            }
        }
        None
    }

    pub(crate) fn apply_shortcut_action(
        &mut self,
        action_id: &str,
        cx: &mut Context<Self>,
    ) -> bool {
        let act = match action_id {
            "file.save" => Act::SaveProject,
            "file.open" => Act::OpenProject,
            "edit.undo" => Act::Undo,
            "edit.redo" => Act::Redo,
            "tools.palette" => Act::ShowCommandPalette,
            "tools.preferences" => Act::ShowPreferences,
            "export.graph" => Act::OpenExport,
            "view.zen" => Act::ToggleZen,
            _ => return false,
        };
        self.apply_act(act, cx);
        true
    }

    /// Rust undo snapshots are only used for explicit local demo mode.
    /// With a live sidecar, the Python command stack is the single project
    /// history authority and the GUI calls editor.undo/editor.redo.
    pub(crate) fn push_undo(&mut self) {
        if !self.local_demo() {
            return;
        }
        self.undo_stack.push(AppHistoryState {
            snapshot: self.snapshot.clone(),
            figures: self.figures.clone(),
        });
        if self.undo_stack.len() > 80 {
            self.undo_stack.remove(0);
        }
        self.redo_stack.clear();
    }

    pub(crate) fn restore_history(&mut self, state: AppHistoryState) {
        self.snapshot = state.snapshot;
        self.figures = state.figures;
        if self.figures.is_empty() {
            self.figures.push(self.snapshot.figure.clone());
        }
        self.active_tab = self.active_tab.min(self.figures.len().saturating_sub(1));
        self.editing = None;
        self.annotation_editing = None;
    }

    pub(crate) fn sync_figures(&mut self) {
        if self.figures.is_empty() {
            self.snapshot.figure = self.empty_figure.clone();
            self.snapshot.project.graphs.clear();
            self.snapshot.project.active_graph = 0;
            self.active_tab = 0;
            return;
        }
        self.snapshot.figure = self.figures[0].clone();
        self.snapshot.project.graphs = self
            .figures
            .iter()
            .map(|fig| gm_bridge::GraphRef {
                name: fig.name.clone(),
                plots: fig.plots.len() as u32,
            })
            .collect();
        self.snapshot.project.active_graph = self.active_tab;
    }

    pub(crate) fn rebuild_figures_from_snapshot(&mut self) {
        if !self.snapshot.figures.is_empty() {
            let mut figures = self.snapshot.figures.clone();
            for (idx, graph) in self.snapshot.project.graphs.iter().enumerate() {
                if let Some(fig) = figures.get_mut(idx) {
                    fig.name = graph.name.clone();
                }
            }
            self.figures = figures;
            if self.figures.is_empty() {
                self.active_tab = 0;
            } else {
                self.active_tab = self.active_tab.min(self.figures.len() - 1);
            }
            self.sync_figures();
            return;
        }
        let base = self.snapshot.figure.clone();
        let mut figures = Vec::new();
        if self.snapshot.project.graphs.is_empty() {
            self.empty_figure = base;
        } else {
            for (idx, graph) in self.snapshot.project.graphs.iter().enumerate() {
                if idx == 0 {
                    let mut fig = base.clone();
                    fig.name = graph.name.clone();
                    figures.push(fig);
                } else if idx == 1 && graph.name.to_lowercase().contains("calibration") {
                    let mut fig = crate::figure_ws::calibration_figure(&base);
                    fig.name = graph.name.clone();
                    figures.push(fig);
                } else {
                    let mut fig = base.clone();
                    fig.id = format!("graph-{}", idx + 1);
                    fig.name = graph.name.clone();
                    fig.title = graph.name.clone();
                    fig.plots.clear();
                    fig.legend.clear();
                    fig.reflines.clear();
                    figures.push(fig);
                }
            }
        }
        self.figures = figures;
        if self.figures.is_empty() {
            self.active_tab = 0;
        } else {
            self.active_tab = self.active_tab.min(self.figures.len() - 1);
        }
        self.sync_figures();
    }

    pub(crate) fn notify_error(&mut self, msg: impl Into<String>, cx: &mut Context<Self>) {
        let msg = msg.into();
        self.status_message = Some(msg.clone());
        self.toast = Some((msg, true));
        cx.notify();
    }

    pub(crate) fn remember_recent(&mut self, path: &str) {
        let path = path.trim();
        if path.is_empty() {
            return;
        }
        let path = expand_home(path);
        self.recent_projects.retain(|p| p != &path);
        self.recent_projects.insert(0, path.clone());
        self.recent_projects.truncate(5);
        if let Some(store) = recent_store_path() {
            if let Some(parent) = store.parent() {
                let _ = std::fs::create_dir_all(parent);
            }
            if let Ok(text) = serde_json::to_string_pretty(&self.recent_projects) {
                let _ = std::fs::write(store, text);
            }
        }
        let current_path = {
            let project_path = self.snapshot.project.path.trim();
            if project_path.is_empty() {
                path.to_string()
            } else {
                project_path.to_string()
            }
        };
        self.snapshot.project.recent = self
            .recent_projects
            .iter()
            .map(|p| gm_bridge::Recent {
                name: std::path::Path::new(p)
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or(p)
                    .to_string(),
                path: p.clone(),
                when: "Recent".into(),
                open: p == &current_path || p == &path,
                icon: "chart-spline".into(),
            })
            .collect();
        let recents = self.snapshot.project.recent.clone();
        self.snapshot.explorer.recent = recents;
    }

    pub(crate) fn mark_dirty(&mut self) {
        self.snapshot.project.dirty = true;
        self.snapshot.project.modified = "Now".into();
        self.sync_figures();
    }

    pub(crate) fn snapshot_from_value(value: Value) -> Result<AppSnapshot, String> {
        serde_json::from_value(value).map_err(|e| format!("decode snapshot: {e}"))
    }

    // ------------------------------------------------------------------
    // Project / file actions
    // ------------------------------------------------------------------
    pub(crate) fn open_project_path(&mut self, path: &str, cx: &mut Context<Self>) -> bool {
        if self.prefs.discard_warnings && self.snapshot.project.dirty && !path.trim().is_empty() {
            self.modal = Some(Modal::Confirm(ConfirmModal {
                title: "Discard unsaved changes?".into(),
                message: format!(
                    "Open {path}? The current project has unsaved changes (undo still covers them in this session)."
                ),
                action: ConfirmAction::OpenPath(path.to_string()),
            }));
            return false;
        }
        self.open_project_path_now(path, cx)
    }

    pub(crate) fn open_project_path_now(&mut self, path: &str, cx: &mut Context<Self>) -> bool {
        let path = path.trim();
        if path.is_empty() {
            self.notify_error("Project path is empty", cx);
            return false;
        }
        self.toast = None;
        if self.bridge.is_none() {
            let msg = if self.demo_mode {
                "Opening projects requires the Python sidecar; demo mode is embedded only."
            } else {
                "Opening projects requires the Python sidecar. Reconnect first."
            };
            self.notify_error(msg, cx);
            return false;
        }
        self.start_async_request(
            "project.open",
            json!({ "path": path }),
            crate::PendingKind::Open {
                path: path.to_string(),
            },
            "Open project",
            cx,
        )
    }

    pub(crate) fn new_project(&mut self, cx: &mut Context<Self>) {
        if self.prefs.discard_warnings && self.snapshot.project.dirty {
            self.modal = Some(Modal::Confirm(ConfirmModal {
                title: "Discard unsaved changes?".into(),
                message: "Create a new project? The current project has unsaved changes.".into(),
                action: ConfirmAction::NewProject,
            }));
            return;
        }
        self.new_project_now(cx);
    }

    pub(crate) fn new_project_now(&mut self, cx: &mut Context<Self>) {
        let snapshot = if self.bridge.is_none() {
            if !self.demo_mode {
                self.notify_error(
                    "New project requires the Python sidecar. Reconnect first.",
                    cx,
                );
                return;
            }
            gm_bridge::empty_snapshot()
        } else {
            match self.rpc("project.new", json!({})) {
                Ok(result) => match result
                    .get("snapshot")
                    .cloned()
                    .and_then(|value| Self::snapshot_from_value(value).ok())
                {
                    Some(snapshot) => snapshot,
                    None => {
                        self.notify_error("Bridge returned no snapshot for the new project", cx);
                        return;
                    }
                },
                Err(err) => {
                    self.notify_error(format!("New project failed: {err}"), cx);
                    return;
                }
            }
        };
        self.push_undo();
        self.snapshot = snapshot;
        self.active_tab = 0;
        self.empty_figure = self.snapshot.figure.clone();
        self.rebuild_figures_from_snapshot();
        self.sheet_cache.clear();
        self.analysis_history.clear();
        self.last_analysis = None;
        self.editing = None;
        self.selected_plot = None;
        self.annotation_editing = None;
        self.explorer_filter.clear();
        self.timeline_filter.clear();
        self.console_filter.clear();
        self.explorer_selected_kind = "sheet".into();
        self.explorer_selected_name = "Sheet1".into();
        self.show_welcome = true;
        self.workspace = Workspace::Worksheet;
        self.context_menu = None;
        self.toast = None;
        self.show_readout = self.prefs.show_readout;
        self.status_message = Some("New project created".into());
        cx.notify();
    }

    pub(crate) fn default_blank_worksheet(&self, book: &str, sheet: &str) -> Worksheet {
        let mut ws = gm_bridge::empty_snapshot().worksheet;
        ws.book = book.to_string();
        ws.sheet = sheet.to_string();
        ws.sheet_names = vec![sheet.to_string()];
        ws
    }

    pub(crate) fn save_project_to(&mut self, path: Option<&str>, cx: &mut Context<Self>) {
        let target = path.map(str::to_string).or_else(|| {
            let current = self.snapshot.project.path.trim();
            if current.is_empty() || std::path::Path::new(current).starts_with(std::env::temp_dir())
            {
                None
            } else {
                Some(current.to_string())
            }
        });
        let Some(target) = target else {
            self.save_project_as(cx);
            return;
        };
        let target = crate::actions::ensure_project_extension(&target);
        if self.bridge.is_none() {
            self.notify_error("Save requires the Python sidecar. Reconnect first.", cx);
            return;
        }
        self.start_async_request(
            "project.save",
            json!({ "path": target }),
            crate::PendingKind::Save {
                target: target.clone(),
            },
            "Save project",
            cx,
        );
    }

    pub(crate) fn save_project_as(&mut self, cx: &mut Context<Self>) {
        let home = home_dir()
            .map(|p| p.to_string_lossy().into_owned())
            .unwrap_or_else(|| ".".into());
        let current = self.snapshot.project.path.trim();
        let (directory, suggested_name) = if !current.is_empty()
            && !std::path::Path::new(current).starts_with(std::env::temp_dir())
        {
            let path = std::path::Path::new(current);
            (
                path.parent()
                    .map(|p| p.to_path_buf())
                    .unwrap_or_else(|| std::path::PathBuf::from(&home)),
                path.file_name()
                    .and_then(|n| n.to_str())
                    .map(str::to_string),
            )
        } else {
            (
                std::path::PathBuf::from(&home),
                Some(format!(
                    "{}.rsproj",
                    self.snapshot.project.name.replace(' ', "_")
                )),
            )
        };
        let receiver = cx.prompt_for_new_path(&directory, suggested_name.as_deref());
        cx.spawn(async move |this, cx| match receiver.await {
            Ok(Ok(Some(path))) => {
                let path = path.to_string_lossy().to_string();
                let _ = this.update(cx, |this, cx| {
                    this.save_project_to(Some(&path), cx);
                });
            }
            Ok(Ok(None)) => {}
            Ok(Err(err)) => {
                let _ = this.update(cx, |this, cx| {
                    this.notify_error(format!("Save dialog unavailable: {err}"), cx);
                    this.open_save_project_as_form(cx);
                });
            }
            Err(_) => {}
        })
        .detach();
    }

    pub(crate) fn open_save_project_as_form(&mut self, _cx: &mut Context<Self>) {
        let home = home_dir()
            .map(|p| p.to_string_lossy().into_owned())
            .unwrap_or_else(|| ".".into());
        let current = self.snapshot.project.path.trim();
        let default_path = if !current.is_empty()
            && !std::path::Path::new(current).starts_with(std::env::temp_dir())
        {
            current.to_string()
        } else {
            std::path::Path::new(&home)
                .join(format!(
                    "{}.rsproj",
                    self.snapshot.project.name.replace(' ', "_")
                ))
                .to_string_lossy()
                .into_owned()
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: "Save project as".into(),
            intro: "Enter the path for the project archive.".into(),
            fields: vec![FormField {
                label: "Project path".into(),
                value: default_path,
                mono: true,
                options: Vec::new(),
            }],
            active: 0,
            action: FormAction::SaveAs,
            result: None,
        }));
    }

    pub(crate) fn export_figure(&mut self, cx: &mut Context<Self>) {
        self.export_open = false;
        if !self.has_graph() {
            self.notify_error("Create or open a graph first", cx);
            return;
        }
        let fmt_id = self
            .snapshot
            .export
            .formats
            .get(self.export_format)
            .map(|f| f.id.clone())
            .unwrap_or_else(|| "png".into());
        let save_to = expand_home(self.snapshot.export.save_to.trim());
        let mut path = std::path::PathBuf::from(if save_to.is_empty() {
            format!("figure.{fmt_id}")
        } else {
            save_to
        });
        path.set_extension(&fmt_id);
        let width_mm: f64 = self.snapshot.export.width_mm.parse().unwrap_or(180.0);
        let height_mm: f64 = self.snapshot.export.height_mm.parse().unwrap_or(120.0);
        let dpi: f64 = self.snapshot.export.resolution.parse().unwrap_or(300.0);
        if width_mm <= 0.0 || height_mm <= 0.0 || dpi <= 0.0 {
            self.notify_error("Export size and resolution must be positive", cx);
            return;
        }
        let fig = self.export_ready_figure();
        let options = crate::export::FigureExportOptions {
            width_mm: fig.width_mm.max(0.001),
            height_mm: fig.height_mm.max(0.001),
            dpi,
            transparent: self.snapshot.export.transparent,
            format: fmt_id.clone(),
        };
        match crate::export::export_figure_file(&fig, &path, &options) {
            Ok(bytes) => {
                self.status_message = Some(format!(
                    "Exported figure · {fmt_id} · {} ({bytes} bytes)",
                    path.display()
                ));
            }
            Err(err) => {
                self.notify_error(format!("Export failed: {err}"), cx);
            }
        }
        cx.notify();
    }

    pub(crate) fn export_all_graphs(&mut self, cx: &mut Context<Self>) {
        let dir = if !self.prefs.export_dir.trim().is_empty() {
            expand_home(&self.prefs.export_dir)
        } else {
            expand_home(&self.snapshot.export.save_to)
                .rsplit_once('/')
                .map(|(d, _)| d.to_string())
                .unwrap_or_else(|| "export".into())
        };
        let fmt = self
            .snapshot
            .export
            .formats
            .get(self.export_format)
            .map(|f| f.id.clone())
            .unwrap_or_else(|| "png".into());
        let width_mm: f64 = self.snapshot.export.width_mm.parse().unwrap_or(180.0);
        let height_mm: f64 = self.snapshot.export.height_mm.parse().unwrap_or(120.0);
        let dpi: f64 = self.snapshot.export.resolution.parse().unwrap_or(300.0);
        let dir_path = std::path::PathBuf::from(&dir);
        let mut exported = Vec::new();
        let mut failures = Vec::new();
        for (index, fig) in self.figures.iter().enumerate() {
            let mut out_fig = fig.clone();
            out_fig.width_mm = width_mm;
            out_fig.height_mm =
                if self.snapshot.export.match_aspect && fig.width_mm > 0.0 && fig.height_mm > 0.0 {
                    (width_mm * fig.height_mm / fig.width_mm * 1000.0).round() / 1000.0
                } else {
                    height_mm
                };
            out_fig.dpi = dpi.round().max(1.0) as u32;
            out_fig.show_grid = self.snapshot.export.include_grid;
            if self.snapshot.export.white_print {
                out_fig.paper_label = format!(
                    "White · {:.0} × {:.0} mm",
                    out_fig.width_mm, out_fig.height_mm
                );
            }
            let stem = if out_fig.name.trim().is_empty() {
                format!("graph_{}", index + 1)
            } else {
                out_fig
                    .name
                    .chars()
                    .map(|c| {
                        if c.is_alphanumeric() || c == '-' || c == '_' {
                            c
                        } else {
                            '_'
                        }
                    })
                    .collect()
            };
            let path = dir_path.join(format!("{stem}.{fmt}"));
            let options = crate::export::FigureExportOptions {
                width_mm: out_fig.width_mm.max(0.001),
                height_mm: out_fig.height_mm.max(0.001),
                dpi,
                transparent: self.snapshot.export.transparent,
                format: fmt.clone(),
            };
            match crate::export::export_figure_file(&out_fig, &path, &options) {
                Ok(_) => exported.push(path.display().to_string()),
                Err(err) => failures.push(format!("{}: {err}", out_fig.name)),
            }
        }
        if exported.is_empty() {
            self.notify_error(format!("Export all failed: {}", failures.join("; ")), cx);
        } else if failures.is_empty() {
            self.status_message = Some(format!("Exported {} graphs to {dir}", exported.len()));
        } else {
            self.status_message = Some(format!(
                "Exported {} graphs; failed {}: {}",
                exported.len(),
                failures.len(),
                failures.join("; ")
            ));
        }
        cx.notify();
    }

    pub(crate) fn export_worksheet_csv(&mut self, cx: &mut Context<Self>) {
        let default_path = format!(
            "{}/{}.csv",
            if self.prefs.export_dir.is_empty() {
                ".".to_string()
            } else {
                self.prefs.export_dir.clone()
            },
            self.snapshot.worksheet.sheet.replace(' ', "_")
        );
        self.modal = Some(Modal::Form(ModalForm {
            title: "Export worksheet CSV".into(),
            intro: "Write the active sheet as comma-separated values.".into(),
            fields: vec![FormField {
                label: "CSV path".into(),
                value: default_path,
                mono: true,
                options: Vec::new(),
            }],
            active: 0,
            action: FormAction::ExportWorksheetCsv,
            result: None,
        }));
        let _ = cx;
    }

    pub(crate) fn default_export_dir(&self) -> String {
        if !self.prefs.export_dir.trim().is_empty() {
            return expand_home(&self.prefs.export_dir);
        }
        let project = self.snapshot.project.path.trim();
        if !project.is_empty()
            && let Some(parent) = std::path::Path::new(project).parent()
            && !parent.as_os_str().is_empty()
        {
            return parent.to_string_lossy().to_string();
        }
        std::env::current_dir()
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_else(|_| ".".into())
    }

    pub(crate) fn sync_export_aspect_height(&mut self) {
        if !self.snapshot.export.match_aspect {
            return;
        }
        let Ok(width) = self.snapshot.export.width_mm.trim().parse::<f64>() else {
            return;
        };
        let fig = self.active_figure();
        if width <= 0.0 || fig.width_mm <= 0.0 || fig.height_mm <= 0.0 {
            return;
        }
        let height = (width * fig.height_mm / fig.width_mm * 1000.0).round() / 1000.0;
        let mut text = format!("{height:.3}");
        if text.contains('.') {
            text = text.trim_end_matches('0').trim_end_matches('.').to_string();
        }
        self.snapshot.export.height_mm = text;
    }

    pub(crate) fn open_export_origin_modal(&mut self) {
        let dir = self.default_export_dir();
        let name = self.snapshot.project.name.trim().replace(' ', "_");
        let name = if name.is_empty() {
            "project".into()
        } else {
            name
        };
        let default_path = format!("{}/{name}.opj", dir.trim_end_matches('/'));
        self.modal = Some(Modal::Form(ModalForm {
            title: "Export Origin project".into(),
            intro: "Write the project as an Origin archive. Use a .opj or .opju extension.".into(),
            fields: vec![FormField {
                label: "Origin project path (.opj / .opju)".into(),
                value: default_path,
                mono: true,
                options: Vec::new(),
            }],
            active: 0,
            action: FormAction::ExportOrigin,
            result: None,
        }));
    }

    pub(crate) fn write_origin_project(&mut self, path: &str, cx: &mut Context<Self>) {
        let path = expand_home(path.trim());
        if path.is_empty() {
            self.notify_error("Origin project path cannot be empty", cx);
            return;
        }
        let lower = path.to_lowercase();
        if !(lower.ends_with(".opj") || lower.ends_with(".opju")) {
            self.notify_error("Origin project path must end with .opj or .opju", cx);
            return;
        }
        match self.rpc("export.origin", json!({ "path": path })) {
            Ok(result) => {
                let written = result.get("path").and_then(Value::as_str).unwrap_or(&path);
                self.status_message = Some(format!("Exported Origin project → {written}"));
            }
            Err(err) => self.notify_error(format!("Export Origin project failed: {err}"), cx),
        }
        cx.notify();
    }

    pub(crate) fn export_script(&mut self, cx: &mut Context<Self>) {
        let dir = self.default_export_dir();
        let default_path = format!(
            "{}/{}_script.py",
            dir.trim_end_matches('/'),
            self.snapshot.project.name.replace(' ', "_")
        );
        match self.rpc("export.script", json!({ "path": default_path })) {
            Ok(result) => {
                let path = result
                    .get("path")
                    .and_then(Value::as_str)
                    .unwrap_or(&default_path);
                self.status_message = Some(format!("Exported Python script → {path}"));
            }
            Err(err) => self.notify_error(format!("Export script failed: {err}"), cx),
        }
        cx.notify();
    }

    pub(crate) fn export_bundle(&mut self, cx: &mut Context<Self>) {
        let dir = self.default_export_dir();
        let default_path = format!(
            "{}/{}_bundle.zip",
            dir.trim_end_matches('/'),
            self.snapshot.project.name.replace(' ', "_")
        );
        match self.rpc("export.bundle", json!({ "path": default_path })) {
            Ok(result) => {
                let path = result
                    .get("path")
                    .and_then(Value::as_str)
                    .unwrap_or(&default_path);
                self.status_message = Some(format!("Exported analysis bundle → {path}"));
            }
            Err(err) => self.notify_error(format!("Export bundle failed: {err}"), cx),
        }
        cx.notify();
    }

    pub(crate) fn run_import(&mut self, path: &str, cx: &mut Context<Self>) {
        match self.rpc("import.preview", json!({ "path": path })) {
            Ok(preview) => {
                let format = preview
                    .get("format")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_lowercase();
                if format == "netcdf"
                    || (preview.get("variables").is_some() && preview.get("columns").is_none())
                {
                    self.open_netcdf_import(path, preview);
                    self.status_message = Some(format!("Map NetCDF dataset · {path}"));
                    cx.notify();
                    return;
                }
                let columns: Vec<String> = preview
                    .get("columns")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(str::to_string))
                            .collect()
                    })
                    .unwrap_or_default();
                let rows = preview.get("rows").and_then(Value::as_u64).unwrap_or(0);
                let row_preview: Vec<Vec<String>> = preview
                    .get("preview")
                    .and_then(Value::as_array)
                    .map(|rows| {
                        rows.iter()
                            .map(|r| {
                                r.as_array()
                                    .map(|cells| {
                                        cells
                                            .iter()
                                            .map(|c| c.as_str().unwrap_or("").to_string())
                                            .collect()
                                    })
                                    .unwrap_or_default()
                            })
                            .collect()
                    })
                    .unwrap_or_default();
                self.push_undo();
                let sheet_name = std::path::Path::new(path)
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("Imported")
                    .to_string();
                if self.bridge.is_some() {
                    self.start_async_request(
                        "import.run",
                        json!({ "path": path }),
                        crate::PendingKind::Import {
                            path: path.to_string(),
                            rows,
                            columns: columns.len(),
                        },
                        "Import data",
                        cx,
                    );
                } else {
                    self.add_local_sheet(&sheet_name, &columns, &row_preview, rows as u32);
                    self.mark_dirty();
                    self.show_welcome = false;
                    self.workspace = Workspace::Worksheet;
                    self.status_message = Some(format!(
                        "Imported {} rows × {} columns from {path}",
                        rows,
                        columns.len()
                    ));
                }
            }
            Err(err) => self.notify_error(format!("Import failed: {err}"), cx),
        }
        cx.notify();
    }

    fn add_local_sheet(
        &mut self,
        sheet_name: &str,
        headers: &[String],
        preview: &[Vec<String>],
        total_rows: u32,
    ) {
        let cols: Vec<Column> = headers
            .iter()
            .enumerate()
            .map(|(i, name)| Column {
                letter: column_letter(i),
                name: name.clone(),
                role: if i == 0 { "X".into() } else { "Y".into() },
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                ..Default::default()
            })
            .collect();
        let mut rows: Vec<Row> = Vec::new();
        for (i, cells) in preview.iter().enumerate() {
            rows.push(Row {
                index: (i + 1) as u32,
                cells: cells.clone(),
                note: String::new(),
            });
        }
        if rows.is_empty() && total_rows > 0 {
            for i in 0..total_rows.min(24) {
                rows.push(Row {
                    index: i + 1,
                    cells: vec![String::new(); headers.len()],
                    note: String::new(),
                });
            }
        }
        let mut ws = self.snapshot.worksheet.clone();
        ws.book = "Imported".into();
        ws.sheet = sheet_name.to_string();
        if !self
            .snapshot
            .project
            .sheets
            .iter()
            .any(|s| s.name == sheet_name)
        {
            self.snapshot.project.sheets.push(gm_bridge::SheetRef {
                book: "Imported".into(),
                name: sheet_name.to_string(),
                rows: total_rows.max(rows.len() as u32),
                cols: cols.len() as u32,
            });
        }
        if !ws.sheet_names.iter().any(|s| s == sheet_name) {
            ws.sheet_names.push(sheet_name.to_string());
        }
        ws.columns = cols.clone();
        ws.rows = rows;
        ws.total_rows = total_rows.max(preview.len() as u32).max(1);
        ws.numeric_count = cols.len() as u32;
        ws.selection.active_row = 1;
        ws.selection.row_start = 1;
        ws.selection.row_end = 1;
        ws.selection.active_col = 1.min(cols.len().saturating_sub(1) as u32);
        ws.selection.col_start = ws.selection.active_col;
        ws.selection.col_end = ws.selection.active_col;
        ws.active_cell = format!("{}{}", column_letter(ws.selection.active_col as usize), 1);
        ws.formula_value = ws
            .rows
            .first()
            .and_then(|r| r.cells.get(ws.selection.active_col as usize))
            .cloned()
            .unwrap_or_default();
        ws.formula_text = ws.formula_value.clone();
        if let Some(col) = cols.first() {
            ws.column_props.name = col.name.clone();
            ws.column_props.units = col.units.clone();
        }
        let name = sheet_name.to_string();
        self.sheet_cache.insert(name.clone(), ws.clone());
        self.snapshot.worksheet = ws;
        if let Some(idx) = self
            .snapshot
            .project
            .sheets
            .iter()
            .position(|s| s.name == name)
        {
            self.snapshot.project.active_sheet = idx;
        }
    }

    pub(crate) fn add_sample_data(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let blank_default = self.snapshot.worksheet.columns.len() == 2
            && self.snapshot.worksheet.columns[0].name == "X"
            && self.snapshot.worksheet.columns[1].name == "Y"
            && self
                .snapshot
                .worksheet
                .rows
                .iter()
                .all(|r| r.cells.iter().all(|c| c.trim().is_empty()));
        let (x_name, y_name) = if blank_default {
            ("X".to_string(), "Y".to_string())
        } else {
            let existing = |name: &str| {
                self.snapshot
                    .worksheet
                    .columns
                    .iter()
                    .any(|c| c.name == name)
            };
            let mut xi = 1usize;
            let mut x_name = format!("X{xi}");
            while existing(&x_name) {
                xi += 1;
                x_name = format!("X{xi}");
            }
            let mut yi = 1usize;
            let mut y_name = format!("Y{yi}");
            while existing(&y_name) {
                yi += 1;
                y_name = format!("Y{yi}");
            }
            (x_name, y_name)
        };
        let n = 200usize;
        let x_vals: Vec<f64> = (0..n)
            .map(|i| i as f64 * 2.0 * std::f64::consts::PI / (n - 1) as f64)
            .collect();
        let y_vals: Vec<f64> = x_vals.iter().map(|x| x.sin()).collect();
        let rows: Vec<Row> = (0..n)
            .map(|i| Row {
                index: (i + 1) as u32,
                cells: vec![format!("{:.4}", x_vals[i]), format!("{:.4}", y_vals[i])],
                note: String::new(),
            })
            .collect();
        if blank_default {
            let ws = &mut self.snapshot.worksheet;
            ws.columns = vec![
                Column {
                    letter: "A".into(),
                    name: x_name.clone(),
                    role: "X".into(),
                    units: "rad".into(),
                    kind: "Float64".into(),
                    has_formula: false,
                    width: 122.0,
                    ..Default::default()
                },
                Column {
                    letter: "B".into(),
                    name: y_name.clone(),
                    role: "Y".into(),
                    units: String::new(),
                    kind: "Float64".into(),
                    has_formula: false,
                    width: 122.0,
                    ..Default::default()
                },
            ];
            ws.rows = rows;
            ws.total_rows = n as u32;
        } else {
            // Add two new columns to the existing sheet.
            let x_idx = self.snapshot.worksheet.columns.len();
            let y_idx = x_idx + 1;
            self.snapshot.worksheet.columns.push(Column {
                letter: column_letter(x_idx),
                name: x_name.clone(),
                role: "X".into(),
                units: "rad".into(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                ..Default::default()
            });
            self.snapshot.worksheet.columns.push(Column {
                letter: column_letter(y_idx),
                name: y_name.clone(),
                role: "Y".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                ..Default::default()
            });
            let old_rows = self.snapshot.worksheet.rows.clone();
            let row_count = n.max(old_rows.len());
            let mut new_rows = Vec::new();
            for i in 0..row_count {
                let mut cells = old_rows.get(i).map(|r| r.cells.clone()).unwrap_or_default();
                while cells.len() < x_idx {
                    cells.push(String::new());
                }
                if i < n {
                    cells.push(format!("{:.4}", x_vals[i]));
                    cells.push(format!("{:.4}", y_vals[i]));
                } else {
                    cells.push(String::new());
                    cells.push(String::new());
                }
                new_rows.push(Row {
                    index: (i + 1) as u32,
                    cells,
                    note: String::new(),
                });
            }
            self.snapshot.worksheet.rows = new_rows;
            self.snapshot.worksheet.total_rows = row_count as u32;
        }
        {
            let ws = &mut self.snapshot.worksheet;
            ws.selection.active_row = 1;
            ws.selection.row_start = 1;
            ws.selection.row_end = 1;
            ws.selection.active_col = 0;
            ws.selection.col_start = 0;
            ws.selection.col_end = 0;
            ws.selection.column_selection = false;
            ws.selection.selected_columns.clear();
            ws.active_cell = "A1".into();
            ws.formula_text = ws
                .rows
                .first()
                .and_then(|r| r.cells.first())
                .cloned()
                .unwrap_or_default();
            ws.formula_value = ws.formula_text.clone();
            ws.column_props.name = x_name.clone();
            ws.column_props.units = "rad".into();
            ws.column_props.comment = String::new();
            ws.column_props.fill_start = "0".into();
            ws.column_props.fill_stop = format!("{:.4}", 2.0 * std::f64::consts::PI);
            ws.column_props.fill_step = format!("{:.4}", 2.0 * std::f64::consts::PI / 199.0);
            ws.meta_title = format!("Column A · {x_name}");
            ws.meta_detail = format!("Float64 · rad · 4 decimals · {n} values");
            ws.metrics = vec![
                gm_bridge::Metric {
                    label: "MIN".into(),
                    value: "0.0000".into(),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "MAX".into(),
                    value: format!("{:.4}", std::f64::consts::PI * 2.0),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "MEAN".into(),
                    value: format!("{:.4}", std::f64::consts::PI),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "STD DEV".into(),
                    value: "1.8138".into(),
                    caption: String::new(),
                },
            ];
        }
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        let book_name = self.snapshot.worksheet.book.clone();
        if let Some(sheet) = self
            .snapshot
            .project
            .sheets
            .iter_mut()
            .find(|s| s.name == sheet_name)
        {
            sheet.rows = n as u32;
            sheet.cols = self.snapshot.worksheet.columns.len() as u32;
        }
        self.worksheet_recompute_counts();
        self.refresh_sheet_cache();
        self.mark_dirty();
        self.show_welcome = false;
        self.workspace = Workspace::Worksheet;
        // Mirror the sample values into the bridge state so save/plot use them.
        let values: Vec<Vec<serde_json::Value>> = (0..n)
            .map(|i| {
                vec![
                    serde_json::json!(format!("{:.4}", x_vals[i])),
                    serde_json::json!(format!("{:.4}", y_vals[i])),
                ]
            })
            .collect();
        let col_offset = if blank_default {
            0
        } else {
            self.snapshot.worksheet.columns.len() - 2
        };
        let _ = self.rpc(
            "worksheet.set_cells",
            json!({
                "start": format!("{}{}", column_letter(col_offset), 1),
                "values": values,
                "column_names": [x_name, y_name],
                "sheet": format!("{book_name}/{sheet_name}"),
            }),
        );
        self.status_message = Some(format!(
            "Added sample data · {n} rows · sin(x) → {sheet_name}"
        ));
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Worksheet helpers
    // ------------------------------------------------------------------
    pub(crate) fn synthesize_sheet(&self, name: &str) -> Worksheet {
        let mut ws = self.snapshot.worksheet.clone();
        let (rows, cols, _) = self
            .snapshot
            .project
            .sheets
            .iter()
            .find(|s| s.name == name)
            .map(|s| (s.rows, s.cols, ()))
            .unwrap_or((48, 3, ()));
        ws.book = self.snapshot.worksheet.book.clone();
        ws.sheet = name.to_string();
        ws.total_rows = rows.max(1);
        let cols = cols.max(1) as usize;
        let mut columns = Vec::new();
        for i in 0..cols {
            columns.push(Column {
                letter: column_letter(i),
                name: if i == 0 {
                    "X".into()
                } else if name == "Peaks" {
                    ["X", "Height", "FWHM", "Area"][i.min(3)].to_string()
                } else {
                    format!("Column {}", i + 1)
                },
                role: if i == 0 { "X".into() } else { "Y".into() },
                units: if i == 0 { "s".into() } else { "a.u.".into() },
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                ..Default::default()
            });
        }
        let shown = rows.min(40) as usize;
        let mut new_rows = Vec::new();
        for r in 0..shown {
            let x = r as f64 * 0.2;
            let mut cells = Vec::new();
            for c in 0..cols {
                let v = if c == 0 {
                    x
                } else {
                    (x * (1.0 + c as f64 * 0.5)).sin() * 0.9 / c as f64
                };
                cells.push(format!("{v:.4}"));
            }
            new_rows.push(Row {
                index: (r + 1) as u32,
                cells,
                note: String::new(),
            });
        }
        ws.columns = columns;
        ws.rows = new_rows;
        ws.selection.active_row = 1;
        ws.selection.row_start = 1;
        ws.selection.row_end = 1;
        ws.selection.active_col = 0;
        ws.selection.col_start = 0;
        ws.selection.col_end = 0;
        ws.active_cell = "A1".into();
        ws.formula_value = ws
            .rows
            .first()
            .and_then(|r| r.cells.first())
            .cloned()
            .unwrap_or_default();
        ws.formula_text = ws.formula_value.clone();
        ws.numeric_count = ws.columns.len() as u32;
        ws.formula_count = 0;
        ws.column_props.name = ws
            .columns
            .first()
            .map(|c| c.name.clone())
            .unwrap_or_default();
        ws.column_props.units = ws
            .columns
            .first()
            .map(|c| c.units.clone())
            .unwrap_or_default();
        ws.column_props.kind = "numeric".into();
        ws.meta_title = format!("Column A · {}", ws.column_props.name);
        ws.meta_detail = format!(
            "Float64 · {} · {} values",
            ws.column_props.units, ws.total_rows
        );
        ws
    }

    pub(crate) fn switch_sheet(&mut self, index: usize, cx: &mut Context<Self>) {
        let Some(sheet) = self.snapshot.project.sheets.get(index).cloned() else {
            return;
        };
        let target_book = if sheet.book.trim().is_empty() {
            self.snapshot.worksheet.book.clone()
        } else {
            sheet.book.clone()
        };
        self.push_undo();
        let old_name = self.snapshot.worksheet.sheet.clone();
        self.sheet_cache
            .insert(old_name, self.snapshot.worksheet.clone());
        if let Some(mut cached) = self.sheet_cache.get(&sheet.name).cloned() {
            cached.book = target_book.clone();
            self.snapshot.worksheet = cached;
        } else {
            let mut ws = self.synthesize_sheet(&sheet.name);
            ws.book = target_book.clone();
            self.snapshot.worksheet = ws;
            let cached_ws = self.snapshot.worksheet.clone();
            self.sheet_cache.insert(sheet.name.clone(), cached_ws);
        }
        self.snapshot.worksheet.sheet_names = self
            .snapshot
            .project
            .sheets
            .iter()
            .map(|s| s.name.clone())
            .collect();
        self.snapshot.project.active_sheet = index;
        self.refresh_selected_column_props();
        self.show_welcome = false;
        self.workspace = Workspace::Worksheet;
        self.ws_scroll_x = 0.0;
        self.ws_scroll_y = 0.0;
        self.explorer_selected_kind = "sheet".into();
        self.explorer_selected_name = sheet.name.clone();
        self.view_sync(
            "session.set_active_sheet",
            json!({ "sheet": format!("{target_book}/{}", sheet.name) }),
        );
        // Pull authoritative rows for the newly active sheet from the sidecar.
        if self.bridge.is_some()
            && let Ok(snap) = self.rpc("snapshot.full", json!({}))
            && let Ok(snapshot) = Self::snapshot_from_value(snap)
        {
            let active_tab = self.active_tab;
            let ws = self.workspace;
            self.apply_live_snapshot(snapshot, Vec::new(), cx);
            self.active_tab = active_tab.min(self.figures.len().saturating_sub(1));
            self.workspace = ws;
            self.explorer_selected_kind = "sheet".into();
            self.explorer_selected_name = sheet.name.clone();
        }
        self.status_message = Some(format!("Opened sheet {}", sheet.name));
        cx.notify();
    }

    pub(crate) fn select_cell(&mut self, row: u32, col: u32, cx: &mut Context<Self>) {
        let row = row.max(1);
        let col = col.min(self.snapshot.worksheet.columns.len().saturating_sub(1) as u32);
        {
            let ws = &mut self.snapshot.worksheet;
            ws.selection.active_row = row;
            ws.selection.row_start = row;
            ws.selection.row_end = row;
            ws.selection.active_col = col;
            ws.selection.col_start = col;
            ws.selection.col_end = col;
            ws.selection.column_selection = false;
            ws.selection.selected_columns.clear();
            self.column_anchor = None;
            self.row_anchor = None;
            if let Some(r) = ws.rows.iter().find(|r| r.index == row) {
                if let Some(v) = r.cells.get(col as usize) {
                    ws.formula_value = v.clone();
                    ws.formula_text = v.clone();
                } else {
                    ws.formula_value.clear();
                    ws.formula_text.clear();
                }
            } else {
                ws.formula_value.clear();
                ws.formula_text.clear();
            }
            ws.active_cell = format!("{}{}", column_letter(col as usize), row);
        }
        self.refresh_selected_column_props();
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        self.view_sync(
            "worksheet.select",
            json!({
                "sheet": sheet_label,
                "active_row": row,
                "active_col": col,
                "row_start": row,
                "row_end": row,
                "col_start": col,
                "col_end": col,
                "column_selection": false,
                "selected_columns": [],
            }),
        );
        self.refresh_linked_selection_snapshot(cx);
        self.explorer_selected_kind = "sheet".into();
        self.explorer_selected_name = self.snapshot.worksheet.sheet.clone();
        cx.notify();
    }

    pub(crate) fn refresh_linked_selection_snapshot(&mut self, cx: &mut Context<Self>) {
        if self.snapshot.worksheet.linked && self.bridge.is_some() {
            self.refresh_snapshot_from_bridge(cx);
        }
    }

    pub(crate) fn sync_worksheet_active_cell(&mut self) {
        let ws = &mut self.snapshot.worksheet;
        let col_idx = ws.selection.active_col as usize;
        let row = ws.selection.active_row.max(1);
        let letter = ws
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| column_letter(col_idx));
        ws.active_cell = format!("{letter}{row}");
        let value = ws
            .rows
            .iter()
            .find(|r| r.index == row)
            .and_then(|r| r.cells.get(col_idx))
            .cloned()
            .unwrap_or_default();
        ws.formula_value = value.clone();
        ws.formula_text = value;
    }

    pub(crate) fn selected_column_index(&self) -> usize {
        self.snapshot.worksheet.selection.active_col as usize
    }

    pub(crate) fn refresh_selected_column_props(&mut self) {
        let ws = &self.snapshot.worksheet;
        let col_idx = ws.selection.active_col as usize;
        let Some(col) = ws.columns.get(col_idx).cloned() else {
            return;
        };
        let unit_text = if col.units.trim().is_empty() {
            "unitless".to_string()
        } else {
            col.units.clone()
        };
        let decimals = if col.decimals.trim().is_empty() {
            "4".to_string()
        } else {
            col.decimals.clone()
        };
        let values: Vec<f64> = ws
            .rows
            .iter()
            .filter_map(|r| {
                r.cells
                    .get(col_idx)
                    .and_then(|c| c.trim().parse::<f64>().ok())
            })
            .filter(|v| v.is_finite())
            .collect();
        let metrics = if values.is_empty() {
            vec![
                gm_bridge::Metric {
                    label: "MIN".into(),
                    value: "–".into(),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "MAX".into(),
                    value: "–".into(),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "MEAN".into(),
                    value: "–".into(),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "STD DEV".into(),
                    value: "–".into(),
                    caption: String::new(),
                },
            ]
        } else {
            let n = values.len() as f64;
            let mean = values.iter().sum::<f64>() / n;
            let var = values.iter().map(|v| (v - mean).powi(2)).sum::<f64>() / n;
            let min = values.iter().cloned().fold(f64::INFINITY, f64::min);
            let max = values.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
            vec![
                gm_bridge::Metric {
                    label: "MIN".into(),
                    value: format!("{min:.4}"),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "MAX".into(),
                    value: format!("{max:.4}"),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "MEAN".into(),
                    value: format!("{mean:.4}"),
                    caption: String::new(),
                },
                gm_bridge::Metric {
                    label: "STD DEV".into(),
                    value: format!("{:.4}", var.sqrt()),
                    caption: String::new(),
                },
            ]
        };
        let ws_mut = &mut self.snapshot.worksheet;
        ws_mut.column_props.name = col.name.clone();
        ws_mut.column_props.role = crate::actions::canonical_column_role(&col.role)
            .unwrap_or(if col.role.trim().is_empty() {
                "-"
            } else {
                col.role.as_str()
            })
            .to_string();
        ws_mut.column_props.kind = if col.kind == "Text" {
            "text".into()
        } else {
            "numeric".into()
        };
        ws_mut.column_props.units = col.units.clone();
        ws_mut.column_props.decimals = decimals.clone();
        ws_mut.column_props.comment = col.comment.clone();
        let (derived_start, derived_stop, derived_step) = if values.is_empty() {
            ("0".to_string(), "10".to_string(), "1".to_string())
        } else {
            let min = values.iter().cloned().fold(f64::INFINITY, f64::min);
            let max = values.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
            let step = if values.len() > 1 && max > min {
                (max - min) / (values.len() - 1) as f64
            } else {
                1.0
            };
            (format!("{min}"), format!("{max}"), format!("{step}"))
        };
        ws_mut.column_props.fill_start = if col.fill_start.is_empty() {
            derived_start
        } else {
            col.fill_start.clone()
        };
        ws_mut.column_props.fill_stop = if col.fill_stop.is_empty() {
            derived_stop
        } else {
            col.fill_stop.clone()
        };
        ws_mut.column_props.fill_step = if col.fill_step.is_empty() {
            derived_step
        } else {
            col.fill_step.clone()
        };
        ws_mut.column_props.formula_display = if col.formula.trim().is_empty() {
            String::new()
        } else {
            format!("= {}", col.formula.trim_start_matches('=').trim())
        };
        let start = ws_mut.column_props.fill_start.clone();
        let stop = ws_mut.column_props.fill_stop.clone();
        let step = ws_mut.column_props.fill_step.clone();
        ws_mut.column_props.fill_preview = if values.is_empty() {
            format!("Linear ramp · start {start} · stop {stop} · step {step}")
        } else {
            format!(
                "Linear ramp · {} values · preview {start} → {stop} · step {step}",
                values.len()
            )
        };
        ws_mut.meta_title = format!("Column {} · {}", col.letter, col.name);
        ws_mut.meta_detail = format!(
            "{} · {} · {} decimals · {} values",
            col.kind, unit_text, decimals, ws_mut.total_rows
        );
        ws_mut.metrics = metrics;
    }

    pub(crate) fn worksheet_recompute_counts(&mut self) {
        {
            let ws = &mut self.snapshot.worksheet;
            ws.numeric_count = ws.columns.iter().filter(|c| c.kind != "Text").count() as u32;
            ws.formula_count = ws.columns.iter().filter(|c| c.has_formula).count() as u32;
        }
        self.refresh_selected_column_props();
    }

    pub(crate) fn worksheet_apply_cell_formula(
        &mut self,
        expression: &str,
        cx: &mut Context<Self>,
    ) {
        let expr = expression.trim().to_string();
        if expr.is_empty() {
            self.status_message = Some("Formula error: formula is empty".into());
            cx.notify();
            return;
        }
        let row = self.snapshot.worksheet.selection.active_row.max(1);
        let col = self.selected_column_index();
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "A".into());
        let cell = format!("{}{}", col_letter, row);
        let sheet = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        let mut value: Option<f64> = None;
        let mut bridge_error: Option<String> = None;
        match self.rpc(
            "worksheet.formula",
            json!({
                "formula": expr,
                "column": col_letter,
                "a1": cell,
                "row": row.saturating_sub(1),
                "col": col,
                "sheet": sheet,
            }),
        ) {
            Ok(result) => {
                if let Some(arr) = result.get("values").and_then(Value::as_array) {
                    value = arr.first().and_then(Value::as_f64);
                }
            }
            Err(err) => bridge_error = Some(err),
        }
        if value.is_none() && bridge_error.is_some() {
            match self.eval_formula_local(&expr) {
                Ok(values) => {
                    if let Some(v) = values.get((row.saturating_sub(1)) as usize) {
                        value = Some(*v);
                    }
                }
                Err(local_err) => {
                    let msg = bridge_error.unwrap_or(local_err);
                    self.notify_error(format!("Formula error: {msg}"), cx);
                    return;
                }
            }
        }
        let value = value.unwrap_or(f64::NAN);
        let decimals: usize = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse()
            .unwrap_or(4);
        let formatted = if value.is_finite() {
            format!("{value:.decimals$}")
        } else {
            String::new()
        };
        self.push_undo();
        {
            let ws = &mut self.snapshot.worksheet;
            if let Some(r) = ws.rows.iter_mut().find(|r| r.index == row) {
                while r.cells.len() <= col {
                    r.cells.push(String::new());
                }
                r.cells[col] = formatted.clone();
            }
            ws.formula_text = expr.clone();
            ws.formula_value = formatted.clone();
            if let Some(c) = ws.columns.get_mut(col) {
                c.has_formula = true;
                c.formula = expr.clone();
            }
            ws.column_props.formula_display = format!("= {}", expr.trim_start_matches('='));
        }
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Formula applied to {cell} = {formatted}"));
        cx.notify();
    }

    pub(crate) fn worksheet_apply_formula(&mut self, expression: &str, cx: &mut Context<Self>) {
        let expr = expression.trim().to_string();
        if expr.is_empty() {
            self.status_message = Some("Formula error: formula is empty".into());
            cx.notify();
            return;
        }
        let col_idx = self.selected_column_index();
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        let col_name = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.name.clone())
            .unwrap_or_else(|| "B".into());
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "B".into());
        let active_col = self.snapshot.worksheet.columns.get(col_idx).cloned();
        let auto_recalculate = active_col
            .as_ref()
            .map(|c| c.auto_recalculate)
            .unwrap_or(true);
        let missing_policy = active_col
            .as_ref()
            .map(|c| c.missing_policy.clone())
            .filter(|p| !p.trim().is_empty())
            .unwrap_or_else(|| "propagate".into());
        let column_name = active_col
            .as_ref()
            .map(|c| c.name.clone())
            .unwrap_or_else(|| col_letter.clone());
        // Ask the bridge first (it evaluates with numpy); fall back to the
        // built-in evaluator for demo mode and bridge failures.
        let mut values: Option<Vec<f64>> = None;
        let mut bridge_error: Option<String> = None;
        let mut formula_state = String::new();
        let mut formula_error = String::new();
        let mut formula_cycle: Vec<String> = Vec::new();
        let mut formula_ms = 0.0;
        match self.rpc(
            "worksheet.formula",
            json!({
                "formula": expr,
                "column": col_letter,
                "column_name": column_name,
                "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet_name),
                "anchor_row": 1,
                "auto_recalculate": auto_recalculate,
                "missing_policy": missing_policy,
            }),
        ) {
            Ok(result) => {
                if let Some(arr) = result.get("values").and_then(Value::as_array) {
                    let parsed: Vec<f64> =
                        arr.iter().map(|v| v.as_f64().unwrap_or(f64::NAN)).collect();
                    if !parsed.is_empty() {
                        values = Some(parsed);
                    }
                }
                formula_state = result
                    .get("state")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                formula_error = result
                    .get("error")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                formula_cycle = result
                    .get("cycle")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(str::to_string))
                            .collect()
                    })
                    .unwrap_or_default();
                formula_ms = result.get("ms").and_then(Value::as_f64).unwrap_or(0.0);
                if formula_state == "cycle" || formula_state == "error" {
                    self.snapshot.worksheet.formula_state = formula_state.clone();
                    self.snapshot.worksheet.formula_error = if formula_error.is_empty() {
                        "Formula error".into()
                    } else {
                        formula_error.clone()
                    };
                    self.snapshot.worksheet.formula_cycle = formula_cycle.clone();
                    self.snapshot.worksheet.formula_ms = formula_ms;
                    if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                        col.formula_state = formula_state.clone();
                        col.formula_error = self.snapshot.worksheet.formula_error.clone();
                        col.formula_cycle = formula_cycle.clone();
                    }
                    self.refresh_snapshot_from_bridge(cx);
                    let msg = if formula_state == "cycle" {
                        format!(
                            "Cycle detected — {}. Formula not applied; last valid values kept.",
                            formula_cycle.join(" → ")
                        )
                    } else {
                        format!("Formula error: {formula_error}")
                    };
                    self.status_message = Some(msg);
                    cx.notify();
                    return;
                }
            }
            Err(err) => bridge_error = Some(err),
        }
        let values = match values {
            Some(values) => values,
            None => match self.eval_formula_local(&expr) {
                Ok(values) => values,
                Err(local_err) => {
                    let msg = if bridge_error.is_some() && !local_err.contains("unknown name") {
                        bridge_error.unwrap_or(local_err)
                    } else {
                        local_err
                    };
                    self.status_message = Some(format!("Formula error: {msg}"));
                    cx.notify();
                    return;
                }
            },
        };
        self.push_undo();
        let decimals = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse::<usize>()
            .unwrap_or(4);
        for (i, value) in values.iter().enumerate() {
            if let Some(row) = self.snapshot.worksheet.rows.get_mut(i) {
                while row.cells.len() <= col_idx {
                    row.cells.push(String::new());
                }
                row.cells[col_idx] = format!("{value:.decimals$}");
            }
        }
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = true;
            col.formula = expr.clone();
        }
        self.snapshot.worksheet.formula_text = expr.clone();
        if !formula_state.is_empty() {
            self.snapshot.worksheet.formula_state = formula_state.clone();
            self.snapshot.worksheet.formula_error = formula_error.clone();
            self.snapshot.worksheet.formula_cycle = formula_cycle.clone();
            self.snapshot.worksheet.formula_ms = formula_ms;
            if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                col.formula_state = formula_state.clone();
                col.formula_error = formula_error.clone();
                col.formula_cycle = formula_cycle.clone();
            }
        } else {
            self.snapshot.worksheet.formula_state = "valid".into();
            self.snapshot.worksheet.formula_error.clear();
            self.snapshot.worksheet.formula_cycle.clear();
            if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                col.formula_state = "valid".into();
                col.formula_error.clear();
                col.formula_cycle.clear();
            }
        }
        self.snapshot.worksheet.column_props.formula_display =
            format!("= {}", expr.trim_start_matches('='));
        self.snapshot.worksheet.column_props.name = col_name;
        let ws = self.snapshot.worksheet.clone();
        self.sheet_cache.insert(sheet_name, ws);
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.status_message = Some(format!(
            "Formula applied to column {} ({} values)",
            col_letter,
            values.len()
        ));
        cx.notify();
    }

    pub(crate) fn eval_formula_local(&self, expr: &str) -> Result<Vec<f64>, String> {
        // Per-row evaluator for column formulas: resolve column names/letters
        // to the current row's value, then parse the arithmetic expression.
        let body = expr.trim_start_matches('=').trim();
        if body.is_empty() {
            return Err("formula is empty".into());
        }
        let rows = &self.snapshot.worksheet.rows;
        if rows.is_empty() {
            return Err("worksheet has no rows".into());
        }
        let mut out = Vec::with_capacity(rows.len());
        for row in rows {
            let mut col_values: std::collections::HashMap<String, f64> =
                std::collections::HashMap::new();
            for (c_idx, col) in self.snapshot.worksheet.columns.iter().enumerate() {
                let val = row
                    .cells
                    .get(c_idx)
                    .cloned()
                    .unwrap_or_default()
                    .trim()
                    .parse::<f64>()
                    .unwrap_or(0.0);
                col_values.insert(col.name.to_uppercase(), val);
                col_values.insert(col.letter.to_uppercase(), val);
                col_values.insert(format!("C{}", c_idx + 1), val);
            }
            let replaced = substitute_formula_refs(body, &col_values)?;
            let value = eval_expr(&replaced).ok_or_else(|| "invalid formula syntax".to_string())?;
            out.push(value);
        }
        Ok(out)
    }

    pub(crate) fn worksheet_apply_column_field(
        &mut self,
        field: &str,
        value: &str,
        cx: &mut Context<Self>,
    ) {
        let col_idx = self.selected_column_index();
        let sheet_name = self.snapshot.worksheet.sheet.clone();
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "A".into());
        let normalized = if field == "col_type" {
            match crate::actions::canonical_column_role(value) {
                Some(role) => role.to_string(),
                None => {
                    self.notify_error(format!("Unknown column type: {}", value.trim()), cx);
                    return;
                }
            }
        } else {
            value.to_string()
        };
        let field_param = if field == "decimals" {
            "decimal"
        } else {
            field
        };
        match self.rpc(
            "worksheet.column_field",
            json!({
                "field": field_param,
                "value": normalized,
                "column": col_letter,
                "sheet": format!("{}/{}", self.snapshot.worksheet.book, sheet_name),
            }),
        ) {
            Ok(_) => {}
            Err(err) if self.bridge.is_some() => {
                self.notify_error(format!("Column edit failed: {err}"), cx);
                return;
            }
            Err(_) => {}
        }
        match field {
            "name" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.name = normalized.clone();
                }
                self.snapshot.worksheet.column_props.name = normalized.clone();
            }
            "units" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.units = normalized.clone();
                }
                self.snapshot.worksheet.column_props.units = normalized.clone();
            }
            "comment" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.comment = normalized.clone();
                }
                self.snapshot.worksheet.column_props.comment = normalized.clone();
            }
            "decimals" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.decimals = normalized.clone();
                }
                self.snapshot.worksheet.column_props.decimals = normalized.clone();
            }
            "col_type" => {
                if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
                    col.role = normalized.clone();
                }
                self.snapshot.worksheet.column_props.role = normalized.clone();
            }
            _ => {}
        }
        if (field == "name" || field == "units")
            && let Some(explorer_col) = self.snapshot.explorer.object.columns.get_mut(col_idx)
        {
            if field == "name" {
                explorer_col.name = normalized.clone();
            } else {
                explorer_col.units = normalized.clone();
            }
        }
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.status_message = Some(match field {
            "name" => format!("Column name → {normalized}"),
            "units" => format!("Column units → {normalized}"),
            "comment" => "Column comment saved".to_string(),
            "decimals" => format!("Column decimals → {normalized}"),
            "col_type" => format!("Column type → {normalized}"),
            _ => "Column updated".to_string(),
        });
        cx.notify();
    }

    pub(crate) fn worksheet_row_op(
        &mut self,
        op: &str,
        index: Option<u32>,
        cx: &mut Context<Self>,
    ) {
        match op {
            "insert_col" => {
                let col_idx = self.selected_column_index();
                match index {
                    Some(0) => self.worksheet_insert_column_at(col_idx, None, cx),
                    Some(1) => self.worksheet_insert_column_at(col_idx + 1, None, cx),
                    _ => self.worksheet_append_column(cx),
                }
                return;
            }
            "delete_col" => {
                self.worksheet_delete_selected_columns(cx);
                return;
            }
            _ => {}
        }
        self.push_undo();
        let active_row = self.snapshot.worksheet.selection.active_row.max(1);
        let row_idx = index.unwrap_or(active_row);
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if !self.mutate(
            "worksheet.row_col_op",
            json!({
                "op": op,
                "index": row_idx.saturating_sub(1),
                "count": 1,
                "sheet": sheet_label,
            }),
            "Row operation",
            cx,
        ) {
            return;
        }
        match op {
            "insert_row" => {
                let pos = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter()
                    .position(|r| r.index >= row_idx)
                    .unwrap_or(self.snapshot.worksheet.rows.len());
                let cols = self.snapshot.worksheet.columns.len();
                self.snapshot.worksheet.rows.insert(
                    pos.min(self.snapshot.worksheet.rows.len()),
                    Row {
                        index: row_idx,
                        cells: vec![String::new(); cols],
                        note: String::new(),
                    },
                );
                for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
                    row.index = (i + 1) as u32;
                }
                self.snapshot.worksheet.total_rows += 1;
                self.status_message = Some(format!("Inserted row at {row_idx}"));
            }
            "delete_row" if self.snapshot.worksheet.rows.len() > 1 => {
                let pos = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter()
                    .position(|r| r.index == row_idx)
                    .unwrap_or(0);
                self.snapshot.worksheet.rows.remove(pos);
                for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
                    row.index = (i + 1) as u32;
                }
                self.snapshot.worksheet.total_rows =
                    self.snapshot.worksheet.total_rows.saturating_sub(1);
                self.status_message = Some(format!("Deleted row {row_idx}"));
            }
            _ => {}
        }
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        cx.notify();
    }

    pub(crate) fn worksheet_fill_column(&mut self, cx: &mut Context<Self>) {
        let rows = self.snapshot.worksheet.rows.len().max(1);
        self.worksheet_fill_with_count(rows, true, cx);
    }

    pub(crate) fn refresh_sheet_cache(&mut self) {
        let name = self.snapshot.worksheet.sheet.clone();
        let ws = self.snapshot.worksheet.clone();
        self.sheet_cache.insert(name, ws);
    }

    pub(crate) fn selected_column_indices(&self) -> Vec<usize> {
        let sel = &self.snapshot.worksheet.selection;
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            return Vec::new();
        }
        if sel.column_selection {
            if !sel.selected_columns.is_empty() {
                let mut cols: Vec<usize> = sel
                    .selected_columns
                    .iter()
                    .map(|c| *c as usize)
                    .filter(|c| *c < count)
                    .collect();
                cols.sort_unstable();
                cols.dedup();
                if !cols.is_empty() {
                    return cols;
                }
            }
            let start = sel.col_start as usize;
            let end = (sel.col_end as usize).min(count - 1);
            if start <= end {
                return (start..=end).collect();
            }
        }
        vec![(sel.active_col as usize).min(count - 1)]
    }

    pub(crate) fn select_column(&mut self, col: u32, mode: &str, cx: &mut Context<Self>) {
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            return;
        }
        let col = (col as usize).min(count - 1) as u32;
        let total = self.snapshot.worksheet.total_rows.max(1);
        {
            let sel = &mut self.snapshot.worksheet.selection;
            match mode {
                "shift" => {
                    let anchor = self
                        .column_anchor
                        .unwrap_or(sel.active_col as usize)
                        .min(count - 1);
                    let (lo, hi) = if anchor <= col as usize {
                        (anchor, col as usize)
                    } else {
                        (col as usize, anchor)
                    };
                    sel.column_selection = true;
                    sel.col_start = lo as u32;
                    sel.col_end = hi as u32;
                    sel.active_col = col;
                    sel.selected_columns = (lo..=hi).map(|c| c as u32).collect();
                }
                "ctrl" => {
                    let mut cols = if sel.column_selection && !sel.selected_columns.is_empty() {
                        sel.selected_columns.clone()
                    } else if sel.column_selection {
                        (sel.col_start..=sel.col_end).collect()
                    } else {
                        vec![sel.active_col]
                    };
                    if cols.contains(&col) {
                        if cols.len() > 1 {
                            cols.retain(|c| *c != col);
                        }
                    } else {
                        cols.push(col);
                    }
                    cols.sort_unstable();
                    cols.dedup();
                    if self.column_anchor.is_none() {
                        self.column_anchor = Some(col as usize);
                    }
                    sel.column_selection = true;
                    sel.selected_columns = cols.clone();
                    sel.col_start = *cols.first().unwrap_or(&col);
                    sel.col_end = *cols.last().unwrap_or(&col);
                    sel.active_col = col;
                }
                _ => {
                    self.column_anchor = Some(col as usize);
                    sel.column_selection = true;
                    sel.selected_columns = vec![col];
                    sel.col_start = col;
                    sel.col_end = col;
                    sel.active_col = col;
                }
            }
            sel.row_start = 1;
            sel.row_end = total;
            sel.active_row = 1;
        }
        self.row_anchor = None;
        let info = self.snapshot.worksheet.columns.get(col as usize).cloned();
        if let Some(info) = info {
            {
                let ws = &mut self.snapshot.worksheet;
                ws.active_cell = format!("{}1", info.letter);
                ws.formula_value = ws
                    .rows
                    .first()
                    .and_then(|r| r.cells.get(col as usize))
                    .cloned()
                    .unwrap_or_default();
                ws.formula_text = ws.formula_value.clone();
            }
            self.refresh_selected_column_props();
            let sel = self.snapshot.worksheet.selection.clone();
            let selected = self.selected_column_indices();
            let sheet_label = format!(
                "{}/{}",
                self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
            );
            self.view_sync(
                "worksheet.select",
                json!({
                    "sheet": sheet_label,
                    "active_row": 1,
                    "active_col": col,
                    "row_start": 1,
                    "row_end": total,
                    "col_start": sel.col_start,
                    "col_end": sel.col_end,
                    "column_selection": true,
                    "selected_columns": selected,
                }),
            );
            self.refresh_linked_selection_snapshot(cx);
            self.status_message = Some(if selected.len() == 1 {
                format!("Column {} selected · {} rows", info.name, total)
            } else {
                format!("{} columns selected", selected.len())
            });
        }
        cx.notify();
    }

    pub(crate) fn select_row(&mut self, row: u32, mode: &str, cx: &mut Context<Self>) {
        let rows_len = self.snapshot.worksheet.rows.len() as u32;
        if rows_len == 0 {
            return;
        }
        let row = row.clamp(1, rows_len);
        let col_count = self.snapshot.worksheet.columns.len() as u32;
        {
            let sel = &mut self.snapshot.worksheet.selection;
            match mode {
                "shift" => {
                    let anchor = self.row_anchor.unwrap_or(sel.active_row).clamp(1, rows_len);
                    let (lo, hi) = if anchor <= row {
                        (anchor, row)
                    } else {
                        (row, anchor)
                    };
                    sel.row_start = lo;
                    sel.row_end = hi;
                    sel.active_row = row;
                }
                "ctrl" => {
                    sel.row_start = sel.row_start.min(row);
                    sel.row_end = sel.row_end.max(row);
                    sel.active_row = row;
                }
                _ => {
                    self.row_anchor = Some(row);
                    sel.row_start = row;
                    sel.row_end = row;
                    sel.active_row = row;
                }
            }
            sel.column_selection = false;
            sel.selected_columns.clear();
            sel.col_start = 0;
            sel.col_end = col_count.saturating_sub(1);
            sel.active_col = 0;
        }
        self.column_anchor = None;
        let cell_val = self
            .snapshot
            .worksheet
            .rows
            .iter()
            .find(|r| r.index == row)
            .and_then(|r| r.cells.first())
            .cloned()
            .unwrap_or_default();
        {
            let ws = &mut self.snapshot.worksheet;
            ws.active_cell = format!("A{row}");
            ws.formula_value = cell_val.clone();
            ws.formula_text = cell_val;
        }
        self.refresh_selected_column_props();
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        let selected = self.snapshot.worksheet.selection.clone();
        self.view_sync(
            "worksheet.select",
            json!({
                "sheet": sheet_label,
                "active_row": row,
                "active_col": 0,
                "row_start": selected.row_start,
                "row_end": selected.row_end,
                "col_start": 0,
                "col_end": col_count.saturating_sub(1),
                "column_selection": false,
                "selected_columns": [],
            }),
        );
        if self.snapshot.worksheet.linked && self.bridge.is_some() {
            let _ = self.rpc(
                "selection.set_rows",
                json!({
                    "sheet": sheet_label,
                    "row_start": selected.row_start,
                    "row_end": selected.row_end,
                }),
            );
        }
        self.refresh_linked_selection_snapshot(cx);
        self.status_message = Some(format!("Row {row} selected"));
        cx.notify();
    }

    fn worksheet_insert_rows_at(&mut self, at_row: u32, count: u32, cx: &mut Context<Self>) {
        let count = count.max(1);
        self.push_undo();
        let at_row = at_row.clamp(1, self.snapshot.worksheet.total_rows + 1);
        if !self.mutate(
            "worksheet.row_col_op",
            json!({"op": "insert_row", "index": at_row.saturating_sub(1), "count": count}),
            "Insert rows",
            cx,
        ) {
            return;
        }
        let pos = self
            .snapshot
            .worksheet
            .rows
            .iter()
            .position(|r| r.index >= at_row)
            .unwrap_or(self.snapshot.worksheet.rows.len());
        let col_count = self.snapshot.worksheet.columns.len();
        for i in 0..count {
            self.snapshot.worksheet.rows.insert(
                (pos + i as usize).min(self.snapshot.worksheet.rows.len()),
                Row {
                    index: at_row + i,
                    cells: vec![String::new(); col_count],
                    note: String::new(),
                },
            );
        }
        for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
            row.index = (i + 1) as u32;
        }
        self.snapshot.worksheet.total_rows += count;
        self.snapshot.worksheet.selection.active_row = at_row;
        self.snapshot.worksheet.selection.row_start = at_row;
        self.snapshot.worksheet.selection.row_end = at_row + count - 1;
        self.snapshot.worksheet.selection.column_selection = false;
        self.sync_worksheet_active_cell();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Inserted {count} row(s) at row {at_row}"));
        cx.notify();
    }

    pub(crate) fn worksheet_insert_rows(&mut self, count: u32, cx: &mut Context<Self>) {
        let at = self.snapshot.worksheet.selection.row_start.max(1);
        self.worksheet_insert_rows_at(at, count, cx);
    }

    pub(crate) fn worksheet_insert_rows_below(&mut self, count: u32, cx: &mut Context<Self>) {
        let at = self.snapshot.worksheet.selection.row_end.max(1) + 1;
        self.worksheet_insert_rows_at(at, count, cx);
    }

    pub(crate) fn worksheet_append_row(&mut self, cx: &mut Context<Self>) {
        let at = self.snapshot.worksheet.total_rows + 1;
        self.worksheet_insert_rows_at(at, 1, cx);
    }

    pub(crate) fn worksheet_delete_selected_rows(&mut self, cx: &mut Context<Self>) {
        let sel = self.snapshot.worksheet.selection.clone();
        let start = sel.row_start.max(1);
        let end = sel.row_end.max(start);
        let count = (end - start + 1).min(self.snapshot.worksheet.total_rows);
        let remaining = self.snapshot.worksheet.total_rows.saturating_sub(count);
        if remaining == 0 {
            self.notify_error("Cannot delete all rows — leave at least one row", cx);
            return;
        }
        self.push_undo();
        if !self.mutate(
            "worksheet.row_col_op",
            json!({"op": "delete_row", "index": start.saturating_sub(1), "count": count}),
            "Delete rows",
            cx,
        ) {
            return;
        }
        let before = self.snapshot.worksheet.rows.len();
        self.snapshot
            .worksheet
            .rows
            .retain(|r| r.index < start || r.index > end);
        let removed_visible = before - self.snapshot.worksheet.rows.len();
        for (i, row) in self.snapshot.worksheet.rows.iter_mut().enumerate() {
            row.index = (i + 1) as u32;
        }
        self.snapshot.worksheet.total_rows = remaining;
        if removed_visible == 0 && !self.snapshot.worksheet.rows.is_empty() {
            // Selection was beyond rendered rows: remove from the end of the view.
            self.snapshot.worksheet.rows.pop();
        }
        self.snapshot.project.sheets.iter_mut().for_each(|s| {
            if s.name == self.snapshot.worksheet.sheet {
                s.rows = self.snapshot.worksheet.total_rows;
            }
        });
        self.snapshot.worksheet.selection.row_start = start.min(remaining).max(1);
        self.snapshot.worksheet.selection.row_end = start.min(remaining).max(1);
        self.snapshot.worksheet.selection.active_row = start.min(remaining).max(1);
        self.sync_worksheet_active_cell();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Deleted {count} row(s)"));
        cx.notify();
    }

    pub(crate) fn worksheet_insert_column_at(
        &mut self,
        insert_at: usize,
        name: Option<String>,
        cx: &mut Context<Self>,
    ) {
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            self.notify_error("Worksheet has no columns", cx);
            return;
        }
        let insert_at = insert_at.min(count);
        self.push_undo();
        let name = name
            .map(|n| n.trim().to_string())
            .filter(|n| !n.is_empty())
            .unwrap_or_else(|| format!("Y{}", count + 1));
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if !self.mutate(
            "worksheet.row_col_op",
            json!({
                "op": "insert_col",
                "index": insert_at,
                "count": 1,
                "name": name,
                "role": "Y",
                "sheet": sheet_label,
            }),
            "Insert column",
            cx,
        ) {
            return;
        }
        self.snapshot.worksheet.columns.insert(
            insert_at,
            Column {
                letter: column_letter(insert_at),
                name,
                role: "Y".into(),
                units: String::new(),
                kind: "Float64".into(),
                has_formula: false,
                width: 122.0,
                ..Default::default()
            },
        );
        for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
            col.letter = column_letter(i);
        }
        for row in self.snapshot.worksheet.rows.iter_mut() {
            let at = insert_at.min(row.cells.len());
            row.cells.insert(at, String::new());
        }
        let new_col = insert_at as u32;
        self.snapshot.worksheet.selection.column_selection = true;
        self.snapshot.worksheet.selection.selected_columns = vec![new_col];
        self.snapshot.worksheet.selection.col_start = new_col;
        self.snapshot.worksheet.selection.col_end = new_col;
        self.snapshot.worksheet.selection.active_col = new_col;
        self.snapshot.worksheet.selection.row_start = 1;
        self.snapshot.worksheet.selection.row_end = self.snapshot.worksheet.total_rows.max(1);
        self.snapshot.worksheet.selection.active_row = 1;
        self.column_anchor = Some(insert_at);
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Inserted column at position {}", insert_at + 1));
        cx.notify();
    }

    pub(crate) fn worksheet_insert_named_column(&mut self, name: &str, cx: &mut Context<Self>) {
        let idx = self.selected_column_index();
        self.worksheet_insert_column_at(idx, Some(name.to_string()), cx);
    }

    pub(crate) fn worksheet_append_column(&mut self, cx: &mut Context<Self>) {
        let idx = self.snapshot.worksheet.columns.len();
        self.worksheet_insert_column_at(idx, None, cx);
    }

    pub(crate) fn worksheet_delete_selected_columns(&mut self, cx: &mut Context<Self>) {
        let cols = self.selected_column_indices();
        if cols.is_empty() {
            return;
        }
        let total = self.snapshot.worksheet.columns.len();
        if cols.len() >= total {
            self.notify_error("Cannot delete all columns — leave at least one", cx);
            return;
        }
        self.push_undo();
        for col in cols.iter().rev() {
            if !self.mutate(
                "worksheet.row_col_op",
                json!({"op": "delete_col", "index": col, "count": 1}),
                "Delete column",
                cx,
            ) {
                return;
            }
            if *col < self.snapshot.worksheet.columns.len() {
                self.snapshot.worksheet.columns.remove(*col);
            }
            for row in self.snapshot.worksheet.rows.iter_mut() {
                if *col < row.cells.len() {
                    row.cells.remove(*col);
                }
            }
        }
        for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
            col.letter = column_letter(i);
        }
        let new_col =
            cols.first()
                .copied()
                .unwrap_or(0)
                .min(self.snapshot.worksheet.columns.len().saturating_sub(1)) as u32;
        let sel = &mut self.snapshot.worksheet.selection;
        sel.column_selection = true;
        sel.selected_columns = vec![new_col];
        sel.col_start = new_col;
        sel.col_end = new_col;
        sel.active_col = new_col;
        sel.row_start = 1;
        sel.row_end = self.snapshot.worksheet.total_rows.max(1);
        self.column_anchor = Some(new_col as usize);
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!("Deleted {} column(s)", cols.len()));
        cx.notify();
    }

    pub(crate) fn move_selected_column(&mut self, direction: i32, cx: &mut Context<Self>) {
        let idx = self.selected_column_index();
        let count = self.snapshot.worksheet.columns.len();
        if count == 0 {
            return;
        }
        let target = idx as i32 + direction;
        if target < 0 || target >= count as i32 {
            cx.notify();
            return;
        }
        let target = target as usize;
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if self.bridge.is_some()
            && let Err(err) = self.rpc(
                "worksheet.move_column",
                json!({"from": idx, "to": target, "sheet": sheet_label}),
            )
        {
            self.notify_error(format!("Move column failed: {err}"), cx);
            return;
        }
        self.push_undo();
        self.snapshot.worksheet.columns.swap(idx, target);
        for row in self.snapshot.worksheet.rows.iter_mut() {
            while row.cells.len() < count {
                row.cells.push(String::new());
            }
            row.cells.swap(idx, target);
        }
        for (i, col) in self.snapshot.worksheet.columns.iter_mut().enumerate() {
            col.letter = column_letter(i);
        }
        let new_idx = target as u32;
        {
            let ws = &mut self.snapshot.worksheet;
            ws.selection.active_col = new_idx;
            ws.selection.col_start = new_idx;
            ws.selection.col_end = new_idx;
            ws.selection.column_selection = true;
            ws.selection.selected_columns = vec![new_idx];
            let info = ws.columns.get(target).cloned();
            if let Some(info) = info {
                ws.active_cell = format!("{}1", info.letter);
                ws.formula_value = ws
                    .rows
                    .first()
                    .and_then(|r| r.cells.get(target))
                    .cloned()
                    .unwrap_or_default();
                ws.formula_text = ws.formula_value.clone();
            }
        }
        self.column_anchor = Some(target);
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.view_sync(
            "worksheet.select",
            json!({
                "sheet": sheet_label,
                "active_row": 1,
                "active_col": target,
                "col_start": target,
                "col_end": target,
                "row_start": 1,
                "row_end": self.snapshot.worksheet.total_rows.max(1),
                "column_selection": true,
                "selected_columns": [target],
            }),
        );
        self.status_message = Some(format!("Moved column to position {}", target + 1));
        cx.notify();
    }

    pub(crate) fn project_sheet_size_sync(&mut self) {
        let name = self.snapshot.worksheet.sheet.clone();
        let rows = self.snapshot.worksheet.total_rows;
        let cols = self.snapshot.worksheet.columns.len() as u32;
        if let Some(sheet) = self
            .snapshot
            .project
            .sheets
            .iter_mut()
            .find(|s| s.name == name)
        {
            sheet.rows = rows;
            sheet.cols = cols;
        }
    }

    pub(crate) fn worksheet_fill_values(
        &mut self,
        start_text: &str,
        stop_text: &str,
        count: Option<usize>,
        cx: &mut Context<Self>,
    ) {
        let start: f64 = start_text.trim().parse().unwrap_or(0.0);
        let stop: f64 = stop_text.trim().parse().unwrap_or(10.0);
        if let Some(cols) = Some(self.selected_column_indices()) {
            let col_idx = cols.first().copied().unwrap_or(0);
            self.snapshot.worksheet.selection.active_col = col_idx as u32;
        }
        {
            let props = &mut self.snapshot.worksheet.column_props;
            props.fill_start = format!("{start}");
            props.fill_stop = format!("{stop}");
        }
        let rows_count = count.unwrap_or(self.snapshot.worksheet.rows.len()).max(1);
        self.worksheet_fill_with_count(rows_count, false, cx);
    }

    pub(crate) fn worksheet_fill_with_count(
        &mut self,
        rows_count: usize,
        respect_step: bool,
        cx: &mut Context<Self>,
    ) {
        let col_idx = self.selected_column_index();
        let start: f64 = self
            .snapshot
            .worksheet
            .column_props
            .fill_start
            .parse()
            .unwrap_or(0.0);
        let stop: f64 = self
            .snapshot
            .worksheet
            .column_props
            .fill_stop
            .parse()
            .unwrap_or(10.0);
        let step_text = self.snapshot.worksheet.column_props.fill_step.clone();
        let parsed_step = step_text.trim().parse::<f64>().ok();
        let step = match parsed_step {
            Some(v) if respect_step && v.is_finite() && v.abs() > 1e-12 => Some(v),
            _ => None,
        };
        let decimals: usize = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse()
            .unwrap_or(4);
        self.push_undo();
        let values: Vec<f64> = if let Some(step_value) = step {
            let span = (stop - start) / step_value;
            if span < -1e-9 {
                Vec::new()
            } else {
                let count = (span + 1e-9).floor() as i64 + 1;
                let count = count.clamp(1, 1_000_000) as usize;
                (0..count).map(|i| start + step_value * i as f64).collect()
            }
        } else {
            let rows_needed = rows_count.max(1);
            (0..rows_needed)
                .map(|i| {
                    if rows_needed <= 1 {
                        start
                    } else {
                        start + (stop - start) * i as f64 / (rows_needed - 1) as f64
                    }
                })
                .collect()
        };
        let rows_needed = values.len().max(1);
        while self.snapshot.worksheet.rows.len() < rows_needed {
            let idx = self.snapshot.worksheet.rows.len() as u32 + 1;
            self.snapshot.worksheet.rows.push(Row {
                index: idx,
                cells: vec![String::new(); self.snapshot.worksheet.columns.len()],
                note: String::new(),
            });
        }
        if rows_needed as u32 > self.snapshot.worksheet.total_rows {
            self.snapshot.worksheet.total_rows = rows_needed as u32;
        }
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if !self.mutate(
            "worksheet.fill",
            json!({
                "start": start,
                "stop": stop,
                "step": if respect_step { step_text.clone() } else { String::new() },
                "count": rows_needed,
                "row": 0,
                "col": col_idx,
                "sheet": sheet_label,
            }),
            "Fill column",
            cx,
        ) {
            return;
        }
        for (i, value) in values.iter().enumerate() {
            if let Some(row) = self.snapshot.worksheet.rows.get_mut(i) {
                while row.cells.len() <= col_idx {
                    row.cells.push(String::new());
                }
                row.cells[col_idx] = format!("{value:.decimals$}");
            }
        }
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = false;
            col.formula.clear();
        }
        let actual_step = if values.len() > 1 {
            values[1] - values[0]
        } else {
            step.unwrap_or(0.0)
        };
        let preview_text = format!(
            "Linear ramp · {} values · preview {start} → {stop} step {actual_step:.4}",
            values.len()
        );
        let props = &mut self.snapshot.worksheet.column_props;
        props.fill_start = format!("{start}");
        props.fill_stop = format!("{stop}");
        props.fill_step = format!("{actual_step:.4}");
        props.fill_preview = preview_text.clone();
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.fill_start = format!("{start}");
            col.fill_stop = format!("{stop}");
            col.fill_step = format!("{actual_step:.4}");
        }
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!(
            "Filled column with {} values ({start} → {stop})",
            values.len()
        ));
        cx.notify();
    }

    pub(crate) fn worksheet_fill_formula(
        &mut self,
        first_text: &str,
        last_text: &str,
        step_text: &str,
        formula: &str,
        cx: &mut Context<Self>,
    ) {
        let start: f64 = match first_text.trim().parse() {
            Ok(v) => v,
            Err(_) => {
                self.notify_error("Formula fill error: first number is invalid", cx);
                return;
            }
        };
        let stop: f64 = match last_text.trim().parse() {
            Ok(v) => v,
            Err(_) => {
                self.notify_error("Formula fill error: last number is invalid", cx);
                return;
            }
        };
        let step: f64 = match step_text.trim().parse() {
            Ok(v) => v,
            Err(_) => {
                self.notify_error("Formula fill error: step is invalid", cx);
                return;
            }
        };
        if !start.is_finite() || !stop.is_finite() || !step.is_finite() {
            self.notify_error("Formula fill error: numbers must be finite", cx);
            return;
        }
        if step == 0.0 {
            self.notify_error("Formula fill error: step must not be zero", cx);
            return;
        }
        let span = (stop - start) / step;
        let count = (span + span.abs() * 1e-12 + 1e-9).floor() as i64 + 1;
        if count <= 0 {
            self.notify_error(
                "Formula fill error: range is empty (step moves away from last number)",
                cx,
            );
            return;
        }
        if count > 1_000_000 {
            self.notify_error("Formula fill error: too many rows requested", cx);
            return;
        }
        let expr = if formula.trim().is_empty() {
            "x"
        } else {
            formula.trim()
        };
        let col_idx = self.selected_column_index();
        let mut values: Vec<f64> = Vec::with_capacity(count as usize);
        for i in 0..count {
            let x = start + step * i as f64;
            let mut cols: std::collections::HashMap<String, f64> = std::collections::HashMap::new();
            if let Some(row) = self.snapshot.worksheet.rows.get(i as usize) {
                for (c_idx, col) in self.snapshot.worksheet.columns.iter().enumerate() {
                    let val = row
                        .cells
                        .get(c_idx)
                        .cloned()
                        .unwrap_or_default()
                        .trim()
                        .parse::<f64>()
                        .unwrap_or(0.0);
                    cols.insert(col.name.to_uppercase(), val);
                    cols.insert(col.letter.to_uppercase(), val);
                    cols.insert(format!("C{}", c_idx + 1), val);
                }
            }
            cols.insert("X".into(), x);
            let replaced = match substitute_formula_refs(expr, &cols) {
                Ok(v) => v,
                Err(err) => {
                    self.notify_error(format!("Formula fill error: {err}"), cx);
                    return;
                }
            };
            match eval_expr(&replaced) {
                Some(v) if v.is_finite() => values.push(v),
                Some(_) => {
                    self.notify_error(
                        "Formula fill error: formula returned a non-finite value",
                        cx,
                    );
                    return;
                }
                None => {
                    self.notify_error("Formula fill error: invalid formula syntax", cx);
                    return;
                }
            }
        }
        let decimals: usize = self
            .snapshot
            .worksheet
            .column_props
            .decimals
            .parse()
            .unwrap_or(4);
        self.push_undo();
        let rows_needed = values.len().max(1);
        while self.snapshot.worksheet.rows.len() < rows_needed {
            let idx = self.snapshot.worksheet.rows.len() as u32 + 1;
            self.snapshot.worksheet.rows.push(Row {
                index: idx,
                cells: vec![String::new(); self.snapshot.worksheet.columns.len()],
                note: String::new(),
            });
        }
        if rows_needed as u32 > self.snapshot.worksheet.total_rows {
            self.snapshot.worksheet.total_rows = rows_needed as u32;
        }
        let formatted: Vec<String> = values.iter().map(|v| format!("{v:.decimals$}")).collect();
        for (i, text) in formatted.iter().enumerate() {
            if let Some(row) = self.snapshot.worksheet.rows.get_mut(i) {
                while row.cells.len() <= col_idx {
                    row.cells.push(String::new());
                }
                row.cells[col_idx] = text.clone();
            }
        }
        if let Some(col) = self.snapshot.worksheet.columns.get_mut(col_idx) {
            col.has_formula = false;
        }
        let col_letter = self
            .snapshot
            .worksheet
            .columns
            .get(col_idx)
            .map(|c| c.letter.clone())
            .unwrap_or_else(|| "A".into());
        let sheet_label = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        let cells_values: Vec<Vec<String>> = formatted.iter().map(|v| vec![v.clone()]).collect();
        if !self.mutate(
            "worksheet.set_cells",
            json!({
                "start": format!("{col_letter}1"),
                "values": cells_values,
                "sheet": sheet_label,
            }),
            "Fill column formula",
            cx,
        ) {
            return;
        }
        let props = &mut self.snapshot.worksheet.column_props;
        props.fill_start = format!("{start}");
        props.fill_stop = format!("{stop}");
        props.fill_step = format!("{step}");
        props.fill_preview = format!(
            "Formula {} · {} values · x {} → {} step {}",
            expr,
            values.len(),
            start,
            stop,
            step
        );
        self.project_sheet_size_sync();
        self.worksheet_recompute_counts();
        self.mark_dirty();
        self.refresh_sheet_cache();
        self.status_message = Some(format!(
            "Filled column with {} values from formula `{}`",
            values.len(),
            expr
        ));
        cx.notify();
    }

    pub(crate) fn open_sidebar_graph_context(
        &mut self,
        index: usize,
        x: f32,
        y: f32,
        cx: &mut Context<Self>,
    ) {
        if index >= self.snapshot.project.graphs.len() {
            return;
        }
        let label = self.graph_sidebar_label(index);
        self.context_menu = Some(ContextMenu {
            x,
            y,
            title: format!("GRAPH · {label}"),
            items: vec![
                ContextMenuItem {
                    label: "Rename".into(),
                    action: Some(format!("graph.rename:{index}")),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Delete".into(),
                    action: Some(format!("graph.delete:{index}")),
                    shortcut: None,
                    danger: true,
                },
            ],
        });
        cx.notify();
    }

    pub(crate) fn worksheet_context_cell(
        &mut self,
        row: u32,
        col: u32,
        x: f32,
        y: f32,
        cx: &mut Context<Self>,
    ) {
        self.select_cell(row, col, cx);
        if col >= self.snapshot.worksheet.selection.col_start
            && col <= self.snapshot.worksheet.selection.col_end
        {
            // keep single-cell selection for cell context menu
        }
        let col_name = self
            .snapshot
            .worksheet
            .columns
            .get(col as usize)
            .map(|c| c.name.clone())
            .unwrap_or_default();
        let menu = ContextMenu {
            x,
            y,
            title: format!("Cell {}:{}", column_letter(col as usize), row),
            items: vec![
                ContextMenuItem {
                    label: format!("Plot “{col_name}”"),
                    action: Some("ws.plot_selected".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Copy".into(),
                    action: Some("edit.copy".into()),
                    shortcut: Some("⌘C".into()),
                    danger: false,
                },
                ContextMenuItem {
                    label: "Cut".into(),
                    action: Some("edit.cut".into()),
                    shortcut: Some("⌘X".into()),
                    danger: false,
                },
                ContextMenuItem {
                    label: "Paste".into(),
                    action: Some("edit.paste".into()),
                    shortcut: Some("⌘V".into()),
                    danger: false,
                },
                ContextMenuItem {
                    label: "Delete cell contents".into(),
                    action: Some("edit.delete".into()),
                    shortcut: Some("Del".into()),
                    danger: false,
                },
                ContextMenuItem {
                    label: "Rows".into(),
                    action: None,
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Row(s) Above".into(),
                    action: Some("ws.row_insert_above".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Row(s) Below".into(),
                    action: Some("ws.row_insert_below".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Add Row at End".into(),
                    action: Some("ws.row_append".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Multiple Rows…".into(),
                    action: Some("ws.row_insert_many".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Delete Selected Row(s)".into(),
                    action: Some("ws.row_delete".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Columns".into(),
                    action: None,
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Column Left".into(),
                    action: Some("ws.col_insert_left".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Column Right".into(),
                    action: Some("ws.col_insert_right".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Add Column at End".into(),
                    action: Some("ws.col_append".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Column with Name…".into(),
                    action: Some("ws.col_insert_named".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Delete Selected Column(s)".into(),
                    action: Some("ws.col_delete".into()),
                    shortcut: None,
                    danger: false,
                },
            ],
        };
        self.context_menu = Some(menu);
    }

    pub(crate) fn worksheet_context_row(
        &mut self,
        row: u32,
        x: f32,
        y: f32,
        cx: &mut Context<Self>,
    ) {
        if self.snapshot.worksheet.selection.column_selection
            || row < self.snapshot.worksheet.selection.row_start
            || row > self.snapshot.worksheet.selection.row_end
        {
            self.select_row(row, "", cx);
        }
        self.context_menu = Some(ContextMenu {
            x,
            y,
            title: format!("Row {row}"),
            items: vec![
                ContextMenuItem {
                    label: "Insert Row(s) Above".into(),
                    action: Some("ws.row_insert_above".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Row(s) Below".into(),
                    action: Some("ws.row_insert_below".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Add Row at End".into(),
                    action: Some("ws.row_append".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Insert Multiple Rows…".into(),
                    action: Some("ws.row_insert_many".into()),
                    shortcut: None,
                    danger: false,
                },
                ContextMenuItem {
                    label: "Delete Selected Row(s)".into(),
                    action: Some("ws.row_delete".into()),
                    shortcut: None,
                    danger: true,
                },
            ],
        });
    }

    pub(crate) fn worksheet_context_col(
        &mut self,
        col: u32,
        x: f32,
        y: f32,
        cx: &mut Context<Self>,
    ) {
        let selected = self.selected_column_indices();
        if !self.snapshot.worksheet.selection.column_selection
            || !selected.contains(&(col as usize))
        {
            self.select_column(col, "", cx);
        }
        let cols = self.selected_column_indices();
        let name = self
            .snapshot
            .worksheet
            .columns
            .get(col as usize)
            .map(|c| c.name.clone())
            .unwrap_or_default();
        let mut items = Vec::new();
        if cols.len() > 1 {
            items.push(ContextMenuItem {
                label: format!("Plot {} columns", cols.len()),
                action: Some("ws.plot_selected".into()),
                shortcut: None,
                danger: false,
            });
        } else {
            items.push(ContextMenuItem {
                label: format!("Plot “{name}”"),
                action: Some("ws.plot_selected".into()),
                shortcut: None,
                danger: false,
            });
        }
        items.extend(vec![
            ContextMenuItem {
                label: "Rename Column…".into(),
                action: Some("ws.col_rename".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Set Units…".into(),
                action: Some("ws.col_units".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Set Comment…".into(),
                action: Some("ws.col_comment".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Set Type…".into(),
                action: Some("ws.col_type_modal".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Set Decimal Places…".into(),
                action: Some("ws.col_decimals".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Set Formula…".into(),
                action: Some("ws.col_formula".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Fill Column with Values…".into(),
                action: Some("ws.col_fill".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Fill Column with Formula…".into(),
                action: Some("ws.col_fill_formula".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Insert Column Left".into(),
                action: Some("ws.col_insert_left".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Insert Column Right".into(),
                action: Some("ws.col_insert_right".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Add Column at End".into(),
                action: Some("ws.col_append".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Insert Column with Name…".into(),
                action: Some("ws.col_insert_named".into()),
                shortcut: None,
                danger: false,
            },
            ContextMenuItem {
                label: "Delete Column".into(),
                action: Some("ws.col_delete".into()),
                shortcut: None,
                danger: true,
            },
        ]);
        self.context_menu = Some(ContextMenu {
            x,
            y,
            title: format!("Column {name}"),
            items,
        });
    }

    pub(crate) fn worksheet_plot_selected_columns(&mut self, cx: &mut Context<Self>) {
        let cols = self.selected_column_indices();
        if cols.is_empty() {
            return;
        }
        let ws = self.snapshot.worksheet.clone();
        let x_idx = ws.columns.iter().position(|c| c.role == "X").unwrap_or(0);
        let first_y = ws
            .columns
            .iter()
            .enumerate()
            .find(|(i, c)| *i != x_idx && c.role != "X" && c.role != "-")
            .map(|(i, _)| i)
            .unwrap_or(x_idx);
        let has_numeric = |col: usize| -> bool {
            ws.rows
                .iter()
                .filter(|r| {
                    r.cells
                        .get(col)
                        .and_then(|c| c.trim().parse::<f64>().ok())
                        .map(|v| v.is_finite())
                        .unwrap_or(false)
                })
                .count()
                >= 2
        };
        let mut pairs: Vec<(usize, usize)> = Vec::new();
        for col_idx in cols.iter().copied() {
            if col_idx >= ws.columns.len() {
                continue;
            }
            if col_idx == x_idx {
                if first_y != x_idx && has_numeric(x_idx) && has_numeric(first_y) {
                    pairs.push((x_idx, first_y));
                }
            } else if has_numeric(x_idx) && has_numeric(col_idx) {
                pairs.push((x_idx, col_idx));
            }
        }
        if pairs.is_empty() {
            self.notify_error("Selected column(s) have no numeric data to plot", cx);
            return;
        }
        if self.figures.is_empty() {
            self.new_graph(cx);
        }
        self.push_undo();
        let colors = [
            "0C8C93", "D8524F", "6B5BE0", "F5B455", "4FA6D9", "C77DBA", "7AB87A", "8B95A7",
        ];
        let mut labels: Vec<String> = Vec::new();
        let mut new_plots: Vec<(String, String, String, String, bool)> = Vec::new();
        for (x_col_idx, y_col_idx) in pairs {
            let points: Vec<[f64; 2]> = ws
                .rows
                .iter()
                .filter_map(|r| {
                    let x = r.cells.get(x_col_idx)?.trim().parse::<f64>().ok()?;
                    let y = r.cells.get(y_col_idx)?.trim().parse::<f64>().ok()?;
                    if x.is_finite() && y.is_finite() {
                        Some([x, y])
                    } else {
                        None
                    }
                })
                .collect();
            if points.len() < 2 {
                continue;
            }
            let legend = ws.columns[y_col_idx].name.clone();
            let x_name = ws.columns[x_col_idx].name.clone();
            let already = self
                .active_figure()
                .plots
                .iter()
                .any(|p| p.legend == legend && p.name == legend);
            if !already {
                let fig = self.active_figure_mut();
                let color = colors[fig.plots.len() % colors.len()].to_string();
                fig.plots.push(Plot {
                    name: legend.clone(),
                    style: format!("Line + symbols · {} pts", points.len()),
                    style_kind: "line+symbol".into(),
                    legend: legend.clone(),
                    color: color.clone(),
                    symbol: "o".into(),
                    points,
                    line_width: 2.0,
                    symbol_size: 7.0,
                    line_style: "solid".into(),
                    hidden: false,
                    fill: false,
                    panel: 0,
                    ..Plot::default()
                });
                fig.legend.push(gm_bridge::LegendEntry {
                    name: legend.clone(),
                    color: color.clone(),
                    symbol: true,
                });
                new_plots.push((x_name.clone(), legend.clone(), legend.clone(), color, true));
            }
            labels.push(format!("{legend} vs {x_name}"));
        }
        if labels.is_empty() {
            self.notify_error("Selected column(s) have no numeric data to plot", cx);
            return;
        }
        {
            let fig = self.active_figure_mut();
            let xs: Vec<f64> = fig
                .plots
                .iter()
                .flat_map(|p| p.points.iter().map(|p| p[0]))
                .collect();
            let ys: Vec<f64> = fig
                .plots
                .iter()
                .flat_map(|p| p.points.iter().map(|p| p[1]))
                .collect();
            if !xs.is_empty() && !ys.is_empty() {
                let xmin = xs.iter().cloned().fold(f64::MAX, f64::min);
                let xmax = xs.iter().cloned().fold(f64::MIN, f64::max);
                let ymin = ys.iter().cloned().fold(f64::MAX, f64::min);
                let ymax = ys.iter().cloned().fold(f64::MIN, f64::max);
                let pad = ((ymax - ymin) * 0.08).max(0.01);
                fig.x_range = [xmin, xmax.max(xmin + 1e-6)];
                fig.y_range = [ymin - pad, ymax + pad];
            }
            fig.x_label = ws
                .columns
                .get(x_idx)
                .map(|c| c.name.clone())
                .unwrap_or_else(|| "X".into());
            fig.y_label = labels
                .first()
                .and_then(|l| l.split(" vs ").next())
                .unwrap_or("Y")
                .to_string();
        }
        let sheet = format!("{}/{}", ws.book, ws.sheet);
        for (x_name, y_name, legend, color, symbol) in new_plots {
            if !self.mutate(
                "graph.add_plot",
                json!({
                    "sheet": sheet,
                    "x": x_name,
                    "y": y_name,
                    "legend": legend,
                    "x_label": x_name,
                    "y_label": y_name,
                    "style": "line+symbol",
                    "color": color,
                    "symbol": if symbol { "o" } else { "" },
                    "line_width": 2.0,
                    "symbol_size": 7.0,
                    "line_style": "solid",
                }),
                "Plot selected columns",
                cx,
            ) {
                return;
            }
        }
        self.sync_figures();
        self.mark_dirty();
        self.show_welcome = false;
        self.workspace = Workspace::Figure;
        self.status_message = Some(format!("Plotted {}", labels.join(", ")));
        cx.notify();
    }

    pub(crate) fn add_sheet(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let book = self.snapshot.worksheet.book.clone();
        let mut name = String::new();
        if self.bridge.is_some() {
            match self.rpc("worksheet.add", json!({"book": book})) {
                Ok(result) => {
                    name = result
                        .get("name")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string();
                }
                Err(err) => {
                    self.notify_error(format!("Add sheet failed: {err}"), cx);
                    return;
                }
            }
        }
        if name.is_empty() {
            let mut n = self.snapshot.project.sheets.len() + 1;
            name = format!("Sheet{n}");
            while self.snapshot.project.sheets.iter().any(|s| s.name == name) {
                n += 1;
                name = format!("Sheet{n}");
            }
        }
        let ws = self.default_blank_worksheet(&book, &name);
        self.snapshot.project.sheets.push(gm_bridge::SheetRef {
            book: book.clone(),
            name: name.clone(),
            rows: 50,
            cols: 2,
        });
        if !self.snapshot.worksheet.sheet_names.contains(&name) {
            self.snapshot.worksheet.sheet_names.push(name.clone());
        }
        self.sheet_cache.insert(name.clone(), ws);
        let idx = self.snapshot.project.sheets.len() - 1;
        self.switch_sheet(idx, cx);
        self.show_welcome = false;
        self.mark_dirty();
        self.status_message = Some(format!("Added sheet {name}"));
        cx.notify();
    }

    pub(crate) fn add_workbook(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let mut book_name = String::new();
        let mut sheet_name = String::new();
        if self.bridge.is_some() {
            match self.rpc("workbook.add", json!({})) {
                Ok(result) => {
                    book_name = result
                        .get("workbook")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string();
                    sheet_name = result
                        .get("sheet")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string();
                }
                Err(err) => {
                    self.notify_error(format!("Add workbook failed: {err}"), cx);
                    return;
                }
            }
        }
        if book_name.is_empty() {
            let existing_books = self
                .snapshot
                .explorer
                .tree
                .iter()
                .filter(|r| r.kind == "workbook")
                .count();
            let mut n = existing_books + 1;
            book_name = format!("Book{n}");
            while self
                .snapshot
                .explorer
                .tree
                .iter()
                .any(|r| r.kind == "workbook" && r.label == book_name)
            {
                n += 1;
                book_name = format!("Book{n}");
            }
        }
        if sheet_name.is_empty() {
            let mut sheet_idx = self.snapshot.project.sheets.len() + 1;
            sheet_name = format!("Sheet{sheet_idx}");
            while self
                .snapshot
                .project
                .sheets
                .iter()
                .any(|s| s.name == sheet_name)
            {
                sheet_idx += 1;
                sheet_name = format!("Sheet{sheet_idx}");
            }
        }
        let ws = self.default_blank_worksheet(&book_name, &sheet_name);
        self.snapshot.project.sheets.push(gm_bridge::SheetRef {
            book: book_name.clone(),
            name: sheet_name.clone(),
            rows: 50,
            cols: 2,
        });
        if !self.snapshot.worksheet.sheet_names.contains(&sheet_name) {
            self.snapshot.worksheet.sheet_names.push(sheet_name.clone());
        }
        self.sheet_cache.insert(sheet_name.clone(), ws);
        self.snapshot.explorer.tree.push(gm_bridge::TreeRow {
            label: book_name.clone(),
            kind: "workbook".into(),
            depth: 2,
            selected: false,
            expanded: true,
            meta: "1 sheets".into(),
            icon: "book-open".into(),
            accent: false,
        });
        self.snapshot.explorer.tree.push(gm_bridge::TreeRow {
            label: sheet_name.clone(),
            kind: "sheet".into(),
            depth: 3,
            selected: false,
            expanded: false,
            meta: "50 × 2".into(),
            icon: "table-2".into(),
            accent: false,
        });
        let idx = self.snapshot.project.sheets.len() - 1;
        self.switch_sheet(idx, cx);
        self.show_welcome = false;
        self.mark_dirty();
        self.status_message = Some(format!("New workbook {book_name} · {sheet_name}"));
        cx.notify();
    }

    pub(crate) fn delete_active_sheet(&mut self, cx: &mut Context<Self>) {
        let name = self.snapshot.worksheet.sheet.clone();
        self.delete_sheet_named(&name, cx);
    }

    pub(crate) fn delete_sheet_named(&mut self, name: &str, cx: &mut Context<Self>) {
        let name = name.trim().to_string();
        if name.is_empty() {
            self.notify_error("No worksheet selected", cx);
            return;
        }
        if self.snapshot.project.sheets.len() <= 1 {
            self.notify_error("Cannot delete the only worksheet", cx);
            return;
        }
        let Some((idx, book)) = self
            .snapshot
            .project
            .sheets
            .iter()
            .enumerate()
            .find(|(_, s)| s.name == name)
            .map(|(i, s)| (i, s.book.clone()))
        else {
            self.notify_error(format!("Worksheet not found: {name}"), cx);
            return;
        };
        let book = if book.trim().is_empty() {
            self.snapshot.worksheet.book.clone()
        } else {
            book
        };
        if self.bridge.is_some()
            && let Err(err) = self.rpc(
                "worksheet.remove",
                json!({"sheet": format!("{book}/{name}")}),
            )
        {
            self.notify_error(format!("Delete sheet failed: {err}"), cx);
            return;
        }
        self.push_undo();
        self.snapshot
            .project
            .sheets
            .remove(idx.min(self.snapshot.project.sheets.len() - 1));
        self.snapshot.worksheet.sheet_names.retain(|s| s != &name);
        self.sheet_cache.remove(&name);
        let next_idx = idx.min(self.snapshot.project.sheets.len() - 1);
        self.snapshot.project.active_sheet = next_idx;
        let next_name = self.snapshot.project.sheets[next_idx].name.clone();
        let next_book = self.snapshot.project.sheets[next_idx].book.clone();
        self.snapshot.worksheet = self
            .sheet_cache
            .get(&next_name)
            .cloned()
            .unwrap_or_else(|| self.synthesize_sheet(&next_name));
        if !next_book.trim().is_empty() {
            self.snapshot.worksheet.book = next_book;
        }
        self.refresh_selected_column_props();
        self.mark_dirty();
        self.status_message = Some(format!("Deleted worksheet {name}"));
        cx.notify();
    }

    pub(crate) fn rename_selected(&mut self, new_name: &str, cx: &mut Context<Self>) {
        let mut new_name_owned = new_name.trim().to_string();
        if new_name_owned.is_empty() {
            self.notify_error("Name cannot be empty", cx);
            return;
        }
        let old = self.explorer_selected_name.clone();
        let kind = self.explorer_selected_kind.clone();
        if kind == "script" && old.ends_with(".py") && !new_name_owned.ends_with(".py") {
            new_name_owned.push_str(".py");
        }
        let new_name = new_name_owned.as_str();
        if self.bridge.is_some() {
            let result = match kind.as_str() {
                "sheet" => {
                    let old_sheet = self.snapshot.worksheet.sheet.clone();
                    let target = if old.is_empty() {
                        old_sheet.clone()
                    } else {
                        old.clone()
                    };
                    let target_book = self
                        .snapshot
                        .project
                        .sheets
                        .iter()
                        .find(|s| s.name == target)
                        .map(|s| s.book.clone())
                        .filter(|b| !b.trim().is_empty())
                        .unwrap_or_else(|| self.snapshot.worksheet.book.clone());
                    self.rpc(
                        "worksheet.rename",
                        json!({
                            "sheet": format!("{}/{}", target_book, target),
                            "new_name": new_name,
                        }),
                    )
                }
                "workbook" => self.rpc(
                    "workbook.rename",
                    json!({"workbook": old, "new_name": new_name}),
                ),
                "graph" => self.rpc("graph.rename", json!({"graph": old, "new_name": new_name})),
                "script" => {
                    let folder = expand_home(self.snapshot.console.script_folder.trim());
                    if !folder.is_empty() {
                        let old_path = std::path::Path::new(&folder).join(&old);
                        let new_path = std::path::Path::new(&folder).join(new_name);
                        if old_path.is_file()
                            && old_path != new_path
                            && let Err(err) = std::fs::rename(&old_path, &new_path)
                        {
                            self.notify_error(format!("Rename script failed: {err}"), cx);
                            return;
                        }
                    }
                    Ok(json!({}))
                }
                _ => Ok(json!({})),
            };
            if let Err(err) = result {
                self.notify_error(format!("Rename failed: {err}"), cx);
                return;
            }
        }
        self.push_undo();
        match kind.as_str() {
            "sheet" => {
                let active_sheet = self.snapshot.worksheet.sheet.clone();
                let target = if old.is_empty() {
                    active_sheet.clone()
                } else {
                    old.clone()
                };
                let renamed_active = target == active_sheet;
                for s in self.snapshot.project.sheets.iter_mut() {
                    if s.name == target || (renamed_active && s.name == active_sheet) {
                        s.name = new_name.to_string();
                    }
                }
                for n in self.snapshot.worksheet.sheet_names.iter_mut() {
                    if *n == target || (renamed_active && *n == active_sheet) {
                        *n = new_name.to_string();
                    }
                }
                let cache_key = if renamed_active {
                    active_sheet.clone()
                } else {
                    target.clone()
                };
                if let Some(cached) = self.sheet_cache.remove(&cache_key) {
                    self.sheet_cache.insert(new_name.to_string(), cached);
                }
                if renamed_active {
                    self.snapshot.worksheet.sheet = new_name.to_string();
                }
                self.snapshot.explorer.object.title = new_name.to_string();
                self.explorer_selected_name = new_name.to_string();
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "sheet" && row.label == target {
                        row.label = new_name.to_string();
                    }
                }
                self.snapshot.explorer.selected_footer = format!("Object selected · {new_name}");
            }
            "workbook" => {
                let old_book = self.snapshot.worksheet.book.clone();
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "workbook" && row.label == old {
                        row.label = new_name.to_string();
                    }
                }
                if self.snapshot.worksheet.book == old || self.snapshot.worksheet.book == old_book {
                    self.snapshot.worksheet.book = new_name.to_string();
                }
                self.explorer_selected_name = new_name.to_string();
                self.snapshot.explorer.object.title = new_name.to_string();
            }
            "graph" => {
                let fig_idx = self
                    .snapshot
                    .project
                    .graphs
                    .iter()
                    .position(|g| g.name == old)
                    .or_else(|| self.figures.iter().position(|f| f.name == old))
                    .unwrap_or(self.active_tab)
                    .min(self.figures.len().saturating_sub(1));
                if let Some(fig) = self.figures.get_mut(fig_idx) {
                    fig.name = new_name.to_string();
                    fig.title = new_name.to_string();
                }
                for g in self.snapshot.project.graphs.iter_mut() {
                    if g.name == old {
                        g.name = new_name.to_string();
                    }
                }
                self.explorer_selected_name = new_name.to_string();
                self.snapshot.explorer.object.title = new_name.to_string();
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "graph" && row.label == old {
                        row.label = new_name.to_string();
                    }
                }
                if !self.mutate(
                    "graph.apply",
                    json!({ "fields": { "title": new_name } }),
                    "Rename graph",
                    cx,
                ) {
                    return;
                }
            }
            "script" => {
                for card in self.snapshot.console.scripts.iter_mut() {
                    if card.name == old {
                        card.name = new_name.to_string();
                    }
                }
                for row in self.snapshot.explorer.tree.iter_mut() {
                    if row.kind == "script" && row.label == old {
                        row.label = new_name.to_string();
                    }
                }
                self.snapshot.explorer.object.title = new_name.to_string();
                self.explorer_selected_name = new_name.to_string();
            }
            _ => {
                self.snapshot.explorer.object.title = new_name.to_string();
                self.explorer_selected_name = new_name.to_string();
            }
        }
        self.mark_dirty();
        self.status_message = Some(format!("Renamed {old} → {new_name}"));
        cx.notify();
    }

    pub(crate) fn duplicate_selected(&mut self, cx: &mut Context<Self>) {
        let kind = self.explorer_selected_kind.clone();
        if matches!(kind.as_str(), "workbook" | "project" | "group") {
            self.notify_error("Duplicating this object type is not supported", cx);
            return;
        }
        self.push_undo();
        match kind.as_str() {
            "graph" => {
                let selected = self.explorer_selected_name.clone();
                let idx = self
                    .snapshot
                    .project
                    .graphs
                    .iter()
                    .position(|g| g.name == selected)
                    .or_else(|| self.figures.iter().position(|f| f.name == selected))
                    .unwrap_or(self.active_tab)
                    .min(self.figures.len().saturating_sub(1));
                let old_name = self
                    .figures
                    .get(idx)
                    .map(|f| f.name.clone())
                    .unwrap_or_else(|| self.active_figure().name.clone());
                let mut new_name = format!("{} copy", old_name);
                if self.bridge.is_some() {
                    match self.rpc("graph.duplicate", json!({"graph": old_name})) {
                        Ok(result) => {
                            if let Some(name) = result.get("graph").and_then(Value::as_str) {
                                new_name = name.to_string();
                            }
                        }
                        Err(err) => {
                            self.notify_error(format!("Duplicate graph failed: {err}"), cx);
                            return;
                        }
                    }
                }
                let source = self
                    .figures
                    .get(idx)
                    .cloned()
                    .unwrap_or_else(|| self.active_figure().clone());
                let mut copy = source;
                copy.name = new_name.clone();
                copy.title = new_name.clone();
                copy.id = format!("graph-{}", self.figures.len() + 1);
                self.figures.push(copy);
                self.active_tab = self.figures.len() - 1;
                self.explorer_selected_kind = "graph".into();
                self.explorer_selected_name = new_name.clone();
                self.sync_figures();
                self.status_message = Some(format!("Duplicated graph → {new_name}"));
            }
            "script" => {
                let idx = self
                    .snapshot
                    .console
                    .scripts
                    .iter()
                    .position(|s| s.name == self.explorer_selected_name)
                    .or(self.selected_script)
                    .unwrap_or(0);
                if let Some(card) = self.snapshot.console.scripts.get(idx).cloned() {
                    let mut copy_name = format!("{} copy", card.name);
                    if card.name.ends_with(".py") && !copy_name.ends_with(".py") {
                        copy_name.push_str(".py");
                    }
                    let folder = expand_home(self.snapshot.console.script_folder.trim());
                    if !folder.is_empty() {
                        let old_path = std::path::Path::new(&folder).join(&card.name);
                        let new_path = std::path::Path::new(&folder).join(&copy_name);
                        if old_path.is_file()
                            && let Err(err) = std::fs::copy(&old_path, &new_path)
                        {
                            self.notify_error(format!("Duplicate script failed: {err}"), cx);
                            return;
                        }
                    }
                    let mut copy = card.clone();
                    copy.name = copy_name;
                    copy.active = false;
                    self.snapshot.console.scripts.push(copy);
                    if self.bridge.is_some() {
                        self.refresh_snapshot_from_bridge(cx);
                        self.status_message = Some("Duplicated script".into());
                        cx.notify();
                        return;
                    }
                    self.status_message = Some("Duplicated script".into());
                }
            }
            _ => {
                let current_name = self.snapshot.worksheet.sheet.clone();
                let target_name = if !self.explorer_selected_name.trim().is_empty() {
                    self.explorer_selected_name.clone()
                } else {
                    current_name.clone()
                };
                let target_book = self
                    .snapshot
                    .project
                    .sheets
                    .iter()
                    .find(|s| s.name == target_name)
                    .map(|s| s.book.clone())
                    .filter(|b| !b.trim().is_empty())
                    .unwrap_or_else(|| self.snapshot.worksheet.book.clone());
                let mut copy_sheet = format!("{} copy", target_name);
                if self.bridge.is_some() {
                    match self.rpc(
                        "worksheet.duplicate",
                        json!({"sheet": format!("{target_book}/{target_name}")}),
                    ) {
                        Ok(result) => {
                            if let Some(name) = result.get("name").and_then(Value::as_str) {
                                copy_sheet = name.to_string();
                            }
                            self.refresh_snapshot_from_bridge(cx);
                            if let Some(idx) = self
                                .snapshot
                                .project
                                .sheets
                                .iter()
                                .position(|s| s.name == copy_sheet)
                            {
                                self.switch_sheet(idx, cx);
                            }
                            self.mark_dirty();
                            self.status_message =
                                Some(format!("Duplicated worksheet → {copy_sheet}"));
                            cx.notify();
                            return;
                        }
                        Err(err) => {
                            self.notify_error(format!("Duplicate sheet failed: {err}"), cx);
                            return;
                        }
                    }
                }
                let ws = if target_name == current_name {
                    self.snapshot.worksheet.clone()
                } else {
                    self.sheet_cache
                        .get(&target_name)
                        .cloned()
                        .unwrap_or_else(|| self.synthesize_sheet(&target_name))
                };
                let ws_clone = {
                    let mut w = ws.clone();
                    w.book = target_book.clone();
                    w.sheet = copy_sheet.clone();
                    w
                };
                self.snapshot.project.sheets.push(gm_bridge::SheetRef {
                    book: target_book,
                    name: copy_sheet.clone(),
                    rows: ws_clone.total_rows,
                    cols: ws_clone.columns.len() as u32,
                });
                if !self.snapshot.worksheet.sheet_names.contains(&copy_sheet) {
                    self.snapshot.worksheet.sheet_names.push(copy_sheet.clone());
                }
                self.sheet_cache.insert(copy_sheet.clone(), ws_clone);
                let idx = self.snapshot.project.sheets.len() - 1;
                self.switch_sheet(idx, cx);
                self.status_message = Some(format!("Duplicated worksheet → {copy_sheet}"));
            }
        }
        self.mark_dirty();
        cx.notify();
    }

    pub(crate) fn delete_selected_object(&mut self, cx: &mut Context<Self>) {
        let kind = self.explorer_selected_kind.clone();
        let selected = self.explorer_selected_name.clone();
        match kind.as_str() {
            "graph" => {
                if self.figures.is_empty() {
                    self.notify_error("No graph to delete", cx);
                    return;
                }
                let idx = self
                    .snapshot
                    .project
                    .graphs
                    .iter()
                    .position(|g| g.name == selected)
                    .or_else(|| self.figures.iter().position(|f| f.name == selected))
                    .unwrap_or(self.active_tab.min(self.figures.len() - 1))
                    .min(self.figures.len() - 1);
                self.push_undo();
                let name = self.figures[idx].name.clone();
                if !self.mutate(
                    "graph.remove",
                    json!({"index": idx, "name": name}),
                    "Delete graph",
                    cx,
                ) {
                    return;
                }
                self.figures.remove(idx);
                if self.figures.is_empty() {
                    self.active_tab = 0;
                    self.selected_plot = None;
                    self.selected_annotation = false;
                    self.annotation_editing = None;
                    self.active_panel = 0;
                    self.snapshot.figure = self.empty_figure.clone();
                    self.snapshot.figures.clear();
                    self.snapshot.project.graphs.clear();
                    self.snapshot.project.active_graph = 0;
                    self.explorer_selected_kind = "sheet".into();
                    self.explorer_selected_name = self.snapshot.worksheet.sheet.clone();
                } else {
                    self.active_tab = idx.min(self.figures.len() - 1);
                    self.sync_figures();
                    let next_name = self.active_figure().name.clone();
                    self.explorer_selected_kind = "graph".into();
                    self.explorer_selected_name = next_name;
                }
                self.refresh_explorer_object();
                self.mark_dirty();
                self.status_message = Some(format!("Deleted graph {name}"));
            }
            "script" => {
                self.push_undo();
                if self.bridge.is_some() {
                    if let Err(err) = self.rpc("console.script.delete", json!({"name": selected})) {
                        self.notify_error(format!("Delete script failed: {err}"), cx);
                        return;
                    }
                    self.refresh_snapshot_from_bridge(cx);
                    self.selected_script = None;
                    self.status_message = Some(format!("Deleted script {selected}"));
                    cx.notify();
                    return;
                }
                self.snapshot.console.scripts.retain(|s| s.name != selected);
                self.snapshot
                    .explorer
                    .tree
                    .retain(|r| !(r.kind == "script" && r.label == selected));
                if self.selected_script.unwrap_or(0) >= self.snapshot.console.scripts.len() {
                    self.selected_script = None;
                }
                self.status_message = Some(format!("Deleted script {selected}"));
            }
            "workbook" => {
                self.push_undo();
                if self.bridge.is_some() {
                    if let Err(err) = self.rpc("workbook.remove", json!({"workbook": selected})) {
                        self.notify_error(format!("Delete workbook failed: {err}"), cx);
                        return;
                    }
                    self.refresh_snapshot_from_bridge(cx);
                }
                self.status_message = Some(format!("Deleted workbook {selected}"));
            }
            "sheet" => self.delete_sheet_named(&selected, cx),
            "project" | "group" => {
                self.notify_error(
                    "Select a graph, worksheet, script or workbook to delete",
                    cx,
                );
                return;
            }
            _ => self.delete_active_sheet(cx),
        }
        cx.notify();
    }

    pub(crate) fn switch_graph(&mut self, index: usize, cx: &mut Context<Self>) {
        if index < self.figures.len() {
            self.active_tab = index;
            self.workspace = Workspace::Figure;
            self.open_menu = None;
            self.zoom = 100;
            self.pan = (0.0, 0.0);
            self.dragging = None;
            self.pan_drag = None;
            self.selected_plot = None;
            self.selected_annotation = false;
            self.annotation_editing = None;
            self.reset_page_view();
            self.show_welcome = false;
            self.sync_figures();
            if let Some(graph) = self.snapshot.project.graphs.get(index).cloned() {
                self.view_sync("session.set_active_graph", json!({ "graph": graph.name }));
            }
            cx.notify();
        }
    }

    #[allow(clippy::field_reassign_with_default)]
    pub(crate) fn blank_figure(&self, idx: usize, graph_name: &str) -> Figure {
        let mut fig = Figure::default();
        fig.id = format!("graph-{}", idx + 1);
        fig.name = graph_name.to_string();
        fig.title = String::new();
        fig.subtitle = String::new();
        fig.graph_type = "simple".into();
        fig.layout_rows = 1;
        fig.layout_cols = 1;
        fig.panel_gap_x = 12.0;
        fig.panel_gap_y = 12.0;
        fig.y_delta = 0.0;
        fig.stack_offset = 1.2;
        fig.y_mode = "absolute".into();
        fig.journal = "Default".into();
        fig.paper_label = "Light · 100 × 75 mm".into();
        fig.width_mm = 100.0;
        fig.height_mm = 75.0;
        fig.dpi = 300;
        fig.x_label = "X".into();
        fig.y_label = "Y".into();
        fig.x_scale = "Linear".into();
        fig.y_scale = "Linear".into();
        fig.x_range = [0.0, 10.0];
        fig.y_range = [-1.0, 1.0];
        fig.show_title = false;
        fig.show_subtitle = false;
        fig.show_legend = true;
        fig.legend_border = true;
        fig.legend_x = 486.0;
        fig.legend_y = 88.0;
        fig.legend_bg_opacity = self.prefs.legend_bg_opacity;
        fig.show_minor_ticks = true;
        fig.show_x_axis = true;
        fig.show_y_axis = true;
        fig.tick_direction = "out".into();
        fig.axis_style = "l".into();
        fig.axis_color = String::new();
        fig.axis_width = 1.4;
        fig.layer_name = "Layer 1".into();
        fig.layer_count = 1;
        fig.annotation = gm_bridge::Annotation {
            text: String::new(),
            x: 5.0,
            y: 0.5,
            size: 11.0,
            bold: false,
            leader: false,
            color: "18222F".into(),
            leader_x: 5.0,
            leader_y: 0.5,
            panel: 0,
            background: String::new(),
            wrap: true,
            align: "left".into(),
        };
        fig
    }

    pub(crate) fn new_graph(&mut self, cx: &mut Context<Self>) {
        self.push_undo();
        let idx = self.figures.len();
        let graph_name = format!("Graph {}", idx + 1);
        let mut fig = self.blank_figure(idx, &graph_name);
        // Pre-populate with the first numeric X/Y pair from the worksheet,
        // like Python's make_default_graph.
        let ws = self.snapshot.worksheet.clone();
        let x_idx = ws.columns.iter().position(|c| c.role == "X").unwrap_or(0);
        let y_idx = ws
            .columns
            .iter()
            .enumerate()
            .find(|(i, c)| *i != x_idx && c.role != "X" && c.role != "-")
            .map(|(i, _)| i);
        let mut plot_added = false;
        if let Some(y_idx) = y_idx {
            let points: Vec<[f64; 2]> = ws
                .rows
                .iter()
                .filter_map(|r| {
                    let x = r.cells.get(x_idx)?.trim().parse::<f64>().ok()?;
                    let y = r.cells.get(y_idx)?.trim().parse::<f64>().ok()?;
                    if x.is_finite() && y.is_finite() {
                        Some([x, y])
                    } else {
                        None
                    }
                })
                .collect();
            if points.len() >= 2 {
                let x_col = ws.columns.get(x_idx).cloned();
                let y_col = ws.columns.get(y_idx).cloned();
                let y_name = y_col
                    .as_ref()
                    .map(|c| c.name.clone())
                    .unwrap_or_else(|| "Y".into());
                let color = "0C8C93".to_string();
                fig.plots.push(Plot {
                    name: y_name.clone(),
                    style: format!("Line + symbols · {} pts", points.len()),
                    style_kind: "line+symbol".into(),
                    legend: y_name.clone(),
                    color: color.clone(),
                    symbol: "circle".into(),
                    points: points.clone(),
                    line_width: 2.0,
                    symbol_size: 7.0,
                    line_style: "solid".into(),
                    hidden: false,
                    fill: false,
                    panel: 0,
                    ..Plot::default()
                });
                fig.legend.push(gm_bridge::LegendEntry {
                    name: y_name.clone(),
                    color,
                    symbol: true,
                });
                fig.x_label = x_col
                    .as_ref()
                    .map(|c| c.name.clone())
                    .unwrap_or_else(|| "X".into());
                fig.y_label = y_col
                    .as_ref()
                    .map(|c| c.name.clone())
                    .unwrap_or_else(|| "Y".into());
                let xs: Vec<f64> = points.iter().map(|p| p[0]).collect();
                let ys: Vec<f64> = points.iter().map(|p| p[1]).collect();
                let xmin = xs.iter().cloned().fold(f64::MAX, f64::min);
                let xmax = xs.iter().cloned().fold(f64::MIN, f64::max);
                let ymin = ys.iter().cloned().fold(f64::MAX, f64::min);
                let ymax = ys.iter().cloned().fold(f64::MIN, f64::max);
                let pad = ((ymax - ymin) * 0.08).max(0.01);
                fig.x_range = [xmin, xmax.max(xmin + 1e-6)];
                fig.y_range = [ymin - pad, ymax + pad];
                plot_added = true;
            }
        }
        let graph_idx = self.figures.len();
        self.figures.push(fig);
        self.active_tab = graph_idx;
        self.sync_figures();
        let created = self.active_figure().clone();
        if !self.mutate(
            "graph.create",
            json!({
                "name": graph_name,
                "title": "",
                "graph_type": "simple",
                "x_label": created.x_label,
                "y_label": created.y_label,
            }),
            "Create graph",
            cx,
        ) {
            return;
        }
        if !self.mutate(
            "graph.apply",
            json!({"fields": {
                "title": created.title,
                "subtitle": created.subtitle,
                "journal": created.journal,
                "paper_label": created.paper_label,
                "width_mm": created.width_mm,
                "height_mm": created.height_mm,
                "dpi": created.dpi,
                "show_title": created.show_title,
                "show_subtitle": created.show_subtitle,
                "legend_border": created.legend_border,
                "legend_x": created.legend_x,
                "legend_y": created.legend_y,
                "legend_bg_opacity": created.legend_bg_opacity,
            }}),
            "Style new graph",
            cx,
        ) {
            return;
        }
        if plot_added {
            let x_name = self
                .snapshot
                .worksheet
                .columns
                .get(x_idx)
                .map(|c| c.name.clone())
                .unwrap_or_else(|| "X".into());
            let y_name = self
                .snapshot
                .worksheet
                .columns
                .get(y_idx.unwrap_or(1))
                .map(|c| c.name.clone())
                .unwrap_or_else(|| "Y".into());
            let sheet = format!(
                "{}/{}",
                self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
            );
            if !self.mutate(
                "graph.add_plot",
                json!({
                    "sheet": sheet,
                    "x": x_name,
                    "y": y_name,
                    "legend": y_name,
                    "x_label": x_name,
                    "y_label": y_name,
                    "style": "line+symbol",
                    "color": "0C8C93",
                    "symbol": "o",
                    "line_width": 2.0,
                    "symbol_size": 7.0,
                    "line_style": "solid",
                }),
                "Add default plot",
                cx,
            ) {
                return;
            }
        }
        self.switch_graph(idx, cx);
        self.show_welcome = false;
        self.mark_dirty();
        self.status_message = Some(format!("Created {graph_name}"));
        cx.notify();
    }

    pub(crate) fn close_graph(&mut self, index: usize, cx: &mut Context<Self>) {
        if self.figures.is_empty() {
            self.modal = None;
            return;
        }
        self.push_undo();
        let idx = index.min(self.figures.len() - 1);
        let name = self
            .figures
            .get(idx)
            .map(|f| f.name.clone())
            .unwrap_or_default();
        if !self.mutate(
            "graph.remove",
            json!({"index": idx, "name": name}),
            "Close graph",
            cx,
        ) {
            return;
        }
        let removed = self.figures.remove(idx);
        let name = removed.name.clone();
        if self.figures.is_empty() {
            self.active_tab = 0;
        } else {
            self.active_tab = idx.min(self.figures.len() - 1);
        }
        self.selected_plot = None;
        self.selected_annotation = false;
        self.annotation_editing = None;
        self.editing = None;
        self.sync_figures();
        self.mark_dirty();
        self.modal = None;
        self.status_message = Some(format!("Closed graph {name}"));
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Inline editing
    // ------------------------------------------------------------------
    pub(crate) fn start_edit(
        &mut self,
        target: EditTarget,
        text: String,
        numeric: bool,
        mono: bool,
    ) {
        if self.editing.as_ref().map(|e| &e.target) != Some(&target) {
            self.editing = None;
        }
        self.editing = Some(InlineEdit {
            target,
            original: text.clone(),
            text,
            numeric,
            mono,
        });
        self.annotation_editing = None;
    }

    pub(crate) fn begin_edit_target(&mut self, target: EditTarget) {
        match &target {
            EditTarget::FigureTitle => {
                self.start_edit(target, self.active_figure().title.clone(), false, false)
            }
            EditTarget::FigureSubtitle => {
                self.start_edit(target, self.active_figure().subtitle.clone(), false, false)
            }
            EditTarget::FigureXLabel => {
                self.start_edit(target, self.active_figure().x_label.clone(), false, false)
            }
            EditTarget::FigureYLabel => {
                self.start_edit(target, self.active_figure().y_label.clone(), false, false)
            }
            EditTarget::PanelXLabel(idx) => {
                let text = self
                    .active_figure()
                    .panels
                    .get(*idx)
                    .map(|p| p.x_label.clone())
                    .unwrap_or_else(|| self.active_figure().x_label.clone());
                self.start_edit(target, text, false, false)
            }
            EditTarget::PanelYLabel(idx) => {
                let text = self
                    .active_figure()
                    .panels
                    .get(*idx)
                    .map(|p| p.y_label.clone())
                    .unwrap_or_else(|| self.active_figure().y_label.clone());
                self.start_edit(target, text, false, false)
            }
            EditTarget::PanelY2Label(idx) => {
                let text = self
                    .active_figure()
                    .panels
                    .get(*idx)
                    .map(|p| p.y2_label.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, false)
            }
            EditTarget::PanelTitle(idx) => {
                let text = self
                    .active_figure()
                    .panels
                    .get(*idx)
                    .map(|p| p.title.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, false)
            }
            EditTarget::PanelSubtitle(idx) => {
                let text = self
                    .active_figure()
                    .panels
                    .get(*idx)
                    .map(|p| p.subtitle.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, false)
            }
            EditTarget::FigureXMin => self.start_edit(
                target,
                format!("{}", self.active_figure().x_range[0]),
                true,
                true,
            ),
            EditTarget::FigureXMax => self.start_edit(
                target,
                format!("{}", self.active_figure().x_range[1]),
                true,
                true,
            ),
            EditTarget::FigureYMin => self.start_edit(
                target,
                format!("{}", self.active_figure().y_range[0]),
                true,
                true,
            ),
            EditTarget::FigureYMax => self.start_edit(
                target,
                format!("{}", self.active_figure().y_range[1]),
                true,
                true,
            ),
            EditTarget::FigureLayoutRows => self.start_edit(
                target,
                self.active_figure().layout_rows.max(1).to_string(),
                true,
                true,
            ),
            EditTarget::FigureLayoutCols => self.start_edit(
                target,
                self.active_figure().layout_cols.max(1).to_string(),
                true,
                true,
            ),
            EditTarget::FigurePanelGapX => self.start_edit(
                target,
                format!("{}", self.active_figure().panel_gap_x),
                true,
                true,
            ),
            EditTarget::FigurePanelGapY => self.start_edit(
                target,
                format!("{}", self.active_figure().panel_gap_y),
                true,
                true,
            ),
            EditTarget::FigureYDelta => self.start_edit(
                target,
                format!("{}", self.active_figure().y_delta),
                true,
                true,
            ),
            EditTarget::FigureStackOffset => self.start_edit(
                target,
                format!("{}", self.active_figure().stack_offset),
                true,
                true,
            ),
            EditTarget::LayerYMode(idx) => {
                let fig = self.active_figure();
                let current = fig
                    .layer_y_modes
                    .get(*idx)
                    .filter(|m| !m.trim().is_empty())
                    .cloned()
                    .or_else(|| {
                        fig.panels
                            .get(*idx)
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
                let next = if current.eq_ignore_ascii_case("normalized") {
                    "absolute"
                } else {
                    "normalized"
                };
                let idx = *idx;
                let mode = next.to_string();
                {
                    let fig = self.active_figure_mut();
                    while fig.layer_y_modes.len() <= idx {
                        fig.layer_y_modes.push("absolute".into());
                    }
                    fig.layer_y_modes[idx] = mode.clone();
                    if let Some(panel) = fig.panels.get_mut(idx) {
                        panel.y_mode = mode.clone();
                    }
                    if idx == 0 || fig.layer_y_modes.len() == 1 {
                        fig.y_mode = mode.clone();
                    }
                }
                if !self.mutate_silent(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"y_mode": mode}}),
                    "Change layer Y mode",
                ) {
                    return;
                }
                self.mark_dirty();
                self.status_message = Some(format!("Layer {} Y mode → {mode}", idx + 1));
            }
            EditTarget::AnnotationSize => self.start_edit(
                target,
                format!("{}", self.active_figure().annotation.size),
                true,
                true,
            ),
            EditTarget::AnnotationColor => self.start_edit(
                target,
                self.active_figure().annotation.color.clone(),
                false,
                true,
            ),
            EditTarget::AxisWidth => self.start_edit(
                target,
                format!("{}", self.active_figure().axis_width),
                true,
                true,
            ),
            EditTarget::RefLineValue(i) => {
                let text = self
                    .active_figure()
                    .reflines
                    .get(*i)
                    .map(|r| format!("{}", r.value))
                    .unwrap_or_default();
                self.start_edit(target, text, true, true);
            }
            EditTarget::RefLineLabel(i) => {
                let text = self
                    .active_figure()
                    .reflines
                    .get(*i)
                    .map(|r| r.label.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, false);
            }
            EditTarget::PlotLegend(i) => {
                let text = self
                    .active_figure()
                    .plots
                    .get(*i)
                    .map(|p| p.legend.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, false);
            }
            EditTarget::PlotColor(i) => {
                let text = self
                    .active_figure()
                    .plots
                    .get(*i)
                    .map(|p| p.color.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, false, true);
            }
            EditTarget::ExportWidth => {
                self.start_edit(target, self.snapshot.export.width_mm.clone(), true, true)
            }
            EditTarget::ExportHeight => {
                self.start_edit(target, self.snapshot.export.height_mm.clone(), true, true)
            }
            EditTarget::ExportResolution => {
                self.start_edit(target, self.snapshot.export.resolution.clone(), true, true)
            }
            EditTarget::ExportSaveTo => {
                self.start_edit(target, self.snapshot.export.save_to.clone(), false, true)
            }
            EditTarget::WorksheetFormula => self.start_edit(
                target,
                self.snapshot.worksheet.formula_text.clone(),
                false,
                true,
            ),
            EditTarget::WorksheetCell(row, col) => {
                let text = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter()
                    .find(|r| r.index == *row)
                    .and_then(|r| r.cells.get(*col as usize))
                    .cloned()
                    .unwrap_or_default();
                self.start_edit(target, text, false, true);
            }
            EditTarget::ColumnName => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.name.clone(),
                false,
                false,
            ),
            EditTarget::ColumnUnits => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.units.clone(),
                false,
                false,
            ),
            EditTarget::ColumnDecimals => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.decimals.clone(),
                true,
                true,
            ),
            EditTarget::ColumnComment => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.comment.clone(),
                false,
                false,
            ),
            EditTarget::FillStart => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.fill_start.clone(),
                true,
                true,
            ),
            EditTarget::FillStop => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.fill_stop.clone(),
                true,
                true,
            ),
            EditTarget::FillStep => self.start_edit(
                target,
                self.snapshot.worksheet.column_props.fill_step.clone(),
                true,
                true,
            ),
            EditTarget::AnalysisParam(i) => {
                let text = self
                    .snapshot
                    .analysis
                    .form
                    .get(*i)
                    .map(|f| f.value.clone())
                    .unwrap_or_default();
                self.start_edit(target, text, true, true);
            }
            EditTarget::AnalysisSelect(i) => {
                let field = self.snapshot.analysis.form.get(*i).cloned();
                if let Some(field) = field {
                    self.cycle_analysis_select(*i, &field);
                }
            }
            EditTarget::ConsoleInput => {
                self.start_edit(target, self.snapshot.console.input.clone(), false, true)
            }
            EditTarget::ExplorerFilter => {
                self.start_edit(target, self.explorer_filter.clone(), false, false)
            }
            EditTarget::TimelineFilter => {
                self.start_edit(target, self.timeline_filter.clone(), false, false)
            }
            EditTarget::ConsoleFilter => {
                self.start_edit(target, self.console_filter.clone(), false, false)
            }
        }
    }

    pub(crate) fn cycle_analysis_select_pub(&mut self, idx: usize, field: &gm_bridge::FormItem) {
        self.cycle_analysis_select(idx, field);
    }

    fn cycle_analysis_select(&mut self, idx: usize, field: &gm_bridge::FormItem) {
        let numeric_options = |app: &GraphMatrixApp| -> Vec<String> {
            app.snapshot
                .worksheet
                .columns
                .iter()
                .filter(|c| c.kind != "Text")
                .map(|c| format!("{} · {}", c.name, c.units))
                .collect()
        };
        let field_name =
            |value: &str| -> String { value.split('·').next().unwrap_or("").trim().to_string() };
        let options: Vec<String> = match field.label.as_str() {
            "Sheet" => self
                .analysis_sheet_targets()
                .iter()
                .map(|(b, s)| format!("{b} / {s}"))
                .collect(),
            "X column" => numeric_options(self),
            "Y column" => {
                let x_name = self
                    .snapshot
                    .analysis
                    .form
                    .iter()
                    .find(|f| f.label == "X column")
                    .map(|f| field_name(&f.value))
                    .unwrap_or_default();
                numeric_options(self)
                    .into_iter()
                    .filter(|opt| field_name(opt) != x_name)
                    .collect()
            }
            "Z column" => numeric_options(self),
            "Detect" if self.analysis_tool == "deconv" => {
                vec!["Gaussian".into(), "Lorentzian".into()]
            }
            "Detect" => vec![
                "Prominence & width".into(),
                "Gaussian".into(),
                "Lorentzian".into(),
                "pseudo-Voigt".into(),
            ],
            "Baseline" => vec![
                "None".into(),
                "SNIP · 32 pts".into(),
                "Linear".into(),
                "Polynomial · 3".into(),
            ],
            "Smoothing" => vec![
                "None".into(),
                "Savitzky–Golay (11, 3)".into(),
                "Moving average · 5".into(),
            ],
            "Model" if self.analysis_tool == "surface_fit" => {
                vec!["Gaussian + plane".into()]
            }
            "Model" => crate::actions::NLS_MODELS
                .iter()
                .map(|s| s.to_string())
                .collect(),
            "Loss" => vec![
                "linear".into(),
                "soft_l1".into(),
                "huber".into(),
                "cauchy".into(),
                "arctan".into(),
            ],
            "Fit" => vec!["Ordinary least squares".into(), "Through origin".into()],
            "Summary" => vec![
                "Full statistics".into(),
                "Summary table".into(),
                "Basic".into(),
            ],
            "Bins" => vec![
                "Sturges".into(),
                "Scott".into(),
                "Freedman–Diaconis".into(),
                "Manual / bin count".into(),
            ],
            "Window" => vec!["Selected range".into(), "Full range".into()],
            "Test" => vec!["One-way ANOVA".into(), "Two-sample t-test".into()],
            "Scope" => vec![
                "All sheets".into(),
                "Active sheet".into(),
                "Current workbook".into(),
            ],
            "Method" if self.analysis_tool == "correlate" => {
                vec!["Pearson".into(), "Spearman".into()]
            }
            "Method" if matches!(self.analysis_tool.as_str(), "smooth" | "signals") => {
                crate::actions::SIGNAL_OPERATIONS
                    .iter()
                    .map(|s| s.to_string())
                    .collect()
            }
            "Method" => vec!["Default".into()],
            _ => vec![field.value.clone()],
        };
        if options.is_empty() {
            return;
        }
        let next = match options.iter().position(|o| o == &field.value).or_else(|| {
            options
                .iter()
                .position(|o| o.eq_ignore_ascii_case(field.value.trim()))
        }) {
            Some(current) => options[(current + 1) % options.len()].clone(),
            None => options[0].clone(),
        };
        if let Some(item) = self.snapshot.analysis.form.get_mut(idx) {
            item.value = next.clone();
        }
        // Keep Y distinct from X when the X selector changes.
        if field.label == "X column" {
            let x_name = field_name(&next);
            let y_name = self
                .snapshot
                .analysis
                .form
                .iter()
                .find(|f| f.label == "Y column")
                .map(|f| field_name(&f.value))
                .unwrap_or_default();
            if y_name == x_name {
                let replacement = numeric_options(self)
                    .into_iter()
                    .find(|opt| field_name(opt) != x_name);
                if let (Some(replacement), Some(y_item)) = (
                    replacement,
                    self.snapshot
                        .analysis
                        .form
                        .iter_mut()
                        .find(|f| f.label == "Y column"),
                ) {
                    y_item.value = replacement;
                }
            }
        }
        self.status_message = Some(format!("{} → {}", field.label, next));
    }

    pub(crate) fn set_edit_text(&mut self, text: String) {
        let need_undo = self
            .editing
            .as_ref()
            .map(|e| {
                e.text == e.original
                    && text != e.original
                    && !matches!(e.target, EditTarget::WorksheetFormula)
            })
            .unwrap_or(false);
        if need_undo {
            self.push_undo();
        }
        if let Some(edit) = self.editing.as_mut() {
            edit.text = text;
        }
        self.apply_edit_preview();
    }

    fn update_fill_preview(&mut self) {
        let props = &self.snapshot.worksheet.column_props;
        let rows = self.snapshot.worksheet.rows.len().max(1);
        let preview = format!(
            "Linear ramp · {} values · preview {} → {} step {}",
            rows, props.fill_start, props.fill_stop, props.fill_step
        );
        self.snapshot.worksheet.column_props.fill_preview = preview;
    }

    fn apply_edit_preview(&mut self) {
        let Some(edit) = self.editing.clone() else {
            return;
        };
        let text = edit.text.clone();
        match edit.target {
            EditTarget::FigureTitle => {
                let fig = self.active_figure_mut();
                fig.show_title = !text.trim().is_empty();
                fig.title = text;
            }
            EditTarget::FigureSubtitle => {
                let fig = self.active_figure_mut();
                fig.show_subtitle = !text.trim().is_empty();
                fig.subtitle = text;
            }
            EditTarget::FigureXLabel => {
                let fig = self.active_figure_mut();
                fig.x_label = text.clone();
                for panel in &mut fig.panels {
                    panel.x_label = text.clone();
                }
            }
            EditTarget::FigureYLabel => {
                let fig = self.active_figure_mut();
                fig.y_label = text.clone();
                for panel in &mut fig.panels {
                    panel.y_label = text.clone();
                }
            }
            EditTarget::PanelXLabel(idx) => {
                let fig = self.active_figure_mut();
                while fig.panels.len() <= idx {
                    fig.panels.push(gm_bridge::FigurePanel::default());
                }
                fig.panels[idx].x_label = text.clone();
                if fig.panels.len() == 1 {
                    fig.x_label = text;
                }
            }
            EditTarget::PanelYLabel(idx) => {
                let fig = self.active_figure_mut();
                while fig.panels.len() <= idx {
                    fig.panels.push(gm_bridge::FigurePanel::default());
                }
                fig.panels[idx].y_label = text.clone();
                if fig.panels.len() == 1 {
                    fig.y_label = text;
                }
            }
            EditTarget::PanelY2Label(idx) => {
                let fig = self.active_figure_mut();
                while fig.panels.len() <= idx {
                    fig.panels.push(gm_bridge::FigurePanel::default());
                }
                fig.panels[idx].y2_label = text.clone();
                if fig.panels.len() == 1 {
                    fig.y2_label = text;
                }
            }
            EditTarget::PanelTitle(idx) => {
                let fig = self.active_figure_mut();
                while fig.panels.len() <= idx {
                    fig.panels.push(gm_bridge::FigurePanel::default());
                }
                fig.panels[idx].title = text;
            }
            EditTarget::PanelSubtitle(idx) => {
                let fig = self.active_figure_mut();
                while fig.panels.len() <= idx {
                    fig.panels.push(gm_bridge::FigurePanel::default());
                }
                fig.panels[idx].subtitle = text;
            }
            EditTarget::FigureXMin => {
                if let Ok(v) = text.parse::<f64>() {
                    let fig = self.active_figure_mut();
                    fig.x_range[0] = v;
                    for panel in &mut fig.panels {
                        panel.x_range[0] = v;
                    }
                }
            }
            EditTarget::FigureXMax => {
                if let Ok(v) = text.parse::<f64>() {
                    let fig = self.active_figure_mut();
                    fig.x_range[1] = v;
                    for panel in &mut fig.panels {
                        panel.x_range[1] = v;
                    }
                }
            }
            EditTarget::FigureYMin => {
                if let Ok(v) = text.parse::<f64>() {
                    let fig = self.active_figure_mut();
                    fig.y_range[0] = v;
                    for panel in &mut fig.panels {
                        panel.y_range[0] = v;
                    }
                }
            }
            EditTarget::FigureYMax => {
                if let Ok(v) = text.parse::<f64>() {
                    let fig = self.active_figure_mut();
                    fig.y_range[1] = v;
                    for panel in &mut fig.panels {
                        panel.y_range[1] = v;
                    }
                }
            }
            EditTarget::FigureLayoutRows => {
                if let Ok(v) = text.trim().parse::<u32>() {
                    self.active_figure_mut().layout_rows = v.clamp(1, 32);
                }
            }
            EditTarget::FigureLayoutCols => {
                if let Ok(v) = text.trim().parse::<u32>() {
                    self.active_figure_mut().layout_cols = v.clamp(1, 32);
                }
            }
            EditTarget::FigurePanelGapX => {
                if let Ok(v) = text.trim().parse::<f64>()
                    && v.is_finite()
                {
                    self.active_figure_mut().panel_gap_x = v.clamp(0.0, 50.0);
                }
            }
            EditTarget::FigurePanelGapY => {
                if let Ok(v) = text.trim().parse::<f64>()
                    && v.is_finite()
                {
                    self.active_figure_mut().panel_gap_y = v.clamp(0.0, 50.0);
                }
            }
            EditTarget::FigureYDelta => {
                if let Ok(v) = text.trim().parse::<f64>()
                    && v.is_finite()
                {
                    self.active_figure_mut().y_delta = v;
                }
            }
            EditTarget::FigureStackOffset => {
                if let Ok(v) = text.trim().parse::<f64>()
                    && v.is_finite()
                    && v > 0.0
                {
                    self.active_figure_mut().stack_offset = v.clamp(0.01, 100.0);
                }
            }
            EditTarget::LayerYMode(_) => {}
            EditTarget::AnnotationSize => {
                if let Ok(v) = text.parse::<f64>() {
                    self.active_figure_mut().annotation.size = v;
                }
            }
            EditTarget::AnnotationColor => {
                let hex = text.trim_start_matches('#');
                if hex.len() == 6 && hex.chars().all(|c| c.is_ascii_hexdigit()) {
                    self.active_figure_mut().annotation.color = hex.to_uppercase();
                }
            }
            EditTarget::AxisWidth => {
                if let Ok(v) = text.trim().parse::<f64>()
                    && v.is_finite()
                    && v > 0.0
                {
                    self.active_figure_mut().axis_width = v.clamp(0.2, 20.0);
                }
            }
            EditTarget::RefLineValue(i) => {
                if let Ok(v) = text.parse::<f64>()
                    && let Some(line) = self.active_figure_mut().reflines.get_mut(i)
                {
                    line.value = v;
                }
            }
            EditTarget::RefLineLabel(i) => {
                if let Some(line) = self.active_figure_mut().reflines.get_mut(i) {
                    line.label = text;
                }
            }
            EditTarget::PlotLegend(i) => {
                let fig = self.active_figure_mut();
                if let Some(p) = fig.plots.get_mut(i) {
                    p.legend = text.clone();
                    p.name = text.clone();
                }
                if let Some(entry) = fig.legend.get_mut(i) {
                    entry.name = text;
                }
            }
            EditTarget::PlotColor(i) => {
                let hex = text.trim_start_matches('#');
                if hex.len() == 6
                    && hex.chars().all(|c| c.is_ascii_hexdigit())
                    && let Some(p) = self.active_figure_mut().plots.get_mut(i)
                {
                    p.color = hex.to_uppercase();
                }
            }
            EditTarget::ExportWidth => {
                self.snapshot.export.width_mm = text;
                self.sync_export_aspect_height();
            }
            EditTarget::ExportHeight => self.snapshot.export.height_mm = text,
            EditTarget::ExportResolution => self.snapshot.export.resolution = text,
            EditTarget::ExportSaveTo => self.snapshot.export.save_to = text,
            EditTarget::WorksheetFormula => self.snapshot.worksheet.formula_text = text,
            EditTarget::WorksheetCell(row, col) => {
                if let Some(r) = self
                    .snapshot
                    .worksheet
                    .rows
                    .iter_mut()
                    .find(|r| r.index == row)
                {
                    while r.cells.len() <= col as usize {
                        r.cells.push(String::new());
                    }
                    r.cells[col as usize] = text.clone();
                }
                self.snapshot.worksheet.formula_value = text;
            }
            EditTarget::ColumnName => {
                self.snapshot.worksheet.column_props.name = text;
            }
            EditTarget::ColumnUnits => {
                self.snapshot.worksheet.column_props.units = text;
            }
            EditTarget::ColumnDecimals => {
                self.snapshot.worksheet.column_props.decimals = text;
            }
            EditTarget::ColumnComment => {
                self.snapshot.worksheet.column_props.comment = text;
            }
            EditTarget::FillStart => {
                self.snapshot.worksheet.column_props.fill_start = text;
                self.update_fill_preview();
            }
            EditTarget::FillStop => {
                self.snapshot.worksheet.column_props.fill_stop = text;
                self.update_fill_preview();
            }
            EditTarget::FillStep => {
                self.snapshot.worksheet.column_props.fill_step = text;
                self.update_fill_preview();
            }
            EditTarget::AnalysisParam(i) => {
                if let Some(item) = self.snapshot.analysis.form.get_mut(i) {
                    item.value = text;
                }
            }
            EditTarget::AnalysisSelect(_) => {}
            EditTarget::ConsoleInput => {
                self.snapshot.console.input = text;
                self.update_console_suggestions();
            }
            EditTarget::ExplorerFilter => {
                self.explorer_filter = text;
            }
            EditTarget::TimelineFilter => {
                self.timeline_filter = text;
            }
            EditTarget::ConsoleFilter => {
                self.console_filter = text;
            }
        }
    }

    pub(crate) fn commit_edit(&mut self, edit: InlineEdit, cx: &mut Context<Self>) {
        let layout_target = matches!(
            edit.target,
            EditTarget::FigureLayoutRows
                | EditTarget::FigureLayoutCols
                | EditTarget::FigurePanelGapX
                | EditTarget::FigurePanelGapY
                | EditTarget::FigureYDelta
                | EditTarget::FigureStackOffset
                | EditTarget::LayerYMode(_)
        );
        match &edit.target {
            EditTarget::FigureTitle
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"title": edit.text, "show_title": !edit.text.trim().is_empty()}}),
                    "Edit figure title",
                    cx,
                ) => {
                    return;
                }
            EditTarget::FigureSubtitle
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {"subtitle": edit.text, "show_subtitle": !edit.text.trim().is_empty()}}),
                    "Edit figure subtitle",
                    cx,
                ) => {
                    return;
                }
            EditTarget::PlotLegend(i) => {
                let (layer, within) = self.plot_bridge_index(*i);
                if !self.mutate(
                    "graph.update_plot",
                    json!({"layer": layer, "index": within, "legend": edit.text}),
                    "Edit plot legend",
                    cx,
                ) {
                    return;
                }
            }
            EditTarget::PlotColor(i) => {
                let (layer, within) = self.plot_bridge_index(*i);
                if !self.mutate(
                    "graph.update_plot",
                    json!({"layer": layer, "index": within, "color": edit.text}),
                    "Edit plot color",
                    cx,
                ) {
                    return;
                }
            }
            EditTarget::FigureXLabel
                if !self.mutate("graph.apply", json!({"fields": {"x_label": edit.text}}), "Edit X label", cx) => {
                    return;
                }
            EditTarget::FigureYLabel
                if !self.mutate("graph.apply", json!({"fields": {"y_label": edit.text}}), "Edit Y label", cx) => {
                    return;
                }
            EditTarget::PanelXLabel(idx)
                if !self.mutate(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"x_label": edit.text}}),
                    "Edit panel X label",
                    cx,
                ) => {
                    return;
                }
            EditTarget::PanelYLabel(idx)
                if !self.mutate(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"y_label": edit.text}}),
                    "Edit panel Y label",
                    cx,
                ) => {
                    return;
                }
            EditTarget::PanelY2Label(idx)
                if !self.mutate(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"y2_label": edit.text}}),
                    "Edit panel Y2 label",
                    cx,
                ) => {
                    return;
                }
            EditTarget::PanelTitle(idx)
                if !self.mutate(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"title": edit.text}}),
                    "Edit panel title",
                    cx,
                ) => {
                    return;
                }
            EditTarget::PanelSubtitle(idx)
                if !self.mutate(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"subtitle": edit.text}}),
                    "Edit panel subtitle",
                    cx,
                ) => {
                    return;
                }
            EditTarget::FigureXMin | EditTarget::FigureXMax | EditTarget::FigureYMin | EditTarget::FigureYMax => {
                let fields = match edit.target {
                    EditTarget::FigureXMin => json!({"x_min": edit.text.parse::<f64>().unwrap_or(0.0)}),
                    EditTarget::FigureXMax => json!({"x_max": edit.text.parse::<f64>().unwrap_or(10.0)}),
                    EditTarget::FigureYMin => json!({"y_min": edit.text.parse::<f64>().unwrap_or(-1.0)}),
                    _ => json!({"y_max": edit.text.parse::<f64>().unwrap_or(1.0)}),
                };
                if !self.mutate("graph.apply", json!({ "fields": fields }), "Edit axis range", cx) {
                    return;
                }
            }
            EditTarget::FigureLayoutRows | EditTarget::FigureLayoutCols => {
                let parsed = edit.text.trim().parse::<u32>();
                let Ok(raw) = parsed else {
                    if let Ok(original) = edit.original.trim().parse::<u32>() {
                        let fig = self.active_figure_mut();
                        if matches!(edit.target, EditTarget::FigureLayoutRows) {
                            fig.layout_rows = original.clamp(1, 32);
                        } else {
                            fig.layout_cols = original.clamp(1, 32);
                        }
                    }
                    self.notify_error("Grid rows/columns must be a whole number (1–32)", cx);
                    self.editing = None;
                    return;
                };
                let value = raw.clamp(1, 32);
                let (rows, cols) = {
                    let fig = self.active_figure_mut();
                    if matches!(edit.target, EditTarget::FigureLayoutRows) {
                        fig.layout_rows = value;
                    } else {
                        fig.layout_cols = value;
                    }
                    (fig.layout_rows, fig.layout_cols)
                };
                if !self.mutate(
                    "graph.apply",
                    json!({"fields": {
                        "layout_rows": rows,
                        "layout_cols": cols,
                    }}),
                    "Edit grid layout",
                    cx,
                ) {
                    if let Ok(original) = edit.original.trim().parse::<u32>() {
                        let fig = self.active_figure_mut();
                        if matches!(edit.target, EditTarget::FigureLayoutRows) {
                            fig.layout_rows = original.clamp(1, 32);
                        } else {
                            fig.layout_cols = original.clamp(1, 32);
                        }
                    }
                    return;
                }
                self.status_message = Some(format!("Grid layout → {rows} × {cols}"));
            }
            EditTarget::FigurePanelGapX | EditTarget::FigurePanelGapY => {
                let parsed = edit.text.trim().parse::<f64>();
                let Some(raw) = parsed.ok().filter(|v| v.is_finite()) else {
                    if let Ok(original) = edit.original.trim().parse::<f64>() {
                        let fig = self.active_figure_mut();
                        if matches!(edit.target, EditTarget::FigurePanelGapX) {
                            fig.panel_gap_x = original.clamp(0.0, 50.0);
                        } else {
                            fig.panel_gap_y = original.clamp(0.0, 50.0);
                        }
                    }
                    self.notify_error("Panel gap must be a number between 0 and 50", cx);
                    self.editing = None;
                    return;
                };
                let value = raw.clamp(0.0, 50.0);
                let key = if matches!(edit.target, EditTarget::FigurePanelGapX) {
                    "panel_gap_x"
                } else {
                    "panel_gap_y"
                };
                {
                    let fig = self.active_figure_mut();
                    if key == "panel_gap_x" {
                        fig.panel_gap_x = value;
                    } else {
                        fig.panel_gap_y = value;
                    }
                }
                if !self.mutate("graph.apply", json!({"fields": {key: value}}), "Edit panel gap", cx) {
                    return;
                }
                self.status_message = Some(format!("{} → {value:.1}%", if key == "panel_gap_x" { "Panel gap X" } else { "Panel gap Y" }));
            }
            EditTarget::FigureYDelta => {
                let parsed = edit.text.trim().parse::<f64>();
                let Some(value) = parsed.ok().filter(|v| v.is_finite()) else {
                    if let Ok(original) = edit.original.trim().parse::<f64>() {
                        self.active_figure_mut().y_delta = original;
                    }
                    self.notify_error("Stack y delta must be a finite number", cx);
                    self.editing = None;
                    return;
                };
                self.active_figure_mut().y_delta = value;
                if !self.mutate("graph.apply", json!({"fields": {"y_delta": value}}), "Edit stack offset", cx) {
                    return;
                }
                self.status_message = Some(format!("Stack y delta → {value}"));
            }
            EditTarget::FigureStackOffset => {
                let parsed = edit.text.trim().parse::<f64>();
                let Some(value) = parsed.ok().filter(|v| v.is_finite() && *v > 0.0) else {
                    if let Ok(original) = edit.original.trim().parse::<f64>()
                        && original.is_finite() && original > 0.0 {
                            self.active_figure_mut().stack_offset = original.clamp(0.01, 100.0);
                        }
                    self.notify_error("Stack pitch must be a positive number", cx);
                    self.editing = None;
                    return;
                };
                let value = value.clamp(0.01, 100.0);
                self.active_figure_mut().stack_offset = value;
                if !self.mutate("graph.apply", json!({"fields": {"stack_offset": value}}), "Edit stack pitch", cx) {
                    return;
                }
                self.status_message = Some(format!("Stack pitch → {value}"));
            }
            EditTarget::LayerYMode(idx) => {
                let mode = match edit.text.trim().to_ascii_lowercase().as_str() {
                    "normalized" => "normalized",
                    "absolute" => "absolute",
                    _ => {
                        self.notify_error("Y mode must be absolute or normalized", cx);
                        self.editing = None;
                        return;
                    }
                };
                let idx = *idx;
                {
                    let fig = self.active_figure_mut();
                    while fig.layer_y_modes.len() <= idx {
                        fig.layer_y_modes.push("absolute".into());
                    }
                    fig.layer_y_modes[idx] = mode.into();
                    if let Some(panel) = fig.panels.get_mut(idx) {
                        panel.y_mode = mode.into();
                    }
                    if idx == 0 || fig.layer_y_modes.len() == 1 {
                        fig.y_mode = mode.into();
                    }
                }
                if !self.mutate(
                    "graph.apply",
                    json!({"layer": idx, "fields": {"y_mode": mode}}),
                    "Edit layer Y mode",
                    cx,
                ) {
                    return;
                }
                self.status_message = Some(format!("Layer {} Y mode → {mode}", idx + 1));
            }
            EditTarget::WorksheetCell(row, col) => {
                let cell = format!(
                    "{}{}",
                    column_letter_pub(*col as usize),
                    row
                );
                let sheet = format!("{}/{}", self.snapshot.worksheet.book, self.snapshot.worksheet.sheet);
                if !self.mutate(
                    "worksheet.set_cells",
                    json!({
                        "a1": cell,
                        "values": [[edit.text.clone()]],
                        "sheet": sheet
                    }),
                    "Edit cell",
                    cx,
                ) {
                    return;
                }
                self.snapshot.worksheet.formula_value = edit.text.clone();
                self.snapshot.worksheet.formula_text = edit.text.clone();
                self.worksheet_recompute_counts();
                self.refresh_sheet_cache();
            }
            EditTarget::WorksheetFormula => {
                let text = edit.text.clone();
                self.worksheet_apply_cell_formula(&text, cx);
                return;
            }
            EditTarget::ColumnName
            | EditTarget::ColumnUnits
            | EditTarget::ColumnDecimals
            | EditTarget::ColumnComment => {
                let field = match edit.target {
                    EditTarget::ColumnName => "name",
                    EditTarget::ColumnUnits => "units",
                    EditTarget::ColumnDecimals => "decimals",
                    _ => "comment",
                };
                self.worksheet_apply_column_field(field, &edit.text, cx);
                return;
            }
            EditTarget::RefLineValue(i) | EditTarget::RefLineLabel(i) => {
                if let Some(line) = self.active_figure().reflines.get(*i).cloned()
                    && !self.mutate(
                        "graph.update_refline",
                        json!({
                            "index": i,
                            "axis": line.axis,
                            "value": line.value,
                            "label": line.label,
                        }),
                        "Edit reference line",
                        cx,
                    )
                {
                    return;
                }
            }
            EditTarget::ExportWidth
            | EditTarget::ExportHeight
            | EditTarget::ExportResolution
            | EditTarget::ExportSaveTo => {
                let label = match edit.target {
                    EditTarget::ExportWidth => "Export width",
                    EditTarget::ExportHeight => "Export height",
                    EditTarget::ExportResolution => "Export resolution",
                    _ => "Export path",
                };
                self.status_message = Some(format!("{label} → {}", edit.text));
            }
            EditTarget::AnnotationSize | EditTarget::AnnotationColor => {
                self.sync_annotation_to_bridge();
                self.status_message = Some(format!("Annotation updated → {}", edit.text));
            }
            EditTarget::AxisWidth => {
                match edit.text.trim().parse::<f64>() {
                    Ok(v) if v.is_finite() && v > 0.0 => {
                        let width = v.clamp(0.2, 20.0);
                        self.active_figure_mut().axis_width = width;
                        if !self.mutate(
                            "graph.apply",
                            json!({"fields": {"axis_width": width}}),
                            "Edit axis thickness",
                            cx,
                        ) {
                            return;
                        }
                        self.mark_dirty();
                        self.status_message = Some(format!("Axis thickness → {width:.2}"));
                    }
                    _ => {
                        if let Ok(original) = edit.original.trim().parse::<f64>() {
                            self.active_figure_mut().axis_width = original;
                        }
                        self.status_message =
                            Some("Axis thickness must be a positive number".into());
                    }
                }
            }
            EditTarget::FillStart | EditTarget::FillStop | EditTarget::FillStep => {
                let props = &self.snapshot.worksheet.column_props;
                self.status_message = Some(format!(
                    "Fill {} · start {} · stop {} · step {}",
                    match edit.target {
                        EditTarget::FillStart => "start",
                        EditTarget::FillStop => "stop",
                        _ => "step",
                    },
                    props.fill_start,
                    props.fill_stop,
                    props.fill_step
                ));
            }
            EditTarget::ConsoleInput => {
                self.snapshot.console.input = edit.text.clone();
                self.update_console_suggestions();
            }
            EditTarget::AnalysisParam(i) => {
                if edit.numeric && edit.text.trim().parse::<f64>().is_err() {
                    if let Some(field) = self.snapshot.analysis.form.get_mut(*i) {
                        field.value = edit.original.clone();
                    }
                } else if let Some(field) = self.snapshot.analysis.form.get_mut(*i) {
                    field.value = edit.text.clone();
                }
            }
            _ => {}
        }
        self.mark_dirty();
        if layout_target && self.bridge.is_some() {
            let status = self.status_message.clone();
            if self.refresh_snapshot_from_bridge(cx) {
                self.status_message = status;
            }
        }
    }

    pub(crate) fn cancel_edit(&mut self) {
        let Some(edit) = self.editing.take() else {
            return;
        };
        let original = edit.original.clone();
        self.editing = Some(InlineEdit {
            text: original.clone(),
            ..edit
        });
        self.apply_edit_preview();
        self.editing = None;
    }

    pub(crate) fn update_console_suggestions(&mut self) {
        let input = self.snapshot.console.input.clone();
        self.snapshot.console.cursor_line = input.lines().count().max(1) as u32;
        self.snapshot.console.cursor_col = input
            .rsplit('\n')
            .next()
            .map(|line| line.chars().count())
            .unwrap_or(0) as u32;
        let prefix = input
            .split(|c: char| !c.is_alphanumeric() && c != '.' && c != '_')
            .next_back()
            .unwrap_or("")
            .to_string();
        let candidates = [
            "api.analyze(",
            "api.add_columns(",
            "api.plot(",
            "api.annotate(",
            "api.export(",
            "api.export_graph(",
            "api.export_sheet(",
            "api.export_bundle(",
            "np.array(",
            "np.linspace(",
            "np.mean(",
            "np.std(",
            "np.sin(",
        ];
        let suggestions: Vec<gm_bridge::Suggestion> = candidates
            .iter()
            .filter(|c| c.starts_with(&prefix))
            .map(|c| gm_bridge::Suggestion {
                name: (*c).to_string(),
                kind: "method".into(),
            })
            .collect();
        self.snapshot.console.suggestions = suggestions;
    }
}

fn substitute_formula_refs(
    expr: &str,
    columns: &std::collections::HashMap<String, f64>,
) -> Result<String, String> {
    let chars: Vec<char> = expr.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < chars.len() {
        let ch = chars[i];
        if ch.is_ascii_alphabetic() || ch == '_' {
            let start = i;
            i += 1;
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '_') {
                i += 1;
            }
            let word: String = chars[start..i].iter().collect();
            let next_non_space = chars[i..].iter().find(|c| !c.is_whitespace()).copied();
            let is_function = next_non_space == Some('(');
            if is_function {
                let lower = word.to_ascii_lowercase();
                if !matches!(
                    lower.as_str(),
                    "exp" | "sin" | "cos" | "tan" | "sqrt" | "log" | "ln" | "log10" | "abs"
                ) {
                    return Err(format!("unknown function: {word}"));
                }
                out.push_str(&word);
                continue;
            }
            let upper = word.to_ascii_uppercase();
            if let Some(value) = columns.get(&upper) {
                out.push_str(&format!("({value})"));
                continue;
            }
            // Include a trailing row number in the same token (A12).
            let letters: String = word
                .chars()
                .take_while(|c| c.is_ascii_alphabetic())
                .collect();
            if letters.len() < word.len()
                && let Some(value) = columns.get(&letters.to_ascii_uppercase())
            {
                out.push_str(&format!("({value})"));
                continue;
            }
            if upper == "PI" {
                out.push_str(&std::f64::consts::PI.to_string());
                continue;
            }
            if upper == "E" {
                out.push_str(&std::f64::consts::E.to_string());
                continue;
            }
            return Err(format!("unknown name: {word}"));
        }
        out.push(ch);
        i += 1;
    }
    Ok(out)
}

fn eval_expr(expr: &str) -> Option<f64> {
    // Replace function calls with rough math by tokenising recursively.
    // Supported: + - * / ^, parentheses, exp/log/sin/cos/sqrt/abs, numbers.
    let s: String = expr.chars().filter(|c| !c.is_whitespace()).collect();
    let mut parser = ExprParser {
        s: s.as_bytes(),
        pos: 0,
    };
    let v = parser.parse_add()?;
    if parser.pos == parser.s.len() {
        Some(v)
    } else {
        None
    }
}

struct ExprParser<'a> {
    s: &'a [u8],
    pos: usize,
}

impl<'a> ExprParser<'a> {
    fn peek(&self) -> Option<u8> {
        self.s.get(self.pos).copied()
    }
    fn consume(&mut self, ch: u8) -> bool {
        if self.peek() == Some(ch) {
            self.pos += 1;
            true
        } else {
            false
        }
    }
    fn parse_add(&mut self) -> Option<f64> {
        let mut value = self.parse_mul()?;
        loop {
            if self.consume(b'+') {
                value += self.parse_mul()?;
            } else if self.consume(b'-') {
                value -= self.parse_mul()?;
            } else {
                break;
            }
        }
        Some(value)
    }
    fn parse_mul(&mut self) -> Option<f64> {
        let mut value = self.parse_pow()?;
        loop {
            if self.consume(b'*') {
                value *= self.parse_pow()?;
            } else if self.consume(b'/') {
                let rhs = self.parse_pow()?;
                if rhs == 0.0 {
                    return None;
                }
                value /= rhs;
            } else {
                break;
            }
        }
        Some(value)
    }
    fn parse_pow(&mut self) -> Option<f64> {
        let base = self.parse_unary()?;
        let is_pow = if self.consume(b'^') {
            true
        } else {
            let save = self.pos;
            if self.consume(b'*') && self.consume(b'*') {
                true
            } else {
                self.pos = save;
                false
            }
        };
        if is_pow {
            let exponent = self.parse_pow()?;
            Some(base.powf(exponent))
        } else {
            Some(base)
        }
    }
    fn parse_unary(&mut self) -> Option<f64> {
        if self.consume(b'-') {
            Some(-self.parse_unary()?)
        } else if self.consume(b'+') {
            self.parse_unary()
        } else {
            self.parse_primary()
        }
    }
    fn parse_primary(&mut self) -> Option<f64> {
        if self.consume(b'(') {
            let v = self.parse_add()?;
            if !self.consume(b')') {
                return None;
            }
            return Some(v);
        }
        if self
            .peek()
            .map(|b| b.is_ascii_alphabetic())
            .unwrap_or(false)
        {
            let start = self.pos;
            while self
                .peek()
                .map(|b| b.is_ascii_alphabetic())
                .unwrap_or(false)
            {
                self.pos += 1;
            }
            let name = std::str::from_utf8(&self.s[start..self.pos]).ok()?;
            if !self.consume(b'(') {
                return None;
            }
            let arg = self.parse_add()?;
            if !self.consume(b')') {
                return None;
            }
            return Some(match name {
                "exp" => arg.exp(),
                "sin" => arg.sin(),
                "cos" => arg.cos(),
                "tan" => arg.tan(),
                "sqrt" => arg.sqrt(),
                "log" | "ln" => arg.ln(),
                "log10" => arg.log10(),
                "abs" => arg.abs(),
                "pi" => std::f64::consts::PI,
                _ => return None,
            });
        }
        let start = self.pos;
        while self
            .peek()
            .map(|b| b.is_ascii_digit() || b == b'.')
            .unwrap_or(false)
        {
            self.pos += 1;
        }
        if start == self.pos {
            return None;
        }
        std::str::from_utf8(&self.s[start..self.pos])
            .ok()?
            .parse::<f64>()
            .ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formula_evaluator_handles_columns_and_functions() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("A".to_string(), 2.0);
        let expr = substitute_formula_refs("0.5*exp(-0.25*A12)+sin(2*A)", &cols).unwrap();
        let value = eval_expr(&expr).expect("formula evaluates");
        let expected = 0.5 * (-0.5_f64).exp() + (4.0_f64).sin();
        assert!((value - expected).abs() < 1e-6);
    }

    #[test]
    fn formula_evaluator_does_not_replace_function_names() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("SIN".to_string(), 3.0);
        cols.insert("A".to_string(), 2.0);
        let expr = substitute_formula_refs("sin(A)", &cols).unwrap();
        assert!(expr.contains("sin("));
    }

    #[test]
    fn formula_resolves_column_names_and_rejects_unknown() {
        let mut cols = std::collections::HashMap::new();
        cols.insert("Y1".to_string(), 3.0);
        cols.insert("A".to_string(), 3.0);
        let by_name = substitute_formula_refs("Y1^2", &cols).unwrap();
        assert_eq!(eval_expr(&by_name), Some(9.0));
        let by_letter = substitute_formula_refs("A^2", &cols).unwrap();
        assert_eq!(eval_expr(&by_letter), Some(9.0));
        assert!(substitute_formula_refs("Z^2", &cols).is_err());
    }

    #[test]
    fn hex_colors_normalise_for_the_picker() {
        assert_eq!(normalize_hex_color("#0c8c93"), Some("0C8C93".into()));
        assert_eq!(normalize_hex_color(" 0C8C93 "), Some("0C8C93".into()));
        assert_eq!(normalize_hex_color("#abc"), Some("AABBCC".into()));
        assert_eq!(normalize_hex_color("#12345"), None);
        assert_eq!(normalize_hex_color("#GGGGGG"), None);
    }

    #[test]
    fn preferences_start_with_ten_empty_color_slots() {
        let prefs = crate::Preferences::default();
        assert_eq!(prefs.color_slots.len(), 10);
        assert!(prefs.color_slots.iter().all(|slot| slot.is_empty()));
    }

    #[test]
    fn palette_filters_commands_case_insensitively() {
        let items = palette_items();
        let matches: Vec<_> = items
            .iter()
            .filter(|i| i.label.to_lowercase().contains("export"))
            .collect();
        assert!(matches.len() >= 2);
    }

    #[test]
    fn column_letters_cover_single_and_extra_columns() {
        assert_eq!(column_letter_pub(0), "A");
        assert_eq!(column_letter_pub(25), "Z");
        assert_eq!(column_letter_pub(26), "Z");
    }
}

pub(crate) fn ensure_project_extension(path: &str) -> String {
    let trimmed = path.trim();
    if trimmed.is_empty() {
        return trimmed.to_string();
    }
    if std::path::Path::new(trimmed).extension().is_none() {
        format!("{trimmed}.rsproj")
    } else {
        trimmed.to_string()
    }
}

#[cfg(test)]
mod save_dialog_tests {
    use super::ensure_project_extension;

    #[test]
    fn appends_rsproj_when_missing() {
        assert_eq!(ensure_project_extension("/tmp/chart"), "/tmp/chart.rsproj");
        assert_eq!(
            ensure_project_extension("/tmp/chart.rsproj"),
            "/tmp/chart.rsproj"
        );
        assert_eq!(ensure_project_extension("  "), "");
    }
}

#[cfg(test)]
mod refresh_rate_tests {
    use super::{parse_refresh_rate, refresh_rate_label};

    #[test]
    fn refresh_rate_options_roundtrip() {
        assert_eq!(parse_refresh_rate("Native"), 0);
        assert_eq!(parse_refresh_rate("30"), 30);
        assert_eq!(parse_refresh_rate("60"), 60);
        assert_eq!(parse_refresh_rate("90"), 90);
        assert_eq!(parse_refresh_rate("144"), 0);
        assert_eq!(refresh_rate_label(0), "Native");
        assert_eq!(refresh_rate_label(60), "60");
    }
}

#[cfg(test)]
mod reliability_tests {
    use super::*;

    #[test]
    fn stale_snapshot_revision_is_rejected() {
        assert!(snapshot_is_stale(10, 9));
        assert!(!snapshot_is_stale(10, 10));
        assert!(!snapshot_is_stale(10, 11));
    }

    #[test]
    fn disconnect_errors_are_classified() {
        for message in [
            "bridge sidecar disconnected",
            "bridge sidecar closed its stdout (EOF)",
            "bridge sidecar exited (signal: 9)",
            "bridge request `graph.apply` timed out after 15s",
            "write bridge request: broken pipe",
        ] {
            assert!(bridge_error_is_disconnect(message), "{message}");
        }
        assert!(!bridge_error_is_disconnect(
            "stale revision: base 4, current 5"
        ));
        assert!(!bridge_error_is_disconnect(
            "graph.apply requires non-empty 'fields'"
        ));
    }

    #[test]
    fn project_mutation_methods_are_known() {
        for method in [
            "project.open",
            "project.save",
            "editor.undo",
            "editor.redo",
            "graph.apply",
            "graph.update_plot",
            "worksheet.set_cells",
            "worksheet.row_col_op",
            "analysis.add_columns",
            "versions.restore",
            "import.run",
        ] {
            assert!(rpc_method_is_project_mutation(method), "{method}");
        }
        for method in [
            "snapshot.full",
            "timeline.state",
            "console.interrupt",
            "prefs.get",
            "history.log",
        ] {
            assert!(!rpc_method_is_project_mutation(method), "{method}");
        }
    }
}
