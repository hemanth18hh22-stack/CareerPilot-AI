from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.database import (
    create_db_engine,
    get_db,
    get_session_factory,
    normalize_database_url,
    verify_database_connection,
)
from app.database import session as db_session_module
from app.main import app


def test_normalize_database_url_converts_postgresql_schemes() -> None:
    """Ensure postgres:// and postgresql:// normalize to postgresql+psycopg://."""
    assert (
        normalize_database_url("postgresql://user:pass@localhost:5432/db")
        == "postgresql+psycopg://user:pass@localhost:5432/db"
    )
    assert (
        normalize_database_url("postgres://user:pass@localhost:5432/db")
        == "postgresql+psycopg://user:pass@localhost:5432/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@localhost:5432/db")
        == "postgresql+psycopg://user:pass@localhost:5432/db"
    )
    assert normalize_database_url("sqlite:///:memory:") == "sqlite:///:memory:"

    with pytest.raises(ValueError, match="must not be empty"):
        normalize_database_url("   ")


def test_create_db_engine_requires_database_url(monkeypatch) -> None:
    """Verify missing DATABASE_URL fails explicitly without hardcoded credentials."""
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(ValueError, match="not configured"):
        create_db_engine()


def test_settings_repr_hides_database_url(monkeypatch) -> None:
    """Verify DATABASE_URL is excluded from Settings repr output."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:super_secret_pw@localhost:5432/db")
    settings = Settings(_env_file=None)
    assert "super_secret_pw" not in repr(settings)


def test_get_db_closes_session_normally_and_on_error(monkeypatch) -> None:
    """Verify get_db always closes the yielded SQLAlchemy session."""
    mock_session = MagicMock()
    mock_factory = MagicMock(return_value=mock_session)
    monkeypatch.setattr(db_session_module, "get_session_factory", lambda: mock_factory)

    gen = get_db()
    yielded = next(gen)
    assert yielded is mock_session
    mock_session.close.assert_not_called()

    with pytest.raises(StopIteration):
        next(gen)
    mock_session.close.assert_called_once()

    mock_session.reset_mock()
    gen_err = get_db()
    next(gen_err)
    with pytest.raises(RuntimeError):
        gen_err.throw(RuntimeError("simulated query failure"))
    mock_session.close.assert_called_once()


def test_verify_database_connection_executes_select_1() -> None:
    """Verify SELECT 1 succeeds against an in-memory SQLite database."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = get_session_factory(engine)
    session = session_factory()
    try:
        assert verify_database_connection(session) is True
    finally:
        session.close()
        engine.dispose()


def test_db_health_endpoint_success_and_sanitized_failure() -> None:
    """Verify /api/v1/health/db returns 200 when connected and sanitized 503 on error."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = get_session_factory(engine)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        ok_response = client.get("/api/v1/health/db")
        assert ok_response.status_code == 200
        assert ok_response.json() == {"status": "ok", "database": "connected"}

        failing_session = MagicMock()
        failing_session.execute.side_effect = OperationalError(
            "SELECT 1",
            {},
            Exception("postgresql://careerpilot:top_secret_pw@localhost:5432/careerpilot_ai"),
        )
        app.dependency_overrides[get_db] = lambda: failing_session
        fail_response = client.get("/api/v1/health/db")
        assert fail_response.status_code == 503
        assert fail_response.json() == {"detail": "Database connection check failed."}
        assert "top_secret_pw" not in fail_response.text
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
