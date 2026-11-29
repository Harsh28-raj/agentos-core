"""OpenAI: a thin wrapper on the OpenAI-compatible provider (OpenAI's base URL; no temperature by default, because
OpenAI's reasoning models reject anything but their own). Limit errors use the shared classification:
`insufficient_quota` = out of credit (QUOTA), "requests per day" = DAILY_LIMIT, other 429s = TRANSIENT."""
from __future__ import annotations

from .openai_compat import OpenAICompatProvider

OPENAI_BASE_URL = "https://api.openai.com/v1"


class OpenAIProvider(OpenAICompatProvider):
    name = "openai"
    label = "OpenAI"

    def __init__(self, api_key: str | None, *, base_url: str = OPENAI_BASE_URL, timeout: float = 60.0,
                 temperature: float | None = None):
        super().__init__(base_url, api_key, timeout=timeout, temperature=temperature)
