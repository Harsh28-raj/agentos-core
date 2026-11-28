"""ai usage: ai_usage (usage from every source) and ai_usage_files (Claude Code log read positions)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_usage",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("project", sa.String(), nullable=True),
        sa.Column("session_id", sa.String(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "source", "external_id", name="uq_ai_usage_source_id"),
    )
    with op.batch_alter_table("ai_usage", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_ai_usage_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_ai_usage_timestamp"), ["timestamp"], unique=False)

    op.create_table(
        "ai_usage_files",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("path", sa.String(), nullable=False),
        sa.Column("bytes_read", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "path", name="uq_ai_usage_file"),
    )
    with op.batch_alter_table("ai_usage_files", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_ai_usage_files_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("ai_usage_files", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_ai_usage_files_user_id"))
    op.drop_table("ai_usage_files")
    with op.batch_alter_table("ai_usage", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_ai_usage_timestamp"))
        batch_op.drop_index(batch_op.f("ix_ai_usage_user_id"))
    op.drop_table("ai_usage")
