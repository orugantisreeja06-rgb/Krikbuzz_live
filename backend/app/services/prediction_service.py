"""Prediction acceptance, over locks, and completion scoring."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ball import Ball
from app.models.match import Match
from app.models.prediction import Prediction
from app.schemas.prediction import PredictionBucket, PredictionRequest

BUCKETS: tuple[PredictionBucket, ...] = ("0-5", "6-10", "11+")


class MatchNotFoundError(Exception):
    pass


class OverStartedError(Exception):
    pass


class DuplicatePredictionError(Exception):
    pass


def bucket_for_runs(runs: int) -> PredictionBucket:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def points_for_prediction(predicted: str, actual_runs: int) -> int:
    actual = bucket_for_runs(actual_runs)
    distance = abs(BUCKETS.index(predicted) - BUCKETS.index(actual))
    if distance == 0:
        return 10
    if distance == 1:
        return 3
    return 0


def create_prediction(
    db: Session,
    match_id: str,
    user_id: int,
    request: PredictionRequest,
) -> Prediction:
    match = db.scalar(
        select(Match).where(Match.id == match_id).with_for_update()
    )
    if match is None:
        raise MatchNotFoundError

    started = db.scalar(
        select(Ball.id)
        .where(
            Ball.match_id == match_id,
            Ball.innings == request.innings,
            Ball.over_number == request.over,
        )
        .limit(1)
    )
    if started is not None:
        raise OverStartedError

    prediction = Prediction(
        match_id=match_id,
        user_id=user_id,
        innings=request.innings,
        over_number=request.over,
        bucket=request.bucket,
    )
    db.add(prediction)
    try:
        db.flush()
        db.commit()
        db.refresh(prediction)
    except IntegrityError as exc:
        db.rollback()
        constraint_name = getattr(
            getattr(exc.orig, "diag", None), "constraint_name", None
        )
        if (
            constraint_name != "uq_predictions_user_over"
            and "UNIQUE constraint failed: predictions.match_id" not in str(exc.orig)
        ):
            raise
        raise DuplicatePredictionError from exc
    return prediction


def lock_predictions_for_over(
    db: Session, match_id: str, innings: int, over_number: int
) -> None:
    db.execute(
        update(Prediction)
        .where(
            Prediction.match_id == match_id,
            Prediction.innings == innings,
            Prediction.over_number == over_number,
            Prediction.locked.is_(False),
        )
        .values(locked=True)
    )


def score_completed_over(
    db: Session, match_id: str, innings: int, over_number: int
) -> None:
    runs = db.scalar(
        select(func.coalesce(func.sum(Ball.runs_off_bat + Ball.extras), 0)).where(
            Ball.match_id == match_id,
            Ball.innings == innings,
            Ball.over_number == over_number,
        )
    )
    total_runs = int(runs or 0)
    predictions = db.scalars(
        select(Prediction).where(
            Prediction.match_id == match_id,
            Prediction.innings == innings,
            Prediction.over_number == over_number,
        )
    )
    for prediction in predictions:
        prediction.locked = True
        prediction.score = points_for_prediction(prediction.bucket, total_runs)
