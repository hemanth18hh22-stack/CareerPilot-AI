from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app


def test_health_endpoint_returns_200_and_expected_fields(monkeypatch) -> None:
    """Verify GET /api/v1/health returns HTTP 200 and the expected payload."""
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("API_VERSION", raising=False)

    client = TestClient(app)
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"application", "status", "api_version"}
    assert payload == {
        "application": "CareerPilot AI API",
        "status": "ok",
        "api_version": "v1",
    }


def test_environment_variables_override_default_settings(
    monkeypatch, tmp_path: Path
) -> None:
    """Verify OS environment variables override both .env values and defaults."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_NAME=From Dotenv\nAPP_ENV=development\nAPI_VERSION=v0\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("APP_NAME", "CareerPilot Test API")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("API_VERSION", "v2")

    settings = Settings(_env_file=env_file)
    assert settings.APP_NAME == "CareerPilot Test API"
    assert settings.APP_ENV == "test"
    assert settings.API_VERSION == "v2"

    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "application": "CareerPilot Test API",
        "status": "ok",
        "api_version": "v2",
    }
