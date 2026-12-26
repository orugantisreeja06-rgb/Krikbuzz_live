"""Match list, live scoreboard, and persisted ball history."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import DbSession, get_current_user
from app.schemas.ball import BallResponse
from app.schemas.innings_summary import InningsSummaryResponse
from app.schemas.match import MatchResponse
from app.services.innings_summary_service import list_innings_summaries
from app.services.match_service import get_match_balls, list_matches

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("", response_model=list[MatchResponse])
def get_matches(db: DbSession) -> list[MatchResponse]:
    return list_matches(db)


@router.get("/{match_id}/balls", response_model=list[BallResponse])
def get_balls(
    match_id: str,
    db: DbSession,
    since: Annotated[int, Query(ge=0)] = 0,
) -> list[BallResponse]:
    balls = get_match_balls(db, match_id, since)
    if balls is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )
    return balls


@router.get(
    "/{match_id}/innings-summaries",
    response_model=list[InningsSummaryResponse],
    dependencies=[Depends(get_current_user)],
)
def get_innings_summaries(
    match_id: str,
    db: DbSession,
) -> list[InningsSummaryResponse]:
    summaries = list_innings_summaries(db, match_id)
    if summaries is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )
    return summaries
