# Learning Path Generator Database Schema

This document defines the approved design for the **Learning Path Generator** database module (`learning_paths` and `learning_path_items`) in **CareerPilot AI**, aligned with PostgreSQL 17, SQLAlchemy 2.x, and Alembic conventions established in prior modules.

---

## 1. Schema Overview

The Learning Path Generator translates a user's target career role, job-market preference, and identified skill gaps into an actionable, ordered, and trackable roadmap:

- **`learning_paths`**: Stores one personalized learning roadmap targeting a specific `career_role` and `job_market` for a `user`, optionally anchored to the originating `career_recommendation` and `skill_gap_analysis`. Tracks overall status, difficulty level, rolled-up estimated hours, progress percentage, and lifecycle timestamps.
- **`learning_path_items`**: Stores the ordered, prioritized learning modules or milestones inside a `learning_path`. Each item targets one `skill` (optionally linked to a specific `skill_gap_item`), defines a skill-specific learning objective, estimated hours, difficulty level, structured learning resources, sequence order, priority rank, and item-level progress/status.

### Integration with Existing Modules

| Existing Module | Integration Point | Purpose |
|---|---|---|
| **Users & Profiles** (`users`, `user_profiles`) | `learning_paths.user_id -> users.id` | Ties roadmaps to a user account; pacing uses `user_profiles.weekly_hours`, `learning_budget`, `budget_currency`, and `learning_style` at generation time without duplicating profile fields. |
| **Skills & Career Roles** (`skills`, `career_roles`, `career_role_skills`) | `learning_paths.role_id -> career_roles.id`, `learning_path_items.skill_id -> skills.id` | Grounds each path in a canonical target role and each item in a canonical taxonomy skill with `india` / `global` / `both` market awareness. |
| **User Skills** (`user_skills`) | Indirect via `skill_gap_items` / service layer | Completed items can trigger service-layer updates or reassessment prompts in `user_skills` without duplicating user proficiency state here. |
| **Career Recommendations** (`career_recommendations`) | `learning_paths.recommendation_id -> career_recommendations.id` | Preserves traceability from a recommended role run (`run_id`) to the learning path created from it. |
| **Skill Gap Analysis** (`skill_gap_analyses`, `skill_gap_items`) | `learning_paths.skill_gap_analysis_id -> skill_gap_analyses.id`, `learning_path_items.skill_gap_item_id -> skill_gap_items.id` | Anchors a learning path and its items to the analyzed readiness baseline and prioritized skill gaps (`priority_rank`, `proficiency_gap`). |

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ learning_paths : "owns"
    career_roles ||--o{ learning_paths : "targeted_by"
    career_recommendations |o--o{ learning_paths : "inspires"
    skill_gap_analyses |o--o{ learning_paths : "informs"
    learning_paths ||--o{ learning_path_items : "contains"
    skills ||--o{ learning_path_items : "addressed_by"
    skill_gap_items |o--o{ learning_path_items : "remediates"

    users {
        uuid id PK
        varchar email UK
        varchar full_name
        varchar account_status
    }

    career_roles {
        uuid id PK
        varchar slug UK
        varchar title
        varchar job_market
    }

    career_recommendations {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid run_id
        varchar job_market
        varchar status
    }

    skill_gap_analyses {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid recommendation_id FK
        varchar job_market
        varchar status
        numeric readiness_score
    }

    skill_gap_items {
        uuid id PK
        uuid analysis_id FK
        uuid skill_id FK
        smallint proficiency_gap
        varchar gap_status
        varchar severity
        smallint priority_rank
    }

    skills {
        uuid id PK
        varchar slug UK
        varchar name
        varchar category
    }

    learning_paths {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid recommendation_id FK
        uuid skill_gap_analysis_id FK
        varchar title
        text summary
        varchar job_market
        varchar difficulty_level
        varchar status
        numeric progress_percentage
        numeric total_estimated_hours
        timestamptz started_at
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    learning_path_items {
        uuid id PK
        uuid learning_path_id FK
        uuid skill_id FK
        uuid skill_gap_item_id FK
        varchar title
        text learning_objective
        smallint sequence_order
        smallint priority_rank
        numeric estimated_hours
        varchar difficulty_level
        jsonb resources
        varchar status
        numeric progress_percentage
        timestamptz started_at
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }
```

### Cardinality Summary

- `users (1)` -> `learning_paths (0..N)`: One user can own many historical/archived learning paths, and at most one non-archived path per `(user_id, role_id, job_market)`.
- `career_roles (1)` -> `learning_paths (0..N)`: A target role can be targeted by many learning paths across users and markets.
- `career_recommendations (0..1)` -> `learning_paths (0..N)`: A learning path may optionally reference the `career_recommendations` record that triggered it (`NULL` for manual/direct target-role paths or when the recommendation is deleted).
- `skill_gap_analyses (0..1)` -> `learning_paths (0..N)`: A learning path may optionally reference the `skill_gap_analyses` record that seeded it (`NULL` if generated directly or if the source analysis is deleted).
- `learning_paths (1)` -> `learning_path_items (0..N)`: A learning path owns its ordered learning items (`ON DELETE CASCADE`).
- `skills (1)` -> `learning_path_items (0..N)`: Each learning item focuses on one taxonomy skill; multiple ordered milestones within the same path may target the same skill (e.g., foundations followed by an applied project).
- `skill_gap_items (0..1)` -> `learning_path_items (0..N)`: An item may optionally reference the `skill_gap_items` row it remediates (`NULL` for enrichment items or when the gap analysis is deleted).

---

## 3. Enum and Controlled Value Definitions

Consistent with existing modules (`users`, `career_roles`, `career_recommendations`, `skill_gap_analyses`), constrained string values use `VARCHAR(n)` columns with PostgreSQL `CHECK` constraints (and Python `StrEnum` classes in SQLAlchemy) rather than native PostgreSQL `ENUM` types, keeping future schema migrations non-blocking.

| Enum / Column | Allowed Stored Values | Default | Purpose |
|---|---|---|---|
| `JobMarket` (`job_market`) | `'india'`, `'global'`, `'both'` | `'both'` | Reuses the project-wide `JobMarket` enum. Selects market-aligned pacing, resources, and skill emphasis (UI labels: `India`, `Global`, `Both`). |
| `LearningPathStatus` (`learning_paths.status`) | `'draft'`, `'active'`, `'paused'`, `'completed'`, `'archived'` | `'active'` | Lifecycle state of the overall roadmap. Only `'draft'`, `'active'`, and `'paused'` occupy the active-path partial unique slot. |
| `LearningItemStatus` (`learning_path_items.status`) | `'not_started'`, `'in_progress'`, `'completed'`, `'skipped'` | `'not_started'` | Per-item execution state for progress tracking (`'skipped'` lets learners bypass an already-familiar topic without blocking completion). |
| `DifficultyLevel` (`difficulty_level`) | `'beginner'`, `'intermediate'`, `'advanced'` | `'intermediate'` | Complexity tier for both `learning_paths` and `learning_path_items`. |

---

## 4. Detailed Table Definitions

### 4.1 `learning_paths`

Stores personalized learning roadmaps per user, target career role, and job-market preference.

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_learning_paths`). |
| `user_id` | `UUID` | `NOT NULL` | — | FK -> `users.id` (`ON DELETE CASCADE`, `fk_learning_paths_user_id_users`). |
| `role_id` | `UUID` | `NOT NULL` | — | FK -> `career_roles.id` (`ON DELETE CASCADE`, `fk_learning_paths_role_id_career_roles`). |
| `recommendation_id` | `UUID` | `NULL` | `NULL` | FK -> `career_recommendations.id` (`ON DELETE SET NULL`, `fk_learning_paths_recommendation_id_career_recommendations`). |
| `skill_gap_analysis_id` | `UUID` | `NULL` | `NULL` | FK -> `skill_gap_analyses.id` (`ON DELETE SET NULL`, `fk_learning_paths_skill_gap_analysis_id_skill_gap_analyses`). |
| `title` | `VARCHAR(200)` | `NOT NULL` | — | Human-readable roadmap title (e.g., `"Backend Engineer (India) Learning Roadmap"`). |
| `summary` | `TEXT` | `NULL` | `NULL` | Narrative overview, pacing assumptions, or rationale generated for the learner. |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))`. |
| `difficulty_level` | `VARCHAR(20)` | `NOT NULL` | `'intermediate'` | `CHECK (difficulty_level IN ('beginner', 'intermediate', 'advanced'))`. |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'active'` | `CHECK (status IN ('draft', 'active', 'paused', 'completed', 'archived'))`. |
| `progress_percentage` | `NUMERIC(5,2)` | `NOT NULL` | `0.00` | `CHECK (progress_percentage >= 0 AND progress_percentage <= 100)`. Application-maintained rollup of item progress. |
| `total_estimated_hours` | `NUMERIC(6,1)` | `NOT NULL` | `0.0` | `CHECK (total_estimated_hours >= 0)`. Application-maintained sum of non-skipped item `estimated_hours`. |
| `started_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Timestamp when the learner first activates or begins work on the path. |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Required when `status = 'completed'`; must be `>= started_at` if `started_at` is set. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Record creation timestamp (UTC). |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Last modification timestamp (UTC); maintained via SQLAlchemy `onupdate=utc_now`. |

#### `learning_paths` Constraints and Indexes

Following `Base.metadata.naming_convention` (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`):

| Name | Type | Definition | Purpose |
|---|---|---|---|
| `pk_learning_paths` | Primary Key | `(id)` | Surrogate UUID primary key. |
| `fk_learning_paths_user_id_users` | Foreign Key | `user_id -> users.id ON DELETE CASCADE` | Removes user-owned paths when a user is deleted. |
| `fk_learning_paths_role_id_career_roles` | Foreign Key | `role_id -> career_roles.id ON DELETE CASCADE` | Removes paths targeting a deleted role. |
| `fk_learning_paths_recommendation_id_career_recommendations` | Foreign Key | `recommendation_id -> career_recommendations.id ON DELETE SET NULL` | Preserves the user's active/completed path if an old recommendation run is purged. |
| `fk_learning_paths_skill_gap_analysis_id_skill_gap_analyses` | Foreign Key | `skill_gap_analysis_id -> skill_gap_analyses.id ON DELETE SET NULL` | Preserves the user's learning path and progress if a historical gap analysis is purged or archived/deleted. |
| `ck_learning_paths_job_market_valid` | Check | `job_market IN ('india', 'global', 'both')` | Enforces supported job-market values. |
| `ck_learning_paths_difficulty_level_valid` | Check | `difficulty_level IN ('beginner', 'intermediate', 'advanced')` | Enforces valid overall difficulty tier. |
| `ck_learning_paths_status_valid` | Check | `status IN ('draft', 'active', 'paused', 'completed', 'archived')` | Enforces valid lifecycle statuses. |
| `ck_learning_paths_progress_percentage_range` | Check | `progress_percentage >= 0 AND progress_percentage <= 100` | Enforces valid percentage bounds. |
| `ck_learning_paths_total_estimated_hours_non_negative` | Check | `total_estimated_hours >= 0` | Prevents negative total duration. |
| `ck_learning_paths_completed_at_consistency` | Check | `(status <> 'completed' AND completed_at IS NULL) OR (status = 'completed' AND completed_at IS NOT NULL)` | Ensures `completed_at` is present if and only if `status = 'completed'`. |
| `ck_learning_paths_timestamp_order` | Check | `completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at` | Prevents completion timestamps before start timestamps. |
| `uq_learning_paths_active_user_role_market` | Partial Unique Index | `UNIQUE (user_id, role_id, job_market) WHERE status IN ('draft', 'active', 'paused')` | Allows at most one open/in-flight learning path per user, role, and market while permitting unlimited `'completed'` and `'archived'` history. |
| `ix_learning_paths_user_id_status` | B-Tree Index | `(user_id, status)` | Fast dashboard lookup for a user's active/paused/completed paths. |
| `ix_learning_paths_role_id` | B-Tree Index | `(role_id)` | Supports role-based lookups and cascade deletes. |
| `ix_learning_paths_recommendation_id` | B-Tree Index | `(recommendation_id)` | Lookup from recommendation run to generated learning paths. |
| `ix_learning_paths_skill_gap_analysis_id` | B-Tree Index | `(skill_gap_analysis_id)` | Lookup from skill gap analysis to generated learning paths. |

---

### 4.2 `learning_path_items`

Stores ordered, prioritized learning steps inside a `learning_path`, including skill-specific objectives, estimated learning duration, difficulty, resources, and progress tracking.

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_learning_path_items`). |
| `learning_path_id` | `UUID` | `NOT NULL` | — | FK -> `learning_paths.id` (`ON DELETE CASCADE`, `fk_learning_path_items_learning_path_id_learning_paths`). |
| `skill_id` | `UUID` | `NOT NULL` | — | FK -> `skills.id` (`ON DELETE CASCADE`, `fk_learning_path_items_skill_id_skills`). |
| `skill_gap_item_id` | `UUID` | `NULL` | `NULL` | FK -> `skill_gap_items.id` (`ON DELETE SET NULL`, `fk_learning_path_items_skill_gap_item_id_skill_gap_items`). |
| `title` | `VARCHAR(200)` | `NOT NULL` | — | Concise title of the learning step/module (e.g., `"FastAPI Dependency Injection & Async Patterns"`). |
| `learning_objective` | `TEXT` | `NOT NULL` | — | Skill-specific, measurable learning outcome for this step. |
| `sequence_order` | `SMALLINT` | `NOT NULL` | — | `CHECK (sequence_order >= 1)`. Curriculum/execution order inside the path (1 = first step). |
| `priority_rank` | `SMALLINT` | `NOT NULL` | — | `CHECK (priority_rank >= 1)`. Gap/impact priority rank (1 = highest urgency, aligned with `skill_gap_items.priority_rank` where applicable). |
| `estimated_hours` | `NUMERIC(5,1)` | `NOT NULL` | — | `CHECK (estimated_hours > 0)`. Expected study/practice hours for this step (up to 9999.9). |
| `difficulty_level` | `VARCHAR(20)` | `NOT NULL` | `'intermediate'` | `CHECK (difficulty_level IN ('beginner', 'intermediate', 'advanced'))`. |
| `resources` | `JSONB` | `NOT NULL` | `'[]'::jsonb` | Structured array of curated/recommended learning resources (title, URL, format, provider, cost tier, market note). Validated at application layer. |
| `status` | `VARCHAR(20)` | `NOT NULL` | `'not_started'` | `CHECK (status IN ('not_started', 'in_progress', 'completed', 'skipped'))`. |
| `progress_percentage` | `NUMERIC(5,2)` | `NOT NULL` | `0.00` | `CHECK (progress_percentage >= 0 AND progress_percentage <= 100)`. |
| `started_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Timestamp when the learner started this item. |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Required when `status = 'completed'`; `NULL` otherwise. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Record creation timestamp (UTC). |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Last modification timestamp (UTC); maintained via SQLAlchemy `onupdate=utc_now`. |

#### `learning_path_items` Constraints and Indexes

| Name | Type | Definition | Purpose |
|---|---|---|---|
| `pk_learning_path_items` | Primary Key | `(id)` | Surrogate UUID primary key. |
| `fk_learning_path_items_learning_path_id_learning_paths` | Foreign Key | `learning_path_id -> learning_paths.id ON DELETE CASCADE` | Deletes child items when their parent learning path is deleted. |
| `fk_learning_path_items_skill_id_skills` | Foreign Key | `skill_id -> skills.id ON DELETE CASCADE` | Removes items referencing a deleted taxonomy skill. |
| `fk_learning_path_items_skill_gap_item_id_skill_gap_items` | Foreign Key | `skill_gap_item_id -> skill_gap_items.id ON DELETE SET NULL` | Preserves learner item progress if the source `skill_gap_items` row is deleted. |
| `uq_learning_path_items_path_sequence` | Unique Constraint | `(learning_path_id, sequence_order)` | Guarantees deterministic curriculum ordering with no duplicate step numbers in a path. |
| `uq_learning_path_items_path_priority` | Unique Constraint | `(learning_path_id, priority_rank)` | Guarantees unambiguous priority ranking among items in a path. |
| `ck_learning_path_items_sequence_order_positive` | Check | `sequence_order >= 1` | Ensures 1-based sequence ordering. |
| `ck_learning_path_items_priority_rank_positive` | Check | `priority_rank >= 1` | Ensures 1-based priority ranking. |
| `ck_learning_path_items_estimated_hours_positive` | Check | `estimated_hours > 0` | Prevents zero-hour or negative-duration items. |
| `ck_learning_path_items_difficulty_level_valid` | Check | `difficulty_level IN ('beginner', 'intermediate', 'advanced')` | Enforces valid item difficulty tier. |
| `ck_learning_path_items_status_valid` | Check | `status IN ('not_started', 'in_progress', 'completed', 'skipped')` | Enforces valid item statuses. |
| `ck_learning_path_items_progress_percentage_range` | Check | `progress_percentage >= 0 AND progress_percentage <= 100` | Enforces valid percentage bounds. |
| `ck_learning_path_items_resources_is_array` | Check | `jsonb_typeof(resources) = 'array'` | Ensures `resources` is always a JSON array at the database level. |
| `ck_learning_path_items_status_progress_consistency` | Check | `(status = 'not_started' AND progress_percentage = 0) OR (status = 'in_progress' AND progress_percentage >= 0 AND progress_percentage < 100) OR (status = 'completed' AND progress_percentage = 100) OR (status = 'skipped' AND progress_percentage = 0)` | Keeps `status` and `progress_percentage` consistent inside every row. |
| `ck_learning_path_items_completed_at_consistency` | Check | `(status <> 'completed' AND completed_at IS NULL) OR (status = 'completed' AND completed_at IS NOT NULL)` | Ensures `completed_at` is set if and only if `status = 'completed'`. |
| `ck_learning_path_items_timestamp_order` | Check | `completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at` | Prevents completion timestamps earlier than start timestamps. |
| `ix_learning_path_items_learning_path_id` | B-Tree Index | `(learning_path_id)` | Fast retrieval of all steps for a learning path. |
| `ix_learning_path_items_skill_id` | B-Tree Index | `(skill_id)` | Fast lookup of items teaching a given skill. |
| `ix_learning_path_items_skill_gap_item_id` | B-Tree Index | `(skill_gap_item_id)` | Lookup from gap item to remediation steps. |

---

## 5. Data Integrity Rules: Database-Level vs Application-Level

Consistent with `skill-gap-analysis-schema.md`, this schema explicitly distinguishes between invariants enforced by PostgreSQL and invariants enforced by the ORM/application layer.

### 5.1 Database-Level Constraints (Enforced for All Writes)

1. **Referential Integrity & Cascades**: Every FK is indexed and enforces `ON DELETE CASCADE` (for owning parents) or `ON DELETE SET NULL` (for historical provenance links).
2. **Domain & Range Checks**: `job_market`, `difficulty_level`, `status`, `sequence_order >= 1`, `priority_rank >= 1`, `estimated_hours > 0`, `total_estimated_hours >= 0`, and `progress_percentage` in `[0, 100]`.
3. **Single-Row State Consistency**:
   - `completed_at` is `NOT NULL` iff `status = 'completed'`.
   - `completed_at >= started_at` when both are present.
   - `learning_path_items.progress_percentage` matches `status` (`not_started -> 0`, `in_progress -> [0, 100)`, `completed -> 100`, `skipped -> 0`).
   - `resources` is always a JSONB array (`jsonb_typeof(resources) = 'array'`).
4. **Intra-Table Uniqueness**:
   - Partial unique index `uq_learning_paths_active_user_role_market` prevents duplicate open paths (`draft`, `active`, `paused`) for the same `(user_id, role_id, job_market)`.
   - `uq_learning_path_items_path_sequence` and `uq_learning_path_items_path_priority` prevent duplicate ordering or priority numbers within the same path.

### 5.2 Application & ORM-Level Validation (Not Enforced by DB Constraints)

Because PostgreSQL `CHECK` constraints cannot span multiple tables and aggregated parent columns depend on child rows, the following rules must be enforced in the SQLAlchemy ORM (`before_flush` hooks, mirroring `SkillGapAnalysis`) and/or FastAPI service layer:

1. **Cross-Table Provenance Alignment (`learning_paths`)**:
   - If `recommendation_id` is set, `recommendation.user_id == learning_path.user_id` and `recommendation.role_id == learning_path.role_id`.
   - If `skill_gap_analysis_id` is set, `skill_gap_analysis.user_id == learning_path.user_id` and `skill_gap_analysis.role_id == learning_path.role_id` (and `skill_gap_analysis.job_market == learning_path.job_market`).
   - If both `recommendation_id` and `skill_gap_analysis_id` are set and the gap analysis itself links to a recommendation, warn or verify alignment unless the user intentionally regenerated a gap analysis from a newer recommendation.
2. **Cross-Table Provenance Alignment (`learning_path_items`)**:
   - If `skill_gap_item_id` is set:
     - `skill_gap_item.skill_id == item.skill_id`.
     - If the parent `learning_path.skill_gap_analysis_id` is set, `skill_gap_item.analysis_id == learning_path.skill_gap_analysis_id`.
3. **Parent Rollup Synchronization**:
   - `learning_paths.total_estimated_hours` = sum of `estimated_hours` across child `learning_path_items` where `status <> 'skipped'`.
   - `learning_paths.progress_percentage` = weighted progress across non-skipped child items (e.g., weighted by `estimated_hours` or equal-weighted per service contract; `0.00` when no active items exist).
   - Transitioning all non-skipped items to `'completed'` allows the service layer to mark the parent `learning_path` as `'completed'` and set `completed_at`.
4. **Resource Item JSON Schema (`learning_path_items.resources`)**:
   - Validate each JSON object in `resources` with Pydantic before persistence:
     ```json
     {
       "title": "FastAPI Official Tutorial - Concurrency and Async",
       "url": "https://fastapi.tiangolo.com/async/",
       "resource_type": "documentation",
       "provider": "Tiangolo / FastAPI Docs",
       "cost_type": "free",
       "estimated_hours": 3.0,
       "market_relevance": "both"
     }
     ```
5. **ORM Validation Limitation**:
   - As documented in `skill-gap-analysis-schema.md`, SQLAlchemy `before_flush` listeners only run for ORM session flushes. Bulk `UPDATE`/`DELETE` statements (`session.execute(update(...))`) and raw SQL bypass ORM listeners, so service-layer helpers must route mutations through validated service/ORM methods.

---

## 6. Deletion and Historical Retention Policies

| Parent Deleted | Foreign Key Policy | Rationale & Historical Retention Impact |
|---|---|---|
| `users` deleted | `learning_paths.user_id` -> `ON DELETE CASCADE` | User-owned roadmaps and progress are personal data and are removed with the account (which cascades to `learning_path_items`). |
| `career_roles` deleted | `learning_paths.role_id` -> `ON DELETE CASCADE` | Soft-deactivation via `career_roles.is_active = false` is preferred in production so historical user learning paths remain intact; hard deletion cascades. |
| `career_recommendations` deleted | `learning_paths.recommendation_id` -> `ON DELETE SET NULL` | Retains the learner's active/completed roadmap and progress even if old recommendation runs are pruned. |
| `skill_gap_analyses` deleted | `learning_paths.skill_gap_analysis_id` -> `ON DELETE SET NULL` | Retains the learner's roadmap and progress when superseded or purged gap analyses are removed. |
| `skill_gap_items` deleted | `learning_path_items.skill_gap_item_id` -> `ON DELETE SET NULL` | Retains the learning step and completion state if its source gap item is removed. |
| `learning_paths` deleted | `learning_path_items.learning_path_id` -> `ON DELETE CASCADE` | Items are strictly owned components of a single learning path; deleting a path removes its steps. Prefer setting `status = 'archived'` to retain history. |
| `skills` deleted | `learning_path_items.skill_id` -> `ON DELETE CASCADE` | Soft-deactivation via `skills.is_active = false` is preferred so completed items retain taxonomy references. |

### Historical Retention Strategy

- When a learner re-generates a roadmap for the same `(user_id, role_id, job_market)`—for instance after a new `SkillGapAnalysis` run or changing `weekly_hours`—the service transitions the existing `'draft'`, `'active'`, or `'paused'` path to `'archived'` before inserting the new `'active'` path.
- Completed paths (`status = 'completed'`) and archived paths (`status = 'archived'`) remain queryable as historical learning records without violating `uq_learning_paths_active_user_role_market`.

---

## 7. Example Workflow

1. **Profile & Recommendation**: User selects target role **Backend Engineer** (`role_id`) from a `CareerRecommendation` run (`recommendation_id`) with `job_market = 'india'` and `user_profiles.weekly_hours = 12.0`.
2. **Skill Gap Analysis**: `SkillGapAnalysis` (`status = 'completed'`, `readiness_score = 52.50`) produces prioritized `SkillGapItem` rows:
   - Priority 1: `PostgreSQL` (`gap_status = 'partial'`, `severity = 'high'`, `priority_rank = 1`)
   - Priority 2: `Docker` (`gap_status = 'missing'`, `severity = 'critical'`, `priority_rank = 2`)
3. **Path Generation**:
   - Service archives any prior `'draft'`/`'active'`/`'paused'` path for `(user_id, role_id, 'india')`.
   - Service creates a `LearningPath` (`status = 'active'`, `job_market = 'india'`, `difficulty_level = 'intermediate'`, `progress_percentage = 0.00`, `total_estimated_hours = 28.0`) linked to `recommendation_id` and `skill_gap_analysis_id`.
   - Service creates ordered `LearningPathItem` rows:
     - Item 1 (`sequence_order = 1`, `priority_rank = 2`, `skill_id = Docker`, `skill_gap_item_id`, `estimated_hours = 10.0`, `difficulty_level = 'beginner'`, objective: *"Containerize a FastAPI + PostgreSQL app with multi-stage Dockerfiles and Compose."*).
     - Item 2 (`sequence_order = 2`, `priority_rank = 1`, `skill_id = PostgreSQL`, `skill_gap_item_id`, `estimated_hours = 18.0`, `difficulty_level = 'intermediate'`, objective: *"Design normalized schemas, B-tree/partial indexes, and analyze EXPLAIN plans."*).
4. **Progress Tracking**:
   - Learner starts Item 1 -> `item.status = 'in_progress'`, `item.progress_percentage = 50.00`, `item.started_at = now()`; `learning_path.started_at = now()`, `learning_path.progress_percentage = 17.86`.
   - Learner completes Item 1 -> `item.status = 'completed'`, `item.progress_percentage = 100.00`, `item.completed_at = now()`; parent progress updates to `35.71`.
   - When all non-skipped items reach `'completed'`, the service marks `learning_path.status = 'completed'`, sets `learning_path.progress_percentage = 100.00`, sets `learning_path.completed_at = now()`, and prompts skill reassessment / RAG Coach check-in.

---

## 8. Design Decisions & Trade-Offs

1. **Resources Stored as `JSONB` on `learning_path_items` vs. Separate `learning_resources` Table**
   - *Decision*: Store an ordered `JSONB` array (`resources`, validated with `jsonb_typeof(resources) = 'array'` plus Pydantic item schema) on `learning_path_items`.
   - *Trade-off*: Avoids premature catalog normalization (`learning_resources` + join table + broken-link management) while keeping multiple curated links, formats (`video`, `course`, `documentation`, `project`), cost tiers (`free`, `paid`, `freemium`), and market notes per step. Can be migrated into a dedicated `learning_resources` catalog later if cross-user resource ratings, click analytics, or pgvector resource search are added.
2. **Allowing Multiple `learning_path_items` per Skill vs. `UNIQUE (learning_path_id, skill_id)`**
   - *Decision*: Enforce `UNIQUE (learning_path_id, sequence_order)` and `UNIQUE (learning_path_id, priority_rank)`, rather than forcing one item per skill.
   - *Trade-off*: Allows complex skills with large gaps (e.g., `gap = 3`) to be split into scaffolded milestones (e.g., *"Python Foundations"* at step 1 and *"Async Python & Testing Project"* at step 4) while still letting each item link to the same `skill_gap_item_id`. Application generation logic remains responsible for avoiding unintended duplicate items for the same skill.
3. **Separate `sequence_order` and `priority_rank` Columns**
   - *Decision*: Store both `sequence_order` (pedagogical study order) and `priority_rank` (gap urgency).
   - *Trade-off*: Prerequisite foundations (e.g., *Docker* or *SQL Basics*) often need to be studied *before* higher-urgency applied skills (*Distributed Systems* or *Query Tuning*). Separating pedagogical sequence from priority rank prevents forcing prerequisite order to match gap severity.
4. **Partial Unique Index Scoping (`'draft'`, `'active'`, `'paused'`)**
   - *Decision*: Restrict `uq_learning_paths_active_user_role_market` to `status IN ('draft', 'active', 'paused')`.
   - *Trade-off*: Prevents duplicate in-flight paths for the same user, target role, and market while preserving `'completed'` and `'archived'` paths for history. Note: users cannot keep two simultaneous drafts for the same `(user_id, role_id, job_market)` unless the prior draft is archived or replaced.
5. **Dual Nullable Provenance FKs (`recommendation_id`, `skill_gap_analysis_id`) with `ON DELETE SET NULL`**
   - *Decision*: Keep both links optional and non-cascading on deletion of the upstream analysis/recommendation.
   - *Trade-off*: Supports both full-pipeline paths (Recommendation -> Skill Gap -> Learning Path) and direct goal paths without a recommendation, while ensuring learner progress is never wiped out if upstream recommendation runs or gap snapshots are cleaned up.
6. **Avoiding Profile & Skill Duplication**
   - *Decision*: Do not copy `weekly_hours`, `learning_budget`, `skill.name`, or `career_role.title` into `learning_paths` / `learning_path_items`.
   - *Trade-off*: Keeps canonical data normalized; API response schemas join `skills`, `career_roles`, and `user_profiles` cleanly.

---

## 9. Unresolved Design Decisions (For Review)

Please confirm or adjust the following design choices before Step 4.5.17B (ORM implementation):

1. **Multi-item vs. Single-item per Skill**: Confirm whether multiple `learning_path_items` per `(learning_path_id, skill_id)` should be permitted (recommended for scaffolded milestones) or restricted via `UNIQUE (learning_path_id, skill_id)`.
2. **Draft Inclusion in Partial Unique Index**: Confirm whether `'draft'` paths should be included in `uq_learning_paths_active_user_role_market` (`status IN ('draft', 'active', 'paused')`), or whether only `'active'` and `'paused'` should be unique while multiple drafts are allowed.
3. **`JSONB` Resources vs. Normalized Resource Table**: Confirm storing `resources` as validated `JSONB` on `learning_path_items` for Phase 4 rather than introducing a third `learning_resources` table immediately.

---

## 10. Potential Future Extensions

- **Catalog Normalization & Resource Embeddings (`pgvector`)**: Extract `resources` into a shared `learning_resources` catalog with `pgvector` embeddings for semantic resource retrieval and RAG Coach citations.
- **RAG Coach Integration**: Reference `learning_paths.id` and `learning_path_items.id` in future coaching conversation/check-in tables so the AI Coach tracks current bottlenecks, suggests study schedule adjustments against `user_profiles.weekly_hours`, and logs milestone reflections.
- **Item Prerequisites & Study Sessions**: Add a self-referential `learning_path_item_dependencies` edge table or a `learning_study_logs` table if non-linear DAG paths or daily time-tracking logs are required later.
- **Auto-Reassessment Trigger**: Hook item completion events to prompt `UserSkill` reassessment and incremental `SkillGapAnalysis` refresh.
