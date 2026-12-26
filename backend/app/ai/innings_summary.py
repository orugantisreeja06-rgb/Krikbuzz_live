"""Select completed-innings highlights from server-computed persisted facts."""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass

from groq import APIError, AsyncGroq

from app.ai.groq_requests import (
    GroqQuotaExceededError,
    GroqRequestPriority,
    GroqRequestQueueFullError,
    execute_groq_request,
)
from app.config import settings
from app.models.ball import Ball
from app.services.score_service import score_from_totals

logger = logging.getLogger(__name__)


class InsufficientSummaryFactsError(Exception):
    pass


class SummaryGenerationError(Exception):
    pass


@dataclass(frozen=True)
class HighlightFact:
    id: str
    text: str


@dataclass(frozen=True)
class SummaryMatchContext:
    home_team: str
    away_team: str


def build_highlight_facts(
    innings: int, balls: Sequence[Ball]
) -> list[HighlightFact]:
    rows = sorted(
        (ball for ball in balls if ball.innings == innings),
        key=lambda ball: ball.sequence,
    )
    if not rows:
        raise InsufficientSummaryFactsError(
            "No persisted deliveries exist for this innings."
        )

    runs = sum(ball.total_runs for ball in rows)
    wickets = sum(ball.wickets for ball in rows)
    legal_balls = sum(ball.is_legal for ball in rows)
    score = score_from_totals(innings, runs, wickets, legal_balls)
    fours = sum(ball.runs_off_bat == 4 for ball in rows)
    sixes = sum(ball.runs_off_bat == 6 for ball in rows)

    facts = [
        HighlightFact(
            id="innings_score",
            text=(
                f"Innings {innings} finished with {score.runs} runs for "
                f"{score.wickets} wickets after {score.overs} overs; "
                f"run rate {score.run_rate:.2f}."
            ),
        ),
        HighlightFact(
            id="boundaries",
            text=f"Recorded {fours} fours and {sixes} sixes.",
        ),
    ]

    notable_deliveries = [
        ball
        for ball in rows
        if ball.wickets > 0
        or ball.runs_off_bat in {4, 6}
        or ball.total_runs >= 4
    ]
    notable_deliveries.sort(
        key=lambda ball: (
            ball.wickets > 0,
            ball.wickets,
            ball.total_runs,
            ball.sequence,
        ),
        reverse=True,
    )
    for ball in notable_deliveries[:40]:
        if ball.wickets:
            wicket_event = (
                "1 wicket was recorded"
                if ball.wickets == 1
                else f"{ball.wickets} wickets were recorded"
            )
            run_word = "run" if ball.total_runs == 1 else "runs"
            text = (
                f"{wicket_event} on delivery "
                f"{ball.over_number}.{ball.ball_number} (sequence {ball.sequence}); "
                f"the delivery added {ball.total_runs} total {run_word}."
            )
        elif ball.runs_off_bat in {4, 6}:
            boundary = "four" if ball.runs_off_bat == 4 else "six"
            batter = ball.batter.strip()
            if batter:
                text = (
                    f"The recorded batter, {batter}, hit a {boundary} on "
                    f"delivery {ball.over_number}."
                    f"{ball.ball_number} (sequence {ball.sequence})."
                )
            else:
                text = (
                    f"A {boundary} was recorded on delivery "
                    f"{ball.over_number}.{ball.ball_number} "
                    f"(sequence {ball.sequence})."
                )
        else:
            text = (
                f"Delivery {ball.over_number}.{ball.ball_number} "
                f"(sequence {ball.sequence}) added {ball.total_runs} total "
                f"runs, including {ball.runs_off_bat} off the bat and "
                f"{ball.extras} extras."
            )
        facts.append(HighlightFact(id=f"delivery_{ball.sequence}", text=text))

    if len(facts) < 3:
        raise InsufficientSummaryFactsError(
            "Fewer than three supported innings highlights are available."
        )
    return facts


async def generate_innings_highlights(
    match: SummaryMatchContext,
    innings: int,
    balls: Sequence[Ball],
) -> list[str]:
    facts = build_highlight_facts(innings, balls)
    if not settings.groq_api_key.strip():
        raise SummaryGenerationError("Groq is not configured.")

    fact_by_id = {fact.id: fact for fact in facts}
    context = {
        "match": {
            "home_team": match.home_team.strip() or None,
            "away_team": match.away_team.strip() or None,
            "batting_team_association_recorded": False,
        },
        "innings": innings,
        "available_highlights": [
            {"id": fact.id, "fact": fact.text} for fact in facts
        ],
    }
    try:
        async with AsyncGroq(
            api_key=settings.groq_api_key.strip(),
            timeout=10.0,
            max_retries=0,
        ) as client:
            response = await execute_groq_request(
                lambda: client.chat.completions.create(
                    model=settings.groq_model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Select the three most important highlights from "
                                "the supplied persisted match facts. Return only a "
                                "JSON object with highlight_ids containing exactly "
                                "three distinct IDs copied from available_highlights, "
                                "including innings_score, boundaries, and one "
                                "delivery_* turning point. "
                                "Do not write or paraphrase highlight text, invent "
                                "facts, or associate an innings with a team."
                            ),
                        },
                        {
                            "role": "user",
                            "content": json.dumps(context, ensure_ascii=False),
                        },
                    ],
                    response_format={"type": "json_object"},
                    temperature=0,
                ),
                priority=GroqRequestPriority.INNINGS_SUMMARY,
            )
    except (
        APIError,
        TimeoutError,
        GroqQuotaExceededError,
        GroqRequestQueueFullError,
    ) as exc:
        logger.warning(
            "Groq innings summary failed (error_type=%s, provider_status=%s).",
            type(exc).__name__,
            getattr(exc, "status_code", None),
        )
        raise SummaryGenerationError("Groq summary generation failed.") from exc

    content = response.choices[0].message.content if response.choices else None
    if not isinstance(content, str):
        raise SummaryGenerationError("Groq returned no summary selection.")
    try:
        result = json.loads(content)
    except json.JSONDecodeError as exc:
        raise SummaryGenerationError(
            "Groq returned an invalid summary selection."
        ) from exc
    ids = result.get("highlight_ids") if isinstance(result, dict) else None
    if (
        not isinstance(ids, list)
        or len(ids) != 3
        or any(not isinstance(item, str) for item in ids)
        or len(set(ids)) != 3
        or any(item not in fact_by_id for item in ids)
        or not {"innings_score", "boundaries"}.issubset(ids)
        or not any(item.startswith("delivery_") for item in ids)
    ):
        logger.warning("Groq returned an invalid innings highlight selection.")
        raise SummaryGenerationError("Groq returned an invalid summary selection.")
    return [fact_by_id[item].text for item in ids]
