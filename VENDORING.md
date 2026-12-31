# Vendored Rust dependencies

GraphMatrix intentionally vendors a small number of patched crates under
`vendor/` and applies them through the root `Cargo.toml`:

```toml
[patch.crates-io]
xattr = { path = "vendor/xattr" }
gpui = { path = "vendor/gpui" }
```

Everything else is resolved from crates.io and locked in `Cargo.lock`. These
two crates are security-sensitive build/runtime inputs: `gpui` is the native UI
framework (windowing, input, rendering and platform bindings), and `xattr` is a
transitive helper used for extended file attributes on Unix-like systems.
Vendored source must never be edited casually or updated without review.

## Provenance

| Crate | Version | Upstream | Upstream revision | License | crates.io `.crate` SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `gpui` | `0.2.2` | <https://github.com/zed-industries/zed> (`crates/gpui`) | `69e2130295c2649963eb639fc70b4f2ee8ea1624` (from the published crate's `.cargo_vcs_info.json`; the published tree was marked dirty upstream) | Apache-2.0 (`vendor/gpui/LICENSE-APACHE`) | `979b45cfa6ec723b6f42330915a1b3769b930d02b2d505f9697f8ca602bee707` |
| `xattr` | `0.2.3` | <https://github.com/Stebalien/xattr> | `e42c1da499b72103a9c9ef5693ff31f998ad31e6` (from `.cargo_vcs_info.json`) | MIT OR Apache-2.0 (`vendor/xattr/LICENSE-MIT`, `vendor/xattr/LICENSE-APACHE`) | `6d1526bbe5aaeb5eb06885f4d987bcdfa5e23187055de9b83fe00156a821fabc` |

The upstream crate archives remain the source of truth. The SHA-256 values
above identify the exact crates.io archives the local trees were derived from.

## Local patches

### `vendor/gpui` (gpui 0.2.2)

1. **Target refresh-rate cap** — `src/gpui.rs` adds the process-wide
   `set_target_frame_rate(hz: u32)` / `target_frame_rate() -> u32` API, and
   `src/window.rs` throttles non-forced frame requests when a target rate is
   configured. Used by the UI preference `ui_refresh_rate_hz`.
2. **Windows resource manifest** — `resources/windows/gpui.manifest.xml` and
   `resources/windows/gpui.rc` provide a GraphMatrix application identity
   (`GraphMatrix.GPUI`), Common-Controls dependency, PerMonitorV2 DPI
   awareness, and the relative manifest path expected by `build.rs` /
   `embed-resource`. This addresses missing/broken Windows manifest embedding
   in the published crate.
3. **Trimmed packaging metadata** — `Cargo.toml` drops the `[[example]]` and
   `[[test]]` target entries, and the vendored copy omits upstream `examples/`,
   `docs/`, `tests/`, `Cargo.toml.orig`, `Cargo.lock`, and `.cargo*` metadata
   to keep the tree small. Dependency/feature definitions are otherwise
   unchanged. `Cargo.toml` remains normalized crates.io format.

### `vendor/xattr` (xattr 0.2.3)

1. **Error-constant portability** — `src/sys/mod.rs` replaces
   `::libc::ENOATTR` with `::libc::ENODATA`. The current `libc` resolved in
   `Cargo.lock` (`0.2.192` at the time of writing) no longer exports `ENOATTR`
   on Linux, so the upstream expression fails to compile on Linux.

   **Known risk / review priority:** on macOS `ENOATTR` (93) and `ENODATA`
   (96) are different errno values. The current unconditional substitution is
   correct for Linux/Android but can mis-handle a missing xattr on macOS
   (`xattr::get` would surface an error instead of `Ok(None)`). The proper fix
   is target-conditional (use `libc::ENOATTR` on macOS/BSD and
   `libc::ENODATA` on Linux/Android), ideally upstreamed and then removed from
   `vendor/`. Track this until a macOS runtime test or release check exercises
   the relevant path.

No other differences from the crates.io `gpui-0.2.2` / `xattr-0.2.3` archives
exist beyond the file removals/patches above. Re-verify with:

```sh
diff -rq "$HOME/.cargo/registry/src/index.crates.io-"*/gpui-0.2.2 vendor/gpui
diff -rq "$HOME/.cargo/registry/src/index.crates.io-"*/xattr-0.2.3 vendor/xattr
```

## Update procedure

1. Read the upstream release notes/security advisories and the diff against the
   current pinned version.
2. Prefer removing a local patch: submit/follow the equivalent fix upstream
   (Zed `gpui` for refresh-rate/manifest; Stebalien/xattr for the error
   constant), then upgrade and delete the corresponding `[patch.crates-io]`
   entry once upstream ships it.
3. To re-vendor, obtain the exact crates.io archive, verify its SHA-256 against
   the crates.io API, extract it into a temporary directory, and copy the
   source tree into `vendor/<crate>` (keeping the crate license files).
   Reapply only the minimal patches listed above, or update this document with
   the new patch diff/hunks and upstream links.
4. Update the version/checksum/revision rows above and `Cargo.lock` with a
   deliberate `cargo update -p <crate> --precise <version>` (never hand-edit the
   lockfile).
5. Run the full gate on Linux, Windows and macOS:
   - `cargo fmt --all -- --check`
   - `cargo clippy --workspace --all-targets -- -D warnings`
   - `cargo test --workspace --exclude graphmatrix-gpui`
   - `cargo build --release -p graphmatrix-gpui`
   - packaged `packaging/smoke_bridge.py` and `packaging/smoke_ui.py` smoke tests
   - `python scripts/check_licenses.py` and SBOM/notices generation.
6. Review the vendor diff in PRs as security-sensitive code. Use the checklist
   below and record approval in the PR.

## Review checklist for vendor changes

- [ ] Upstream version, crates.io SHA-256 and VCS revision recorded above.
- [ ] Diff against clean crates.io archive is minimal and matches this document.
- [ ] License files present and license expression still on the allowlist.
- [ ] No build scripts, network calls, new dependencies, or feature changes
      beyond documented patches.
- [ ] Windows manifest/rc and macOS/Linux build outputs verified by CI on all
      three native platforms.
- [ ] Security advisories checked (`cargo audit` / RustSec) and upstream issue
      or PR linked for every carried patch.
- [ ] Plan/owner for retiring each patch (upstream or remove local vendoring).

## Security ownership and reporting

Until each patch is upstreamed, the GraphMatrix maintainers own reviewing and
tracking these vendored trees. Report a suspected vulnerability privately per
`SECURITY.md` (if present) or the repository security contact rather than in a
public issue. Vendored updates are never auto-merged; Dependabot PRs touching
`Cargo.lock` or `vendor/` require the full release gate and a vendor review.
