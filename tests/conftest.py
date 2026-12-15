"""Shared pytest setup."""

import os

# Qt tests must run headless on machines without a display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
