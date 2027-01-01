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

## Intentional differences

- **EPS/PDF:** native export delegates to `rsvg-convert` when installed; the
  Python exporter emits PDF/EPS directly with matplotlib.
- **Fonts/text:** native export rasterizes/outlines through bundled Inter/
  JetBrains Mono and resvg; matplotlib embeds or paths fonts according to its
  backend. Pixel-identical output is not guaranteed across OS font stacks;
  semantic structure and layout geometry are verified instead.
- **3D:** native uses the Scene2D orthographic projection stored in
  `layout["view3d"]`; matplotlib uses `mpl_toolkits.mplot3d` with the same
  camera angles. Surface shading/edge details differ.
- **Hero UI chrome:** the native export path can optionally include/exclude UI
  themes through paper/plot themes; Python export always produces standalone
  publication figures (white/transparent/theme-driven background).

When changing either renderer, update the shared fixture/test and this document
so CLI, GUI, and bundle exports cannot silently drift.
