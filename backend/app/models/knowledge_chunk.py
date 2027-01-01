from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import Vector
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
from .knowledge_source import EmptyJsonObjectExpr, JsonIsObjectExpr

if TYPE_CHECKING:
    from .knowledge_source import KnowledgeSource
    from .message_citation import MessageCitation

EMBEDDING_DIMENSION = 1536


class KnowledgeChunk(Base):
    """Chunked knowledge segment paired with a pgvector embedding for semantic search."""

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "chunk_index",
            name="uq_knowledge_chunks_source_id_chunk_index",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="chunk_index_non_negative",
        ),
        CheckConstraint(
            "length(trim(content)) > 0",
            name="content_non_empty",
        ),
        CheckConstraint(
            "token_count IS NULL OR token_count > 0",
            name="token_count_positive",
        ),
        CheckConstraint(
            "length(trim(embedding_model)) > 0",
            name="embedding_model_non_empty",
        ),
        CheckConstraint(
            JsonIsObjectExpr("chunk_metadata", allow_null=False),
            name="chunk_metadata_is_object",
        ),
        Index(
            "ix_knowledge_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    token_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    embedding: Mapped[Any] = mapped_column(
        Vector(EMBEDDING_DIMENSION),
        nullable=False,
    )
    embedding_model: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    chunk_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=dict,
        server_default=EmptyJsonObjectExpr(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    source: Mapped[KnowledgeSource] = relationship(back_populates="chunks")
    citations: Mapped[list[MessageCitation]] = relationship(
        back_populates="chunk",
    )
