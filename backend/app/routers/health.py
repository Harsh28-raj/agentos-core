"""Laptop health API (SPEC-P2.5): the same report the Health extension gives the agent. Desktop mode only."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from app.core.deps import CurrentUser, get_current_user
from app.routers.settings import desktop_only

router = APIRouter(prefix="/api/v1/health", tags=["Health"], dependencies=[Depends(desktop_only)])

UNAVAILABLE: dict[str, Any] = {"status": "unknown", "checked_at": None, "metrics": None, "top_processes": [],
                               "startup_apps": None, "findings": [], "reason": "Background collection is off."}


@router.get("/report")
async def report(request: Request, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    """Status, current CPU/RAM/disk/battery, top processes and findings (disk or RAM > 90 %, CPU hogs, startup apps,
    battery wear). The machine is the local user's own: there is no other user's data here (desktop mode)."""
    sources = getattr(request.app.state, "health", None)
    if sources is None:
        return UNAVAILABLE
    return await run_in_threadpool(sources.report)
