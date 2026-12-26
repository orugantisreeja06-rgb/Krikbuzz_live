"""Per-match WebSocket subscriptions and non-blocking ball fan-out."""

import asyncio
from dataclasses import dataclass, field

from app.schemas.ball import BallResponse
from app.schemas.chat import ChatMessageResponse
from app.schemas.commentary import CommentaryResponse

MatchEvent = BallResponse | ChatMessageResponse | CommentaryResponse


@dataclass(eq=False)
class MatchConnection:
    match_id: str
    queue: asyncio.Queue[MatchEvent] = field(default_factory=asyncio.Queue)


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[MatchConnection]] = {}

    def connect(self, match_id: str) -> MatchConnection:
        connection = MatchConnection(match_id)
        self._connections.setdefault(match_id, set()).add(connection)
        return connection

    def disconnect(self, connection: MatchConnection) -> None:
        clients = self._connections.get(connection.match_id)
        if clients is None:
            return
        clients.discard(connection)
        if not clients:
            del self._connections[connection.match_id]

    async def broadcast_ball(self, match_id: str, ball: BallResponse) -> None:
        for connection in tuple(self._connections.get(match_id, ())):
            connection.queue.put_nowait(ball)

    async def broadcast_chat(
        self, match_id: str, message: ChatMessageResponse
    ) -> None:
        for connection in tuple(self._connections.get(match_id, ())):
            connection.queue.put_nowait(message)

    async def broadcast_commentary(
        self, match_id: str, commentary: CommentaryResponse
    ) -> None:
        for connection in tuple(self._connections.get(match_id, ())):
            connection.queue.put_nowait(commentary)

    def client_count(self, match_id: str) -> int:
        return len(self._connections.get(match_id, ()))


manager = ConnectionManager()
