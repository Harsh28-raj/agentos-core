"""Anthropic (Claude) through `ChatAnthropic` (langchain-anthropic).

- No sampling parameters: current Claude models reject `temperature` / `top_p` / `top_k` with a 400.
- `max_tokens` defaults to 16000, a safe ceiling for non-streaming calls.
- Errors: 429 is a per-minute limit (Anthropic has no daily token limit); when there is no `Retry-After`, the wait is
  read from the `anthropic-ratelimit-*-reset` headers. A 400 saying the credit balance is too low is QUOTA (out of
  credit: no retry). 529 "overloaded" and other 5xx are TRANSIENT.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from langchain_core.language_models import BaseChatModel

from .base import ErrorInfo, ErrorKind, Provider, classify_common, retry_after_from, status_code_of

_RESET_HEADERS = ("anthropic-ratelimit-requests-reset", "anthropic-ratelimit-tokens-reset",
                  "anthropic-ratelimit-input-tokens-reset", "anthropic-ratelimit-output-tokens-reset")


def _reset_wait(exc: BaseException, now: datetime | None = None) -> float | None:
    """Seconds until the soonest `anthropic-ratelimit-*-reset` time (RFC 3339) that is still in the future."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    now = now or datetime.now(UTC)
    waits = []
    for name in _RESET_HEADERS:
        value = headers.get(name)
        if not value:
            continue
        try:
            reset = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            continue
        if reset.tzinfo is None:
            reset = reset.replace(tzinfo=UTC)
        wait = (reset - now).total_seconds()
        if wait > 0:
            waits.append(wait)
    return min(waits) if waits else None


class AnthropicProvider(Provider):
    name = "anthropic"
    label = "Anthropic"

    def __init__(self, api_key: str | None, *, base_url: str | None = None, timeout: float = 120.0,
                 max_tokens: int = 16000):
        self.api_key = api_key
        self.base_url = base_url
        self.timeout = timeout
        self.max_tokens = max_tokens

    def chat_model(self, model: str, **overrides: Any) -> BaseChatModel:
        from langchain_anthropic import ChatAnthropic

        params: dict[str, Any] = dict(model=model, api_key=self.api_key, max_retries=0, timeout=self.timeout,
                                      max_tokens=self.max_tokens)
        if self.base_url:
            params["base_url"] = self.base_url
        params.update(overrides)
        return ChatAnthropic(**params)

    def classify(self, exc: BaseException) -> ErrorInfo:
        code = status_code_of(exc)
        text = str(exc).lower()
        if code == 400 and "credit balance" in text:
            return ErrorInfo(ErrorKind.QUOTA)
        if code == 429:
            return ErrorInfo(ErrorKind.TRANSIENT, retry_after_from(exc) or _reset_wait(exc))
        return classify_common(exc)
