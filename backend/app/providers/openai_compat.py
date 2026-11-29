"""Generic provider for any OpenAI-style `/chat/completions` API: OpenRouter, Together, LM Studio, vLLM,
self-hosted gateways (vision §4.3). Groq and Ollama are thin subclasses."""
from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel

from .base import Provider


class OpenAICompatProvider(Provider):
    name = "openai_compat"
    label = "OpenAI-compatible"

    def __init__(self, base_url: str, api_key: str | None, *, name: str | None = None, label: str | None = None,
                 timeout: float = 60.0, temperature: float | None = 0.0):
        # temperature=None sends none: reasoning models reject anything but their default
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature
        if name:
            self.name = name
        if label:
            self.label = label

    def chat_model(self, model: str, **overrides: Any) -> BaseChatModel:
        from langchain_openai import ChatOpenAI

        params: dict[str, Any] = dict(model=model, base_url=self.base_url, api_key=self.api_key or "not-needed",
                                      max_retries=0, timeout=self.timeout)
        if self.temperature is not None:
            params["temperature"] = self.temperature
        params.update(overrides)
        return ChatOpenAI(**params)
