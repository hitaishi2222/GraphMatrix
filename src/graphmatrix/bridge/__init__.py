"""Qt-free GraphMatrix core bridge for the native Rust GPUI frontend.

Run with ``python -m graphmatrix.bridge``. The sidecar reuses
``graphmatrix.core`` and ``graphmatrix.gpui``'s pure geometry modules and
speaks length-prefixed JSON over stdin/stdout.
"""

from __future__ import annotations

from .dto import PROTOCOL_VERSION
from .runtime import BridgeError, BridgeRuntime

__all__ = ["PROTOCOL_VERSION", "BridgeError", "BridgeRuntime"]
