from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now

if TYPE_CHECKING:
    from .auth_session import AuthSession
    from .user import User


class AuthProvider(StrEnum):
    """Allowed authentication providers for decoupled user identities."""

    EMAIL_PASSWORD = "email_password"
    GOOGLE = "google"
    GITHUB = "github"


class AuthIdentity(Base):
    """Authentication credential or external provider identity linked to a User."""

    __tablename__ = "auth_identities"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_auth_identities_provider_subject",
        ),
        UniqueConstraint(
            "user_id",
            "provider",
            name="uq_auth_identities_user_provider",
        ),
        CheckConstraint(
            "provider IN ('email_password', 'google', 'github')",
            name="provider_valid",
        ),
        CheckConstraint(
            "length(trim(provider_subject)) > 0",
            name="provider_subject_non_empty",
        ),
        CheckConstraint(
            "(provider = 'email_password' AND password_hash IS NOT NULL AND length(trim(password_hash)) > 0) "
            "OR (provider <> 'email_password' AND password_hash IS NULL)",
            name="password_hash_consistency",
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
    provider: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )
    provider_subject: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    password_hash: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    password_updated_at: Mapped[datetime | None] = mapped_column(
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

    user: Mapped[User] = relationship(back_populates="auth_identities")
    sessions: Mapped[list[AuthSession]] = relationship(
        back_populates="identity",
    )
