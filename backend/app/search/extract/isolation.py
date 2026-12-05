"""Hard memory and priority limits for extraction worker processes (SPEC-P4.2).

Windows: the parent puts each worker in its own Job Object (per-process committed-memory cap, below-normal priority,
killed when the job handle closes) before sending it any document. POSIX: the worker caps its own address space
(`RLIMIT_AS`) and lowers its priority at start-up. macOS does not enforce `RLIMIT_AS`; there the per-task timeout and
the input/output limits are the bounds. Standard library only (`ctypes`), so the search package stays self-contained.
"""
from __future__ import annotations

import os
import sys

_POSIX_NICENESS = 10


class WorkerJob:
    """Owns the limit object for one worker process; `close()` releases it (on Windows this also kills the worker)."""

    def __init__(self, pid: int, memory_limit_bytes: int) -> None:
        self._handle = _windows_job(pid, memory_limit_bytes) if sys.platform == "win32" else None

    def close(self) -> None:
        if self._handle is not None:
            _kernel32().CloseHandle(self._handle)
            self._handle = None


def limit_current_process(memory_limit_bytes: int) -> None:
    """Called inside the worker on POSIX (Windows limits are applied by the parent through `WorkerJob`)."""
    if sys.platform == "win32":
        return
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory_limit_bytes, memory_limit_bytes))
    except (ValueError, OSError):  # macOS rejects or ignores RLIMIT_AS; the task timeout still applies
        pass
    try:
        os.nice(_POSIX_NICENESS)
    except OSError:
        pass


# Windows -------------------------------------------------------------------------------------------------------------
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_LIMIT_PRIORITY_CLASS = 0x0000_0020
_LIMIT_PROCESS_MEMORY = 0x0000_0100
_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x0000_0400
_LIMIT_KILL_ON_JOB_CLOSE = 0x0000_2000
_BELOW_NORMAL_PRIORITY_CLASS = 0x0000_4000
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001


def _kernel32():  # noqa: ANN202 - ctypes.WinDLL only exists on Windows
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def _extended_limits(memory_limit_bytes: int):  # noqa: ANN202 - a ctypes structure instance
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    info = Extended()
    info.BasicLimitInformation.LimitFlags = (_LIMIT_PROCESS_MEMORY | _LIMIT_PRIORITY_CLASS
                                             | _LIMIT_DIE_ON_UNHANDLED_EXCEPTION | _LIMIT_KILL_ON_JOB_CLOSE)
    info.BasicLimitInformation.PriorityClass = _BELOW_NORMAL_PRIORITY_CLASS
    info.ProcessMemoryLimit = memory_limit_bytes
    return info


def _windows_job(pid: int, memory_limit_bytes: int) -> int:
    import ctypes

    kernel32 = _kernel32()
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    process = None
    try:
        info = _extended_limits(memory_limit_bytes)
        if not kernel32.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                                ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        process = kernel32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
        if not process or not kernel32.AssignProcessToJobObject(job, process):
            raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        kernel32.CloseHandle(job)
        raise
    finally:
        if process:
            kernel32.CloseHandle(process)
    return job
