"""Application-level Groq quota admission and retry handling."""

import asyncio
import hashlib
import logging
import time
from asyncio import sleep
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from enum import IntEnum
from threading import Lock
from typing import TypeVar
from uuid import uuid4
from weakref import WeakKeyDictionary

from groq import APIStatusError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger(__name__)
GROQ_MAX_429_RETRIES = 1
GROQ_MAX_RETRY_AFTER_SECONDS = 10.0
GROQ_DEFAULT_RETRY_SECONDS = 0.5
GROQ_MAX_PENDING_REQUESTS = 128

REDIS_ADMISSION_SCRIPT = """
local now_parts = redis.call('TIME')
local now = tonumber(now_parts[1]) + tonumber(now_parts[2]) / 1000000
local rpm = tonumber(ARGV[1])
local rpd = tonumber(ARGV[2])
local chat_rpm = tonumber(ARGV[3])
local chat_rpd = tonumber(ARGV[4])
local optional = tonumber(ARGV[5])
local request_id = ARGV[6]

redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - 60)
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now - 86400)
local minute_count = redis.call('ZCARD', KEYS[1])
local day_count = redis.call('ZCARD', KEYS[2])

if day_count >= rpd then
  return {-1, 0}
end
if optional == 1 and (
  minute_count >= rpm - chat_rpm or day_count >= rpd - chat_rpd
) then
  return {-1, 0}
end

local wait_seconds = 0
if minute_count >= rpm then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  wait_seconds = tonumber(oldest[2]) + 60 - now
end
local next_allowed = tonumber(redis.call('GET', KEYS[3]) or '0')
if next_allowed > now then
  wait_seconds = math.max(wait_seconds, next_allowed - now)
end
if wait_seconds > 0 then
  return {0, wait_seconds}
end

redis.call('ZADD', KEYS[1], now, request_id)
redis.call('ZADD', KEYS[2], now, request_id)
redis.call('EXPIRE', KEYS[1], 65)
redis.call('EXPIRE', KEYS[2], 86405)
local spacing_ms = math.max(1, math.ceil(60000 / rpm))
redis.call(
  'SET',
  KEYS[3],
  tostring(now + 60 / rpm),
  'PX',
  spacing_ms
)
return {1, 0}
"""


class GroqRequestPriority(IntEnum):
    CHAT_MODERATION = 0
    INNINGS_SUMMARY = 1
    COMMENTARY = 2


class GroqQuotaExceededError(Exception):
    pass


class GroqRateLimiterUnavailableError(GroqQuotaExceededError):
    pass


class GroqRequestQueueFullError(Exception):
    pass


@dataclass
class _Waiter:
    priority: GroqRequestPriority
    sequence: int
    future: asyncio.Future[None]


class GroqRequestRateLimiter:
    def __init__(
        self,
        requests_per_minute: int = settings.groq_requests_per_minute,
        requests_per_day: int = settings.groq_requests_per_day,
        chat_reserved_requests_per_minute: int = (
            settings.groq_chat_reserved_requests_per_minute
        ),
        chat_reserved_requests_per_day: int = (
            settings.groq_chat_reserved_requests_per_day
        ),
        max_pending_requests: int = GROQ_MAX_PENDING_REQUESTS,
        redis_client: Redis | None = None,
        redis_key_prefix: str | None = None,
    ) -> None:
        self._requests_per_minute = requests_per_minute
        self._requests_per_day = requests_per_day
        self._chat_reserved_requests_per_minute = (
            chat_reserved_requests_per_minute
        )
        self._chat_reserved_requests_per_day = chat_reserved_requests_per_day
        self._max_pending_requests = max_pending_requests
        self._redis_client = redis_client
        api_key_hash = hashlib.sha256(
            settings.groq_api_key.strip().encode("utf-8")
        ).hexdigest()[:20]
        self._redis_key_prefix = (
            redis_key_prefix or f"krikbuzz:groq:quota:{api_key_hash}"
        )
        self._redis_failure_logged = False
        self._minute_requests: deque[float] = deque()
        self._day_requests: deque[float] = deque()
        self._condition = asyncio.Condition()
        self._waiters: list[_Waiter] = []
        self._next_sequence = 0
        self._next_request_at = 0.0
        self._dispatcher: asyncio.Task[None] | None = None

    async def acquire(self, priority: GroqRequestPriority) -> None:
        loop = asyncio.get_running_loop()
        future: asyncio.Future[None] = loop.create_future()
        async with self._condition:
            if self._redis_client is None:
                self._prune(time.monotonic())
                self._validate_quota(priority)
            self._remove_completed_waiters()
            if len(self._waiters) >= self._max_pending_requests:
                raise GroqRequestQueueFullError("Groq request queue is full.")
            self._waiters.append(
                _Waiter(priority, self._next_sequence, future)
            )
            self._next_sequence += 1
            if self._dispatcher is None:
                self._dispatcher = asyncio.create_task(self._dispatch())
            self._condition.notify_all()

        try:
            await future
        except asyncio.CancelledError:
            async with self._condition:
                self._waiters = [
                    waiter for waiter in self._waiters if waiter.future is not future
                ]
                self._condition.notify_all()
            raise

    async def _dispatch(self) -> None:
        while True:
            async with self._condition:
                self._remove_completed_waiters()
                if not self._waiters:
                    self._dispatcher = None
                    return

                ordered = sorted(
                    self._waiters,
                    key=lambda waiter: (waiter.priority, waiter.sequence),
                )
                waiter = ordered[0]
                if self._redis_client is not None:
                    distributed = True
                else:
                    distributed = False
                    await self._dispatch_local(waiter)
            if distributed:
                await self._dispatch_shared(waiter)

    async def _dispatch_local(self, waiter: _Waiter) -> None:
        now = time.monotonic()
        self._prune(now)
        try:
            self._validate_quota(waiter.priority)
        except GroqQuotaExceededError as exc:
            self._complete_waiter(waiter, exc)
            return

        delay = max(0.0, self._next_request_at - now)
        if len(self._minute_requests) >= self._requests_per_minute:
            delay = max(delay, self._minute_requests[0] + 60.0 - now)
        if delay > 0:
            try:
                await asyncio.wait_for(self._condition.wait(), timeout=delay)
            except TimeoutError:
                pass
            return

        if waiter in self._waiters:
            self._minute_requests.append(now)
            self._day_requests.append(now)
            self._next_request_at = now + 60.0 / self._requests_per_minute
            self._complete_waiter(waiter)

    async def _dispatch_shared(self, waiter: _Waiter) -> None:
        try:
            admitted, delay = await self._try_shared_admission(waiter.priority)
        except RedisError as exc:
            if not self._redis_failure_logged:
                logger.warning(
                    "Shared Groq rate limiter is unavailable; provider calls fail closed.",
                    extra={
                        "event": "groq_shared_limiter_unavailable",
                        "component": "groq_request_limiter",
                        "error_type": type(exc).__name__,
                    },
                )
                self._redis_failure_logged = True
            async with self._condition:
                self._complete_waiter(
                    waiter,
                    GroqRateLimiterUnavailableError(
                        "Shared Groq rate limiter is unavailable."
                    ),
                )
            return
        except GroqRateLimiterUnavailableError as exc:
            if not self._redis_failure_logged:
                logger.warning(
                    "Shared Groq rate limiter returned an invalid response.",
                    extra={
                        "event": "groq_shared_limiter_invalid_response",
                        "component": "groq_request_limiter",
                        "error_type": type(exc).__name__,
                    },
                )
                self._redis_failure_logged = True
            async with self._condition:
                self._complete_waiter(waiter, exc)
            return

        if self._redis_failure_logged:
            logger.info(
                "Shared Groq rate limiter recovered.",
                extra={
                    "event": "groq_shared_limiter_recovered",
                    "component": "groq_request_limiter",
                },
            )
            self._redis_failure_logged = False

        async with self._condition:
            if waiter not in self._waiters:
                return
            if admitted:
                self._complete_waiter(waiter)
            elif delay is None:
                self._complete_waiter(
                    waiter,
                    GroqQuotaExceededError("Groq request quota is exhausted."),
                )
            else:
                try:
                    await asyncio.wait_for(
                        self._condition.wait(),
                        timeout=max(delay, 0.001),
                    )
                except TimeoutError:
                    pass

    async def _try_shared_admission(
        self, priority: GroqRequestPriority
    ) -> tuple[bool, float | None]:
        redis_client = self._redis_client
        if redis_client is None:
            raise GroqRateLimiterUnavailableError(
                "Shared Groq rate limiter is not configured."
            )
        result = await redis_client.eval(
            REDIS_ADMISSION_SCRIPT,
            3,
            f"{self._redis_key_prefix}:minute",
            f"{self._redis_key_prefix}:day",
            f"{self._redis_key_prefix}:next",
            self._requests_per_minute,
            self._requests_per_day,
            self._chat_reserved_requests_per_minute,
            self._chat_reserved_requests_per_day,
            int(priority != GroqRequestPriority.CHAT_MODERATION),
            uuid4().hex,
        )
        try:
            decision = int(result[0])
            delay = float(result[1])
        except (IndexError, TypeError, ValueError) as exc:
            raise GroqRateLimiterUnavailableError(
                "Shared Groq rate limiter returned an invalid result."
            ) from exc
        if decision == 1:
            return True, None
        if decision == 0 and delay >= 0:
            return False, delay
        if decision == -1:
            return False, None
        raise GroqRateLimiterUnavailableError(
            "Shared Groq rate limiter returned an invalid decision."
        )

    def _complete_waiter(
        self, waiter: _Waiter, error: Exception | None = None
    ) -> None:
        if waiter in self._waiters:
            self._waiters.remove(waiter)
        if not waiter.future.done():
            if error is None:
                waiter.future.set_result(None)
            else:
                waiter.future.set_exception(error)
        self._condition.notify_all()


    def _validate_quota(self, priority: GroqRequestPriority) -> None:
        if len(self._day_requests) >= self._requests_per_day:
            raise GroqQuotaExceededError("Groq daily request quota is exhausted.")
        if priority != GroqRequestPriority.CHAT_MODERATION and (
            len(self._minute_requests)
            >= self._requests_per_minute
            - self._chat_reserved_requests_per_minute
            or len(self._day_requests)
            >= self._requests_per_day - self._chat_reserved_requests_per_day
        ):
            raise GroqQuotaExceededError(
                "Optional Groq quota is reserved for chat moderation."
            )

    def _prune(self, now: float) -> None:
        while self._minute_requests and now - self._minute_requests[0] >= 60.0:
            self._minute_requests.popleft()
        while self._day_requests and now - self._day_requests[0] >= 86_400.0:
            self._day_requests.popleft()

    def _remove_completed_waiters(self) -> None:
        self._waiters = [
            waiter for waiter in self._waiters if not waiter.future.done()
        ]


_limiters: WeakKeyDictionary[asyncio.AbstractEventLoop, GroqRequestRateLimiter] = (
    WeakKeyDictionary()
)
_limiters_lock = Lock()
_shared_redis_client: Redis | None = None


def configure_groq_redis_client(redis_client: Redis | None) -> None:
    global _shared_redis_client
    with _limiters_lock:
        _shared_redis_client = redis_client
        _limiters.clear()


def get_groq_request_limiter() -> GroqRequestRateLimiter:
    loop = asyncio.get_running_loop()
    with _limiters_lock:
        limiter = _limiters.get(loop)
        if limiter is None:
            redis_client = None
            if settings.redis_url.strip():
                redis_client = _shared_redis_client
                if redis_client is None:
                    raise GroqRateLimiterUnavailableError(
                        "Shared Groq rate limiter Redis is not initialized."
                    )
            limiter = GroqRequestRateLimiter(
                requests_per_minute=settings.groq_requests_per_minute,
                requests_per_day=settings.groq_requests_per_day,
                chat_reserved_requests_per_minute=(
                    settings.groq_chat_reserved_requests_per_minute
                ),
                chat_reserved_requests_per_day=(
                    settings.groq_chat_reserved_requests_per_day
                ),
                redis_client=redis_client,
            )
            _limiters[loop] = limiter
        return limiter


def _retry_after_seconds(error: APIStatusError, retry_number: int) -> float:
    retry_after = error.response.headers.get("retry-after")
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(retry_after)
                return max(0.0, retry_at.timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                pass
    return min(
        GROQ_DEFAULT_RETRY_SECONDS * (2**retry_number),
        GROQ_MAX_RETRY_AFTER_SECONDS,
    )


T = TypeVar("T")


async def execute_groq_request(
    operation: Callable[[], Awaitable[T]],
    priority: GroqRequestPriority,
) -> T:
    for retry_number in range(GROQ_MAX_429_RETRIES + 1):
        await get_groq_request_limiter().acquire(priority)
        try:
            return await operation()
        except APIStatusError as exc:
            if exc.status_code != 429 or retry_number == GROQ_MAX_429_RETRIES:
                raise
            retry_after = _retry_after_seconds(exc, retry_number)
            if retry_after > GROQ_MAX_RETRY_AFTER_SECONDS:
                logger.warning(
                    "Groq rate-limit retry-after exceeds the bounded retry window."
                )
                raise
            logger.warning(
                "Groq request rate limited; retrying once after %.2f seconds.",
                retry_after,
            )
            await sleep(retry_after)
    raise RuntimeError("Groq request retry loop exited unexpectedly.")
