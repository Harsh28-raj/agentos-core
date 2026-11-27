"""Real tool/integration status for the dashboard (replaces the hardcoded 'ONLINE' list)."""
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select

from app.ai.tools.google_auth import is_connected
from app.core import config
from app.core.deps import CurrentUser, get_current_user
from app.core.ratelimit import usage_today
from app.db import postgres
from app.db.models import EpisodicLog, TurnMetric
from app.db.vector_store import memory_status
from app.routers.integrations import oauth_configured

router = APIRouter(prefix="/api/v1/system", tags=["System"])


def _tool(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "status": "ONLINE" if ok else "OFFLINE", "detail": detail}


@router.get("/usage")
async def usage(user: CurrentUser = Depends(get_current_user)):
    """Today's message count against the daily quota, and model tokens used."""
    return await usage_today(user.id)


@router.get("/metrics")
async def metrics(days: int = 7, user: CurrentUser = Depends(get_current_user)):
    """The caller's assistant activity for the Insights page: turns, latency, tokens, tools, outcomes."""
    days = max(1, min(days, 90))
    now = datetime.now(UTC).replace(tzinfo=None)
    since = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    buckets = {(since + timedelta(days=i)).strftime("%Y-%m-%d"): {"turns": 0, "tokens": 0, "cost": 0.0, "latency": []}
               for i in range(days)}
    empty = {"days": [], "totals": {}, "top_tools": [], "langsmith": config.LANGSMITH_TRACING}
    if not postgres.AsyncSessionLocal:
        return empty
    async with postgres.AsyncSessionLocal() as session:
        turns = (await session.execute(
            select(TurnMetric).where(TurnMetric.user_id == user.id, TurnMetric.created_at >= since)
        )).scalars().all()
        tool_rows = (await session.execute(
            select(EpisodicLog.tool_name, func.count())
            .where(EpisodicLog.thread_id.startswith(f"agentos_new:{user.id}_", autoescape=True),
                   EpisodicLog.status == "started", EpisodicLog.created_at >= since)
            .group_by(EpisodicLog.tool_name).order_by(func.count().desc()).limit(6)
        )).all()

    latencies = []
    primary = {config.GROQ_MODEL, config.GROQ_VISION_MODEL}
    for t in turns:
        day = buckets.get(t.created_at.strftime("%Y-%m-%d"))
        tokens = (t.input_tokens or 0) + (t.output_tokens or 0)
        if day is not None:
            day["turns"] += 1
            day["tokens"] += tokens
            day["cost"] += t.cost_usd or 0
            if t.status != "error" and t.latency_ms:
                day["latency"].append(t.latency_ms)
        if t.status != "error" and t.latency_ms:
            latencies.append(t.latency_ms)
    latencies.sort()

    def pct(values, q):
        return round(values[min(len(values) - 1, int(q * len(values)))]) if values else None

    return {
        "days": [{"date": d, "turns": b["turns"], "tokens": b["tokens"], "cost_usd": round(b["cost"], 6),
                  "avg_latency_ms": round(sum(b["latency"]) / len(b["latency"])) if b["latency"] else None}
                 for d, b in buckets.items()],
        "totals": {
            "turns": len(turns),
            "tokens": sum((t.input_tokens or 0) + (t.output_tokens or 0) for t in turns),
            "cache_read_tokens": sum(t.cache_read_tokens or 0 for t in turns),
            # list-price cost of turns with known prices; turns with an unpriced model are counted separately
            "cost_usd": round(sum(t.cost_usd or 0 for t in turns), 6),
            "cost_unknown_turns": sum(t.cost_usd is None and t.status != "error" for t in turns),
            "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else None,
            "p95_latency_ms": pct(latencies, 0.95),
            "approvals_requested": sum(t.status == "paused" for t in turns),
            "errors": sum(t.status == "error" for t in turns),
            "fallback_turns": sum(bool(t.models) and any(m not in primary for m in t.models.split(",")) for t in turns),
            "tool_calls": sum(t.tools or 0 for t in turns),
        },
        "top_tools": [{"tool": name, "count": n} for name, n in tool_rows if name and not name.startswith("HITL_")],
        "langsmith": config.LANGSMITH_TRACING,
    }


@router.get("/status")
async def system_status(request: Request, user: CurrentUser = Depends(get_current_user)):
    llm_ok = bool(config.GROQ_API_KEY) and getattr(request.app.state, "graph", None) is not None
    google = await run_in_threadpool(is_connected, user.id)
    google_detail = "Connected" if google else ("Click 'Connect Google'" if oauth_configured() else "OAuth not configured")
    memory_ok, memory_detail = memory_status(postgres.PGVECTOR_AVAILABLE)
    tools = [
        _tool("Web Search", bool(config.TAVILY_API_KEY), "Tavily" if config.TAVILY_API_KEY else "TAVILY_API_KEY missing"),
        _tool("Weather API", True, "wttr.in"),
        _tool("Calculator", True, "Built-in"),
        _tool("Long-term Memory", memory_ok, memory_detail),
        _tool("Code Interpreter", config.ENABLE_CODE_INTERPRETER,
              "Enabled" if config.ENABLE_CODE_INTERPRETER else "Disabled (ENABLE_CODE_INTERPRETER)"),
        _tool("Vision", llm_ok, config.GROQ_VISION_MODEL),
        _tool("Gmail Agent", google, google_detail),
        _tool("Calendar Agent", google, google_detail),
    ]
    return {
        "llm": {"status": "ONLINE" if llm_ok else "OFFLINE", "model": config.GROQ_MODEL},
        "checkpointer": getattr(request.app.state, "checkpointer_kind", "unknown"),
        "tools": tools,
        "active_tools": sum(t["status"] == "ONLINE" for t in tools),
    }
