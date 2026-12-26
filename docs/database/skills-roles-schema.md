# Skills and Career Roles Database Design

This document defines the approved relational database schema for the **Skills and Career Roles** module (**`skills`**, **`career_roles`**, and **`career_role_skills`**) in **CareerPilot AI** (PostgreSQL 17).

> **Scope Notice:** Only `skills`, `career_roles`, and `career_role_skills` are part of the currently approved schema scope. Future integrations (`user_skills`, `user_target_roles`, and `pgvector` embeddings) are documented separately in [Section 6](#6-future-integration-out-of-current-scope).

---

## Entity-Relationship Diagram (Approved Scope)

```mermaid
erDiagram
    career_roles ||--o{ career_role_skills : "requires (ON DELETE CASCADE)"
    skills ||--o{ career_role_skills : "mapped to (ON DELETE CASCADE)"

    skills {
        uuid id PK
        varchar(120) slug UK
        varchar(150) name UK
        varchar(80) category
        text description
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    career_roles {
        uuid id PK
        varchar(120) slug UK
        varchar(150) title
        varchar(80) domain
        varchar(50) experience_level
        text description
        varchar(10) job_market
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    career_role_skills {
        uuid role_id PK,FK
        uuid skill_id PK,FK
        varchar(10) job_market PK
        varchar(20) requirement_level
        smallint target_proficiency
        numeric(4_2) weight
        timestamptz created_at
        timestamptz updated_at
    }
```

---

## 1. `skills` Table

### Description
Stores the canonical taxonomy of technical, domain, and soft skills used across CareerPilot AI for role mapping, skill-gap analysis, and learning recommendations.

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PRIMARY KEY` | Unique surrogate identifier for the skill |
| `slug` | `VARCHAR(120)` | `NOT NULL` | — | `UNIQUE` | Stable URL-safe identifier (e.g., `python`, `sql-postgresql`) |
| `name` | `VARCHAR(150)` | `NOT NULL` | — | `UNIQUE` | Canonical human-readable skill name |
| `category` | `VARCHAR(80)` | `NOT NULL` | — | Indexed | Skill taxonomy category (e.g., `programming`, `database`, `cloud`, `ai_ml`, `soft_skill`) |
| `description` | `TEXT` | `NULL` | `NULL` | — | Concise explanation of the skill and scope |
| `is_active` | `BOOLEAN` | `NOT NULL` | `true` | Indexed | Soft-lifecycle flag indicating whether the skill is active in recommendations |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Timestamp when the record was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated on ORM modification | — | Timestamp of the most recent update |

### Constraints & Indexes (`skills`)
- **Primary Key:** `pk_skills` on `(id)`
- **Unique Constraints:**
  - `uq_skills_slug` on `(slug)`
  - `uq_skills_name` on `(name)`
- **Indexes:**
  - `ix_skills_category` on `(category)` for category-filtered taxonomy lookups
  - `ix_skills_is_active` on `(is_active)` for active-skill filtering

---

## 2. `career_roles` Table

### Description
Stores target career roles/paths supported by the platform, including domain classification, optional seniority/experience level, and regional job-market availability (`india`, `global`, `both`).

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PRIMARY KEY` | Unique surrogate identifier for the career role |
| `slug` | `VARCHAR(120)` | `NOT NULL` | — | `UNIQUE` | Stable URL-safe role identifier (e.g., `backend-engineer`, `ai-engineer`) |
| `title` | `VARCHAR(150)` | `NOT NULL` | — | — | Display title of the career role |
| `domain` | `VARCHAR(80)` | `NOT NULL` | — | Indexed | Career domain/track (e.g., `software_engineering`, `data_ai`, `cloud_devops`, `product`) |
| `experience_level` | `VARCHAR(50)` | `NULL` | `NULL` | — | Optional seniority/stage classification (e.g., `entry`, `mid`, `senior`) |
| `description` | `TEXT` | `NULL` | `NULL` | — | Summary of role responsibilities and career outlook |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))`, Indexed | Primary job-market scope where this role applies |
| `is_active` | `BOOLEAN` | `NOT NULL` | `true` | Indexed | Soft-lifecycle flag indicating whether the role is active |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Timestamp when the record was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated on ORM modification | — | Timestamp of the most recent update |

### Constraints & Indexes (`career_roles`)
- **Primary Key:** `pk_career_roles` on `(id)`
- **Unique Constraint:** `uq_career_roles_slug` on `(slug)`
- **Check Constraint:** `ck_career_roles_job_market` enforcing `job_market IN ('india', 'global', 'both')`
- **Indexes:**
  - `ix_career_roles_domain` on `(domain)` for domain-filtered role browsing
  - `ix_career_roles_job_market` on `(job_market)` for market-scoped role queries
  - `ix_career_roles_is_active` on `(is_active)` for active-role filtering

---

## 3. `career_role_skills` Table

### Description
Associative mapping between `career_roles` and `skills` defining which skills are required or preferred for a role, at what target proficiency (`1–5`), with what relative scoring weight, and for which job market (`india`, `global`, or `both`).

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `role_id` | `UUID` | `NOT NULL` | — | `PRIMARY KEY`, `FOREIGN KEY -> career_roles(id) ON DELETE CASCADE` | References `career_roles.id` |
| `skill_id` | `UUID` | `NOT NULL` | — | `PRIMARY KEY`, `FOREIGN KEY -> skills(id) ON DELETE CASCADE`, Indexed | References `skills.id` |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `PRIMARY KEY`, `CHECK (job_market IN ('india', 'global', 'both'))` | Market scope for this role-skill requirement |
| `requirement_level` | `VARCHAR(20)` | `NOT NULL` | `'required'` | `CHECK (requirement_level IN ('core', 'required', 'preferred', 'optional'))` | Priority tier of the skill for the role |
| `target_proficiency` | `SMALLINT` | `NULL` | `NULL` | `CHECK (target_proficiency BETWEEN 1 AND 5)` | Expected proficiency level on a `1–5` scale |
| `weight` | `NUMERIC(4,2)` | `NULL` | `NULL` | `CHECK (weight >= 0)` | Optional non-negative importance weight for gap/readiness scoring |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | Timestamp when the mapping was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated on ORM modification | — | Timestamp of the most recent update |

### Constraints & Indexes (`career_role_skills`)
- **Composite Primary Key:** `pk_career_role_skills` on `(role_id, skill_id, job_market)`
- **Foreign Keys:**
  - `fk_career_role_skills_role_id_career_roles` on `(role_id)` referencing `career_roles(id)` with `ON DELETE CASCADE`
  - `fk_career_role_skills_skill_id_skills` on `(skill_id)` referencing `skills(id)` with `ON DELETE CASCADE`
- **Check Constraints:**
  - `ck_career_role_skills_job_market` enforcing `job_market IN ('india', 'global', 'both')`
  - `ck_career_role_skills_requirement_level` enforcing `requirement_level IN ('core', 'required', 'preferred', 'optional')`
  - `ck_career_role_skills_target_proficiency` enforcing `target_proficiency BETWEEN 1 AND 5` (allows `NULL` per SQL three-valued logic)
  - `ck_career_role_skills_weight` enforcing `weight >= 0` (non-negative numeric constraint; allows `NULL`)
- **Indexes:**
  - `ix_career_role_skills_skill_id` on `(skill_id)` so reverse lookups ("which roles require skill X?") avoid full-table scans on the `(role_id, skill_id, job_market)` primary key

---

## 4. Domain Rules, Market Overrides & Proficiency Scale

### Job-Market Support & Override Behavior
- **Allowed Stored Values:** `india`, `global`, `both` (default: `both`).
- **Frontend Display Labels:** `India`, `Global`, `Both` (matching `user_profiles.job_market`).
- **Composite Key `(role_id, skill_id, job_market)` Override Model:**
  - A baseline skill requirement shared across markets is stored once with `job_market = 'both'`.
  - When regional hiring expectations differ, an additional row can be inserted for the same `(role_id, skill_id)` with `job_market = 'india'` or `job_market = 'global'` to override `requirement_level`, `target_proficiency`, or `weight`.
  - **Resolution Rule (Service Layer):**
    - When querying for a specific market (`india` or `global`), prefer the market-specific row (`job_market = <market>`) if present, otherwise fall back to the baseline row (`job_market = 'both'`).
    - When querying for `both`, include `both` and relevant market-specific rows according to the matching/ranking strategy without duplicating `(role_id, skill_id)` unexpectedly.

### Proficiency Scale (`1–5`)
`target_proficiency` uses a standardized `1–5` `SMALLINT` scale:
1. **1 — Awareness:** Basic conceptual familiarity
2. **2 — Beginner:** Guided usage on small tasks
3. **3 — Intermediate:** Independent day-to-day production usage
4. **4 — Advanced:** Deep mastery, debugging, and architectural judgment
5. **5 — Expert:** Strategic leadership, optimization, and mentoring

### Numeric & Cascade Integrity
- `weight` uses `NUMERIC(4,2)` (supports values `0.00` to `99.99`) with `CHECK (weight >= 0)` to prevent negative weights.
- Both foreign keys on `career_role_skills` enforce `ON DELETE CASCADE`: deleting a `career_roles` row or `skills` row automatically removes dependent mapping rows at the database level.

---

## 5. PostgreSQL 17, SQLAlchemy & Alembic Compatibility

- **PostgreSQL 17:** Uses built-in `gen_random_uuid()` for `UUID` defaults, `TIMESTAMPTZ` (`TIMESTAMP WITH TIME ZONE`) with `now()`, `SMALLINT`, `NUMERIC(4,2)`, `TEXT`, `BOOLEAN`, and `VARCHAR` + `CHECK` constraints (avoiding native `ENUM` `ALTER TYPE` migration complexity).
- **SQLAlchemy 2.x:** Models inherit from `app.database.Base` (`MetaData(naming_convention=NAMING_CONVENTION)` in `backend/app/database/base.py`), ensuring deterministic `pk_`, `uq_`, `ck_`, `fk_`, and `ix_` constraint names. `updated_at` is initialized via `server_default=func.now()` and maintained on ORM updates via SQLAlchemy `onupdate`.
- **Alembic:** Exporting `Skill`, `CareerRole`, and `CareerRoleSkill` from `backend/app/models/__init__.py` allows `backend/migrations/env.py` (`target_metadata = Base.metadata`) to discover all three tables automatically in future revisions chained from `763537fbdb5a`.

---

## 6. Future Integration (Out of Current Scope)

The following extensions are **not** part of the currently approved 3-table schema and will be designed and migrated in subsequent steps:

1. **`user_skills` (Future):**
   - Links `users(id)` and `skills(id)` (`ON DELETE CASCADE`) to capture each user's self-reported or assessed skills, proficiency (`1–5`), and years of experience (`NUMERIC(4,1)` with non-negative check).
2. **`user_target_roles` (Future):**
   - Links `users(id)` and `career_roles(id)` (`ON DELETE CASCADE`) to track each user's target roles, priority, market preference (`india`, `global`, `both`), and goal status.
3. **`pgvector` Semantic Embeddings (Future):**
   - PostgreSQL `vector` (`1.0.0`) is already enabled in the database. Once the embedding provider and fixed vector dimension (e.g., `768`, `1536`, or `3072`) are selected and the `pgvector` Python package is added to `backend/requirements.txt`, vector columns and similarity indexes will be added to `skills` (and future `knowledge_chunks`) via dedicated migrations.
4. **Market-Specific Role Metrics (Future, Optional):**
   - If regional salary bands or demand indicators are stored in-database later, they can be modeled in a dedicated `career_role_market_metrics` table keyed by `(role_id, job_market)`.
