import asyncio
from time import monotonic

import httpx
import pytest
from groq import RateLimitError
from redis.exceptions import ConnectionError as RedisConnectionError

import app.ai.groq_requests as groq_requests
from app.ai.groq_requests import (
    GroqQuotaExceededError,
    GroqRateLimiterUnavailableError,
    GroqRequestPriority,
    GroqRequestRateLimiter,
    execute_groq_request,
)


@pytest.mark.asyncio
async def test_rate_limiter_enforces_daily_quota() -> None:
    limiter = GroqRequestRateLimiter(
        requests_per_minute=60_000,
        requests_per_day=2,
        chat_reserved_requests_per_minute=0,
        chat_reserved_requests_per_day=0,
    )

    await limiter.acquire(GroqRequestPriority.CHAT_MODERATION)
    await limiter.acquire(GroqRequestPriority.CHAT_MODERATION)

    with pytest.raises(GroqQuotaExceededError):
        await limiter.acquire(GroqRequestPriority.CHAT_MODERATION)


@pytest.mark.asyncio
async def test_rate_limiter_spaces_requests_to_respect_rpm() -> None:
    limiter = GroqRequestRateLimiter(
        requests_per_minute=600,
        requests_per_day=100,
        chat_reserved_requests_per_minute=0,
        chat_reserved_requests_per_day=0,
    )
    started = monotonic()

    await limiter.acquire(GroqRequestPriority.CHAT_MODERATION)
    await limiter.acquire(GroqRequestPriority.CHAT_MODERATION)

    assert monotonic() - started >= 0.08


@pytest.mark.asyncio
async def test_rate_limiter_prioritizes_chat_and_reserves_free_tier_capacity() -> None:
    limiter = GroqRequestRateLimiter(
        requests_per_minute=600,
        requests_per_day=100,
        chat_reserved_requests_per_minute=8,
        chat_reserved_requests_per_day=80,
    )
    await limiter.acquire(GroqRequestPriority.CHAT_MODERATION)

    order: list[str] = []

    async def request(name: str, priority: GroqRequestPriority) -> None:
        await limiter.acquire(priority)
        order.append(name)

    commentary = asyncio.create_task(
        request("commentary", GroqRequestPriority.COMMENTARY)
    )
    summary = asyncio.create_task(
        request("summary", GroqRequestPriority.INNINGS_SUMMARY)
    )
    chat = asyncio.create_task(
        request("chat", GroqRequestPriority.CHAT_MODERATION)
    )
    await asyncio.gather(commentary, summary, chat)

    assert order == ["chat", "summary", "commentary"]

    reserved_limiter = GroqRequestRateLimiter(
        requests_per_minute=10,
        requests_per_day=100,
        chat_reserved_requests_per_minute=8,
        chat_reserved_requests_per_day=80,
    )
    await reserved_limiter.acquire(GroqRequestPriority.CHAT_MODERATION)
    await reserved_limiter.acquire(GroqRequestPriority.CHAT_MODERATION)
    with pytest.raises(GroqQuotaExceededError):
        await reserved_limiter.acquire(GroqRequestPriority.INNINGS_SUMMARY)


@pytest.mark.asyncio
async def test_429_retry_honors_retry_after_and_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ImmediateLimiter:
        def __init__(self) -> None:
            self.priorities: list[GroqRequestPriority] = []

        async def acquire(self, priority: GroqRequestPriority) -> None:
            self.priorities.append(priority)

    limiter = ImmediateLimiter()
    monkeypatch.setattr(
        groq_requests, "get_groq_request_limiter", lambda: limiter
    )
    waits: list[float] = []

    async def record_wait(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(groq_requests, "sleep", record_wait)
    attempts = 0

    async def operation() -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            request = httpx.Request("POST", "https://api.groq.com")
            response = httpx.Response(
                429,
                headers={"Retry-After": "0.25"},
                request=request,
            )
            raise RateLimitError("rate limited", response=response, body=None)
        return "ok"

    result = await execute_groq_request(
        operation,
        GroqRequestPriority.CHAT_MODERATION,
    )

    assert result == "ok"
    assert attempts == 2
    assert waits == [0.25]
    assert limiter.priorities == [
        GroqRequestPriority.CHAT_MODERATION,
        GroqRequestPriority.CHAT_MODERATION,
    ]


@pytest.mark.asyncio
async def test_429_with_unbounded_retry_after_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ImmediateLimiter:
        async def acquire(self, _priority: GroqRequestPriority) -> None:
            return None

    monkeypatch.setattr(
        groq_requests, "get_groq_request_limiter", lambda: ImmediateLimiter()
    )
    attempts = 0

    async def operation() -> None:
        nonlocal attempts
        attempts += 1
        request = httpx.Request("POST", "https://api.groq.com")
        response = httpx.Response(
            429,
            headers={"Retry-After": "3600"},
            request=request,
        )
        raise RateLimitError("rate limited", response=response, body=None)

    with pytest.raises(RateLimitError):
        await execute_groq_request(operation, GroqRequestPriority.CHAT_MODERATION)

    assert attempts == 1


@pytest.mark.asyncio
async def test_configured_redis_failure_fails_closed_without_local_fallback() -> None:
    class UnavailableRedis:
        async def eval(self, *_args):
            raise RedisConnectionError("private redis endpoint detail")

    limiter = GroqRequestRateLimiter(redis_client=UnavailableRedis())

    with pytest.raises(GroqRateLimiterUnavailableError):
        await asyncio.wait_for(
            limiter.acquire(GroqRequestPriority.CHAT_MODERATION),
            timeout=1,
        )
