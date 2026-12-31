# Contributing to GraphMatrix

Thanks for helping improve GraphMatrix. GraphMatrix is a native Rust/GPUI
desktop application (`graphmatrix-gpui`) with a frozen Python scientific sidecar
(`graphmatrix.bridge`) backed by the Qt-free `graphmatrix.core`. Contributions to
code, tests, documentation, packaging, and governance are welcome.

Start with [docs/development.md](docs/development.md) for setup, system
libraries, exact commands, MCP/live smoke tests, and clean-checkout
verification. Report security issues privately per [SECURITY.md](SECURITY.md),
not in a public issue.

## Setup

### POSIX bootstrap (Linux, macOS, WSL)

```bash
./scripts/bootstrap.sh
source .venv/bin/activate
```

The script creates/uses `.venv`, installs `-e ".[dev]"`, checks the Rust
toolchain and native UI system libraries, runs Python checks, and builds
`cargo build --release -p graphmatrix-gpui`. See
[docs/development.md](docs/development.md) for `PYTHON`, `VENV_DIR`, skip
flags, and per-OS package lists (Ubuntu/Debian, Fedora, macOS Homebrew/Xcode,
Windows Build Tools).

### Manual setup

```bash
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
cargo build --release -p graphmatrix-gpui
```

Optional extras: `[mcp]` (MCP server), `[hdf5]` (HDF5/NetCDF), `[docs]`
(Sphinx site), and the **legacy** `[plot3d]` extra (`pyvista`/`pyvistaqt`, not
used by the native UI). Windows setup and all system libraries are documented
in [docs/development.md](docs/development.md).

## Architecture boundaries

Keep these boundaries intact when changing code:

1. **Python `src/graphmatrix/core` is the scientific and project-model
   authority.**
   - Owns the data model, project format (`.rsproj` v3), column formulas,
     commands/undo/timeline, analysis math, recipes, provenance, importers,
     project I/O, and the matplotlib publication exporter.
   - Must stay UI-toolkit-free: no Qt/PySide6, no GPUI/Rust UI imports, no
     display required for tests. Headless CLI/MCP/pipelines/scripts use it
     directly.
2. **Rust `crates/*` owns the GPUI UI.**
   - Owns rendering, layout/Scene2D, direct-manipulation figure editing,
     pointer/keyboard interaction, dialogs, workspaces, native figure export,
     and sidecar supervision.
   - Must not fork scientific behavior or maintain a parallel project model.
     It renders snapshots and sends typed bridge commands; it must not silently
     discard bridge errors or use stale responses to overwrite newer state.
3. **Python `src/graphmatrix/bridge` is the sidecar runtime and IPC contract.**
   - Runs in a separate process started by the Rust app (or frozen as
     `graphmatrix-bridge` in releases).
   - Wraps `graphmatrix.core` with `EditorState`, snapshots, RPC handlers,
     validation, autosave recovery, and the live Unix socket server.
   - Must stay free of Qt/`gpui_toolkit`/UI imports. stdout is the framed
     protocol channel; logs/errors go to stderr.
4. **IPC contract (`crates/gm-bridge` + `src/graphmatrix/bridge`).**
   - Protocol version 1: 4-byte little-endian length + UTF-8 JSON frames, max
     64 MiB. Request/response frames carry `id`, `method`, `params`, `ok`,
     `result`/`error`, `code`. One writer per side.
   - `app.handshake` rejects version mismatch. Mutations accept optional
     `base_revision`/`request_id`; stale revisions return code `-32002` and
     responses return the new project revision.
   - Project history/undo/timeline authority is Python `CommandStack`; Rust may
     keep ephemeral view state only.
   - Changing a method, DTO, snapshot key, or protocol constant requires
     coordinated updates in Python handlers/runtime, Rust `crates/gm-bridge`
     DTO/client, contract tests/fixtures (`contracts/demo_snapshot.json`,
     regenerated with `python scripts/build_demo_snapshot.py` only for
     intentional contract changes), and documentation.
5. **MCP/live control (`src/graphmatrix/mcp_server.py`, `bridge/ipc_server.py`,
   `core/ipc.py`).**
   - Standalone session tools use `GraphMatrixAPI` on the in-process project.
   - Live tools use the sidecar's same-user Unix socket on POSIX and must keep
     the live-only keybinding rule. Do not broaden network exposure or add
     unauthenticated remote access without a security review.
6. **`src/graphmatrix/gpui/`** contains pure Python layout/geometry/design
   helpers and contract fixtures used by the bridge/tests. It is not a
   frontend; do not add runtime UI code there.
7. **Packaging/scripts/docs** live in `packaging/`, `scripts/`, and `docs/`.
   Retired Qt/PySide6/Python-host details belong only under `docs/historical/`.

## Tests, lint, and build commands

Run the same gates as CI before opening a PR:

```bash
# Python
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m ty check

# Rust
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace --exclude graphmatrix-gpui
cargo build --release -p graphmatrix-gpui

# Docs (after pip install -e ".[docs]")
python docs/build_docs.py

# Optional native/automation smoke
./target/release/graphmatrix-gpui --smoke-test
python -c "from graphmatrix.mcp_server import connect, summary; print(summary(connect()['project_id'])['name'])"
```

Do not use `QT_QPA_PLATFORM` or other Qt environment variables; the native app
and Python tests do not need Qt. `scripts/bootstrap.sh` runs the Python checks
and release build. Install Git hooks with
`pre-commit install --hook-type pre-commit --hook-type pre-push`; fast
Ruff/ty hooks run on commit and pytest, docs, Rust, smoke, license, and
release-metadata hooks run on push. See
[docs/development.md](docs/development.md) for MCP/live smoke, system
libraries, and the clean-checkout script.

## Code style

### Python

- Follow the Ruff configuration in `pyproject.toml` (line length 88, rules
  E/F/W/I/UP/B/BLE/SIM/RUF/S/C4/PIE). Run `ruff format src tests`.
- Use `from __future__ import annotations` and type hints on new/changed
  public APIs. Keep `ty` clean for included modules and widen the ratchet when
  you touch new packages; do not weaken the existing include list silently.
- Keep `core/` UI-free and side-effect-light. Use `graphmatrix.log.get_logger`
  and `configure`; do not print to stdout from code that runs in the MCP server
  or bridge protocol channels (`stdout` is protocol/JSON-RPC; logs go to
  stderr/file). Avoid silently swallowed exceptions; raise actionable errors or
  log at the appropriate level.
- Preserve command-based mutations for undo/timeline/provenance; validate
  inputs and reject invalid data clearly. Restricted column formulas are not a
  security sandbox for arbitrary Python — do not execute untrusted code there.
- Tests belong in `tests/test_*.py` and must be deterministic/headless with no
  dependency on a display, network, or Qt. Use `tmp_path` for files.

### Rust

- Run `cargo fmt --all`; formatting is CI-gated. Follow the surrounding style
  in the relevant crate. `cargo clippy --workspace --all-targets -- -D
  warnings` must pass.
- Keep `gm-app` as UI/shell/presentation and `gm-bridge` as protocol/DTO/client;
  do not add scientific calculations or project-model rules to Rust. Use typed
  DTOs/serde where practical and keep stringly dispatch additions minimal.
- UI mutations must handle failures visibly, respect revisions/request ids, and
  leave a retry/reconnect path. Do not introduce fire-and-forget project edits
  or silent demo fallbacks. Demo data is only for explicit `--demo`/screenshot
  mode.
- Add reducer/component tests for pure logic (layout, hit testing, form
  semantics, selection math) in the relevant crate. Avoid `unwrap()`/`expect()`
  on user/project/IPC data paths; return errors or display actionable
  messages.
- Keep stdout free of debug prints in the binary; use stderr/logging.

### Documentation

- Follow the writing rules in [docs/README.md](docs/README.md): direct,
  concrete, present tense, no hype, no invented behavior. Document what the
  code does and name optional extras clearly.
- Update the page that owns a behavior rather than duplicating the same fact.
  Keep architecture/capability claims aligned with the native GPUI + Python
  sidecar design. Do not describe Qt/PySide6, Qt env vars, PyVista live UI, or
  Python `gpui-toolkit` as current. Historical details go only in
  `docs/historical/qt-python-host.md` (marked historical).
- CI covers Linux, Windows, and macOS; do not claim platforms/features beyond
  the workflows. Keep Sphinx warnings-as-errors clean (`python
  docs/build_docs.py`) and add new pages to `docs/index.md`/navigation.
- Do not record specific test counts unless verified in the same change; say
  "the Python and Rust test suites" when a count would go stale.

## Toolchain updates and MSRV policy

The workspace uses Rust edition 2024. `rust-toolchain.toml` pins Rust **1.95.0**
(MSRV **1.95.0**; components `rustfmt`, `clippy`) and is authoritative for
formatting, Clippy, tests, and builds. Python minimum is **3.10+**. Updates to
the pinned Rust toolchain or MSRV are dedicated PRs with:

- the reason (dependency requirement, compiler fix, security), and at least
  four weeks of stable availability before bumping the pin,
- `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D
  warnings`, `cargo test --workspace --exclude graphmatrix-gpui`, and
  `cargo build --release -p graphmatrix-gpui` passing on Linux, Windows, and
  macOS,
- updated docs if prerequisites or MSRV change.

Do not raise Python or Rust minimum versions opportunistically in feature PRs;
discuss it in an issue/PR first. Keep `Cargo.lock` committed and record
provenance for the vendored `gpui`/`xattr` patches in `vendor/` when updating
them. Full policy text is in
[docs/development.md#toolchain-and-msrv-policy](docs/development.md#toolchain-and-msrv-policy).

## Commit and pull request checklist

Use concise, imperative commit messages that say what changed and why, and keep
generated artifacts out of commits. Use the PR template. Keep changes focused
and reviewable; separate refactors, behavior changes, and toolchain/dependency
updates where practical. In your PR include:

- [ ] Summary of what changed and why, linked issue/roadmap item if applicable.
- [ ] Reproduction/version/platform details for bug fixes (use the issue
      templates; include GraphMatrix version/commit, OS/arch, install method,
      desktop/display, sidecar status, and redacted logs).
- [ ] Tests added or updated for behavior changes; regression test for each
      fixed bug where feasible.
- [ ] Evidence: exact commands run and results for Python tests, lint, format,
      type checks; Rust fmt, Clippy, tests, and release build if Rust changed;
      docs build if docs changed; MCP/live smoke if automation/IPC changed.
- [ ] Architecture boundaries respected: no scientific logic duplicated in
      Rust, no Qt/UI imports in `core/`, bridge contract changes reflected on
      both sides with tests.
- [ ] Failure paths handled: visible errors, revision/request safety, no silent
      fallback/false success; UI states truthful when sidecar is disconnected.
- [ ] Docs updated in the owning page; no stale Qt/PyVista/Python-host claims;
      historical notes in `docs/historical/` only. Changelog/release notes are
      handled by maintainers unless requested.
- [ ] No secrets, personal data, generated build artifacts (`.venv/`, `target/`,
      `dist/`, `docs/_build/`, `docs/auto_examples/`, `__pycache__/`), or
      unrelated formatting churn.
- [ ] Security issues were reported privately, not in the PR/issue.

Small documentation-only changes still need accurate links and a clean docs
build when feasible. Maintainers may request preference/perf evidence for UI or
bridge changes; see `ROADMAP.md` for the release gates.

## License

By contributing, you agree that your contributions are licensed under the MIT
License (see [LICENSE](LICENSE)).
