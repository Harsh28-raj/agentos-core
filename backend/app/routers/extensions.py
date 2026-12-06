"""Extensions page API (SPEC-P2.6): list, turn on/off, restart, log tail; registry install / update / uninstall
(SPEC-P3.3). Desktop mode only.

The on/off choice is saved in `config.toml` (`disabled_extensions`) before the host acts, so it survives a restart
even if stopping fails. Log lines are the extension's own stderr tail, kept in memory and sent only on request.
"""
from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.core import config, settings_store
from app.core.deps import CurrentUser, get_current_user
from app.extensions.host import ExtensionDisabled, ExtensionHost
from app.extensions.installer import Approval, ExtensionInstaller, InstallError, InstallErrorKind, default_installer
from app.extensions.manifest import Permission
from app.extensions.permissions import MAX_SECRET_LENGTH, KeychainUnavailable, UndeclaredSecret
from app.extensions.registry import RegistryError
from app.extensions.supervisor import UnknownExtension
from app.extensions.views import ExtensionView, problem_dict, registry_entry_dict
from app.routers.settings import desktop_only, get_platform

router = APIRouter(prefix="/api/v1/extensions", tags=["Extensions"], dependencies=[Depends(desktop_only)])

OFF_REASON = "Extensions are turned off (EXTENSIONS_ENABLED=false)."
SETTING = "disabled_extensions"


class EnabledBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class SecretBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1, max_length=MAX_SECRET_LENGTH)


def _host(request: Request) -> ExtensionHost | None:
    return getattr(request.app.state, "extensions", None)


def _require_host(request: Request) -> ExtensionHost:
    host = _host(request)
    if host is None:
        raise HTTPException(status_code=409, detail=OFF_REASON)
    return host


class InstallBody(BaseModel):
    """Exactly what the install prompt showed and the user accepted (SPEC-P3.3)."""

    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=64)
    permissions: list[Permission] = Field(default_factory=list, max_length=len(Permission))
    full_trust: bool = False

    def approval(self) -> Approval:
        return Approval(self.version, frozenset(self.permissions), self.full_trust)


class NewInstallBody(InstallBody):
    id: str = Field(min_length=3, max_length=64)


_INSTALL_STATUS = {
    InstallErrorKind.NOT_FOUND: 404, InstallErrorKind.CONFLICT: 409, InstallErrorKind.UNAPPROVED: 409,
    InstallErrorKind.VERIFICATION: 400, InstallErrorKind.DOWNLOAD: 502, InstallErrorKind.ENVIRONMENT: 503,
    InstallErrorKind.FILESYSTEM: 500,
}


def get_installer(request: Request) -> ExtensionInstaller:
    """One installer per app (it caches the registry index), built on first use; overridden in tests."""
    host = _require_host(request)
    installer = getattr(request.app.state, "extension_installer", None)
    if installer is None:
        installer = request.app.state.extension_installer = default_installer(host, config.EXTENSIONS_REGISTRY_URL)
    return installer


def _unknown(extension_id: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"No extension {extension_id!r} is installed.")


@router.get("")
async def list_extensions(request: Request, user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    """Every installed extension (state, tools, call counts, last error) and the folders that could not be loaded."""
    host = _host(request)
    if host is None:
        return {"available": False, "reason": OFF_REASON, "extensions": [], "problems": []}
    views = await run_in_threadpool(host.overview)  # keychain reads for declared secrets block
    return {"available": True, "reason": None, "extensions": [v.as_dict() for v in views],
            "problems": [problem_dict(p) for p in host.problems()]}


@router.put("/{extension_id}/enabled")
async def set_enabled(extension_id: str, body: EnabledBody, request: Request,
                      user: CurrentUser = Depends(get_current_user), platform=Depends(get_platform)) -> dict[str, Any]:
    host = _require_host(request)
    if not host.is_known(extension_id):
        raise _unknown(extension_id)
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


@router.put("/{extension_id}/secrets/{name}")
async def set_secret(extension_id: str, name: str, body: SecretBody, request: Request,
                     user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    """Stores a secret the extension declared in the OS keychain (SPEC-P3.1); the value is never returned."""
    host = _require_host(request)
    return await _secret_change(extension_id, name, host.set_secret(extension_id, name, body.value))


@router.delete("/{extension_id}/secrets/{name}")
async def delete_secret(extension_id: str, name: str, request: Request,
                        user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    host = _require_host(request)
    return await _secret_change(extension_id, name, host.delete_secret(extension_id, name))


async def _secret_change(extension_id: str, name: str, change: Awaitable[ExtensionView]) -> dict[str, Any]:
    try:
        return (await change).as_dict()
    except UnknownExtension:
        raise _unknown(extension_id) from None
    except UndeclaredSecret:
        raise HTTPException(status_code=400, detail=f"The extension does not declare a secret named {name!r}.") from None
    except KeychainUnavailable:
        raise HTTPException(status_code=503, detail="The system keychain is not available.") from None


# --- registry (SPEC-P3.3) -----------------------------------------------------------------------------------------

@router.get("/registry")
async def registry(request: Request, refresh: bool = False, user: CurrentUser = Depends(get_current_user),
                   installer: ExtensionInstaller = Depends(get_installer)) -> dict[str, Any]:
    """What the registry offers, with described permissions and the installed version of each."""
    host = _require_host(request)
    try:
        index = await installer.registry.index(refresh=refresh)
    except RegistryError as e:
        return {"available": False, "reason": f"The extension registry is unavailable: {e}", "entries": []}
    return {"available": True, "reason": None,
            "entries": [registry_entry_dict(entry, host.installed(entry.id)) for entry in index.entries]}


@router.post("/install", status_code=201)
async def install(body: NewInstallBody, request: Request, user: CurrentUser = Depends(get_current_user),
                  installer: ExtensionInstaller = Depends(get_installer)) -> dict[str, Any]:
    host = _require_host(request)
    await _installing(installer.install(body.id, body.approval()))
    return (await run_in_threadpool(host.view, body.id)).as_dict()


@router.post("/{extension_id}/update")
async def update(extension_id: str, body: InstallBody, request: Request, user: CurrentUser = Depends(get_current_user),
                 installer: ExtensionInstaller = Depends(get_installer)) -> dict[str, Any]:
    host = _require_host(request)
    await _installing(installer.update(extension_id, body.approval()))
    return (await run_in_threadpool(host.view, extension_id)).as_dict()


@router.delete("/{extension_id}", status_code=204)
async def uninstall(extension_id: str, request: Request, user: CurrentUser = Depends(get_current_user),
                    installer: ExtensionInstaller = Depends(get_installer), platform=Depends(get_platform)) -> Response:
    """Stops it, deletes its folder and its keychain secrets, and forgets that it was turned off."""
    host = _require_host(request)
    await _installing(installer.uninstall(extension_id))
    if extension_id in host.disabled():
        remaining = [i for i in host.disabled() if i != extension_id]
        await run_in_threadpool(settings_store.update, platform.config_file(), {SETTING: remaining})
    return Response(status_code=204)


async def _installing(operation: Awaitable[None]) -> None:
    try:
        await operation
    except InstallError as e:
        raise HTTPException(status_code=_INSTALL_STATUS[e.kind], detail=f"{str(e)[:1].upper()}{str(e)[1:]}.") from None
