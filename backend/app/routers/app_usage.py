"""App usage API (SPEC-P6.4): screen time and top apps from the foreground-window collector. Desktop mode only."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool

from app.core.deps import CurrentUser, get_current_user
from app.routers.settings import desktop_only

router = APIRouter(prefix="/api/v1/app-usage", tags=["App usage"], dependencies=[Depends(desktop_only)])

OFF_REASON = "Background collection is off."


@router.get("/summary")
async def summary(request: Request, period: Literal["day", "week"] = Query("day"),
                  user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    """Screen time, the apps used most and time per day, for today or the last 7 days. Window titles are never
    stored. The machine is the local user's own (desktop mode)."""
    sources = getattr(request.app.state, "app_usage", None)
    if sources is None:
        return {"available": False, "reason": OFF_REASON, "period": period, "screen_time_s": 0, "apps": [], "days": []}
    return {"available": True, "reason": None, **await run_in_threadpool(sources.summary, period)}
