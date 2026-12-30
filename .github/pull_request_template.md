## Summary

<!-- What problem does this change solve, and why? Link the issue or ROADMAP item. -->

Fixes/relates to #

## Changes

<!-- Bullet the user-visible and internal changes. Keep it focused. -->

-

## Reproduction and platform details (bug fixes / UI changes)

<!-- For bug fixes: minimal reproduction and affected versions/platforms. Attach a fixture if useful. -->

- GraphMatrix version/commit:
- Platform (OS/arch/desktop, e.g. Linux x86_64 Wayland, Windows 11, macOS):
- Install method (source checkout / AppImage / tarball / installer / zip / DMG):
- Sidecar status (connected / disconnected; any error):

## Test and verification evidence

<!-- Include exact commands and results. Do not claim a check passed unless you ran it. -->

```text
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace --exclude graphmatrix-gpui
cargo build --release -p graphmatrix-gpui
python docs/build_docs.py
./target/release/graphmatrix-gpui --smoke-test
```

<!-- Add MCP/live smoke commands and results if automation/IPC changed; add screenshots/notes for visual UI changes. -->

## Checklist

- [ ] Summary and changes are focused; unrelated refactors/formatting are separated.
- [ ] Tests added or updated for behavior changes; bug fixes include a regression test where feasible.
- [ ] Verification evidence above is complete for the areas touched (Python checks for Python changes, Rust fmt/Clippy/tests/build for Rust changes, docs build for docs changes, MCP/live smoke for automation/IPC changes).
- [ ] Architecture boundaries respected: scientific/project model logic stays in Python `core/`; Rust owns GPUI UI; no Qt/PySide6 or Python-host reintroduction; bridge IPC changes update both Python and Rust sides plus contract tests/fixtures.
- [ ] Errors/failure states are visible and truthful (no silent demo fallback, no discarded mutation errors); revision/request handling is preserved where mutations changed.
- [ ] Documentation updated in the owning page: no stale Qt/PyVista/Python-host claims; historical detail stays under `docs/historical/`.
- [ ] Security considerations reviewed; vulnerabilities were reported privately per `SECURITY.md`, not in this PR.
- [ ] No secrets, personal data, or generated build artifacts (`target/`, `.venv/`, `dist/`, `docs/_build/`, `docs/auto_examples/`, `__pycache__/`) are committed.
