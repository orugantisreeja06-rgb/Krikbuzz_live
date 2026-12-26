"""Delivery-only commentary and hallucination-resistant match answers."""

import asyncio
from datetime import datetime, timezone
from random import Random
from time import monotonic
from types import SimpleNamespace

import httpx
import pytest
from groq import APIConnectionError
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.ai.commentary as commentary_module
import app.services.commentary_service as commentary_service_module
from app.ai.commentary import fallback_commentary, generate_commentary
from app.config import settings
from app.models.ball import Ball
from app.models.match import Match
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


def _install_groq_commentary(
    monkeypatch: pytest.MonkeyPatch,
    create_response,
) -> None:
    class FakeCompletions:
        async def create(self, **request):
            return await create_response(**request)

    class FakeClient:
        def __init__(self, *, api_key: str, timeout: float, max_retries: int) -> None:
            assert api_key == "test-only-key"
            assert timeout == 10.0
            assert max_retries == 0
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return False

    monkeypatch.setattr(commentary_module, "AsyncGroq", FakeClient)
    monkeypatch.setattr(settings, "groq_api_key", "  test-only-key  ")
    monkeypatch.setattr(settings, "groq_commentary_enabled", True)


@pytest.mark.asyncio
async def test_commentary_is_deterministic_without_optional_groq_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "groq_commentary_enabled", False)

    def unexpected_client(**_kwargs):
        raise AssertionError("disabled commentary must not construct a Groq client")

    monkeypatch.setattr(commentary_module, "AsyncGroq", unexpected_client)

    assert await generate_commentary(_ball_response()) == "Batter scores four."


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
async def test_commentary_uses_factual_fallback_when_groq_is_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "groq_commentary_enabled", True)
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(commentary_module, "_missing_key_logged", True)
    assert await generate_commentary(_ball_response()) == "Batter scores four."


@pytest.mark.asyncio
async def test_groq_commentary_uses_configured_model_and_only_ball_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "groq_model", "test-commentary-model")

    async def create_response(**request):
        assert request["model"] == "test-commentary-model"
        assert "score" not in request["messages"][1]["content"].lower()
        assert '"runs_off_bat": 4' in request["messages"][1]["content"]
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Batter scores four.")
                )
            ]
        )

    _install_groq_commentary(monkeypatch, create_response)
    assert await generate_commentary(_ball_response()) == "Batter scores four."


@pytest.mark.asyncio
async def test_optional_commentary_is_interval_limited_and_caches_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def create_response(**_request):
        nonlocal calls
        calls += 1
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Batter scores four.")
                )
            ]
        )

    _install_groq_commentary(monkeypatch, create_response)
    monkeypatch.setattr(settings, "groq_commentary_interval_seconds", 60)

    assert await generate_commentary(_ball_response()) == "Batter scores four."
    assert await generate_commentary(_ball_response()) == "Batter scores four."
    assert await generate_commentary(_ball_response(sequence=2, runs=1)) == (
        "Batter adds 1 run off the bat."
    )
    assert calls == 1


@pytest.mark.asyncio
async def test_groq_commentary_falls_back_on_provider_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = httpx.Request(
        "POST", "https://api.groq.com/openai/v1/chat/completions"
    )

    async def create_response(**_request):
        raise APIConnectionError(message="private provider detail", request=request)

    _install_groq_commentary(monkeypatch, create_response)
    assert await generate_commentary(_ball_response()) == "Batter scores four."


@pytest.mark.asyncio
async def test_groq_commentary_falls_back_when_output_is_not_delivery_factual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def create_response(**_request):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="The score is now 100.")
                )
            ]
        )

    _install_groq_commentary(monkeypatch, create_response)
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
    current_innings = client.post(
        "/api/matches/demo/ask",
        json={"question": "Which innings is in progress?"},
    )
    overs_and_rate = client.post(
        "/api/matches/demo/ask",
        json={"question": "What are the current overs and run rate?"},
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
    winning_team = client.post(
        "/api/matches/demo/ask",
        json={"question": "Which team will win this match?"},
    )
    missing_match = client.post(
        "/api/matches/missing/ask", json={"question": "What is the score?"}
    )

    assert score.json() == {
        "answer": "Innings 1: 11 runs for 1 wicket in 0.3 overs; run rate 22.00.",
        "available": True,
    }
    assert current_innings.json() == {
        "answer": "Innings 1 is currently in progress.",
        "available": True,
    }
    assert overs_and_rate.json() == {
        "answer": "Innings 1: 0.3 overs; run rate 22.00.",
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
    for unsupported in (last_over.json(), winner.json(), winning_team.json()):
        assert unsupported == {
            "answer": "That information is unavailable in the stored match data.",
            "available": False,
        }
    assert missing_match.status_code == 404


def test_ask_match_uses_stored_team_names(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        match = db.get(Match, "demo")
        assert match is not None
        match.home_team = "Northern Lights CC"
        match.away_team = "Coastal United"
        db.commit()

    response = client.post(
        "/api/matches/demo/ask",
        json={"question": "Which teams are playing in this match?"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": "The teams playing are Northern Lights CC and Coastal United.",
        "available": True,
    }


def test_ask_match_does_not_invent_missing_team_names(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        match = db.get(Match, "demo")
        assert match is not None
        match.home_team = ""
        match.away_team = "Coastal United"
        db.commit()

    response = client.post(
        "/api/matches/demo/ask",
        json={"question": "Which teams are playing?"},
    )

    assert response.json() == {
        "answer": "That information is unavailable in the stored match data.",
        "available": False,
    }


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
