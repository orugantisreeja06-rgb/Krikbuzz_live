"""Moderated fan chat posting."""

from fastapi import APIRouter, HTTPException, Request, status

from app.ai.moderation import ModerationUnavailableError, moderate_message
from app.core.dependencies import CurrentUser, DbSession
from app.models.match import Match
from app.schemas.chat import ChatMessageResponse, ChatRequest
from app.services.chat_service import (
    ChatRateLimitError,
    MatchNotFoundError,
    create_chat_message,
)
from app.services.match_service import DEMO_MATCH_ID, ensure_demo_match
from app.websocket.manager import manager

router = APIRouter(prefix="/api/matches", tags=["chat"])


@router.post(
    "/{match_id}/chat",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_chat_message(
    match_id: str,
    request: ChatRequest,
    db: DbSession,
    current_user: CurrentUser,
    http_request: Request,
) -> ChatMessageResponse:
    if current_user.role != "fan":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only fans can post match chat.",
        )
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    if db.get(Match, match_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )

    user_id = current_user.id
    db.rollback()
    try:
        abusive = await moderate_message(request.message)
    except ModerationUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Chat moderation is temporarily unavailable.",
        ) from None
    if abusive:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Message was blocked by chat moderation.",
        )

    try:
        saved = create_chat_message(db, match_id, user_id, request.message)
    except MatchNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from None
    except ChatRateLimitError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You may post at most five messages per ten seconds.",
        ) from None

    chat_bus = getattr(http_request.app.state, "redis_chat_bus", None)
    if chat_bus is None:
        await manager.broadcast_chat(match_id, saved)
    else:
        await chat_bus.publish_chat(saved)
    return saved
