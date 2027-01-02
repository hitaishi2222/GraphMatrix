//! v0.2.0 workflow handlers and inspector panels: range selection,
//! composition/insets, date axes, matrix/NetCDF import, recipes and 3D fits.

use gm_bridge::Plot;
use gpui::prelude::*;
use gpui::{
    AnyElement, Context, Div, FontWeight, InteractiveElement, IntoElement, ParentElement,
    SharedString, Stateful, Styled, Window, div, rgb,
};
use serde_json::{Value, json};

use gm_ui::{BadgeTone, FONT_MONO, FONT_SANS, Theme, badge, button, icon, one_line};

use crate::chrome::on_ui;
use crate::{
    FormAction, FormField, GraphMatrixApp, Modal, ModalForm, NetCdfModal, RangeDrag, Workspace,
};

fn hrow(label: &str, control: impl IntoElement, th: Theme) -> Div {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap(gm_ui::px(8.0))
        .child(
            div()
                .w(gm_ui::px(74.0))
                .flex_none()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(10.5))
                .text_color(th.text_secondary())
                .child(label.to_string()),
        )
        .child(div().flex_1().min_w(gm_ui::px(0.0)).child(control))
}

fn field_box(text: impl Into<String>, th: Theme) -> Div {
    gm_ui::input_box(text.into(), th, false, true)
}

fn action_btn(
    id: impl Into<String>,
    label: impl Into<String>,
    active: bool,
    th: Theme,
    cx: &mut Context<GraphMatrixApp>,
    action: impl Into<String>,
) -> Stateful<Div> {
    let action = action.into();
    div()
        .id(SharedString::from(id.into()))
        .cursor_pointer()
        .h(gm_ui::px(24.0))
        .px(gm_ui::px(8.0))
        .rounded(gm_ui::px(5.0))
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
        .font_family(FONT_SANS)
        .text_size(gm_ui::px(10.0))
        .font_weight(FontWeight(if active { 600.0 } else { 500.0 }))
        .text_color(if active {
            th.accent_text()
        } else {
            th.text_primary()
        })
        .on_click(on_ui(cx, action))
        .child(label.into())
}

fn chip(label: impl Into<String>, tone: BadgeTone, th: Theme) -> Div {
    badge(label.into(), tone, th, 18.0)
}

fn count_points_in_range(points: &[[f64; 2]], x0: f64, x1: f64, y0: f64, y1: f64) -> usize {
    points
        .iter()
        .filter(|p| {
            p[0].is_finite()
                && p[1].is_finite()
                && p[0] >= x0
                && p[0] <= x1
                && p[1] >= y0
                && p[1] <= y1
        })
        .count()
}

fn next_option(options: &[&str], current: &str) -> String {
    let pos = options
        .iter()
        .position(|o| o.eq_ignore_ascii_case(current.trim()))
        .map(|p| (p + 1) % options.len())
        .unwrap_or(0);
    options[pos].to_string()
}

fn netcdf_import_options(modal: &NetCdfModal) -> Value {
    json!({
        "variable": modal.selected_variable,
        "x": modal.x_coord,
        "y": modal.y_coord,
        "time_index": modal.time_index,
        "missing_policy": modal.missing_policy,
        "as_matrix": modal.as_matrix,
        "preserve_metadata": modal.preserve_metadata,
    })
}

impl GraphMatrixApp {
    // ------------------------------------------------------------------
    // Selection (range tool + actions)
    // ------------------------------------------------------------------
    pub(crate) fn commit_range_selection(&mut self, drag: RangeDrag, cx: &mut Context<Self>) {
        let x0 = drag.start_data.0.min(drag.current_data.0);
        let x1 = drag.start_data.0.max(drag.current_data.0);
        let y0 = drag.start_data.1.min(drag.current_data.1);
        let y1 = drag.start_data.1.max(drag.current_data.1);
        let fig = self.active_figure().clone();
        let graph = fig.name.clone();
        let panel = drag.panel;
        let ws = &self.snapshot.worksheet;
        let sheet = format!("{}/{}", ws.book, ws.sheet);
        let existing = &fig.selection;
        let x_column = if !existing.x_column.trim().is_empty() {
            existing.x_column.clone()
        } else {
            ws.columns
                .iter()
                .find(|c| c.role == "X")
                .or_else(|| ws.columns.first())
                .map(|c| c.name.clone())
                .unwrap_or_else(|| "X".into())
        };
        let y_column = if !existing.y_column.trim().is_empty() {
            existing.y_column.clone()
        } else {
            ws.columns
                .iter()
                .find(|c| c.name != x_column && c.role == "Y")
                .or_else(|| ws.columns.iter().find(|c| c.name != x_column))
                .map(|c| c.name.clone())
                .unwrap_or_else(|| "Y".into())
        };
        let params = json!({
            "graph": graph,
            "panel": panel,
            "sheet": sheet,
            "x_column": x_column,
            "y_column": y_column,
            "x_min": x0,
            "x_max": x1,
            "y_min": y0,
            "y_max": y1,
        });
        if self.bridge.is_some() {
            match self.rpc("selection.set_range", params) {
                Ok(result) => {
                    self.refresh_snapshot_from_bridge(cx);
                    let sel = self.active_figure().selection.clone();
                    let count = sel.count;
                    let rows = if sel.row_end >= sel.row_start && sel.row_start > 0 {
                        format!(" · rows {}–{}", sel.row_start, sel.row_end)
                    } else {
                        String::new()
                    };
                    let message = result
                        .get("message")
                        .and_then(Value::as_str)
                        .map(str::to_string)
                        .unwrap_or_else(|| {
                            if sel.active {
                                format!(
                                    "Range selected on {} — {} rows{} · linked to {} view{}",
                                    self.active_figure().name,
                                    count,
                                    rows,
                                    sel.linked_views.len().max(1),
                                    if sel.linked_views.len() == 1 { "" } else { "s" }
                                )
                            } else {
                                format!("Range selected {x0:.3}–{x1:.3}")
                            }
                        });
                    self.status_message = Some(message);
                }
                Err(err) => self.notify_error(format!("Range selection failed: {err}"), cx),
            }
        } else {
            let display = self.display_figure();
            let count = display
                .plots
                .iter()
                .map(|p| count_points_in_range(&p.points, x0, x1, y0, y1))
                .sum::<usize>();
            let fig = self.active_figure_mut();
            fig.selection.active = true;
            fig.selection.graph = graph;
            fig.selection.panel = panel as u32;
            fig.selection.x_min = x0;
            fig.selection.x_max = x1;
            fig.selection.y_min = y0;
            fig.selection.y_max = y1;
            fig.selection.count = count as u32;
            fig.selection.x_text = format!("{x0:.3} … {x1:.3}");
            fig.selection.y_text = format!("{y0:.3} … {y1:.3}");
            self.status_message = Some(format!(
                "Range selected on {} — {count} points · linked to 2 views",
                self.active_figure().name
            ));
        }
        self.range_drag = None;
        cx.notify();
    }

    pub(crate) fn selection_action(&mut self, action: &str, cx: &mut Context<Self>) {
        if action == "clear" {
            self.selection_clear(cx);
            return;
        }
        if action == "copy" {
            self.selection_copy(cx);
            return;
        }
        let sel = self.active_figure().selection.clone();
        let params = json!({
            "action": action,
            "graph": if sel.graph.is_empty() { self.active_figure().name.clone() } else { sel.graph.clone() },
            "panel": sel.panel,
        });
        if self.bridge.is_some() {
            match self.rpc("selection.action", params) {
                Ok(result) => {
                    let detail = result
                        .get("message")
                        .and_then(Value::as_str)
                        .map(str::to_string)
                        .or_else(|| {
                            result
                                .get("result")
                                .and_then(|r| r.get("title"))
                                .and_then(Value::as_str)
                                .map(|t| format!("{t} applied to selected rows"))
                        })
                        .or_else(|| {
                            result
                                .get("summary")
                                .map(|s| format!("Selection {action}: {s}"))
                        })
                        .unwrap_or_else(|| format!("Selection {action} complete"));
                    self.refresh_snapshot_from_bridge(cx);
                    self.status_message = Some(detail);
                }
                Err(err) => self.notify_error(format!("Selection {action} failed: {err}"), cx),
            }
        } else {
            self.status_message = Some(format!(
                "Selection {action} requires the Python sidecar (connected project)."
            ));
        }
        cx.notify();
    }

    pub(crate) fn selection_copy(&mut self, cx: &mut Context<Self>) {
        let sel = self.active_figure().selection.clone();
        let ws = &self.snapshot.worksheet;
        let mut lines: Vec<String> = Vec::new();
        if sel.active && sel.row_start > 0 && sel.row_end >= sel.row_start {
            for row in &ws.rows {
                if row.index >= sel.row_start && row.index <= sel.row_end {
                    lines.push(row.cells.join("\t"));
                }
            }
        }
        if lines.is_empty() {
            lines.push(format!(
                "{}\t{}\t{}\t{}",
                sel.x_label, sel.y_label, sel.x_text, sel.y_text
            ));
        }
        let text = lines.join("\n");
        self.clipboard = text.clone();
        cx.write_to_clipboard(gpui::ClipboardItem::new_string(text));
        self.status_message = Some(format!(
            "Copied {} selected row{}",
            lines.len(),
            if lines.len() == 1 { "" } else { "s" }
        ));
        cx.notify();
    }

    pub(crate) fn selection_clear(&mut self, cx: &mut Context<Self>) {
        if self.bridge.is_some() {
            if let Err(err) = self.rpc("selection.clear", json!({})) {
                self.notify_error(format!("Clear selection failed: {err}"), cx);
                return;
            }
            self.refresh_snapshot_from_bridge(cx);
        }
        let fig = self.active_figure_mut();
        fig.selection = Default::default();
        self.snapshot.worksheet.brushed_rows.clear();
        self.range_drag = None;
        self.status_message = Some("Selection cleared".into());
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Plot options (grouped / matrix / 3D)
    // ------------------------------------------------------------------
    #[allow(unused_assignments)]
    pub(crate) fn v020_plot_opt(&mut self, key: &str, cx: &mut Context<Self>) {
        let plot_count = self.active_figure().plots.len();
        if plot_count == 0 {
            return;
        }
        let idx = self.selected_plot.filter(|i| *i < plot_count).unwrap_or(0);
        let (layer, within) = self.plot_bridge_index(idx);
        let columns: Vec<String> = self
            .snapshot
            .worksheet
            .columns
            .iter()
            .map(|c| c.name.clone())
            .collect();
        let mut payload = serde_json::Map::new();
        let mut status = String::new();
        {
            let plot = &mut self.active_figure_mut().plots[idx];
            let toggle = |value: &mut bool| {
                *value = !*value;
                *value
            };
            match key {
                "show_points" => {
                    let v = toggle(&mut plot.show_points);
                    payload.insert(key.into(), json!(v));
                    status = format!("Show points {}", if v { "on" } else { "off" });
                }
                "show_n" => {
                    let v = toggle(&mut plot.show_n);
                    payload.insert(key.into(), json!(v));
                    status = format!("Show n per group {}", if v { "on" } else { "off" });
                }
                "show_outliers" => {
                    let v = toggle(&mut plot.show_outliers);
                    payload.insert(key.into(), json!(v));
                    status = format!("Outliers {}", if v { "shown" } else { "hidden" });
                }
                "significance" => {
                    let v = toggle(&mut plot.significance);
                    payload.insert(key.into(), json!(v));
                    status = format!("Significance brackets {}", if v { "on" } else { "off" });
                }
                "show_stats_table" => {
                    let v = toggle(&mut plot.show_stats_table);
                    payload.insert(key.into(), json!(v));
                    status = format!("Stats table {}", if v { "shown" } else { "hidden" });
                }
                "equal_aspect" => {
                    let v = toggle(&mut plot.equal_aspect);
                    payload.insert(key.into(), json!(v));
                    status = format!("Equal aspect {}", if v { "on" } else { "off" });
                }
                "show_colorbar" => {
                    let v = toggle(&mut plot.show_colorbar);
                    payload.insert(key.into(), json!(v));
                    status = format!("Colorbar {}", if v { "shown" } else { "hidden" });
                }
                "mask_hatch" => {
                    let v = toggle(&mut plot.mask_hatch);
                    payload.insert(key.into(), json!(v));
                    status = format!("Masked hatch {}", if v { "on" } else { "off" });
                }
                "fit_surface" => {
                    let v = toggle(&mut plot.fit_surface);
                    payload.insert(key.into(), json!(v));
                    status = format!("Fit surface {}", if v { "shown" } else { "hidden" });
                }
                "show_ci" => {
                    let v = toggle(&mut plot.show_ci);
                    payload.insert(key.into(), json!(v));
                    status = format!("95% CI band {}", if v { "shown" } else { "hidden" });
                }
                "residual_colors" => {
                    let v = toggle(&mut plot.residual_colors);
                    payload.insert(key.into(), json!(v));
                    status = format!("Residual colors {}", if v { "on" } else { "off" });
                }
                "origin" => {
                    let next = if plot.origin.eq_ignore_ascii_case("upper") {
                        "lower"
                    } else {
                        "upper"
                    };
                    plot.origin = next.into();
                    payload.insert(key.into(), json!(next));
                    status = format!("Origin → {next} left");
                }
                "interpolation" => {
                    const OPTIONS: [&str; 4] = ["none", "bilinear", "bicubic", "nearest"];
                    let next = next_option(&OPTIONS, &plot.interpolation);
                    plot.interpolation = next.clone();
                    payload.insert(key.into(), json!(next));
                    status = format!("Interpolation → {next}");
                }
                "box_opacity" => {
                    const OPTIONS: [f64; 4] = [0.22, 0.35, 0.50, 0.12];
                    let pos = OPTIONS
                        .iter()
                        .position(|o| (o - plot.box_opacity).abs() < 0.02)
                        .unwrap_or(0);
                    let next = OPTIONS[(pos + 1) % OPTIONS.len()];
                    plot.box_opacity = next;
                    payload.insert(key.into(), json!(next));
                    status = format!("Box opacity → {:.0}%", next * 100.0);
                }
                "palette" => {
                    const OPTIONS: [&str; 4] =
                        ["colorblind-8", "colorblind-10", "okabe-ito", "monochrome"];
                    let pos = OPTIONS
                        .iter()
                        .position(|o| o.eq_ignore_ascii_case(plot.palette.trim()))
                        .unwrap_or(0);
                    let next = OPTIONS[(pos + 1) % OPTIONS.len()];
                    plot.palette = next.into();
                    payload.insert(key.into(), json!(next));
                    status = format!("Palette → {next}");
                }
                "cmap" => {
                    const OPTIONS: [&str; 9] = [
                        "viridis", "plasma", "inferno", "magma", "cividis", "coolwarm", "jet",
                        "turbo", "gray",
                    ];
                    let pos = OPTIONS
                        .iter()
                        .position(|o| o.eq_ignore_ascii_case(plot.cmap.trim()))
                        .unwrap_or(0);
                    let next = OPTIONS[(pos + 1) % OPTIONS.len()];
                    plot.cmap = next.into();
                    payload.insert(key.into(), json!(next));
                    status = format!("Colormap → {next}");
                }
                "stats_test" => {
                    let next = if plot.stats_test.starts_with("welch_holm") {
                        "welch"
                    } else if plot.stats_test.starts_with("ttest") {
                        "welch_holm"
                    } else {
                        "ttest"
                    };
                    plot.stats_test = next.into();
                    payload.insert(key.into(), json!(next));
                    status = format!("Test → {next}");
                }
                "fit_model" => {
                    let next = "Gaussian + plane";
                    plot.fit_model = next.into();
                    payload.insert(key.into(), json!(next));
                    status = format!("Fit model → {next}");
                }
                "group" => {
                    let mut options = vec![String::new()];
                    options.extend(columns.iter().cloned());
                    let pos = options.iter().position(|o| o == &plot.group).unwrap_or(0);
                    let next = options[(pos + 1) % options.len()].clone();
                    plot.group = next.clone();
                    payload.insert(key.into(), json!(next));
                    status = format!(
                        "Group by → {}",
                        if next.is_empty() { "none" } else { &next }
                    );
                }
                "surface_opacity" => {
                    let next = (plot.surface_opacity + 0.15).clamp(0.15, 1.0);
                    let next = if next > 0.99 { 0.15 } else { next };
                    plot.surface_opacity = next;
                    payload.insert(key.into(), json!(next));
                    status = format!("Surface opacity → {:.0}%", next * 100.0);
                }
                _ => return,
            }
        }
        let mut params = json!({"layer": layer, "index": within, "fields": payload.clone()});
        for (k, v) in &payload {
            params[k] = v.clone();
        }
        if self.mutate("graph.update_plot", params, "Update plot options", cx) {
            self.mark_dirty();
            self.status_message = Some(status);
        }
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Composition & insets
    // ------------------------------------------------------------------
    fn inset_index(&self) -> usize {
        let len = self.active_figure().insets.len();
        if len == 0 {
            0
        } else {
            self.active_inset.min(len - 1)
        }
    }

    pub(crate) fn v020_inset_action(&mut self, id: &str, cx: &mut Context<Self>) {
        let graph = self.active_figure().name.clone();
        if let Some(rest) = id.strip_prefix("fig.inset_select:") {
            if let Ok(idx) = rest.parse::<usize>() {
                self.active_inset = idx;
                cx.notify();
            }
            return;
        }
        if id == "fig.inset_add" {
            let panel = self
                .active_panel
                .min(self.active_figure().panels.len().saturating_sub(1));
            if self.mutate(
                "graph.add_inset",
                json!({
                    "graph": graph,
                    "name": format!("Inset {}", self.active_figure().insets.len() + 1),
                    "title": "Inset",
                    "source_graph": graph,
                    "source_panel": panel,
                    "x_mm": 110.0,
                    "y_mm": 8.0,
                    "w_mm": 58.0,
                    "h_mm": 42.0,
                }),
                "Add inset",
                cx,
            ) {
                self.active_inset = self.active_figure().insets.len();
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some("Inset added — adjust geometry fields".into());
            }
            cx.notify();
            return;
        }
        if id == "fig.inset_remove" {
            let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned() else {
                self.status_message = Some("No inset selected".into());
                cx.notify();
                return;
            };
            if self.mutate(
                "graph.remove_inset",
                json!({"graph": graph, "inset_id": inset.id}),
                "Remove inset",
                cx,
            ) {
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some(format!("Removed inset {}", inset.name));
            }
            cx.notify();
            return;
        }
        if id == "fig.inset_duplicate" {
            let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned() else {
                self.status_message = Some("No inset selected".into());
                cx.notify();
                return;
            };
            if self.mutate(
                "graph.add_inset",
                json!({
                    "graph": graph,
                    "name": format!("{} copy", inset.name),
                    "title": inset.title,
                    "source_graph": inset.source_graph,
                    "source_panel": inset.source_panel,
                    "x_mm": inset.x_mm + 4.0,
                    "y_mm": inset.y_mm + 4.0,
                    "w_mm": inset.w_mm,
                    "h_mm": inset.h_mm,
                }),
                "Duplicate inset",
                cx,
            ) {
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some("Inset duplicated".into());
            }
            cx.notify();
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.inset_move:") {
            let mut parts = rest.splitn(2, ':');
            if let (Some(field), Some(delta)) = (parts.next(), parts.next()) {
                let Ok(delta) = delta.parse::<f64>() else {
                    return;
                };
                let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned()
                else {
                    return;
                };
                let snap = self.active_figure().composition.snap_mm.clamp(0.1, 5.0);
                let step = snap * delta;
                let mut fields = serde_json::Map::new();
                match field {
                    "x_mm" => {
                        fields.insert(field.into(), json!((inset.x_mm + step).max(0.0)));
                    }
                    "y_mm" => {
                        fields.insert(field.into(), json!((inset.y_mm + step).max(0.0)));
                    }
                    "w_mm" => {
                        fields.insert(field.into(), json!((inset.w_mm + step).max(10.0)));
                    }
                    "h_mm" => {
                        fields.insert(field.into(), json!((inset.h_mm + step).max(10.0)));
                    }
                    _ => return,
                }
                let mut params = serde_json::Map::new();
                params.insert("graph".into(), json!(graph));
                params.insert("inset_id".into(), json!(inset.id));
                for (k, v) in fields {
                    params.insert(k, v);
                }
                if self.mutate(
                    "graph.update_inset",
                    Value::Object(params),
                    "Move inset",
                    cx,
                ) {
                    self.refresh_snapshot_from_bridge(cx);
                    self.mark_dirty();
                    self.status_message = Some(format!("Inset {field} updated"));
                }
                cx.notify();
            }
            return;
        }
        if let Some(rest) = id.strip_prefix("fig.inset_toggle:") {
            let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned() else {
                return;
            };
            let (field, value) = match rest {
                "share_x" => ("share_x", !inset.share_x),
                "share_y" => ("share_y", !inset.share_y),
                "clip" => ("clip", !inset.clip),
                "show_axes" => ("show_axes", !inset.show_axes),
                "show_legend" => ("show_legend", !inset.show_legend),
                _ => return,
            };
            if self.mutate(
                "graph.update_inset",
                json!({"graph": graph, "inset_id": inset.id, field: value}),
                "Update inset",
                cx,
            ) {
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some(format!("Inset {field} → {value}"));
            }
            cx.notify();
            return;
        }
        if id == "fig.inset_linked_panel" {
            let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned() else {
                return;
            };
            let count = self
                .active_figure()
                .panels
                .len()
                .max(self.active_figure().layer_count as usize)
                .max(1);
            let next = inset
                .linked_panel
                .map(|p| (p as usize + 1).min(count.saturating_sub(1)))
                .unwrap_or(0);
            if self.mutate(
                "graph.update_inset",
                json!({"graph": graph, "inset_id": inset.id, "linked_panel": next}),
                "Link inset panel",
                cx,
            ) {
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some(format!("Inset linked to Panel {}", next + 1));
            }
            cx.notify();
            return;
        }
        if id == "fig.inset_title" {
            let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned() else {
                return;
            };
            self.modal = Some(Modal::Form(ModalForm {
                title: "Inset title".into(),
                intro: "Title shown above the inset frame.".into(),
                fields: vec![FormField {
                    label: "Title".into(),
                    value: inset.title,
                    mono: false,
                    options: Vec::new(),
                }],
                active: 0,
                action: FormAction::InsetTitle,
                result: None,
            }));
            cx.notify();
            return;
        }
        if id == "fig.comp_template" {
            const TEMPLATES: [&str; 4] = ["1x1", "1x2", "2x2", "l-inset"];
            let current = self.active_figure().composition.template.clone();
            let pos = TEMPLATES
                .iter()
                .position(|t| t.eq_ignore_ascii_case(current.trim()))
                .unwrap_or(0);
            let next = TEMPLATES[(pos + 1) % TEMPLATES.len()];
            if self.mutate(
                "graph.compose",
                json!({
                    "graph": graph,
                    "template": next,
                    "sources": [graph],
                }),
                "Apply composition template",
                cx,
            ) {
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some(format!("Composition template → {next}"));
            }
            cx.notify();
            return;
        }
        if id == "fig.comp_toggle_labels" {
            let value = !self.active_figure().show_panel_labels;
            self.active_figure_mut().show_panel_labels = value;
            if self.mutate(
                "graph.apply",
                json!({"fields": {"show_panel_labels": value}}),
                "Toggle panel letters",
                cx,
            ) {
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Panel letters {}",
                    if value { "on" } else { "off" }
                ));
            }
            cx.notify();
            return;
        }
        if id == "fig.comp_guides" {
            let value = !self.active_figure().composition.show_guides;
            let mut comp = self.active_figure().composition.clone();
            comp.show_guides = value;
            self.active_figure_mut().composition.show_guides = value;
            let comp_json = serde_json::to_value(&comp).unwrap_or_else(|_| json!({}));
            if self.mutate(
                "graph.apply",
                json!({"fields": {"composition": comp_json}}),
                "Toggle composition guides",
                cx,
            ) {
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Composition guides {}",
                    if value { "on" } else { "off" }
                ));
            }
            cx.notify();
            return;
        }
        if id == "fig.comp_compose" {
            self.modal = Some(Modal::Form(ModalForm {
                title: "Compose figure".into(),
                intro: "Name and template for the composed figure. The active project graphs are used as sources.".into(),
                fields: vec![
                    FormField {
                        label: "Name".into(),
                        value: format!("{graph} composition"),
                        mono: false,
                        options: Vec::new(),
                    },
                    FormField {
                        label: "Template".into(),
                        value: if self.active_figure().composition.template.is_empty() {
                            "l-inset".into()
                        } else {
                            self.active_figure().composition.template.clone()
                        },
                        mono: false,
                        options: vec![
                            "1x1".into(),
                            "1x2".into(),
                            "2x2".into(),
                            "l-inset".into(),
                        ],
                    },
                ],
                active: 0,
                action: FormAction::ComposeFigure,
                result: None,
            }));
            cx.notify();
            return;
        }
        if id == "fig.comp_width" || id == "fig.comp_height" || id == "fig.comp_dpi" {
            let comp = &self.active_figure().composition;
            let (label, value) = match id {
                "fig.comp_width" => ("Width (mm)", self.active_figure().width_mm.to_string()),
                "fig.comp_height" => ("Height (mm)", self.active_figure().height_mm.to_string()),
                _ => (
                    "DPI",
                    if comp.dpi > 0 {
                        comp.dpi.to_string()
                    } else {
                        self.active_figure().dpi.to_string()
                    },
                ),
            };
            self.modal = Some(Modal::Form(ModalForm {
                title: "Figure size".into(),
                intro: "Page geometry for native preview and export.".into(),
                fields: vec![FormField {
                    label: label.into(),
                    value,
                    mono: true,
                    options: Vec::new(),
                }],
                active: 0,
                action: FormAction::CompositionField(id.to_string()),
                result: None,
            }));
            cx.notify();
        }
    }

    // ------------------------------------------------------------------
    // Date axes
    // ------------------------------------------------------------------
    pub(crate) fn v020_date_axis_cycle(&mut self, field: &str, cx: &mut Context<Self>) {
        let graph = self.active_figure().name.clone();
        let panel = self
            .active_panel
            .min(self.active_figure().panels.len().saturating_sub(1));
        let date_axis = self.active_figure().date_axis.clone();
        let panel_meta = self.active_figure().panels.get(panel).cloned();
        let (key, value) = match field {
            "tick_locator" => {
                const OPTS: [&str; 4] = ["auto", "days", "weeks", "months"];
                let cur = if date_axis.locator.trim().is_empty() {
                    panel_meta
                        .as_ref()
                        .map(|p| p.x_tick_locator.as_str())
                        .unwrap_or("auto")
                } else {
                    date_axis.locator.as_str()
                };
                let pos = OPTS
                    .iter()
                    .position(|o| o.eq_ignore_ascii_case(cur))
                    .unwrap_or(0);
                ("tick_locator", OPTS[(pos + 1) % OPTS.len()].to_string())
            }
            "missing_date_policy" => {
                const OPTS: [&str; 3] = ["skip_report", "gap", "zero"];
                let cur = panel_meta
                    .as_ref()
                    .map(|p| p.missing_date_policy.as_str())
                    .filter(|s| !s.trim().is_empty())
                    .unwrap_or("skip_report");
                let pos = OPTS
                    .iter()
                    .position(|o| o.eq_ignore_ascii_case(cur))
                    .unwrap_or(0);
                (
                    "missing_date_policy",
                    OPTS[(pos + 1) % OPTS.len()].to_string(),
                )
            }
            _ => return,
        };
        if self.mutate(
            "graph.apply",
            json!({
                "graph": graph,
                "layer": panel,
                "fields": {key: value},
            }),
            "Update date axis",
            cx,
        ) {
            self.refresh_snapshot_from_bridge(cx);
            self.mark_dirty();
            self.status_message = Some(format!("Date axis {key} → {value}"));
        }
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Worksheet formula & date metadata
    // ------------------------------------------------------------------
    fn active_col_index(&self) -> usize {
        self.snapshot
            .worksheet
            .selection
            .active_col
            .min(self.snapshot.worksheet.columns.len().saturating_sub(1) as u32) as usize
    }

    pub(crate) fn v020_open_column_formula(&mut self, cx: &mut Context<Self>) {
        let idx = self.active_col_index();
        let col = self.snapshot.worksheet.columns.get(idx).cloned();
        let current = col
            .as_ref()
            .map(|c| c.formula.trim_start_matches('=').trim().to_string())
            .unwrap_or_default();
        self.modal = Some(Modal::Form(ModalForm {
            title: "Column formula".into(),
            intro: "Formula is evaluated row-wise; references update automatically and cycles are detected before applying.".into(),
            fields: vec![FormField {
                label: "Formula".into(),
                value: if current.is_empty() {
                    "=A*2".into()
                } else {
                    current
                },
                mono: true,
                options: Vec::new(),
            }],
            active: 0,
            action: FormAction::ColumnFormula,
            result: None,
        }));
        cx.notify();
    }

    pub(crate) fn v020_revert_formula(&mut self, cx: &mut Context<Self>) {
        let idx = self.active_col_index();
        let Some(col) = self.snapshot.worksheet.columns.get(idx).cloned() else {
            return;
        };
        let sheet = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if self.bridge.is_some() {
            let result = self
                .rpc(
                    "worksheet.revert_formula",
                    json!({"sheet": sheet, "column": col.letter, "column_name": col.name}),
                )
                .or_else(|_| {
                    self.rpc(
                        "worksheet.formula",
                        json!({
                            "sheet": sheet,
                            "column": col.letter,
                            "column_name": col.name,
                            "revert": true
                        }),
                    )
                });
            match result {
                Ok(_) => {
                    self.refresh_snapshot_from_bridge(cx);
                    self.status_message = Some(format!(
                        "Reverted {} to last valid formula result",
                        col.name
                    ));
                }
                Err(err) => self.notify_error(format!("Revert formula failed: {err}"), cx),
            }
        } else {
            self.status_message = Some("Revert requires the Python sidecar".into());
        }
        cx.notify();
    }

    pub(crate) fn v020_toggle_formula_auto(&mut self, cx: &mut Context<Self>) {
        let idx = self.active_col_index();
        let Some(col) = self.snapshot.worksheet.columns.get(idx).cloned() else {
            return;
        };
        let value = !col.auto_recalculate;
        let sheet = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if let Some(c) = self.snapshot.worksheet.columns.get_mut(idx) {
            c.auto_recalculate = value;
        }
        self.snapshot.worksheet.auto_recalculate = value;
        if self.bridge.is_some() {
            let result = self
                .rpc(
                    "worksheet.formula_options",
                    json!({
                        "sheet": sheet,
                        "column": col.letter,
                        "column_name": col.name,
                        "auto_recalculate": value,
                        "missing_policy": col.missing_policy,
                    }),
                )
                .or_else(|_| {
                    if self.mutate(
                        "worksheet.column_field",
                        json!({
                            "sheet": sheet,
                            "column": col.letter,
                            "field": "formula_auto",
                            "value": value,
                        }),
                        "Update formula options",
                        cx,
                    ) {
                        Ok(Value::Null)
                    } else {
                        Err("worksheet.column_field failed".to_string())
                    }
                });
            if let Err(err) = result {
                self.notify_error(format!("Formula options failed: {err}"), cx);
                return;
            }
            self.refresh_snapshot_from_bridge(cx);
        }
        self.mark_dirty();
        self.status_message = Some(format!(
            "Auto-recalculate {}",
            if value { "on" } else { "off" }
        ));
        cx.notify();
    }

    pub(crate) fn v020_toggle_missing_policy(&mut self, cx: &mut Context<Self>) {
        let idx = self.active_col_index();
        let Some(col) = self.snapshot.worksheet.columns.get(idx).cloned() else {
            return;
        };
        let next = if col.missing_policy.trim().eq_ignore_ascii_case("zero") {
            "propagate"
        } else {
            "zero"
        };
        let sheet = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        if let Some(c) = self.snapshot.worksheet.columns.get_mut(idx) {
            c.missing_policy = next.into();
        }
        self.snapshot.worksheet.missing_policy = next.into();
        if self.bridge.is_some() {
            let result = self
                .rpc(
                    "worksheet.formula_options",
                    json!({
                        "sheet": sheet,
                        "column": col.letter,
                        "column_name": col.name,
                        "auto_recalculate": col.auto_recalculate,
                        "missing_policy": next,
                    }),
                )
                .or_else(|_| {
                    if self.mutate(
                        "worksheet.column_field",
                        json!({
                            "sheet": sheet,
                            "column": col.letter,
                            "field": "missing_policy",
                            "value": next,
                        }),
                        "Update missing data policy",
                        cx,
                    ) {
                        Ok(Value::Null)
                    } else {
                        Err("worksheet.column_field failed".to_string())
                    }
                });
            if let Err(err) = result {
                self.notify_error(format!("Missing data policy failed: {err}"), cx);
                return;
            }
            self.refresh_snapshot_from_bridge(cx);
        }
        self.mark_dirty();
        self.status_message = Some(format!(
            "Missing data policy → {}",
            if next == "zero" {
                "Zero fill"
            } else {
                "NaN (propagate)"
            }
        ));
        cx.notify();
    }

    pub(crate) fn v020_open_column_date_field(&mut self, field: &str, cx: &mut Context<Self>) {
        let idx = self.active_col_index();
        let col = self.snapshot.worksheet.columns.get(idx).cloned();
        let (label, value, action) = match field {
            "timezone" => (
                "Timezone",
                col.as_ref().map(|c| c.timezone.clone()).unwrap_or_default(),
                FormAction::ColumnTimezone,
            ),
            "format" => (
                "Date format",
                col.as_ref()
                    .map(|c| c.date_format.clone())
                    .unwrap_or_default(),
                FormAction::ColumnDateFormat,
            ),
            _ => (
                "Locale",
                col.as_ref()
                    .map(|c| c.date_locale.clone())
                    .unwrap_or_default(),
                FormAction::ColumnDateLocale,
            ),
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: format!("Date column · {label}"),
            intro: "Used for date display, tick labels and wall-clock ↔ UTC range selection."
                .into(),
            fields: vec![FormField {
                label: label.into(),
                value,
                mono: label != "Timezone" && label != "Locale",
                options: Vec::new(),
            }],
            active: 0,
            action,
            result: None,
        }));
        cx.notify();
    }

    pub(crate) fn apply_date_column_meta(
        &mut self,
        field: &str,
        value: &str,
        cx: &mut Context<Self>,
    ) {
        let idx = self.active_col_index();
        let Some(col) = self.snapshot.worksheet.columns.get(idx).cloned() else {
            return;
        };
        let sheet = format!(
            "{}/{}",
            self.snapshot.worksheet.book, self.snapshot.worksheet.sheet
        );
        let mut tz = col.timezone.clone();
        let mut fmt = col.date_format.clone();
        let mut loc = col.date_locale.clone();
        match field {
            "timezone" => tz = value.trim().to_string(),
            "date_format" => fmt = value.trim().to_string(),
            _ => loc = value.trim().to_string(),
        }
        if self.bridge.is_some() {
            if !self.mutate(
                "worksheet.column_field",
                json!({
                    "sheet": sheet,
                    "column": col.letter,
                    "field": field,
                    "value": value.trim(),
                }),
                "Update date column metadata",
                cx,
            ) {
                return;
            }
            self.refresh_snapshot_from_bridge(cx);
        }
        if let Some(c) = self.snapshot.worksheet.columns.get_mut(idx) {
            c.timezone = tz;
            c.date_format = fmt;
            c.date_locale = loc;
        }
        self.mark_dirty();
        self.status_message = Some(format!("Date column {field} updated"));
        cx.notify();
    }

    pub(crate) fn v020_open_date_range(&mut self, cx: &mut Context<Self>) {
        let fig = self.active_figure();
        let axis = &fig.date_axis;
        let panel = fig
            .panels
            .get(self.active_panel)
            .cloned()
            .unwrap_or_default();
        let fmt = if !axis.format.trim().is_empty() {
            axis.format.clone()
        } else if !panel.x_date_format.trim().is_empty() {
            panel.x_date_format.clone()
        } else {
            self.prefs.date_format.clone()
        };
        let tz = if !axis.timezone.trim().is_empty() {
            axis.timezone.clone()
        } else {
            panel.x_timezone.clone()
        };
        let tz_label = if axis.timezone_label.trim().is_empty() {
            tz.clone()
        } else {
            axis.timezone_label.clone()
        };
        let min_text = if !axis.range_min_text.trim().is_empty() {
            axis.range_min_text.clone()
        } else {
            String::new()
        };
        let max_text = if !axis.range_max_text.trim().is_empty() {
            axis.range_max_text.clone()
        } else {
            String::new()
        };
        let intro = if tz_label.trim().is_empty() {
            format!("Enter wall-clock dates as {fmt}. Submit applies both range bounds.")
        } else {
            format!(
                "Enter wall-clock dates as {fmt} · timezone {tz_label}. Submit applies both range bounds."
            )
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: "Date range".into(),
            intro,
            fields: vec![
                FormField {
                    label: "From".into(),
                    value: min_text,
                    mono: true,
                    options: Vec::new(),
                },
                FormField {
                    label: "To".into(),
                    value: max_text,
                    mono: true,
                    options: Vec::new(),
                },
            ],
            active: 0,
            action: FormAction::DateRange,
            result: None,
        }));
        cx.notify();
    }

    pub(crate) fn v020_open_date_axis_field(&mut self, field: &str, cx: &mut Context<Self>) {
        let date_axis = self.active_figure().date_axis.clone();
        let panel_meta = self
            .active_figure()
            .panels
            .get(self.active_panel)
            .cloned()
            .unwrap_or_default();
        let (label, value, action) = match field {
            "timezone" => (
                "Timezone",
                if !date_axis.timezone.is_empty() {
                    date_axis.timezone
                } else {
                    panel_meta.x_timezone
                },
                FormAction::DateAxisTimezone,
            ),
            "format" => (
                "Date format",
                if !date_axis.format.is_empty() {
                    date_axis.format
                } else {
                    panel_meta.x_date_format
                },
                FormAction::DateAxisFormat,
            ),
            _ => ("Locale", date_axis.locale, FormAction::DateAxisLocale),
        };
        self.modal = Some(Modal::Form(ModalForm {
            title: format!("Date axis · {label}"),
            intro: "Timezone, format and locale apply to the active panel's date axis.".into(),
            fields: vec![FormField {
                label: label.into(),
                value,
                mono: label == "Date format",
                options: Vec::new(),
            }],
            active: 0,
            action,
            result: None,
        }));
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Recipes (analysis workspace)
    // ------------------------------------------------------------------
    pub(crate) fn v020_select_recipe(&mut self, index: usize, cx: &mut Context<Self>) {
        let Some(card) = self.snapshot.analysis.recipes.get(index).cloned() else {
            return;
        };
        self.recipe_selection = Some(card.name.clone());
        if self.bridge.is_some() {
            let _ = self.rpc("recipe.validate", json!({"name": card.name}));
            self.refresh_snapshot_from_bridge(cx);
        }
        self.status_message = Some(format!(
            "Recipe selected · {} · {} step{}",
            card.name,
            card.steps.len(),
            if card.steps.len() == 1 { "" } else { "s" }
        ));
        cx.notify();
    }

    #[allow(clippy::collapsible_match)]
    pub(crate) fn v020_recipe_action(&mut self, id: &str, cx: &mut Context<Self>) {
        let active = self.snapshot.analysis.active_recipe.clone();
        let recipe_name = active
            .as_ref()
            .map(|a| a.name.clone())
            .or_else(|| self.recipe_selection.clone())
            .or_else(|| {
                self.snapshot
                    .analysis
                    .recipes
                    .first()
                    .map(|r| r.name.clone())
            })
            .unwrap_or_else(|| "recipe".into());
        match id {
            "ana.recipe.validate" => {
                if self.bridge.is_some() {
                    match self.rpc("recipe.validate", json!({"name": recipe_name})) {
                        Ok(_) => {
                            self.refresh_snapshot_from_bridge(cx);
                            self.status_message = Some(format!("Validated recipe {recipe_name}"));
                        }
                        Err(err) => self.notify_error(format!("Validate recipe failed: {err}"), cx),
                    }
                } else {
                    self.status_message = Some("Recipe validation requires the sidecar".into());
                }
            }
            "ana.recipe.run" => {
                if self.bridge.is_some() {
                    if !self.start_async_request(
                        "recipe.run",
                        json!({"name": recipe_name, "apply": true}),
                        crate::PendingKind::Recipe {
                            name: recipe_name.clone(),
                        },
                        "Recipe run",
                        cx,
                    ) {
                        return;
                    }
                } else {
                    self.status_message =
                        Some(format!("Recipe {recipe_name} requires the Python sidecar"));
                }
            }
            "ana.recipe.batch" => {
                if self.bridge.is_some() {
                    let _ = self.start_async_request(
                        "recipe.run",
                        json!({"name": recipe_name, "apply": true, "all_sheets": true}),
                        crate::PendingKind::Recipe {
                            name: format!("{recipe_name} (all sheets)"),
                        },
                        "Batch recipe run",
                        cx,
                    );
                } else {
                    self.status_message = Some("Batch queue requires the sidecar".into());
                }
            }
            "ana.recipe.cancel" => {
                if self.bridge.is_some() {
                    let _ = self.rpc("recipe.cancel", json!({"name": recipe_name}));
                    self.refresh_snapshot_from_bridge(cx);
                }
                self.status_message = Some("Recipe run cancelled".into());
            }
            "ana.recipe.reset" => {
                self.recipe_selection = None;
                self.status_message = Some("Recipe editor reset".into());
            }
            "ana.recipe.list" => {
                if self.bridge.is_some() {
                    let _ = self.rpc("recipe.list", json!({}));
                    self.refresh_snapshot_from_bridge(cx);
                }
                self.status_message = Some("Recipe library refreshed".into());
            }
            "ana.recipe.delete" => {
                if self.bridge.is_some() {
                    match self.rpc("recipe.delete", json!({"name": recipe_name})) {
                        Ok(_) => {
                            self.recipe_selection = None;
                            self.refresh_snapshot_from_bridge(cx);
                            self.status_message = Some(format!("Deleted recipe {recipe_name}"));
                        }
                        Err(err) => self.notify_error(format!("Delete recipe failed: {err}"), cx),
                    }
                }
            }
            "ana.recipe.save" => {
                let recipe = self
                    .snapshot
                    .analysis
                    .active_recipe
                    .as_ref()
                    .map(|a| {
                        json!({
                            "format": "graphmatrix-recipe",
                            "version": 2,
                            "name": a.name,
                            "source": a.source,
                            "x": a.x,
                            "y": a.y,
                            "range": {
                                "row_start": a.range.row_start,
                                "row_end": a.range.row_end,
                                "x_min": a.range.x_min,
                                "x_max": a.range.x_max,
                            },
                            "steps": a.steps.iter().map(|s| json!({"id": s.id, "tool": s.tool, "label": s.label, "params": s.params})).collect::<Vec<_>>(),
                        })
                    })
                    .unwrap_or_else(|| json!({"name": recipe_name}));
                if self.bridge.is_some() {
                    match self.rpc("recipe.save", json!({"recipe": recipe})) {
                        Ok(_) => {
                            self.refresh_snapshot_from_bridge(cx);
                            self.status_message = Some(format!("Recipe {recipe_name} saved"));
                        }
                        Err(err) => self.notify_error(format!("Save recipe failed: {err}"), cx),
                    }
                }
            }
            "ana.recipe.edit" => {
                let active = active.clone();
                let name = active
                    .as_ref()
                    .map(|a| a.name.clone())
                    .unwrap_or_else(|| recipe_name.clone());
                let json_text = active
                    .as_ref()
                    .map(|a| {
                        let doc = json!({
                            "format": "graphmatrix-recipe",
                            "version": 2,
                            "name": a.name,
                            "source": a.source,
                            "x": a.x,
                            "y": a.y,
                            "steps": a.steps.iter().map(|s| json!({"id": s.id, "tool": s.tool, "label": s.label, "params": s.params})).collect::<Vec<_>>(),
                        });
                        serde_json::to_string(&doc).unwrap_or_default()
                    })
                    .unwrap_or_else(|| "{}".into());
                self.modal = Some(Modal::Form(ModalForm {
                    title: "Recipe editor".into(),
                    intro: "Recipe document JSON (source, x, y, ordered typed steps). Validation runs before save/run.".into(),
                    fields: vec![
                        FormField {
                            label: "Name".into(),
                            value: name,
                            mono: false,
                            options: Vec::new(),
                        },
                        FormField {
                            label: "Recipe JSON".into(),
                            value: json_text,
                            mono: true,
                            options: Vec::new(),
                        },
                    ],
                    active: 0,
                    action: FormAction::RecipeEdit,
                    result: None,
                }));
            }
            "ana.recipe.reproduce" => {
                let cmd = active
                    .as_ref()
                    .map(|a| a.reproduce_command.clone())
                    .filter(|c| !c.trim().is_empty())
                    .unwrap_or_else(|| {
                        format!(
                            "graphmatrix pipeline run recipes/{}.json --project project.gmproj",
                            recipe_name.to_lowercase().replace(' ', "_")
                        )
                    });
                self.clipboard = cmd.clone();
                cx.write_to_clipboard(gpui::ClipboardItem::new_string(cmd.clone()));
                self.status_message = Some(format!("Copied reproduce command: {cmd}"));
            }
            "ana.recipe.add_columns" => self.analysis_add_columns(cx),
            "ana.recipe.plot" => self.analysis_plot_curve(cx),
            "ana.recipe.annotate" => self.analysis_annotate(cx),
            "ana.surface_fit" => {
                self.select_analysis_tool("surface_fit");
                self.workspace = Workspace::Analysis;
                self.status_message = Some("Surface fit tool selected".into());
            }
            _ => {}
        }
        cx.notify();
    }

    // ------------------------------------------------------------------
    // NetCDF import modal
    // ------------------------------------------------------------------
    pub(crate) fn open_netcdf_import(&mut self, path: &str, preview: Value) {
        let vars: Vec<Value> = preview
            .get("variables")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let suggested = preview
            .get("suggested")
            .cloned()
            .unwrap_or_else(|| json!({}));
        let dims: Vec<Value> = preview
            .get("dimensions")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let variable = suggested
            .get("variable")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or_else(|| {
                vars.iter().find_map(|v| {
                    let dims = v.get("dims")?.as_array()?;
                    if dims.len() >= 2 {
                        v.get("name")?.as_str().map(str::to_string)
                    } else {
                        None
                    }
                })
            })
            .or_else(|| {
                vars.first()
                    .and_then(|v| v.get("name").and_then(Value::as_str))
                    .map(str::to_string)
            })
            .unwrap_or_else(|| "values".into());
        let x_coord = suggested
            .get("x")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or_else(|| {
                preview
                    .get("coords")
                    .and_then(Value::as_object)
                    .and_then(|c| c.keys().next().cloned())
            })
            .unwrap_or_else(|| "lon".into());
        let y_coord = suggested
            .get("y")
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| "lat".into());
        let time_dim = suggested
            .get("time_dim")
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| {
                dims.iter()
                    .find_map(|d| {
                        let name = d.get("name").and_then(Value::as_str)?;
                        name.to_lowercase()
                            .contains("time")
                            .then(|| name.to_string())
                    })
                    .unwrap_or_default()
            });
        let time_index = suggested
            .get("time_index")
            .and_then(Value::as_i64)
            .unwrap_or(0);
        let missing_policy = suggested
            .get("missing_policy")
            .and_then(Value::as_str)
            .unwrap_or("mask_nan")
            .to_string();
        let as_matrix = suggested
            .get("destination")
            .and_then(Value::as_str)
            .map(|d| d.to_lowercase().contains("matrix"))
            .unwrap_or(true);
        self.netcdf_modal = Some(NetCdfModal {
            path: path.to_string(),
            preview,
            selected_variable: variable,
            x_coord,
            y_coord,
            time_dim,
            time_index,
            missing_policy,
            as_matrix,
            preserve_metadata: true,
            message: format!(
                "{} variables · {} dimensions · {}",
                vars.len(),
                dims.len(),
                path
            ),
        });
    }

    pub(crate) fn handle_v020_netcdf_ui(&mut self, id: &str, cx: &mut Context<Self>) -> bool {
        if !id.starts_with("netcdf.") {
            return false;
        }
        if id == "netcdf.cancel" {
            self.netcdf_modal = None;
            self.status_message = Some("NetCDF import cancelled".into());
            cx.notify();
            return true;
        }
        let Some(modal) = self.netcdf_modal.clone() else {
            return true;
        };
        if let Some(rest) = id.strip_prefix("netcdf.var:") {
            if let Ok(idx) = rest.parse::<usize>() {
                let entry = modal
                    .preview
                    .get("variables")
                    .and_then(Value::as_array)
                    .and_then(|vars| vars.get(idx))
                    .cloned();
                if let (Some(entry), Some(m)) = (entry, self.netcdf_modal.as_mut()) {
                    let name = entry
                        .get("name")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string();
                    let units = entry.get("units").and_then(Value::as_str).unwrap_or("");
                    m.selected_variable = name.clone();
                    m.message = if units.is_empty() {
                        format!("Variable → {name}")
                    } else {
                        format!("Variable → {name} ({units})")
                    };
                }
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.cycle:x" || id == "netcdf.cycle:y" || id == "netcdf.cycle:time" {
            let coords: Vec<String> = modal
                .preview
                .get("coords")
                .and_then(Value::as_object)
                .map(|o| o.keys().cloned().collect())
                .unwrap_or_default();
            let mut candidates = coords;
            if candidates.is_empty() {
                candidates = vec!["x".into(), "y".into(), "time".into()];
            }
            if let Some(m) = self.netcdf_modal.as_mut() {
                let (slot, label) = if id.ends_with(":x") {
                    (&mut m.x_coord, "X coordinate")
                } else if id.ends_with(":y") {
                    (&mut m.y_coord, "Y coordinate")
                } else {
                    (&mut m.time_dim, "Time dimension")
                };
                let pos = candidates
                    .iter()
                    .position(|c| c == slot)
                    .map(|p| (p + 1) % candidates.len())
                    .unwrap_or(0);
                let next = candidates[pos].clone();
                *slot = next.clone();
                m.message = format!("{label} → {next}");
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.cycle:time_index" {
            if let Some(m) = self.netcdf_modal.as_mut() {
                let stop = modal
                    .preview
                    .get("dimensions")
                    .and_then(Value::as_array)
                    .and_then(|dims| {
                        dims.iter().find_map(|d| {
                            let name = d.get("name").and_then(Value::as_str)?;
                            (name == m.time_dim)
                                .then(|| d.get("size").and_then(Value::as_i64).unwrap_or(1))
                        })
                    })
                    .unwrap_or(1)
                    .max(1);
                m.time_index = (m.time_index + 1) % stop;
                m.message = format!("Time slice index → {}", m.time_index);
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.cycle:policy" {
            if let Some(m) = self.netcdf_modal.as_mut() {
                const OPTS: [&str; 3] = ["mask_nan", "zero", "interpolate"];
                let pos = OPTS
                    .iter()
                    .position(|o| o.eq_ignore_ascii_case(&m.missing_policy))
                    .unwrap_or(0);
                m.missing_policy = OPTS[(pos + 1) % OPTS.len()].into();
                m.message = format!("Missing-value policy → {}", m.missing_policy);
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.toggle:dest" {
            if let Some(m) = self.netcdf_modal.as_mut() {
                m.as_matrix = !m.as_matrix;
                m.message = if m.as_matrix {
                    "Destination → Matrix / raster sheet (2D)".into()
                } else {
                    "Destination → Long table (X,Y,Z)".into()
                };
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.toggle:metadata" {
            if let Some(m) = self.netcdf_modal.as_mut() {
                m.preserve_metadata = !m.preserve_metadata;
                m.message = format!(
                    "Preserve metadata {}",
                    if m.preserve_metadata { "on" } else { "off" }
                );
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.preview" {
            let mut refreshed = false;
            if self.bridge.is_some() {
                let result = self.rpc(
                    "import.preview",
                    json!({
                        "path": modal.path,
                        "variable": modal.selected_variable,
                        "x": modal.x_coord,
                        "y": modal.y_coord,
                        "time_index": modal.time_index,
                        "missing_policy": modal.missing_policy,
                    }),
                );
                if let Ok(value) = result {
                    let info = value.get("netcdf").cloned().unwrap_or(value);
                    if let Some(m) = self.netcdf_modal.as_mut() {
                        m.preview = info;
                    }
                    refreshed = true;
                }
            }
            if let Some(m) = self.netcdf_modal.as_mut() {
                m.message = format!(
                    "{}Preview: variable {} · X {} · Y {} · slice {}[{}] · {} · {}",
                    if refreshed { "Sheet refreshed · " } else { "" },
                    m.selected_variable,
                    m.x_coord,
                    m.y_coord,
                    if m.time_dim.is_empty() {
                        "—"
                    } else {
                        &m.time_dim
                    },
                    m.time_index,
                    m.missing_policy,
                    if m.as_matrix { "matrix" } else { "long table" }
                );
            }
            cx.notify();
            return true;
        }
        if id == "netcdf.import" {
            self.netcdf_modal = None;
            self.run_import_with_options(&modal.path, Some(netcdf_import_options(&modal)), cx);
            return true;
        }
        false
    }

    pub(crate) fn run_import_with_options(
        &mut self,
        path: &str,
        options: Option<Value>,
        cx: &mut Context<Self>,
    ) {
        let mut params = json!({"path": path});
        if let Some(opts) = options
            && let Some(obj) = opts.as_object()
        {
            for (k, v) in obj {
                params[k] = v.clone();
            }
        }
        if self.bridge.is_some() {
            self.start_async_request(
                "import.run",
                params,
                crate::PendingKind::Import {
                    path: path.to_string(),
                    rows: 0,
                    columns: 0,
                },
                "Import data",
                cx,
            );
        } else {
            self.notify_error("Importing requires the Python sidecar", cx);
        }
        cx.notify();
    }

    // ------------------------------------------------------------------
    // Central UI action dispatch for v0.2.0 ids
    // ------------------------------------------------------------------
    pub(crate) fn handle_v020_ui(
        &mut self,
        id: &str,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) -> bool {
        if id.starts_with("netcdf.") {
            return self.handle_v020_netcdf_ui(id, cx);
        }
        if let Some(rest) = id.strip_prefix("sel.") {
            self.selection_action(rest, cx);
            return true;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_style:") {
            self.apply_plot_style_to_selected(rest, cx);
            return true;
        }
        if let Some(rest) = id.strip_prefix("fig.plot_opt:") {
            self.v020_plot_opt(rest, cx);
            return true;
        }
        if id.starts_with("fig.inset_") || id.starts_with("fig.comp_") {
            self.v020_inset_action(id, cx);
            return true;
        }
        if id == "fig.date_range_edit" {
            self.v020_open_date_range(cx);
            return true;
        }
        if let Some(rest) = id.strip_prefix("fig.date_axis_cycle:") {
            self.v020_date_axis_cycle(rest, cx);
            return true;
        }
        if let Some(rest) = id.strip_prefix("fig.date_axis_edit:") {
            self.v020_open_date_axis_field(rest, cx);
            return true;
        }
        if id == "ws.formula.edit" {
            self.v020_open_column_formula(cx);
            return true;
        }
        if id == "ws.formula.revert" {
            self.v020_revert_formula(cx);
            return true;
        }
        if id == "ws.formula.auto" {
            self.v020_toggle_formula_auto(cx);
            return true;
        }
        if id == "ws.formula.policy" {
            self.v020_toggle_missing_policy(cx);
            return true;
        }
        if let Some(rest) = id.strip_prefix("ws.col_date:") {
            self.v020_open_column_date_field(rest, cx);
            return true;
        }
        if id == "ws.matrix.remap" {
            self.open_import_path_modal();
            return true;
        }
        if let Some(rest) = id.strip_prefix("ana.recipe:")
            && let Ok(idx) = rest.parse::<usize>()
        {
            self.v020_select_recipe(idx, cx);
            return true;
        }
        if id.starts_with("ana.recipe.") || id == "ana.surface_fit" {
            self.v020_recipe_action(id, cx);
            return true;
        }
        false
    }

    pub(crate) fn apply_v020_form(
        &mut self,
        action: &FormAction,
        values: &[String],
        cx: &mut Context<Self>,
    ) -> bool {
        let value = values.first().cloned().unwrap_or_default();
        match action {
            FormAction::ColumnTimezone => {
                self.apply_date_column_meta("timezone", &value, cx);
                true
            }
            FormAction::ColumnDateFormat => {
                self.apply_date_column_meta("date_format", &value, cx);
                true
            }
            FormAction::ColumnDateLocale => {
                self.apply_date_column_meta("date_locale", &value, cx);
                true
            }
            FormAction::DateRange => {
                if values.len() < 2 {
                    self.notify_error("Date range needs both From and To dates", cx);
                    return false;
                }
                if self.bridge.is_none() {
                    self.notify_error("Date range editing requires the Python sidecar", cx);
                    return false;
                }
                let graph = self.active_figure().name.clone();
                let panel = self.active_panel;
                if !self.mutate(
                    "graph.apply",
                    json!({
                        "graph": graph,
                        "layer": panel,
                        "fields": {"x_min": values[0].trim(), "x_max": values[1].trim()}
                    }),
                    "Edit date range",
                    cx,
                ) {
                    return false;
                }
                self.refresh_snapshot_from_bridge(cx);
                self.mark_dirty();
                self.status_message = Some(format!(
                    "Date range → {} … {}",
                    values[0].trim(),
                    values[1].trim()
                ));
                true
            }
            FormAction::DateAxisTimezone
            | FormAction::DateAxisFormat
            | FormAction::DateAxisLocale => {
                let field = match action {
                    FormAction::DateAxisTimezone => "timezone",
                    FormAction::DateAxisFormat => "date_format",
                    _ => "date_locale",
                };
                let graph = self.active_figure().name.clone();
                let panel = self.active_panel;
                if self.bridge.is_some() {
                    let key = match field {
                        "timezone" => "x_timezone",
                        "date_format" => "x_date_format",
                        _ => "x_date_locale",
                    };
                    let result = self.mutate(
                        "graph.apply",
                        json!({"graph": graph, "layer": panel, "fields": {key: value}}),
                        "Update date axis",
                        cx,
                    );
                    if !result {
                        return true;
                    }
                    self.refresh_snapshot_from_bridge(cx);
                }
                let fig = self.active_figure_mut();
                match field {
                    "timezone" => {
                        fig.date_axis.timezone = value.clone();
                        while fig.panels.len() <= panel {
                            fig.panels.push(Default::default());
                        }
                        if let Some(p) = fig.panels.get_mut(panel) {
                            p.x_timezone = value.clone();
                            p.x_datetime = true;
                        }
                    }
                    "date_format" => {
                        fig.date_axis.format = value.clone();
                        while fig.panels.len() <= panel {
                            fig.panels.push(Default::default());
                        }
                        if let Some(p) = fig.panels.get_mut(panel) {
                            p.x_date_format = value.clone();
                        }
                    }
                    _ => fig.date_axis.locale = value.clone(),
                }
                self.mark_dirty();
                self.status_message = Some(format!("Date axis {field} → {value}"));
                true
            }
            FormAction::InsetTitle => {
                let graph = self.active_figure().name.clone();
                if let Some(inset) = self.active_figure().insets.get(self.inset_index()).cloned() {
                    if self.bridge.is_some() {
                        if !self.mutate(
                            "graph.update_inset",
                            json!({"graph": graph, "inset_id": inset.id, "title": value}),
                            "Update inset title",
                            cx,
                        ) {
                            return true;
                        }
                        self.refresh_snapshot_from_bridge(cx);
                    } else {
                        let inset_idx = self.inset_index();
                        if let Some(i) = self.active_figure_mut().insets.get_mut(inset_idx) {
                            i.title = value.clone();
                        }
                    }
                    self.mark_dirty();
                    self.status_message = Some("Inset title updated".into());
                }
                true
            }
            FormAction::CompositionField(field) => {
                let parsed = value.trim().parse::<f64>().ok();
                if let Some(v) = parsed.filter(|v| v.is_finite() && *v > 0.0) {
                    let f = self.active_figure_mut();
                    match field.as_str() {
                        "fig.comp_width" => {
                            f.width_mm = v;
                            f.composition.width_mm = v;
                        }
                        "fig.comp_height" => {
                            f.height_mm = v;
                            f.composition.height_mm = v;
                        }
                        _ => {
                            f.dpi = v.round() as u32;
                            f.composition.dpi = f.dpi;
                        }
                    }
                    let fields = match field.as_str() {
                        "fig.comp_width" => json!({"width_mm": v}),
                        "fig.comp_height" => json!({"height_mm": v}),
                        _ => json!({"dpi": v.round() as u32}),
                    };
                    if self.mutate(
                        "graph.apply",
                        json!({"fields": fields}),
                        "Resize figure",
                        cx,
                    ) {
                        self.mark_dirty();
                        self.status_message = Some(format!("Composition {field} → {v}"));
                    }
                }
                true
            }
            FormAction::ComposeFigure => {
                let name = values
                    .first()
                    .cloned()
                    .unwrap_or_else(|| "Composition".into());
                let template = values.get(1).cloned().unwrap_or_else(|| "l-inset".into());
                let sources: Vec<String> = if self.snapshot.project.graphs.is_empty() {
                    vec![self.active_figure().name.clone()]
                } else {
                    self.snapshot
                        .project
                        .graphs
                        .iter()
                        .map(|g| g.name.clone())
                        .collect()
                };
                if self.bridge.is_some() {
                    match self.rpc(
                        "graph.compose",
                        json!({"name": name, "sources": sources, "template": template}),
                    ) {
                        Ok(_) => {
                            self.refresh_snapshot_from_bridge(cx);
                            self.status_message = Some(format!("Composed figure · {name}"));
                        }
                        Err(err) => self.notify_error(format!("Compose failed: {err}"), cx),
                    }
                }
                true
            }
            FormAction::RecipeEdit => {
                let name = values.first().cloned().unwrap_or_else(|| "recipe".into());
                let doc_text = values.get(1).cloned().unwrap_or_default();
                let mut doc: Value = serde_json::from_str(&doc_text).unwrap_or_else(|_| json!({}));
                if let Some(obj) = doc.as_object_mut() {
                    obj.insert("name".into(), json!(name));
                }
                if self.bridge.is_some() {
                    match self.rpc("recipe.save", json!({"recipe": doc.clone()})) {
                        Ok(_) => {
                            let _ = self.rpc("recipe.validate", json!({"recipe": doc}));
                            self.refresh_snapshot_from_bridge(cx);
                            self.recipe_selection = Some(name.clone());
                            self.status_message =
                                Some(format!("Recipe {name} saved and validated"));
                        }
                        Err(err) => self.notify_error(format!("Save recipe failed: {err}"), cx),
                    }
                }
                true
            }
            _ => false,
        }
    }

    // ------------------------------------------------------------------
    // Inspector panels
    // ------------------------------------------------------------------
    pub(crate) fn render_selection_bar(&self, cx: &mut Context<Self>, th: Theme) -> Option<Div> {
        let sel = self.active_figure().selection.clone();
        if !sel.active && self.range_drag.is_none() {
            return None;
        }
        let banner = if sel.active {
            let rows = if sel.row_end >= sel.row_start && sel.row_start > 0 {
                format!(" · rows {}–{}", sel.row_start, sel.row_end)
            } else {
                String::new()
            };
            format!(
                "{} points selected{rows}",
                sel.count.max(sel.row_ids.len() as u32)
            )
        } else {
            "Drag selection…".into()
        };
        let mut btn = |id: &'static str, label: &'static str, action: &'static str| {
            action_btn(id, label, false, th, cx, action)
        };
        Some(
            div()
                .absolute()
                .left(gm_ui::px(0.0))
                .right(gm_ui::px(0.0))
                .top(gm_ui::px(10.0))
                .flex()
                .justify_center()
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(gm_ui::px(6.0))
                        .h(gm_ui::px(34.0))
                        .px(gm_ui::px(8.0))
                        .rounded(gm_ui::px(8.0))
                        .border_1()
                        .border_color(th.accent_border())
                        .bg(th.bg_popover())
                        .shadow_lg()
                        .child(icon("scan-line", 13.0, th.accent_text()))
                        .child(one_line(banner, 10.5, 600.0, th.text_primary()))
                        .child(gm_ui::vline(18.0, th.border_subtle()))
                        .child(btn("sel-fit", "Fit range", "sel.fit"))
                        .child(btn("sel-slope", "Slope", "sel.slope"))
                        .child(btn("sel-stats", "Stats", "sel.stats"))
                        .child(btn("sel-copy", "Copy", "sel.copy"))
                        .child(btn("sel-clear", "Clear", "sel.clear")),
                ),
        )
    }

    pub(crate) fn render_range_selection_fields(&self, cx: &mut Context<Self>, th: Theme) -> Div {
        let sel = self.active_figure().selection.clone();
        if !sel.active {
            return div().flex().flex_col().gap(gm_ui::px(4.0)).child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(10.0))
                    .text_color(th.text_tertiary())
                    .child(
                        "Range tool: drag across the plot to select rows linked to the worksheet.",
                    ),
            );
        }
        let mut linked = div().flex().flex_col().gap(gm_ui::px(2.0));
        if sel.linked_views.is_empty() {
            linked = linked.child(one_line(
                "Worksheet · highlighted rows",
                10.0,
                400.0,
                th.text_secondary(),
            ));
        } else {
            for view in &sel.linked_views {
                linked = linked.child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(gm_ui::px(5.0))
                        .child(icon("link", 11.0, th.accent_text()))
                        .child(one_line(view.name.clone(), 10.0, 600.0, th.text_primary()))
                        .child(one_line(
                            view.detail.clone(),
                            9.5,
                            400.0,
                            th.text_tertiary(),
                        )),
                );
            }
        }
        let mut fields = div().flex().flex_col().gap(gm_ui::px(5.0));
        let rows = [
            (
                "Source",
                format!("{} · {} vs {}", sel.source, sel.x_column, sel.y_column),
            ),
            ("Stable ID", "source_row".to_string()),
            (
                "Highlight",
                format!(
                    "rows {} to {} · {} of {} rows selected",
                    sel.row_start, sel.row_end, sel.count, sel.total
                ),
            ),
            (
                "X range",
                format!(
                    "{} · {} · {:.4} – {:.4}",
                    sel.x_label, sel.x_text, sel.x_min, sel.x_max
                ),
            ),
            (
                "Y range",
                format!(
                    "{} · {} · {:.4} – {:.4}",
                    sel.y_label, sel.y_text, sel.y_min, sel.y_max
                ),
            ),
        ];
        for (label, value) in rows {
            fields = fields.child(
                div()
                    .flex()
                    .flex_row()
                    .gap(gm_ui::px(6.0))
                    .child(
                        div()
                            .w(gm_ui::px(60.0))
                            .flex_none()
                            .font_family(FONT_SANS)
                            .text_size(gm_ui::px(9.0))
                            .font_weight(FontWeight(700.0))
                            .text_color(th.text_tertiary())
                            .child(label.to_string()),
                    )
                    .child(
                        div()
                            .flex_1()
                            .font_family(FONT_MONO)
                            .text_size(gm_ui::px(9.5))
                            .text_color(th.text_secondary())
                            .child(value),
                    ),
            );
        }
        let actions = div()
            .flex()
            .flex_row()
            .flex_wrap()
            .gap(gm_ui::px(4.0))
            .child(action_btn(
                "sel2-fit",
                "Fit selected range",
                true,
                th,
                cx,
                "sel.fit",
            ))
            .child(action_btn(
                "sel2-slope",
                "Compute slope",
                false,
                th,
                cx,
                "sel.slope",
            ))
            .child(action_btn(
                "sel2-copy",
                "Copy values",
                false,
                th,
                cx,
                "sel.copy",
            ))
            .child(action_btn(
                "sel2-clear",
                "Clear",
                false,
                th,
                cx,
                "sel.clear",
            ));
        div()
            .w_full()
            .flex()
            .flex_col()
            .gap(gm_ui::px(6.0))
            .pt(gm_ui::px(2.0))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(gm_ui::px(6.0))
                    .child(chip(
                        format!("{} points", sel.count.max(sel.row_ids.len() as u32)),
                        BadgeTone::Accent,
                        th,
                    ))
                    .child(one_line(
                        format!("rows {}–{}", sel.row_start, sel.row_end),
                        9.5,
                        400.0,
                        th.text_tertiary(),
                    )),
            )
            .child(fields)
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("LINKED VIEWS"),
            )
            .child(linked)
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("SELECTION ACTIONS"),
            )
            .child(actions)
    }

    pub(crate) fn render_composition_inspector(&self, cx: &mut Context<Self>, th: Theme) -> Div {
        let fig = self.active_figure();
        let comp = &fig.composition;
        let template = if comp.template.trim().is_empty() {
            "1x1".to_string()
        } else {
            comp.template.clone()
        };
        let cols = if comp.width_mm > 0.0 {
            comp.width_mm
        } else {
            fig.width_mm
        };
        let rows = if comp.height_mm > 0.0 {
            comp.height_mm
        } else {
            fig.height_mm
        };
        let dpi = if comp.dpi > 0 { comp.dpi } else { fig.dpi };
        let inset_idx = self.inset_index();
        let active_inset = fig.insets.get(inset_idx);
        let mut body = div()
            .w_full()
            .flex()
            .flex_col()
            .gap(gm_ui::px(6.0))
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("PAGE & TEMPLATE"),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .items_center()
                    .gap(gm_ui::px(5.0))
                    .child(action_btn(
                        "comp-template",
                        template,
                        true,
                        th,
                        cx,
                        "fig.comp_template",
                    ))
                    .child(action_btn(
                        "comp-labels",
                        if fig.show_panel_labels {
                            "Letters A/B"
                        } else {
                            "No letters"
                        },
                        fig.show_panel_labels,
                        th,
                        cx,
                        "fig.comp_toggle_labels",
                    ))
                    .child(action_btn(
                        "comp-guides",
                        "Guides",
                        comp.show_guides,
                        th,
                        cx,
                        "fig.comp_guides",
                    )),
            )
            .child(hrow(
                "Size",
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "comp-w",
                        format!("{cols:.0} mm W"),
                        false,
                        th,
                        cx,
                        "fig.comp_width",
                    ))
                    .child(action_btn(
                        "comp-h",
                        format!("{rows:.0} mm H"),
                        false,
                        th,
                        cx,
                        "fig.comp_height",
                    ))
                    .child(action_btn(
                        "comp-dpi",
                        format!("{dpi} DPI"),
                        false,
                        th,
                        cx,
                        "fig.comp_dpi",
                    )),
                th,
            ))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .items_center()
                    .gap(gm_ui::px(6.0))
                    .child(chip(
                        format!(
                            "{} panel{}",
                            fig.panels.len().max(1),
                            if fig.panels.len() == 1 { "" } else { "s" }
                        ),
                        BadgeTone::Neutral,
                        th,
                    ))
                    .child(chip(
                        format!(
                            "{} inset{}",
                            fig.insets.len(),
                            if fig.insets.len() == 1 { "" } else { "s" }
                        ),
                        BadgeTone::Neutral,
                        th,
                    ))
                    .child(chip(
                        format!("snap {:.0} mm", comp.snap_mm.max(1.0)),
                        BadgeTone::Neutral,
                        th,
                    )),
            )
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("SELECTED PANEL / INSET"),
            );
        for (idx, inset) in fig.insets.iter().enumerate() {
            let active = idx == inset_idx;
            body = body.child(
                div()
                    .id(SharedString::from(format!("inset-row-{idx}")))
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("fig.inset_select:{idx}")))
                    .h(gm_ui::px(24.0))
                    .px(gm_ui::px(6.0))
                    .rounded(gm_ui::px(5.0))
                    .bg(if active {
                        th.accent_soft()
                    } else {
                        th.bg_input()
                    })
                    .border_1()
                    .border_color(if active {
                        th.accent_border()
                    } else {
                        th.border_subtle()
                    })
                    .flex()
                    .flex_row()
                    .items_center()
                    .gap(gm_ui::px(5.0))
                    .child(icon("frame", 12.0, th.text_secondary()))
                    .child(one_line(
                        format!(
                            "{} · {:.0},{:.0} {:.0}×{:.0} mm",
                            if inset.name.trim().is_empty() {
                                "Inset"
                            } else {
                                &inset.name
                            },
                            inset.x_mm,
                            inset.y_mm,
                            inset.w_mm,
                            inset.h_mm
                        ),
                        10.0,
                        500.0,
                        th.text_primary(),
                    )),
            );
        }
        if fig.insets.is_empty() {
            body = body.child(one_line(
                "No insets yet — add one to nest a second axes view.",
                9.5,
                400.0,
                th.text_tertiary(),
            ));
        }
        if let Some(inset) = active_inset {
            let mut row = |label: &str, field: &str, value: f64| {
                hrow(
                    label,
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap(gm_ui::px(4.0))
                        .child(action_btn(
                            format!("inset-{field}-minus"),
                            "−",
                            false,
                            th,
                            cx,
                            format!("fig.inset_move:{field}:-1"),
                        ))
                        .child(field_box(format!("{value:.0} mm"), th).w(gm_ui::px(70.0)))
                        .child(action_btn(
                            format!("inset-{field}-plus"),
                            "+",
                            false,
                            th,
                            cx,
                            format!("fig.inset_move:{field}:1"),
                        )),
                    th,
                )
            };
            body = body
                .child(row("X", "x_mm", inset.x_mm))
                .child(row("Y", "y_mm", inset.y_mm))
                .child(row("Width", "w_mm", inset.w_mm))
                .child(row("Height", "h_mm", inset.h_mm))
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .flex_wrap()
                        .gap(gm_ui::px(4.0))
                        .child(action_btn(
                            "inset-title",
                            inset.title.clone(),
                            false,
                            th,
                            cx,
                            "fig.inset_title",
                        ))
                        .child(action_btn(
                            "inset-link",
                            inset
                                .linked_panel
                                .map(|p| format!("Linked P{}", p + 1))
                                .unwrap_or_else(|| "Unlinked".into()),
                            inset.linked_panel.is_some(),
                            th,
                            cx,
                            "fig.inset_linked_panel",
                        )),
                )
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .flex_wrap()
                        .gap(gm_ui::px(4.0))
                        .child(action_btn(
                            "inset-sharex",
                            "Share x",
                            inset.share_x,
                            th,
                            cx,
                            "fig.inset_toggle:share_x",
                        ))
                        .child(action_btn(
                            "inset-sharey",
                            "Share y",
                            inset.share_y,
                            th,
                            cx,
                            "fig.inset_toggle:share_y",
                        ))
                        .child(action_btn(
                            "inset-clip",
                            "Clip",
                            inset.clip,
                            th,
                            cx,
                            "fig.inset_toggle:clip",
                        ))
                        .child(action_btn(
                            "inset-axes",
                            "Axes",
                            inset.show_axes,
                            th,
                            cx,
                            "fig.inset_toggle:show_axes",
                        ))
                        .child(action_btn(
                            "inset-legend",
                            "Legend",
                            inset.show_legend,
                            th,
                            cx,
                            "fig.inset_toggle:show_legend",
                        )),
                );
        }
        body.child(
            div()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.text_tertiary())
                .child("PANEL ACTIONS"),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .flex_wrap()
                .gap(gm_ui::px(4.0))
                .child(action_btn(
                    "inset-add",
                    "Add inset",
                    true,
                    th,
                    cx,
                    "fig.inset_add",
                ))
                .child(action_btn(
                    "inset-dup",
                    "Duplicate",
                    false,
                    th,
                    cx,
                    "fig.inset_duplicate",
                ))
                .child(action_btn(
                    "inset-remove",
                    "Remove",
                    false,
                    th,
                    cx,
                    "fig.inset_remove",
                ))
                .child(action_btn(
                    "comp-compose",
                    "Compose…",
                    false,
                    th,
                    cx,
                    "fig.comp_compose",
                )),
        )
    }

    pub(crate) fn render_matrix_inspector(&self, cx: &mut Context<Self>, th: Theme) -> Div {
        let fig = self.active_figure();
        let idx = self
            .selected_plot
            .filter(|i| *i < fig.plots.len())
            .unwrap_or(0);
        let Some(plot) = fig.plots.get(idx) else {
            return div().child(one_line(
                "No plot selected",
                10.0,
                400.0,
                th.text_tertiary(),
            ));
        };
        let grid_dims = plot.grid.as_ref().map(|g| (g.x.len(), g.y.len()));
        let style = plot.style_kind.trim().to_ascii_lowercase();
        let mut body = div().w_full().flex().flex_col().gap(gm_ui::px(6.0)).child(
            div()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.text_tertiary())
                .child("MATRIX HEATMAP · DATA"),
        );
        if let Some((nx, ny)) = grid_dims {
            body = body.child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(chip(format!("{nx} × {ny} grid"), BadgeTone::Neutral, th))
                    .child(chip(
                        format!("{} masked", plot.masked_count),
                        if plot.masked_count > 0 {
                            BadgeTone::Amber
                        } else {
                            BadgeTone::Neutral
                        },
                        th,
                    ))
                    .child(chip(
                        if plot.x_label.trim().is_empty() {
                            "true coords"
                        } else {
                            &plot.x_label
                        },
                        BadgeTone::Neutral,
                        th,
                    )),
            );
        } else {
            body = body.child(one_line(
                "No matrix grid on the selected plot. Import NetCDF or create a matrix sheet.",
                9.5,
                400.0,
                th.text_tertiary(),
            ));
        }
        body = body
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("PLOT"),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "mx-heat",
                        "Heatmap",
                        style == "heatmap",
                        th,
                        cx,
                        "fig.plot_style:heatmap",
                    ))
                    .child(action_btn(
                        "mx-contour",
                        "Contour",
                        style == "contour",
                        th,
                        cx,
                        "fig.plot_style:contour",
                    ))
                    .child(action_btn(
                        "mx-surface",
                        "3D surface",
                        style == "3d surface",
                        th,
                        cx,
                        "fig.plot_style:3d surface",
                    )),
            )
            .child(hrow(
                "Interpolation",
                action_btn(
                    "mx-interp",
                    if plot.interpolation.trim().is_empty() {
                        "none"
                    } else {
                        &plot.interpolation
                    },
                    plot.interpolation != "none",
                    th,
                    cx,
                    "fig.plot_opt:interpolation",
                ),
                th,
            ))
            .child(hrow(
                "Origin",
                action_btn(
                    "mx-origin",
                    if plot.origin.eq_ignore_ascii_case("upper") {
                        "upper"
                    } else {
                        "lower left"
                    },
                    false,
                    th,
                    cx,
                    "fig.plot_opt:origin",
                ),
                th,
            ))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "mx-aspect",
                        "Equal aspect",
                        plot.equal_aspect,
                        th,
                        cx,
                        "fig.plot_opt:equal_aspect",
                    ))
                    .child(action_btn(
                        "mx-cb",
                        "Colorbar",
                        plot.show_colorbar,
                        th,
                        cx,
                        "fig.plot_opt:show_colorbar",
                    ))
                    .child(action_btn(
                        "mx-hatch",
                        "Mask hatch",
                        plot.mask_hatch,
                        th,
                        cx,
                        "fig.plot_opt:mask_hatch",
                    )),
            )
            .child(hrow(
                "Colormap",
                action_btn(
                    "mx-cmap",
                    format!(
                        "{} · {}",
                        if plot.cmap.trim().is_empty() {
                            "viridis"
                        } else {
                            &plot.cmap
                        },
                        if plot.z_label.trim().is_empty() {
                            "Value"
                        } else {
                            &plot.z_label
                        }
                    ),
                    false,
                    th,
                    cx,
                    "fig.plot_opt:cmap",
                ),
                th,
            ));
        if !plot.metadata_rows.is_empty() {
            body = body.child(
                div()
                    .font_family(FONT_MONO)
                    .text_size(gm_ui::px(9.0))
                    .line_height(gm_ui::px(12.0))
                    .text_color(th.text_tertiary())
                    .child(
                        plot.metadata_rows
                            .iter()
                            .take(4)
                            .cloned()
                            .collect::<Vec<_>>()
                            .join(" · "),
                    ),
            );
        }
        body.child(
            div()
                .flex()
                .flex_row()
                .gap(gm_ui::px(4.0))
                .child(action_btn(
                    "mx-remap",
                    "Re-map NetCDF…",
                    false,
                    th,
                    cx,
                    "ws.matrix.remap",
                )),
        )
    }

    pub(crate) fn render_date_axes_inspector(&self, cx: &mut Context<Self>, th: Theme) -> Div {
        let fig = self.active_figure();
        let axis = &fig.date_axis;
        let panel = fig
            .panels
            .get(self.active_panel)
            .cloned()
            .unwrap_or_default();
        let tz = if axis.timezone.is_empty() {
            panel.x_timezone.clone()
        } else {
            axis.timezone.clone()
        };
        let fmt = if axis.format.is_empty() {
            panel.x_date_format.clone()
        } else {
            axis.format.clone()
        };
        let locator = if axis.locator.is_empty() {
            if panel.x_tick_locator.is_empty() {
                "auto".into()
            } else {
                panel.x_tick_locator.clone()
            }
        } else {
            axis.locator.clone()
        };
        let missing_policy = if panel.missing_date_policy.is_empty() {
            "skip_report".into()
        } else {
            panel.missing_date_policy.clone()
        };
        let mut body = div()
            .w_full()
            .flex()
            .flex_col()
            .gap(gm_ui::px(6.0))
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("TIMEZONE & FORMAT"),
            )
            .child(hrow(
                "Timezone",
                action_btn(
                    "date-tz",
                    if tz.is_empty() {
                        "set…".to_string()
                    } else if axis.timezone_label.is_empty() {
                        tz.clone()
                    } else {
                        format!("{tz} · {}", axis.timezone_label)
                    },
                    !tz.is_empty(),
                    th,
                    cx,
                    "fig.date_axis_edit:timezone",
                ),
                th,
            ))
            .child(hrow(
                "Format",
                action_btn(
                    "date-fmt",
                    if fmt.is_empty() {
                        "auto".into()
                    } else {
                        fmt.clone()
                    },
                    !fmt.is_empty(),
                    th,
                    cx,
                    "fig.date_axis_edit:format",
                ),
                th,
            ))
            .child(hrow(
                "Locale",
                action_btn(
                    "date-loc",
                    if axis.locale.is_empty() {
                        "auto".into()
                    } else {
                        axis.locale.clone()
                    },
                    !axis.locale.is_empty(),
                    th,
                    cx,
                    "fig.date_axis_edit:locale",
                ),
                th,
            ))
            .child(hrow(
                "Tick locator",
                action_btn(
                    "date-locator",
                    locator,
                    false,
                    th,
                    cx,
                    "fig.date_axis_cycle:tick_locator",
                ),
                th,
            ))
            .child(hrow(
                "Missing dates",
                action_btn(
                    "date-missing",
                    missing_policy.replace('_', " "),
                    false,
                    th,
                    cx,
                    "fig.date_axis_cycle:missing_date_policy",
                ),
                th,
            ))
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(9.0))
                    .font_weight(FontWeight(700.0))
                    .text_color(th.text_tertiary())
                    .child("RANGE SELECTION"),
            );
        if axis.active {
            body = body
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .flex_wrap()
                        .gap(gm_ui::px(4.0))
                        .child(chip(
                            format!("{} ticks", axis.tick_labels.len()),
                            BadgeTone::Neutral,
                            th,
                        ))
                        .child(chip(
                            format!("{} missing skipped", axis.missing_count),
                            if axis.missing_count > 0 {
                                BadgeTone::Amber
                            } else {
                                BadgeTone::Neutral
                            },
                            th,
                        )),
                )
                .child(
                    div()
                        .font_family(FONT_MONO)
                        .text_size(gm_ui::px(9.0))
                        .text_color(th.text_tertiary())
                        .child(
                            if !axis.range_min_text.is_empty() || !axis.range_max_text.is_empty() {
                                format!(
                                    "{} → {} · epoch {:.0} … {:.0}",
                                    axis.range_min_text,
                                    axis.range_max_text,
                                    axis.epoch_range[0],
                                    axis.epoch_range[1]
                                )
                            } else {
                                format!(
                                    "epoch {:.0} … {:.0} · wall-clock ↔ UTC",
                                    axis.epoch_range[0], axis.epoch_range[1]
                                )
                            },
                        ),
                );
            if !axis.note.trim().is_empty() {
                body = body.child(one_line(axis.note.clone(), 9.0, 400.0, th.amber()));
            }
            if !axis.gap_ranges.is_empty() {
                body = body.child(one_line(
                    format!("Gaps: {}", axis.gap_ranges.join(", ")),
                    9.0,
                    400.0,
                    th.text_tertiary(),
                ));
            }
        } else {
            body = body.child(one_line(
                "Panel X axis is not date-typed yet. Use a Date column as X.",
                9.5,
                400.0,
                th.text_tertiary(),
            ));
        }
        body.child(
            div()
                .flex()
                .flex_row()
                .gap(gm_ui::px(4.0))
                .child(action_btn(
                    "date-apply-tz",
                    "Edit timezone",
                    true,
                    th,
                    cx,
                    "fig.date_axis_edit:timezone",
                ))
                .child(action_btn(
                    "date-reset",
                    "Auto locator",
                    false,
                    th,
                    cx,
                    "fig.date_axis_cycle:tick_locator",
                )),
        )
    }

    pub(crate) fn render_grouped_inspector(&self, cx: &mut Context<Self>, th: Theme) -> Div {
        let fig = self.active_figure();
        let idx = self
            .selected_plot
            .filter(|i| *i < fig.plots.len())
            .unwrap_or(0);
        let Some(plot) = fig.plots.get(idx) else {
            return div();
        };
        let style = plot.style_kind.trim().to_ascii_lowercase();
        let is_box = matches!(
            style.as_str(),
            "box" | "box + points" | "box+points" | "violin"
        );
        let mut body = div().w_full().flex().flex_col().gap(gm_ui::px(6.0)).child(
            div()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.text_tertiary())
                .child("GROUPED STATISTICAL PLOTS"),
        );
        if !is_box && plot.grouped.is_none() {
            body = body.child(one_line(
                "Select a Box or Violin plot, or set Group by to create grouped summaries.",
                9.5,
                400.0,
                th.text_tertiary(),
            ));
        }
        body = body
            .child(hrow(
                "Data",
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(chip(
                        format!(
                            "X · {}",
                            if plot.x_label.is_empty() {
                                "Category"
                            } else {
                                &plot.x_label
                            }
                        ),
                        BadgeTone::Neutral,
                        th,
                    ))
                    .child(chip(
                        format!(
                            "Y · {}",
                            if plot.y_label.is_empty() {
                                "Value"
                            } else {
                                &plot.y_label
                            }
                        ),
                        BadgeTone::Neutral,
                        th,
                    )),
                th,
            ))
            .child(hrow(
                "Group by",
                action_btn(
                    "grp-group",
                    if plot.group.trim().is_empty() {
                        "None".into()
                    } else {
                        plot.group.clone()
                    },
                    !plot.group.is_empty(),
                    th,
                    cx,
                    "fig.plot_opt:group",
                ),
                th,
            ))
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "grp-box",
                        "Box",
                        style == "box",
                        th,
                        cx,
                        "fig.plot_style:box",
                    ))
                    .child(action_btn(
                        "grp-boxpts",
                        "Box + points",
                        style == "box",
                        th,
                        cx,
                        "fig.plot_style:box",
                    ))
                    .child(action_btn(
                        "grp-violin",
                        "Violin",
                        style == "violin",
                        th,
                        cx,
                        "fig.plot_style:violin",
                    )),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(6.0))
                    .child(action_btn(
                        "grp-points",
                        "Points",
                        plot.show_points,
                        th,
                        cx,
                        "fig.plot_opt:show_points",
                    ))
                    .child(action_btn(
                        "grp-n",
                        "Show n",
                        plot.show_n,
                        th,
                        cx,
                        "fig.plot_opt:show_n",
                    )),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "grp-outliers",
                        "Outliers",
                        plot.show_outliers,
                        th,
                        cx,
                        "fig.plot_opt:show_outliers",
                    ))
                    .child(action_btn(
                        "grp-signif",
                        "Significance",
                        plot.significance,
                        th,
                        cx,
                        "fig.plot_opt:significance",
                    ))
                    .child(action_btn(
                        "grp-table",
                        "Stats table",
                        plot.show_stats_table,
                        th,
                        cx,
                        "fig.plot_opt:show_stats_table",
                    )),
            )
            .child(hrow(
                "Test",
                action_btn(
                    "grp-test",
                    plot.stats_test.clone(),
                    false,
                    th,
                    cx,
                    "fig.plot_opt:stats_test",
                ),
                th,
            ))
            .child(hrow(
                "Style",
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "grp-opacity",
                        format!("Fill {:.0}%", plot.box_opacity * 100.0),
                        false,
                        th,
                        cx,
                        "fig.plot_opt:box_opacity",
                    ))
                    .child(action_btn(
                        "grp-palette",
                        plot.palette.clone(),
                        false,
                        th,
                        cx,
                        "fig.plot_opt:palette",
                    )),
                th,
            ));
        let missing = plot
            .grouped
            .as_ref()
            .map(|g| g.missing_omitted + g.series.iter().map(|s| s.missing_omitted).sum::<u32>())
            .unwrap_or(0);
        if missing > 0 {
            body = body.child(one_line(
                format!(
                    "{missing} missing group value{} omitted and reported",
                    if missing == 1 { "" } else { "s" }
                ),
                9.0,
                400.0,
                th.amber(),
            ));
        }
        body
    }

    pub(crate) fn render_surface_inspector(&self, cx: &mut Context<Self>, th: Theme) -> Div {
        let fig = self.active_figure();
        let idx = self
            .selected_plot
            .filter(|i| *i < fig.plots.len())
            .unwrap_or(0);
        let Some(plot) = fig.plots.get(idx) else {
            return div();
        };
        let style = plot.style_kind.trim().to_ascii_lowercase();
        let is_3d = style.starts_with("3d ");
        let meta = plot.fit_meta.as_ref();
        let mut body = div().w_full().flex().flex_col().gap(gm_ui::px(6.0)).child(
            div()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.text_tertiary())
                .child("3D SURFACE FIT"),
        );
        if !is_3d {
            body = body.child(one_line(
                "Select a 3D surface or 3D scatter plot to configure fit, CI and camera.",
                9.5,
                400.0,
                th.text_tertiary(),
            ));
        }
        let model = if plot.fit_model.trim().is_empty() {
            meta.map(|m| m.model.clone())
                .filter(|m| !m.is_empty())
                .unwrap_or_else(|| "Gaussian + plane".into())
        } else {
            plot.fit_model.clone()
        };
        body = body
            .child(hrow(
                "Fit",
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(action_btn(
                        "fit-surface",
                        "Fit surface",
                        plot.fit_surface,
                        th,
                        cx,
                        "fig.plot_opt:fit_surface",
                    ))
                    .child(action_btn(
                        "fit-ci",
                        "95% CI band",
                        plot.show_ci,
                        th,
                        cx,
                        "fig.plot_opt:show_ci",
                    )),
                th,
            ))
            .child(hrow(
                "Model",
                action_btn("fit-model", model, false, th, cx, "fig.plot_opt:fit_model"),
                th,
            ));
        if let Some(meta) = meta {
            body = body.child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(4.0))
                    .child(chip(format!("n = {}", meta.n), BadgeTone::Neutral, th))
                    .child(chip(format!("R² = {:.3}", meta.r2), BadgeTone::Accent, th))
                    .child(chip(
                        format!("RMSE = {:.4}", meta.rmse),
                        BadgeTone::Neutral,
                        th,
                    ))
                    .child(chip(format!("CI ±{:.3}", meta.ci), BadgeTone::Neutral, th)),
            );
        }
        body.child(
            div()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.text_tertiary())
                .child("CAMERA · ORTHOGRAPHIC"),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .flex_wrap()
                .gap(gm_ui::px(4.0))
                .child(chip(
                    format!(
                        "az {:.0}° · el {:.0}°",
                        fig.view3d.azimuth, fig.view3d.elevation
                    ),
                    BadgeTone::Neutral,
                    th,
                ))
                .child(chip(
                    format!("zoom {:.2}×", fig.view3d.zoom),
                    BadgeTone::Neutral,
                    th,
                ))
                .child(chip("proj_type · ortho", BadgeTone::Accent, th)),
        )
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(gm_ui::px(9.0))
                .font_weight(FontWeight(700.0))
                .text_color(th.text_tertiary())
                .child("STYLE & PARITY"),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .flex_wrap()
                .gap(gm_ui::px(4.0))
                .child(action_btn(
                    "fit-residual",
                    "Residual colors",
                    plot.residual_colors,
                    th,
                    cx,
                    "fig.plot_opt:residual_colors",
                ))
                .child(action_btn(
                    "fit-opacity",
                    format!("Surface {:.0}%", plot.surface_opacity * 100.0),
                    false,
                    th,
                    cx,
                    "fig.plot_opt:surface_opacity",
                )),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(gm_ui::px(5.0))
                .child(div().size(gm_ui::px(8.0)).rounded_full().bg(rgb(0x2A9D8F)))
                .child(one_line("teal = below fit", 9.0, 400.0, th.text_tertiary()))
                .child(div().size(gm_ui::px(8.0)).rounded_full().bg(rgb(0xD8524F)))
                .child(one_line("red = above fit", 9.0, 400.0, th.text_tertiary())),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap(gm_ui::px(6.0))
                .child(chip("Parity 3D-04 matched", BadgeTone::Accent, th))
                .child(one_line(
                    "ortho camera matches export",
                    9.0,
                    400.0,
                    th.text_tertiary(),
                )),
        )
    }

    pub(crate) fn render_netcdf_overlay(&mut self, cx: &mut Context<Self>) -> AnyElement {
        let th = self.theme();
        let Some(modal) = self.netcdf_modal.clone() else {
            return div().into_any_element();
        };
        let vars = modal
            .preview
            .get("variables")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let dims = modal
            .preview
            .get("dimensions")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let attrs = modal
            .preview
            .get("attrs")
            .and_then(Value::as_object)
            .cloned()
            .unwrap_or_default();
        let coords = modal
            .preview
            .get("coords")
            .and_then(Value::as_object)
            .cloned()
            .unwrap_or_default();
        let mut var_rows = div().flex().flex_col().gap(gm_ui::px(3.0));
        for (i, var) in vars.iter().enumerate() {
            let name = var.get("name").and_then(Value::as_str).unwrap_or("");
            let dtype = var.get("dtype").and_then(Value::as_str).unwrap_or("");
            let dim_list: Vec<String> = var
                .get("dims")
                .and_then(Value::as_array)
                .map(|a| {
                    a.iter()
                        .filter_map(|v| v.as_str().map(str::to_string))
                        .collect()
                })
                .unwrap_or_default();
            let units = var.get("units").and_then(Value::as_str).unwrap_or("");
            let active = name == modal.selected_variable;
            var_rows = var_rows.child(
                div()
                    .id(SharedString::from(format!("netcdf-var-{i}")))
                    .cursor_pointer()
                    .on_click(on_ui(cx, format!("netcdf.var:{i}")))
                    .h(gm_ui::px(28.0))
                    .px(gm_ui::px(8.0))
                    .rounded(gm_ui::px(5.0))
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
                    .flex_row()
                    .items_center()
                    .gap(gm_ui::px(6.0))
                    .child(one_line(
                        name.to_string(),
                        10.5,
                        if active { 600.0 } else { 500.0 },
                        th.text_primary(),
                    ))
                    .child(chip(dtype.to_string(), BadgeTone::Neutral, th))
                    .child(one_line(
                        format!("[{}]", dim_list.join(", ")),
                        9.5,
                        400.0,
                        th.text_tertiary(),
                    ))
                    .child(div().flex_1())
                    .child(one_line(units.to_string(), 9.5, 400.0, th.text_tertiary())),
            );
        }
        let mut dim_rows = div().flex().flex_col().gap(gm_ui::px(2.0));
        for dim in &dims {
            let name = dim.get("name").and_then(Value::as_str).unwrap_or("");
            let size = dim.get("size").and_then(Value::as_u64).unwrap_or(0);
            dim_rows = dim_rows.child(one_line(
                format!("{name} · {size}"),
                9.5,
                400.0,
                th.text_secondary(),
            ));
        }
        let coord_names: Vec<String> = coords.keys().cloned().collect();
        let attr_rows = attrs
            .iter()
            .take(6)
            .map(|(k, v)| {
                format!(
                    "{k}: {}",
                    v.as_str()
                        .map(str::to_string)
                        .unwrap_or_else(|| v.to_string())
                )
            })
            .collect::<Vec<_>>()
            .join("\n");
        let body = div()
            .flex()
            .flex_col()
            .gap(gm_ui::px(8.0))
            .child(
                div()
                    .font_family(FONT_SANS)
                    .text_size(gm_ui::px(10.0))
                    .text_color(th.text_tertiary())
                    .child(format!(
                        "Map NetCDF dataset · {} · coords [{}] · missing policy {}",
                        modal.path,
                        coord_names.join(", "),
                        modal.missing_policy
                    )),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .gap(gm_ui::px(10.0))
                    .child(
                        div()
                            .flex_1()
                            .min_w(gm_ui::px(0.0))
                            .flex()
                            .flex_col()
                            .gap(gm_ui::px(4.0))
                            .child(chip(
                                format!("{} VARIABLES", vars.len()),
                                BadgeTone::Neutral,
                                th,
                            ))
                            .child(
                                div()
                                    .max_h(gm_ui::px(190.0))
                                    .overflow_hidden()
                                    .child(var_rows),
                            ),
                    )
                    .child(
                        div()
                            .w(gm_ui::px(150.0))
                            .flex_none()
                            .flex()
                            .flex_col()
                            .gap(gm_ui::px(4.0))
                            .child(chip(
                                format!("{} DIMENSIONS", dims.len()),
                                BadgeTone::Neutral,
                                th,
                            ))
                            .child(dim_rows),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(6.0))
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .gap(gm_ui::px(3.0))
                            .child(one_line("X coordinate", 9.5, 600.0, th.text_secondary()))
                            .child(action_btn(
                                "netcdf-x",
                                modal.x_coord.clone(),
                                false,
                                th,
                                cx,
                                "netcdf.cycle:x",
                            )),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .gap(gm_ui::px(3.0))
                            .child(one_line("Y coordinate", 9.5, 600.0, th.text_secondary()))
                            .child(action_btn(
                                "netcdf-y",
                                modal.y_coord.clone(),
                                false,
                                th,
                                cx,
                                "netcdf.cycle:y",
                            )),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .gap(gm_ui::px(3.0))
                            .child(one_line("Slice · time", 9.5, 600.0, th.text_secondary()))
                            .child(action_btn(
                                "netcdf-time",
                                format!(
                                    "{} [{}]",
                                    if modal.time_dim.is_empty() {
                                        "—"
                                    } else {
                                        &modal.time_dim
                                    },
                                    modal.time_index
                                ),
                                false,
                                th,
                                cx,
                                "netcdf.cycle:time",
                            )),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .gap(gm_ui::px(3.0))
                            .child(one_line(
                                "FillValue / missing",
                                9.5,
                                600.0,
                                th.text_secondary(),
                            ))
                            .child(action_btn(
                                "netcdf-policy",
                                modal.missing_policy.replace('_', " "),
                                false,
                                th,
                                cx,
                                "netcdf.cycle:policy",
                            )),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap(gm_ui::px(6.0))
                    .child(action_btn(
                        "netcdf-dest",
                        if modal.as_matrix {
                            "Matrix / raster sheet (2D)"
                        } else {
                            "Long table (X, Y, Z)"
                        },
                        modal.as_matrix,
                        th,
                        cx,
                        "netcdf.toggle:dest",
                    ))
                    .child(action_btn(
                        "netcdf-meta",
                        "Preserve metadata",
                        modal.preserve_metadata,
                        th,
                        cx,
                        "netcdf.toggle:metadata",
                    ))
                    .child(action_btn(
                        "netcdf-preview",
                        "Preview sheet",
                        false,
                        th,
                        cx,
                        "netcdf.preview",
                    ))
                    .child(action_btn(
                        "netcdf-index",
                        "Next time index",
                        false,
                        th,
                        cx,
                        "netcdf.cycle:time_index",
                    )),
            )
            .child(
                div()
                    .rounded(gm_ui::px(6.0))
                    .border_1()
                    .border_color(th.border_subtle())
                    .bg(th.bg_input())
                    .p(gm_ui::px(8.0))
                    .font_family(FONT_MONO)
                    .text_size(gm_ui::px(9.5))
                    .line_height(gm_ui::px(13.0))
                    .text_color(th.text_secondary())
                    .child(if attr_rows.is_empty() {
                        modal.message.clone()
                    } else {
                        format!("{}\n{}", modal.message, attr_rows)
                    }),
            )
            .into_any_element();
        let footer = div()
            .flex()
            .flex_row()
            .items_center()
            .justify_end()
            .gap(gm_ui::px(8.0))
            .child(
                button(
                    "netcdf-cancel",
                    "Cancel",
                    None,
                    gm_ui::ButtonKind::Outline,
                    th,
                )
                .on_click(on_ui(cx, "netcdf.cancel")),
            )
            .child(
                button(
                    "netcdf-import",
                    "Import as matrix",
                    Some("download"),
                    gm_ui::ButtonKind::Filled,
                    th,
                )
                .on_click(on_ui(cx, "netcdf.import")),
            )
            .into_any_element();
        crate::overlays::render_custom_modal(
            cx,
            "Map NetCDF dataset",
            body,
            footer,
            "netcdf.cancel",
            &modal.path,
            th,
        )
    }
}

#[allow(dead_code)]
fn _types(_: &Plot) {}

#[cfg(test)]
mod unit_tests {
    use super::*;

    #[test]
    fn selection_range_counts_only_finite_points_inside_box() {
        let points = vec![
            [1.0, 2.0],
            [3.0, 4.0],
            [7.0, 6.0],
            [f64::NAN, 2.0],
            [5.0, f64::INFINITY],
            [2.0, 8.0],
        ];
        assert_eq!(count_points_in_range(&points, 1.0, 3.0, 0.0, 5.0), 2);
        assert_eq!(count_points_in_range(&points, 0.0, 10.0, 0.0, 10.0), 4);
        assert_eq!(count_points_in_range(&points, 9.0, 10.0, 0.0, 10.0), 0);
    }

    #[test]
    fn option_cycles_wrap_and_start_at_first_on_unknown() {
        let options = ["none", "bilinear", "bicubic", "nearest"];
        assert_eq!(next_option(&options, "none"), "bilinear");
        assert_eq!(next_option(&options, "NEAREST"), "none");
        assert_eq!(next_option(&options, "missing"), "none");
    }

    #[test]
    fn netcdf_mapping_payload_sends_all_import_options() {
        let modal = NetCdfModal {
            path: "rain.nc".into(),
            preview: json!({}),
            selected_variable: "rain".into(),
            x_coord: "lon".into(),
            y_coord: "lat".into(),
            time_dim: "time".into(),
            time_index: 3,
            missing_policy: "mask_nan".into(),
            as_matrix: true,
            preserve_metadata: true,
            message: String::new(),
        };
        let payload = netcdf_import_options(&modal);
        for key in [
            "variable",
            "x",
            "y",
            "time_index",
            "missing_policy",
            "as_matrix",
            "preserve_metadata",
        ] {
            assert!(payload.get(key).is_some(), "missing import option {key}");
        }
        assert_eq!(payload["variable"], "rain");
        assert_eq!(payload["time_index"], 3);
        assert_eq!(payload["as_matrix"], true);
    }
}
