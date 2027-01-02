"""Read-only catalog service for skills, career roles, and market-specific skills."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..models.career_role import CareerRole
from ..models.career_role_skill import CareerRoleSkill, RequirementLevel
from ..models.skill import Skill
from ..models.user_profile import JobMarket
from ..schemas.skills_roles import (
    CareerRoleDetailResponse,
    CareerRoleSkillResponse,
    CareerRoleSummaryResponse,
)
from .exceptions import InvalidInputError, NotFoundError
from .user_service import resolve_job_market

_REQUIREMENT_PRIORITY: dict[str, int] = {
    RequirementLevel.CORE.value: 0,
    RequirementLevel.REQUIRED.value: 1,
    RequirementLevel.PREFERRED.value: 2,
    RequirementLevel.OPTIONAL.value: 3,
}


def _normalize_filter_text(value: str | None, *, field_name: str) -> str | None:
    """Validate and normalize an optional filter string."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidInputError(f"{field_name} must be a string.")
    normalized = value.strip().lower()
    return normalized or None


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters for literal substring matching."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def resolve_role_skills(
    skill_links: Sequence[CareerRoleSkill],
    *,
    job_market: JobMarket | str | None = None,
    active_skills_only: bool = True,
) -> list[CareerRoleSkill]:
    """Resolve market-specific CareerRoleSkill links without duplicate skills.

    - For ``india`` or ``global``, prefer the market-specific row over the
      ``both`` baseline for the same ``skill_id``.
    - For ``both``, keep only the ``both`` baseline rows consistently.
    """
    resolved_market = resolve_job_market(job_market)
    selected_by_skill: dict[uuid.UUID, CareerRoleSkill] = {}

    for link in skill_links:
        skill = link.skill
        if skill is None:
            continue
        if active_skills_only and not skill.is_active:
            continue

        if resolved_market == JobMarket.BOTH.value:
            if link.job_market != JobMarket.BOTH.value:
                continue
            selected_by_skill.setdefault(link.skill_id, link)
            continue

        if link.job_market not in (resolved_market, JobMarket.BOTH.value):
            continue

        existing = selected_by_skill.get(link.skill_id)
        if existing is None or (
            existing.job_market == JobMarket.BOTH.value
            and link.job_market == resolved_market
        ):
            selected_by_skill[link.skill_id] = link

    return sorted(
        selected_by_skill.values(),
        key=lambda item: (
            _REQUIREMENT_PRIORITY.get(item.requirement_level, 99),
            -(item.weight if item.weight is not None else Decimal("-1")),
            item.skill.name.lower(),
            str(item.skill_id),
        ),
    )


def list_skills(
    db: Session,
    *,
    category: str | None = None,
    search: str | None = None,
    active_only: bool = True,
) -> list[Skill]:
    """List catalog skills filtered by category, search term, and active status."""
    normalized_category = _normalize_filter_text(category, field_name="category")
    normalized_search = _normalize_filter_text(search, field_name="search")

    stmt = select(Skill)
    if active_only:
        stmt = stmt.where(Skill.is_active.is_(True))
    if normalized_category is not None:
        stmt = stmt.where(func.lower(Skill.category) == normalized_category)
    if normalized_search is not None:
        pattern = f"%{_escape_like(normalized_search)}%"
        stmt = stmt.where(
            or_(
                Skill.name.ilike(pattern, escape="\\"),
                Skill.slug.ilike(pattern, escape="\\"),
                func.coalesce(Skill.description, "").ilike(pattern, escape="\\"),
            )
        )

    stmt = stmt.order_by(
        func.lower(Skill.category).asc(),
        func.lower(Skill.name).asc(),
        Skill.id.asc(),
    )
    return list(db.scalars(stmt).all())


def list_career_roles(
    db: Session,
    *,
    domain: str | None = None,
    experience_level: str | None = None,
    job_market: JobMarket | str | None = None,
    active_only: bool = True,
) -> list[CareerRole]:
    """List catalog career roles filtered by domain, experience, market, and status."""
    normalized_domain = _normalize_filter_text(domain, field_name="domain")
    normalized_level = _normalize_filter_text(
        experience_level,
        field_name="experience_level",
    )
    resolved_market = resolve_job_market(job_market) if job_market is not None else None

    stmt = select(CareerRole)
    if active_only:
        stmt = stmt.where(CareerRole.is_active.is_(True))
    if normalized_domain is not None:
        stmt = stmt.where(func.lower(CareerRole.domain) == normalized_domain)
    if normalized_level is not None:
        stmt = stmt.where(
            func.lower(func.coalesce(CareerRole.experience_level, ""))
            == normalized_level
        )
    if resolved_market in (JobMarket.INDIA.value, JobMarket.GLOBAL.value):
        stmt = stmt.where(
            CareerRole.job_market.in_((resolved_market, JobMarket.BOTH.value))
        )

    stmt = stmt.order_by(
        func.lower(CareerRole.domain).asc(),
        func.lower(CareerRole.title).asc(),
        CareerRole.id.asc(),
    )
    return list(db.scalars(stmt).all())


def get_career_role_detail(
    db: Session,
    role_id: uuid.UUID,
    *,
    job_market: JobMarket | str | None = None,
    active_only: bool = True,
    active_skills_only: bool = True,
) -> CareerRoleDetailResponse:
    """Fetch a career role and resolve its market-specific required skills."""
    resolved_market = resolve_job_market(job_market)

    stmt = (
        select(CareerRole)
        .options(
            selectinload(CareerRole.skill_links).joinedload(CareerRoleSkill.skill)
        )
        .where(CareerRole.id == role_id)
    )
    if active_only:
        stmt = stmt.where(CareerRole.is_active.is_(True))

    role = db.scalar(stmt)
    if role is None:
        raise NotFoundError(f"Career role {role_id} was not found.")

    resolved_links = resolve_role_skills(
        role.skill_links,
        job_market=resolved_market,
        active_skills_only=active_skills_only,
    )
    summary = CareerRoleSummaryResponse.model_validate(role)
    return CareerRoleDetailResponse(
        **summary.model_dump(),
        skills=[CareerRoleSkillResponse.model_validate(link) for link in resolved_links],
    )
