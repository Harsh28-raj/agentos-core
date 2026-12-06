"""Local text embeddings (SPEC-P4.3): Ollama's `/api/embed`, never raising when Ollama is unavailable.

Interface shape after OpenJarvis ``src/openjarvis/connectors/embeddings.py`` (``OllamaEmbedder``), commit 2e3203b,
Apache-2.0 (reference only; written for httpx). No model is bundled: without Ollama the search is keyword-only.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "nomic-embed-text"
BATCH = 32
TIMEOUT_S = 60.0
# nomic-embed-text was trained with task prefixes; other models ignore them harmlessly
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


class Embedder(Protocol):
    @property
    def model_id(self) -> str: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]] | None: ...

    def embed_query(self, text: str) -> list[float] | None: ...


class Transport(Protocol):
    """The one HTTP call we need; `httpx.Client.post` fits. Injected for tests."""

    def post(self, url: str, *, json: object, timeout: float) -> object: ...


@dataclass(frozen=True, slots=True)
class OllamaConfig:
    base_url: str = "http://127.0.0.1:11434"
    model: str = DEFAULT_MODEL


class OllamaEmbedder:
    """Blocking: call from a thread. Every failure (down, model not pulled, bad reply) → None and one log line."""

    def __init__(self, config: OllamaConfig | None = None, transport: Transport | None = None) -> None:
        self._config = config or OllamaConfig()
        self._transport = transport

    @property
    def model_id(self) -> str:
        return f"ollama:{self._config.model}"

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]] | None:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = self._embed([DOCUMENT_PREFIX + t for t in texts[start:start + BATCH]])
            if batch is None:
                return None
            vectors += batch
        return vectors

    def embed_query(self, text: str) -> list[float] | None:
        result = self._embed([QUERY_PREFIX + text])
        return result[0] if result else None

    def _embed(self, inputs: list[str]) -> list[list[float]] | None:
        url = self._config.base_url.rstrip("/") + "/api/embed"
        try:
            response = self._client().post(url, json={"model": self._config.model, "input": inputs}, timeout=TIMEOUT_S)
            response.raise_for_status()  # type: ignore[attr-defined]
            data = response.json()  # type: ignore[attr-defined]
        except Exception as e:  # noqa: BLE001 - any transport/HTTP/JSON failure means "no embeddings right now"
            logger.info("embeddings unavailable (%s)", type(e).__name__)
            return None
        return _vectors(data, len(inputs))

    def _client(self) -> Transport:
        if self._transport is None:
            import httpx

            self._transport = httpx.Client()
        return self._transport


def _vectors(data: object, expected: int) -> list[list[float]] | None:
    embeddings = data.get("embeddings") if isinstance(data, dict) else None
    if not isinstance(embeddings, list) or len(embeddings) != expected:
        logger.info("embeddings unavailable (unexpected reply)")
        return None
    if not all(isinstance(v, list) and v and all(isinstance(x, int | float) for x in v) for v in embeddings):
        logger.info("embeddings unavailable (unexpected reply)")
        return None
    return [[float(x) for x in v] for v in embeddings]
