"""Real Redis integration tests; set REDIS_TEST_URL to enable them."""

import asyncio
import json
import os
from random import Random
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.services.innings_summary_service as summary_service_module
from app.ai.groq_requests import (
    GroqQuotaExceededError,
    GroqRequestPriority,
    GroqRequestRateLimiter,
)
from app.models.ball import Ball
from app.models.innings_summary import InningsSummary
from app.models.match import Match
from app.schemas.chat import ChatMessageResponse
from app.services.innings_summary_service import InningsSummaryService
from app.services.match_service import append_demo_delivery, ensure_demo_match
from app.simulator.redis_leadership import RedisSimulatorLeadership
from app.websocket.manager import ConnectionManager
from app.websocket.redis_bus import RedisBallBus
from app.websocket.redis_chat_bus import RedisChatBus

REDIS_TEST_URL = os.environ.get("REDIS_TEST_URL", "")
pytestmark = pytest.mark.skipif(
    not REDIS_TEST_URL,
    reason="Set REDIS_TEST_URL to a disposable Redis test service.",
)


class IntegrationSimulator:
    def __init__(self) -> None:
        self.start_calls = 0
        self.is_running = False

    def start(self) -> None:
        self.start_calls += 1
        self.is_running = True

    async def shutdown(self) -> None:
        self.is_running = False


@pytest.mark.asyncio
async def test_two_redis_instances_fan_out_ordered_deduplicated_persisted_balls(
    session_factory: sessionmaker[Session],
) -> None:
    redis_a = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    redis_b = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    channel = f"krikbuzz:test:balls:{uuid4().hex}"
    manager_a = ConnectionManager()
    manager_b = ConnectionManager()
    connection_a = manager_a.connect("demo")
    connection_b = manager_b.connect("demo")
    bus_a = RedisBallBus(
        redis_a, session_factory, manager_a, channel, 0.1, 0.1
    )
    bus_b = RedisBallBus(
        redis_b, session_factory, manager_b, channel, 0.1, 0.1
    )
    try:
        await redis_a.ping()
        await redis_b.ping()
        with session_factory() as db:
            ensure_demo_match(db)
        await bus_a.start()
        await bus_b.start()
        await asyncio.gather(
            bus_a.wait_until_connected(),
            bus_b.wait_until_connected(),
        )

        first = await asyncio.to_thread(
            append_demo_delivery, session_factory, Random(41)
        )
        second = await asyncio.to_thread(
            append_demo_delivery, session_factory, Random(42)
        )
        await bus_a.publish_ball("demo", second)

        received = [
            await asyncio.wait_for(connection_b.queue.get(), timeout=3),
            await asyncio.wait_for(connection_b.queue.get(), timeout=3),
        ]
        assert [ball.sequence for ball in received] == [
            first.sequence,
            second.sequence,
        ]
        assert [ball.sequence for ball in received] == sorted(
            ball.sequence for ball in received
        )

        await bus_a.publish_ball("demo", first)
        await bus_a.publish_ball("demo", second)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(connection_b.queue.get(), timeout=0.2)

        missing_publish = await asyncio.to_thread(
            append_demo_delivery, session_factory, Random(43)
        )
        recovered = await asyncio.wait_for(connection_b.queue.get(), timeout=3)
        assert recovered.sequence == missing_publish.sequence
        assert connection_a.queue.qsize() >= 2
    finally:
        manager_a.disconnect(connection_a)
        manager_b.disconnect(connection_b)
        await bus_a.shutdown()
        await bus_b.shutdown()
        await redis_a.aclose()
        await redis_b.aclose()


@pytest.mark.asyncio
async def test_real_redis_lease_selects_one_simulator_across_instances() -> None:
    redis_a = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    redis_b = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    lease_key = f"krikbuzz:test:leader:{uuid4().hex}"
    simulator_a = IntegrationSimulator()
    simulator_b = IntegrationSimulator()
    leader_a = RedisSimulatorLeadership(
        redis_a, simulator_a, lease_key, 6, 1, 0.1
    )
    leader_b = RedisSimulatorLeadership(
        redis_b, simulator_b, lease_key, 6, 1, 0.1
    )
    try:
        await asyncio.gather(redis_a.ping(), redis_b.ping())
        leader_a.start()
        leader_b.start()
        deadline = asyncio.get_running_loop().time() + 3
        while (
            simulator_a.start_calls + simulator_b.start_calls == 0
            and asyncio.get_running_loop().time() < deadline
        ):
            await asyncio.sleep(0.02)

        assert simulator_a.is_running != simulator_b.is_running
        assert simulator_a.start_calls + simulator_b.start_calls == 1
        await asyncio.sleep(1.1)
        assert simulator_a.is_running != simulator_b.is_running
        assert simulator_a.start_calls + simulator_b.start_calls == 1
    finally:
        await leader_a.shutdown()
        await leader_b.shutdown()
        await redis_a.delete(lease_key)
        await redis_a.aclose()
        await redis_b.aclose()


@pytest.mark.asyncio
async def test_two_instances_share_groq_quota_and_reserve_capacity_for_chat() -> None:
    redis_a = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    redis_b = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    prefix = f"krikbuzz:test:groq:{uuid4().hex}"
    limiter_a = GroqRequestRateLimiter(
        requests_per_minute=60_000,
        requests_per_day=2,
        chat_reserved_requests_per_minute=0,
        chat_reserved_requests_per_day=1,
        redis_client=redis_a,
        redis_key_prefix=prefix,
    )
    limiter_b = GroqRequestRateLimiter(
        requests_per_minute=60_000,
        requests_per_day=2,
        chat_reserved_requests_per_minute=0,
        chat_reserved_requests_per_day=1,
        redis_client=redis_b,
        redis_key_prefix=prefix,
    )
    try:
        await asyncio.gather(redis_a.ping(), redis_b.ping())
        await limiter_a.acquire(GroqRequestPriority.COMMENTARY)
        with pytest.raises(GroqQuotaExceededError):
            await limiter_b.acquire(GroqRequestPriority.INNINGS_SUMMARY)
        await limiter_b.acquire(GroqRequestPriority.CHAT_MODERATION)
    finally:
        await redis_a.delete(
            f"{prefix}:minute",
            f"{prefix}:day",
            f"{prefix}:next",
        )
        await redis_a.aclose()
        await redis_b.aclose()


@pytest.mark.asyncio
async def test_redis_chat_fan_out_deduplicates_messages_across_instances() -> None:
    redis_a = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    redis_b = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    channel = f"krikbuzz:test:chat:{uuid4().hex}"
    manager_a = ConnectionManager()
    manager_b = ConnectionManager()
    connection_a = manager_a.connect("demo")
    connection_b = manager_b.connect("demo")
    bus_a = RedisChatBus(redis_a, manager_a, channel, 0.05)
    bus_b = RedisChatBus(redis_b, manager_b, channel, 0.05)
    message = ChatMessageResponse(
        id=123456789,
        match_id="demo",
        user_id=10,
        name="Fan",
        message="A stored message",
        created_at="2026-01-01T00:00:00Z",
    )
    try:
        await asyncio.gather(redis_a.ping(), redis_b.ping())
        await bus_a.start()
        await bus_b.start()
        await asyncio.gather(
            bus_a.wait_until_connected(),
            bus_b.wait_until_connected(),
        )

        await bus_a.publish_chat(message)
        received_a = await asyncio.wait_for(connection_a.queue.get(), timeout=2)
        received_b = await asyncio.wait_for(connection_b.queue.get(), timeout=2)
        assert received_a.id == message.id
        assert received_b.id == message.id

        await redis_a.publish(
            channel,
            json.dumps(
                {
                    "type": "chat",
                    "match_id": "demo",
                    "data": message.model_dump(mode="json"),
                }
            ),
        )
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(connection_b.queue.get(), timeout=0.2)
        assert connection_a.queue.empty()
    finally:
        manager_a.disconnect(connection_a)
        manager_b.disconnect(connection_b)
        await bus_a.shutdown()
        await bus_b.shutdown()
        await redis_a.aclose()
        await redis_b.aclose()


@pytest.mark.asyncio
async def test_redis_lease_prevents_duplicate_recovery_summaries_across_instances(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_a = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    redis_b = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    match_id = f"redis-summary-{uuid4().hex}"
    key_prefix = f"krikbuzz:test:summary:{uuid4().hex}"
    with session_factory() as db:
        db.add(
            Match(
                id=match_id,
                home_team="Home XI",
                away_team="Away XI",
                status="live",
            )
        )
        db.flush()
        db.add_all(
            [
                Ball(
                    match_id=match_id,
                    sequence=sequence,
                    innings=1,
                    over_number=(sequence - 1) // 6 + 1,
                    ball_number=(sequence - 1) % 6 + 1,
                    batter="Stored Batter",
                    bowler="Stored Bowler",
                    runs_off_bat=0,
                    extras=0,
                    wickets=1,
                    delivery_type="normal",
                    is_legal=True,
                )
                for sequence in range(1, 11)
            ]
        )
        db.add(
            InningsSummary(
                match_id=match_id,
                innings=1,
                status="generating",
            )
        )
        db.commit()

    generator_started = asyncio.Event()
    allow_generator_to_finish = asyncio.Event()
    generation_calls = 0

    async def create_highlights(_match, _innings, _balls):
        nonlocal generation_calls
        generation_calls += 1
        generator_started.set()
        await allow_generator_to_finish.wait()
        return ["Stored score.", "Stored boundary count.", "Stored wicket."]

    monkeypatch.setattr(
        summary_service_module, "generate_innings_highlights", create_highlights
    )
    service_a = InningsSummaryService(
        session_factory,
        redis_client=redis_a,
        redis_lease_key_prefix=key_prefix,
        redis_lease_ttl_seconds=30,
        redis_retry_interval_seconds=0.01,
    )
    service_b = InningsSummaryService(
        session_factory,
        redis_client=redis_b,
        redis_lease_key_prefix=key_prefix,
        redis_lease_ttl_seconds=30,
        redis_retry_interval_seconds=0.01,
    )
    try:
        await asyncio.gather(redis_a.ping(), redis_b.ping())
        service_a._schedule(match_id, 1, resume_generating=True)
        service_b._schedule(match_id, 1, resume_generating=True)
        await asyncio.wait_for(generator_started.wait(), timeout=3)
        await asyncio.sleep(0.1)
        assert generation_calls == 1
        allow_generator_to_finish.set()
        await asyncio.gather(service_a.shutdown(), service_b.shutdown())

        with session_factory() as db:
            summary = db.scalar(
                select(InningsSummary).where(
                    InningsSummary.match_id == match_id,
                    InningsSummary.innings == 1,
                )
            )
            assert summary is not None
            assert summary.status == "available"
        assert generation_calls == 1
    finally:
        allow_generator_to_finish.set()
        await asyncio.gather(service_a.shutdown(), service_b.shutdown())
        await redis_a.delete(f"{key_prefix}:{match_id}:1")
        await redis_a.aclose()
        await redis_b.aclose()
