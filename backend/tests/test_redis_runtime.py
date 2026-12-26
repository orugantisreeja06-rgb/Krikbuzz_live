"""Unit coverage for Redis failure handling and simulator lease ownership."""

import asyncio
import time
from random import Random

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.schemas.ball import BallResponse
from app.services.match_service import append_demo_delivery, ensure_demo_match
from app.simulator.ball_simulator import BallSimulator
from app.simulator.redis_leadership import (
    RELEASE_LEASE_SCRIPT,
    RENEW_LEASE_SCRIPT,
    RedisSimulatorLeadership,
)
from app.websocket.manager import ConnectionManager
from app.websocket.redis_bus import RedisBallBus


class LifecycleSimulatorStub:
    instances: list["LifecycleSimulatorStub"] = []

    def __init__(self, *args: object, **kwargs: object) -> None:
        self.start_calls = 0
        self.shutdown_calls = 0
        self.__class__.instances.append(self)

    def start(self) -> None:
        self.start_calls += 1

    async def shutdown(self) -> None:
        self.shutdown_calls += 1


class MemoryRedis:
    def __init__(self) -> None:
        self.available = True
        self.leases: dict[str, tuple[str, float]] = {}

    def _require_available(self) -> None:
        if not self.available:
            raise RedisConnectionError("test Redis unavailable")

    async def set(self, key: str, value: str, *, nx: bool, px: int) -> str | None:
        self._require_available()
        current = self.leases.get(key)
        if current is not None and current[1] <= time.monotonic():
            del self.leases[key]
            current = None
        if nx and current is not None:
            return None
        self.leases[key] = (value, time.monotonic() + px / 1000)
        return "OK"

    async def exists(self, key: str) -> int:
        self._require_available()
        current = self.leases.get(key)
        if current is None:
            return 0
        if current[1] <= time.monotonic():
            del self.leases[key]
            return 0
        return 1

    async def eval(
        self,
        script: str,
        numkeys: int,
        key: str,
        token: str,
        ttl_ms: int | None = None,
    ) -> int:
        self._require_available()
        current = self.leases.get(key)
        if current is None or current[0] != token:
            return 0
        if script == RENEW_LEASE_SCRIPT:
            assert ttl_ms is not None
            self.leases[key] = (token, time.monotonic() + ttl_ms / 1000)
            return 1
        assert script == RELEASE_LEASE_SCRIPT
        del self.leases[key]
        return 1


class SimulatorStub:
    def __init__(self) -> None:
        self.start_calls = 0
        self.is_running = False

    def start(self) -> None:
        self.start_calls += 1
        self.is_running = True

    async def shutdown(self) -> None:
        self.is_running = False


class FailedPublisher:
    async def publish(self, channel: str, payload: str) -> None:
        raise RedisConnectionError("test Redis unavailable")


def _leadership(redis: MemoryRedis, simulator: SimulatorStub, key: str):
    return RedisSimulatorLeadership(
        redis,
        simulator,  # type: ignore[arg-type]
        key,
        lease_ttl_seconds=6,
        renew_interval_seconds=1,
        reconnect_interval_seconds=0.1,
    )


@pytest.mark.asyncio
async def test_two_simulator_coordinators_cannot_both_acquire_the_lease() -> None:
    redis = MemoryRedis()
    simulator_a = SimulatorStub()
    simulator_b = SimulatorStub()
    leader_a = _leadership(redis, simulator_a, "test:leader")
    leader_b = _leadership(redis, simulator_b, "test:leader")

    results = await asyncio.gather(
        leader_a.ensure_running(),
        leader_b.ensure_running(),
    )

    assert sum(results) == 2
    assert sum((simulator_a.is_running, simulator_b.is_running)) == 1
    assert sum((leader_a.is_leader, leader_b.is_leader)) == 1

    await leader_a.shutdown()
    await leader_b.shutdown()


@pytest.mark.asyncio
async def test_leadership_retries_after_redis_recovers() -> None:
    redis = MemoryRedis()
    redis.available = False
    simulator = SimulatorStub()
    leader = _leadership(redis, simulator, "test:leader")

    assert not await leader.ensure_running()
    assert not simulator.is_running

    redis.available = True
    assert await leader.ensure_running()
    assert simulator.is_running
    await leader.shutdown()


@pytest.mark.asyncio
async def test_lost_lease_prevents_the_next_simulated_delivery() -> None:
    redis = MemoryRedis()
    simulator = SimulatorStub()
    leader = _leadership(redis, simulator, "test:leader")
    assert await leader.ensure_running()
    redis.leases["test:leader"] = ("another-instance", time.monotonic() + 10)

    assert not await leader.before_delivery()
    assert not leader.is_leader
    await leader.shutdown()


@pytest.mark.asyncio
async def test_ball_publish_failure_is_logged_and_does_not_raise(
    session_factory: sessionmaker[Session],
    caplog: pytest.LogCaptureFixture,
) -> None:
    bus = RedisBallBus(
        FailedPublisher(),  # type: ignore[arg-type]
        session_factory,
        ConnectionManager(),
        "test:balls",
    )
    ball = BallResponse(
        sequence=1,
        innings=1,
        over_number=1,
        ball_number=1,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=0,
        extras=0,
        total_runs=0,
        wickets=0,
        delivery_type="normal",
        is_legal=True,
        commentary=None,
        created_at="2026-12-26T10:00:00Z",
    )

    await bus.publish_ball("demo", ball)

    assert any(
        getattr(record, "event", None) == "redis_ball_publish_failed"
        for record in caplog.records
    )


@pytest.mark.asyncio
async def test_database_reconciliation_fans_out_balls_in_order_once(
    session_factory: sessionmaker[Session],
) -> None:
    manager = ConnectionManager()
    connection = manager.connect("demo")
    bus = RedisBallBus(
        FailedPublisher(),  # type: ignore[arg-type]
        session_factory,
        manager,
        "test:balls",
    )
    with session_factory() as db:
        ensure_demo_match(db)
    first = await asyncio.to_thread(
        append_demo_delivery, session_factory, Random(71)
    )
    second = await asyncio.to_thread(
        append_demo_delivery, session_factory, Random(72)
    )

    await bus._catch_up()
    await bus._catch_up()

    assert [connection.queue.get_nowait().sequence for _ in range(2)] == [
        first.sequence,
        second.sequence,
    ]
    assert connection.queue.empty()
    manager.disconnect(connection)


@pytest.mark.asyncio
async def test_single_process_simulator_does_not_require_redis(
    session_factory: sessionmaker[Session],
) -> None:
    simulator = BallSimulator(session_factory)
    task = simulator.start()
    simulator.stop()
    await task
    await simulator.shutdown()
    assert not simulator.is_running


def test_application_lifespan_uses_single_process_fallback_without_redis(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module
    from fastapi.testclient import TestClient

    LifecycleSimulatorStub.instances.clear()
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "redis_url", "")
    monkeypatch.setattr(main_module, "get_session_factory", lambda: session_factory)
    monkeypatch.setattr(main_module, "BallSimulator", LifecycleSimulatorStub)

    with TestClient(main_module.app):
        simulator = LifecycleSimulatorStub.instances[-1]
        assert simulator.start_calls == 1
        assert main_module.app.state.simulation_controller is None
        assert main_module.app.state.redis_ball_bus is None

    assert simulator.shutdown_calls == 1
