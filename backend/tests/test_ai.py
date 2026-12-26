"""Delivery-only commentary and hallucination-resistant match answers."""

import asyncio
from datetime import datetime, timezone
from random import Random
from time import monotonic
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.ai.commentary as commentary_module
import app.services.commentary_service as commentary_service_module
from app.ai.commentary import fallback_commentary, generate_commentary
from app.config import settings
from app.models.ball import Ball
from app.schemas.ball import BallResponse
from app.services.commentary_service import CommentaryService
from app.services.match_service import append_demo_delivery


def _ball(
    sequence: int,
    *,
    runs: int = 0,
    extras: int = 0,
    wickets: int = 0,
    delivery_type: str = "normal",
    is_legal: bool = True,
) -> Ball:
    return Ball(
        match_id="demo",
        sequence=sequence,
        innings=1,
        over_number=1,
        ball_number=sequence,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=runs,
        extras=extras,
        wickets=wickets,
        delivery_type=delivery_type,
        is_legal=is_legal,
    )


def _ball_response(sequence: int = 1, runs: int = 4) -> BallResponse:
    return BallResponse(
        sequence=sequence,
        innings=1,
        over_number=1,
        ball_number=sequence,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=runs,
        extras=0,
        total_runs=runs,
        wickets=0,
        delivery_type="normal",
        is_legal=True,
        commentary=None,
        created_at=datetime.now(timezone.utc),
    )


def test_commentary_fallback_uses_only_delivery_facts() -> None:
    assert fallback_commentary(_ball(1, runs=4)) == "Batter scores four."
    assert fallback_commentary(_ball(4, runs=1)) == (
        "Batter adds 1 run off the bat."
    )
    assert fallback_commentary(
        _ball(2, extras=1, delivery_type="wide", is_legal=False)
    ) == "Wide delivery adds 1 extra run."
    assert fallback_commentary(_ball(3, wickets=1)) == (
        "A wicket falls; the delivery adds 0 runs."
    )


@pytest.mark.asyncio
async def test_commentary_uses_factual_fallback_when_gemini_is_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(commentary_module, "_missing_key_logged", True)
    assert await generate_commentary(_ball_response()) == "Batter scores four."


@pytest.mark.asyncio
async def test_gemini_commentary_receives_only_ball_data_and_validates_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeModels:
        async def generate_content(self, **request):
            assert "score" not in request["contents"].lower()
            assert '"runs_off_bat": 4' in request["contents"]
            return SimpleNamespace(text="Batter scores four.")

    class FakeAio:
        def __init__(self) -> None:
            self.models = FakeModels()

        async def aclose(self) -> None:
            return None

    class FakeClient:
        def __init__(self, *, api_key: str) -> None:
            assert api_key == "test-only-key"
            self.aio = FakeAio()

    monkeypatch.setattr(settings, "gemini_api_key", "test-only-key")
    monkeypatch.setattr(commentary_module.genai, "Client", FakeClient)
    assert await generate_commentary(_ball_response()) == "Batter scores four."


@pytest.mark.asyncio
async def test_commentary_is_scheduled_without_blocking_and_persisted(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ball = append_demo_delivery(session_factory, Random(1))
    published = []

    async def slow_commentary(_ball: BallResponse) -> str:
        await asyncio.sleep(0.3)
        return "A factual delivery line."

    async def publish(match_id: str, event) -> None:
        published.append((match_id, event))

    monkeypatch.setattr(
        commentary_service_module, "generate_commentary", slow_commentary
    )
    service = CommentaryService(session_factory, publish)
    started = monotonic()
    service.schedule("demo", ball)
    assert monotonic() - started < 0.1

    with session_factory() as db:
        stored = db.scalar(select(Ball).where(Ball.sequence == ball.sequence))
        assert stored is not None
        assert stored.commentary is None

    await service.shutdown(timeout_seconds=2)
    with session_factory() as db:
        stored = db.scalar(select(Ball).where(Ball.sequence == ball.sequence))
    assert stored is not None
    assert stored.commentary == "A factual delivery line."
    assert published[0][0] == "demo"
    assert published[0][1].sequence == ball.sequence


def test_ask_match_answers_from_database_and_declines_unsupported_questions(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        db.add_all(
            [
                _ball(1, runs=4),
                _ball(2, extras=1, delivery_type="wide", is_legal=False),
                _ball(3, wickets=1),
                _ball(4, runs=6),
            ]
        )
        db.commit()

    score = client.post(
        "/api/matches/demo/ask", json={"question": "What is the current score?"}
    )
    fours = client.post(
        "/api/matches/demo/ask", json={"question": "How many fours so far?"}
    )
    boundaries = client.post(
        "/api/matches/demo/ask",
        json={"question": "How many boundaries so far?"},
    )
    last_ball = client.post(
        "/api/matches/demo/ask", json={"question": "What happened on the latest ball?"}
    )
    last_over = client.post(
        "/api/matches/demo/ask", json={"question": "How many runs in the last over?"}
    )
    winner = client.post(
        "/api/matches/demo/ask", json={"question": "Who will win this match?"}
    )
    missing_match = client.post(
        "/api/matches/missing/ask", json={"question": "What is the score?"}
    )

    assert score.json() == {
        "answer": "Innings 1: 11 runs for 1 wicket in 0.3 overs; run rate 22.00.",
        "available": True,
    }
    assert fours.json() == {
        "answer": "Innings 1 has 1 four.",
        "available": True,
    }
    assert boundaries.json() == {
        "answer": "Innings 1 has 2 boundaries (fours and sixes).",
        "available": True,
    }
    assert last_ball.json()["available"] is True
    assert "6 runs" in last_ball.json()["answer"]
    for unsupported in (last_over.json(), winner.json()):
        assert unsupported == {
            "answer": "That information is unavailable in the stored match data.",
            "available": False,
        }
    assert missing_match.status_code == 404


def test_ask_match_does_not_invent_a_latest_ball_when_table_is_empty(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/matches/demo/ask",
        json={"question": "What happened on the latest ball?"},
    )
    assert response.json() == {
        "answer": "That information is unavailable in the stored match data.",
        "available": False,
    }
