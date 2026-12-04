"""Native Windows process counters; no package installation or peak subtraction."""

import ctypes
import math
import os
from ctypes import wintypes
from dataclasses import asdict, dataclass

from .artifacts import DiagnosticError

MIB = 1024 * 1024


class ResourceGateFailure(DiagnosticError):
    def __init__(self, code, violations, observation):
        super().__init__(code)
        self.violations, self.observation = violations, observation


@dataclass(frozen=True)
class Limits:
    wall_seconds: float
    process_mib: float
    available_mib: float
    sample_ms: float
    startup_seconds: float = 10

    def __post_init__(self):
        values = asdict(self)
        if any(
            type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in values.values()
        ):
            raise DiagnosticError("INVALID_RESOURCE_CONFIGURATION")
        if not 10 <= self.sample_ms <= 10000 or self.wall_seconds * 1000 / self.sample_ms > 100000:
            raise DiagnosticError("INVALID_SAMPLING_CONFIGURATION")

    def violation(self, elapsed, sample):
        found = self.violations(elapsed, sample)
        return found[0] if found else None

    def violations(self, elapsed, sample):
        found = []
        if elapsed >= self.wall_seconds:
            found.append("WALL_BUDGET")
        if sample["working_set_bytes"] >= self.process_mib * MIB:
            found.append("PROCESS_MEMORY_BUDGET")
        if sample.get("lifetime_peak_working_set_bytes", 0) >= self.process_mib * MIB:
            found.append("NATIVE_PEAK_MEMORY_BUDGET")
        if sample["private_bytes"] >= self.process_mib * MIB:
            if "PROCESS_MEMORY_BUDGET" not in found:
                found.append("PROCESS_MEMORY_BUDGET")
        if sample["available_physical_bytes"] < self.available_mib * MIB:
            found.append("AVAILABLE_MEMORY_FLOOR")
        return found


class Counters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        *[
            (name, ctypes.c_size_t)
            for name in (
                "PeakWorkingSetSize",
                "WorkingSetSize",
                "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage",
                "QuotaNonPagedPoolUsage",
                "PagefileUsage",
                "PeakPagefileUsage",
                "PrivateUsage",
            )
        ],
    ]


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong)
        for name in (
            "total",
            "available",
            "total_page",
            "available_page",
            "total_virtual",
            "available_virtual",
            "extended",
        )
    ]


class WindowsProcess:
    def __init__(self, pid=None):
        if os.name != "nt":
            raise DiagnosticError("WINDOWS_COUNTERS_UNAVAILABLE")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        self.kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatus)]
        self.kernel.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            *[ctypes.POINTER(wintypes.FILETIME)] * 4,
        ]
        self.pid = pid or os.getpid()
        self.kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.handle = self.kernel.OpenProcess(0x0400 | 0x0010 | 0x0001 | 0x100000, False, self.pid)
        if not self.handle:
            raise DiagnosticError("PROCESS_COUNTER_OPEN_FAILED")

    def sample(self):
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        clocks = [wintypes.FILETIME() for _ in range(4)]
        if not (
            self.psapi.GetProcessMemoryInfo(self.handle, ctypes.byref(counters), counters.cb)
            and self.kernel.GlobalMemoryStatusEx(ctypes.byref(status))
            and self.kernel.GetProcessTimes(self.handle, *(ctypes.byref(c) for c in clocks))
        ):
            raise DiagnosticError("PROCESS_COUNTER_READ_FAILED")
        ticks = sum((c.dwHighDateTime << 32) + c.dwLowDateTime for c in clocks[2:])
        return dict(
            working_set_bytes=counters.WorkingSetSize,
            lifetime_peak_working_set_bytes=counters.PeakWorkingSetSize,
            private_bytes=counters.PrivateUsage,
            available_physical_bytes=status.available,
            process_cpu_seconds=ticks / 10000000,
        )

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def terminated(self):
        return self.kernel.WaitForSingleObject(self.handle, 0) == 0

    def wait_terminated(self, timeout_seconds=5):
        result = self.kernel.WaitForSingleObject(self.handle, int(timeout_seconds * 1000))
        if result not in (0, 258):
            raise DiagnosticError("WORKER_TERMINATION_UNVERIFIED")
        return result == 0

    def terminate(self):
        if self.kernel.WaitForSingleObject(self.handle, 0) != 0:
            if not self.kernel.TerminateProcess(self.handle, 1):
                raise DiagnosticError("WORKER_TERMINATION_FAILED")
        if self.kernel.WaitForSingleObject(self.handle, 5000) != 0:
            raise DiagnosticError("WORKER_TERMINATION_UNVERIFIED")
