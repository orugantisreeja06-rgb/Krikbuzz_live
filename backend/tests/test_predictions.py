"""Prediction validation, locking, scoring, and persisted leaderboard."""

from random import Random

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.ball import Ball
from app.models.prediction import Prediction
from app.services.match_service import append_demo_delivery
from app.services.prediction_service import (
    bucket_for_runs,
    points_for_prediction,
    score_completed_over,
)


def _fan_token(client: TestClient, email: str, name: str) -> str:
    response = client.post(
        "/api/auth/signup",
        json={"email": email, "name": name, "password": "test-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_fan_can_pick_each_supported_bucket_before_over(
    client: TestClient,
) -> None:
    token = _fan_token(client, "picker@example.com", "Picker")

    results = [
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": over, "bucket": bucket},
            headers=_headers(token),
        )
        for over, bucket in enumerate(("0-5", "6-10", "11+"), start=1)
    ]

    assert [result.status_code for result in results] == [201, 201, 201]
    assert [result.json()["bucket"] for result in results] == ["0-5", "6-10", "11+"]
    assert all(result.json()["locked"] is False for result in results)


def test_predictions_require_auth_and_reject_unsupported_bucket(
    client: TestClient,
) -> None:
    payload = {"innings": 1, "over": 1, "bucket": "5-10"}
    assert client.post("/api/matches/demo/predictions", json=payload).status_code == 401

    token = _fan_token(client, "bucket@example.com", "Bucket")
    response = client.post(
        "/api/matches/demo/predictions",
        json=payload,
        headers=_headers(token),
    )
    assert response.status_code == 422


def test_prediction_rejects_started_over_and_duplicate_pick(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    first_token = _fan_token(client, "first@example.com", "First")
    second_token = _fan_token(client, "second@example.com", "Second")
    client.get("/api/matches")

    payload = {"innings": 1, "over": 1, "bucket": "0-5"}
    accepted = client.post(
        "/api/matches/demo/predictions", json=payload, headers=_headers(first_token)
    )
    duplicate = client.post(
        "/api/matches/demo/predictions", json=payload, headers=_headers(first_token)
    )
    assert accepted.status_code == 201
    assert duplicate.status_code == 409

    with session_factory() as db:
        db.add(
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
            )
        )
        db.commit()

    locked = client.post(
        "/api/matches/demo/predictions",
        json=payload,
        headers=_headers(second_token),
    )
    assert locked.status_code == 409


def test_simulator_locks_predictions_when_over_starts(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    token = _fan_token(client, "lock@example.com", "Lock")
    client.get("/api/matches")
    created = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "6-10"},
        headers=_headers(token),
    )
    assert created.status_code == 201

    append_demo_delivery(session_factory, Random(0))

    with session_factory() as db:
        prediction = db.scalar(select(Prediction))
    assert prediction is not None
    assert prediction.locked is True


def test_completed_over_scores_correct_and_adjacent_picks(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    tokens = [
        _fan_token(client, f"{name.lower().replace(' ', '.')}@example.com", name)
        for name in ("Exact", "Adjacent Low", "Adjacent High")
    ]
    client.get("/api/matches")
    for token, bucket in zip(tokens, ("6-10", "0-5", "11+"), strict=True):
        response = client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": bucket},
            headers=_headers(token),
        )
        assert response.status_code == 201

    with session_factory() as db:
        db.add_all(
            [
                Ball(
                    match_id="demo",
                    sequence=sequence,
                    innings=1,
                    over_number=1,
                    ball_number=sequence,
                    batter="Batter",
                    bowler="Bowler",
                    runs_off_bat=runs,
                    extras=0,
                    wickets=0,
                    delivery_type="normal",
                    is_legal=True,
                )
                for sequence, runs in enumerate((1, 2, 3, 1, 1, 2), start=1)
            ]
        )
        db.commit()
        score_completed_over(db, "demo", 1, 1)
        db.commit()

    leaderboard = client.get("/api/matches/demo/leaderboard")
    assert leaderboard.status_code == 200
    assert leaderboard.json() == [
        {"user_id": 1, "name": "Exact", "points": 10},
        {"user_id": 3, "name": "Adjacent High", "points": 3},
        {"user_id": 2, "name": "Adjacent Low", "points": 3},
    ]


def test_bucket_boundaries_and_non_adjacent_score() -> None:
    assert bucket_for_runs(5) == "0-5"
    assert bucket_for_runs(6) == "6-10"
    assert bucket_for_runs(10) == "6-10"
    assert bucket_for_runs(11) == "11+"
    assert points_for_prediction("11+", 5) == 0


def test_demo_leaderboard_is_empty_until_picks_are_scored(
    client: TestClient,
) -> None:
    assert client.get("/api/matches/demo/leaderboard").json() == []
    assert client.get("/api/matches/missing/leaderboard").status_code == 404
