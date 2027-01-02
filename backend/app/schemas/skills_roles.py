from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ..models.career_role_skill import RequirementLevel
from ..models.user_profile import JobMarket


class SkillResponse(BaseModel):
    """Serialized representation of a Skill catalog entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    category: str
    description: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CareerRoleSkillResponse(BaseModel):
    """Serialized market-resolved requirement linking a career role to a skill."""

    model_config = ConfigDict(from_attributes=True)

    role_id: uuid.UUID
    skill_id: uuid.UUID
    job_market: JobMarket
    requirement_level: RequirementLevel
    target_proficiency: int | None = None
    weight: Decimal | None = None
    created_at: datetime
    updated_at: datetime
    skill: SkillResponse


class CareerRoleSummaryResponse(BaseModel):
    """Serialized summary representation of a CareerRole catalog entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    domain: str
    experience_level: str | None = None
    description: str | None = None
    job_market: JobMarket
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CareerRoleDetailResponse(CareerRoleSummaryResponse):
    """Serialized career role representation including market-resolved skills."""

    skills: list[CareerRoleSkillResponse] = Field(default_factory=list)
