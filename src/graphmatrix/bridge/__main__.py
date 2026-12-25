"""Entry point for ``python -m graphmatrix.bridge`` (Qt-free sidecar)."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="graphmatrix.bridge")
    parser.add_argument("--project", help="open a project file before serving")
    args = parser.parse_args(argv)
    from .runtime import BridgeRuntime
    from .server import serve

    try:
        runtime = BridgeRuntime(args.project)
    except Exception as exc:  # noqa: BLE001
        print(f"graphmatrix.bridge: failed to start: {exc}", file=sys.stderr)
        return 2
    return serve(runtime)


if __name__ == "__main__":
    raise SystemExit(main())
