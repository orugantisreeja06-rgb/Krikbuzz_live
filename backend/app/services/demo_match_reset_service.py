"""Reset demo-match data while preserving user accounts and the match record."""

from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.ball import Ball
from app.models.chat import ChatMessage
from app.models.innings_summary import InningsSummary
from app.models.match import Match
from app.models.prediction import Prediction
from app.services.match_service import DEMO_MATCH_ID


@dataclass(frozen=True)
class DemoMatchResetResult:
    match_created: bool
    balls_deleted: int
    predictions_deleted: int
    chat_messages_deleted: int
    innings_summaries_deleted: int


def reset_demo_match(
    session_factory: sessionmaker[Session],
) -> DemoMatchResetResult:
    with session_factory.begin() as db:
        match = db.scalar(
            select(Match)
            .where(Match.id == DEMO_MATCH_ID)
            .with_for_update()
        )
        match_created = match is None
        if match is None:
            match = Match(
                id=DEMO_MATCH_ID,
                home_team="Home XI",
                away_team="Away XI",
                status="live",
            )
            db.add(match)
            db.flush()
        else:
            match.status = "live"

        balls_deleted = _delete_match_rows(db, Ball)
        predictions_deleted = _delete_match_rows(db, Prediction)
        chat_messages_deleted = _delete_match_rows(db, ChatMessage)
        innings_summaries_deleted = _delete_match_rows(db, InningsSummary)

    return DemoMatchResetResult(
        match_created=match_created,
        balls_deleted=balls_deleted,
        predictions_deleted=predictions_deleted,
        chat_messages_deleted=chat_messages_deleted,
        innings_summaries_deleted=innings_summaries_deleted,
    )


def _delete_match_rows(
    db: Session,
    model: (
        type[Ball]
        | type[Prediction]
        | type[ChatMessage]
        | type[InningsSummary]
    ),
) -> int:
    match_filter = model.match_id == DEMO_MATCH_ID
    count = db.scalar(
        select(func.count()).select_from(model).where(match_filter)
    )
    db.execute(delete(model).where(match_filter))
    return int(count or 0)
