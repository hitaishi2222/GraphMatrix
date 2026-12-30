# Vendored crates

This directory holds patched copies of two crates.io dependencies, wired in via
`[patch.crates-io]` in the repository root `Cargo.toml`. See `../VENDORING.md`
for the full policy, review checklist, security ownership and update procedure.

| Directory | Crate | Upstream | License | Local patch summary |
| --- | --- | --- | --- | --- |
| `gpui/` | `gpui 0.2.2` | [zed-industries/zed](https://github.com/zed-industries/zed) (`crates/gpui`) | Apache-2.0; see `gpui/LICENSE-APACHE` | Refresh-rate cap API in `src/gpui.rs` + throttling in `src/window.rs`; GraphMatrix Windows manifest/rc in `resources/windows/`; examples/tests/docs and example targets stripped from the vendored tree. |
| `xattr/` | `xattr 0.2.3` | [Stebalien/xattr](https://github.com/Stebalien/xattr) | MIT OR Apache-2.0; see `xattr/LICENSE-MIT`, `xattr/LICENSE-APACHE` | `src/sys/mod.rs` uses `libc::ENODATA` instead of `ENOATTR` to compile with current `libc` on Linux. macOS correctness caveat is documented in `../VENDORING.md`. |

## Quick verification

```sh
# Compare against the unpacked crates.io sources (if present in Cargo's cache)
diff -rq "$HOME/.cargo/registry/src/index.crates.io-"*/gpui-0.2.2 vendor/gpui
diff -rq "$HOME/.cargo/registry/src/index.crates.io-"*/xattr-0.2.3 vendor/xattr
```

Expected differences are limited to the patches listed above (plus upstream
`examples/`, `docs/`, `tests/`, `.cargo*` metadata and `Cargo.toml.orig` being
omitted from `gpui`).

## Maintenance rules

- Do not hand-edit vendored code without updating `../VENDORING.md` and the
  patch summary above.
- Prefer fixing the issue upstream and deleting the `[patch.crates-io]` entry
  over carrying a fork. Track each carried patch's upstream status in the PR
  description or `../VENDORING.md`.
- Any change under `vendor/` is security-sensitive: it requires the full Rust
  gate (fmt, strict clippy, workspace tests, native release builds on Linux,
  Windows and macOS), `cargo audit`, `scripts/check_licenses.py`, and the
  packaged smoke tests before release.
- Keep the upstream `LICENSE*` files in each vendored directory and regenerate
  `THIRD_PARTY_NOTICES.md`/`sbom.cdx.json` for releases.
