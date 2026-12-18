"""Applies Alembic migrations on startup (called by init_db through AsyncConnection.run_sync).

Databases created before Alembic (tables present, no `alembic_version`) are first brought up to the baseline:
missing baseline tables are created and late audit columns added, then the database is stamped as revision 0001.
After that every database is upgraded to the latest revision. Only the app's own tables are touched.
"""
import logging
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.db.migrations import baseline

logger = logging.getLogger(__name__)
MIGRATIONS = Path(__file__).resolve().parent / "migrations"
BASELINE_REVISION = "0001"


def alembic_config(connection=None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def _adopt_pre_alembic_database(connection) -> None:
    tables = set(sa.inspect(connection).get_table_names())
    op = Operations(MigrationContext.configure(connection, opts={"render_as_batch": True}))
    for name, create in baseline.TABLES.items():
        if name not in tables:
            create(op)
    inspector = sa.inspect(connection)  # fresh: the cache doesn't know the tables created above
    for table, columns in baseline.LATE_COLUMNS.items():
        present = {c["name"] for c in inspector.get_columns(table)}
        for name, type_ in columns:
            if name not in present:
                with op.batch_alter_table(table) as batch:
                    batch.add_column(sa.Column(name, type_, nullable=True))
    command.stamp(alembic_config(connection), BASELINE_REVISION)
    logger.info("Existing database adopted by Alembic at the baseline revision.")


def migrate(connection) -> None:
    """Brings the database to the latest revision. `connection` is a synchronous SQLAlchemy Connection."""
    tables = set(sa.inspect(connection).get_table_names())
    if "alembic_version" not in tables and tables & set(baseline.TABLES):
        _adopt_pre_alembic_database(connection)
    command.upgrade(alembic_config(connection), "head")
