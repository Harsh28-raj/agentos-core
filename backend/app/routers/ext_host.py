"""Core host API for extensions (SPEC-P5.4b, D-48). Desktop only.

Callers are running extensions, identified by the token the core issued them (`deps.get_extension_caller`); every
endpoint checks the extension's declared permission with `require()` before acting for the local user. Writes
(Watches, SPEC-P5.3) are also refused unless the extension is inside a tool call the user approved.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.google_auth import GoogleNotConnected
from app.core.calendar_agenda import CalendarAgenda, Day
from app.core.deps import ExtensionCaller, get_extension_caller
from app.core.mail_digest import MailDigest
from app.core.mail_triage import MailTriage
from app.core.watch_service import WatchNotFound, WatchService
from app.extensions.manifest import Permission
from app.extensions.permissions import PermissionDenied, require
from app.routers import calendar, mail, watches
from app.routers.settings import desktop_only

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/ext-host", tags=["Extension host"], include_in_schema=False,
                   dependencies=[Depends(desktop_only)])


def _allow(caller: ExtensionCaller, permission: Permission) -> None:
    try:
        require(caller.extension, permission)
    except PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from None


def _allow_write(request: Request, caller: ExtensionCaller, permission: Permission) -> None:
    """`require()` plus: only inside a tool call the user approved (the gateway's scope, SPEC-P5.3)."""
    _allow(caller, permission)
    tokens = getattr(request.app.state, "host_tokens", None)
    if tokens is None or not tokens.in_approved_call(caller.extension.id):
        raise HTTPException(status_code=403, detail="Writes need a tool call the user approved.")


class FollowupDraft(BaseModel):
    """Exactly what the user approved in the follow-up preview (SPEC-P5.3)."""
    model_config = ConfigDict(extra="forbid")

    to: str = Field(max_length=254, pattern=watches.EMAIL_PATTERN)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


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


@router.get("/watches")
async def watch_list(caller: ExtensionCaller = Depends(get_extension_caller),
                     service: WatchService = Depends(watches.get_watches)) -> dict[str, Any]:
    _allow(caller, Permission.GMAIL)
    return {"watches": await run_in_threadpool(service.list, caller.user.id)}


@router.post("/watches", status_code=201)
async def watch_create(body: watches.WatchCreate, request: Request,
                       caller: ExtensionCaller = Depends(get_extension_caller),
                       service: WatchService = Depends(watches.get_watches)) -> dict[str, Any]:
    _allow_write(request, caller, Permission.GMAIL)
    return await watches.create_watch(service, caller.user.id, body)


@router.post("/watches/{watch_id}/stop")
async def watch_stop(watch_id: int, request: Request, caller: ExtensionCaller = Depends(get_extension_caller),
                     service: WatchService = Depends(watches.get_watches)) -> dict[str, Any]:
    _allow_write(request, caller, Permission.GMAIL)
    return await watches.stop_watch(service, caller.user.id, watch_id)


@router.post("/watches/{watch_id}/followup-draft")
async def watch_followup_draft(watch_id: int, body: FollowupDraft, request: Request,
                               caller: ExtensionCaller = Depends(get_extension_caller),
                               service: WatchService = Depends(watches.get_watches)) -> dict[str, Any]:
    """Creates the approved draft in the watch's thread. Never sends it."""
    _allow_write(request, caller, Permission.GMAIL)
    try:
        draft_id = await run_in_threadpool(service.followup_draft, caller.user.id, watch_id, body.to, body.subject,
                                           body.body)
    except WatchNotFound:
        raise HTTPException(status_code=404, detail="No such watch, or it is no longer watched.") from None
    except GoogleNotConnected:
        raise HTTPException(status_code=409, detail="Google is not connected.") from None
    except Exception:
        logger.warning("Follow-up draft failed")  # no traceback: it could carry the draft text
        raise HTTPException(status_code=502, detail=mail.UNREACHABLE) from None
    return {"draft_id": draft_id}
