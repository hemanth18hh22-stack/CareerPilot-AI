from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.fixture(autouse=True)
def _isolate_config_env(monkeypatch) -> None:
    """Keep config tests independent of OS environment variables."""
    for var in (
        "APP_NAME",
        "APP_ENV",
        "API_VERSION",
        "DEBUG",
        "REQUIRE_EMAIL_VERIFICATION",
        "DATABASE_URL",
        "FRONTEND_URL",
        "CORS_ALLOWED_ORIGINS",
        "DEFAULT_JOB_MARKET_PREFERENCE",
    ):
        monkeypatch.delenv(var, raising=False)


def test_settings_defaults_for_frontend_and_job_market() -> None:
    """Verify non-sensitive defaults when no overrides are set."""
    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "CareerPilot AI API"
    assert settings.APP_ENV == "development"
    assert settings.API_VERSION == "v1"
    assert settings.DEBUG is False
    assert settings.REQUIRE_EMAIL_VERIFICATION is False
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
    for bad_url in ("", "   ", "ftp://localhost:3000", "localhost:3000", "*"):
        monkeypatch.setenv("FRONTEND_URL", bad_url)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)


def test_blank_app_name_and_api_version_rejected(monkeypatch) -> None:
    """Verify blank APP_NAME and API_VERSION values fail validation."""
    for blank in ("", "   "):
        monkeypatch.setenv("APP_NAME", blank)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    monkeypatch.setenv("APP_NAME", "  CareerPilot AI API  ")
    for blank in ("", "   "):
        monkeypatch.setenv("API_VERSION", blank)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    monkeypatch.setenv("API_VERSION", " v1 ")
    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "CareerPilot AI API"
    assert settings.API_VERSION == "v1"


def test_cors_allowed_origins_validation(monkeypatch) -> None:
    """Verify multi-origin HTTP/HTTPS CORS parsing and rejection of wildcards/bad URLs."""
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "https://app.careerpilot.ai/, http://localhost:3000, http://127.0.0.1:3000/",
    )
    settings = Settings(_env_file=None)
    assert settings.cors_allowed_origins_list == [
        "https://app.careerpilot.ai",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    for bad_origins in (
        "",
        "   ",
        "*",
        "http://localhost:3000, *",
        "https://*.careerpilot.ai",
        "http://localhost:3000,",
        "ftp://localhost:3000",
        "localhost:3000",
        "https://app.careerpilot.ai/login",
        "https://app.careerpilot.ai?next=/",
    ):
        monkeypatch.setenv("CORS_ALLOWED_ORIGINS", bad_origins)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)


def test_production_rejects_debug_mode(monkeypatch) -> None:
    """Verify DEBUG=True is rejected in production and permitted in dev/test."""
    for env_name in ("development", "test"):
        monkeypatch.setenv("APP_ENV", env_name)
        monkeypatch.setenv("DEBUG", "true")
        settings = Settings(_env_file=None)
        assert settings.DEBUG is True

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", "true")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("DEBUG", "false")
    prod_settings = Settings(_env_file=None)
    assert prod_settings.APP_ENV == "production"
    assert prod_settings.DEBUG is False


@pytest.mark.parametrize(
    ("raw_env", "expected"),
    [
        ("development", "development"),
        ("test", "test"),
        ("production", "production"),
        ("  DEVELOPMENT  ", "development"),
        ("Test", "test"),
        ("  PRODUCTION ", "production"),
    ],
)
def test_app_env_normalization_and_valid_values(
    monkeypatch, raw_env: str, expected: str
) -> None:
    """Verify APP_ENV trims whitespace, lowercases, and accepts supported values."""
    monkeypatch.setenv("APP_ENV", raw_env)
    settings = Settings(_env_file=None)
    assert settings.APP_ENV == expected


def test_app_env_rejects_invalid_values_and_normalized_production_debug(
    monkeypatch,
) -> None:
    """Verify invalid/blank APP_ENV fails and normalized production still rejects DEBUG=True."""
    for bad_env in ("", "   ", "staging", "prod", "local"):
        monkeypatch.setenv("APP_ENV", bad_env)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    monkeypatch.setenv("APP_ENV", "  PRODUCTION ")
    monkeypatch.setenv("DEBUG", "true")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("DEBUG", "false")
    normalized_prod = Settings(_env_file=None)
    assert normalized_prod.APP_ENV == "production"
    assert normalized_prod.DEBUG is False


def test_env_vars_override_dotenv_for_new_settings(
    monkeypatch, tmp_path: Path
) -> None:
    """Verify environment variables take precedence over .env file values."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=test\n"
        "DEBUG=true\n"
        "REQUIRE_EMAIL_VERIFICATION=true\n"
        "FRONTEND_URL=https://dotenv.example.com/\n"
        "CORS_ALLOWED_ORIGINS=https://dotenv.example.com/\n"
        "DEFAULT_JOB_MARKET_PREFERENCE=global\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("APP_ENV", "  DEVELOPMENT ")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("REQUIRE_EMAIL_VERIFICATION", "false")
    monkeypatch.setenv("FRONTEND_URL", "https://app.careerpilot.example.com/")
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "https://app.careerpilot.example.com/, http://localhost:3000",
    )
    monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "india")

    settings = Settings(_env_file=env_file)
    assert settings.APP_ENV == "development"
    assert settings.DEBUG is False
    assert settings.REQUIRE_EMAIL_VERIFICATION is False
    assert settings.FRONTEND_URL == "https://app.careerpilot.example.com"
    assert settings.cors_allowed_origins_list == [
        "https://app.careerpilot.example.com",
        "http://localhost:3000",
    ]
    assert settings.DEFAULT_JOB_MARKET_PREFERENCE == "india"
