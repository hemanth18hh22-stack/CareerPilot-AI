from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now
from .user_profile import JobMarket

if TYPE_CHECKING:
    from .career_role import CareerRole
    from .skill import Skill


class RequirementLevel(StrEnum):
    """Allowed priority tiers for a skill within a career role."""

    CORE = "core"
    REQUIRED = "required"
    PREFERRED = "preferred"
    OPTIONAL = "optional"


class CareerRoleSkill(Base):
    """Market-aware mapping between career roles and required/preferred skills."""

    __tablename__ = "career_role_skills"
    __table_args__ = (
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market",
        ),
        CheckConstraint(
            "requirement_level IN ('core', 'required', 'preferred', 'optional')",
            name="requirement_level",
        ),
        CheckConstraint(
            "target_proficiency BETWEEN 1 AND 5",
            name="target_proficiency",
        ),
        CheckConstraint(
            "weight >= 0",
            name="weight",
        ),
    )

    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("career_roles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    job_market: Mapped[str] = mapped_column(
        String(10),
        primary_key=True,
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
    )
    requirement_level: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RequirementLevel.REQUIRED.value,
        server_default=text("'required'"),
    )
    target_proficiency: Mapped[int | None] = mapped_column(
        SmallInteger,
        nullable=True,
    )
    weight: Mapped[Decimal | None] = mapped_column(
        Numeric(4, 2),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
    )

    role: Mapped[CareerRole] = relationship(back_populates="skill_links")
    skill: Mapped[Skill] = relationship(back_populates="role_links")
