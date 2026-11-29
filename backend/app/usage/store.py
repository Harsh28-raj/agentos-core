"""Writing rows into `ai_usage`: a dialect-neutral upsert shared by every importer (this package's Claude Code
importer, and whatever sources the host app adds)."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AIUsage

CLAUDE_CODE = "claude_code"
_CHUNK = 500


def _bigger(new: dict, old) -> bool:
    return (new["output_tokens"], new["input_tokens"]) > (old.output_tokens, old.input_tokens)


def upsert(session: Session, user_id: str, source: str, rows: Iterable[dict]) -> tuple[int, int]:
    """Inserts rows, or updates an existing row with the same external_id when the new one has more tokens
    (a streamed reply is logged several times with growing counts). Returns (inserted, updated)."""
    latest: dict[str, dict] = {}
    for row in rows:
        seen = latest.get(row["external_id"])
        if seen is None or (row["output_tokens"], row["input_tokens"]) > (seen["output_tokens"], seen["input_tokens"]):
            latest[row["external_id"]] = row
    inserted = updated = 0
    ids = list(latest)
    for start in range(0, len(ids), _CHUNK):
        chunk = ids[start:start + _CHUNK]
        existing = {r.external_id: r for r in session.execute(
            select(AIUsage).where(AIUsage.user_id == user_id, AIUsage.source == source,
                                  AIUsage.external_id.in_(chunk))
        ).scalars()}
        for ext_id in chunk:
            row = latest[ext_id]
            old = existing.get(ext_id)
            if old is None:
                session.add(AIUsage(user_id=user_id, source=source, **row))
                inserted += 1
            elif _bigger(row, old):
                for key, value in row.items():
                    setattr(old, key, value)
                updated += 1
    session.flush()
    return inserted, updated
