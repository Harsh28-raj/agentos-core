"""AgentOS glue for the self-contained usage package (app/usage, D-33): the app's own chat-turn source, the
desktop-only rule for Claude Code logs (D-28) and the settings the reports need (D-29)."""
from __future__ import annotations

from datetime import UTC

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import brand, config
from app.db.models import TurnMetric
from app.usage import claude_code, report, waste
from app.usage.models import AIUsage

# Stored value of ai_usage.source for AgentOS turns: data, so never derived from brand.py (D-31)
AGENTOS_SOURCE = "agentos"
_CHUNK = 500


def claude_code_enabled() -> bool:
    """Claude Code logs belong to whoever owns the machine: read them only in desktop mode (D-28)."""
    return config.DESKTOP


def sync_agentos(session: Session) -> int:
    """Copies turn_metrics rows newer than the last copied one (turns are only ever inserted, never updated).
    Each row keeps its own user_id. Returns the number of rows added."""
    last = session.execute(
        select(func.max(cast(AIUsage.external_id, Integer))).where(AIUsage.source == AGENTOS_SOURCE)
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
                user_id=t.user_id, source=AGENTOS_SOURCE, external_id=str(t.id), model=t.models,
                input_tokens=t.input_tokens, output_tokens=t.output_tokens,
                cache_read_tokens=t.cache_read_tokens or 0, cache_write_tokens=t.cache_write_tokens or 0,
                cost_usd=t.cost_usd, timestamp=t.created_at,
            ))
            added += 1
        session.flush()
    return added


def refresh(session: Session, user_id: str) -> None:
    """Pulls in new usage (AgentOS turns; Claude Code logs in desktop mode only) and commits. Two concurrent
    refreshes can race on the same rows; the unique constraint keeps one copy and the loser reads the winner's."""
    try:
        sync_agentos(session)
        if claude_code_enabled():
            claude_code.import_claude_code(session, user_id, config.CLAUDE_CODE_DIR)
        session.commit()
    except IntegrityError:
        session.rollback()


def summary(session: Session, user_id: str, period: str = "week", by: str = "source", now=None) -> dict:
    """The usage report with this app's settings, plus whether Claude Code usage is included."""
    data = report.summary(
        session, user_id, period, by, now,
        timezone=config.DEFAULT_TIMEZONE,
        budgets={"week": config.USAGE_BUDGET_WEEKLY_USD, "month": config.USAGE_BUDGET_MONTHLY_USD},
        source_labels={AGENTOS_SOURCE: brand.DISPLAY_NAME},
    )
    data["claude_code"] = claude_code_enabled()
    return data


def waste_summary(session: Session, user_id: str, period: str = "week", now=None) -> dict:
    """Waste insights for the current day / week / month in this app's timezone (vision §3.5 Level 2)."""
    start, end = report.period_bounds(period, now, config.DEFAULT_TIMEZONE)
    utc = lambda d: d.astimezone(UTC).replace(tzinfo=None)  # noqa: E731
    data = waste.detect(session, user_id, utc(start), utc(end), source_labels={AGENTOS_SOURCE: brand.DISPLAY_NAME})
    return {"period": period, **data, "claude_code": claude_code_enabled()}


def format_waste_text(data: dict) -> str:
    lines = [f"Where you could save ({data['period']}): up to ${data['wasted_usd']:,.2f} of ${data['spent_usd']:,.2f}"
             f" ({data['share']:.0%})"]
    if not data["insights"]:
        lines.append("Nothing to flag. Nice.")
        return "\n".join(lines)
    for i in data["insights"]:
        lines += ["", f"- up to ${i['wasted_usd']:,.2f}  {i['title']}", f"  {i['evidence']}", f"  Fix: {i['fix']}"]
    if data["more"]:
        lines += ["", f"(+{data['more']} smaller findings)"]
    lines += ["", data["note"]]
    return "\n".join(lines)


def format_text(data: dict) -> str:
    return report.format_text(data, "" if data.get("claude_code") else "Claude Code usage is read in desktop mode only.")
