"""Explicit project-format migrations.

Format version history:

* **v1** — initial GraphMatrix project manifest (no named versions).
* **v2** — binary `.npy` arrays externalized for numeric columns.
* **v3** — named project versions added; array storage unchanged.

Migrations operate on the decoded manifest dictionary and are idempotent. A
manifest with no ``version`` field is treated as the current version for
backward compatibility with early hand-written fixtures.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

CURRENT_VERSION = 3
MIN_SUPPORTED_VERSION = 1


def _v1_to_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize early v1 manifests (missing containers / worksheets key)."""
    out = copy.deepcopy(payload)
    out.setdefault("workbooks", [])
    out.setdefault("graphs", [])
    for book in out.get("workbooks", []):
        if isinstance(book, dict) and "worksheets" in book and "sheets" not in book:
            book["sheets"] = book.pop("worksheets")
    out["version"] = 2
    return out


def _v2_to_v3(payload: dict[str, Any]) -> dict[str, Any]:
    """Add the named-version store introduced in format v3."""
    out = copy.deepcopy(payload)
    if not isinstance(out.get("versions"), list):
        out["versions"] = []
    out["version"] = 3
    return out


MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {
    1: _v1_to_v2,
    2: _v2_to_v3,
}


def migrate_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Upgrade a decoded manifest to :data:`CURRENT_VERSION`.

    Raises ``ValueError`` for invalid, unsupported, or future versions.
    """
    if not isinstance(payload, dict):
        raise ValueError("project manifest must be a JSON object")
    raw_version = payload.get("version")
    if raw_version is None:
        version = CURRENT_VERSION
    else:
        if isinstance(raw_version, bool):
            raise ValueError(f"invalid project version {raw_version!r}")
        try:
            version = int(raw_version)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid project version {raw_version!r}") from exc
    if version > CURRENT_VERSION:
        raise ValueError(
            "this project was written by a newer GraphMatrix "
            f"(format version {version}, this build reads {CURRENT_VERSION}); "
            "update GraphMatrix to open it"
        )
    if version < MIN_SUPPORTED_VERSION:
        raise ValueError(
            f"unsupported project format version {version} "
            f"(oldest readable is {MIN_SUPPORTED_VERSION})"
        )
    out = copy.deepcopy(payload)
    while version < CURRENT_VERSION:
        migration = MIGRATIONS.get(version)
        if migration is None:
            raise ValueError(f"no migration path from project version {version}")
        out = migration(out)
        version = int(out.get("version", version + 1))
    out["version"] = CURRENT_VERSION
    return out


__all__ = [
    "CURRENT_VERSION",
    "MIGRATIONS",
    "MIN_SUPPORTED_VERSION",
    "migrate_payload",
]
