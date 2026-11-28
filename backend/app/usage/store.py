"""Writing rows into `ai_usage`: the AgentOS source, and a dialect-neutral upsert shared by importers."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from app.db.models import AIUsage, TurnMetric

AGENTOS = "agentos"
CLAUDE_CODE = "claude_code"
_CHUNK = 500


def sync_agentos(session: Session) -> int:
    """Copies turn_metrics rows newer than the last copied one (turns are only ever inserted, never updated).
    Each row keeps its own user_id. Returns the number of rows added."""
    last = session.execute(
        select(func.max(cast(AIUsage.external_id, Integer))).where(AIUsage.source == AGENTOS)
    ).scalar() or 0
    added = 0
    while True:
        turns = session.execute(
            select(TurnMetric).where(TurnMetric.id > last).order_by(TurnMetric.id).limit(_CHUNK)
        ).scalars().all()
        if not turns:
            break
        for t in turns:
            last = t.id
            if not (t.input_tokens or t.output_tokens):
                continue  # failed turns that never reached a model
            session.add(AIUsage(
                user_id=t.user_id, source=AGENTOS, external_id=str(t.id), model=t.models,
                input_tokens=t.input_tokens, output_tokens=t.output_tokens,
                cache_read_tokens=t.cache_read_tokens or 0, cache_write_tokens=t.cache_write_tokens or 0,
                cost_usd=t.cost_usd, timestamp=t.created_at,
            ))
            added += 1
        session.flush()
    return added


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
