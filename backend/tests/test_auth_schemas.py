import hashlib
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from pydantic import ValidationError

from app.models import (
    AccountStatus,
    AuthIdentity,
    AuthProvider,
    AuthSession,
    JobMarket,
    User,
    UserProfile,
)
from app.schemas import (
    AuthIdentityResponse,
    AuthLoginRequest,
    AuthLogoutResponse,
    AuthRegisterRequest,
    AuthResponse,
    AuthSessionResponse,
)


def test_auth_register_request_normalization_and_job_markets() -> None:
    """Verify registration schema normalizes email/name and preserves password & JobMarket."""
    req = AuthRegisterRequest(
        email="  Alice.Dev@Example.COM ",
        full_name="  Alice Verma  ",
        password="  S3curePass! ",
        job_market=" INDIA ",
    )
    assert req.email == "alice.dev@example.com"
    assert req.full_name == "Alice Verma"
    # Password whitespace is intentionally preserved (not stripped)
    assert req.password == "  S3curePass! "
    assert req.job_market is JobMarket.INDIA
    assert "S3curePass" not in repr(req)

    for market, expected in (
        ("global", JobMarket.GLOBAL),
        ("both", JobMarket.BOTH),
        (None, None),
    ):
        item = AuthRegisterRequest(
            email="u@example.com",
            full_name="User One",
            password="ValidPassword123",
            job_market=market,
        )
        assert item.job_market is expected

    unicode_req = AuthRegisterRequest(
        email="jose@example.com",
        full_name="  José García  ",
        password="ValidPassword123",
    )
    assert unicode_req.full_name == "José García"


def test_auth_request_schemas_reject_invalid_inputs_and_extra_fields() -> None:
    """Verify invalid emails, weak/blank passwords, invalid markets, and extra fields fail."""
    with pytest.raises(ValidationError):
        AuthRegisterRequest(
            email="not-an-email",
            full_name="Valid",
            password="ValidPassword123",
        )

    for bad_name in (
        "Valid\x00User",
        "\x00",
        "Alice\nVerma",
        "\nAlice",
        "Alice\r",
        "\tAlice",
        "Alice\tVerma",
        "Alice\x7fVerma",
        "\x1fAlice",
    ):
        with pytest.raises(ValidationError):
            AuthRegisterRequest(
                email="u@example.com",
                full_name=bad_name,
                password="ValidPassword123",
            )

    for bad_password in ("short", "        ", "valid\x00pass", "x" * 129, 12345678):
        with pytest.raises(ValidationError):
            AuthRegisterRequest(
                email="u@example.com",
                full_name="Valid User",
                password=bad_password,  # type: ignore[arg-type]
            )

    with pytest.raises(ValidationError):
        AuthRegisterRequest(
            email="u@example.com",
            full_name="Valid User",
            password="ValidPassword123",
            job_market="europe",  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError):
        AuthRegisterRequest(
            email="u@example.com",
            full_name="Valid User",
            password="ValidPassword123",
            account_status="suspended",  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        AuthLoginRequest(
            email="u@example.com",
            password="   ",
        )

    with pytest.raises(ValidationError):
        AuthLoginRequest(
            email="u@example.com",
            password="ValidPassword123",
            extra_field="unexpected",  # type: ignore[call-arg]
        )


def test_auth_login_request_accepts_legacy_short_and_normalizes_email() -> None:
    """Verify login schema normalizes email without enforcing registration password rules."""
    login = AuthLoginRequest(
        email="  User@Example.COM ",
        password="a",
    )
    assert login.email == "user@example.com"
    assert login.password == "a"
    assert "password='a'" not in repr(login)


def test_auth_response_schemas_exclude_sensitive_internal_fields() -> None:
    """Verify public response schemas never expose token_hash, password_hash, or PII metadata."""
    now = datetime.now(timezone.utc)
    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        email="public@example.com",
        full_name="Public User",
        email_verified=False,
        account_status=AccountStatus.ACTIVE.value,
        created_at=now,
        updated_at=now,
    )
    user.profile = UserProfile(
        user_id=user_id,
        job_market=JobMarket.BOTH.value,
    )
    identity = AuthIdentity(
        id=uuid.uuid4(),
        user_id=user_id,
        provider=AuthProvider.EMAIL_PASSWORD.value,
        provider_subject="public@example.com",
        password_hash="$argon2id$secret-hash-must-not-leak",
        is_primary=True,
        last_login_at=now,
        created_at=now,
        updated_at=now,
    )
    auth_session = AuthSession(
        id=uuid.uuid4(),
        user_id=user_id,
        identity_id=identity.id,
        token_hash=hashlib.sha256(b"secret-session-token").hexdigest(),
        ip_address="192.0.2.10",
        user_agent="TestBrowser/1.0",
        expires_at=now + timedelta(days=7),
        last_seen_at=now,
        created_at=now,
    )

    session_dto = AuthSessionResponse.model_validate(auth_session)
    session_dump = session_dto.model_dump()
    assert set(session_dump.keys()) == {"id", "expires_at", "last_seen_at", "created_at"}
    for hidden_key in ("token_hash", "user_id", "identity_id", "ip_address", "user_agent"):
        assert hidden_key not in session_dump

    identity_dto = AuthIdentityResponse.model_validate(identity)
    identity_dump = identity_dto.model_dump()
    assert set(identity_dump.keys()) == {"id", "provider", "is_primary", "last_login_at"}
    assert "password_hash" not in identity_dump
    assert "provider_subject" not in identity_dump

    auth_dto = AuthResponse.model_validate({"user": user, "session": auth_session})
    serialized_json = auth_dto.model_dump_json()
    assert "$argon2id$" not in serialized_json
    assert auth_session.token_hash not in serialized_json
    assert "192.0.2.10" not in serialized_json
    assert "TestBrowser" not in serialized_json
    assert auth_dto.user.profile is not None
    assert auth_dto.user.profile.job_market is JobMarket.BOTH

    logout_dto = AuthLogoutResponse()
    assert logout_dto.model_dump() == {
        "status": "ok",
        "logged_out": True,
        "revoked_sessions": 1,
    }
