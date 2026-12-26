"""Persistent match reads and atomic demo delivery insertion."""

from random import Random

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.ball import Ball
from app.models.match import Match
from app.schemas.ball import BallResponse
from app.schemas.match import MatchResponse, ScoreResponse
from app.services.prediction_service import (
    lock_predictions_for_over,
    score_completed_over,
)
from app.services.score_service import Score, score_from_totals
from app.simulator.match_state import (
    MatchState,
    innings_is_complete,
    make_demo_delivery,
)

DEMO_MATCH_ID = "demo"


def ensure_demo_match(db: Session) -> Match:
    match = db.get(Match, DEMO_MATCH_ID)
    if match is not None:
        return match

    match = Match(
        id=DEMO_MATCH_ID,
        home_team="Home XI",
        away_team="Away XI",
        status="live",
    )
    db.add(match)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(
            getattr(exc.orig, "diag", None), "constraint_name", None
        )
        if (
            constraint_name != "matches_pkey"
            and "UNIQUE constraint failed: matches.id" not in str(exc.orig)
        ):
            raise
        match = db.get(Match, DEMO_MATCH_ID)
        if match is None:
            raise
    else:
        db.refresh(match)
    return match


def list_matches(db: Session) -> list[MatchResponse]:
    ensure_demo_match(db)
    matches = list(db.scalars(select(Match).order_by(Match.created_at, Match.id)))
    results: list[MatchResponse] = []
    for match in matches:
        score = get_match_score(db, match.id)
        if score is None:
            raise LookupError(f"Match {match.id} disappeared during score lookup.")
        results.append(
            MatchResponse(
                id=match.id,
                home_team=match.home_team,
                away_team=match.away_team,
                status=match.status,
                score=ScoreResponse(
                    innings=score.innings,
                    runs=score.runs,
                    wickets=score.wickets,
                    legal_balls=score.legal_balls,
                    overs=score.overs,
                    run_rate=score.run_rate,
                ),
            )
        )
    return results


def get_match_score(db: Session, match_id: str) -> Score | None:
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    if db.get(Match, match_id) is None:
        return None

    innings = db.scalar(
        select(func.max(Ball.innings)).where(Ball.match_id == match_id)
    ) or 1
    runs, wickets, legal_balls = db.execute(
        select(
            func.coalesce(func.sum(Ball.runs_off_bat + Ball.extras), 0),
            func.coalesce(func.sum(Ball.wickets), 0),
            func.coalesce(func.sum(case((Ball.is_legal.is_(True), 1), else_=0)), 0),
        ).where(Ball.match_id == match_id, Ball.innings == innings)
    ).one()
    return score_from_totals(innings, int(runs), int(wickets), int(legal_balls))


def get_match_balls(
    db: Session, match_id: str, since: int
) -> list[BallResponse] | None:
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    if db.get(Match, match_id) is None:
        return None
    rows = db.scalars(
        select(Ball)
        .where(Ball.match_id == match_id, Ball.sequence > since)
        .order_by(Ball.sequence)
    )
    return [BallResponse.model_validate(row) for row in rows]


def append_demo_delivery(
    session_factory: sessionmaker[Session], rng: Random
) -> BallResponse:
    with session_factory() as db:
        ensure_demo_match(db)
        db.scalar(
            select(Match)
            .where(Match.id == DEMO_MATCH_ID)
            .with_for_update()
        )
        latest = db.scalar(
            select(Ball)
            .where(Ball.match_id == DEMO_MATCH_ID)
            .order_by(Ball.sequence.desc())
            .limit(1)
        )
        sequence = latest.sequence + 1 if latest is not None else 1
        current_innings_balls = list(db.scalars(
            select(Ball)
            .where(
                Ball.match_id == DEMO_MATCH_ID,
                Ball.innings == (latest.innings if latest is not None else 1),
            )
            .order_by(Ball.sequence)
        ))
        if innings_is_complete(current_innings_balls):
            state = MatchState(innings=current_innings_balls[-1].innings + 1)
        else:
            state = MatchState.from_balls(current_innings_balls)
        ball = make_demo_delivery(sequence, state, rng)
        if state.ball_number == 1:
            lock_predictions_for_over(
                db, DEMO_MATCH_ID, state.innings, state.over_number
            )
        db.add(ball)
        db.flush()
        if ball.is_legal and ball.ball_number == 6:
            score_completed_over(
                db, DEMO_MATCH_ID, ball.innings, ball.over_number
            )
        db.commit()
        db.refresh(ball)
        return BallResponse.model_validate(ball)
