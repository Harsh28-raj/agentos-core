"""Isolated, bounded worker processes for document extraction (SPEC-P4.2).

Each worker is a long-lived spawned process that serves one request at a time over a pipe. Every request has a hard
timeout: a worker that does not answer in time is killed and replaced on next use. Workers run with a memory cap and
below-normal priority (`isolation.py`), and silence third-party parser diagnostics so document fragments never reach
the app's logs. Admission is bounded: when every pending slot is taken, `extract()` fails fast with `ExtractionBusy`.
"""
from __future__ import annotations

import asyncio
import logging
import multiprocessing
import os
import threading
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnContext, SpawnProcess

from .isolation import WorkerJob, limit_current_process
from .text import EXTRACTION_KINDS, ExtractionError, ExtractionKind, ExtractionLimits, extract_text

Handler = Callable[[bytes, ExtractionKind, ExtractionLimits], str]
_Request = tuple[bytes, ExtractionKind, ExtractionLimits]

_STOP_WAIT_S = 2.0
_KILL_WAIT_S = 5.0
# Starting a worker (a new interpreter importing the parsers) is not part of a document's time limit
_START_WAIT_S = 60.0
_READY = ("ready", "")
_FAILED = "Could not read the document."
_TIMED_OUT = "Reading the document took too long."
_OUT_OF_MEMORY = "Document needs too much memory to read."


class ExtractionBusy(RuntimeError):
    """All worker and pending-task slots are occupied."""


def _default_workers() -> int:
    return max(1, min(2, (os.cpu_count() or 1) - 1))


@dataclass(frozen=True, slots=True)
class PoolOptions:
    """Worker count, admission bound, and the hard per-task time and per-worker memory limits."""

    max_workers: int = field(default_factory=_default_workers)
    max_pending: int = 8
    task_timeout_s: float = 30.0
    memory_limit_bytes: int = 768 * 1024 * 1024

    def __post_init__(self) -> None:
        if self.max_workers < 1 or self.max_pending < self.max_workers:
            raise ValueError("Pool limits must be positive and pending must cover all workers")
        if self.task_timeout_s <= 0 or self.memory_limit_bytes < 64 * 1024 * 1024:
            raise ValueError("Task timeout must be positive and the memory limit at least 64 MiB")


# worker process --------------------------------------------------------------------------------------------------------
def _silence_diagnostics() -> None:
    """Parser warnings can quote document text; the worker's stderr goes to the app log, so drop them all."""
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")


def _serve(conn: Connection, handler: Handler, memory_limit_bytes: int) -> None:
    _silence_diagnostics()
    limit_current_process(memory_limit_bytes)
    conn.send(_READY)
    while True:
        try:
            request = conn.recv()
        except (EOFError, OSError):
            return
        if request is None:
            return
        try:
            reply: tuple[str, str] = ("ok", handler(*request))
        except ExtractionError as exc:
            reply = ("error", str(exc))
        except MemoryError:
            conn.send(("fatal", _OUT_OF_MEMORY))
            return  # the interpreter may be left in a bad state: the parent replaces this worker
        except Exception:  # noqa: BLE001 - parser failures must not leak details or kill the worker
            reply = ("error", _FAILED)
        conn.send(reply)


# parent side -----------------------------------------------------------------------------------------------------------
def _is_ready(conn: Connection) -> bool:
    """Waits for a new worker's start-up, so the task timeout measures only the document."""
    try:
        return conn.poll(_START_WAIT_S) and conn.recv() == _READY
    except (EOFError, OSError):
        return False


class _Worker:
    """One worker process, started lazily and restarted after a timeout or crash. Used by one thread at a time;
    `kill()` may be called from any thread to abort a running request."""

    def __init__(self, context: SpawnContext, handler: Handler, options: PoolOptions) -> None:
        self._context, self._handler, self._options = context, handler, options
        self._process: SpawnProcess | None = None
        self._conn: Connection | None = None
        self._job: WorkerJob | None = None
        self._lock = threading.Lock()

    def _start(self) -> Connection:
        parent, child = self._context.Pipe(duplex=True)
        process = self._context.Process(target=_serve, args=(child, self._handler, self._options.memory_limit_bytes),
                                        name="search-extract", daemon=True)
        process.start()
        child.close()
        try:
            job = WorkerJob(process.pid or 0, self._options.memory_limit_bytes)  # before the first document is sent
        except BaseException:
            process.kill()
            process.join(_KILL_WAIT_S)
            parent.close()
            raise
        with self._lock:
            self._process, self._conn, self._job = process, parent, job
        if not _is_ready(parent):
            self.dispose()
            raise ExtractionError(_FAILED)
        return parent

    def run(self, request: _Request) -> str:
        """Blocking: send one request and wait at most `task_timeout_s` for the answer."""
        conn = self._conn if self._process is not None and self._process.is_alive() else None
        if conn is None:
            self.dispose()
            conn = self._start()
        try:
            conn.send(request)
            if not conn.poll(self._options.task_timeout_s):
                self.dispose()
                raise ExtractionError(_TIMED_OUT)
            status, value = conn.recv()
        except (EOFError, OSError):
            self.dispose()  # crashed, killed for memory, or stopped by the pool
            raise ExtractionError(_FAILED) from None
        if status == "fatal":
            self.dispose()
        if status != "ok":
            raise ExtractionError(value)
        return value

    def kill(self) -> None:
        with self._lock:
            process = self._process
        if process is not None and process.is_alive():
            process.kill()

    def dispose(self) -> None:
        with self._lock:
            process, conn, job = self._process, self._conn, self._job
            self._process = self._conn = self._job = None
        if process is not None:
            if process.is_alive() and conn is not None:
                try:
                    conn.send(None)
                except OSError:
                    pass
                process.join(_STOP_WAIT_S)
            if process.is_alive():
                process.kill()
            process.join(_KILL_WAIT_S)
            process.close()
        if conn is not None:
            conn.close()
        if job is not None:
            job.close()


class ExtractionPool:
    """Bounded extraction in isolated worker processes, owned by one running asyncio loop."""

    def __init__(self, options: PoolOptions | None = None, *, handler: Handler = extract_text) -> None:
        """`handler` must be a picklable module-level function; it runs inside the workers (tests inject one)."""
        self._options = options or PoolOptions()
        self._loop = asyncio.get_running_loop()
        context = multiprocessing.get_context("spawn")
        self._workers = [_Worker(context, handler, self._options) for _ in range(self._options.max_workers)]
        self._idle: asyncio.Queue[_Worker] = asyncio.Queue()
        for worker in self._workers:
            self._idle.put_nowait(worker)
        self._free_slots = self._options.max_pending
        self._tasks: set[asyncio.Task[str]] = set()
        self._closed = False

    def _check_loop(self) -> None:
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("Extraction pool must be used on its owning event loop")

    def _finished(self, task: asyncio.Task[str]) -> None:
        self._tasks.discard(task)
        self._free_slots += 1
        if not task.cancelled():
            task.exception()  # retrieved even when the caller was cancelled, so nothing is logged as unhandled

    async def extract(self, data: bytes, kind: ExtractionKind, limits: ExtractionLimits | None = None) -> str:
        """Extract in a worker, or raise `ExtractionBusy` at once when the queue is full. Cancelling the caller does
        not free its slot until the worker has finished the request."""
        self._check_loop()
        if self._closed:
            raise RuntimeError("Extraction pool is closed")
        limits = limits or ExtractionLimits()
        if kind not in EXTRACTION_KINDS:
            raise ExtractionError("Unsupported document type.")
        if len(data) > limits.max_input_bytes:
            raise ExtractionError("Document is too large.")
        if self._free_slots == 0:
            raise ExtractionBusy("Extraction queue is full")
        self._free_slots -= 1
        task = self._loop.create_task(self._run((data, kind, limits)))
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return await asyncio.shield(task)

    async def _run(self, request: _Request) -> str:
        worker = await self._idle.get()
        try:
            if self._closed:
                raise RuntimeError("Extraction pool is closed")
            return await asyncio.to_thread(worker.run, request)
        finally:
            self._idle.put_nowait(worker)

    async def close(self) -> None:
        """Stop admission, abort running requests, and stop every worker. Safe to call more than once."""
        self._check_loop()
        self._closed = True
        for worker in self._workers:
            worker.kill()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        await asyncio.gather(*(asyncio.to_thread(w.dispose) for w in self._workers))
