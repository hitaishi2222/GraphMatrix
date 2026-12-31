#!/usr/bin/env python3
"""Fail when a shipped dependency uses a license outside the allowlist."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _release_common import (  # noqa: E402
    ALLOWED_LICENSES,
    ROOT,
    ReleaseError,
    cargo_metadata,
    evaluate_spdx,
    python_license_expression,
    python_runtime_distributions,
    rust_packages,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--python-only", action="store_true")
    parser.add_argument("--rust-only", action="store_true")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="pass --offline to cargo metadata (requires a populated Cargo cache)",
    )
    args = parser.parse_args(argv)
    if args.python_only and args.rust_only:
        parser.error("--python-only and --rust-only are mutually exclusive")

    failures: list[str] = []
    python_count = 0
    rust_count = 0

    if not args.rust_only:
        try:
            distributions = python_runtime_distributions(args.root)
        except ReleaseError as exc:
            print(f"license check error: {exc}", file=sys.stderr)
            return 2
        for item in distributions.values():
            python_count += 1
            expression = python_license_expression(item["dist"])
            if not evaluate_spdx(expression):
                failures.append(
                    f"python {item['name']} {item['version']}: "
                    f"{expression!r} is not allowed"
                )

    if not args.python_only:
        try:
            metadata_json = cargo_metadata(args.root, offline=args.offline)
            packages = rust_packages(metadata_json)
        except ReleaseError as exc:
            print(f"license check error: {exc}", file=sys.stderr)
            return 2
        for package in packages:
            rust_count += 1
            expression = package["license"]
            if not evaluate_spdx(expression):
                failures.append(
                    f"rust {package['name']} {package['version']}: "
                    f"{expression!r} is not allowed"
                )

    if failures:
        print("License policy violations:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        print(
            "Allowed licenses: " + ", ".join(sorted(ALLOWED_LICENSES)),
            file=sys.stderr,
        )
        return 1

    print(
        f"License policy passed: {python_count} Python runtime distributions, "
        f"{rust_count} Rust packages."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
