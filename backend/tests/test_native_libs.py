"""numpy (OpenBLAS) is loaded on the main thread at startup with one BLAS thread, never first on a worker thread
(that deadlocked the Windows backend on the first memory upload, 2026-12-13)."""
from __future__ import annotations

import sys

from app.core import native_libs


def test_preload_loads_numpy_with_one_blas_thread(monkeypatch):
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    native_libs.preload()
    assert "numpy" in sys.modules
    import os
    assert os.environ["OPENBLAS_NUM_THREADS"] == native_libs.OPENBLAS_THREADS


def test_an_explicit_setting_wins(monkeypatch):
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "4")
    native_libs.preload()
    import os
    assert os.environ["OPENBLAS_NUM_THREADS"] == "4"


def test_startup_preloads_before_anything_else(monkeypatch):
    import asyncio

    from app import main
    order = []
    monkeypatch.setattr(main.native_libs, "preload", lambda: order.append("preload"))

    async def init_db():
        order.append("init_db")
        raise RuntimeError("stop here")  # only the order matters
    monkeypatch.setattr(main, "init_db", init_db)

    async def start():
        async with main.lifespan(main.app):
            pass
    try:
        asyncio.run(start())
    except RuntimeError:
        pass
    assert order == ["preload", "init_db"]
