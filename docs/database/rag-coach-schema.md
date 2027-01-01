# RAG Coach Database Schema

This document defines the approved schema, ORM models, validation rules, and vector retrieval design for the **RAG Coach** module (`chat_conversations`, `chat_messages`, `knowledge_sources`, `knowledge_chunks`, `message_citations`) in **CareerPilot AI**, aligned with PostgreSQL 17, `pgvector` 1.0.0, SQLAlchemy 2.x, and Alembic conventions.

---

## 1. Schema Overview

The RAG Coach stores personalized coaching conversations and grounded vector knowledge without duplicating existing career profile, skill, gap, or learning path records:

- **`chat_conversations`**: User-scoped coaching threads with optional target `career_role` and `learning_path` context, `job_market` preference (`india`, `global`, `both`), `status`, and `last_message_at`.
- **`chat_messages`**: Append-only ordered conversation turns (`user`, `assistant`, `system`), storing message `content`, deterministic `sequence_number`, optional assistant `model_name`, and optional `token_usage` JSONB metadata.
- **`knowledge_sources`**: Curated catalog of career guidance documents with `source_key`, `source_type`, `job_market`, lifecycle `status`, `content_hash`, and `source_metadata`.
- **`knowledge_chunks`**: Indexed text passages belonging to `knowledge_sources`, paired with fixed-dimension `VECTOR(1536)` embeddings, `embedding_model` provenance, and an HNSW cosine similarity index.
- **`message_citations`**: Links `assistant` messages to retrieved `knowledge_chunks` and `knowledge_sources`, recording `citation_rank`, clamped `similarity_score`, and immutable `source_title_snapshot` / `source_url_snapshot` values that survive future source deletion or re-indexing.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ chat_conversations : "owns"
    career_roles |o--o{ chat_conversations : "focuses_on"
    learning_paths |o--o{ chat_conversations : "contextualizes"
    chat_conversations ||--o{ chat_messages : "contains"
    chat_messages ||--o{ message_citations : "cites"
    knowledge_sources ||--o{ knowledge_chunks : "chunks_into"
    knowledge_chunks |o--o{ message_citations : "referenced_by"
    knowledge_sources |o--o{ message_citations : "attributed_by"

    chat_conversations {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid learning_path_id FK
        varchar title
        varchar status
        varchar job_market
        timestamptz last_message_at
        timestamptz created_at
        timestamptz updated_at
    }

    chat_messages {
        uuid id PK
        uuid conversation_id FK
        integer sequence_number
        varchar role
        text content
        varchar model_name
        jsonb token_usage
        timestamptz created_at
    }

    knowledge_sources {
        uuid id PK
        varchar source_key UK
        varchar title
        varchar source_type
        varchar source_url
        varchar job_market
        varchar status
        char content_hash
        jsonb source_metadata
        timestamptz last_indexed_at
        timestamptz created_at
        timestamptz updated_at
    }

    knowledge_chunks {
        uuid id PK
        uuid source_id FK
        integer chunk_index
        text content
        integer token_count
        vector embedding
        varchar embedding_model
        jsonb chunk_metadata
        timestamptz created_at
    }

    message_citations {
        uuid id PK
        uuid message_id FK
        uuid chunk_id FK
        uuid source_id FK
        smallint citation_rank
        numeric similarity_score
        varchar source_title_snapshot
        varchar source_url_snapshot
        timestamptz created_at
    }
```

---

## 3. Enum and Controlled Value Definitions

Controlled string values use `VARCHAR(n)` columns + PostgreSQL `CHECK` constraints (and Python `StrEnum` classes), avoiding native PostgreSQL `ENUM` types:

| Enum / Column | Allowed Stored Values | Default |
|---|---|---|
| `JobMarket` (`job_market`) | `'india'`, `'global'`, `'both'` | `'both'` |
| `ConversationStatus` (`chat_conversations.status`) | `'active'`, `'archived'` | `'active'` |
| `MessageRole` (`chat_messages.role`) | `'user'`, `'assistant'`, `'system'` | — |
| `KnowledgeSourceType` (`knowledge_sources.source_type`) | `'career_guide'`, `'role_playbook'`, `'skill_reference'`, `'market_report'`, `'interview_prep'`, `'learning_resource'`, `'platform_doc'` | — |
| `KnowledgeSourceStatus` (`knowledge_sources.status`) | `'pending'`, `'active'`, `'outdated'`, `'archived'`, `'failed'` | `'pending'` |

---

## 4. Detailed Table Definitions

### 4.1 `chat_conversations` (`ChatConversation`)

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_chat_conversations`). |
| `user_id` | `UUID` | `NOT NULL` | — | FK -> `users.id` (`ON DELETE CASCADE`). |
| `role_id` | `UUID` | `NULL` | `NULL` | FK -> `career_roles.id` (`ON DELETE SET NULL`), indexed. |
| `learning_path_id` | `UUID` | `NULL` | `NULL` | FK -> `learning_paths.id` (`ON DELETE SET NULL`), indexed. |
| `title` | `VARCHAR(200)` | `NOT NULL` | — | `CHECK (length(trim(title)) > 0)`. |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'active'` | `CHECK (status IN ('active', 'archived'))`. |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))`. |
| `last_message_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Updated when messages are appended. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | UTC creation timestamp. |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | UTC update timestamp (`onupdate=utc_now`). |

- **Indexes**: `ix_chat_conversations_user_status_last_msg` on `(user_id, status, last_message_at)`, `ix_chat_conversations_role_id`, `ix_chat_conversations_learning_path_id`.

### 4.2 `chat_messages` (`ChatMessage`)

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_chat_messages`). |
| `conversation_id` | `UUID` | `NOT NULL` | — | FK -> `chat_conversations.id` (`ON DELETE CASCADE`). |
| `sequence_number` | `INTEGER` | `NOT NULL` | — | `CHECK (sequence_number >= 1)`, `UNIQUE (conversation_id, sequence_number)`. |
| `role` | `VARCHAR(20)` | `NOT NULL` | — | `CHECK (role IN ('user', 'assistant', 'system'))`. |
| `content` | `TEXT` | `NOT NULL` | — | `CHECK (length(trim(content)) > 0)`. |
| `model_name` | `VARCHAR(100)` | `NULL` | `NULL` | LLM identifier; `NULL` unless `role = 'assistant'`. |
| `token_usage` | `JSONB` | `NULL` | `NULL` | JSON object; `NULL` unless `role = 'assistant'`. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Append-only UTC creation timestamp. |

- **Check Constraints**: `sequence_number_positive`, `role_valid`, `content_non_empty`, `token_usage_is_object`, `assistant_metadata_only` (`role = 'assistant' OR (model_name IS NULL AND token_usage IS NULL)`).
- **Indexes**: `uq_chat_messages_conversation_sequence` (`(conversation_id, sequence_number)`), `ix_chat_messages_conversation_created_at` (`(conversation_id, created_at)`).

### 4.3 `knowledge_sources` (`KnowledgeSource`)

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_knowledge_sources`). |
| `source_key` | `VARCHAR(150)` | `NOT NULL` | — | Unique key (`uq_knowledge_sources_source_key`); non-empty check. |
| `title` | `VARCHAR(255)` | `NOT NULL` | — | Non-empty check. |
| `source_type` | `VARCHAR(30)` | `NOT NULL` | — | Valid source type check, indexed (`ix_knowledge_sources_source_type`). |
| `source_url` | `VARCHAR(500)` | `NULL` | `NULL` | Optional source reference URL. |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))`. |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'pending'` | `CHECK (status IN ('pending', 'active', 'outdated', 'archived', 'failed'))`. |
| `content_hash` | `CHAR(64)` | `NULL` | `NULL` | Optional SHA-256 hex digest for re-indexing detection. |
| `source_metadata` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | `jsonb_typeof(source_metadata) = 'object'`. |
| `last_indexed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Last indexing completion time. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | UTC creation timestamp. |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | UTC update timestamp (`onupdate=utc_now`). |

- **Indexes**: `ix_knowledge_sources_status_job_market` on `(status, job_market)`, `ix_knowledge_sources_source_type`.

### 4.4 `knowledge_chunks` (`KnowledgeChunk`)

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_knowledge_chunks`). |
| `source_id` | `UUID` | `NOT NULL` | — | FK -> `knowledge_sources.id` (`ON DELETE CASCADE`), indexed. |
| `chunk_index` | `INTEGER` | `NOT NULL` | — | `CHECK (chunk_index >= 0)`, `UNIQUE (source_id, chunk_index)`. |
| `content` | `TEXT` | `NOT NULL` | — | `CHECK (length(trim(content)) > 0)`. |
| `token_count` | `INTEGER` | `NULL` | `NULL` | `CHECK (token_count IS NULL OR token_count > 0)`. |
| `embedding` | `VECTOR(1536)` | `NOT NULL` | — | Fixed-dimension `pgvector` embedding (`EMBEDDING_DIMENSION = 1536`). |
| `embedding_model` | `VARCHAR(100)` | `NOT NULL` | — | Model name used to compute `embedding`; non-empty check; indexed. |
| `chunk_metadata` | `JSONB` | `NOT NULL` | `'{}'::jsonb` | `jsonb_typeof(chunk_metadata) = 'object'`. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | UTC creation timestamp. |

- **Vector Index**: `ix_knowledge_chunks_embedding_hnsw` using `hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)`.

### 4.5 `message_citations` (`MessageCitation`)

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_message_citations`). |
| `message_id` | `UUID` | `NOT NULL` | — | FK -> `chat_messages.id` (`ON DELETE CASCADE`), indexed. |
| `chunk_id` | `UUID` | `NULL` | `NULL` | FK -> `knowledge_chunks.id` (`ON DELETE SET NULL`), indexed. |
| `source_id` | `UUID` | `NULL` | `NULL` | FK -> `knowledge_sources.id` (`ON DELETE SET NULL`), indexed. |
| `citation_rank` | `SMALLINT` | `NOT NULL` | — | `CHECK (citation_rank >= 1)`, `UNIQUE (message_id, citation_rank)`. |
| `similarity_score` | `NUMERIC(5, 4)` | `NULL` | `NULL` | `CHECK (similarity_score IS NULL OR (similarity_score >= 0 AND similarity_score <= 1))`. |
| `source_title_snapshot` | `VARCHAR(255)` | `NOT NULL` | — | Non-empty check. Preserved across chunk/source `SET NULL`. |
| `source_url_snapshot` | `VARCHAR(500)` | `NULL` | `NULL` | Optional preserved URL snapshot. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | UTC creation timestamp. |

- **Indexes**: `uq_message_citations_message_rank` (`(message_id, citation_rank)`), partial unique index `uq_message_citations_message_chunk` (`(message_id, chunk_id) WHERE chunk_id IS NOT NULL`), plus FK indexes on `message_id`, `chunk_id`, and `source_id`.

---

## 5. Validation Rules, Retrieval Behavior & Sequencing

### 5.1 ORM & Application-Level Guards (`before_flush`)
Implemented in `chat_conversation.py` (`_validate_rag_coach_models`):
1. **Learning-Path Ownership**: When `chat_conversations.learning_path_id` is set, `learning_path.user_id` must match `chat_conversations.user_id`.
2. **Role Consistency**: When both `chat_conversations.role_id` and `chat_conversations.learning_path_id` are set, `learning_path.role_id` must match `chat_conversations.role_id`.
3. **Assistant-Only Citations**: `MessageCitation` records can only be attached to `ChatMessage` rows with `role == 'assistant'`.
4. **Citation Chunk/Source Consistency & Snapshot Preservation**:
   - When both `chunk_id` and `source_id` are set on a `MessageCitation`, `chunk.source_id` must match `citation.source_id`.
   - If `chunk` is linked and `source` was omitted, ORM validation resolves `source` from `chunk.source`.
   - If `source_title_snapshot` is `None`, ORM validation populates `source_title_snapshot` and `source_url_snapshot` from the resolved `KnowledgeSource`; explicit snapshots remain preserved if `source_id` / `chunk_id` are later nullified via `ON DELETE SET NULL`.
5. **ORM Limitation**: `before_flush` listeners run only for ORM session flushes. Bulk SQLAlchemy Core statements and direct SQL bypass ORM hooks; service-layer APIs must execute writes through ORM models and enforce `chat_conversations.user_id == current_user.id` on all endpoints.

### 5.2 Safe Cosine Similarity Handling
In `pgvector`, cosine distance (`<=>`) ranges in `[0, 2]`, so raw `1 - distance` ranges in `[-1, 1]` and floating-point arithmetic can produce slight negative values or values slightly above `1.0`. `MessageCitation.normalize_similarity_score` and `MessageCitation.similarity_from_cosine_distance`:
- Reject `NaN`, `+/-Infinity`, and unparseable values (`ValueError`).
- Clamp finite values into `[0.0000, 1.0000]` and quantize (`ROUND_HALF_UP`) to `Decimal("0.0001")` matching `NUMERIC(5, 4)`.

### 5.3 India, Global, and Both Retrieval Behavior
`KnowledgeSource.allowed_markets_for(job_market)` defines the active source filter:
- `'india'` -> `('india', 'both')` (returns India-specific and universal guidance; excludes `'global'`-only sources).
- `'global'` -> `('global', 'both')` (returns Global-specific and universal guidance; excludes `'india'`-only sources).
- `'both'` -> `('india', 'global', 'both')` (returns all active market scopes).

Semantic retrieval queries join `knowledge_chunks` -> `knowledge_sources` with `knowledge_sources.status = 'active'`, `knowledge_sources.job_market IN :allowed_markets`, and `knowledge_chunks.embedding_model = :active_embedding_model`.

### 5.4 Application-Level Message Sequencing
`chat_messages` enforces `(conversation_id, sequence_number)` uniqueness at the database level (`>= 1`). Because concurrent API requests could otherwise compute duplicate `MAX(sequence_number) + 1` values, the future chat service layer must lock the parent `chat_conversations` row (`SELECT ... FOR UPDATE`) inside the write transaction before computing the next `sequence_number`, inserting the new message(s), and updating `chat_conversations.last_message_at`.

---

## 6. Personalized Career Context Access
Existing user records are **never duplicated** into `chat_*` or `knowledge_*`. At inference time, the RAG Coach context loader reads `user_profiles`, `user_skills` + `skills`, `career_recommendations` + `career_roles`, active `skill_gap_analyses` + `skill_gap_items`, and active/linked `learning_paths` + `learning_path_items` filtered strictly by `user_id == current_user.id`.

---

## 7. SQLite Testing Limitations (`pgvector`)
In-memory SQLite (`sqlite:///:memory:`) is used for fast isolated unit tests, with the following documented limitations for `pgvector`:
- SQLite compiles `Vector(1536)` columns cleanly during `Base.metadata.create_all`, but SQLite does **not** enforce fixed `1536`-dimension vector validation on insert/update (PostgreSQL `VECTOR(1536)` enforces exact dimension matching at runtime).
- SQLite ignores `postgresql_using="hnsw"`, `postgresql_with`, and `postgresql_ops={"embedding": "vector_cosine_ops"}` when creating indexes and does not support `<=>` cosine distance queries or `hnsw.iterative_scan`.
- Accordingly, `VECTOR(1536)` DDL, `hnsw` index syntax, and `vector_cosine_ops` are explicitly verified via PostgreSQL dialect compilation (`CreateTable` / `CreateIndex`), while live `pgvector` operator queries are reserved for PostgreSQL integration verification.
