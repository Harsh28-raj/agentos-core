"""LLM providers behind one interface, with fallback, backoff and a circuit breaker (vision §4.3, D-17).

Not wired into the agents yet: `app/ai/llm.py` still builds Groq models directly. Wiring happens after the
`create_agent` migration, followed by an eval run.
"""
from app.providers.base import (
    AllProvidersFailed,
    Candidate,
    CircuitBreaker,
    ErrorInfo,
    ErrorKind,
    Notice,
    Provider,
    ResilientChat,
)
from app.providers.groq import GroqProvider
from app.providers.messages import exhausted_message, notice_message
from app.providers.ollama import OllamaProvider
from app.providers.openai_compat import OpenAICompatProvider

__all__ = [
    "AllProvidersFailed", "Candidate", "CircuitBreaker", "ErrorInfo", "ErrorKind", "GroqProvider", "Notice",
    "OllamaProvider", "OpenAICompatProvider", "Provider", "ResilientChat", "exhausted_message", "notice_message",
]
