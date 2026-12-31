"""Snapshot comparison and delta helpers."""

from __future__ import annotations

from typing import Any

from ..dto import SNAPSHOT_KEYS


def section_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {key: snapshot.get(key) for key in SNAPSHOT_KEYS}


def full_delta(current: dict[str, Any], base_revision: int | None) -> dict[str, Any]:
    revision = int(current.get("revision", 0))
    return {
        "revision": revision,
        "base_revision": base_revision,
        "changed": list(SNAPSHOT_KEYS),
        "full": True,
        "sections": section_payload(current),
        "snapshot": current,
    }


def diff_delta(
    previous: dict[str, Any],
    current: dict[str, Any],
    base_revision: int,
) -> dict[str, Any]:
    revision = int(current.get("revision", 0))
    changed = [
        key
        for key in SNAPSHOT_KEYS
        if key != "revision" and previous.get(key) != current.get(key)
    ]
    return {
        "revision": revision,
        "base_revision": base_revision,
        "changed": changed,
        "full": False,
        "sections": {key: current.get(key) for key in changed},
    }


def unchanged_delta(revision: int, base_revision: int) -> dict[str, Any]:
    return {
        "revision": revision,
        "base_revision": base_revision,
        "changed": [],
        "full": False,
        "sections": {},
    }


__all__ = ["diff_delta", "full_delta", "section_payload", "unchanged_delta"]
