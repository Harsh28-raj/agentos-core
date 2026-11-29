"""AI usage tracker API (vision §6.2): spending totals, breakdown, cache savings, forecast and budget status."""
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from app.core import usage_sources
from app.core.deps import CurrentUser, get_current_user
from app.db import postgres

router = APIRouter(prefix="/api/v1/usage", tags=["Usage"])


def _summary(user_id: str, period: str, by: str) -> dict:
    with postgres.SyncSessionLocal() as session:
        usage_sources.refresh(session, user_id)
        return usage_sources.summary(session, user_id, period, by)


@router.get("/summary")
async def summary(period: Literal["day", "week", "month"] = "week",
                  by: Literal["source", "model", "project", "day"] = "source",
                  user: CurrentUser = Depends(get_current_user)):
    """The caller's AI usage for the current day, week or month. Includes Claude Code usage in desktop mode only."""
    if not postgres.SyncSessionLocal:
        return {"period": period, "by": by, "totals": None, "breakdown": [], "forecast_cost_usd": None,
                "budget": None, "claude_code": False}
    return await run_in_threadpool(_summary, user.id, period, by)
