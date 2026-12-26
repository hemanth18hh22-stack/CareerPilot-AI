# Architectural & Product Decisions

This document records the approved foundational decisions for **CareerPilot AI**.

## 1. Frontend Stack: Next.js and React
- **Decision:** Build the web interface using Next.js and React.
- **Rationale:** Provides strong developer ergonomics, modern routing/rendering options, and component modularity suited for interactive AI-driven workflows.

## 2. Backend Architecture: FastAPI Modular Monolith
- **Decision:** Implement the backend as a FastAPI modular monolith rather than microservices.
- **Rationale:** Keeps deployment, local development, typing, and cross-module refactoring simple while enforcing clean domain boundaries between auth, user profiles, career guidance, and AI services.

## 3. Database & Vector Store: PostgreSQL with `pgvector`
- **Decision:** Use PostgreSQL with the `pgvector` extension as the primary relational and vector database.
- **Rationale:** Unifies transactional application data, career taxonomies, and semantic vector embeddings in a single ACID-compliant database without managing a separate vector store.

## 4. Job-Market Preferences: India, Global, and Both
- **Decision:** Support explicit user job-market preference modes: **India**, **Global**, and **Both**.
- **Rationale:** Career paths, compensation benchmarks, skill demand, and role expectations differ across regional and global markets; first-class filtering ensures relevant guidance.

## 5. UI & UX Standards: Responsive, Clean, and Fast-Loading
- **Decision:** Design the UI to be responsive across desktop and mobile viewports, visually clean, and fast-loading.
- **Rationale:** Minimizes friction and cognitive load during career exploration and assessment flows.

## 6. Post-Login Navigation & Session Handling
- **Decision:** Open the next phase in a new browser tab after successful login, backed by secure session handling.
- **Rationale:** Separates the entry/authentication experience from the active career-guidance workspace while maintaining authenticated session integrity across tabs using secure session cookies/tokens.

## 7. Engineering Principles: Modular AI Services, Testing, Privacy, and Maintainability
- **Modular AI Services:** Isolate LLM/embedding providers, prompt templates, and retrieval logic behind clean service interfaces so models and strategies can evolve independently.
- **Testing:** Maintain dedicated test suites (`tests/`) and AI evaluation harnesses (`evaluation/`) to prevent regressions in both application logic and AI output quality.
- **Privacy:** Keep user data minimized, avoid leaking secrets or PII into logs or repositories, and enforce explicit environment-based configuration.
- **Maintainability:** Favor clear module boundaries, documented decisions, and repeatable data pipelines (`pipelines/`) over ad-hoc scripts.
