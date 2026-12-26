import uuid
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
    Text,
    UniqueConstraint,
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
from app.models import CareerRole, CareerRoleSkill, JobMarket, RequirementLevel, Skill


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


def test_skills_and_roles_models_registered_and_scoped() -> None:
    """Verify Skill, CareerRole, and CareerRoleSkill are registered without future tables."""
    tables = set(Base.metadata.tables.keys())
    assert {"skills", "career_roles", "career_role_skills"}.issubset(tables)
    assert "user_skills" not in tables
    assert "user_target_roles" not in tables
    assert not (set(Skill.__table__.columns.keys()) & {"embedding", "vector"})


def test_skill_model_schema_constraints_and_indexes() -> None:
    """Verify Skill columns, types, nullability, defaults, uniques, and indexes."""
    table = Skill.__table__
    assert list(table.columns.keys()) == [
        "id",
        "slug",
        "name",
        "category",
        "description",
        "is_active",
        "created_at",
        "updated_at",
    ]

    assert isinstance(table.c.id.type, Uuid) and table.c.id.primary_key is True
    assert table.primary_key.name == "pk_skills"
    assert isinstance(table.c.slug.type, String) and table.c.slug.type.length == 120
    assert table.c.slug.nullable is False
    assert isinstance(table.c.name.type, String) and table.c.name.type.length == 150
    assert table.c.name.nullable is False
    assert isinstance(table.c.category.type, String) and table.c.category.type.length == 80
    assert table.c.category.nullable is False
    assert isinstance(table.c.description.type, Text) and table.c.description.nullable is True
    assert isinstance(table.c.is_active.type, Boolean) and table.c.is_active.nullable is False
    assert table.c.is_active.default.arg is True
    assert isinstance(table.c.created_at.type, DateTime) and table.c.created_at.type.timezone is True
    assert isinstance(table.c.updated_at.type, DateTime) and table.c.updated_at.type.timezone is True
    assert table.c.updated_at.onupdate is not None

    unique_names = {c.name for c in table.constraints if isinstance(c, UniqueConstraint)}
    assert {"uq_skills_slug", "uq_skills_name"}.issubset(unique_names)
    index_names = {ix.name for ix in table.indexes}
    assert {"ix_skills_category", "ix_skills_is_active"}.issubset(index_names)


def test_career_role_model_schema_constraints_and_indexes() -> None:
    """Verify CareerRole columns, types, defaults, check constraints, and indexes."""
    table = CareerRole.__table__
    assert list(table.columns.keys()) == [
        "id",
        "slug",
        "title",
        "domain",
        "experience_level",
        "description",
        "job_market",
        "is_active",
        "created_at",
        "updated_at",
    ]

    assert isinstance(table.c.id.type, Uuid) and table.c.id.primary_key is True
    assert table.primary_key.name == "pk_career_roles"
    assert isinstance(table.c.slug.type, String) and table.c.slug.type.length == 120
    assert table.c.slug.nullable is False
    assert isinstance(table.c.title.type, String) and table.c.title.type.length == 150
    assert table.c.title.nullable is False
    assert isinstance(table.c.domain.type, String) and table.c.domain.type.length == 80
    assert table.c.domain.nullable is False
    assert isinstance(table.c.experience_level.type, String) and table.c.experience_level.type.length == 50
    assert table.c.experience_level.nullable is True
    assert isinstance(table.c.description.type, Text) and table.c.description.nullable is True
    assert isinstance(table.c.job_market.type, String) and table.c.job_market.type.length == 10
    assert table.c.job_market.nullable is False
    assert table.c.job_market.default.arg == "both"
    assert isinstance(table.c.is_active.type, Boolean) and table.c.is_active.default.arg is True

    unique_names = {c.name for c in table.constraints if isinstance(c, UniqueConstraint)}
    assert "uq_career_roles_slug" in unique_names
    check_constraints = {
        c.name: str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)
    }
    assert "ck_career_roles_job_market" in check_constraints
    for market in ("india", "global", "both"):
        assert market in check_constraints["ck_career_roles_job_market"]

    index_names = {ix.name for ix in table.indexes}
    assert {
        "ix_career_roles_domain",
        "ix_career_roles_job_market",
        "ix_career_roles_is_active",
    }.issubset(index_names)


def test_career_role_skill_model_schema_and_composite_pk() -> None:
    """Verify CareerRoleSkill composite PK, FKs with ON DELETE CASCADE, and checks."""
    table = CareerRoleSkill.__table__
    assert list(table.columns.keys()) == [
        "role_id",
        "skill_id",
        "job_market",
        "requirement_level",
        "target_proficiency",
        "weight",
        "created_at",
        "updated_at",
    ]

    assert [col.name for col in table.primary_key.columns] == [
        "role_id",
        "skill_id",
        "job_market",
    ]
    assert table.primary_key.name == "pk_career_role_skills"

    fks = {fk.parent.name: fk for fk in table.foreign_keys}
    assert fks["role_id"].target_fullname == "career_roles.id"
    assert fks["role_id"].ondelete == "CASCADE"
    assert fks["role_id"].constraint.name == "fk_career_role_skills_role_id_career_roles"
    assert fks["skill_id"].target_fullname == "skills.id"
    assert fks["skill_id"].ondelete == "CASCADE"
    assert fks["skill_id"].constraint.name == "fk_career_role_skills_skill_id_skills"

    assert isinstance(table.c.target_proficiency.type, SmallInteger)
    assert table.c.target_proficiency.nullable is True
    assert isinstance(table.c.weight.type, Numeric)
    assert (table.c.weight.type.precision, table.c.weight.type.scale) == (4, 2)
    assert table.c.weight.nullable is True
    assert table.c.job_market.default.arg == "both"
    assert table.c.requirement_level.default.arg == "required"

    check_names = {c.name for c in table.constraints if isinstance(c, CheckConstraint)}
    assert {
        "ck_career_role_skills_job_market",
        "ck_career_role_skills_requirement_level",
        "ck_career_role_skills_target_proficiency",
        "ck_career_role_skills_weight",
    }.issubset(check_names)
    assert "ix_career_role_skills_skill_id" in {ix.name for ix in table.indexes}


def test_postgresql_ddl_compilation_for_skills_and_roles() -> None:
    """Verify PostgreSQL DDL compilation for tables, defaults, constraints, and indexes."""
    pg_dialect = postgresql.dialect()
    skills_ddl = str(CreateTable(Skill.__table__).compile(dialect=pg_dialect))
    roles_ddl = str(CreateTable(CareerRole.__table__).compile(dialect=pg_dialect))
    mapping_ddl = str(CreateTable(CareerRoleSkill.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in skills_ddl
    assert "is_active BOOLEAN DEFAULT true NOT NULL" in skills_ddl
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in skills_ddl
    assert "CONSTRAINT pk_skills PRIMARY KEY (id)" in skills_ddl
    assert "CONSTRAINT uq_skills_slug UNIQUE (slug)" in skills_ddl
    assert "CONSTRAINT uq_skills_name UNIQUE (name)" in skills_ddl

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in roles_ddl
    assert "job_market VARCHAR(10) DEFAULT 'both' NOT NULL" in roles_ddl
    assert "CONSTRAINT pk_career_roles PRIMARY KEY (id)" in roles_ddl
    assert "CONSTRAINT uq_career_roles_slug UNIQUE (slug)" in roles_ddl
    assert (
        "CONSTRAINT ck_career_roles_job_market CHECK (job_market IN ('india', 'global', 'both'))"
        in roles_ddl
    )

    assert "job_market VARCHAR(10) DEFAULT 'both' NOT NULL" in mapping_ddl
    assert "requirement_level VARCHAR(20) DEFAULT 'required' NOT NULL" in mapping_ddl
    assert "target_proficiency SMALLINT" in mapping_ddl
    assert "weight NUMERIC(4, 2)" in mapping_ddl
    assert (
        "CONSTRAINT pk_career_role_skills PRIMARY KEY (role_id, skill_id, job_market)"
        in mapping_ddl
    )
    assert (
        "CONSTRAINT fk_career_role_skills_role_id_career_roles FOREIGN KEY(role_id) REFERENCES career_roles (id) ON DELETE CASCADE"
        in mapping_ddl
    )
    assert (
        "CONSTRAINT fk_career_role_skills_skill_id_skills FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE"
        in mapping_ddl
    )
    assert (
        "CONSTRAINT ck_career_role_skills_target_proficiency CHECK (target_proficiency BETWEEN 1 AND 5)"
        in mapping_ddl
    )
    assert "CONSTRAINT ck_career_role_skills_weight CHECK (weight >= 0)" in mapping_ddl

    mapping_indexes = [
        str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in CareerRoleSkill.__table__.indexes
    ]
    assert any("ix_career_role_skills_skill_id" in idx for idx in mapping_indexes)


def test_alembic_discovers_skills_and_career_roles() -> None:
    """Verify Alembic autogenerate detects skills, career_roles, and career_role_skills."""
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
        assert {
            "users",
            "user_profiles",
            "skills",
            "career_roles",
            "career_role_skills",
        }.issubset(added_tables)
    finally:
        engine.dispose()


def test_market_overrides_defaults_constraints_and_cascades() -> None:
    """Verify defaults, market overrides, proficiency/weight checks, and cascades."""
    engine, session = _create_sqlite_session()
    try:
        python_skill = Skill(
            slug="python",
            name="Python",
            category="programming",
            description="General-purpose programming language",
        )
        sql_skill = Skill(
            slug="postgresql",
            name="PostgreSQL",
            category="database",
        )
        backend_role = CareerRole(
            slug="backend-engineer",
            title="Backend Engineer",
            domain="software_engineering",
            experience_level="entry",
        )
        data_role = CareerRole(
            slug="data-engineer",
            title="Data Engineer",
            domain="data_ai",
            job_market=JobMarket.INDIA.value,
        )
        session.add_all([python_skill, sql_skill, backend_role, data_role])
        session.commit()

        assert isinstance(python_skill.id, uuid.UUID)
        assert isinstance(backend_role.id, uuid.UUID)
        assert python_skill.is_active is True
        assert backend_role.job_market == JobMarket.BOTH
        assert data_role.job_market == JobMarket.INDIA

        # Test updated_at auto-update
        initial_updated = python_skill.updated_at
        sleep(0.01)
        python_skill.description = "Backend and AI programming language"
        session.commit()
        session.refresh(python_skill)
        assert python_skill.updated_at > initial_updated

        # Baseline 'both' + market-specific 'india' & 'global' overrides for same (role, skill)
        base_link = CareerRoleSkill(
            role=backend_role,
            skill=python_skill,
            target_proficiency=3,
            weight=Decimal("1.50"),
        )
        india_override = CareerRoleSkill(
            role=backend_role,
            skill=python_skill,
            job_market=JobMarket.INDIA.value,
            requirement_level=RequirementLevel.CORE.value,
            target_proficiency=4,
            weight=Decimal("2.00"),
        )
        global_override = CareerRoleSkill(
            role=backend_role,
            skill=python_skill,
            job_market=JobMarket.GLOBAL.value,
            requirement_level=RequirementLevel.PREFERRED.value,
            target_proficiency=5,
            weight=Decimal("0.00"),
        )
        sql_link = CareerRoleSkill(
            role=data_role,
            skill=sql_skill,
            requirement_level=RequirementLevel.OPTIONAL.value,
            target_proficiency=1,
        )
        session.add_all([base_link, india_override, global_override, sql_link])
        session.commit()

        assert base_link.job_market == JobMarket.BOTH
        assert base_link.requirement_level == RequirementLevel.REQUIRED
        assert len(backend_role.skill_links) == 3

        # Duplicate composite PK (role_id, skill_id, job_market) rejected
        backend_role_id = backend_role.id
        python_skill_id = python_skill.id
        sql_skill_id = sql_skill.id
        data_role_id = data_role.id
        session.expunge_all()
        session.add(
            CareerRoleSkill(
                role_id=backend_role_id,
                skill_id=python_skill_id,
                job_market="both",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        backend_role = session.get(CareerRole, backend_role_id)
        data_role = session.get(CareerRole, data_role_id)
        python_skill = session.get(Skill, python_skill_id)
        sql_skill = session.get(Skill, sql_skill_id)

        # Invalid job_market rejected on CareerRole and CareerRoleSkill
        session.add(
            CareerRole(slug="bad-market-role", title="X", domain="eng", job_market="eu")
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(
            CareerRoleSkill(
                role_id=data_role.id,
                skill_id=python_skill.id,
                job_market="eu",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Invalid requirement_level rejected
        session.add(
            CareerRoleSkill(
                role_id=data_role.id,
                skill_id=python_skill.id,
                requirement_level="mandatory",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Proficiency outside 1..5 rejected
        for bad_prof in (0, 6):
            session.add(
                CareerRoleSkill(
                    role_id=data_role.id,
                    skill_id=python_skill.id,
                    target_proficiency=bad_prof,
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Negative weight rejected
        session.add(
            CareerRoleSkill(
                role_id=data_role.id,
                skill_id=python_skill.id,
                weight=Decimal("-0.01"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Duplicate Skill slug/name rejected
        session.add(Skill(slug="python", name="Python 3", category="programming"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Cascade delete from CareerRole removes its CareerRoleSkill rows only
        session.delete(backend_role)
        session.commit()
        assert session.query(CareerRoleSkill).count() == 1
        assert session.query(Skill).count() == 2

        # Cascade delete from Skill removes remaining CareerRoleSkill row
        session.delete(sql_skill)
        session.commit()
        assert session.query(CareerRoleSkill).count() == 0
        assert session.query(CareerRole).count() == 1
    finally:
        session.close()
        engine.dispose()
