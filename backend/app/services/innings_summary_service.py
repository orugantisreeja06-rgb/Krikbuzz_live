"""Generate and persist one grounded summary for each completed innings."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.ai.innings_summary import (
    InsufficientSummaryFactsError,
    SummaryGenerationError,
    SummaryMatchContext,
    generate_innings_highlights,
)
from app.models.ball import Ball
from app.models.innings_summary import InningsSummary
from app.models.match import Match
from app.schemas.ball import BallResponse
from app.schemas.innings_summary import InningsSummaryResponse
from app.services.match_service import DEMO_MATCH_ID, ensure_demo_match
from app.simulator.match_state import innings_is_complete

logger = logging.getLogger(__name__)
SummaryStatus = Literal["available", "unavailable", "error"]
RELEASE_SUMMARY_LEASE_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


def list_innings_summaries(
    db: Session, match_id: str
) -> list[InningsSummaryResponse] | None:
    if match_id == DEMO_MATCH_ID:
        ensure_demo_match(db)
    if db.get(Match, match_id) is None:
        return None
    summaries = db.scalars(
        select(InningsSummary)
        .where(InningsSummary.match_id == match_id)
        .order_by(InningsSummary.innings)
    )
    return [
        InningsSummaryResponse(
            match_id=summary.match_id,
            innings=summary.innings,
            status=summary.status,
            highlights=summary.highlights,
        )
        for summary in summaries
    ]


@dataclass(frozen=True)
class _PreparedSummary:
    match_id: str
    innings: int
    match: SummaryMatchContext
    balls: list[BallResponse]


class InningsSummaryService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        max_concurrent: int = 1,
        redis_client: Redis | None = None,
        redis_lease_key_prefix: str = "krikbuzz:innings-summary:lease",
        redis_lease_ttl_seconds: int = 300,
        redis_retry_interval_seconds: float = 1.0,
    ) -> None:
        self._session_factory = session_factory
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._tasks: set[asyncio.Task[None]] = set()
        self._redis_client = redis_client
        self._redis_lease_key_prefix = redis_lease_key_prefix
        self._redis_lease_ttl_ms = redis_lease_ttl_seconds * 1000
        self._redis_retry_interval = redis_retry_interval_seconds

    def schedule(self, match_id: str, innings: int) -> None:
        self._schedule(match_id, innings)

    async def schedule_existing_completed(self) -> None:
        completed = await asyncio.to_thread(self._find_unreported_completed_innings)
        for match_id, innings in completed:
            self._schedule(match_id, innings, resume_generating=True)

    def _find_unreported_completed_innings(self) -> list[tuple[str, int]]:
        with self._session_factory() as db:
            return [
                (match_id, innings)
                for match_id, innings, wickets, summary_status in db.execute(
                    select(
                        Ball.match_id,
                        Ball.innings,
                        func.sum(Ball.wickets),
                        func.max(InningsSummary.status),
                    )
                    .outerjoin(
                        InningsSummary,
                        (InningsSummary.match_id == Ball.match_id)
                        & (InningsSummary.innings == Ball.innings),
                    )
                    .group_by(Ball.match_id, Ball.innings)
                    .order_by(Ball.match_id, Ball.innings)
                )
                if wickets >= 10 and summary_status in {None, "generating"}
            ]

    def _schedule(
        self, match_id: str, innings: int, *, resume_generating: bool = False
    ) -> None:
        task = asyncio.create_task(
            self._generate_once(match_id, innings, resume_generating)
        )
        self._tasks.add(task)
        task.add_done_callback(self._task_finished)

    async def _generate_once(
        self, match_id: str, innings: int, resume_generating: bool = False
    ) -> None:
        async with self._semaphore:
            if self._redis_client is None:
                await self._generate_claimed(
                    match_id, innings, resume_generating=resume_generating
                )
                return

            key = (
                f"{self._redis_lease_key_prefix}:"
                f"{quote(match_id, safe='')}:{innings}"
            )
            token = uuid4().hex
            failure_logged = False
            while True:
                try:
                    acquired = await self._redis_client.set(
                        key,
                        token,
                        nx=True,
                        px=self._redis_lease_ttl_ms,
                    )
                except RedisError as exc:
                    if not failure_logged:
                        logger.warning(
                            "Redis summary coordination is unavailable; generation is paused.",
                            extra={
                                "event": "redis_summary_lease_unavailable",
                                "component": "innings_summary_service",
                                "match_id": match_id,
                                "innings": innings,
                                "error_type": type(exc).__name__,
                            },
                        )
                        failure_logged = True
                    await asyncio.sleep(self._redis_retry_interval)
                    continue

                if not acquired:
                    await asyncio.sleep(self._redis_retry_interval)
                    continue

                if failure_logged:
                    logger.info(
                        "Redis summary coordination recovered.",
                        extra={
                            "event": "redis_summary_lease_recovered",
                            "component": "innings_summary_service",
                            "match_id": match_id,
                            "innings": innings,
                        },
                    )
                try:
                    await self._generate_claimed(
                        match_id,
                        innings,
                        resume_generating=resume_generating,
                    )
                finally:
                    await self._release_summary_lease(
                        key, token, match_id, innings
                    )
                return

    async def _release_summary_lease(
        self, key: str, token: str, match_id: str, innings: int
    ) -> None:
        if self._redis_client is None:
            return
        try:
            await self._redis_client.eval(
                RELEASE_SUMMARY_LEASE_SCRIPT,
                1,
                key,
                token,
            )
        except RedisError as exc:
            logger.warning(
                "Redis summary lease release failed; the lease will expire.",
                extra={
                    "event": "redis_summary_lease_release_failed",
                    "component": "innings_summary_service",
                    "match_id": match_id,
                    "innings": innings,
                    "error_type": type(exc).__name__,
                },
            )

    async def _generate_claimed(
        self, match_id: str, innings: int, *, resume_generating: bool
    ) -> None:
        prepared = await asyncio.to_thread(
            self._claim_completed_innings,
            match_id,
            innings,
            resume_generating,
        )
        if prepared is None:
            return
        try:
            highlights = await generate_innings_highlights(
                prepared.match, prepared.innings, prepared.balls
            )
        except InsufficientSummaryFactsError:
            status: SummaryStatus = "unavailable"
            highlights = None
        except SummaryGenerationError:
            status = "error"
            highlights = None
        else:
            status = "available"

        try:
            await asyncio.to_thread(
                self._save_result,
                prepared.match_id,
                prepared.innings,
                status,
                highlights,
            )
        except SQLAlchemyError:
            logger.exception(
                "Could not persist innings summary (match_id=%s, innings=%s).",
                prepared.match_id,
                prepared.innings,
            )

    def _claim_completed_innings(
        self,
        match_id: str,
        innings: int,
        resume_generating: bool = False,
    ) -> _PreparedSummary | None:
        with self._session_factory() as db:
            match = db.get(Match, match_id)
            if match is None:
                return None
            rows = list(
                db.scalars(
                    select(Ball)
                    .where(Ball.match_id == match_id, Ball.innings == innings)
                    .order_by(Ball.sequence)
                )
            )
            if not innings_is_complete(rows):
                return None
            existing = db.scalar(
                select(InningsSummary).where(
                    InningsSummary.match_id == match_id,
                    InningsSummary.innings == innings,
                )
            )
            if existing is not None and not (
                resume_generating and existing.status == "generating"
            ):
                return None

            prepared = _PreparedSummary(
                match_id=match_id,
                innings=innings,
                match=SummaryMatchContext(
                    home_team=match.home_team,
                    away_team=match.away_team,
                ),
                balls=[BallResponse.model_validate(ball) for ball in rows],
            )
            if existing is None:
                db.add(
                    InningsSummary(
                        match_id=match_id,
                        innings=innings,
                        status="generating",
                    )
                )
                try:
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    if db.scalar(
                        select(InningsSummary.id).where(
                            InningsSummary.match_id == match_id,
                            InningsSummary.innings == innings,
                        )
                    ) is not None:
                        return None
                    raise
            return prepared

    def _save_result(
        self,
        match_id: str,
        innings: int,
        status: SummaryStatus,
        highlights: list[str] | None,
    ) -> None:
        with self._session_factory() as db:
            summary = db.scalar(
                select(InningsSummary)
                .where(
                    InningsSummary.match_id == match_id,
                    InningsSummary.innings == innings,
                    InningsSummary.status == "generating",
                )
                .with_for_update()
            )
            if summary is None:
                return
            summary.status = status
            summary.highlights = highlights
            db.commit()

    def _task_finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "Background innings summary task failed.",
                exc_info=(type(error), error, error.__traceback__),
            )

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        tasks = tuple(self._tasks)
        if not tasks:
            return
        _, pending = await asyncio.wait(tasks, timeout=timeout_seconds)
        if pending:
            logger.warning(
                "Cancelling %s innings summary task(s) that exceeded shutdown timeout.",
                len(pending),
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
