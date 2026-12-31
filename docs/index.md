# GraphMatrix

![GraphMatrix banner](../assets/banner-exploded-axo.svg){.gm-hero-banner}

GraphMatrix is a cross-platform scientific data analysis and graphing desktop
application. The shipped desktop UI is the **native Rust/GPUI application**
(`graphmatrix-gpui`); the scientific core runs in a **frozen Python sidecar**
(`graphmatrix.bridge`) built on the Qt-free `graphmatrix.core`. It provides typed
worksheets, publication-quality 2D and native 3D figures, analysis tools,
scriptable automation, and an MCP server for AI assistants.

::::{grid} 1 2 2 3
:gutter: 3

:::{grid-item-card} Worksheets
Typed columns, units, formulas, fill ranges, copy/paste, undo/redo, and
multi-column plotting.

[Usage guide](USAGE.md)
:::

:::{grid-item-card} Graphs
Simple, stack, stacked line, double-Y, X-twin, and grid layouts. Line, scatter,
bar, area, step, error-bar, heatmap, contour, and native 3D styles.

[Plot gallery](gallery.md)
:::

:::{grid-item-card} Analysis
Descriptive stats, regression, nonlinear fitting, peaks, deconvolution, FFT,
smoothing, baseline correction, derivatives, t-tests, ANOVA, and correlations.

[Features](features.md)
:::

:::{grid-item-card} Export
PDF, SVG, EPS, PNG, TIFF, and JPEG in physical units and DPI. Native figure
export uses the Rust renderer; CLI/MCP/bundles use matplotlib.

[Usage guide](USAGE.md#7-reproducibility-and-export)
:::

:::{grid-item-card} Automation
Embedded Python console, macro recording, batch import, YAML pipelines, and a
command-line interface.

[CLI reference](cli.md)
:::

:::{grid-item-card} MCP server
Live control of the running window and standalone project sessions for AI
assistants. Includes data, graph, export, UI, and keybinding tools.

[MCP guide](mcp.md)
:::

::::

## Screenshots

::::{grid} 1 2 2 2
:gutter: 3

:::{grid-item}
![2x2 grid graph](../assets/screenshots/graph-grid.png){.gm-shot}

**Grid (2×2).** Error bars, a damped oscillation, peaks with a fit and reference
line, and a colour-mapped Z panel.
:::

:::{grid-item}
![Stack graph with hidden Y axes](../assets/screenshots/graph-stack-no-y.png){.gm-shot}

**Stack.** Three traces share X while the Y axes are hidden for a clean stack.
:::

:::{grid-item}
![Double Y graph](../assets/screenshots/graph-dual-y.png){.gm-shot}

**Double Y.** Voltage on the left, detector counts on the right, with an area
fill and a reference line.
:::

:::{grid-item}
![X-Twin graph](../assets/screenshots/graph-x-twin.png){.gm-shot}

**X-Twin.** Signal and residual side by side, sharing Y.
:::

::::

## Documentation map

- [Installation](installation.md): install from source, requirements, and optional
  extras.
- [Development](development.md): bootstrap script, system libraries per OS,
  tests/lint/type checks, MCP/live smoke, and clean-checkout verification.
- [Native GPUI frontend](GPUI.md): process model, sidecar protocol, workspaces,
  export paths, and current limitations.
- [Features](features.md): complete feature map grouped by workflow area.
- [Feature reference](reference.md): menus, shortcuts, graph types, plot styles,
  analysis operations, formats, preferences, environment, and limits.
- [Usage guide](USAGE.md): workspaces, workflows, scripting examples, MCP, and
  project safety.
- [Five-minute tutorial](tutorial.md): import → plot → fit → export with the
  native desktop app.
- [Accessibility baseline](accessibility.md): zoom, high contrast, reduced
  motion, colour-vision-safe palettes, keyboard and focus behavior.
- [Project compatibility](COMPATIBILITY.md): format versions, migrations,
  upgrade/downgrade policy, limits, and recovery.
- [Export roles and parity](EXPORT.md): native vs Python/matplotlib export.
- [Trust model](trust-model.md): console, plugins, MCP, live IPC, and sidecar
  capability boundaries.
- [Plot gallery](gallery.md): executable examples that build figures with
  GraphMatrix and export them to PNG.
- [Interactive notebooks](interactive.md): marimo pages for parameter exploration.
- [Scripting and plugins](scripting.md): GraphMatrixAPI, core analysis modules,
  recipes, batch processing, reports, importers, and plugin status.
- [MCP server](mcp.md): live tools, standalone sessions, and keybinding control.
- [CLI reference](cli.md): commands, flags, and pipeline step reference.
- [Diagnostics and limitations](troubleshooting.md): logs, state files, sidecar
  troubleshooting, file safety, and known limits.
- [Packaging](PACKAGING.md): build artifacts, checksums, SBOM, smoke gates, and
  platform notes.
- [Release checklist](RELEASE_CHECKLIST.md): automated gates and manual
  desktop/installer checks with reasons.
- [Historical: Qt/Python host](historical/qt-python-host.md): retired
  PySide6/PyVista and Python `gpui-toolkit` details (not current instructions).
- [RUST_GPUI](RUST_GPUI.md): implementation notes for the native frontend.

```{toctree}
:hidden:
:maxdepth: 2

installation
tutorial
development
features
accessibility
COMPATIBILITY
EXPORT
trust-model
reference
USAGE
gallery
interactive
scripting
mcp
cli
troubleshooting
PACKAGING
RELEASE_CHECKLIST
GPUI
RUST_GPUI
historical/qt-python-host
TRADING_PLOTTING_RESEARCH
```
