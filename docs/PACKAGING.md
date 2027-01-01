# Packaging & distribution

GraphMatrix 0.1.0 ships the native Rust/GPUI desktop UI (`graphmatrix-gpui`)
with a frozen Python sidecar (`graphmatrix-bridge`) that owns the Qt-free
scientific core. Legacy Qt/PySide6 and Python `gpui-toolkit` frontends are not
shipped. Release CI covers Linux, Windows, and macOS.

This page describes the packaging pipeline and the **intended 0.1.0 release
process**. Release workflow implementation lives in
`.github/workflows/release.yml` and `packaging/`.

## Release artifacts

Tagged releases (`v*`) build and upload:

- **Linux x86_64:** `GraphMatrix-linux-x86_64.tar.gz` and
  `GraphMatrix-linux-x86_64.AppImage`.
- **Windows x64:** portable `GraphMatrix-windows-x64.zip` and Inno Setup
  installer `GraphMatrix-windows-x64-setup.exe`.
- **macOS:** `GraphMatrix-macos-x86_64.dmg` and
  `GraphMatrix-macos-arm64.dmg` (Intel and Apple Silicon).
- `install.sh` (Linux/macOS curl installer), `install.ps1` (Windows PowerShell
  installer), `SHA256SUMS`, `sbom.cdx.json` (CycloneDX),
  `THIRD_PARTY_NOTICES.md`, and `COMPATIBILITY.md` (supported OS/format and
  upgrade/downgrade notes). Unsigned builds are called out in the release notes
  and `UNSIGNED_BUILDS.md`.

Installers download helpers:

```bash
# Linux / macOS
curl -fsSL https://github.com/hitaishi2222/GraphMatrix/releases/latest/download/install.sh | sh

# Windows PowerShell
irm https://github.com/hitaishi2222/GraphMatrix/releases/latest/download/install.ps1 | iex
```

`install.sh` and `install.ps1` require `SHA256SUMS`, look up the selected
artifact, and refuse to install or run it when the file is missing from the
manifest or the checksum does not match.

## Build locally

```bash
cargo build --release -p graphmatrix-gpui
python -m pip install -e ".[dev]"
python -m PyInstaller packaging/bridge.spec --noconfirm --clean
```

`packaging/build.sh` performs all three steps. The resulting UI binary is
`target/release/graphmatrix-gpui` (`.exe` on Windows) and the sidecar bundle is
under `dist/graphmatrix-bridge/` containing `graphmatrix-bridge` (`.exe`) plus
its `_internal/` runtime. Release bundles place the sidecar next to the UI
executable (on macOS, under the app bundle's `Contents/Resources/graphmatrix-bridge/`).

For a UI-only source build without packaging, use
`cargo build --release -p graphmatrix-gpui`; see
[Development](development.md).

Smoke helpers used by the release checks:

```bash
python packaging/smoke_bridge.py --python-module
python packaging/smoke_bridge.py dist/graphmatrix-bridge/graphmatrix-bridge
python scripts/smoke_native.py --binary target/release/graphmatrix-gpui
```

`packaging/smoke_bridge.py` drives the sidecar through handshake, project
creation, CSV import, edit, graph/plot creation, fit, save/reopen, and
PNG/SVG/PDF export with only the Python standard library driver. It writes
fixtures under a temporary path containing spaces and non-ASCII characters.
`scripts/smoke_native.py` launches the native binary (under `xvfb-run` on
headless Linux) and checks stderr for a connection to the sidecar instead of a
silent fallback; `--bridge PATH` selects an explicit bundled sidecar for a
packaged-layout check. `make smoke` runs the source-tree variants.

## How the sidecar is found

`gm-bridge` checks `GRAPHMATRIX_BRIDGE`, then executable-relative locations
(same folder, `resources/`, `resources/bin/`, `bridge/`, macOS `../Resources/`,
macOS `../Resources/graphmatrix-bridge/`, and `../lib/graphmatrix/`), then
`GRAPHMATRIX_RESOURCE_DIR`. If no bundled
sidecar is present it falls back to a local Python interpreter for source
checkouts (`python -m graphmatrix.bridge`, using `GRAPHMATRIX_PYTHON` or
candidate interpreters that can import `numpy` and `matplotlib`).

Packaged bundles include the frozen sidecar so end users do not need a system
Python scientific stack. `graphmatrix-bridge` runs the sidecar entry point from
`packaging/bridge_entry.py` and excludes Qt/PyVista/notebook stacks from the
frozen bundle.

## Supported platforms and upgrade notes

- **Linux x86_64:** Ubuntu 22.04+ baseline (glibc 2.35+); runtime libraries
  listed below.
- **Windows x64:** Windows 10 21H2+ / Windows 11.
- **macOS:** 13+ (Ventura or newer), Intel x86_64 and Apple Silicon arm64.
- **Project format:** release 0.1.0 writes `.rsproj` version 3 and reads
  versions 1–3 via explicit migrations (`docs/COMPATIBILITY.md`). Downgrading to
  an older 0.0.x build may require exporting data or restoring the `.bak`.

## Checksums, SBOM, and release gates

Release 0.1.0 publishes trust artifacts to the release pipeline; publish only
artifacts that pass their gates:

1. **Build/test gates** on Linux, Windows, and macOS: Python tests/lint/format/
   type checks, Rust format/Clippy/workspace tests/release build, and docs build.
2. **Packaging:** build the native binary, freeze the Python sidecar, assemble
   platform bundles, and produce installer/archive assets.
3. **Checksums:** generate `SHA256SUMS` over every release artifact and
   installer, publish checksums with the release, and verify them before
   execution/installation (`sha256sum -c SHA256SUMS` on Linux,
   `shasum -a 256 -c` on macOS, `Get-FileHash` on Windows). The CI workflow
   verifies archive/installer checksums and tests that `install.sh` accepts a
   valid archive and rejects a tampered one.
4. **SBOM, notices, and audits:** generate a CycloneDX SBOM
   (`sbom.cdx.json`) and `THIRD_PARTY_NOTICES.md` covering the Rust workspace,
   bundled crates, Python dependencies, and vendored `gpui`/`xattr` patches;
   run license checks, `pip-audit`, and `cargo audit` (scheduled and on
   dependency/workflow changes). Keep the SBOM and notices with the release.
5. **Packaged-app smoke tests** on clean runners/containers (and clean VMs for
   release verification) for each OS:
   - install/launch using the published artifact **without** a source checkout or
     system scientific Python;
   - verify the sidecar starts and the UI reports a connected bridge;
   - drive the sidecar scenario (CSV import, edit, create graph/plot, linear
     fit, add result columns, save/reopen, export PNG/SVG/PDF) and verify logs
     contain no sidecar/protocol errors;
   - test paths with spaces and non-ASCII characters, file associations,
     uninstall/upgrade behavior, and Gatekeeper/SmartScreen messaging.
6. **Publishing:** only artifacts that passed their platform smoke test are
   uploaded to the GitHub release; include signing status and known limitations
   in release notes. Unsigned artifacts must be labeled as unsigned.

The release process is being hardened in Release 0.1.0; where a workflow check
is not yet automated, maintainers run the corresponding gate manually and record
the result before publishing. Signing/notarization requires external
certificates:

- Windows: Authenticode signing is not configured by default; unsigned
  installers/portable binaries may trigger SmartScreen.
- macOS: builds are ad-hoc signed by default; public distribution should use
  Developer ID signing and notarization once credentials are available.
- Linux: the AppImage/tarball is unsigned; verify `SHA256SUMS`.

## Platform notes

### Linux

- The AppImage/tarball contains the Rust UI, the frozen Python sidecar, and
  `rsvg-convert` when available in the build environment for PDF/EPS export.
- Runtime system libraries are EGL/XKB/GLib/D-Bus; install the packages listed
  in [System libraries](development.md#system-libraries) if the bundle fails to
  start on a minimal system.
- `install.sh` installs the tarball to `~/.local/lib/graphmatrix` by default
  (override with `GRAPHMATRIX_HOME`/`GRAPHMATRIX_BIN_DIR`) and symlinks
  `graphmatrix-gpui`/`graphmatrix` in `~/.local/bin`.

### Windows

- The portable zip and Inno Setup installer include `graphmatrix-gpui.exe`,
  `graphmatrix-bridge.exe`, and its `_internal/` runtime.
- The native sidecar's live IPC endpoint uses a Unix socket on POSIX and a
  `127.0.0.1` loopback TCP port on Windows, so live MCP window tools work on
  Windows too; `live_screenshot` uses Win32 GDI capture there.
- Code-sign binaries with Authenticode to avoid SmartScreen warnings when
  certificates are available.

### macOS

- The app bundle places the UI binary under `GraphMatrix.app/Contents/MacOS/`
  and the sidecar plus its `_internal/` runtime under
  `GraphMatrix.app/Contents/Resources/graphmatrix-bridge/`.
- CI builds separate `x86_64` and `arm64` DMGs. Builds are ad-hoc signed; public
  distribution should use Developer ID signing and notarization once
  credentials are available, so Gatekeeper may require right-click > Open.
- Optional `rsvg-convert` can be installed via Homebrew (`brew install librsvg`)
  or bundled for PDF/EPS export.

## Vendored dependencies

`Cargo.toml` patches `gpui` and `xattr` to `vendor/gpui` and `vendor/xattr`.
Record the upstream version/commit, local patches, license notices, and security
ownership for these patches when updating the release bundle (ROADMAP §4.3).
They are part of the SBOM and dependency audit scope.
