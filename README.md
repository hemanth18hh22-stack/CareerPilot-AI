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

#### Implemented Application Configuration (`backend/app/core/config.py`)

- `APP_NAME` (non-blank application title; default: `CareerPilot AI API`)
- `APP_ENV` (`development`, `test`, or `production`, case-insensitive; default: `development`)
- `API_VERSION` (non-blank API version label; default: `v1`)
- `DEBUG` (`true` or `false`; default: `false`; rejected if `true` when `APP_ENV=production`)
- `REQUIRE_EMAIL_VERIFICATION` (`true` or `false`; default: `false`; configuration only — email verification is not yet enforced by application logic)
- `DATABASE_URL` (PostgreSQL connection URL placeholder, e.g., `postgresql://careerpilot:replace_with_postgres_password@127.0.0.1:5432/careerpilot_ai`; keep real credentials private)
- `FRONTEND_URL` (`http://` or `https://` URL without wildcards; default: `http://localhost:3000`)
- `CORS_ALLOWED_ORIGINS` (comma-separated `http://` or `https://` origins without wildcards, paths, queries, fragments, or credentials; default: `http://localhost:3000`; validated in settings, middleware integration planned)
- `DEFAULT_JOB_MARKET_PREFERENCE` (`india`, `global`, or `both`, case-insensitive; default: `both`)

#### Planned Session Configuration (Not Yet Implemented)

These keys are reserved for upcoming session/cookie configuration and are not yet loaded by `Settings` or active authentication middleware:

- `SESSION_COOKIE_NAME` (planned cookie name; placeholder default: `careerpilot_session`)
- `SESSION_COOKIE_SECURE` (planned HTTPS-only cookie flag; `false` for local HTTP dev, `true` in `production`)
- `SESSION_COOKIE_SAMESITE` (planned `SameSite` policy: `lax`, `strict`, or `none`; placeholder default: `lax`)
- `SESSION_LIFETIME_DAYS` (planned absolute session duration in days; planned default: `7`)
- `SESSION_SECRET` (secret placeholder in `.env.example`: `replace_with_secure_random_string`; replace locally only, never commit real secrets)

#### Other `.env.example` Settings Not Yet Used by the FastAPI Application

- `BACKEND_HOST`, `BACKEND_PORT` (local server host/port placeholders such as `127.0.0.1` and `8000`, not read by `Settings`)
- `NEXT_PUBLIC_API_BASE_URL` (planned Next.js frontend configuration placeholder, e.g., `http://localhost:8000`)
- `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` (used by `compose.yaml` for Docker PostgreSQL; replace placeholders only in local `.env`)
- `AI_PROVIDER`, `AI_MODEL`, `AI_EMBEDDING_MODEL`, `AI_API_KEY` (placeholders for future modular AI services; keep API keys private)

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
