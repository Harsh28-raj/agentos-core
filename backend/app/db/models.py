from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    MetaData,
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


class Watch(Base):
    """A Watch (SPEC-P5.3): what to wait for in the user's mail, and what happened (FINAL_PLAN §6.4)."""
    __tablename__ = "watches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    kind = Column(String, nullable=False)          # job | reply
    label = Column(String, nullable=False)
    match_rules = Column(JSON, nullable=False)     # {thread_id?, domain?, company?, contact?, since?}
    status = Column(String, nullable=False)        # active | followup_due | followed_up | replied | stopped | dismissed
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    last_checked = Column(DateTime, nullable=True)
    last_event = Column(JSON, nullable=True)


class MailCursor(Base):
    """Where the Watches poll job continues in the user's Gmail history (SPEC-P5.3)."""
    __tablename__ = "mail_cursors"

    user_id = Column(String, primary_key=True)
    history_id = Column(String, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, nullable=False)


class Notification(Base):
    """An in-app notification (SPEC-P5.3): shown as a toast, then read. Never holds mail bodies."""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    kind = Column(String, nullable=False)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    priority = Column(String, nullable=False)      # high | normal
    link = Column(String, nullable=True)           # a desktop panel id
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    read_at = Column(DateTime, nullable=True)


# Tables owned by standalone packages (D-33). Re-exported so app code can keep importing them from here.
from app.usage.models import AIUsage, AIUsageFile  # noqa: E402, F401
from app.usage.models import metadata as usage_metadata  # noqa: E402


def all_metadata() -> MetaData:
    """Every table the app's migrations manage: the app's own (`Base`) plus the standalone packages' (D-33)."""
    combined = MetaData()
    for md in (Base.metadata, usage_metadata):
        for table in md.tables.values():
            table.to_metadata(combined)
    return combined
