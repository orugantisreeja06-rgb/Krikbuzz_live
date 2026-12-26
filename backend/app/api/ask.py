"""Database-grounded Ask the Match endpoint."""

from fastapi import APIRouter, HTTPException, status

from app.ai.match_assistant import answer_match_question
from app.core.dependencies import DbSession
from app.schemas.ask import AskRequest, AskResponse

router = APIRouter(prefix="/api/matches", tags=["ask"])


@router.post("/{match_id}/ask", response_model=AskResponse)
def ask_match(
    match_id: str, request: AskRequest, db: DbSession
) -> AskResponse:
    response = answer_match_question(db, match_id, request.question)
    if response is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )
    return response
