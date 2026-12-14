"""Sanitized local hardware identity and per-attempt observations; never database settings."""

import ctypes
import os
import platform
import sys
import time
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from nfl_quant.diagnostics.remediation_profiling.resources import MemoryStatus

_MEMORY_API_ERRORS = (AttributeError, OSError)


def clock():
    return dict(utc=datetime.now(UTC).isoformat(), monotonic=time.perf_counter())


def memory():
    observed = dict(
        installed_physical_bytes=None,
        os_usable_physical_bytes=None,
        available_physical_bytes=None,
        available_virtual_bytes=None,
        limitation=None,
    )
    if os.name != "nt":
        observed["limitation"] = "WINDOWS_MEMORY_API_UNAVAILABLE"
        return observed
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    except _MEMORY_API_ERRORS:
        observed["limitation"] = "WINDOWS_MEMORY_API_UNAVAILABLE"
        return observed

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    try:
        query = kernel.GlobalMemoryStatusEx
        query.argtypes = [ctypes.POINTER(MemoryStatus)]
        query.restype = ctypes.c_int
        if query(ctypes.byref(status)) and status.total > 0:
            observed.update(
                os_usable_physical_bytes=status.total,
                available_physical_bytes=status.available,
                available_virtual_bytes=status.available_virtual,
            )
    except _MEMORY_API_ERRORS:
        pass

    # This API reports kilobytes of physically installed RAM, not OS-usable RAM.
    installed = ctypes.c_ulonglong()
    try:
        query = kernel.GetPhysicallyInstalledSystemMemory
        query.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
        query.restype = ctypes.c_int
        if query(ctypes.byref(installed)) and installed.value > 0:
            observed["installed_physical_bytes"] = installed.value * 1024
    except _MEMORY_API_ERRORS:
        pass

    if observed["os_usable_physical_bytes"] is None:
        observed["limitation"] = "MEMORY_OBSERVATION_UNAVAILABLE"
    elif observed["installed_physical_bytes"] is None:
        observed["limitation"] = "INSTALLED_PHYSICAL_MEMORY_UNAVAILABLE"
    return observed


def identity():
    model, limitation = platform.processor() or None, None
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            ) as key:
                model = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            limitation = "CPU_MODEL_REGISTRY_UNAVAILABLE"
    executable = Path(sys.executable).resolve(strict=True)
    observed = memory()
    return dict(
        interpreter=str(executable),
        interpreter_sha256=sha256(executable.read_bytes()).hexdigest(),
        architecture=platform.machine(),
        pointer_bits=ctypes.sizeof(ctypes.c_void_p) * 8,
        os_release=platform.release(),
        os_version=platform.version(),
        cpu_model=model,
        cpu_logical_count=os.cpu_count(),
        installed_physical_bytes=observed["installed_physical_bytes"],
        os_usable_physical_bytes=observed["os_usable_physical_bytes"],
        limitations=[v for v in (limitation, observed["limitation"]) if v],
        database_identity="UNAVAILABLE_OFFLINE",
        cache_state="NOT_ESTABLISHED",
    )


def attempt_observation():
    return dict(
        clock=clock(),
        memory=memory(),
        scheduling_guidance_mib=22528,
        scheduling_guidance_is_guard=False,
        database_credentials_resolved=False,
    )
