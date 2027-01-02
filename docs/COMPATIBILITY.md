# Project compatibility and upgrade policy

GraphMatrix stores projects in the versioned `.rsproj` archive format
(`format: graphmatrix-project`). The current write version is **4**; this build
reads format versions **1, 2, 3, and 4** through explicit migrations in
`graphmatrix.core.model.migrations`.

## Upgrade and downgrade

- **Upgrade:** opening a v1/v2/v3 project migrates it in memory and saving
  writes format v4. v4 adds persisted recipes/provenance plus additive fields
  for stable row IDs, matrix sheets, date/formula metadata and figure
  composition/insets. Keep the `.rsproj` source file until you have verified
  the upgraded copy; GraphMatrix also keeps a `.bak` on every save.
- **Downgrade:** older 0.x builds refuse format v4 projects if their reader is
  older than the file version. Before downgrading, export the data (CSV/Origin)
  or keep the pre-upgrade `.bak`. The error message names the file version and
  the version the installed build can read.
- **Crash safety:** saves write to a temporary file in the same directory,
  fsync the file and directory, keep the previous copy as `<project>.rsproj.bak`,
  and replace the target atomically. If a save is interrupted, the previous
  project remains intact and orphan temporary files are ignored. Autosave writes
  atomically under the state directory and is cleared after an explicit save.
- **Recovery:** when `project.json` is damaged or missing, **Recover backup**
  opens the `.bak` copy; **Recover autosave** uses the latest autosave even if
  its metadata was interrupted. Recovery always leaves the project dirty so the
  user explicitly saves the recovered state.

## Format support matrix

| Format | Read | Write | Notes |
| --- | --- | --- | --- |
| GraphMatrix `.rsproj` v1 | Yes | via migration to v4 | no named versions |
| GraphMatrix `.rsproj` v2 | Yes | via migration to v4 | explicit binary `.npy` arrays |
| GraphMatrix `.rsproj` v3 | Yes | via migration to v4 | named versions |
| GraphMatrix `.rsproj` v4 | Yes | Yes | recipes/provenance, stable row IDs, matrix sheets, date/formula metadata, composition/insets |
| Origin `.opj` / `.opju` | Yes | GraphMatrix round-trip only | exporter covers workbooks, sheets, columns, values, units/comments/designations, graph windows/layers/plots/styles; unsupported Origin-only features are omitted. **Not validated with OriginPro** — `.opju` uses classic record framing with a `CPYUA...#` header rather than Origin's compressed token/LZ4 OPJU framing; use CSV/XLSX for exchange with OriginPro until a real OPJU writer is validated. |
| CSV/TSV/TXT/DAT | Yes | `.csv` | delimited text |
| XLSX/XLSM | Yes | No | `.xls` rejected with save-as guidance |
| Parquet | Yes | No | tabular import |
| HDF5/NetCDF (`.nc`, `.nc4`) | Yes (`xarray` extra optional; h5py/scipy fallback) | No | matrix/raster or long-table import with metadata/mask |

Fixtures for every released `.rsproj` format live under
`tests/fixtures/projects/` and are opened, upgraded, saved, and reopened in
`tests/test_compat_010.py`.

## Limits

Project archives are capped at 512 MiB compressed, 16 MiB manifest, 4096
entries, 256 MiB per array entry, and 1 GiB total uncompressed. Column array
entries must be 1-D and matrix entries 1-D/2-D, all non-object NumPy arrays.
Matrix imports also enforce a 20,000,000-cell memory limit. Violations fail with
a clear error and preserve the project that is already open in memory.
