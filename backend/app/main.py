"""ASGI entrypoint and lifecycle-managed demo simulator."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.ask import router as ask_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.api.leaderboard import router as leaderboard_router
from app.api.matches import router as matches_router
from app.api.predictions import router as predictions_router
from app.api.simulation import router as simulation_router
from app.config import settings
from app.database.connection import get_session_factory
from app.schemas.ball import BallResponse
from app.services.commentary_service import CommentaryService
from app.simulator.ball_simulator import BallSimulator
from app.websocket.connection import router as websocket_router
from app.websocket.manager import manager


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    simulator: BallSimulator | None = None
    commentary_service = CommentaryService(
        get_session_factory(), manager.broadcast_commentary
    )
    if settings.environment.lower() != "test":
        async def on_ball(ball: BallResponse) -> None:
            await manager.broadcast_ball("demo", ball)
            commentary_service.schedule("demo", ball)

        simulator = BallSimulator(
            get_session_factory(),
            on_ball=on_ball,
        )
        simulator.start()
    application.state.demo_simulator = simulator
    application.state.commentary_service = commentary_service
    try:
        yield
    finally:
        if simulator is not None:
            await simulator.shutdown()
        await commentary_service.shutdown()


app = FastAPI(title="Krikbuzz Live", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(matches_router)
app.include_router(predictions_router)
app.include_router(leaderboard_router)
app.include_router(chat_router)
app.include_router(ask_router)
app.include_router(simulation_router)
app.include_router(websocket_router)
