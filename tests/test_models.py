import uuid
from decimal import Decimal
from pathlib import Path
from time import sleep

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    create_engine,
    event,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

import app.models  # noqa: F401
from app.database import Base
from app.models import AccountStatus, JobMarket, User, UserProfile


def _create_sqlite_session() -> tuple:
    """Create an isolated in-memory SQLite engine with foreign keys enabled."""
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
    return engine, Session(engine)


def test_models_registered_in_base_metadata() -> None:
    """Verify User and UserProfile tables are registered for Alembic discovery."""
    assert {"users", "user_profiles"}.issubset(Base.metadata.tables.keys())


def test_user_model_schema_constraints_and_defaults() -> None:
    """Verify User columns, types, nullability, defaults, and constraints."""
    table = User.__table__
    expected_columns = [
        "id",
        "email",
        "full_name",
        "email_verified",
        "account_status",
        "created_at",
        "updated_at",
    ]
    assert list(table.columns.keys()) == expected_columns

    assert isinstance(table.c.id.type, Uuid)
    assert table.c.id.primary_key is True
    assert table.c.id.nullable is False

    assert isinstance(table.c.email.type, String)
    assert table.c.email.type.length == 254
    assert table.c.email.nullable is False

    assert isinstance(table.c.full_name.type, String)
    assert table.c.full_name.type.length == 150
    assert table.c.full_name.nullable is False

    assert isinstance(table.c.email_verified.type, Boolean)
    assert table.c.email_verified.nullable is False
    assert table.c.email_verified.default.arg is False

    assert isinstance(table.c.account_status.type, String)
    assert table.c.account_status.type.length == 20
    assert table.c.account_status.nullable is False
    assert table.c.account_status.default.arg == "active"

    assert isinstance(table.c.created_at.type, DateTime)
    assert table.c.created_at.type.timezone is True
    assert table.c.created_at.nullable is False

    assert isinstance(table.c.updated_at.type, DateTime)
    assert table.c.updated_at.type.timezone is True
    assert table.c.updated_at.nullable is False
    assert table.c.updated_at.onupdate is not None

    assert table.primary_key.name == "pk_users"
    unique_names = {
        c.name for c in table.constraints if isinstance(c, UniqueConstraint)
    }
    assert "uq_users_email" in unique_names

    check_constraints = {
        c.name: str(c.sqltext)
        for c in table.constraints
        if isinstance(c, CheckConstraint)
    }
    assert "ck_users_account_status" in check_constraints
    for status in ("active", "inactive", "suspended"):
        assert status in check_constraints["ck_users_account_status"]


def test_user_profile_model_schema_constraints_and_defaults() -> None:
    """Verify UserProfile columns, types, FK cascade, and job_market constraints."""
    table = UserProfile.__table__
    expected_columns = [
        "user_id",
        "country",
        "city",
        "qualification",
        "specialization",
        "graduation_year",
        "experience_type",
        "current_role",
        "job_market",
        "weekly_hours",
        "learning_budget",
        "budget_currency",
        "learning_style",
    ]
    assert list(table.columns.keys()) == expected_columns

    assert isinstance(table.c.user_id.type, Uuid)
    assert table.c.user_id.primary_key is True
    assert table.c.user_id.nullable is False
    assert table.primary_key.name == "pk_user_profiles"

    fks = list(table.c.user_id.foreign_keys)
    assert len(fks) == 1
    assert fks[0].target_fullname == "users.id"
    assert fks[0].ondelete == "CASCADE"
    assert fks[0].constraint is not None
    assert fks[0].constraint.name == "fk_user_profiles_user_id_users"

    assert isinstance(table.c.country.type, String) and table.c.country.type.length == 100
    assert isinstance(table.c.city.type, String) and table.c.city.type.length == 100
    assert isinstance(table.c.qualification.type, String) and table.c.qualification.type.length == 100
    assert isinstance(table.c.specialization.type, String) and table.c.specialization.type.length == 150
    assert isinstance(table.c.graduation_year.type, SmallInteger)
    assert isinstance(table.c.experience_type.type, String) and table.c.experience_type.type.length == 50
    assert isinstance(table.c.current_role.type, String) and table.c.current_role.type.length == 150
    assert isinstance(table.c.job_market.type, String) and table.c.job_market.type.length == 10
    assert isinstance(table.c.weekly_hours.type, Numeric)
    assert (table.c.weekly_hours.type.precision, table.c.weekly_hours.type.scale) == (4, 1)
    assert isinstance(table.c.learning_budget.type, Numeric)
    assert (table.c.learning_budget.type.precision, table.c.learning_budget.type.scale) == (12, 2)
    assert isinstance(table.c.budget_currency.type, CHAR) and table.c.budget_currency.type.length == 3
    assert isinstance(table.c.learning_style.type, String) and table.c.learning_style.type.length == 50

    for nullable_col in (
        "country",
        "city",
        "qualification",
        "specialization",
        "graduation_year",
        "experience_type",
        "current_role",
        "weekly_hours",
        "learning_budget",
        "budget_currency",
        "learning_style",
    ):
        assert table.c[nullable_col].nullable is True

    assert table.c.job_market.nullable is False
    assert table.c.job_market.default.arg == "both"

    check_constraints = {
        c.name: str(c.sqltext)
        for c in table.constraints
        if isinstance(c, CheckConstraint)
    }
    assert "ck_user_profiles_job_market" in check_constraints
    for market in ("india", "global", "both"):
        assert market in check_constraints["ck_user_profiles_job_market"]


def test_one_to_one_relationship_defaults_update_and_cascade() -> None:
    """Verify UUID generation, defaults, updated_at updates, and 1:1 cascade delete."""
    assert User.profile.property.uselist is False
    assert UserProfile.user.property.uselist is False

    engine, session = _create_sqlite_session()
    try:
        user = User(email="ada@example.com", full_name="Ada Lovelace")
        profile = UserProfile(
            country="India",
            city="Bengaluru",
            weekly_hours=Decimal("12.5"),
            learning_budget=Decimal("15000.00"),
            budget_currency="INR",
        )
        user.profile = profile

        session.add(user)
        session.commit()
        session.refresh(user)
        session.refresh(profile)

        assert isinstance(user.id, uuid.UUID)
        assert profile.user_id == user.id
        assert user.email_verified is False
        assert user.account_status == AccountStatus.ACTIVE
        assert profile.job_market == JobMarket.BOTH
        assert user.created_at is not None
        assert user.updated_at is not None

        initial_updated_at = user.updated_at
        sleep(0.01)
        user.full_name = "Ada Byron"
        session.commit()
        session.refresh(user)
        assert user.updated_at > initial_updated_at

        for market in ("india", "global", "both"):
            profile.job_market = market
            session.commit()
            assert profile.job_market == market

        session.delete(user)
        session.commit()
        assert session.query(User).count() == 0
        assert session.query(UserProfile).count() == 0
    finally:
        session.close()
        engine.dispose()


def test_database_constraints_reject_invalid_values() -> None:
    """Verify UNIQUE and CHECK constraints reject invalid inputs."""
    engine, session = _create_sqlite_session()
    try:
        u1 = User(email="dup@example.com", full_name="User One")
        session.add(u1)
        session.commit()

        u2 = User(email="dup@example.com", full_name="User Two")
        session.add(u2)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        bad_status = User(
            email="badstatus@example.com",
            full_name="Bad Status",
            account_status="deleted",
        )
        session.add(bad_status)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        bad_market = User(
            email="badmarket@example.com",
            full_name="Bad Market",
            profile=UserProfile(job_market="europe"),
        )
        session.add(bad_market)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_postgresql_ddl_compilation() -> None:
    """Verify PostgreSQL-specific SQL compilation for users and user_profiles."""
    pg_dialect = postgresql.dialect()
    users_ddl = str(CreateTable(User.__table__).compile(dialect=pg_dialect))
    profiles_ddl = str(CreateTable(UserProfile.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in users_ddl
    assert "email VARCHAR(254) NOT NULL" in users_ddl
    assert "full_name VARCHAR(150) NOT NULL" in users_ddl
    assert "email_verified BOOLEAN DEFAULT false NOT NULL" in users_ddl
    assert "account_status VARCHAR(20) DEFAULT 'active' NOT NULL" in users_ddl
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in users_ddl
    assert "updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in users_ddl
    assert "CONSTRAINT pk_users PRIMARY KEY (id)" in users_ddl
    assert "CONSTRAINT uq_users_email UNIQUE (email)" in users_ddl
    assert (
        "CONSTRAINT ck_users_account_status CHECK (account_status IN ('active', 'inactive', 'suspended'))"
        in users_ddl
    )

    assert "user_id UUID NOT NULL" in profiles_ddl
    assert "graduation_year SMALLINT" in profiles_ddl
    assert '"current_role" VARCHAR(150)' in profiles_ddl
    assert "job_market VARCHAR(10) DEFAULT 'both' NOT NULL" in profiles_ddl
    assert "weekly_hours NUMERIC(4, 1)" in profiles_ddl
    assert "learning_budget NUMERIC(12, 2)" in profiles_ddl
    assert "budget_currency CHAR(3)" in profiles_ddl
    assert "CONSTRAINT pk_user_profiles PRIMARY KEY (user_id)" in profiles_ddl
    assert (
        "CONSTRAINT fk_user_profiles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE"
        in profiles_ddl
    )
    assert (
        "CONSTRAINT ck_user_profiles_job_market CHECK (job_market IN ('india', 'global', 'both'))"
        in profiles_ddl
    )


def test_alembic_discovers_models_and_env_imports_metadata() -> None:
    """Verify Alembic env.py wires Base.metadata and autogenerate sees both tables."""
    env_py = (
        Path(__file__).resolve().parents[1] / "backend" / "migrations" / "env.py"
    ).read_text(encoding="utf-8")
    assert "import app.models" in env_py
    assert "target_metadata = Base.metadata" in env_py

    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as conn:
            mc = MigrationContext.configure(conn)
            diff = compare_metadata(mc, Base.metadata)
        added_tables = {entry[1].name for entry in diff if entry[0] == "add_table"}
        assert {"users", "user_profiles"}.issubset(added_tables)
    finally:
        engine.dispose()


def test_models_exclude_credentials_and_embeddings() -> None:
    """Verify neither authentication credentials nor vector embeddings are on these models."""
    user_cols = set(User.__table__.columns.keys())
    profile_cols = set(UserProfile.__table__.columns.keys())
    assert not (user_cols & {"password", "password_hash", "hashed_password"})
    assert not (profile_cols & {"embedding", "vector", "profile_embedding"})


def test_additional_constraints_account_statuses_orphan_delete_and_precision() -> None:
    """Verify all account statuses, NOT NULL/FK rules, orphan delete, and numeric precision."""
    engine, session = _create_sqlite_session()
    try:
        user = User(
            email="full@example.com",
            full_name="Grace Hopper",
            profile=UserProfile(
                country="India",
                city="Hyderabad",
                qualification="B.Tech",
                specialization="Computer Science",
                graduation_year=2024,
                experience_type="fresher",
                current_role="Software Engineer",
                weekly_hours=Decimal("12.5"),
                learning_budget=Decimal("15000.50"),
                budget_currency="INR",
                learning_style="hands-on",
            ),
        )
        session.add(user)
        session.commit()
        session.refresh(user)

        assert user.profile is not None
        assert user.profile.graduation_year == 2024
        assert user.profile.weekly_hours == Decimal("12.5")
        assert user.profile.learning_budget == Decimal("15000.50")
        assert user.profile.budget_currency == "INR"

        for status in ("active", "inactive", "suspended"):
            user.account_status = status
            session.commit()
            assert user.account_status == status

        user.profile = None
        session.commit()
        assert session.query(UserProfile).count() == 0

        orphan_profile = UserProfile(user_id=uuid.uuid4())
        session.add(orphan_profile)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        missing_email = User(full_name="No Email")
        session.add(missing_email)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()
