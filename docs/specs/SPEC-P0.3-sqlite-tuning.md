# SPEC-P0.3: SQLite connection tuning

**Step:** P0.3 · **Status:** done · **FINAL_PLAN:** §3 (storage), §11 (budgets) · **Decisions:** D-25, D-39 · **Arch:** SPEC-000 "SQLite settings"

## Goal
Every SQLite connection the backend opens (app DB async + sync engines, checkpoint DB) uses the same tuned settings,
so chat, the scheduler (P1.8) and background writers don't block each other or fail with "database is locked", and
single-row commits are fast.

## Non-goals
Postgres/Redis (server mode) unchanged. Collector and search databases reuse this module when they are built
(P1.8, P4.1). No schema change.

## Contract
`app/db/sqlite_tuning.py` (no imports from `app/*`, so self-contained packages can copy or depend on it):
- `PRAGMAS: tuple[tuple[str, str], ...]` = `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`,
  `foreign_keys=ON`, `temp_store=MEMORY`.
- `apply(dbapi_connection)`: runs the pragmas on a DB-API connection (sqlite3 or SQLAlchemy's aiosqlite adapter).
- `install(engine)`: registers `apply` on the engine's `connect` event (accepts `Engine` or `AsyncEngine`; no-op for
  non-SQLite engines).
- `async tune_aiosqlite(conn)`: same pragmas for a raw `aiosqlite` connection (checkpointer).
- `async optimize_async(engine)` / `async optimize_aiosqlite(conn)`: `PRAGMA optimize`, errors logged, never raised.

Wiring: `app/db/postgres.py` installs on both engines when `IS_SQLITE`; `app/ai/checkpointer.py` uses
`tune_aiosqlite` and optimizes before closing; `app/main.py` lifespan optimizes the app DB on shutdown (`try/finally`).

## Design notes
- In-memory databases ignore WAL (SQLite reports `memory`); that is fine.
- `journal_mode=WAL` persists in the file; repeating it per connection is cheap and covers files created elsewhere.
- `synchronous=NORMAL` in WAL mode is durable across application crashes; a power cut can lose the last commits but
  never corrupts the file (SQLite docs). Acceptable for a desktop assistant; checkpoints are rewritten per step.

## Tests (`tests/test_sqlite_tuning.py`)
- pragmas applied on a sync engine and on an async (aiosqlite) engine: `journal_mode=wal`, `busy_timeout=5000`,
  `foreign_keys=1`, `synchronous=1`.
- `tune_aiosqlite` applies them to a raw aiosqlite connection.
- `install` on a non-SQLite engine is a no-op.
- concurrency: a reader keeps reading while a writer holds a write transaction (WAL), no `OperationalError`.
- the app's own engine (test suite runs on SQLite) has the pragmas.

## Acceptance criteria
- [x] All SQLite connections tuned (app async, app sync, checkpoints).
- [x] `PRAGMA optimize` on shutdown for the app DB and the checkpoint DB.
- [x] Full test suite green; before/after timing recorded in the commit message.
