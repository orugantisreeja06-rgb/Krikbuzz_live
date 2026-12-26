"""Generate delivery-only commentary with a factual local fallback."""

import json
import logging
import re

import httpx
from google import genai
from google.genai import types

from app.ai.prompts import COMMENTARY_PROMPT
from app.config import settings
from app.models.ball import Ball
from app.schemas.ball import BallResponse

logger = logging.getLogger(__name__)
_missing_key_logged = False


def fallback_commentary(ball: Ball | BallResponse) -> str:
    if ball.wickets:
        run_word = "run" if ball.total_runs == 1 else "runs"
        return f"A wicket falls; the delivery adds {ball.total_runs} {run_word}."
    if ball.delivery_type == "wide":
        run_word = "run" if ball.extras == 1 else "runs"
        return f"Wide delivery adds {ball.extras} extra {run_word}."
    if ball.delivery_type == "no_ball":
        run_word = "run" if ball.total_runs == 1 else "runs"
        extra_word = "run" if ball.extras == 1 else "runs"
        return (
            f"No-ball; {ball.total_runs} {run_word} added, including "
            f"{ball.extras} extra {extra_word}."
        )
    if ball.delivery_type in {"bye", "leg_bye"}:
        run_word = "run" if ball.extras == 1 else "runs"
        return f"{ball.extras} {ball.delivery_type.replace('_', ' ')} {run_word} added."
    if ball.runs_off_bat == 0:
        return f"Dot ball to {ball.batter}."
    if ball.runs_off_bat == 4:
        return f"{ball.batter} scores four."
    if ball.runs_off_bat == 6:
        return f"{ball.batter} scores six."
    run_word = "run" if ball.runs_off_bat == 1 else "runs"
    return f"{ball.batter} adds {ball.runs_off_bat} {run_word} off the bat."


def _delivery_facts(ball: Ball | BallResponse) -> dict[str, int | str | bool]:
    return {
        "over_number": ball.over_number,
        "ball_number": ball.ball_number,
        "batter": ball.batter,
        "bowler": ball.bowler,
        "runs_off_bat": ball.runs_off_bat,
        "extras": ball.extras,
        "total_runs": ball.total_runs,
        "wickets": ball.wickets,
        "delivery_type": ball.delivery_type,
        "is_legal": ball.is_legal,
    }


def _validated_line(text: str, ball: Ball | BallResponse) -> str | None:
    line = " ".join(text.split()).strip()
    if not line or len(line) > 240:
        return None
    forbidden_context = re.search(
        r"\b(score|run rate|target|chase|previous|last over|innings total)\b",
        line,
        flags=re.IGNORECASE,
    )
    if forbidden_context:
        return None
    allowed_numbers = {
        str(value)
        for value in (
            ball.over_number,
            ball.ball_number,
            ball.runs_off_bat,
            ball.extras,
            ball.total_runs,
            ball.wickets,
        )
    }
    if any(number not in allowed_numbers for number in re.findall(r"\d+", line)):
        return None
    return line


async def generate_commentary(ball: Ball | BallResponse) -> str:
    global _missing_key_logged
    if not settings.gemini_api_key:
        if not _missing_key_logged:
            logger.warning(
                "GEMINI_API_KEY is missing; using factual delivery commentary fallback."
            )
            _missing_key_logged = True
        return fallback_commentary(ball)

    client = genai.Client(api_key=settings.gemini_api_key)
    try:
        response = await client.aio.models.generate_content(
            model=settings.gemini_model,
            contents=(
                COMMENTARY_PROMPT
                + "\nDelivery facts: "
                + json.dumps(_delivery_facts(ball), ensure_ascii=False)
            ),
            config=types.GenerateContentConfig(temperature=0.2),
        )
    except (genai.errors.APIError, httpx.HTTPError) as exc:
        logger.warning(
            "Gemini commentary unavailable (%s); using factual fallback.",
            type(exc).__name__,
        )
        return fallback_commentary(ball)
    finally:
        await client.aio.aclose()

    if response.text is None:
        logger.warning("Gemini returned no commentary; using factual fallback.")
        return fallback_commentary(ball)
    line = _validated_line(response.text, ball)
    if line is None:
        logger.warning("Gemini commentary failed validation; using factual fallback.")
        return fallback_commentary(ball)
    return line
