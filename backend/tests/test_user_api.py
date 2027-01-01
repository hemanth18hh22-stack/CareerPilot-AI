"""Integration tests for isolated pre-auth user and profile API routes."""

from __future__ import annotations

import importlib
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.database import Base, get_db
from app.main import app as main_app
from app.models import AccountStatus, User
from app.modules.users import create_internal_users_app
from app.services.exceptions import InvalidInputError, ServiceError


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    """Keep cached settings isolated across tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@contextmanager
def _isolated_api_client() -> Iterator[tuple[TestClient, sessionmaker]]:
    """Yield a TestClient and sessionmaker wired to an isolated SQLite DB."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    isolated_app = create_internal_users_app()

    def _override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    isolated_app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(isolated_app) as client:
            yield client, session_factory
    finally:
        isolated_app.dependency_overrides.clear()
        engine.dispose()


def _naive_utc(iso_timestamp: str) -> datetime:
    """Parse an ISO-8601 timestamp to naive UTC for SQLite vs memory comparison."""
    return datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00")).replace(tzinfo=None)


def _create_user_via_api(
    client: TestClient,
    *,
    email: str = "learner@example.com",
    full_name: str = "Learner One",
    job_market: str | None = "both",
) -> dict:
    """Helper to create an active user via POST /api/v1/users and assert 201."""
    payload: dict[str, object] = {"email": email, "full_name": full_name}
    if job_market is not None:
        payload["job_market"] = job_market
    response = client.post("/api/v1/users", json=payload)
    assert response.status_code == 201
    return response.json()


def test_create_user_normalization_job_markets_duplicates_and_validation(
    monkeypatch,
) -> None:
    """Verify POST /api/v1/users normalization, job markets, 409 duplicates, and 422 errors."""
    monkeypatch.delenv("DEFAULT_JOB_MARKET_PREFERENCE", raising=False)
    get_settings.cache_clear()

    with _isolated_api_client() as (client, _session_factory):
        created = client.post(
            "/api/v1/users",
            json={
                "email": "  Priya.Nair@Example.COM ",
                "full_name": "  Priya Nair  ",
                "job_market": " INDIA ",
            },
        )
        assert created.status_code == 201
        body = created.json()
        assert body["email"] == "priya.nair@example.com"
        assert body["full_name"] == "Priya Nair"
        assert body["email_verified"] is False
        assert body["account_status"] == "active"
        assert body["profile"]["user_id"] == body["id"]
        assert body["profile"]["job_market"] == "india"

        for email, market, expected in (
            ("global.user@example.com", "global", "global"),
            ("both.user@example.com", "both", "both"),
            ("default.omitted@example.com", None, "both"),
        ):
            payload: dict[str, object] = {"email": email, "full_name": "Market User"}
            if market is not None:
                payload["job_market"] = market
            res = client.post("/api/v1/users", json=payload)
            assert res.status_code == 201
            assert res.json()["profile"]["job_market"] == expected

        monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "global")
        get_settings.cache_clear()
        configured_default = client.post(
            "/api/v1/users",
            json={"email": "cfg.default@example.com", "full_name": "Config Default"},
        )
        assert configured_default.status_code == 201
        assert configured_default.json()["profile"]["job_market"] == "global"

        dup = client.post(
            "/api/v1/users",
            json={
                "email": "  PRIYA.NAIR@EXAMPLE.COM  ",
                "full_name": "Duplicate User",
            },
        )
        assert dup.status_code == 409
        assert dup.json() == {"detail": "An account with this email already exists."}

        for bad_payload in (
            {"email": "not-an-email", "full_name": "Valid User"},
            {"email": "ok@example.com", "full_name": "   "},
            {"email": "ok@example.com", "full_name": "Valid\x00User"},
            {"email": "ok@example.com", "full_name": "Valid User", "job_market": "eu"},
            {
                "email": "ok@example.com",
                "full_name": "Valid User",
                "account_status": "suspended",
            },
        ):
            invalid_res = client.post("/api/v1/users", json=bad_payload)
            assert invalid_res.status_code == 422


def test_get_user_endpoint_success_missing_invalid_uuid_and_inactive() -> None:
    """Verify GET /api/v1/users/{user_id} returns 200, 404, 422, and 403 appropriately."""
    with _isolated_api_client() as (client, session_factory):
        created = _create_user_via_api(client, email="active@example.com", job_market="india")
        user_id = created["id"]

        fetched = client.get(f"/api/v1/users/{user_id}")
        assert fetched.status_code == 200
        fetched_body = fetched.json()
        assert {k: v for k, v in fetched_body.items() if k not in {"created_at", "updated_at"}} == {
            k: v for k, v in created.items() if k not in {"created_at", "updated_at"}
        }
        assert _naive_utc(fetched_body["created_at"]) == _naive_utc(created["created_at"])
        assert _naive_utc(fetched_body["updated_at"]) == _naive_utc(created["updated_at"])

        missing = client.get(f"/api/v1/users/{uuid.uuid4()}")
        assert missing.status_code == 404
        assert missing.json() == {"detail": "User was not found."}

        invalid_uuid = client.get("/api/v1/users/not-a-uuid")
        assert invalid_uuid.status_code == 422

        with session_factory() as db:
            user = db.get(User, uuid.UUID(user_id))
            assert user is not None
            user.account_status = AccountStatus.INACTIVE.value
            db.commit()

        inactive_res = client.get(f"/api/v1/users/{user_id}")
        assert inactive_res.status_code == 403
        assert inactive_res.json() == {"detail": "User account is not active."}

        with session_factory() as db:
            user = db.get(User, uuid.UUID(user_id))
            assert user is not None
            user.account_status = AccountStatus.SUSPENDED.value
            db.commit()

        suspended_res = client.get(f"/api/v1/users/{user_id}")
        assert suspended_res.status_code == 403
        assert suspended_res.json() == {"detail": "User account is not active."}


def test_patch_user_profile_partial_updates_validation_and_timestamps() -> None:
    """Verify PATCH /api/v1/users/{user_id}/profile rules, errors, and updated_at."""
    with _isolated_api_client() as (client, session_factory):
        created = _create_user_via_api(
            client, email="profile.user@example.com", full_name="Aarav Mehta", job_market="india"
        )
        user_id = created["id"]

        first_patch = client.patch(
            f"/api/v1/users/{user_id}/profile",
            json={
                "country": "India",
                "city": "Hyderabad",
                "qualification": "B.Tech",
                "specialization": "Computer Science",
                "graduation_year": 2025,
                "experience_type": "fresher",
                "current_role": "Backend Intern",
                "job_market": "both",
                "weekly_hours": "12.5",
                "learning_budget": "15000.00",
                "budget_currency": " inr ",
                "learning_style": "hands_on",
            },
        )
        assert first_patch.status_code == 200
        patched = first_patch.json()
        assert _naive_utc(patched["updated_at"]) == _naive_utc(created["updated_at"])
        assert patched["profile"]["country"] == "India"
        assert patched["profile"]["city"] == "Hyderabad"
        assert patched["profile"]["job_market"] == "both"
        assert patched["profile"]["weekly_hours"] == "12.5"
        assert patched["profile"]["learning_budget"] == "15000.00"
        assert patched["profile"]["budget_currency"] == "INR"

        # Second partial patch preserves omitted fields and keeps User.updated_at unchanged
        second_patch = client.patch(
            f"/api/v1/users/{user_id}/profile",
            json={"city": "Bengaluru", "job_market": "global"},
        )
        assert second_patch.status_code == 200
        second_body = second_patch.json()
        assert second_body["updated_at"] == patched["updated_at"]
        assert _naive_utc(second_body["updated_at"]) == _naive_utc(created["updated_at"])
        assert second_body["full_name"] == "Aarav Mehta"
        assert second_body["profile"]["city"] == "Bengaluru"
        assert second_body["profile"]["job_market"] == "global"
        assert second_body["profile"]["country"] == "India"
        assert second_body["profile"]["qualification"] == "B.Tech"
        assert second_body["profile"]["weekly_hours"] == "12.5"
        assert second_body["profile"]["learning_budget"] == "15000.00"
        assert second_body["profile"]["budget_currency"] == "INR"

        for bad_patch in (
            {"weekly_hours": "abc"},
            {"weekly_hours": {}},
            {"weekly_hours": "168.5"},
            {"learning_budget": "abc"},
            {"learning_budget": {}},
            {"learning_budget": "-1.00"},
            {"country": "India\x00"},
            {"city": "Bengaluru\n"},
            {"qualification": "\tB.Tech"},
            {"specialization": "Computer\rScience"},
            {"current_role": "Backend\x7fIntern"},
            {"experience_type": "fresher\n"},
            {"learning_style": "hands\ton"},
            {"full_name": "Aarav\x00Mehta"},
            {"full_name": None},
            {"job_market": None},
            {"job_market": "apac"},
            {"budget_currency": "US"},
            {"unexpected": "field"},
        ):
            bad_res = client.patch(f"/api/v1/users/{user_id}/profile", json=bad_patch)
            assert bad_res.status_code == 422

        # Clearing optional profile fields via null or blank strings preserves unrelated fields
        clear_patch = client.patch(
            f"/api/v1/users/{user_id}/profile",
            json={
                "city": None,
                "current_role": "",
                "learning_style": "   ",
                "country": "  São Paulo  ",
            },
        )
        assert clear_patch.status_code == 200
        cleared_body = clear_patch.json()
        assert cleared_body["updated_at"] == patched["updated_at"]
        assert cleared_body["profile"]["city"] is None
        assert cleared_body["profile"]["current_role"] is None
        assert cleared_body["profile"]["learning_style"] is None
        assert cleared_body["profile"]["country"] == "São Paulo"
        assert cleared_body["profile"]["qualification"] == "B.Tech"
        assert cleared_body["profile"]["job_market"] == "global"
        assert cleared_body["profile"]["weekly_hours"] == "12.5"
        assert cleared_body["profile"]["learning_budget"] == "15000.00"
        assert cleared_body["profile"]["budget_currency"] == "INR"

        missing_res = client.patch(
            f"/api/v1/users/{uuid.uuid4()}/profile", json={"city": "Pune"}
        )
        assert missing_res.status_code == 404

        with session_factory() as db:
            user = db.get(User, uuid.UUID(user_id))
            assert user is not None
            user.account_status = AccountStatus.INACTIVE.value
            db.commit()

        inactive_patch = client.patch(
            f"/api/v1/users/{user_id}/profile", json={"city": "Pune"}
        )
        assert inactive_patch.status_code == 403
        assert inactive_patch.json() == {"detail": "User account is not active."}


def test_application_exception_handlers_and_main_app_health_isolation(
    monkeypatch,
) -> None:
    """Verify domain/DB error mapping sanitization and main app isolation."""
    isolated_app = create_internal_users_app()
    users_router_module = importlib.import_module("app.modules.users.router")

    # Verify domain InvalidInputError and base ServiceError map to 422 and sanitized 500
    monkeypatch.setattr(
        users_router_module,
        "create_user_with_profile",
        MagicMock(side_effect=InvalidInputError("Simulated invalid service input.")),
    )
    failing_session = MagicMock()
    isolated_app.dependency_overrides[get_db] = lambda: failing_session
    try:
        with TestClient(isolated_app) as client:
            res_422 = client.post(
                "/api/v1/users",
                json={"email": "u@example.com", "full_name": "Test User"},
            )
            assert res_422.status_code == 422
            assert res_422.json() == {"detail": "Simulated invalid service input."}

        monkeypatch.setattr(
            users_router_module,
            "create_user_with_profile",
            MagicMock(side_effect=ServiceError("internal trace should not leak")),
        )
        with TestClient(isolated_app) as client:
            res_service_500 = client.post(
                "/api/v1/users",
                json={"email": "u@example.com", "full_name": "Test User"},
            )
            assert res_service_500.status_code == 500
            assert res_service_500.json() == {
                "detail": "An internal service error occurred."
            }
            assert "internal trace" not in res_service_500.text

        monkeypatch.setattr(
            users_router_module,
            "get_user_with_profile",
            MagicMock(
                side_effect=OperationalError(
                    "SELECT 1",
                    {},
                    Exception(
                        "postgresql://careerpilot:super_secret_pw@localhost:5432/careerpilot_ai"
                    ),
                )
            ),
        )
        with TestClient(isolated_app) as client:
            res_db_500 = client.get(f"/api/v1/users/{uuid.uuid4()}")
            assert res_db_500.status_code == 500
            assert res_db_500.json() == {"detail": "An internal database error occurred."}
            assert "super_secret_pw" not in res_db_500.text
    finally:
        isolated_app.dependency_overrides.clear()

    # Main public FastAPI app retains health routes and does not expose internal /users routes
    with TestClient(main_app) as main_client:
        health = main_client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json() == {
            "application": "CareerPilot AI API",
            "status": "ok",
            "api_version": "v1",
        }
        assert main_client.get(f"/api/v1/users/{uuid.uuid4()}").status_code == 404
        assert (
            main_client.post(
                "/api/v1/users",
                json={"email": "x@example.com", "full_name": "X"},
            ).status_code
            == 404
        )
