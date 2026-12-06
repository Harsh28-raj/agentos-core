"""Core host API for extensions (SPEC-P5.4b, D-48). Desktop only.

Callers are running extensions, identified by the token the core issued them (`deps.get_extension_caller`); every
endpoint checks the extension's declared permission with `require()` before acting for the local user. Read-only.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.calendar_agenda import CalendarAgenda, Day
from app.core.deps import ExtensionCaller, get_extension_caller
from app.extensions.manifest import Permission
from app.extensions.permissions import PermissionDenied, require
from app.routers import calendar
from app.routers.settings import desktop_only

router = APIRouter(prefix="/api/v1/ext-host", tags=["Extension host"], include_in_schema=False,
                   dependencies=[Depends(desktop_only)])


def _allow(caller: ExtensionCaller, permission: Permission) -> None:
    try:
        require(caller.extension, permission)
    except PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from None


@router.get("/calendar/agenda")
async def calendar_agenda(day: Day = Query("today"),
                          caller: ExtensionCaller = Depends(get_extension_caller),
                          service: CalendarAgenda = Depends(calendar.get_agenda)) -> dict[str, Any]:
    _allow(caller, Permission.CALENDAR)
    return await calendar.agenda_for(service, caller.user.id, day)

