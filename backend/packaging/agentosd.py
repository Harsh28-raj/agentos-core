"""Entry point of the frozen desktop sidecar `agentosd` (SPEC-P1.4): `agentosd serve …` is `agentos serve …`.

This folder has no `__init__.py` on purpose: `backend/` is on `sys.path` in tests, and a regular package named
`packaging` would shadow the PyPI `packaging` library that pip, pytest and PyInstaller import.
"""
from __future__ import annotations

import faulthandler
import multiprocessing
import signal
import sys

from app.cli import main

if __name__ == "__main__":
    # Process-pool workers (search indexing, SPEC-000) re-run this executable; freeze_support() turns them into
    # workers instead of a second server.
    multiprocessing.freeze_support()
    if hasattr(signal, "SIGUSR1"):  # macOS/Linux: `kill -USR1 <pid>` prints every thread's stack (a hang's cause)
        faulthandler.register(signal.SIGUSR1, all_threads=True)
    sys.exit(main())
