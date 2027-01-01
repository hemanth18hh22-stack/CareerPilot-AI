from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_defaults_for_frontend_and_job_market(monkeypatch) -> None:
    """Verify non-sensitive defaults when no overrides are set."""
    for var in (
        "APP_NAME",
        "APP_ENV",
        "API_VERSION",
        "DATABASE_URL",
        "FRONTEND_URL",
        "CORS_ALLOWED_ORIGINS",
        "DEFAULT_JOB_MARKET_PREFERENCE",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "CareerPilot AI API"
    assert settings.APP_ENV == "development"
    assert settings.API_VERSION == "v1"
    assert settings.FRONTEND_URL == "http://localhost:3000"
    assert settings.CORS_ALLOWED_ORIGINS == "http://localhost:3000"
    assert settings.cors_allowed_origins_list == ["http://localhost:3000"]
    assert settings.DEFAULT_JOB_MARKET_PREFERENCE == "both"


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("india", "india"),
        ("global", "global"),
        ("both", "both"),
        ("  INDIA ", "india"),
        ("Global", "global"),
    ],
)
def test_default_job_market_preference_accepts_supported_values(
    monkeypatch, raw_value: str, expected: str
) -> None:
    """Verify India, Global, and Both job-market defaults normalize cleanly."""
    monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", raw_value)
    settings = Settings(_env_file=None)
    assert settings.DEFAULT_JOB_MARKET_PREFERENCE == expected


def test_invalid_job_market_and_frontend_url_rejected(monkeypatch) -> None:
    """Verify invalid job-market preferences and malformed frontend URLs fail fast."""
    monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "europe")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "both")
    for bad_url in ("", "   ", "ftp://localhost:3000", "localhost:3000"):
        monkeypatch.setenv("FRONTEND_URL", bad_url)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)


def test_env_vars_override_dotenv_for_new_settings(
    monkeypatch, tmp_path: Path
) -> None:
    """Verify environment variables take precedence over .env file values."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "FRONTEND_URL=https://dotenv.example.com/\n"
        "CORS_ALLOWED_ORIGINS=https://dotenv.example.com/\n"
        "DEFAULT_JOB_MARKET_PREFERENCE=global\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("FRONTEND_URL", "https://app.careerpilot.example.com/")
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "https://app.careerpilot.example.com/, http://localhost:3000",
    )
    monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "india")

    settings = Settings(_env_file=env_file)
    assert settings.FRONTEND_URL == "https://app.careerpilot.example.com"
    assert settings.cors_allowed_origins_list == [
        "https://app.careerpilot.example.com",
        "http://localhost:3000",
    ]
    assert settings.DEFAULT_JOB_MARKET_PREFERENCE == "india"
