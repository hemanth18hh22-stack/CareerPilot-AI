from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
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
    from .chat_conversation import ChatConversation
    from .learning_path_item import LearningPathItem
    from .skill_gap_analysis import SkillGapAnalysis
    from .skill_gap_item import SkillGapItem
    from .user import User


class LearningPathStatus(StrEnum):
    """Allowed lifecycle states for a personalized learning path."""

    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class DifficultyLevel(StrEnum):
    """Allowed difficulty tiers for learning paths and items."""

    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


_OPEN_PATH_STATUSES = (
    LearningPathStatus.DRAFT.value,
    LearningPathStatus.ACTIVE.value,
    LearningPathStatus.PAUSED.value,
)


class LearningPath(Base):
    """Personalized learning roadmap for a user targeting a career role and market."""

    __tablename__ = "learning_paths"
    __table_args__ = (
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market_valid",
        ),
        CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced')",
            name="difficulty_level_valid",
        ),
        CheckConstraint(
            "status IN ('draft', 'active', 'paused', 'completed', 'archived')",
            name="status_valid",
        ),
        CheckConstraint(
            "progress_percentage >= 0 AND progress_percentage <= 100",
            name="progress_percentage_range",
        ),
        CheckConstraint(
            "total_estimated_hours >= 0",
            name="total_estimated_hours_non_negative",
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
        Index(
            "uq_learning_paths_active_user_role_market",
            "user_id",
            "role_id",
            "job_market",
            unique=True,
            postgresql_where=text("status IN ('draft', 'active', 'paused')"),
            sqlite_where=text("status IN ('draft', 'active', 'paused')"),
        ),
        Index(
            "ix_learning_paths_user_id_status",
            "user_id",
            "status",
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
    skill_gap_analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("skill_gap_analyses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    job_market: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
    )
    difficulty_level: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DifficultyLevel.INTERMEDIATE.value,
        server_default=text("'intermediate'"),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=LearningPathStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    progress_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    total_estimated_hours: Mapped[Decimal] = mapped_column(
        Numeric(6, 1),
        nullable=False,
        default=Decimal("0.0"),
        server_default=text("0.0"),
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

    user: Mapped[User] = relationship(back_populates="learning_paths")
    role: Mapped[CareerRole] = relationship(back_populates="learning_paths")
    recommendation: Mapped[CareerRecommendation | None] = relationship(
        back_populates="learning_paths"
    )
    skill_gap_analysis: Mapped[SkillGapAnalysis | None] = relationship(
        back_populates="learning_paths"
    )
    items: Mapped[list[LearningPathItem]] = relationship(
        back_populates="learning_path",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="LearningPathItem.sequence_order",
    )
    chat_conversations: Mapped[list[ChatConversation]] = relationship(
        back_populates="learning_path",
    )

    def recalculate_progress(
        self,
        items: Sequence[LearningPathItem] | None = None,
        *,
        now: datetime | None = None,
    ) -> None:
        """Recalculate hours, weighted progress, status, and timestamps from items.

        Rules:
        - Skipped items (``status == 'skipped'``) are excluded from both
          ``total_estimated_hours`` and the ``progress_percentage`` denominator.
        - ``total_estimated_hours`` is the sum of active (non-skipped) item hours.
        - ``progress_percentage`` is the hours-weighted average across active items,
          rounded half-up to 2 decimal places (``0.00`` for empty or all-skipped paths).
        - Non-archived paths with at least one active item all in ``'completed'``
          transition to ``status = 'completed'`` with consistent ``started_at`` and
          ``completed_at``. Reopening or adding incomplete items reverts a
          ``'completed'`` path to ``'active'`` and clears ``completed_at``.
        """
        from .learning_path_item import LearningItemStatus

        effective_items = list(self.items if items is None else items)
        active_items = [
            item
            for item in effective_items
            if item.status != LearningItemStatus.SKIPPED.value
        ]

        if not active_items:
            self.total_estimated_hours = Decimal("0.0")
            self.progress_percentage = Decimal("0.00")
            if self.status == LearningPathStatus.COMPLETED.value:
                self.status = LearningPathStatus.ACTIVE.value
                self.completed_at = None
            return

        total_hours = sum(
            (Decimal(item.estimated_hours) for item in active_items),
            start=Decimal("0.0"),
        ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        self.total_estimated_hours = total_hours

        if total_hours > Decimal("0"):
            weighted_sum = sum(
                (
                    Decimal(item.estimated_hours)
                    * (
                        Decimal(item.progress_percentage)
                        if item.progress_percentage is not None
                        else Decimal("0.00")
                    )
                    for item in active_items
                ),
                start=Decimal("0"),
            )
            self.progress_percentage = (weighted_sum / total_hours).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )
        else:
            self.progress_percentage = Decimal("0.00")

        current_time = now or utc_now()
        started_candidates = [
            item.started_at for item in active_items if item.started_at is not None
        ]
        if self.started_at is None:
            if started_candidates:
                self.started_at = min(started_candidates, key=_as_utc)
            elif any(
                item.status
                in (
                    LearningItemStatus.IN_PROGRESS.value,
                    LearningItemStatus.COMPLETED.value,
                )
                for item in active_items
            ):
                self.started_at = current_time

        all_completed = all(
            item.status == LearningItemStatus.COMPLETED.value for item in active_items
        )
        if all_completed:
            self.progress_percentage = Decimal("100.00")
            if self.status != LearningPathStatus.ARCHIVED.value:
                self.status = LearningPathStatus.COMPLETED.value
            if self.completed_at is None:
                completed_candidates = [
                    item.completed_at
                    for item in active_items
                    if item.completed_at is not None
                ]
                self.completed_at = (
                    max(completed_candidates, key=_as_utc)
                    if completed_candidates
                    else current_time
                )
            if self.started_at is None:
                self.started_at = self.completed_at
            elif _as_utc(self.completed_at) < _as_utc(self.started_at):
                self.completed_at = self.started_at
        elif self.status != LearningPathStatus.ARCHIVED.value:
            if self.status == LearningPathStatus.COMPLETED.value:
                self.status = LearningPathStatus.ACTIVE.value
            self.completed_at = None


def _as_utc(dt: datetime) -> datetime:
    """Normalize naive or aware datetimes to UTC for safe comparison."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _resolve_id_and_obj(
    obj: object, id_attr: str, rel_attr: str
) -> tuple[uuid.UUID | None, object | None]:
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
    resolved_id = (
        fk_val
        if fk_val is not None
        else (getattr(rel_val, "id", None) if rel_val is not None else None)
    )
    return resolved_id, rel_val


def _ids_or_objs_match(
    left_id: uuid.UUID | None,
    left_obj: object | None,
    right_id: uuid.UUID | None,
    right_obj: object | None,
) -> bool:
    """Return True if two entities match either by object identity or resolved UUID."""
    return (
        (left_obj is not None and right_obj is not None and left_obj is right_obj)
        or (left_id is not None and right_id is not None and left_id == right_id)
    )


def _resolve_related(
    session: Session,
    obj: object,
    id_attr: str,
    rel_attr: str,
    model_cls: type,
):
    """Resolve a related ORM instance cleanly whether assigned via FK or relationship."""
    state = inspect(obj)
    id_changed = state.attrs[id_attr].history.has_changes()
    rel_changed = state.attrs[rel_attr].history.has_changes()
    fk_val = getattr(obj, id_attr)
    rel_val = getattr(obj, rel_attr)

    if rel_changed and not id_changed:
        return rel_val
    if id_changed and not rel_changed:
        return session.get(model_cls, fk_val) if fk_val is not None else None
    if rel_val is not None:
        return rel_val
    if fk_val is not None:
        return session.get(model_cls, fk_val)
    return None


def _assert_recommendation_alignment(
    path: LearningPath, rec: CareerRecommendation
) -> None:
    """Ensure linked recommendation matches the learning path's user, role, and market."""
    p_user_id, p_user_obj = _resolve_id_and_obj(path, "user_id", "user")
    p_role_id, p_role_obj = _resolve_id_and_obj(path, "role_id", "role")
    r_user_id, r_user_obj = _resolve_id_and_obj(rec, "user_id", "user")
    r_role_id, r_role_obj = _resolve_id_and_obj(rec, "role_id", "role")

    if not _ids_or_objs_match(p_user_id, p_user_obj, r_user_id, r_user_obj) or not _ids_or_objs_match(
        p_role_id, p_role_obj, r_role_id, r_role_obj
    ):
        raise ValueError(
            "Linked CareerRecommendation must belong to the same user and career role as LearningPath."
        )

    rec_market = rec.job_market or JobMarket.BOTH.value
    path_market = path.job_market or JobMarket.BOTH.value
    if rec_market not in (path_market, JobMarket.BOTH.value):
        raise ValueError(
            "Linked CareerRecommendation job_market is incompatible with LearningPath job_market."
        )


def _assert_gap_analysis_alignment(
    path: LearningPath, analysis: SkillGapAnalysis
) -> None:
    """Ensure linked skill gap analysis matches the learning path's user, role, and market."""
    p_user_id, p_user_obj = _resolve_id_and_obj(path, "user_id", "user")
    p_role_id, p_role_obj = _resolve_id_and_obj(path, "role_id", "role")
    a_user_id, a_user_obj = _resolve_id_and_obj(analysis, "user_id", "user")
    a_role_id, a_role_obj = _resolve_id_and_obj(analysis, "role_id", "role")

    if not _ids_or_objs_match(p_user_id, p_user_obj, a_user_id, a_user_obj) or not _ids_or_objs_match(
        p_role_id, p_role_obj, a_role_id, a_role_obj
    ):
        raise ValueError(
            "Linked SkillGapAnalysis must belong to the same user and career role as LearningPath."
        )

    analysis_market = analysis.job_market or JobMarket.BOTH.value
    path_market = path.job_market or JobMarket.BOTH.value
    if analysis_market != path_market:
        raise ValueError(
            "Linked SkillGapAnalysis must match the LearningPath job_market."
        )


def _assert_gap_item_alignment(
    session: Session,
    item: LearningPathItem,
    path: LearningPath | None,
    gap_item: SkillGapItem,
) -> None:
    """Ensure linked SkillGapItem matches item skill and belongs to path's linked analysis."""
    from .skill_gap_analysis import SkillGapAnalysis

    i_skill_id, i_skill_obj = _resolve_id_and_obj(item, "skill_id", "skill")
    g_skill_id, g_skill_obj = _resolve_id_and_obj(gap_item, "skill_id", "skill")
    if not _ids_or_objs_match(i_skill_id, i_skill_obj, g_skill_id, g_skill_obj):
        raise ValueError(
            "Linked SkillGapItem must target the same skill as LearningPathItem."
        )

    if path is None:
        return

    path_analysis = _resolve_related(
        session, path, "skill_gap_analysis_id", "skill_gap_analysis", SkillGapAnalysis
    )
    p_analysis_id, p_analysis_obj = _resolve_id_and_obj(
        path, "skill_gap_analysis_id", "skill_gap_analysis"
    )
    if path_analysis is not None:
        p_analysis_obj = path_analysis
        if p_analysis_id is None:
            p_analysis_id = path_analysis.id

    if p_analysis_obj is None and p_analysis_id is None:
        raise ValueError(
            "LearningPathItem cannot reference a SkillGapItem unless its LearningPath links to a SkillGapAnalysis."
        )

    g_analysis_id, g_analysis_obj = _resolve_id_and_obj(
        gap_item, "analysis_id", "analysis"
    )
    if not _ids_or_objs_match(
        p_analysis_id, p_analysis_obj, g_analysis_id, g_analysis_obj
    ):
        raise ValueError(
            "Linked SkillGapItem must belong to the LearningPath's linked SkillGapAnalysis."
        )


def _collect_linked_paths(
    session: Session, parent: object, fk_column
) -> list[LearningPath]:
    """Collect distinct LearningPath rows linked via relationship or persisted FK."""
    linked: list[LearningPath] = [
        p for p in getattr(parent, "learning_paths", []) if p not in session.deleted
    ]
    seen_ids = {p.id for p in linked if p.id is not None}
    parent_id = getattr(parent, "id", None)
    if parent_id is not None:
        db_rows = session.scalars(select(LearningPath).where(fk_column == parent_id)).all()
        for row in db_rows:
            if row not in session.deleted and row.id not in seen_ids:
                linked.append(row)
                seen_ids.add(row.id)
    return linked


def _collect_effective_items(
    session: Session, path: LearningPath
) -> list[LearningPathItem]:
    """Build the current non-deleted item list for a LearningPath during flush."""
    from .learning_path_item import LearningPathItem

    effective_by_obj: list[LearningPathItem] = []
    seen_obj_ids: set[int] = set()
    seen_db_ids: set[uuid.UUID] = set()

    def _add(item_obj: LearningPathItem) -> None:
        if item_obj in session.deleted:
            return
        if id(item_obj) in seen_obj_ids:
            return
        seen_obj_ids.add(id(item_obj))
        if item_obj.id is not None:
            seen_db_ids.add(item_obj.id)
        effective_by_obj.append(item_obj)

    for item_obj in path.items:
        _add(item_obj)

    for obj in session.new | session.dirty:
        if isinstance(obj, LearningPathItem) and obj not in session.deleted:
            parent_id, parent_obj = _resolve_id_and_obj(
                obj, "learning_path_id", "learning_path"
            )
            if _ids_or_objs_match(path.id, path, parent_id, parent_obj):
                _add(obj)

    if path.id is not None:
        db_items = session.scalars(
            select(LearningPathItem).where(
                LearningPathItem.learning_path_id == path.id
            )
        ).all()
        for row in db_items:
            if row in session.deleted or row.id in seen_db_ids:
                continue
            row_parent_id, row_parent_obj = _resolve_id_and_obj(
                row, "learning_path_id", "learning_path"
            )
            if _ids_or_objs_match(path.id, path, row_parent_id, row_parent_obj):
                _add(row)

    return effective_by_obj


@event.listens_for(Session, "before_flush")
def _validate_and_sync_learning_paths(
    session: Session, _flush_context, _instances
) -> None:
    """Validate cross-table provenance and synchronize LearningPath progress in ORM flushes.

    Limitation: This is an ORM/application-level guard only and does not provide
    database-level enforcement for bulk Core statements or direct SQL writes.
    """
    from .career_recommendation import CareerRecommendation
    from .learning_path_item import LearningPathItem
    from .skill_gap_analysis import SkillGapAnalysis
    from .skill_gap_item import SkillGapItem

    with session.no_autoflush:
        affected_paths: list[LearningPath] = []
        seen_path_obj_ids: set[int] = set()

        def _mark_path_affected(path_obj: LearningPath | None) -> None:
            if path_obj is None or path_obj in session.deleted:
                return
            if id(path_obj) not in seen_path_obj_ids:
                seen_path_obj_ids.add(id(path_obj))
                affected_paths.append(path_obj)

        for obj in session.new | session.dirty:
            if isinstance(obj, LearningPath):
                rec = _resolve_related(
                    session, obj, "recommendation_id", "recommendation", CareerRecommendation
                )
                if rec is not None:
                    _assert_recommendation_alignment(obj, rec)

                analysis = _resolve_related(
                    session,
                    obj,
                    "skill_gap_analysis_id",
                    "skill_gap_analysis",
                    SkillGapAnalysis,
                )
                if analysis is not None:
                    _assert_gap_analysis_alignment(obj, analysis)

                state = inspect(obj)
                if obj in session.new and obj.items:
                    _mark_path_affected(obj)
                if obj in session.dirty and any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("skill_gap_analysis_id", "skill_gap_analysis")
                ):
                    for item in _collect_effective_items(session, obj):
                        gap_item = _resolve_related(
                            session, item, "skill_gap_item_id", "skill_gap_item", SkillGapItem
                        )
                        if gap_item is not None:
                            _assert_gap_item_alignment(session, item, obj, gap_item)

            elif isinstance(obj, LearningPathItem):
                path = _resolve_related(
                    session, obj, "learning_path_id", "learning_path", LearningPath
                )
                gap_item = _resolve_related(
                    session, obj, "skill_gap_item_id", "skill_gap_item", SkillGapItem
                )
                if gap_item is not None:
                    _assert_gap_item_alignment(session, obj, path, gap_item)

                _mark_path_affected(path)
                if obj in session.dirty:
                    lp_id_hist = inspect(obj).attrs.learning_path_id.history
                    for prev_id in lp_id_hist.deleted:
                        if prev_id is not None:
                            _mark_path_affected(session.get(LearningPath, prev_id))
                    lp_rel_hist = inspect(obj).attrs.learning_path.history
                    for prev_path in lp_rel_hist.deleted:
                        if isinstance(prev_path, LearningPath):
                            _mark_path_affected(prev_path)

            elif isinstance(obj, CareerRecommendation) and obj in session.dirty:
                state = inspect(obj)
                if any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("user_id", "role_id", "user", "role", "job_market")
                ):
                    for path in _collect_linked_paths(
                        session, obj, LearningPath.recommendation_id
                    ):
                        _assert_recommendation_alignment(path, obj)

            elif isinstance(obj, SkillGapAnalysis) and obj in session.dirty:
                state = inspect(obj)
                if any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("user_id", "role_id", "user", "role", "job_market")
                ):
                    for path in _collect_linked_paths(
                        session, obj, LearningPath.skill_gap_analysis_id
                    ):
                        _assert_gap_analysis_alignment(path, obj)

            elif isinstance(obj, SkillGapItem) and obj in session.dirty:
                state = inspect(obj)
                if any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("analysis_id", "analysis", "skill_id", "skill")
                ):
                    linked_items: list[LearningPathItem] = list(obj.learning_path_items)
                    if obj.id is not None:
                        seen_ids = {i.id for i in linked_items if i.id is not None}
                        db_items = session.scalars(
                            select(LearningPathItem).where(
                                LearningPathItem.skill_gap_item_id == obj.id
                            )
                        ).all()
                        for row in db_items:
                            if row.id not in seen_ids:
                                linked_items.append(row)
                    for item in linked_items:
                        if item not in session.deleted:
                            path = _resolve_related(
                                session,
                                item,
                                "learning_path_id",
                                "learning_path",
                                LearningPath,
                            )
                            _assert_gap_item_alignment(session, item, path, obj)

        for deleted_obj in session.deleted:
            if isinstance(deleted_obj, LearningPathItem):
                path = _resolve_related(
                    session,
                    deleted_obj,
                    "learning_path_id",
                    "learning_path",
                    LearningPath,
                )
                _mark_path_affected(path)

        for path in affected_paths:
            if path.status != LearningPathStatus.ARCHIVED.value:
                effective_items = _collect_effective_items(session, path)
                path.recalculate_progress(items=effective_items)
