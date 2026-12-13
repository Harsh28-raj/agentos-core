"""Single place that builds chat models and the per-turn prompt context."""
import json
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq

from app.core import config


def get_llm(model: str | None = None, **overrides) -> ChatGroq:
    params = dict(
        model=model or config.GROQ_MODEL,
        api_key=config.GROQ_API_KEY,
        max_retries=5,
        temperature=0.0,
        timeout=60.0,
    )
    params.update(overrides)
    return ChatGroq(**params)


def chat_models() -> tuple[ChatGroq, list[ChatGroq]]:
    """(primary, fallbacks). With fallbacks configured, each model retries less so a failing
    model hands over in seconds instead of sitting through long retry back-offs."""
    names = [m for m in config.GROQ_FALLBACK_MODELS if m != config.GROQ_MODEL]
    retries = 1 if names else 5
    return get_llm(max_retries=retries), [get_llm(model=m, max_retries=retries) for m in names]


def get_json_llm() -> Runnable:
    """The model in JSON mode, with the same fallback chain as the workers."""
    primary, fallbacks = chat_models()
    fmt = {"type": "json_object"}
    bound = primary.bind(response_format=fmt)
    return bound.with_fallbacks([f.bind(response_format=fmt) for f in fallbacks]) if fallbacks else bound


def stream_text(system: str, user: str) -> Iterator[str]:
    """One plain-text call outside the agents, streamed (Morning Brief, SPEC-P6.5): the primary model with the same
    fallbacks as the workers (a fallback only helps before the first chunk). Blocking iterator."""
    primary, fallbacks = chat_models()
    model = primary.with_fallbacks(fallbacks) if fallbacks else primary
    for chunk in model.stream([SystemMessage(content=system), HumanMessage(content=user)]):
        if chunk.content:
            yield str(chunk.content)


def get_router_llm() -> Runnable:
    """Supervisor model: JSON mode with fallbacks."""
    return get_json_llm()


def ask_json(system: str, user: str) -> Any:
    """One JSON-mode call outside the agents (mail triage, SPEC-P5.2b): the parsed reply. Raises on model errors or
    invalid JSON; callers decide what a failure means. Blocking: run it in a thread from async code."""
    reply = get_json_llm().invoke([SystemMessage(content=system), HumanMessage(content=user)])
    return json.loads(str(reply.content))


def get_worker_llm():
    """Worker model: native tool calls, text-JSON tool-call recovery, and model fallback."""
    from app.ai.llm_wrapper import FallbackLLMWrapper

    primary, fallbacks = chat_models()
    return FallbackLLMWrapper(primary, fallbacks=fallbacks)


VISION_MAX_RETRIES = 2      # someone is waiting on "Reading <file>…": fail in seconds, not minutes of 429 back-off
VISION_TIMEOUT_S = 30.0


def get_vision_llm() -> ChatGroq:
    return get_llm(model=config.GROQ_VISION_MODEL, max_retries=VISION_MAX_RETRIES, timeout=VISION_TIMEOUT_S)


def _tz() -> ZoneInfo:
    try:
        return ZoneInfo(config.DEFAULT_TIMEZONE)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def now_context() -> str:
    """Models have no clock: without this, 'tomorrow at 4pm' resolves to a random date."""
    now = datetime.now(_tz())
    return (
        f"Current date and time: {now.strftime('%A, %Y-%m-%d %H:%M')} "
        f"(timezone {now.tzname()}, ISO {now.isoformat(timespec='seconds')}). "
        f"Interpret relative dates such as 'today' or 'tomorrow' from this, and always write "
        f"timestamps in ISO 8601 with an explicit UTC offset."
    )


def context_window(messages: list[BaseMessage], limit: int | None = None) -> list[BaseMessage]:
    """Returns the tail of the history that is sent to the model.

    The window always starts at a HumanMessage, so an AIMessage with tool_calls is never
    separated from its ToolMessages (Groq rejects orphaned tool messages). The latest
    human message and everything after it are always kept, even past `limit`.
    The stored history is never modified - trimming only affects what the model sees.
    """
    limit = limit or config.CONTEXT_WINDOW_MESSAGES
    messages = list(messages)
    human_idx = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if not human_idx:
        return messages[-limit:]
    start = max(len(messages) - limit, 0)
    candidates = [i for i in human_idx if i >= start]
    start = candidates[0] if candidates else human_idx[-1]
    return messages[start:]


class AgentContext(AgentMiddleware):
    """What every model call of a worker gets (middleware for `create_agent`): the shared rules, the role prompt and the
    current time as the system message, and only the safe tail of the history (see `context_window`). The stored history
    is never changed."""

    def __init__(self, system_text: str):
        super().__init__()
        self.system_text = system_text.strip()

    def _prepare(self, request: ModelRequest) -> ModelRequest:
        from app.ai.prompts import BASE_RULES

        parts = [BASE_RULES, self.system_text, f"# Current date\n{now_context()}"]
        system = SystemMessage(content="\n\n".join(parts))
        return request.override(system_message=system, messages=context_window(request.messages))

    def wrap_model_call(self, request: ModelRequest, handler):
        return handler(self._prepare(request))

    async def awrap_model_call(self, request: ModelRequest, handler):
        return await handler(self._prepare(request))
