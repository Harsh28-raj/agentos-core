"""Model prices (app/core/pricing.json) and the cost of one model call.

LangChain's `usage_metadata["input_tokens"]` already includes cached tokens; `input_token_details` says how many
of them were cache reads / cache writes. Cache reads are billed at `input * (1 - cached_input_discount)`, cache
writes at the input price unless a model lists `cache_write`. A model without a price gets `None`, never a guess.
"""
import json
from functools import lru_cache
from pathlib import Path

PRICING_FILE = Path(__file__).with_name("pricing.json")


@lru_cache(maxsize=1)
def prices() -> dict[str, dict]:
    return json.loads(PRICING_FILE.read_text(encoding="utf-8"))["models"]


def call_cost(model: str | None, input_tokens: int = 0, output_tokens: int = 0,
              cache_read_tokens: int = 0, cache_write_tokens: int = 0) -> float | None:
    """USD cost of one model call, or None if the model has no price in pricing.json."""
    price = prices().get(model or "")
    if not price:
        return None
    per_token = 1 / 1_000_000
    cache_read = min(cache_read_tokens, input_tokens)
    cache_write = min(cache_write_tokens, input_tokens - cache_read)
    plain_input = input_tokens - cache_read - cache_write
    read_price = price["input"] * (1 - price.get("cached_input_discount", 0))
    write_price = price.get("cache_write", price["input"])
    return (plain_input * price["input"] + cache_read * read_price + cache_write * write_price
            + output_tokens * price["output"]) * per_token


def usage_parts(usage: dict) -> tuple[int, int, int, int]:
    """(input, output, cache_read, cache_write) from a LangChain usage_metadata dict."""
    details = usage.get("input_token_details") or {}
    return (int(usage.get("input_tokens", 0) or 0), int(usage.get("output_tokens", 0) or 0),
            int(details.get("cache_read", 0) or 0), int(details.get("cache_creation", 0) or 0))
