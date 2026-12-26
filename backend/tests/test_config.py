import pytest
from pydantic import ValidationError

from app.config import Settings


def test_groq_defaults_match_free_tier_and_disable_optional_commentary() -> None:
    configured = Settings(_env_file=None, environment="development")

    assert configured.groq_model == "openai/gpt-oss-20b"
    assert configured.groq_requests_per_minute == 10
    assert configured.groq_requests_per_day == 100
    assert configured.groq_chat_reserved_requests_per_minute == 8
    assert configured.groq_chat_reserved_requests_per_day == 80
    assert configured.groq_commentary_enabled is False
    assert configured.groq_commentary_interval_seconds == 15
    assert configured.redis_url == ""
    assert configured.redis_ball_channel == "krikbuzz:ball-events"
    assert configured.redis_chat_channel == "krikbuzz:chat-events"
    assert (
        configured.redis_innings_summary_lease_key
        == "krikbuzz:innings-summary:lease"
    )
    assert configured.redis_innings_summary_lease_ttl_seconds == 300


def test_development_generates_ephemeral_jwt_secret() -> None:
    first = Settings(_env_file=None, environment="development")
    second = Settings(_env_file=None, environment="development")

    assert len(first.jwt_secret.encode("utf-8")) >= 32
    assert first.jwt_secret != second.jwt_secret


def test_redis_configuration_accepts_secure_and_local_urls() -> None:
    local = Settings(_env_file=None, environment="development", redis_url="redis://localhost:6379/0")
    secure = Settings(
        _env_file=None,
        environment="development",
        redis_url="rediss://redis.example.com:6380/0",
    )

    assert local.redis_url == "redis://localhost:6379/0"
    assert secure.redis_url.startswith("rediss://")


@pytest.mark.parametrize(
    "redis_url,renew_interval",
    [
        ("https://redis.example.com", 5),
        ("redis://", 5),
        ("redis://localhost:6379/0", 15),
    ],
)
def test_redis_configuration_rejects_invalid_endpoint_or_lease_timing(
    redis_url: str, renew_interval: float
) -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="development",
            redis_url=redis_url,
            redis_simulator_renew_interval_seconds=renew_interval,
        )


@pytest.mark.parametrize("secret", ["", "too-short"])
def test_production_requires_a_strong_jwt_secret(secret: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret=secret)


def test_production_accepts_explicit_secure_service_configuration() -> None:
    configured = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://app:secure-password@db.example.com/krikbuzz",
        jwt_secret="a" * 32,
        groq_api_key="configured-server-key",
        cors_origins="https://app.example.com",
    )

    assert configured.cors_origin_list == ["https://app.example.com"]


@pytest.mark.parametrize(
    "overrides",
    [
        {
            "database_url": (
                "postgresql+psycopg://krikbuzz:krikbuzz@localhost:5432/krikbuzz"
            )
        },
        {"jwt_secret": ""},
        {"groq_api_key": ""},
        {"groq_model": "   "},
        {"database_url": "sqlite:///./local.db"},
        {"cors_origins": "http://app.example.com"},
    ],
)
def test_production_rejects_missing_or_insecure_service_configuration(
    overrides: dict[str, str],
) -> None:
    values = {
        "environment": "production",
        "jwt_secret": "a" * 32,
        "database_url": (
            "postgresql+psycopg://app:secure-password@db.example.com/krikbuzz"
        ),
        "groq_api_key": "configured-server-key",
        "cors_origins": "https://app.example.com",
    }
    values.update(overrides)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
