# Command-line interface

The `graphmatrix` command starts the GUI when run without a subcommand.
`graphmatrix --help` lists all commands.

```bash
graphmatrix
graphmatrix --help
graphmatrix run project.rsproj
graphmatrix run project.rsproj -g "Signal"
graphmatrix run pipeline.yaml
graphmatrix export project.rsproj -g 1,3-5 --format pdf --out ./out
graphmatrix list project.rsproj
graphmatrix doctor
```

## Commands

### `graphmatrix run`

Open one or more project files in the GUI. Each project file opens in its own
window. `-g/--graph NAME` opens that graph tab when the project loads.

```bash
graphmatrix run a.rsproj b.rsproj
graphmatrix run project.rsproj --graph "Fit result"
```

YAML/YML arguments run headlessly through the pipeline runner instead of opening
a window. If both pipeline files and project files are supplied, the pipeline
runs first, then the GUI opens the project files.

### `graphmatrix export`

Export graphs from a saved project file. Options:

| Option | Default | Meaning |
| --- | --- | --- |
| `-g`, `--graphs` | all | Selection like `1,3-5` or `(1,3)` (1-based) |
| `--format` | `pdf` | `pdf`, `svg`, `eps`, `png`, `tif`, `tiff`, `jpg`, `jpeg` |
| `--out` | `<project>_export` | Output directory |
| `--dpi` | `300` | Raster resolution |
| `--width` | `100.0` | Figure width in millimetres |
| `--height` | `75.0` | Figure height in millimetres |
| `--transparent` | off | Transparent background |
| `--white` | off | Print-safe white paper and black ink |

Exports use the graph's saved theme, journal preset, layout, annotations,
reference lines, and view settings where applicable.

### `graphmatrix list`

Print the project name and its graphs with 1-based indices. The index numbers
can be passed to `graphmatrix export`.

### `graphmatrix doctor`

Check GraphMatrix and Python versions, required modules (NumPy, SciPy, lmfit,
PySide6, matplotlib, pyqtgraph, openpyxl, pyarrow, click, PyYAML, Pillow),
optional modules (h5py, FastMCP, PyVista, pyvistaqt), and display-related
environment variables. It also checks the headless matplotlib backend.

## Pipelines

A pipeline is a YAML mapping. Top-level keys:

| Key | Meaning |
| --- | --- |
| `name` | Project name when no project file is opened |
| `project` | Existing `.rsproj` file to open |
| `output` or `save` | Project file to save at the end |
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
      integrate: true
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
| `column` | `source`, `name`, `type`, `data`, `units`, `comment` |
| `graph` | `name`, `source`, `x`, `y`, `style`, `legend` |
| `plot` | `graph`, `source`, `x`, `y`, `style`, `legend` |
| `fit` | `model`, `source`, `x`, `y`, optional `yerr` |
| `analyze` | `kind` (`peaks` or `describe`), `source`, `x`, `y`, optional peak parameters |
| `digitize` | `image`/`image_path`, `x_anchors`, `y_anchors`, threshold/color/scale/aggregate/graph/panel options |
| `export` | `graphs` (or `all`), `out`, `format`, `width`, `height`, `dpi`, `transparent` |
| `save` | String path or mapping with `path` |
| `code` | Python source executed with `api` and `project` in scope |

Graph names in export selections accept positions, comma lists, and ranges.
Relative input paths (`import`, `project`, digitize images) resolve against the
pipeline YAML file's directory.

## MCP server command

Installing the `mcp` extra adds `graphmatrix-mcp`:

```bash
graphmatrix-mcp
graphmatrix-mcp --transport http --port 8765
graphmatrix-mcp --transport sse --host 127.0.0.1 --port 8765
```

Use `--no-banner` to suppress the server startup banner. See the
[MCP guide](mcp.md) for tool details.
