# GraphMatrix — product review and correction list

Review baseline: commit `f2b9b33`, 2026-12-01, 291 tests passing.
Fix pass completed in this working tree; **310 tests pass**, `ruff` and `mypy`
are clean. Everything below was reproduced by driving the real window headlessly
(`QT_QPA_PLATFORM=offscreen`) at 1600×1000, 1366×768 and 1024×700, running
scripted workflows, injecting bad input, and timing large files.

> **Status.** Sections 1–6 describe the behaviour found during the review. The
> table below is the current state. Regression coverage lives in
> `tests/test_corrections.py`; the pre-existing suite is unchanged.

> **Scope of this pass:** UI/UX, discoverability of options, error handling,
> data safety, feedback, performance, accessibility. Not a feature-by-feature
> completeness audit of the analysis maths.

---

## Status of this pass

| Finding | State | What changed / what is left |
|---|---|---|
| F-01 install deps | **Fixed** | `click`/`pyyaml` declared, checked by `doctor`; `python -m graphmatrix --help` test added |
| F-02 drop discards work | **Fixed** | `dropEvent` now asks `_confirm_discard` |
| F-03 column rename/delete breaks graphs | **Fixed** | `RenameColumnCommand` remaps `x/y/yerr/xerr/z/legend`; missing sources marked in the Plots list |
| F-04 text in numeric cell | **Fixed** | Inline rejection, model/UI stay in sync, cursor kept; paste filters non-numeric values |
| F-05 analysis crashes | **Fixed** | `_run_dialog` guard, friendly numeric errors, `_analysis_ready` message, dialog column guards |
| F-06 non-atomic save | **Fixed** | temp + `fsync` + `os.replace`, `.bak`, recovery prompt, autosave + recovery file |
| F-07 3D swap crash | **Fixed** | Canvas replaced inside the real layout; verified against PyVista |
| F-08 future format | **Fixed** | Refuses `version > FORMAT_VERSION` with an upgrade message |
| F-09 delete used data | **Fixed** | Dependency prompt; also fixed the pre-existing `Worksheet.workbook`/`Column.worksheet` crash |
| F-10 large data | **Fixed (measured)** | 100k import 10.5→1.75 s, add graph 13.8→3.1 s, cell edit 0.95→0.002 s (0.32 s with a graph open); incremental cell update, cursor/selection restore, wait cursor. Async import remains optional at these speeds |
| F-11 editor clipping | **Fixed** | Both editor tabs scroll; form rows keep their full height at 1366×768 |
| F-12 toolbar overflow | **Fixed** | Graph type moved to the editor; toolbar hint 1477→1182 px; Version added to View menu |
| F-13 export error handling | **Fixed** | Shared save helper for CSV/script/macro; Run Script asks first |
| F-14 bad imports | **Fixed** | Binary/empty rejection, Latin-1/cp1252 decoding, header type inference (`YErr`, `Z`, …), clear `.xls` error |
| F-15 delete hidden | **Fixed** | `Edit → Delete Selected Object`, `Del` scoped to the tree, plot-list Delete |
| F-16 stale status/batch errors | **Fixed** | Status refreshes on edits; import/export failures summarised; overwrite prompt |
| F-17 tree click opens tabs | **Fixed** | Selection updates the inspector; double-click/Enter opens |
| F-18 duplicate column names | **Fixed** | Grid header rename uses the uniqueness check |
| F-19 layout defaults | **Fixed** | Grid starts 2×2 from a 1×1 figure and otherwise keeps the panels it needs; Stack/X-Twin/Stacked-line get a second panel; Add Layer on Simple switches to Stack |
| F-20 import preview | **Fixed** | `ImportOptionsDialog` with encoding/delimiter/header/skip rows and a live preview |
| F-21 one-series add | **Fixed** | “Plot every Y column” in Add Plot |
| F-22 layer management | **Mostly fixed** | Rename/reorder/remove via the Plots context menu and buttons; per-layer visibility remains backlog |
| F-23 legend/axis extras | **Backlog** | Legend placement/frame/columns and axis breaks are a model+exporter feature; kept in the backlog |
| F-24 empty states | **Fixed** | Canvas overlay with Add Plot/Import Data; editor hides when no graph tab remains |
| F-25 preferences | **Fixed** | Renderer, autosave, default graph type; the dialog also gained a Graph tab |
| F-26 layout persistence | **Fixed** | Geometry, dock state and tree expansion saved; `View → Reset Layout` |
| F-27 actions that cannot run | **Fixed** | Central availability + reasons; palette greys unavailable commands |
| F-28 duplicate names | **Fixed** | Shared validator on both rename paths |
| F-29 formulas | **Mostly fixed** | Formula text saved/shown with the column and edited on reopen; still applied one-off, now labelled as such |
| Accessibility/help | **Fixed** | Menu mnemonics, accessible names, dark-accent contrast, full shortcut list, User Guide/Open Log Folder, updated About |

Known limits of the fix pass: the worksheet still uses `QTableWidget` (not a
model/view rewrite), per-layer visibility and the publication extras in F-23 are
open, and 3D was verified only to the point of a successful backend swap under
the offscreen platform.

---

## 0. Your original notes — status

All four items from the previous `CORRECTIONS.md` are **implemented in the
current tree** (verified in the running window):

| Your note | Current state | Residual gap |
|---|---|---|
| No way to choose graph type (simple/stack/2Y/x-twin…) | Graph → Graph Type menu, Graph Editor, tree right-click, Properties, Axes → Layout | Fixed: Grid starts 2×2, Stack/X-Twin get a second panel, and Add Layer on Simple switches to Stack (F-19) |
| No right-click delete on a graph in the tree | Context menu has **Delete Graph** | Fixed: Edit → Delete Selected Object, `Del` in the tree, and a dependency prompt (F-15, F-09) |
| Tree should let you add things | Right-click → **Add** → Workbook / Worksheet / New Graph → type | Add stays in the context menu; blank canvases now show Add Plot / Import Data (F-24) |
| Show only the properties a graph type uses | Properties panel filters rows; Layout tab disables inapplicable fields | Fixed: the toolbar duplicate moved into the Graph Editor, leaving Properties and the full Layout tab (F-12) |

Original wording is preserved in the appendix so nothing is lost.

---

## TL;DR — what the review found

> Items 1–19 were fixed in this pass (see the status table above). This list
> is kept as the record of the original severity and order.

**P0 — the product could not ship like this**

1. **Fresh installs do not launch**: `click` is imported by the entry point but
   is not a declared dependency. PyYAML is missing the same way (F-01).
2. **Dragging a `.rsproj` onto the window destroys unsaved work with no prompt** (F-02).
3. **Renaming or deleting a column silently empties every graph using it** (F-03).
4. **Typing text into a numeric cell crashes the edit handler**, leaves the cell
   and the model disagreeing, and shows nothing (F-04).
5. **Analysis dialogs crash with uncaught exceptions** on empty data or a typo in
   a numeric field, and most Analyze actions are enabled with no data (F-05).
6. **Project save is not atomic** — an interrupted save corrupts the file, and
   there is no backup or recovery (F-06).
7. **3D plots raise `AttributeError: 'GraphView' object has no attribute
   'splitter'`** when the renderer switches (F-07).

**P1 — correctness and basic usability**

8. Future project versions open silently and can be overwritten (F-08).
9. Deleting a sheet/workbook with graphs attached breaks them silently (F-09).
10. Large files freeze the UI; every cell edit rebuilds the whole table and loses
    the cursor/selection (F-10).
11. The Graph Editor has no scroll area; on a 1366×768 laptop its controls are
    clipped and overlapping (F-11).
12. At 1366 px the toolbar overflows into a 12 px chevron; Fit, Theme and
    Versions are effectively hidden (F-12).
13. CSV/script/macro export paths have no error handling; a bad path is an
    uncaught traceback (F-13).
14. Bad imports "succeed": binary files, empty files, Latin-1 headers, `.xls` (F-14).
15. Delete is only reachable by right-click; no menu item, no `Del` key (F-15).
16. Status bar reports stale counts after edits; batch failures vanish (F-16).
17. Single-clicking a graph in the tree opens a tab, so arrowing through the tree
    floods the workspace with tabs (F-17).
18. Duplicate column names are possible from the grid header rename (F-28).
19. Layout templates don't create panels; "Add Layer" on a Simple graph does
    nothing visible, and layers cannot be removed (F-19/F-22).

---

## 1. Blockers (P0)

### F-01 · Fresh installs are broken (`click`, PyYAML) · P0

**Observed.** `src/graphmatrix/__main__.py` imports `graphmatrix.cli`, and
`src/graphmatrix/cli.py:14` does `import click` at module level. `click` is not in
`pyproject.toml` `[project].dependencies` (lines 13–22), not in
`requirements.txt`, and no declared dependency pulls it in (`pytest`,
`pyinstaller`, `matplotlib` and `fastmcp` do not). Verified by blocking the import:

```
ModuleNotFoundError: No module named 'click'
```

`src/graphmatrix/core/pipelines.py:13` imports `yaml` the same way, so
`graphmatrix run foo.yaml` fails on a clean install too. `graphmatrix doctor`
cannot diagnose either problem because it does not check them.

**Impact.** The documented quick start (`pip install -r requirements-dev.txt`
plus `PYTHONPATH=src python -m graphmatrix`) and the package path
(`pip install -e ".[dev]"` plus `graphmatrix`) both reach a
`ModuleNotFoundError` before a window appears. This is the first thing a new
user experiences.

**Fix.**
- Add `click>=8.1` and `pyyaml>=6` to `[project].dependencies` (this is the
  smallest fix; the CLI is a shipped feature, not an extra).
- Add both to `_REQUIRED_MODULES` in `cli.py` so `doctor` reports them.
- Add a CI smoke test: `python -m graphmatrix --help` and
  `python -m graphmatrix doctor` in a job that installs only
  `pip install -e .` (no extras), then a GUI import smoke test
  (`python -c "import graphmatrix.app"` with `QT_QPA_PLATFORM=offscreen`).

**Verify.** Create a venv, `pip install -e .`, run `graphmatrix --help` and
`graphmatrix doctor`; both must work with nothing else installed.

---

### F-02 · Dropping a project file discards unsaved work · P0

**Observed.** `MainWindow.dropEvent` (`ui/main_window.py:1021`) calls
`_open_project_path` directly. `File → Open` and `Open Recent` call
`_confirm_discard()` first; drag-and-drop does not. Reproduced: edit the project,
drop another `.rsproj`, and the dirty project is replaced with no dialog.

**Impact.** Silent data loss through a gesture the README advertises
("Drag and drop… a `.rsproj` onto the window").

**Fix.** In `dropEvent`, run `_confirm_discard()` before opening the first
project; if the user cancels, still import any data files that were dropped
(or ignore the whole drop — pick one and document it). Reuse the same guard for
anything else that calls `_open_project_path`.

**Verify.** Dirty a project, drop another project file, choose Cancel: the
original project and `*` title marker must remain. Add a headless test that
constructs a `QDropEvent` (as this review did).

---

### F-03 · Renaming or deleting a column silently empties its graphs · P0/P1

**Observed.** `RenameCommand` (`core/commands.py:386`) only changes
`column.name`. It does not rewrite `PlotSpec.x/y/yerr/z` anywhere. Deleting a
column (`RemoveColumnCommand`) does not check graphs either. `MainWindow` guards
name uniqueness but `_rename_command` still returns the plain `RenameCommand` for
columns (`main_window.py:1244`), and the grid header path
(`ui/worksheet_view.py:576`) bypasses uniqueness entirely.

Reproduced: plot `Y1`, rename it to `Signal` → `resolve_layer()` returns no
series, the canvas goes blank, while the Plots list still shows
`Layer 1 - Y1 vs X1`, Properties says `Plots 1`, and the status bar says
`1 plot(s)`. No message. Deleting the column is the same.

**Impact.** The app's core promise is live-linked graphs. A rename — the most
common tidying operation — quietly destroys the figure. Undo recovers it, but
nothing tells the user what happened.

**Fix.**
- Make `RenameCommand` (or a new `RenameColumnCommand`) remap every
  `PlotSpec` field that equals the old column name **for that sheet**, analogous
  to `Project.remap_sources`. It must be undoable and cover `x`, `y`, `yerr`,
  `z`.
- Route the grid header rename through the same validation as
  `MainWindow._rename_available` (no duplicate names), or move that check into a
  shared helper used by both.
- When a plot's source no longer resolves, show an inline warning in the panel
  (“Source Book1/Sheet1/Y1 not found”) instead of an empty frame, and mark the
  plot row with a warning icon.
- For delete, prompt if graphs use the column: “Y1 is used by 2 plots. Delete
  anyway?” with the graph names listed.

**Verify.** Rename a plotted column; the curve must follow the new name, the
Plots list must update, and Ctrl+Z must restore both. Deleting a used column
must warn.

---

### F-04 · Text in a numeric cell raises an uncaught exception; UI and model diverge · P0

**Observed.** `WorksheetView._on_item_changed` (`ui/worksheet_view.py:355`)
parses the edit; on failure it passes the **string** to
`SetCellValueCommand`. `Column.set` then does
`self._data[row] = value` and numpy raises
`ValueError: could not convert string to float`. The traceback goes to stderr
(invisible in a windowed app), the table keeps showing `oops`, and the model
still holds the old number. The user sees an accepted edit that silently did
nothing and reappears wrong on the next refresh.

**Impact.** Every mistyped cell. It also breaks a stated feature: numeric cells
must not become text.

**Fix.**
- Validate in `_on_item_changed` before pushing the command: for numeric column
  types, reject non-numeric text with an inline cue (red cell + status-bar
  message + revert the editor text) and keep the cursor in the cell. Allow
  empty → NaN.
- Alternatively make `Column.set` raise a domain error that the view catches and
  displays; never let a value silently change the column dtype.
- Add a test that types `"abc"`, `"1e3"`, `""`, `"nan"` into a float column and
  asserts the resulting values, the cell text, and that a message is shown.

**Verify.** With a float column, type `abc` + Enter: value unchanged, cell text
reverts, a message appears, no traceback.

---

### F-05 · Analysis dialogs crash with uncaught exceptions · P0/P1

**Observed.** `_run_dialog` (`ui/main_window.py:1585`) calls `dialog.run()` with
no `try/except`. Reproduced:
- `FitDialog` with an empty project → `AttributeError: 'NoneType' object has no
  attribute 'column'`.
- A typo in “Fit region: X from” (`abc`) → `ValueError: could not convert string
  to float: 'abc'`, no message, no result.
- `DescriptiveDialog` after all workbooks were deleted → `AttributeError:
  'NoneType' object has no attribute 'columns'`.
- With no workbooks at all, `_action_fit` is **enabled** and does nothing at all
  (`if self.project.workbooks:` with no else); the user sees a menu item that
  silently does nothing.

**Impact.** A single typo loses the analysis and looks like a crash. New users
with no data can hit dead menu items.

**Fix.**
- Wrap `dialog.run()` in the shared exception guard described in §4, showing a
  readable message (`this value must be a number`, `choose an X column first`)
  with a **Copy details** button.
- Validate fields at dialog level: numeric line edits get a `QValidator`;
  OK is disabled while required columns/ranges are missing, with an inline hint
  (the Add Plot dialog already does hints well — reuse that pattern).
- Eagerly disable Analyze actions when `not project.workbooks` (or when the
  chosen sheet has no numeric columns) and set a tooltip explaining why.
- Add a `try/except` around `_TwoColumnDialog._refresh_columns` for `sheet is
  None`.

**Verify.** Run each Analyze dialog against (a) an empty project, (b) a
zero-column sheet, (c) a bad range. Each must show a guided message and leave
the dialog usable.

---

### F-06 · Project save is not atomic · P0

**Observed.** `Project.save` (`core/model/project.py:217`) opens the target path
with `zipfile.ZipFile(path, "w")` and writes the manifest and arrays into it
directly. A crash, full disk or kill during the write leaves a truncated zip,
and the previous good file is gone.

**Impact.** A power cut during Ctrl+S destroys the project. There is also no
`.bak`, no autosave, and no crash recovery.

**Fix.**
- Write to `path.with_suffix(path.suffix + ".tmp")` in the same directory,
  `flush()`/`fsync`, then `os.replace(tmp, path)`. Keep one previous generation
  as `path + ".bak"` (or a timestamped overflow folder).
- On open, if the zip fails, look for the `.bak` and offer “Recover the previous
  version”.
- Add an autosave-to-recovery-file timer (e.g. every 2 min when dirty) and a
  “Recover unsaved work?” prompt on next launch.
- Show a save-in-progress cursor for large projects.

**Verify.** Kill the process mid-save (or inject a write failure); the original
file must still open. Test in `test_project_io.py`.

---

### F-07 · Switching to a 3D plot crashes · P0

**Observed.** `GraphView._ensure_backend` (`ui/graph_view.py:1022`) calls
`self.splitter.indexOf(...)`, `replaceWidget`, and `setStretchFactor`, but
`GraphView` never creates a `splitter` (the sidebar moved to the dock). Any
change that actually swaps the canvas (2D → PyVista) raises
`AttributeError: 'GraphView' object has no attribute 'splitter'`.

**Impact.** The README's 3D scatter/surface feature cannot work. On machines
without OpenGL it degrades to a matplotlib canvas, but the swap path itself is
broken.

**Fix.** Replace the splitter logic with the actual layout the view owns:
remove the old canvas widget from its `QVBoxLayout`, add the new one at the same
index, and delete the old canvas. Add a test that changes a plot style to
`3d scatter` and asserts the canvas type changed and no exception was raised
(skip when pyvista/OpenGL is unavailable). Consider a friendlier fallback: if
pyvista is unavailable, show “3D needs the plot3d extra” inline instead of a
silently degraded backend.

---

## 2. Data safety and correctness (P1)

### F-08 · Future project versions open silently · P1

`Project.from_dict` (`core/model/project.py:205`) reads `format` but ignores
`version`. A file written by a newer GraphMatrix (version 99) opened without
complaint in this review, and Ctrl+S would then rewrite it in the old schema.
**Fix:** refuse `version > FORMAT_VERSION` with a clear message (“This project
was made with a newer GraphMatrix; upgrade to open it”), keep `version <
FORMAT_VERSION` migration explicit, and test both directions.

### F-09 · Deleting used data is unguarded · P1

`_action_delete_object` (`main_window.py:1044`) removes a Workbook, Worksheet or
Column immediately. Graphs that reference it are left pointing at nothing, with
the silent-empty-canvas behaviour from F-03. **Fix:** compute dependents before
deleting (`graphs`, `plots` counts) and show a confirmation that names them;
offer “Delete data and remove affected plots” vs Cancel. Undo must restore both
the data and the plots.

### F-10 · Large data freezes the UI and breaks editing · P1

Measured in the real window:

| Operation | 5k rows | 20k rows | 100k rows |
|---|---|---|---|
| Import (blocking) | 0.41 s | 1.81 s | 10.5 s |
| Add graph (blocking) | 1.47 s | 2.34 s | 13.8 s |
| One cell edit (full refresh) | — | 0.95 s | — |

Root causes:
- `_on_stack_changed` (`main_window.py:1297`) calls
  `project_panel.set_project()`, `_refresh_open_views()` (which calls
  `WorksheetView.populate()` — rebuilding every `QTableWidgetItem` — and
  `GraphView.refresh()`) on **every command**, i.e. every committed cell edit.
- `populate()` (`worksheet_view.py:138`) builds all cells item-by-item and calls
  `resizeColumnsToContents()` over the whole table.
- Import and graph creation run on the GUI thread with no progress or cancel.

Also observed: after a cell edit the current cell becomes `(-1, -1)` and the row
selection is cleared, because `populate()` restores only scroll offsets. That is
a workflow-killer for typing a column of values.

**Fix.**
- Replace `QTableWidget` population with a `QAbstractTableModel` (or at minimum
  update only the edited row/cells instead of rebuilding).
- Do not repopulate every open view on every command: let the model emit
  `dataChanged` for the affected range; graphs re-render only when their inputs
  change.
- Restore current cell + selection + focus in `populate()` as a stop-gap.
- Run import and first render in a worker with a `QProgressDialog` and Cancel;
  show “N rows imported” when done.
- Consider exposing the existing **pyqtgraph** backend in Preferences for heavy
  series (it is implemented but unreachable from the UI — see F-25).

**Verify.** 100k-row import must keep the window responsive and finish with a
progress indicator; typing 10 values in a column must keep the cursor moving
down the column.

### F-28 · Duplicate column names are possible · P1

Grid header → Rename Column (`worksheet_view.py:576`) pushes `RenameCommand`
without the uniqueness check that the tree/F2 path uses. Reproduced:
`['X1','X1']`; `sheet.column('X1')` then returns the first, so plots and
analysis silently use the wrong data. **Fix:** move
`MainWindow._rename_available` into a shared validator and use it from both
paths; make `Worksheet.column()` deterministic only if duplicates are impossible.

### F-29 · Formula columns are one-shot and unrecorded · P2

`Set Formula…` evaluates the expression and stores plain numbers
(`worksheet_view.py:614`). The formula is not saved on the column, not shown when
reopened, and not recomputed when inputs change — unlike the “formula columns”
users expect from Origin/Excel. The evaluator itself is a well-built sandbox.
**Fix:** store `formula` on `Column`, evaluate on dependency change, show it in
the header/properties, and make it editable. If live formulas are out of scope
for now, label the command “Apply Formula (one-off)” so the mental model is
correct.

---

## 3. UI/UX and information architecture (P1/P2)

### F-11 · The Graph Editor is clipped on normal laptop screens · P1

At 1366×768 the right dock has ~601 px of height but its content needs ~951 px:
`group_plot` gets 219 px while its minimum is 333 px, so form rows overlap and
labels are cut in half (visible in “Color:” and “Line width:”). There is no
`QScrollArea` anywhere in the dock.

**Fix.**
- Wrap the Plot and Axes panels in a `QScrollArea` with
  `setWidgetResizable(True)`.
- Reduce default verbosity: put Reference Lines behind a collapsible section and
  use a compact form layout; keep the readout toggle pinned at the top.
- Set sensible dock minimum sizes and test at 1024×640, 1366×768, 1920×1080.
- Add a screenshot smoke test at 1366×768 that asserts
  `group_plot.height() >= group_plot.minimumSizeHint().height()`.

### F-12 · Toolbar overflow hides core graph tools · P1

At 1366 px the toolbar's size hint is 1477 px. The Graph type combo is the last
fixed widget, and the overflow chevron is a 12 px button at x=1348 that is
visually lost beside it. Fit, Theme and Versions are not visible. At 1024 px the
combo itself disappears.

**Fix.**
- Move **Graph type** into the Graph Editor's Plot/Layout section and the Graph
  menu (it is a graph property, not a global tool). Keep a compact icon+menu in
  the toolbar.
- Group Fit / Export / Theme / Versions into an explicit “Graph tools” button
  with a menu, or make the toolbar responsive: hide labels before hiding whole
  groups.
- Give the toolbar **Fit** button a clear label (“Curve Fit”) so it is not
  mistaken for “Fit Data to Panel”, and keep it in the Graph menu too.
- Add a 1366 px toolbar screenshot test that asserts every primary action is
  visible or reachable through a clearly visible overflow control.

### F-13 · Several save/export paths have no error handling · P1

`Export Worksheet as CSV` (`main_window.py:1837`), `Export Project as Python
Script` (`:1849`) and `Save Recorded Macro` (`:1896`) call `open/write_text`
without `try/except`, unlike graph export and bundle export which show
`QMessageBox.critical`. A read-only folder or a vanished drive produces an
uncaught traceback and no feedback. **Fix:** use one `_save_text/_save_file`
helper that catches `OSError`, reports the path and the OS reason, and offers
“Choose another location”. Also add a shared guard for `Run Script…` (which
currently executes any chosen `.py` file without confirmation).

### F-14 · Imports "succeed" on garbage and mangle encodings · P1

Verified:
- A binary file renamed `.csv` imported as a 2-column sheet of control characters
  with **no warning**.
- An empty `.csv` created an empty workbook and reported “Imported 1 file(s)”.
- A Latin-1 CSV imported with `Temp�rature` because `read_text(...,
  errors="replace")` (`core/io/delimited.py:60`) silently replaces bytes.
- README says Excel `.xls` is supported (README:237); the importer only maps
  `.xlsx/.xlsm`, so `.xls` falls back to the text reader and produces garbage.
- Header inference (`core/io/_types.py:36`) knows only a handful of names, so
  `YErr`, `Z`, `XErr`, `Label` columns all become plain Y.

**Fix.**
- Add an import preview dialog (see F-20) with encoding, delimiter, header row,
  skip-rows and column-type columns; remember the chosen profile per source.
- Detect non-text content and empty files before importing; warn with the reason
  instead of adding garbage.
- Read with `encoding="utf-8-sig"` then fall back to a user-selectable encoding;
  never silently replace.
- Map header suffixes (`YErr`, `XErr`, `Z`, `Label`, `Date`, `(units)`, `[nm]`)
  to `ColumnType`.
- Either implement `.xls` (e.g. via `xlrd`) or remove it from the README and the
  file filter.
- Report skipped files from batch/drag-drop with a summary dialog, not a 6 s
  status message that is immediately overwritten (F-16).

### F-15 · Delete is hidden and keyboard-unreachable · P1

The only path is right-click → Delete. `Edit` has Undo/Redo/Rename but no
Delete; pressing `Del` on a tree item or plot does nothing (no `Key_Delete`
handler anywhere). For a core operation, this is too hidden. **Fix:** add
`edit.delete` (“Delete Selected Object”, `Del`) to Edit and the tree/plot
context menus, route it through `_action_delete_object`, and add Delete to the
shortcut dialog. Same for `F2` rename in the plot list.

### F-16 · Stale counts and vanishing batch errors · P1

- `_update_status_info` runs on tab change only. After removing a plot the
  status bar still said `1 plot(s)` while Properties correctly said `0`.
- `Export All Graphs` writes per-graph failures with `showMessage(…, 6000)` and
  then immediately overwrites them with the summary; the same happens to batch
  import skips. A user cannot tell that one file failed.
- `_action_export_all_graphs` also overwrites existing files in the target
  folder without asking.

**Fix.** Update the status info from the same signal that updates Properties and
the tree (or have it read from the active view on demand). Collect failures and
show one summary dialog with a details list; offer “Open output folder”. Ask
before overwriting an existing export, or use a numbered suffix.

### F-17 · Selecting a graph in the tree opens a tab · P1

`_on_tree_selection` (`main_window.py:2147`) calls `_open_graph_tab` on selection,
not activation. Reproduced: after closing all graph tabs, selecting the four graph
nodes in the tree one after another opened three new tabs. That is non-standard
(single click = select) and turns tree browsing into tab spam. **Fix:** open on
double-click / Enter (`object_activated` already exists); on single selection only
update Properties and the preview. If instant preview is desired, reuse one
“preview” tab or only activate already-open tabs.

### F-19 · Layout templates don't create a layout · P1/P2

Switching a graph to **Grid** keeps `layout_rows=1, layout_cols=1`
(`Graph.sync_layout`, `graph.py:411`), so the figure looks exactly like Simple;
switching to **Stack** with one layer also looks Simple. Creating a Stack or
X-Twin graph from the tree *does* add a second panel, so the two entry points
disagree (a newly created Grid still starts 1×1). Likewise “Add Layer” on a
Simple graph adds an invisible layer (the plot list doesn't even show it) with
no feedback.

**Fix.**
- When switching to Grid from a graph that would be 1×1, default to 2×2 (and say
  so in the status bar); let undo restore the old grid. For Stack/X-Twin, mirror
  the creation path and add a second panel if there is only one layer, or
  explicitly tell the user what to do with a clickable hint.
- Make “Add Layer” switch to (or offer) a layout that can show the layer, or
  disable it with a tooltip when the current type has only one panel.
- Show the layer count and a layer list (see F-22).

### F-20 · Import has no preview or options · P1 (product)

Scientific CSVs rarely match the heuristics. Today the delimiter/header are
guessed silently and there is no way to override them, choose a sheet from a
multi-sheet workbook, skip instrument preamble rows, set the X column, or map
units. Add an import wizard with a table preview (first 50 rows), detected
settings shown as editable controls, column-type selectors, and “Remember these
settings for this file pattern”. This is also the natural place to fix F-14.

### F-21 · Add Plot is one series at a time · P1 (product)

`AddPlotDialog` (`ui/plot_dialogs.py:36`) accepts one X/Y pair. Plotting 10 Y
columns means 10 dialogs. Add:
- a multi-select Y list (one series per Y, shared X),
- an optional “plot all Y columns of this sheet” shortcut on the sheet/column
  context menu,
- a small preview of the first series and its style,
- disable OK when the sheet has no X/Y (currently OK closes with empty combos and
  the caller silently does nothing).

### F-22 · Graph Editor is a flat list with no layer management · P2

`Plots` is a flat `QListWidget`; layers only appear as a prefix. There is no way
to:
- delete a layer (the core has `RemoveLayerCommand`; the UI never exposes it),
- rename a layer,
- reorder plots or layers,
- toggle layer visibility,
- restyle several series at once.

Add a two-level list (Layers → Plots) with Add/Remove/Duplicate and
multi-selection for shared style edits. This is the single biggest gap versus
Origin's Plot Details dialog.

### F-23 · Legend and figure options are thin · P2

Only “Show/Hide” legend exists. Missing: legend position (right/top/bottom/
inside), frame, column count, custom legend order, and per-series legend text
(the LineEdit exists but no bulk edit). Axis options lack tick count, label
rotation, axis break, and “offset axes”. None of these block a first release,
but they are what makes a figure publication-ready without a trip to matplotlib.

### F-24 · Empty and missing states are silent · P2

- A graph with zero plots shows a blank 0–1 grid with no “Drag a column here or
  press Add Plot” hint.
- Adding a layer to Simple shows nothing.
- A plot whose source disappeared shows an empty frame (F-03).
- Closing every graph tab leaves the Graph Editor dock visible and empty; it
  should hide or show its placeholder text.
**Fix:** give the canvas an empty-state overlay (text + two buttons: Add Plot,
Import Data) and use the existing placeholder labels in the dock.

### F-25 · Preferences are too sparse for a desktop app · P2

`PreferencesDialog` has 7 real settings; several are expected on day one:
- renderer (matplotlib / pyqtgraph; the latter exists and is unreachable),
- autosave interval and recovery folder,
- default graph type, plot style, plot theme and journal preset,
- default column decimals (exists) and default column type,
- show/hide welcome page and “reopen last project”,
- recent list size,
- undo depth,
- warn before deleting data used by graphs.

The Appearance tab is almost empty (one combo); consider placing “Dock layout”
reset there once layout persistence exists (F-26).

### F-26 · Window/dock layout is not persisted · P2

No `saveGeometry`/`saveState`/`restoreState` anywhere; only theme, preferences
and recents are stored in QSettings. Every launch starts at 1440×900 with the
default dock arrangement, and the project tree re-expands everything on every
rebuild (`project_panel.refresh` sets all nodes expanded), so a user's collapsed
folders pop open after each edit. **Fix:** persist geometry, dock state and tree
expansion state; add `View → Reset Layout`.

### F-27 · Some actions are enabled when they cannot work · P2

- All Analyze actions and the toolbar Fit/Export icons are enabled on the
  welcome page with no data.
- `Graph → Graph Type` is enabled with no graph (it then only prints a status
  message).
- “Add Plot” is enabled when the project has no columns.
- “Remove” in the plot list is enabled with no selection (clicking does nothing).
- The command palette lists every action, and Enter on a disabled one silently
  does nothing.

**Fix:** centralize `update_availability()` on tab/selection/command changes;
disable and set a `toolTip` explaining the requirement (“Open a graph first”,
“Needs an X and a Y column”). In the palette, show disabled entries greyed with
the reason, or filter them out by default with a “show unavailable” toggle.
This also removes most of the repetitive “No graph” modal dialogs in
`main_window.py` (lines ~1424–1549).

---

## 4. Error handling: a single policy, applied everywhere

Today the app has three styles: good modal messages (graph export, project
open/save), silent no-ops (many graph actions), and raw tracebacks (cell edits,
analysis dialogs, text exports). Recommend one policy:

1. **One guard helper** for slots:
   `_guard(what, fn)` logs with `log.exception`, shows a `QMessageBox` with the
   human sentence, the exception type/message, the path if relevant, and two
   buttons: **Copy details** (exception + log path) and **Open log folder**.
   Never let a slot exception reach Qt's default handler.
2. **Domain errors are expected; format them.** `Project.open` should translate
   `BadZipFile` → “This is not a GraphMatrix project”, `KeyError` for a missing
   array → “The project is damaged (missing data block 3)”, etc.
3. **Missing optional deps are not errors**: detect `h5py`, `pyvista`, `fastmcp`
   and show “Install graphmatrix[hdf5]” inline instead of
   `No module named 'h5py'`.
4. **Never silently accept invalid input.** Validate at the widget (cell,
   dialog field) and keep the user's cursor where they were.
5. **Batch operations report once, with failures enumerated**, not via a
   transient status message that gets overwritten.

Error-path matrix (current → desired):

| Action | Current | Desired |
|---|---|---|
| Import missing file | good critical dialog | keep |
| Import binary/empty file | **silently creates garbage/empty sheet** | reject with preview + reason |
| Import Latin-1 CSV | **mojibake, no notice** | encoding chooser / detection + notice |
| Open corrupt project | `Could not open project: File is not a zip file` | plain-language + “try .bak / choose another” |
| Save to unwritable path | good critical dialog | keep; make atomic (F-06) |
| Export CSV/script/macro | **uncaught traceback** | guarded dialog with path |
| Cell text into numeric | **uncaught traceback, model/UI diverge** | inline validation |
| Formula error | good warning dialog | keep; add function help |
| Analyze with no data | **enabled + silent / AttributeError** | disabled with reason; guarded |
| Bad fit range | **uncaught ValueError** | field validation |
| Delete column used by graphs | **no warning, graphs blank** | dependency prompt + relink |
| Drop project over dirty project | **silent data loss** | Save/Discard/Cancel prompt |
| Switch to 3D | **AttributeError** | fallback message or fix |
| 100k-row import | **10 s frozen window** | progress + cancel |

Also add `sys.excepthook` (and `threading.excepthook`) during `configure()`:
log the traceback, show a single “Unexpected error” dialog with the log path, and
never lose the user's unsaved project silently. Currently there is no global
handler.

---

## 5. Accessibility and platform polish (P2)

- **No menu mnemonics.** Every menu and action label is plain text (`menus.py`),
  so `Alt+F` does not open File on Windows/Linux. Add `&` markers to menu names
  and to common actions (or use `QAction.setShortcut` plus accessible names).
- **No accessible names.** `accessibleName()` is empty on the project tree,
  properties table, tab widget and graph type combo. Screen readers announce
  nothing useful. Add names/descriptions to the primary widgets and give the
  canvas an accessible description of the active graph.
- **Contrast.** Accent-filled controls use white text at 3.0–3.2:1
  (`classic-dark`, `modern-dark`), below WCAG AA 4.5:1 for normal text. The
  “Readout” toggle and primary dialog buttons are affected. Darken the accent
  or use dark text on the accent.
- **Touch targets.** The toolbar overflow chevron is 12 px wide; the worksheet
  “+” button is 20×20. Increase to at least 24×24 logical pixels.
- **Keyboard-only graph work.** Zoom in/out/fit are reachable, but adding a
  plot, selecting a series, or moving between panels is mouse-only. Add
  shortcuts for Add Plot, Add Layer, and panel cycling, and show them in the
  shortcuts dialog.
- **Shortcuts dialog** says “Every command GraphMatrix offers” but only shows the
  24 commands that have a key. 63 of 87 actions have none. Either reword it
  (“Commands with shortcuts”) or list every command, with a blank shortcut
  column and a “Set shortcut…” action (Qt supports editable shortcuts).
- **About is stale**: says “Milestones M1–M6” while the README's status goes up
  to M11 (`main_window.py:1943`). Add version, commit, Python/Qt versions, log
  path, docs link, and “Open log folder”. There is no in-app user guide; `F1`
  opens shortcuts, not `docs/USAGE.md`. Add `Help → User Guide` (open the local
  file or a browser page) and `Help → Report a Problem` (prefilled issue text
  with versions and log path).

---

## 6. Performance and scale (P1)

Measured on this machine (offscreen, single thread):

| Scenario | Time |
|---|---|
| CSV parse, 300k rows (core only) | 1.33 s |
| Import through the GUI, 100k rows | 10.5 s (window frozen) |
| Add graph for 100k rows | 13.8 s (window frozen) |
| One committed cell edit, 20k-row sheet | 0.95 s |
| `plot_panel` size hint vs available height (1366×768) | 951 px vs 601 px |

Recommendations:
- Model/view for the worksheet (F-10); no `resizeColumnsToContents()` on every
  edit.
- Do not rebuild all views on every command; subscribe each view to the specific
  changes it needs.
- Async import/export with progress and cancel.
- Downsample only once per series and cache; make the pyqtgraph backend
  selectable for large data.
- Add a benchmark test (e.g. 100k-row import under N seconds with the event loop
  yielding) so regressions are visible.

---

## 7. Backlog of changes worth doing next

Ordered by user value per unit of work.

**Small (hours)**

1. Add `Del` to delete the selected tree object/plot; add Delete to Edit menu.
2. Add menu mnemonics and accessible names.
3. Persist window geometry, dock state and tree expansion; add Reset Layout.
4. Fix `_set_decimal` default (`column.decimal or 6` turns 0 into 6).
5. Update the About text and link the log file.
6. Add “Copy figure to clipboard” (PNG via the existing exporter) and a
   “Slides (1920 px PNG)” preset.
7. Hide the Graph Editor when the last graph tab closes.
8. Show “N plots” in the status bar from live state (F-16).
9. Add an empty-state overlay on blank graphs.
10. Fix the shortcuts dialog wording and add missing shortcuts to the palette.

**Medium (days)**

11. Import preview + encoding/header/skip-rows/type mapping and `.xls` decision.
12. Dependency-aware rename/delete with relink and a broken-source indicator.
13. Atomic save + rotating backup + autosave + crash recovery.
14. Worksheet model/view rewrite and incremental refresh; keep cursor/selection.
15. Graph Editor scroll area + collapsible groups; layout tests at 1366×768.
16. Multi-Y add-plot, multi-select restyle, layer manager (add/remove/reorder/
    rename/visibility).
17. Analysis dialog validation + guarded execution + disabled-with-reason
    actions.
18. Preferences expansion (renderer, autosave, defaults, reset layout).
19. Persist provenance in the project (currently only in the exported bundle) and
    show it as a dockable, searchable panel.

**Large (worth planning)**

20. Live formula columns (stored expression, dependency graph, recalculation).
21. Worksheet sort/filter/find-replace and selection statistics in the status
    bar.
22. Publication options: legend placement, axis breaks, tick control, figure
    templates and a real “Plot Details” dialog.
23. A proper onboarding path: sample project gallery, guided tour, in-app guide.
24. Project/workspace folders (graphs grouped like Origin), multiple projects per
    window, and a start centre with thumbnails.

---

## 8. Regression tests to add (each bug above deserves one)

- `test_cli_imports_without_optional_deps`: import `graphmatrix.cli` with only
  declared deps; run `--help`.
- `test_drop_project_confirms_discard`: synthesize a `QDropEvent`.
- `test_rename_column_relinks_plots`: rename and assert series still resolve.
- `test_cell_text_rejected_in_numeric_column`: no traceback, value unchanged,
  cell text reverted.
- `test_analysis_dialog_bad_range_shows_message`.
- `test_project_save_is_atomic`: inject a failure and assert the old file opens.
- `test_newer_format_version_is_refused`.
- `test_graph_editor_fits_at_1366x768`: heights ≥ minimum hints.
- `test_toolbar_primary_actions_visible_at_1366`.
- `test_import_rejects_binary_and_empty_files`.
- `test_delete_used_column_warns`.
- `test_3d_style_switch_does_not_raise` (skip without pyvista).
- `test_status_counts_update_after_plot_removal`.
- `test_tree_selection_does_not_open_tabs`.

---

## 9. Limits of this review

- Everything was driven under `QT_QPA_PLATFORM=offscreen`. Widget geometry,
  Qt style and screenshots match the real app closely, but native window-manager
  behaviour, HiDPI scaling and macOS/Windows font metrics were not exercised.
- 3D was tested only far enough to hit the backend-swap error; no real OpenGL
  scene was rendered.
- The MCP server, the agent skill and the live IPC bridge were inspected and
  their permissions/tests verified, but not driven end-to-end by an external
  agent in this pass.
- Analysis maths, export pixel fidelity and the digitizer were sampled, not
  audited numerically.
- Timings are single-run on this machine; they show the scaling problem, not a
  precise benchmark.

---

## Appendix — original notes (preserved verbatim)

> - Ui for different types of Graphs. Like There is no options to select, simple stack 2y x-twin etc anywhere.
> - NO option to delete graphs with right click on graph in tree.
> - We should update tree with options to add things from there it self.
> - According to the graph type it should show the properties we can change in the graph.
>   - If it is a grid gaps should be one of options.
>   - If it is a x-twin stack y-delta should be in optins etc.
