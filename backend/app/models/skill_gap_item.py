from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now

if TYPE_CHECKING:
    from .learning_path_item import LearningPathItem
    from .skill import Skill
    from .skill_gap_analysis import SkillGapAnalysis


class GapStatus(StrEnum):
    """Classification of a skill gap item relative to the target proficiency."""

    MISSING = "missing"
    PARTIAL = "partial"
    MET = "met"


class GapSeverity(StrEnum):
    """Impact severity of a skill gap item."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class SkillGapItem(Base):
    """Per-skill gap measurement within a SkillGapAnalysis."""

    __tablename__ = "skill_gap_items"
    __table_args__ = (
        CheckConstraint(
            "requirement_level IN ('core', 'required', 'preferred', 'optional')",
            name="requirement_level",
        ),
        CheckConstraint(
            "current_proficiency BETWEEN 0 AND 5",
            name="current_proficiency",
        ),
        CheckConstraint(
            "required_proficiency BETWEEN 1 AND 5",
            name="required_proficiency",
        ),
        CheckConstraint(
            "proficiency_gap BETWEEN 0 AND 5",
            name="proficiency_gap",
        ),
        CheckConstraint(
            "(current_proficiency >= required_proficiency AND proficiency_gap = 0) "
            "OR (current_proficiency < required_proficiency AND proficiency_gap = required_proficiency - current_proficiency)",
            name="gap_math",
        ),
        CheckConstraint(
            "gap_status IN ('missing', 'partial', 'met')",
            name="gap_status",
        ),
        CheckConstraint(
            "(gap_status = 'missing' AND current_proficiency = 0 AND proficiency_gap > 0) "
            "OR (gap_status = 'partial' AND current_proficiency > 0 AND proficiency_gap > 0) "
            "OR (gap_status = 'met' AND proficiency_gap = 0)",
            name="gap_status_consistency",
        ),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'none')",
            name="severity",
        ),
        CheckConstraint(
            "(gap_status = 'met' AND severity = 'none') "
            "OR (gap_status IN ('missing', 'partial') AND severity <> 'none')",
            name="severity_consistency",
        ),
        CheckConstraint(
            "priority_rank >= 1",
            name="priority_rank",
        ),
        CheckConstraint(
            "gap_status <> 'met' OR priority_rank IS NULL",
            name="priority_rank_consistency",
        ),
        UniqueConstraint(
            "analysis_id",
            "skill_id",
            name="uq_skill_gap_items_analysis_id_skill_id",
        ),
        UniqueConstraint(
            "analysis_id",
            "priority_rank",
            name="uq_skill_gap_items_analysis_id_priority_rank",
        ),
        Index(
            "ix_skill_gap_items_analysis_gap_priority",
            "analysis_id",
            "gap_status",
            "priority_rank",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skill_gap_analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requirement_level: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    current_proficiency: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    required_proficiency: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    proficiency_gap: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    gap_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    priority_rank: Mapped[int | None] = mapped_column(
        SmallInteger,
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

    analysis: Mapped[SkillGapAnalysis] = relationship(back_populates="items")
    skill: Mapped[Skill] = relationship(back_populates="gap_items")
    learning_path_items: Mapped[list[LearningPathItem]] = relationship(
        back_populates="skill_gap_item"
    )
