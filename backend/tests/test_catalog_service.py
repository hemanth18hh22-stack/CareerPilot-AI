import sys
import uuid
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.database import Base
from app.models import (
    CareerRole,
    CareerRoleSkill,
    JobMarket,
    RequirementLevel,
    Skill,
)
from app.schemas import (
    CareerRoleDetailResponse,
    CareerRoleSkillResponse,
    CareerRoleSummaryResponse,
    SkillResponse,
)
from app.services.catalog_service import (
    get_career_role_detail,
    list_career_roles,
    list_skills,
    resolve_role_skills,
)
from app.services.exceptions import InvalidInputError, NotFoundError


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


def _seed_catalog_fixtures(db: Session) -> dict[str, object]:
    """Seed isolated skills, roles, and market-specific links."""
    python_skill = Skill(
        slug="python",
        name="Python",
        category="Backend",
        description="General-purpose programming language.",
        is_active=True,
    )
    fastapi_skill = Skill(
        slug="fastapi",
        name="FastAPI",
        category="Backend",
        description="High-performance Python web API framework.",
        is_active=True,
    )
    upi_skill = Skill(
        slug="upi-payments",
        name="UPI Payments Integration",
        category="FinTech",
        description="Unified Payments Interface 100% compliant APIs.",
        is_active=True,
    )
    compliance_skill = Skill(
        slug="soc2_audit",
        name="SOC2_Compliance",
        category="Security",
        description="Global security and compliance auditing.",
        is_active=True,
    )
    legacy_skill = Skill(
        slug="soap-xml",
        name="Legacy SOAP",
        category="Backend",
        description="Deprecated legacy XML protocol.",
        is_active=False,
    )
    db.add_all(
        [
            python_skill,
            fastapi_skill,
            upi_skill,
            compliance_skill,
            legacy_skill,
        ]
    )

    shared_role = CareerRole(
        slug="backend-ai-engineer",
        title="Backend AI Engineer",
        domain="Engineering",
        experience_level="mid",
        description="Builds scalable backend services and AI integrations.",
        job_market=JobMarket.BOTH.value,
        is_active=True,
    )
    india_role = CareerRole(
        slug="india-fintech-backend",
        title="India FinTech Backend Engineer",
        domain="FinTech",
        experience_level="entry",
        description="Builds payment rails for India.",
        job_market=JobMarket.INDIA.value,
        is_active=True,
    )
    global_role = CareerRole(
        slug="global-platform-architect",
        title="Global Platform Architect",
        domain="Engineering",
        experience_level="senior",
        description="Designs multi-region global cloud platforms.",
        job_market=JobMarket.GLOBAL.value,
        is_active=True,
    )
    inactive_role = CareerRole(
        slug="archived-role",
        title="Archived Role",
        domain="Engineering",
        experience_level="mid",
        description="No longer active.",
        job_market=JobMarket.BOTH.value,
        is_active=False,
    )
    db.add_all([shared_role, india_role, global_role, inactive_role])
    db.flush()

    role_links = [
        # Python: both baseline + india override (higher target_proficiency & weight)
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=python_skill.id,
            job_market=JobMarket.BOTH.value,
            requirement_level=RequirementLevel.REQUIRED.value,
            target_proficiency=3,
            weight=Decimal("0.70"),
        ),
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=python_skill.id,
            job_market=JobMarket.INDIA.value,
            requirement_level=RequirementLevel.CORE.value,
            target_proficiency=4,
            weight=Decimal("0.95"),
        ),
        # FastAPI: both baseline + global override
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=fastapi_skill.id,
            job_market=JobMarket.BOTH.value,
            requirement_level=RequirementLevel.PREFERRED.value,
            target_proficiency=3,
            weight=Decimal("0.50"),
        ),
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=fastapi_skill.id,
            job_market=JobMarket.GLOBAL.value,
            requirement_level=RequirementLevel.CORE.value,
            target_proficiency=4,
            weight=Decimal("0.85"),
        ),
        # UPI: india-only requirement
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=upi_skill.id,
            job_market=JobMarket.INDIA.value,
            requirement_level=RequirementLevel.PREFERRED.value,
            target_proficiency=3,
            weight=Decimal("0.60"),
        ),
        # SOC2: global-only requirement
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=compliance_skill.id,
            job_market=JobMarket.GLOBAL.value,
            requirement_level=RequirementLevel.OPTIONAL.value,
            target_proficiency=2,
            weight=Decimal("0.30"),
        ),
        # Inactive skill linked to shared_role across both markets
        CareerRoleSkill(
            role_id=shared_role.id,
            skill_id=legacy_skill.id,
            job_market=JobMarket.BOTH.value,
            requirement_level=RequirementLevel.OPTIONAL.value,
            target_proficiency=1,
            weight=Decimal("0.10"),
        ),
        # Skill attached to inactive role
        CareerRoleSkill(
            role_id=inactive_role.id,
            skill_id=python_skill.id,
            job_market=JobMarket.BOTH.value,
            requirement_level=RequirementLevel.CORE.value,
            target_proficiency=4,
            weight=Decimal("1.00"),
        ),
    ]
    db.add_all(role_links)
    db.commit()

    return {
        "skills": {
            "python": python_skill,
            "fastapi": fastapi_skill,
            "upi": upi_skill,
            "compliance": compliance_skill,
            "legacy": legacy_skill,
        },
        "roles": {
            "shared": shared_role,
            "india": india_role,
            "global": global_role,
            "inactive": inactive_role,
        },
    }


def test_list_skills_filters_active_category_and_search() -> None:
    """Verify list_skills active default, category normalization, and wildcard-safe search."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            _seed_catalog_fixtures(db)

            active_skills = list_skills(db)
            assert [s.slug for s in active_skills] == [
                "fastapi",
                "python",
                "upi-payments",
                "soc2_audit",
            ]

            all_skills = list_skills(db, active_only=False)
            assert len(all_skills) == 5
            assert any(s.slug == "soap-xml" for s in all_skills)

            backend_active = list_skills(db, category="  backend ")
            assert [s.slug for s in backend_active] == ["fastapi", "python"]

            backend_all = list_skills(db, category="BACKEND", active_only=False)
            assert [s.slug for s in backend_all] == ["fastapi", "soap-xml", "python"]

            search_by_name = list_skills(db, search="  FastAPI ")
            assert [s.slug for s in search_by_name] == ["fastapi"]

            search_with_percent = list_skills(db, search="100%")
            assert [s.slug for s in search_with_percent] == ["upi-payments"]

            search_with_underscore = list_skills(db, search="soc2_compliance")
            assert [s.slug for s in search_with_underscore] == ["soc2_audit"]

            blank_filters = list_skills(db, category="   ", search="  ")
            assert len(blank_filters) == 4
    finally:
        engine.dispose()


def test_list_skills_rejects_invalid_filter_types() -> None:
    """Verify non-string category/search inputs raise InvalidInputError."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            with pytest.raises(InvalidInputError):
                list_skills(db, category=123)  # type: ignore[arg-type]

            with pytest.raises(InvalidInputError):
                list_skills(db, search=["python"])  # type: ignore[arg-type]
    finally:
        engine.dispose()


def test_list_career_roles_filters_domain_experience_market_and_active() -> None:
    """Verify list_career_roles handles active flag, domain, experience level, and markets."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            _seed_catalog_fixtures(db)

            active_roles = list_career_roles(db)
            assert {r.slug for r in active_roles} == {
                "backend-ai-engineer",
                "india-fintech-backend",
                "global-platform-architect",
            }

            all_roles = list_career_roles(db, active_only=False)
            assert len(all_roles) == 4

            engineering_roles = list_career_roles(db, domain="  ENGINEERING ")
            assert [r.slug for r in engineering_roles] == [
                "backend-ai-engineer",
                "global-platform-architect",
            ]

            mid_roles = list_career_roles(db, experience_level="MID")
            assert [r.slug for r in mid_roles] == ["backend-ai-engineer"]

            india_roles = list_career_roles(db, job_market=JobMarket.INDIA)
            assert {r.slug for r in india_roles} == {
                "backend-ai-engineer",
                "india-fintech-backend",
            }

            global_roles = list_career_roles(db, job_market="  GLOBAL ")
            assert {r.slug for r in global_roles} == {
                "backend-ai-engineer",
                "global-platform-architect",
            }

            both_roles = list_career_roles(db, job_market="both")
            assert {r.slug for r in both_roles} == {
                "backend-ai-engineer",
                "india-fintech-backend",
                "global-platform-architect",
            }

            with pytest.raises(InvalidInputError):
                list_career_roles(db, job_market="europe")

            with pytest.raises(InvalidInputError):
                list_career_roles(db, domain=42)  # type: ignore[arg-type]

            with pytest.raises(InvalidInputError):
                list_career_roles(db, experience_level=99)  # type: ignore[arg-type]
    finally:
        engine.dispose()


def test_get_career_role_detail_market_override_precedence_and_no_duplicates() -> None:
    """Verify market-specific links override 'both' baseline without duplicate skills."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            fixtures = _seed_catalog_fixtures(db)
            shared_role = fixtures["roles"]["shared"]
            assert isinstance(shared_role, CareerRole)

            india_detail = get_career_role_detail(
                db,
                shared_role.id,
                job_market="india",
            )
            assert isinstance(india_detail, CareerRoleDetailResponse)
            india_slugs = [item.skill.slug for item in india_detail.skills]
            assert len(india_slugs) == len(set(india_slugs))
            assert india_slugs == ["python", "upi-payments", "fastapi"]

            india_by_slug = {item.skill.slug: item for item in india_detail.skills}
            assert india_by_slug["python"].job_market == JobMarket.INDIA
            assert india_by_slug["python"].requirement_level == RequirementLevel.CORE
            assert india_by_slug["python"].target_proficiency == 4
            assert india_by_slug["python"].weight == Decimal("0.95")
            assert india_by_slug["fastapi"].job_market == JobMarket.BOTH
            assert india_by_slug["upi-payments"].job_market == JobMarket.INDIA

            global_detail = get_career_role_detail(
                db,
                shared_role.id,
                job_market=JobMarket.GLOBAL,
            )
            global_slugs = [item.skill.slug for item in global_detail.skills]
            assert len(global_slugs) == len(set(global_slugs))
            assert global_slugs == ["fastapi", "python", "soc2_audit"]

            global_by_slug = {item.skill.slug: item for item in global_detail.skills}
            assert global_by_slug["fastapi"].job_market == JobMarket.GLOBAL
            assert global_by_slug["fastapi"].requirement_level == RequirementLevel.CORE
            assert global_by_slug["fastapi"].target_proficiency == 4
            assert global_by_slug["python"].job_market == JobMarket.BOTH
            assert global_by_slug["soc2_audit"].job_market == JobMarket.GLOBAL

            both_detail = get_career_role_detail(
                db,
                shared_role.id,
                job_market="both",
            )
            both_slugs = [item.skill.slug for item in both_detail.skills]
            assert len(both_slugs) == len(set(both_slugs))
            assert both_slugs == ["python", "fastapi"]
            assert all(item.job_market == JobMarket.BOTH for item in both_detail.skills)
    finally:
        engine.dispose()


def test_get_career_role_detail_uses_configured_default_and_handles_inactive_and_missing(
    monkeypatch,
) -> None:
    """Verify configured market default, inactive role/skill handling, and error cases."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            fixtures = _seed_catalog_fixtures(db)
            shared_role = fixtures["roles"]["shared"]
            inactive_role = fixtures["roles"]["inactive"]
            assert isinstance(shared_role, CareerRole)
            assert isinstance(inactive_role, CareerRole)

            monkeypatch.setenv("DEFAULT_JOB_MARKET_PREFERENCE", "india")
            get_settings.cache_clear()
            default_india = get_career_role_detail(db, shared_role.id)
            assert [item.skill.slug for item in default_india.skills] == [
                "python",
                "upi-payments",
                "fastapi",
            ]

            with_inactive_skills = get_career_role_detail(
                db,
                shared_role.id,
                job_market="both",
                active_skills_only=False,
            )
            assert [item.skill.slug for item in with_inactive_skills.skills] == [
                "python",
                "fastapi",
                "soap-xml",
            ]

            with pytest.raises(NotFoundError):
                get_career_role_detail(db, uuid.uuid4())

            with pytest.raises(NotFoundError):
                get_career_role_detail(db, inactive_role.id)

            inactive_detail = get_career_role_detail(
                db,
                inactive_role.id,
                job_market="both",
                active_only=False,
            )
            assert inactive_detail.is_active is False
            assert [item.skill.slug for item in inactive_detail.skills] == ["python"]

            with pytest.raises(InvalidInputError):
                get_career_role_detail(db, shared_role.id, job_market="apac")
    finally:
        engine.dispose()


def test_catalog_pydantic_response_serialization_and_resolve_helper() -> None:
    """Verify Pydantic response schemas validate ORM models and helper outputs cleanly."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            fixtures = _seed_catalog_fixtures(db)
            shared_role = fixtures["roles"]["shared"]
            assert isinstance(shared_role, CareerRole)

            skills = list_skills(db)
            serialized_skills = [SkillResponse.model_validate(skill) for skill in skills]
            assert serialized_skills[0].slug == "fastapi"

            roles = list_career_roles(db)
            serialized_roles = [
                CareerRoleSummaryResponse.model_validate(role) for role in roles
            ]
            assert any(role.slug == "backend-ai-engineer" for role in serialized_roles)

            resolved_links = resolve_role_skills(
                shared_role.skill_links,
                job_market="india",
            )
            serialized_links = [
                CareerRoleSkillResponse.model_validate(link) for link in resolved_links
            ]
            assert [link.skill.slug for link in serialized_links] == [
                "python",
                "upi-payments",
                "fastapi",
            ]

            detail = get_career_role_detail(db, shared_role.id, job_market="india")
            round_trip = CareerRoleDetailResponse.model_validate(detail)
            assert round_trip.id == shared_role.id
            assert round_trip.job_market == JobMarket.BOTH
            assert len(round_trip.skills) == 3
    finally:
        engine.dispose()


def test_list_skills_combined_category_and_search_filters() -> None:
    """Verify list_skills requires both category and search to match when combined."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            db.add_all(
                [
                    Skill(
                        slug="python-api",
                        name="Python API",
                        category="Backend",
                        description="Builds backend REST services.",
                        is_active=True,
                    ),
                    Skill(
                        slug="sql-tuning",
                        name="SQL Tuning",
                        category="Backend",
                        description="Database indexing and query plans.",
                        is_active=True,
                    ),
                    Skill(
                        slug="react-api",
                        name="React API Client",
                        category="Frontend",
                        description="Consumes browser REST endpoints.",
                        is_active=True,
                    ),
                    Skill(
                        slug="legacy-api",
                        name="Legacy API",
                        category="Backend",
                        description="Deprecated backend gateway.",
                        is_active=False,
                    ),
                ]
            )
            db.commit()

            combined_active = list_skills(db, category="  backend ", search="  api ")
            assert [s.slug for s in combined_active] == ["python-api"]

            combined_including_inactive = list_skills(
                db,
                category="Backend",
                search="api",
                active_only=False,
            )
            assert [s.slug for s in combined_including_inactive] == [
                "legacy-api",
                "python-api",
            ]
    finally:
        engine.dispose()


def test_list_career_roles_combined_domain_experience_and_market_filters() -> None:
    """Verify combined domain, experience, and market filters with Both inclusion."""
    engine, session_factory = _create_sqlite_session_factory()
    try:
        with session_factory() as db:
            db.add_all(
                [
                    CareerRole(
                        slug="eng-mid-both",
                        title="Platform Engineer",
                        domain="Engineering",
                        experience_level="mid",
                        job_market=JobMarket.BOTH.value,
                        is_active=True,
                    ),
                    CareerRole(
                        slug="eng-mid-india",
                        title="India Systems Engineer",
                        domain="Engineering",
                        experience_level="mid",
                        job_market=JobMarket.INDIA.value,
                        is_active=True,
                    ),
                    CareerRole(
                        slug="eng-mid-global",
                        title="Global Cloud Engineer",
                        domain="Engineering",
                        experience_level="mid",
                        job_market=JobMarket.GLOBAL.value,
                        is_active=True,
                    ),
                    CareerRole(
                        slug="eng-senior-india",
                        title="Senior India Engineer",
                        domain="Engineering",
                        experience_level="senior",
                        job_market=JobMarket.INDIA.value,
                        is_active=True,
                    ),
                    CareerRole(
                        slug="data-mid-india",
                        title="India Data Engineer",
                        domain="Data",
                        experience_level="mid",
                        job_market=JobMarket.INDIA.value,
                        is_active=True,
                    ),
                    CareerRole(
                        slug="eng-mid-both-inactive",
                        title="Archived Mid Engineer",
                        domain="Engineering",
                        experience_level="mid",
                        job_market=JobMarket.BOTH.value,
                        is_active=False,
                    ),
                ]
            )
            db.commit()

            india_filtered = list_career_roles(
                db,
                domain="  engineering ",
                experience_level=" MID ",
                job_market="india",
            )
            assert {r.slug for r in india_filtered} == {
                "eng-mid-both",
                "eng-mid-india",
            }

            global_filtered = list_career_roles(
                db,
                domain="Engineering",
                experience_level="mid",
                job_market=JobMarket.GLOBAL,
            )
            assert {r.slug for r in global_filtered} == {
                "eng-mid-both",
                "eng-mid-global",
            }

            both_filtered = list_career_roles(
                db,
                domain="Engineering",
                experience_level="mid",
                job_market="both",
            )
            assert {r.slug for r in both_filtered} == {
                "eng-mid-both",
                "eng-mid-india",
                "eng-mid-global",
            }
    finally:
        engine.dispose()
