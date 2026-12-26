"""Demo reset removes match data without deleting users or other matches."""

from random import Random

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.ball import Ball
from app.models.chat import ChatMessage
from app.models.innings_summary import InningsSummary
from app.models.match import Match
from app.models.prediction import Prediction
from app.models.user import User
from app.services.demo_match_reset_service import reset_demo_match
from app.services.match_service import append_demo_delivery


def _ball(match_id: str, sequence: int) -> Ball:
    return Ball(
        match_id=match_id,
        sequence=sequence,
        innings=1,
        over_number=1,
        ball_number=1,
        batter="Batter",
        bowler="Bowler",
        runs_off_bat=0,
        extras=0,
        wickets=0,
        delivery_type="normal",
        is_legal=True,
    )


def test_reset_removes_demo_data_and_preserves_users_and_other_matches(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        db.add_all(
            [
                Match(
                    id="demo",
                    home_team="Stored Home",
                    away_team="Stored Away",
                    status="completed",
                ),
                Match(
                    id="other",
                    home_team="Other Home",
                    away_team="Other Away",
                    status="live",
                ),
                User(
                    email="demo-user@example.com",
                    name="Demo User",
                    password_hash="unchanged",
                    role="fan",
                ),
                User(
                    email="other-user@example.com",
                    name="Other User",
                    password_hash="unchanged",
                    role="fan",
                ),
            ]
        )
        db.flush()
        demo_user = db.scalar(
            select(User).where(User.email == "demo-user@example.com")
        )
        other_user = db.scalar(
            select(User).where(User.email == "other-user@example.com")
        )
        assert demo_user is not None
        assert other_user is not None
        db.add_all(
            [
                _ball("demo", 4369),
                _ball("other", 1),
                Prediction(
                    match_id="demo",
                    user_id=demo_user.id,
                    innings=1,
                    over_number=729,
                    bucket="0-5",
                ),
                Prediction(
                    match_id="other",
                    user_id=other_user.id,
                    innings=1,
                    over_number=1,
                    bucket="0-5",
                ),
                ChatMessage(
                    match_id="demo",
                    user_id=demo_user.id,
                    message="Old demo chat",
                ),
                ChatMessage(
                    match_id="other",
                    user_id=other_user.id,
                    message="Other match chat",
                ),
                InningsSummary(
                    match_id="demo",
                    innings=1,
                    status="available",
                    highlights=["Score.", "Boundary.", "Turning point."],
                ),
                InningsSummary(
                    match_id="other",
                    innings=1,
                    status="available",
                    highlights=["Score.", "Boundary.", "Turning point."],
                ),
            ]
        )
        db.commit()

    result = reset_demo_match(session_factory)

    assert result.match_created is False
    assert result.balls_deleted == 1
    assert result.predictions_deleted == 1
    assert result.chat_messages_deleted == 1
    assert result.innings_summaries_deleted == 1
    with session_factory() as db:
        match = db.get(Match, "demo")
        assert match is not None
        assert (match.home_team, match.away_team, match.status) == (
            "Stored Home",
            "Stored Away",
            "live",
        )
        assert db.scalar(select(func.count()).select_from(User)) == 2
        assert db.scalar(select(func.count()).select_from(Ball)) == 1
        assert db.scalar(select(func.count()).select_from(Prediction)) == 1
        assert db.scalar(select(func.count()).select_from(ChatMessage)) == 1
        assert db.scalar(select(func.count()).select_from(InningsSummary)) == 1

    first_delivery = append_demo_delivery(session_factory, Random(1))
    assert first_delivery.sequence == 1


def test_reset_seeds_demo_match_when_missing(
    session_factory: sessionmaker[Session],
) -> None:
    result = reset_demo_match(session_factory)

    assert result.match_created is True
    assert result.balls_deleted == 0
    assert result.predictions_deleted == 0
    assert result.chat_messages_deleted == 0
    assert result.innings_summaries_deleted == 0
    with session_factory() as db:
        match = db.get(Match, "demo")
        assert match is not None
        assert (match.home_team, match.away_team, match.status) == (
            "Home XI",
            "Away XI",
            "live",
        )
        assert db.scalar(select(func.count()).select_from(User)) == 0
