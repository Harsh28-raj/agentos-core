"""SPEC-P0.3: every SQLite connection gets WAL, busy_timeout, synchronous=NORMAL and foreign keys."""
from __future__ import annotations

import asyncio
import threading

import aiosqlite
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import sqlite_tuning

EXPECTED = {"journal_mode": "wal", "busy_timeout": 5000, "foreign_keys": 1, "synchronous": 1}


def _read_pragmas(conn) -> dict:
    return {name: conn.execute(text(f"PRAGMA {name}")).scalar() for name in EXPECTED}


def test_sync_engine_is_tuned(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/a.db")
    sqlite_tuning.install(engine)
    with engine.connect() as conn:
        assert _read_pragmas(conn) == EXPECTED
    engine.dispose()


def test_async_engine_is_tuned(tmp_path):
    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/b.db")
        sqlite_tuning.install(engine)
        async with engine.connect() as conn:
            values = await conn.run_sync(lambda sync_conn: _read_pragmas(sync_conn))
        await sqlite_tuning.optimize_async(engine)
        await engine.dispose()
        return values

    assert asyncio.run(run()) == EXPECTED


def test_raw_aiosqlite_connection_is_tuned(tmp_path):
    async def run():
        conn = await aiosqlite.connect(tmp_path / "c.db")
        try:
            await sqlite_tuning.tune_aiosqlite(conn)
            values = {}
            for name in EXPECTED:
                async with conn.execute(f"PRAGMA {name}") as cursor:
                    values[name] = (await cursor.fetchone())[0]
            await sqlite_tuning.optimize_aiosqlite(conn)
            return values
        finally:
            await conn.close()

    assert asyncio.run(run()) == EXPECTED


def test_install_ignores_other_databases():
    engine = create_engine("postgresql+psycopg://u:p@localhost/db")  # never connects
    sqlite_tuning.install(engine)  # must not register anything or raise
    assert engine.dialect.name == "postgresql"


def test_optimize_never_raises_on_closed_connection(tmp_path):
    async def run():
        conn = await aiosqlite.connect(tmp_path / "d.db")
        await conn.close()
        await sqlite_tuning.optimize_aiosqlite(conn)

    asyncio.run(run())


def test_reader_is_not_blocked_by_open_write_transaction(tmp_path):
    """WAL: a reader sees the last committed data while a writer holds an uncommitted transaction."""
    engine = create_engine(f"sqlite:///{tmp_path}/e.db")
    sqlite_tuning.install(engine)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)"))
        conn.execute(text("INSERT INTO t (v) VALUES ('committed')"))

    writer_ready, reader_done = threading.Event(), threading.Event()

    def writer():
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO t (v) VALUES ('pending')"))
            writer_ready.set()
            reader_done.wait(5)

    thread = threading.Thread(target=writer)
    thread.start()
    assert writer_ready.wait(5)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM t")).scalar() == 1
    finally:
        reader_done.set()
        thread.join()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM t")).scalar() == 2
    engine.dispose()


@pytest.mark.parametrize("engine_name", ["engine", "sync_engine"])
def test_app_engines_are_tuned(engine_name):
    """The test suite runs the app on a SQLite file, so the app's own engines must carry the settings."""
    from app.db import postgres

    if not postgres.IS_SQLITE:
        pytest.skip("app is not on SQLite")
    engine = getattr(postgres, engine_name)
    if engine_name == "engine":
        async def run():
            async with engine.connect() as conn:
                return await conn.run_sync(lambda sync_conn: _read_pragmas(sync_conn))
        values = asyncio.run(run())
    else:
        with engine.connect() as conn:
            values = _read_pragmas(conn)
    assert values == EXPECTED
