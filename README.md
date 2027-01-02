# CareerPilot AI

CareerPilot AI is a modular monolithic AI Career Guidance Platform designed to deliver tailored career insights, skill-gap analysis, and job-market guidance across **India**, **Global**, and **Both** market preferences.

## Technology Stack

- **Frontend:** Next.js and React (responsive, clean, fast-loading UI)
- **Backend:** FastAPI (modular monolith architecture)
- **Database & Vector Search:** PostgreSQL with `pgvector`
- **AI & Data Pipelines:** Modular AI services, structured skill/role taxonomy, offline/batch data pipelines, and evaluation suites

## Architecture

CareerPilot AI follows a **modular monolith** architecture:

- All backend domain modules, API routes, persistence, and AI service abstractions live within a single deployable backend boundary with strict internal module separation.
- Vector embeddings and relational career/user data are stored together in PostgreSQL with `pgvector`.
- Authentication establishes secure session handling and transitions users into the next phase in a new browser tab after successful login.
- Data ingestion, normalization, and evaluation live in dedicated top-level modules (`pipelines/`, `data/`, `evaluation/`) to keep AI workflows testable, private, and maintainable.

## Project Structure

| Directory / File | Purpose |
| --- | --- |
| `frontend/` | Next.js and React web application |
| `backend/` | FastAPI modular monolith API, domain modules, and modular AI services |
| `data/raw/` | Unprocessed source datasets and raw ingestion inputs |
| `data/processed/` | Cleaned, normalized, and transformed datasets ready for indexing or training |
| `data/taxonomy/` | Standardized career, role, and skill taxonomies |
| `pipelines/` | Data ingestion, preprocessing, embedding, and indexing workflows |
| `evaluation/` | AI quality benchmarks, prompt/retrieval evaluation scripts, and metrics |
| `tests/` | Automated unit, integration, and end-to-end test suites |
| `docs/` | Architecture notes, API specs, and technical documentation |
| `DECISIONS.md` | Architectural and product decisions log |
| `.env.example` | Non-secret environment variable template |
| `.gitignore` | Git ignore rules for Python, Node.js, environment files, and tooling |

## Backend Setup & Usage

### Configuration

Copy `.env.example` to `.env` in the project root for optional local overrides (`.env` is gitignored). Environment variables take precedence over values in `.env`.

#### Actively Used Settings (`backend/app/core/config.py`)

- `APP_NAME` (non-blank application title used for FastAPI metadata and `/api/v1/health`; default: `CareerPilot AI API`)
- `API_VERSION` (non-blank API version label returned by `/api/v1/health`; default: `v1`)
- `DATABASE_URL` (required for PostgreSQL connections, `/api/v1/health/db`, and Alembic migrations, and optional for isolated unit tests that do not require a database; placeholder: `postgresql://careerpilot:replace_with_postgres_password@127.0.0.1:5432/careerpilot_ai`; keep real credentials private)
- `DEFAULT_JOB_MARKET_PREFERENCE` (`india`, `global`, or `both`, case-insensitive; default: `both`; used as the default market preference when creating user profiles)

#### Validated Settings — Application Integration Pending (`backend/app/core/config.py`)

- `APP_ENV` (`development`, `test`, or `production`, case-insensitive; default: `development`; validated in `Settings` for `DEBUG` checks, runtime feature branching not yet wired)
- `DEBUG` (`true` or `false`; default: `false`; rejected if `true` when `APP_ENV=production`; not yet wired to FastAPI debug mode)
- `REQUIRE_EMAIL_VERIFICATION` (`true` or `false`; default: `false`; configuration only — email verification is not yet enforced by application logic)
- `FRONTEND_URL` (`http://` or `https://` URL without wildcards; default: `http://localhost:3000`; validated in `Settings`, frontend integration pending)
- `CORS_ALLOWED_ORIGINS` (comma-separated `http://` or `https://` origins without wildcards, paths, queries, fragments, or credentials; default: `http://localhost:3000`; validated in `Settings`, `CORSMiddleware` integration pending)

#### Infrastructure Settings

- `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` (used by `compose.yaml` to configure the Docker PostgreSQL service, not loaded by FastAPI `Settings`; replace placeholders only in local `.env`)

#### Planned Configuration (Not Yet Loaded by `Settings`)

These keys are reserved placeholders and are not yet loaded or enforced by `backend/app/core/config.py`:

- `SESSION_COOKIE_NAME` (planned; placeholder default: `careerpilot_session`)
- `SESSION_COOKIE_SECURE` (planned HTTPS-only cookie flag; `false` locally, `true` planned in `production`)
- `SESSION_COOKIE_SAMESITE` (planned `SameSite` policy: `lax`, `strict`, or `none`; placeholder default: `lax`)
- `SESSION_LIFETIME_DAYS` (planned absolute session duration in days; planned default: `7`; not yet in `.env.example` or `Settings`)
- `SESSION_SECRET` (planned secret placeholder in `.env.example`: `replace_with_secure_random_string`; replace locally only, never commit real secrets)
- `BACKEND_HOST`, `BACKEND_PORT` (local server host/port placeholders in `.env.example` such as `127.0.0.1` and `8000`, not read by `Settings`)
- `NEXT_PUBLIC_API_BASE_URL` (planned Next.js frontend placeholder, e.g., `http://localhost:8000`)
- `AI_PROVIDER`, `AI_MODEL`, `AI_EMBEDDING_MODEL`, `AI_API_KEY` (planned placeholders for future modular AI services; keep API keys private)

### Starting the Backend

From the `backend/` directory, run Uvicorn using the virtual environment:

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Verify the health endpoint at `http://127.0.0.1:8000/api/v1/health` and Swagger docs at `http://127.0.0.1:8000/docs`.

### Running Tests

From the project root (`CareerPilot AI/`), run pytest using the backend virtual environment:

```powershell
backend\.venv\Scripts\python.exe -m pytest
```
