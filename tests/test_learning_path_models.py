import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    DateTime,
    Numeric,
    SmallInteger,
    String,
    Text,
    Uuid,
    create_engine,
    event,
    select,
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
    DifficultyLevel,
    GapSeverity,
    GapStatus,
    JobMarket,
    LearningItemStatus,
    LearningPath,
    LearningPathItem,
    LearningPathStatus,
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


def _seed_base_entities(session: Session) -> dict:
    """Create reusable users, roles, skills, recommendations, and gap analyses."""
    user_a = User(email="learner.a@example.com", full_name="Learner A")
    user_b = User(email="learner.b@example.com", full_name="Learner B")
    role_backend = CareerRole(slug="backend-eng", title="Backend Engineer", domain="eng")
    role_data = CareerRole(slug="data-eng", title="Data Engineer", domain="data")
    skill_py = Skill(slug="python", name="Python", category="language")
    skill_pg = Skill(slug="postgresql", name="PostgreSQL", category="database")
    skill_docker = Skill(slug="docker", name="Docker", category="devops")
    session.add_all(
        [user_a, user_b, role_backend, role_data, skill_py, skill_pg, skill_docker]
    )
    session.commit()

    rec_a_india = CareerRecommendation(
        user=user_a,
        role=role_backend,
        run_id=uuid.uuid4(),
        match_score=Decimal("85.00"),
        skill_match_score=Decimal("80.00"),
        rank=1,
        job_market=JobMarket.INDIA.value,
    )
    rec_a_both = CareerRecommendation(
        user=user_a,
        role=role_backend,
        run_id=uuid.uuid4(),
        match_score=Decimal("82.00"),
        skill_match_score=Decimal("78.00"),
        rank=1,
        job_market=JobMarket.BOTH.value,
    )
    rec_b_backend = CareerRecommendation(
        user=user_b,
        role=role_backend,
        run_id=uuid.uuid4(),
        match_score=Decimal("75.00"),
        skill_match_score=Decimal("72.00"),
        rank=1,
        job_market=JobMarket.INDIA.value,
    )
    rec_a_data = CareerRecommendation(
        user=user_a,
        role=role_data,
        run_id=uuid.uuid4(),
        match_score=Decimal("70.00"),
        skill_match_score=Decimal("68.00"),
        rank=1,
        job_market=JobMarket.INDIA.value,
    )

    gap_a_india = SkillGapAnalysis(
        user=user_a,
        role=role_backend,
        recommendation=rec_a_india,
        job_market=JobMarket.INDIA.value,
        status=AnalysisStatus.COMPLETED.value,
        readiness_score=Decimal("55.00"),
        analyzed_at=datetime.now(timezone.utc),
    )
    gap_a_global = SkillGapAnalysis(
        user=user_a,
        role=role_backend,
        job_market=JobMarket.GLOBAL.value,
        status=AnalysisStatus.COMPLETED.value,
        readiness_score=Decimal("60.00"),
        analyzed_at=datetime.now(timezone.utc),
    )
    gap_b_india = SkillGapAnalysis(
        user=user_b,
        role=role_backend,
        recommendation=rec_b_backend,
        job_market=JobMarket.INDIA.value,
        status=AnalysisStatus.COMPLETED.value,
        readiness_score=Decimal("50.00"),
        analyzed_at=datetime.now(timezone.utc),
    )
    gap_a_data = SkillGapAnalysis(
        user=user_a,
        role=role_data,
        recommendation=rec_a_data,
        job_market=JobMarket.INDIA.value,
        status=AnalysisStatus.COMPLETED.value,
        readiness_score=Decimal("48.00"),
        analyzed_at=datetime.now(timezone.utc),
    )
    session.add_all(
        [
            rec_a_india,
            rec_a_both,
            rec_b_backend,
            rec_a_data,
            gap_a_india,
            gap_a_global,
            gap_b_india,
            gap_a_data,
        ]
    )
    session.commit()

    gap_item_pg = SkillGapItem(
        analysis=gap_a_india,
        skill=skill_pg,
        requirement_level=RequirementLevel.CORE.value,
        current_proficiency=2,
        required_proficiency=4,
        proficiency_gap=2,
        gap_status=GapStatus.PARTIAL.value,
        severity=GapSeverity.HIGH.value,
        priority_rank=1,
    )
    gap_item_docker = SkillGapItem(
        analysis=gap_a_india,
        skill=skill_docker,
        requirement_level=RequirementLevel.REQUIRED.value,
        current_proficiency=0,
        required_proficiency=3,
        proficiency_gap=3,
        gap_status=GapStatus.MISSING.value,
        severity=GapSeverity.CRITICAL.value,
        priority_rank=2,
    )
    gap_item_other_analysis = SkillGapItem(
        analysis=gap_a_global,
        skill=skill_pg,
        requirement_level=RequirementLevel.CORE.value,
        current_proficiency=2,
        required_proficiency=4,
        proficiency_gap=2,
        gap_status=GapStatus.PARTIAL.value,
        severity=GapSeverity.HIGH.value,
        priority_rank=1,
    )
    session.add_all([gap_item_pg, gap_item_docker, gap_item_other_analysis])
    session.commit()

    return {
        "user_a": user_a,
        "user_b": user_b,
        "role_backend": role_backend,
        "role_data": role_data,
        "skill_py": skill_py,
        "skill_pg": skill_pg,
        "skill_docker": skill_docker,
        "rec_a_india": rec_a_india,
        "rec_a_both": rec_a_both,
        "rec_b_backend": rec_b_backend,
        "rec_a_data": rec_a_data,
        "gap_a_india": gap_a_india,
        "gap_a_global": gap_a_global,
        "gap_b_india": gap_b_india,
        "gap_a_data": gap_a_data,
        "gap_item_pg": gap_item_pg,
        "gap_item_docker": gap_item_docker,
        "gap_item_other_analysis": gap_item_other_analysis,
    }


def test_learning_path_mappers_metadata_and_relationships() -> None:
    """Verify mapper registration, columns, types, FKs, and relationships."""
    configure_mappers()
    assert {"learning_paths", "learning_path_items"}.issubset(
        Base.metadata.tables.keys()
    )

    lp_tbl = LearningPath.__table__
    assert list(lp_tbl.columns.keys()) == [
        "id",
        "user_id",
        "role_id",
        "recommendation_id",
        "skill_gap_analysis_id",
        "title",
        "summary",
        "job_market",
        "difficulty_level",
        "status",
        "progress_percentage",
        "total_estimated_hours",
        "started_at",
        "completed_at",
        "created_at",
        "updated_at",
    ]
    assert lp_tbl.primary_key.name == "pk_learning_paths"
    assert isinstance(lp_tbl.c.id.type, Uuid)
    assert isinstance(lp_tbl.c.title.type, String) and lp_tbl.c.title.type.length == 200
    assert isinstance(lp_tbl.c.summary.type, Text)
    assert lp_tbl.c.job_market.default.arg == "both"
    assert lp_tbl.c.difficulty_level.default.arg == "intermediate"
    assert lp_tbl.c.status.default.arg == "active"
    assert isinstance(lp_tbl.c.progress_percentage.type, Numeric)
    assert (
        lp_tbl.c.progress_percentage.type.precision,
        lp_tbl.c.progress_percentage.type.scale,
    ) == (5, 2)
    assert isinstance(lp_tbl.c.total_estimated_hours.type, Numeric)
    assert (
        lp_tbl.c.total_estimated_hours.type.precision,
        lp_tbl.c.total_estimated_hours.type.scale,
    ) == (6, 1)
    assert isinstance(lp_tbl.c.started_at.type, DateTime) and lp_tbl.c.started_at.type.timezone is True
    assert isinstance(lp_tbl.c.completed_at.type, DateTime) and lp_tbl.c.completed_at.type.timezone is True
    assert lp_tbl.c.updated_at.onupdate is not None

    lp_fks = {fk.parent.name: fk for fk in lp_tbl.foreign_keys}
    assert lp_fks["user_id"].target_fullname == "users.id"
    assert lp_fks["user_id"].ondelete == "CASCADE"
    assert lp_fks["role_id"].target_fullname == "career_roles.id"
    assert lp_fks["role_id"].ondelete == "CASCADE"
    assert lp_fks["recommendation_id"].target_fullname == "career_recommendations.id"
    assert lp_fks["recommendation_id"].ondelete == "SET NULL"
    assert lp_fks["skill_gap_analysis_id"].target_fullname == "skill_gap_analyses.id"
    assert lp_fks["skill_gap_analysis_id"].ondelete == "SET NULL"

    item_tbl = LearningPathItem.__table__
    assert list(item_tbl.columns.keys()) == [
        "id",
        "learning_path_id",
        "skill_id",
        "skill_gap_item_id",
        "title",
        "learning_objective",
        "sequence_order",
        "priority_rank",
        "estimated_hours",
        "difficulty_level",
        "resources",
        "status",
        "progress_percentage",
        "started_at",
        "completed_at",
        "created_at",
        "updated_at",
    ]
    assert item_tbl.primary_key.name == "pk_learning_path_items"
    assert isinstance(item_tbl.c.sequence_order.type, SmallInteger)
    assert isinstance(item_tbl.c.priority_rank.type, SmallInteger)
    assert isinstance(item_tbl.c.estimated_hours.type, Numeric)
    assert (
        item_tbl.c.estimated_hours.type.precision,
        item_tbl.c.estimated_hours.type.scale,
    ) == (5, 1)
    assert item_tbl.c.status.default.arg == "not_started"
    assert item_tbl.c.difficulty_level.default.arg == "intermediate"
    assert isinstance(
        item_tbl.c.resources.type.dialect_impl(postgresql.dialect()),
        postgresql.JSONB,
    )

    item_fks = {fk.parent.name: fk for fk in item_tbl.foreign_keys}
    assert item_fks["learning_path_id"].target_fullname == "learning_paths.id"
    assert item_fks["learning_path_id"].ondelete == "CASCADE"
    assert item_fks["skill_id"].target_fullname == "skills.id"
    assert item_fks["skill_id"].ondelete == "CASCADE"
    assert item_fks["skill_gap_item_id"].target_fullname == "skill_gap_items.id"
    assert item_fks["skill_gap_item_id"].ondelete == "SET NULL"

    assert User.learning_paths.property.back_populates == "user"
    assert "delete-orphan" in User.learning_paths.property.cascade
    assert CareerRole.learning_paths.property.back_populates == "role"
    assert "delete-orphan" in CareerRole.learning_paths.property.cascade
    assert CareerRecommendation.learning_paths.property.back_populates == "recommendation"
    assert "delete" not in CareerRecommendation.learning_paths.property.cascade
    assert SkillGapAnalysis.learning_paths.property.back_populates == "skill_gap_analysis"
    assert "delete" not in SkillGapAnalysis.learning_paths.property.cascade
    assert LearningPath.items.property.back_populates == "learning_path"
    assert "delete-orphan" in LearningPath.items.property.cascade
    assert Skill.learning_path_items.property.back_populates == "skill"
    assert "delete-orphan" in Skill.learning_path_items.property.cascade
    assert SkillGapItem.learning_path_items.property.back_populates == "skill_gap_item"
    assert "delete" not in SkillGapItem.learning_path_items.property.cascade


def test_learning_path_postgresql_ddl_and_alembic_discovery() -> None:
    """Verify PostgreSQL DDL compilation, constraints, indexes, and Alembic discovery."""
    pg_dialect = postgresql.dialect()
    lp_ddl = str(CreateTable(LearningPath.__table__).compile(dialect=pg_dialect))
    item_ddl = str(CreateTable(LearningPathItem.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in lp_ddl
    assert "job_market VARCHAR(10) DEFAULT 'both' NOT NULL" in lp_ddl
    assert "difficulty_level VARCHAR(20) DEFAULT 'intermediate' NOT NULL" in lp_ddl
    assert "status VARCHAR(20) DEFAULT 'active' NOT NULL" in lp_ddl
    assert "progress_percentage NUMERIC(5, 2) DEFAULT 0.00 NOT NULL" in lp_ddl
    assert "total_estimated_hours NUMERIC(6, 1) DEFAULT 0.0 NOT NULL" in lp_ddl
    assert "ON DELETE CASCADE" in lp_ddl
    assert "ON DELETE SET NULL" in lp_ddl
    for ck_name in (
        "ck_learning_paths_job_market_valid",
        "ck_learning_paths_difficulty_level_valid",
        "ck_learning_paths_status_valid",
        "ck_learning_paths_progress_percentage_range",
        "ck_learning_paths_total_estimated_hours_non_negative",
        "ck_learning_paths_completed_at_consistency",
        "ck_learning_paths_timestamp_order",
    ):
        assert ck_name in lp_ddl

    lp_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in LearningPath.__table__.indexes
    }
    assert (
        "CREATE UNIQUE INDEX uq_learning_paths_active_user_role_market "
        "ON learning_paths (user_id, role_id, job_market) "
        "WHERE status IN ('draft', 'active', 'paused')"
        == lp_indexes["uq_learning_paths_active_user_role_market"]
    )
    assert "ix_learning_paths_user_id_status" in lp_indexes
    assert "ix_learning_paths_role_id" in lp_indexes
    assert "ix_learning_paths_recommendation_id" in lp_indexes
    assert "ix_learning_paths_skill_gap_analysis_id" in lp_indexes

    assert "resources JSONB DEFAULT '[]'::jsonb NOT NULL" in item_ddl
    assert "status VARCHAR(20) DEFAULT 'not_started' NOT NULL" in item_ddl
    assert "CONSTRAINT ck_learning_path_items_resources_is_array CHECK (jsonb_typeof(resources) = 'array')" in item_ddl
    assert "uq_learning_path_items_path_sequence" in item_ddl
    assert "uq_learning_path_items_path_priority" in item_ddl
    for ck_name in (
        "ck_learning_path_items_sequence_order_positive",
        "ck_learning_path_items_priority_rank_positive",
        "ck_learning_path_items_estimated_hours_positive",
        "ck_learning_path_items_difficulty_level_valid",
        "ck_learning_path_items_status_valid",
        "ck_learning_path_items_progress_percentage_range",
        "ck_learning_path_items_resources_is_array",
        "ck_learning_path_items_status_progress_consistency",
        "ck_learning_path_items_completed_at_consistency",
        "ck_learning_path_items_timestamp_order",
    ):
        assert ck_name in item_ddl

    item_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in LearningPathItem.__table__.indexes
    }
    assert "ix_learning_path_items_learning_path_id" in item_indexes
    assert "ix_learning_path_items_skill_id" in item_indexes
    assert "ix_learning_path_items_skill_gap_item_id" in item_indexes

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
        assert {"learning_paths", "learning_path_items"}.issubset(added_tables)
    finally:
        engine.dispose()


def test_learning_path_cross_table_validation() -> None:
    """Verify cross-table user, role, market, analysis, and skill alignment checks."""
    engine, session = _create_sqlite_session()
    try:
        data = _seed_base_entities(session)

        # 1. Recommendation user/role/market mismatches on INSERT
        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                recommendation=data["rec_b_backend"],
                job_market=JobMarket.INDIA.value,
                title="Invalid User Rec",
            )
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        session.add(
            LearningPath(
                user_id=data["user_a"].id,
                role_id=data["role_backend"].id,
                recommendation_id=data["rec_a_data"].id,
                job_market=JobMarket.INDIA.value,
                title="Invalid Role Rec",
            )
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                recommendation=data["rec_a_india"],
                job_market=JobMarket.GLOBAL.value,
                title="Incompatible Market Rec",
            )
        )
        with pytest.raises(ValueError, match="job_market is incompatible"):
            session.commit()
        session.rollback()

        # 'both' recommendation is compatible with 'india' path
        compatible_path = LearningPath(
            user=data["user_a"],
            role=data["role_backend"],
            recommendation=data["rec_a_both"],
            skill_gap_analysis=data["gap_a_india"],
            job_market=JobMarket.INDIA.value,
            title="Backend India Roadmap",
        )
        session.add(compatible_path)
        session.commit()

        # 2. Gap analysis user/role/market mismatches
        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                skill_gap_analysis=data["gap_b_india"],
                job_market=JobMarket.INDIA.value,
                title="Wrong User Gap",
                status=LearningPathStatus.ARCHIVED.value,
            )
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                skill_gap_analysis=data["gap_a_data"],
                job_market=JobMarket.INDIA.value,
                title="Wrong Role Gap",
                status=LearningPathStatus.ARCHIVED.value,
            )
        )
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                skill_gap_analysis=data["gap_a_global"],
                job_market=JobMarket.BOTH.value,
                title="Wrong Market Gap",
            )
        )
        with pytest.raises(ValueError, match="must match the LearningPath job_market"):
            session.commit()
        session.rollback()

        # 3. LearningPathItem linked gap item validations
        # 3a. Mismatched skill
        session.add(
            LearningPathItem(
                learning_path=compatible_path,
                skill=data["skill_docker"],
                skill_gap_item=data["gap_item_pg"],
                title="Docker Basics",
                learning_objective="Learn containers",
                sequence_order=1,
                priority_rank=1,
                estimated_hours=Decimal("5.0"),
            )
        )
        with pytest.raises(ValueError, match="same skill"):
            session.commit()
        session.rollback()

        # 3b. Gap item belongs to a different analysis
        session.add(
            LearningPathItem(
                learning_path=compatible_path,
                skill=data["skill_pg"],
                skill_gap_item=data["gap_item_other_analysis"],
                title="PG Tuning",
                learning_objective="Tune PG",
                sequence_order=1,
                priority_rank=1,
                estimated_hours=Decimal("8.0"),
            )
        )
        with pytest.raises(ValueError, match="linked SkillGapAnalysis"):
            session.commit()
        session.rollback()

        # 3c. Path has no skill_gap_analysis linked, yet item links a skill_gap_item
        unlinked_path = LearningPath(
            user=data["user_b"],
            role=data["role_backend"],
            job_market=JobMarket.INDIA.value,
            title="Manual Path Without Gap Analysis",
        )
        session.add(unlinked_path)
        session.commit()

        session.add(
            LearningPathItem(
                learning_path_id=unlinked_path.id,
                skill_id=data["skill_pg"].id,
                skill_gap_item_id=data["gap_item_pg"].id,
                title="PG Foundations",
                learning_objective="Learn SQL",
                sequence_order=1,
                priority_rank=1,
                estimated_hours=Decimal("6.0"),
            )
        )
        with pytest.raises(ValueError, match="unless its LearningPath links to a SkillGapAnalysis"):
            session.commit()
        session.rollback()

        # 4. Dirty parent updates break alignment -> rejected on flush
        valid_item = LearningPathItem(
            learning_path=compatible_path,
            skill=data["skill_pg"],
            skill_gap_item=data["gap_item_pg"],
            title="PostgreSQL Indexing",
            learning_objective="Design effective indexes",
            sequence_order=1,
            priority_rank=1,
            estimated_hours=Decimal("10.0"),
        )
        session.add(valid_item)
        session.commit()

        data["rec_a_both"].job_market = JobMarket.GLOBAL.value
        with pytest.raises(ValueError, match="incompatible"):
            session.commit()
        session.rollback()

        data["gap_a_india"].role_id = data["role_data"].id
        with pytest.raises(ValueError, match="same user and career role"):
            session.commit()
        session.rollback()

        data["gap_item_pg"].skill_id = data["skill_py"].id
        with pytest.raises(ValueError, match="same skill"):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_learning_path_constraints_uniqueness_and_multi_item_per_skill() -> None:
    """Verify DB check constraints, uniqueness rules, and multi-item per skill support."""
    engine, session = _create_sqlite_session()
    try:
        data = _seed_base_entities(session)

        # Open path uniqueness includes draft, active, paused
        draft_path = LearningPath(
            user=data["user_a"],
            role=data["role_backend"],
            job_market=JobMarket.INDIA.value,
            status=LearningPathStatus.DRAFT.value,
            title="Draft Path",
        )
        session.add(draft_path)
        session.commit()

        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                job_market=JobMarket.INDIA.value,
                status=LearningPathStatus.ACTIVE.value,
                title="Conflicting Active Path",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Transitioning to paused still occupies the open slot
        draft_path.status = LearningPathStatus.PAUSED.value
        session.commit()

        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_backend"],
                job_market=JobMarket.INDIA.value,
                status=LearningPathStatus.ACTIVE.value,
                title="Still Conflicting Active Path",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Archiving frees the active slot; completed paths also allow replacement
        draft_path.status = LearningPathStatus.ARCHIVED.value
        session.commit()

        now = datetime.now(timezone.utc)
        completed_path = LearningPath(
            user=data["user_a"],
            role=data["role_backend"],
            job_market=JobMarket.INDIA.value,
            status=LearningPathStatus.COMPLETED.value,
            progress_percentage=Decimal("100.00"),
            started_at=now - timedelta(days=5),
            completed_at=now,
            title="Completed Path",
        )
        session.add(completed_path)
        session.commit()

        active_path = LearningPath(
            user=data["user_a"],
            role=data["role_backend"],
            skill_gap_analysis=data["gap_a_india"],
            job_market=JobMarket.INDIA.value,
            status=LearningPathStatus.ACTIVE.value,
            title="New Active Path",
        )
        session.add(active_path)
        session.commit()

        # Multiple learning items for the SAME skill in one path are allowed
        step1 = LearningPathItem(
            learning_path=active_path,
            skill=data["skill_pg"],
            skill_gap_item=data["gap_item_pg"],
            title="PostgreSQL Foundations",
            learning_objective="Write normalized DDL and joins",
            sequence_order=1,
            priority_rank=1,
            estimated_hours=Decimal("10.0"),
            difficulty_level=DifficultyLevel.BEGINNER.value,
            resources=[
                {
                    "title": "PostgreSQL Tutorial",
                    "url": "https://www.postgresql.org/docs/",
                    "resource_type": "documentation",
                }
            ],
        )
        step2 = LearningPathItem(
            learning_path=active_path,
            skill=data["skill_pg"],
            skill_gap_item=data["gap_item_pg"],
            title="PostgreSQL Query Tuning Project",
            learning_objective="Optimize slow queries using EXPLAIN ANALYZE",
            sequence_order=2,
            priority_rank=2,
            estimated_hours=Decimal("15.0"),
            difficulty_level=DifficultyLevel.ADVANCED.value,
        )
        session.add_all([step1, step2])
        session.commit()

        # Duplicate sequence_order fails
        session.add(
            LearningPathItem(
                learning_path=active_path,
                skill=data["skill_docker"],
                title="Dup Seq",
                learning_objective="Fail seq",
                sequence_order=1,
                priority_rank=3,
                estimated_hours=Decimal("4.0"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Duplicate priority_rank fails
        session.add(
            LearningPathItem(
                learning_path=active_path,
                skill=data["skill_docker"],
                title="Dup Priority",
                learning_objective="Fail priority",
                sequence_order=3,
                priority_rank=2,
                estimated_hours=Decimal("4.0"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Invalid JSON resources (object instead of array) rejected by CHECK
        session.add(
            LearningPathItem(
                learning_path=active_path,
                skill=data["skill_docker"],
                title="Invalid Resources",
                learning_objective="Must use array",
                sequence_order=3,
                priority_rank=3,
                estimated_hours=Decimal("4.0"),
                resources={"bad": "object"},  # type: ignore[arg-type]
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Completed item without 100% progress / completed_at rejected
        session.add(
            LearningPathItem(
                learning_path=active_path,
                skill=data["skill_docker"],
                title="Invalid Item Progress",
                learning_objective="Must match status",
                sequence_order=3,
                priority_rank=3,
                estimated_hours=Decimal("4.0"),
                status=LearningItemStatus.COMPLETED.value,
                progress_percentage=Decimal("50.00"),
                completed_at=now,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Completed path without completed_at rejected (empty path untouched by auto-sync)
        session.add(
            LearningPath(
                user=data["user_a"],
                role=data["role_data"],
                status=LearningPathStatus.COMPLETED.value,
                progress_percentage=Decimal("100.00"),
                title="Missing completed_at",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_learning_path_progress_rollups_skipped_and_empty_paths() -> None:
    """Verify hours sum, weighted progress, skipped handling, completion, and empty paths."""
    engine, session = _create_sqlite_session()
    try:
        data = _seed_base_entities(session)
        t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

        path = LearningPath(
            user=data["user_a"],
            role=data["role_backend"],
            skill_gap_analysis=data["gap_a_india"],
            job_market=JobMarket.INDIA.value,
            title="Progress Rollup Roadmap",
        )
        item1 = LearningPathItem(
            learning_path=path,
            skill=data["skill_pg"],
            skill_gap_item=data["gap_item_pg"],
            title="Step 1",
            learning_objective="SQL",
            sequence_order=1,
            priority_rank=1,
            estimated_hours=Decimal("10.0"),
            status=LearningItemStatus.COMPLETED.value,
            progress_percentage=Decimal("100.00"),
            started_at=t0,
            completed_at=t0 + timedelta(hours=10),
        )
        item2 = LearningPathItem(
            learning_path=path,
            skill=data["skill_docker"],
            skill_gap_item=data["gap_item_docker"],
            title="Step 2",
            learning_objective="Containers",
            sequence_order=2,
            priority_rank=2,
            estimated_hours=Decimal("30.0"),
            status=LearningItemStatus.IN_PROGRESS.value,
            progress_percentage=Decimal("50.00"),
            started_at=t0 + timedelta(hours=11),
        )
        session.add_all([path, item1, item2])
        session.commit()

        # Total = 10 + 30 = 40.0; weighted = (10*100 + 30*50) / 40 = 62.50
        assert path.total_estimated_hours == Decimal("40.0")
        assert path.progress_percentage == Decimal("62.50")
        assert path.status == LearningPathStatus.ACTIVE.value
        assert path.completed_at is None
        assert path.started_at is not None
        assert path.started_at.replace(tzinfo=None) == t0.replace(tzinfo=None)

        # Completing item2 finishes the path cleanly
        item2.status = LearningItemStatus.COMPLETED.value
        item2.progress_percentage = Decimal("100.00")
        item2.completed_at = t0 + timedelta(hours=40)
        session.commit()

        assert path.progress_percentage == Decimal("100.00")
        assert path.status == LearningPathStatus.COMPLETED.value
        assert path.completed_at is not None
        assert path.completed_at.replace(tzinfo=None) == (t0 + timedelta(hours=40)).replace(tzinfo=None)

        # Adding a new incomplete item reopens the completed path
        item3 = LearningPathItem(
            learning_path=path,
            skill=data["skill_py"],
            title="Step 3",
            learning_objective="Async Python",
            sequence_order=3,
            priority_rank=3,
            estimated_hours=Decimal("40.0"),
            status=LearningItemStatus.NOT_STARTED.value,
            progress_percentage=Decimal("0.00"),
        )
        session.add(item3)
        session.commit()

        assert path.total_estimated_hours == Decimal("80.0")
        assert path.progress_percentage == Decimal("50.00")
        assert path.status == LearningPathStatus.ACTIVE.value
        assert path.completed_at is None

        # Skipping item3 excludes its hours and completes remaining active curriculum
        item3.status = LearningItemStatus.SKIPPED.value
        item3.progress_percentage = Decimal("0.00")
        session.commit()

        assert path.total_estimated_hours == Decimal("40.0")
        assert path.progress_percentage == Decimal("100.00")
        assert path.status == LearningPathStatus.COMPLETED.value

        # Skipping ALL items results in 0.0 hours, 0.00%, and active (not completed)
        item1.status = LearningItemStatus.SKIPPED.value
        item1.progress_percentage = Decimal("0.00")
        item1.completed_at = None
        item2.status = LearningItemStatus.SKIPPED.value
        item2.progress_percentage = Decimal("0.00")
        item2.completed_at = None
        session.commit()

        assert path.total_estimated_hours == Decimal("0.0")
        assert path.progress_percentage == Decimal("0.00")
        assert path.status == LearningPathStatus.ACTIVE.value
        assert path.completed_at is None

        # Deleting all items keeps empty path consistent
        for itm in (item1, item2, item3):
            session.delete(itm)
        session.commit()

        assert path.total_estimated_hours == Decimal("0.0")
        assert path.progress_percentage == Decimal("0.00")
        assert path.status == LearningPathStatus.ACTIVE.value
        assert path.completed_at is None
    finally:
        session.close()
        engine.dispose()


def test_learning_path_cascade_and_set_null_deletions() -> None:
    """Verify ON DELETE SET NULL retention and ON DELETE CASCADE cleanup."""
    engine, session = _create_sqlite_session()
    try:
        data = _seed_base_entities(session)
        path = LearningPath(
            user=data["user_a"],
            role=data["role_backend"],
            recommendation=data["rec_a_india"],
            skill_gap_analysis=data["gap_a_india"],
            job_market=JobMarket.INDIA.value,
            title="Cascade Check Path",
        )
        item_pg = LearningPathItem(
            learning_path=path,
            skill=data["skill_pg"],
            skill_gap_item=data["gap_item_pg"],
            title="PG Step",
            learning_objective="Indexing",
            sequence_order=1,
            priority_rank=1,
            estimated_hours=Decimal("8.0"),
        )
        item_py = LearningPathItem(
            learning_path=path,
            skill=data["skill_py"],
            title="Python Step",
            learning_objective="Typing",
            sequence_order=2,
            priority_rank=2,
            estimated_hours=Decimal("6.0"),
        )
        session.add_all([path, item_pg, item_py])
        session.commit()

        path_id = path.id
        pg_item_id = item_pg.id
        py_item_id = item_py.id

        # Deleting recommendation and gap analysis preserves path & items with NULL FKs
        session.delete(data["rec_a_india"])
        session.delete(data["gap_a_india"])
        session.commit()
        session.expire_all()

        reloaded_path = session.get(LearningPath, path_id)
        reloaded_pg_item = session.get(LearningPathItem, pg_item_id)
        assert reloaded_path is not None
        assert reloaded_path.recommendation_id is None
        assert reloaded_path.skill_gap_analysis_id is None
        assert reloaded_pg_item is not None
        assert reloaded_pg_item.skill_gap_item_id is None

        # Deleting a skill cascades to its learning_path_items, leaving sibling items intact
        session.delete(data["skill_pg"])
        session.commit()
        assert session.get(LearningPathItem, pg_item_id) is None
        assert session.get(LearningPathItem, py_item_id) is not None

        # Deleting user cascades to learning_path and remaining items
        session.delete(data["user_a"])
        session.commit()
        assert session.get(LearningPath, path_id) is None
        assert session.get(LearningPathItem, py_item_id) is None
        remaining_paths = session.scalars(select(LearningPath)).all()
        assert remaining_paths == []
    finally:
        session.close()
        engine.dispose()
