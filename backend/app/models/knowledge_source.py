from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CHAR,
    JSON,
    CheckConstraint,
    DateTime,
    Index,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.expression import ColumnElement

from ..database.base import Base, utc_now
from .user_profile import JobMarket

if TYPE_CHECKING:
    from .knowledge_chunk import KnowledgeChunk
    from .message_citation import MessageCitation


class KnowledgeSourceType(StrEnum):
    """Allowed document categories for ingested RAG knowledge sources."""

    CAREER_GUIDE = "career_guide"
    ROLE_PLAYBOOK = "role_playbook"
    SKILL_REFERENCE = "skill_reference"
    MARKET_REPORT = "market_report"
    INTERVIEW_PREP = "interview_prep"
    LEARNING_RESOURCE = "learning_resource"
    PLATFORM_DOC = "platform_doc"


class KnowledgeSourceStatus(StrEnum):
    """Lifecycle states controlling retrieval visibility for a knowledge source."""

    PENDING = "pending"
    ACTIVE = "active"
    OUTDATED = "outdated"
    ARCHIVED = "archived"
    FAILED = "failed"


class JsonIsObjectExpr(ColumnElement[bool]):
    """Dialect-aware expression verifying a JSON/JSONB column holds a JSON object."""

    inherit_cache = True

    def __init__(self, column_name: str, *, allow_null: bool = False) -> None:
        self.column_name = column_name
        self.allow_null = allow_null


@compiles(JsonIsObjectExpr)
def _compile_json_is_object_default(element: JsonIsObjectExpr, compiler, **kw) -> str:
    check = f"json_type({element.column_name}) = 'object'"
    if element.allow_null:
        return f"{element.column_name} IS NULL OR {check}"
    return check


@compiles(JsonIsObjectExpr, "postgresql")
def _compile_json_is_object_pg(element: JsonIsObjectExpr, compiler, **kw) -> str:
    check = f"jsonb_typeof({element.column_name}) = 'object'"
    if element.allow_null:
        return f"{element.column_name} IS NULL OR {check}"
    return check


class EmptyJsonObjectExpr(ColumnElement[Any]):
    """Dialect-aware empty JSON object server default (JSONB on PostgreSQL)."""

    inherit_cache = True


@compiles(EmptyJsonObjectExpr)
def _compile_empty_json_object_default(
    element: EmptyJsonObjectExpr, compiler, **kw
) -> str:
    return "'{}'"


@compiles(EmptyJsonObjectExpr, "postgresql")
def _compile_empty_json_object_pg(
    element: EmptyJsonObjectExpr, compiler, **kw
) -> str:
    return "'{}'::jsonb"


class KnowledgeSource(Base):
    """Curated domain source catalog for RAG Coach retrieval and citations."""

    __tablename__ = "knowledge_sources"
    __table_args__ = (
        CheckConstraint(
            "length(trim(source_key)) > 0",
            name="source_key_non_empty",
        ),
        CheckConstraint(
            "length(trim(title)) > 0",
            name="title_non_empty",
        ),
        CheckConstraint(
            "source_type IN ('career_guide', 'role_playbook', 'skill_reference', "
            "'market_report', 'interview_prep', 'learning_resource', 'platform_doc')",
            name="source_type_valid",
        ),
        CheckConstraint(
            "job_market IN ('india', 'global', 'both')",
            name="job_market_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'outdated', 'archived', 'failed')",
            name="status_valid",
        ),
        CheckConstraint(
            JsonIsObjectExpr("source_metadata", allow_null=False),
            name="source_metadata_is_object",
        ),
        Index(
            "ix_knowledge_sources_status_job_market",
            "status",
            "job_market",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_key: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        unique=True,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    source_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )
    source_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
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
        default=KnowledgeSourceStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    content_hash: Mapped[str | None] = mapped_column(
        CHAR(64),
        nullable=True,
    )
    source_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=dict,
        server_default=EmptyJsonObjectExpr(),
    )
    last_indexed_at: Mapped[datetime | None] = mapped_column(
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

    chunks: Mapped[list[KnowledgeChunk]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="KnowledgeChunk.chunk_index",
    )
    citations: Mapped[list[MessageCitation]] = relationship(
        back_populates="source",
    )

    @classmethod
    def allowed_markets_for(cls, job_market: JobMarket | str) -> tuple[str, ...]:
        """Return matching source job_market values for India, Global, or Both queries."""
        normalized = (
            job_market.value if isinstance(job_market, JobMarket) else job_market
        )
        if normalized == JobMarket.INDIA.value:
            return (JobMarket.INDIA.value, JobMarket.BOTH.value)
        if normalized == JobMarket.GLOBAL.value:
            return (JobMarket.GLOBAL.value, JobMarket.BOTH.value)
        if normalized == JobMarket.BOTH.value:
            return (JobMarket.INDIA.value, JobMarket.GLOBAL.value, JobMarket.BOTH.value)
        raise ValueError(f"Unsupported job_market filter: {job_market!r}")
