"""Validated application settings."""

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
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
    cors_allowed_origins: list[str] = Field(default_factory=list)
    livekit_url: str = "ws://localhost:7880"
    public_backend_url: str | None = None
    public_livekit_url: str | None = None
    livekit_api_key: SecretStr | None = None
    livekit_api_secret: SecretStr | None = None
    livekit_token_ttl_seconds: int = Field(default=300, ge=60, le=900)

    question_maintenance_enabled: bool = True
    question_rate_limit_per_minute: int = Field(default=6, ge=1, le=60)
    question_max_pending_per_user: int = Field(default=3, ge=1, le=20)
    question_processing_deadline_seconds: int = Field(
        default=86400, ge=300, le=86400,
    )
    question_evidence_timeout_seconds: float = Field(
        default=180, ge=2, le=600,
    )
    question_answer_timeout_seconds: float = Field(
        default=1800, ge=30, le=3600,
    )
    question_ai_max_parallel: int = Field(default=1, ge=1, le=4)
    question_ai_max_pending: int = Field(default=4, ge=1, le=20)
    question_answer_audio_retention_seconds: int = Field(
        default=86400, ge=60, le=604800,
    )
    question_vlm_model: str = "qwen2.5vl:3b"
    question_model_directory: str | None = None

    question_audio_max_bytes: int = Field(
        default=1048576, ge=1024, le=1048576,
    )
    question_audio_retention_seconds: int = Field(
        default=3600, ge=60, le=3600,
    )
    question_upload_timeout_seconds: float = Field(
        default=15, ge=1, le=60,
    )

    model_service_url: str | None = None
    session_cleanup_retry_enabled: bool = True
    session_cleanup_retry_interval_seconds: float = Field(default=5, ge=0.1, le=60)
    session_cleanup_retry_batch_size: int = Field(default=4, ge=1, le=20)

    camera_frame_freshness_seconds: float = Field(default=120, ge=0.1, le=120)
    worker_credential_renewal_enabled: bool = True
    worker_command: list[str] | None = None
    worker_control_timeout_seconds: float = Field(default=5, ge=0.1, le=30)

    @field_validator("cors_allowed_origins")
    @classmethod
    def validate_cors_origins(cls, values):
        for value in values:
            parsed = urlsplit(value)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or parsed.path
                or "*" in value
            ):
                raise ValueError("CORS origins must be explicit HTTP(S) origins.")
            try:
                parsed.port
            except ValueError:
                raise ValueError("Invalid CORS origin port.") from None
        return values

    @field_validator("worker_command")
    @classmethod
    def validate_worker_command(cls, value):
        if value is not None and (
            not value or any(not part.strip() for part in value)
        ):
            raise ValueError("Worker command must contain nonempty arguments.")
        return value

    @field_validator("question_ai_max_pending")
    @classmethod
    def validate_question_ai_capacity(cls, value, info):
        parallel = info.data.get("question_ai_max_parallel", 1)
        if value < parallel:
            raise ValueError(
                "QUESTION_AI_MAX_PENDING must be at least QUESTION_AI_MAX_PARALLEL"
            )
        return value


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

    @field_validator("public_backend_url")
    @classmethod
    def validate_public_backend_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Public backend URL must be a valid HTTP(S) URL")
        return value.rstrip("/")

    @field_validator("public_livekit_url")
    @classmethod
    def validate_public_livekit_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"ws", "wss"} or not parsed.hostname:
            raise ValueError("Public LiveKit URL must be a valid ws:// or wss:// URL")
        return value.rstrip("/")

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
