from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now
from .knowledge_source import JsonIsObjectExpr

if TYPE_CHECKING:
    from .chat_conversation import ChatConversation
    from .message_citation import MessageCitation


class MessageRole(StrEnum):
    """Allowed speaker roles for persisted RAG Coach conversation turns."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ChatMessage(Base):
    """Append-only ordered message turn inside a ChatConversation.

    Application sequencing note: sequence_number allocation (MAX + 1) and
    parent ChatConversation.last_message_at updates must occur inside a
    transaction holding an explicit row lock (SELECT ... FOR UPDATE) on the
    parent ChatConversation row to prevent concurrent turn races.
    """

    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "sequence_number",
            name="uq_chat_messages_conversation_sequence",
        ),
        CheckConstraint(
            "sequence_number >= 1",
            name="sequence_number_positive",
        ),
        CheckConstraint(
            "role IN ('user', 'assistant', 'system')",
            name="role_valid",
        ),
        CheckConstraint(
            "length(trim(content)) > 0",
            name="content_non_empty",
        ),
        CheckConstraint(
            JsonIsObjectExpr("token_usage", allow_null=True),
            name="token_usage_is_object",
        ),
        CheckConstraint(
            "role = 'assistant' OR (model_name IS NULL AND token_usage IS NULL)",
            name="assistant_metadata_only",
        ),
        Index(
            "ix_chat_messages_conversation_created_at",
            "conversation_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    model_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    token_usage: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    conversation: Mapped[ChatConversation] = relationship(back_populates="messages")
    citations: Mapped[list[MessageCitation]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="MessageCitation.citation_rank",
    )
