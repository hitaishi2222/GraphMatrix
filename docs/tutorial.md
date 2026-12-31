# Five-minute tutorial: import → plot → fit → export

This tutorial uses only the native GraphMatrix window (`graphmatrix-gpui`); no
terminal is required after installation.

1. **Install and launch.** Install GraphMatrix from the release installer for
   your OS (or run `./scripts/bootstrap.sh` from a checkout), then launch
   **GraphMatrix**. On first launch the empty project shows the welcome page
   with **Import Data…**, **Add Sample Data**, **Add Graph**, **Open Project…**,
   and **Command Palette…**.
2. **Get data.** Choose **Add Sample Data** for an immediate guided example, or
   **Import Data…** and select a CSV/TSV/XLSX/Parquet file (or an Origin
   `.opj`/`.opju` project). The preview shows columns and rows before the
   import lands in a worksheet. GraphMatrix starts with `Book1/Sheet1`.
3. **Inspect and edit.** In **Worksheet**, click a cell and type a value or
   press F2/Enter. Use the formula bar for `=X*2`-style expressions, or the
   column inspector to set role (`X`, `Y`, `YErr`, …), units, comments and
   decimals. `Ctrl+Z` undoes every edit.
4. **Plot.** Select the X/Y columns and choose **Plot selected columns**, or use
   **Graph → Add graph** then **Add plot** in the Properties inspector. Pick a
   template (Simple, Stack, Double Y, X-Twin, Grid) and a plot style; edit
   titles, axis labels, legend and colours in **Figure**.
5. **Analyze.** Open **Analysis**, choose **Linear regression** (or Nonlinear
   least squares / Peak analysis), select the sheet and X/Y columns, and choose
   **Run analysis**. Results appear as a table, summary tiles and a preview;
   **Add as columns**, **Plot**, **Annotate** and **Export table** act on the
   active result. Long analyses show progress and can be cancelled with Escape.
6. **Save and export.** Press `Ctrl+S` to save the `.rsproj` project (GraphMatrix
   keeps a `.bak`). Press `Ctrl+E` to export the active figure as PNG/SVG/JPEG/
   TIFF directly, or PDF/EPS when `rsvg-convert` is available. **File → Export
   all** exports every graph; **File → Export script** writes a runnable Python
   reproduction script.
7. **Explore further.** **Explorer** shows the workbook/sheet/graph tree and
   recent projects; **Console** runs Python against `api` (start with
   `api.describe_project()`); **Timeline** shows undoable history and named
   versions. **Help → Docs** opens the full guide.
