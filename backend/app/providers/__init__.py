"""LLM providers behind one interface, with fallback, backoff and a circuit breaker (vision §4.3, D-17).

Not wired into the agents yet: `app/ai/llm.py` still builds Groq models directly. Wiring happens after the
`create_agent` migration, followed by an eval run.
"""
from .anthropic import AnthropicProvider
from .base import (
    AllProvidersFailed,
    Candidate,
    CircuitBreaker,
    ErrorInfo,
    ErrorKind,
    Notice,
    Provider,
    ResilientChat,
)
from .groq import GroqProvider
from .messages import exhausted_message, notice_message
from .ollama import OllamaProvider
from .openai import OpenAIProvider
from .openai_compat import OpenAICompatProvider

__all__ = [
    "AllProvidersFailed", "AnthropicProvider", "Candidate", "CircuitBreaker", "ErrorInfo", "ErrorKind", "GroqProvider", "Notice",
    "OllamaProvider", "OpenAICompatProvider", "OpenAIProvider", "Provider", "ResilientChat", "exhausted_message", "notice_message",
]
