"""User-facing limit messages: which provider, which limit, when it resets, what answers meanwhile (vision §4.3)."""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .base import Candidate, Notice


def format_wait(seconds: float | None) -> str:
    if seconds is None:
        return ""
    if seconds < 60:
        return "less than a minute"
    minutes = math.ceil(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def _who(c: Candidate) -> str:
    return f"{c.provider.label} ({c.model})"


def _problem(notice: Notice) -> str:
    from .base import ErrorKind

    info, who = notice.info, _who(notice.candidate)
    limit = f" ({info.limit})" if info.limit else ""
    wait = format_wait(info.retry_after)
    if info.kind is ErrorKind.QUOTA:
        return f"{who} is out of credit or over its spend limit"
    if info.kind is ErrorKind.DAILY_LIMIT:
        return f"{who} daily limit reached{limit}" + (f", resets in {wait}" if wait else "")
    if info.kind is ErrorKind.TRANSIENT:
        return f"{who} is busy{limit}" + (f", try again in {wait}" if wait else "")
    if info.kind is ErrorKind.UNAVAILABLE:
        return f"{who} can't be reached"
    if info.kind is ErrorKind.AUTH:
        return f"{who} rejected the API key"
    return f"{who} couldn't handle this request"


def notice_message(notice: Notice) -> str:
    """'Groq (openai/gpt-oss-20b) daily limit reached (tokens per day), resets in 2 h 14 min.
    Using Ollama (llama3.2) until then.'"""
    text = _problem(notice) + "."
    if notice.next_candidate is not None:
        text += f" Using {_who(notice.next_candidate)} until then."
    return text


def exhausted_message(notices: Sequence[Notice], skipped: Sequence[tuple[Candidate, float]]) -> str:
    """Nothing left to answer: say why for each model, the soonest reset, and how to add another provider."""
    reasons = [_problem(n) for n in notices]
    reasons += [f"{_who(c)} paused after recent errors" + (f", back in {format_wait(s)}" if s else "")
                for c, s in skipped]
    waits = [n.info.retry_after for n in notices if n.info.retry_after] + [s for _, s in skipped if s]
    text = "No model is available right now."
    if reasons:
        text += " " + "; ".join(reasons) + "."
    if waits:
        text += f" The soonest one is back in {format_wait(min(waits))}."
    return text + " To keep working, add another provider key or install Ollama for offline use."
