"""Windows code sandbox: AppContainer + Job Object + timeout (SPEC-P3.4, D-50). Standard library only (ctypes).

- An AppContainer with no capabilities has no network (loopback included), runs at low integrity and can open only
  objects that grant it access. The run's folder grants the container full control; the interpreter's folder grants
  `ALL APPLICATION PACKAGES` read + execute (the ACE `C:\\Program Files` already carries), once per folder.
- The process starts suspended, joins a Job Object (kill on close, memory and process caps, UI restrictions), then
  resumes. A timeout terminates the whole job.
- It inherits exactly two handles (stdout, stderr files) via `PROC_THREAD_ATTRIBUTE_HANDLE_LIST`, and an environment
  built from scratch (no keys or tokens of the core).
"""
from __future__ import annotations

import ctypes
import logging
import msvcrt
import os
import subprocess
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from ctypes import wintypes
from pathlib import Path

from app.core import brand

from .sandbox import SandboxError, SandboxResult, SandboxRun

logger = logging.getLogger(__name__)

PROFILE_NAME = f"{brand.NAME}.code-sandbox"
ALL_PROFILE_NAMES = tuple(f"{name}.code-sandbox" for name in (brand.NAME, *brand.LEGACY_NAMES))  # for `wipe`
ALL_APP_PACKAGES_SID = "S-1-15-2-1"
# Windows remaps these for an AppContainer; CreateProcess fails with error 203 without them. Paths, not secrets.
_PROFILE_VARS = ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "HOMEDRIVE", "HOMEPATH", "USERNAME")
_GRANT_TIMEOUT_S = 900.0  # first grant on a large developer Python install walks every file once
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_ALREADY_EXISTS = 0x800700B7
_EXTENDED_STARTUPINFO_PRESENT = 0x0008_0000
_CREATE_SUSPENDED = 0x0000_0004
_CREATE_NO_WINDOW = 0x0800_0000
_CREATE_UNICODE_ENVIRONMENT = 0x0000_0400
_STARTF_USESTDHANDLES = 0x0000_0100
_ATTR_HANDLE_LIST = 0x0002_0002
_ATTR_SECURITY_CAPABILITIES = 0x0002_0009
_WAIT_TIMEOUT = 0x0000_0102
_WAIT_FAILED = 0xFFFF_FFFF
_POLL_MS = 200

_JOB_BASIC_UI_RESTRICTIONS = 4
_JOB_EXTENDED_LIMIT_INFORMATION = 9
_LIMIT_ACTIVE_PROCESS = 0x0000_0008
_LIMIT_PRIORITY_CLASS = 0x0000_0020
_LIMIT_PROCESS_MEMORY = 0x0000_0100
_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x0000_0400
_LIMIT_KILL_ON_JOB_CLOSE = 0x0000_2000
_BELOW_NORMAL_PRIORITY_CLASS = 0x0000_4000
_UILIMIT_ALL = 0x0000_00FF  # handles, read/write clipboard, system parameters, display settings, atoms, desktop, exit

_granted: set[Path] = set()
_grant_lock = threading.Lock()


class _SecurityCapabilities(ctypes.Structure):
    _fields_ = [("AppContainerSid", ctypes.c_void_p), ("Capabilities", ctypes.c_void_p),
                ("CapabilityCount", wintypes.DWORD), ("Reserved", wintypes.DWORD)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("StartupInfo", _StartupInfo), ("lpAttributeList", ctypes.c_void_p)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD)]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in ("ReadOperationCount", "WriteOperationCount",
                "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _dlls():  # noqa: ANN202 - (kernel32, userenv, advapi32) with argtypes set
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    h, dw, b, vp = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, ctypes.c_void_p
    for name, args, res in (
        ("CreateJobObjectW", (vp, wintypes.LPCWSTR), h), ("SetInformationJobObject", (h, ctypes.c_int, vp, dw), b),
        ("AssignProcessToJobObject", (h, h), b), ("TerminateJobObject", (h, wintypes.UINT), b),
        ("CloseHandle", (h,), b), ("ResumeThread", (h,), dw), ("WaitForSingleObject", (h, dw), dw),
        ("GetExitCodeProcess", (h, ctypes.POINTER(dw)), b), ("TerminateProcess", (h, wintypes.UINT), b),
        ("InitializeProcThreadAttributeList", (vp, dw, dw, ctypes.POINTER(ctypes.c_size_t)), b),
        ("UpdateProcThreadAttribute", (vp, dw, ctypes.c_size_t, vp, ctypes.c_size_t, vp, vp), b),
        ("DeleteProcThreadAttributeList", (vp,), None),
        ("CreateProcessW", (wintypes.LPCWSTR, wintypes.LPWSTR, vp, vp, b, dw, vp, wintypes.LPCWSTR, vp, vp), b),
    ):
        fn = getattr(k32, name)
        fn.argtypes, fn.restype = args, res
    userenv.CreateAppContainerProfile.argtypes = (wintypes.LPCWSTR,) * 3 + (vp, dw, ctypes.POINTER(vp))
    userenv.CreateAppContainerProfile.restype = ctypes.c_long
    userenv.DeriveAppContainerSidFromAppContainerName.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(vp))
    userenv.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
    userenv.DeleteAppContainerProfile.argtypes = (wintypes.LPCWSTR,)
    userenv.DeleteAppContainerProfile.restype = ctypes.c_long
    userenv.GetAppContainerFolderPath.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPWSTR))
    userenv.GetAppContainerFolderPath.restype = ctypes.c_long
    adv.ConvertSidToStringSidW.argtypes = (vp, ctypes.POINTER(wintypes.LPWSTR))
    adv.ConvertSidToStringSidW.restype = b
    adv.FreeSid.argtypes = (vp,)
    adv.FreeSid.restype = vp
    return k32, userenv, adv


def run(spec: SandboxRun) -> SandboxResult:
    """Runs `spec` to completion or timeout. Raises `SandboxError` when the sandbox can't be set up."""
    k32, userenv, adv = _dlls()
    with ExitStack() as stack:
        sid = _container_sid(userenv, adv)
        stack.callback(adv.FreeSid, sid)
        for folder in spec.readable_dirs:
            grant_app_packages_read(folder)
        _icacls(spec.workdir, f"*{_sid_string(adv, sid)}:(OI)(CI)(F)", timeout_s=30.0)
        out, err = (stack.enter_context(open(path, "ab")) for path in (spec.stdout, spec.stderr))
        handles = [msvcrt.get_osfhandle(f.fileno()) for f in (out, err)]
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        job = _job(k32, spec)
        stack.callback(k32.CloseHandle, job)  # closing the job kills anything still in it
        process = _start(k32, spec, sid, handles, job)
        stack.callback(k32.CloseHandle, process)
        return _wait(k32, process, job, spec)


def _container_sid(userenv, adv, name: str = PROFILE_NAME) -> int:  # noqa: ANN001 - ctypes DLLs
    """The profile's SID (caller frees it with `FreeSid`); creates the profile the first time."""
    sid = ctypes.c_void_p()
    hr = userenv.CreateAppContainerProfile(name, name, "Runs code the user approved", None, 0, ctypes.byref(sid))
    if hr & 0xFFFF_FFFF == _ALREADY_EXISTS:
        hr = userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid))
    if hr != 0 or not sid.value:
        raise SandboxError(f"could not create the sandbox profile (0x{hr & 0xFFFF_FFFF:08X})")
    return sid.value


def create_profile(name: str = PROFILE_NAME) -> None:
    """Creates the AppContainer profile if it is missing (`run` does this itself)."""
    _, userenv, adv = _dlls()
    adv.FreeSid(_container_sid(userenv, adv, name))


def delete_profile(name: str = PROFILE_NAME) -> bool:
    """Deletes the AppContainer profile (its folder under `%LOCALAPPDATA%\\Packages` and registry mapping), for
    `wipe` (SPEC-P7.2b). True = deleted, False = there was none. `DeleteAppContainerProfile` answers S_OK either way,
    so existence is checked first with `GetAppContainerFolderPath`. Raises `OSError` on failure."""
    _, userenv, adv = _dlls()
    if not _profile_exists(userenv, adv, name):
        return False
    hr = userenv.DeleteAppContainerProfile(name)
    if hr != 0:
        raise OSError(f"DeleteAppContainerProfile failed (0x{hr & 0xFFFF_FFFF:08X})")
    return True


def _profile_exists(userenv, adv, name: str) -> bool:  # noqa: ANN001
    sid = ctypes.c_void_p()
    if userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid)) != 0 or not sid.value:
        return False
    try:
        path = wintypes.LPWSTR()
        if userenv.GetAppContainerFolderPath(_sid_string(adv, sid.value), ctypes.byref(path)) != 0:
            return False
        ctypes.windll.ole32.CoTaskMemFree(path)
        return True
    finally:
        adv.FreeSid(sid.value)


def _sid_string(adv, sid: int) -> str:  # noqa: ANN001
    text = wintypes.LPWSTR()
    if not adv.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise SandboxError("could not read the sandbox identity")
    value = text.value or ""
    ctypes.windll.kernel32.LocalFree(text)
    return value


def grant_app_packages_read(folder: Path) -> None:
    """Lets sandboxed processes read and execute `folder` (inherited by everything inside). Checked first, once per
    process; the first grant on a large folder walks every file (minutes for a full developer Python)."""
    folder = folder.resolve()
    with _grant_lock:
        if folder in _granted:
            return
        listing = subprocess.run(["icacls", str(folder)], capture_output=True, text=True, timeout=30,
                                 creationflags=_NO_WINDOW, check=False).stdout
        if "ALL APPLICATION PACKAGES:(OI)(CI)" not in listing and "ALL APPLICATION PACKAGES:(I)(OI)(CI)" not in listing:
            logger.info("Code sandbox: allowing sandboxed reads of %s (once)", folder)
            _icacls(folder, f"*{ALL_APP_PACKAGES_SID}:(OI)(CI)(RX)", timeout_s=_GRANT_TIMEOUT_S, recursive=True)
        _granted.add(folder)


def _icacls(folder: Path, grant: str, *, timeout_s: float, recursive: bool = False) -> None:
    argv = ["icacls", str(folder), "/grant", grant, *(("/T", "/C") if recursive else ()), "/Q"]
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s, creationflags=_NO_WINDOW,
                                check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SandboxError(f"could not set folder permissions ({type(e).__name__})") from None
    if result.returncode != 0:
        raise SandboxError(f"could not set folder permissions (icacls exit {result.returncode})")


def _job(k32, spec: SandboxRun) -> int:  # noqa: ANN001
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise SandboxError("could not create a job object")
    info = _ExtendedLimits()
    basic = info.BasicLimitInformation
    basic.LimitFlags = (_LIMIT_ACTIVE_PROCESS | _LIMIT_PRIORITY_CLASS | _LIMIT_PROCESS_MEMORY
                        | _LIMIT_DIE_ON_UNHANDLED_EXCEPTION | _LIMIT_KILL_ON_JOB_CLOSE)
    basic.ActiveProcessLimit = spec.max_processes
    basic.PriorityClass = _BELOW_NORMAL_PRIORITY_CLASS
    info.ProcessMemoryLimit = spec.memory_limit_bytes
    ui = wintypes.DWORD(_UILIMIT_ALL)
    ok = (k32.SetInformationJobObject(job, _JOB_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info))
          and k32.SetInformationJobObject(job, _JOB_BASIC_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui)))
    if not ok:
        k32.CloseHandle(job)
        raise SandboxError(f"could not limit the job (error {ctypes.get_last_error()})")
    return job


def environment(spec: SandboxRun, source: Mapping[str, str] | None = None) -> dict[str, str]:
    """Built from scratch: nothing of the core's own environment except paths Windows needs."""
    source = os.environ if source is None else source
    env = {name: source[name] for name in ("SYSTEMROOT", *_PROFILE_VARS) if name in source}
    env |= {"TEMP": str(spec.workdir), "TMP": str(spec.workdir), "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1"} | spec.env
    return env


def _env_block(env: Mapping[str, str]) -> ctypes.Array:
    text = "".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + "\0"
    return ctypes.create_unicode_buffer(text, len(text) + 1)


@contextmanager
def _attributes(k32, sid: int, handles: list[int]) -> Iterator[ctypes.Array]:  # noqa: ANN001
    size = ctypes.c_size_t()
    k32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    attrs = ctypes.create_string_buffer(size.value)
    if not k32.InitializeProcThreadAttributeList(attrs, 2, 0, ctypes.byref(size)):
        raise SandboxError("could not prepare the sandbox process")
    caps = _SecurityCapabilities(sid, None, 0, 0)
    handle_list = (wintypes.HANDLE * len(handles))(*handles)
    try:
        if not (k32.UpdateProcThreadAttribute(attrs, 0, _ATTR_SECURITY_CAPABILITIES, ctypes.byref(caps),
                                              ctypes.sizeof(caps), None, None)
                and k32.UpdateProcThreadAttribute(attrs, 0, _ATTR_HANDLE_LIST, handle_list,
                                                  ctypes.sizeof(handle_list), None, None)):
            raise SandboxError(f"could not prepare the sandbox process (error {ctypes.get_last_error()})")
        yield attrs
    finally:
        k32.DeleteProcThreadAttributeList(attrs)


def _start(k32, spec: SandboxRun, sid: int, handles: list[int], job: int) -> int:  # noqa: ANN001
    info = _StartupInfoEx()
    info.StartupInfo.cb = ctypes.sizeof(info)
    info.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
    info.StartupInfo.hStdOutput, info.StartupInfo.hStdError = handles
    process_info = _ProcessInformation()
    flags = _EXTENDED_STARTUPINFO_PRESENT | _CREATE_SUSPENDED | _CREATE_NO_WINDOW | _CREATE_UNICODE_ENVIRONMENT
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline(spec.argv))
    env = _env_block(environment(spec))
    with _attributes(k32, sid, handles) as attrs:
        info.lpAttributeList = ctypes.addressof(attrs)
        if not k32.CreateProcessW(spec.argv[0], command, None, None, True, flags, ctypes.addressof(env),
                                  str(spec.workdir), ctypes.byref(info), ctypes.byref(process_info)):
            raise SandboxError(f"could not start the sandboxed program (error {ctypes.get_last_error()})")
    try:
        if not k32.AssignProcessToJobObject(job, process_info.hProcess):
            k32.TerminateProcess(process_info.hProcess, 1)
            raise SandboxError(f"could not limit the sandboxed program (error {ctypes.get_last_error()})")
        k32.ResumeThread(process_info.hThread)
    except BaseException:
        k32.CloseHandle(process_info.hProcess)
        raise
    finally:
        k32.CloseHandle(process_info.hThread)
    return process_info.hProcess


def _wait(k32, process: int, job: int, spec: SandboxRun) -> SandboxResult:  # noqa: ANN001
    """Waits in short slices so the folder size can be checked; stops the whole job on timeout or too much data."""
    deadline = time.monotonic() + spec.timeout_s
    timed_out = disk_limit_hit = False
    while True:
        slice_ms = max(0, min(_POLL_MS, int((deadline - time.monotonic()) * 1000)))
        state = k32.WaitForSingleObject(process, slice_ms)
        if state == _WAIT_FAILED:
            k32.TerminateJobObject(job, 1)
            raise SandboxError("lost track of the sandboxed program")
        if state != _WAIT_TIMEOUT:
            break
        disk_limit_hit = folder_size(spec.workdir, spec.disk_limit_bytes) > spec.disk_limit_bytes
        timed_out = time.monotonic() >= deadline
        if disk_limit_hit or timed_out:
            k32.TerminateJobObject(job, 1)  # the program and everything it started
            k32.WaitForSingleObject(process, 5_000)
            break
    code = wintypes.DWORD()
    k32.GetExitCodeProcess(process, ctypes.byref(code))
    return SandboxResult(code.value, timed_out, disk_limit_hit)


def folder_size(folder: Path, stop_after: int) -> int:
    """Bytes in `folder` (recursive), counting stops once past `stop_after`; unreadable entries count as 0."""
    total, pending = 0, [folder]
    while pending and total <= stop_after:
        try:
            entries = list(os.scandir(pending.pop()))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                else:  # os.stat, not entry.stat(): NTFS updates a growing file's directory entry lazily
                    total += os.stat(entry.path, follow_symlinks=False).st_size
            except OSError:
                continue
    return total
