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
    String,
    Text,
    Uuid,
    event,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from ..database.base import Base, utc_now
from .user_profile import JobMarket

if TYPE_CHECKING:
    from .career_recommendation import CareerRecommendation
    from .career_role import CareerRole
    from .learning_path import LearningPath
    from .skill_gap_item import SkillGapItem
    from .user import User


class AnalysisStatus(StrEnum):
    """Allowed execution and lifecycle states for a skill gap analysis."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    ARCHIVED = "archived"


class SkillGapAnalysis(Base):
    """Header entity representing a user's skill gap evaluation for a career role."""

    __tablename__ = "skill_gap_analyses"
    __table_args__ = (
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market",
        ),
        CheckConstraint(
            "status IN ('pending', 'completed', 'failed', 'archived')",
            name="status",
        ),
        CheckConstraint(
            "readiness_score BETWEEN 0 AND 100",
            name="readiness_score",
        ),
        CheckConstraint(
            "status <> 'completed' OR analyzed_at IS NOT NULL",
            name="analyzed_at_consistency",
        ),
        Index(
            "ix_skill_gap_analyses_user_role_market_status",
            "user_id",
            "role_id",
            "job_market",
            "status",
        ),
        Index(
            "uq_skill_gap_analyses_active_user_role_market",
            "user_id",
            "role_id",
            "job_market",
            unique=True,
            postgresql_where=text("status IN ('pending', 'completed')"),
            sqlite_where=text("status IN ('pending', 'completed')"),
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
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("career_recommendations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    job_market: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=AnalysisStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    readiness_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    analyzed_at: Mapped[datetime | None] = mapped_column(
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

    user: Mapped[User] = relationship(back_populates="skill_gap_analyses")
    role: Mapped[CareerRole] = relationship(back_populates="skill_gap_analyses")
    recommendation: Mapped[CareerRecommendation | None] = relationship(
        back_populates="skill_gap_analyses"
    )
    items: Mapped[list[SkillGapItem]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    learning_paths: Mapped[list[LearningPath]] = relationship(
        back_populates="skill_gap_analysis"
    )


def _resolve_id_and_obj(obj: object, id_attr: str, rel_attr: str) -> tuple[uuid.UUID | None, object | None]:
    """Resolve current FK UUID and related object, preferring whichever was updated."""
    state = inspect(obj)
    id_changed = state.attrs[id_attr].history.has_changes()
    rel_changed = state.attrs[rel_attr].history.has_changes()
    fk_val = getattr(obj, id_attr)
    rel_val = getattr(obj, rel_attr)

    if rel_changed and not id_changed:
        rel_id = getattr(rel_val, "id", None) if rel_val is not None else None
        return rel_id, rel_val
    if id_changed and not rel_changed and fk_val is not None:
        return fk_val, None
    resolved_id = fk_val if fk_val is not None else (getattr(rel_val, "id", None) if rel_val is not None else None)
    return resolved_id, rel_val


def _assert_alignment(analysis: SkillGapAnalysis, rec: CareerRecommendation) -> None:
    """Validate that a SkillGapAnalysis and linked CareerRecommendation share user and role."""
    a_user_id, a_user_obj = _resolve_id_and_obj(analysis, "user_id", "user")
    a_role_id, a_role_obj = _resolve_id_and_obj(analysis, "role_id", "role")
    r_user_id, r_user_obj = _resolve_id_and_obj(rec, "user_id", "user")
    r_role_id, r_role_obj = _resolve_id_and_obj(rec, "role_id", "role")

    user_matches = (
        (a_user_obj is not None and r_user_obj is not None and a_user_obj is r_user_obj)
        or (a_user_id is not None and r_user_id is not None and a_user_id == r_user_id)
    )
    role_matches = (
        (a_role_obj is not None and r_role_obj is not None and a_role_obj is r_role_obj)
        or (a_role_id is not None and r_role_id is not None and a_role_id == r_role_id)
    )

    if not user_matches or not role_matches:
        raise ValueError(
            "Linked CareerRecommendation must belong to the same user and career role as SkillGapAnalysis."
        )


@event.listens_for(Session, "before_flush")
def _validate_skill_gap_recommendation_alignment(
    session: Session, _flush_context, _instances
) -> None:
    """Ensure linked recommendations match the analysis user and career role in ORM flushes.

    Limitation: This is an ORM/application-level guard only and does not provide
    database-level enforcement for bulk Core statements or direct SQL writes.
    """
    from .career_recommendation import CareerRecommendation

    with session.no_autoflush:
        for obj in session.new | session.dirty:
            if isinstance(obj, SkillGapAnalysis):
                state = inspect(obj)
                rec_id_changed = state.attrs.recommendation_id.history.has_changes()
                rec_rel_changed = state.attrs.recommendation.history.has_changes()

                rec: CareerRecommendation | None = None
                if rec_id_changed and not rec_rel_changed:
                    if obj.recommendation_id is not None:
                        rec = session.get(CareerRecommendation, obj.recommendation_id)
                elif obj.recommendation is not None:
                    rec = obj.recommendation
                elif obj.recommendation_id is not None:
                    rec = session.get(CareerRecommendation, obj.recommendation_id)

                if rec is not None:
                    _assert_alignment(obj, rec)

            elif isinstance(obj, CareerRecommendation) and obj in session.dirty:
                state = inspect(obj)
                ownership_changed = any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("user_id", "role_id", "user", "role")
                )
                if not ownership_changed:
                    continue

                linked_analyses: list[SkillGapAnalysis] = list(obj.skill_gap_analyses)
                if obj.id is not None:
                    seen_ids = {a.id for a in linked_analyses if a.id is not None}
                    db_linked = session.scalars(
                        select(SkillGapAnalysis).where(
                            SkillGapAnalysis.recommendation_id == obj.id
                        )
                    ).all()
                    for row in db_linked:
                        if row.id not in seen_ids:
                            linked_analyses.append(row)

                for analysis in linked_analyses:
                    _assert_alignment(analysis, obj)
