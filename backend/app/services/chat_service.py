"""Persist accepted match chat and enforce a per-user rolling limit."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.chat import ChatMessage
from app.models.match import Match
from app.models.user import User
from app.schemas.chat import ChatMessageResponse

RATE_LIMIT_COUNT = 5
RATE_LIMIT_WINDOW = timedelta(seconds=10)


class MatchNotFoundError(Exception):
    pass


class ChatRateLimitError(Exception):
    pass


def create_chat_message(
    db: Session, match_id: str, user_id: int, message: str
) -> ChatMessageResponse:
    user = db.scalar(
        select(User).where(User.id == user_id).with_for_update()
    )
    if user is None:
        raise LookupError("Authenticated user no longer exists.")
    if db.get(Match, match_id) is None:
        raise MatchNotFoundError

    now = datetime.now(timezone.utc)
    recent_count = db.scalar(
        select(func.count())
        .select_from(ChatMessage)
        .where(
            ChatMessage.user_id == user_id,
            ChatMessage.created_at > now - RATE_LIMIT_WINDOW,
        )
    )
    if int(recent_count or 0) >= RATE_LIMIT_COUNT:
        raise ChatRateLimitError

    row = ChatMessage(
        match_id=match_id,
        user_id=user_id,
        message=message,
        created_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ChatMessageResponse(
        id=row.id,
        match_id=row.match_id,
        user_id=row.user_id,
        name=user.name,
        message=row.message,
        created_at=row.created_at,
    )
