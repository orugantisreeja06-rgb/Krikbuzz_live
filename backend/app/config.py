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
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    cors_origins: str = "http://localhost:3000"

    @model_validator(mode="after")
    def validate_jwt_secret(self) -> "Settings":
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
            if not self.gemini_api_key.strip():
                raise ValueError("GEMINI_API_KEY must be set in production.")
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
