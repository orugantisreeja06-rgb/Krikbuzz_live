"""Calculate leaderboard totals from persisted prediction scores."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.match import Match
from app.models.prediction import Prediction
from app.models.user import User
from app.schemas.prediction import LeaderboardEntry
from app.services.match_service import DEMO_MATCH_ID, ensure_demo_match


def get_leaderboard(
    db: Session, match_id: str
) -> list[LeaderboardEntry] | None:
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    if db.get(Match, match_id) is None:
        return None

    rows = db.execute(
        select(
            User.id,
            User.name,
            func.coalesce(func.sum(Prediction.score), 0).label("points"),
        )
        .join(Prediction, Prediction.user_id == User.id)
        .where(Prediction.match_id == match_id)
        .group_by(User.id, User.name)
        .order_by(func.coalesce(func.sum(Prediction.score), 0).desc(), User.name, User.id)
    )
    return [
        LeaderboardEntry(user_id=user_id, name=name, points=int(points))
        for user_id, name, points in rows
    ]
