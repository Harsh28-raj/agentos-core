"""Connect Google from the desktop app (SPEC-P5.1b). Desktop mode only.

`start` (authenticated) opens Google's consent page in the default browser; Google redirects the browser to
`callback` on this local backend, which has no token to send: the single-use state that `start` created for the
signed-in local user is the proof. Tokens go to the OS keychain through `token_store()` (SPEC-P5.1).
"""
from __future__ import annotations

import html
import logging
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse

from app.core import brand, config
from app.core.deps import CurrentUser, get_current_user
from app.core.google_desktop_auth import DesktopSignIn, SignInExpired, google_flow_factory
from app.core.google_tokens import TokenStoreUnavailable, token_store
from app.platform import Platform, Unsupported
from app.routers.settings import desktop_only, get_platform

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/integrations/google/desktop", tags=["Integrations"],
                   dependencies=[Depends(desktop_only)])

CALLBACK_PATH = "/api/v1/integrations/google/desktop/callback"
CONSENT_PREFIX = "https://accounts.google.com/"


def desktop_configured() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


@lru_cache(maxsize=1)
def get_sign_in() -> DesktopSignIn:
    return DesktopSignIn(google_flow_factory(config.GOOGLE_CLIENT_ID or "", config.GOOGLE_CLIENT_SECRET or "",
                                             config.GOOGLE_SCOPES))


@router.post("/start")
async def start(request: Request, user: CurrentUser = Depends(get_current_user),
                sign_in: DesktopSignIn = Depends(get_sign_in), platform: Platform = Depends(get_platform)):
    if not desktop_configured():
        raise HTTPException(status_code=503, detail=f"Google is not set up yet: add a Desktop app OAuth client "
                            f"(google_client_id in config.toml, `{brand.NAME} keys set google` for its secret).")
    redirect_uri = f"http://127.0.0.1:{request.url.port}{CALLBACK_PATH}"
    url = sign_in.start(user.id, redirect_uri)
    if not url.startswith(CONSENT_PREFIX):  # the factory builds Google's URL; never open anything else
        raise HTTPException(status_code=500, detail="Unexpected sign-in address")
    opened = await run_in_threadpool(platform.open_url, url)
    return {"url": url, "opened": not isinstance(opened, Unsupported)}


@router.get("/callback", include_in_schema=False, response_class=HTMLResponse)
async def callback(code: str | None = None, state: str | None = None, error: str | None = None,
                   sign_in: DesktopSignIn = Depends(get_sign_in)) -> HTMLResponse:
    if error or not code or not state or len(code) > 2048 or len(state) > 256:
        return _page("Google sign-in was cancelled or failed.", "Try again from the app.", 400)
    try:
        user_id, info = await run_in_threadpool(sign_in.finish, state, code)
    except SignInExpired:
        return _page("This sign-in link has expired or was already used.", "Start again from the app.", 400)
    except Exception:
        logger.exception("Google desktop sign-in: token exchange failed")
        return _page("Google sign-in failed.", "Try again from the app.", 400)
    try:
        await run_in_threadpool(token_store().save, user_id, info)
    except TokenStoreUnavailable:
        return _page("Signed in, but the OS keychain is not available.", "The tokens were not saved.", 503)
    return _page("Google is connected.", f"You can close this tab and go back to {brand.DISPLAY_NAME}.", 200)


def _page(title: str, detail: str, status: int) -> HTMLResponse:
    """A fixed page: nothing from the request is echoed."""
    body = (f"<!doctype html><meta charset='utf-8'><title>{html.escape(brand.DISPLAY_NAME)}</title>"
            f"<body style='font-family:system-ui;max-width:32rem;margin:4rem auto'>"
            f"<h1 style='font-size:1.25rem'>{html.escape(title)}</h1><p>{html.escape(detail)}</p></body>")
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
