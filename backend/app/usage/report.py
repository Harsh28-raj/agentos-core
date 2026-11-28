"""Usage insights over `ai_usage` (vision §6.2): totals for a day / week / month, a breakdown, cache savings,
a linear forecast to the end of the period and budget status. Shared by `/api/v1/usage/summary` and `agentos usage`.

Periods follow `DEFAULT_TIMEZONE` (a week starts on Monday), so "today" is the user's day, not the UTC day.
Costs are API-equivalent list prices (free tiers and subscriptions don't actually charge them).
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import config, pricing
from app.db.models import AIUsage
from app.usage import claude_code
from app.usage.store import AGENTOS, CLAUDE_CODE, sync_agentos

PERIODS = ("day", "week", "month")
GROUPS = ("source", "model", "project", "day")
WARN_AT = 0.8
MIN_FORECAST_FRACTION = 0.02  # too early in the period for a forecast to mean anything
SOURCE_LABELS = {AGENTOS: "AgentOS", CLAUDE_CODE: "Claude Code"}


def _tz() -> ZoneInfo:
    return ZoneInfo(config.DEFAULT_TIMEZONE)


def period_bounds(period: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """(start, end) of the period containing `now`, as timezone-aware datetimes in DEFAULT_TIMEZONE."""
    if period not in PERIODS:
        raise ValueError(f"period must be one of {PERIODS}")
    local = (now or datetime.now(UTC)).astimezone(_tz())
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "day":
        start, end = day, day + timedelta(days=1)
    elif period == "week":
        start = day - timedelta(days=day.weekday())
        end = start + timedelta(days=7)
    else:
        start = day.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    # Rebuild from wall-clock fields so a DST change inside the period keeps midnight boundaries
    tz = _tz()
    return start.replace(tzinfo=None).replace(tzinfo=tz), end.replace(tzinfo=None).replace(tzinfo=tz)


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def refresh(session: Session, user_id: str) -> None:
    """Pulls in new usage: AgentOS turns always, Claude Code logs in desktop mode only (D-28). Commits.
    Two concurrent refreshes can race on the same rows; the unique constraint keeps one copy and the loser
    simply reads what the winner wrote."""
    try:
        sync_agentos(session)
        if claude_code.enabled():
            claude_code.import_claude_code(session, user_id)
        session.commit()
    except IntegrityError:
        session.rollback()


def project_label(project: str | None, source: str) -> str:
    if not project:
        return SOURCE_LABELS.get(source, source)
    parts = [p for p in re.split(r"[\\/]+", project) if p]
    return parts[-1] if parts else project


def _cache_savings(model: str | None, cache_read_tokens: int) -> float:
    price = pricing.prices().get(model or "")
    if not price or not cache_read_tokens:
        return 0.0
    read_price = price.get("cache_read", price["input"] * (1 - price.get("cached_input_discount", 0)))
    return max(price["input"] - read_price, 0.0) * cache_read_tokens / 1_000_000


def _empty_bucket() -> dict:
    return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
            "cost_usd": 0.0, "unpriced_requests": 0, "cache_savings_usd": 0.0}


def _add(bucket: dict, row) -> None:
    bucket["requests"] += 1
    bucket["input_tokens"] += row.input_tokens
    bucket["output_tokens"] += row.output_tokens
    bucket["cache_read_tokens"] += row.cache_read_tokens
    bucket["cache_write_tokens"] += row.cache_write_tokens
    if row.cost_usd is None:
        bucket["unpriced_requests"] += 1
    else:
        bucket["cost_usd"] += row.cost_usd
    bucket["cache_savings_usd"] += _cache_savings(row.model, row.cache_read_tokens)


def _round(bucket: dict) -> dict:
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in bucket.items()}


def _budget_limit(period: str) -> float:
    return {"week": config.USAGE_BUDGET_WEEKLY_USD, "month": config.USAGE_BUDGET_MONTHLY_USD}.get(period, 0.0)


def _status(spent: float, limit: float) -> str:
    if spent >= limit:
        return "over"
    return "warning" if spent >= WARN_AT * limit else "ok"


def summary(session: Session, user_id: str, period: str = "week", by: str = "source",
            now: datetime | None = None) -> dict:
    """Read-only: call `refresh()` first to include the latest usage."""
    if by not in GROUPS:
        raise ValueError(f"by must be one of {GROUPS}")
    now = now or datetime.now(UTC)
    start, end = period_bounds(period, now)
    rows = session.execute(
        select(AIUsage.source, AIUsage.model, AIUsage.project, AIUsage.timestamp, AIUsage.input_tokens,
               AIUsage.output_tokens, AIUsage.cache_read_tokens, AIUsage.cache_write_tokens, AIUsage.cost_usd)
        .where(AIUsage.user_id == user_id, AIUsage.timestamp >= _naive_utc(start),
               AIUsage.timestamp < _naive_utc(min(end, now)))
    ).all()

    tz = _tz()
    totals = _empty_bucket()
    groups: dict[str, dict] = defaultdict(_empty_bucket)
    for row in rows:
        _add(totals, row)
        if by == "source":
            key = SOURCE_LABELS.get(row.source, row.source)
        elif by == "model":
            key = row.model or "unknown"
        elif by == "project":
            key = project_label(row.project, row.source)
        else:
            key = row.timestamp.replace(tzinfo=UTC).astimezone(tz).strftime("%Y-%m-%d")
        _add(groups[key], row)

    if by == "day":  # every day of the period up to today, including empty ones
        day = start
        while day < min(end, now):
            groups.setdefault(day.strftime("%Y-%m-%d"), _empty_bucket())
            day = (day.replace(tzinfo=None) + timedelta(days=1)).replace(tzinfo=tz)
        ordered = sorted(groups.items())
    else:
        ordered = sorted(groups.items(), key=lambda kv: (-kv[1]["cost_usd"], -kv[1]["requests"], kv[0]))

    elapsed = (now - start).total_seconds()
    length = (end - start).total_seconds()
    forecast = None
    if elapsed >= MIN_FORECAST_FRACTION * length:
        forecast = round(totals["cost_usd"] * length / elapsed, 2)

    budget = None
    limit = _budget_limit(period)
    if limit:
        spent = totals["cost_usd"]
        budget = {"limit_usd": limit, "spent_usd": round(spent, 2), "percent": round(100 * spent / limit, 1),
                  "status": _status(spent, limit),
                  "forecast_status": _status(forecast, limit) if forecast is not None else None}

    return {
        "period": period,
        "by": by,
        "timezone": config.DEFAULT_TIMEZONE,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "now": now.astimezone(tz).isoformat(timespec="seconds"),
        "totals": _round(totals),
        "breakdown": [{"key": key, **_round(bucket)} for key, bucket in ordered],
        "forecast_cost_usd": forecast,
        "budget": budget,
        "claude_code": claude_code.enabled(),
        "cost_basis": "API-equivalent list prices; free tiers and subscriptions are not charged these amounts",
    }


# ---------------------------------------------------------------- terminal output (agentos usage)

_PERIOD_LABEL = {"day": "today", "week": "this week", "month": "this month"}


def _tokens(n: int) -> str:
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            return f"{n / size:.1f}{unit}"
    return str(n)


def _money(x: float | None) -> str:
    return "n/a" if x is None else f"${x:,.2f}"


def format_text(data: dict) -> str:
    t = data["totals"]
    start, end = datetime.fromisoformat(data["start"]), datetime.fromisoformat(data["end"]) - timedelta(seconds=1)
    span = start.strftime("%a %d %b") if data["period"] == "day" else \
        f"{start.strftime('%a %d %b')} - {end.strftime('%a %d %b')}"
    lines = [f"AI usage {_PERIOD_LABEL[data['period']]} ({span}, {data['timezone']})"]
    if not t["requests"]:
        lines.append("No usage recorded yet." + ("" if data["claude_code"] else
                     " Claude Code usage is read in desktop mode only."))
        return "\n".join(lines)
    lines.append(f"Cost {_money(t['cost_usd'])} (API-equivalent)   Requests {t['requests']:,}   "
                 f"Tokens {_tokens(t['input_tokens'])} in / {_tokens(t['output_tokens'])} out")
    if t["cache_savings_usd"]:
        lines.append(f"Prompt caching saved {_money(t['cache_savings_usd'])}")
    if t["unpriced_requests"]:
        lines.append(f"{t['unpriced_requests']:,} requests used models without a price (not in the cost)")
    if data["forecast_cost_usd"] is not None and data["period"] != "day":
        lines.append(f"Forecast for {_PERIOD_LABEL[data['period']][5:]}: {_money(data['forecast_cost_usd'])}")
    b = data["budget"]
    if b:
        note = {"ok": "", "warning": " - warning: over 80%", "over": " - over budget"}[b["status"]]
        if b["status"] == "ok" and b["forecast_status"] == "over":
            note = " - on track to go over"
        lines.append(f"Budget {_money(b['spent_usd'])} of {_money(b['limit_usd'])} ({b['percent']:.0f}%){note}")
    width = max([len(r["key"]) for r in data["breakdown"]] + [len(data["by"]) + 3, 10])
    lines += ["", f"{'By ' + data['by']:<{width}}  {'Cost':>11}  {'Requests':>9}  {'Input':>7}  {'Output':>7}"]
    for r in data["breakdown"]:
        lines.append(f"{r['key']:<{width}}  {_money(r['cost_usd']):>11}  {r['requests']:>9,}  "
                     f"{_tokens(r['input_tokens']):>7}  {_tokens(r['output_tokens']):>7}")
    return "\n".join(lines)
