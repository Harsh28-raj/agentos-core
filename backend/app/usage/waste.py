"""Waste detector (vision §3.5 Level 2): finds AI spend that could be avoided, from usage fields only (D-6: no prompt or
tool content, so content-based checks such as "the same file was read 6 times" are out of scope).

Each insight = detector, evidence, estimated tokens and USD wasted, suggested fix. Estimates are deliberately
conservative and use the same API list prices as the reports. Thresholds were set against real Claude Code usage.

Detectors:
- `bloated_context`: long sessions that resend a huge context with every request.
- `low_cache`: big prompts sent repeatedly without prompt caching.
- `unused_cache_writes`: paying the cache-write premium for cache entries that are hardly read back.
- `big_model_small_job`: a premium model producing short answers from short prompts, where a cheaper model would do.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import pricing
from .models import AIUsage
from .report import period_bounds

LEAN_CONTEXT = 100_000          # tokens of context per request considered reasonable for a working session
BLOATED_MIN_REQUESTS = 20       # a session must be this long before its context counts as bloated
LOW_CACHE_MIN_REQUESTS = 20
LOW_CACHE_MIN_INPUT = 4_000     # average prompt size worth caching
LOW_CACHE_MAX_HIT = 0.30        # share of input read from cache below which caching is "not used"
CACHEABLE_SHARE = 0.8           # assume 80% of a repeated prompt could be cached
UNUSED_WRITES_MIN = 50_000      # cache-write tokens in a session before it is worth flagging
UNUSED_WRITES_READ_RATIO = 2.0  # reads below 2x the writes: the cache is barely reused
SMALL_JOB_MAX_INPUT = 30_000
SMALL_JOB_MAX_OUTPUT = 100
SMALL_JOB_MIN_REQUESTS = 10
MIN_USD = 0.01                  # don't report savings below a cent


@dataclass
class Insight:
    detector: str
    title: str
    evidence: str
    wasted_tokens: int
    wasted_usd: float
    fix: str
    scope: str  # what it is about: a session, project or model

    def as_dict(self) -> dict:
        d = asdict(self)
        d["wasted_usd"] = round(d["wasted_usd"], 2)
        return d


def _label(project: str | None, labels: Mapping[str, str], source: str) -> str:
    if not project:
        return labels.get(source, source)
    parts = [p for p in re.split(r"[\\/]+", project) if p]
    return parts[-1] if parts else project


def _price(model: str | None) -> dict | None:
    return pricing.prices().get(model or "")


def _read_price(p: dict) -> float:
    return p.get("cache_read", p["input"] * (1 - p.get("cached_input_discount", 0)))


def _input_cost_per_token(r) -> float | None:
    """Average price of one input token of this request (mixes cached and uncached input), in USD."""
    p = _price(r.model)
    if not p or not r.input_tokens or r.cost_usd is None:
        return None
    input_cost = max(r.cost_usd - r.output_tokens * p["output"] / 1e6, 0.0)
    return input_cost / r.input_tokens


def _bloated_context(rows, labels) -> list[Insight]:
    out = []
    sessions = defaultdict(list)
    for r in rows:
        if r.session_id:
            sessions[(r.source, r.session_id)].append(r)
    for (source, sid), items in sessions.items():
        if len(items) < BLOATED_MIN_REQUESTS:
            continue
        tokens = usd = 0.0
        big = 0
        for r in items:
            extra = r.input_tokens - LEAN_CONTEXT
            per_token = _input_cost_per_token(r)
            if extra > 0 and per_token is not None:
                big += 1
                tokens += extra
                usd += extra * per_token
        if usd < MIN_USD or not big:
            continue
        avg = sum(r.input_tokens for r in items) / len(items)
        where = _label(items[0].project, labels, source)
        day = min(r.timestamp for r in items).strftime("%d %b")
        out.append(Insight(
            "bloated_context", f"Long session resends a huge context ({where}, {day})",
            f"{len(items)} requests averaging {avg / 1000:.0f}k input tokens; {big} of them sent more than "
            f"{LEAN_CONTEXT // 1000}k tokens of context each.",
            int(tokens), usd,
            "Start a new session (or compact the conversation) when a task is done, so later requests don't carry "
            "the whole history.",
            f"session {sid[:8]}"))
    return out


def _low_cache(rows, labels) -> list[Insight]:
    out = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r.model, _label(r.project, labels, r.source))].append(r)
    for (model, where), items in groups.items():
        p = _price(model)
        if not p or len(items) < LOW_CACHE_MIN_REQUESTS:
            continue
        total_in = sum(r.input_tokens for r in items)
        if total_in / len(items) < LOW_CACHE_MIN_INPUT:
            continue
        hit = sum(r.cache_read_tokens for r in items) / total_in
        if hit >= LOW_CACHE_MAX_HIT:
            continue
        uncached = sum(max(r.input_tokens - r.cache_read_tokens - r.cache_write_tokens, 0) for r in items)
        tokens = uncached * CACHEABLE_SHARE
        usd = tokens * max(p["input"] - _read_price(p), 0) / 1e6
        if usd < MIN_USD:
            continue
        out.append(Insight(
            "low_cache", f"Prompt caching barely used ({model}, {where})",
            f"{len(items)} requests averaging {total_in / len(items) / 1000:.1f}k input tokens; only "
            f"{hit:.0%} of input came from the cache.",
            int(tokens), usd,
            "Turn on prompt caching and keep the fixed part of the prompt (system prompt, tool definitions) first "
            "and unchanged between calls.",
            f"model {model}"))
    return out


def _unused_cache_writes(rows, labels) -> list[Insight]:
    out = []
    sessions = defaultdict(list)
    for r in rows:
        if r.session_id:
            sessions[(r.source, r.session_id)].append(r)
    for (source, sid), items in sessions.items():
        writes = sum(r.cache_write_tokens for r in items)
        reads = sum(r.cache_read_tokens for r in items)
        if writes < UNUSED_WRITES_MIN or reads >= UNUSED_WRITES_READ_RATIO * writes:
            continue
        p = _price(items[0].model)
        if not p:
            continue
        premium = max(p.get("cache_write", p["input"]) - p["input"], 0) / 1e6
        unread = writes - reads / UNUSED_WRITES_READ_RATIO
        usd = unread * premium
        if usd < MIN_USD:
            continue
        out.append(Insight(
            "unused_cache_writes", f"Cache written but hardly reused ({_label(items[0].project, labels, source)})",
            f"{writes / 1000:.0f}k tokens written to the cache, only {reads / 1000:.0f}k read back.",
            int(unread), usd,
            "Keep the start of the prompt stable between requests (no timestamps or changing ids before the cache "
            "point), or skip caching for one-off requests.",
            f"session {sid[:8]}"))
    return out


def _big_model_small_job(rows, labels) -> list[Insight]:
    out = []
    groups = defaultdict(list)
    for r in rows:
        p = _price(r.model)
        if p and p.get("cheaper") and r.cost_usd is not None and \
                r.input_tokens <= SMALL_JOB_MAX_INPUT and r.output_tokens <= SMALL_JOB_MAX_OUTPUT:
            groups[r.model].append(r)
    for model, items in groups.items():
        if len(items) < SMALL_JOB_MIN_REQUESTS:
            continue
        cheaper = _price(model)["cheaper"]
        cost = sum(r.cost_usd for r in items)
        cheap_cost = sum(pricing.call_cost(cheaper, r.input_tokens, r.output_tokens, r.cache_read_tokens,
                                           r.cache_write_tokens) or 0.0 for r in items)
        usd = cost - cheap_cost
        if usd < MIN_USD:
            continue
        out.append(Insight(
            "big_model_small_job", f"{model} used for small jobs",
            f"{len(items)} requests with short prompts (≤ {SMALL_JOB_MAX_INPUT // 1000}k tokens) and short answers "
            f"(≤ {SMALL_JOB_MAX_OUTPUT} tokens) cost ${cost:.2f}; on {cheaper} they would cost ${cheap_cost:.2f}.",
            sum(r.input_tokens + r.output_tokens for r in items), usd,
            f"Use {cheaper} (or another small model) for quick questions, routing and classification.",
            f"model {model}"))
    return out


DETECTORS = (_bloated_context, _low_cache, _unused_cache_writes, _big_model_small_job)


def detect(session: Session, user_id: str, start: datetime, end: datetime,
           source_labels: Mapping[str, str] | None = None, limit: int = 10) -> dict:
    """Insights for one user between `start` and `end` (naive UTC), most expensive first."""
    labels = {"claude_code": "Claude Code", **(source_labels or {})}
    rows = session.execute(
        select(AIUsage).where(AIUsage.user_id == user_id, AIUsage.timestamp >= start, AIUsage.timestamp < end)
    ).scalars().all()
    insights = [i for detector in DETECTORS for i in detector(rows, labels)]
    insights.sort(key=lambda i: -i.wasted_usd)
    total = sum(i.wasted_usd for i in insights)
    spent = sum(r.cost_usd or 0.0 for r in rows)
    return {
        "note": "Upper-bound estimates at API list prices: some long tasks really need their context.",
        "insights": [i.as_dict() for i in insights[:limit]],
        "more": max(len(insights) - limit, 0),
        "wasted_usd": round(total, 2),
        "spent_usd": round(spent, 2),
        "share": round(total / spent, 3) if spent else 0.0,
    }


def detect_period(session: Session, user_id: str, period: str = "week", *, now: datetime | None = None,
                  timezone: str = "UTC", source_labels: Mapping[str, str] | None = None) -> dict:
    """Insights for the current day / week / month in `timezone` (the shape the API and the extension return)."""
    start, end = period_bounds(period, now, timezone)
    return {"period": period, **detect(session, user_id, _naive_utc(start), _naive_utc(end), source_labels)}


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)  # stored timestamps are naive UTC
