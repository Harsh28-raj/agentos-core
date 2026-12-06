"""Morning Brief API (SPEC-P6.5), desktop only: the card (from cache, < 3 s) and its summary as a text stream."""
from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import iterate_in_threadpool

from app.core.deps import CurrentUser, get_current_user
from app.core.morning_brief import MorningBrief
from app.routers.settings import desktop_only

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/brief", tags=["Morning Brief"], dependencies=[Depends(desktop_only)])

SUMMARY_FAILED = "The summary is not available right now."


def get_brief(request: Request) -> MorningBrief:
    brief = getattr(request.app.state, "brief", None)
    if brief is None:
        raise HTTPException(status_code=503, detail="The Morning Brief needs background jobs, which are off.")
    return brief


def _frame(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _summary_frames(text: Iterator[str]) -> AsyncIterator[str]:
    try:
        async for chunk in iterate_in_threadpool(text):
            yield _frame({"type": "text", "text": chunk})
    except Exception:  # model/provider failure mid-stream: tell the client plainly, details only in the log
        logger.warning("Morning Brief summary failed", exc_info=True)
        yield _frame({"type": "error", "message": SUMMARY_FAILED})
        return
    yield _frame({"type": "done"})


@router.get("")
async def card(user: CurrentUser = Depends(get_current_user),
               brief: MorningBrief = Depends(get_brief)) -> dict[str, Any]:
    """Meetings, mail, AI spend, health and Watches. Slow sections come back as `pending` (ask again shortly)."""
    return await brief.card(user.id)


@router.get("/summary")
async def summary(user: CurrentUser = Depends(get_current_user),
                  brief: MorningBrief = Depends(get_brief)) -> StreamingResponse:
    """The written brief over the current card, streamed as SSE `text` frames, then `done` (or `error`)."""
    current = await brief.card(user.id)
    return StreamingResponse(_summary_frames(brief.summary(user.id, current)), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"})
