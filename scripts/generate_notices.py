#!/usr/bin/env python3
"""Generate THIRD_PARTY_NOTICES.md from Python metadata and cargo metadata.

The output lists Python runtime dependencies, Rust crates (including vendored
crates), their declared licenses, and deduplicated license/notice texts found
in installed distribution metadata or crate directories.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _release_common import (  # noqa: E402
    ROOT,
    ReleaseError,
    cargo_metadata,
    normalize_license_expression,
    project_version,
    python_license_expression,
    python_license_files,
    python_runtime_distributions,
    rust_license_files,
    rust_packages,
)


def _read_text(path: Path, limit: int = 400_000) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    if len(data) > limit:
        data = data[:limit] + b"\n[truncated]\n"
    return data.decode("utf-8", errors="replace").strip()


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _project_url(dist: Any) -> str:
    homepage = (dist.metadata.get("Home-page") or "").strip()
    if homepage:
        return homepage
    for entry in dist.metadata.get_all("Project-URL") or []:
        label, sep, url = entry.partition(",")
        if sep and label.strip().lower() in {"homepage", "source", "repository"}:
            return url.strip()
    return ""


def build_notices(root: Path, *, skip_rust: bool = False, offline: bool = False) -> str:
    version = project_version(root)
    lines: list[str] = []
    lines.append(f"# GraphMatrix {version} — Third-Party Notices")
    lines.append("")
    lines.append(
        "GraphMatrix is distributed under the MIT License (see `LICENSE`). "
        "This file lists third-party software included in or required by "
        "GraphMatrix release bundles, together with their licenses."
    )
    lines.append("")
    lines.append(
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"
    )
    lines.append("")
    lines.append("## Vendored components")
    lines.append("")
    lines.append(
        "- **gpui 0.2.2** — upstream zed-industries/zed (Apache-2.0), with local "
        "frame-rate and Windows manifest patches. See `vendor/README.md` and "
        "`VENDORING.md`."
    )
    lines.append(
        "- **xattr 0.2.3** — upstream Stebalien/xattr (MIT OR Apache-2.0), with "
        "a local `ENODATA` constant patch. See `vendor/README.md` and "
        "`VENDORING.md`."
    )
    lines.append("")

    license_texts: dict[str, dict[str, str]] = {}

    def remember_text(title: str, license_expr: str, path: Path) -> None:
        text = _read_text(path)
        if len(text) < 40:
            return
        digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
        if digest not in license_texts:
            license_texts[digest] = {
                "title": title,
                "license": normalize_license_expression(license_expr),
                "text": text,
            }

    lines.append("## Python runtime dependencies")
    lines.append("")
    lines.append("| Package | Version | License | Project |")
    lines.append("| --- | --- | --- | --- |")
    distributions = python_runtime_distributions(root)
    for item in distributions.values():
        dist = item["dist"]
        expression = python_license_expression(dist)
        lines.append(
            "| {name} | {version} | {license} | {url} |".format(
                name=_cell(item["name"]),
                version=_cell(item["version"]),
                license=_cell(expression),
                url=_cell(_project_url(dist)),
            )
        )
        for path in python_license_files(dist):
            remember_text(
                f"{item['name']} {item['version']} — {path.name}",
                expression,
                path,
            )
    lines.append("")

    rust_count = 0
    if not skip_rust:
        metadata_json = cargo_metadata(root, offline=offline)
        packages = rust_packages(metadata_json)
        rust_count = len(packages)
        lines.append("## Rust dependencies")
        lines.append("")
        lines.append("| Crate | Version | License | Repository |")
        lines.append("| --- | --- | --- | --- |")
        for package in packages:
            expression = package["license"]
            lines.append(
                "| {name} | {version} | {license} | {repo} |".format(
                    name=_cell(package["name"]),
                    version=_cell(package["version"]),
                    license=_cell(expression),
                    repo=_cell(package["repository"] or package["homepage"]),
                )
            )
            for path in rust_license_files(package):
                remember_text(
                    f"{package['name']} {package['version']} — {path.name}",
                    expression,
                    path,
                )
        lines.append("")

    lines.append("## License texts")
    lines.append("")
    if not license_texts:
        lines.append("No license files were found in installed package metadata.")
        lines.append("")
    else:
        grouped: dict[str, list[dict[str, str]]] = {}
        for entry in license_texts.values():
            grouped.setdefault(entry["license"], []).append(entry)
        for expression in sorted(grouped, key=str.lower):
            lines.append(f"### {expression}")
            lines.append("")
            for entry in sorted(grouped[expression], key=lambda e: e["title"].lower()):
                lines.append(f"#### {entry['title']}")
                lines.append("")
                lines.append("```text")
                lines.append(entry["text"])
                lines.append("```")
                lines.append("")

    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Python runtime distributions: {len(distributions)}")
    lines.append(f"- Rust crates: {rust_count if not skip_rust else 'not collected'}")
    lines.append(f"- Distinct license/notice texts: {len(license_texts)}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", "-o", type=Path, help="write Markdown to file")
    parser.add_argument("--skip-rust", action="store_true")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    try:
        text = build_notices(args.root, skip_rust=args.skip_rust, offline=args.offline)
    except ReleaseError as exc:
        print(f"Notices generation failed: {exc}", file=sys.stderr)
        return 2
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"Wrote third-party notices to {args.output}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
