"""Watches API (SPEC-P5.3), desktop only: list, create (the user's own click on a suggestion), stop, suggestions.

Thin: parse, authenticate, call `WatchService` in a thread, map errors. The agent creates watches through the
`watches` extension and the host API instead (approval by the gateway).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai.tools.google_auth import GoogleNotConnected
from app.core.deps import CurrentUser, get_current_user
from app.core.watch_service import WatchNotFound, WatchService
from app.core.watches import SHARED_MAIL_DOMAINS
from app.routers.settings import desktop_only

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/watches", tags=["Watches"], dependencies=[Depends(desktop_only)])

UNREACHABLE = "Mail is not reachable right now. Try again later."
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
DOMAIN_PATTERN = r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$"


class WatchCreate(BaseModel):
    """A new watch: at least one of thread / domain / company (SPEC-P5.3)."""
    model_config = ConfigDict(extra="forbid")

    kind: Literal["job", "reply"] = "reply"
    label: str = Field(min_length=1, max_length=120)
    thread_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{1,64}$")
    domain: str | None = Field(default=None, max_length=253, pattern=DOMAIN_PATTERN)
    company: str | None = Field(default=None, min_length=2, max_length=80)
    contact: str | None = Field(default=None, max_length=254, pattern=EMAIL_PATTERN)
    since: datetime | None = None

    @model_validator(mode="after")
    def _has_a_rule(self) -> WatchCreate:
        if not (self.thread_id or self.domain or self.company):
            raise ValueError("Give a thread, a domain or a company to watch.")
        if self.domain and self.domain.lower() in SHARED_MAIL_DOMAINS:
            raise ValueError("That domain is a shared mail provider; watch the thread or the company instead.")
        return self

    def rules(self) -> dict[str, Any]:
        rules = self.model_dump(include={"thread_id", "domain", "company", "contact"}, exclude_none=True)
        if self.domain:
            rules["domain"] = self.domain.lower()
        if self.since:
            rules["since"] = self.since.isoformat()
        return rules


class Dismiss(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str = Field(pattern=r"^[A-Za-z0-9]{1,64}$")


def get_watches() -> WatchService:
    from app.core.watch_jobs import watch_service

    return watch_service()


async def create_watch(service: WatchService, user_id: str, body: WatchCreate) -> dict[str, Any]:
    """Shared with the extension host API."""
    return await run_in_threadpool(service.create, user_id, body.kind, body.label, body.rules())


async def stop_watch(service: WatchService, user_id: str, watch_id: int) -> dict[str, Any]:
    try:
        return await run_in_threadpool(service.stop, user_id, watch_id)
    except WatchNotFound:
        raise HTTPException(status_code=404, detail="No such watch.") from None


@router.get("")
async def list_watches(user: CurrentUser = Depends(get_current_user),
                       service: WatchService = Depends(get_watches)) -> dict[str, Any]:
    return {"watches": await run_in_threadpool(service.list, user.id)}


@router.post("", status_code=201)
async def create(body: WatchCreate, user: CurrentUser = Depends(get_current_user),
                 service: WatchService = Depends(get_watches)) -> dict[str, Any]:
    return await create_watch(service, user.id, body)


@router.post("/{watch_id}/stop")
async def stop(watch_id: int, user: CurrentUser = Depends(get_current_user),
               service: WatchService = Depends(get_watches)) -> dict[str, Any]:
    return await stop_watch(service, user.id, watch_id)


@router.get("/suggestions")
async def suggestions(user: CurrentUser = Depends(get_current_user),
                      service: WatchService = Depends(get_watches)) -> dict[str, Any]:
    """Recent sent threads that seem to await an answer. Google not connected → `connected: false`."""
    try:
        found = await run_in_threadpool(service.suggest, user.id)
    except GoogleNotConnected:
        return {"connected": False, "suggestions": []}
    except Exception:
        logger.warning("Watch suggestions failed")  # no traceback: it could carry message text
        raise HTTPException(status_code=502, detail=UNREACHABLE) from None
    return {"connected": True, "suggestions": found}


@router.post("/suggestions/dismiss", status_code=204)
async def dismiss(body: Dismiss, user: CurrentUser = Depends(get_current_user),
                  service: WatchService = Depends(get_watches)) -> Response:
    await run_in_threadpool(service.dismiss, user.id, body.thread_id)
    return Response(status_code=204)
