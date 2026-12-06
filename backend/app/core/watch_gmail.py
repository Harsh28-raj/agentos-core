"""Gmail calls for Watches (SPEC-P5.3), in one adapter: history since a cursor, sent / answered threads, drafts.

Blocking (googleapiclient); callers run it in a thread. Reads metadata only (From, To, Subject, snippet); the one
write is `create_draft` (a draft, never sent), reached only after the user approved its exact text.
"""
from __future__ import annotations

import base64
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

from app.core.watches import InboundMessage, SentMessage

HISTORY_PAGES = 5          # ≤ 500 history records per poll; a bigger gap jumps to now
MESSAGES_PER_POLL = 50     # metadata reads per poll at most
SENT_LIMIT = 30


class HistoryExpired(Exception):
    """The stored history id is older than Gmail keeps (404): start again from now."""


def _header(message: dict[str, Any], name: str) -> str:
    for header in (message.get("payload") or {}).get("headers") or ():
        if str(header.get("name", "")).lower() == name.lower():
            return str(header.get("value") or "")
    return ""


def _received(message: dict[str, Any]) -> datetime:
    return datetime.fromtimestamp(int(message.get("internalDate") or 0) / 1000, UTC)


def _status(error: Exception) -> int | None:
    return getattr(getattr(error, "resp", None), "status", None)


class GmailWatchApi:
    def __init__(self, service_for: Callable[[str], Any] | None = None):
        if service_for is None:
            from app.ai.tools.google_auth import gmail_service
            service_for = gmail_service
        self._service_for = service_for

    def current_history_id(self, user_id: str) -> str:
        return str(self._service_for(user_id).users().getProfile(userId="me").execute()["historyId"])

    def inbound_since(self, user_id: str, history_id: str) -> tuple[list[InboundMessage], str]:
        """New inbox messages (not sent by the user) since `history_id`, and the history id to continue from."""
        service = self._service_for(user_id)
        ids: list[str] = []
        latest, token = history_id, None
        for _ in range(HISTORY_PAGES):
            try:
                page = service.users().history().list(userId="me", startHistoryId=history_id, pageToken=token,
                                                      historyTypes=["messageAdded"], labelId="INBOX").execute()
            except Exception as e:
                if _status(e) == 404:
                    raise HistoryExpired from None
                raise
            latest = str(page.get("historyId") or latest)
            for record in page.get("history") or ():
                for added in record.get("messagesAdded") or ():
                    labels = set(added.get("message", {}).get("labelIds") or ())
                    if "INBOX" in labels and not labels & {"SENT", "DRAFT"}:
                        ids.append(added["message"]["id"])
            token = page.get("nextPageToken")
            if not token:
                break
        if token:  # more than the cap: skip ahead rather than fall behind for good
            latest = self.current_history_id(user_id)
        unique = list(dict.fromkeys(ids))[:MESSAGES_PER_POLL]
        return [self._inbound(service, msg_id) for msg_id in unique], latest

    def _inbound(self, service: Any, msg_id: str) -> InboundMessage:
        m = service.users().messages().get(userId="me", id=msg_id, format="metadata",
                                           metadataHeaders=["From", "Subject"]).execute()
        return InboundMessage(str(m.get("id", msg_id)), str(m.get("threadId", "")), _header(m, "From"),
                              _header(m, "Subject"), str(m.get("snippet") or ""), _received(m))

    def sent_messages(self, user_id: str, days: int) -> list[SentMessage]:
        service = self._service_for(user_id)
        listed = service.users().messages().list(userId="me", q=f"in:sent newer_than:{days}d",
                                                 maxResults=SENT_LIMIT).execute()
        found = []
        for item in listed.get("messages") or ():
            m = service.users().messages().get(userId="me", id=item["id"], format="metadata",
                                               metadataHeaders=["To", "Subject"]).execute()
            found.append(SentMessage(str(m.get("threadId", "")), _header(m, "To"), _header(m, "Subject"),
                                     str(m.get("snippet") or ""), _received(m)))
        return found

    def answered_threads(self, user_id: str, days: int) -> set[str]:
        """Threads with an inbox message in the last `days` (someone answered)."""
        listed = self._service_for(user_id).users().messages().list(
            userId="me", q=f"in:inbox newer_than:{days}d", maxResults=500).execute()
        return {str(m.get("threadId")) for m in listed.get("messages") or () if m.get("threadId")}

    def create_draft(self, user_id: str, thread_id: str | None, to: str, subject: str, body: str) -> str:
        message = EmailMessage()
        message["To"], message["Subject"] = to, subject
        message.set_content(body)
        draft: dict[str, Any] = {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}
        if thread_id:
            draft["threadId"] = thread_id
        created = self._service_for(user_id).users().drafts().create(userId="me", body={"message": draft}).execute()
        return str(created.get("id", ""))
