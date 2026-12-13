"""Native libraries loaded once, on the main thread, before the app starts any other thread.

numpy's first import loads OpenBLAS, which starts its worker threads while Windows still holds the DLL loader lock.
Imported lazily on a worker thread (the first memory upload, 2026-12-13) that froze the whole backend: the import
never finished, and every later `Thread.start()` (each SQLite call, the search indexer) waited for the same lock, so
even `/health` stopped answering. One OpenBLAS thread is plenty for the memory store's small cosine products.
"""
from __future__ import annotations

import os

OPENBLAS_THREADS = "1"


def preload() -> None:
    """Call first at startup, on the main thread. An explicit OPENBLAS_NUM_THREADS from the environment wins."""
    os.environ.setdefault("OPENBLAS_NUM_THREADS", OPENBLAS_THREADS)
    import numpy  # noqa: F401  (the import is the point)
