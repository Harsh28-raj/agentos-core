"""Desktop settings API (SPEC-P1.6): config.toml values, provider keys in the OS keychain, first-run state.

Desktop mode only (404 in server mode: a shared server has no per-user config file or keychain). Thin: validation and
storage live in app/core/settings_store.py.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.core import config, settings_store
from app.core.deps import CurrentUser, get_current_user
from app.core.desktop import PROVIDERS

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


def get_platform():
    """The OS platform (keychain, paths); overridden in tests."""
    from app.platform import current
    return current()


def desktop_only() -> None:
    if not config.DESKTOP:
        raise HTTPException(status_code=404, detail="Not found")


class SettingsView(BaseModel):
    values: dict[str, Any]
    effective: dict[str, Any]
    keys: dict[str, str]
    first_run_complete: bool
    data_dir: str
    config_file: str
    restart_required: bool = False


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, Any]


class KeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1, max_length=settings_store.MAX_KEY_LENGTH)


class KeyResult(BaseModel):
    provider: str
    status: str
    restart_required: bool = True


def _running() -> dict[str, Any]:
    return {s.env: getattr(config, s.env) for s in settings_store.SETTINGS if s.env}


def _view(platform, restart_required: bool = False) -> SettingsView:
    path = platform.config_file()
    return SettingsView(
        values=settings_store.values(path),
        effective=settings_store.effective(path, _running()),
        keys=settings_store.key_status(platform, PROVIDERS),
        first_run_complete=settings_store.first_run_complete(path),
        data_dir=str(platform.data_dir()),
        config_file=str(path),
        restart_required=restart_required,
    )


def _secret_name(provider: str) -> str:
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown provider {provider!r}")
    return PROVIDERS[provider]


def _unprocessable(error: settings_store.SettingError) -> HTTPException:
    field = getattr(error, "key", None)
    return HTTPException(status_code=422, detail=f"{field}: {error}" if field else str(error))


@router.get("", response_model=SettingsView, dependencies=[Depends(desktop_only)])
def read_settings(_: CurrentUser = Depends(get_current_user), platform=Depends(get_platform)) -> SettingsView:
    return _view(platform)


@router.patch("", response_model=SettingsView, dependencies=[Depends(desktop_only)])
async def update_settings(body: SettingsPatch, request: Request, _: CurrentUser = Depends(get_current_user),
                          platform=Depends(get_platform)) -> SettingsView:
    try:
        restart = await run_in_threadpool(settings_store.update, platform.config_file(), body.values)
    except settings_store.SettingError as e:
        raise _unprocessable(e) from None
    if "search_folders" in body.values:
        _index_new_folders(request)
    return await run_in_threadpool(_view, platform, restart)


def _index_new_folders(request: Request) -> None:
    """New search folders are indexed now, not at the next half-hourly run (none when background jobs are off)."""
    content = getattr(request.app.state, "content_search", None)
    if content is not None:
        content.index_soon()


@router.post("/first-run", response_model=SettingsView, dependencies=[Depends(desktop_only)])
def complete_first_run(_: CurrentUser = Depends(get_current_user), platform=Depends(get_platform)) -> SettingsView:
    settings_store.mark_first_run_complete(platform.config_file())
    return _view(platform)


@router.put("/keys/{provider}", response_model=KeyResult, dependencies=[Depends(desktop_only)])
def set_key(provider: str, body: KeyBody, _: CurrentUser = Depends(get_current_user),
            platform=Depends(get_platform)) -> KeyResult:
    secret = _secret_name(provider)
    try:
        settings_store.set_key(platform, secret, body.value)
    except settings_store.SettingError as e:
        raise _unprocessable(e) from None
    except settings_store.KeychainUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    return KeyResult(provider=provider, status=settings_store.key_status(platform, {provider: secret})[provider])


@router.delete("/keys/{provider}", response_model=KeyResult, dependencies=[Depends(desktop_only)])
def delete_key(provider: str, _: CurrentUser = Depends(get_current_user), platform=Depends(get_platform)) -> KeyResult:
    secret = _secret_name(provider)
    try:
        settings_store.delete_key(platform, secret)
    except settings_store.KeychainUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    return KeyResult(provider=provider, status=settings_store.key_status(platform, {provider: secret})[provider])
