import json
import re
import uuid
from collections.abc import Iterable
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from langchain_core.utils.function_calling import convert_to_openai_tool

_NAME_RE = re.compile(r'\{.*"name"\s*:\s*".*?.*\}', re.DOTALL | re.IGNORECASE)
_FUNCTION_RE = re.compile(r'\{.*"type"\s*:\s*"function".*\}', re.DOTALL | re.IGNORECASE)


def tool_names(tools: Iterable[Any]) -> frozenset[str]:
    names = set()
    for t in tools:
        try:
            names.add(convert_to_openai_tool(t)["function"]["name"])
        except Exception:
            name = getattr(t, "name", None) or (t.get("name") if isinstance(t, dict) else None)
            if name:
                names.add(name)
    return frozenset(names)


def parse_fallback_json(ai_message: AIMessage, allowed_tools: Iterable[str] = ()) -> AIMessage:
    """Small Llama models sometimes print a tool call as JSON text instead of a native tool call.
    Converts that text into a real tool call so the ReAct loop can execute it.

    Only names of tools actually bound to the model are accepted: otherwise an ordinary answer
    such as '{"name": "Alice", "age": 30}' would be swallowed and turned into a bogus call."""
    allowed = set(allowed_tools)
    if not allowed or ai_message.tool_calls or not ai_message.content or not isinstance(ai_message.content, str):
        return ai_message
    match = _NAME_RE.search(ai_message.content) or _FUNCTION_RE.search(ai_message.content)
    if not match:
        return ai_message
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return ai_message
    if not isinstance(parsed, dict):
        return ai_message
    # Sometimes Groq outputs {"type": "function", "function": {"name": "...", "arguments": "{...}"}}
    if isinstance(parsed.get("function"), dict):
        parsed = parsed["function"]
    if parsed.get("name") not in allowed:
        return ai_message

    args = parsed.get("parameters", parsed.get("arguments", parsed.get("args", {})))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    if not isinstance(args, dict):
        args = {}
    # Unique ids: a fixed id made every fallback call collide in the message history
    # "type" is required: assigning tool_calls skips LangChain's validator that would add it, and the tool node of
    # create_agent rejects a call without it ("No AIMessage found in input")
    ai_message.tool_calls = [{"name": parsed["name"], "args": args, "id": f"call_{uuid.uuid4().hex[:24]}",
                              "type": "tool_call"}]
    ai_message.content = ""  # so the raw JSON does not leak into the UI
    return ai_message


class FallbackBoundModel(Runnable):
    def __init__(self, bound_model: Any, allowed_tools: Iterable[str] = ()):
        self.bound_model = bound_model
        self.allowed_tools = frozenset(allowed_tools)

    def invoke(self, *args, **kwargs) -> AIMessage:
        res = self.bound_model.invoke(*args, **kwargs)
        return parse_fallback_json(res, self.allowed_tools) if isinstance(res, AIMessage) else res

    async def ainvoke(self, *args, **kwargs) -> AIMessage:
        res = await self.bound_model.ainvoke(*args, **kwargs)
        return parse_fallback_json(res, self.allowed_tools) if isinstance(res, AIMessage) else res

    def __getattr__(self, name: str) -> Any:
        if name in {"bound_model", "allowed_tools"}:  # not set yet (copy/pickle): avoid recursion
            raise AttributeError(name)
        return getattr(self.bound_model, name)


class FallbackLLMWrapper(Runnable):
    """Without bound tools there is nothing to fall back to, so plain invoke() never rewrites."""

    def __init__(self, model: BaseChatModel, fallbacks: list[BaseChatModel] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.inner_model = model
        self.fallbacks = list(fallbacks or [])

    def invoke(self, *args, **kwargs):
        return self.inner_model.invoke(*args, **kwargs)

    async def ainvoke(self, *args, **kwargs):
        return await self.inner_model.ainvoke(*args, **kwargs)

    def bind_tools(self, tools, **kwargs):
        tools = list(tools)
        bound = self.inner_model.bind_tools(tools, **kwargs)
        if self.fallbacks:
            # Any error from the primary (retired model, rate limit, outage) moves on to the next model
            bound = bound.with_fallbacks([f.bind_tools(tools, **kwargs) for f in self.fallbacks])
        return FallbackBoundModel(bound, tool_names(tools))

    def with_structured_output(self, *args, **kwargs):
        return self.inner_model.with_structured_output(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        if name in {"inner_model", "fallbacks"}:
            raise AttributeError(name)
        return getattr(self.inner_model, name)
