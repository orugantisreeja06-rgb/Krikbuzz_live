"""Generate delivery-only commentary with a factual local fallback."""

import asyncio
import json
import logging
import re
from collections import OrderedDict
from threading import Lock
from time import monotonic
from weakref import WeakKeyDictionary

from groq import APIError, AsyncGroq

from app.ai.groq_requests import (
    GroqQuotaExceededError,
    GroqRequestPriority,
    GroqRequestQueueFullError,
    execute_groq_request,
)
from app.ai.prompts import COMMENTARY_PROMPT
from app.config import settings
from app.models.ball import Ball
from app.schemas.ball import BallResponse

logger = logging.getLogger(__name__)
_missing_key_logged = False
COMMENTARY_CACHE_SIZE = 128


class _CommentaryState:
    def __init__(self) -> None:
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._last_request_at: float | None = None

    def get(self, key: str) -> str | None:
        result = self._cache.get(key)
        if result is not None:
            self._cache.move_to_end(key)
        return result

    def reserve_request(self, interval_seconds: float) -> bool:
        now = monotonic()
        if (
            self._last_request_at is not None
            and now - self._last_request_at < interval_seconds
        ):
            return False
        self._last_request_at = now
        return True

    def store(self, key: str, commentary: str) -> None:
        self._cache[key] = commentary
        self._cache.move_to_end(key)
        if len(self._cache) > COMMENTARY_CACHE_SIZE:
            self._cache.popitem(last=False)


_commentary_states: WeakKeyDictionary[
    asyncio.AbstractEventLoop, _CommentaryState
] = WeakKeyDictionary()
_commentary_states_lock = Lock()


def _get_commentary_state() -> _CommentaryState:
    loop = asyncio.get_running_loop()
    with _commentary_states_lock:
        state = _commentary_states.get(loop)
        if state is None:
            state = _CommentaryState()
            _commentary_states[loop] = state
        return state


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
    if not settings.groq_commentary_enabled:
        return fallback_commentary(ball)

    if not settings.groq_api_key.strip():
        if not _missing_key_logged:
            logger.warning(
                "GROQ_API_KEY is missing; using factual delivery commentary fallback."
            )
            _missing_key_logged = True
        return fallback_commentary(ball)

    state = _get_commentary_state()
    cache_key = json.dumps(_delivery_facts(ball), sort_keys=True, ensure_ascii=False)
    cached = state.get(cache_key)
    if cached is not None:
        return cached
    if not state.reserve_request(settings.groq_commentary_interval_seconds):
        return fallback_commentary(ball)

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
                        {"role": "system", "content": COMMENTARY_PROMPT},
                        {
                            "role": "user",
                            "content": (
                                "Delivery facts: "
                                + json.dumps(_delivery_facts(ball), ensure_ascii=False)
                            ),
                        },
                    ],
                    temperature=0.2,
                ),
                priority=GroqRequestPriority.COMMENTARY,
            )
    except (
        APIError,
        TimeoutError,
        GroqQuotaExceededError,
        GroqRequestQueueFullError,
    ) as exc:
        logger.warning(
            "Groq commentary unavailable (%s); using factual fallback.",
            type(exc).__name__,
        )
        return fallback_commentary(ball)

    text = response.choices[0].message.content if response.choices else None
    if not isinstance(text, str):
        logger.warning("Groq returned no commentary; using factual fallback.")
        return fallback_commentary(ball)
    line = _validated_line(text, ball)
    if line is None:
        logger.warning("Groq commentary failed validation; using factual fallback.")
        return fallback_commentary(ball)
    state.store(cache_key, line)
    return line
