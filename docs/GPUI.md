# GPUI frontend (experimental)

GraphMatrix ships a Qt/PySide6 frontend, which remains the production UI. The
GPUI frontend is an experimental second frontend developed on the isolated
`gpui` branch. It targets direct-manipulation WYSIWYG figure editing and
high refresh-rate GPU-rendered interaction. Nothing is merged into `dev`/`main`
until it reaches feature parity and passes its acceptance gates.

The data model, analysis maths, project format, and CLI/MCP contracts are
unchanged. `graphmatrix.core` remains the single source of truth and stays
Qt-free.

## Install

The runtime is the Python host from `gpui-toolkit`, installed through an
optional extra:

```bash
pip install -e ".[dev,gpui]"
```

The extra pins `gpui-toolkit>=0.11.1,<0.12`. `gpui_toolkit` is imported lazily
inside the GPUI app and entry point only, so core tests and the Qt app never
need it.

## Run

Open the GPUI frontend with a project, or without one to start empty:

```bash
python -m graphmatrix.gpui [project.rsproj]
graphmatrix-gpui [project.rsproj]
```

The `graphmatrix-gpui` console script maps to
`graphmatrix.gpui.__main__:main`.

## WYSIWYG interaction model

The canvas is a retained vector scene in which figures are edited directly:

- **Single click** selects the topmost hit target (handles first, then objects).
  Clicking empty canvas clears the selection; clicking a series selects and
  highlights that plot.
- **Drag** moves the title, axis labels, legend, annotations, reference lines,
  or the selected axis (changing its offset). Dragging a panel or plot pans its
  data view; point dragging is reserved for point-edit mode later.
- **Resize handles** appear around text-like objects. Side handles resize font
  size live, with a minimum font size.
- **Double-click** enters inline text editing with the caret drawn in the
  scene. Enter commits, Escape cancels, and edits go through undoable commands.
- **Keyboard** shortcuts include arrow-key nudge (1 screen px; Shift = 10 px),
  Delete for the selected annotation, reference line, plot, or layer, undo/redo
  (Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z or Ctrl+Y), F2/Enter to edit text, Escape to
  deselect/cancel, and fit/zoom controls (Ctrl/Cmd+0, Ctrl/Cmd+=, Ctrl/Cmd+-).
- **Hover** shows a nearest data point readout and a trading-chart-style
  crosshair with dotted guides and axis value badges in data coordinates.
- **Scene updates** send incremental Scene2D patches between revisions while
  dragging, with full replacement on graph switch or project load.
- **Zoom/pan** (mouse drag on a zoomed plot, Fit/+/− buttons, Ctrl/Cmd+0/=/−)
  transforms visible domains; series are clipped to their panel's plot rect.
- **Themes** can be switched from the inspector (classic/modern/shadcn dark/light)
  and the WYSIWYG canvas, grid and badges follow the shared core theme tables.
- **Command palette** (`Commands` toolbar button or Ctrl/Cmd+P) exposes the
  GPUI action registry with fuzzy search, shortcuts and per-action execution.
- **Worksheet inline editing** uses F2, typing or double-click to edit a cell;
  Enter/Tab commits via `SetCellValueCommand` (undoable), Escape cancels,
  Delete clears the cell, Ctrl/Cmd+Z/Y undo/redo commits, and the active edit
  cell is rendered as a Scene2D overlay.
- **Drawing tools** (Trend, Box, Ellipse, Text, Arrow) anchored in data
  coordinates: selectable, draggable, resizable via endpoint/corner handles,
  arrow-key nudge, undoable, and persisted in `Graph.layout["drawings"]`.
  Colours/widths (and text for text shapes) are editable in the inspector.
- **Line decimation** uses pixel-column min/max (M4) rather than uniform stride
  so narrow peaks survive zoomed-out rendering.

Layout overrides from drags and resizes are stored as fractional coordinates
in `Graph.layout["wysiwyg"]`; annotation moves mutate `Annotation.x/y` through
a command. All other moves use undoable commands through `CommandStack`.

## Architecture

```text
graphmatrix.core (unchanged, Qt-free)
        ▲ commands / model / resolve_plot / export
        │
graphmatrix.gpui.document      EditorState: project, active graph, selection,
        │                      edit buffer, pan/zoom, layout overrides
        ├── layout.py          Graph -> FigureLayout (pure geometry, no GPUI)
        ├── scene.py           FigureLayout + selection -> GPUI Scene2D nodes
        ├── interactions.py    pointer/key reducer -> selection/drag/edit ops
        └── app.py             GPUI App: sections, sidebar, canvas event loop,
                               action dispatch, patch emitter
```

`layout.py` and the document model are pure Python and headless-testable.
`scene.py` builds Scene2D primitives for the page, panels, axes, ticks, labels,
legends, annotations, reference lines, series polylines (decimated for large
data), and hit regions. Python code in `graphmatrix.gpui` does not import Qt,
except the existing IPC bridge wrapper.

## Milestone status

- **M0 — Plan + skeleton:** complete on the `gpui` branch. Plan, optional extra,
  entry points, pure-Python layout/document/reducer modules and headless tests
  are in place; `--dump-ir` validates the UI tree without opening a window.
- **M1 — WYSIWYG figure MVP:** implemented vertical slice. The canvas renders a
  real project graph in Scene2D (page, panels, axes/ticks/labels, title, legend,
  annotations, reference lines, line/scatter/bar/area/step/errorbar and colour/
  heatmap previews, grid); supports hit-testing/selection, drag move for title,
  labels, legend, axes, annotations and reference lines, resize handles for
  text-like objects, double-click inline text editing, arrow-key nudge,
  Delete, undo/redo, zoom/fit, grid/hover toggles, hover readout, and
  revisioned `Scene2DPatch` updates. The Figure inspector edits title, axis
  labels/scales, plot style/line style/legend/colour/width, plot list and layers.
  An Analysis section embeds the core analysis forms and renders result tables;
  a Worksheet section renders the virtualized Scene2D worksheet grid with
  inline editable cells and undo/redo. The command palette and action registry
  are available for keyboard/menu-style dispatch. Publication export honours
  WYSIWYG title/label/legend/axis overrides. M4 min/max decimation and
  data-anchored drawing tools are implemented.
- **M2–M5:** in progress/planned. Remaining work: full multi-panel layout
  parity, 3D/digitizer overlays, file chooser dialogs, preferences/shortcuts
  editing, timeline/live/MCP parity, exporting drawing shapes, packaging/CI and
  parity gate.

## Limitations

- The GPUI frontend is experimental and incomplete. Qt remains the shipping
  UI, and feature parity is required before any merge to `main`.
- Worksheet multi-cell editing, file-browser dialogs, themes/shortcuts
  preferences, multi-select, clipping text, 3D overlays and MCP/IPC parity are
  still M2+.
- The optional extra is pinned to `gpui-toolkit>=0.11.1,<0.12` because the
  toolkit is pre-1.0. Rendering is kept behind GraphMatrix's own
  `FigureLayout`/Scene2D builder so the backend can be swapped later.
- Scene2D does not expose text measurement to Python; hit boxes and the caret
  use a conservative width estimate that must be checked on a real display.
- Large datasets are decimated to a canvas pixel budget (LOD) before building
  Scene2D; raw points are never sent to the host.
- Publication export is handled by `core/gpui_layout_export.py` plus
  `core/io/export.py`: title, axis-label, legend, and axis-offset overrides
  from `Graph.layout["wysiwyg"]` are honoured in PDF/SVG/EPS/PNG output.
  Drawing shapes in `Graph.layout["drawings"]` are not yet exported; empty
  layouts keep the existing exporter behaviour unchanged.
- Trading/stock plotting research and borrowed interaction patterns are
  documented in `docs/TRADING_PLOTTING_RESEARCH.md`.
- The GPUI frontend reuses existing core analysis, I/O, recipes, and export
  code, but the Qt widgets/dialogs have not been ported yet.
