#![cfg_attr(windows, windows_subsystem = "windows")]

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

fn parse_args() -> (AppOptions, Option<String>, bool) {
    let mut options = AppOptions::default();
    let mut project_path = None;
    let mut smoke_test = false;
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
            "--demo" => options.demo = true,
            "--zen" => options.zen = true,
            "--smoke-test" => smoke_test = true,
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
                if let Some(v) = args.next()
                    && let Some((x, y)) = v.split_once(',')
                    && let (Ok(x), Ok(y)) = (x.parse::<f32>(), y.parse::<f32>())
                {
                    options.pan = Some((x, y));
                }
            }
            "--page-zoom" => {
                if let Some(v) = args.next() {
                    options.page_zoom = v.parse::<f32>().ok();
                }
            }
            "--page-pan" => {
                if let Some(v) = args.next()
                    && let Some((x, y)) = v.split_once(',')
                    && let (Ok(x), Ok(y)) = (x.parse::<f32>(), y.parse::<f32>())
                {
                    options.page_pan = Some((x, y));
                }
            }
            other if !other.starts_with('-') && project_path.is_none() => {
                project_path = Some(other.to_string());
            }
            _ => {}
        }
    }
    options.inspector_collapsed = inspector_collapsed;
    if std::env::var("GRAPHMATRIX_DEMO")
        .map(|v| v == "1" || v.eq_ignore_ascii_case("true"))
        .unwrap_or(false)
    {
        options.demo = true;
    }
    (options, project_path, smoke_test)
}

fn snapshot_from_result(result: serde_json::Value) -> Option<AppSnapshot> {
    let value = result.get("snapshot")?.clone();
    serde_json::from_value(value).ok()
}

fn connect_bridge(
    project_path: Option<&str>,
    demo: bool,
) -> Result<(AppSnapshot, BridgeClient), String> {
    let mut client = BridgeClient::spawn()?;
    client.handshake()?;
    let snapshot = if let Some(path) = project_path {
        let result = client.request("project.open", serde_json::json!({ "path": path }))?;
        snapshot_from_result(result)
            .ok_or_else(|| "bridge returned an invalid snapshot".to_string())?
    } else if demo {
        client.full_snapshot()?
    } else {
        let result = client.request("project.new", serde_json::json!({}))?;
        snapshot_from_result(result)
            .ok_or_else(|| "bridge returned an invalid snapshot".to_string())?
    };
    Ok((snapshot, client))
}

fn run_smoke_test(project_path: Option<&str>) -> i32 {
    // Headless packaged-app smoke: verify the handshake, project open/new and
    // a full snapshot round-trip through the bundled sidecar.
    match connect_bridge(project_path, false) {
        Ok((snapshot, mut client)) => match client.full_snapshot() {
            Ok(snapshot2) => {
                println!(
                    "graphmatrix-gpui smoke: ok (protocol {}, revision {}, project {:?}, graphs {}, sheets {})",
                    gm_bridge::PROTOCOL_VERSION,
                    snapshot2.revision,
                    snapshot2.project.name,
                    snapshot2.project.graphs.len(),
                    snapshot2.project.sheets.len()
                );
                let _ = snapshot;
                client.shutdown();
                0
            }
            Err(err) => {
                eprintln!("graphmatrix-gpui smoke: snapshot failed: {err}");
                1
            }
        },
        Err(err) => {
            eprintln!("graphmatrix-gpui smoke: bridge unavailable: {err}");
            1
        }
    }
}

fn run_headless_export() -> i32 {
    use std::io::Read;

    let mut request = String::new();
    if let Err(err) = std::io::stdin().read_to_string(&mut request) {
        eprintln!("graphmatrix-gpui headless export: cannot read request: {err}");
        return 1;
    }
    match gm_app::export_figure_headless_json(&request) {
        Ok(path) => {
            println!("{path}");
            0
        }
        Err(err) => {
            eprintln!("graphmatrix-gpui headless export failed: {err}");
            2
        }
    }
}

fn main() {
    if std::env::args()
        .skip(1)
        .any(|arg| arg == "--headless-export")
    {
        std::process::exit(run_headless_export());
    }
    let (mut options, project_path, smoke_test) = parse_args();
    if smoke_test {
        std::process::exit(run_smoke_test(project_path.as_deref()));
    }
    let demo = options.demo && project_path.is_none();
    options.demo = demo;
    options.startup_path = project_path.clone();
    let use_bridge = std::env::var("GRAPHMATRIX_NO_BRIDGE")
        .map(|v| !(v == "1" || v == "true"))
        .unwrap_or(true);
    let (snapshot, bridge, startup_error) = if use_bridge {
        match connect_bridge(project_path.as_deref(), demo) {
            Ok((snapshot, client)) => {
                eprintln!(
                    "graphmatrix-gpui: connected to Python bridge (revision {})",
                    snapshot.revision
                );
                (snapshot, Some(client), None)
            }
            Err(err) => {
                if demo {
                    eprintln!(
                        "graphmatrix-gpui: --demo active; Python bridge unavailable ({err}); using explicit demo snapshot"
                    );
                    (gm_bridge::demo_snapshot(), None, None)
                } else {
                    eprintln!("graphmatrix-gpui: Python bridge unavailable: {err}");
                    (
                        gm_bridge::empty_snapshot(),
                        None,
                        Some(format!(
                            "Python sidecar unavailable: {err}. The project was not opened; reconnect or use --demo for the embedded demo snapshot."
                        )),
                    )
                }
            }
        }
    } else if demo {
        eprintln!("graphmatrix-gpui: bridge disabled; using explicit --demo snapshot");
        (gm_bridge::demo_snapshot(), None, None)
    } else {
        let reason = "Python bridge is disabled (GRAPHMATRIX_NO_BRIDGE). Project mutations are unavailable until the sidecar is reconnected.".to_string();
        eprintln!("graphmatrix-gpui: {reason}");
        (gm_bridge::empty_snapshot(), None, Some(reason))
    };
    options.startup_error = startup_error;
    gm_app::open_app(Some(snapshot), options, bridge);
}
