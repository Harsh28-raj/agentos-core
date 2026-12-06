"""Core host API for extensions (SPEC-P5.4b, D-48). Desktop only.

Callers are running extensions, identified by the token the core issued them (`deps.get_extension_caller`); every
endpoint checks the extension's declared permission with `require()` before acting for the local user. Read-only.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.calendar_agenda import CalendarAgenda, Day
from app.core.deps import ExtensionCaller, get_extension_caller
from app.core.mail_digest import MailDigest
from app.core.mail_triage import MailTriage
from app.extensions.manifest import Permission
from app.extensions.permissions import PermissionDenied, require
from app.routers import calendar, mail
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


@router.get("/gmail/digest")
async def gmail_digest(hours: int = Query(24, ge=1, le=72), caller: ExtensionCaller = Depends(get_extension_caller),
                       service: MailDigest = Depends(mail.get_mail)) -> dict[str, Any]:
    """The redacted digest only: login codes are never offered to extensions (SPEC-P5.2a)."""
    _allow(caller, Permission.GMAIL)
    return await mail.digest_for(service, caller.user.id, hours)


@router.get("/gmail/triage")
async def gmail_triage(hours: int = Query(24, ge=1, le=72), caller: ExtensionCaller = Depends(get_extension_caller),
                       service: MailDigest = Depends(mail.get_mail),
                       triage: MailTriage = Depends(mail.get_triage)) -> dict[str, Any]:
    """The redacted digest with the model's Important / FYI and the summary (SPEC-P5.2b)."""
    _allow(caller, Permission.GMAIL)
    return await mail.triage_for(service, triage, caller.user.id, hours)
