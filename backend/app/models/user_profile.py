from __future__ import annotations

import uuid
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base

if TYPE_CHECKING:
    from .user import User


class JobMarket(StrEnum):
    """Allowed job-market preference values."""

    INDIA = "india"
    GLOBAL = "global"
    BOTH = "both"


class UserProfile(Base):
    """One-to-one user career and learning profile model."""

    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    qualification: Mapped[str | None] = mapped_column(String(100), nullable=True)
    specialization: Mapped[str | None] = mapped_column(String(150), nullable=True)
    graduation_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    experience_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    current_role: Mapped[str | None] = mapped_column(String(150), nullable=True)
    job_market: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
    )
    weekly_hours: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    learning_budget: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    budget_currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    learning_style: Mapped[str | None] = mapped_column(String(50), nullable=True)

    user: Mapped[User] = relationship(back_populates="profile")
