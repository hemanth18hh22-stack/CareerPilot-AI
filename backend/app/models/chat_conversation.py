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
from .user_profile import JobMarket

if TYPE_CHECKING:
    from .career_role import CareerRole
    from .chat_message import ChatMessage
    from .learning_path import LearningPath
    from .user import User


class ConversationStatus(StrEnum):
    """Allowed lifecycle states for a RAG Coach chat conversation."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class ChatConversation(Base):
    """User-scoped RAG Coach conversation thread with optional role/path context."""

    __tablename__ = "chat_conversations"
    __table_args__ = (
        CheckConstraint(
            "length(trim(title)) > 0",
            name="title_non_empty",
        ),
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="status_valid",
        ),
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market_valid",
        ),
        Index(
            "ix_chat_conversations_user_status_last_msg",
            "user_id",
            "status",
            "last_message_at",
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
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("career_roles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    learning_path_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_paths.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ConversationStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    job_market: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=JobMarket.BOTH.value,
        server_default=text("'both'"),
    )
    last_message_at: Mapped[datetime | None] = mapped_column(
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

    user: Mapped[User] = relationship(back_populates="chat_conversations")
    role: Mapped[CareerRole | None] = relationship(back_populates="chat_conversations")
    learning_path: Mapped[LearningPath | None] = relationship(
        back_populates="chat_conversations"
    )
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ChatMessage.sequence_number",
    )


def _assert_conversation_learning_path_alignment(
    conversation: ChatConversation,
    learning_path: LearningPath,
) -> None:
    """Ensure linked learning path belongs to the same user and compatible role."""
    c_user_id, c_user_obj = _resolve_id_and_obj(conversation, "user_id", "user")
    lp_user_id, lp_user_obj = _resolve_id_and_obj(learning_path, "user_id", "user")
    if not _ids_or_objs_match(c_user_id, c_user_obj, lp_user_id, lp_user_obj):
        raise ValueError(
            "Linked LearningPath must belong to the same user as ChatConversation."
        )

    c_role_id, c_role_obj = _resolve_id_and_obj(conversation, "role_id", "role")
    if c_role_id is not None or c_role_obj is not None:
        lp_role_id, lp_role_obj = _resolve_id_and_obj(learning_path, "role_id", "role")
        if not _ids_or_objs_match(c_role_id, c_role_obj, lp_role_id, lp_role_obj):
            raise ValueError(
                "Linked LearningPath career role must match ChatConversation role_id."
            )


def _validate_citation_integrity(session: Session, citation) -> None:
    """Ensure citations target assistant messages, align chunk/source, and preserve snapshots."""
    from .chat_message import ChatMessage, MessageRole
    from .knowledge_chunk import KnowledgeChunk
    from .knowledge_source import KnowledgeSource

    message = _resolve_related(session, citation, "message_id", "message", ChatMessage)
    if message is not None and message.role != MessageRole.ASSISTANT.value:
        raise ValueError("MessageCitation can only be attached to assistant messages.")

    chunk = _resolve_related(session, citation, "chunk_id", "chunk", KnowledgeChunk)
    source = _resolve_related(session, citation, "source_id", "source", KnowledgeSource)

    if chunk is not None:
        c_src_id, c_src_obj = _resolve_id_and_obj(citation, "source_id", "source")
        k_src_id, k_src_obj = _resolve_id_and_obj(chunk, "source_id", "source")
        if c_src_id is not None or c_src_obj is not None:
            if not _ids_or_objs_match(c_src_id, c_src_obj, k_src_id, k_src_obj):
                raise ValueError(
                    "MessageCitation source must match the linked KnowledgeChunk source."
                )
        else:
            chunk_source = _resolve_related(
                session, chunk, "source_id", "source", KnowledgeSource
            )
            if chunk_source is not None:
                citation.source = chunk_source
                source = chunk_source
            elif k_src_id is not None:
                citation.source_id = k_src_id
                source = session.get(KnowledgeSource, k_src_id)

    if citation.source_title_snapshot is None and source is not None:
        citation.source_title_snapshot = source.title
        if citation.source_url_snapshot is None:
            citation.source_url_snapshot = source.source_url


@event.listens_for(Session, "before_flush")
def _validate_rag_coach_models(
    session: Session, _flush_context, _instances
) -> None:
    """Enforce ORM-level RAG Coach ownership, role alignment, and citation invariants.

    Limitation: This is an ORM/application-level guard only and does not provide
    database-level enforcement for bulk Core statements or direct SQL writes.
    """
    from .chat_message import ChatMessage
    from .knowledge_chunk import KnowledgeChunk
    from .learning_path import LearningPath
    from .message_citation import MessageCitation

    with session.no_autoflush:
        for obj in session.new | session.dirty:
            if isinstance(obj, ChatConversation):
                lp = _resolve_related(
                    session, obj, "learning_path_id", "learning_path", LearningPath
                )
                if lp is not None:
                    _assert_conversation_learning_path_alignment(obj, lp)

            elif isinstance(obj, LearningPath) and obj in session.dirty:
                state = inspect(obj)
                if any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("user_id", "role_id", "user", "role")
                ):
                    linked: list[ChatConversation] = [
                        conv
                        for conv in obj.chat_conversations
                        if conv not in session.deleted
                    ]
                    seen_ids = {c.id for c in linked if c.id is not None}
                    if obj.id is not None:
                        db_rows = session.scalars(
                            select(ChatConversation).where(
                                ChatConversation.learning_path_id == obj.id
                            )
                        ).all()
                        for row in db_rows:
                            if row not in session.deleted and row.id not in seen_ids:
                                linked.append(row)
                                seen_ids.add(row.id)
                    for conv in linked:
                        _assert_conversation_learning_path_alignment(conv, obj)

            elif isinstance(obj, MessageCitation):
                _validate_citation_integrity(session, obj)

            elif isinstance(obj, ChatMessage) and obj in session.dirty:
                state = inspect(obj)
                if state.attrs.role.history.has_changes():
                    linked_citations: list[MessageCitation] = [
                        c for c in obj.citations if c not in session.deleted
                    ]
                    seen_ids = {c.id for c in linked_citations if c.id is not None}
                    if obj.id is not None:
                        db_citations = session.scalars(
                            select(MessageCitation).where(
                                MessageCitation.message_id == obj.id
                            )
                        ).all()
                        for row in db_citations:
                            if row not in session.deleted and row.id not in seen_ids:
                                linked_citations.append(row)
                    for cit in linked_citations:
                        _validate_citation_integrity(session, cit)

            elif isinstance(obj, KnowledgeChunk) and obj in session.dirty:
                state = inspect(obj)
                if any(
                    state.attrs[attr].history.has_changes()
                    for attr in ("source_id", "source")
                ):
                    linked_citations = [
                        c for c in obj.citations if c not in session.deleted
                    ]
                    seen_ids = {c.id for c in linked_citations if c.id is not None}
                    if obj.id is not None:
                        db_citations = session.scalars(
                            select(MessageCitation).where(
                                MessageCitation.chunk_id == obj.id
                            )
                        ).all()
                        for row in db_citations:
                            if row not in session.deleted and row.id not in seen_ids:
                                linked_citations.append(row)
                    for cit in linked_citations:
                        _validate_citation_integrity(session, cit)
