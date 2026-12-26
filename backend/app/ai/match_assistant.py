"""Answer supported match questions from stored facts only."""

import re

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.ball import Ball
from app.models.match import Match
from app.schemas.ask import AskResponse
from app.services.match_service import (
    DEMO_MATCH_ID,
    ensure_demo_match,
    get_match_score,
)

UNAVAILABLE_ANSWER = "That information is unavailable in the stored match data."


def _is_over_specific_question(question: str) -> bool:
    return bool(
        re.search(
            r"\b(?:last|previous|in|during|for)\s+(?:the\s+)?over\b|\bover\s+\d+\b",
            question,
        )
    )


def _asks_which_teams(question: str) -> bool:
    return re.search(
        r"\b(?:which|what)\s+teams?\s+(?:(?:are|is)\s+)?"
        r"(?:playing|competing|involved)\b"
        r"|\b(?:which|what)\s+teams?\s+(?:are\s+)?in\s+(?:this|the)\s+match\b"
        r"|\bwho\s+(?:is|are)\s+playing\b",
        question,
    ) is not None


def _team_answer(match: Match, question: str) -> str | None:
    if not _asks_which_teams(question):
        return None

    home_team = match.home_team.strip()
    away_team = match.away_team.strip()
    if not home_team or not away_team:
        return None
    return f"The teams playing are {home_team} and {away_team}."


def _score_answer(db: Session, match_id: str, question: str) -> str | None:
    score = get_match_score(db, match_id)
    if score is None:
        return None
    if question.startswith(("who ", "which ", "when ", "where ")):
        return None
    if "run rate" in question and re.search(r"\bovers?\b", question):
        return (
            f"Innings {score.innings}: {score.overs} overs; "
            f"run rate {score.run_rate:.2f}."
        )
    if "run rate" in question:
        return f"Current run rate: {score.run_rate:.2f}."
    if "legal ball" in question:
        return f"There have been {score.legal_balls} legal balls in innings {score.innings}."
    if "over" in question or "overs" in question:
        return f"Innings {score.innings} is {score.overs} overs."
    if "wicket" in question or "dismiss" in question:
        noun = "wicket" if score.wickets == 1 else "wickets"
        return f"Innings {score.innings} has {score.wickets} {noun}."
    if (
        re.search(r"\bscore\b", question)
        or re.search(r"\btotal runs\b", question)
        or re.search(r"\bhow many runs\b", question)
        or re.search(r"\bruns so far\b", question)
    ):
        noun = "wicket" if score.wickets == 1 else "wickets"
        return (
            f"Innings {score.innings}: {score.runs} runs for {score.wickets} "
            f"{noun} "
            f"in {score.overs} overs; run rate {score.run_rate:.2f}."
        )
    return None


def _last_ball_answer(db: Session, match_id: str) -> str:
    ball = db.scalar(
        select(Ball)
        .where(Ball.match_id == match_id)
        .order_by(Ball.sequence.desc())
        .limit(1)
    )
    if ball is None:
        return UNAVAILABLE_ANSWER
    legality = "legal" if ball.is_legal else "illegal"
    return (
        f"Latest delivery: {ball.batter}, {ball.total_runs} runs "
        f"({ball.runs_off_bat} off the bat and {ball.extras} extras), "
        f"{ball.wickets} wickets; {legality}."
    )


def _boundary_answer(
    db: Session, match_id: str, innings: int, boundary_type: str
) -> str:
    if boundary_type == "four":
        criterion = Ball.runs_off_bat == 4
    elif boundary_type == "six":
        criterion = Ball.runs_off_bat == 6
    else:
        criterion = Ball.runs_off_bat.in_((4, 6))
    count = db.scalar(
        select(
            func.coalesce(
                func.sum(case((criterion, 1), else_=0)),
                0,
            )
        ).where(Ball.match_id == match_id, Ball.innings == innings)
    )
    value = int(count or 0)
    if boundary_type == "four":
        label = "four" if value == 1 else "fours"
        return f"Innings {innings} has {value} {label}."
    if boundary_type == "six":
        label = "six" if value == 1 else "sixes"
        return f"Innings {innings} has {value} {label}."
    label = "boundary" if value == 1 else "boundaries"
    return f"Innings {innings} has {value} {label} (fours and sixes)."


def answer_match_question(
    db: Session, match_id: str, question: str
) -> AskResponse | None:
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    match = db.get(Match, match_id)
    if match is None:
        return None

    normalized = re.sub(r"\s+", " ", question.casefold()).strip()
    if _is_over_specific_question(normalized):
        return AskResponse(answer=UNAVAILABLE_ANSWER, available=False)
    team_answer = _team_answer(match, normalized)
    if team_answer is not None:
        return AskResponse(answer=team_answer, available=True)
    if _asks_which_teams(normalized):
        return AskResponse(answer=UNAVAILABLE_ANSWER, available=False)
    if any(
        phrase in normalized
        for phrase in ("last ball", "latest ball", "last delivery", "latest delivery")
    ):
        answer = _last_ball_answer(db, match_id)
        return AskResponse(
            answer=answer,
            available=answer != UNAVAILABLE_ANSWER,
        )

    innings = get_match_score(db, match_id)
    if innings is None:
        return None
    if re.search(
        r"\b(?:which|what)\s+innings?\b.*"
        r"\b(?:in progress|underway|currently|being played)\b"
        r"|\binnings?\s+(?:currently\s+)?in progress\b",
        normalized,
    ):
        current_innings = db.scalar(
            select(func.max(Ball.innings)).where(Ball.match_id == match_id)
        )
        if current_innings is None:
            return AskResponse(answer=UNAVAILABLE_ANSWER, available=False)
        return AskResponse(
            answer=f"Innings {current_innings} is currently in progress.",
            available=True,
        )
    if re.search(r"\b(?:fours?|boundaries|boundary)\b", normalized):
        boundary_type = (
            "four"
            if re.search(r"\bfours?\b", normalized)
            else "boundary"
        )
        return AskResponse(
            answer=_boundary_answer(
                db, match_id, innings.innings, boundary_type
            ),
            available=True,
        )
    if re.search(r"\b(?:sixes|six)\b", normalized):
        return AskResponse(
            answer=_boundary_answer(db, match_id, innings.innings, "six"),
            available=True,
        )

    answer = _score_answer(db, match_id, normalized)
    if answer is None:
        return AskResponse(answer=UNAVAILABLE_ANSWER, available=False)
    return AskResponse(answer=answer, available=True)
