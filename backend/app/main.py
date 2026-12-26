"""ASGI entrypoint and lifecycle-managed demo simulator."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app.ai.groq_requests import configure_groq_redis_client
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
from app.services.innings_summary_service import InningsSummaryService
from app.simulator.ball_simulator import BallSimulator
from app.simulator.redis_leadership import RedisSimulatorLeadership
from app.websocket.connection import router as websocket_router
from app.websocket.manager import manager
from app.websocket.redis_bus import RedisBallBus
from app.websocket.redis_chat_bus import RedisChatBus


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    simulator: BallSimulator | None = None
    redis_client: Redis | None = None
    ball_bus: RedisBallBus | None = None
    chat_bus: RedisChatBus | None = None
    leadership: RedisSimulatorLeadership | None = None
    commentary_service = CommentaryService(
        get_session_factory(), manager.broadcast_commentary
    )
    if settings.environment.lower() != "test":
        if settings.redis_url.strip():
            redis_client = Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
                health_check_interval=30,
            )
    configure_groq_redis_client(redis_client)
    innings_summary_service = InningsSummaryService(
        get_session_factory(),
        redis_client=redis_client,
        redis_lease_key_prefix=settings.redis_innings_summary_lease_key,
        redis_lease_ttl_seconds=(
            settings.redis_innings_summary_lease_ttl_seconds
        ),
        redis_retry_interval_seconds=settings.redis_reconnect_interval_seconds,
    )
    if settings.environment.lower() != "test":
        await innings_summary_service.schedule_existing_completed()

        if redis_client is not None:
            ball_bus = RedisBallBus(
                redis_client,
                get_session_factory(),
                manager,
                settings.redis_ball_channel,
                settings.redis_reconcile_interval_seconds,
                settings.redis_reconnect_interval_seconds,
            )
            await ball_bus.start()
            chat_bus = RedisChatBus(
                redis_client,
                manager,
                settings.redis_chat_channel,
                settings.redis_reconnect_interval_seconds,
            )
            await chat_bus.start()
            try:
                await chat_bus.wait_until_connected(timeout_seconds=5.0)
            except TimeoutError:
                pass

        async def on_ball(ball: BallResponse) -> None:
            if ball_bus is None:
                await manager.broadcast_ball("demo", ball)
            else:
                await ball_bus.publish_ball("demo", ball)
            if ball.wickets:
                innings_summary_service.schedule("demo", ball.innings)
            commentary_service.schedule("demo", ball)

        if redis_client is None:
            simulator = BallSimulator(get_session_factory(), on_ball=on_ball)
            simulator.start()
        else:
            async def before_delivery() -> bool:
                return leadership is not None and await leadership.before_delivery()

            simulator = BallSimulator(
                get_session_factory(),
                on_ball=on_ball,
                before_delivery=before_delivery,
            )
            leadership = RedisSimulatorLeadership(
                redis_client,
                simulator,
                settings.redis_simulator_lease_key,
                settings.redis_simulator_lease_ttl_seconds,
                settings.redis_simulator_renew_interval_seconds,
                settings.redis_reconnect_interval_seconds,
            )
            leadership.start()
    application.state.demo_simulator = simulator
    application.state.simulation_controller = leadership
    application.state.redis_ball_bus = ball_bus
    application.state.redis_chat_bus = chat_bus
    application.state.commentary_service = commentary_service
    application.state.innings_summary_service = innings_summary_service
    try:
        yield
    finally:
        if leadership is not None:
            await leadership.shutdown()
        elif simulator is not None:
            await simulator.shutdown()
        await commentary_service.shutdown()
        await innings_summary_service.shutdown()
        if chat_bus is not None:
            await chat_bus.shutdown()
        if ball_bus is not None:
            await ball_bus.shutdown()
        configure_groq_redis_client(None)
        if redis_client is not None:
            await redis_client.aclose()


app = FastAPI(title="Krikbuzz Live", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Krikbuzz-Offline", "X-Krikbuzz-Cached-At"],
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
