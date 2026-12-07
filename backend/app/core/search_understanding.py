"""Plain-language file search, app side (SPEC-P4.4): rules always, the model only when asked, both cached.

`ask(system, user)` is `llm.ask_json` (injected: tests pass a fake; P0.5 swaps the provider beneath it). A missing
key, a model error or an invalid answer all keep the rules result (D-55). Queries are not logged.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from app.core.ttl_cache import TtlCache
from app.search.nlq import SearchIntent, from_model, model_prompt, parse_rules

logger = logging.getLogger(__name__)

Ask = Callable[[str, str], Any]
CACHE_TTL_S = 600
CACHE_ITEMS = 256


class SearchUnderstanding:
    def __init__(self, ask: Ask | None, today: Callable[[], date] = date.today,
                 cache: TtlCache[SearchIntent | None] | None = None):
        self._ask = ask
        self._today = today
        self._cache: TtlCache[SearchIntent | None] = cache or TtlCache(CACHE_TTL_S, CACHE_ITEMS)

    @property
    def model_available(self) -> bool:
        return self._ask is not None

    def understand(self, text: str, use_model: bool = False) -> SearchIntent:
        """Blocking when `use_model` (one model call, then cached): run it in a thread from async code."""
        today = self._today()
        rules = parse_rules(text, today)
        if not use_model or self._ask is None:
            return rules
        return self._model(text, today) or rules

    def _model(self, text: str, today: date) -> SearchIntent | None:
        key = (" ".join(text.split()).lower(), today)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        try:
            intent = from_model(self._ask(model_prompt(today), text), text, today)
        except Exception:  # provider / network / JSON failure: the rules result stands
            logger.warning("Search understanding: the model call failed")
            return None
        if intent is not None:
            self._cache.put(key, intent)
        return intent
