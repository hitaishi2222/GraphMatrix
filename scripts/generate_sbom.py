#!/usr/bin/env python3
"""Generate a CycloneDX 1.5 JSON SBOM for GraphMatrix and its dependencies.

The generator is stdlib-only: it reads installed Python runtime metadata plus
``cargo metadata --locked`` so it works in minimal release containers and CI.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _release_common import (  # noqa: E402
    ROOT,
    ReleaseError,
    canonicalize_name,
    cargo_metadata,
    normalize_license_expression,
    project_version,
    python_license_expression,
    python_runtime_distributions,
    rust_packages,
)


def _license_entries(expression: str) -> list[dict[str, Any]]:
    expression = normalize_license_expression(expression)
    if not expression or expression == "UNKNOWN":
        return [{"license": {"name": "UNKNOWN"}}]
    if any(marker in expression for marker in (" ", "(", ")")):
        return [{"expression": expression}]
    return [{"license": {"id": expression}}]


def _purl_name(name: str, ecosystem: str) -> str:
    if ecosystem == "pypi":
        return canonicalize_name(name)
    return quote(name, safe=".-_+")


def build_sbom(
    root: Path, *, skip_rust: bool = False, offline: bool = False
) -> dict[str, Any]:
    version = project_version(root)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    components: list[dict[str, Any]] = []
    dependencies: list[dict[str, Any]] = []

    python_refs: list[str] = []
    distributions = python_runtime_distributions(root)
    for item in distributions.values():
        dist = item["dist"]
        name = item["name"]
        purl_name = _purl_name(name, "pypi")
        ref = f"pkg:pypi/{purl_name}@{quote(item['version'], safe='.-_+!')}"
        python_refs.append(ref)
        component: dict[str, Any] = {
            "type": "library",
            "bom-ref": ref,
            "name": name,
            "version": item["version"],
            "purl": ref,
            "licenses": _license_entries(python_license_expression(dist)),
            "properties": [
                {"name": "graphmatrix:ecosystem", "value": "python"},
                {"name": "graphmatrix:scope", "value": "runtime"},
            ],
        }
        homepage = (dist.metadata.get("Home-page") or "").strip()
        if homepage:
            component["externalReferences"] = [{"type": "website", "url": homepage}]
        components.append(component)

    rust_refs: list[str] = []
    if not skip_rust:
        metadata_json = cargo_metadata(root, offline=offline)
        for package in rust_packages(metadata_json):
            name = package["name"]
            version_text = package["version"]
            ref = (
                f"pkg:cargo/{_purl_name(name, 'cargo')}@"
                f"{quote(version_text, safe='.-_+!')}"
            )
            # Keep references unique if cargo metadata ever contains duplicates.
            if any(component.get("bom-ref") == ref for component in components):
                continue
            rust_refs.append(ref)
            component = {
                "type": "library",
                "bom-ref": ref,
                "name": name,
                "version": version_text,
                "purl": ref,
                "licenses": _license_entries(package["license"]),
                "properties": [
                    {"name": "graphmatrix:ecosystem", "value": "rust"},
                    {
                        "name": "graphmatrix:workspace",
                        "value": "true" if package["workspace"] else "false",
                    },
                ],
            }
            repository = package["repository"] or package["homepage"]
            if repository:
                component["externalReferences"] = [{"type": "vcs", "url": repository}]
            components.append(component)

    root_ref = f"pkg:pypi/graphmatrix@{quote(version, safe='.-_+!')}"
    dependencies.append(
        {
            "ref": root_ref,
            "dependsOn": sorted(set(python_refs + rust_refs)),
        }
    )
    components.sort(
        key=lambda item: (
            next(
                (
                    prop["value"]
                    for prop in item.get("properties", [])
                    if prop["name"] == "graphmatrix:ecosystem"
                ),
                "",
            ),
            item["name"].lower(),
            item["version"],
        )
    )
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": timestamp,
            "tools": [
                {
                    "vendor": "GraphMatrix",
                    "name": "generate_sbom.py",
                    "version": version,
                }
            ],
            "component": {
                "type": "application",
                "bom-ref": root_ref,
                "name": "graphmatrix",
                "version": version,
                "purl": root_ref,
                "licenses": [{"license": {"id": "MIT"}}],
            },
            "properties": [
                {
                    "name": "graphmatrix:python_runtime_distributions",
                    "value": str(len(distributions)),
                },
                {
                    "name": "graphmatrix:rust_packages",
                    "value": str(len(rust_refs)),
                },
            ],
        },
        "components": components,
        "dependencies": dependencies,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", "-o", type=Path, help="write JSON to file")
    parser.add_argument("--skip-rust", action="store_true")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    try:
        sbom = build_sbom(args.root, skip_rust=args.skip_rust, offline=args.offline)
    except ReleaseError as exc:
        print(f"SBOM generation failed: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(sbom, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(
            f"Wrote CycloneDX SBOM with {len(sbom['components'])} components to "
            f"{args.output}"
        )
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
