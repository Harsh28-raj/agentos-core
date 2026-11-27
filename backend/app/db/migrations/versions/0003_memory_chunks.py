"""memory chunks: long-term memory table for SQLite mode (embedded text chunks, scoped by user)

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memory_chunks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column("embedding", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("memory_chunks", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_memory_chunks_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("memory_chunks", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_memory_chunks_user_id"))
    op.drop_table("memory_chunks")
