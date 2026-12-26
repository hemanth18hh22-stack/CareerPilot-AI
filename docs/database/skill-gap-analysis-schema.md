# Skill Gap Analysis Database Design

This document defines the proposed relational database schema for the **Skill Gap Analysis** module (**`skill_gap_analyses`** and **`skill_gap_items`**) in **CareerPilot AI** (PostgreSQL 17).

---

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ skill_gap_analyses : "owns (ON DELETE CASCADE)"
    career_roles ||--o{ skill_gap_analyses : "evaluated against (ON DELETE CASCADE)"
    career_recommendations |o--o{ skill_gap_analyses : "triggers optionally (ON DELETE SET NULL)"
    skill_gap_analyses ||--o{ skill_gap_items : "contains (ON DELETE CASCADE)"
    skills ||--o{ skill_gap_items : "measured for (ON DELETE CASCADE)"

    users {
        uuid id PK
        varchar(254) email UK
        varchar(150) full_name
    }

    career_roles {
        uuid id PK
        varchar(120) slug UK
        varchar(150) title
        varchar(10) job_market
    }

    career_recommendations {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid run_id
        numeric(5_2) match_score
    }

    skill_gap_analyses {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid recommendation_id FK
        varchar(10) job_market
        varchar(20) status
        numeric(5_2) readiness_score
        text summary
        timestamptz analyzed_at
        timestamptz created_at
        timestamptz updated_at
    }

    skill_gap_items {
        uuid id PK
        uuid analysis_id FK
        uuid skill_id FK
        varchar(20) requirement_level
        smallint current_proficiency
        smallint required_proficiency
        smallint proficiency_gap
        varchar(20) gap_status
        varchar(20) severity
        smallint priority_rank
        timestamptz created_at
        timestamptz updated_at
    }

    skills {
        uuid id PK
        varchar(120) slug UK
        varchar(150) name UK
        varchar(80) category
    }
```

---

## 1. Purpose & Two-Table Architecture

The Skill Gap Analysis engine compares a user's current skills (`user_skills`) against the market-resolved skill requirements of a target role (`career_role_skills` for `career_roles`) and persists actionable, point-in-time results:

1. **`skill_gap_analyses` (Analysis Header):** Captures *who* (`user_id`), *which target role* (`role_id`), *optional recommendation origin* (`recommendation_id`), *market scope* (`job_market`), overall `readiness_score`, lifecycle `status`, narrative `summary`, and timestamps.
2. **`skill_gap_items` (Per-Skill Findings):** Captures each evaluated skill's `current_proficiency` (`0` when missing from `user_skills`, `1–5` when present), `required_proficiency` (`1–5`), computed `proficiency_gap`, `gap_status` (`missing`, `partial`, `met`), `severity`, and remediation `priority_rank`.

### Why Two Normalized Tables Instead of One Flat Table or JSON Blob
- **No Duplicated Header Data:** Separating `skill_gap_analyses` from `skill_gap_items` avoids repeating `user_id`, `role_id`, `recommendation_id`, `job_market`, `readiness_score`, `status`, and `summary` across every evaluated skill row.
- **No Redundant Catalog Copies:** Skill names, categories, and role titles are **not** duplicated here; queries join cleanly to `skills` and `career_roles`.
- **Direct SQL Queryability:** The future Learning Path Generator and RAG Coach can filter, sort, and join directly on `gap_status`, `severity`, and `priority_rank` without parsing JSON blobs.

---

## 2. `skill_gap_analyses` Table

### Columns

| Column | PostgreSQL Type | Nullability | Default | Constraints | Purpose |
| --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PRIMARY KEY` (`pk_skill_gap_analyses`) | Surrogate PK referenced by `skill_gap_items` and future Learning Paths |
| `user_id` | `UUID` | `NOT NULL` | — | `FOREIGN KEY -> users(id) ON DELETE CASCADE`, Indexed | User whose skills are being evaluated |
| `role_id` | `UUID` | `NOT NULL` | — | `FOREIGN KEY -> career_roles(id) ON DELETE CASCADE`, Indexed | Target career role being evaluated |
| `recommendation_id` | `UUID` | `NULL` | `NULL` | `FOREIGN KEY -> career_recommendations(id) ON DELETE SET NULL`, Indexed | Optional link to the `career_recommendations` entry that initiated this analysis |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))` | Market preference (`india`, `global`, `both`) used to resolve `career_role_skills` |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'pending'` | `CHECK (status IN ('pending', 'completed', 'failed', 'archived'))` | Analysis execution and lifecycle status |
| `readiness_score` | `NUMERIC(5,2)` | `NULL` | `NULL` | `CHECK (readiness_score BETWEEN 0 AND 100)` | Overall role readiness percentage (`0.00`–`100.00`); populated upon completion |
| `summary` | `TEXT` | `NULL` | `NULL` | — | Concise narrative overview of strengths and critical skill gaps |
| `analyzed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | UTC timestamp when the gap analysis finished computing |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | UTC timestamp when the analysis record was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated via ORM `onupdate` | — | UTC timestamp of the most recent status/summary update |

### Constraints & Indexes (`skill_gap_analyses`)
- **Primary Key:** `pk_skill_gap_analyses` on `(id)`
- **Foreign Keys:**
  - `fk_skill_gap_analyses_user_id_users`: `(user_id)` → `users(id) ON DELETE CASCADE`
  - `fk_skill_gap_analyses_role_id_career_roles`: `(role_id)` → `career_roles(id) ON DELETE CASCADE`
  - `fk_skill_gap_analyses_recommendation_id_career_recommendations`: `(recommendation_id)` → `career_recommendations(id) ON DELETE SET NULL`
    - *Rationale for `ON DELETE SET NULL`:* If an old recommendation record is deleted, the user's gap analysis remains valid via `(user_id, role_id)` rather than losing linked learning paths.
- **Check Constraints:**
  - `ck_skill_gap_analyses_job_market`: `job_market IN ('india', 'global', 'both')`
  - `ck_skill_gap_analyses_status`: `status IN ('pending', 'completed', 'failed', 'archived')`
  - `ck_skill_gap_analyses_readiness_score`: `readiness_score BETWEEN 0 AND 100` *(allows `NULL`)*
  - `ck_skill_gap_analyses_analyzed_at_consistency`: `status <> 'completed' OR analyzed_at IS NOT NULL` *(enforces that completed analyses record `analyzed_at`)*
- **Indexes:**
  - `ix_skill_gap_analyses_user_id` on `(user_id)`
  - `ix_skill_gap_analyses_role_id` on `(role_id)`
  - `ix_skill_gap_analyses_recommendation_id` on `(recommendation_id)`
  - `ix_skill_gap_analyses_user_role_market_status` on `(user_id, role_id, job_market, status)`
  - **Partial Unique Index (Duplicate Prevention):** `uq_skill_gap_analyses_active_user_role_market` on `(user_id, role_id, job_market)` `WHERE status IN ('pending', 'completed')`
    - Prevents concurrent or duplicate active analyses for the same `(user_id, role_id, job_market)` while allowing historical analyses to remain preserved once transitioned to `'archived'` or `'failed'`.

---

## 3. `skill_gap_items` Table

### Columns

| Column | PostgreSQL Type | Nullability | Default | Constraints | Purpose |
| --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PRIMARY KEY` (`pk_skill_gap_items`) | Surrogate PK allowing downstream `learning_path_items` to reference a specific skill gap |
| `analysis_id` | `UUID` | `NOT NULL` | — | `FOREIGN KEY -> skill_gap_analyses(id) ON DELETE CASCADE`, Indexed | Parent analysis run |
| `skill_id` | `UUID` | `NOT NULL` | — | `FOREIGN KEY -> skills(id) ON DELETE CASCADE`, Indexed | Evaluated skill from `skills` |
| `requirement_level` | `VARCHAR(20)` | `NOT NULL` | — | `CHECK (requirement_level IN ('core', 'required', 'preferred', 'optional'))` | Resolved requirement tier from `career_role_skills` at analysis time |
| `current_proficiency` | `SMALLINT` | `NOT NULL` | `0` | `CHECK (current_proficiency BETWEEN 0 AND 5)` | User proficiency snapshot (`0` = missing from `user_skills`; `1–5` = current level) |
| `required_proficiency` | `SMALLINT` | `NOT NULL` | — | `CHECK (required_proficiency BETWEEN 1 AND 5)` | Required target proficiency (`1–5`) resolved from `career_role_skills` |
| `proficiency_gap` | `SMALLINT` | `NOT NULL` | — | `CHECK (proficiency_gap BETWEEN 0 AND 5)` | Non-negative shortfall (`GREATEST(required_proficiency - current_proficiency, 0)`) |
| `gap_status` | `VARCHAR(20)` | `NOT NULL` | — | `CHECK (gap_status IN ('missing', 'partial', 'met'))` | Classification: `missing` (`current = 0`), `partial` (`0 < current < required`), or `met` (`gap = 0`) |
| `severity` | `VARCHAR(20)` | `NOT NULL` | — | `CHECK (severity IN ('critical', 'high', 'medium', 'low', 'none'))` | Impact level (`none` when `gap_status = 'met'`; `critical`–`low` for gaps) |
| `priority_rank` | `SMALLINT` | `NULL` | `NULL` | `CHECK (priority_rank >= 1)` | 1-based remediation order for actionable gaps (`NULL` when `gap_status = 'met'`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | UTC timestamp when the item was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated via ORM `onupdate` | — | UTC timestamp of the most recent update |

### Constraints & Indexes (`skill_gap_items`)
- **Primary Key:** `pk_skill_gap_items` on `(id)`
- **Foreign Keys:**
  - `fk_skill_gap_items_analysis_id_skill_gap_analyses`: `(analysis_id)` → `skill_gap_analyses(id) ON DELETE CASCADE`
  - `fk_skill_gap_items_skill_id_skills`: `(skill_id)` → `skills(id) ON DELETE CASCADE`
- **Unique Constraints (Duplicate Prevention):**
  - `uq_skill_gap_items_analysis_id_skill_id` on `(analysis_id, skill_id)` — ensures each skill appears at most once per analysis.
  - `uq_skill_gap_items_analysis_id_priority_rank` on `(analysis_id, priority_rank)` — ensures unambiguous remediation ordering among prioritized gaps while permitting multiple `NULL` ranks for `'met'` skills.
- **Check Constraints (Value & Cross-Column Consistency):**
  - `ck_skill_gap_items_requirement_level`: `requirement_level IN ('core', 'required', 'preferred', 'optional')`
  - `ck_skill_gap_items_current_proficiency`: `current_proficiency BETWEEN 0 AND 5`
  - `ck_skill_gap_items_required_proficiency`: `required_proficiency BETWEEN 1 AND 5`
  - `ck_skill_gap_items_proficiency_gap`: `proficiency_gap BETWEEN 0 AND 5`
  - `ck_skill_gap_items_gap_math`: `(current_proficiency >= required_proficiency AND proficiency_gap = 0) OR (current_proficiency < required_proficiency AND proficiency_gap = required_proficiency - current_proficiency)`
    - Mathematically prevents inconsistent `current_proficiency`, `required_proficiency`, and `proficiency_gap` triples.
  - `ck_skill_gap_items_gap_status`: `gap_status IN ('missing', 'partial', 'met')`
  - `ck_skill_gap_items_gap_status_consistency`: `(gap_status = 'missing' AND current_proficiency = 0 AND proficiency_gap > 0) OR (gap_status = 'partial' AND current_proficiency > 0 AND proficiency_gap > 0) OR (gap_status = 'met' AND proficiency_gap = 0)`
    - Prevents contradictory states (e.g., marking a skill `missing` when `current_proficiency > 0`, or `met` when `proficiency_gap > 0`).
  - `ck_skill_gap_items_severity`: `severity IN ('critical', 'high', 'medium', 'low', 'none')`
  - `ck_skill_gap_items_severity_consistency`: `(gap_status = 'met' AND severity = 'none') OR (gap_status IN ('missing', 'partial') AND severity <> 'none')`
  - `ck_skill_gap_items_priority_rank`: `priority_rank >= 1` *(allows `NULL`)*
  - `ck_skill_gap_items_priority_rank_consistency`: `gap_status <> 'met' OR priority_rank IS NULL` *(enforces that `met` skills have `NULL` `priority_rank`)*
- **Indexes:**
  - `ix_skill_gap_items_analysis_id` on `(analysis_id)`
  - `ix_skill_gap_items_skill_id` on `(skill_id)`
  - `ix_skill_gap_items_analysis_gap_priority` on `(analysis_id, gap_status, priority_rank)` — accelerates ordered remediation queries.

---

## 4. Relationship Cardinalities & Design Decisions

### Cardinalities
- `users (1) ──< (N) skill_gap_analyses` (`User.skill_gap_analyses` ↔ `SkillGapAnalysis.user`, `ON DELETE CASCADE`)
- `career_roles (1) ──< (N) skill_gap_analyses` (`CareerRole.skill_gap_analyses` ↔ `SkillGapAnalysis.role`, `ON DELETE CASCADE`)
- `career_recommendations (0..1) ──< (N) skill_gap_analyses` (`CareerRecommendation.skill_gap_analyses` ↔ `SkillGapAnalysis.recommendation`, `ON DELETE SET NULL`)
- `skill_gap_analyses (1) ──< (N) skill_gap_items` (`SkillGapAnalysis.items` ↔ `SkillGapItem.analysis`, `ON DELETE CASCADE`)
- `skills (1) ──< (N) skill_gap_items` (`Skill.gap_items` ↔ `SkillGapItem.skill`, `ON DELETE CASCADE`)

### Why `skill_gap_items` Does Not Use Foreign Keys to `user_skills` or `career_role_skills`
1. **Missing skills have no `user_skills` row:** A `FOREIGN KEY` to `user_skills` would be impossible whenever a required skill is completely missing from the user's profile (`current_proficiency = 0`).
2. **Point-in-time snapshot integrity:** `user_skills` changes as users learn, and `career_role_skills` taxonomy weights/requirements can evolve. Storing `current_proficiency`, `required_proficiency`, and `requirement_level` as validated snapshots on `skill_gap_items` preserves historical accuracy while keeping `skill_id` normalized against `skills.id`.

### Compatibility With Downstream Modules & Infrastructure
- **Learning Path Generator:** Queries `skill_gap_items` (`WHERE analysis_id = :id AND gap_status IN ('missing', 'partial') ORDER BY priority_rank`) and can store a `skill_gap_analysis_id` or `skill_gap_item_id` FK directly.
- **RAG Coach:** Reads `skill_gap_analyses.readiness_score` + `summary` and joins `skill_gap_items` with `skills` and `career_roles` to deliver grounded coaching explanations and longitudinal progress comparisons (`archived` vs `completed`).
- **PostgreSQL 17 / SQLAlchemy / Alembic:** Uses native `UUID` (`gen_random_uuid()`), `SMALLINT`, `NUMERIC(5,2)`, `TEXT`, `TIMESTAMPTZ` (`now()`), `Base` `NAMING_CONVENTION`, PostgreSQL partial unique index (`postgresql_where`), and chains cleanly from Alembic head `04fad97a9972`.

---

## 5. Consistency & Deletion Limitations

### Recommendation Alignment (ORM-Level Only — Not Database-Enforced)
- `skill_gap_analyses.recommendation_id` references `career_recommendations(id)` via a single-column foreign key (`ON DELETE SET NULL`).
- SQLAlchemy's `Session` `before_flush` listener (`_validate_skill_gap_recommendation_alignment`) verifies during ORM unit-of-work flushes (covering `INSERT`, `UPDATE`, relationship changes, FK changes, pending related objects, and ownership updates on linked `CareerRecommendation` instances) that `recommendation.user_id == analysis.user_id` and `recommendation.role_id == analysis.role_id`.
- **Important Limitation:** This check runs **only inside SQLAlchemy ORM flushes** and does **not** provide database-level enforcement. Bulk Core statements (`session.execute(insert(...))` / `session.execute(update(...))`) and direct SQL outside the ORM bypass `before_flush`. True database-level enforcement would require adding a composite unique constraint `(id, user_id, role_id)` on `career_recommendations` with a composite foreign key (or a PostgreSQL trigger) in a future migration if non-ORM writes are introduced.

### Cascading Deletion & Historical Data Caveats
- Hard-deleting a `users`, `career_roles`, or `skills` record cascades (`ON DELETE CASCADE`) to `skill_gap_analyses` and/or `skill_gap_items`, permanently removing historical gap snapshots referencing that entity. In normal application workflows, prefer soft-lifecycle deactivation (`users.account_status = 'inactive'`, `career_roles.is_active = false`, `skills.is_active = false`, and `skill_gap_analyses.status = 'archived'`) to preserve longitudinal history.
- Deleting a `career_recommendations` row triggers `ON DELETE SET NULL` on `skill_gap_analyses.recommendation_id`, preserving the gap analysis and its items while severing the historical recommendation link.
