"""Tests for RAG Coach ORM models, constraints, validation, and PostgreSQL DDL.

SQLite testing limitations for pgvector:
- SQLite creates ``VECTOR(1536)`` columns during ``Base.metadata.create_all`` without
  enforcing fixed 1536-dimension vector checks on insert/update (enforced by
  PostgreSQL ``pgvector`` at runtime).
- SQLite ignores PostgreSQL-specific index parameters (``USING hnsw``, ``WITH``,
  ``vector_cosine_ops``) and does not execute ``<=>`` cosine distance operators.
- PostgreSQL-specific DDL, ``VECTOR(1536)`` types, ``JSONB`` defaults/checks, and
  HNSW cosine index clauses are validated via PostgreSQL dialect compilation.
"""

import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CHAR,
    DateTime,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Uuid,
    create_engine,
    event,
    select,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, configure_mappers
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401
from app.database import Base
from app.models import (
    EMBEDDING_DIMENSION,
    CareerRole,
    ChatConversation,
    ChatMessage,
    ConversationStatus,
    JobMarket,
    KnowledgeChunk,
    KnowledgeSource,
    KnowledgeSourceStatus,
    KnowledgeSourceType,
    LearningPath,
    MessageCitation,
    MessageRole,
    User,
)


def _create_sqlite_session() -> tuple:
    """Create an isolated in-memory SQLite engine with foreign keys enabled."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, Session(engine)


def _dummy_embedding(value: float = 0.01) -> list[float]:
    """Build a 1536-dimensional embedding vector for unit tests."""
    return [value] * EMBEDDING_DIMENSION


def test_rag_coach_mappers_metadata_and_relationships() -> None:
    """Verify mapper registration, columns, types, FKs, and relationships."""
    configure_mappers()
    assert {
        "chat_conversations",
        "chat_messages",
        "knowledge_sources",
        "knowledge_chunks",
        "message_citations",
    }.issubset(Base.metadata.tables.keys())

    conv_tbl = ChatConversation.__table__
    assert list(conv_tbl.columns.keys()) == [
        "id",
        "user_id",
        "role_id",
        "learning_path_id",
        "title",
        "status",
        "job_market",
        "last_message_at",
        "created_at",
        "updated_at",
    ]
    assert conv_tbl.primary_key.name == "pk_chat_conversations"
    assert isinstance(conv_tbl.c.id.type, Uuid)
    assert isinstance(conv_tbl.c.title.type, String) and conv_tbl.c.title.type.length == 200
    assert conv_tbl.c.status.default.arg == "active"
    assert conv_tbl.c.job_market.default.arg == "both"
    assert conv_tbl.c.updated_at.onupdate is not None

    conv_fks = {fk.parent.name: fk for fk in conv_tbl.foreign_keys}
    assert conv_fks["user_id"].target_fullname == "users.id"
    assert conv_fks["user_id"].ondelete == "CASCADE"
    assert conv_fks["role_id"].target_fullname == "career_roles.id"
    assert conv_fks["role_id"].ondelete == "SET NULL"
    assert conv_fks["learning_path_id"].target_fullname == "learning_paths.id"
    assert conv_fks["learning_path_id"].ondelete == "SET NULL"

    msg_tbl = ChatMessage.__table__
    assert list(msg_tbl.columns.keys()) == [
        "id",
        "conversation_id",
        "sequence_number",
        "role",
        "content",
        "model_name",
        "token_usage",
        "created_at",
    ]
    assert isinstance(msg_tbl.c.sequence_number.type, Integer)
    assert isinstance(msg_tbl.c.content.type, Text)
    assert isinstance(
        msg_tbl.c.token_usage.type.dialect_impl(postgresql.dialect()),
        postgresql.JSONB,
    )
    msg_fks = {fk.parent.name: fk for fk in msg_tbl.foreign_keys}
    assert msg_fks["conversation_id"].target_fullname == "chat_conversations.id"
    assert msg_fks["conversation_id"].ondelete == "CASCADE"

    src_tbl = KnowledgeSource.__table__
    assert list(src_tbl.columns.keys()) == [
        "id",
        "source_key",
        "title",
        "source_type",
        "source_url",
        "job_market",
        "status",
        "content_hash",
        "source_metadata",
        "last_indexed_at",
        "created_at",
        "updated_at",
    ]
    assert isinstance(src_tbl.c.content_hash.type, CHAR) and src_tbl.c.content_hash.type.length == 64
    assert src_tbl.c.status.default.arg == "pending"
    assert isinstance(
        src_tbl.c.source_metadata.type.dialect_impl(postgresql.dialect()),
        postgresql.JSONB,
    )

    chunk_tbl = KnowledgeChunk.__table__
    assert list(chunk_tbl.columns.keys()) == [
        "id",
        "source_id",
        "chunk_index",
        "content",
        "token_count",
        "embedding",
        "embedding_model",
        "chunk_metadata",
        "created_at",
    ]
    assert isinstance(chunk_tbl.c.embedding.type, Vector)
    assert chunk_tbl.c.embedding.type.dim == 1536
    assert isinstance(
        chunk_tbl.c.chunk_metadata.type.dialect_impl(postgresql.dialect()),
        postgresql.JSONB,
    )
    chunk_fks = {fk.parent.name: fk for fk in chunk_tbl.foreign_keys}
    assert chunk_fks["source_id"].target_fullname == "knowledge_sources.id"
    assert chunk_fks["source_id"].ondelete == "CASCADE"

    cit_tbl = MessageCitation.__table__
    assert list(cit_tbl.columns.keys()) == [
        "id",
        "message_id",
        "chunk_id",
        "source_id",
        "citation_rank",
        "similarity_score",
        "source_title_snapshot",
        "source_url_snapshot",
        "created_at",
    ]
    assert isinstance(cit_tbl.c.citation_rank.type, SmallInteger)
    assert isinstance(cit_tbl.c.similarity_score.type, Numeric)
    assert (
        cit_tbl.c.similarity_score.type.precision,
        cit_tbl.c.similarity_score.type.scale,
    ) == (5, 4)
    cit_fks = {fk.parent.name: fk for fk in cit_tbl.foreign_keys}
    assert cit_fks["message_id"].target_fullname == "chat_messages.id"
    assert cit_fks["message_id"].ondelete == "CASCADE"
    assert cit_fks["chunk_id"].target_fullname == "knowledge_chunks.id"
    assert cit_fks["chunk_id"].ondelete == "SET NULL"
    assert cit_fks["source_id"].target_fullname == "knowledge_sources.id"
    assert cit_fks["source_id"].ondelete == "SET NULL"

    # Bidirectional relationships
    assert User.chat_conversations.property.back_populates == "user"
    assert "delete-orphan" in User.chat_conversations.property.cascade
    assert CareerRole.chat_conversations.property.back_populates == "role"
    assert "delete" not in CareerRole.chat_conversations.property.cascade
    assert LearningPath.chat_conversations.property.back_populates == "learning_path"
    assert "delete" not in LearningPath.chat_conversations.property.cascade
    assert ChatConversation.messages.property.back_populates == "conversation"
    assert "delete-orphan" in ChatConversation.messages.property.cascade
    assert ChatMessage.citations.property.back_populates == "message"
    assert "delete-orphan" in ChatMessage.citations.property.cascade
    assert KnowledgeSource.chunks.property.back_populates == "source"
    assert "delete-orphan" in KnowledgeSource.chunks.property.cascade
    assert KnowledgeSource.citations.property.back_populates == "source"
    assert "delete" not in KnowledgeSource.citations.property.cascade
    assert KnowledgeChunk.citations.property.back_populates == "chunk"
    assert "delete" not in KnowledgeChunk.citations.property.cascade


def test_rag_coach_postgresql_ddl_and_alembic_discovery() -> None:
    """Verify PostgreSQL DDL compilation, HNSW index, JSONB defaults, and Alembic discovery."""
    pg_dialect = postgresql.dialect()
    conv_ddl = str(CreateTable(ChatConversation.__table__).compile(dialect=pg_dialect))
    msg_ddl = str(CreateTable(ChatMessage.__table__).compile(dialect=pg_dialect))
    src_ddl = str(CreateTable(KnowledgeSource.__table__).compile(dialect=pg_dialect))
    chunk_ddl = str(CreateTable(KnowledgeChunk.__table__).compile(dialect=pg_dialect))
    cit_ddl = str(CreateTable(MessageCitation.__table__).compile(dialect=pg_dialect))

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in conv_ddl
    assert "ck_chat_conversations_title_non_empty" in conv_ddl
    assert "ck_chat_conversations_status_valid" in conv_ddl
    assert "ck_chat_conversations_job_market_valid" in conv_ddl

    assert "uq_chat_messages_conversation_sequence" in msg_ddl
    assert "ck_chat_messages_token_usage_is_object" in msg_ddl
    assert "token_usage IS NULL OR jsonb_typeof(token_usage) = 'object'" in msg_ddl
    assert "ck_chat_messages_assistant_metadata_only" in msg_ddl

    assert "source_metadata JSONB DEFAULT '{}'::jsonb NOT NULL" in src_ddl
    assert "jsonb_typeof(source_metadata) = 'object'" in src_ddl

    assert "embedding VECTOR(1536) NOT NULL" in chunk_ddl
    assert "chunk_metadata JSONB DEFAULT '{}'::jsonb NOT NULL" in chunk_ddl
    assert "jsonb_typeof(chunk_metadata) = 'object'" in chunk_ddl
    assert "uq_knowledge_chunks_source_id_chunk_index" in chunk_ddl

    chunk_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in KnowledgeChunk.__table__.indexes
    }
    assert (
        "CREATE INDEX ix_knowledge_chunks_embedding_hnsw "
        "ON knowledge_chunks USING hnsw (embedding vector_cosine_ops) "
        "WITH (m = 16, ef_construction = 64)"
        == chunk_indexes["ix_knowledge_chunks_embedding_hnsw"]
    )

    assert "uq_message_citations_message_rank" in cit_ddl
    assert "ck_message_citations_similarity_score_range" in cit_ddl
    cit_indexes = {
        ix.name: str(CreateIndex(ix).compile(dialect=pg_dialect))
        for ix in MessageCitation.__table__.indexes
    }
    assert (
        "CREATE UNIQUE INDEX uq_message_citations_message_chunk "
        "ON message_citations (message_id, chunk_id) "
        "WHERE chunk_id IS NOT NULL"
        == cit_indexes["uq_message_citations_message_chunk"]
    )

    env_py = (
        Path(__file__).resolve().parents[1] / "backend" / "migrations" / "env.py"
    ).read_text(encoding="utf-8")
    assert "import app.models" in env_py
    assert "target_metadata = Base.metadata" in env_py

    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        added_tables = {entry[1].name for entry in diff if entry[0] == "add_table"}
        assert {
            "chat_conversations",
            "chat_messages",
            "knowledge_sources",
            "knowledge_chunks",
            "message_citations",
        }.issubset(added_tables)
    finally:
        engine.dispose()


def test_rag_coach_ownership_role_and_citation_validation() -> None:
    """Verify learning-path ownership/role alignment and assistant citation integrity."""
    engine, session = _create_sqlite_session()
    try:
        user_a = User(email="a@example.com", full_name="User A")
        user_b = User(email="b@example.com", full_name="User B")
        role_backend = CareerRole(slug="backend", title="Backend", domain="eng")
        role_data = CareerRole(slug="data", title="Data", domain="data")
        session.add_all([user_a, user_b, role_backend, role_data])
        session.commit()

        path_a_backend = LearningPath(
            user=user_a,
            role=role_backend,
            job_market=JobMarket.INDIA.value,
            title="A Backend Path",
        )
        path_b_backend = LearningPath(
            user=user_b,
            role=role_backend,
            job_market=JobMarket.INDIA.value,
            title="B Backend Path",
        )
        src_one = KnowledgeSource(
            source_key="pg-indexing-india",
            title="PostgreSQL Indexing Guide",
            source_type=KnowledgeSourceType.SKILL_REFERENCE.value,
            source_url="https://docs.example.com/pg-indexing",
            job_market=JobMarket.INDIA.value,
            status=KnowledgeSourceStatus.ACTIVE.value,
        )
        src_two = KnowledgeSource(
            source_key="docker-global",
            title="Docker Global Playbook",
            source_type=KnowledgeSourceType.ROLE_PLAYBOOK.value,
            job_market=JobMarket.GLOBAL.value,
            status=KnowledgeSourceStatus.ACTIVE.value,
        )
        session.add_all([path_a_backend, path_b_backend, src_one, src_two])
        session.commit()

        chunk_one = KnowledgeChunk(
            source=src_one,
            chunk_index=0,
            content="Use B-tree composite indexes carefully.",
            token_count=9,
            embedding=_dummy_embedding(0.02),
            embedding_model="text-embedding-3-small",
        )
        chunk_two = KnowledgeChunk(
            source=src_two,
            chunk_index=0,
            content="Multi-stage builds shrink container images.",
            token_count=8,
            embedding=_dummy_embedding(0.03),
            embedding_model="text-embedding-3-small",
        )
        session.add_all([chunk_one, chunk_two])
        session.commit()

        # 1. Conversation referencing another user's learning path is rejected
        session.add(
            ChatConversation(
                user=user_a,
                role=role_backend,
                learning_path=path_b_backend,
                title="Unauthorized path link",
            )
        )
        with pytest.raises(ValueError, match="same user"):
            session.commit()
        session.rollback()

        # 2. Conversation referencing a learning path with mismatched role is rejected
        session.add(
            ChatConversation(
                user_id=user_a.id,
                role_id=role_data.id,
                learning_path_id=path_a_backend.id,
                title="Mismatched role link",
            )
        )
        with pytest.raises(ValueError, match="must match ChatConversation role_id"):
            session.commit()
        session.rollback()

        # 3. Conversation with role_id=None and user's own learning_path is allowed
        conv = ChatConversation(
            user=user_a,
            learning_path=path_a_backend,
            job_market=JobMarket.INDIA.value,
            title="Backend Coaching Thread",
        )
        session.add(conv)
        session.commit()

        user_msg = ChatMessage(
            conversation=conv,
            sequence_number=1,
            role=MessageRole.USER.value,
            content="How should I index PostgreSQL tables?",
        )
        system_msg = ChatMessage(
            conversation=conv,
            sequence_number=2,
            role=MessageRole.SYSTEM.value,
            content="You are CareerPilot AI.",
        )
        assistant_msg = ChatMessage(
            conversation=conv,
            sequence_number=3,
            role=MessageRole.ASSISTANT.value,
            content="Start with selective B-tree composite indexes.",
            model_name="gpt-4o-mini",
            token_usage={"prompt_tokens": 120, "completion_tokens": 45},
        )
        session.add_all([user_msg, system_msg, assistant_msg])
        session.commit()

        # 4. Citations on user or system messages are rejected
        session.add(
            MessageCitation(
                message=user_msg,
                chunk=chunk_one,
                citation_rank=1,
            )
        )
        with pytest.raises(ValueError, match="assistant messages"):
            session.commit()
        session.rollback()

        session.add(
            MessageCitation(
                message_id=system_msg.id,
                chunk_id=chunk_one.id,
                citation_rank=1,
            )
        )
        with pytest.raises(ValueError, match="assistant messages"):
            session.commit()
        session.rollback()

        # 5. Mismatched source vs chunk on citation is rejected
        session.add(
            MessageCitation(
                message=assistant_msg,
                chunk=chunk_one,
                source=src_two,
                citation_rank=1,
                source_title_snapshot=src_two.title,
            )
        )
        with pytest.raises(ValueError, match="must match the linked KnowledgeChunk source"):
            session.commit()
        session.rollback()

        # 6. Omitted source & snapshot are auto-filled cleanly from linked chunk/source
        citation = MessageCitation(
            message=assistant_msg,
            chunk=chunk_one,
            citation_rank=1,
            similarity_score=MessageCitation.similarity_from_cosine_distance(0.12344),
        )
        session.add(citation)
        session.commit()

        assert citation.source_id == src_one.id
        assert citation.source_title_snapshot == "PostgreSQL Indexing Guide"
        assert citation.source_url_snapshot == "https://docs.example.com/pg-indexing"
        assert citation.similarity_score == Decimal("0.8766")

        # 7. Dirty update on LearningPath ownership or role breaks alignment -> rejected
        path_a_backend.role = role_data
        conv.role = role_backend
        with pytest.raises(ValueError, match="must match ChatConversation role_id"):
            session.commit()
        session.rollback()

        path_a_backend.user = user_b
        with pytest.raises(ValueError, match="same user"):
            session.commit()
        session.rollback()

        # 8. Dirty update changing assistant message role to user with citation -> rejected
        assistant_msg.role = MessageRole.USER.value
        assistant_msg.model_name = None
        assistant_msg.token_usage = None
        with pytest.raises(ValueError, match="assistant messages"):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_rag_coach_cosine_similarity_and_market_helpers() -> None:
    """Verify safe similarity normalization/clamping and India/Global/Both retrieval rules."""
    assert MessageCitation.normalize_similarity_score(None) is None
    assert MessageCitation.normalize_similarity_score(-0.0001) == Decimal("0.0000")
    assert MessageCitation.normalize_similarity_score(-0.5) == Decimal("0.0000")
    assert MessageCitation.normalize_similarity_score(1.0000002) == Decimal("1.0000")
    assert MessageCitation.normalize_similarity_score(Decimal("0.84255")) == Decimal("0.8426")

    assert MessageCitation.similarity_from_cosine_distance(None) is None
    assert MessageCitation.similarity_from_cosine_distance(0.0) == Decimal("1.0000")
    assert MessageCitation.similarity_from_cosine_distance(-1e-7) == Decimal("1.0000")
    assert MessageCitation.similarity_from_cosine_distance(1.45) == Decimal("0.0000")
    assert MessageCitation.similarity_from_cosine_distance(0.25) == Decimal("0.7500")

    for bad_value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finite"):
            MessageCitation.normalize_similarity_score(bad_value)
        with pytest.raises(ValueError, match="finite"):
            MessageCitation.similarity_from_cosine_distance(bad_value)

    assert KnowledgeSource.allowed_markets_for(JobMarket.INDIA) == ("india", "both")
    assert KnowledgeSource.allowed_markets_for("global") == ("global", "both")
    assert KnowledgeSource.allowed_markets_for("both") == ("india", "global", "both")
    with pytest.raises(ValueError, match="Unsupported job_market"):
        KnowledgeSource.allowed_markets_for("europe")


def test_rag_coach_constraints_and_invalid_values() -> None:
    """Verify DB CHECK constraints and UNIQUE constraints reject invalid values."""
    engine, session = _create_sqlite_session()
    try:
        user = User(email="constraints@example.com", full_name="Constraint User")
        session.add(user)
        session.commit()

        # Blank conversation title rejected
        session.add(ChatConversation(user=user, title="   "))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Invalid conversation status / market rejected
        session.add(
            ChatConversation(
                user=user,
                title="Bad Status",
                status="deleted",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        conv = ChatConversation(
            user=user,
            title="Valid Chat",
            status=ConversationStatus.ACTIVE.value,
            job_market=JobMarket.BOTH.value,
        )
        session.add(conv)
        session.commit()

        # User message cannot set model_name or token_usage
        session.add(
            ChatMessage(
                conversation=conv,
                sequence_number=1,
                role=MessageRole.USER.value,
                content="Hello",
                model_name="gpt-4o-mini",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Duplicate sequence_number in same conversation rejected
        m1 = ChatMessage(
            conversation=conv,
            sequence_number=1,
            role=MessageRole.USER.value,
            content="Hello",
        )
        m2 = ChatMessage(
            conversation=conv,
            sequence_number=2,
            role=MessageRole.ASSISTANT.value,
            content="Hi! How can I help?",
            model_name="gpt-4o-mini",
        )
        session.add_all([m1, m2])
        session.commit()

        session.add(
            ChatMessage(
                conversation=conv,
                sequence_number=1,
                role=MessageRole.USER.value,
                content="Duplicate sequence",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Non-object JSONB metadata/token_usage rejected
        session.add(
            ChatMessage(
                conversation=conv,
                sequence_number=3,
                role=MessageRole.ASSISTANT.value,
                content="Bad token usage shape",
                token_usage=["not-an-object"],  # type: ignore[arg-type]
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Invalid source_type & duplicate chunk_index rejected
        session.add(
            KnowledgeSource(
                source_key="bad-src",
                title="Bad Type",
                source_type="invalid_type",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        src = KnowledgeSource(
            source_key="valid-src",
            title="Valid Source",
            source_type=KnowledgeSourceType.CAREER_GUIDE.value,
            status=KnowledgeSourceStatus.ACTIVE.value,
        )
        session.add(src)
        session.commit()

        chunk = KnowledgeChunk(
            source=src,
            chunk_index=0,
            content="Chunk content",
            embedding=_dummy_embedding(0.05),
            embedding_model="text-embedding-3-small",
        )
        session.add(chunk)
        session.commit()

        session.add(
            KnowledgeChunk(
                source=src,
                chunk_index=0,
                content="Duplicate index",
                embedding=_dummy_embedding(0.06),
                embedding_model="text-embedding-3-small",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Out-of-range similarity_score and duplicate chunk citation rejected
        session.add(
            MessageCitation(
                message=m2,
                chunk=chunk,
                citation_rank=1,
                similarity_score=Decimal("1.2000"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(
            MessageCitation(
                message=m2,
                chunk=chunk,
                citation_rank=1,
                similarity_score=Decimal("0.9100"),
            )
        )
        session.commit()

        session.add(
            MessageCitation(
                message=m2,
                chunk=chunk,
                citation_rank=2,
                similarity_score=Decimal("0.9000"),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_rag_coach_deletions_and_citation_snapshot_preservation() -> None:
    """Verify cascade deletes and SET NULL snapshot retention on source/chunk/role removal."""
    engine, session = _create_sqlite_session()
    try:
        user = User(email="cascade@example.com", full_name="Cascade User")
        role = CareerRole(slug="ml-eng", title="ML Engineer", domain="ai")
        session.add_all([user, role])
        session.commit()

        path = LearningPath(
            user=user,
            role=role,
            job_market=JobMarket.BOTH.value,
            title="ML Roadmap",
        )
        conv = ChatConversation(
            user=user,
            role=role,
            learning_path=path,
            title="ML Coach Chat",
        )
        msg = ChatMessage(
            conversation=conv,
            sequence_number=1,
            role=MessageRole.ASSISTANT.value,
            content="Focus on linear algebra and PyTorch.",
            model_name="gpt-4o-mini",
        )
        src_a = KnowledgeSource(
            source_key="ml-guide-a",
            title="ML Guide A",
            source_type=KnowledgeSourceType.CAREER_GUIDE.value,
            source_url="https://docs.example.com/ml-a",
            status=KnowledgeSourceStatus.ACTIVE.value,
        )
        src_b = KnowledgeSource(
            source_key="ml-guide-b",
            title="ML Guide B",
            source_type=KnowledgeSourceType.CAREER_GUIDE.value,
            source_url="https://docs.example.com/ml-b",
            status=KnowledgeSourceStatus.ACTIVE.value,
        )
        session.add_all([path, conv, msg, src_a, src_b])
        session.commit()

        chunk_a = KnowledgeChunk(
            source=src_a,
            chunk_index=0,
            content="Linear algebra foundations.",
            embedding=_dummy_embedding(0.1),
            embedding_model="text-embedding-3-small",
        )
        chunk_b = KnowledgeChunk(
            source=src_b,
            chunk_index=0,
            content="PyTorch autograd basics.",
            embedding=_dummy_embedding(0.2),
            embedding_model="text-embedding-3-small",
        )
        session.add_all([chunk_a, chunk_b])
        session.commit()

        cit_a = MessageCitation(
            message=msg,
            chunk=chunk_a,
            citation_rank=1,
            similarity_score=Decimal("0.9200"),
        )
        cit_b = MessageCitation(
            message=msg,
            chunk=chunk_b,
            citation_rank=2,
            similarity_score=Decimal("0.8800"),
        )
        session.add_all([cit_a, cit_b])
        session.commit()

        # Deleting role & learning path preserves conversation with NULL FKs
        session.delete(path)
        session.delete(role)
        session.commit()
        session.expire_all()

        conv_reloaded = session.get(ChatConversation, conv.id)
        assert conv_reloaded is not None
        assert conv_reloaded.role_id is None
        assert conv_reloaded.learning_path_id is None

        # Deleting knowledge_sources cascades chunks, preserves multiple NULL-chunk citations with snapshots
        session.delete(src_a)
        session.delete(src_b)
        session.commit()
        session.expire_all()

        assert session.scalars(select(KnowledgeChunk)).all() == []
        cit_a_reloaded = session.get(MessageCitation, cit_a.id)
        cit_b_reloaded = session.get(MessageCitation, cit_b.id)
        assert cit_a_reloaded is not None
        assert cit_a_reloaded.chunk_id is None
        assert cit_a_reloaded.source_id is None
        assert cit_a_reloaded.source_title_snapshot == "ML Guide A"
        assert cit_a_reloaded.source_url_snapshot == "https://docs.example.com/ml-a"
        assert cit_b_reloaded is not None
        assert cit_b_reloaded.chunk_id is None
        assert cit_b_reloaded.source_title_snapshot == "ML Guide B"

        # Deleting user cascades conversation -> messages -> citations
        session.delete(user)
        session.commit()
        assert session.scalars(select(ChatConversation)).all() == []
        assert session.scalars(select(ChatMessage)).all() == []
        assert session.scalars(select(MessageCitation)).all() == []
    finally:
        session.close()
        engine.dispose()
