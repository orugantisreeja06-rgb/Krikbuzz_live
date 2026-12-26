"""Continuously append demo deliveries without blocking ASGI request handling."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from random import Random
from time import monotonic

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.schemas.ball import BallResponse
from app.services.match_service import append_demo_delivery

logger = logging.getLogger(__name__)


class BallSimulator:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        interval_seconds: float = 2.5,
        rng: Random | None = None,
        on_ball: Callable[[BallResponse], Awaitable[None]] | None = None,
        before_delivery: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        if interval_seconds <= 0 or interval_seconds > 3:
            raise ValueError("The demo delivery interval must be in (0, 3] seconds.")
        self._session_factory = session_factory
        self._interval_seconds = interval_seconds
        self._rng = rng or Random()
        self._on_ball = on_ball
        self._before_delivery = before_delivery
        self._stop_requested = False
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> asyncio.Task[None]:
        if not self.is_running:
            self._stop_requested = False
            self._task = asyncio.create_task(
                self.run(), name="krikbuzz-demo-ball-simulator"
            )
        task = self._task
        if task is None:
            raise RuntimeError("Simulator task failed to initialize.")
        return task

    def stop(self) -> None:
        self._stop_requested = True

    async def shutdown(self) -> None:
        self.stop()
        if self._task is not None:
            await self._task

    def simulate_once(self) -> BallResponse:
        return append_demo_delivery(self._session_factory, self._rng)

    async def run(self) -> None:
        next_delivery = monotonic()
        while not self._stop_requested:
            if (
                self._before_delivery is not None
                and not await self._before_delivery()
            ):
                self.stop()
                break
            try:
                ball = await asyncio.to_thread(self.simulate_once)
            except SQLAlchemyError:
                logger.exception("Could not persist the next demo delivery.")
                await asyncio.sleep(self._interval_seconds)
                next_delivery = monotonic() + self._interval_seconds
                continue

            if self._on_ball is not None:
                await self._on_ball(ball)
            next_delivery += self._interval_seconds
            await asyncio.sleep(max(0.0, next_delivery - monotonic()))
