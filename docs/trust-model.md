# Trust model and capability boundaries

GraphMatrix is a local, same-user desktop application. This page summarizes the
security boundaries documented in [SECURITY.md](https://github.com/hitaishi2222/GraphMatrix/blob/main/SECURITY.md) and the
capabilities exposed by the sidecar protocol.

## Processes and data

- `graphmatrix-gpui` (native UI) spawns a same-user Python sidecar
  (`graphmatrix-bridge` or `python -m graphmatrix.bridge`). The sidecar is not
  an OS sandbox; compromise of either process affects the same user account.
- Project files (`.rsproj`), imports (CSV/XLSX/Parquet/HDF5/Origin), templates,
  scripts, and images are untrusted input. Parsers validate structure, enforce
  size/entry limits, and fail with clear errors, but are not hardened against
  every memory/CPU exhaustion attack.
- Sidecar communication uses length-prefixed JSON frames (protocol 1, 64 MiB
  maximum) with protocol handshake, base-revision checks, request IDs, stale
  response rejection, and timeouts.

## Code execution surfaces

| Surface | Authority | Default exposure |
| --- | --- | --- |
| Console / scripts / macros / pipelines | Arbitrary Python as your user | Local UI only; user-invoked |
| MCP `run` / `live_run` | Arbitrary Python in the MCP/sidecar process | Loopback / stdio only |
| Column formulas | Restricted AST + NumPy allow-list, no arbitrary Python | Local project feature |
| Plugins (`graphmatrix.plugins`) | Arbitrary Python trusted code | Explicitly loaded by user/environment |
| Live sidecar IPC | Same-user read/write/UI actions, including `run` | Unix socket mode 0600 on POSIX; token-protected `127.0.0.1` port on Windows; set `GRAPHMATRIX_SIDECAR_IPC=0` to disable |
| MCP HTTP/SSE | Same tools as stdio, no built-in auth/TLS | Binds `127.0.0.1`; remote exposure requires user-provided access control and consent |

## Read-only vs mutating protocol capabilities

`app.capabilities` advertises every method plus `async_methods`,
`mutation_methods`, `error_codes`, and `schema_version`. Mutating methods carry
`base_revision`/`request_id` and are serialized; read-only inspection
(`snapshot.full`, `snapshot.delta`, `worksheet.rows`, `analysis.tools`,
`schemas.get`, `task.status`, `task.list`, …) does not alter project state.
Long-running operations run through the cancellable scheduler and emit
`task.progress` / `task.completed` events. Clients must treat the live endpoint
and MCP server as same-user trust boundaries, not as a way to grant less
privileged access. On Windows the loopback endpoint requires the per-process
token published in `ipc-<pid>.json` under the user's state directory.

## Distribution trust

Release artifacts publish `SHA256SUMS`, a CycloneDX SBOM, third-party notices,
and a compatibility/upgrade note. Unsigned artifacts are explicitly labeled;
verify checksums before installing. Code signing/notarization requires external
certificates and is tracked in the release checklist.
