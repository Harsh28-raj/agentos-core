"""Extensions page API (SPEC-P2.6): list, turn on/off, restart, log tail. Desktop mode only.

The on/off choice is saved in `config.toml` (`disabled_extensions`) before the host acts, so it survives a restart
even if stopping fails. Log lines are the extension's own stderr tail, kept in memory and sent only on request.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict

from app.core import settings_store
from app.core.deps import CurrentUser, get_current_user
from app.extensions.host import ExtensionDisabled, ExtensionHost
from app.extensions.supervisor import UnknownExtension
from app.extensions.views import problem_dict
from app.routers.settings import desktop_only, get_platform

router = APIRouter(prefix="/api/v1/extensions", tags=["Extensions"], dependencies=[Depends(desktop_only)])

OFF_REASON = "Extensions are turned off (EXTENSIONS_ENABLED=false)."
SETTING = "disabled_extensions"


class EnabledBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _host(request: Request) -> ExtensionHost | None:
    return getattr(request.app.state, "extensions", None)


def _require_host(request: Request) -> ExtensionHost:
    host = _host(request)
    if host is None:
        raise HTTPException(status_code=409, detail=OFF_REASON)
    return host


def _unknown(extension_id: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"No extension {extension_id!r} is installed.")


@router.get("")
async def list_extensions(request: Request, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    """Every installed extension (state, tools, call counts, last error) and the folders that could not be loaded."""
    host = _host(request)
    if host is None:
        return {"available": False, "reason": OFF_REASON, "extensions": [], "problems": []}
    return {"available": True, "reason": None, "extensions": [v.as_dict() for v in host.overview()],
            "problems": [problem_dict(p) for p in host.problems()]}


@router.put("/{extension_id}/enabled")
async def set_enabled(extension_id: str, body: EnabledBody, request: Request,
                      user: CurrentUser = Depends(get_current_user), platform=Depends(get_platform)) -> dict[str, Any]:
    host = _require_host(request)
    try:
        host.view(extension_id)
    except UnknownExtension:
        raise _unknown(extension_id) from None
    disabled = [i for i in host.disabled() if i != extension_id] + ([] if body.enabled else [extension_id])
    await run_in_threadpool(settings_store.update, platform.config_file(), {SETTING: disabled})
    return (await host.set_enabled(extension_id, body.enabled)).as_dict()


@router.post("/{extension_id}/restart")
async def restart(extension_id: str, request: Request, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    host = _require_host(request)
    try:
        return (await host.restart(extension_id)).as_dict()
    except UnknownExtension:
        raise _unknown(extension_id) from None
    except ExtensionDisabled:
        raise HTTPException(status_code=409, detail="Turn the extension on before restarting it.") from None


@router.get("/{extension_id}/logs")
async def logs(extension_id: str, request: Request, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    host = _require_host(request)
    try:
        return {"lines": list(host.logs(extension_id))}
    except UnknownExtension:
        raise _unknown(extension_id) from None
