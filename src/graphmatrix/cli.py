"""Command-line interface for GraphMatrix.

The GUI remains the primary frontend; this CLI exposes a small, scriptable
surface for opening projects, exporting graphs, inspecting them, and checking
the local environment.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path

import click

from graphmatrix import __version__

_REQUIRED_MODULES = [
    ("numpy", "numpy"),
    ("scipy", "scipy"),
    ("matplotlib", "matplotlib"),
    ("lmfit", "lmfit"),
    ("openpyxl", "openpyxl"),
    ("pyarrow", "pyarrow"),
    ("click", "click (command line)"),
    ("yaml", "PyYAML (pipelines)"),
    ("PIL", "Pillow (image digitizing)"),
]

_OPTIONAL_MODULES = [
    ("h5py", "h5py (HDF5 / NetCDF4)"),
    ("xarray", "xarray (NetCDF matrix import extra)"),
    ("fastmcp", "fastmcp (MCP server)"),
    ("mcp", "mcp (MCP SDK)"),
]


def _parse_graph_selection(spec: str | None, total: int) -> list[int]:
    """Parse ``"1,3-5"`` (1-based) into sorted unique 0-based indices."""
    if not spec:
        return list(range(total))
    result: list[int] = []
    cleaned = spec.strip().strip("()").strip("[]")
    for chunk in cleaned.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            left, right = chunk.split("-", 1)
            start = int(left.strip())
            end = int(right.strip())
            if start > end:
                start, end = end, start
            for n in range(start, end + 1):
                result.append(n - 1)
        else:
            result.append(int(chunk) - 1)
    # validate + dedupe, preserving order
    seen: set[int] = set()
    out: list[int] = []
    for idx in result:
        if idx < 0 or idx >= total:
            raise click.ClickException(
                f"graph index {idx + 1} out of range (1..{total})"
            )
        if idx not in seen:
            seen.add(idx)
            out.append(idx)
    return out


def _sanitize(name: str) -> str:
    return (
        "".join(c if c.isalnum() or c in "-_." else "_" for c in name).strip("_")
        or "graph"
    )


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx: click.Context) -> None:
    """GraphMatrix — scientific data analysis and graphing."""
    if ctx.invoked_subcommand is None:
        # Bare `graphmatrix` opens the native Rust GPUI desktop app.
        from graphmatrix.launcher import launch_gpui

        raise SystemExit(launch_gpui([]))


@cli.command("run")
@click.argument("paths", nargs=-1, type=click.Path(exists=True))
@click.option(
    "-g", "--graph", "open_graph", default=None, help="Open a graph tab by name."
)
def run_cmd(paths: tuple[str, ...], open_graph: str | None) -> None:
    """Open project file(s) in the GUI, or run a YAML pipeline headlessly."""
    pipelines = [p for p in paths if str(p).lower().endswith((".yaml", ".yml"))]
    others = [p for p in paths if not str(p).lower().endswith((".yaml", ".yml"))]
    if pipelines:
        from graphmatrix.core.pipelines import run_pipeline

        for p in pipelines:
            run_pipeline(p)
        if others:
            from graphmatrix.launcher import launch_gpui

            raise SystemExit(launch_gpui(list(others)))
        return
    from graphmatrix.launcher import launch_gpui

    raise SystemExit(launch_gpui(list(paths)))


@cli.group("pipeline")
def pipeline_group() -> None:
    """Run reproducible analysis recipes/pipelines headlessly."""


@pipeline_group.command("run")
@click.argument("recipe", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--project",
    "project_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Project file the recipe runs against.",
)
@click.option("--sheet", default="", help="Override recipe source sheet.")
@click.option("--x", "x_column", default="", help="Override X column.")
@click.option("--y", "y_column", default="", help="Override Y column.")
@click.option("--z", "z_column", default="", help="Override Z column.")
@click.option(
    "--apply",
    is_flag=True,
    help="Add result curves as columns and save the project in place.",
)
@click.option("--out", default="", help="Save the project to this path instead.")
@click.option("--json", "json_output", is_flag=True, help="Print a JSON summary.")
def pipeline_run_cmd(
    recipe: str,
    project_path: str,
    sheet: str,
    x_column: str,
    y_column: str,
    z_column: str,
    apply: bool,
    out: str,
    json_output: bool,
) -> None:
    """Run a saved recipe JSON against a project (reproducible analysis)."""
    from graphmatrix.core.model import Project
    from graphmatrix.core.recipes import (
        apply_recipe_result,
        load_recipe_document,
        run_recipe_document,
        validate_recipe,
    )

    project = Project.open(project_path)
    doc = load_recipe_document(recipe)
    if not doc.source and project.workbooks and project.workbooks[0].sheets:
        book = project.workbooks[0]
        doc.source = f"{book.name}/{book.sheets[0].name}"
    if sheet:
        doc.source = sheet
    if x_column:
        doc.x = x_column
    if y_column:
        doc.y = y_column
    if z_column:
        doc.z = z_column
    validation = validate_recipe(project, doc)
    if not validation.get("valid", True):
        raise click.ClickException(
            "recipe validation failed: " + "; ".join(validation.get("errors", []))
        )
    run = run_recipe_document(project, doc)
    if not run.get("ok", False):
        raise click.ClickException(
            f"recipe failed: {run.get('error', 'unknown error')}"
        )
    added: list[str] = []
    if apply:
        added = apply_recipe_result(project, doc, run.get("results") or {})
        target = out or project_path
        project.save(target)
    elif out:
        project.save(out)
    if json_output:
        click.echo(
            json.dumps(
                {
                    "ok": True,
                    "recipe": doc.name,
                    "status": run.get("status", "done"),
                    "steps": len(run.get("steps") or []),
                    "outputs": run.get("outputs") or [],
                    "added_columns": added,
                },
                default=str,
            )
        )
        return
    click.echo(f"recipe: {doc.name}")
    for step in run.get("steps") or []:
        click.echo(f"  [{step.get('state', 'done')}] {step.get('label', '')}")
    for entry in run.get("provenance") or []:
        click.echo(f"provenance: {entry.get('text', '')}")
    if added:
        click.echo(f"added columns: {', '.join(added)}")


@cli.command("export")
@click.argument("project", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "-g", "--graphs", default=None, help="Graph selection, e.g. 1,3-5 or (1,3)."
)
@click.option(
    "--format",
    "fmt",
    default="pdf",
    type=click.Choice(
        [
            "pdf",
            "svg",
            "eps",
            "png",
            "tif",
            "tiff",
            "jpg",
            "jpeg",
            "opj",
            "opju",
        ],
        case_sensitive=False,
    ),
)
@click.option(
    "--out",
    "out_dir",
    default=None,
    help="Output directory (default: <project>_export).",
)
@click.option("--dpi", default=300, type=int)
@click.option("--width", default=100.0, type=float, help="Figure width in mm.")
@click.option("--height", default=75.0, type=float, help="Figure height in mm.")
@click.option("--transparent", is_flag=True, help="Transparent background.")
@click.option(
    "--white",
    "white_background",
    is_flag=True,
    help="Draw on white paper with black ink (print-safe), whatever the app theme is.",
)
@click.option(
    "--json", "json_output", is_flag=True, help="Print exported file paths as JSON."
)
def export_cmd(
    project,
    graphs,
    fmt,
    out_dir,
    dpi,
    width,
    height,
    transparent,
    white_background,
    json_output,
) -> None:
    """Export graphs from a project file."""
    from graphmatrix.core.io.export import export_graph
    from graphmatrix.core.model import Project

    proj = Project.open(project)
    if fmt.lower() in ("opj", "opju"):
        from graphmatrix.core.io.origin_io import write_origin

        out_path = (
            Path(out_dir) if out_dir is not None else Path(project).with_suffix("")
        )
        target = (
            out_path
            if out_path.suffix.lower() == f".{fmt.lower()}"
            else out_path / f"{_sanitize(Path(project).stem)}.{fmt.lower()}"
        )
        write_origin(proj, target)
        if json_output:
            click.echo(json.dumps({"files": [str(target)]}, separators=(",", ":")))
        else:
            click.echo(f"exported: {target}")
        return
    if not proj.graphs:
        raise click.ClickException("project has no graphs")

    indices = _parse_graph_selection(graphs, len(proj.graphs))
    if out_dir is None:
        out_dir = Path(project).with_suffix("").name + "_export"
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    from graphmatrix.core.io.gpui_headless import try_export_graph_native

    files: list[str] = []
    for idx in indices:
        graph = proj.graphs[idx]
        target = out_path / f"{_sanitize(graph.name)}.{fmt.lower()}"
        if not try_export_graph_native(
            graph,
            proj,
            target,
            width_mm=width,
            height_mm=height,
            dpi=dpi,
            transparent=transparent,
            white_background=white_background,
        ):
            export_graph(
                graph,
                proj,
                target,
                width_mm=width,
                height_mm=height,
                dpi=dpi,
                transparent=transparent,
                white_background=white_background,
            )
        if json_output:
            files.append(str(target))
        else:
            click.echo(f"exported: {target}")

    if json_output:
        click.echo(json.dumps({"files": files}, separators=(",", ":")))
    else:
        click.echo(f"done: {len(indices)} graph(s) -> {out_path}")


@cli.command("list")
@click.argument("project", type=click.Path(exists=True, dir_okay=False))
def list_cmd(project: str) -> None:
    """List graphs available in a project file."""
    from graphmatrix.core.model import Project

    proj = Project.open(project)
    if not proj.graphs:
        click.echo("No graphs in project.")
        return
    click.echo(f"{proj.name}: {len(proj.graphs)} graph(s)")
    for i, graph in enumerate(proj.graphs, 1):
        nplots = sum(len(layer.plots) for layer in graph.layers)
        click.echo(
            f"  {i}. {graph.name}  ({len(graph.layers)} layer(s), {nplots} plot(s))"
        )


@cli.command("doctor")
def doctor_cmd() -> None:
    """Check the environment and report missing pieces."""
    ok = True
    click.echo(f"GraphMatrix {__version__}")
    click.echo(f"Python: {sys.version.split()[0]}")
    click.echo("")

    click.echo("Required modules:")
    for mod, label in _REQUIRED_MODULES:
        spec = importlib.util.find_spec(mod)
        if spec is None:
            ok = False
            click.echo(f"  [MISSING] {label}")
        else:
            try:
                m = importlib.import_module(mod)
                ver = getattr(m, "__version__", "")
            except Exception as exc:  # noqa: BLE001
                ok = False
                ver = f"ERROR: {exc}"
            click.echo(f"  [ok]      {label} {ver}".rstrip())

    click.echo("")
    click.echo("Optional modules:")
    for mod, label in _OPTIONAL_MODULES:
        spec = importlib.util.find_spec(mod)
        if spec is None:
            click.echo(f"  [missing] {label} (optional)")
        else:
            try:
                m = importlib.import_module(mod)
                ver = getattr(m, "__version__", "")
            except Exception as exc:  # noqa: BLE001
                ver = f"ERROR: {exc}"
            click.echo(f"  [ok]      {label} {ver}".rstrip())

    from graphmatrix.launcher import find_gpui_binary

    gpui = find_gpui_binary()
    if gpui is None:
        ok = False
        click.echo("  [MISSING] graphmatrix-gpui native UI binary")
    else:
        click.echo(f"  [ok]      native UI: {gpui}")

    click.echo("")
    click.echo("Environment:")
    import os

    for key in (
        "XDG_SESSION_TYPE",
        "WAYLAND_DISPLAY",
        "QT_QPA_PLATFORM",
        "HYPRLAND_INSTANCE_SIGNATURE",
    ):
        click.echo(f"  {key}={os.environ.get(key, '')}")

    # matplotlib backend sanity
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig = plt.figure()
        plt.close(fig)
        click.echo("  matplotlib backend: ok (Agg)")
    except Exception as exc:  # noqa: BLE001
        ok = False
        click.echo(f"  matplotlib backend: ERROR {exc}")

    click.echo("")
    if ok:
        click.echo("All required components are available.")
    else:
        click.echo(
            "Some required components are missing; install the project dependencies."
        )
        raise SystemExit(1)


def main() -> int:
    from graphmatrix.log import configure

    configure()
    try:
        cli()
    except SystemExit as exc:  # click raises SystemExit
        code = exc.code
        return int(code) if isinstance(code, int) else (0 if code is None else 1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
