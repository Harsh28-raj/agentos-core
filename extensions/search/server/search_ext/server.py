"""Search MCP server (SPEC-P4.5). Read-only: it queries `search.db` and `content.db`, which the core keeps current.

Runs on the core runtime (D-46) and reuses `app.search` (the same results as `GET /api/v1/search/files|content`). It
never imports the app's config: paths and the Ollama address come in the core's JSON context. Logs go to stderr and
never contain queries.
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from app.core.brand import ENV_PREFIX

CONTEXT_ENV = f"{ENV_PREFIX}_EXTENSION_CONTEXT"  # same name as app/extensions/core_runtime.py (tested)
UNAVAILABLE = "search is not available"
MAX_LIMIT = 50

logger = logging.getLogger("search_ext")


class SearchUnavailable(RuntimeError):
    """No context from the core, or an index can't be opened."""


@dataclass(frozen=True, slots=True)
class SearchContext:
    search_db: str
    content_db: str
    ollama_base_url: str
    embedding_model: str


def context_from_env(environ: Mapping[str, str] | None = None) -> SearchContext:
    text = (os.environ if environ is None else environ).get(CONTEXT_ENV)
    try:
        data = json.loads(text or "")
        ctx = SearchContext(data["search_db"], data["content_db"], data["ollama_base_url"], data["embedding_model"])
    except (ValueError, KeyError, TypeError) as e:
        raise SearchUnavailable(UNAVAILABLE) from e
    if not all(isinstance(v, str) and v for v in (ctx.search_db, ctx.content_db, ctx.embedding_model)):
        raise SearchUnavailable(UNAVAILABLE)
    return ctx


class Searches:
    """Both indexes, opened on first use. Lazy imports keep a missing context cheap."""

    def __init__(self, ctx: SearchContext) -> None:
        self._ctx = ctx
        self._files: Any = None
        self._content: Any = None

    def files(self, query: str, limit: int, ext: str | None) -> dict[str, Any]:
        from app.search import FileIndex, SearchFilters
        from app.search.results import file_result_dict

        if self._files is None:
            self._files = self._open(lambda: FileIndex(self._ctx.search_db))
        filters = SearchFilters(ext=ext.lower().lstrip(".")) if ext else None
        return {"results": [file_result_dict(r) for r in self._files.query(query, _clamp(limit), filters)]}

    def content(self, query: str, limit: int) -> dict[str, Any]:
        from app.search.rank import ContentIndex, HybridSearch, OllamaConfig, OllamaEmbedder
        from app.search.results import content_hit_dict

        if self._content is None:
            embedder = OllamaEmbedder(OllamaConfig(self._ctx.ollama_base_url, self._ctx.embedding_model))
            self._content = self._open(lambda: HybridSearch(ContentIndex(self._ctx.content_db), embedder))
        found = self._content.run(query, _clamp(limit))
        return {"results": [content_hit_dict(h) for h in found.hits], "keyword_only": found.keyword_only}

    @staticmethod
    def _open(factory: Callable[[], Any]) -> Any:
        try:
            return factory()
        except Exception as e:  # noqa: BLE001 - a missing or locked database must not crash the server
            logger.warning("search index unavailable: %s", type(e).__name__)
            raise SearchUnavailable(UNAVAILABLE) from e


def _clamp(limit: int) -> int:
    return max(1, min(int(limit), MAX_LIMIT))


def build_server(searches: Callable[[], Searches]) -> Any:
    from mcp.server import MCPServer

    server = MCPServer("search")
    cache: list[Searches] = []

    def get() -> Searches:
        if not cache:
            cache.append(searches())
        return cache[0]

    @server.tool()
    def search_files(query: str, limit: int = 10, ext: str | None = None) -> dict[str, Any]:
        """Find files and folders on this computer by name or by a folder name on their path (every word must
        match). `ext` limits to one file type, e.g. "pdf". Returns path, name, folder, size, modified (epoch seconds),
        is_dir. Read-only."""
        return get().files(query, limit, ext)

    @server.tool()
    def search_content(query: str, limit: int = 10) -> dict[str, Any]:
        """Find documents by what they say (words and meaning), in the folders the user chose in Settings. Returns
        path, a snippet of the best passage and whether it matched by keyword, meaning or both. `keyword_only` is
        true when meaning search is off (Ollama not running). Read-only."""
        return get().content(query, limit)

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")  # stderr
    build_server(lambda: Searches(context_from_env())).run()
