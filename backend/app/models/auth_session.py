from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    event,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from ..database.base import Base, utc_now
from .learning_path import _ids_or_objs_match, _resolve_id_and_obj, _resolve_related

if TYPE_CHECKING:
    from .auth_identity import AuthIdentity
    from .user import User

DEFAULT_SESSION_LIFETIME_DAYS = 7
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def default_session_expires_at() -> datetime:
    """Return the default 7-day absolute expiration timestamp (UTC)."""
    return utc_now() + timedelta(days=DEFAULT_SESSION_LIFETIME_DAYS)


class AuthSession(Base):
    """Stateful server-side authentication session storing SHA-256 token hashes."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint(
            "length(trim(token_hash)) = 64",
            name="token_hash_length",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="expiry_after_creation",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="revoked_order",
        ),
        Index(
            "ix_auth_sessions_user_id_expires_at",
            "user_id",
            "expires_at",
        ),
        Index(
            "ix_auth_sessions_active_user",
            "user_id",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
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
    identity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("auth_identities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(
        CHAR(64),
        nullable=False,
        unique=True,
    )
    user_agent: Mapped[str | None] = mapped_column(
        String(512),
        nullable=True,
        default=None,
    )
    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
        default=None,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=default_session_expires_at,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship(back_populates="auth_sessions")
    identity: Mapped[AuthIdentity | None] = relationship(back_populates="sessions")


def _assert_session_identity_ownership(
    auth_session: AuthSession,
    identity: AuthIdentity,
) -> None:
    """Validate that a linked AuthIdentity belongs to the same user as AuthSession."""
    s_user_id, s_user_obj = _resolve_id_and_obj(auth_session, "user_id", "user")
    i_user_id, i_user_obj = _resolve_id_and_obj(identity, "user_id", "user")

    if not _ids_or_objs_match(s_user_id, s_user_obj, i_user_id, i_user_obj):
        raise ValueError(
            "Linked AuthIdentity must belong to the same user as AuthSession."
        )


@event.listens_for(Session, "before_flush")
def _validate_auth_session_integrity(
    session: Session, _flush_context, _instances
) -> None:
    """Enforce session token_hash hex format and identity ownership in ORM flushes.

    Limitation: This is an ORM/application-level guard only and does not provide
    database-level enforcement for bulk Core statements or direct SQL writes.
    """
    from .auth_identity import AuthIdentity

    with session.no_autoflush:
        for obj in session.new | session.dirty:
            if isinstance(obj, AuthSession):
                token_hash = obj.token_hash
                if (
                    token_hash is not None
                    and len(token_hash.strip()) == 64
                    and not _SHA256_HEX_RE.fullmatch(token_hash)
                ):
                    raise ValueError(
                        "AuthSession.token_hash must be a 64-character lowercase SHA-256 hex digest."
                    )

                identity = _resolve_related(
                    session, obj, "identity_id", "identity", AuthIdentity
                )
                if identity is not None:
                    _assert_session_identity_ownership(obj, identity)

            elif isinstance(obj, AuthIdentity) and obj in session.dirty:
                state = inspect(obj)
                if any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("user_id", "user")
                ):
                    linked_sessions: list[AuthSession] = [
                        s for s in obj.sessions if s not in session.deleted
                    ]
                    seen_ids = {s.id for s in linked_sessions if s.id is not None}
                    if obj.id is not None:
                        db_rows = session.scalars(
                            select(AuthSession).where(AuthSession.identity_id == obj.id)
                        ).all()
                        for row in db_rows:
                            if row not in session.deleted and row.id not in seen_ids:
                                linked_sessions.append(row)
                    for auth_session in linked_sessions:
                        _assert_session_identity_ownership(auth_session, obj)
