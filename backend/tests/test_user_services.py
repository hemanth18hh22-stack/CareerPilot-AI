import sys
import uuid
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.database import Base
from app.models import (
    AccountStatus,
    CareerRecommendation,
    CareerRole,
    JobMarket,
    LearningPath,
    SkillGapAnalysis,
    User,
    UserProfile,
)
from app.schemas import UserProfileCreate, UserProfileUpdate
from app.services.exceptions import (
    DuplicateEmailError,
    InactiveAccountError,
    InvalidInputError,
    UserNotFoundError,
)
from app.services.user_service import (
    create_user_with_profile,
    get_user_with_profile,
    resolve_job_market,
    update_user_profile,
)


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    """Keep cached settings isolated across tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _create_sqlite_session_factory() -> tuple:
    """Create an isolated in-memory SQLite engine and sessionmaker."""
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
    factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    return engine, factory


def test_create_user_and_profile_defaults_and_normalization(monkeypatch) -> None:
    """Verify user and profile creation normalizes email/name and uses default market."""
    monkeypatch.delenv("DEFAULT_JOB_MARKET_PREFERENCE", raising=False)
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            user = create_user_with_profile(
                db,
                email="  Alice.Dev@Example.COM  ",
                full_name="  Alice Sharma  ",
                commit=True,
            )

            assert user.id is not None
            assert user.email == "alice.dev@example.com"
            assert user.full_name == "Alice Sharma"
            assert user.email_verified is False
            assert user.account_status == AccountStatus.ACTIVE.value
            assert user.profile is not None
            assert user.profile.user_id == user.id
            assert user.profile.job_market == JobMarket.BOTH.value
    finally:
        engine.dispose()


def test_job_market_resolution_and_explicit_preferences(monkeypatch) -> None:
    """Verify India, Global, Both resolution, config default override, and invalid values."""
    monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "india")
    get_settings.cache_clear()
    assert resolve_job_market(None) == "india"
    assert resolve_job_market(JobMarket.GLOBAL) == "global"
    assert resolve_job_market("  BOTH ") == "both"

    with pytest.raises(InvalidInputError):
        resolve_job_market("europe")
    with pytest.raises(InvalidInputError):
        resolve_job_market(123)  # type: ignore[arg-type]

    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            u_default = create_user_with_profile(
                db,
                email="default@example.com",
                full_name="Default User",
                commit=True,
            )
            u_global = create_user_with_profile(
                db,
                email="global@example.com",
                full_name="Global User",
                job_market=" GLOBAL ",
                profile=UserProfileCreate(
                    country="India",
                    city="Bengaluru",
                    weekly_hours=Decimal("12.5"),
                    learning_budget=Decimal("15000.00"),
                    budget_currency="inr",
                    graduation_year=2025,
                ),
                commit=True,
            )
            assert u_default.profile.job_market == "india"
            assert u_global.profile.job_market == "global"
            assert u_global.profile.budget_currency == "INR"
            assert u_global.profile.weekly_hours == Decimal("12.5")
    finally:
        engine.dispose()


def test_invalid_inputs_raise_invalid_input_error() -> None:
    """Verify email, full_name, numeric, and schema errors map cleanly to InvalidInputError."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            for bad_email in ("", "not-an-email", "a@b", "bad..dot@example.com"):
                with pytest.raises(InvalidInputError):
                    create_user_with_profile(
                        db, email=bad_email, full_name="Valid Name"
                    )

            for bad_name in (
                "",
                "   ",
                "A" * 151,
                "\x00",
                "Alice\x00Sharma",
                "Alice\nSharma",
                "\nAlice",
                "Alice\rSharma",
                "\tAlice",
                "Alice\x7fSharma",
                "Alice\x1bSharma",
            ):
                with pytest.raises(InvalidInputError):
                    create_user_with_profile(
                        db, email="valid@example.com", full_name=bad_name
                    )

            unicode_user = create_user_with_profile(
                db,
                email="unicode@example.com",
                full_name="  आर्यन शर्मा  ",
                commit=True,
            )
            assert unicode_user.full_name == "आर्यन शर्मा"
            assert unicode_user.profile.job_market == JobMarket.BOTH.value

            user = create_user_with_profile(
                db, email="valid@example.com", full_name="Valid User", commit=True
            )

            for bad_decimal in ("abc", "", "   ", {}, [], True, float("nan"), float("inf")):
                with pytest.raises(ValidationError):
                    UserProfileCreate(weekly_hours=bad_decimal)  # type: ignore[arg-type]
                with pytest.raises(ValidationError):
                    UserProfileCreate(learning_budget=bad_decimal)  # type: ignore[arg-type]

            for text_field in (
                "country",
                "city",
                "qualification",
                "specialization",
                "current_role",
                "experience_type",
                "learning_style",
            ):
                for bad_text in (
                    "bad\x00value",
                    "bad\nvalue",
                    "\nleading",
                    "trailing\r",
                    "\ttab",
                    "bad\tvalue",
                    "bad\x7fvalue",
                ):
                    with pytest.raises(ValidationError):
                        UserProfileCreate(**{text_field: bad_text})
                    with pytest.raises(InvalidInputError):
                        update_user_profile(
                            db, user_id=user.id, updates={text_field: bad_text}
                        )

            for bad_updates in (
                {"weekly_hours": Decimal("-0.5")},
                {"weekly_hours": Decimal("168.5")},
                {"weekly_hours": Decimal("10.25")},
                {"weekly_hours": "abc"},
                {"weekly_hours": {}},
                {"learning_budget": Decimal("-1.00")},
                {"learning_budget": "abc"},
                {"learning_budget": {}},
                {"budget_currency": "US"},
                {"graduation_year": 1940},
                {"graduation_year": True},
                {"job_market": None},
                {"full_name": None},
                {"full_name": "Valid\x00Name"},
                {"full_name": "Valid\nName"},
                {"full_name": "\tValidName"},
                {"full_name": "Valid\x7fName"},
                {"account_status": "suspended"},
            ):
                with pytest.raises(InvalidInputError):
                    update_user_profile(db, user_id=user.id, updates=bad_updates)

            # Valid numeric/string decimal inputs and trimmed Unicode profile text still succeed
            valid_profile = UserProfileCreate(
                country="  India  ",
                city="  São Paulo  ",
                current_role="  Développeur Backend  ",
                weekly_hours="12.5",  # type: ignore[arg-type]
                learning_budget="2500.50",  # type: ignore[arg-type]
                budget_currency=" inr ",
                job_market="both",
            )
            assert valid_profile.country == "India"
            assert valid_profile.city == "São Paulo"
            assert valid_profile.current_role == "Développeur Backend"
            assert valid_profile.weekly_hours == Decimal("12.5")
            assert valid_profile.learning_budget == Decimal("2500.50")
            assert valid_profile.budget_currency == "INR"
            assert valid_profile.job_market is JobMarket.BOTH
    finally:
        engine.dispose()


def test_duplicate_email_rejected_and_integrity_error_handled(monkeypatch) -> None:
    """Verify duplicate normalized emails raise DuplicateEmailError cleanly."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            create_user_with_profile(
                db,
                email="dup@example.com",
                full_name="First User",
                commit=True,
            )

            with pytest.raises(DuplicateEmailError):
                create_user_with_profile(
                    db,
                    email="  DUP@EXAMPLE.COM ",
                    full_name="Second User",
                    commit=True,
                )

            # Simulate concurrent unique constraint race after pre-check passes
            monkeypatch.setattr(db, "scalar", lambda *args, **kwargs: None)
            with pytest.raises(DuplicateEmailError):
                create_user_with_profile(
                    db,
                    email="dup@example.com",
                    full_name="Race User",
                    commit=True,
                )
    finally:
        engine.dispose()


def test_transaction_ownership_and_rollback_behavior(monkeypatch) -> None:
    """Verify commit=False preserves caller transaction and commit=True rolls back failures."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        # 1. Caller-owned transaction (commit=False) rolls back cleanly when caller fails
        with session_factory() as db:
            user = create_user_with_profile(
                db,
                email="tx@example.com",
                full_name="TX User",
                commit=False,
            )
            assert user.id is not None
            # Visible inside same transaction before commit
            assert db.scalar(select(User).where(User.email == "tx@example.com")) is not None

            # Caller simulates downstream failure and rolls back
            db.rollback()

        with session_factory() as verify_db:
            assert verify_db.scalars(select(User)).all() == []
            assert verify_db.scalars(select(UserProfile)).all() == []

        # 2. Caller-owned transaction (commit=False) never calls db.commit(), and rolls back on close if uncommitted
        with session_factory() as db:
            commit_calls = 0
            orig_commit = db.commit

            def _counting_commit() -> None:
                nonlocal commit_calls
                commit_calls += 1
                orig_commit()

            monkeypatch.setattr(db, "commit", _counting_commit)
            create_user_with_profile(
                db,
                email="uncommitted@example.com",
                full_name="Uncommitted User",
                commit=False,
            )
            assert db.in_transaction() is True
            assert commit_calls == 0

        with session_factory() as verify_db:
            assert (
                verify_db.scalar(
                    select(User).where(User.email == "uncommitted@example.com")
                )
                is None
            )

        with session_factory() as db:
            create_user_with_profile(
                db,
                email="committed@example.com",
                full_name="Committed User",
                commit=False,
            )
            db.commit()

        with session_factory() as verify_db:
            saved = verify_db.scalar(
                select(User).where(User.email == "committed@example.com")
            )
            assert saved is not None and saved.profile is not None

        # 3. Service-owned transaction (commit=True) rolls back on unexpected DB error
        with session_factory() as db:
            def _boom():
                raise IntegrityError("stmt", {}, Exception("unexpected fk failure"))

            monkeypatch.setattr(db, "commit", _boom)
            with pytest.raises(IntegrityError):
                create_user_with_profile(
                    db,
                    email="boom@example.com",
                    full_name="Boom User",
                    commit=True,
                )

        with session_factory() as verify_db:
            assert (
                verify_db.scalar(select(User).where(User.email == "boom@example.com"))
                is None
            )
    finally:
        engine.dispose()


def test_partial_profile_update_preserves_omitted_fields_and_history() -> None:
    """Verify partial updates keep omitted fields and never mutate historical guidance rows."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            user = create_user_with_profile(
                db,
                email="learner@example.com",
                full_name="Learner One",
                job_market="india",
                profile=UserProfileCreate(
                    country="India",
                    city="Hyderabad",
                    qualification="B.Tech",
                    weekly_hours=Decimal("10.0"),
                    learning_budget=Decimal("5000.00"),
                    budget_currency="INR",
                    learning_style="hands_on",
                ),
                commit=True,
            )

            role = CareerRole(slug="backend-dev", title="Backend Developer", domain="eng")
            db.add(role)
            db.commit()

            rec = CareerRecommendation(
                user=user,
                role=role,
                run_id=uuid.uuid4(),
                match_score=Decimal("88.00"),
                skill_match_score=Decimal("85.00"),
                rank=1,
                job_market=JobMarket.INDIA.value,
            )
            gap = SkillGapAnalysis(
                user=user,
                role=role,
                job_market=JobMarket.INDIA.value,
            )
            path = LearningPath(
                user=user,
                role=role,
                job_market=JobMarket.INDIA.value,
                title="India Backend Path",
            )
            db.add_all([rec, gap, path])
            db.commit()

            # Update only full_name, city, and job_market
            updated = update_user_profile(
                db,
                user_id=user.id,
                updates=UserProfileUpdate(
                    full_name="Learner Updated",
                    city="Pune",
                    job_market=JobMarket.GLOBAL,
                ),
                commit=True,
            )

            assert updated.full_name == "Learner Updated"
            assert updated.profile.city == "Pune"
            assert updated.profile.job_market == "global"
            # Omitted profile fields remain preserved
            assert updated.profile.country == "India"
            assert updated.profile.qualification == "B.Tech"
            assert updated.profile.weekly_hours == Decimal("10.0")
            assert updated.profile.learning_budget == Decimal("5000.00")
            assert updated.profile.budget_currency == "INR"
            assert updated.profile.learning_style == "hands_on"

            # Historical records keep their original job_market unchanged
            db.refresh(rec)
            db.refresh(gap)
            db.refresh(path)
            assert rec.job_market == "india"
            assert gap.job_market == "india"
            assert path.job_market == "india"

            # Profile-only updates intentionally leave User.updated_at unchanged
            updated_at_before = updated.updated_at
            profile_only = update_user_profile(
                db,
                user_id=user.id,
                updates={"city": "Bengaluru", "weekly_hours": "15.0"},
                commit=True,
            )
            assert profile_only.profile.city == "Bengaluru"
            assert profile_only.profile.weekly_hours == Decimal("15.0")
            assert profile_only.updated_at == updated_at_before

            # Clearing optional fields with None or empty string preserves omitted fields & updated_at
            cleared = update_user_profile(
                db,
                user_id=user.id,
                updates={"city": None, "learning_style": ""},
                commit=True,
            )
            assert cleared.profile.city is None
            assert cleared.profile.learning_style is None
            assert cleared.profile.country == "India"
            assert cleared.profile.qualification == "B.Tech"
            assert cleared.profile.job_market == "global"
            assert cleared.profile.weekly_hours == Decimal("15.0")
            assert cleared.profile.learning_budget == Decimal("5000.00")
            assert cleared.profile.budget_currency == "INR"
            assert cleared.updated_at == updated_at_before
    finally:
        engine.dispose()


def test_missing_and_inactive_users_handling() -> None:
    """Verify missing users and inactive/suspended accounts are rejected when active_only=True."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            with pytest.raises(UserNotFoundError):
                get_user_with_profile(db, user_id=uuid.uuid4())
            with pytest.raises(UserNotFoundError):
                update_user_profile(
                    db, user_id=uuid.uuid4(), updates={"city": "Delhi"}
                )

            inactive_user = create_user_with_profile(
                db,
                email="inactive@example.com",
                full_name="Inactive User",
                commit=True,
            )
            inactive_user.account_status = AccountStatus.INACTIVE.value
            db.commit()

            suspended_user = create_user_with_profile(
                db,
                email="suspended@example.com",
                full_name="Suspended User",
                commit=True,
            )
            suspended_user.account_status = AccountStatus.SUSPENDED.value
            db.commit()

            for uid in (inactive_user.id, suspended_user.id):
                with pytest.raises(InactiveAccountError):
                    get_user_with_profile(db, user_id=uid, active_only=True)
                with pytest.raises(InactiveAccountError):
                    update_user_profile(
                        db,
                        user_id=uid,
                        updates={"city": "Mumbai"},
                        active_only=True,
                    )

            loaded = get_user_with_profile(
                db, user_id=inactive_user.id, active_only=False
            )
            assert loaded.account_status == AccountStatus.INACTIVE.value
    finally:
        engine.dispose()
