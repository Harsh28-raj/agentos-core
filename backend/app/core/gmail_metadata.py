"""Many Gmail messages' metadata in a few HTTP requests (Gmail batch API).

Fetching one message per request cost a round trip each: 30 messages took ~16 s for the Mail page. A batch carries up
to `BATCH_SIZE` requests in one HTTP call. Shared by the Mail digest, the Gmail search tool and Watches.
"""
from __future__ import annotations

import html
from collections.abc import Sequence
from typing import Any


def snippet_text(message: dict[str, Any]) -> str:
    """Gmail's `snippet` is HTML-escaped ("Here&#39;s"): plain text for display and for the model."""
    return html.unescape(str(message.get("snippet") or ""))


# Gmail allows 100 calls per batch but advises at most 50: larger batches get rate-limited
BATCH_SIZE = 50


def get_metadata(service: Any, ids: Sequence[str], headers: Sequence[str]) -> list[dict[str, Any]]:
    """`format=metadata` messages for `ids` (duplicates dropped), in the order of `ids`. The first failed request is
    raised (an `HttpError`, as a single `get().execute()` would raise), so callers keep their error handling."""
    wanted = list(dict.fromkeys(ids))
    found: dict[str, dict[str, Any]] = {}
    errors: list[Exception] = []

    def collect(request_id: str, response: dict[str, Any] | None, exception: Exception | None) -> None:
        if exception is not None:
            errors.append(exception)
        elif response is not None:
            found[request_id] = response

    for start in range(0, len(wanted), BATCH_SIZE):
        batch = service.new_batch_http_request(callback=collect)
        for msg_id in wanted[start:start + BATCH_SIZE]:
            batch.add(service.users().messages().get(userId="me", id=msg_id, format="metadata",
                                                     metadataHeaders=list(headers)), request_id=msg_id)
        batch.execute()
        if errors:
            raise errors[0]
    return [found[msg_id] for msg_id in wanted if msg_id in found]
