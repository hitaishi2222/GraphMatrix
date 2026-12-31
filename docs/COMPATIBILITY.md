# Project compatibility and upgrade policy

GraphMatrix stores projects in the versioned `.rsproj` archive format
(`format: graphmatrix-project`). The current write version is **3**; this build
reads format versions **1, 2, and 3** through explicit migrations in
`graphmatrix.core.model.migrations`.

## Upgrade and downgrade

- **Upgrade:** opening a v1/v2 project migrates it in memory and saving writes
  format v3. Keep the `.rsproj` source file until you have verified the upgraded
  copy; GraphMatrix also keeps a `.bak` of the previous file on every save.
- **Downgrade:** older 0.0.x builds refuse format v3 projects if their reader is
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
| GraphMatrix `.rsproj` v1 | Yes | via migration to v3 | no named versions |
| GraphMatrix `.rsproj` v2 | Yes | via migration to v3 | explicit binary `.npy` arrays |
| GraphMatrix `.rsproj` v3 | Yes | Yes | named versions |
| Origin `.opj` / `.opju` | Yes | GraphMatrix round-trip only | exporter covers workbooks, sheets, columns, values, units/comments/designations, graph windows/layers/plots/styles; unsupported Origin-only features are omitted. **Not validated with OriginPro** — `.opju` uses classic record framing with a `CPYUA...#` header rather than Origin's compressed token/LZ4 OPJU framing; use CSV/XLSX for exchange with OriginPro until a real OPJU writer is validated. |
| CSV/TSV/TXT/DAT | Yes | `.csv` | delimited text |
| XLSX/XLSM | Yes | No | `.xls` rejected with save-as guidance |
| Parquet | Yes | No | tabular import |
| HDF5/NetCDF | Yes (`hdf5` extra) | No | dataset import |

Fixtures for every released `.rsproj` format live under
`tests/fixtures/projects/` and are opened, upgraded, saved, and reopened in
`tests/test_compat_010.py`.

## Limits

Project archives are capped at 512 MiB compressed, 16 MiB manifest, 4096
entries, 256 MiB per array entry, and 1 GiB total uncompressed. Array entries
must be 1-D, non-object NumPy arrays. Violations fail with a clear error and
preserve the project that is already open in memory.
