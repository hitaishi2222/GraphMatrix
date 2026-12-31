# Documentation site plan

This file is the maintenance plan for the GraphMatrix documentation website. The
site is built from this repository so versioned docs match the code in each
commit.

## Goals

- Show every user-facing feature: worksheet, graph editor, analysis, export,
  MCP server, CLI, preferences, shortcuts, and packaging.
- Put runnable plot examples beside the written docs. Figures are generated from
  example scripts during the docs build, so a figure cannot drift from the code.
- Add a small number of marimo notebooks for readers who learn by changing
  parameters and seeing the plot update.
- Keep one source of truth for each page. Do not hand-maintain a second copy of
  the same instructions in HTML or in a separate wiki.
- Fail the docs build on warnings so broken links, missing images, and failing
  examples are caught before review.

## Stack

| Layer | Tool | Reason |
| --- | --- | --- |
| Site generator | Sphinx | Stable navigation, search, cross-references, and warnings-as-errors. |
| Markdown source | MyST Parser | Existing Markdown files stay valid; no rewrite into reStructuredText. |
| Plot gallery | sphinx-gallery | Runs example scripts at build time and creates thumbnails and download links, matching the Matplotlib documentation workflow. |
| Theme | PyData Sphinx Theme | Scientific-docs navigation, dark/light switch, GitHub link, and accessible layout. |
| Cards and grids | sphinx-design | Feature overview and screenshot blocks without heavy custom HTML. |
| Interactive notebooks | marimo | Reactive Python notebooks for selected parameter-exploration pages; exported to static HTML during the docs build. |

The docs extra lives in `pyproject.toml` under `[project.optional-dependencies]`
as `docs`.

## Information architecture

- `index.md` — overview, screenshots, quick links, and documentation map.
- `installation.md` — install from source, requirements, quick start, and optional
  extras.
- `development.md` — bootstrap script, system libraries per OS, test/lint/type
  commands, MCP/live smoke, and clean-checkout verification.
- `GPUI.md` — native Rust/GPUI frontend, sidecar protocol, export paths, and
  current limitations.
- `RUST_GPUI.md` — native frontend implementation notes and contract details.
- `features.md` — complete feature map grouped by workflow area.
- `reference.md` — exhaustive lookup tables: menus, shortcuts, graph types,
  plot styles, analysis operations, import/export formats, preferences,
  environment variables, and known limits.
- `USAGE.md` — detailed native UI and workflow manual, including live data,
  brushing, versions, scripting, MCP, shortcuts, and export behavior.
- `scripting.md` — GraphMatrixAPI, core analysis modules, recipes, batch
  processing, reports, importers, and plugin status.
- `mcp.md` — MCP server setup, live bridge tools, standalone session tools, and
  keybinding tools. The live-only rule for keybinding tools is stated explicitly.
- `cli.md` — command-line commands, flags, and YAML pipeline steps.
- `gallery.md` — entry point to the generated plot gallery.
- `interactive.md` — marimo notebook pages embedded as static HTML exports.
- `troubleshooting.md` — logs, state files, sidecar diagnostics, file safety,
  and known limitations.
- `PACKAGING.md` — release artifacts, checksums, SBOM, smoke gates, and platform
  notes.
- `historical/qt-python-host.md` — retired Qt/PySide6 and Python
  `gpui-toolkit` implementation notes. Clearly marked historical; never current
  instructions.

Navigation is declared in the hidden toctree in `index.md`. Every page must be
reachable from `index.md`.

## Plot gallery

- Source scripts live in `docs/gallery/plot_*.py`.
- Scripts are standalone and use only public GraphMatrix/core APIs plus NumPy,
  Matplotlib, and the standard library.
- Each script builds data, creates a graph, exports a PNG with
  `graphmatrix.core.io.export`, and shows that PNG as the final figure.
- Export uses a light theme for readable web pages. No script needs a display,
  a running GUI, or the Python sidecar.
- `sphinx-gallery` writes generated pages and thumbnails to `docs/auto_examples/`.
  That directory is build output and is ignored by Git.
- Gallery examples must run under the same Python version as CI and complete
  quickly. Keep each example under a few seconds.

Initial examples:

1. `plot_01_quick_start.py` — simple line plot with title, axis labels, and legend.
2. `plot_02_stack_panels.py` — three stacked panels sharing an X axis.
3. `plot_03_double_y.py` — left and right Y axes on one panel.
4. `plot_04_heatmap.py` — heatmap from X/Y/Z columns.
5. `plot_05_grid_panels.py` — 2x2 grid with line, scatter, bar, and area styles.
6. `plot_06_error_bars.py` — error bars, reference line, and annotation.

## Marimo notebooks

- Sources live in `docs/notebooks/*.py`.
- Notebooks use NumPy, SciPy, Matplotlib, and marimo only. They must not import
  the native GPUI frontend or GraphMatrix UI code, because a future WASM export
  cannot load native UI bindings.
- The build script runs `marimo export html` for each notebook and writes the
  result to `_build/html/notebooks/`. `interactive.md` embeds those files in
  iframes.
- The build script also copies the notebook source next to the exported HTML so
  readers can download it.
- A notebook must execute cleanly in headless mode. Avoid interactive-only calls
  and filesystem writes outside temporary directories.

Initial notebooks:

1. `signal_explorer.py` — sliders for amplitude, frequency, and phase with a
   live Matplotlib plot.
2. `peak_explorer.py` — sliders for peak separation and width with a spectrum
   plot and computed peak table.

## Build and CI

- `python docs/build_docs.py` runs Sphinx with `-W --keep-going`, then exports
  every marimo notebook into the built HTML tree.
- `sphinx-build` source is `docs/`; output is `docs/_build/html/`.
- `.github/workflows/docs.yml` builds on pull requests and deploys to GitHub Pages
  on pushes to `main` after the build passes.
- The pre-commit `docs` hook runs the build when files under `docs/` change.
- Build output (`docs/_build/`, `docs/auto_examples/`) is never committed.

## Verification checklist

- [ ] `python docs/build_docs.py` exits zero with warnings treated as errors.
- [ ] Every gallery script produces a non-empty PNG and a gallery thumbnail.
- [ ] Both marimo notebooks export non-empty HTML files.
- [ ] Landing page images resolve to files in `assets/`.
- [ ] `features.md` links to `USAGE.md`, `mcp.md`, `cli.md`, `gallery.md`, and
      `interactive.md`.
- [ ] New prose follows the writing rules below.

## Writing rules

Keep pages direct and useful. These rules apply to docs, docstrings, and captions.

- State the action and the result. Prefer "Click **Fill** to apply the range" to
  "the Fill button allows you to conveniently apply the range".
- Use concrete nouns: menu names, shortcuts, file formats, column types, units.
- Do not use hype words such as "powerful", "seamless", "effortless", "magical",
  or "revolutionary".
- Do not use "not X but Y" constructions. State Y directly.
- Do not overuse em dashes. Use a period or a short clause.
- Do not invent features from the roadmap. Document what the current code does.
- Do not present guesses as facts. If a step depends on an optional package,
  name the package.
- Keep headings as short noun phrases. Do not turn headings into sentences.
- Use tables only for parallel reference data. Use ordered lists for workflows
  and bullet lists for unordered choices.
- Code samples must run as written. Prefer one complete example over many partial
  fragments.
- Use sentence case for headings and UI labels exactly as they appear in the app.
- When behavior changes, update the page that owns the behavior. Do not patch the
  same fact in several pages unless they explain different workflows.
