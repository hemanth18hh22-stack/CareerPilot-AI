from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.expression import ColumnElement

from ..database.base import Base, utc_now
from .learning_path import DifficultyLevel

if TYPE_CHECKING:
    from .learning_path import LearningPath
    from .skill import Skill
    from .skill_gap_item import SkillGapItem


class LearningItemStatus(StrEnum):
    """Allowed execution states for an individual learning path step."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class _JsonIsArrayExpr(ColumnElement[bool]):
    """Dialect-aware expression verifying a JSON/JSONB column holds a JSON array."""

    inherit_cache = True

    def __init__(self, column_name: str) -> None:
        self.column_name = column_name


@compiles(_JsonIsArrayExpr)
def _compile_json_is_array_default(element: _JsonIsArrayExpr, compiler, **kw) -> str:
    return f"json_type({element.column_name}) = 'array'"


@compiles(_JsonIsArrayExpr, "postgresql")
def _compile_json_is_array_pg(element: _JsonIsArrayExpr, compiler, **kw) -> str:
    return f"jsonb_typeof({element.column_name}) = 'array'"


class _EmptyJsonArrayExpr(ColumnElement[Any]):
    """Dialect-aware empty JSON array server default (JSONB on PostgreSQL)."""

    inherit_cache = True


@compiles(_EmptyJsonArrayExpr)
def _compile_empty_json_array_default(
    element: _EmptyJsonArrayExpr, compiler, **kw
) -> str:
    return "'[]'"


@compiles(_EmptyJsonArrayExpr, "postgresql")
def _compile_empty_json_array_pg(
    element: _EmptyJsonArrayExpr, compiler, **kw
) -> str:
    return "'[]'::jsonb"


class LearningPathItem(Base):
    """Ordered, prioritized learning milestone inside a personalized LearningPath."""

    __tablename__ = "learning_path_items"
    __table_args__ = (
        UniqueConstraint(
            "learning_path_id",
            "sequence_order",
            name="uq_learning_path_items_path_sequence",
        ),
        UniqueConstraint(
            "learning_path_id",
            "priority_rank",
            name="uq_learning_path_items_path_priority",
        ),
        CheckConstraint(
            "sequence_order >= 1",
            name="sequence_order_positive",
        ),
        CheckConstraint(
            "priority_rank >= 1",
            name="priority_rank_positive",
        ),
        CheckConstraint(
            "estimated_hours > 0",
            name="estimated_hours_positive",
        ),
        CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced')",
            name="difficulty_level_valid",
        ),
        CheckConstraint(
            "status IN ('not_started', 'in_progress', 'completed', 'skipped')",
            name="status_valid",
        ),
        CheckConstraint(
            "progress_percentage >= 0 AND progress_percentage <= 100",
            name="progress_percentage_range",
        ),
        CheckConstraint(
            _JsonIsArrayExpr("resources"),
            name="resources_is_array",
        ),
        CheckConstraint(
            "(status = 'not_started' AND progress_percentage = 0) "
            "OR (status = 'in_progress' AND progress_percentage >= 0 AND progress_percentage < 100) "
            "OR (status = 'completed' AND progress_percentage = 100) "
            "OR (status = 'skipped' AND progress_percentage = 0)",
            name="status_progress_consistency",
        ),
        CheckConstraint(
            "(status <> 'completed' AND completed_at IS NULL) "
            "OR (status = 'completed' AND completed_at IS NOT NULL)",
            name="completed_at_consistency",
        ),
        CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name="timestamp_order",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    learning_path_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_paths.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_gap_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skill_gap_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    learning_objective: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    sequence_order: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    priority_rank: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    estimated_hours: Mapped[Decimal] = mapped_column(
        Numeric(5, 1),
        nullable=False,
    )
    difficulty_level: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DifficultyLevel.INTERMEDIATE.value,
        server_default=text("'intermediate'"),
    )
    resources: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=list,
        server_default=_EmptyJsonArrayExpr(),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=LearningItemStatus.NOT_STARTED.value,
        server_default=text("'not_started'"),
    )
    progress_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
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

    learning_path: Mapped[LearningPath] = relationship(back_populates="items")
    skill: Mapped[Skill] = relationship(back_populates="learning_path_items")
    skill_gap_item: Mapped[SkillGapItem | None] = relationship(
        back_populates="learning_path_items"
    )
