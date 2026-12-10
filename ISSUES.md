# ISSUES

## 2026-12-10 (second pass) — full-code review + live MCP session check

Method: full pytest suite (**green**, exit 0), `ruff check src tests` (**clean**), targeted
reproduction probes against core APIs, plus a live GUI instance driven over IPC/MCP
(`live_describe` → `live_add_data` → `live_create_graph` → `live_digitize` → screenshots).
The first five items above are **fixed** in the working tree (see git diff). Everything below
was reproduced this pass; the fix list was frozen here first, then implemented.

**Resolution (same day):** all second-pass items above are fixed in the working tree — mask
splicing in `Column` (`insert_blanks`/`append`/`extend`/`delete_rows`), unknown signal/baseline
operations and bad x/y now raise `ValueError`, `add_plot` panel validation, atomic
`digitize_into_project` (graph validated first) with plain-`line` overlay style, duplicate-name
uniquification in `add_data` and `build_worksheet`, majority-rule delimiter detection, clear
`Project.open` errors, batch `digitize` recipes over images, `digitize` in `live_describe`
capabilities, and spin-box right padding. The 1-character Y-axis-label observation is left
as-is pending a real-display check (only ever observed under offscreen rendering). Live
re-verification: failed `live_digitize(graph="Nope")` now adds nothing; retry overlays a clean
line; fresh GUI reports the `digitize` capability. Each fix has a regression test.

- Bug (data corruption): worksheet row insert/delete desyncs column masks
    - `Worksheet.insert_rows` goes through `Column.insert_blanks` (`core/model/columns.py`), which splices
      `_data` but never `_mask`; `Worksheet.delete_rows` slices `_data` only. `Column.append`/`extend`
      have the same hole, and `float_data()` silently *ignores* a mask whose size no longer matches.
    - Reproduced: mask `[F,F,T,F,F]` (value 30 hidden); after `insert_rows(1, 1)` the masked entry is
      value 20 and 30 is unmasked (mask length also stops matching data length: 5 vs 6).
    - Consequence: the wrong point disappears from plots/fits — silent wrong results, worse than a crash.
    - Fix: splice/pad `_mask` in `insert_blanks`, `append`, `extend`, and `delete_rows` (centralised in `Column`).
- Bug: `signal.run_operation` silently does a baseline fit for unknown operation names
    - `core/analysis/signal.py` dispatch falls through to `baseline_polynomial` for any unrecognised name,
      so a typo'd recipe/dialog operation computes the wrong analysis with a plausible-looking result.
    - Related, same area: `x=None` or mismatched-length input to signal/regression cleaning dies with
      `IndexError: too many indices for array: array is 0-dimensional` (`np.asarray(None, float)`),
      reproduced in `signal._clean` and `regression.linear_fit`.
    - Fix: raise `ValueError` naming the known operations; validate 1-D, equal-length inputs with a clear message.
- Bug: `add_plot(panel=0)` silently targets the wrong panel; `panel<0` crashes raw
    - `core/scripting/graphs.py::add_plot` never validates `panel >= 1`: `panel=0` indexes `layers[-1]`
      (reproduced: plot lands in panel 1, result reports `"panel": 0`); `panel=-1` raises bare `IndexError`.
      `set_property` in the same module validates correctly — the two helpers disagree.
    - Fix: validate `panel >= 1` in `add_plot` with a `GraphToolError` like `set_property`'s.
- Bug: `digitize_into_project` is non-atomic — a bad `graph=` leaves the columns behind
    - Reproduced live over MCP: `live_digitize(..., graph="Nope")` added the `Digitized` book/columns and
      *then* raised `no graph named 'Nope'`. A retry silently creates `X1`/`Digitized1` columns.
    - Fix: resolve/validate the target graph before digitizing or adding any data.
- Bug: duplicate column names shadow earlier columns (scripting `add_data` + CSV/Excel import)
    - `add_data` accepts a name already on the sheet (reproduced: two `X` columns); `sheet.column(name)`
      returns the first, so later plots/analyses silently use the stale column. `build_worksheet`
      (`core/io/_types.py`) likewise keeps duplicate headers (`A,A,B` imports as-is).
    - Fix: uniquify names at both boundaries (`unique_column_name`), returning the actual names used.
- Bug: one short/ragged line defeats CSV delimiter detection and misparses the whole file
    - `_detect_delimiter` (`core/io/delimited.py`) requires the candidate delimiter in *every* sampled line;
      a trailing single-value row (`A,B\n1,2,3\n4\n`) flips the file to single-column `\x00` mode, the header
      line becomes data, and the failure surfaces as a cryptic text-to-float error far from the cause.
    - Fix: pick the candidate present in the most lines (majority/first-line rule);
      ragged rows are already padded by `build_worksheet`.
- Bug: corrupt project files leak zip internals instead of a clear error
    - `Project.open` on a non-zip file raises raw `BadZipFile` (missing manifest would leak `KeyError`).
    - Fix: wrap open/read failures in a `ValueError` saying the file is not a GraphMatrix project.
- Feature gap: batch runner cannot run a `digitize` recipe
    - `run_recipe_over_files` always imports a data file and demands X/Y columns; for a `digitize` recipe
      each input *is* the image, so every item fails (reproduced: `no X/Y columns found` for an image input).
    - Fix: special-case `digitize` in the batch loop — run per input file as the image, report/figure as usual.
- UX (live screenshot): digitized overlay renders as dense beads, obscuring the check it exists for
    - `live_digitize(..., graph="Main")` plotted with the default `line+symbol` style (symbol `o`, size 7):
      181 points render as a dotted band over the reference curve (see live screenshot `/tmp/gm_after.png`).
    - Fix: plot digitized curves with plain `line` style.
- UX (live): `live_describe` capabilities don't mention digitizing
    - The capabilities map lists graph types/styles/column types only, so an MCP agent cannot discover
      `live_digitize`'s arguments from `live_describe` — the tool it is told to call first.
    - Fix: add a `digitize` capability entry describing anchors/scales/overlay.
- UX (live screenshot): Graph Editor spin-box arrows render as a tiny dash at the field edge
    - In both window sizes the up/down arrows collapse to a dash hard against the rounded border
      (`ui/theme.py` spin-button subcontrols + `padding: 2px 8px`). Offscreen rendering may exaggerate it;
      verified only offscreen — widen spin-box right padding so the buttons have room.
- UX (live screenshot, observation only): one-character Y-axis label looks clipped at the canvas edge
    - The rotated `Y` label renders half outside the plot area (`>`-like glyph at the left edge) in both
      screenshots. Likely an offscreen/font-metrics artefact of the native pyqtgraph label placement;
      needs a real-display check before touching canvas layout — **not** blind-fixed.

### Checked and NOT bugs (recorded to avoid re-filing)

- Full test suite green; `ruff` clean. No failing tests were found — all items above are untested paths.
- Nonlinear fit uses the explicit x array in `fitting.fit_model(model, x, y)` — no timeline/index substitution.
- Project save/load round-trip preserves axis scales (log), labels, titles, grid layout, and data.
- `descriptive.summarize([])` / slope over an empty range return empty summaries *with* explanatory notes.
- Inverted fit windows (`x_min > x_max`) are swapped leniently in regression/slope — deliberate, consistent.
- GUI digitize failures surface as a critical dialog (`_action_digitize` catches), so the new digitizer
  errors reach the user instead of crashing the window.
- MCP `live_digitize` error paths (empty span, degenerate anchors, missing image, unknown graph) each
  return a specific, actionable message to the caller.
- Stale `instance.json` after the GUI exits: `ipc.request` cleanly reports no running instance.
- An automated cross-model audit suggested several further bugs (fit abscissa, positional graph refs);
  each was checked against this code and did not reproduce — discarded rather than filed.

### What works well, for the record

- Live overlay end-to-end: `live_digitize` with `y_scale="log"` on a synthetic log plot recovered
  `y = 0.01 … 100` exactly, landed as undoable columns, and overlaid on the live graph immediately.
- `set_property`'s panel validation and error wording are the model the `add_plot` fix follows.
- Importer type inference (units in headers, XErr/YErr prefixes, numeric headers) held up on probes.


## 2026-12-10 — digitizer + headless surface, found while evaluating GraphMatrix MCP for a plot-digitization task (rh 0.2.8 project `high_haze`)

Every item below was reproduced, not inferred. Python 3.13, GraphMatrix from this checkout
(`src/graphmatrix`), `digitize_curve` imported directly. Two things I checked and did **not** file
because they are already handled: `aggregate=` is validated (`analysis/digitize.py:107`) and two anchors
on the same pixel are rejected (`:55`).

- Bug: `Pillow` is imported but not declared as a dependency
    - `src/graphmatrix/core/analysis/digitize.py:33`: `from PIL import Image` (lazy, inside `_load_rgb`).
    - `pyproject.toml` `dependencies` = numpy, scipy, lmfit, PySide6, pyqtgraph, matplotlib, openpyxl,
      pyarrow, click, pyyaml — no Pillow. It works today only because matplotlib hard-depends on Pillow.
    - Consequence: an install where Pillow is absent (or matplotlib one day makes it optional) breaks
      image-file digitizing with `ModuleNotFoundError` inside a feature, while numpy-array input keeps
      working — a confusing partial failure. `docs/USAGE.md:185` advertises PNG/JPEG/TIFF, which is Pillow.
    - Fix: add `Pillow>=10` to `dependencies` (and to whatever `doctor` reports as missing pieces).
- Bug: no ink inside the calibrated span returns an empty result with no diagnostic
    - `_row_span` (`digitize.py:79-83`) clips the scan to the y-anchor pixel span and `_curve_mask`
      honours the x span; when the trace lies outside it the loop at `:140-155` never appends and
      `digitize_curve` returns a normal `AnalysisResult` with `N points: 0` and no `y min`/`y max`.
    - Reproduced: 100×12 white image, black curve on row 30, `y_anchors=((90,0.0),(60,1.0))` →
      `summary = {"N points": 0.0}` returned as success. With `y_anchors=((90,0.0),(30,1.0))` the same
      image gives 8 points and `y max = 1.0`.
    - Consequence: an automated caller (MCP `run`, a pipeline) cannot tell "no curve here" from "curve
      found and it is empty", and a mis-clicked anchor looks like a successful analysis.
    - Fix: when `x.size == 0`, raise or attach a warning naming the span, threshold and colour tried —
      e.g. "no curve pixels inside the anchor span (rows 60–90, cols 0–11)".
- Bug: degenerate y calibration is accepted and returns a flat curve
    - `y_anchors=((90,0.5),(30,0.5))` — two different pixels, one data value — passes silently and returns
      `y = 0.5` for every point (reproduced: 8 points, all y identical). The equal-*pixel* case is rejected,
      but only at the first conversion (`_linear`, `:53-55`), so with no ink inside the span it collapses
      into the silent-empty item above instead of raising; the equal-*value* case has no guard at all.
      The two degeneracies are therefore handled asymmetrically.
    - Consequence: a user who clicks both y anchors on the same gridline gets a flat curve that looks like
      a measurement, and no message.
    - Fix: validate both pairs up front — the two pixels must differ *and* the two values must differ.
- Feature: the digitizer has no log-axis mode
    - `digitize_curve` inverts a linear pixel→value map only (`grep -c -i log analysis/digitize.py` → 0);
      `docs/USAGE.md:185-191` documents four anchors and no axis-scale option.
    - Workaround is to pass log10 values as the anchor values, but then the returned `y` is log10 (the
      caller must exponentiate) and `x_start`/`x_end` are bounds in that transformed space — they are
      compared against the converted value at `:130-131`, verified in the source.
    - Why it matters for us: transmittance/haze over decades and BTDF are log-axis figures; a normalised
      log BTDF panel is the one remaining target in our project.
    - Suggested: `x_scale: "linear"|"log"`, `y_scale: "linear"|"log"` on `digitize_curve`, mapped to the
      same `_linear`/`_pixel_for` helpers after a `log10`/`exp10` around them. Cheap, and it keeps the
      anchors in *data* units, which is what a user clicks.
- Feature: the digitizer is the only analysis with no headless entry point
    - MCP (`src/graphmatrix/mcp_server.py`): `grep -c -i digitiz` → 0. The tools are `connect`, `summary`,
      `run`, `export` plus `live_*` (create_graph, add_plot, set_graph_type, add_data, set_property, save,
      export, run, open). IPC `_OPS` (`core/ipc.py:42`) = ping/summary/describe/run/open/save/export/
      screenshot; `core/recipes.py::OPERATIONS` = descriptive/regression/fit/peaks/deconvolution/signal/
      slope. No digitizing anywhere.
    - It *is* reachable by shipping Python through `run`/`live_run` (`mcp_server.py:178` `exec(...)` with
      `make_namespace`), so this is a convenience gap, not a wall — but the caller must already know the
      module path, that anchors are `((pixel, value), (pixel, value))`, and that rows grow downward.
    - Why it matters: digitizing is the one step whose input is a *picture* rather than a worksheet, i.e.
      exactly the step an agent cannot do by hovering the GUI, and its arguments are plain data.
    - Suggested: `live_digitize(image_path, x_anchors, y_anchors, threshold|color+tolerance, x_start,
      x_end, aggregate)` returning the curve + summary, and a `digitize` recipe/pipeline operation so
      `graphmatrix run` can do it headless. `Digitized` as a named curve on an existing graph would let
      the result be overlaid for the visual check the module's own note recommends.

### What works well, for the record

- The error messages that do fire are specific and actionable (`aggregate must be one of …`,
  `the two anchors for an axis share the same pixel coordinate`, raised at the exact conversion point).
- `_load_rgb` accepting a numpy array as well as a path made the checks above a 10-line snippet.
- Colour isolation with tolerance is the feature we actually needed; it is why the project used its own
  colour-keyed tracer for 36 overlapping curves rather than a generic one.
