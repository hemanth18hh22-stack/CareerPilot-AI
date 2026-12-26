# User Skills Database Design

This document defines the approved relational database schema for **`user_skills`** in **CareerPilot AI** (PostgreSQL 17), linking **`users`** and **`skills`** to capture each user's current skill profile, proficiency, acquisition source, and lightweight verification/assessment metadata.

> **Scope Notice:** Detailed per-attempt assessment history (such as historical quiz/project attempts) and free-form `notes` are intentionally excluded from `user_skills` and reserved for future tables (see [Section 5](#5-out-of-scope--future-extensions)).

---

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ user_skills : "possesses (ON DELETE CASCADE)"
    skills ||--o{ user_skills : "assigned in (ON DELETE CASCADE)"

    users {
        uuid id PK
        varchar(254) email UK
        varchar(150) full_name
    }

    user_skills {
        uuid user_id PK,FK
        uuid skill_id PK,FK
        smallint proficiency_level
        numeric(4_1) years_experience
        varchar(30) source
        boolean is_verified
        numeric(5_2) assessment_score
        timestamptz last_assessed_at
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

## 1. `user_skills` Table

### Description
Represents the current state of a skill held by a user. Each `(user_id, skill_id)` pair can appear at most once, preventing duplicate skill assignments per user while enabling direct skill-gap comparisons against `career_role_skills`.

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `user_id` | `UUID` | `NOT NULL` | — | `PRIMARY KEY`, `FOREIGN KEY -> users(id) ON DELETE CASCADE` | References `users.id`; part of composite primary key |
| `skill_id` | `UUID` | `NOT NULL` | — | `PRIMARY KEY`, `FOREIGN KEY -> skills(id) ON DELETE CASCADE`, Indexed | References `skills.id`; part of composite primary key |
| `proficiency_level` | `SMALLINT` | `NOT NULL` | `1` | `CHECK (proficiency_level BETWEEN 1 AND 5)` | User's current proficiency level on the standardized `1–5` scale |
| `years_experience` | `NUMERIC(4,1)` | `NULL` | `NULL` | `CHECK (years_experience >= 0)` | Optional practical experience duration in years (`0.0`–`999.9`) |
| `source` | `VARCHAR(30)` | `NOT NULL` | `'self_reported'` | `CHECK (source IN ('self_reported', 'resume_parsed', 'assessed', 'inferred'))` | Origin/channel through which the skill was recorded |
| `is_verified` | `BOOLEAN` | `NOT NULL` | `false` | — | Whether the skill/proficiency has been verified independently of `source` |
| `assessment_score` | `NUMERIC(5,2)` | `NULL` | `NULL` | `CHECK (assessment_score BETWEEN 0 AND 100)` | Optional normalized percentage score (`0.00`–`100.00`) from the latest assessment |
| `last_assessed_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | — | Optional UTC timestamp of the most recent assessment for this skill |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | — | UTC timestamp when the skill assignment was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()`, auto-updated on ORM modification | — | UTC timestamp of the most recent update |

---

## 2. Constraints, Indexes & Relationships

### Primary Key & Duplicate Prevention
- **Composite Primary Key:** `pk_user_skills` on `(user_id, skill_id)`
  - Structurally guarantees that a user cannot be assigned the same skill more than once, without introducing a surrogate key or redundant unique index.

### Foreign Keys & Cascade Behavior
- `fk_user_skills_user_id_users` on `(user_id)` referencing `users(id)` with `ON DELETE CASCADE`
- `fk_user_skills_skill_id_skills` on `(skill_id)` referencing `skills(id)` with `ON DELETE CASCADE`
- Deleting a `users` row or a `skills` row automatically deletes all associated `user_skills` rows at the database level.

### Check Constraints
- `ck_user_skills_proficiency_level`: `proficiency_level BETWEEN 1 AND 5`
- `ck_user_skills_years_experience`: `years_experience >= 0` (allows `NULL` per SQL three-valued logic)
- `ck_user_skills_source`: `source IN ('self_reported', 'resume_parsed', 'assessed', 'inferred')`
- `ck_user_skills_assessment_score`: `assessment_score BETWEEN 0 AND 100` (allows `NULL` per SQL three-valued logic)

### Indexes
- Primary index (`pk_user_skills`) on `(user_id, skill_id)` supports user-scoped lookups (`WHERE user_id = ...`).
- Secondary index `ix_user_skills_skill_id` on `(skill_id)` supports reverse lookups ("which users possess skill X?").

### SQLAlchemy ORM Relationships
- `User.skills` (`1:N`, `cascade="all, delete-orphan"`, `passive_deletes=True`) ↔ `UserSkill.user`
- `Skill.user_links` (`1:N`, `cascade="all, delete-orphan"`, `passive_deletes=True`) ↔ `UserSkill.skill`

---

## 3. Domain Semantics

### Skill Acquisition `source` Values
- `self_reported` *(default)*: Explicitly added or updated by the user.
- `resume_parsed`: Extracted from an uploaded resume/CV document.
- `assessed`: Created directly from completing a platform skill assessment.
- `inferred`: Derived by AI workflows from user background, projects, or related skills.

### Independence of `source` and `is_verified`
- **`source` and `is_verified` track orthogonal concepts:**
  - `source` records **how** the skill was originally captured (`self_reported`, `resume_parsed`, `assessed`, or `inferred`).
  - `is_verified` records **whether** the user's proficiency has been verified (`false` by default).
- A skill initially recorded as `self_reported`, `resume_parsed`, or `inferred` can later be verified (`is_verified = true`, with `assessment_score` and `last_assessed_at` populated) without requiring `source` to be overwritten. Conversely, `source = 'assessed'` does not automatically force `is_verified = true` unless verification criteria are met.

### Proficiency Scale (`1–5`)
Matches the `1–5` scale defined in [skills-roles-schema.md](skills-roles-schema.md) (`1 = Awareness`, `2 = Beginner`, `3 = Intermediate`, `4 = Advanced`, `5 = Expert`), enabling direct skill-gap calculation (`career_role_skills.target_proficiency - user_skills.proficiency_level`).

---

## 4. PostgreSQL 17, SQLAlchemy & Alembic Compatibility

- **PostgreSQL 17:** Uses `UUID`, `SMALLINT`, `NUMERIC(4,1)`, `NUMERIC(5,2)`, `BOOLEAN`, `TIMESTAMPTZ` (`now()`), and `VARCHAR(30)` + `CHECK` constraint (avoiding native `ENUM` migration overhead).
- **SQLAlchemy 2.x:** Follows `app.database.Base` (`MetaData(naming_convention=NAMING_CONVENTION)` in `backend/app/database/base.py`), ensuring deterministic `pk_`, `fk_`, `ck_`, and `ix_` constraint/index names. `updated_at` is initialized via `server_default=func.now()` and refreshed on ORM updates via `onupdate=utc_now`.
- **Alembic:** Exporting `UserSkill` from `backend/app/models/__init__.py` enables automatic discovery in `backend/migrations/env.py` for future revisions chained from `98fa2a64f41c`.

---

## 5. Out of Scope / Future Extensions

The following items are intentionally kept outside `user_skills` in the current schema:
- **Free-form `notes`:** Not stored in `user_skills`.
- **Detailed Assessment History:** Multi-attempt assessment records, evaluator metadata, and question-level results belong in a dedicated future `skill_assessments` table rather than overloading `user_skills`.
- **`user_target_roles`:** User target career role selections will be modeled in a separate table.
