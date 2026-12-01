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
import threading
from collections.abc import Callable
from typing import IO, Any

logger = logging.getLogger(__name__)

HANDSHAKE_EVENT = "handshake"
HARD_EXIT_AFTER_S = 5.0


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
            while stream.read(4096):
                pass  # the shell never writes; anything it sends is ignored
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
