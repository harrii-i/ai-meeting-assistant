"""Application configuration, loaded from environment variables / .env files.

All secrets and environment-specific values come from the environment. Nothing
sensitive is hardcoded here; defaults are only safe development values.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Root .env first, backend/.env overrides it. Real env vars override both.
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "AI Meeting Assistant"
    app_env: Literal["development", "test", "production"] = "development"
    secret_key: str = Field(default="", repr=False)
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = False

    # CORS — comma-separated list of allowed origins
    cors_origins: str = "http://localhost:3000"

    # Database / Redis
    database_url: str = "postgresql+asyncpg://postgres@localhost:5433/meeting_assistant"
    database_echo: bool = False
    redis_url: str = "redis://localhost:6379/1"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None

    # Auth
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=14, ge=1, le=90)
    refresh_cookie_secure: bool = False
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # Rate limiting (fixed window, per client IP, backed by Redis)
    rate_limit_enabled: bool = True
    rate_limit_auth_requests: int = 10
    rate_limit_auth_window_seconds: int = 60

    # Storage
    storage_backend: Literal["local"] = "local"
    local_storage_path: Path = PROJECT_ROOT / "storage"

    # Uploads
    max_upload_size_mb: int = Field(default=500, ge=1)
    max_recording_duration_minutes: int = Field(default=240, ge=1)

    # Processing pipeline (transcription worker)
    # "whisperx" = real speech recognition; "fake" = deterministic placeholder transcript for tests/E2E.
    transcription_engine: Literal["whisperx", "fake"] = "whisperx"
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    # Scratch space for a job's intermediate files; a fresh subdirectory per run. Default: system temp.
    processing_work_dir: Path | None = None

    # Speech recognition (used by the transcription worker — Phase 3)
    whisper_model: str = "small"
    whisper_device: Literal["cpu", "cuda"] = "cpu"
    whisper_compute_type: str = "int8"
    huggingface_token: str | None = Field(default=None, repr=False)

    # LLM (provider-independent — Phase 5)
    llm_provider: str | None = None
    llm_api_key: str | None = Field(default=None, repr=False)
    llm_model: str | None = None

    # Workers
    processing_task_time_limit_seconds: int = 4 * 60 * 60

    @field_validator("local_storage_path", mode="after")
    @classmethod
    def _absolute_storage_path(cls, v: Path) -> Path:
        # Relative paths are resolved against the project root, not the CWD,
        # so the API and workers always agree on where files live.
        return v if v.is_absolute() else (PROJECT_ROOT / v).resolve()

    @model_validator(mode="after")
    def _validate_secrets(self) -> "Settings":
        if len(self.secret_key) < 32:
            raise ValueError(
                "SECRET_KEY must be set and at least 32 characters long. "
                "Generate one with: python -c 'import secrets; print(secrets.token_urlsafe(48))'"
            )
        if self.app_env == "production" and not self.refresh_cookie_secure:
            raise ValueError("REFRESH_COOKIE_SECURE must be true in production.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"


@lru_cache
def get_settings() -> Settings:
    return Settings()
