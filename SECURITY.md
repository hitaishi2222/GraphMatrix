# Security Policy

## Supported versions

GraphMatrix is pre-1.0 beta software. Only the latest 0.1.x release receives
security fixes. Older releases, development snapshots, and forks are
unsupported.

| Version | Supported |
| --- | --- |
| 0.1.0 (latest beta) | Yes — security fixes on a best-effort basis |
| Older 0.0.x / 0.1.x releases | No |
| Unreleased branches / development builds | No |

## Reporting a vulnerability

**Do not report security vulnerabilities in public issues, pull requests,
discussions, or chat.**

Preferred private channel: use GitHub's **private vulnerability reporting** for
this repository:

1. Open the repository's **Security** tab.
2. Click **Report a vulnerability**.
3. Provide the details below. GitHub keeps the advisory private until a fix and
   disclosure plan are ready.

If GitHub private vulnerability reporting is unavailable, email the maintainer
security contact at the placeholder address
**`security@graphmatrix.invalid`** (replace/configure the real maintainer
address before publishing this policy; do not send sensitive data to an
unmonitored placeholder). If neither channel is available, contact a maintainer
privately through their repository profile and ask for a secure channel rather
than opening a public issue.

Please include:

- GraphMatrix version/commit and how it was installed (source checkout, release
  artifact/installer, platform, architecture, OS version).
- Whether the issue affects the native UI (`graphmatrix-gpui`), Python sidecar
  (`graphmatrix.bridge`/`graphmatrix-bridge`), MCP server, CLI, or project/
  importer handling.
- Affected component and version, prerequisites, reproduction steps or a
  minimal proof of concept, and observed vs expected behavior.
- Impact assessment: what an attacker can read/modify/execute and under what
  trust boundary (for example same-user process, loopback MCP, malicious project
  file, malicious script).
- Relevant logs/screenshots with secrets and personal data redacted. Do not
  attach private projects or credentials.

We will acknowledge receipt on a best-effort basis, investigate, coordinate a
fix and disclosure timeline with you, and credit reporters when appropriate.
We do not offer a bug bounty or guaranteed response SLA. Please allow a
reasonable coordinated-disclosure window (for example 90 days) before publishing
details.

## Trust model and scope

GraphMatrix is a local desktop application, not a sandbox. It runs with your
user privileges, reads and writes your files, and executes Python and native
dependencies. The boundaries below are documented behavior; bypassing them in
ways that cross trust boundaries is in scope, while "the app runs local code
when the user asked it to" is not a vulnerability by itself.

### Console, scripts, macros, pipelines, and MCP `run`

- The embedded Python **Console**, macro/script runner, CLI `code` pipeline
  steps, and MCP `run`/`live_run` execute **arbitrary Python** in the sidecar or
  MCP process with your user privileges, including filesystem, subprocess, and
  network access. They are not sandboxed or permission-restricted.
- **Column formulas** are evaluated in a restricted AST/numpy environment and
  intentionally reject arbitrary Python, but this is a data-expression feature,
  not a security boundary for untrusted code.
- Only run scripts, pipelines, macros, projects, and MCP sessions you trust, or
  review them before execution. An untrusted project, script, or plugin can
  behave with all the authority of your user account.
- Python plugin modules (`graphmatrix.plugins`) and custom importers
  (`register_importer`) execute in the Python process when loaded. There is no
  plugin capability sandbox or signature verification.

### Capability boundaries and read-only inspection

The sidecar advertises method metadata in `app.capabilities` and
`contracts/bridge_schema.json`: read-only inspection methods
(`snapshot.full`, `snapshot.delta`, `worksheet.rows`, `analysis.tools`,
`schemas.get`, `task.status`/`task.list`, …) are separated from mutating
methods (`mutation_methods`), which require `base_revision`/`request_id` and
are serialized. This separation is a reliability contract, not an
authentication boundary; same-user/loopback access still grants full
authority. See `docs/trust-model.md` for the full trust-model summary.

### MCP server and live IPC

- **Standalone MCP session tools** (`connect`, `summary`, `run`, `digitize`,
  `export`) act on projects in the MCP server process. Client-launched stdio is
  the recommended deployment.
- **Port-based HTTP/SSE MCP** binds `127.0.0.1` by default and has **no built-in
  authentication or TLS**. Any process/network client that can reach the port
  can call its tools, including `run` (arbitrary Python). Keep it on loopback or
  place it behind your own authenticated, encrypted access control; do not
  expose it to untrusted networks. Remote exposure requires explicit user
  consent and infrastructure outside GraphMatrix.
- **Live window control** uses the Python sidecar's local IPC endpoint: a
  Unix-domain socket in the state directory (`ipc-<pid>.sock`, mode `0600`) plus
  an endpoint description (`ipc-<pid>.json`) on POSIX. It is designed for
  same-user access; any process running as the same user (or able to access the
  socket/file) can issue live operations, including `run` (arbitrary Python),
  `ui` actions, export/save, and reading project data. Do not run untrusted
  local processes under the same user while relying on the live bridge as a
  security boundary.
- Set `GRAPHMATRIX_SIDECAR_IPC=0` to disable the sidecar live socket when it is
  not needed. `live_screenshot` invokes external compositor tools
  (`hyprctl`/`grim` on Hyprland) and briefly focuses the GraphMatrix window; it
  is not a general screen-capture facility.
- Shortcut tools modify `shortcuts.json` in the user config directory and apply
  live to the running window; they require live IPC and are not an offline
  privilege boundary.

### Sidecar process

- `graphmatrix-gpui` launches a child sidecar process: a bundled
  `graphmatrix-bridge` executable when present, otherwise a local Python
  interpreter running `python -m graphmatrix.bridge` in a source checkout.
- The sidecar inherits the user's environment and privileges. It is a separate
  process for architecture/packaging reasons, **not** an OS sandbox or
  privilege-separation boundary. Compromise of the UI or sidecar affects the
  same user account.
- Sidecar discovery can be influenced by `GRAPHMATRIX_BRIDGE`,
  `GRAPHMATRIX_RESOURCE_DIR`, `GRAPHMATRIX_PYTHON`, `PATH`, and (in a source
  checkout) `PYTHONPATH`/the Python environment. Setting these variables to
  untrusted executables or interpreters executes that code as your user; protect
  your environment and install locations.
- Release bundles include a frozen Python sidecar so users do not need a system
  scientific Python, but the sidecar still runs the bundled Python scientific
  stack (NumPy/SciPy/lmfit/matplotlib, etc.) with the same privileges.
- The sidecar's stdio protocol is length-prefixed JSON (protocol v1, max 64 MiB
  frame, 15 s synchronous request timeout). Malformed/oversized frames are
  rejected; these limits are reliability guards, not a hostile-process sandbox.
- Python logs/autosave recovery files and live socket/endpoint files live under
  the state directory (`$XDG_STATE_HOME/graphmatrix` or
  `~/.local/state/graphmatrix` on POSIX). Protect that directory as user data;
  autosave recovery contains project contents.

### Project files, imports, and untrusted data

- `.rsproj` archives, Origin files (`.opj`, `.opju`, `.ogw`, `.ogg`, `.ogm`,
  and variants), spreadsheets, CSV/Parquet/HDF5/NetCDF inputs, images, and
  style templates are parsed by Python/native code. They are treated as
  untrusted input for validation/error-handling purposes (malformed/oversized/
  truncated files should fail clearly), but parsers are not claimed to be
  hardened against a determined memory/CPU attack. Do not open untrusted files
  in a high-value account/session without reviewing the risk.
- Python `eval`/`exec` style features are limited to the documented console/
  script/pipeline/MCP surfaces; column formulas use a restricted evaluator.
- Opening project files does not bypass OS filesystem permissions, but a project
  can reference/import local paths when the user triggers import/export or runs
  scripts.

### Supply chain and vendored dependencies

- Release artifacts include the Rust UI, frozen Python sidecar, and a
  `SHA256SUMS` file. Verify checksums before running installers; unsigned
  artifacts are labeled as unsigned. Code signing/notarization status is tracked
  in the release notes (see `docs/PACKAGING.md`).
- `Cargo.toml` patches `gpui` and `xattr` to local copies under `vendor/`. Their
  upstream version/commit, local patches, license notices, and update/ownership
  procedure are part of the dependency/security review scope (ROADMAP §4.3).
- **Triaged advisory (2026-12-30):** Pillow ≤13.0.0 is affected by
  CVE-2026-137940 (ImageMath integer division/modulo hardware exception on a
  crafted mode-`I` image). No fixed Pillow release exists yet. GraphMatrix uses
  Pillow for image decoding/preview in the digitizer and does not call the
  vulnerable `ImageMath` divide/modulo operations. CI's `pip-audit` check
  carries a narrowly scoped `--ignore-vuln CVE-2026-137940` exception that must
  be removed when a fixed Pillow release is available.
- Report vulnerabilities in GraphMatrix or its integration of vendored/
  third-party components through the private reporting process above. Upstream
  dependency vulnerabilities should also be reported upstream.

### Out of scope (examples)

- Unauthorized use caused by deliberately running untrusted Python/MCP code,
  exposing unauthenticated HTTP/SSE MCP beyond loopback, or giving untrusted
  local processes same-user access while the live bridge is enabled.
- Denial of service from intentionally huge/hostile local project files beyond
  the documented validation/limits.
- Missing OS-level sandboxing/anti-malware behavior that GraphMatrix does not
  claim to provide.
- Vulnerabilities in unsupported versions or modified third-party builds.

## Security hardening in progress

Release 0.0.5 and later roadmap items strengthen failure visibility, revision
checking, sidecar supervision, dependency auditing, SBOM/third-party notices,
and secure release verification. See `ROADMAP.md` (§4 and later releases) for
the current status. If you find a gap between this policy and shipped behavior,
report it privately so it can be fixed and documented.
