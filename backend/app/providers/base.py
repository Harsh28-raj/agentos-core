"""Provider interface and the resilience rules every provider gets (vision §4.3, D-17).

- `Provider`: one class per LLM service. It builds LangChain chat models and classifies that service's errors.
- `ResilientChat`: tries an ordered list of (provider, model) candidates. Transient errors are retried with
  exponential backoff and jitter (`Retry-After` wins); daily limits are never retried and move straight on;
  a per provider/model circuit breaker skips models that keep failing.
- State is in memory only. Nothing here reads settings: callers pass providers and models in explicitly.
"""
from __future__ import annotations

import asyncio
import random
import re
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable, RunnableConfig

MAX_ATTEMPTS = 3          # per candidate, including the first call
BACKOFF_BASE = 1.0        # seconds, doubled on each retry
BACKOFF_CAP = 30.0        # longest wait before a retry; a longer Retry-After moves on to the next candidate
BREAKER_THRESHOLD = 3     # consecutive failures that open the breaker
BREAKER_COOLDOWN = 60.0   # seconds the breaker stays open when no reset time is known


class ErrorKind(StrEnum):
    TRANSIENT = "transient"      # per-minute limit, 5xx, timeout: retry with backoff
    DAILY_LIMIT = "daily_limit"  # daily quota used up: never retried, breaker opens until the reset time
    QUOTA = "quota"              # out of credit / over the spend limit: never retried, breaker opens (no reset time)
    UNAVAILABLE = "unavailable"  # cannot reach the service (e.g. Ollama not running): next candidate
    AUTH = "auth"                # bad or missing key: next candidate
    REQUEST = "request"          # this request was rejected (bad tool call, context too long): next candidate,
                                 # but the model is healthy, so the breaker is not touched


@dataclass(frozen=True)
class ErrorInfo:
    kind: ErrorKind
    retry_after: float | None = None  # seconds, from a header or the provider's "try again in ..." text
    limit: str = ""                   # e.g. "tokens per day (TPD)", for friendly messages


_DURATION_RE = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?")
_TRY_AGAIN_RE = re.compile(r"try again in\s+([0-9hms.]+)", re.IGNORECASE)


def parse_duration(text: str) -> float | None:
    """'7m12.5s' -> 432.5, '1h2m' -> 3720, '450ms' -> 0.45, '12' -> 12. None when nothing matches."""
    text = text.strip()
    try:
        return float(text)
    except ValueError:
        pass
    m = _DURATION_RE.fullmatch(text)
    if not m or not any(m.groups()):
        return None
    h, mins, s, ms = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mins * 60 + s + ms / 1000


def retry_after_from(exc: BaseException) -> float | None:
    """`Retry-After` header first, then the 'try again in 7m12s' text many providers use."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        value = headers.get("retry-after")
        if value is not None:
            seconds = parse_duration(str(value))
            if seconds is not None:
                return seconds
    m = _TRY_AGAIN_RE.search(str(exc))
    return parse_duration(m.group(1).rstrip(".")) if m else None


def status_code_of(exc: BaseException) -> int | None:
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(getattr(exc, "response", None), "status_code", None)
    return code if isinstance(code, int) else None


def classify_common(exc: BaseException) -> ErrorInfo:
    """HTTP-status based classification shared by OpenAI-style SDKs (openai, groq) and httpx."""
    names = {c.__name__ for c in type(exc).__mro__}
    if names & {"APITimeoutError", "TimeoutException", "TimeoutError"}:
        return ErrorInfo(ErrorKind.TRANSIENT)
    if names & {"APIConnectionError", "ConnectError", "ConnectionError"}:
        return ErrorInfo(ErrorKind.UNAVAILABLE)
    code = status_code_of(exc)
    text = str(exc).lower()
    if code == 429:
        if "insufficient_quota" in text:  # OpenAI: billing quota used up, not a per-day limit
            return ErrorInfo(ErrorKind.QUOTA)
        if "per day" in text or "daily" in text:
            return ErrorInfo(ErrorKind.DAILY_LIMIT, retry_after_from(exc))
        return ErrorInfo(ErrorKind.TRANSIENT, retry_after_from(exc))
    if code in (401, 403):
        return ErrorInfo(ErrorKind.AUTH)
    if code == 404:  # unknown or retired model: retrying never helps
        return ErrorInfo(ErrorKind.UNAVAILABLE)
    if code is not None and (code >= 500 or code == 408):
        return ErrorInfo(ErrorKind.TRANSIENT, retry_after_from(exc))
    return ErrorInfo(ErrorKind.REQUEST)


class Provider(ABC):
    """One LLM service. Adding a provider = adding one subclass in its own file."""

    name: str = "provider"
    label: str = "Provider"  # shown to users in limit messages

    @abstractmethod
    def chat_model(self, model: str, **overrides: Any) -> BaseChatModel:
        """A chat model with SDK retries off: ResilientChat owns retries."""

    def classify(self, exc: BaseException) -> ErrorInfo:
        return classify_common(exc)


# ---------------------------------------------------------------- circuit breaker

TRIAL_TIMEOUT = 120.0     # a half-open trial that never reported back (e.g. cancelled) is abandoned after this


@dataclass
class _BreakerState:
    failures: int = 0
    open_until: float = 0.0
    trial_started: float | None = None  # set while the one half-open trial call is in flight
    reason: ErrorKind | None = None

    @property
    def half_open(self) -> bool:
        return self.trial_started is not None


class CircuitBreaker:
    """Per provider/model, in memory. Closed → (3 failures or a daily limit) → open until the reset time
    (or 60 s) → half-open: one trial call closes it again or re-opens it."""

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 threshold: int = BREAKER_THRESHOLD, cooldown: float = BREAKER_COOLDOWN):
        self.clock = clock
        self.threshold = threshold
        self.cooldown = cooldown
        self._states: dict[str, _BreakerState] = {}

    def _state(self, key: str) -> _BreakerState:
        return self._states.setdefault(key, _BreakerState())

    def available(self, key: str) -> bool:
        """Would a call be allowed now? No side effects."""
        st = self._state(key)
        if st.open_until == 0.0:
            return True
        now = self.clock()
        if now < st.open_until:
            return False
        return st.trial_started is None or now - st.trial_started > TRIAL_TIMEOUT

    def allow(self, key: str) -> bool:
        """Call right before using the model: claims the half-open trial when the breaker is cooling off."""
        if not self.available(key):
            return False
        st = self._state(key)
        if st.open_until:
            st.trial_started = self.clock()
        return True

    def open_for(self, key: str) -> float:
        """Seconds until the breaker lets a trial call through (0 when closed)."""
        st = self._state(key)
        return max(st.open_until - self.clock(), 0.0) if st.open_until else 0.0

    def record_success(self, key: str) -> None:
        self._states[key] = _BreakerState()

    def record_failure(self, key: str, info: ErrorInfo) -> None:
        st = self._state(key)
        if info.kind is ErrorKind.REQUEST:
            if st.half_open:  # the service answered, so it is up again
                self.record_success(key)
            return
        st.failures += 1
        if info.kind in (ErrorKind.DAILY_LIMIT, ErrorKind.QUOTA) or st.half_open or st.failures >= self.threshold:
            self.trip(key, info)

    def trip(self, key: str, info: ErrorInfo) -> None:
        st = self._state(key)
        st.open_until = self.clock() + (info.retry_after or self.cooldown)
        st.trial_started = None
        st.reason = info.kind


def backoff_delay(attempt: int, retry_after: float | None = None,
                  rand: Callable[[], float] = random.random) -> float:
    """Wait before retry number `attempt` (1-based): 1 s, 2 s, 4 s ... with jitter, capped at 30 s.
    A Retry-After value always wins over the computed delay."""
    if retry_after is not None:
        return retry_after
    base = min(BACKOFF_BASE * 2 ** (attempt - 1), BACKOFF_CAP)
    return base * (0.5 + rand() / 2)


# ---------------------------------------------------------------- resilient chat

@dataclass(frozen=True)
class Candidate:
    provider: Provider
    model: str

    @property
    def key(self) -> str:
        return f"{self.provider.name}:{self.model}"


@dataclass(frozen=True)
class Notice:
    """Something the user should be told, e.g. 'Groq daily limit reached, using Ollama'."""
    candidate: Candidate
    info: ErrorInfo
    next_candidate: Candidate | None


class AllProvidersFailed(RuntimeError):
    def __init__(self, notices: Sequence[Notice], skipped: Sequence[tuple[Candidate, float]], last: BaseException | None):
        from .messages import exhausted_message
        self.notices = list(notices)
        self.skipped = list(skipped)
        self.last = last
        super().__init__(exhausted_message(self.notices, self.skipped))


@dataclass
class _Run:
    """Bookkeeping for one request."""
    notices: list[Notice] = field(default_factory=list)
    skipped: list[tuple[Candidate, float]] = field(default_factory=list)
    last: BaseException | None = None
    index: int = -1
    retry_delay: float | None = None


@dataclass
class _Shared:
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)
    sleep: Callable[[float], Any] = time.sleep
    asleep: Callable[[float], Any] = asyncio.sleep
    on_notice: Callable[[Notice], None] | None = None


class ResilientChat(Runnable):
    """Runs a request on the first healthy candidate, applying the D-17 rules. `bind_tools`,
    `bind` and `with_structured_output` apply to every candidate and keep the same rules and breaker.

    Streaming falls back only before the first chunk: once text reached the user, switching models
    mid-answer would produce a garbled reply, so later errors are raised."""

    def __init__(self, candidates: Sequence[Candidate], *, breaker: CircuitBreaker | None = None,
                 sleep: Callable[[float], Any] | None = None, asleep: Callable[[float], Any] | None = None,
                 on_notice: Callable[[Notice], None] | None = None,
                 _runnables: Sequence[Runnable] | None = None, _shared: _Shared | None = None):
        if not candidates:
            raise ValueError("ResilientChat needs at least one candidate")
        self.candidates = list(candidates)
        self.shared = _shared or _Shared(
            breaker=breaker or CircuitBreaker(),
            sleep=sleep or time.sleep, asleep=asleep or asyncio.sleep, on_notice=on_notice)
        self.runnables = list(_runnables) if _runnables is not None else [
            c.provider.chat_model(c.model) for c in self.candidates]

    # -- derived runnables keep the candidates, breaker and notice hook
    def _derive(self, fn: Callable[[Runnable], Runnable]) -> ResilientChat:
        return ResilientChat(self.candidates, _runnables=[fn(r) for r in self.runnables], _shared=self.shared)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> ResilientChat:
        tools = list(tools)
        return self._derive(lambda r: r.bind_tools(tools, **kwargs))

    def bind(self, **kwargs: Any) -> ResilientChat:
        return self._derive(lambda r: r.bind(**kwargs))

    def with_structured_output(self, schema: Any, **kwargs: Any) -> ResilientChat:
        return self._derive(lambda r: r.with_structured_output(schema, **kwargs))

    # -- shared decision logic
    def _attempts(self, run: _Run) -> Iterator[tuple[Candidate, Runnable, int]]:
        """Yields (candidate, runnable, attempt) in order. The breaker trial is claimed only right before
        a candidate is actually called, so an earlier success never leaves a later trial dangling."""
        breaker = self.shared.breaker
        for i, c in enumerate(self.candidates):
            if not breaker.allow(c.key):
                run.skipped.append((c, breaker.open_for(c.key)))
                continue
            run.index = i
            for attempt in range(1, MAX_ATTEMPTS + 1):
                run.retry_delay = None
                yield c, self.runnables[i], attempt
                if run.retry_delay is None:
                    break  # success, or moving on to the next candidate

    def _next_available(self, after: int) -> Candidate | None:
        breaker = self.shared.breaker
        return next((c for c in self.candidates[after + 1:] if breaker.available(c.key)), None)

    def _on_error(self, run: _Run, c: Candidate, exc: BaseException, attempt: int) -> None:
        """Classifies and records the error; sets run.retry_delay when this candidate should be retried."""
        run.last = exc
        info = c.provider.classify(exc)
        if info.kind is ErrorKind.TRANSIENT and attempt < MAX_ATTEMPTS:
            delay = backoff_delay(attempt, info.retry_after)
            if delay <= BACKOFF_CAP:
                run.retry_delay = delay
                return
            self.shared.breaker.trip(c.key, info)  # the provider asks for a long wait: skip it until then
        else:
            self.shared.breaker.record_failure(c.key, info)
        notice = Notice(c, info, self._next_available(run.index))
        run.notices.append(notice)
        if self.shared.on_notice:
            self.shared.on_notice(notice)

    def _failed(self, run: _Run) -> AllProvidersFailed:
        return AllProvidersFailed(run.notices, run.skipped, run.last)

    # -- sync
    def invoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        run = _Run()
        for c, runnable, attempt in self._attempts(run):
            try:
                result = runnable.invoke(input, config, **kwargs)
            except Exception as exc:  # noqa: BLE001 - every error is classified
                self._on_error(run, c, exc, attempt)
                if run.retry_delay is not None:
                    self.shared.sleep(run.retry_delay)
                continue
            self.shared.breaker.record_success(c.key)
            return result
        raise self._failed(run) from run.last

    def stream(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Iterator[Any]:
        run = _Run()
        for c, runnable, attempt in self._attempts(run):
            started = False
            try:
                for chunk in runnable.stream(input, config, **kwargs):
                    started = True
                    yield chunk
            except Exception as exc:  # noqa: BLE001
                if started:
                    raise
                self._on_error(run, c, exc, attempt)
                if run.retry_delay is not None:
                    self.shared.sleep(run.retry_delay)
                continue
            self.shared.breaker.record_success(c.key)
            return
        raise self._failed(run) from run.last

    # -- async
    async def ainvoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        run = _Run()
        for c, runnable, attempt in self._attempts(run):
            try:
                result = await runnable.ainvoke(input, config, **kwargs)
            except Exception as exc:  # noqa: BLE001
                self._on_error(run, c, exc, attempt)
                if run.retry_delay is not None:
                    await self.shared.asleep(run.retry_delay)
                continue
            self.shared.breaker.record_success(c.key)
            return result
        raise self._failed(run) from run.last

    async def astream(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> AsyncIterator[Any]:
        run = _Run()
        for c, runnable, attempt in self._attempts(run):
            started = False
            try:
                async for chunk in runnable.astream(input, config, **kwargs):
                    started = True
                    yield chunk
            except Exception as exc:  # noqa: BLE001
                if started:
                    raise
                self._on_error(run, c, exc, attempt)
                if run.retry_delay is not None:
                    await self.shared.asleep(run.retry_delay)
                continue
            self.shared.breaker.record_success(c.key)
            return
        raise self._failed(run) from run.last
