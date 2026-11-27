"""Rate limits and per-user daily quotas.

- Per-minute limits use an in-memory sliding window (one process; see DEPLOYMENT.md).
  Chat/upload limits are keyed by user id, auth limits by client IP (brute-force guard).
- The daily message quota is stored in Postgres (`usage_daily`), so it survives restarts.
Every limit answers 429 with a Retry-After header and a message saying when to try again.
"""
import asyncio
import math
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from app.core import config
from app.core.deps import CurrentUser, get_current_user
from app.db.models import UsageDaily
from app.db.postgres import AsyncSessionLocal

WINDOW_SECONDS = 60


class SlidingWindow:
    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._last_sweep = time.monotonic()

    def hit(self, key: str, limit: int, window: float = WINDOW_SECONDS) -> float:
        """Records a hit. Returns 0 when allowed, else the seconds until the next hit is allowed."""
        if limit <= 0:
            return 0.0
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            return max(0.1, hits[0] + window - now)
        hits.append(now)
        self._sweep(now, window)
        return 0.0

    def _sweep(self, now: float, window: float):
        # Drop idle keys now and then so memory does not grow with every user/IP ever seen
        if now - self._last_sweep < 300:
            return
        self._last_sweep = now
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - window]:
            self._hits.pop(key, None)

    def reset(self):
        self._hits.clear()


limiter = SlidingWindow()
_quota_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _too_many(retry_after: float, detail: str) -> HTTPException:
    seconds = math.ceil(retry_after)
    return HTTPException(status_code=429, detail=detail.format(seconds=seconds),
                         headers={"Retry-After": str(seconds)})


def client_ip(request: Request) -> str:
    if config.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def utc_day() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def seconds_until_utc_midnight() -> int:
    now = datetime.now(UTC)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((tomorrow - now).total_seconds()) + 1


# ---------------------------------------------------------------- dependencies

async def limit_auth(request: Request) -> None:
    wait = limiter.hit(f"auth:{client_ip(request)}", config.RATE_LIMIT_AUTH_PER_MINUTE)
    if wait:
        raise _too_many(wait, "Too many sign-in attempts. Try again in {seconds} seconds.")


async def limit_chat(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    wait = limiter.hit(f"chat:{user.id}", config.RATE_LIMIT_CHAT_PER_MINUTE)
    if wait:
        raise _too_many(wait, "You're sending messages too quickly. Try again in {seconds} seconds.")
    return user


async def limit_upload(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    wait = limiter.hit(f"upload:{user.id}", config.RATE_LIMIT_UPLOAD_PER_MINUTE)
    if wait:
        raise _too_many(wait, "Too many uploads. Try again in {seconds} seconds.")
    return user


async def count_message(user: CurrentUser = Depends(limit_chat)) -> CurrentUser:
    """Per-minute limit, then the daily quota: counts one message or answers 429."""
    quota = config.DAILY_MESSAGE_QUOTA
    if quota <= 0 or not AsyncSessionLocal:
        return user
    day = utc_day()
    async with _quota_locks[user.id]:
        async with AsyncSessionLocal() as session:
            row = (await session.execute(
                select(UsageDaily).where(UsageDaily.user_id == user.id, UsageDaily.day == day)
            )).scalars().first()
            if row is None:
                row = UsageDaily(user_id=user.id, day=day, messages=0, tokens=0)
                session.add(row)
            if row.messages >= quota:
                raise _too_many(seconds_until_utc_midnight(),
                                f"You've used all {quota} messages for today. The limit resets at midnight UTC.")
            row.messages += 1
            await session.commit()
    return user


async def record_tokens(user_id: str, tokens: int) -> None:
    """Adds model tokens to today's usage (best effort: never fails a chat turn)."""
    if tokens <= 0 or not AsyncSessionLocal:
        return
    try:
        day = utc_day()
        async with _quota_locks[user_id]:
            async with AsyncSessionLocal() as session:
                row = (await session.execute(
                    select(UsageDaily).where(UsageDaily.user_id == user_id, UsageDaily.day == day)
                )).scalars().first()
                if row is None:
                    session.add(UsageDaily(user_id=user_id, day=day, messages=0, tokens=tokens))
                else:
                    row.tokens = (row.tokens or 0) + tokens
                await session.commit()
    except Exception:
        pass


async def record_turn(user_id: str, thread_id: str, status: str, latency_ms: float = 0, input_tokens: int = 0,
                      output_tokens: int = 0, tools: int = 0, models: list[str] | None = None,
                      cache_read_tokens: int = 0, cache_write_tokens: int = 0, cost_usd: float | None = None) -> None:
    """Stores one turn for the Insights page and adds its tokens to today's usage (best effort)."""
    from app.db.models import TurnMetric
    if not AsyncSessionLocal:
        return
    try:
        async with AsyncSessionLocal() as session:
            session.add(TurnMetric(user_id=user_id, thread_id=thread_id, status=status, latency_ms=round(latency_ms, 1),
                                   input_tokens=input_tokens, output_tokens=output_tokens, tools=tools,
                                   models=",".join(models or []) or None, cache_read_tokens=cache_read_tokens,
                                   cache_write_tokens=cache_write_tokens,
                                   cost_usd=round(cost_usd, 6) if cost_usd is not None else None))
            await session.commit()
    except Exception:
        pass
    await record_tokens(user_id, input_tokens + output_tokens)


async def usage_today(user_id: str) -> dict:
    messages = tokens = 0
    if AsyncSessionLocal:
        async with AsyncSessionLocal() as session:
            row = (await session.execute(
                select(UsageDaily).where(UsageDaily.user_id == user_id, UsageDaily.day == utc_day())
            )).scalars().first()
            if row:
                messages, tokens = row.messages or 0, row.tokens or 0
    return {
        "messages_today": messages,
        "daily_message_quota": config.DAILY_MESSAGE_QUOTA,
        "tokens_today": tokens,
        "chat_per_minute": config.RATE_LIMIT_CHAT_PER_MINUTE,
        "resets_in_seconds": seconds_until_utc_midnight(),
    }
