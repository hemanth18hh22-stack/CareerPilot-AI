import uuid
from datetime import datetime, timezone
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
from sqlalchemy.orm import Session, configure_mappers
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401
from app.database import Base
from app.models import (
    AnalysisStatus,
    CareerRecommendation,
    CareerRole,
    GapSeverity,
    GapStatus,
    JobMarket,
    RequirementLevel,
    Skill,
    SkillGapAnalysis,
    SkillGapItem,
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


def test_skill_gap_mappers_metadata_and_relationships() -> None:
    """Verify mapper configuration, metadata registration, FKs, and relationships."""
    configure_mappers()
    assert {"skill_gap_analyses", "skill_gap_items"}.issubset(
        Base.metadata.tables.keys()
    )

    analyses_tbl = SkillGapAnalysis.__table__
    assert list(analyses_tbl.columns.keys()) == [
        "id",
        "user_id",
        "role_id",
        "recommendation_id",
        "job_market",
        "status",
        "readiness_score",
        "summary",
        "analyzed_at",
        "created_at",
        "updated_at",
    ]
    assert analyses_tbl.primary_key.name == "pk_skill_gap_analyses"
    assert isinstance(analyses_tbl.c.id.type, Uuid)
    assert isinstance(analyses_tbl.c.job_market.type, String) and analyses_tbl.c.job_market.type.length == 10
    assert analyses_tbl.c.job_market.default.arg == "both"
    assert isinstance(analyses_tbl.c.status.type, String) and analyses_tbl.c.status.type.length == 20
    assert analyses_tbl.c.status.default.arg == "pending"
    assert isinstance(analyses_tbl.c.readiness_score.type, Numeric)
    assert (analyses_tbl.c.readiness_score.type.precision, analyses_tbl.c.readiness_score.type.scale) == (5, 2)
    assert isinstance(analyses_tbl.c.summary.type, Text)
    assert isinstance(analyses_tbl.c.analyzed_at.type, DateTime) and analyses_tbl.c.analyzed_at.type.timezone is True
    assert analyses_tbl.c.updated_at.onupdate is not None

    a_fks = {fk.parent.name: fk for fk in analyses_tbl.foreign_keys}
    assert a_fks["user_id"].target_fullname == "users.id"
    assert a_fks["user_id"].ondelete == "CASCADE"
    assert a_fks["role_id"].target_fullname == "career_roles.id"
    assert a_fks["role_id"].ondelete == "CASCADE"
    assert a_fks["recommendation_id"].target_fullname == "career_recommendations.id"
    assert a_fks["recommendation_id"].ondelete == "SET NULL"

    items_tbl = SkillGapItem.__table__
    assert list(items_tbl.columns.keys()) == [
        "id",
        "analysis_id",
        "skill_id",
        "requirement_level",
        "current_proficiency",
        "required_proficiency",
        "proficiency_gap",
        "gap_status",
        "severity",
        "priority_rank",
        "created_at",
        "updated_at",
    ]
    assert items_tbl.primary_key.name == "pk_skill_gap_items"
    for int_col in (
        "current_proficiency",
        "required_proficiency",
        "proficiency_gap",
        "priority_rank",
    ):
        assert isinstance(items_tbl.c[int_col].type, SmallInteger)
    assert items_tbl.c.current_proficiency.default.arg == 0
    assert items_tbl.c.priority_rank.nullable is True

    i_fks = {fk.parent.name: fk for fk in items_tbl.foreign_keys}
    assert i_fks["analysis_id"].target_fullname == "skill_gap_analyses.id"
    assert i_fks["analysis_id"].ondelete == "CASCADE"
    assert i_fks["skill_id"].target_fullname == "skills.id"
    assert i_fks["skill_id"].ondelete == "CASCADE"

    # Relationships & deletion policies
    assert User.skill_gap_analyses.property.back_populates == "user"
    assert "delete-orphan" in User.skill_gap_analyses.property.cascade
    assert CareerRole.skill_gap_analyses.property.back_populates == "role"
    assert "delete-orphan" in CareerRole.skill_gap_analyses.property.cascade
    assert CareerRecommendation.skill_gap_analyses.property.back_populates == "recommendation"
    assert "delete" not in CareerRecommendation.skill_gap_analyses.property.cascade
    assert SkillGapAnalysis.items.property.back_populates == "analysis"
    assert "delete-orphan" in SkillGapAnalysis.items.property.cascade
    assert Skill.gap_items.property.back_populates == "skill"
    assert "delete-orphan" in Skill.gap_items.property.cascade


def test_skill_gap_postgresql_ddl_and_alembic_discovery() -> None:
    """Verify PostgreSQL DDL compilation and Alembic autogenerate discovery."""
    pg_dialect = postgresql.dialect()
    analyses_ddl = str(CreateTable(SkillGapAnalysis.__table__).compile(dialect=pg_dialect))
    items_ddl = str(CreateTable(SkillGapItem.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in analyses_ddl
    assert "job_market VARCHAR(10) DEFAULT 'both' NOT NULL" in analyses_ddl
    assert "status VARCHAR(20) DEFAULT 'pending' NOT NULL" in analyses_ddl
    assert "readiness_score NUMERIC(5, 2)" in analyses_ddl
    assert "analyzed_at TIMESTAMP WITH TIME ZONE" in analyses_ddl
    assert "ON DELETE SET NULL" in analyses_ddl
    assert "ON DELETE CASCADE" in analyses_ddl
    assert "ck_skill_gap_analyses_analyzed_at_consistency" in analyses_ddl

    analyses_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in SkillGapAnalysis.__table__.indexes
    }
    assert (
        "CREATE UNIQUE INDEX uq_skill_gap_analyses_active_user_role_market "
        "ON skill_gap_analyses (user_id, role_id, job_market) "
        "WHERE status IN ('pending', 'completed')"
        == analyses_indexes["uq_skill_gap_analyses_active_user_role_market"]
    )
    assert "ix_skill_gap_analyses_user_role_market_status" in analyses_indexes

    assert "current_proficiency SMALLINT DEFAULT 0 NOT NULL" in items_ddl
    assert "ck_skill_gap_items_gap_math" in items_ddl
    assert "ck_skill_gap_items_gap_status_consistency" in items_ddl
    assert "ck_skill_gap_items_severity_consistency" in items_ddl
    assert "ck_skill_gap_items_priority_rank_consistency" in items_ddl
    assert "uq_skill_gap_items_analysis_id_skill_id" in items_ddl
    assert "uq_skill_gap_items_analysis_id_priority_rank" in items_ddl

    items_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in SkillGapItem.__table__.indexes
    }
    assert "ix_skill_gap_items_analysis_gap_priority" in items_indexes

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
        assert {"skill_gap_analyses", "skill_gap_items"}.issubset(added_tables)
    finally:
        engine.dispose()


def test_skill_gap_constraints_consistency_and_cascades() -> None:
    """Verify gap arithmetic, status/severity rules, unique constraints, and cascades."""
    engine, session = _create_sqlite_session()
    try:
        user_a = User(email="a@example.com", full_name="User A")
        user_b = User(email="b@example.com", full_name="User B")
        role_backend = CareerRole(slug="backend", title="Backend", domain="eng")
        role_data = CareerRole(slug="data", title="Data", domain="data")
        py_skill = Skill(slug="python", name="Python", category="lang")
        sql_skill = Skill(slug="sql", name="SQL", category="db")
        docker_skill = Skill(slug="docker", name="Docker", category="devops")
        git_skill = Skill(slug="git", name="Git", category="tools")
        session.add_all(
            [user_a, user_b, role_backend, role_data, py_skill, sql_skill, docker_skill, git_skill]
        )
        session.commit()

        rec_a_backend = CareerRecommendation(
            user=user_a,
            role=role_backend,
            run_id=uuid.uuid4(),
            match_score=Decimal("82.00"),
            skill_match_score=Decimal("80.00"),
            rank=1,
        )
        rec_b_backend = CareerRecommendation(
            user=user_b,
            role=role_backend,
            run_id=uuid.uuid4(),
            match_score=Decimal("70.00"),
            skill_match_score=Decimal("70.00"),
            rank=1,
        )
        rec_a_data = CareerRecommendation(
            user=user_a,
            role=role_data,
            run_id=uuid.uuid4(),
            match_score=Decimal("65.00"),
            skill_match_score=Decimal("65.00"),
            rank=1,
        )
        session.add_all([rec_a_backend, rec_b_backend, rec_a_data])
        session.commit()

        # Mismatched user or role on linked recommendation rejected before flush
        session.add(
            SkillGapAnalysis(user=user_a, role=role_backend, recommendation=rec_b_backend)
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        session.add(
            SkillGapAnalysis(
                user_id=user_a.id,
                role_id=role_backend.id,
                recommendation_id=rec_a_data.id,
            )
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        # Completed without analyzed_at rejected
        session.add(
            SkillGapAnalysis(
                user=user_a,
                role=role_backend,
                status=AnalysisStatus.COMPLETED.value,
                readiness_score=Decimal("75.00"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Valid completed analysis with aligned recommendation + missing, partial, and two met items
        analysis = SkillGapAnalysis(
            user=user_a,
            role=role_backend,
            recommendation=rec_a_backend,
            job_market=JobMarket.INDIA.value,
            status=AnalysisStatus.COMPLETED.value,
            readiness_score=Decimal("75.00"),
            summary="Missing Docker; strengthen SQL.",
            analyzed_at=datetime.now(timezone.utc),
        )
        items = [
            SkillGapItem(
                analysis=analysis,
                skill=docker_skill,
                requirement_level=RequirementLevel.REQUIRED.value,
                current_proficiency=0,
                required_proficiency=3,
                proficiency_gap=3,
                gap_status=GapStatus.MISSING.value,
                severity=GapSeverity.HIGH.value,
                priority_rank=1,
            ),
            SkillGapItem(
                analysis=analysis,
                skill=sql_skill,
                requirement_level=RequirementLevel.CORE.value,
                current_proficiency=2,
                required_proficiency=4,
                proficiency_gap=2,
                gap_status=GapStatus.PARTIAL.value,
                severity=GapSeverity.CRITICAL.value,
                priority_rank=2,
            ),
            SkillGapItem(
                analysis=analysis,
                skill=py_skill,
                requirement_level=RequirementLevel.CORE.value,
                current_proficiency=4,
                required_proficiency=4,
                proficiency_gap=0,
                gap_status=GapStatus.MET.value,
                severity=GapSeverity.NONE.value,
                priority_rank=None,
            ),
            SkillGapItem(
                analysis=analysis,
                skill=git_skill,
                requirement_level=RequirementLevel.PREFERRED.value,
                current_proficiency=5,
                required_proficiency=3,
                proficiency_gap=0,
                gap_status=GapStatus.MET.value,
                severity=GapSeverity.NONE.value,
                priority_rank=None,
            ),
        ]
        session.add(analysis)
        session.add_all(items)
        session.commit()
        assert len(analysis.items) == 4

        # Duplicate active analysis for same (user, role, job_market) rejected
        session.add(
            SkillGapAnalysis(
                user=user_a,
                role=role_backend,
                job_market=JobMarket.INDIA.value,
                status=AnalysisStatus.PENDING.value,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Archiving prior analysis permits creating a new active analysis
        initial_updated = analysis.updated_at
        sleep(0.01)
        analysis.status = AnalysisStatus.ARCHIVED.value
        session.commit()
        session.refresh(analysis)
        assert analysis.updated_at > initial_updated

        new_analysis = SkillGapAnalysis(
            user=user_a,
            role=role_backend,
            job_market=JobMarket.INDIA.value,
            status=AnalysisStatus.PENDING.value,
        )
        session.add(new_analysis)
        session.commit()

        # Item consistency checks reject invalid math, status, severity, priority, and duplicates
        bad_payloads = [
            # wrong gap math
            dict(
                requirement_level="core",
                current_proficiency=2,
                required_proficiency=4,
                proficiency_gap=1,
                gap_status="partial",
                severity="medium",
                priority_rank=1,
            ),
            # missing with current_proficiency > 0
            dict(
                requirement_level="core",
                current_proficiency=1,
                required_proficiency=4,
                proficiency_gap=3,
                gap_status="missing",
                severity="high",
                priority_rank=1,
            ),
            # met with non-none severity
            dict(
                requirement_level="core",
                current_proficiency=4,
                required_proficiency=4,
                proficiency_gap=0,
                gap_status="met",
                severity="low",
                priority_rank=None,
            ),
            # priority_rank < 1
            dict(
                requirement_level="core",
                current_proficiency=0,
                required_proficiency=4,
                proficiency_gap=4,
                gap_status="missing",
                severity="critical",
                priority_rank=0,
            ),
            # met skill with non-NULL priority_rank
            dict(
                requirement_level="core",
                current_proficiency=4,
                required_proficiency=4,
                proficiency_gap=0,
                gap_status="met",
                severity="none",
                priority_rank=1,
            ),
        ]
        new_analysis_id = new_analysis.id
        py_skill_id = py_skill.id
        for kwargs in bad_payloads:
            session.add(
                SkillGapItem(
                    analysis_id=new_analysis_id,
                    skill_id=py_skill_id,
                    **kwargs,
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # Duplicate (analysis_id, skill_id) rejected
        session.add(
            SkillGapItem(
                analysis=analysis,
                skill=docker_skill,
                requirement_level="required",
                current_proficiency=0,
                required_proficiency=3,
                proficiency_gap=3,
                gap_status="missing",
                severity="high",
                priority_rank=3,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Duplicate (analysis_id, priority_rank) rejected
        session.add(
            SkillGapItem(
                analysis=new_analysis,
                skill=docker_skill,
                requirement_level="required",
                current_proficiency=0,
                required_proficiency=3,
                proficiency_gap=3,
                gap_status="missing",
                severity="high",
                priority_rank=1,
            )
        )
        session.commit()
        session.add(
            SkillGapItem(
                analysis=new_analysis,
                skill=sql_skill,
                requirement_level="required",
                current_proficiency=0,
                required_proficiency=3,
                proficiency_gap=3,
                gap_status="missing",
                severity="high",
                priority_rank=1,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Deleting recommendation sets recommendation_id to NULL without deleting analysis
        analysis_id = analysis.id
        session.delete(rec_a_backend)
        session.commit()
        preserved = session.get(SkillGapAnalysis, analysis_id)
        assert preserved is not None
        assert preserved.recommendation_id is None

        # Deleting user cascades analyses and items
        session.delete(user_a)
        session.commit()
        assert session.query(SkillGapAnalysis).count() == 0
        assert session.query(SkillGapItem).count() == 0
    finally:
        session.close()
        engine.dispose()


def test_recommendation_alignment_updates_pending_objects_and_market_rules() -> None:
    """Verify before_flush alignment across updates, FKs, pending objects, and linked edits."""
    engine, session = _create_sqlite_session()
    try:
        # Pending related objects flushed together succeed when aligned
        user_1 = User(email="u1@example.com", full_name="User One")
        user_2 = User(email="u2@example.com", full_name="User Two")
        role_1 = CareerRole(slug="role-1", title="Role 1", domain="eng")
        role_2 = CareerRole(slug="role-2", title="Role 2", domain="eng")
        rec_1 = CareerRecommendation(
            user=user_1,
            role=role_1,
            run_id=uuid.uuid4(),
            match_score=Decimal("85.00"),
            skill_match_score=Decimal("85.00"),
            rank=1,
        )
        rec_2 = CareerRecommendation(
            user=user_2,
            role=role_1,
            run_id=uuid.uuid4(),
            match_score=Decimal("75.00"),
            skill_match_score=Decimal("75.00"),
            rank=1,
        )
        rec_1_role2 = CareerRecommendation(
            user=user_1,
            role=role_2,
            run_id=uuid.uuid4(),
            match_score=Decimal("65.00"),
            skill_match_score=Decimal("65.00"),
            rank=1,
        )
        analysis = SkillGapAnalysis(
            user=user_1,
            role=role_1,
            recommendation=rec_1,
            job_market=JobMarket.BOTH.value,
        )
        session.add_all([user_1, user_2, role_1, role_2, rec_1, rec_2, rec_1_role2, analysis])
        session.commit()

        # Pending mismatched relationship rejected before flush
        pending_user = User(email="p@example.com", full_name="Pending User")
        pending_rec = CareerRecommendation(
            user=pending_user,
            role=role_1,
            run_id=uuid.uuid4(),
            match_score=Decimal("80.00"),
            skill_match_score=Decimal("80.00"),
            rank=1,
        )
        session.add_all(
            [
                pending_user,
                pending_rec,
                SkillGapAnalysis(user=user_1, role=role_1, recommendation=pending_rec),
            ]
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        analysis = session.get(SkillGapAnalysis, analysis.id)
        rec_1 = session.get(CareerRecommendation, rec_1.id)
        rec_2 = session.get(CareerRecommendation, rec_2.id)
        rec_1_role2 = session.get(CareerRecommendation, rec_1_role2.id)

        # UPDATE via relationship assignment to mismatched recommendation fails
        analysis.recommendation = rec_2
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        # UPDATE via direct FK assignment (while old relationship was loaded) fails
        analysis = session.get(SkillGapAnalysis, analysis.id)
        _ = analysis.recommendation  # ensure old relationship loaded in session
        analysis.recommendation_id = rec_1_role2.id
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        # UPDATE analysis.user_id while keeping rec_1 fails
        analysis = session.get(SkillGapAnalysis, analysis.id)
        analysis.user_id = user_2.id
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        # Mutating linked CareerRecommendation's user_id or role_id fails
        rec_1 = session.get(CareerRecommendation, rec_1.id)
        rec_1.user_id = user_2.id
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        rec_1 = session.get(CareerRecommendation, rec_1.id)
        rec_1.role = session.get(CareerRole, role_2.id)
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        # Job market values, independence across users/roles/markets, and readiness bounds
        u1_id, u2_id = user_1.id, user_2.id
        r1_id, r2_id = role_1.id, role_2.id
        session.add_all(
            [
                SkillGapAnalysis(
                    user_id=u1_id,
                    role_id=r1_id,
                    job_market="india",
                    status="completed",
                    readiness_score=Decimal("0.00"),
                    analyzed_at=datetime.now(timezone.utc),
                ),
                SkillGapAnalysis(
                    user_id=u1_id,
                    role_id=r1_id,
                    job_market="global",
                    status="completed",
                    readiness_score=Decimal("100.00"),
                    analyzed_at=datetime.now(timezone.utc),
                ),
                SkillGapAnalysis(user_id=u1_id, role_id=r2_id, job_market="both"),
                SkillGapAnalysis(user_id=u2_id, role_id=r1_id, job_market="both"),
            ]
        )
        session.commit()

        for bad_market in ("europe", "apac"):
            session.add(SkillGapAnalysis(user_id=u2_id, role_id=r2_id, job_market=bad_market))
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        for bad_score in (Decimal("-0.01"), Decimal("100.01")):
            session.add(
                SkillGapAnalysis(
                    user_id=u2_id,
                    role_id=r2_id,
                    job_market="india",
                    readiness_score=bad_score,
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_skill_role_and_analysis_deletion_cascades() -> None:
    """Verify Skill, SkillGapAnalysis, and CareerRole deletions cascade cleanly."""
    engine, session = _create_sqlite_session()
    try:
        user = User(email="del@example.com", full_name="Delete Test")
        role_1 = CareerRole(slug="r1", title="Role 1", domain="eng")
        role_2 = CareerRole(slug="r2", title="Role 2", domain="eng")
        skill_1 = Skill(slug="s1", name="Skill 1", category="cat")
        skill_2 = Skill(slug="s2", name="Skill 2", category="cat")
        session.add_all([user, role_1, role_2, skill_1, skill_2])
        session.commit()

        a1 = SkillGapAnalysis(user=user, role=role_1, job_market="both")
        a2 = SkillGapAnalysis(user=user, role=role_2, job_market="both")
        session.add_all(
            [
                a1,
                a2,
                SkillGapItem(
                    analysis=a1,
                    skill=skill_1,
                    requirement_level="core",
                    current_proficiency=0,
                    required_proficiency=3,
                    proficiency_gap=3,
                    gap_status="missing",
                    severity="high",
                    priority_rank=1,
                ),
                SkillGapItem(
                    analysis=a1,
                    skill=skill_2,
                    requirement_level="required",
                    current_proficiency=1,
                    required_proficiency=3,
                    proficiency_gap=2,
                    gap_status="partial",
                    severity="medium",
                    priority_rank=2,
                ),
                SkillGapItem(
                    analysis=a2,
                    skill=skill_2,
                    requirement_level="core",
                    current_proficiency=0,
                    required_proficiency=4,
                    proficiency_gap=4,
                    gap_status="missing",
                    severity="critical",
                    priority_rank=1,
                ),
            ]
        )
        session.commit()

        # Deleting skill_1 cascades only its SkillGapItem, leaving analyses and skill_2 items
        session.delete(skill_1)
        session.commit()
        assert session.query(SkillGapAnalysis).count() == 2
        assert session.query(SkillGapItem).count() == 2

        # Deleting a1 cascades its SkillGapItem(s), leaving a2 and skill_2 intact
        session.delete(a1)
        session.commit()
        assert session.query(SkillGapAnalysis).count() == 1
        assert session.query(SkillGapItem).count() == 1
        assert session.query(Skill).count() == 1

        # Deleting role_2 cascades a2 and its remaining SkillGapItem
        session.delete(role_2)
        session.commit()
        assert session.query(SkillGapAnalysis).count() == 0
        assert session.query(SkillGapItem).count() == 0
        assert session.query(User).count() == 1
        assert session.query(Skill).count() == 1
    finally:
        session.close()
        engine.dispose()
