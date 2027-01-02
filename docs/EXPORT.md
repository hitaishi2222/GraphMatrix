# Export roles and semantic parity

GraphMatrix intentionally has two renderers because they serve different jobs:

| Path | Renderer | Formats | Use case |
| --- | --- | --- | --- |
| Native UI **Export figure** / **Export all** | Rust Scene2D + SVG (`gm-figure`), resvg rasterizer, optional `rsvg-convert` for PDF/EPS | SVG, PNG, JPEG, TIFF directly; PDF/EPS/PS with `rsvg-convert` | Interactive WYSIWYG preview fidelity, offline desktop export, 3D canvas view |
| Headless MCP / CLI / `export_graphs` | Tries native `graphmatrix-gpui --headless-export` (same `gm-figure` renderer) first, then falls back to matplotlib | Same as the native renderer; matplotlib fallback covers all formats when the binary is unavailable | GPUI-style headless plots for agents and batch jobs |
| Python core exporter (`export_graph`) | matplotlib Agg/vector backends | PDF, SVG, EPS, PNG, TIFF, JPEG | Direct library calls, pipelines, analysis bundles, reproducible publication output |

## Shared contract

Both paths consume the same project/graph model and share the canonical semantic
fixture `contracts/export_parity.json`. Tests on both sides assert that titles,
subtitles, axis labels, legends, annotations, reference lines, plot series,
styles/colors, and physical dimensions survive export:

- Python: `tests/test_export_parity.py`
- Rust: `crates/gm-figure/src/svg.rs` (`shared_export_parity_fixture_keeps_semantics_in_native_svg`)

Layout overrides (`graph.layout["wysiwyg"]`), stacked/panel layouts, log axes,
journal presets, plot themes (including `plot-colorblind`), 3D camera state, and
reference lines are honored by the Python exporter and native figure layout.
Native rendering draws directly from the Rust `Figure` DTO (including 3D
projection); the matplotlib exporter resolves the project model to series arrays.
Headless MCP, CLI, and scripting exports use the native GPUI renderer when the
`graphmatrix-gpui` binary is available (launching it in `--headless-export`
mode), so agents get the same design as the app; if the binary or
`rsvg-convert` is missing, they fall back to the matplotlib exporter.

## 0.2.0 export coverage

- **Grouped statistical plots:** box/violin glyphs, jittered individual points,
  n labels, 1.5×IQR whiskers/outliers, significance brackets (`p = …`) and
  optional stats table are rendered by matplotlib and native SVG/layout.
- **Matrix/raster:** heatmap/contour/3-D surface read true X/Y coordinates and
  value masks; masked cells are left blank/hatched and counted; colorbars
  include labels/units; equal aspect, interpolation and origin controls apply.
- **Date/time axes:** tick positions/labels come from the shared core date
  model (timezone, locale, locator, missing-date policy); exports are
  timezone-stable and gap/zero policies are shared.
- **Figure composition:** one panel/inset tree drives native preview, SVG and
  matplotlib: panel letters, mm insets, shared/independent scales, clipping and
  template paper size.
- **3-D parity:** orthographic camera (fixture 3D-04), fitted Gaussian + plane
  surface, 95% CI band and residual-colored observations share camera/projection
  fixtures across native preview, SVG and matplotlib.
- **Parity fixtures:** `contracts/export_parity.json` plus
  `tests/test_v020_core_features.py` and `crates/gm-figure/tests/visual_regression.rs`.

## Intentional differences

- **EPS/PDF:** native export delegates to `rsvg-convert` when installed; the
  Python exporter emits PDF/EPS directly with matplotlib.
- **Fonts/text:** native export rasterizes/outlines through bundled Inter/
  JetBrains Mono and resvg; matplotlib embeds or paths fonts according to its
  backend. Pixel-identical output is not guaranteed across OS font stacks;
  semantic structure and layout geometry are verified instead.
- **3D:** native uses the Scene2D orthographic projection stored in
  `layout["view3d"]`; matplotlib uses `mpl_toolkits.mplot3d` with orthographic
  projection and matching azimuth/elevation/zoom. Surface shading/edge details
  differ; projection parity is checked in fixture 3D-04.
- **Hero UI chrome:** the native export path can optionally include/exclude UI
  themes through paper/plot themes; Python export always produces standalone
  publication figures (white/transparent/theme-driven background).

When changing either renderer, update the shared fixture/test and this document
so CLI, GUI, and bundle exports cannot silently drift.
