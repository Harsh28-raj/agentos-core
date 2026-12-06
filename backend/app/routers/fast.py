"""Fast commands for the command palette (SPEC-P6.3): math and Start Menu apps, no model. Desktop mode only.

Opening an app is the user's own action from the palette (like a Start Menu click), so there is no approval step;
agents do not get this endpoint as a tool. Only catalog entries can be opened, by id, never a path.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.core.deps import CurrentUser, get_current_user
from app.core.fast_commands import AppsUnsupported, FastCommands
from app.routers.settings import desktop_only

router = APIRouter(prefix="/api/v1/fast", tags=["Fast commands"], dependencies=[Depends(desktop_only)])


@lru_cache(maxsize=1)
def get_fast_commands() -> FastCommands:
    from app.platform import current
    return FastCommands(current())


class ParseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class OpenAppRequest(BaseModel):
    id: str = Field(min_length=1, max_length=64)


@router.post("/parse")
async def parse_text(body: ParseRequest, user: CurrentUser = Depends(get_current_user),
                     fast: FastCommands = Depends(get_fast_commands)) -> dict[str, Any]:
    result = await run_in_threadpool(fast.parse, body.text)
    math = {"expression": result.math.expression, "display": result.math.display} if result.math else None
    return {"math": math, "apps": [{"id": app.id, "name": app.name} for app in result.apps]}


@router.post("/open-app", status_code=204)
async def open_app(body: OpenAppRequest, user: CurrentUser = Depends(get_current_user),
                   fast: FastCommands = Depends(get_fast_commands)) -> Response:
    try:
        await run_in_threadpool(fast.open_app, body.id)
    except KeyError:
        raise HTTPException(status_code=404, detail="That app is not in the Start Menu any more.") from None
    except AppsUnsupported as e:
        raise HTTPException(status_code=501, detail=str(e)) from None
    return Response(status_code=204)
