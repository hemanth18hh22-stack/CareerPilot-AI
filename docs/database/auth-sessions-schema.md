# Authentication & Session Database Schema

This document defines the approved relational schema, security invariants, and lifecycle policies for **Authentication Identities** (`auth_identities`) and **Authentication Sessions** (`auth_sessions`) in **CareerPilot AI**, aligned with PostgreSQL 17, SQLAlchemy 2.x, Alembic, and existing conventions in [users-profiles-schema.md](./users-profiles-schema.md).

---

## 1. Approved Architecture Summary

- **Stateful Server-Side Sessions**: Authenticated browser sessions are persisted in PostgreSQL (`auth_sessions`) and carried by a random opaque cookie token rather than client-stored JWTs or refresh tokens (JWT/refresh tokens remain deferred).
- **Token & Cookie Security**: Tokens are generated using a cryptographically strong generator (`secrets.token_urlsafe(32)`), and **only the 64-character lowercase SHA-256 hex digest (`token_hash`)** is stored in PostgreSQL. Browsers receive the raw token in an `HttpOnly` cookie (`careerpilot_session`), enabling seamless multi-tab access when opening the next phase in a new browser tab.
- **Password Hashing**: Passwords use **Argon2id** (memory-hard, per-password salted PHC format).
- **Expiration & Concurrency**: Sessions use a **7-day absolute expiration** (`expires_at = created_at + interval '7 days'`). Multiple concurrent device sessions per user are allowed, and individual or all sessions can be revoked via `revoked_at`.
- **Verification Policy**: Early development permits login while `users.email_verified = false`; public production launch will require verified email status (`users.email_verified = true`).
- **Separation of Concerns & Privacy**: Profile data (`job_market` supporting `india`, `global`, and `both`) remains exclusively in `user_profiles`, and identity metadata (`email`, `full_name`, `email_verified`, `account_status`) remains exclusively in `users`. Optional `ip_address` and `user_agent` logging on `auth_sessions` is **disabled by default** (`NULL`).

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o| user_profiles : "has_profile"
    users ||--o{ auth_identities : "authenticates_via"
    users ||--o{ auth_sessions : "owns_sessions"
    auth_identities |o--o{ auth_sessions : "issued_for"

    users {
        uuid id PK
        varchar email UK
        varchar full_name
        boolean email_verified
        varchar account_status
        timestamptz created_at
        timestamptz updated_at
    }

    user_profiles {
        uuid user_id PK,FK
        varchar job_market
    }

    auth_identities {
        uuid id PK
        uuid user_id FK
        varchar provider
        varchar provider_subject
        varchar password_hash
        boolean is_primary
        timestamptz last_login_at
        timestamptz password_updated_at
        timestamptz created_at
        timestamptz updated_at
    }

    auth_sessions {
        uuid id PK
        uuid user_id FK
        uuid identity_id FK
        char token_hash UK
        varchar user_agent
        varchar ip_address
        timestamptz expires_at
        timestamptz last_seen_at
        timestamptz revoked_at
        timestamptz created_at
    }
```

### Cardinality Summary

- `users (1)` -> `auth_identities (0..N)`: One user can hold multiple authentication providers (e.g., `email_password`, `google`, `github`), at most one row per provider.
- `users (1)` -> `auth_sessions (0..N)`: One user can hold multiple concurrent active and historical sessions across devices.
- `auth_identities (0..1)` -> `auth_sessions (0..N)`: Records which credential/provider created the session (`ON DELETE SET NULL`), allowing session auditing to survive credential changes while remaining tied to `users.id`.

---

## 3. Enum & Controlled Value Definitions

Consistent with all existing CareerPilot AI tables, constrained string domains use `VARCHAR(n)` columns with PostgreSQL `CHECK` constraints (paired with Python `StrEnum` classes), avoiding native PostgreSQL `ENUM` types:

| Enum / Column | Allowed Stored Values | Default | Notes |
|---|---|---|---|
| `AuthProvider` (`auth_identities.provider`) | `'email_password'`, `'google'`, `'github'` | — | Extensible without `ALTER TYPE` migration locks. |
| `users.account_status` *(existing)* | `'active'`, `'inactive'`, `'suspended'` | `'active'` | Enforced at login and every authenticated session request. |
| `user_profiles.job_market` *(existing)* | `'india'`, `'global'`, `'both'` | `'both'` | Preserved untouched in `user_profiles`; optionally initialized during registration. |

---

## 4. Detailed Table Definitions

### 4.1 `auth_identities`

Stores decoupled authentication methods and hashed local credentials per user.

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_auth_identities`). |
| `user_id` | `UUID` | `NOT NULL` | — | FK -> `users.id` (`ON DELETE CASCADE`, `fk_auth_identities_user_id_users`). |
| `provider` | `VARCHAR(30)` | `NOT NULL` | — | `CHECK (provider IN ('email_password', 'google', 'github'))`. |
| `provider_subject` | `VARCHAR(255)` | `NOT NULL` | — | Normalized lowercase email (for `email_password`) or external provider `sub`; `CHECK (length(trim(provider_subject)) > 0)`. |
| `password_hash` | `VARCHAR(255)` | `NULL` | `NULL` | Argon2id PHC hash string; `NOT NULL` iff `provider = 'email_password'`. |
| `is_primary` | `BOOLEAN` | `NOT NULL` | `true` | Marks the user's primary login method. |
| `last_login_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | UTC timestamp of the most recent successful login with this identity. |
| `password_updated_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | UTC timestamp when the password was set or rotated (`NULL` for federated providers). |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Record creation timestamp (UTC). |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Last modification timestamp (UTC); maintained via SQLAlchemy `onupdate=utc_now`. |

#### `auth_identities` Constraints and Indexes

Following `Base.metadata.naming_convention` (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`):

| Name | Type | Definition | Purpose |
|---|---|---|---|
| `pk_auth_identities` | Primary Key | `(id)` | Surrogate UUID primary key. |
| `fk_auth_identities_user_id_users` | Foreign Key | `user_id -> users.id ON DELETE CASCADE` | Deletes credentials when a user account is deleted. |
| `uq_auth_identities_provider_subject` | Unique Constraint | `(provider, provider_subject)` | Prevents duplicate accounts or two users claiming the same email or external provider ID. |
| `uq_auth_identities_user_provider` | Unique Constraint | `(user_id, provider)` | Prevents duplicate entries of the same provider on one user. |
| `ck_auth_identities_provider_valid` | Check | `provider IN ('email_password', 'google', 'github')` | Enforces supported auth providers. |
| `ck_auth_identities_provider_subject_non_empty` | Check | `length(trim(provider_subject)) > 0` | Rejects blank provider subjects. |
| `ck_auth_identities_password_hash_consistency` | Check | `(provider = 'email_password' AND password_hash IS NOT NULL AND length(trim(password_hash)) > 0) OR (provider <> 'email_password' AND password_hash IS NULL)` | Guarantees local identities always carry a non-blank hash and OAuth identities never carry passwords. |
| `ix_auth_identities_user_id` | B-Tree Index | `(user_id)` | Fast lookup of all identities for a user and cascade deletes. |

---

### 4.2 `auth_sessions`

Stores revocable, fixed-expiry server-side sessions using cryptographic token hashes.

| Column | PostgreSQL Type | Nullable | Default | Constraints & Notes |
|---|---|---|---|---|
| `id` | `UUID` | `NOT NULL` | `gen_random_uuid()` | Primary key (`pk_auth_sessions`). |
| `user_id` | `UUID` | `NOT NULL` | — | FK -> `users.id` (`ON DELETE CASCADE`, `fk_auth_sessions_user_id_users`). |
| `identity_id` | `UUID` | `NULL` | `NULL` | FK -> `auth_identities.id` (`ON DELETE SET NULL`, `fk_auth_sessions_identity_id_auth_identities`). |
| `token_hash` | `CHAR(64)` | `NOT NULL` | — | Unique (`uq_auth_sessions_token_hash`); lowercase hex SHA-256 of the opaque cookie token. |
| `user_agent` | `VARCHAR(512)` | `NULL` | `NULL` | Optional client browser label; **not populated by default** (privacy-first setting). |
| `ip_address` | `VARCHAR(45)` | `NULL` | `NULL` | Optional IPv4/IPv6 string; **not populated by default** (privacy-first setting). |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | — | 7-day absolute expiration (`created_at + 7 days`); `CHECK (expires_at > created_at)`. |
| `last_seen_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Last verified activity timestamp (UTC). |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | `NULL` | Non-null once logged out or invalidated (`CHECK (revoked_at IS NULL OR revoked_at >= created_at)`). |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` | Session creation timestamp (UTC). |

#### `auth_sessions` Constraints and Indexes

| Name | Type | Definition | Purpose |
|---|---|---|---|
| `pk_auth_sessions` | Primary Key | `(id)` | Surrogate UUID primary key. |
| `fk_auth_sessions_user_id_users` | Foreign Key | `user_id -> users.id ON DELETE CASCADE` | Purges all sessions immediately if a user account is deleted. |
| `fk_auth_sessions_identity_id_auth_identities` | Foreign Key | `identity_id -> auth_identities.id ON DELETE SET NULL` | Preserves active/audit session rows if a secondary auth identity is unlinked. |
| `uq_auth_sessions_token_hash` | Unique Constraint | `(token_hash)` | Unique lookup key per session token hash. |
| `ck_auth_sessions_token_hash_length` | Check | `length(trim(token_hash)) = 64` | Enforces 64-character SHA-256 hex digest length (full hex charset verified in ORM/service layer for SQLite test parity). |
| `ck_auth_sessions_expiry_after_creation` | Check | `expires_at > created_at` | Rejects already-expired session timestamps on creation. |
| `ck_auth_sessions_revoked_order` | Check | `revoked_at IS NULL OR revoked_at >= created_at` | Rejects revocation timestamps preceding session creation. |
| `ix_auth_sessions_user_id_expires_at` | B-Tree Index | `(user_id, expires_at)` | Supports per-user session queries and expired-session cleanup. |
| `ix_auth_sessions_identity_id` | B-Tree Index | `(identity_id)` | Supports `ON DELETE SET NULL` and identity-scoped invalidation. |
| `ix_auth_sessions_active_user` | Partial B-Tree Index | `(user_id, expires_at) WHERE revoked_at IS NULL` | Fast lookup/revocation of currently active sessions for a user. |

---

## 5. Security, Ownership, and Data Integrity Requirements

### 5.1 Session Identity Ownership Consistency
Because PostgreSQL `CHECK` constraints cannot span tables, **ownership consistency between `auth_sessions` and `auth_identities` must be enforced in both the ORM (`before_flush`) and auth service layers**:
- Whenever `auth_sessions.identity_id` is non-null, `auth_identities.user_id` **must equal** `auth_sessions.user_id`.
- Attempting to link a session for `user_a` to an identity owned by `user_b` (or mutating `auth_identities.user_id` while linked sessions exist) raises `ValueError` during ORM flush.
- *Limitation*: As with prior modules, ORM `before_flush` guards do not fire for Core bulk `UPDATE`/`DELETE` or raw SQL writes; all auth mutations must go through validated ORM/service methods.

### 5.2 Password Hash Requirements
- Hash passwords exclusively with **Argon2id** (PHC string format `$argon2id$...`) using OWASP-recommended memory, time, and parallelism parameters.
- Enforce minimum password complexity and reasonable max length bounds (protecting against password-hashing DoS) in Pydantic request schemas before hashing.
- On login failure for an unknown email, execute a constant-time dummy Argon2id verification so response latency does not reveal registered emails.
- Never return, log, or serialize `password_hash` or `token_hash`.

### 5.3 Session Expiration and Revocation Rules
- **7-Day Absolute Expiration**: On creation, set `expires_at = created_at + timedelta(days=7)`. Requests update `last_seen_at` (throttled, e.g., only when stale by `>= 5` minutes to avoid unnecessary write amplification), without silently extending `expires_at` past 7 days.
- **Validity Predicate**: A session is valid if and only if:
  `revoked_at IS NULL AND expires_at > now() AND user.account_status = 'active'`.
- **Revocation Triggers**:
  - Single-device logout: sets `revoked_at = now()` for the matching `token_hash` and clears the browser cookie (`Max-Age=0`).
  - Logout-all / password rotation / account suspension or deactivation: sets `revoked_at = now()` on all active `auth_sessions` (`WHERE user_id = :uid AND revoked_at IS NULL`).
- **Retention**: Expired/revoked `auth_sessions` rows can be periodically pruned by a maintenance job after an audit retention window.

### 5.4 Safe Email and Identity Synchronization
- Normalize email addresses consistently (`email.strip().lower()`) before persistence and lookup.
- Registration creates `users` (`email`), default `user_profiles` (`job_market`), and `auth_identities` (`provider='email_password'`, `provider_subject=normalized_email`) in **one atomic database transaction**.
- Any future email-change workflow must update `users.email` and the matching `'email_password'` `auth_identities.provider_subject` atomically inside a single transaction (updating `email_verified = false` until re-verified and optionally revoking existing sessions).

### 5.5 Account Status & Verification Enforcement
- **Account Status (`users.account_status`)**:
  - Checked on login **after** password verification so attackers cannot probe whether a disabled account's password matched.
  - Checked on **every** authenticated request via `get_current_user`; `'inactive'` and `'suspended'` accounts are rejected with `401`/`403` and cannot access user-scoped endpoints.
- **Email Verification (`users.email_verified`)**:
  - During early development, users with `email_verified = false` may log in immediately.
  - Before public production launch, a configuration-gated verification check (`REQUIRE_EMAIL_VERIFICATION=true`) will enforce `email_verified = true` before granting full workspace access.

### 5.6 Cookies, CSRF Protection, Rate Limiting & Privacy
- **Production Cookie Security**:
  - Always set `HttpOnly=True`, `Path=/`, `SameSite=Lax`.
  - In production (`APP_ENV=production`), `SESSION_COOKIE_SECURE=True` is mandatory so cookies are transmitted strictly over HTTPS.
  - Configure `CORSMiddleware` with `allow_credentials=True` and explicit `CORS_ALLOWED_ORIGINS` (never wildcard `*`); align frontend/backend hosts or use Next.js API rewrites so multi-tab requests remain cleanly scoped.
- **CSRF Protection**:
  - `SameSite=Lax` mitigates cross-site form/subresource CSRF.
  - State-changing cookie-authenticated endpoints (`POST`, `PUT`, `PATCH`, `DELETE`) must additionally validate the `Origin` / `Referer` header against `CORS_ALLOWED_ORIGINS` (or enforce an explicit CSRF token if cross-site credentials are ever required).
- **Login & Registration Rate Limiting**:
  - Apply rate limiting and progressive throttling keyed by client IP and normalized email (`auth_identities.provider_subject`) on login and registration endpoints before implementing public APIs to mitigate credential stuffing and brute-force attacks.
- **Privacy Defaults (`ip_address`, `user_agent`)**:
  - Keep `ip_address` and `user_agent` **disabled (`NULL`) by default**; only populate them if explicitly enabled via an opt-in configuration setting for security auditing.
- **Job-Market Compatibility (`india`, `global`, `both`)**:
  - Registration optionally accepts `job_market` (`'india'`, `'global'`, `'both'`, default `'both'`) and stores it strictly in `user_profiles.job_market` without duplicating it in auth tables.

---

## 6. Recommended Updates to `DECISIONS.md` (Not Applied Yet)

Reviewing [DECISIONS.md](file:///C:/Users/Hemanth/Desktop/CareerPilot%20AI/DECISIONS.md) (Section 6: *Post-Login Navigation & Session Handling*) and [.env.example](file:///C:/Users/Hemanth/Desktop/CareerPilot%20AI/.env.example) identified the following clarifications to record in `DECISIONS.md` in a separate documentation step if desired (no edits were made to `DECISIONS.md` here):
1. Specify **stateful server-side `HttpOnly` cookie sessions** (`auth_sessions` with SHA-256 `token_hash` and 7-day absolute expiration) as the approved mechanism for Section 6, noting JWT/refresh tokens are deferred.
2. Record **Argon2id** as the approved password-hashing standard and **deferred email-verification enforcement** (`email_verified` allowed as `false` in early dev, required before public launch).
3. Note that `.env.example` contains `SESSION_SECRET`; once implemented with pure random opaque tokens + PostgreSQL SHA-256 lookup, clarify whether `SESSION_SECRET` is used for HMAC/keyed hashing (`HMAC-SHA256(SESSION_SECRET, token)`) or signed CSRF tokens, or kept optional for future signing needs.
