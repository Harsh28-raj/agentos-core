"""Search API (SPEC-P4.5): filenames on every fixed drive, contents of the chosen folders, opening a result.

Desktop mode only. Queries are not logged. Opening never runs programs or scripts, and never opens a deny-listed path
(secrets are not indexed, so they cannot be a search result; this check keeps a crafted request out too).
"""
from __future__ import annotations

import os
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.core.deps import CurrentUser, get_current_user
from app.platform import Unsupported
from app.routers.settings import desktop_only, get_platform
from app.search import DEFAULT_DENYLIST, DenyList
from app.search.results import content_hit_dict, file_result_dict

router = APIRouter(prefix="/api/v1/search", tags=["Search"], dependencies=[Depends(desktop_only)])

OFF_REASON = "Search is off: background jobs are turned off in Settings."
MAX_QUERY = 200
# Never "opened" from search: they would run code. "Show in folder" still works for them.
PROGRAM_EXTS = frozenset({
    ".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi", ".msp",
    ".scr", ".pif", ".lnk", ".url", ".hta", ".cpl", ".reg", ".jar", ".appref-ms", ".application", ".msc", ".sh", ".py",
    ".pyw",
})

SearchText = Query(min_length=1, max_length=MAX_QUERY)


def get_denylist() -> DenyList:
    """What search never indexes or opens; overridden in tests (pytest's temp folders are deny-listed noise)."""
    return DEFAULT_DENYLIST


class OpenBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=4096)
    action: Literal["open", "reveal"]


@router.get("/files")
async def files(request: Request, q: str = SearchText, limit: int = Query(50, ge=1, le=200),
                ext: str | None = Query(None, max_length=16), user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    search = getattr(request.app.state, "file_search", None)
    if search is None:
        return {"available": False, "reason": OFF_REASON, "results": []}
    results = await search.search(q, limit, ext.lower().lstrip(".") if ext else None)
    return {"available": True, "reason": None, "results": [file_result_dict(r) for r in results]}


@router.get("/content")
async def content(request: Request, q: str = SearchText, limit: int = Query(20, ge=1, le=50),
                  user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    search = getattr(request.app.state, "content_search", None)
    if search is None:
        return {"available": False, "reason": OFF_REASON, "results": [], "keyword_only": True}
    found = await search.run(q, limit)
    return {"available": True, "reason": None, "results": [content_hit_dict(h) for h in found.hits],
            "keyword_only": found.keyword_only}


@router.get("/status")
async def status(request: Request, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    file_search = getattr(request.app.state, "file_search", None)
    content_search = getattr(request.app.state, "content_search", None)
    files_status = await run_in_threadpool(file_search.status) if file_search else None
    content_status = await run_in_threadpool(content_search.status) if content_search else None
    return {"available": file_search is not None, "reason": None if file_search else OFF_REASON,
            "files": files_status, "content": content_status}


@router.post("/open", status_code=204)
async def open_result(body: OpenBody, user: CurrentUser = Depends(get_current_user),
                      platform=Depends(get_platform), deny: DenyList = Depends(get_denylist)) -> Response:
    path = body.path
    if not os.path.isabs(path):
        raise HTTPException(status_code=400, detail="Use a full path.")
    if deny.denies_path(path):
        raise HTTPException(status_code=403, detail="This file is excluded from search.")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="The file no longer exists.")
    if body.action == "open" and os.path.splitext(path)[1].lower() in PROGRAM_EXTS:
        raise HTTPException(status_code=400, detail="Programs and scripts are not opened from search: use Show in folder.")
    act = platform.open_path if body.action == "open" else platform.reveal_path
    result = await run_in_threadpool(act, path)
    if isinstance(result, Unsupported):
        raise HTTPException(status_code=501, detail=str(result))
    return Response(status_code=204)
