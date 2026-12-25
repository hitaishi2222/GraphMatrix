use gm_app::{AppOptions, MenuId, Workspace};
use gm_bridge::{AppSnapshot, BridgeClient};

fn parse_workspace(value: &str) -> Option<Workspace> {
    match value.to_lowercase().as_str() {
        "figure" => Some(Workspace::Figure),
        "worksheet" => Some(Workspace::Worksheet),
        "explorer" => Some(Workspace::Explorer),
        "analysis" => Some(Workspace::Analysis),
        "console" => Some(Workspace::Console),
        "timeline" => Some(Workspace::Timeline),
        _ => None,
    }
}

fn parse_menu(value: &str) -> Option<MenuId> {
    match value.to_lowercase().as_str() {
        "file" => Some(MenuId::File),
        "edit" => Some(MenuId::Edit),
        "data" => Some(MenuId::Data),
        "graph" => Some(MenuId::Graph),
        "analyze" => Some(MenuId::Analyze),
        "export" => Some(MenuId::Export),
        "view" => Some(MenuId::View),
        "tools" => Some(MenuId::Tools),
        "help" => Some(MenuId::Help),
        _ => None,
    }
}

fn parse_args() -> (AppOptions, Option<String>) {
    let mut options = AppOptions::default();
    let mut project_path = None;
    let mut args = std::env::args().skip(1);
    let mut inspector_collapsed = false;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--workspace" | "-w" => {
                if let Some(v) = args.next() {
                    options.workspace = parse_workspace(&v);
                }
            }
            "--theme" => {
                if let Some(v) = args.next() {
                    options.light = v.eq_ignore_ascii_case("light");
                }
            }
            "--light" => options.light = true,
            "--dark" => options.light = false,
            "--collapsed" | "--no-inspector" => inspector_collapsed = true,
            "--menu" => {
                if let Some(v) = args.next() {
                    options.menu = parse_menu(&v);
                }
            }
            "--menu-graph" => options.menu = Some(MenuId::Graph),
            "--export" | "--export-dialog" => options.export_dialog = true,
            "--format" => {
                if let Some(v) = args.next() {
                    options.format = v.parse::<usize>().ok();
                }
            }
            "--tab" => {
                if let Some(v) = args.next() {
                    options.graph_tab = v.parse::<usize>().ok();
                }
            }
            "--no-readout" => options.show_readout = Some(false),
            "--zoom" => {
                if let Some(v) = args.next() {
                    options.zoom = v.parse::<u32>().ok();
                }
            }
            "--pan" => {
                if let Some(v) = args.next() {
                    if let Some((x, y)) = v.split_once(',') {
                        if let (Ok(x), Ok(y)) = (x.parse::<f32>(), y.parse::<f32>()) {
                            options.pan = Some((x, y));
                        }
                    }
                }
            }
            "--page-zoom" => {
                if let Some(v) = args.next() {
                    options.page_zoom = v.parse::<f32>().ok();
                }
            }
            "--page-pan" => {
                if let Some(v) = args.next() {
                    if let Some((x, y)) = v.split_once(',') {
                        if let (Ok(x), Ok(y)) = (x.parse::<f32>(), y.parse::<f32>()) {
                            options.page_pan = Some((x, y));
                        }
                    }
                }
            }
            other if !other.starts_with('-') && project_path.is_none() => {
                project_path = Some(other.to_string());
            }
            _ => {}
        }
    }
    options.inspector_collapsed = inspector_collapsed;
    (options, project_path)
}

fn snapshot_from_result(result: serde_json::Value) -> Option<AppSnapshot> {
    let value = result.get("snapshot")?.clone();
    serde_json::from_value(value).ok()
}

fn try_bridge(
    project_path: Option<&str>,
    demo: bool,
) -> Option<(AppSnapshot, BridgeClient)> {
    let mut client = BridgeClient::spawn().ok()?;
    client.handshake().ok()?;
    let snapshot = if let Some(path) = project_path {
        let result = client
            .request("project.open", serde_json::json!({ "path": path }))
            .ok()?;
        snapshot_from_result(result)?
    } else if demo {
        client.full_snapshot().ok()?
    } else {
        let result = client.request("project.new", serde_json::json!({})).ok()?;
        snapshot_from_result(result)?
    };
    Some((snapshot, client))
}

fn wants_demo_snapshot(options: &AppOptions) -> bool {
    options.workspace.is_some()
        || options.workspace_name.is_some()
        || options.menu.is_some()
        || options.export_dialog
        || options.format.is_some()
        || options.graph_tab.is_some()
        || options.show_readout.is_some()
        || options.zoom.is_some()
        || options.pan.is_some()
        || options.page_zoom.is_some()
        || options.page_pan.is_some()
}

fn main() {
    let (options, project_path) = parse_args();
    let demo = project_path.is_none() && wants_demo_snapshot(&options);
    let use_bridge = std::env::var("GRAPHMATRIX_NO_BRIDGE")
        .map(|v| !(v == "1" || v == "true"))
        .unwrap_or(true);
    let (snapshot, bridge) = if use_bridge {
        match try_bridge(project_path.as_deref(), demo) {
            Some((snapshot, client)) => {
                eprintln!(
                    "graphmatrix-gpui: connected to Python bridge (revision {})",
                    snapshot.revision
                );
                (Some(snapshot), Some(client))
            }
            None => {
                eprintln!(
                    "graphmatrix-gpui: Python bridge unavailable, using embedded {} snapshot",
                    if demo { "demo" } else { "empty" }
                );
                let fallback = if demo {
                    gm_bridge::demo_snapshot()
                } else {
                    gm_bridge::empty_snapshot()
                };
                (Some(fallback), None)
            }
        }
    } else {
        let fallback = if demo {
            gm_bridge::demo_snapshot()
        } else {
            gm_bridge::empty_snapshot()
        };
        (Some(fallback), None)
    };
    gm_app::open_app(snapshot, options, bridge);
}
