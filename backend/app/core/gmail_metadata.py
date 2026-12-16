"""Many Gmail messages' metadata in a few HTTP requests (Gmail batch API).

Fetching one message per request cost a round trip each: 30 messages took ~16 s for the Mail page. A batch carries up
to `BATCH_SIZE` requests in one HTTP call. Shared by the Mail digest, the Gmail search tool and Watches.

Gmail runs a batch's requests in parallel and refuses some of them when a user has too many at once (429, or 403
`rateLimitExceeded`), most often when the Brief, Mail and Watches read mail together. Only those are sent again,
after a short pause; any other failure is raised at once.
"""
from __future__ import annotations

import html
import time
from collections.abc import Callable, Sequence
from typing import Any


def snippet_text(message: dict[str, Any]) -> str:
    """Gmail's `snippet` is HTML-escaped ("Here&#39;s"): plain text for display and for the model."""
    return html.unescape(str(message.get("snippet") or ""))


# Gmail allows 100 calls per batch and advises at most 50; 25 keeps a batch under the per-user concurrency limit
BATCH_SIZE = 25
RETRY_DELAYS_S = (0.5, 1.0, 2.0)  # pauses before the rate-limited requests are sent again
_RATE_LIMIT_REASONS = ("rateLimitExceeded", "userRateLimitExceeded")


def is_rate_limited(error: Exception) -> bool:
    status = getattr(getattr(error, "resp", None), "status", None)
    return status == 429 or (status == 403 and any(reason in str(error) for reason in _RATE_LIMIT_REASONS))


def get_metadata(service: Any, ids: Sequence[str], headers: Sequence[str],
                 sleep: Callable[[float], None] = time.sleep) -> list[dict[str, Any]]:
    """`format=metadata` messages for `ids` (duplicates dropped), in the order of `ids`. Rate-limited requests are
    retried; the first other failure (an `HttpError`, as a single `get().execute()` would raise) is raised, so callers
    keep their error handling. Still rate-limited after the last retry → that error is raised."""
    wanted = list(dict.fromkeys(ids))
    found: dict[str, dict[str, Any]] = {}
    pending = wanted
    for delay in (*RETRY_DELAYS_S, None):
        limited = _fetch(service, pending, headers, found)
        if not limited:
            break
        if delay is None:
            raise limited[0][1]
        sleep(delay)
        pending = [msg_id for msg_id, _ in limited]
    return [found[msg_id] for msg_id in wanted if msg_id in found]


def _fetch(service: Any, ids: Sequence[str], headers: Sequence[str],
           found: dict[str, dict[str, Any]]) -> list[tuple[str, Exception]]:
    """One pass in batches: fills `found`, returns the rate-limited requests, raises any other failure."""
    limited: list[tuple[str, Exception]] = []
    errors: list[Exception] = []

    def collect(request_id: str, response: dict[str, Any] | None, exception: Exception | None) -> None:
        if exception is None:
            if response is not None:
                found[request_id] = response
        elif is_rate_limited(exception):
            limited.append((request_id, exception))
        else:
            errors.append(exception)

    for start in range(0, len(ids), BATCH_SIZE):
        batch = service.new_batch_http_request(callback=collect)
        for msg_id in ids[start:start + BATCH_SIZE]:
            batch.add(service.users().messages().get(userId="me", id=msg_id, format="metadata",
                                                     metadataHeaders=list(headers)), request_id=msg_id)
        batch.execute()
        if errors:
            raise errors[0]
    return limited
