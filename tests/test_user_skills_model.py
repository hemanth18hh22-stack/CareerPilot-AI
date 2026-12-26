from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from time import sleep

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Numeric,
    SmallInteger,
    String,
    Uuid,
    create_engine,
    event,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401
from app.database import Base
from app.models import Skill, SkillSource, User, UserSkill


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


def test_user_skill_registered_and_scoped() -> None:
    """Verify user_skills is registered and omits out-of-scope notes/history columns."""
    assert "user_skills" in Base.metadata.tables
    cols = list(UserSkill.__table__.columns.keys())
    assert cols == [
        "user_id",
        "skill_id",
        "proficiency_level",
        "years_experience",
        "source",
        "is_verified",
        "assessment_score",
        "last_assessed_at",
        "created_at",
        "updated_at",
    ]
    assert "notes" not in cols


def test_user_skill_schema_constraints_and_relationships() -> None:
    """Verify UserSkill types, composite PK, FKs, checks, index, and relationships."""
    table = UserSkill.__table__

    assert [col.name for col in table.primary_key.columns] == ["user_id", "skill_id"]
    assert table.primary_key.name == "pk_user_skills"

    fks = {fk.parent.name: fk for fk in table.foreign_keys}
    assert fks["user_id"].target_fullname == "users.id"
    assert fks["user_id"].ondelete == "CASCADE"
    assert fks["user_id"].constraint.name == "fk_user_skills_user_id_users"
    assert fks["skill_id"].target_fullname == "skills.id"
    assert fks["skill_id"].ondelete == "CASCADE"
    assert fks["skill_id"].constraint.name == "fk_user_skills_skill_id_skills"

    assert isinstance(table.c.user_id.type, Uuid)
    assert isinstance(table.c.skill_id.type, Uuid)
    assert isinstance(table.c.proficiency_level.type, SmallInteger)
    assert table.c.proficiency_level.nullable is False
    assert table.c.proficiency_level.default.arg == 1
    assert isinstance(table.c.years_experience.type, Numeric)
    assert (table.c.years_experience.type.precision, table.c.years_experience.type.scale) == (4, 1)
    assert table.c.years_experience.nullable is True
    assert isinstance(table.c.source.type, String) and table.c.source.type.length == 30
    assert table.c.source.nullable is False
    assert table.c.source.default.arg == "self_reported"
    assert isinstance(table.c.is_verified.type, Boolean)
    assert table.c.is_verified.nullable is False
    assert table.c.is_verified.default.arg is False
    assert isinstance(table.c.assessment_score.type, Numeric)
    assert (table.c.assessment_score.type.precision, table.c.assessment_score.type.scale) == (5, 2)
    assert table.c.assessment_score.nullable is True
    assert isinstance(table.c.last_assessed_at.type, DateTime)
    assert table.c.last_assessed_at.type.timezone is True
    assert table.c.last_assessed_at.nullable is True
    assert isinstance(table.c.created_at.type, DateTime) and table.c.created_at.type.timezone is True
    assert isinstance(table.c.updated_at.type, DateTime) and table.c.updated_at.type.timezone is True
    assert table.c.updated_at.onupdate is not None

    check_names = {c.name for c in table.constraints if isinstance(c, CheckConstraint)}
    assert {
        "ck_user_skills_proficiency_level",
        "ck_user_skills_years_experience",
        "ck_user_skills_source",
        "ck_user_skills_assessment_score",
    }.issubset(check_names)
    assert "ix_user_skills_skill_id" in {ix.name for ix in table.indexes}

    assert User.skills.property.back_populates == "user"
    assert User.skills.property.uselist is True
    assert User.skills.property.passive_deletes is True
    assert "delete-orphan" in User.skills.property.cascade

    assert Skill.user_links.property.back_populates == "skill"
    assert Skill.user_links.property.uselist is True
    assert Skill.user_links.property.passive_deletes is True
    assert "delete-orphan" in Skill.user_links.property.cascade


def test_user_skill_postgresql_ddl_and_alembic_discovery() -> None:
    """Verify PostgreSQL DDL compilation and Alembic autogenerate discovery."""
    pg_dialect = postgresql.dialect()
    ddl = str(CreateTable(UserSkill.__table__).compile(dialect=pg_dialect))

    assert "user_id UUID NOT NULL" in ddl
    assert "skill_id UUID NOT NULL" in ddl
    assert "proficiency_level SMALLINT DEFAULT 1 NOT NULL" in ddl
    assert "years_experience NUMERIC(4, 1)" in ddl
    assert "source VARCHAR(30) DEFAULT 'self_reported' NOT NULL" in ddl
    assert "is_verified BOOLEAN DEFAULT false NOT NULL" in ddl
    assert "assessment_score NUMERIC(5, 2)" in ddl
    assert "last_assessed_at TIMESTAMP WITH TIME ZONE" in ddl
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "CONSTRAINT pk_user_skills PRIMARY KEY (user_id, skill_id)" in ddl
    assert (
        "CONSTRAINT fk_user_skills_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE"
        in ddl
    )
    assert (
        "CONSTRAINT fk_user_skills_skill_id_skills FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE"
        in ddl
    )
    assert (
        "CONSTRAINT ck_user_skills_proficiency_level CHECK (proficiency_level BETWEEN 1 AND 5)"
        in ddl
    )
    assert "CONSTRAINT ck_user_skills_years_experience CHECK (years_experience >= 0)" in ddl
    assert (
        "CONSTRAINT ck_user_skills_source CHECK (source IN ('self_reported', 'resume_parsed', 'assessed', 'inferred'))"
        in ddl
    )
    assert (
        "CONSTRAINT ck_user_skills_assessment_score CHECK (assessment_score BETWEEN 0 AND 100)"
        in ddl
    )

    indexes = [str(CreateIndex(ix).compile(dialect=pg_dialect)) for ix in UserSkill.__table__.indexes]
    assert any("ix_user_skills_skill_id" in idx for idx in indexes)

    env_py = (
        Path(__file__).resolve().parents[1] / "backend" / "migrations" / "env.py"
    ).read_text(encoding="utf-8")
    assert "import app.models" in env_py
    assert "target_metadata = Base.metadata" in env_py

    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        added_tables = {entry[1].name for entry in diff if entry[0] == "add_table"}
        assert "user_skills" in added_tables
    finally:
        engine.dispose()


def test_user_skill_defaults_constraints_source_independence_and_cascades() -> None:
    """Verify defaults, source/is_verified independence, checks, duplicate rejection, and cascades."""
    engine, session = _create_sqlite_session()
    try:
        user = User(email="learner@example.com", full_name="Learner One")
        py_skill = Skill(slug="python", name="Python", category="programming")
        sql_skill = Skill(slug="sql", name="SQL", category="database")
        js_skill = Skill(slug="javascript", name="JavaScript", category="programming")
        ts_skill = Skill(slug="typescript", name="TypeScript", category="programming")
        session.add_all([user, py_skill, sql_skill, js_skill, ts_skill])
        session.commit()

        # Default values
        us_default = UserSkill(user=user, skill=py_skill)
        session.add(us_default)
        session.commit()
        session.refresh(us_default)

        assert us_default.proficiency_level == 1
        assert us_default.source == SkillSource.SELF_REPORTED
        assert us_default.is_verified is False
        assert us_default.years_experience is None
        assert us_default.assessment_score is None
        assert us_default.last_assessed_at is None
        assert us_default.created_at is not None
        assert us_default.updated_at is not None

        # Independent verification after initial recording
        initial_updated = us_default.updated_at
        sleep(0.01)
        us_default.is_verified = True
        us_default.proficiency_level = 4
        us_default.years_experience = Decimal("2.5")
        us_default.assessment_score = Decimal("88.50")
        us_default.last_assessed_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(us_default)
        assert us_default.source == SkillSource.SELF_REPORTED
        assert us_default.is_verified is True
        assert us_default.updated_at > initial_updated

        # All remaining source enum values + assessed with is_verified=False
        session.add_all(
            [
                UserSkill(user=user, skill=sql_skill, source=SkillSource.RESUME_PARSED.value),
                UserSkill(
                    user=user,
                    skill=js_skill,
                    source=SkillSource.ASSESSED.value,
                    is_verified=False,
                    assessment_score=Decimal("45.00"),
                ),
                UserSkill(user=user, skill=ts_skill, source=SkillSource.INFERRED.value),
            ]
        )
        session.commit()
        assert len(user.skills) == 4

        # Duplicate (user_id, skill_id) rejected
        user_id, py_id, sql_id = user.id, py_skill.id, sql_skill.id
        session.expunge_all()
        session.add(UserSkill(user_id=user_id, skill_id=py_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Invalid source rejected
        session.add(UserSkill(user_id=user_id, skill_id=sql_id, source="imported"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Proficiency outside 1..5 rejected
        for bad_prof in (0, 6):
            session.add(UserSkill(user_id=user_id, skill_id=sql_id, proficiency_level=bad_prof))
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Negative years_experience rejected
        session.add(
            UserSkill(user_id=user_id, skill_id=sql_id, years_experience=Decimal("-0.1"))
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Assessment score outside 0..100 rejected
        for bad_score in (Decimal("-0.01"), Decimal("100.01")):
            session.add(
                UserSkill(user_id=user_id, skill_id=sql_id, assessment_score=bad_score)
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Cascade delete from Skill removes only that skill's UserSkill
        py_skill = session.get(Skill, py_id)
        session.delete(py_skill)
        session.commit()
        assert session.query(UserSkill).count() == 3

        # Cascade delete from User removes remaining UserSkill rows
        user = session.get(User, user_id)
        session.delete(user)
        session.commit()
        assert session.query(UserSkill).count() == 0
        assert session.query(Skill).count() == 3
    finally:
        session.close()
        engine.dispose()
