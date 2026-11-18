#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read RSS and CPU time for an explicitly selected local process.

The sampler is intentionally opt-in. It never guesses which process owns an
HTTP endpoint, so a caller must provide and verify the target PID.
"""
from __future__ import annotations

import ctypes
import os
from typing import Any


def process_metrics(pid: int) -> dict[str, Any] | None:
    """Return one process RSS/CPU sample, or ``None`` when it is unavailable."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None

    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError:
        psutil = None
    if psutil is not None:
        try:
            proc = psutil.Process(pid)
            memory = proc.memory_info()
            cpu = proc.cpu_times()
            return {
                "rss_bytes": int(memory.rss),
                "cpu_seconds": float(cpu.user + cpu.system),
                "identity": float(proc.create_time()),
                "source": "psutil",
            }
        except Exception:  # noqa: BLE001 - dead/hidden PID means unavailable.
            return None

    if os.name == "nt":
        return _windows_process_metrics(pid)
    if os.path.isdir("/proc"):
        return _procfs_process_metrics(pid)
    return None


def _procfs_process_metrics(pid: int) -> dict[str, Any] | None:
    """Linux fallback for installations without psutil."""
    try:
        proc = f"/proc/{pid}"
        statm = open(f"{proc}/statm", encoding="ascii").read().split()
        # /proc/<pid>/stat comm may contain spaces and parentheses; split after
        # the final ')' so the positional fields remain aligned.
        raw_stat = open(f"{proc}/stat", encoding="ascii").read()
        fields = raw_stat[raw_stat.rfind(")") + 2:].split()
        if len(statm) < 2 or len(fields) < 20:
            return None
        page_bytes = int(os.sysconf("SC_PAGE_SIZE"))
        ticks_per_second = int(os.sysconf("SC_CLK_TCK"))
        if page_bytes <= 0 or ticks_per_second <= 0:
            return None
        user_ticks, system_ticks = int(fields[11]), int(fields[12])
        return {
            "rss_bytes": int(statm[1]) * page_bytes,
            "cpu_seconds": (user_ticks + system_ticks) / ticks_per_second,
            "identity": int(fields[19]),  # starttime, PID-reuse guard
            "source": "procfs",
        }
    except (OSError, ValueError, IndexError):
        return None


def _windows_process_metrics(pid: int) -> dict[str, Any] | None:
    """Windows fallback using documented process and PSAPI calls."""
    class FILETIME(ctypes.Structure):
        _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        psapi = ctypes.WinDLL("psapi", use_last_error=True)  # type: ignore[attr-defined]
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int,
                                         ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.GetProcessTimes.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
            ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
        kernel32.GetProcessTimes.restype = ctypes.c_int
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int

        # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ
        handle = kernel32.OpenProcess(0x0400 | 0x0010, 0, pid)
        if not handle:
            return None
        try:
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            if not psapi.GetProcessMemoryInfo(
                    handle, ctypes.byref(counters), counters.cb):
                return None
            created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
            if not kernel32.GetProcessTimes(
                    handle, ctypes.byref(created), ctypes.byref(exited),
                    ctypes.byref(kernel), ctypes.byref(user)):
                return None

            def ticks(value: FILETIME) -> int:
                return (int(value.high) << 32) | int(value.low)

            return {
                "rss_bytes": int(counters.WorkingSetSize),
                "cpu_seconds": (ticks(kernel) + ticks(user)) / 10_000_000.0,
                "identity": ticks(created),
                "source": "Windows GetProcessMemoryInfo/GetProcessTimes",
            }
        finally:
            kernel32.CloseHandle(handle)
    except (AttributeError, OSError, TypeError, ValueError):
        return None
