# Career Recommendations Database Design

This document defines the approved relational database schema for **`career_recommendations`** in **CareerPilot AI** (PostgreSQL 17), storing ranked career role recommendations, match sub-scores, market scoping, explanations, lifecycle status, and multi-run history for each user.

---

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ career_recommendations : "receives (ON DELETE CASCADE)"
    career_roles ||--o{ career_recommendations : "recommended as (ON DELETE CASCADE)"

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
        numeric(5_2) skill_match_score
        numeric(5_2) experience_match_score
        smallint rank
        varchar(20) status
        varchar(10) job_market
        text explanation
        timestamptz generated_at
        timestamptz created_at
        timestamptz updated_at
    }
```

---

## 1. Table Purpose & Architecture

`career_recommendations` persists the ranked outputs produced by the Career Recommender service for a user against the `career_roles` catalog. Each recommendation row records:
- Overall and component match scores (`match_score`, `skill_match_score`, optional `experience_match_score`)
- Ordinal `rank` and `job_market` scope (`india`, `global`, `both`)
- Human-readable `explanation` text
- Lifecycle `status` (`active`, `saved`, `dismissed`, `archived`)
- Batch identity (`run_id`) and `generated_at` timestamp so multiple recommendation runs can be preserved over time without overwriting prior history.

---

## 2. `career_recommendations` Table Definition

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | `PRIMARY KEY` | Unique surrogate identifier for the recommendation record |
| `user_id` | `UUID` | `NOT NULL` | — | `FOREIGN KEY -> users(id) ON DELETE CASCADE`, Indexed | User receiving the recommendation |
| `role_id` | `UUID` | `NOT NULL` | — | `FOREIGN KEY -> career_roles(id) ON DELETE CASCADE`, Indexed | Recommended role from `career_roles` |
| `run_id` | `UUID` | `NOT NULL` | **None** *(explicitly supplied by recommender)* | Indexed, Unique per `(user_id, run_id, role_id)` and `(user_id, run_id, rank)` | Shared UUID identifying all recommendations generated in the same recommender run |
| `match_score` | `NUMERIC(5,2)` | `NOT NULL` | — | `CHECK (match_score BETWEEN 0 AND 100)` | Overall composite match score (`0.00`–`100.00`) |
| `skill_match_score` | `NUMERIC(5,2)` | `NOT NULL` | — | `CHECK (skill_match_score BETWEEN 0 AND 100)` | Skill alignment percentage sub-score (`0.00`–`100.00`) |
| `experience_match_score` | `NUMERIC(5,2)` | `NULL` | `NULL` | `CHECK (experience_match_score BETWEEN 0 AND 100)` | Optional experience alignment sub-score (`0.00`–`100.00`); nullable when profile experience metadata is absent |
| `rank` | `SMALLINT` | `NOT NULL` | — | `CHECK (rank >= 1)` | 1-based ordinal rank within the recommendation run |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'active'` | `CHECK (status IN ('active', 'saved', 'dismissed', 'archived'))` | Recommendation lifecycle/user-action state |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))` | Job-market preference scope (`India`, `Global`, or `Both`) |
| `explanation` | `TEXT` | `NULL` | `NULL` | — | Grounded rationale explaining why the role was recommended |
| `generated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | UTC timestamp when the recommendation run generated this result |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | UTC timestamp when the row was inserted |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated on ORM modification | — | UTC timestamp of the most recent status or explanation update |

---

## 3. Constraints, Indexes & Relationships

### Primary Key
- `pk_career_recommendations` on `(id)`

### Foreign Keys & Cascade Deletion Behavior
- `fk_career_recommendations_user_id_users` on `(user_id)` referencing `users(id)` with `ON DELETE CASCADE`
- `fk_career_recommendations_role_id_career_roles` on `(role_id)` referencing `career_roles(id)` with `ON DELETE CASCADE`
- Deleting a `users` row or a `career_roles` row automatically removes all dependent `career_recommendations` rows at the PostgreSQL level.

### Unique Constraints
- `uq_career_recommendations_user_id_run_id_role_id` on `(user_id, run_id, role_id)`
  - Prevents recommending the same role twice within a single run while allowing that role to appear again in future runs.
- `uq_career_recommendations_user_id_run_id_rank` on `(user_id, run_id, rank)`
  - Ensures deterministic, collision-free ranking (`1, 2, 3, ...`) within each run.

### Check Constraints
- `ck_career_recommendations_match_score`: `match_score BETWEEN 0 AND 100`
- `ck_career_recommendations_skill_match_score`: `skill_match_score BETWEEN 0 AND 100`
- `ck_career_recommendations_experience_match_score`: `experience_match_score BETWEEN 0 AND 100` *(allows `NULL` per SQL three-valued logic)*
- `ck_career_recommendations_rank`: `rank >= 1`
- `ck_career_recommendations_status`: `status IN ('active', 'saved', 'dismissed', 'archived')`
- `ck_career_recommendations_job_market`: `job_market IN ('india', 'global', 'both')`

### Indexes
- `ix_career_recommendations_user_id` on `(user_id)` — fast lookup of all recommendations for a user
- `ix_career_recommendations_role_id` on `(role_id)` — reverse lookup by career role
- `ix_career_recommendations_run_id` on `(run_id)` — batch lookup for all rows in a specific recommendation run
- `ix_career_recommendations_user_status_rank` on `(user_id, status, rank)` — accelerates querying a user's active or saved recommendations ordered by rank

### SQLAlchemy ORM Relationships
- `User.recommendations` (`1:N`, `cascade="all, delete-orphan"`, `passive_deletes=True`) ↔ `CareerRecommendation.user`
- `CareerRole.recommendations` (`1:N`, `cascade="all, delete-orphan"`, `passive_deletes=True`) ↔ `CareerRecommendation.role`

---

## 4. `run_id` Generation Strategy & Multi-Run History

### Explicit Application-Level `run_id` Generation (No Database Default)
- `run_id` is `UUID NOT NULL` **without** a database `server_default` (and without a per-row ORM `default`).
- **Why no default:** If `run_id` had `gen_random_uuid()` at the database or ORM column level, omitting `run_id` on insert would silently generate a *different* UUID for each row in the same batch, breaking per-run grouping and bypassing `(user_id, run_id, role_id)` / `(user_id, run_id, rank)` uniqueness.
- **Recommender Responsibility:** At the start of each recommendation execution for a user, the Career Recommender service generates **one** shared `uuid.uuid4()` (`run_id`) and explicitly assigns that same `run_id` (along with a shared `generated_at` UTC timestamp) to every `CareerRecommendation` created in that batch.

### Multiple Recommendation Runs Over Time
- Each run writes a distinct `run_id` batch, preserving full historical score, rank, and explanation snapshots as the user's skills or market preference evolve.
- When a new run completes for a user, previously `active` recommendations for that user can be transitioned to `archived` while preserving `saved` (and optionally `dismissed`) user decisions.
- If run-level metadata (e.g., recommender version, prompt/model metadata, or trigger source) is needed later, a parent `recommendation_runs` table can be introduced and linked directly via `run_id`.

---

## 5. Recommendation Lifecycle

| Status | Meaning | Transition Behavior |
| --- | --- | --- |
| `active` *(default)* | Current recommendation surfaced to the user | Can transition to `saved`, `dismissed`, or `archived` |
| `saved` | Shortlisted/bookmarked by the user for exploration or learning path generation | Retained across new recommendation runs unless explicitly archived/removed by user |
| `dismissed` | Explicitly rejected/hidden by the user | Hidden from primary recommendation feeds |
| `archived` | Superseded historical recommendation from a prior run | Kept for auditability, longitudinal progress tracking, and explanation history |

### Job-Market Preference Support
- `job_market` uses `VARCHAR(10)` (`india`, `global`, `both`; default `both`, matching UI labels `India`, `Global`, `Both`) with `CHECK` constraint validation rather than a native PostgreSQL `ENUM`, consistent with `user_profiles`, `career_roles`, and `career_role_skills`.

---

## 6. Compatibility With Downstream Modules & PostgreSQL 17

- **Career Recommender:** Persists ranked multi-factor match outputs per `run_id` and `job_market`.
- **Skill Gap Engine:** Joins `career_recommendations.role_id` and `career_recommendations.job_market` with `career_role_skills` and `user_skills` (on `user_id`) to compute exact missing or below-target skills.
- **Learning Path Generator:** Can reference `career_recommendations.id` (`UUID` PK) or filter on `status IN ('active', 'saved')` to build personalized upskilling roadmaps.
- **RAG Coach:** Reads `career_recommendations` (`match_score`, `skill_match_score`, `experience_match_score`, `explanation`, `rank`, `status`, `job_market`) as structured context for coaching responses.
- **PostgreSQL 17 / SQLAlchemy / Alembic:** Uses native `UUID`, `NUMERIC(5,2)`, `SMALLINT`, `TEXT`, `TIMESTAMPTZ` (`now()`), `Base` `NAMING_CONVENTION`, and `app/models/__init__.py` registration for future Alembic revisions chained from `90685ef1b138`.
