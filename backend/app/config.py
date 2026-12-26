"""Runtime settings loaded from the environment and backend/.env."""

import secrets
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

DEFAULT_DATABASE_URL = "postgresql+psycopg://krikbuzz:krikbuzz@localhost:5432/krikbuzz"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = "development"
    database_url: str = DEFAULT_DATABASE_URL
    jwt_secret: str = ""
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1)
    groq_api_key: str = ""
    groq_model: str = Field(default="openai/gpt-oss-20b", min_length=1)
    groq_requests_per_minute: int = Field(default=10, ge=1, le=60_000)
    groq_requests_per_day: int = Field(default=100, ge=1)
    groq_chat_reserved_requests_per_minute: int = Field(default=8, ge=0)
    groq_chat_reserved_requests_per_day: int = Field(default=80, ge=0)
    groq_commentary_interval_seconds: float = Field(default=15, ge=1, le=3600)
    groq_commentary_enabled: bool = False
    cors_origins: str = "http://localhost:3000"
    redis_url: str = ""
    redis_ball_channel: str = Field(default="krikbuzz:ball-events", min_length=1)
    redis_chat_channel: str = Field(default="krikbuzz:chat-events", min_length=1)
    redis_simulator_lease_key: str = Field(
        default="krikbuzz:demo-simulator:leader", min_length=1
    )
    redis_simulator_lease_ttl_seconds: int = Field(default=30, ge=6, le=3600)
    redis_simulator_renew_interval_seconds: float = Field(default=5, ge=0.1)
    redis_innings_summary_lease_key: str = Field(
        default="krikbuzz:innings-summary:lease", min_length=1
    )
    redis_innings_summary_lease_ttl_seconds: int = Field(
        default=300, ge=30, le=3600
    )
    redis_reconcile_interval_seconds: float = Field(default=1, ge=0.1)
    redis_reconnect_interval_seconds: float = Field(default=1, ge=0.1, le=60)

    @model_validator(mode="after")
    def validate_runtime_settings(self) -> "Settings":
        if self.redis_url.strip():
            redis_url = urlsplit(self.redis_url)
            if redis_url.scheme not in {"redis", "rediss"} or not redis_url.hostname:
                raise ValueError("REDIS_URL must be a valid redis:// or rediss:// URL.")
            if (
                self.redis_simulator_renew_interval_seconds
                >= self.redis_simulator_lease_ttl_seconds / 2
            ):
                raise ValueError(
                    "Redis simulator lease renewal must occur before half the lease TTL."
                )
        if (
            self.groq_chat_reserved_requests_per_minute
            >= self.groq_requests_per_minute
        ):
            raise ValueError(
                "Chat moderation reservation must be below the Groq RPM limit."
            )
        if self.groq_chat_reserved_requests_per_day >= self.groq_requests_per_day:
            raise ValueError(
                "Chat moderation reservation must be below the Groq RPD limit."
            )
        production = self.environment.lower() in {"prod", "production"}
        if not self.jwt_secret.strip():
            if production:
                raise ValueError("JWT_SECRET must be set in production.")
            self.jwt_secret = secrets.token_urlsafe(32)
        elif production and len(self.jwt_secret.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must be at least 32 bytes in production.")

        if production:
            if self.database_url == DEFAULT_DATABASE_URL:
                raise ValueError("DATABASE_URL must be explicitly set in production.")
            try:
                database_url = make_url(self.database_url)
            except ValueError as exc:
                raise ValueError("DATABASE_URL must be a valid PostgreSQL URL.") from exc
            if (
                database_url.drivername != "postgresql+psycopg"
                or not database_url.username
                or not database_url.password
                or not database_url.host
                or not database_url.database
            ):
                raise ValueError(
                    "Production DATABASE_URL must use postgresql+psycopg and "
                    "include a host, database, username, and password."
                )
            if not self.groq_api_key.strip():
                raise ValueError("GROQ_API_KEY must be set in production.")
            if not self.groq_model.strip():
                raise ValueError("GROQ_MODEL must be set in production.")
            origins = self.cors_origin_list
            if not origins:
                raise ValueError("CORS_ORIGINS must include the frontend origin.")
            for origin in origins:
                parsed_origin = urlsplit(origin)
                if (
                    parsed_origin.scheme != "https"
                    or not parsed_origin.netloc
                    or parsed_origin.path not in {"", "/"}
                    or parsed_origin.query
                    or parsed_origin.fragment
                    or parsed_origin.username
                    or parsed_origin.password
                    or "*" in parsed_origin.netloc
                ):
                    raise ValueError(
                        "Production CORS_ORIGINS must contain exact HTTPS origins."
                    )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
