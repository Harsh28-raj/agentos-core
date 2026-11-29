"""The usage tables, owned by this package (D-33). The host app merges `metadata` into its own migrations
(app/db/models.py `all_metadata()`); a standalone install can call `metadata.create_all(engine)`."""
from datetime import UTC, datetime

from sqlalchemy import BigInteger, Column, DateTime, Float, Integer, MetaData, String, UniqueConstraint
from sqlalchemy.orm import declarative_base

metadata = MetaData()
UsageBase = declarative_base(metadata=metadata)


def _utcnow():
    return datetime.now(UTC).replace(tzinfo=None)  # naive UTC, like every other timestamp column


class AIUsage(UsageBase):
    """AI usage from every source in one shape (vision §6.2). Usage fields only: never prompts, responses or tool
    content (D-6). `input_tokens` includes cache reads and writes. `source` is chosen by whoever records the row
    (`claude_code` for this package's importer; the host app adds its own, e.g. its chat turns)."""
    __tablename__ = "ai_usage"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id", name="uq_ai_usage_source_id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    source = Column(String, nullable=False)
    external_id = Column(String, nullable=False)   # the source's own id (dedupes re-reads)
    model = Column(String, nullable=True)
    project = Column(String, nullable=True)        # Claude Code: the working directory of the session
    session_id = Column(String, nullable=True)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    cache_read_tokens = Column(Integer, nullable=False, default=0)
    cache_write_tokens = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Float, nullable=True)        # NULL when the model has no price in pricing.json
    timestamp = Column(DateTime, nullable=False, index=True)  # naive UTC


class AIUsageFile(UsageBase):
    """How far each Claude Code log file has been read, so imports only parse new lines."""
    __tablename__ = "ai_usage_files"
    __table_args__ = (UniqueConstraint("user_id", "path", name="uq_ai_usage_file"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True, nullable=False)
    path = Column(String, nullable=False)
    bytes_read = Column(BigInteger, nullable=False, default=0)  # always at the end of a complete line
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
