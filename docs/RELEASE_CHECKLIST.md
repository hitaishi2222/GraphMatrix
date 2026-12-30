# Release 0.0.5 manual verification checklist

The automated release gate is the CI workflow suite plus the packaged-app smoke
scripts. The checks below remain manual because they need a real desktop
compositor, OS installers, or unavailable signing credentials. Each entry notes
why it is not automated.

## Automated before publishing

- [ ] `cargo fmt --all -- --check`
- [ ] `cargo clippy --workspace --all-targets -- -D warnings`
- [ ] `cargo test --workspace --exclude graphmatrix-gpui`
- [ ] `python -m pytest -q`
- [ ] `python -m ruff check src tests && python -m ruff format --check src tests && python -m ty check`
- [ ] `python docs/build_docs.py`
- [ ] `python packaging/smoke_bridge.py --python-module`
- [ ] `python scripts/smoke_native.py --strict` on a machine with a display or
      `xvfb-run` (verifies bundled/bridge connection and `--smoke-test`)
- [ ] Linux/Windows/macOS packaged smoke jobs in `.github/workflows/release.yml`
      (artifact launched from a clean directory with spaces/non-ASCII path and
      no system scientific Python)

## Manual desktop and installer checks

- [ ] **Compositor visuals/screenshots** — launch each workspace on a real
      Wayland/X11/macOS/Windows desktop and check fonts, DPI/zoom, focus rings,
      and dark/light themes. *Reason:* CI has no stable hardware GPU/compositor
      across all three OSes; SVG structural fixtures cover export geometry.
- [ ] **Pointer/keyboard interaction nuance** — drag one annotation/legend,
      verify one undo step, Escape cancellation, inline edit commit, range
      clipboard, rename remapping, delete targets, graph/layer selection, and
      linked brushing in the live window. *Reason:* pure reducer and Python
      regression tests cover the state contracts, but full GPUI window pointer
      synthesis is not yet available headlessly.
- [ ] **Sidecar fault recovery in the live window** — kill/corrupt/delay the
      sidecar while open/editing/undoing/saving; confirm the persistent
      disconnected banner, disabled edits, Reconnect/Recover autosave, and no
      false success status. *Reason:* needs an interactive window plus a
      controlled child process on the desktop session.
- [ ] **Installer UX** — verify file associations, uninstall/upgrade behavior,
      path handling in installed directories, and macOS Gatekeeper / Windows
      SmartScreen messaging for unsigned artifacts. *Reason:* requires real
      OS installer execution and code-signing certificates.
- [ ] **Signed artifacts** — when Developer ID/Authenticode certificates are
      provisioned, replace ad-hoc signing, verify notarization, and remove the
      `UNSIGNED_BUILDS.md` warning from release assets. *Reason:* credentials
      are external to the repository.
