"""Windows containment, monitored-start barrier and conservative local single flight."""

import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from .artifacts import DiagnosticError, read_json, write_json


def kernel():
    if os.name != "nt":
        raise DiagnosticError("WINDOWS_CONTAINMENT_UNAVAILABLE")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
        "SetInformationJobObject": (
            [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD],
            wintypes.BOOL,
        ),
        "QueryInformationJobObject": (
            [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p],
            wintypes.BOOL,
        ),
        "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        "IsProcessInJob": (
            [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)],
            wintypes.BOOL,
        ),
        "TerminateJobObject": ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
        "ResumeThread": ([wintypes.HANDLE], wintypes.DWORD),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        "CreateFileW": (
            [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ],
            wintypes.HANDLE,
        ),
        "WriteFile": (
            [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.c_void_p,
            ],
            wintypes.BOOL,
        ),
        "SetFileInformationByHandle": (
            [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD],
            wintypes.BOOL,
        ),
    }
    for name, (args, result) in signatures.items():
        function = getattr(api, name)
        function.argtypes, function.restype = args, result
    return api


class BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64),
        ("job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD),
        ("minimum_ws", ctypes.c_size_t),
        ("maximum_ws", ctypes.c_size_t),
        ("active_limit", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD),
        ("scheduling", wintypes.DWORD),
    ]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", BasicLimits),
        ("io", ctypes.c_uint64 * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ]


class Accounting(ctypes.Structure):
    _fields_ = [
        ("times", ctypes.c_int64 * 4),
        ("faults", wintypes.DWORD),
        ("total", wintypes.DWORD),
        ("active", wintypes.DWORD),
        ("terminated", wintypes.DWORD),
    ]


class ContainedProcess:
    """Assign the suspended launcher before its first instruction; descendants inherit job."""

    def __init__(self, argv, *, cwd, env, token):
        import _winapi
        import msvcrt

        self.api, self.job, self.handle = kernel(), None, None
        self.pid, self.returncode = None, None
        self.job_name = "Local\\NFLQuantProfiling-" + token
        ctypes.set_last_error(0)
        self.job = self.api.CreateJobObjectW(None, self.job_name)
        if not self.job or ctypes.get_last_error() == 183:
            self.close()
            raise DiagnosticError("CONTAINMENT_CREATION_FAILED")
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, no breakaway.
        if not self.api.SetInformationJobObject(
            self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            self.close()
            raise DiagnosticError("CONTAINMENT_CONFIGURATION_FAILED")
        thread = None
        try:
            with open(os.devnull, "r+b", buffering=0) as null:
                null_handle = msvcrt.get_osfhandle(null.fileno())
                os.set_handle_inheritable(null_handle, True)
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESTDHANDLES
                startup.hStdInput = startup.hStdOutput = startup.hStdError = null_handle
                startup.lpAttributeList = {"handle_list": [null_handle]}
                self.handle, thread, self.pid, _ = _winapi.CreateProcess(
                    None,
                    subprocess.list2cmdline(argv),
                    None,
                    None,
                    True,
                    subprocess.CREATE_NO_WINDOW | 0x00000004,
                    env,
                    str(cwd),
                    startup,
                )
            if not self.api.AssignProcessToJobObject(self.job, self.handle) or not self.contains(
                self.handle
            ):
                raise DiagnosticError("CONTAINMENT_ASSIGNMENT_FAILED")
            if self.api.ResumeThread(thread) == 0xFFFFFFFF:
                raise DiagnosticError("CONTAINMENT_RESUME_FAILED")
        except BaseException:
            if self.handle is not None:
                _winapi.TerminateProcess(self.handle, 1)
                _winapi.WaitForSingleObject(self.handle, 5000)
            self.close()
            raise
        finally:
            if thread is not None:
                _winapi.CloseHandle(thread)

    def contains(self, process_handle):
        contained = wintypes.BOOL()
        if not self.api.IsProcessInJob(process_handle, self.job, ctypes.byref(contained)):
            raise DiagnosticError("CONTAINMENT_MEMBERSHIP_UNVERIFIED")
        return bool(contained.value)

    def empty(self):
        info = Accounting()
        if not self.api.QueryInformationJobObject(
            self.job, 1, ctypes.byref(info), ctypes.sizeof(info), None
        ):
            raise DiagnosticError("CONTAINMENT_TERMINATION_UNVERIFIED")
        return info.active == 0

    def poll(self):
        import _winapi

        if self.returncode is None and _winapi.WaitForSingleObject(self.handle, 0) == 0:
            self.returncode = _winapi.GetExitCodeProcess(self.handle)
        return self.returncode

    def wait_empty(self, timeout_seconds=0.5):
        deadline = time.perf_counter() + timeout_seconds
        while not self.empty() and time.perf_counter() < deadline:
            time.sleep(0.01)
        return self.empty()

    def stop(self, output, *, grace_seconds=0.5):
        (output / "_cancel").touch(exist_ok=True)
        deadline = time.perf_counter() + grace_seconds
        while not self.empty() and time.perf_counter() < deadline:
            time.sleep(0.01)
        if not self.empty():
            if not self.api.TerminateJobObject(self.job, 1):
                raise DiagnosticError("CONTAINMENT_TERMINATION_FAILED")
            deadline = time.perf_counter() + 5
            while not self.empty() and time.perf_counter() < deadline:
                time.sleep(0.01)
        if not self.empty():
            raise DiagnosticError("CONTAINMENT_TERMINATION_UNVERIFIED")
        self.poll()
        return True

    def close(self):
        # Non-inherited job handle: parent exit/close kills every contained descendant.
        if self.job:
            self.api.CloseHandle(self.job)
            self.job = None
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def cancelled(output):
    if (output / "_cancel").exists():
        raise DiagnosticError("CANCELLED")


def await_start(job, output, binding, *, clock=time.perf_counter, pause=time.sleep):
    """No accepted imports, settings, engine or discovery before parent permission."""
    write_json(
        output / "_worker_pid.tmp", dict(pid=os.getpid(), token=job["token"], job_sha256=binding)
    )
    (output / "_worker_pid.tmp").replace(output / "_worker_pid.json")
    deadline = clock() + job["startup_seconds"]
    while True:
        cancelled(output)
        if clock() >= deadline:
            raise DiagnosticError("STARTUP_TIMEOUT")
        if (output / "_start.json").exists():
            release = read_json(output / "_start.json")
            if release != dict(pid=os.getpid(), token=job["token"], job_sha256=binding):
                raise DiagnosticError("STARTUP_RELEASE_INVALID")
            cancelled(output)
            return
        pause(0.01)


class SingleFlight:
    """CREATE_NEW + exclusive handle. Unknown/stale ownership is never auto-removed."""

    def __init__(self, settings_root, token):
        from hashlib import sha256

        self.api, self.handle = kernel(), None
        self.settings_root, self.token = Path(settings_root).resolve(strict=True), token
        identity = sha256(
            os.path.normcase(str(Path(settings_root).resolve(strict=True))).encode()
        ).hexdigest()
        directory = Path(settings_root).resolve() / "tmp/profiling-locks"
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / (identity + ".lock")
        self.handle = self.api.CreateFileW(str(self.path), 0xC0010000, 0, None, 1, 0x80, None)
        if self.handle in (None, ctypes.c_void_p(-1).value):
            self.handle = None
            raise DiagnosticError("LIVE_SINGLE_FLIGHT_BLOCKED")
        payload = json.dumps(
            dict(
                pid=os.getpid(),
                token=token,
                settings_identity=identity,
                job_name="Local\\NFLQuantProfiling-" + token,
            )
        ).encode()
        written = wintypes.DWORD()
        if not self.api.WriteFile(
            self.handle, payload, len(payload), ctypes.byref(written), None
        ) or written.value != len(payload):
            self.close()
            raise DiagnosticError("SINGLE_FLIGHT_OWNERSHIP_WRITE_FAILED")

    def close(self, *, verified_cleanup=False):
        if self.handle:
            try:
                if verified_cleanup:
                    delete = wintypes.BOOL(True)
                    # FileDispositionInfo on our exclusive, still-owned file object.
                    if not self.api.SetFileInformationByHandle(
                        self.handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)
                    ):
                        raise DiagnosticError("SINGLE_FLIGHT_RELEASE_FAILED")
            finally:
                self.api.CloseHandle(self.handle)
                self.handle = None
