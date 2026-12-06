"""Mail API: the past day's mail by class (codes redacted, SPEC-P5.2a), the model's triage + summary (SPEC-P5.2b), and
the OTP card's codes (desktop UI only)."""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool

from app.ai.tools.google_auth import GoogleNotConnected
from app.core.deps import CurrentUser, get_current_user
from app.core.mail_digest import MailDigest, gmail_fetch
from app.core.mail_triage import MailTriage
from app.routers.settings import desktop_only

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/mail", tags=["Mail"])

UNREACHABLE = "Mail is not reachable right now. Try again later."


@lru_cache(maxsize=1)
def get_mail() -> MailDigest:
    """One instance per process, so its short digest cache is shared by /digest, /triage and the host API."""
    return MailDigest(gmail_fetch)


@lru_cache(maxsize=1)
def get_triage() -> MailTriage:
    from app.ai.llm import ask_json

    return MailTriage(ask_json)


def _not_connected(hours: int) -> dict[str, Any]:
    return {"connected": False, "hours": hours, "total": 0, "counts": {}, "messages": []}


async def digest_for(service: MailDigest, user_id: str, hours: int) -> dict[str, Any]:
    """The redacted digest for one user; shared with the extension host API (SPEC-P5.2a)."""
    try:
        result = await run_in_threadpool(service.digest, user_id, hours)
    except GoogleNotConnected:
        return _not_connected(hours)
    except Exception:
        logger.exception("Mail digest failed")
        raise HTTPException(status_code=502, detail=UNREACHABLE) from None
    return {"connected": True, **result}


@router.get("/digest")
async def digest(hours: int = Query(24, ge=1, le=72), user: CurrentUser = Depends(get_current_user),
                 service: MailDigest = Depends(get_mail)) -> dict[str, Any]:
    """Mail of the last `hours` by class (important / fyi / promo; spam only counted). Codes are redacted."""
    return await digest_for(service, user.id, hours)


async def triage_for(service: MailDigest, triage: MailTriage, user_id: str, hours: int) -> dict[str, Any]:
    """The digest with the model's Important / FYI and summary (SPEC-P5.2b); shared with the extension host API."""
    result = await digest_for(service, user_id, hours)
    if not result["connected"]:
        return {**result, "triaged": False, "summary": None}
    return await run_in_threadpool(triage.triage, user_id, result)


@router.get("/triage")
async def triaged(hours: int = Query(24, ge=1, le=72), user: CurrentUser = Depends(get_current_user),
                  service: MailDigest = Depends(get_mail), triage: MailTriage = Depends(get_triage)) -> dict[str, Any]:
    """The digest with Important / FYI decided by the model for uncategorised mail, plus a written summary.
    Without a reachable model: the label digest with `triaged: false`."""
    return await triage_for(service, triage, user.id, hours)


@router.get("/codes", dependencies=[Depends(desktop_only)])
async def codes(response: Response, user: CurrentUser = Depends(get_current_user),
                service: MailDigest = Depends(get_mail)) -> dict[str, Any]:
    """Login codes from the last 15 minutes for the OTP card. UI only: not an agent tool, never logged or cached."""
    response.headers["Cache-Control"] = "no-store"
    try:
        found = await run_in_threadpool(service.codes, user.id)
    except GoogleNotConnected:
        return {"connected": False, "codes": []}
    except Exception:
        logger.error("Mail codes failed")  # no traceback: it could carry message text
        raise HTTPException(status_code=502, detail=UNREACHABLE) from None
    return {"connected": True, "codes": found}
