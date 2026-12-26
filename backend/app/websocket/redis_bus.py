"""Redis fan-out with database reconciliation for persisted ball events."""

import asyncio
import json
import logging
from collections.abc import Sequence
from uuid import uuid4

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.models.ball import Ball
from app.models.match import Match
from app.schemas.ball import BallResponse
from app.websocket.manager import ConnectionManager

logger = logging.getLogger(__name__)


class RedisBallBus:
    def __init__(
        self,
        redis: Redis,
        session_factory: sessionmaker[Session],
        manager: ConnectionManager,
        channel: str,
        reconcile_interval_seconds: float = 1.0,
        reconnect_interval_seconds: float = 1.0,
    ) -> None:
        self._redis = redis
        self._session_factory = session_factory
        self._manager = manager
        self._channel = channel
        self._reconcile_interval = reconcile_interval_seconds
        self._reconnect_interval = reconnect_interval_seconds
        self._instance_id = uuid4().hex[:12]
        self._last_sequence: dict[str, int] = {}
        self._dispatch_lock = asyncio.Lock()
        self._connected = asyncio.Event()
        self._stop = asyncio.Event()
        self._subscriber_task: asyncio.Task[None] | None = None
        self._reconcile_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._subscriber_task is not None:
            return
        self._last_sequence = await asyncio.to_thread(self._load_sequences)
        self._stop = asyncio.Event()
        self._subscriber_task = asyncio.create_task(
            self._subscribe(), name=f"krikbuzz-redis-subscriber-{self._instance_id}"
        )
        self._reconcile_task = asyncio.create_task(
            self._reconcile(), name=f"krikbuzz-redis-reconcile-{self._instance_id}"
        )

    async def wait_until_connected(self, timeout_seconds: float = 5.0) -> None:
        await asyncio.wait_for(self._connected.wait(), timeout=timeout_seconds)

    async def publish_ball(self, match_id: str, ball: BallResponse) -> None:
        payload = json.dumps(
            {
                "type": "ball",
                "match_id": match_id,
                "data": ball.model_dump(mode="json"),
            },
            separators=(",", ":"),
        )
        try:
            await self._redis.publish(self._channel, payload)
        except RedisError as exc:
            logger.warning(
                "Persisted ball publish failed; database reconciliation will recover it.",
                extra={
                    "event": "redis_ball_publish_failed",
                    "component": "redis_ball_bus",
                    "instance_id": self._instance_id,
                    "match_id": match_id,
                    "sequence": ball.sequence,
                    "error_type": type(exc).__name__,
                },
            )

    async def shutdown(self) -> None:
        self._stop.set()
        tasks = [
            task
            for task in (self._subscriber_task, self._reconcile_task)
            if task is not None
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._subscriber_task = None
        self._reconcile_task = None
        self._connected.clear()

    def _load_sequences(self) -> dict[str, int]:
        with self._session_factory() as db:
            rows = db.execute(
                select(Match.id, func.coalesce(func.max(Ball.sequence), 0))
                .outerjoin(Ball, Ball.match_id == Match.id)
                .group_by(Match.id)
            )
            return {match_id: int(sequence) for match_id, sequence in rows}

    def _read_new_balls(
        self, cursors: dict[str, int]
    ) -> list[tuple[str, list[BallResponse]]]:
        with self._session_factory() as db:
            match_ids = list(db.scalars(select(Match.id)))
            result: list[tuple[str, list[BallResponse]]] = []
            for match_id in match_ids:
                rows = db.scalars(
                    select(Ball)
                    .where(
                        Ball.match_id == match_id,
                        Ball.sequence > cursors.get(match_id, 0),
                    )
                    .order_by(Ball.sequence)
                )
                balls = [BallResponse.model_validate(ball) for ball in rows]
                if balls:
                    result.append((match_id, balls))
            return result

    async def _catch_up(self, match_id: str | None = None) -> None:
        async with self._dispatch_lock:
            cursors = dict(self._last_sequence)
            new_balls = await asyncio.to_thread(self._read_new_balls, cursors)
            for current_match_id, balls in new_balls:
                if match_id is not None and current_match_id != match_id:
                    continue
                await self._dispatch_ordered(current_match_id, balls)

    async def _dispatch_ordered(
        self, match_id: str, balls: Sequence[BallResponse]
    ) -> None:
        cursor = self._last_sequence.get(match_id, 0)
        for ball in balls:
            if ball.sequence <= cursor:
                continue
            if ball.sequence != cursor + 1:
                logger.error(
                    "Persisted ball sequence gap blocks Redis fan-out.",
                    extra={
                        "event": "redis_ball_sequence_gap",
                        "component": "redis_ball_bus",
                        "instance_id": self._instance_id,
                        "match_id": match_id,
                        "expected_sequence": cursor + 1,
                        "observed_sequence": ball.sequence,
                    },
                )
                return
            await self._manager.broadcast_ball(match_id, ball)
            cursor = ball.sequence
            self._last_sequence[match_id] = cursor

    async def _handle_message(self, raw_message: object) -> None:
        try:
            if not isinstance(raw_message, (str, bytes)):
                raise ValueError("Redis message data must be text.")
            decoded = (
                raw_message.decode("utf-8")
                if isinstance(raw_message, bytes)
                else raw_message
            )
            message = json.loads(decoded)
            if message.get("type") != "ball" or not isinstance(
                message.get("match_id"), str
            ):
                raise ValueError("Redis ball event envelope is invalid.")
            BallResponse.model_validate(message.get("data"))
            match_id = message["match_id"]
        except (AttributeError, json.JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
            logger.warning(
                "Invalid Redis ball event received.",
                extra={
                    "event": "redis_ball_message_invalid",
                    "component": "redis_ball_bus",
                    "instance_id": self._instance_id,
                    "error_type": type(exc).__name__,
                },
            )
            return
        await self._catch_up(match_id)

    async def _subscribe(self) -> None:
        logged_failure = False
        while not self._stop.is_set():
            pubsub: PubSub | None = None
            try:
                pubsub = self._redis.pubsub()
                await pubsub.subscribe(self._channel)
                self._connected.set()
                logger.info(
                    "Redis ball Pub/Sub connected.",
                    extra={
                        "event": "redis_pubsub_connected",
                        "component": "redis_ball_bus",
                        "instance_id": self._instance_id,
                        "recovered": logged_failure,
                    },
                )
                logged_failure = False
                while not self._stop.is_set():
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=self._reconcile_interval,
                    )
                    if message is not None:
                        try:
                            await self._handle_message(message.get("data"))
                        except SQLAlchemyError:
                            logger.exception(
                                "Database lookup for a Redis ball event failed.",
                                extra={
                                    "event": "redis_ball_message_reconciliation_failed",
                                    "component": "redis_ball_bus",
                                    "instance_id": self._instance_id,
                                },
                            )
            except RedisError as exc:
                self._connected.clear()
                if not logged_failure:
                    logger.warning(
                        "Redis ball Pub/Sub connection failed; database reconciliation remains active.",
                        extra={
                            "event": "redis_pubsub_disconnected",
                            "component": "redis_ball_bus",
                            "instance_id": self._instance_id,
                            "error_type": type(exc).__name__,
                        },
                    )
                    logged_failure = True
            finally:
                if pubsub is not None:
                    try:
                        await pubsub.aclose()
                    except RedisError:
                        logger.warning(
                            "Redis Pub/Sub connection cleanup failed.",
                            extra={
                                "event": "redis_pubsub_cleanup_failed",
                                "component": "redis_ball_bus",
                                "instance_id": self._instance_id,
                            },
                        )
            if not self._stop.is_set():
                await self._wait_or_stop(self._reconnect_interval)

    async def _reconcile(self) -> None:
        while not self._stop.is_set():
            try:
                await self._catch_up()
            except SQLAlchemyError:
                logger.exception(
                    "Database reconciliation for Redis ball fan-out failed.",
                    extra={
                        "event": "redis_ball_reconciliation_failed",
                        "component": "redis_ball_bus",
                        "instance_id": self._instance_id,
                    },
                )
            await self._wait_or_stop(self._reconcile_interval)

    async def _wait_or_stop(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except TimeoutError:
            pass
