"""Persisted prediction leaderboard."""

from fastapi import APIRouter, HTTPException, status

from app.core.dependencies import DbSession
from app.schemas.prediction import LeaderboardEntry
from app.services.leaderboard_service import get_leaderboard

router = APIRouter(prefix="/api/matches", tags=["leaderboard"])


@router.get("/{match_id}/leaderboard", response_model=list[LeaderboardEntry])
def match_leaderboard(
    match_id: str, db: DbSession
) -> list[LeaderboardEntry]:
    leaderboard = get_leaderboard(db, match_id)
    if leaderboard is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )
    return leaderboard
