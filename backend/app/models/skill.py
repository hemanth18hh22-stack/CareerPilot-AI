from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, Text, Uuid, func, text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now

if TYPE_CHECKING:
    from .career_role_skill import CareerRoleSkill
    from .learning_path_item import LearningPathItem
    from .skill_gap_item import SkillGapItem
    from .user_skill import UserSkill


class Skill(Base):
    """Master skill taxonomy model."""

    __tablename__ = "skills"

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
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        unique=True,
    )
    category: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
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

    role_links: Mapped[list[CareerRoleSkill]] = relationship(
        back_populates="skill",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    user_links: Mapped[list[UserSkill]] = relationship(
        back_populates="skill",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    gap_items: Mapped[list[SkillGapItem]] = relationship(
        back_populates="skill",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    learning_path_items: Mapped[list[LearningPathItem]] = relationship(
        back_populates="skill",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
