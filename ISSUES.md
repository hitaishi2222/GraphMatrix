# ISSUES — open fixes

> **Implementation status:** issues #1–#13 below are implemented in this repo
> (span grid selector/layout, per-panel titles, multi-annotation/drawings,
> styled reference lines, grouped/hatched bars via bar width/offset/edge/hatch,
> categorical ticks, legend stability/multi-column, expanded MCP live tools,
> live_run rollback/open_graphs fix, Layers & Plots grouping, native/export
> parity). Verified with `pytest`, `cargo test`, `cargo clippy`, release build
> and live MCP validation on the rebuilt `graphmatrix-gpui` window.

## 1. [Medium] Figure grid view should maximize figure visibility with no obstruction

**Area:** Figure workspace / Grid and multi-panel layouts / README screenshots

**Observed**
- In the current 0.1.0 Figure workspace, the paper (180 × 120 mm) occupies only
  the central portion of the canvas while the left workspace/project sidebar,
  top menu/toolbars, right Properties inspector, canvas background grid, and
  large empty page margins stay visible around it.
- With a 2 × 2 Grid layout (and Stack / X-Twin layouts), panels, axis labels,
  legends and reference-line labels are cramped by the accumulated chrome:
  labels such as `peak 2` or `zero volts` can sit close to curves/legends, and
  the plotted data cannot use the full window width/height.
- The dark canvas grid and centered paper frame are visible while reading a
  figure, which adds visual obstruction in screenshots and day-to-day viewing.

**Expected**
- Add a **Maximize / Zen figure** mode (and/or a **Fit paper to workspace**
  action) that:
  1. hides or collapses the workspace sidebar, project tree, Properties
     inspector, canvas background grid, paper-frame labels and unnecessary
     toolbars, leaving the figure as the dominant element;
  2. scales the paper to fill the available canvas while preserving aspect
     ratio and crisp text/vector rendering;
  3. keeps a minimal, discoverable exit control and restores the previous
     panels, zoom and pan when leaving; expose a shortcut (for example F11 or
     Ctrl+Shift+M) and a toolbar/command-palette entry;
  4. avoids label collisions in tight multi-panel layouts (auto-place or
     constrain reference-line/annotation labels, keep legends clear of data
     and secondary axis ticks).
- Verify at 1500 × 950 / 1600 × 970 and at 100% and 200% UI zoom with a 2 × 2
  Grid, Stack, Double-Y and X-Twin figure; add a screenshot/visual regression
  covering the maximized view.

---

# Findings from recreating the S58 evidence figure over live MCP

These were found while building a multi-panel reconstruction of
`S58_v4_fig_data_evidence.png` in the running window through `graphmatrix-mcp`
(`live_add_data`/`live_create_graph`/`live_add_plot`/`live_set_property` plus
`live_run`). Artifacts from that run: `/tmp/gm_out2/S58_mcp_recreation.rsproj`,
`/tmp/gm_out2/S58a_Ttotal.png`, `/tmp/gm_out2/S58b_Film4.png`.

## 2. [High] `live_run(open_graphs=True)` crashes when the script creates no graph; failed runs are non-atomic

**Area:** Live IPC bridge / MCP `live_run`

**Observed**
- Calling `live_run(code, open_graphs=True)` when the code edits an existing
  graph (no new graph created) returns
  `RuntimeError: UnboundLocalError: cannot access local variable 'opened' where it is not associated with a value`.
  In `src/graphmatrix/bridge/ipc_server.py::_op_run`, `opened` is only assigned
  inside `if new_graphs:`, then read by `if req.get("open_graphs") and opened:`.
- The code had already executed and mutated the project before that line raised,
  but no snapshot event was sent to the window. The next call (a retry) ran
  again on top of the mutated state, leaving duplicate annotations and reference
  lines in the figure.
- A later script raised `GraphToolError: plot index 7 out of range` halfway
  through: every earlier `api.update_plot` in that script stayed applied in the
  project while the call returned `ok: false`.

**Expected**
- `open_graphs=True` must work when no new graph is created.
- A failed `live_run` should either roll back to a command-stack checkpoint or
  send the mutated snapshot/error consistently; it should not leave invisible
  partial edits that the next server call cannot reconcile.

## 3. [High] Grouped / publication bar charts are not supported and bar width differs between GUI and export

**Area:** `PlotSpec` bars, native figure renderer vs matplotlib exporter

**Observed**
- `PlotSpec` has no bar width, offset, grouping, edge color, or hatch fields;
  `live_add_plot` cannot create grouped bars (three bars per wavelength
  category) or style bar outlines/hatching used in the reference (white
  outlined R_F bars, hatched D bars, dotted range bars).
- Native bar width in `crates/gm-figure/src/marks.rs::add_bars` is
  `plot_rect.w / plot.points.len() * 0.72` (a fraction of panel width based on
  point count), while the matplotlib exporter in
  `src/graphmatrix/core/io/export.py` calls `ax.bar(x, y)` with matplotlib's
  default **0.8 data-unit** width.
- The workaround for grouping in the native UI was to append off-range dummy
  points (for example `x=2000, y=0`) to raise the point count to 12 so native
  bars get width ~34.8 nm. In the PNG export the same bars still use width
  0.8 nm and render as one-pixel vertical lines; in the anchor panel the same
  workaround makes export bars wide enough to overlap while screen bars stay
  narrow.

**Expected**
- Explicit `bar_width`/`bar_offset` (or group-by column) in the model,
  rendered identically by native and matplotlib backends.
- Consistent point filtering: off-range dummy points should never be needed or
  silently alter bar width; bar width must not depend on point count.
- Per-plot edge color/line width and hatch/fill patterns so the reference's
  outlined and hatched bars can be reproduced.
- Unit tests asserting screen DTO and matplotlib geometry agree for grouped
  bars.

## 4. [High] Multi-panel layout cannot represent the reference layout

**Area:** Figure templates / native layout

**Observed**
- Grid is strictly uniform `rows × cols` equal cells in both
  `crates/gm-figure/src/layout.rs` and `src/graphmatrix/gpui/layout.py`.
  The reference needs (a) a main panel + narrower "Baseline zoom" panel on the
  same row, (b) a full-width ΔT panel below, and (c) full-width bar and range
  panels in section (b). No `colspan`/`rowspan`, nested grids, arbitrary panel
  rectangles, or per-panel width ratios exist.
- No per-panel title/subtitle exists: `Layer` has `x_label`/`y_label`/
  `y2_label` but no title, `FigurePanel` DTO has no title, and native layout
  renders only one figure-level `title`/`subtitle`. Placing "Baseline zoom"
  above the zoom panel is impossible without abusing an annotation (limited to
  one, see issue 5).
- We had to split the figure into two separate graphs (`S58a_Ttotal` 2×2 grid
  and `S58b_Film4` 2×1 grid) instead of one mixed-span figure.

**Expected**
- Layout model supporting panel spans and per-panel titles/subtitles, exposed
  through `live_create_graph`/`live_set_property` and exported consistently.

## 5. [High] Only one single-line annotation per figure; no drawings, shaded spans, or styled reference lines

**Area:** Annotations / drawings / reference lines

**Observed**
- Python `Graph.annotations` is a list, but the bridge DTO has a single
  `Figure.annotation: Annotation` (`crates/gm-bridge/src/dto.rs`), runtime
  `_figure_from_state` maps only `graph.annotations[0]`, and native rendering
  (`crates/gm-figure/src/view.rs`/`svg.rs`) draws one annotation on the first
  panel. Adding a second annotation in Python has no visible effect in the
  GUI.
- Annotation boxes are single-line: `annotation_box_size` computes width as
  `chars * 6.6 + 20` (ignoring font size) and height fixed at `22.0`; the view
  uses `whitespace_nowrap`. A long callout such as the reference's 550 nm
  anchors text overflows the panel; newlines are not supported and placement
  only clamps the box position, not its width. Multi-line text boxes and
  per-panel callouts (two colored arrows in the reference) cannot be built.
- No drawings/shaded regions/arrows are rendered by the native figure backend:
  Python `graphmatrix/gpui/layout.py` understands `Graph.layout["drawings"]`
  and `document.py` has rectangle/ellipse/arrow/text shapes, but the DTO
  `Figure` has no drawings field, `gm-figure` has no drawing renderer, and
  runtime `drawing_add` appends to `graph.drawings` (not a model field, not
  serialized). The reference's 400–445 nm shaded "blue edge" band, hatched
  bracket bars, and arrows are therefore unavailable.
- Reference line color/width/line style are in the Python `ReferenceLine` model
  but dropped by the bridge `RefLine` DTO (`axis`, `value`, `label` only);
  native rendering ignores styled guides. There is also no MCP tool for adding
  reference lines or annotations (`api.add_reference_line`/`add_annotation` had
  to be called through `live_run`), and labels are auto-placed in gray.

**Expected**
- Multiple annotations, per-panel anchor targets, multi-line text boxes/wrapping
  with background boxes, and leader arrows with per-annotation color/size.
- Shaded vertical spans/bands, rectangles/ellipses, arrows and hatch patterns
  preserved in DTO and native/export renderers.
- Reference lines with per-line color/width/dash and labels exposed in MCP.

## 6. [Medium] Stack template ignores explicit panel X limits and breaks mixed-axis panels

**Area:** `stack` graph template / range resolution

**Observed**
- After calling `live_set_property(graph, "x_min", 380, panel=1)` and `x_max`
  on a `stack` graph, the window still showed X range `-31.381 … 2039.831`.
  In `runtime._layer_range` the `graph_type == "stack"` branch overwrites `rx`
  with `_padded_range(all_x_vals, ...)`, ignoring `layer.x_min/x_max` (the
  explicit limits are respected for grid panels, which is why switching
  `S58b_Film4` from stack to a 2×1 grid fixed both panels).
- Because stack shares one global X across all panels, a bar panel on
  wavelength scale and a range panel on absorption scale (0–65 %) could not
  coexist; the off-range bar helper points also expanded every panel's X
  range until reshaped as a grid.

**Expected**
- Respect explicit panel limits in stack mode, or provide cross-panel shared
  X as an option rather than forcing it; add a regression test for mixed-axis
  stack/grid graphs.

## 7. [Medium] Legend placement/parity limitations (multi-column legends, duplicate labels, blank entries)

**Area:** Legends, native vs matplotlib export

**Observed**
- Native legends are single-column only and auto-placed. In a multi-panel grid
  outside candidates are only offered for `row > 0` or panels with no X axis;
  the first panel's six-entry legend is forced inside and covers curves. The
  reference's two-column horizontal legend above the axes is impossible.
- `live_set_property` does not accept `legend_border`, `legend_bg_opacity`,
  `legend_x`/`legend_y`, or `legend_order`; those `graph.layout` fields were
  only reachable via `live_run`/`api.set_attributes`.
- Legend deduplication differs between backends. The runtime/Rust legend
  dedupes by label, but the matplotlib exporter (`export.py`) keeps one entry
  per plot: the range panel's 4+4 single-point series produced eight legend rows
  in the exported PNG (two names repeated four times) while the screen showed
  two. Setting non-first series legends to `" "` hides them on screen but the
  exporter still emits blank glyph rows; underscore/`_nolegend_` filtering is
  not applied consistently.
- In the exported `S58b_Film4.png`, the subtitle
  (`Measured R_total NOT available…`) overlaps the top plot/legend, while the
  GUI preview places it cleanly above the first panel. Overall font sizing,
  margins and legend geometry also differ noticeably despite
  `live_export(..., match_screen=True)`.

**Expected**
- Multi-column legend layout and explicit outside placement; same legend
  dedup/filter rules in every backend; subtitle placement kept outside axes in
  matplotlib export; WYSIWYG parity tests between live preview export.

## 8. [Medium] High-level MCP graph/style API is narrower than the Python API

**Area:** `live_set_property`, `live_add_plot`, `live_create_graph`, live tools

**Observed**
- `live_set_property` uses the strict `GRAPH_PROPERTIES`/`PANEL_PROPERTIES`
  whitelist in `src/graphmatrix/core/scripting/graphs.py`. It rejects
  `axis_style` (needed for closed `box` frames), `show_grid`, `subtitle`,
  `title_size`, `subtitle_size`, `label_size`, `tick_size`, `width_mm`,
  `height_mm`, `show_title`/`show_subtitle`, and legend placement keys, even
  though the runtime `graph.apply` UI handler supports them. Building a
  publication-style figure required `live_run` to mutate `graph.layout` and
  layer attributes directly.
- `live_add_plot` has no parameters for `symbol_size`, `fill`, `fill_opacity`,
  `hidden`; these required `api.update_plot` through `live_run`. There are no
  MCP tools at all for annotations, reference lines, layer reordering, or
  drawings.
- For `errorbar` plots, runtime converts a blank symbol to `"o"`
  (`effective_symbol = (raw_symbol or "o") if style in marker_styles`), so an
  error-bar-only overlay cannot omit markers; a `,` pixel marker was used as a
  workaround.
- `Graph.title_font_size`/`title_font_family`/`title_color` are whitelisted and
  stored on `Graph`, but native `figure_style` reads `graph.layout["title_size"]`
  / `title_font` instead; `live_set_property("title_font_size", …)` therefore
  does not control the preview the way a user expects.

**Expected**
- Expose the full graph/layer/plot/annotation/reference-line/drawing model in
  the live MCP helpers (or one generic `live_apply`/schema-validated property
  tool) and make property names map to one canonical storage location shared
  by GUI and exporter.

## 9. [Medium] No categorical axes or custom tick labels

**Area:** Axes/ticks vs reference grouped bar and range charts

**Observed**
- Both native and matplotlib renderers choose numeric auto ticks; there is no
  categorical X/Y mode or tick-label override in `Layer`/DTO/MCP.
- Grouped bars placed at wavelengths 450/550/650/900 show auto ticks
  `400, 600, 800` on screen (or `400…900` step 100 in export) instead of
  category labels `450, 550, 650, 900`; the horizontal range chart's rows show
  numeric ticks `500…900` rather than the four anchor wavelengths. The anchor
  summary panel's sample names (Quartz, PVA, 16 mg/mL, Film 2) can only be
  jammed into the axis label text as "1 … 2 … 3 … 4".

**Expected**
- Support a `Label`/categorical column role on X/Y axes (custom tick positions
  and strings), rendered and exported consistently, so wavelength anchors and
  sample names can be true category labels.

## 10. [Low] `live_export` is not WYSIWYG with the running window

**Area:** Export path / MCP `live_export`

**Observed**
- In the execution used above, all exported PNGs came from the Python
  matplotlib exporter (`src/graphmatrix/core/io/export.py`) regardless of
  `match_screen`; the bar width, legend duplicates, subtitle collision and
  spacing differences in issues 3 and 7 came from that path. The native GPUI
  renderer and SVG exporter already share `gm-figure` layout but there is no
  MCP option to export with it, so the visual check (`live_screenshot`) and the
  exported file disagree.

**Expected**
- Either route `live_export` through the native `gm-figure` exporter for
  preview parity (with matplotlib as explicit fallback), or fix the matplotlib
  layout/legend/bar code to match; add visual regression comparing screenshot,
  native export and matplotlib export for a multi-panel figure.

## 11. [Medium] "Layers & Plots" lists every plot as an ungrouped top-level row; helper series appear as blank rows and the first row's trash deletes the whole layer

**Area:** Figure inspector / `LAYERS & PLOTS` section

**Observed**
- The pasted inspector screenshot for `S58b_Film4` shows 15 bordered rows
  under `LAYERS & PLOTS`, making it look like the graph has 15 layers. The
  graph actually has **2 layers/panels** and 15 plot specs: panel 1 has 3 bars
  + 4 single-point error-bar overlays, panel 2 has 4 + 4 single-point range
  series.
- `crates/gm-app/src/figure_ws.rs` (around lines 1506–1660) loops over layers
  in reverse order (`for layer_idx in (0..layer_count).rev()`) and emits one
  row per plot with **no layer/panel header or grouping**, no series count, and
  no visual distinction between panels. In `S58b_Film4` the rows are actually
  panel 2's 8 range plots first (4 orange absorption-like, 4 gray
  reflection-like), then panel 1's 7 bar/errorbar plots.
- The 8 single-point range plots and the 4 error-bar-overlay plots use
  `legend=" "` as a workaround for the missing no-line error-bar/range API
  (see issues 3 and 8). Their rows render with empty label text, producing the
  blank rows in the screenshot.
- Row controls are inconsistent: for `pos == 0` in each layer the trash icon
  calls `fig.remove_layer:<layer_idx>` (deleting the whole panel/layer), while
  other rows call `fig.plot_delete:<i>`; but the eye for a single-plot layer
  calls `fig.layer_eye` while the first plot in a multi-plot layer uses
  `fig.plot_toggle`. Nothing in the row tells the user which delete scope will
  run.

**Expected**
- Group plot rows under collapsible layer/panel headers
  (`Layer 1 · 7 series`, panel index/name) instead of a flat 15-row list;
  reverse/forward order should follow the figure's visible panel order and be
  labelled.
- Show a readable fallback label for plots with blank whitespace legends (for
  example `y column · style` or `series 2`) and/or let series be marked
  "hidden from legend" without appearing as empty rows.
- Make the trash action per-row unambiguous (`Delete plot` vs `Delete layer`)
  and align eye/toggle semantics for single-plot vs multi-plot layers.

## 12. [High] Toggling a series eye moves the auto-placed legend

**Area:** Figure layout / legend placement

**Observed**
- In `S58b_Film4`, clicking the eye on a plot (or calling
  `api.update_plot("S58b_Film4", 2, 0, hidden=True)`) causes the legend to jump
  away from its previous corner. Reproduced in `/tmp/gm_out2/eye_before.png` vs
  `/tmp/gm_out2/eye_after_hide_p2.png`.
- Root cause is in `crates/gm-figure/src/layout.rs::FigureLayout::compute` and
  `place_legend`: every snapshot recomputes `panel_legend_entries` (excluding
  hidden plots), legend size (`legend_metrics` depends on the number of visible
  entries and max chars), `data_points = sample_panel_points(...)` (also
  excluding hidden plots), and then re-scores the same six fixed corners per
  panel. Hiding a named series shrinks the legend; hiding an unnamed helper
  series still removes its points from the collision score, so the winning
  corner changes even though the legend entries did not change.
- For multi-panel graphs (`uses_panels`) `place_legend` ignores the
  `legend_x`/`legend_y` drag position entirely; `legend_x/y` is only consulted
  in the `if !multi` branch. So a dragged legend in a multi-panel figure is not
  a stable anchor either, and visibility toggles flip it between corners.
- The same recompute happens on any snapshot update (e.g. toggling another
  series' fill/colour through `graph.update_plot`, adding/removing a plot, or
  undo/redo), so the legend is not stable during normal editing of these
  figures.

**Expected**
- Persist the chosen legend placement per panel (e.g. corner/anchor + offset,
  or reuse the previously solved rect) and do not move an existing auto-placed
  legend when only visibility/style of series changes; only re-solve when the
  legend is reset, the panel geometry changes, or the user drags it.
- Honor the user's dragged `legend_x`/`legend_y` (or WYSIWYG per-panel legend
  overrides) in multi-panel/grid/stack layouts too, and use the visible-data
  collision test only on first placement/reset.
- Add a regression test: toggle each series' `hidden` flag on a grid/stack
  figure and assert the computed legend rect stays unchanged.

## 13. [Feature] Span-based panel grid (bento / CSS-grid layout) with editable row/column placement and spans

**Area:** Layout model, native/export layout engines, figure inspector, MCP

**Request**
- Replace/augment the uniform `rows × cols` grid with a CSS-grid/bento-style
  layout where every panel (plot area) chooses its **start row/column** and
  **row/column span** inside a grid whose rows and columns can be added or
  removed by the user. The pasted mockup is a **6 × 6 grid** that these seven
  panels tile completely (0-based, `(row, col, row_span, col_span)`):
  - red `(0, 0, 2, 3)`
  - yellow `(0, 3, 3, 3)`
  - teal `(2, 0, 3, 2)`
  - blue `(2, 2, 3, 1)`
  - purple `(3, 3, 2, 3)`
  - pink `(5, 0, 1, 3)`
  - green `(5, 3, 1, 3)`
  This is also the ideal golden-layout fixture (all 36 cells covered, spans
  include 2×3, 3×2, 1×3 and 3×3 tiles).

**Current limitation**
- `Graph.layout_rows`/`layout_cols` plus `GraphType.GRID` only divide the paper
  into equal `rows × cols` cells in `crates/gm-figure/src/layout.rs`,
  `src/graphmatrix/gpui/layout.py`, and `src/graphmatrix/core/io/export.py`
  (`fig.subplots(rows, cols, ...)`); a panel is always `row = index / cols`,
  `col = index % cols`, span 1×1.
- The inspector exposes only `Grid rows` / `Grid cols`
  (`crates/gm-app/src/figure_ws.rs`), with no per-panel position/span UI.
- `Layer` has no placement fields and `FigurePanel` DTO has no row/col/span;
  MCP exposes only `layout_rows` / `layout_cols`.

**Proposed design (efficient, minimal new state)**
1. **Model**
   - Add to `Layer` (one layer = one panel in grid mode):
     `grid_row: int | None`, `grid_col: int | None`,
     `grid_row_span: int = 1`, `grid_col_span: int = 1`.
     Store 0-based internally; expose 1-based in UI/MCP (consistent with
     1-based `panel`). `None` means auto-place (legacy/unpinned layer); explicit
     values pin the panel.
   - Keep `Graph.layout_rows` / `layout_cols` as the authoritative grid size,
     bounded (recommend 1..32 per axis; validation error above) and persisted in
     `Layer.to_dict()` / `from_dict()`; add the same fields to `FigurePanel` DTO.
   - Serialization defaults preserve old projects/templates unchanged (auto
     placement reproduces today's uniform layout). Only `graph_type == "grid"`
     reads explicit placement; `simple`/`double-y` remain one overlaid panel,
     `stack`/`x-twin`/`stack-line` remain template-derived.
   - Layer order remains the stable panel id / draw order / plot-bridge index;
     moving a panel on the grid never reorders `Graph.layers`.
2. **Layout solver**
   - Replace index-arithmetic panel rects with a track solver shared in
     behaviour across native `gm-figure/layout.rs`, native SVG, Python
     `gpui/layout.py`, and matplotlib export:
     - compute `col_tracks[0..cols]`, `row_tracks[0..rows]` (equal size by
       default) plus `panel_gap_x/y` percentages once per layout;
     - a panel's plot rect is the union of its track range
       `[col .. col+col_span)` × `[row .. row+row_span)` including internal
       gaps, matching the mockup's tiles;
     - reserve axis-tick/label gutters per column/row boundary exactly once and
       compute each panel's inner plot rect/labels from its span so Y/X labels
       never clip into the neighbouring panel; spanning panels keep the same
       outer margins as single-cell panels;
     - empty cells simply draw nothing; hit testing, selection, legends,
       reference-line labels, annotations and export lookups use the same
       precomputed panel rects.
   - Complexity is O(rows + cols + panels): prefix sums for track positions,
     sparse occupancy map for validation (`(r,c) -> layer`) rather than an
     `rows*cols` matrix; enforce overlap/out-of-bounds checks in one validator.
   - Matplotlib export uses `GridSpec(rows, cols)` with `gs[row:row+rs,
     col:col+cs]` instead of `fig.subplots(rows, cols)`, and the SVG/native
     paths consume the same DTO placements.
3. **Validation and row/column edits**
   - Reject overlaps and spans outside the grid with a clear error naming both
     conflicting panels (`Panel 2 (r2 c1, 2×3) overlaps Panel 5...`); allow
     empty cells.
   - Adding a row/column appends a new empty track at bottom/right and preserves
     all existing placements; all existing panels keep their pixel rect except
     the grid area is divided among more tracks (recomputed proportionally).
   - Removing a row/column is rejected if any panel occupies a cell in that
     track, with an actionable message; add a separate "Trim empty rows/cols"
     command. Shrinking rows/cols follows the same rule.
   - Adding a new layer/panel with `grid_row/grid_col = None` auto-places in the
     first free cell (row-major); if the grid is full append a new row (or ask
     if auto-grow is not desired). Undo/redo captures placements and grid size
     in one command for add/remove/move/span edits.
   - Switching templates: recommend explicit grid placement only on `grid`
     graphs; if a user edits placement on a `stack`/`x-twin` panel, offer a
     single undoable "Convert to grid layout" action that pins current
     template positions first instead of silently discarding them.
4. **UI**
   - Figure inspector: Rows / Columns steppers plus `+ Row` / `+ Column`
     buttons; when shrunk, disable/explain occupied-track blocks.
   - Selected panel inspector: `Grid placement` controls backed by a **visual
     cell-spot selector** (small rounded squares/rectangles representing the
     `rows × cols` grid, numbered row-major `1 .. rows*cols`). Users click or
     drag to allot a rectangular block of spots to the selected panel, and can
     leave unallotted cells empty.
     - Example 3 × 3 grid with spots `1 2 3 / 4 5 6 / 7 8 9`: selecting
       `1, 2, 4, 5` assigns one 2×2 panel (`grid_row=0, grid_col=0,
       row_span=2, col_span=2`); selecting `3, 6` assigns a 1×2 panel at col 2;
       cells `7, 8, 9` may stay empty or be filled by 1×1 / 1×3 panels.
     - Selection must be a filled rectangle: clicking opposite corners or
       dragging a rectangle auto-fills the bounding cells; non-rectangular
       spot sets are rejected/previewed as invalid. Clicking an existing panel
       tile selects that panel; dragging inside it resizes/moves it within the
       grid; conflict/occupied cells are marked red and the offending panel is
       named.
     - Empty cells are allowed; layers still auto-place when unset, and a panel
       cannot be left in limbo without a valid region (deleting/clearing only
       moves or removes it explicitly). Keyboard-accessible cells with
       tooltips (spot number, row/col, occupant panel) and undoable edits.
   - `LAYERS & PLOTS` panel groups rows under layer headers (issue 11) and shows
     a placement badge like `r1–2 · c1–3 (2×3)` per panel so users can see the
     layout without opening each inspector.
   - Keep grid edits undoable, accessible via keyboard, and reflected in the
     paper immediately.
5. **MCP / API**
   - Add panel properties `grid_row`, `grid_col`, `grid_row_span`,
     `grid_col_span` (and/or one validated
     `live_set_panel_grid(graph, panel, row, col, row_span, col_span)` helper) to
     `PANEL_PROPERTIES` / `GraphMatrixAPI` / `live_set_property`; keep
     `layout_rows`/`layout_cols` for grid size.
   - Expose placements in `live_describe` and panel objects; add
     `live_set_grid` or document using properties; validation messages include
     overlap/out-of-bounds details; `live_run` Python API uses the same
     `Layer` attributes and command stack.
6. **Compatibility / export**
   - Loading old projects: missing grid fields default to auto placement; old
     grid/stack/x-twin output must be pixel-identical before and after the
     change. Round-trip through `.rsproj`, templates, and code export.
   - Update `gpui_layout_export.py` / `FigureLayout::compute` / `svg.rs` /
     `figure_layout_dto`; ensure WYSIWYG overrides and dragged legends still
     refer to the panel rects. Note Origin export may not represent shares;
     document fallback (origin export can keep uniform approximation or be
     explicitly unsupported for stretched grids).

**Acceptance tests**
- Reproduce the pasted 6×6 fixture exactly (the seven placements above) and
  assert every tile rect is gap-aligned, non-overlapping, all 36 cells covered,
  and the resulting PNG/SVG/GUI previews have identical panel bounds (golden
  snapshot + numeric bounds test).
- Add/remove row/column tests: append preserves placements; removing occupied
  track rejects without mutation; removing empty track succeeds; undo/redo
  restores exact grid and panel geometry.
- Move/resize validation tests: overlap, out-of-bounds, span > grid, auto-panel
  first-free placement, auto-grow row when full, serialization round-trip,
  legacy project migration, MCP `live_set_property`/setter errors.
- Performance guard: 16 panels on a 32×32 grid computes in the same order of
  time as today's layout; no per-cell dense matrix allocation.

**Confirmed decisions**
1. **Track sizing:** equal rows/columns (no weights in v1). Grid spots are
   selectable as rectangular cell blocks; spans are derived from the selected
   spot rectangle (`row_span = max_row - min_row + 1`, etc.).
2. **Template scope:** explicit placement only in `grid`; `stack`/`x-twin`/
   `stack-line` stay template-derived, with an explicit undoable "Convert to
   grid" action if placement editing is attempted on them.
3. **Row/column growth:** append bottom/right; removal rejects occupied tracks;
   separate "Trim empty rows/cols" command; no arbitrary insert in v1.
4. **Full-grid new panel:** auto-place first free cell, auto-append one row when
   full.
5. **UI:** implement the small rounded-square/rectangle grid setting with
   cell-spot selection (`1 .. rows*cols` row-major), drag/click rectangle
   allotment, empty cells allowed, and conflict/occupancy feedback; canvas
   snap-drag/resize can follow after this selector.




