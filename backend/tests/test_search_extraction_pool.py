"""Isolated extraction workers: hard timeout, memory cap, crash recovery, admission and shutdown (SPEC-P4.2).

The handler below runs inside spawned workers, so it must be a module-level function of an importable module.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time

import pytest

from app.search.extract import worker
from app.search.extract.text import ExtractionError, ExtractionLimits


def _echo_unless_told(data: bytes, _kind: str, _limits: ExtractionLimits) -> str:
    if data == b"hang":
        time.sleep(3600)
    if data == b"crash":
        os._exit(3)
    if data == b"allocate":
        hog = bytearray(1024 * 1024 * 1024)  # 1 GiB, far over the 256 MiB cap below
        return str(len(hog))
    if data == b"boom":
        raise RuntimeError("parser internals with secret document text")
    return data.decode()


def _pool(**options) -> worker.ExtractionPool:
    defaults = {"max_workers": 1, "max_pending": 2, "task_timeout_s": 20.0}
    return worker.ExtractionPool(worker.PoolOptions(**{**defaults, **options}), handler=_echo_unless_told)


def test_real_worker_extracts_text_and_reports_safe_errors():
    async def run():
        pool = worker.ExtractionPool(worker.PoolOptions(max_workers=1, max_pending=2))
        try:
            assert await pool.extract("hello café".encode(), "text") == "hello café"
            with pytest.raises(ExtractionError, match="PDF"):
                await pool.extract(b"not a pdf", "pdf")
        finally:
            await pool.close()
        with pytest.raises(RuntimeError, match="closed"):
            await pool.extract(b"test", "text")
        await pool.close()  # idempotent

    asyncio.run(run())


def test_hung_parser_is_killed_at_the_timeout_and_the_worker_is_replaced():
    async def run():
        pool = _pool(task_timeout_s=1.0)
        try:
            started = time.monotonic()
            with pytest.raises(ExtractionError, match="too long"):
                await pool.extract(b"hang", "text")
            assert time.monotonic() - started < 15
            assert await pool.extract(b"still works", "text") == "still works"
        finally:
            await pool.close()

    asyncio.run(run())


def test_crashed_worker_gives_a_safe_error_and_is_replaced():
    async def run():
        pool = _pool()
        try:
            with pytest.raises(ExtractionError, match="Could not read the document"):
                await pool.extract(b"crash", "text")
            with pytest.raises(ExtractionError, match="Could not read the document") as caught:
                await pool.extract(b"boom", "text")
            assert "secret" not in str(caught.value)
            assert await pool.extract(b"after", "text") == "after"
        finally:
            await pool.close()

    asyncio.run(run())


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS does not enforce RLIMIT_AS")
def test_memory_cap_stops_a_runaway_parser():
    async def run():
        pool = _pool(memory_limit_bytes=256 * 1024 * 1024)
        try:
            with pytest.raises(ExtractionError, match="memory|Could not read"):
                await pool.extract(b"allocate", "text")
            assert await pool.extract(b"recovered", "text") == "recovered"
        finally:
            await pool.close()

    asyncio.run(run())


def test_cancelled_caller_keeps_its_slot_until_the_worker_finishes():
    async def run():
        pool = _pool(max_pending=1, task_timeout_s=2.0)
        try:
            first = asyncio.create_task(pool.extract(b"hang", "text"))
            await asyncio.sleep(0)
            with pytest.raises(worker.ExtractionBusy):
                await pool.extract(b"second", "text")
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            with pytest.raises(worker.ExtractionBusy):
                await pool.extract(b"second", "text")
            deadline = time.monotonic() + 30
            while True:  # the hung request times out, then its slot is released
                try:
                    assert await pool.extract(b"second", "text") == "second"
                    break
                except worker.ExtractionBusy:
                    assert time.monotonic() < deadline
                    await asyncio.sleep(0.1)
        finally:
            await pool.close()

    asyncio.run(run())


def test_close_aborts_a_running_request_promptly():
    async def run():
        pool = _pool(task_timeout_s=600.0)
        running = asyncio.create_task(pool.extract(b"hang", "text"))
        await asyncio.sleep(3)  # let the worker start and receive the request
        started = time.monotonic()
        await pool.close()
        assert time.monotonic() - started < 15
        with pytest.raises((ExtractionError, RuntimeError)):
            await running

    asyncio.run(run())


def test_invalid_submissions_are_rejected_without_starting_a_worker():
    async def run():
        pool = _pool()
        try:
            with pytest.raises(ExtractionError, match="Unsupported"):
                await pool.extract(b"x", "other")
            with pytest.raises(ExtractionError, match="too large"):
                await pool.extract(b"123", "text", ExtractionLimits(max_input_bytes=2))
            assert all(w._process is None for w in pool._workers)
        finally:
            await pool.close()

    asyncio.run(run())


@pytest.mark.parametrize("args", [
    {"max_workers": 0}, {"max_pending": 0}, {"max_workers": 2, "max_pending": 1},
    {"task_timeout_s": 0}, {"memory_limit_bytes": 1024},
])
def test_invalid_pool_limits_are_rejected(args):
    with pytest.raises(ValueError):
        worker.PoolOptions(**{"max_workers": 1, **args})
