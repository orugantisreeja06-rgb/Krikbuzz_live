"""Live fan-out, replay, and sequence recovery."""

import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone
from time import monotonic
from typing import Iterable

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import create_access_token, hash_password
from app.models.ball import Ball
from app.models.user import User
from app.schemas.ball import BallResponse
from app.websocket.manager import manager


def _stored_ball(sequence: int) -> Ball:
    return Ball(
        match_id="demo",
        sequence=sequence,
        innings=1,
        over_number=(sequence - 1) // 6 + 1,
        ball_number=(sequence - 1) % 6 + 1,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=sequence % 4,
        extras=0,
        wickets=0,
        delivery_type="normal",
        is_legal=True,
    )


def _ball_event(sequence: int) -> BallResponse:
    return BallResponse(
        sequence=sequence,
        innings=1,
        over_number=(sequence - 1) // 6 + 1,
        ball_number=(sequence - 1) % 6 + 1,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=sequence % 4,
        extras=0,
        total_runs=sequence % 4,
        wickets=0,
        delivery_type="normal",
        is_legal=True,
        commentary=None,
        created_at=datetime.now(timezone.utc),
    )


def _admin_token(session_factory: sessionmaker[Session]) -> str:
    with session_factory() as db:
        admin = User(
            email="ws-admin@example.com",
            name="Admin",
            password_hash=hash_password("test-password"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        return create_access_token(str(admin.id))


class BroadcastStub:
    def __init__(self, events: Iterable[BallResponse]) -> None:
        self.events = list(events)

    def start(self) -> None:
        async def publish() -> None:
            for event in self.events:
                await manager.broadcast_ball("demo", event)

        asyncio.create_task(publish())


def test_websocket_replays_stored_balls_after_cursor(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        db.add_all([_stored_ball(sequence) for sequence in range(1, 4)])
        db.commit()

    with client.websocket_connect("/ws?matchId=demo&since=1") as websocket:
        replay = [websocket.receive_json(), websocket.receive_json()]

    assert [item["type"] for item in replay] == ["ball", "ball"]
    assert [item["data"]["sequence"] for item in replay] == [2, 3]
    assert manager.client_count("demo") == 0


def test_websocket_recovers_delayed_and_out_of_order_broadcasts(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        db.add(_stored_ball(1))
        db.commit()

    token = _admin_token(session_factory)
    client.app.state.demo_simulator = BroadcastStub(
        [_ball_event(3), _ball_event(2), _ball_event(3)]
    )

    with client.websocket_connect("/ws?matchId=demo&since=1") as websocket:
        with session_factory() as db:
            db.add_all([_stored_ball(2), _stored_ball(3)])
            db.commit()
        response = client.post(
            "/api/matches/demo/simulate",
            headers={"Authorization": f"Bearer {token}"},
        )
        replay = [websocket.receive_json(), websocket.receive_json()]

    assert response.status_code == 200
    assert [item["data"]["sequence"] for item in replay] == [2, 3]


def test_websocket_fanout_reaches_50_clients_within_one_second(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    token = _admin_token(session_factory)
    client.app.state.demo_simulator = BroadcastStub([_ball_event(1)])

    with ExitStack() as stack:
        clients = [
            stack.enter_context(
                client.websocket_connect("/ws?matchId=demo&since=0")
            )
            for _ in range(50)
        ]
        assert manager.client_count("demo") == 50
        started = monotonic()
        response = client.post(
            "/api/matches/demo/simulate",
            headers={"Authorization": f"Bearer {token}"},
        )
        events = [websocket.receive_json() for websocket in clients]
        elapsed = monotonic() - started

    assert response.status_code == 200
    assert elapsed < 1.0
    assert len(events) == 50
    assert all(event["type"] == "ball" for event in events)
    assert all(event["data"]["sequence"] == 1 for event in events)
    assert manager.client_count("demo") == 0


def test_unknown_match_websocket_is_rejected(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws?matchId=missing&since=0"):
            pass
    assert error.value.code == 1008
