"""turn cost and cache tokens: turn_metrics.cache_read_tokens, cache_write_tokens, cost_usd

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("turn_metrics", schema=None) as batch_op:
        batch_op.add_column(sa.Column("cache_read_tokens", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("cache_write_tokens", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("cost_usd", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("turn_metrics", schema=None) as batch_op:
        batch_op.drop_column("cost_usd")
        batch_op.drop_column("cache_write_tokens")
        batch_op.drop_column("cache_read_tokens")
