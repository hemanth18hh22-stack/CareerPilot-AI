from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT_DIR / ".env"


def _validate_http_url(
    value: str, *, field_name: str, origin_only: bool = False
) -> str:
    """Validate and normalize an HTTP or HTTPS URL/origin without wildcards."""
    normalized = value.strip().rstrip("/")
    if not normalized:
        raise ValueError(f"{field_name} must not be blank.")
    if "*" in normalized:
        raise ValueError(f"{field_name} must not contain wildcards.")
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError(f"{field_name} must be a valid http:// or https:// URL.")
    if origin_only and (
        parsed.path not in {"", "/"}
        or parsed.params
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError(
            f"{field_name} entries must be origins without path, query, fragment, or credentials."
        )
    return normalized


class Settings(BaseSettings):
    """Centralized backend settings loaded from env vars and optional root .env."""

    APP_NAME: str = "CareerPilot AI API"
    APP_ENV: Literal["development", "test", "production"] = "development"
    API_VERSION: str = "v1"
    DEBUG: bool = False
    REQUIRE_EMAIL_VERIFICATION: bool = False
    DATABASE_URL: str | None = Field(default=None, repr=False)
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000"
    DEFAULT_JOB_MARKET_PREFERENCE: Literal["india", "global", "both"] = "both"

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("APP_NAME", "API_VERSION")
    @classmethod
    def _validate_non_blank_text(cls, value: str, info) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{info.field_name} must not be blank.")
        return normalized

    @field_validator("FRONTEND_URL")
    @classmethod
    def _validate_frontend_url(cls, value: str) -> str:
        return _validate_http_url(value, field_name="FRONTEND_URL")

    @field_validator("CORS_ALLOWED_ORIGINS")
    @classmethod
    def _validate_cors_allowed_origins(cls, value: str) -> str:
        raw_parts = [part.strip() for part in value.split(",")]
        if not raw_parts or any(not part for part in raw_parts):
            raise ValueError("CORS_ALLOWED_ORIGINS must not contain blank entries.")
        validated = [
            _validate_http_url(
                part, field_name="CORS_ALLOWED_ORIGINS", origin_only=True
            )
            for part in raw_parts
        ]
        return ", ".join(validated)

    @field_validator("APP_ENV", "DEFAULT_JOB_MARKET_PREFERENCE", mode="before")
    @classmethod
    def _normalize_lowercase_choice(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def _validate_environment_constraints(self) -> Settings:
        if self.APP_ENV == "production" and self.DEBUG:
            raise ValueError("DEBUG must be False when APP_ENV is 'production'.")
        return self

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
