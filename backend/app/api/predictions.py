"""Fan prediction creation."""

from fastapi import APIRouter, HTTPException, status

from app.core.dependencies import CurrentUser, DbSession
from app.schemas.prediction import PredictionRequest, PredictionResponse
from app.services.match_service import DEMO_MATCH_ID, ensure_demo_match
from app.services.prediction_service import (
    DuplicatePredictionError,
    MatchNotFoundError,
    OverStartedError,
    create_prediction,
)

router = APIRouter(prefix="/api/matches", tags=["predictions"])


@router.post(
    "/{match_id}/predictions",
    response_model=PredictionResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_prediction(
    match_id: str,
    request: PredictionRequest,
    db: DbSession,
    current_user: CurrentUser,
) -> PredictionResponse:
    if current_user.role != "fan":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only fans can submit predictions.",
        )
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    try:
        prediction = create_prediction(db, match_id, current_user.id, request)
    except MatchNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from None
    except OverStartedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Predictions are locked because this over has started.",
        ) from None
    except DuplicatePredictionError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A prediction already exists for this over.",
        ) from None

    return PredictionResponse(
        id=prediction.id,
        match_id=prediction.match_id,
        innings=prediction.innings,
        over=prediction.over_number,
        bucket=prediction.bucket,
        locked=prediction.locked,
        score=prediction.score,
    )
