"""Redis lease coordination for the singleton demo simulator."""

import asyncio
import logging
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.simulator.ball_simulator import BallSimulator

logger = logging.getLogger(__name__)

RENEW_LEASE_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('pexpire', KEYS[1], ARGV[2])
end
return 0
"""

RELEASE_LEASE_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


class RedisSimulatorLeadership:
    def __init__(
        self,
        redis: Redis,
        simulator: BallSimulator,
        lease_key: str,
        lease_ttl_seconds: int,
        renew_interval_seconds: float,
        reconnect_interval_seconds: float,
    ) -> None:
        self._redis = redis
        self._simulator = simulator
        self._lease_key = lease_key
        self._lease_ttl_ms = lease_ttl_seconds * 1000
        self._renew_interval = renew_interval_seconds
        self._reconnect_interval = reconnect_interval_seconds
        self._owner_token = uuid4().hex
        self._instance_id = uuid4().hex[:12]
        self._owns_lease = False
        self._redis_available = False
        self._redis_state_known = False
        self._stop = asyncio.Event()
        self._state_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None

    @property
    def is_leader(self) -> bool:
        return self._owns_lease

    def start(self) -> asyncio.Task[None]:
        if self._task is None or self._task.done():
            self._stop = asyncio.Event()
            self._task = asyncio.create_task(
                self._run(), name=f"krikbuzz-simulator-leader-{self._instance_id}"
            )
        return self._task

    async def ensure_running(self) -> bool:
        return await self._maintain_leadership()

    async def before_delivery(self) -> bool:
        if not self._owns_lease:
            return False
        try:
            renewed = await self._renew_lease()
        except RedisError as exc:
            logger.warning(
                "Redis lease check failed; the simulator will pause.",
                extra={
                    "event": "redis_simulator_lease_check_failed",
                    "component": "redis_simulator_leadership",
                    "instance_id": self._instance_id,
                    "error_type": type(exc).__name__,
                },
            )
            return False
        if not renewed:
            self._owns_lease = False
            logger.warning(
                "Simulator leadership lease was lost.",
                extra={
                    "event": "redis_simulator_lease_lost",
                    "component": "redis_simulator_leadership",
                    "instance_id": self._instance_id,
                },
            )
            return False
        return True

    async def shutdown(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task
            self._task = None
        await self._simulator.shutdown()
        if self._owns_lease:
            try:
                await self._redis.eval(
                    RELEASE_LEASE_SCRIPT, 1, self._lease_key, self._owner_token
                )
            except RedisError as exc:
                logger.warning(
                    "Simulator lease release failed; the Redis lease will expire.",
                    extra={
                        "event": "redis_simulator_lease_release_failed",
                        "component": "redis_simulator_leadership",
                        "instance_id": self._instance_id,
                        "error_type": type(exc).__name__,
                    },
                )
            self._owns_lease = False

    async def _run(self) -> None:
        while not self._stop.is_set():
            await self._maintain_leadership()
            await self._wait_or_stop(
                self._renew_interval
                if self._redis_available
                else self._reconnect_interval
            )

    async def _maintain_leadership(self) -> bool:
        async with self._state_lock:
            try:
                if self._owns_lease:
                    if await self._renew_lease():
                        self._mark_redis_available()
                        if not self._simulator.is_running:
                            self._simulator.start()
                        return True
                    self._owns_lease = False
                    logger.warning(
                        "Simulator leadership lease was lost.",
                        extra={
                            "event": "redis_simulator_lease_lost",
                            "component": "redis_simulator_leadership",
                            "instance_id": self._instance_id,
                        },
                    )
                    await self._simulator.shutdown()

                acquired = await self._redis.set(
                    self._lease_key,
                    self._owner_token,
                    nx=True,
                    px=self._lease_ttl_ms,
                )
                self._mark_redis_available()
                if acquired:
                    self._owns_lease = True
                    self._simulator.start()
                    logger.info(
                        "Demo simulator leadership acquired.",
                        extra={
                            "event": "redis_simulator_leader_acquired",
                            "component": "redis_simulator_leadership",
                            "instance_id": self._instance_id,
                        },
                    )
                    return True

                if self._simulator.is_running:
                    await self._simulator.shutdown()
                return bool(await self._redis.exists(self._lease_key))
            except RedisError as exc:
                self._mark_redis_unavailable(exc)
                if self._owns_lease:
                    await self._simulator.shutdown()
                elif self._simulator.is_running:
                    await self._simulator.shutdown()
                return False

    async def _renew_lease(self) -> bool:
        return bool(
            await self._redis.eval(
                RENEW_LEASE_SCRIPT,
                1,
                self._lease_key,
                self._owner_token,
                self._lease_ttl_ms,
            )
        )

    def _mark_redis_available(self) -> None:
        if not self._redis_available:
            logger.info(
                "Redis simulator coordination connected.",
                extra={
                    "event": "redis_simulator_coordination_connected",
                    "component": "redis_simulator_leadership",
                    "instance_id": self._instance_id,
                    "recovered": self._redis_state_known,
                },
            )
        self._redis_available = True
        self._redis_state_known = True

    def _mark_redis_unavailable(self, error: RedisError) -> None:
        if not self._redis_state_known or self._redis_available:
            logger.warning(
                "Redis simulator coordination disconnected.",
                extra={
                    "event": "redis_simulator_coordination_disconnected",
                    "component": "redis_simulator_leadership",
                    "instance_id": self._instance_id,
                    "error_type": type(error).__name__,
                },
            )
        self._redis_available = False
        self._redis_state_known = True

    async def _wait_or_stop(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except TimeoutError:
            pass
