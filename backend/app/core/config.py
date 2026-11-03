"""Validated application settings."""

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: SecretStr
    livekit_url: str = "ws://localhost:7880"
    model_service_url: str | None = None

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except Exception:
            raise ValueError("Invalid PostgreSQL database URL") from None

        if (
            url.drivername != "postgresql+psycopg"
            or not url.host
            or not url.database
            or not url.username
        ):
            raise ValueError(
                "Database URL must use postgresql+psycopg and include "
                "a host, database, and username"
            )
        return value

    @field_validator("livekit_url")
    @classmethod
    def validate_livekit_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"ws", "wss"} or not parsed.hostname:
            raise ValueError("LiveKit URL must be a valid ws:// or wss:// URL")
        return value

    @field_validator("model_service_url")
    @classmethod
    def validate_model_service_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Model service URL must be a valid HTTP(S) URL")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
