from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now

if TYPE_CHECKING:
    from .skill import Skill
    from .user import User


class SkillSource(StrEnum):
    """Allowed origin channels through which a user skill is recorded."""

    SELF_REPORTED = "self_reported"
    RESUME_PARSED = "resume_parsed"
    ASSESSED = "assessed"
    INFERRED = "inferred"


class UserSkill(Base):
    """Association model capturing a user's proficiency and verification per skill."""

    __tablename__ = "user_skills"
    __table_args__ = (
        CheckConstraint(
            "proficiency_level BETWEEN 1 AND 5",
            name="proficiency_level",
        ),
        CheckConstraint(
            "years_experience >= 0",
            name="years_experience",
        ),
        CheckConstraint(
            "source IN ('self_reported', 'resume_parsed', 'assessed', 'inferred')",
            name="source",
        ),
        CheckConstraint(
            "assessment_score BETWEEN 0 AND 100",
            name="assessment_score",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    proficiency_level: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    years_experience: Mapped[Decimal | None] = mapped_column(
        Numeric(4, 1),
        nullable=True,
    )
    source: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=SkillSource.SELF_REPORTED.value,
        server_default=text("'self_reported'"),
    )
    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    assessment_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    last_assessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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

    user: Mapped[User] = relationship(back_populates="skills")
    skill: Mapped[Skill] = relationship(back_populates="user_links")
