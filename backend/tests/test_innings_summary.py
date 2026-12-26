from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import APIConnectionError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.ai.innings_summary as summary_module
import app.services.innings_summary_service as summary_service_module
from app.ai.innings_summary import (
    InsufficientSummaryFactsError,
    SummaryMatchContext,
    SummaryGenerationError,
    build_highlight_facts,
    generate_innings_highlights,
)
from app.config import settings
from app.models.ball import Ball
from app.models.innings_summary import InningsSummary
from app.models.match import Match
from app.schemas.ball import BallResponse
from app.services.innings_summary_service import InningsSummaryService


def _delivery(sequence: int, *, wicket: int = 1) -> Ball:
    return Ball(
        match_id="demo",
        sequence=sequence,
        innings=1,
        over_number=(sequence - 1) // 6 + 1,
        ball_number=(sequence - 1) % 6 + 1,
        batter="Recorded Batter",
        bowler="Recorded Bowler",
        runs_off_bat=4 if sequence == 1 else 0,
        extras=0,
        wickets=wicket,
        delivery_type="normal",
        is_legal=True,
    )


def _add_match_and_deliveries(
    session_factory: sessionmaker[Session], count: int
) -> None:
    with session_factory() as db:
        db.add(
            Match(
                id="demo",
                home_team="Home XI",
                away_team="Away XI",
                status="live",
            )
        )
        db.flush()
        db.add_all([_delivery(sequence) for sequence in range(1, count + 1)])
        db.commit()


def test_innings_summary_endpoint_requires_authentication_and_returns_list(
    client: TestClient,
) -> None:
    assert client.get("/api/matches/demo/innings-summaries").status_code == 401

    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "summary-fan@example.com",
            "name": "Summary Fan",
            "password": "summary-password",
        },
    )
    response = client.get(
        "/api/matches/demo/innings-summaries",
        headers={
            "Authorization": f"Bearer {signup.json()['access_token']}",
        },
    )

    assert response.status_code == 200
    assert response.json() == []


def test_endpoint_returns_available_and_failed_persisted_summaries(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    client.get("/api/matches")
    with session_factory() as db:
        db.add(
            InningsSummary(
                match_id="demo",
                innings=1,
                status="error",
                highlights=None,
            )
        )
        db.add(
            InningsSummary(
                match_id="demo",
                innings=2,
                status="available",
                highlights=["Score fact.", "Boundary fact.", "Turning point."],
            )
        )
        db.commit()
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "summary-error@example.com",
            "name": "Summary Error Fan",
            "password": "summary-password",
        },
    )

    response = client.get(
        "/api/matches/demo/innings-summaries",
        headers={
            "Authorization": f"Bearer {signup.json()['access_token']}",
        },
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "match_id": "demo",
            "innings": 1,
            "status": "error",
            "highlights": None,
        },
        {
            "match_id": "demo",
            "innings": 2,
            "status": "available",
            "highlights": ["Score fact.", "Boundary fact.", "Turning point."],
        },
    ]


@pytest.mark.asyncio
async def test_incomplete_innings_is_not_summarized_and_completed_summary_is_once_and_persisted(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _add_match_and_deliveries(session_factory, 9)
    calls = 0

    async def create_highlights(
        _match: object, _innings: int, _balls: list[BallResponse]
    ) -> list[str]:
        nonlocal calls
        calls += 1
        return ["Score fact.", "Boundary fact.", "Wicket fact."]

    monkeypatch.setattr(
        summary_service_module, "generate_innings_highlights", create_highlights
    )
    service = InningsSummaryService(session_factory)
    service.schedule("demo", 1)
    await service.shutdown()

    with session_factory() as db:
        assert db.scalar(select(InningsSummary.id)) is None
        db.add(_delivery(10))
        db.commit()

    service.schedule("demo", 1)
    service.schedule("demo", 1)
    await service.shutdown()

    with session_factory() as db:
        summary = db.scalar(select(InningsSummary))
        assert summary is not None
        assert summary.status == "available"
        assert summary.highlights == ["Score fact.", "Boundary fact.", "Wicket fact."]
    assert calls == 1

    restarted_service = InningsSummaryService(session_factory)
    restarted_service.schedule("demo", 1)
    await restarted_service.shutdown()
    assert calls == 1


@pytest.mark.asyncio
async def test_existing_completed_innings_is_scheduled_after_restart(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _add_match_and_deliveries(session_factory, 10)
    calls = 0

    async def create_highlights(_match, innings, _balls):
        nonlocal calls
        calls += 1
        assert innings == 1
        return ["Score fact.", "Boundary fact.", "Wicket fact."]

    monkeypatch.setattr(
        summary_service_module, "generate_innings_highlights", create_highlights
    )
    service = InningsSummaryService(session_factory)
    await service.schedule_existing_completed()
    await service.shutdown()

    with session_factory() as db:
        summary = db.scalar(select(InningsSummary))
        assert summary is not None
        assert summary.status == "available"
    assert calls == 1


@pytest.mark.asyncio
async def test_interrupted_summary_generation_resumes_after_restart(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _add_match_and_deliveries(session_factory, 10)
    with session_factory() as db:
        db.add(
            InningsSummary(
                match_id="demo",
                innings=1,
                status="generating",
            )
        )
        db.commit()
    calls = 0

    async def create_highlights(_match, _innings, _balls):
        nonlocal calls
        calls += 1
        return ["Score fact.", "Boundary fact.", "Turning point."]

    monkeypatch.setattr(
        summary_service_module, "generate_innings_highlights", create_highlights
    )
    service = InningsSummaryService(session_factory)
    await service.schedule_existing_completed()
    await service.shutdown()

    with session_factory() as db:
        summary = db.scalar(select(InningsSummary))
        assert summary is not None
        assert summary.status == "available"
        assert summary.highlights == [
            "Score fact.",
            "Boundary fact.",
            "Turning point.",
        ]
    assert calls == 1


def test_unsupported_delivery_data_does_not_create_highlights() -> None:
    with pytest.raises(InsufficientSummaryFactsError):
        build_highlight_facts(1, [])


@pytest.mark.asyncio
async def test_unsupported_data_is_unavailable_without_calling_groq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "groq_api_key", "")

    with pytest.raises(InsufficientSummaryFactsError):
        await generate_innings_highlights(
            SummaryMatchContext("Home XI", "Away XI"),
            1,
            [],
        )


@pytest.mark.asyncio
async def test_groq_selects_exactly_three_persisted_facts_with_configured_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    match = SummaryMatchContext(home_team="Home XI", away_team="Away XI")
    balls = [_delivery(sequence) for sequence in range(1, 11)]
    monkeypatch.setattr(settings, "groq_api_key", "test-only-key")
    monkeypatch.setattr(settings, "groq_model", "test-summary-model")

    async def execute(operation, priority):
        from app.ai.groq_requests import GroqRequestPriority

        assert priority == GroqRequestPriority.INNINGS_SUMMARY
        return await operation()

    monkeypatch.setattr(summary_module, "execute_groq_request", execute)

    class FakeCompletions:
        async def create(self, **request):
            assert request["model"] == "test-summary-model"
            assert request["response_format"] == {"type": "json_object"}
            assert "Home XI" in request["messages"][1]["content"]
            assert "associate an innings with a team" in (
                request["messages"][0]["content"].lower()
            )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=(
                                '{"highlight_ids":'
                                '["innings_score","boundaries","delivery_1"]}'
                            )
                        )
                    )
                ]
            )

    class FakeClient:
        def __init__(self, *, api_key: str, timeout: float, max_retries: int):
            assert api_key == "test-only-key"
            assert timeout == 10.0
            assert max_retries == 0
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return False

    monkeypatch.setattr(summary_module, "AsyncGroq", FakeClient)
    highlights = await generate_innings_highlights(match, 1, balls)

    assert len(highlights) == 3
    assert highlights[0].startswith("Innings 1 finished with")
    assert highlights[1] == "Recorded 1 fours and 0 sixes."
    assert highlights[2].startswith("1 wicket was recorded")
    assert all("invented" not in highlight for highlight in highlights)


@pytest.mark.asyncio
async def test_groq_cannot_add_unstored_highlight_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeCompletions:
        async def create(self, **_request):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=(
                                '{"highlight_ids":'
                                '["innings_score","boundaries","invented_event"]}'
                            )
                        )
                    )
                ]
            )

    class FakeClient:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return False

    async def execute(operation, **_kwargs):
        return await operation()

    monkeypatch.setattr(summary_module, "AsyncGroq", FakeClient)
    monkeypatch.setattr(summary_module, "execute_groq_request", execute)
    monkeypatch.setattr(settings, "groq_api_key", "test-only-key")

    with pytest.raises(SummaryGenerationError):
        await generate_innings_highlights(
            SummaryMatchContext("Home XI", "Away XI"),
            1,
            [_delivery(sequence) for sequence in range(1, 11)],
        )


@pytest.mark.asyncio
async def test_groq_provider_failure_is_reported_without_fallback_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")

    class FakeCompletions:
        async def create(self, **_request):
            raise APIConnectionError(
                message="private provider detail",
                request=request,
            )

    class FakeClient:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return False

    async def execute(operation, *, priority):
        return await operation()

    monkeypatch.setattr(summary_module, "AsyncGroq", FakeClient)
    monkeypatch.setattr(summary_module, "execute_groq_request", execute)
    monkeypatch.setattr(settings, "groq_api_key", "test-only-key")
    monkeypatch.setattr(settings, "groq_model", "test-summary-model")

    with pytest.raises(SummaryGenerationError):
        await generate_innings_highlights(
            SummaryMatchContext("Home XI", "Away XI"),
            1,
            [_delivery(sequence) for sequence in range(1, 11)],
        )


@pytest.mark.asyncio
async def test_provider_failure_is_persisted_and_not_retried(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _add_match_and_deliveries(session_factory, 10)
    calls = 0

    async def fail_once(_match, _innings, _balls):
        nonlocal calls
        calls += 1
        raise SummaryGenerationError("Provider unavailable.")

    monkeypatch.setattr(
        summary_service_module, "generate_innings_highlights", fail_once
    )
    service = InningsSummaryService(session_factory)
    service.schedule("demo", 1)
    await service.shutdown()
    service.schedule("demo", 1)
    await service.shutdown()

    with session_factory() as db:
        summary = db.scalar(select(InningsSummary))
        assert summary is not None
        assert summary.status == "error"
        assert summary.highlights is None
    assert calls == 1


@pytest.mark.asyncio
async def test_summary_generation_waits_for_redis_and_releases_its_lease(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _add_match_and_deliveries(session_factory, 10)

    class RecoveringRedis:
        def __init__(self) -> None:
            self.set_calls = 0
            self.release_calls = 0

        async def set(self, _key, _token, *, nx, px):
            assert nx is True
            assert px == 30_000
            self.set_calls += 1
            if self.set_calls == 1:
                raise RedisConnectionError("private redis endpoint detail")
            return "OK"

        async def eval(self, _script, key_count, _key, _token):
            assert key_count == 1
            self.release_calls += 1
            return 1

    redis_client = RecoveringRedis()
    calls = 0

    async def create_highlights(_match, _innings, _balls):
        nonlocal calls
        calls += 1
        return ["Score fact.", "Boundary fact.", "Turning point."]

    monkeypatch.setattr(
        summary_service_module, "generate_innings_highlights", create_highlights
    )
    service = InningsSummaryService(
        session_factory,
        redis_client=redis_client,
        redis_lease_key_prefix="test:summary:lease",
        redis_lease_ttl_seconds=30,
        redis_retry_interval_seconds=0.001,
    )
    with session_factory() as db:
        db.add(
            InningsSummary(
                match_id="demo",
                innings=1,
                status="generating",
            )
        )
        db.commit()

    with caplog.at_level("WARNING"):
        service._schedule("demo", 1, resume_generating=True)
        await service.shutdown()

    with session_factory() as db:
        summary = db.scalar(select(InningsSummary))
        assert summary is not None
        assert summary.status == "available"
    assert calls == 1
    assert redis_client.set_calls >= 2
    assert redis_client.release_calls == 1
    assert "private redis endpoint detail" not in caplog.text
