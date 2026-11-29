"""Provider layer (vision §4.3, D-17): error classification, backoff, circuit breaker, fallback, messages.
No network: fake chat models replay scripted results, and SDK errors are built from fake httpx responses."""
import asyncio
from typing import Any

import groq
import httpx
import openai
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field

from app.providers import (
    AllProvidersFailed,
    AnthropicProvider,
    Candidate,
    CircuitBreaker,
    ErrorInfo,
    ErrorKind,
    GroqProvider,
    OllamaProvider,
    OpenAICompatProvider,
    OpenAIProvider,
    Provider,
    ResilientChat,
    base,
    notice_message,
)
from app.providers.base import backoff_delay, parse_duration
from app.providers.messages import format_wait

# ---------------------------------------------------------------- helpers

_REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def groq_error(status: int, message: str, headers: dict | None = None) -> groq.APIStatusError:
    response = httpx.Response(status, headers=headers or {}, request=_REQ)
    cls = {429: groq.RateLimitError, 401: groq.AuthenticationError, 400: groq.BadRequestError,
           404: groq.NotFoundError}.get(status, groq.InternalServerError)
    return cls(message, response=response, body=None)


TPD = ("Error code: 429 - Rate limit reached for model `openai/gpt-oss-20b` in organization `org_1` service tier "
       "`on_demand` on tokens per day (TPD): Limit 200000, Used 199500, Requested 1200. "
       "Please try again in 7m12.345s.")
TPM = ("Error code: 429 - Rate limit reached for model `openai/gpt-oss-20b` in organization `org_1` service tier "
       "`on_demand` on tokens per minute (TPM): Limit 8000, Used 7900, Requested 500. Please try again in 1.5s.")


class FakeModel(BaseChatModel):
    """Each call pops the next script item: a string answers, an exception is raised, and
    ("partial", exc) streams one chunk and then raises."""
    script: list[Any] = Field(default_factory=list)
    calls: int = 0
    tools: list[Any] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _next(self):
        self.calls += 1
        item = self.script.pop(0) if self.script else "ok"
        if isinstance(item, BaseException):
            raise item
        return item

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        item = self._next()
        if isinstance(item, tuple):
            raise item[1]
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=item))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        item = self._next()
        if isinstance(item, tuple):
            yield ChatGenerationChunk(message=AIMessageChunk(content="Hel"))
            raise item[1]
        for part in (item[: len(item) // 2], item[len(item) // 2:]):
            yield ChatGenerationChunk(message=AIMessageChunk(content=part))

    def bind_tools(self, tools, **kwargs):
        self.tools = list(tools)
        return self


class FakeProvider(Provider):
    def __init__(self, name: str, label: str, inner: Provider | None = None, **scripts: list):
        self.name, self.label = name, label
        self.inner = inner  # borrow a real provider's error classification
        self.models = {m: FakeModel(script=list(s)) for m, s in scripts.items()}

    def chat_model(self, model: str, **overrides):
        return self.models[model]

    def classify(self, exc):
        return self.inner.classify(exc) if self.inner else super().classify(exc)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make_chat(*candidates: Candidate, clock: Clock | None = None):
    sleeps: list[float] = []
    notices: list = []
    breaker = CircuitBreaker(clock=clock or Clock())

    async def asleep(d):
        sleeps.append(d)

    chat = ResilientChat(list(candidates), breaker=breaker, sleep=sleeps.append, asleep=asleep,
                         on_notice=notices.append)
    return chat, sleeps, notices, breaker


def groq_and_ollama(groq_script: list, ollama_script: list | None = None):
    g = FakeProvider("groq", "Groq", GroqProvider("k"), **{"gpt-oss-20b": groq_script})
    o = FakeProvider("ollama", "Ollama", OllamaProvider(), **{"llama3.2": ollama_script or []})
    return g, o, Candidate(g, "gpt-oss-20b"), Candidate(o, "llama3.2")


# ---------------------------------------------------------------- parsing and classification

@pytest.mark.parametrize("text,seconds", [
    ("7m12.345s", 432.345), ("1h2m", 3720.0), ("450ms", 0.45), ("12", 12.0), ("2.5s", 2.5), ("1h", 3600.0),
])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == pytest.approx(seconds)


def test_parse_duration_rejects_garbage():
    assert parse_duration("soon") is None


def test_groq_daily_limit_is_never_transient_and_has_reset_time():
    info = GroqProvider("k").classify(groq_error(429, TPD))
    assert info.kind is ErrorKind.DAILY_LIMIT
    assert info.retry_after == pytest.approx(432.345)
    assert info.limit == "tokens per day (TPD)"


def test_groq_per_minute_limit_is_transient_and_header_wins():
    info = GroqProvider("k").classify(groq_error(429, TPM, {"retry-after": "3"}))
    assert info.kind is ErrorKind.TRANSIENT
    assert info.retry_after == 3.0
    assert info.limit == "tokens per minute (TPM)"


@pytest.mark.parametrize("status,message,kind", [
    (401, "Invalid API Key", ErrorKind.AUTH),
    (400, "The model `x` has been decommissioned (model_decommissioned)", ErrorKind.UNAVAILABLE),
    (404, "The model `x` does not exist", ErrorKind.UNAVAILABLE),
    (400, "Failed to call a function (tool_use_failed)", ErrorKind.REQUEST),
    (503, "Service Unavailable", ErrorKind.TRANSIENT),
])
def test_groq_other_errors(status, message, kind):
    assert GroqProvider("k").classify(groq_error(status, message)).kind is kind


def test_openai_sdk_connection_and_timeout_errors():
    p = OpenAICompatProvider("http://x/v1", "k")
    assert p.classify(openai.APIConnectionError(request=_REQ)).kind is ErrorKind.UNAVAILABLE
    assert p.classify(openai.APITimeoutError(request=_REQ)).kind is ErrorKind.TRANSIENT


def test_openai_insufficient_quota_is_out_of_credit_not_daily():
    resp = httpx.Response(429, request=_REQ)
    exc = openai.RateLimitError("You exceeded your current quota (insufficient_quota)", response=resp, body=None)
    assert OpenAICompatProvider("http://x/v1", "k").classify(exc).kind is ErrorKind.QUOTA


def test_ollama_has_no_daily_limit():
    resp = httpx.Response(429, request=_REQ)
    exc = openai.RateLimitError("daily limit", response=resp, body=None)
    assert OllamaProvider().classify(exc).kind is ErrorKind.TRANSIENT


def test_backoff_doubles_with_jitter_and_retry_after_wins():
    assert backoff_delay(1, rand=lambda: 1.0) == 1.0
    assert backoff_delay(3, rand=lambda: 1.0) == 4.0
    assert backoff_delay(3, rand=lambda: 0.0) == 2.0
    assert backoff_delay(10, rand=lambda: 1.0) == base.BACKOFF_CAP
    assert backoff_delay(1, retry_after=7.0) == 7.0


# ---------------------------------------------------------------- resilient chat

def test_transient_error_is_retried_on_the_same_model():
    g, o, cg, co = groq_and_ollama([groq_error(429, TPM), groq_error(503, "down"), "hi"])
    chat, sleeps, notices, _ = make_chat(cg, co)
    assert chat.invoke("q").content == "hi"
    assert g.models["gpt-oss-20b"].calls == 3
    assert o.models["llama3.2"].calls == 0
    assert sleeps[0] == 1.5 and len(sleeps) == 2  # Retry-After from "try again in 1.5s", then backoff
    assert notices == []


def test_three_transient_failures_move_on():
    g, o, cg, co = groq_and_ollama([groq_error(503, "down")] * 3, ["from ollama"])
    chat, sleeps, notices, _ = make_chat(cg, co)
    assert chat.invoke("q").content == "from ollama"
    assert g.models["gpt-oss-20b"].calls == base.MAX_ATTEMPTS
    assert len(sleeps) == base.MAX_ATTEMPTS - 1
    assert notices[0].next_candidate == co


def test_daily_limit_skips_retries_and_opens_breaker_until_reset():
    clock = Clock()
    g, o, cg, co = groq_and_ollama([groq_error(429, TPD), "groq again"], ["a", "b"])
    chat, sleeps, notices, breaker = make_chat(cg, co, clock=clock)

    assert chat.invoke("q").content == "a"
    assert g.models["gpt-oss-20b"].calls == 1 and sleeps == []
    assert notice_message(notices[0]) == (
        "Groq (gpt-oss-20b) daily limit reached (tokens per day (TPD)), resets in 8 min. "
        "Using Ollama (llama3.2) until then.")

    assert chat.invoke("q").content == "b"          # breaker open: Groq is not called at all
    assert g.models["gpt-oss-20b"].calls == 1

    clock.t += 433                                    # past the reset time: one trial call
    assert chat.invoke("q").content == "groq again"
    assert breaker.open_for(cg.key) == 0.0


def test_breaker_opens_after_three_failures_and_cools_down():
    clock = Clock()
    conn = openai.APIConnectionError(request=_REQ)
    g, o, cg, co = groq_and_ollama([conn, conn, conn, "back"], ["1", "2", "3", "4"])
    chat, _, _, breaker = make_chat(cg, co, clock=clock)
    for _ in range(3):
        chat.invoke("q")
    assert g.models["gpt-oss-20b"].calls == 3
    chat.invoke("q")
    assert g.models["gpt-oss-20b"].calls == 3        # open
    clock.t += base.BREAKER_COOLDOWN + 1
    assert chat.invoke("q").content == "back"         # half-open trial succeeded


def test_failed_trial_reopens_breaker():
    clock = Clock()
    breaker = CircuitBreaker(clock=clock)
    breaker.record_failure("p:m", ErrorInfo(ErrorKind.DAILY_LIMIT, 10))
    clock.t += 11
    assert breaker.allow("p:m")
    breaker.record_failure("p:m", ErrorInfo(ErrorKind.UNAVAILABLE))
    assert not breaker.available("p:m")


def test_trial_is_claimed_only_when_the_model_is_called():
    """Regression: an earlier candidate answering must not leave a later model's trial claimed forever."""
    clock = Clock()
    g, o, cg, co = groq_and_ollama(["g1", groq_error(503, "x"), groq_error(503, "x"), groq_error(503, "x")],
                                   ["o1"])
    chat, _, _, breaker = make_chat(cg, co, clock=clock)
    breaker.trip(co.key, ErrorInfo(ErrorKind.UNAVAILABLE))
    clock.t += base.BREAKER_COOLDOWN + 1
    assert chat.invoke("q").content == "g1"          # Ollama's trial not claimed
    assert breaker.available(co.key)
    assert chat.invoke("q").content == "o1"          # Groq fails, Ollama's trial runs and succeeds


def test_abandoned_trial_expires():
    clock = Clock()
    breaker = CircuitBreaker(clock=clock)
    breaker.trip("p:m", ErrorInfo(ErrorKind.UNAVAILABLE))
    clock.t += base.BREAKER_COOLDOWN + 1
    assert breaker.allow("p:m")                      # trial claimed, never reported (e.g. cancelled)
    assert not breaker.allow("p:m")
    clock.t += base.TRIAL_TIMEOUT + 1
    assert breaker.allow("p:m")


def test_long_retry_after_moves_on_instead_of_sleeping():
    clock = Clock()
    g, o, cg, co = groq_and_ollama([groq_error(503, "busy", {"retry-after": "120"})], ["o"])
    chat, sleeps, _, breaker = make_chat(cg, co, clock=clock)
    assert chat.invoke("q").content == "o"
    assert sleeps == []
    assert breaker.open_for(cg.key) == pytest.approx(120)


def test_request_error_moves_on_without_touching_breaker():
    g, o, cg, co = groq_and_ollama([groq_error(400, "tool_use_failed")] * 5, ["o"] * 5)
    chat, sleeps, _, breaker = make_chat(cg, co)
    for _ in range(5):
        assert chat.invoke("q").content == "o"
    assert g.models["gpt-oss-20b"].calls == 5 and sleeps == []
    assert breaker.available(cg.key)


def test_all_failed_gives_friendly_message():
    g, o, cg, co = groq_and_ollama([groq_error(429, TPD)], [openai.APIConnectionError(request=_REQ)])
    chat, *_ = make_chat(cg, co)
    with pytest.raises(AllProvidersFailed) as err:
        chat.invoke("q")
    msg = str(err.value)
    assert "Groq (gpt-oss-20b) daily limit reached" in msg
    assert "Ollama (llama3.2) can't be reached" in msg
    assert "back in 8 min" in msg
    assert "add another provider key or install Ollama" in msg


def test_stream_falls_back_before_first_chunk_only():
    g, o, cg, co = groq_and_ollama([groq_error(429, TPD)], ["hello"])
    chat, *_ = make_chat(cg, co)
    assert "".join(c.content for c in chat.stream("q")) == "hello"

    g, o, cg, co = groq_and_ollama([("partial", groq_error(503, "mid-stream"))], ["never"])
    chat, *_ = make_chat(cg, co)
    with pytest.raises(groq.InternalServerError):
        list(chat.stream("q"))
    assert o.models["llama3.2"].calls == 0


def test_async_paths():
    g, o, cg, co = groq_and_ollama([groq_error(503, "x"), "async hi", groq_error(429, TPD)], ["streamed"])
    chat, sleeps, _, _ = make_chat(cg, co)

    async def run():
        first = await chat.ainvoke("q")
        chunks = [c.content async for c in chat.astream("q")]
        return first, "".join(chunks)

    first, streamed = asyncio.run(run())
    assert first.content == "async hi" and len(sleeps) == 1
    assert streamed == "streamed"


def test_bind_tools_applies_to_every_candidate_and_shares_the_breaker():
    g, o, cg, co = groq_and_ollama([groq_error(429, TPD)], ["o"])
    chat, _, notices, breaker = make_chat(cg, co)
    bound = chat.bind_tools(["tool_a"])
    assert g.models["gpt-oss-20b"].tools == ["tool_a"] and o.models["llama3.2"].tools == ["tool_a"]
    assert bound.invoke("q").content == "o"
    assert not breaker.available(cg.key) and len(notices) == 1   # same breaker and notice hook


# ---------------------------------------------------------------- providers build the right clients

def test_providers_build_clients_with_sdk_retries_off():
    from langchain_groq import ChatGroq
    from langchain_openai import ChatOpenAI

    gm = GroqProvider("gk").chat_model("openai/gpt-oss-20b")
    assert isinstance(gm, ChatGroq) and gm.max_retries == 0
    assert gm.temperature == pytest.approx(0.0, abs=1e-6)  # ChatGroq stores 0 as 1e-8, same as llm.get_llm

    om = OpenAICompatProvider("https://openrouter.ai/api/v1", "ok").chat_model("m")
    assert isinstance(om, ChatOpenAI) and om.max_retries == 0
    assert om.openai_api_base == "https://openrouter.ai/api/v1"

    lm = OllamaProvider().chat_model("llama3.2")
    assert lm.openai_api_base == "http://localhost:11434/v1" and lm.request_timeout == 120.0


def test_resilient_chat_needs_a_candidate():
    with pytest.raises(ValueError):
        ResilientChat([])


@pytest.mark.parametrize("seconds,text", [
    (30, "less than a minute"), (432, "8 min"), (3600, "1 h"), (8040, "2 h 14 min"),
])
def test_format_wait(seconds, text):
    assert format_wait(seconds) == text


# ---------------------------------------------------------------- OpenAI and Anthropic

import anthropic  # noqa: E402
import httpx2  # noqa: E402  (the Anthropic SDK is built on httpx2)

from app.providers.anthropic import _reset_wait  # noqa: E402

_AREQ = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def anthropic_error(status: int, message: str, headers: dict | None = None) -> anthropic.APIStatusError:
    response = httpx2.Response(status, headers=headers or {}, request=_AREQ)
    cls = {429: anthropic.RateLimitError, 400: anthropic.BadRequestError, 401: anthropic.AuthenticationError,
           529: anthropic.InternalServerError}.get(status, anthropic.APIStatusError)
    return cls(message, response=response, body=None)


def test_anthropic_rate_limit_uses_retry_after():
    info = AnthropicProvider("k").classify(anthropic_error(429, "rate_limit_error", {"retry-after": "12"}))
    assert info.kind is ErrorKind.TRANSIENT and info.retry_after == 12.0


def test_anthropic_rate_limit_falls_back_to_reset_headers():
    from datetime import UTC, datetime, timedelta
    soon = (datetime.now(UTC) + timedelta(seconds=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    later = (datetime.now(UTC) + timedelta(seconds=300)).strftime("%Y-%m-%dT%H:%M:%SZ")
    exc = anthropic_error(429, "rate_limit_error", {"anthropic-ratelimit-tokens-reset": later,
                                                    "anthropic-ratelimit-requests-reset": soon})
    info = AnthropicProvider("k").classify(exc)
    assert info.kind is ErrorKind.TRANSIENT and 30 < info.retry_after <= 41  # the soonest reset


def test_anthropic_reset_headers_ignore_past_and_garbage():
    from datetime import UTC, datetime
    exc = anthropic_error(429, "x", {"anthropic-ratelimit-requests-reset": "2000-01-01T00:00:00Z",
                                     "anthropic-ratelimit-tokens-reset": "soon"})
    assert _reset_wait(exc, now=datetime.now(UTC)) is None


@pytest.mark.parametrize("status,message,kind", [
    (400, "Your credit balance is too low to access the Anthropic API.", ErrorKind.QUOTA),
    (400, "messages: roles must alternate", ErrorKind.REQUEST),
    (401, "invalid x-api-key", ErrorKind.AUTH),
    (529, "overloaded_error", ErrorKind.TRANSIENT),
])
def test_anthropic_other_errors(status, message, kind):
    assert AnthropicProvider("k").classify(anthropic_error(status, message)).kind is kind


def test_anthropic_connection_error_is_unavailable():
    exc = anthropic.APIConnectionError(request=_AREQ)
    assert AnthropicProvider("k").classify(exc).kind is ErrorKind.UNAVAILABLE


def test_openai_requests_per_day_is_a_daily_limit():
    resp = httpx.Response(429, request=_REQ)
    exc = openai.RateLimitError("Rate limit reached for gpt-x on requests per day (RPD): Limit 200", response=resp, body=None)
    assert OpenAIProvider("k").classify(exc).kind is ErrorKind.DAILY_LIMIT


def test_out_of_credit_opens_the_breaker_and_says_so():
    a = FakeProvider("anthropic", "Anthropic", AnthropicProvider("k"),
                     **{"claude-opus-5-5": [anthropic_error(400, "Your credit balance is too low"), "never"]})
    o = FakeProvider("ollama", "Ollama", OllamaProvider(), **{"llama3.2": ["local", "local again"]})
    ca, co = Candidate(a, "claude-opus-5-5"), Candidate(o, "llama3.2")
    chat, sleeps, notices, breaker = make_chat(ca, co)
    assert chat.invoke("q").content == "local" and sleeps == []
    assert notice_message(notices[0]) == ("Anthropic (claude-opus-5-5) is out of credit or over its spend limit. "
                                          "Using Ollama (llama3.2) until then.")
    assert chat.invoke("q").content == "local again"
    assert a.models["claude-opus-5-5"].calls == 1  # breaker open: not called again


def test_fallback_from_groq_daily_limit_to_anthropic():
    g = FakeProvider("groq", "Groq", GroqProvider("k"), **{"gpt-oss-20b": [groq_error(429, TPD)]})
    a = FakeProvider("anthropic", "Anthropic", AnthropicProvider("k"), **{"claude-opus-5-5": ["from claude"]})
    chat, *_ = make_chat(Candidate(g, "gpt-oss-20b"), Candidate(a, "claude-opus-5-5"))
    assert chat.invoke("q").content == "from claude"


def test_openai_and_anthropic_clients_send_no_sampling_params():
    from langchain_anthropic import ChatAnthropic
    from langchain_openai import ChatOpenAI

    om = OpenAIProvider("ok").chat_model("gpt-5")
    assert isinstance(om, ChatOpenAI) and om.max_retries == 0 and om.temperature is None
    assert om.openai_api_base == "https://api.openai.com/v1"

    am = AnthropicProvider("ak").chat_model("claude-opus-5-5")
    assert isinstance(am, ChatAnthropic) and am.max_retries == 0 and am.max_tokens == 16000
    assert am.temperature is None and am.default_request_timeout == 120.0

    # Groq keeps its deterministic temperature
    assert OpenAICompatProvider("http://x/v1", "k").chat_model("m").temperature == 0.0
