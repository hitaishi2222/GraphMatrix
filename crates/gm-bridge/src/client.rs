//! Sidecar supervisor and framed JSON client for `python -m graphmatrix.bridge`.

use std::collections::VecDeque;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{Receiver, RecvTimeoutError, TryRecvError, channel};
use std::thread;
use std::time::Duration;

use serde_json::{Value, json};

use crate::{AppSnapshot, PROTOCOL_VERSION};

pub struct BridgeClient {
    child: Child,
    stdin: ChildStdin,
    rx: Receiver<Value>,
    next_id: u64,
    events: VecDeque<Value>,
}

fn python_candidates() -> Vec<String> {
    let mut candidates = Vec::new();
    if let Ok(explicit) = std::env::var("GRAPHMATRIX_PYTHON") {
        if !explicit.trim().is_empty() {
            candidates.push(explicit);
        }
    }
    candidates.push("python3".into());
    if let Some(home) = std::env::var_os("HOME").or_else(|| std::env::var_os("USERPROFILE")) {
        let home = PathBuf::from(home);
        let shim = home.join(".pyenv/shims/python3");
        if shim.exists() {
            candidates.push(shim.to_string_lossy().into_owned());
        }
        if let Ok(entries) = std::fs::read_dir(home.join(".pyenv/versions")) {
            let mut versions: Vec<PathBuf> = entries
                .filter_map(|entry| entry.ok().map(|e| e.path()))
                .filter(|path| path.is_dir())
                .collect();
            versions.sort();
            versions.reverse();
            for version in versions {
                for rel in ["bin/python3", "python.exe"] {
                    let python = version.join(rel);
                    if python.exists() {
                        candidates.push(python.to_string_lossy().into_owned());
                    }
                }
            }
        }
        for rel in [".venv/bin/python3", ".venv/Scripts/python.exe"] {
            let venv = home.join(rel);
            if venv.exists() {
                candidates.push(venv.to_string_lossy().into_owned());
            }
        }
    }
    candidates.push("python".into());
    candidates
}

/// Candidate paths for a bundled `graphmatrix-bridge` sidecar executable.
fn bundled_bridge_candidates() -> Vec<PathBuf> {
    let exe_name = if cfg!(windows) {
        "graphmatrix-bridge.exe"
    } else {
        "graphmatrix-bridge"
    };
    let mut out = Vec::new();
    if let Ok(explicit) = std::env::var("GRAPHMATRIX_BRIDGE") {
        if !explicit.trim().is_empty() {
            out.push(PathBuf::from(explicit));
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            out.push(dir.join(exe_name));
            out.push(dir.join("resources").join(exe_name));
            out.push(dir.join("resources").join("bin").join(exe_name));
            out.push(dir.join("bridge").join(exe_name));
            if cfg!(target_os = "macos") {
                out.push(dir.join("../Resources").join(exe_name));
            }
            out.push(dir.join("../lib/graphmatrix").join(exe_name));
        }
    }
    if let Ok(resources) = std::env::var("GRAPHMATRIX_RESOURCE_DIR") {
        out.push(Path::new(&resources).join(exe_name));
    }
    out
}

/// Prefer an interpreter that has the scientific stack (matplotlib/numpy);
/// a minimal PATH in a desktop launcher can otherwise land on a bare system
/// python that cannot export figures.
fn pick_python() -> String {
    for candidate in python_candidates() {
        let test = Command::new(&candidate)
            .args(["-c", "import numpy, matplotlib"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
        if matches!(test, Ok(status) if status.success()) {
            return candidate;
        }
    }
    "python3".into()
}

fn configure_sidecar_command(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = cmd;
}

impl BridgeClient {
    /// Start the Python sidecar, resolving `graphmatrix.bridge` from the
    /// in-tree `src/` directory when running from a checkout.
    pub fn spawn() -> Result<Self, String> {
        if let Some(sidecar) = bundled_bridge_candidates()
            .into_iter()
            .find(|path| path.is_file())
        {
            let mut cmd = Command::new(sidecar);
            configure_sidecar_command(&mut cmd);
            cmd.stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::inherit());
            let child = cmd.spawn().map_err(|e| format!("spawn bridge: {e}"))?;
            return Self::attach(child);
        }

        let python = pick_python();
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let src_dir = manifest_dir.join("../../src");
        let existing = std::env::var("PYTHONPATH").unwrap_or_default();
        let pythonpath = if src_dir.exists() {
            let mut paths = vec![src_dir];
            paths.extend(std::env::split_paths(&existing));
            std::env::join_paths(paths)
                .map(|p| p.to_string_lossy().into_owned())
                .unwrap_or_default()
        } else {
            existing
        };
        let mut cmd = Command::new(python);
        configure_sidecar_command(&mut cmd);
        cmd.args(["-m", "graphmatrix.bridge"])
            .env("PYTHONPATH", pythonpath)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit());
        let child = cmd.spawn().map_err(|e| format!("spawn bridge: {e}"))?;
        Self::attach(child)
    }

    fn attach(mut child: Child) -> Result<Self, String> {
        let stdin = child.stdin.take().ok_or("bridge stdin unavailable")?;
        let mut stdout = child.stdout.take().ok_or("bridge stdout unavailable")?;
        let (tx, rx) = channel::<Value>();
        thread::Builder::new()
            .name("gm-bridge-reader".into())
            .spawn(move || {
                while let Ok(frame) = read_frame(&mut stdout) {
                    if let Ok(value) = serde_json::from_slice::<Value>(&frame) {
                        if tx.send(value).is_err() {
                            break;
                        }
                    }
                }
            })
            .map_err(|e| format!("bridge reader thread: {e}"))?;
        Ok(Self {
            child,
            stdin,
            rx,
            next_id: 1,
            events: VecDeque::new(),
        })
    }

    pub fn request(&mut self, method: &str, params: Value) -> Result<Value, String> {
        let id = self.send_request(method, params)?;
        let deadline = Duration::from_secs(15);
        loop {
            match self.rx.recv_timeout(deadline) {
                Ok(value) => {
                    if value.get("id").and_then(Value::as_u64) == Some(id) {
                        if value.get("ok").and_then(Value::as_bool) == Some(true) {
                            return Ok(value.get("result").cloned().unwrap_or(Value::Null));
                        }
                        return Err(value
                            .get("error")
                            .and_then(Value::as_str)
                            .unwrap_or("bridge request failed")
                            .to_string());
                    }
                    // Asynchronous frames (live snapshot / UI events) arrive
                    // between request responses; keep them for the UI loop.
                    self.events.push_back(value);
                }
                Err(RecvTimeoutError::Timeout) => {
                    return Err(format!("bridge request `{method}` timed out"));
                }
                Err(RecvTimeoutError::Disconnected) => {
                    return Err("bridge sidecar disconnected".into());
                }
            }
        }
    }

    /// Write a request without waiting for its response. The caller polls with
    /// [`BridgeClient::poll_response`], which lets the UI keep repainting and
    /// accept an interrupt (Console Stop) while long-running work is in flight.
    pub fn send_request(&mut self, method: &str, params: Value) -> Result<u64, String> {
        let id = self.next_id;
        self.next_id += 1;
        let message = json!({"id": id, "method": method, "params": params});
        let bytes = serde_json::to_vec(&message).map_err(|e| e.to_string())?;
        let len = (bytes.len() as u32).to_le_bytes();
        self.stdin
            .write_all(&len)
            .and_then(|_| self.stdin.write_all(&bytes))
            .and_then(|_| self.stdin.flush())
            .map_err(|e| format!("write bridge request: {e}"))?;
        Ok(id)
    }

    /// Non-blocking response check for a request started with `send_request`.
    pub fn poll_response(&mut self, id: u64) -> Option<Result<Value, String>> {
        loop {
            match self.rx.try_recv() {
                Ok(value) => {
                    if value.get("id").and_then(Value::as_u64) == Some(id) {
                        if value.get("ok").and_then(Value::as_bool) == Some(true) {
                            return Some(Ok(value.get("result").cloned().unwrap_or(Value::Null)));
                        }
                        return Some(Err(value
                            .get("error")
                            .and_then(Value::as_str)
                            .unwrap_or("bridge request failed")
                            .to_string()));
                    }
                    self.events.push_back(value);
                }
                Err(TryRecvError::Empty) => return None,
                Err(TryRecvError::Disconnected) => {
                    return Some(Err("bridge sidecar disconnected".into()));
                }
            }
        }
    }

    /// Drain any asynchronous event frames sent by the sidecar.
    pub fn poll_events(&mut self) -> Vec<Value> {
        while let Ok(value) = self.rx.try_recv() {
            self.events.push_back(value);
        }
        self.events.drain(..).collect()
    }

    pub fn handshake(&mut self) -> Result<Value, String> {
        let result = self.request(
            "app.handshake",
            json!({"client": "graphmatrix-gpui", "protocol_version": PROTOCOL_VERSION}),
        )?;
        let server_version = result
            .get("protocol_version")
            .and_then(Value::as_u64)
            .unwrap_or(0);
        if server_version != PROTOCOL_VERSION as u64 {
            return Err(format!(
                "bridge protocol mismatch: client {PROTOCOL_VERSION}, sidecar {server_version}"
            ));
        }
        Ok(result)
    }

    pub fn full_snapshot(&mut self) -> Result<AppSnapshot, String> {
        let value = self.request("snapshot.full", json!({}))?;
        serde_json::from_value(value).map_err(|e| format!("decode snapshot: {e}"))
    }
}

impl Drop for BridgeClient {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn read_frame<R: Read>(reader: &mut R) -> std::io::Result<Vec<u8>> {
    let mut len = [0u8; 4];
    reader.read_exact(&mut len)?;
    let size = u32::from_le_bytes(len) as usize;
    if size > 64 * 1024 * 1024 {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            "bridge frame too large",
        ));
    }
    let mut buf = vec![0u8; size];
    reader.read_exact(&mut buf)?;
    Ok(buf)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn framed_json_roundtrip() {
        let payload =
            json!({"id": 7, "method": "app.handshake", "params": {"protocol_version": 1}});
        let body = serde_json::to_vec(&payload).unwrap();
        let mut bytes = (body.len() as u32).to_le_bytes().to_vec();
        bytes.extend_from_slice(&body);
        let mut cursor = Cursor::new(bytes);
        let frame = read_frame(&mut cursor).expect("frame");
        let decoded: Value = serde_json::from_slice(&frame).unwrap();
        assert_eq!(decoded, payload);
    }

    #[test]
    fn embedded_demo_snapshot_deserializes() {
        let snapshot = crate::demo_snapshot();
        assert_eq!(snapshot.revision, 19);
        assert_eq!(snapshot.project.name, "Damped response");
        assert_eq!(snapshot.figure.plots.len(), 2);
        assert_eq!(snapshot.figure.plots[0].points.len(), 240);
        assert_eq!(snapshot.worksheet.rows.len(), 24);
        assert_eq!(snapshot.analysis.results.rows.len(), 4);
        assert_eq!(snapshot.timeline.steps.len(), 11);
        assert_eq!(snapshot.export.formats.len(), 6);
    }
}
