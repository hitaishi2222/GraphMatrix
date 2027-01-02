//! Update checker and Windows installer launcher.

use serde_json::Value;
use std::path::Path;
use std::process::Command;

pub const RELEASES_API_URL: &str =
    "https://api.github.com/repos/hitaishi2222/GraphMatrix/releases/latest";
pub const RELEASES_PAGE: &str = "https://github.com/hitaishi2222/GraphMatrix/releases/latest";
pub const WINDOWS_INSTALLER_ASSET: &str = "GraphMatrix-windows-x64-setup.exe";

#[derive(Clone, Debug, PartialEq)]
pub struct AvailableUpdate {
    pub version: String,
    pub download_url: Option<String>,
    pub release_url: String,
}

fn version_parts(value: &str) -> Option<(u64, u64, u64)> {
    let core = value
        .trim()
        .trim_start_matches(['v', 'V'])
        .split(['-', '+'])
        .next()?;
    let mut parts = core.split('.');
    let major = parts.next()?.parse().ok()?;
    let minor = parts.next().unwrap_or("0").parse().ok()?;
    let patch = parts.next().unwrap_or("0").parse().ok()?;
    Some((major, minor, patch))
}

pub fn parse_latest_release(
    release: &Value,
    current: &str,
    asset_name: Option<&str>,
) -> Result<Option<AvailableUpdate>, String> {
    let tag = release
        .get("tag_name")
        .and_then(Value::as_str)
        .ok_or("Release has no tag_name")?;
    let latest =
        version_parts(tag).ok_or_else(|| format!("Unrecognized release version: {tag}"))?;
    let current_parts =
        version_parts(current).ok_or_else(|| format!("Unrecognized current version: {current}"))?;
    if latest <= current_parts {
        return Ok(None);
    }
    let download_url = asset_name.and_then(|name| {
        release
            .get("assets")
            .and_then(Value::as_array)
            .and_then(|assets| {
                assets.iter().find_map(|asset| {
                    (asset.get("name").and_then(Value::as_str) == Some(name))
                        .then(|| {
                            asset
                                .get("browser_download_url")
                                .and_then(Value::as_str)
                                .map(str::to_string)
                        })
                        .flatten()
                })
            })
    });
    Ok(Some(AvailableUpdate {
        version: tag.trim_start_matches(['v', 'V']).to_string(),
        download_url,
        release_url: release
            .get("html_url")
            .and_then(Value::as_str)
            .unwrap_or(RELEASES_PAGE)
            .to_string(),
    }))
}

fn curl() -> Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        let mut command = Command::new("curl");
        command.creation_flags(CREATE_NO_WINDOW);
        command
    }
    #[cfg(not(windows))]
    {
        Command::new("curl")
    }
}

pub fn check_latest_release(current: &str) -> Result<Option<AvailableUpdate>, String> {
    let output = curl()
        .args([
            "-fsSL",
            "-A",
            "GraphMatrix",
            "-H",
            "Accept: application/vnd.github+json",
            RELEASES_API_URL,
        ])
        .output()
        .map_err(|err| format!("Could not run curl to check for updates: {err}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("Update check failed: {}", stderr.trim()));
    }
    let release: Value = serde_json::from_slice(&output.stdout)
        .map_err(|err| format!("Invalid release response: {err}"))?;
    parse_latest_release(
        &release,
        current,
        if cfg!(windows) {
            Some(WINDOWS_INSTALLER_ASSET)
        } else {
            None
        },
    )
}

pub fn download_file(url: &str, destination: &Path) -> Result<(), String> {
    let output = curl()
        .args(["-fsSL", "--retry", "2", "-A", "GraphMatrix", "-o"])
        .arg(destination)
        .arg(url)
        .output()
        .map_err(|err| format!("Could not run curl to download the update: {err}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("Download failed: {}", stderr.trim()));
    }
    Ok(())
}

pub fn install_update(path: &Path) -> Result<(), String> {
    #[cfg(windows)]
    {
        Command::new(path)
            .args(["/SILENT", "/CLOSEAPPLICATIONS", "/NORESTART"])
            .spawn()
            .map(|_| ())
            .map_err(|err| format!("Could not start the installer: {err}"))
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        Err("Automatic installation is only supported on Windows".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn compares_versions() {
        let release = |tag: &str| json!({"tag_name": tag, "html_url": "https://example.test"});
        assert!(
            parse_latest_release(&release("v0.3.0"), "0.2.0", None)
                .unwrap()
                .is_some()
        );
        assert!(
            parse_latest_release(&release("v0.2.0"), "0.2.0", None)
                .unwrap()
                .is_none()
        );
        assert!(
            parse_latest_release(&release("0.1.0"), "0.2.0", None)
                .unwrap()
                .is_none()
        );
        assert!(parse_latest_release(&release("nightly"), "0.2.0", None).is_err());
    }

    #[test]
    fn selects_requested_asset() {
        let release = json!({
            "tag_name": "v0.3.0",
            "html_url": "https://example.test/release",
            "assets": [
                {"name": "GraphMatrix-linux-x86_64.AppImage", "browser_download_url": "https://example.test/linux"},
                {"name": WINDOWS_INSTALLER_ASSET, "browser_download_url": "https://example.test/win"}
            ]
        });
        let update = parse_latest_release(&release, "0.2.0", Some(WINDOWS_INSTALLER_ASSET))
            .unwrap()
            .unwrap();
        assert_eq!(update.version, "0.3.0");
        assert_eq!(
            update.download_url.as_deref(),
            Some("https://example.test/win")
        );
        let no_asset = parse_latest_release(&release, "0.2.0", Some("missing.exe"))
            .unwrap()
            .unwrap();
        assert_eq!(no_asset.download_url, None);
    }
}
