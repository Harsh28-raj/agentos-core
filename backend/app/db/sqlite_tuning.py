"""SQLite connection settings shared by every local database (SPEC-P0.3, SPEC-000 "SQLite settings").

WAL lets readers run while one writer commits, `busy_timeout` makes a second writer wait instead of failing with
"database is locked", and `synchronous=NORMAL` is crash-safe in WAL mode while avoiding an fsync per commit.

Self-contained on purpose (standard library + SQLAlchemy only): collectors and search own their own SQLite files and
reuse these settings without importing app internals (D-33).
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger(__name__)

PRAGMAS: tuple[tuple[str, str], ...] = (
    ("journal_mode", "WAL"),
    ("synchronous", "NORMAL"),
    ("busy_timeout", "5000"),
    ("foreign_keys", "ON"),
    ("temp_store", "MEMORY"),
)


def _statements() -> list[str]:
    return [f"PRAGMA {name}={value}" for name, value in PRAGMAS]


def apply(dbapi_connection: Any) -> None:
    """Applies the pragmas to a DB-API connection (sqlite3, or SQLAlchemy's aiosqlite adapter)."""
    cursor = dbapi_connection.cursor()
    try:
        for statement in _statements():
            cursor.execute(statement)
    finally:
        cursor.close()


def install(engine: Engine | AsyncEngine) -> None:
    """Tunes every new connection of a SQLite engine. Does nothing for other databases."""
    sync_engine = engine.sync_engine if isinstance(engine, AsyncEngine) else engine
    if sync_engine.dialect.name != "sqlite":
        return
    event.listen(sync_engine, "connect", lambda dbapi_connection, _record: apply(dbapi_connection))


async def tune_aiosqlite(conn: Any) -> None:
    """Applies the pragmas to a raw `aiosqlite` connection (the LangGraph checkpointer opens its own)."""
    for statement in _statements():
        await conn.execute(statement)


async def optimize_async(engine: AsyncEngine | None) -> None:
    """`PRAGMA optimize` before shutdown (refreshes query-planner statistics). Never raises."""
    if engine is None or engine.dialect.name != "sqlite":
        return
    try:
        async with engine.connect() as conn:
            await conn.execute(text("PRAGMA optimize"))
    except Exception as e:  # shutdown must not fail because of housekeeping
        logger.warning(f"PRAGMA optimize failed: {e}")


async def optimize_aiosqlite(conn: Any) -> None:
    """`PRAGMA optimize` on a raw aiosqlite connection. Never raises."""
    try:
        await conn.execute("PRAGMA optimize")
    except Exception as e:
        logger.warning(f"PRAGMA optimize failed: {e}")
