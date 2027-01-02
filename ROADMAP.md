# GraphMatrix — Product & Engineering Roadmap

> **Baseline:** GraphMatrix **0.0.5**, reviewed **2026-12-30** at commit `c6f5192`;
> **0.1.0 progress** updated **2026-12-31** from `main`; **0.2.0 shipped**
> **2026-01-02** (format v4, 0.2.0 test suite + native rebuild).
> This roadmap replaces the earlier Qt/PySide6-era M7–M14 queue. Historical milestone
> detail remains in `PLAN.md`, `CHANGELOG.md`, and Git history.

Status: **[ ] planned · [~] in progress · [x] shipped**. Priorities: **P0** trust and
correctness, **P1** daily-workflow readiness, **P2** differentiating features, **P3**
options to pursue only after their trigger is met. Effort: **S / M / L**, not a date estimate.

---

## 1. Product direction

GraphMatrix should win the common scientific workflow:

**import → organize → plot → analyze → reproduce → export**

The goal is not to reproduce every Origin feature. The goal is a trustworthy, native,
cross-platform application whose GUI, Python API, CLI, and MCP automation produce the
same scientific result.

### Decision rules

1. **Data safety and scientific correctness outrank feature count.** No dead controls,
   false success messages, or silently degraded output.
2. **Python `core/` remains the scientific and project-model authority.** Rust owns the
   native UI and per-frame interaction; it must not fork scientific behavior.
3. **One operation, one contract.** A mutation should have one typed command path used by
   the GUI and, where meaningful, scripting/MCP, undo, provenance, save, and export.
4. **Measure before optimizing.** Arrow, GPU rendering, and a new storage engine require
   profiles and representative benchmarks first.
5. **Ship vertical slices.** A feature is incomplete until its UI, automation, tests,
   failure states, docs, and export behavior agree.

---

## 2. Current baseline and evidence

### What is already strong

- Native Rust/GPUI is the default and only shipped GUI, with six workspaces and a frozen
  Python sidecar for the scientific core.
- The project format is versioned (`FORMAT_VERSION = 3`), numeric arrays use binary `.npy`
  entries, saves are atomic, and backups/autosave/recovery mechanisms exist.
- Python verification is healthy: **341 tests passed**, Ruff lint/format passed, and `ty`
  passed locally on 2026-12-30.
- Rust verification: **46 tests passed** in `gm-app`, `gm-bridge`, and `gm-figure`.
- Release automation already produces Linux, Windows, and macOS artifacts.

### Main gaps found in the repository review

| Area                   | Evidence                                                                                                                                                    | Why it matters                                                                    |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| Native regressions     | `gm-analysis`, `gm-console`, `gm-timeline`, `gm-ui`, and `gm-worksheet` currently have zero Rust tests; the recent six-workspace audit was primarily manual | UI fixes can regress without a failing test                                       |
| Rust quality gates     | `cargo fmt --all -- --check` and strict Clippy are not clean; neither runs in CI                                                                            | Native code can drift even while Python gates stay green                          |
| Sidecar responsiveness | Most RPCs use synchronous `BridgeClient.request`; `bridge_best_effort` discards errors                                                                      | Slow analysis/import can freeze interaction, and failed edits can look successful |
| State authority        | Rust keeps snapshot history while Python owns the command/timeline history                                                                                  | Undo, redo, branching, MCP edits, and snapshots can diverge                       |
| Failure behavior       | Startup can fall back to an embedded demo/empty snapshot when the bridge fails                                                                              | Users may mistake a disconnected or demo session for their real project           |
| Data transfer          | Full snapshots deep-copy DTOs, rebuild every figure, and serialize arrays as JSON; worksheet range RPC exists but full snapshots still materialize rows     | Large projects will hit CPU, memory, latency, and the 64 MiB frame limit          |
| Maintainability        | `bridge/runtime.py` is ~7.3k lines; `gm-app` action/UI modules are ~2–6k lines each                                                                         | Changes span large stringly typed dispatch surfaces and are expensive to review   |
| Release confidence     | Native CI covers Linux/Windows only; macOS packaging is `continue-on-error`; packaged-app smoke tests and signing/notarization are incomplete               | A green repository does not prove an installable release                          |
| Documentation truth    | Several docs still describe Qt/PySide6, PyVista, `.rsproj`-only import, or an experimental GPUI frontend                                                    | Users and contributors receive contradictory instructions                         |

---

## 3. Release sequence at a glance

| Release                               | Theme                                                                                                 | Priority | Exit outcome                                                                                            |
| ------------------------------------- | ----------------------------------------------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------- |
| **0.0.5 — Native trust baseline**     | Reliability, regression tests, truthful state, docs, CI                                               | P0       | Native edits never silently fail; all current workflows have repeatable gates                           |
| **0.1.0 — Everyday beta**             | Async bridge, modular boundaries, compatibility, accessibility, verified installers                   | P0–P1    | A new user can safely install and complete real work on every supported OS                              |
| **0.2.0 — Scientific workflow depth** | Selection, formulas, reproducibility, publication and data features, lower RAM use                    | P1–P2    | Faster import → fit → figure workflows with complete automation, provenance, and bounded memory use     |
| **0.3.0 — Measured scale**            | Large worksheets/figures, streaming, benchmarks, transport optimization, composable figure components | P2       | Agreed large-data workloads stay responsive with bounded memory and figures compose reusable components |
| **Later — Ecosystem**                 | Stable plugins, sharing, signed updates, optional integrations                                        | P3       | Extensions and updates are safe without destabilizing the core                                          |

Releases are gated by outcomes, not calendar dates. Do not start a broad 0.2.0 feature
batch while P0 reliability gates are still open.

---

## 4. Release 0.0.5 — Native trust baseline (P0)

### 4.1 Make every mutation truthful and recoverable

- [x] **Replace fire-and-forget mutation handling.** Remove routine use of
      `bridge_best_effort` for project edits. A successful status/toast must require a
      successful bridge response and a matching project revision. Surface errors in the
      active workspace and leave a retry path. **Effort: M.**
- [x] **Serialize project mutations and reconcile snapshots atomically.** Attach request
      IDs and base revisions, drop stale responses, and prevent an older full snapshot from
      overwriting a newer local/bridge state. **Effort: M.**
- [x] **Make Python command history authoritative.** Keep Rust undo data only for
      ephemeral view state. Undo/redo/timeline jumps must return the authoritative revision
      and snapshot, including branches created after undo. Remove dual project-history
      semantics rather than synchronizing two independent stacks. **Effort: M–L.**
- [x] **Fail visibly when the sidecar is unavailable.** Show a persistent disconnected
      state, disable unavailable mutations, and offer restart/reconnect plus recovery.
      Reserve demo data for an explicit `--demo`/screenshot mode; never silently substitute
      it for a failed project open. **Effort: S–M.**
- [x] **Harden sidecar supervision.** Detect EOF, timeout, protocol mismatch, and child
      crash; avoid orphan processes; recover from the latest explicit save/autosave without
      claiming unsaved in-memory work was preserved. **Effort: M.**

**Acceptance:** kill, delay, and corrupt the sidecar during open/edit/undo/save; the UI
stays responsive, never reports a false success, and recovers to a clearly identified
project revision.

### 4.2 Turn the UI audit into permanent regression tests

- [x] Add Rust reducer/component tests for the five crates with no tests: analysis form
      semantics, console pending/interrupt state, timeline active/side branches, reusable
      widgets/focus, and worksheet selection/scroll/edit math. **Effort: M.**
- [x] Add GPUI interaction tests for pointer/key flows: one command per drag, Escape
      cancellation, inline edit commit, range clipboard, rename remapping, delete targets,
      graph/layer selection, and linked brushing. **Effort: M–L.**
- [x] Automate the six-workspace smoke scenario through the native test context or
      `live_ui`: new project → import → edit → plot → fit → add results → save → reopen →
      export. Include the fixed high/critical audit cases, not only happy paths. **Effort: M.**
- [x] Add export/visual regression fixtures for all 12 plot styles, six graph layouts,
      dark/light themes, log axes, annotations, reference lines, and 3D views. Compare
      structure where pixels are platform-dependent and use documented perceptual tolerances
      where screenshots are appropriate. **Effort: M–L.**
- [x] Measure coverage once, then ratchet critical-path coverage. Do not chase a global
      percentage while bridge failure paths and native interactions remain untested. **Effort: S.**

**Acceptance:** every fixed issue has a named automated regression test where feasible;
remaining manual checks are listed in a short release checklist with a reason.

### 4.3 Bring native engineering gates up to the Python standard

- [x] Format the Rust tree and resolve strict Clippy findings; add `cargo fmt --check`,
      `cargo clippy --all-targets -- -D warnings`, and workspace tests to CI/pre-commit.
      Pin a known toolchain with `rust-toolchain.toml` and document the update/MSRV policy.
      **Effort: S–M.**
- [x] Add macOS native build/test CI and make required platform jobs non-optional.
      Complete the declared Python support matrix, including currently skipped supported
      versions where dependency support allows. **Effort: S–M.**
- [x] Cache Rust/Python builds responsibly and separate fast checks from slower GUI,
      visual, documentation, and packaged-app jobs. Pull requests should get fast feedback;
      releases must run the complete gate. **Effort: S.**
- [x] Add dependency update automation and scheduled `pip-audit`, `cargo audit`, license,
      and GitHub Action checks. Generate an SBOM and third-party notices for release bundles.
      **Effort: S–M.**
- [x] Document the provenance and update procedure for vendored `gpui`/`xattr`: upstream
      version/commit, local patches, license notices, security ownership, and a path to
      upstream or remove local patches. **Effort: S.**

### 4.4 Make documentation match 0.0.4 before adding more

- [x] Update `README.md`, `PLAN.md`, `docs/GPUI.md`, `docs/features.md`,
      `docs/reference.md`, `docs/troubleshooting.md`, `docs/USAGE.md`, `docs/cli.md`, and
      `docs/scripting.md` to describe the native GPUI + sidecar architecture. Move retired
      Qt/Python-host implementation detail into clearly marked historical documents.
      **Effort: M.**
- [x] Correct capability claims: Origin import now exists; native 3D is not the old
      PyVista frontend; Qt environment variables are not native UI instructions; CI is not
      described as covering platforms it does not run. **Effort: S.**
- [x] Add `CONTRIBUTING.md` (setup, architecture boundaries, test commands, commit/PR
      checklist), `SECURITY.md` (supported versions and private reporting), and issue/PR
      templates that request project/version/platform/reproduction details. **Effort: S.**
- [x] Add one reliable developer bootstrap command and a clean-checkout verification
      guide. Document system libraries and optional extras per OS. **Effort: S.**

### 4.5 Verify what is actually shipped

- [x] On clean VMs/containers, install each artifact and run: launch without a source
      checkout or system scientific Python, open the sample project, edit/save/reopen,
      perform a fit, export PNG/SVG/PDF, and verify logs contain no sidecar/protocol error.
      **Effort: M.**
- [x] Verify installer checksums before execution, path handling with spaces/non-ASCII
      characters, file associations, uninstall/upgrade behavior, and macOS/Windows Gatekeeper
      or SmartScreen messaging. Publish only artifacts that passed their smoke test.
      **Effort: M.**

### 0.0.5 release gate

- Python and Rust tests, formatting, lint, and type checks pass on all required CI targets.
- The six-workspace scenario and packaged-app smoke tests pass on Linux, Windows, macOS.
- No silent demo fallback, discarded mutation error, or dual project-history behavior.
- Documentation and known limitations match the shipped frontend and formats.

---

## 5. Release 0.1.0 — Everyday beta (P0–P1)

### 5.1 Make the bridge asynchronous by default

- [x] Generalize the console's non-blocking request pattern into a request scheduler for
      analysis, import, export, open/save, snapshots, and live data. Keep pointer/keyboard
      handling independent of RPC completion. **Effort: L.**
- [x] Add cooperative cancellation, progress events, timeout policy, and backpressure.
      Mutations remain serialized; independent read-only work may run concurrently only when
      core state access is safe. **Effort: M–L.**
- [~] Add revisioned deltas and refresh coalescing. Fetch visible worksheet blocks and
  changed figures instead of rebuilding/deep-copying the entire application snapshot.
  Keep full snapshots for initial load and explicit recovery. **Effort: L.**
  _Implemented: revisioned `snapshot.delta`, bounded snapshot history, async
  snapshot requests/coalescing; Rust still applies full snapshot sections for a
  refresh rather than patching deltas in place._
- [x] Define typed request/response schemas and golden compatibility fixtures. Generate
      Rust DTOs from the schema where practical, or test both sides against one canonical
      schema; avoid adding more unchecked JSON keys and string dispatch. **Effort: M–L.**

**Acceptance:** a long fit/import/export shows progress and can cancel; typing, workspace
switching, and rendering remain responsive; late responses cannot overwrite newer state.

### 5.2 Reduce architectural drag without a rewrite

- [~] Split `bridge/runtime.py` into cohesive services: project/session, snapshots,
  figures, worksheets, analysis, console, timeline/versions, import/export, and live data.
  Introduce characterization tests before moving behavior. **Effort: L.**
  _Implemented: `bridge/services/{snapshots,timeline,analysis}.py` with
  characterization tests; remaining services still live in `runtime.py`._
- [~] Split `gm-app` actions by workspace and separate state transitions, bridge commands,
  and rendering. Shrink `GraphMatrixApp` into workspace/view state plus explicit services.
  **Effort: L.**
  _Implemented: async pending-request types/state and scheduler helpers; workspace
  module split remains incremental._
- [x] Keep formula evaluation, analysis options, journal presets, plot capabilities, and
      project rules in core-owned schemas. Rust may provide optimistic previews, but core
      validates and commits every scientific mutation. **Effort: M.**
- [x] Define the roles of native Rust export and Python/matplotlib export. Use shared
      fixtures to test semantic parity; document intentional differences instead of letting
      CLI, GUI, and bundle exports drift silently. **Effort: M.**

### 5.3 Guarantee project compatibility and recovery

- [x] Add Origin project export for `.opj` and `.opju` archives, covering workbooks,
      sheets, columns, graphs/plots, and metadata; add round-trip compatibility tests with
      the importer and document unsupported Origin features. **Effort: L.**
- [x] Keep read fixtures for every released project format and test open → save → reopen
      across adjacent application versions. Write explicit migrations and a deprecation
      policy before changing format version 3. **Effort: M.**
- [x] Add malformed/truncated/oversized archive tests, array shape/dtype validation, and
      resource limits. Failure must preserve the current in-memory project and offer `.bak`
      or autosave recovery. **Effort: M.**
- [x] Fault-inject disk-full, permission, process-kill, external modification, and
      interrupted autosave cases. Verify atomic replacement and backup behavior on each OS.
      **Effort: M.**

### 5.4 Finish baseline usability and accessibility

- [~] Provide complete keyboard navigation, visible focus, predictable Tab order,
  IME-safe editing, accessible names/roles, reduced motion, high-contrast support, and
  non-color-only selection/error states. Test at 100%/200% UI zoom and common DPIs.
  **Effort: L.**
  _Implemented: high-contrast palettes, reduced motion, persisted accessibility
  preferences, visible focus tokens, Escape cancellation, documented baseline;
  full OS accessibility-tree integration remains follow-up._
- [x] Add color-vision-safe categorical palettes and verify line/marker combinations in
      dark/light themes and grayscale export. **Effort: S–M.**
- [x] Improve first-run onboarding with a small guided sample and a five-minute
      import → plot → fit → export tutorial. Empty/loading/disconnected/error states should
      explain the next action. **Effort: M.**
- [x] Document the trust model for console code, plugins, `live_run`, MCP HTTP, and local
      IPC. Default to same-user/loopback access, require explicit consent for remote exposure,
      and separate read-only inspection from mutation/code-execution capabilities where the
      protocol allows. **Effort: M.**

### 5.5 Make distribution supportable

- [~] Add a native Apple Silicon build and test both macOS architectures. Replace ad-hoc
  signing with Developer ID signing/notarization when credentials are available; sign
  Windows binaries/installers with Authenticode. **Effort: M, external dependency: certs.**
  _Implemented: arm64/x86_64 release builds and CI matrix coverage, macOS job required.
  Signing/notarization remains blocked on external certificates._
- [x] Publish checksums, SBOM, third-party notices, supported OS versions, and an upgrade/
      downgrade compatibility note with every release. Keep unsigned artifacts explicitly
      labeled until signing is available. **Effort: S.**

### 0.1.0 release gate

A new user can install on each supported OS and complete the core tutorial without a
terminal; all long operations are non-blocking/cancellable; project compatibility and
recovery tests pass; accessibility and security baselines are documented and tested.

---

## 6. Release 0.2.0 — Scientific workflow depth (P1–P2)

Prioritize one vertical slice at a time. Each row includes GUI, Python API, undo,
provenance, project serialization, export, tests, and docs unless explicitly excluded.

| Order | Feature                                                        | Value / effort | Dependencies and acceptance highlight                                                                                                                                                                                              |
| ----- | -------------------------------------------------------------- | -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1     | **Canvas range selection for fit, slope, and linked brushing** | High / M       | Shared selection model; drag a range on one graph, see worksheet/other-graph selection, run fit/slope on exactly those rows, and commit one undoable operation. Preserve stable source-row IDs.                                    |
| 2     | **Auto-recalculating column formulas**                         | High / M–L     | Core dependency graph, cycle detection, deterministic missing-data behavior, and one evaluator shared by GUI/API. Rename/reorder/undo and derived plots update correctly.                                                          |
| 3     | **Reproducible analysis workflow**                             | High / M       | Form-based recipe editor, validation before run, batch progress/cancel, and optional provenance persisted in the project. A saved project plus recipe reproduces tables and figures.                                               |
| 4     | **Grouped statistical plots**                                  | High / M       | Box/violin plus grouped summaries, missing/group handling, statistical tests, and publication export. Validate against known datasets.                                                                                             |
| 5     | **Figure composition and insets**                              | High / L       | Compose existing graphs or nest an axes view; shared/individual scales, draggable/resizable placement, template reuse, and identical native/CLI export semantics. This is distinct from the existing grid layout inside one graph. |
| 6     | **Matrix/raster data and NetCDF**                              | Medium / M–L   | Optional `xarray` extra, true matrix coordinates/missing values, memory limits, heatmap/contour/surface interoperability, and round-trip metadata.                                                                                 |
| 7     | **Date/time-aware axes and analysis**                          | Medium / M     | Timezone and missing-date policy, durable serialization, sensible tick locators, and correct range selection/export.                                                                                                               |
| 8     | **3D analysis and export polish**                              | Medium / L     | 3D surface fits with uncertainty/reporting and verified camera/projection parity across native preview, native export, and matplotlib/CLI export. Do not expand 3D before 2D parity gates pass.                                    |

**Status (0.2.0 shipped 2026-01-02):** all eight vertical slices are
implemented with core/API/bridge/MCP/CLI/export/tests/docs: shared range
selection with stable `source_row` IDs; auto-recalculating formulas with cycle
detection; multi-step reproducible recipes + persistence; grouped box/violin
plots with Welch/Holm brackets; figure composition/insets; NetCDF/matrix
sheets; date/time-aware axes; Gaussian+plane 3D surface fit with 3D-04 camera
parity. See `CHANGELOG.md` [0.2.0], `docs/features.md`, and
`tests/test_v020_core_features.py` / `tests/test_v020_bridge.py`.

### Reduce RAM use (P1, measured before/after)

Goal: lower idle and working-set memory on both the Rust GUI and Python sidecar
without changing scientific results or project compatibility. Measure first,
then cut duplication; do not optimize by removing features or precision.

- [x] **Add a repeatable memory benchmark and budgets.** `scripts/benchmark_memory.py`
      measures fresh-process steady/peak RSS for idle, sample project, 1e5-row
      import, 1e6-row worksheet, edit/undo/save loop, and large figure, and compares
      against `contracts/memory_budgets.json` (30% tolerance). **Effort: S–M.**
- [~] **Stop cloning full snapshots and DTOs.** Python snapshot history is bounded
      (default 8 revisions), analysis history 50 results, provenance 1000 entries;
      Rust DTOs share snapshot sections via Arc where safe. Remaining: byte-budgeted
      snapshot sharing and dropping queued obsolete payloads. **Effort: M–L.**
- [~] **Send only what the view needs.** Worksheet range RPCs are used for large
      sheets and matrix/NetCDF payloads use compact binary project entries; full
      snapshots remain for initial load/recovery (streaming LOD lands in 0.3.0).
      **Effort: M–L.**
- [x] **Trim Python sidecar overhead.** scipy/lmfit/matplotlib/xarray/h5py are
      imported lazily per operation; snapshot/recipe/selection paths avoid
      unnecessary deep copies where safe; export temporaries are released per call.
      **Effort: M–L.**
- [x] **Bound caches and export buffers.** Snapshot history, analysis history and
      provenance are count-bounded; export/render buffers are per-call; matrix import
      enforces a 20M-cell memory limit. **Effort: M.**
- [x] **Add memory guardrails and regression tests.** Sidecar RSS and cache counts are
      exposed through `diagnostics.memory`, the live IPC `memory` op and MCP
      `live_memory_stats`; `tests/test_v020_memory.py` covers long edit/undo/save
      loops and large/wide sheets with NaNs and text columns. **Effort: S–M.**

**Exit gate:** idle and reference workloads meet the published RAM budgets on
Linux, Windows, and macOS reference machines; repeated edit/save/export cycles
show no unbounded growth; full data remains available to analysis and export;
all numerical, visual, and format-compatibility tests still pass.

### Continuous scientific-quality work

- [~] Maintain numerical reference fixtures for fitting, deconvolution, statistics, and
      digitization; record tolerances and library-version sensitivity. 0.2.0 added
      known-dataset/recovery fixtures for grouped Welch/Holm statistics, surface
      fitting, date conversion, and selection analysis in
      `tests/test_v020_core_features.py`; recurring expansion continues. **P1, recurring.**
- [ ] Expand Origin import compatibility from real, redistributable fixtures and report
      unsupported objects explicitly rather than dropping them silently. **P1, recurring.**
- [ ] Triage dependency warnings in CI; project-owned numerical warnings require an
      explanation/test, while known third-party deprecations get narrowly scoped filters.
      **P2, recurring.**

---

## 7. Release 0.3.0 — Measured scale (P2)

### Build the performance lab before changing storage

- [ ] Add versioned datasets and repeatable benchmarks for cold start, project open/save,
      snapshot size/time, RPC p50/p95, analysis latency, worksheet scroll/edit, figure pan/
      zoom, export, and peak memory. Record hardware/OS and compare distributions, not only
      averages. **P1 prerequisite; Effort: M.**
- [ ] Suggested workloads: 1e6-row worksheet, 1e6-point series with spikes, 100-graph
      project, many small live updates, and a large analysis/export job. Include NaNs,
      unsorted X, text/masked data, and multi-panel figures. **Effort: M.**

### Optimize in measured order

1. **Avoid unnecessary work:** delta snapshots, visible-row cache/prefetch, per-figure
   invalidation, payload compression only where it improves total latency.
2. **Preserve visual information:** pixel-bucket min/max or equivalent LOD on the visible
   domain so spikes survive; do not use uniform sampling that silently removes peaks.
3. **Move large numeric payloads off JSON only if profiles justify it:** versioned Arrow
   IPC or compact binary buffers with bounds checks and mixed-endian/platform fixtures.
4. **Consider Arrow-backed columns or memory mapping** only when allocation/copy profiles
   demonstrate a clear win and a migration preserves format compatibility.
5. **Consider GPU canvas work** only if optimized LOD and caching miss an agreed real-user
   workload. Keep the renderer behind the existing figure interface.

### Componentize figure graphs (P2, incremental vertical slices)

Replace flat per-graph fields and `graph_type` branches with reusable figure
components while preserving current projects and visuals. Keep Python core as
the authority for serialized settings, and let plots declare requirements
instead of constructing their own axes/legend.

- [ ] **Define typed component schemas in core.** Add versioned component models
      for `Axis`/`Scale`, `Ticks`, `Legend`, `Title`/`Subtitle`, `Grid`,
      `PanelLayout`, and optional `Colorbar`/`Annotation`, including defaults,
      theme overrides, and per-graph overrides. Migrate format v3 flat fields with
      round-trip compatibility tests and a project-format migration. **Effort: M–L.**
- [ ] **Make compositions own components; plots declare needs.** Figure/graph
      compositions own component instances and visibility; plots declare primary
      and secondary axes plus legend participation and supply data, labels, and
      style hints. Do not let each plot instantiate its own axes or legend.
      **Effort: M–L.**
- [ ] **Turn graph types into presets/recipes.** Keep existing type IDs
      (`simple`, `stack`, `stack-line`, `double-y`, `x-twin`, `grid`) as named
      compositions over layout and component settings, preserving current
      behavior and visuals; remove `graph_type` conditionals from `layout.rs`,
      `view.rs`, and `svg.rs` as each type migrates. **Effort: L.**
- [ ] **Share one Rust layout/geometry contract.** Compute axis transforms, tick
      placement, label extents, and panel boxes once in `gm-figure` and reuse them
      for interactive view, hit-testing/readout, and SVG/PDF export; add parity
      fixtures against Python/matplotlib export for component settings. **Effort: L.**
- [ ] **Ship small slices before broad refactoring.** Start with one component
      (for example `Ticks` or `Legend`) behind compatibility accessors for the old
      flat fields, add component-level and visual-regression tests, benchmark
      CPU/RAM, and migrate remaining components one at a time. Keep escape hatches;
      do not build a general grammar-of-graphics engine. **Effort: M per slice.**
- [ ] **Reserve extension contracts for later plugins.** Document the typed
      component/plot contract so a future P3 plugin platform can register plot or
      component types without renderer branches. **Effort: S.**

**Component exit gate:** existing graph types and projects render equivalently
with visual/export parity fixtures; adding a plot or graph preset uses typed
component settings without renderer `graph_type` branches; no CPU/RAM or
accessibility regression beyond the 0.3.0 budgets.

### Windows installer UI (P2)

Give Windows a first-run experience that matches the app: a per-user Inno Setup wizard
(`packaging/windows/graphmatrix.iss`) that ships the native binary, frozen sidecar,
notices, and checksums, with no admin prompt and no network dependency.

**Screens and states (design first, then screenshot-test):**

- **Welcome** — icon, version, Windows 10 21H2+/11 x64 requirement, three-step summary
  (Install → Verify → Finish), links to release notes, third-party notices, and SBOM.
- **License & notices** — scrollable license + third-party notices acknowledgement;
  opt-in tasks for desktop shortcut (default off), `.rsproj` file association (default
  off), and “Add to PATH” (default off); no preselected opt-ins.
- **Install location** — default `%LOCALAPPDATA%\Programs\GraphMatrix`, Change folder,
  disk-space check, and an upgrade warning when a different version is present.
- **Options & ready** — summary of choices, optional launch-after-install, Start Menu
  entry; Back / Install / Cancel are consistent and the side effects are named.
- **Progress** — determinate progress by phase (app payload, sidecar payload, shortcuts/
  associations, checksum verification) with current step and file count; Cancel stays
  available until commit and rolls back cleanly. A failure page names the failed check,
  the log path, Retry, Open log, and Abort — never a false success.
- **Finish** — success state with “Launch GraphMatrix” checkbox and release-notes link.
- **Maintenance** — launching setup on an existing install offers Repair, Update, and
  Uninstall. Updates preserve preferences, recents, and autosave; uninstall removes the
  app, shortcuts, and opted-in associations, and asks whether to keep user data (default:
  keep projects and preferences).
- **Silent/CI** — `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=…` install, upgrade, and
  uninstall paths are tested; exit codes distinguish cancelled from failed runs.

**Contract and gates:**

- Per-user install requires no elevation (`PrivilegesRequired=lowest`); no machine-wide
  registry changes unless a future all-users mode is explicitly approved.
- The installer verifies its embedded payload against `SHA256SUMS` and refuses to proceed
  on a mismatch. Authenticode-sign the installer and binaries when certificates are
  available; otherwise label unsigned artifacts clearly (see §5.5).
- Accessibility: full keyboard navigation, visible focus, screen-reader names on wizard
  controls, high-contrast support, and usable layout at 100–200% Windows scaling.
- Copy rules: never show a disabled control without an explanation, never report success
  before checksum verification, and never hide the log path on failure.
- Clean-VM tests: install → first launch → open `.rsproj` → uninstall; upgrade from the
  previous release with user data preserved; cancel/rollback mid-install; checksum-tamper
  refusal; paths with spaces/non-ASCII characters; offline install.
- Update `docs/PACKAGING.md`, `docs/RELEASE_CHECKLIST.md`, and the release workflow with
  the silent-flag matrix and screenshots under `assets/screenshots/installer/`.
  **Effort: M–L; Authenticode signing remains an external dependency.**

**Installer exit gate:** a clean Windows VM completes install, first launch, `.rsproj`
association open, upgrade with preserved data, cancel/rollback, checksum-tamper refusal,
and uninstall without admin rights; a signed (or explicitly labeled unsigned) installer is
published with SHA-256, SBOM, and third-party notices.

**Exit gate:** agreed workloads meet published responsiveness/memory budgets on reference
machines, with no scientific or visual regression. The full original data remains available
to analysis and export even when the interactive canvas is decimated. The Windows installer
meets its UI, verification, accessibility, and clean-VM gates above.

---

## 8. Later — Ecosystem and operations (P3)

These are valuable only after the 0.1.0 contract is stable.

- [ ] **Versioned plugin platform:** manifest, semantic API compatibility, capabilities,
      core-first scripting interfaces, migration guide, example importer/analysis/plot plugin,
      and an explicit statement that in-process Python plugins are trusted code. **L.**
- [ ] **Signed auto-update:** signed metadata and packages, staged rollout, downgrade/
      rollback, offline behavior, and no update of a running sidecar without state recovery.
      Requires signing/notarization first. **L.**
- [ ] **Opt-in diagnostics:** privacy-reviewed crash reports with redaction, no project/
      column data by default, transparent retention, and no telemetry without consent. **M.**
- [ ] **Reusable community assets:** validated recipes, journal/style templates, and
      example projects with version/compatibility metadata. **M.**
- [ ] **Deterministic natural-language commands:** only a small fixed grammar over stable
      typed actions (for example, “plot A vs B”), with preview/confirmation and identical
      undo/provenance behavior. No free-form agent execution by default. **M.**

---

## 9. Discovery only / deliberately not scheduled

| Idea                                            | Trigger to reconsider                                                                                                                   |
| ----------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Units engine with dimensional conversion        | A written model for column roles, analysis propagation, ambiguous units, serialization, and migration; prototype behind core APIs first |
| Figure/version visual diff                      | Users need review-oriented comparison beyond the existing timeline metadata                                                             |
| CMYK publication pipeline                       | Verified journal requirement and a maintained color-management/Ghostscript strategy                                                     |
| Serial/instrument streaming beyond file tailing | Concrete hardware protocols, backpressure/reconnect requirements, and safe test doubles                                                 |
| Web/cloud collaboration                         | Explicit change to the desktop-first product non-goal; not an incremental UI task                                                       |

**Not planned:** rewriting the scientific core in Rust, becoming a general spreadsheet,
full Origin write compatibility, broad AI-generated actions without confirmation, or
chasing low-value chart variety before the core workflow is stable.

---

## 10. Definition of done for every feature

A roadmap item moves to **[x]** only when all applicable checks are true:

- [ ] Core behavior is deterministic, validated, and covered by numerical/unit tests.
- [ ] GUI and supported Python/CLI/MCP paths call the same typed operation.
- [ ] Undo/redo, timeline, dirty state, provenance, and rename/remapping behavior work.
- [ ] Save/open/migration and old-project fixtures pass.
- [ ] Native preview, native export, and Python/CLI export have tested, documented parity.
- [ ] Loading, empty, error, cancellation, timeout, and disconnected states are truthful.
- [ ] Keyboard/accessibility behavior and relevant performance benchmarks pass.
- [ ] User docs, scripting docs, known limitations, and changelog are updated.
- [ ] No new unsupported control is presented as functional; unsupported operations are
      disabled or rejected with an actionable explanation.

---

## 11. Immediate execution queue

Create/track issues in this order; keep each PR small enough to review and revert:

1. [x] Add Rust formatting/Clippy/toolchain gates and native tests for currently untested crates.
2. [x] Replace discarded bridge errors and silent production fallback with explicit states.
3. [x] Establish Python command history as the single project-history authority.
4. [x] Automate the six-workspace regression scenario and packaged-app smoke tests.
5. [x] Correct stale architecture/capability docs and add contributor/security guides.
6. [x] Add macOS required CI and clean-VM release verification.
7. [x] Introduce typed bridge contracts, module boundaries, and characterization tests.
8. [x] Make long bridge operations asynchronous, cancellable, revision-safe, and incremental.
9. [x] Add project compatibility/fault-injection tests and accessibility baseline.
10. [ ] Start the canvas range-selection vertical slice, then auto-recalculating formulas.

Review this file at every release and whenever a gate changes. Convert only the active
release into detailed issues; keep later releases at outcome level until their dependencies
and user evidence are clear.

---

## Changelog

| Date       | Change                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2026-12-30 | Replaced the duplicate/stale pre-GPUI M7–M14 queue with an evidence-based 0.0.5 → 0.3.0 roadmap. Added native reliability, single-history authority, async/incremental bridge work, regression/visual/packaging gates, documentation cleanup, scientific vertical slices, and evidence-gated scaling. Local baseline: 341 Python tests and 46 Rust tests passed; Python lint/format/types passed; Rust format and strict Clippy require cleanup.               |
| 2026-12-31 | 0.1.0 implementation slice: async/cancellable scheduler with progress and delta snapshots, typed bridge schema/golden fixtures, core-owned schemas, Origin `.opj`/`.opju` export, v1–v3 compatibility fixtures/migrations and archive limits/recovery, service extraction, accessibility/colour-vision baseline, export parity fixture/docs, release compatibility metadata and dual-architecture macOS CI. Remaining items are marked [~] with explicit gaps. |
| 2027-01-02 | Added the Windows installer UI plan to Release 0.3.0: wizard screens and states, maintenance/upgrade/uninstall flows, silent CI flags, payload checksum verification, accessibility and copy gates, and clean-VM tests. |
