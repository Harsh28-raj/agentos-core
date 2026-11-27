"""baseline: the six AgentOS tables as they were when Alembic was introduced

Revision ID: 0001
Revises:
Create Date: 2026-11-28
"""
from alembic import op

from app.db.migrations import baseline

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    baseline.create_all(op)


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_users_id'))
        batch_op.drop_index(batch_op.f('ix_users_email'))

    op.drop_table('users')
    with op.batch_alter_table('user_tokens', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_user_tokens_user_id'))
        batch_op.drop_index(batch_op.f('ix_user_tokens_id'))

    op.drop_table('user_tokens')
    with op.batch_alter_table('usage_daily', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_usage_daily_user_id'))
        batch_op.drop_index(batch_op.f('ix_usage_daily_id'))

    op.drop_table('usage_daily')
    with op.batch_alter_table('turn_metrics', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_turn_metrics_user_id'))
        batch_op.drop_index(batch_op.f('ix_turn_metrics_id'))
        batch_op.drop_index(batch_op.f('ix_turn_metrics_created_at'))

    op.drop_table('turn_metrics')
    with op.batch_alter_table('episodic_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_episodic_logs_thread_id'))
        batch_op.drop_index(batch_op.f('ix_episodic_logs_id'))

    op.drop_table('episodic_logs')
    with op.batch_alter_table('chat_threads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_chat_threads_user_id'))
        batch_op.drop_index(batch_op.f('ix_chat_threads_updated_at'))
        batch_op.drop_index(batch_op.f('ix_chat_threads_id'))

    op.drop_table('chat_threads')
