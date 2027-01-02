"""Cross-platform process memory usage helpers."""

from __future__ import annotations

import sys
from typing import Any


def _linux_rss_kb() -> int | None:
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:
        return None
    return None


def _windows_counters() -> tuple[int, int] | None:
    """Return ``(working_set_bytes, peak_working_set_bytes)`` on Windows."""
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        windll: Any = getattr(ctypes, "windll", None)
        if windll is None:
            return None
        get_current_process = windll.kernel32.GetCurrentProcess
        get_current_process.argtypes = []
        get_current_process.restype = wintypes.HANDLE
        handle = get_current_process()
        argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        for dll_name, func_name in (
            ("psapi", "GetProcessMemoryInfo"),
            ("kernel32", "K32GetProcessMemoryInfo"),
        ):
            get_info = None
            try:
                get_info = getattr(getattr(windll, dll_name), func_name)
                get_info.argtypes = argtypes
                get_info.restype = wintypes.BOOL
            except Exception:  # noqa: BLE001 - try the other DLL
                get_info = None
            if get_info is not None and get_info(
                handle, ctypes.byref(counters), counters.cb
            ):
                return int(counters.WorkingSetSize), int(counters.PeakWorkingSetSize)
    except Exception:  # noqa: BLE001 - diagnostics must never fail
        return None
    return None


def rss_kb() -> int:
    """Current resident set size in KiB (0 only if every probe failed)."""
    linux = _linux_rss_kb()
    if linux is not None:
        return linux
    if sys.platform == "win32":
        counters = _windows_counters()
        if counters is not None:
            return counters[0] // 1024
    try:
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except Exception:  # noqa: BLE001
        return 0
    # macOS reports bytes; Linux and the BSDs report KiB.
    return value // 1024 if sys.platform == "darwin" else value


def peak_rss_kb() -> int:
    """Peak resident set size in KiB."""
    if sys.platform == "win32":
        counters = _windows_counters()
        if counters is not None:
            return counters[1] // 1024
    try:
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except Exception:  # noqa: BLE001
        return rss_kb()
    return value // 1024 if sys.platform == "darwin" else value


__all__ = ["peak_rss_kb", "rss_kb"]
