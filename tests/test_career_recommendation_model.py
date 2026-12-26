import uuid
from decimal import Decimal
from pathlib import Path
from time import sleep

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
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
from app.models import (
    CareerRecommendation,
    CareerRole,
    JobMarket,
    RecommendationStatus,
    User,
)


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


def test_career_recommendation_metadata_columns_and_no_run_id_default() -> None:
    """Verify columns, types, nullability, defaults, and that run_id has no default."""
    assert "career_recommendations" in Base.metadata.tables
    table = CareerRecommendation.__table__
    assert list(table.columns.keys()) == [
        "id",
        "user_id",
        "role_id",
        "run_id",
        "match_score",
        "skill_match_score",
        "experience_match_score",
        "rank",
        "status",
        "job_market",
        "explanation",
        "generated_at",
        "created_at",
        "updated_at",
    ]

    assert isinstance(table.c.id.type, Uuid) and table.c.id.primary_key is True
    assert table.primary_key.name == "pk_career_recommendations"
    assert isinstance(table.c.user_id.type, Uuid) and table.c.user_id.nullable is False
    assert isinstance(table.c.role_id.type, Uuid) and table.c.role_id.nullable is False
    assert isinstance(table.c.run_id.type, Uuid) and table.c.run_id.nullable is False
    assert table.c.run_id.default is None
    assert table.c.run_id.server_default is None

    for score_col in ("match_score", "skill_match_score", "experience_match_score"):
        assert isinstance(table.c[score_col].type, Numeric)
        assert (table.c[score_col].type.precision, table.c[score_col].type.scale) == (5, 2)
    assert table.c.match_score.nullable is False
    assert table.c.skill_match_score.nullable is False
    assert table.c.experience_match_score.nullable is True

    assert isinstance(table.c.rank.type, SmallInteger) and table.c.rank.nullable is False
    assert isinstance(table.c.status.type, String) and table.c.status.type.length == 20
    assert table.c.status.nullable is False
    assert table.c.status.default.arg == "active"
    assert isinstance(table.c.job_market.type, String) and table.c.job_market.type.length == 10
    assert table.c.job_market.nullable is False
    assert table.c.job_market.default.arg == "both"
    assert isinstance(table.c.explanation.type, Text) and table.c.explanation.nullable is True

    for ts_col in ("generated_at", "created_at", "updated_at"):
        assert isinstance(table.c[ts_col].type, DateTime)
        assert table.c[ts_col].type.timezone is True
        assert table.c[ts_col].nullable is False
    assert table.c.updated_at.onupdate is not None


def test_career_recommendation_constraints_indexes_and_relationships() -> None:
    """Verify FKs, checks, unique constraints, indexes, and ORM relationships."""
    table = CareerRecommendation.__table__

    fks = {fk.parent.name: fk for fk in table.foreign_keys}
    assert fks["user_id"].target_fullname == "users.id"
    assert fks["user_id"].ondelete == "CASCADE"
    assert fks["user_id"].constraint.name == "fk_career_recommendations_user_id_users"
    assert fks["role_id"].target_fullname == "career_roles.id"
    assert fks["role_id"].ondelete == "CASCADE"
    assert fks["role_id"].constraint.name == "fk_career_recommendations_role_id_career_roles"

    check_names = {c.name for c in table.constraints if isinstance(c, CheckConstraint)}
    assert {
        "ck_career_recommendations_match_score",
        "ck_career_recommendations_skill_match_score",
        "ck_career_recommendations_experience_match_score",
        "ck_career_recommendations_rank",
        "ck_career_recommendations_status",
        "ck_career_recommendations_job_market",
    }.issubset(check_names)

    unique_names = {c.name for c in table.constraints if isinstance(c, UniqueConstraint)}
    assert {
        "uq_career_recommendations_user_id_run_id_role_id",
        "uq_career_recommendations_user_id_run_id_rank",
    }.issubset(unique_names)

    index_names = {ix.name for ix in table.indexes}
    assert index_names == {
        "ix_career_recommendations_user_id",
        "ix_career_recommendations_role_id",
        "ix_career_recommendations_run_id",
        "ix_career_recommendations_user_status_rank",
    }

    assert User.recommendations.property.back_populates == "user"
    assert User.recommendations.property.uselist is True
    assert User.recommendations.property.passive_deletes is True
    assert "delete-orphan" in User.recommendations.property.cascade

    assert CareerRole.recommendations.property.back_populates == "role"
    assert CareerRole.recommendations.property.uselist is True
    assert CareerRole.recommendations.property.passive_deletes is True
    assert "delete-orphan" in CareerRole.recommendations.property.cascade


def test_career_recommendation_postgresql_ddl_and_alembic_discovery() -> None:
    """Verify PostgreSQL DDL compilation and Alembic autogenerate discovery."""
    pg_dialect = postgresql.dialect()
    ddl = str(CreateTable(CareerRecommendation.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in ddl
    assert "run_id UUID NOT NULL" in ddl
    assert "match_score NUMERIC(5, 2) NOT NULL" in ddl
    assert "skill_match_score NUMERIC(5, 2) NOT NULL" in ddl
    assert "experience_match_score NUMERIC(5, 2)" in ddl
    assert "rank SMALLINT NOT NULL" in ddl
    assert "status VARCHAR(20) DEFAULT 'active' NOT NULL" in ddl
    assert "job_market VARCHAR(10) DEFAULT 'both' NOT NULL" in ddl
    assert "generated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "CONSTRAINT pk_career_recommendations PRIMARY KEY (id)" in ddl
    assert (
        "CONSTRAINT uq_career_recommendations_user_id_run_id_role_id UNIQUE (user_id, run_id, role_id)"
        in ddl
    )
    assert (
        "CONSTRAINT uq_career_recommendations_user_id_run_id_rank UNIQUE (user_id, run_id, rank)"
        in ddl
    )
    assert (
        "CONSTRAINT fk_career_recommendations_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE"
        in ddl
    )
    assert (
        "CONSTRAINT fk_career_recommendations_role_id_career_roles FOREIGN KEY(role_id) REFERENCES career_roles (id) ON DELETE CASCADE"
        in ddl
    )

    index_ddls = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in CareerRecommendation.__table__.indexes
    }
    assert "ix_career_recommendations_user_id" in index_ddls
    assert "ix_career_recommendations_role_id" in index_ddls
    assert "ix_career_recommendations_run_id" in index_ddls
    assert (
        "CREATE INDEX ix_career_recommendations_user_status_rank ON career_recommendations (user_id, status, rank)"
        == index_ddls["ix_career_recommendations_user_status_rank"]
    )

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
        assert "career_recommendations" in added_tables
    finally:
        engine.dispose()


def test_career_recommendation_multi_run_constraints_and_cascades() -> None:
    """Verify multi-run history, explicit run_id requirement, checks, uniques, and cascades."""
    engine, session = _create_sqlite_session()
    try:
        user = User(email="rec@example.com", full_name="Recommender User")
        role_a = CareerRole(slug="backend-dev", title="Backend Developer", domain="software")
        role_b = CareerRole(slug="ai-engineer", title="AI Engineer", domain="data_ai")
        session.add_all([user, role_a, role_b])
        session.commit()

        # Missing run_id must fail NOT NULL constraint (no default)
        session.add(
            CareerRecommendation(
                user=user,
                role=role_a,
                match_score=Decimal("88.50"),
                skill_match_score=Decimal("90.00"),
                rank=1,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        run_1 = uuid.uuid4()
        run_2 = uuid.uuid4()
        rec_1a = CareerRecommendation(
            user=user,
            role=role_a,
            run_id=run_1,
            match_score=Decimal("88.50"),
            skill_match_score=Decimal("90.00"),
            experience_match_score=Decimal("80.00"),
            rank=1,
            job_market=JobMarket.INDIA.value,
            explanation="Strong Python and SQL fit",
        )
        rec_1b = CareerRecommendation(
            user=user,
            role=role_b,
            run_id=run_1,
            match_score=Decimal("76.00"),
            skill_match_score=Decimal("76.00"),
            rank=2,
        )
        session.add_all([rec_1a, rec_1b])
        session.commit()
        session.refresh(rec_1a)

        assert isinstance(rec_1a.id, uuid.UUID)
        assert rec_1a.status == RecommendationStatus.ACTIVE
        assert rec_1b.job_market == JobMarket.BOTH
        assert rec_1b.experience_match_score is None
        assert rec_1a.generated_at is not None
        assert len(user.recommendations) == 2

        # Lifecycle transitions & updated_at auto-update
        initial_updated = rec_1a.updated_at
        sleep(0.01)
        for status in ("saved", "dismissed", "archived", "active"):
            rec_1a.status = status
            session.commit()
        session.refresh(rec_1a)
        assert rec_1a.updated_at > initial_updated

        # Second run can recommend same role_a again with a new run_id
        rec_2a = CareerRecommendation(
            user=user,
            role=role_a,
            run_id=run_2,
            match_score=Decimal("92.00"),
            skill_match_score=Decimal("94.00"),
            rank=1,
            job_market=JobMarket.GLOBAL.value,
        )
        session.add(rec_2a)
        session.commit()
        assert len(user.recommendations) == 3

        # Duplicate (user_id, run_id, role_id) rejected
        session.add(
            CareerRecommendation(
                user=user,
                role=role_a,
                run_id=run_1,
                match_score=Decimal("50.00"),
                skill_match_score=Decimal("50.00"),
                rank=3,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Duplicate (user_id, run_id, rank) rejected
        role_c = CareerRole(slug="data-analyst", title="Data Analyst", domain="data_ai")
        session.add(role_c)
        session.commit()
        session.add(
            CareerRecommendation(
                user=user,
                role=role_c,
                run_id=run_1,
                match_score=Decimal("60.00"),
                skill_match_score=Decimal("60.00"),
                rank=1,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Invalid score, rank, status, and job_market rejected
        for field in ("match_score", "skill_match_score", "experience_match_score"):
            for bad_val in (Decimal("-0.01"), Decimal("100.01")):
                kwargs = {
                    "user": user,
                    "role": role_c,
                    "run_id": run_1,
                    "match_score": Decimal("70.00"),
                    "skill_match_score": Decimal("70.00"),
                    "rank": 3,
                }
                kwargs[field] = bad_val
                session.add(CareerRecommendation(**kwargs))
                with pytest.raises(IntegrityError):
                    session.commit()
                session.rollback()

        session.add(
            CareerRecommendation(
                user=user,
                role=role_c,
                run_id=run_1,
                match_score=Decimal("70.00"),
                skill_match_score=Decimal("70.00"),
                rank=0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(
            CareerRecommendation(
                user=user,
                role=role_c,
                run_id=run_1,
                match_score=Decimal("70.00"),
                skill_match_score=Decimal("70.00"),
                rank=3,
                status="pending",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(
            CareerRecommendation(
                user=user,
                role=role_c,
                run_id=run_1,
                match_score=Decimal("70.00"),
                skill_match_score=Decimal("70.00"),
                rank=3,
                job_market="europe",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Cascade delete from CareerRole removes its recommendations only
        session.delete(role_b)
        session.commit()
        assert session.query(CareerRecommendation).count() == 2

        # Cascade delete from User removes remaining recommendations
        session.delete(user)
        session.commit()
        assert session.query(CareerRecommendation).count() == 0
    finally:
        session.close()
        engine.dispose()
