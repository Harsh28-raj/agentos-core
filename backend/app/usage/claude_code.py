"""Claude Code usage from its local session logs (`~/.claude/projects/**/*.jsonl`), vision §6.2 source 2.

Privacy (D-6): only model, token counts, timestamp, session id, project path (the session's working directory) and
the API message id are kept. Prompts, replies, thinking and tool content are never stored, logged or returned: lines
without a `usage` block are skipped before parsing, and nothing else is read from the parsed line.

The caller decides whose usage this is and where the logs are: a host app must only import them for the person who
owns the machine (Orbavel: desktop mode only, D-28). Imports are incremental: each file's read position is stored in `ai_usage_files`, and only complete lines are read.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import pricing
from .models import AIUsageFile
from .store import CLAUDE_CODE, upsert

DEFAULT_ROOT = Path.home() / ".claude" / "projects"

_SKIP_MODELS = {"<synthetic>", ""}  # locally generated messages, no API call


@dataclass
class ImportResult:
    files: int = 0
    inserted: int = 0
    updated: int = 0


def _timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (ts.astimezone(UTC) if ts.tzinfo else ts).replace(tzinfo=None)


def _int(value) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def usage_row(entry: dict) -> dict | None:
    """One ai_usage row from a parsed log line, or None if the line is not a billed API reply."""
    if entry.get("type") != "assistant" or entry.get("isApiErrorMessage"):
        return None
    message = entry.get("message")
    if not isinstance(message, dict):
        return None
    usage, model, msg_id = message.get("usage"), message.get("model") or "", message.get("id")
    if not isinstance(usage, dict) or model in _SKIP_MODELS or not msg_id:
        return None
    ts = _timestamp(entry.get("timestamp"))
    if ts is None:
        return None
    cache_read = _int(usage.get("cache_read_input_tokens"))
    cache_write = _int(usage.get("cache_creation_input_tokens"))
    split = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    write_1h = min(_int(split.get("ephemeral_1h_input_tokens")), cache_write)
    # Anthropic's input_tokens excludes cached tokens; ai_usage (like turn_metrics) counts them inside input_tokens
    input_total = _int(usage.get("input_tokens")) + cache_read + cache_write
    output = _int(usage.get("output_tokens"))
    session_id = entry.get("sessionId") or entry.get("session_id")
    project = entry.get("cwd")
    return {
        "external_id": str(msg_id),
        "model": str(model),
        "project": str(project) if project else None,
        "session_id": str(session_id) if session_id else None,
        "input_tokens": input_total,
        "output_tokens": output,
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "cost_usd": pricing.call_cost(model, input_total, output, cache_read, cache_write, write_1h),
        "timestamp": ts,
    }


def parse_lines(data: bytes) -> list[dict]:
    rows = []
    for raw in data.splitlines():
        if b'"usage"' not in raw:  # cheap pre-filter: user prompts, tool output, etc. are never parsed
            continue
        try:
            entry = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            continue
        row = usage_row(entry) if isinstance(entry, dict) else None
        if row:
            rows.append(row)
    return rows


def _read_new(path: Path, offset: int) -> tuple[bytes, int]:
    """Bytes from `offset` up to the last complete line, and the new offset. A shorter file restarts at 0."""
    size = path.stat().st_size
    if size < offset:
        offset = 0
    if size == offset:
        return b"", offset
    with path.open("rb") as f:
        f.seek(offset)
        data = f.read(size - offset)
    end = data.rfind(b"\n")
    if end < 0:
        return b"", offset  # a line still being written
    return data[:end + 1], offset + end + 1


def import_claude_code(session: Session, user_id: str, root: Path | str | None = None) -> ImportResult:
    """Imports new Claude Code usage from `root` (default `~/.claude/projects`) for `user_id`. Safe to call
    repeatedly; the caller commits."""
    root = Path(root or DEFAULT_ROOT)
    result = ImportResult()
    if not root.is_dir():
        return result
    cursors = {c.path: c for c in session.execute(
        select(AIUsageFile).where(AIUsageFile.user_id == user_id)).scalars()}
    for path in sorted(root.glob("**/*.jsonl")):
        key = str(path.resolve())
        cursor = cursors.get(key)
        try:
            data, new_offset = _read_new(path, cursor.bytes_read if cursor else 0)
        except OSError:
            continue  # file removed or locked mid-scan; try again next time
        if cursor is not None and new_offset == cursor.bytes_read:
            continue
        rows = parse_lines(data)
        if rows:
            inserted, updated = upsert(session, user_id, CLAUDE_CODE, rows)
            result.inserted += inserted
            result.updated += updated
        if cursor is None:
            cursor = AIUsageFile(user_id=user_id, path=key, bytes_read=new_offset)
            session.add(cursor)
            cursors[key] = cursor
        else:
            cursor.bytes_read = new_offset
        result.files += 1
    session.flush()
    return result
