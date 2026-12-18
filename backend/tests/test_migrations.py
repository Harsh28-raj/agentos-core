"""Alembic migrations (app/db/migrate.py, app/db/migrations/)."""
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.db.migrate import BASELINE_REVISION, migrate
from app.db.migrations import baseline
from app.db.models import Base, all_metadata

OWN_TABLES = set(baseline.TABLES)


def _engine(tmp_path):
    return sa.create_engine(f"sqlite:///{tmp_path / 'orbavel.db'}")


def _migrate(engine):
    with engine.begin() as conn:
        migrate(conn)


def _version(engine) -> str:
    with engine.connect() as conn:
        return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()


def test_fresh_database_gets_all_tables_and_a_second_run_is_a_no_op(tmp_path):
    engine = _engine(tmp_path)
    _migrate(engine)
    _migrate(engine)
    tables = set(sa.inspect(engine).get_table_names())
    assert OWN_TABLES <= tables and "alembic_version" in tables
    assert _version(engine) is not None


def test_models_match_the_migrations(tmp_path):
    """A model change without a matching migration fails here: run `alembic revision --autogenerate`."""
    engine = _engine(tmp_path)
    _migrate(engine)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), all_metadata())
    assert diff == []


def test_pre_alembic_database_is_adopted_without_losing_data(tmp_path):
    engine = _engine(tmp_path)
    # A database from before Alembic: created by create_all, an old episodic_logs without the late audit
    # columns, and one table (turn_metrics) that never got created.
    with engine.begin() as conn:
        # only baseline tables could exist before Alembic (later tables come from later revisions)
        Base.metadata.create_all(conn, tables=[t for name, t in Base.metadata.tables.items()
                                              if name in OWN_TABLES and name not in {"episodic_logs", "turn_metrics"}])
        conn.execute(sa.text("CREATE TABLE episodic_logs (id INTEGER PRIMARY KEY, thread_id VARCHAR NOT NULL, "
                             "run_id VARCHAR NOT NULL, tool_name VARCHAR, tool_input JSON, tool_output JSON, "
                             "reasoning_steps JSON, status VARCHAR NOT NULL, latency_ms FLOAT, created_at DATETIME)"))
        conn.execute(sa.text("INSERT INTO users (email, hashed_password) VALUES ('a@example.com', 'x')"))
        conn.execute(sa.text("INSERT INTO episodic_logs (thread_id, run_id, status) VALUES ('t', 'r', 'done')"))

    _migrate(engine)

    inspector = sa.inspect(engine)
    assert "turn_metrics" in inspector.get_table_names()
    columns = {c["name"] for c in inspector.get_columns("episodic_logs")}
    assert {"action_taken", "original_args", "modified_args", "human_feedback"} <= columns
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT email FROM users")).scalar() == "a@example.com"
        assert conn.execute(sa.text("SELECT status FROM episodic_logs")).scalar() == "done"
    assert _version(engine) >= BASELINE_REVISION


def test_other_tables_are_left_alone(tmp_path):
    """LangGraph checkpoint / vector-store tables belong to their libraries, not to these migrations."""
    engine = _engine(tmp_path)
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE checkpoints (thread_id TEXT, checkpoint BLOB)"))
        conn.execute(sa.text("INSERT INTO checkpoints VALUES ('t1', x'00')"))
    _migrate(engine)
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM checkpoints")).scalar() == 1
