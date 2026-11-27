"""Schema of revision 0001 (the tables as they were when Alembic was introduced), one function per table.

Used by versions/0001_baseline.py, and by app/db/migrate.py to bring a database created before Alembic up to
this baseline before it is stamped. Never edit these after release: change the schema with a new revision.
"""
import sqlalchemy as sa


def _chat_threads(op) -> None:
    op.create_table('chat_threads',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('thread_id', sa.String(), nullable=False),
    sa.Column('title', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'thread_id', name='uq_user_thread')
    )
    with op.batch_alter_table('chat_threads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chat_threads_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_chat_threads_updated_at'), ['updated_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_chat_threads_user_id'), ['user_id'], unique=False)


def _episodic_logs(op) -> None:
    op.create_table('episodic_logs',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('thread_id', sa.String(), nullable=False),
    sa.Column('run_id', sa.String(), nullable=False),
    sa.Column('tool_name', sa.String(), nullable=True),
    sa.Column('tool_input', sa.JSON(), nullable=True),
    sa.Column('tool_output', sa.JSON(), nullable=True),
    sa.Column('reasoning_steps', sa.JSON(), nullable=True),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('latency_ms', sa.Float(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('action_taken', sa.String(), nullable=True),
    sa.Column('original_args', sa.JSON(), nullable=True),
    sa.Column('modified_args', sa.JSON(), nullable=True),
    sa.Column('human_feedback', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('episodic_logs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_episodic_logs_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_episodic_logs_thread_id'), ['thread_id'], unique=False)


def _turn_metrics(op) -> None:
    op.create_table('turn_metrics',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('thread_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.Column('latency_ms', sa.Float(), nullable=False),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('tools', sa.Integer(), nullable=False),
    sa.Column('models', sa.String(), nullable=True),
    sa.Column('status', sa.String(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('turn_metrics', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_turn_metrics_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_turn_metrics_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_turn_metrics_user_id'), ['user_id'], unique=False)


def _usage_daily(op) -> None:
    op.create_table('usage_daily',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('day', sa.String(), nullable=False),
    sa.Column('messages', sa.Integer(), nullable=False),
    sa.Column('tokens', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'day', name='uq_usage_user_day')
    )
    with op.batch_alter_table('usage_daily', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_usage_daily_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_usage_daily_user_id'), ['user_id'], unique=False)


def _user_tokens(op) -> None:
    op.create_table('user_tokens',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('service_name', sa.String(), nullable=False),
    sa.Column('encrypted_data', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'service_name', name='uq_user_service')
    )
    with op.batch_alter_table('user_tokens', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_user_tokens_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_user_tokens_user_id'), ['user_id'], unique=False)


def _users(op) -> None:
    op.create_table('users',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('email', sa.String(), nullable=False),
    sa.Column('hashed_password', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_users_email'), ['email'], unique=True)
        batch_op.create_index(batch_op.f('ix_users_id'), ['id'], unique=False)


TABLES = {"chat_threads": _chat_threads, "episodic_logs": _episodic_logs, "turn_metrics": _turn_metrics, "usage_daily": _usage_daily, "user_tokens": _user_tokens, "users": _users}

# Columns that existed only on databases started after they were added (episodic_logs, HITL audit fields).
# Older databases got them through hand-written ALTER TABLE statements before Alembic.
LATE_COLUMNS = {
    "episodic_logs": [
        ("action_taken", sa.String()),
        ("original_args", sa.JSON()),
        ("modified_args", sa.JSON()),
        ("human_feedback", sa.Text()),
    ],
}


def create_all(op) -> None:
    for create in TABLES.values():
        create(op)
