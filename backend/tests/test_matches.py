"""Match listing, persisted balls, and the continuous demo simulator."""

import asyncio
import time
from random import Random
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.config import settings
from app.main import app
from app.models.ball import Ball
from app.services.match_service import append_demo_delivery
from app.simulator.ball_simulator import BallSimulator


def test_match_list_includes_persisted_demo_score(client: TestClient) -> None:
    matches = client.get("/api/matches")

    assert matches.status_code == 200
    assert matches.json() == [
        {
            "id": "demo",
            "home_team": "Home XI",
            "away_team": "Away XI",
            "status": "live",
            "score": {
                "innings": 1,
                "runs": 0,
                "wickets": 0,
                "legal_balls": 0,
                "overs": "0.0",
                "run_rate": 0.0,
            },
        }
    ]


def test_match_list_score_aggregates_persisted_innings(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        db.add_all(
            [
                Ball(
                    match_id="demo",
                    sequence=1,
                    innings=1,
                    over_number=1,
                    ball_number=1,
                    batter="Batter",
                    bowler="Bowler",
                    runs_off_bat=1,
                    extras=0,
                    wickets=0,
                    delivery_type="normal",
                    is_legal=True,
                ),
                Ball(
                    match_id="demo",
                    sequence=2,
                    innings=1,
                    over_number=1,
                    ball_number=2,
                    batter="Batter",
                    bowler="Bowler",
                    runs_off_bat=0,
                    extras=1,
                    wickets=0,
                    delivery_type="wide",
                    is_legal=False,
                ),
                Ball(
                    match_id="demo",
                    sequence=3,
                    innings=1,
                    over_number=1,
                    ball_number=2,
                    batter="Batter",
                    bowler="Bowler",
                    runs_off_bat=4,
                    extras=0,
                    wickets=1,
                    delivery_type="normal",
                    is_legal=True,
                ),
            ]
        )
        db.commit()

    score = client.get("/api/matches").json()[0]["score"]
    assert score == {
        "innings": 1,
        "runs": 6,
        "wickets": 1,
        "legal_balls": 2,
        "overs": "0.2",
        "run_rate": 18.0,
    }


def test_ball_history_is_ordered_and_respects_since(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    append_demo_delivery(session_factory, Random(1))
    append_demo_delivery(session_factory, Random(2))

    all_balls = client.get("/api/matches/demo/balls")
    replay = client.get("/api/matches/demo/balls?since=1")
    missing = client.get("/api/matches/unknown/balls")

    assert all_balls.status_code == 200
    assert [ball["sequence"] for ball in all_balls.json()] == [1, 2]
    assert [ball["sequence"] for ball in replay.json()] == [2]
    assert missing.status_code == 404


def test_demo_simulator_starts_next_innings_after_ten_wickets(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        db.add_all(
            [
                Ball(
                    match_id="demo",
                    sequence=sequence,
                    innings=1,
                    over_number=(sequence - 1) // 6 + 1,
                    ball_number=(sequence - 1) % 6 + 1,
                    batter="Batter",
                    bowler="Bowler",
                    wickets=1,
                )
                for sequence in range(1, 11)
            ]
        )
        db.commit()

    next_ball = append_demo_delivery(session_factory, Random(1))

    assert next_ball.sequence == 11
    assert next_ball.innings == 2
    assert next_ball.over_number == 1
    assert next_ball.ball_number == 1


def test_ball_query_rejects_negative_sequence(client: TestClient) -> None:
    assert client.get("/api/matches/demo/balls?since=-1").status_code == 422


@pytest.mark.asyncio
async def test_demo_simulator_keeps_generating_deliveries_within_three_seconds(
    session_factory: sessionmaker[Session],
) -> None:
    simulator = BallSimulator(session_factory, rng=Random(7))
    task = simulator.start()
    try:
        await asyncio.sleep(3.1)
    finally:
        simulator.stop()
        await task

    with session_factory() as db:
        count = db.scalar(select(func.count()).select_from(Ball))
    assert cast(int, count) >= 2


@pytest.mark.asyncio
async def test_demo_simulator_pauses_when_leadership_check_fails(
    session_factory: sessionmaker[Session],
) -> None:
    async def deny_delivery() -> bool:
        return False

    simulator = BallSimulator(
        session_factory,
        rng=Random(7),
        before_delivery=deny_delivery,
    )
    await simulator.start()

    with session_factory() as db:
        count = db.scalar(select(func.count()).select_from(Ball))
    assert count == 0


def test_simulator_refuses_interval_above_three_seconds(
    session_factory: sessionmaker[Session],
) -> None:
    with pytest.raises(ValueError, match=r"\(0, 3\]"):
        BallSimulator(session_factory, interval_seconds=3.01)


def test_application_lifespan_starts_the_demo_simulator(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(main_module, "get_session_factory", lambda: session_factory)

    with TestClient(app):
        deadline = time.monotonic() + 1
        count = 0
        while count == 0 and time.monotonic() < deadline:
            time.sleep(0.05)
            with session_factory() as db:
                count = cast(int, db.scalar(select(func.count()).select_from(Ball)))
        assert count >= 1
    app.state.demo_simulator = None
