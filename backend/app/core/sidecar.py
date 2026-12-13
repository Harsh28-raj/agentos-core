"""Running as the desktop shell's sidecar (SPEC-P1.3): the handshake line and exiting with the parent.

The shell starts `agentos serve --port N --handshake --exit-with-parent` with stdin and stdout as private pipes.
- Handshake: one JSON line on stdout tells the shell the port and the local token (the same token `agentos token`
  prints), so the shell never reads the keychain itself.
- Exit with parent: when the shell dies, the OS closes our stdin; reading EOF means "stop", even where no Job
  Object exists (macOS, Linux) or the shell was killed before it could stop us.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from typing import IO, Any

logger = logging.getLogger(__name__)

HANDSHAKE_EVENT = "handshake"
HARD_EXIT_AFTER_S = 5.0
PIPE_POLL_S = 0.25          # Windows: how often the parent's pipe is checked for EOF
ERROR_BROKEN_PIPE = 109


def handshake_line(port: int, token: str) -> str:
    """The single stdout line the shell waits for."""
    return json.dumps({"event": HANDSHAKE_EVENT, "port": port, "token": token}, separators=(",", ":"))


def watch_parent(
    stream: IO[Any],
    request_shutdown: Callable[[], None],
    *,
    grace_s: float = HARD_EXIT_AFTER_S,
    hard_exit: Callable[[int], None] = os._exit,
) -> threading.Thread:
    """Starts a daemon thread that waits for EOF on `stream` (the parent's pipe), then asks for a graceful
    shutdown and hard-exits if it hasn't happened after `grace_s` seconds."""

    def run() -> None:
        try:
            _wait_for_eof(stream)
        except (OSError, ValueError):
            pass  # a broken or closed pipe means the same thing as EOF
        logger.info("Parent process is gone: shutting down")
        request_shutdown()
        timer = threading.Timer(grace_s, hard_exit, args=(0,))
        timer.daemon = True
        timer.start()

    thread = threading.Thread(target=run, name="exit-with-parent", daemon=True)
    thread.start()
    return thread


def _wait_for_eof(stream: IO[Any], poll_s: float = PIPE_POLL_S) -> None:
    """Returns once the parent's end of `stream` is closed. The shell never writes; anything it sends is dropped.

    Windows: never a blocking read. A synchronous pipe handle serializes every call on it, so while a read waits,
    a DLL whose C runtime looks at the standard handles while loading (numpy's OpenBLAS) waits too, holding the
    loader lock: every later thread start hung and the backend stopped answering, even /health (2026-12-13)."""
    available = _pipe_peek(stream)
    if available is None:  # POSIX, or not a real pipe: the plain blocking read is safe there
        while stream.read(4096):
            pass
        return
    while (waiting := available()) is not None:
        if waiting:
            os.read(stream.fileno(), waiting)  # bytes are there, so this read returns at once
        else:
            time.sleep(poll_s)


def _pipe_peek(stream: IO[Any]) -> Callable[[], int | None] | None:
    """Windows pipes only: a non-blocking probe returning the bytes waiting, or None once the writer has closed."""
    if sys.platform != "win32":
        return None
    try:
        fd = stream.fileno()
        import ctypes
        import msvcrt
        from ctypes import wintypes

        handle = msvcrt.get_osfhandle(fd)
    except (OSError, ValueError):
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    peek = kernel32.PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPDWORD,
                     wintypes.LPDWORD]
    peek.restype = wintypes.BOOL

    def available() -> int | None:
        count = wintypes.DWORD()
        return count.value if peek(handle, None, 0, None, ctypes.byref(count), None) else None

    if available() is None and ctypes.get_last_error() != ERROR_BROKEN_PIPE:
        return None  # not a pipe (a console, NUL): nothing to poll
    return available
