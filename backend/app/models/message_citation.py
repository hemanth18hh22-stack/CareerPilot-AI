from __future__ import annotations

import math
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database.base import Base, utc_now

if TYPE_CHECKING:
    from .chat_message import ChatMessage
    from .knowledge_chunk import KnowledgeChunk
    from .knowledge_source import KnowledgeSource


class MessageCitation(Base):
    """Links an assistant ChatMessage to retrieved knowledge chunks and source snapshots."""

    __tablename__ = "message_citations"
    __table_args__ = (
        UniqueConstraint(
            "message_id",
            "citation_rank",
            name="uq_message_citations_message_rank",
        ),
        Index(
            "uq_message_citations_message_chunk",
            "message_id",
            "chunk_id",
            unique=True,
            postgresql_where=text("chunk_id IS NOT NULL"),
            sqlite_where=text("chunk_id IS NOT NULL"),
        ),
        CheckConstraint(
            "citation_rank >= 1",
            name="citation_rank_positive",
        ),
        CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0 AND similarity_score <= 1)",
            name="similarity_score_range",
        ),
        CheckConstraint(
            "length(trim(source_title_snapshot)) > 0",
            name="source_title_snapshot_non_empty",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("chat_messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_chunks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    citation_rank: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    similarity_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
    )
    source_title_snapshot: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    source_url_snapshot: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    message: Mapped[ChatMessage] = relationship(back_populates="citations")
    chunk: Mapped[KnowledgeChunk | None] = relationship(back_populates="citations")
    source: Mapped[KnowledgeSource | None] = relationship(back_populates="citations")

    @staticmethod
    def normalize_similarity_score(
        score: float | Decimal | None,
    ) -> Decimal | None:
        """Clamp finite similarity values into [0, 1] and quantize to NUMERIC(5, 4).

        Rejects NaN and +/-Infinity with ValueError. Protects database persistence
        against floating-point overshoot (> 1.0) or negative cosine similarities.
        """
        if score is None:
            return None
        try:
            dec = Decimal(str(score)) if not isinstance(score, Decimal) else score
        except InvalidOperation as exc:
            raise ValueError(f"Invalid similarity score: {score!r}") from exc
        if not dec.is_finite() or (isinstance(score, float) and math.isnan(score)):
            raise ValueError("Similarity score must be a finite number.")
        clamped = max(Decimal("0.0000"), min(Decimal("1.0000"), dec))
        return clamped.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    @classmethod
    def similarity_from_cosine_distance(
        cls,
        distance: float | Decimal | None,
    ) -> Decimal | None:
        """Convert pgvector cosine distance (<=> in [0, 2]) to clamped similarity [0, 1]."""
        if distance is None:
            return None
        try:
            dec_dist = (
                Decimal(str(distance))
                if not isinstance(distance, Decimal)
                else distance
            )
        except InvalidOperation as exc:
            raise ValueError(f"Invalid cosine distance: {distance!r}") from exc
        if not dec_dist.is_finite():
            raise ValueError("Cosine distance must be a finite number.")
        return cls.normalize_similarity_score(Decimal("1.0000") - dec_dist)
