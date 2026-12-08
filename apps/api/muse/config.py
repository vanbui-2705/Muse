from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseSettings):
    """Typed runtime configuration loaded from environment or apps/api/.env."""

    model_config = SettingsConfigDict(
        env_file="apps/api/.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    muse_env: str = Field(default="development", alias="MUSE_ENV")
    api_host: str = Field(default="127.0.0.1", alias="MUSE_API_HOST")
    api_port: int = Field(default=8000, alias="MUSE_API_PORT")
    cors_origins: str = Field(default="http://127.0.0.1:5173,http://localhost:5173", alias="MUSE_CORS_ORIGINS")
    log_level: str = Field(default="INFO", alias="MUSE_LOG_LEVEL")

    storage_root: Path = Field(default=Path("./storage"), alias="MUSE_STORAGE_ROOT")
    sqlite_path: Path = Field(default=Path("./storage/db/muse.sqlite3"), alias="MUSE_SQLITE_PATH")
    sqlite_busy_timeout_ms: int = Field(default=5000, alias="MUSE_SQLITE_BUSY_TIMEOUT_MS")
    max_upload_bytes: int = Field(default=104_857_600, alias="MUSE_MAX_UPLOAD_BYTES")

    worker_poll_interval_ms: int = Field(default=500, alias="MUSE_WORKER_POLL_INTERVAL_MS")
    job_lease_seconds: int = Field(default=60, alias="MUSE_JOB_LEASE_SECONDS")
    job_heartbeat_seconds: int = Field(default=15, alias="MUSE_JOB_HEARTBEAT_SECONDS")
    job_default_max_attempts: int = Field(default=3, alias="MUSE_JOB_DEFAULT_MAX_ATTEMPTS")

    ffmpeg_bin: str = Field(default="ffmpeg", alias="MUSE_FFMPEG_BIN")
    ffprobe_bin: str = Field(default="ffprobe", alias="MUSE_FFPROBE_BIN")
    max_concurrent_renders: int = Field(default=1, alias="MUSE_MAX_CONCURRENT_RENDERS")
    render_timeout_seconds: int = Field(default=300, alias="MUSE_RENDER_TIMEOUT_SECONDS")
    max_video_duration_ms: int = Field(default=90_000, alias="MUSE_MAX_VIDEO_DURATION_MS")

    secret_backend: Literal["windows_credman", "memory"] = Field(
        default="windows_credman", alias="MUSE_SECRET_BACKEND"
    )
    llm_backend: Literal["fake", "meta", "openai", "gemini"] = Field(default="fake", alias="MUSE_LLM_BACKEND")
    image_backend: Literal["fake", "meta", "openai", "gemini"] = Field(default="fake", alias="MUSE_IMAGE_BACKEND")
    tts_backend: Literal["fake", "windows_sapi", "google_cloud_tts", "openai_tts"] = Field(
        default="fake", alias="MUSE_TTS_BACKEND"
    )
    youtube_backend: Literal["fake", "official"] = Field(default="fake", alias="MUSE_YOUTUBE_BACKEND")
    meta_base_url: str = Field(default="https://api.meta.ai/v1", alias="MUSE_META_BASE_URL")
    openai_llm_base_url: str = Field(default="https://api.openai.com/v1", alias="MUSE_OPENAI_LLM_BASE_URL")
    gemini_llm_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta/openai",
        alias="MUSE_GEMINI_LLM_BASE_URL",
    )
    tts_voice_name: str = Field(default="vi-VN-Neural2-D", alias="MUSE_TTS_VOICE_NAME")
    openai_tts_base_url: str = Field(default="https://api.openai.com/v1", alias="MUSE_OPENAI_TTS_BASE_URL")
    youtube_client_id: str = Field(default="", alias="MUSE_YOUTUBE_CLIENT_ID")
    youtube_client_secret: str = Field(default="", alias="MUSE_YOUTUBE_CLIENT_SECRET")
    youtube_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/api/v1/channels/oauth/callback",
        alias="MUSE_YOUTUBE_REDIRECT_URI",
    )

    migrations_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parent.parent / "migrations"
    )
    workflows_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[3] / "docs" / "plan" / "workflows"
    )

    def parsed_cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]
