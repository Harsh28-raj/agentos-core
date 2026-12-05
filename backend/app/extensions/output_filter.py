"""Filtering of extension tool output before it reaches the model or the user (SPEC-P2.3).

Every string (text blocks, structured keys and values) goes through the core OTP redaction (`app.ai.redaction`),
with code-related wording anywhere in the result counting as context for the rest. Non-text blocks and binary-looking
fields are omitted; recursion, node count and characters are bounded. Pattern-based: not a guarantee against encoded
or unrecognised secrets.
"""
from __future__ import annotations

import math
import re
from typing import Any

from app.ai.redaction import REDACTED, has_code_keyword, redact_codes

from .runner import ToolResult

_CONTEXTUAL_CODE = re.compile(r"(?<!\d)(?:\d{3}[ -]\d{3}|\d{4}[ -]\d{4}|\d{4,8})(?!\d)")
_MAX_NODES = 10_000
_MAX_DEPTH = 20
_MAX_OUTPUT_CHARS = 200_000
_MAX_BLOCKS = 1_000
_OMITTED = "[Content omitted]"
_BINARY_KEYS = frozenset({"data", "base64", "blob", "image", "audio"})


class _OutputFilter:
    """Conservative, bounded JSON filtering; not a general secret-detection or binary-scanning system."""

    def __init__(self) -> None:
        self._nodes = 0
        self._chars = 0

    def clean(self, value: Any, *, context: str = "", depth: int = 0) -> Any:
        self._nodes += 1
        if self._nodes > _MAX_NODES or depth > _MAX_DEPTH:
            return _OMITTED
        if isinstance(value, str):
            self._chars += len(value)
            if self._chars > _MAX_OUTPUT_CHARS:
                return _OMITTED
            result = redact_codes(value, context=context)
            return _CONTEXTUAL_CODE.sub(REDACTED, result) if has_code_keyword(context) or has_code_keyword(value) else result
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if isinstance(value, float) and not math.isfinite(value):
                return _OMITTED
            try:
                original = str(value)
            except ValueError:
                return _OMITTED
            safe = redact_codes(original, context=context)
            if has_code_keyword(context):
                safe = _CONTEXTUAL_CODE.sub(REDACTED, safe)
            return value if safe == original else safe
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, list):
            output = []
            for item in value:
                if self._nodes >= _MAX_NODES:
                    output.append(_OMITTED)
                    break
                output.append(self.clean(item, context=context, depth=depth + 1))
            return output
        if isinstance(value, dict):
            return self._object(value, context, depth)
        return _OMITTED

    def has_code_context(self, value: Any, *, depth: int = 0) -> bool:
        """Find OTP context anywhere in bounded, JSON-like output without inspecting binary fields."""
        self._nodes += 1
        if self._nodes > _MAX_NODES or depth > _MAX_DEPTH:
            return False
        if isinstance(value, str):
            if len(value) > _MAX_OUTPUT_CHARS - self._chars:
                self._chars = _MAX_OUTPUT_CHARS + 1
                return False
            self._chars += len(value)
            return has_code_keyword(value)
        if isinstance(value, list):
            return any(self.has_code_context(item, depth=depth + 1) for item in value)
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str) or key.lower() in _BINARY_KEYS:
                    continue
                if len(key) > _MAX_OUTPUT_CHARS - self._chars:
                    self._chars = _MAX_OUTPUT_CHARS + 1
                    return False
                self._chars += len(key)
                if has_code_keyword(key) or self.has_code_context(item, depth=depth + 1):
                    return True
        return False

    def _object(self, value: dict[Any, Any], context: str, depth: int) -> dict[str, Any]:
        # Sibling labels provide context for forms such as {"subject": "login code", "body": "123456"}.
        has_keyword = has_code_keyword(context)
        for index, (key, item) in enumerate(value.items()):
            if index >= _MAX_NODES:
                break
            if isinstance(key, str) and (has_code_keyword(key[:200]) or (isinstance(item, str) and has_code_keyword(item[:200]))):
                has_keyword = True
                break
        sibling_context = "verification code" if has_keyword else ""
        output: dict[str, Any] = {}
        for key, item in value.items():
            if self._nodes >= _MAX_NODES:
                output[_OMITTED] = _OMITTED
                break
            if not isinstance(key, str):
                return {_OMITTED: _OMITTED}
            if len(key) > _MAX_OUTPUT_CHARS or self._chars > _MAX_OUTPUT_CHARS:
                return {_OMITTED: _OMITTED}
            safe_key = self.clean(key, context=sibling_context, depth=depth + 1)
            if safe_key in output:
                return {_OMITTED: _OMITTED}
            output[safe_key] = (_OMITTED if key.lower() in _BINARY_KEYS else
                                self.clean(item, context=sibling_context, depth=depth + 1))
        return output


def filter_result(result: ToolResult) -> ToolResult:
    """Redact one-time codes from every string and omit non-text content, within fixed size and depth bounds."""
    context_scan = _OutputFilter()
    shared_context = "verification code" if (
        context_scan.has_code_context(result.content)
        or (result.structured is not None and context_scan.has_code_context(result.structured))
    ) else ""
    clean = _OutputFilter()
    blocks: list[dict[str, Any]] = []
    for block in result.content:
        if len(blocks) >= _MAX_BLOCKS:
            blocks.append({"type": "text", "text": _OMITTED})
            break
        text = block.get("text") if isinstance(block, dict) and block.get("type") == "text" else None
        blocks.append({"type": "text", "text": clean.clean(text, context=shared_context)
                       if isinstance(text, str) else _OMITTED})
    structured = clean.clean(result.structured, context=shared_context) if result.structured is not None else None
    return ToolResult(tuple(blocks), structured if isinstance(structured, dict) else None, result.is_error)
