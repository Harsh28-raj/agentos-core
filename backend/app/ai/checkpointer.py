"""Chooses the LangGraph checkpointer that stores conversation + paused-approval state.

The API is fully async (ainvoke / astream_events), so only async savers work: the old sync
RedisSaver raised NotImplementedError on every async call.

CHECKPOINTER=auto (default) picks Postgres when DATABASE_URL is Postgres, else Redis when
REDIS_URL is set, else SQLite when DATABASE_URL is a SQLite file (desktop mode; stored in a separate
`<name>.checkpoints.db` next to it so checkpoint writes never lock the app's tables), else in-memory
(state is lost on restart - development only).
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver

from app.core import config
from app.db.postgres import IS_POSTGRES, IS_SQLITE, PSYCOPG_URL, SYNC_URL

logger = logging.getLogger(__name__)


def _choice() -> str:
    if config.CHECKPOINTER != "auto":
        return config.CHECKPOINTER
    if IS_POSTGRES:
        return "postgres"
    if config.REDIS_URL:
        return "redis"
    if IS_SQLITE and sqlite_checkpoint_path():
        return "sqlite"
    return "memory"


def sqlite_checkpoint_path(sync_url: str | None = None) -> Path | None:
    """`sqlite:///data/orbavel.db` -> `data/orbavel.checkpoints.db`; None for in-memory SQLite."""
    url = sync_url if sync_url is not None else SYNC_URL
    if not url.startswith("sqlite:///"):
        return None
    db = url[len("sqlite:///"):].split("?", 1)[0]
    if not db or db == ":memory:":
        return None
    path = Path(db)
    return path.with_name(f"{path.stem}.checkpoints.db")


@asynccontextmanager
async def open_checkpointer():
    """Yields (saver, kind). Falls back to memory with an error log if the store is unreachable."""
    kind = _choice()
    if kind == "postgres" and PSYCOPG_URL:
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import AsyncConnectionPool

            pool = AsyncConnectionPool(
                conninfo=PSYCOPG_URL,
                max_size=10,
                open=False,
                # Neon/managed Postgres drop idle connections: test each one before handing it
                # out, and retire idle ones, so the first chat after a quiet period works.
                check=AsyncConnectionPool.check_connection,
                max_idle=240,
                # prepare_threshold=0 is required behind PgBouncer (Neon pooled endpoints)
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            )
            await pool.open(wait=True, timeout=30)
            saver = AsyncPostgresSaver(pool)
            await saver.setup()
        except Exception as e:
            logger.error(f"Postgres checkpointer unavailable, falling back to memory: {e}")
            if "pool" in locals():
                await pool.close()
        else:
            try:
                logger.info("Checkpointer: Postgres")
                yield saver, "postgres"
                return
            finally:
                await pool.close()
    elif kind == "redis" and config.REDIS_URL:
        try:
            from langgraph.checkpoint.redis.aio import AsyncRedisSaver
            cm = AsyncRedisSaver.from_conn_string(config.REDIS_URL)
            saver = await cm.__aenter__()
            await saver.asetup()
        except Exception as e:
            logger.error(f"Redis checkpointer unavailable, falling back to memory: {e}")
        else:
            try:
                logger.info("Checkpointer: Redis")
                yield saver, "redis"
                return
            finally:
                await cm.__aexit__(None, None, None)

    elif kind == "sqlite" and (path := sqlite_checkpoint_path()):
        try:
            import aiosqlite
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

            path.parent.mkdir(parents=True, exist_ok=True)
            from app.db.sqlite_tuning import optimize_aiosqlite, tune_aiosqlite

            conn = await aiosqlite.connect(path)
            await tune_aiosqlite(conn)  # WAL: readers don't block the writer (SPEC-P0.3)
            saver = AsyncSqliteSaver(conn)
            await saver.setup()
        except Exception as e:
            logger.error(f"SQLite checkpointer unavailable, falling back to memory: {e}")
            if "conn" in locals():
                await conn.close()
        else:
            try:
                logger.info(f"Checkpointer: SQLite ({path})")
                yield saver, "sqlite"
                return
            finally:
                await optimize_aiosqlite(conn)
                await conn.close()

    logger.warning("Checkpointer: in-memory. Conversations and pending approvals are lost on restart.")
    yield MemorySaver(), "memory"
