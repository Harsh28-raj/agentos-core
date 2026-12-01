# SPEC-P1.8: Core scheduler + system collector

**Step:** P1.8 · **Status:** done · **FINAL_PLAN:** §3 rule 7, §6.2 · **Decisions:** D-33, D-40 · **Arch:** SPEC-000
("Concurrency model", "Storage layout", "SQLite settings") · **Builds on:** SPEC-P0.3

## Goal
The daemon runs periodic background jobs, and it records host metrics into its own `collectors.db`, kept for 30
days: CPU, RAM, disks and battery every 30 s; the top processes every 5 min (D-40: a process scan is too expensive for
30 s). Health (P2.5) and Morning Brief (P6.5) read this data later.

## Non-goals
- No HTTP endpoint or UI for samples (Health extension, P2.5). No rules or alerts (P2.5).
- App-usage collector (P6.4) and extension-registered jobs (P3) come later, using the same registry.
- No cron expressions or persisted schedules: intervals only, state lives in memory.
- Server mode does not collect anything by default (the Render demo must not record its host).

## User flows (end to end)
1. Desktop daemon starts → lifespan opens `<data dir>/collectors.db` (WAL, tuned) → creates the schema if missing →
   registers the collector jobs → starts the scheduler → `/health` and chat work as before (nothing blocks startup).
2. Every 30 s (+ up to 5 s jitter) the `system.sample` job reads psutil in a worker thread and buffers the sample;
   the buffer is written in one transaction every 10 samples (≈ 5 min) or when the oldest sample is 5 min old.
   The first run only primes psutil's CPU counters and stores nothing (its CPU values would be 0).
3. Every 5 min (+ up to 30 s jitter) the `system.processes` job scans all processes in a worker thread and writes the
   top 5 by CPU plus the top 5 by memory (one row each) in one transaction. Their CPU % is the average over the 5
   minutes since the previous scan (the first scan primes only).
4. Once a day the `collectors.retention` job deletes samples older than 30 days.
5. Daemon stops → scheduler cancels its job loops and running jobs → the buffer is flushed → `PRAGMA optimize` →
   engine disposed. Nothing outlives the lifespan.

Failure paths: a job that raises is logged with a traceback and runs again on its next tick (the scheduler keeps
going). A tick that arrives while the same job is still running is skipped and counted. A failed batch write keeps
the rows buffered (bounded at 1,000, the oldest are dropped first) and retries on the next run. A drive or process that
psutil cannot read is skipped. No battery → `battery_percent = None`.

## CRUD matrix
| Entity | Create | Read | Update | Delete | Who / scope |
|---|---|---|---|---|---|
| `system_samples` row | `system.sample` job (batched) | `CollectorStore.latest_system_sample()`, `system_samples_between()` | never | `collectors.retention` (older than 30 days) | host-level data of the single local user's PC; no `user_id` (one desktop user, D-1); never collected in server mode by default |
| `process_samples` row | `system.processes` job (per scan) | `latest_process_snapshot()`, `process_snapshots_between()` | never | `collectors.retention` | same |

## Contract
**Scheduler** (`app/scheduler/scheduler.py`, no app imports):
- `Job` Protocol: `async def run(self) -> None`.
- `Scheduler(*, sleep=asyncio.sleep, uniform=random.uniform)` (clock and randomness injected for tests).
- `register(name, job, interval_s, jitter_s=0.0)`: `ValueError` for a duplicate name, `interval_s <= 0` or
  `jitter_s < 0`.
  Registering after `start()` starts the job's loop at once.
- `async start()` (one asyncio task per job), `async stop(timeout_s=5.0)` (cancels loops and running jobs, waits up to
  `timeout_s`), `jobs() -> dict[str, JobState]` with `runs`, `failures`, `skipped`, `is_running`.
- Timing: first run after `uniform(0, jitter_s)`, then every `interval_s + uniform(0, jitter_s)` seconds. A job runs in its
  own task, so a slow job never delays other jobs or its own tick counting.

**Lifespan glue** (`app/scheduler/lifespan.py`): `background_jobs(db_path=None, *, system=None, processes=None)`,
an async context manager yielding `Background(scheduler, collectors)`. `main.py` uses it only when
`config.SCHEDULER_ENABLED` (else `nullcontext()`, no flag argument) and stores the result in `app.state.background`. Default `db_path` = `app.platform.current().ensure_dirs() / "collectors.db"`.

**Collectors package** (`app/collectors/`, self-contained: stdlib, `sqlalchemy`, `anyio`, `psutil` only):
- `Collector` Protocol: `name: str`, `async def collect() -> T | None` (`None` = nothing to store this time).
- `SystemCollector(ps=None, *, now=utc_now)` → `SystemSample`; `ProcessCollector(ps=None, *, top_n=5, now=utc_now)` →
  `ProcessSnapshot(ts, processes)`. psutil is imported lazily unless injected (tests pass a fake).
- `CollectorStore(engine)`: `create_schema()`, `async insert_system_samples(rows)`,
  `async insert_process_snapshots(snaps)`, `async purge_older_than(cutoff, batch_rows=5000)` (every table, bounded
  batches so the write lock is never held long),
  `latest_system_sample()`, `system_samples_between(start, end, limit=None)`, `latest_process_snapshot()`,
  `process_snapshots_between(start, end)` (sync reads, half-open `[start, end)`, oldest first; call them in a thread
  from async code), `async optimize()`. All writes go through one `asyncio.Lock` (one writer per file).
- `BatchPolicy(max_rows=10, max_age_s=300.0, max_buffered=1000)`; `BatchWriter(sink, policy, clock=time.monotonic)`:
  `add(item)`, `flush()`.
- `CollectorOptions(retention_days=30, system_batch=BatchPolicy(), now=utc_now)`;
  `CollectorsRuntime.open(engine, *, system=None, processes=None, options=None)`:
  `jobs() -> tuple[ScheduledJob(name, job, interval_s, jitter_s), ...]` = `system.sample` (30 s, jitter 5 s),
  `system.processes` (300 s, jitter 30 s), `collectors.retention` (1 day, jitter 60 s); `store`; `async aclose()`
  (flush + optimize).
  The package never imports `app.scheduler`: the host maps `ScheduledJob` onto its scheduler.

**Config:** `SCHEDULER_ENABLED` (bool; default `true` in desktop mode, `false` in server mode).

## Data model
File `<data dir>/collectors.db` (SPEC-000), owned by the collectors package (`metadata.create_all`, no Alembic: the
app's migrations never see it). The app creates the sync engine and calls `app.db.sqlite_tuning.install()` on it.

`system_samples`: `id` INTEGER PK · `ts` INTEGER (Unix seconds, UTC) **indexed** (`ix_system_samples_ts`) ·
`cpu_percent` REAL · `ram_percent` REAL · `ram_used_bytes` / `ram_total_bytes` INTEGER · `disks` JSON
(`[{mount, total_bytes, used_bytes, percent}]`, fixed drives only) · `battery_percent` REAL NULL ·
`battery_plugged` BOOLEAN NULL. 2,880 rows/day, ≈ 86k rows at the 30-day cap.

`process_samples`: `id` INTEGER PK · `ts` INTEGER **indexed** (`ix_process_samples_ts`; one value per scan) · `pid`
INTEGER · `name` VARCHAR(260) · `cpu_percent` REAL (average since the previous scan, normalised to the whole machine
like Task Manager) · `rss_bytes` INTEGER. ≤ 10 rows per scan, ≤ 2,880 rows/day.
Whole file at the cap: ≈ 20–30 MB.

## Design
| Module | Single responsibility |
|---|---|
| `scheduler/scheduler.py` | Generic job registry and loops (interval, jitter, overlap skip, error isolation, stop) |
| `scheduler/lifespan.py` | App glue: opens `collectors.db`, tunes it, registers collector jobs, starts/stops |
| `collectors/base.py` | `Collector` Protocol, `ScheduledJob` |
| `collectors/system.py` | psutil → `SystemSample` / `ProcessSnapshot` (pure mapping, psutil injected, priming) |
| `collectors/models.py` | Table definitions + sample dataclasses |
| `collectors/store.py` | SQL for the collectors file (writes serialised, reads) |
| `collectors/writer.py` | Generic buffer → batch flush (size/age), bounded, keeps rows on failure |
| `collectors/jobs.py` | `CollectJob` (collect → buffer), `RetentionJob`, `CollectorsRuntime` |

Open/closed: a new collector is a new `Collector` + a table in `models.py` + one `CollectJob` in `CollectorsRuntime`
(the process collector was added exactly this way); the scheduler is unchanged. The only cross-package dependency is the injected engine.

## Concurrency, caching, performance
- psutil calls and SQLite statements run in `anyio.to_thread` (never on the event loop). Measured on the dev machine
  (Windows 11, ≈ 300 processes): system totals < 1 ms; a full process scan ≈ 0.85 s wall when idle and 3.5–5.5 s CPU
  under load, because about half the processes (services) deny the fast path and psutil then queries the whole
  system once per such process. Hence 5 min for processes (≈ 0.3 % of one core) instead of 30 s (≥ 3 %), D-40.
  Batch insert of 10 rows ≈ 15 ms.
- One writer per file (lock); WAL means reads from later steps never block it. Buffer bounded at 1,000 rows.
- psutil (BSD-3-Clause, ≈ 1 MB installed) is imported lazily on the first sample, not at app import.
- Startup: no blocking work besides `create_all` (one-time DDL) in a thread.

## Security and privacy
Host metrics only: process names and PIDs, no command lines, window titles, paths or user names. Data stays on the
PC in the data root. Off by default in server mode, so a shared server never records its host. No endpoint exposes it
in this step; P2.5 adds reads behind `get_current_user`.

## Tests
- `tests/test_scheduler.py`: interval (delays passed to the fake sleep), jitter bounds (first delay in
  `[0, jitter]`, later in `[interval, interval + jitter]`), overlap skip (blocked job → `skipped` grows, no second
  run), error isolation (failing job keeps running, other jobs unaffected), clean stop (loops and a running job are
  cancelled, `stop()` returns), register validation, register after start.
- `tests/test_collectors.py`: sample shapes from a fake psutil (fixed drives only, unreadable drive skipped, no
  battery → None, top-N by CPU ∪ top-N by memory, CPU normalised, pid 0 skipped, first call primes and returns None
  for both collectors); batching (flush
  at size, at age, keeps rows on sink failure, bounded); store round-trip for both tables, retention deletes only old
  rows in every table, purge in bounded batches, read functions (latest, range, limit, empty); runtime jobs + `aclose` flushes; `background_jobs` end to end with a fake collector
  and a temp file (WAL on, rows written on stop).
- `tests/test_package_boundaries.py`: `collectors` added (stdlib + sqlalchemy, anyio, psutil).
- Server mode: `config.SCHEDULER_ENABLED` is false in the test env and the app lifespan sets
  `app.state.background = None`.

## Acceptance criteria
- [x] One scheduler per process, started and stopped by the lifespan, only when `SCHEDULER_ENABLED`.
- [x] Jitter, no overlap, errors isolated and logged, cancellable on shutdown.
- [x] System collector every 30 s and process collector every 5 min into `collectors.db`, batched, indexed by `ts`,
  30-day retention job.
- [x] Collectors package self-contained (boundary test), engine injected and tuned by the app.
- [x] `SCHEDULER_ENABLED` documented (config.py, `.env.example`, CONFIGURATION.md); psutil pinned `==7.2.2`.
- [x] Lint + full test suite green.
