"""Redis Pub/Sub fan-out for persisted match chat messages."""

import asyncio
import json
import logging
from collections import OrderedDict
from uuid import uuid4

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError

from app.schemas.chat import ChatMessageResponse
from app.websocket.manager import ConnectionManager

logger = logging.getLogger(__name__)
CHAT_DEDUPLICATION_CACHE_SIZE = 10_000


class RedisChatBus:
    def __init__(
        self,
        redis: Redis,
        manager: ConnectionManager,
        channel: str,
        reconnect_interval_seconds: float = 1.0,
    ) -> None:
        self._redis = redis
        self._manager = manager
        self._channel = channel
        self._reconnect_interval = reconnect_interval_seconds
        self._instance_id = uuid4().hex[:12]
        self._seen_ids: OrderedDict[int, None] = OrderedDict()
        self._connected = asyncio.Event()
        self._stop = asyncio.Event()
        self._subscriber_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._subscriber_task is not None:
            return
        self._stop = asyncio.Event()
        self._subscriber_task = asyncio.create_task(
            self._subscribe(),
            name=f"krikbuzz-redis-chat-subscriber-{self._instance_id}",
        )

    async def wait_until_connected(self, timeout_seconds: float = 5.0) -> None:
        await asyncio.wait_for(self._connected.wait(), timeout=timeout_seconds)

    async def publish_chat(self, message: ChatMessageResponse) -> None:
        if not self._remember(message.id):
            return
        payload = json.dumps(
            {
                "type": "chat",
                "match_id": message.match_id,
                "data": message.model_dump(mode="json"),
            },
            separators=(",", ":"),
        )
        try:
            await self._redis.publish(self._channel, payload)
        except RedisError as exc:
            logger.warning(
                "Persisted chat publish failed; local clients will still receive it.",
                extra={
                    "event": "redis_chat_publish_failed",
                    "component": "redis_chat_bus",
                    "instance_id": self._instance_id,
                    "match_id": message.match_id,
                    "message_id": message.id,
                    "error_type": type(exc).__name__,
                },
            )
        await self._manager.broadcast_chat(message.match_id, message)

    async def shutdown(self) -> None:
        self._stop.set()
        if self._subscriber_task is not None:
            self._subscriber_task.cancel()
            await asyncio.gather(self._subscriber_task, return_exceptions=True)
            self._subscriber_task = None
        self._connected.clear()

    def _remember(self, message_id: int) -> bool:
        if message_id in self._seen_ids:
            self._seen_ids.move_to_end(message_id)
            return False
        self._seen_ids[message_id] = None
        if len(self._seen_ids) > CHAT_DEDUPLICATION_CACHE_SIZE:
            self._seen_ids.popitem(last=False)
        return True

    async def _handle_message(self, raw_message: object) -> None:
        try:
            if not isinstance(raw_message, (str, bytes)):
                raise ValueError("Redis chat event data must be text.")
            decoded = (
                raw_message.decode("utf-8")
                if isinstance(raw_message, bytes)
                else raw_message
            )
            envelope = json.loads(decoded)
            if (
                not isinstance(envelope, dict)
                or envelope.get("type") != "chat"
                or not isinstance(envelope.get("match_id"), str)
            ):
                raise ValueError("Redis chat event envelope is invalid.")
            message = ChatMessageResponse.model_validate(envelope.get("data"))
            if message.match_id != envelope["match_id"]:
                raise ValueError("Redis chat event match does not match its payload.")
        except (
            AttributeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
            ValidationError,
        ) as exc:
            logger.warning(
                "Invalid Redis chat event received.",
                extra={
                    "event": "redis_chat_message_invalid",
                    "component": "redis_chat_bus",
                    "instance_id": self._instance_id,
                    "error_type": type(exc).__name__,
                },
            )
            return

        if self._remember(message.id):
            await self._manager.broadcast_chat(message.match_id, message)

    async def _subscribe(self) -> None:
        logged_failure = False
        while not self._stop.is_set():
            pubsub: PubSub | None = None
            try:
                pubsub = self._redis.pubsub()
                await pubsub.subscribe(self._channel)
                self._connected.set()
                logger.info(
                    "Redis chat Pub/Sub connected.",
                    extra={
                        "event": "redis_chat_pubsub_connected",
                        "component": "redis_chat_bus",
                        "instance_id": self._instance_id,
                        "recovered": logged_failure,
                    },
                )
                logged_failure = False
                while not self._stop.is_set():
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=self._reconnect_interval,
                    )
                    if message is not None:
                        await self._handle_message(message.get("data"))
            except RedisError as exc:
                self._connected.clear()
                if not logged_failure:
                    logger.warning(
                        "Redis chat Pub/Sub disconnected.",
                        extra={
                            "event": "redis_chat_pubsub_disconnected",
                            "component": "redis_chat_bus",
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
                            "Redis chat Pub/Sub cleanup failed.",
                            extra={
                                "event": "redis_chat_pubsub_cleanup_failed",
                                "component": "redis_chat_bus",
                                "instance_id": self._instance_id,
                            },
                        )
            if not self._stop.is_set():
                await self._wait_or_stop()

    async def _wait_or_stop(self) -> None:
        try:
            await asyncio.wait_for(
                self._stop.wait(),
                timeout=self._reconnect_interval,
            )
        except TimeoutError:
            pass
