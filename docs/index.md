# GraphMatrix

![GraphMatrix banner](../assets/banner-exploded-axo.svg){.gm-hero-banner}

GraphMatrix is a cross-platform scientific data analysis and graphing GUI written
in Python. It provides typed worksheets, publication-quality 2D graphs, analysis
tools, scriptable automation, and an MCP server for AI assistants.

::::{grid} 1 2 2 3
:gutter: 3

:::{grid-item-card} Worksheets
Typed columns, units, formulas, fill ranges, copy/paste, undo/redo, and
multi-column plotting.

[Usage guide](USAGE.md)
:::

:::{grid-item-card} Graphs
Simple, stack, stacked line, double-Y, X-twin, and grid layouts. Line, scatter,
bar, area, step, error-bar, heatmap, contour, and 3D styles.

[Plot gallery](gallery.md)
:::

:::{grid-item-card} Analysis
Descriptive stats, regression, nonlinear fitting, peaks, deconvolution, FFT,
smoothing, baseline correction, derivatives, t-tests, ANOVA, and correlations.

[Features](features.md)
:::

:::{grid-item-card} Export
PDF, SVG, EPS, PNG, TIFF, and JPEG in physical units and DPI. Exports follow the
on-screen theme, journal presets, and graph layout.

[Usage guide](USAGE.md#5-export)
:::

:::{grid-item-card} Automation
Embedded Python console, macro recording, batch import, YAML pipelines, and a
command-line interface.

[CLI reference](cli.md)
:::

:::{grid-item-card} MCP server
Live control of the running window and standalone project sessions for AI
assistants. Includes data, graph, export, and keybinding tools.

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
- [Features](features.md): complete feature map grouped by workflow area.
- [Feature reference](reference.md): exhaustive menus, shortcuts, graph types,
  plot styles, analysis operations, formats, preferences, and environment tables.
- [Usage guide](USAGE.md): every window, menu, workflow, and shortcut.
- [Plot gallery](gallery.md): executable examples that build figures with
  GraphMatrix and export them to PNG.
- [Interactive notebooks](interactive.md): marimo pages for parameter exploration.
- [Scripting and plugins](scripting.md): GraphMatrixAPI, core analysis modules,
  recipes, batch processing, reports, importers, and the plugin system.
- [MCP server](mcp.md): live tools, standalone sessions, and keybinding control.
- [CLI reference](cli.md): commands, flags, and full pipeline step reference.
- [Diagnostics and limitations](troubleshooting.md): logs, state files, headless
  setup, file safety, and known limits.
- [Packaging](PACKAGING.md): build distributable bundles.

```{toctree}
:hidden:
:maxdepth: 2

installation
features
reference
USAGE
gallery
interactive
scripting
mcp
cli
troubleshooting
PACKAGING
GPUI
TRADING_PLOTTING_RESEARCH
```
