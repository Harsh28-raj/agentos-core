"""Calendar agenda API (SPEC-P5.4a): today / tomorrow events and free slots from the primary Google Calendar."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from app.ai.tools.google_auth import GoogleNotConnected
from app.core import config
from app.core.calendar_agenda import CalendarAgenda, Day, google_fetch
from app.core.deps import CurrentUser, get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/calendar", tags=["Calendar"])


def get_agenda() -> CalendarAgenda:
    return CalendarAgenda(google_fetch, config.DEFAULT_TIMEZONE)


async def agenda_for(service: CalendarAgenda, user_id: str, day: Day) -> dict[str, Any]:
    """The agenda for one user; shared with the extension host API (SPEC-P5.4b)."""
    try:
        result = await run_in_threadpool(service.agenda, user_id, day)
    except GoogleNotConnected:
        return {"connected": False, "day": day, "events": [], "free": []}
    except Exception:
        logger.exception("Calendar agenda failed")
        raise HTTPException(status_code=502, detail="Calendar is not reachable right now. Try again later.") from None
    return {"connected": True, **result}


@router.get("/agenda")
async def agenda(day: Day = Query("today"), user: CurrentUser = Depends(get_current_user),
                 service: CalendarAgenda = Depends(get_agenda)) -> dict[str, Any]:
    """Events and free slots (09:00-18:00 local, at least 30 min) for the signed-in user. Read-only."""
    return await agenda_for(service, user.id, day)
