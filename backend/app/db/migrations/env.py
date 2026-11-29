"""Alembic environment for AgentOS' own tables.

Normally run by `init_db()` on startup (app/db/migrate.py passes a live connection in
`config.attributes["connection"]`). The `alembic` CLI also works from backend/ (alembic.ini) and connects
with DATABASE_URL. Only tables in app.db.models.all_metadata() are managed (the app's and its packages'): LangGraph checkpoint tables and
pgvector memory tables belong to their own libraries and are ignored.
"""
from alembic import context
from sqlalchemy import create_engine

from app.db.models import all_metadata

target_metadata = all_metadata()  # the app's tables + standalone packages' (D-33)


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table":
        return name in target_metadata.tables  # skip checkpoint / vector-store tables
    return True


def _configure(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        render_as_batch=True,  # SQLite can't ALTER most columns in place; batch mode recreates the table
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:  # started by init_db() with the app's own connection
        _configure(connection)
        return
    from app.db.postgres import SYNC_URL  # CLI use: connect with DATABASE_URL

    if not SYNC_URL:
        raise SystemExit("DATABASE_URL is not set.")
    engine = create_engine(SYNC_URL)
    with engine.connect() as conn:
        _configure(conn)


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) mode is not supported; run against a database.")
run_online()
