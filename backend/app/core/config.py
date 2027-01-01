from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Centralized backend settings loaded from env vars and optional root .env."""

    APP_NAME: str = "CareerPilot AI API"
    APP_ENV: Literal["development", "test", "production"] = "development"
    API_VERSION: str = "v1"
    DATABASE_URL: str | None = Field(default=None, repr=False)
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000"
    DEFAULT_JOB_MARKET_PREFERENCE: Literal["india", "global", "both"] = "both"

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("FRONTEND_URL")
    @classmethod
    def _validate_frontend_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlparse(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("FRONTEND_URL must be a valid http:// or https:// URL.")
        return normalized

    @field_validator("DEFAULT_JOB_MARKET_PREFERENCE", mode="before")
    @classmethod
    def _normalize_job_market_preference(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @property
    def cors_allowed_origins_list(self) -> list[str]:
        """Return parsed, normalized CORS origin entries."""
        return [
            origin.strip().rstrip("/")
            for origin in self.CORS_ALLOWED_ORIGINS.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
