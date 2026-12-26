"""Persist AI commentary independently from the ball feed."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.ai.commentary import generate_commentary
from app.models.ball import Ball
from app.schemas.ball import BallResponse
from app.schemas.commentary import CommentaryResponse

logger = logging.getLogger(__name__)
CommentaryPublisher = Callable[[str, CommentaryResponse], Awaitable[None]]


class CommentaryService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        publish: CommentaryPublisher,
        max_concurrent: int = 4,
    ) -> None:
        self._session_factory = session_factory
        self._publish = publish
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._tasks: set[asyncio.Task[None]] = set()

    def schedule(self, match_id: str, ball: BallResponse) -> None:
        task = asyncio.create_task(self._generate_and_save(match_id, ball))
        self._tasks.add(task)
        task.add_done_callback(self._task_finished)

    async def _generate_and_save(self, match_id: str, ball: BallResponse) -> None:
        async with self._semaphore:
            commentary = await generate_commentary(ball)

        for attempt in range(3):
            try:
                saved = await asyncio.to_thread(
                    self._save, match_id, ball.sequence, commentary
                )
            except SQLAlchemyError:
                if attempt == 2:
                    logger.exception(
                        "Could not persist commentary for ball sequence %s.",
                        ball.sequence,
                    )
                    return
                await asyncio.sleep(0.2 * (attempt + 1))
                continue
            if saved is None:
                logger.error(
                    "Ball sequence %s was missing when saving commentary.",
                    ball.sequence,
                )
                return
            await self._publish(match_id, saved)
            return

    def _save(
        self, match_id: str, sequence: int, commentary: str
    ) -> CommentaryResponse | None:
        with self._session_factory() as db:
            ball = db.scalar(
                select(Ball)
                .where(Ball.match_id == match_id, Ball.sequence == sequence)
                .with_for_update()
            )
            if ball is None:
                return None
            ball.commentary = commentary
            db.commit()
            return CommentaryResponse(sequence=sequence, commentary=commentary)

    def _task_finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "Background commentary task failed.",
                exc_info=(type(error), error, error.__traceback__),
            )

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        tasks = tuple(self._tasks)
        if not tasks:
            return
        _, pending = await asyncio.wait(tasks, timeout=timeout_seconds)
        if pending:
            logger.warning(
                "Cancelling %s commentary task(s) that exceeded shutdown timeout.",
                len(pending),
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
