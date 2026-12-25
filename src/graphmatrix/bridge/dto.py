"""Typed protocol metadata and DTO helpers for the Qt-free bridge.

The wire schema mirrors ``crates/gm-bridge/src/dto.rs``. Large snapshots are
plain JSON dictionaries produced by :mod:`graphmatrix.bridge.demo` and
:mod:`graphmatrix.bridge.runtime`; the dataclasses here describe the stable
top-level envelopes and protocol metadata shared by the Rust client.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PROTOCOL_VERSION = 1

#: Top-level keys of ``snapshot.full`` (kept in sync with Rust `AppSnapshot`).
SNAPSHOT_KEYS: tuple[str, ...] = (
    "revision",
    "project",
    "figure",
    "worksheet",
    "explorer",
    "analysis",
    "console",
    "timeline",
    "export",
)


@dataclass(frozen=True)
class Capabilities:
    protocol_version: int = PROTOCOL_VERSION
    arrow_ipc: bool = False
    undo_redo: bool = True
    console: bool = True
    export: bool = True
    analysis: bool = True
    live: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Handshake:
    protocol_version: int
    server: str
    capabilities: Capabilities = field(default_factory=Capabilities)

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": self.protocol_version,
            "server": self.server,
            "capabilities": self.capabilities.to_dict(),
        }


@dataclass
class WorksheetBlock:
    """Visible-row block returned by ``worksheet.rows``."""

    sheet: str
    start: int
    total: int
    columns: list[dict[str, Any]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    revision: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LayoutRect:
    x: float
    y: float
    width: float
    height: float

    def to_dict(self) -> dict[str, float]:
        return asdict(self)


def rect_dict(rect: Any) -> dict[str, float]:
    """Serialize any object with ``x, y, width, height`` attributes."""
    return {
        "x": float(rect.x),
        "y": float(rect.y),
        "width": float(rect.width),
        "height": float(rect.height),
    }


def column_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    text = ""
    n = int(index)
    while True:
        n, rem = divmod(n, 26)
        text = chr(65 + rem) + text
        if n == 0:
            return text
        n -= 1


def parse_a1(reference: str) -> tuple[int, int]:
    """Return zero-based ``(row, column)`` for an A1-style reference."""
    text = reference.strip().upper().replace("$", "")
    digits = ""
    letters = ""
    for ch in text:
        if ch.isalpha():
            letters += ch
        elif ch.isdigit():
            digits += ch
    if not letters or not digits:
        raise ValueError(f"invalid cell reference: {reference!r}")
    col = 0
    for ch in letters:
        col = col * 26 + (ord(ch) - 64)
    return int(digits) - 1, col - 1


__all__ = [
    "PROTOCOL_VERSION",
    "SNAPSHOT_KEYS",
    "Capabilities",
    "Handshake",
    "LayoutRect",
    "WorksheetBlock",
    "column_letter",
    "parse_a1",
    "rect_dict",
]
