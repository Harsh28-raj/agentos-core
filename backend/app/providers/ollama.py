"""Ollama: local models through Ollama's OpenAI-compatible endpoint (D-27). No key and no quota, so it is the
last fallback. When Ollama is not running, the connection error moves on at once instead of retrying."""
from __future__ import annotations

from app.providers.base import ErrorInfo, ErrorKind, classify_common
from app.providers.openai_compat import OpenAICompatProvider

OLLAMA_BASE_URL = "http://localhost:11434/v1"


class OllamaProvider(OpenAICompatProvider):
    name = "ollama"
    label = "Ollama"

    def __init__(self, base_url: str = OLLAMA_BASE_URL, *, timeout: float = 120.0, temperature: float = 0.0):
        # Local models are slower than hosted ones, hence the longer timeout
        super().__init__(base_url, "ollama", timeout=timeout, temperature=temperature)

    def classify(self, exc: BaseException) -> ErrorInfo:
        info = classify_common(exc)
        if info.kind is ErrorKind.DAILY_LIMIT:  # Ollama has no quota; a 429 just means it is busy
            return ErrorInfo(ErrorKind.TRANSIENT, info.retry_after)
        return info
