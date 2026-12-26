# Users and Profiles Database Design

This document defines the approved relational database schema for **Users** (`users`) and **User Profiles** (`user_profiles`) in **CareerPilot AI** (PostgreSQL 17).

---

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o| user_profiles : "has one (shared PK, ON DELETE CASCADE)"

    users {
        uuid id PK
        varchar(254) email UK
        varchar(150) full_name
        boolean email_verified
        varchar(20) account_status
        timestamptz created_at
        timestamptz updated_at
    }

    user_profiles {
        uuid user_id PK,FK
        varchar(100) country
        varchar(100) city
        varchar(100) qualification
        varchar(150) specialization
        smallint graduation_year
        varchar(50) experience_type
        varchar(150) current_role
        varchar(10) job_market
        numeric(4_1) weekly_hours
        numeric(12_2) learning_budget
        char(3) budget_currency
        varchar(50) learning_style
    }
```

---

## 1. `users` Table

### Description
Stores core user identity, verification status, account lifecycle state, and audit timestamps. Authentication credentials (such as password hashes, OAuth providers, or federated tokens) are intentionally excluded and will be managed separately in the future `auth_identities` table.

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | `NOT NULL` | Auto-generated UUID | `PRIMARY KEY` | Unique surrogate identifier for the user |
| `email` | `VARCHAR(254)` | `NOT NULL` | — | `UNIQUE` | User email address (RFC 5321 max length 254) |
| `full_name` | `VARCHAR(150)` | `NOT NULL` | — | — | User's display/full name |
| `email_verified` | `BOOLEAN` | `NOT NULL` | `false` | — | Whether the email address has been verified |
| `account_status` | `VARCHAR(20)` | `NOT NULL` | `'active'` | `CHECK (account_status IN ('active', 'inactive', 'suspended'))` | Current lifecycle status of the account |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Current timestamp (`now()`) | — | Timestamp when the record was created |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Current timestamp (`now()`), auto-updated on modification | — | Timestamp of the most recent update |

### Constraints Summary (`users`)
- **Primary Key:** `pk_users` on `(id)`
- **Unique Constraint:** `uq_users_email` on `(email)`
- **Check Constraint:** `ck_users_account_status` enforcing `account_status IN ('active', 'inactive', 'suspended')`

---

## 2. `user_profiles` Table

### Description
Stores career background, educational context, job-market preference, and learning constraints/preferences for a user. Uses a shared primary key (`user_id`) linked 1:1 to `users.id`.

### Columns

| Column | Type | Nullability | Default | Constraints | Description |
| --- | --- | --- | --- | --- | --- |
| `user_id` | `UUID` | `NOT NULL` | — | `PRIMARY KEY`, `FOREIGN KEY -> users(id) ON DELETE CASCADE` | Shared primary key and foreign key to `users.id` |
| `country` | `VARCHAR(100)` | `NULL` | `NULL` | — | User's country of residence or target base |
| `city` | `VARCHAR(100)` | `NULL` | `NULL` | — | User's city |
| `qualification` | `VARCHAR(100)` | `NULL` | `NULL` | — | Highest or current academic qualification |
| `specialization` | `VARCHAR(150)` | `NULL` | `NULL` | — | Academic or professional specialization |
| `graduation_year` | `SMALLINT` | `NULL` | `NULL` | — | Year of graduation (expected or completed) |
| `experience_type` | `VARCHAR(50)` | `NULL` | `NULL` | — | Career stage / experience category (e.g., student, fresher, experienced) |
| `current_role` | `VARCHAR(150)` | `NULL` | `NULL` | — | Current job title or role |
| `job_market` | `VARCHAR(10)` | `NOT NULL` | `'both'` | `CHECK (job_market IN ('india', 'global', 'both'))` | Preferred job-market scope for career guidance |
| `weekly_hours` | `NUMERIC(4,1)` | `NULL` | `NULL` | — | Weekly hours available for learning/upskilling |
| `learning_budget` | `NUMERIC(12,2)` | `NULL` | `NULL` | — | Learning budget amount |
| `budget_currency` | `CHAR(3)` | `NULL` | `NULL` | — | ISO 4217 3-letter currency code (e.g., `INR`, `USD`) |
| `learning_style` | `VARCHAR(50)` | `NULL` | `NULL` | — | Preferred learning format/style |

### Constraints Summary (`user_profiles`)
- **Primary Key:** `pk_user_profiles` on `(user_id)`
- **Foreign Key:** `fk_user_profiles_user_id_users` on `(user_id)` referencing `users(id)` with `ON DELETE CASCADE`
- **Check Constraint:** `ck_user_profiles_job_market` enforcing `job_market IN ('india', 'global', 'both')`

---

## 3. Relationship & Cascade Behavior

- **Cardinality:** Strict one-to-one (`1:1`) relationship between `users` and `user_profiles` (`users.id -> user_profiles.user_id`).
- **Shared Primary Key:** `user_profiles.user_id` serves as both the `PRIMARY KEY` and `FOREIGN KEY`, guaranteeing at most one profile row per user without requiring a separate surrogate key or redundant unique index.
- **Cascade Behavior (`ON DELETE CASCADE`):** Deleting a row from `users` automatically deletes its associated `user_profiles` row at the database level (and should be paired with SQLAlchemy ORM cascade configuration where appropriate).

---

## 4. Job Market Preference Design

- **Storage Type & Constraint:** Stored as `VARCHAR(10)` with a `CHECK` constraint rather than a native PostgreSQL `ENUM` type, keeping future migrations simpler while enforcing strict domain values.
- **Allowed Stored Values:** `india`, `global`, `both`
- **Default Value:** `both`
- **Frontend Display Mapping:**
  - `india` → **India**
  - `global` → **Global**
  - `both` → **Both**
- **Mutability:** Users can update `job_market` at any time after onboarding.

---

## 5. Key Design Decisions

1. **Separation of Authentication Credentials:** `users` stores only core identity and account state; credentials and external auth links will live in the future `auth_identities` table to support multiple auth methods cleanly.
2. **VARCHAR + CHECK Constraints over Database ENUMs:** Both `users.account_status` and `user_profiles.job_market` use `VARCHAR` with explicit `CHECK` constraints so allowed values are enforced in PostgreSQL without `ALTER TYPE` migration friction.
3. **Shared Primary Key for 1:1 Profile:** Using `user_id` as both PK and FK on `user_profiles` enforces strict 1:1 integrity and keeps joins direct.
4. **No Vector Embeddings on `user_profiles`:** `user_profiles` intentionally omits `pgvector` columns; vector embeddings will live in the future `skills` and `knowledge_chunks` models so profile updates remain lightweight and normalized.
5. **Financial & Numeric Precision:** `weekly_hours` uses `NUMERIC(4,1)` (up to `999.9` hours) and `learning_budget` uses `NUMERIC(12,2)` paired with ISO `CHAR(3)` `budget_currency` to avoid floating-point rounding issues.
