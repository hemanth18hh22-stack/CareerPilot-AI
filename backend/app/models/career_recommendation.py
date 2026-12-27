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
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now
from .user_profile import JobMarket

if TYPE_CHECKING:
    from .career_role import CareerRole
    from .learning_path import LearningPath
    from .skill_gap_analysis import SkillGapAnalysis
    from .user import User


class RecommendationStatus(StrEnum):
    """Allowed lifecycle states for a career recommendation."""

    ACTIVE = "active"
    SAVED = "saved"
    DISMISSED = "dismissed"
    ARCHIVED = "archived"


class CareerRecommendation(Base):
    """Ranked career role recommendation generated per user and recommender run."""

    __tablename__ = "career_recommendations"
    __table_args__ = (
        CheckConstraint(
            "match_score BETWEEN 0 AND 100",
            name="match_score",
        ),
        CheckConstraint(
            "skill_match_score BETWEEN 0 AND 100",
            name="skill_match_score",
        ),
        CheckConstraint(
            "experience_match_score BETWEEN 0 AND 100",
            name="experience_match_score",
        ),
        CheckConstraint(
            "rank >= 1",
            name="rank",
        ),
        CheckConstraint(
            "status IN ('active', 'saved', 'dismissed', 'archived')",
            name="status",
        ),
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market",
        ),
        UniqueConstraint(
            "user_id",
            "run_id",
            "role_id",
            name="uq_career_recommendations_user_id_run_id_role_id",
        ),
        UniqueConstraint(
            "user_id",
            "run_id",
            "rank",
            name="uq_career_recommendations_user_id_run_id_rank",
        ),
        Index(
            "ix_career_recommendations_user_status_rank",
            "user_id",
            "status",
            "rank",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("career_roles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )
    match_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
    )
    skill_match_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
    )
    experience_match_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    rank: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RecommendationStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    job_market: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
    )
    explanation: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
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

    user: Mapped[User] = relationship(back_populates="recommendations")
    role: Mapped[CareerRole] = relationship(back_populates="recommendations")
    skill_gap_analyses: Mapped[list[SkillGapAnalysis]] = relationship(
        back_populates="recommendation"
    )
    learning_paths: Mapped[list[LearningPath]] = relationship(
        back_populates="recommendation"
    )
