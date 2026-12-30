# Trading and Scientific Plotting Research

> **Historical research note.** This snapshot was written for an early GPUI
> WYSIWYG prototype (2026-12-24) and references retired Python-side module
> paths (`scene.py`, `interactions.py`, `document.py`, `gpui_toolkit`). It is
> kept for license/algorithm survey context, not as current architecture or
> instructions. See [`GPUI.md`](GPUI.md) for the shipped native Rust frontend.

Research snapshot for the experimental GPUI WYSIWYG figure editor (branch
`gpui`, 2026-12-24). The question: what can GraphMatrix copy or adapt from
trading/market plotting systems instead of inventing interaction patterns from
scratch, and what should stay out of scope?

This is a **pattern and algorithm survey**, not a code import. No third-party
source was copied. Files in this change:

- `docs/TRADING_PLOTTING_RESEARCH.md` (this report)
- `src/graphmatrix/gpui/chart_ux.py` (pure-Python helpers, no GPUI/Qt imports)
- `tests/test_gpui_chart_ux.py` (headless tests for those helpers)

Scope reminder: `graphmatrix.core` stays Qt-free and unchanged; `FigureLayout`
remains the scene boundary. Other workstreams are editing `layout.py`,
`scene.py`, `interactions.py`, `app.py` and worksheet/export files, so re-check
the working tree before implementing backlog items. In the research snapshot,
crosshair guides/badges and center-anchored zoom/pan had already landed in
parallel (noted below).

## 1. Project comparison

License findings were verified from raw `LICENSE`/`NOTICE` files where noted in
§5. APIs drift: versions observed were Lightweight Charts 5.4 docs, uPlot 1.6.x,
ECharts 6.x/option docs, Plotly.js MIT, ScottPlot 5, and local `gpui-toolkit`
0.12.1 source (the repo pins `>=0.11.1,<0.12` — see caveat below).

| Project | License | Renderer | Strengths worth borrowing | Avoid / caveat |
|---|---|---|---|---|
| [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts) | Apache-2.0 **plus NOTICE attribution** (TradingView name + link; `attributionLogo` satisfies link requirement) | HTML5 canvas | Price-scale modes (`Normal`, `Logarithmic`, `Percentage`, `IndexedTo100`), `autoScale` + `scaleMargins` + `autoscaleInfoProvider`, crosshair modes (`Normal`/`Magnet`/`Hidden`), price lines, markers, panes with resizable separators, `handleScroll`/`handleScale` gesture config, `tickMarkFormatter` | Candlestick/volume/trading UX; attribution requirements if code is ever copied/bundled (we only borrow patterns) |
| [finplot](https://github.com/highfestiva/finplot) | MIT | PyQt6 + pyqtgraph (Qt painter) | X-linked multi-panel time synchronized zoom, crosshair + legend callback hooks, keyboard navigation (`g`, arrows, Home/End), persisted zoom restore, fast pan/vertical zoom using pyqtgraph | Minimal drawing toolkit (examples/wiki show Ctrl+drag lines and ellipses); not a full object editor; finance-oriented API |
| [uPlot](https://github.com/leeoniya/uPlot) | MIT | HTML5 canvas | Columnar aligned data, scales (linear/ordinal/log/arcsinh) with `auto`/`scan`/`range` hooks, cursor sync + focus closest series + click lock, multiple y-scales/grids, path builders, pixel-column min-max decimation with an explicit critique of LTTB failure modes | JS/columnar data model and canvas lifecycle; LTTB as default |
| [Plotly.js](https://github.com/plotly/plotly.js) / [Plotly.py](https://github.com/plotly/plotly.py) | MIT | SVG + WebGL | `dragmode` (`zoom`, `pan`, `select`, `lasso`, `drawline`, `drawrect`, `drawcircle`), editable shapes via `layout.shapes[].editable`/`edits.shapePosition`, `newshape` layers (`below`/`between`/`above`), editable annotations, `uirevision`/`editrevision` persistence, selection events | Heavy SVG/DOM engine; Plotly.py figure model; do not embed as a second renderer |
| [Apache ECharts](https://github.com/apache/echarts) | Apache-2.0 | Canvas/SVG via ZRender | `dataZoomInside` (`zoomOnMouseWheel`, `moveOnMouseMove`, `zoomLock`, `filterMode`), `dataZoomSlider`, `axisPointer` cross/link, `graphic` elements with drag (`draggable`/`ondrag`), `brush` component, toolbox, line `sampling` (`lttb`/`minmax`), progressive/large modes | Full JS option-object engine and animation system |
| [ScottPlot 5](https://github.com/ScottPlot/ScottPlot) | MIT | .NET + SkiaSharp | Interactive plottables: draggable line segments, horizontal/vertical lines and spans, rectangles, trend lines and markers; `RenderManager.RenderActions` ordered pipeline; axis-line labels | C# API shape, .NET runtime; do not port its class hierarchy |
| [pyqtgraph](https://github.com/pyqtgraph/pyqtgraph) | MIT | Qt GraphicsView / QPainter | Retired Qt frontend's engine: `InfiniteLine`, `LinearRegionItem`, `ViewBox` pan/zoom, `setDownsampling(auto, mode="peak")` + `setClipToView`, auto-range, crosshair examples | Qt-specific; the native GPUI UI cannot reuse widgets; borrow only peak+clip concepts |
| [VisPy](https://github.com/vispy/vispy) | BSD-3-Clause | OpenGL | GPU-backed line/scatter visuals, scene transforms, `PanZoomCamera`, high-throughput rendering patterns | New OpenGL stack/dependency; GPUI Scene2D already GPU-rendered |
| [matplotlib](https://github.com/matplotlib/matplotlib) | Matplotlib License (PSF-style, BSD-compatible) | Agg/SVG/PDF | Selector widgets (`RectangleSelector`, `SpanSelector`, `LassoSelector`) semantics, margins/autoscale concepts, export reference | Not a high-refresh WYSIWYG editor; remains publication export backend |
| [gpui-d3rs](https://crates.io/crates/gpui-d3rs) / [gpui-px](https://crates.io/crates/gpui-px) (local clone `/tmp/opencode/gpui-toolkit-src`, 0.12.1) | ISC (`license = "ISC"` in Cargo.toml, `LICENSE`) | GPUI / Vello / wgpu | Renderer-independent scales (linear/log/pow/symlog), ticks, time/timezone formatting, `ZoomTransform`/`ZoomState` with `zoom_around_pixel`/`rescaleX`, brush state + handle hit testing, drag state, `lod.rs` M4 `m4_indices` and `DensityPyramid`, axis/grid/legend layouts, quadtree, nearest-point monotonic search | Source clone is 0.12.x while project pins `<0.12`; verify what is exported in pinned 0.11.1. v2 Python `gpui_toolkit.d3`/`px` in the local venv exposed scales/ticks/`m4_indices`/`ChartInteraction` — not assumed available in 0.11.1 |

## 2. Copy/adapt map for GraphMatrix GPUI

| Borrowed idea | Source pattern | Target files/components | Concrete adaptation |
|---|---|---|---|
| Scale modes for scientific axes | Lightweight `PriceScaleMode` (normal/log/percent/indexedTo100), uPlot `distr`, d3rs scales | `chart_ux.ScaleMode` (new), later `layout.py` domains/labels, `document.py` view overrides | `chart_ux.ScaleMode` implements linear/log10/percent/indexed transform + inverse + labels. Use explicit **reference baseline** for percent/indexed in scientific plots (do not silently rebase on scroll; show baseline in axis label). Keep core `AxisScale` linear/log for now; add relative modes as view-level overrides until model changes are approved. |
| Crosshair guides + axis badges + magnet snap | TradingView `CrosshairMode.Magnet`, finplot crosshair callbacks, ECharts `axisPointer: cross`, uPlot cursor | `scene.py` (`Crosshair`, `_draw_crosshair`), `interactions.py` (`_crosshair_at`) — basic guides/badges landed in parallel; `chart_ux.crosshair_guides`, `axis_badge_rect` | `chart_ux.crosshair_guides` clips guides to `plot_rect` and supports snapped pixel coordinates; `axis_badge_rect` places badges outside the plot (`x` below, `y` left, `y2` right) with clamping. Next: use real axis rects instead of fixed in-plot badges, magnet toggle snapping to nearest datum, and shared-x crosshair across stacked panels. |
| Data-anchored drawing tools | TradingView trend/ray/hline/vline/rect/ellipse/fib/text; Plotly editable shapes; ScottPlot interactive plottables | `chart_ux.DrawingShape`, `ShapeKind`, `DataView`; future `layout.py`/`scene.py`/`interactions.py`/`document.py` | Shape kinds ready: `trendline`, `ray`, `hline`, `vline`, `rectangle`, `ellipse`, `text`, `arrow`. Shapes store data coordinates, not screen pixels, so zoom/pan/resize keep them attached. Persist under `Graph.layout["wysiwyg"]["drawings"]` (avoids core model churn); exporter must consume later. |
| Selection handles + resize/move maths | Plotly `editable` shapes; ScottPlot rectangle/trend-line handles; Lightweight price-line drag | `chart_ux.DrawingShape.handles`, `hit_test`, `hit_test_handle`, `move_data`/`move_view`, `with_handle_at`/`with_handle_at_view`; future `scene._draw_selection`, `interactions.py` | Current scene only shows 8 handles for text-like kinds and resizes font size. Extend selection chrome to shape-specific handles (`p1/p2` for lines, `p1..p4` corners for rect/ellipse, `start/end` for h/v lines, `anchor` for text). `move_view` keeps pixel deltas correct on log scales; `hit_test` handles interior/line/text boxes and lock/visibility. |
| Pointer-anchored pan/zoom + view history | Lightweight `handleScroll`/`handleScale` + double-click axis reset; ECharts inside `dataZoom`; d3rs `ZoomTransform`/`ZoomState`; `gpui-px` `ChartInteraction` | `layout.py` (`_apply_view_domain` currently global center-anchored), `interactions.py` (zoom_in/out/fit), `document.py` | Snapshot has global `zoom`/`pan` scalars applied to all panels, anchored at panel center; no wheel event in reducer yet. Move to per-panel/per-axis view state and zoom about pointer: linear `new = focus + (old-focus)*factor`, log same in log10 space; pan by domain delta; double-click axes/plot resets; keep a zoom-back history stack and a "Reset" indicator. |
| Visible-range autoscale + margins/fixed limits | Lightweight `autoScale`/`scaleMargins`/`autoscaleInfoProvider`; uPlot `scale.auto`/`range`/`scan`; ECharts `filterMode` | `chart_ux.visible_autoscale`, `margin_range`; future `layout.compute_layout` | Snapshot computes 5% padding over full data before applying view transform. Switch to computing auto Y from visible X window (and visible series only), with per-axis auto/fixed flags; explicit `Layer.x_min/x_max/y_min/y_max` stay fixed; freeze auto when the user drags an axis. Helper handles log positivity, degenerate ranges, fallback and pinning. |
| Decimation / LOD | uPlot pixel-column min-max decimation + LTTB critique; d3rs `m4_indices`; pyqtgraph peak + clip-to-view; ECharts `sampling` | `chart_ux.m4_indices`; future `layout._compute_panel_points`, `scene._marker_indices` | Current layout `_decimate_indices` uses uniform `np.linspace` indices and markers use stride sampling, which can drop spikes. Replace with `m4_indices` (first/min/max/last per pixel column) on visible x range; fall back to all visible points if x is unsorted so shape is never silently rewritten. Keep LTTB out of the default path. |
| Tick/time/number formatting | d3rs `format`/`TimeFormat`/`TimeScale`; uPlot time axis; Lightweight `tickMarkFormatter` | `chart_ux.format_ux_number`, `ScaleMode.label`; future `layout._fmt` | Current `_fmt` calls `format_tick(value, digits=4)`. Add compact labels (`1e+5`, trimmed decimals, no `-0`), percent/indexed labels, adaptive decimal precision, timezone-aware date/time ticks for datetime columns, SI/offset notation, and log minor ticks (2..9 per decade). |
| Brush / box select / draw modes | ECharts `brush` + `dataZoomSelect`, Plotly `dragmode`/`select`/`lasso`, d3rs `BrushState` | Future `interactions.py`, `document.py`, `app.py` | Add an explicit `InteractionMode` (select/pan/zoom/brush/draw) and modebar; brush overlay in scene; convert pixel rect to domain ranges (log-aware) and zoom X or XY; Esc cancels; Shift constrains draw directions. |
| Object/layer tree + z-order | Plotly shape layers below/between/above; ECharts `graphic` z/zlevel; ScottPlot `RenderManager` pipeline | `app.py` sidebar (currently layers/plots), scene draw order | Unify layers, plots, title, labels, legend, annotations, reflines and drawings in one object tree with visibility/lock/reorder. Draw order should follow explicit groups (below grid / between grid and series / above series / chrome overlay). Use stable IDs already used by selection/commands. |
| Legend / live readout | uPlot legend with closest-series focus; finplot hover legend callbacks; TradingView OHLC legend | `scene._draw_hover`, `interactions._hover_at`, `layout.SeriesLayout.nearest` | Snapshot hover shows nearest single point box; add shared-x readout showing every visible series at the nearest x (value, units, row), formatted via `ScaleMode`; pin a legend/readout strip to plot corner; optimize nearest lookup on monotonic x with binary search instead of scanning decimated points per series. |
| Gesture config, cursors, modifiers | Lightweight `handleScroll`/`handleScale`; ECharts `zoomOnMouseWheel`/`moveOnMouseMove`; Plotly modebar | `interactions.py`, `app.py` | Configure wheel zoom, drag pan, axis drag scale, double-click reset; cursor feedback per mode/handle; Shift orthogonal, Alt disable snap, Ctrl/Shift wheel lock one axis. Keep gestures out of inline-text editing. |

## 3. What we should not copy

- **Trading-specific product surface:** candlesticks/OHLC bars, volume/order flow,
  session breaks and exchange calendars, buy/sell markers, streaming/live bars,
  broker/ticker chrome, watchlists, business-day gap logic. GraphMatrix is a
  scientific analysis/figure tool; these add scope and confuse the UI.
- **Proprietary TradingView Advanced Charts / Trading Platform:** free
  Lightweight Charts is Apache-2.0; Advanced Charts/Trading Platform are
  proprietary. Do not copy their code, assets or API names from non-open docs.
- **Whole JS charting engines / webviews** (Plotly.js, ECharts, Lightweight
  Charts, uPlot): duplicate the GPUI Scene2D pipeline, add a JS runtime/IPC
  bridge and (for Apache-2.0 projects) NOTICE/attribution obligations. Use them
  as interaction references only.
- **License care:** all surveyed projects are permissive (MIT/ISC/BSD/Apache-
  2.0/PSF-style); none is GPL. Still: do not copy snippets from unverified
  sources or GPL trading libraries; if we ever copy MIT/ISC/BSD code, keep
  copyright/notice; Apache-2.0 code additionally needs NOTICE and for
  Lightweight Charts the TradingView attribution notice/link. Ideas and
  reimplemented algorithms (like the M4 paper) avoid those obligations.
- **Default LTTB downsampling for scientific lines:** uPlot's own decimation
  notes show LTTB can lose global extrema/pulses and changes shape with bucket
  boundaries. Use pixel-column min/max (M4) so chromatogram/spectrum peaks
  survive; keep LTTB optional at most for smooth exploratory previews.
- **Silent percentage/indexed rebasing:** TradingView bases percent/indexed on
  the first visible value, so lines move while scrolling. For scientific
  figures default to an explicit baseline/reference (or zero) and label it;
  never silently change the physical meaning of the Y axis during pan.
- **Trading time assumptions:** do not make datetime/time axes mandatory or
  adopt business-day/bar-spacing semantics; scientific X can be numeric, log,
  categorical or time. Avoid kinetic/inertia scrolling and animation-heavy
  transitions that fight deterministic WYSIWYG editing.
- **Replacing matplotlib export or Scene2D with SVG/DOM:** keep Scene2D for live
  editing and matplotlib for publication export; import Plotly's `edits` /
  `newshape` *concepts*, not its SVG geometry/edit machinery.

## 4. Prioritized backlog (GPUI branch)

Status snapshot: basic crosshair guides/badges and global center-anchored
zoom/pan are already in the working tree via parallel edits; items below call
out what remains. Re-check the files before starting to avoid duplicate work.

### P0 — correctness and interaction baseline

1. **M4 decimation in visible range (layout/scene).** Replace
   `layout._decimate_indices` (`np.linspace`) in `_compute_panel_points` and the
   stride sampling in `scene._marker_indices` with `chart_ux.m4_indices` on the
   visible x range; preserve first/min/max/last per pixel column, skip
   non-finite y, keep full-data fallback for unsorted x. Add a spike-preserving
   layout/scene test.
2. **Per-panel pointer-anchored zoom/pan (document/interactions/layout/app).**
   Snapshot `_apply_view_domain` applies global `zoom`/`pan` anchored at panel
   center. Move view state to per-panel domains (or a `ViewState` mapping),
   implement wheel zoom at pointer (log-aware), drag pan in domain space,
   double-click axis/plot reset, and per-axis lock. Ensure reducer stays under
   the interaction/render latency budgets in [`GPUI.md`](GPUI.md).
3. **Crosshair polish + shared X (scene/interactions).** Use/align with
   `chart_ux.crosshair_guides`/`axis_badge_rect`, place badges on real axis
   strips, add magnet snap toggle, draw one shared vertical guide across
   stacked panels, and hide guides cleanly during drags/editing (snapshot
   clears `last_crosshair` on drag).
4. **Hover nearest lookup + readout (layout/interactions/scene).** Replace
   linear `SeriesLayout.nearest` scans and `_crosshair_at`/`_hover_at` loops with
   binary search on monotonic x (fallback scan) and share the index across
   series at nearest x; format labels with `format_ux_number`/`ScaleMode`.
5. **Interaction reducer cleanups (interactions).** Fix `on_pointer_down`
   returning `changed=True` unconditionally; allow pan at fit when pan mode is
   active (snapshot only starts pan drag when `zoom != 1.0`); ensure drag
   start/handle selection doesn't conflict with inline text edit; verify
   `last_hover`/`last_crosshair` clear on leave/blur.

### P1 — WYSIWYG editing parity

1. **Drawing tools MVP (chart_ux + layout + scene + interactions + document).**
   Wire `DrawingShape` selection/rendering; toolbar creates trendline/ray/hline/
   vline/rect/ellipse/text/arrow; drag body via `move_view`, resize via
   `with_handle_at_view`; show handles per kind; snap to nearest data point or
   orthogonal axis (Shift constrain, Alt bypass); undo/redo commands; persist
   JSON in `Graph.layout["wysiwyg"]["drawings"]`; add tests mirroring
   `test_gpui_core.py` drag/undo helpers.
2. **Scale modes + formatting (chart_ux + layout + scene + inspector).**
   Add percent/indexed view modes with explicit reference, optional baseline
   line; datetime tick intervals/timezone; SI/offset labels; log minor ticks;
   unit strings from worksheet metadata.
3. **Visible-range autoscale + axis lock (layout + document + inspector).**
   Use `visible_autoscale`/`margin_range` for auto Y on visible X; per-axis
   auto/fixed flags; preserve explicit model limits; "fit visible" action;
   freeze auto after manual axis drag; tests for log and empty windows.
4. **Brush/box zoom + interaction modes (interactions + scene + app).**
   Add `InteractionMode` state, toolbar/modebar, cursor changes, brush overlay
   (use pixel->data mapping, log-aware), box-zoom and X-only zoom, point-select
   hook for later linked worksheet brushing; Esc cancels.
5. **Object/layer tree + z-order (app sidebar + document + scene).**
   Unified tree of layers/plots/title/labels/legend/annotations/reflines/
   drawings with visibility/lock/reorder commands and explicit draw-order
   groups (below/between/above); keyboard reorder/delete; selection follows
   tree.
6. **Selection frames for shapes and objects (scene + interactions).**
   Extend `_draw_selection` beyond text resize handles: shape endpoint/corner
   handles, hline/vline drag bars, rotation? (not required initially), lock
   badge; cursor feedback on hover over handles.
7. **Shared crosshair/legend readout across panels (scene + interactions).**
   Show all visible series values at nearest X with units/rows; legend toggles
   visibility; keep compact near plot edge (uPlot/finplot pattern).

### P2 — polish and scale

1. **Measurement/Fib-style tools, arrow/callout labels, multi-segment paths**
   only if user demand; keep default toolbar scientific (text, line, arrow,
   rectangle, ellipse, h/v line, trend, measure).
2. **Scale breadth:** pow/symlog modes, independent per-panel axes/links,
   time-zone/DST time scale, optional LTTB preview (never default).
3. **Performance:** multiresolution M4 pyramid cache, spatial index
   (quadtree/interval tree) for hit tests with many shapes/series, static vs
   dynamic Scene2D groups/cached geometry, throttled crosshair/relayout.
4. **View history/zoom-back UI**, accessible keyboard handle movement,
   copy/paste style and duplicate shape, nudge handles with arrows.
5. **Export parity:** matplotlib exporter honors drawings, percent/indexed
   reference, visible-range autoscale and new formatting; golden parity tests
   under the M4 gate.

## 5. Sources and verification notes

License files fetched/verified on 2026-12-24:

- Lightweight Charts: <https://github.com/tradingview/lightweight-charts/blob/master/LICENSE>
  (Apache-2.0) and <https://github.com/tradingview/lightweight-charts/blob/master/NOTICE>
  (TradingView attribution notice). API docs: [PriceScaleOptions](https://tradingview.github.io/lightweight-charts/docs/api/interfaces/PriceScaleOptions)
  (`autoScale`, `mode`, `scaleMargins`), [PriceScaleMode](https://tradingview.github.io/lightweight-charts/docs/api/enumerations/PriceScaleMode),
  [CrosshairMode](https://tradingview.github.io/lightweight-charts/docs/api/enumerations/CrosshairMode),
  [TimeScaleOptions](https://tradingview.github.io/lightweight-charts/docs/api/interfaces/TimeScaleOptions),
  [HandleScrollOptions](https://tradingview.github.io/lightweight-charts/docs/api/interfaces/HandleScrollOptions),
  [HandleScaleOptions](https://tradingview.github.io/lightweight-charts/docs/api/interfaces/HandleScaleOptions),
  [Panes](https://tradingview.github.io/lightweight-charts/docs/panes).
- finplot: <https://github.com/highfestiva/finplot/blob/master/LICENSE.txt> (MIT, fetched raw),
  README, wiki snippets and issue #82 (drawing tools request; minimal line/ellipse support in examples).
- uPlot: <https://github.com/leeoniya/uPlot/blob/master/LICENSE> (MIT, fetched raw),
  docs <https://leeoniya.github.io/uPlot/docs/>, decimation notes
  <https://leeoniya.github.io/uPlot/demos/decimation.html>, `dist/uPlot.d.ts`
  (scales `auto`/`scan`/`range`, cursor sync/focus, time/log/ordinal distributions).
- Plotly.js: <https://github.com/plotly/plotly.js/blob/master/LICENSE> (MIT, fetched raw),
  [layout reference](https://plotly.com/javascript/reference/layout/) (`dragmode`,
  `newshape`, `edits`), [shapes reference](https://plotly.com/javascript/reference/layout/shapes/)
  (`editable`, shape types, `label`), Plotly.py MIT.
- Apache ECharts: <https://github.com/apache/echarts/blob/master/LICENSE> (Apache-2.0, fetched raw),
  [FAQ](https://echarts.apache.org/en/faq.html), option reference
  <https://echarts.apache.org/en/option.html> (`dataZoom`, `axisPointer`, `graphic`,
  `brush`, `toolbox`, line `sampling`), [drag guide](https://echarts.apache.org/en/handbook/en/how-to/interaction/drag/).
- ScottPlot: <https://github.com/ScottPlot/ScottPlot/blob/main/LICENSE> (MIT, fetched raw),
  [Interactive Plottables cookbook](https://scottplot.net/cookbook/5/InteractivePlottables/),
  [Axis Lines cookbook](https://scottplot.net/cookbook/5/AxisLines/), `RenderManager.cs`.
- pyqtgraph: <https://github.com/pyqtgraph/pyqtgraph/blob/master/LICENSE.txt> (MIT, fetched raw).
- VisPy: <https://github.com/vispy/vispy/blob/main/LICENSE.txt> (BSD-3-Clause, fetched raw).
- matplotlib: <https://github.com/matplotlib/matplotlib/blob/main/LICENSE/LICENSE>
  (Matplotlib PSF-style license, fetched raw), [widgets API](https://matplotlib.org/stable/api/widgets_api.html).
- gpui-toolkit: local clone `/tmp/opencode/gpui-toolkit-src` (`gpui-d3rs` and `gpui-px`
  Cargo.toml `license = "ISC"`, root `LICENSE` ISC-style; version 0.12.1).
  Inspected `crates/gpui-d3rs/src/{zoom,brush,drag,lod,scale,time,axis}/`, and
  `crates/gpui-px/src/interaction/` (`ChartInteraction`, `apply_wheel_zoom`,
  `nearest_point_index` monotonic search, crosshair/brush rendering). The local
  venv's `gpui_toolkit.d3`/`px` v2 API exposed `m4_indices`, scales/ticks and
  `ChartInteraction`; the repo pins `gpui-toolkit>=0.11.1,<0.12`, so verify the
  pinned wheel before importing any of these.

Accuracy caveats:

- We read docs, license files, and selected source excerpts; we did not run or
  audit every implementation line. API names/behaviour may differ across
  versions (Lightweight 5.4, uPlot 1.6.x, ECharts 6.x, ScottPlot 5, Plotly.js
  current, gpui-toolkit 0.11 vs 0.12).
- License statements are engineering findings, not legal advice; if code (not
  just ideas) is copied, preserve notices and re-check obligations (especially
  Apache-2.0 NOTICE/attribution for Lightweight Charts/ECharts).
- `chart_ux.py` reimplements the useful maths/geometry in pure Python; M4
  follows the published algorithm and the `gpui-d3rs` pattern, not copied code.
