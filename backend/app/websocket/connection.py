"""WebSocket endpoint at /ws?matchId=<id>&since=<seq>."""

import asyncio
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import DbSession
from app.models.ball import Ball
from app.models.match import Match
from app.schemas.ball import BallResponse
from app.schemas.chat import ChatMessageResponse
from app.schemas.commentary import CommentaryResponse
from app.services.match_service import (
    DEMO_MATCH_ID,
    ensure_demo_match,
    get_match_balls,
)
from app.websocket.manager import MatchConnection, MatchEvent, manager

router = APIRouter(tags=["websocket"])
SEQUENCE_RECOVERY_TIMEOUT_SECONDS = 1.0


async def _send_event(websocket: WebSocket, event: MatchEvent) -> None:
    if isinstance(event, BallResponse):
        event_type = "ball"
    elif isinstance(event, ChatMessageResponse):
        event_type = "chat"
    else:
        event_type = "commentary"
    await websocket.send_json(
        {
            "type": event_type,
            "data": event.model_dump(mode="json"),
        }
    )


async def _send_in_order(
    websocket: WebSocket,
    db: Session,
    connection: MatchConnection,
    match_id: str,
    since: int,
) -> None:
    latest_sequence = db.scalar(
        select(func.max(Ball.sequence)).where(Ball.match_id == match_id)
    ) or 0
    replay_from = min(since, latest_sequence)
    replay = get_match_balls(db, match_id, replay_from)
    if replay is None:
        return

    last_sent = replay_from
    for ball in replay:
        if ball.sequence <= last_sent:
            continue
        await _send_event(websocket, ball)
        last_sent = ball.sequence

    while True:
        incoming = await connection.queue.get()
        if isinstance(incoming, (ChatMessageResponse, CommentaryResponse)):
            await _send_event(websocket, incoming)
            continue
        if incoming.sequence <= last_sent:
            continue

        pending = {incoming.sequence: incoming}
        gap_started_at = monotonic()
        while pending:
            next_sequence = last_sent + 1
            next_ball = pending.pop(next_sequence, None)
            if next_ball is not None:
                await _send_event(websocket, next_ball)
                last_sent = next_sequence
                continue

            if min(pending) <= last_sent:
                pending = {
                    sequence: ball
                    for sequence, ball in pending.items()
                    if sequence > last_sent
                }
                if not pending:
                    break

            recovered = get_match_balls(db, match_id, last_sent)
            if recovered is None:
                return
            for ball in recovered:
                if ball.sequence > last_sent:
                    pending[ball.sequence] = ball
            if last_sent + 1 in pending:
                continue

            remaining = SEQUENCE_RECOVERY_TIMEOUT_SECONDS - (
                monotonic() - gap_started_at
            )
            if remaining <= 0:
                await websocket.close(code=1011, reason="Could not recover ball sequence.")
                return
            try:
                delayed = await asyncio.wait_for(
                    connection.queue.get(), timeout=min(0.1, remaining)
                )
            except TimeoutError:
                continue
            if isinstance(delayed, (ChatMessageResponse, CommentaryResponse)):
                await _send_event(websocket, delayed)
            elif delayed.sequence > last_sent:
                pending[delayed.sequence] = delayed


@router.websocket("/ws")
async def match_socket(
    websocket: WebSocket,
    db: DbSession,
    match_id: Annotated[str, Query(alias="matchId")],
    since: Annotated[int, Query(ge=0)] = 0,
) -> None:
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    if db.get(Match, match_id) is None:
        await websocket.close(code=1008, reason="Match not found.")
        return

    await websocket.accept()
    connection = manager.connect(match_id)
    try:
        await _send_in_order(websocket, db, connection, match_id, since)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(connection)
