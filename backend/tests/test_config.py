import pytest
from pydantic import ValidationError

from app.config import Settings


def test_development_generates_ephemeral_jwt_secret() -> None:
    first = Settings(_env_file=None, environment="development")
    second = Settings(_env_file=None, environment="development")

    assert len(first.jwt_secret.encode("utf-8")) >= 32
    assert first.jwt_secret != second.jwt_secret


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
        gemini_api_key="configured-server-key",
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
        {"gemini_api_key": ""},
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
        "gemini_api_key": "configured-server-key",
        "cors_origins": "https://app.example.com",
    }
    values.update(overrides)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
