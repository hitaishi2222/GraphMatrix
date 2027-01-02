# Command-line interface

The `graphmatrix` console script is installed by the Python package. It
launches the native Rust/GPUI application (`graphmatrix-gpui`) when run without a
subcommand; headless commands use the Python core directly and do not need a
display or Qt.

```bash
graphmatrix                       # launch the native UI
graphmatrix --help
graphmatrix run project.rsproj
graphmatrix run project.rsproj -g "Signal"
graphmatrix run pipeline.yaml
graphmatrix export project.rsproj -g 1,3-5 --format pdf --out ./out
graphmatrix list project.rsproj
graphmatrix doctor
```

> Looking for native application flags? Those belong to `graphmatrix-gpui`
> (for example `--demo`, `--smoke-test`, `--workspace`, `--theme`); see
> [GPUI](GPUI.md#binary-flags). The CLI `graphmatrix` itself is a Click command
> group.

## Commands

### `graphmatrix run`

Open one or more `.rsproj` project files in the native GUI. Paths are opened by
the current `graphmatrix-gpui` binary (the launcher searches `GRAPHMATRIX_GPUI`,
`PATH`, `CARGO_TARGET_DIR`, and the checkout `target/release` / `target/debug`).
`-g/--graph NAME` is accepted for compatibility; project opening is handled by
the native app.

```bash
graphmatrix run a.rsproj b.rsproj
graphmatrix run project.rsproj --graph "Fit result"
```

YAML/YML arguments run headlessly through the Python pipeline runner instead of
opening a window. If both pipeline files and project files are supplied, the
pipelines run first, then the GUI opens the project files.

### `graphmatrix export`

Export graphs from a saved project file using the Python core matplotlib
exporter.

| Option | Default | Meaning |
| --- | --- | --- |
| `-g`, `--graphs` | all | Selection like `1,3-5` or `(1,3)` (1-based) |
| `--format` | `pdf` | `pdf`, `svg`, `eps`, `png`, `tif`, `tiff`, `jpg`, `jpeg`, `opj`, `opju` (whole project archive) |
| `--out` | `<project>_export` | Output directory |
| `--dpi` | `300` | Raster resolution |
| `--width` | `100.0` | Figure width in millimetres |
| `--height` | `75.0` | Figure height in millimetres |
| `--transparent` | off | Transparent background |
| `--white` | off | Print-safe white paper and black ink |
| `--json` | off | Print exported file paths as JSON instead of progress messages |

Exports use the graph's saved theme, journal preset, layout, annotations,
reference lines, and saved view settings where applicable. The native UI's
export dialog uses the Rust figure exporter instead (SVG/PNG/JPEG/TIFF directly;
PDF/EPS via `rsvg-convert`); see [GPUI](GPUI.md#figure-rendering-export-and-3d).

With `--json`, a successful export writes a single JSON object to stdout,
matching the MCP `export` tool. For example, if the first graph is named `Signal`:

```console
$ graphmatrix export project.rsproj -g 1 --format svg --out out --json
{"files":["out/Signal.svg"]}
```

### `graphmatrix list`

Print the project name and its graphs with 1-based indices. The index numbers
can be passed to `graphmatrix export`.

### `graphmatrix doctor`

Check GraphMatrix/Python versions, required and optional Python modules, the
native UI binary, display-related environment variables, and matplotlib's
headless Agg backend:

- Required modules: NumPy, SciPy, matplotlib, lmfit, openpyxl, pyarrow, click,
  PyYAML, Pillow.
- Optional modules: h5py (HDF5), fastmcp/mcp (MCP server).
- Native binary: `graphmatrix-gpui` found by the launcher.
- Environment: prints session variables including `XDG_SESSION_TYPE`,
  `WAYLAND_DISPLAY`, `QT_QPA_PLATFORM`, and
  `HYPRLAND_INSTANCE_SIGNATURE`. `QT_QPA_PLATFORM` is printed for diagnostic
  completeness only; the native UI ignores Qt variables.

`doctor` exits non-zero if a required module or the native UI binary is missing.

## Reproducible recipes

Run a saved recipe document against a project file:

```bash
graphmatrix pipeline run recipes/damped_fit.json --project project.rsproj \
  --sheet Book1/Sheet1 --x X --y Signal --apply
```

`--apply` adds result curves as worksheet columns and saves the project in
place (or to `--out PATH`); without it the run is read-only. Validation runs
first and reports schema/data errors. `--json` prints a machine-readable
summary with step count, outputs and added columns. Recipe steps support
`linear`/`regression`, `fit`, `peaks`, `descriptive`, `slope`, `surface_fit`,
`signal` and `deconvolution`. Recipes can be saved from the GUI, Python API,
or MCP (`live_save_recipe`).

## Pipelines

A pipeline is a YAML mapping. Top-level keys:

| Key | Meaning |
| --- | --- |
| `name` | Project name when no project file is opened |
| `project` | Existing `.rsproj` file to open |
| `output` or `save` | Project file to save at the end (unless a `save` step ran) |
| `steps` | Ordered list of step mappings |

```yaml
name: Demo
steps:
  - import:
      path: data/measurements.csv
      book: measurements
  - graph:
      name: Signal
      source: measurements/Sheet1
      x: X
      y: Y
      style: line+symbol
  - analyze:
      kind: peaks
      source: measurements/Sheet1
      x: X
      y: Y
      prominence: 0.2
  - export:
      out: out
      format: png
      dpi: 200
      width: 120
      height: 80
  - save:
      path: sample.rsproj
```

Supported steps:

| Step | Keys |
| --- | --- |
| `import` | String path or mapping with `path`, optional `book` |
| `column` | `source`, `name`, `type`, `data`, optional `units`, `comment` |
| `graph` | `name`, `source`, `x`, `y`, optional `style`, `legend` |
| `plot` | `graph`, `source`, `x`, `y`, optional `style`, `legend` |
| `fit` | `model`, `source`, `x`, `y`, optional `yerr` |
| `analyze` | `kind` (`peaks` or `describe`); peaks: `source`, `x`, `y`, optional peak parameters; describe: `source`, `name` |
| `digitize` | `image`/`image_path`, `x_anchors`, `y_anchors`, optional threshold/color/scale/aggregate/graph/panel options |
| `export` | `graphs` (or `all`), `out`, `format`, optional `width`, `height`, `dpi`, `transparent` |
| `save` | String path or mapping with `path` |
| `code` | Python source executed with `api` and `project` in scope (arbitrary code execution; trusted input only) |

Graph names in export selections accept positions, comma lists, and ranges.
Relative input paths (`import`, `project`, digitize images) resolve against the
pipeline YAML file's directory. Pipeline execution prints analysis reports and
export/save paths; failures abort the run.

## MCP server command

Installing the `mcp` extra adds `graphmatrix-mcp`:

```bash
graphmatrix-mcp                                   # stdio (default)
graphmatrix-mcp --transport http --port 8765     # loopback HTTP (127.0.0.1)
graphmatrix-mcp --transport sse --host 127.0.0.1 --port 8765
```

`--host` defaults to `127.0.0.1`; `--no-banner` suppresses the FastMCP startup
banner. The server has no built-in authentication; keep HTTP/SSE bound to
loopback unless you add access controls. Live tools require a running native
window whose sidecar exposes its same-user local endpoint (Unix socket on POSIX,
token-protected loopback port on Windows); standalone session tools work
without a window. See the [MCP guide](mcp.md) and
[SECURITY](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md).
