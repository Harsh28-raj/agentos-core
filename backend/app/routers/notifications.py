"""In-app notifications API (SPEC-P5.3), desktop only: the desktop polls unread ones, shows toasts, marks them read."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from fastapi.concurrency import run_in_threadpool

from app.core.deps import CurrentUser, get_current_user
from app.core.notification_store import NotificationStore
from app.routers.settings import desktop_only

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"], dependencies=[Depends(desktop_only)])


def get_notifications() -> NotificationStore:
    from app.core.watch_jobs import notification_store

    return notification_store()


@router.get("")
async def list_notifications(unread: bool = Query(False), user: CurrentUser = Depends(get_current_user),
                             store: NotificationStore = Depends(get_notifications)) -> dict[str, Any]:
    """Newest first, at most 50; `unread=true` for the ones not yet read."""
    found = await run_in_threadpool(store.unread if unread else store.recent, user.id)
    return {"notifications": found}


@router.post("/read-all", status_code=204)
async def read_all(user: CurrentUser = Depends(get_current_user),
                   store: NotificationStore = Depends(get_notifications)) -> Response:
    await run_in_threadpool(store.mark_all_read, user.id)
    return Response(status_code=204)


@router.post("/{notification_id}/read", status_code=204)
async def read(notification_id: int, user: CurrentUser = Depends(get_current_user),
               store: NotificationStore = Depends(get_notifications)) -> Response:
    await run_in_threadpool(store.mark_read, user.id, notification_id)
    return Response(status_code=204)
