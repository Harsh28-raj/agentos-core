"""Past-day mail digest by class, and recent login codes for the OTP card (SPEC-P5.2a).

Pure logic plus one injected `fetch(user_id, query, limit) -> Gmail metadata messages`; no FastAPI and no config
import. Only sender, subject and snippet are read. Everything in `digest()` is code-redacted; `codes()` is for the
OTP card in the UI only and must never feed an LLM, a log or a tool result.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app.ai.redaction import find_codes, has_code_keyword, redact_codes
from app.core.ttl_cache import TtlCache

MailClass = Literal["important", "fyi", "promo", "spam"]
# Where an item's class came from (SPEC-P5.2b): a Gmail label, the P5.2a rule for uncategorised mail, or the model.
Source = Literal["labels", "fallback", "model"]
Fetch = Callable[[str, str, int], list[dict[str, Any]]]

CLASSES: tuple[MailClass, ...] = ("important", "fyi", "promo", "spam")
DIGEST_LIMIT = 50
CODES_LIMIT = 3
CODE_SHOWN_FOR = timedelta(minutes=10)
NO_SUBJECT = "(no subject)"
DIGEST_CACHE_S = 60.0  # /digest then /triage (and a quick reopen) read Gmail once
DIGEST_CACHE_ITEMS = 16
# Gmail categories decide on their own (FINAL_PLAN §6.4); STARRED is the user's own signal.
DECIDING_LABELS = frozenset({"SPAM", "STARRED", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_UPDATES",
                             "CATEGORY_FORUMS"})


@dataclass(frozen=True, slots=True)
class MailMessage:
    id: str
    sender: str
    subject: str
    snippet: str
    received: datetime
    labels: tuple[str, ...]


def _header(message: dict[str, Any], name: str) -> str:
    for header in (message.get("payload") or {}).get("headers") or ():
        if str(header.get("name", "")).lower() == name.lower():
            return str(header.get("value") or "")
    return ""


def parse_message(message: dict[str, Any]) -> MailMessage:
    millis = int(message.get("internalDate") or 0)
    return MailMessage(str(message.get("id", "")), _header(message, "From"), _header(message, "Subject") or NO_SUBJECT,
                       str(message.get("snippet") or ""), datetime.fromtimestamp(millis / 1000, UTC),
                       tuple(message.get("labelIds") or ()))


def classify(labels: Iterable[str]) -> MailClass:
    """Gmail's own labels first (FINAL_PLAN §6.4); the LLM decides Important vs FYI only in P5.2b."""
    labels = set(labels)
    if "SPAM" in labels:
        return "spam"
    if "CATEGORY_PROMOTIONS" in labels:
        return "promo"
    if labels & {"IMPORTANT", "STARRED"}:
        return "important"
    return "fyi"


def is_uncategorised(labels: Iterable[str]) -> bool:
    """Primary-tab mail that no Gmail label decides: the model picks Important vs FYI for it (SPEC-P5.2b)."""
    return not DECIDING_LABELS.intersection(labels)


def _after(moment: datetime) -> str:
    return f"after:{int(moment.timestamp())}"


class MailDigest:
    def __init__(self, fetch: Fetch, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
                 cache: TtlCache[dict[str, Any]] | None = None):
        self._fetch, self._clock = fetch, clock
        self._cache = cache or TtlCache(DIGEST_CACHE_S, DIGEST_CACHE_ITEMS)

    def _recent(self, user_id: str, since: datetime, limit: int) -> list[MailMessage]:
        messages = (parse_message(m) for m in self._fetch(user_id, _after(since), limit))
        return sorted((m for m in messages if m.received >= since), key=lambda m: m.received, reverse=True)

    def digest(self, user_id: str, hours: int = 24) -> dict[str, Any]:
        """The redacted digest; the same (user, hours) within a minute comes from the cache."""
        cached = self._cache.get((user_id, hours))
        if cached is None:
            cached = self._build(user_id, hours)
            self._cache.put((user_id, hours), cached)
        return cached

    def _build(self, user_id: str, hours: int) -> dict[str, Any]:
        messages = self._recent(user_id, self._clock() - timedelta(hours=hours), DIGEST_LIMIT)
        counts = dict.fromkeys(CLASSES, 0)
        listed = []
        for message in messages:
            kind = classify(message.labels)
            counts[kind] += 1
            if kind != "spam":
                listed.append(_safe_view(message, kind, "fallback" if is_uncategorised(message.labels) else "labels"))
        return {"hours": hours, "total": len(messages), "counts": counts, "messages": listed}

    def codes(self, user_id: str, minutes: int = 15) -> list[dict[str, Any]]:
        now = self._clock()
        found = []
        for message in self._recent(user_id, now - timedelta(minutes=minutes), DIGEST_LIMIT):
            expires = message.received + CODE_SHOWN_FOR
            if expires <= now or not (has_code_keyword(message.subject) or has_code_keyword(message.snippet)):
                continue
            code = next(iter(find_codes(message.snippet, context=message.subject) or find_codes(message.subject)), None)
            if code:
                found.append({"message_id": message.id, "sender": message.sender, "code": code,
                              "received": message.received.isoformat(), "expires_at": expires.isoformat()})
            if len(found) == CODES_LIMIT:
                break
        return found


def _safe_view(message: MailMessage, kind: MailClass, source: Source) -> dict[str, Any]:
    """What may leave the core: codes redacted in subject and snippet (the subject is the snippet's context)."""
    return {"id": message.id, "sender": message.sender, "subject": redact_codes(message.subject),
            "snippet": redact_codes(message.snippet, context=message.subject),
            "received": message.received.isoformat(), "class": kind, "source": source}


def gmail_fetch(user_id: str, query: str, limit: int) -> list[dict[str, Any]]:
    """Metadata (From, Subject, snippet, labels, date) of the newest messages matching `query`."""
    from app.ai.tools.google_auth import gmail_service

    service = gmail_service(user_id)
    listed = service.users().messages().list(userId="me", q=query, maxResults=limit).execute()
    ids: Sequence[str] = [m["id"] for m in listed.get("messages") or ()]
    return [service.users().messages().get(userId="me", id=msg_id, format="metadata",
                                           metadataHeaders=["From", "Subject"]).execute() for msg_id in ids]
