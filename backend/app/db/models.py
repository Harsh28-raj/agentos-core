from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _utcnow():
    # Stored as naive UTC to stay compatible with the existing TIMESTAMP WITHOUT TIME ZONE columns.
    return datetime.now(UTC).replace(tzinfo=None)


class EpisodicLog(Base):
    __tablename__ = "episodic_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    # User-scoped session key ("agentos_new:<user_id>_<thread_id>"), never a raw client value.
    thread_id = Column(String, index=True, nullable=False)
    run_id = Column(String, nullable=False)
    tool_name = Column(String, nullable=True)
    tool_input = Column(JSON, nullable=True)
    tool_output = Column(JSON, nullable=True)
    reasoning_steps = Column(JSON, nullable=True)
    status = Column(String, nullable=False, default="started")
    latency_ms = Column(Float, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    action_taken = Column(String, nullable=True)
    original_args = Column(JSON, nullable=True)
    modified_args = Column(JSON, nullable=True)
    human_feedback = Column(Text, nullable=True)


class UserToken(Base):
    __tablename__ = "user_tokens"
    __table_args__ = (UniqueConstraint("user_id", "service_name", name="uq_user_service"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    service_name = Column(String, nullable=False)  # e.g. 'google'
    encrypted_data = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class ChatThread(Base):
    """One row per conversation, for the chat history sidebar. Messages themselves live in the
    LangGraph checkpointer; this only stores what the list needs (title, timestamps)."""
    __tablename__ = "chat_threads"
    __table_args__ = (UniqueConstraint("user_id", "thread_id", name="uq_user_thread"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    thread_id = Column(String, nullable=False)
    title = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, index=True)


class UsageDaily(Base):
    """Per-user usage for one UTC day: enforces the daily message quota and feeds the usage panel."""
    __tablename__ = "usage_daily"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_usage_user_day"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    day = Column(String, nullable=False)  # YYYY-MM-DD (UTC)
    messages = Column(Integer, nullable=False, default=0)
    tokens = Column(Integer, nullable=False, default=0)


class TurnMetric(Base):
    """One row per chat turn: latency, tokens, models and outcome, for the Insights page."""
    __tablename__ = "turn_metrics"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    thread_id = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow, index=True)
    latency_ms = Column(Float, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    tools = Column(Integer, nullable=False, default=0)
    models = Column(String, nullable=True)  # comma separated: shows when a fallback answered
    # Subsets of input_tokens (prompt caching); server_default fills rows written before revision 0002
    cache_read_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    cache_write_tokens = Column(Integer, nullable=False, default=0, server_default="0")
    cost_usd = Column(Float, nullable=True)  # list price from app/core/pricing.json; NULL if a model had no price
    status = Column(String, nullable=False)  # done | paused | error


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow)


class MemoryChunk(Base):
    """Long-term memory on SQLite (desktop mode): one embedded text chunk per row, always scoped to a user.
    Postgres deployments use PGVector instead (app/db/vector_store.py), so this table stays empty there."""
    __tablename__ = "memory_chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    content = Column(Text, nullable=False)
    meta = Column(JSON, nullable=True)
    embedding = Column(LargeBinary, nullable=False)  # float32, L2-normalised
    created_at = Column(DateTime, default=_utcnow)


class AIUsage(Base):
    """AI usage from every source in one shape (vision §6.2): `agentos` (copied from turn_metrics) and
    `claude_code` (parsed from Claude Code's local logs, desktop mode only). Usage fields only: never prompts,
    responses or tool content (D-6). `input_tokens` includes cache reads and writes, as in turn_metrics."""
    __tablename__ = "ai_usage"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id", name="uq_ai_usage_source_id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    source = Column(String, nullable=False)        # agentos | claude_code
    external_id = Column(String, nullable=False)   # turn_metrics.id, or the API message id (dedupes re-reads)
    model = Column(String, nullable=True)
    project = Column(String, nullable=True)        # Claude Code: the working directory of the session
    session_id = Column(String, nullable=True)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    cache_read_tokens = Column(Integer, nullable=False, default=0)
    cache_write_tokens = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Float, nullable=True)        # NULL when the model has no price in pricing.json
    timestamp = Column(DateTime, nullable=False, index=True)  # naive UTC


class AIUsageFile(Base):
    """How far each Claude Code log file has been read, so imports only parse new lines."""
    __tablename__ = "ai_usage_files"
    __table_args__ = (UniqueConstraint("user_id", "path", name="uq_ai_usage_file"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    path = Column(String, nullable=False)
    bytes_read = Column(BigInteger, nullable=False, default=0)  # always at the end of a complete line
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
