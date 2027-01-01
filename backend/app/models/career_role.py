from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    String,
    Text,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now
from .user_profile import JobMarket

if TYPE_CHECKING:
    from .career_recommendation import CareerRecommendation
    from .career_role_skill import CareerRoleSkill
    from .chat_conversation import ChatConversation
    from .learning_path import LearningPath
    from .skill_gap_analysis import SkillGapAnalysis


class CareerRole(Base):
    """Master career role catalog model."""

    __tablename__ = "career_roles"
    __table_args__ = (
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    slug: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        unique=True,
    )
    title: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    domain: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        index=True,
    )
    experience_level: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    job_market: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
        index=True,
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

    skill_links: Mapped[list[CareerRoleSkill]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    recommendations: Mapped[list[CareerRecommendation]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    skill_gap_analyses: Mapped[list[SkillGapAnalysis]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    learning_paths: Mapped[list[LearningPath]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    chat_conversations: Mapped[list[ChatConversation]] = relationship(
        back_populates="role",
    )
