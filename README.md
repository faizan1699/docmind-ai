# DocMind AI

**Your Documents. Your Knowledge. One Intelligent Workspace.**

DocMind AI is a production-oriented document intelligence platform. Upload PDFs,
ask questions in natural language, and get answers grounded in the actual pages
of your documents — with clickable citations, summaries, comparisons, search and
study tools. Built as a multi-tenant SaaS with strict ownership isolation.

> **Project status - Phase 9 complete.** The product ships a FastAPI backend
> and a separate Next.js 16 app: landing, auth, dashboard, document library,
> PDF viewer with citation navigation, grounded streaming chat, collections,
> AI tools and settings. Phase 10 hardening and Phase 11 deployment remain (see
> [Roadmap](#roadmap)).

---

## Table of contents

- [Features](#features)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Quick start](#quick-start)
- [Environment variables](#environment-variables)
- [Database migrations](#database-migrations)
- [API](#api)
- [Testing and code quality](#testing-and-code-quality)
- [Security](#security)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Features

**Implemented so far**

- Hybrid API: GraphQL (Strawberry) for queries/mutations, REST for auth cookies,
  uploads and SSE streaming.
- Email/password authentication: registration, login, logout and profile lookup.
- Short-lived JWT access tokens kept in memory; rotating opaque refresh tokens in
  `HttpOnly` cookies with re-use detection and whole-family revocation.
- Argon2id password hashing, timing-equalised login and database-backed account
  lockout after repeated failures.
- Redis-backed fixed-window rate limiting on authentication endpoints.
- Secure PDF upload: declared-type and `%PDF-` magic-byte checks, size caps and
  sanitised display names.
- Celery ingestion with PyMuPDF page extraction, page-aware overlapping chunks
  and idempotent re-processing.
- Ownership-scoped document library via GraphQL: pagination, search and status
  filters, rename and delete (file + chunks + vectors).
- Provider-based embeddings (OpenAI, optional sentence-transformers, deterministic
  offline provider) with batched generation and dimension validation.
- ChromaDB indexing with tenant-filtered metadata, idempotent re-indexing and
  vector cleanup on delete; a memory backend keeps tests and offline dev fast.
- Hybrid search via GraphQL: vector similarity fused with PostgreSQL keyword
  matching, document filters, pagination and citation-ready snippets.
- Search revalidates hits against indexed database rows, so renames, deletions
  and failed documents cannot leak through a stale vector index.
- Graceful keyword fallback when the embedding provider or vector index is down.
- Grounded RAG chat over SSE: conversation-scoped retrieval, a bounded source
  context, streamed answers, validated page citations and deterministic refusals
  when the evidence is insufficient.
- Conversation CRUD and history via GraphQL, including per-conversation document
  scope and persisted citation metadata.
- Streaming providers for OpenAI, Azure OpenAI and Ollama, plus a deterministic
  extractive provider for offline development and tests.
- Ownership-scoped collections via GraphQL: create, rename, describe, paginate,
  search and replace membership without deleting documents.
- Grounded AI tools via GraphQL: summaries, document comparison, key-information
  extraction, flashcards and multiple-choice quizzes, each item backed by
  validated page citations.
- AI tools accept hosted-provider JSON or fall back to a deterministic
  extraction engine when a provider is unavailable.
- Next.js 16 frontend: marketing landing page, auth flows, responsive app shell,
  dashboard, searchable library with upload/rename/delete, document viewer,
  streaming chat workspace, collection management and AI tool workspaces.
- PDF viewer streams the original file as an authenticated blob, jumps to the
  cited page and highlights the cited excerpt in the indexed page text.
- In-memory access tokens, single-flight refresh, same-origin API proxy and
  TanStack Query caching with automatic polling during ingestion.
- Typed, validated configuration with production fail-fast checks.
- Async SQLAlchemy 2 + Alembic schema for users, documents, chunks,
  collections, conversations, messages and token tables.
- Consistent JSON error envelope with request IDs.
- Structured request logging and CORS allow-list.
- Liveness and readiness endpoints with database latency.
- Docker Compose stack: PostgreSQL, Redis, ChromaDB, API, Celery worker.
- Pytest suite (health, error handling, security primitives, authentication,
  uploads, ingestion, ownership, embeddings, vector cleanup, hybrid search,
  conversations, grounded chat, collections and AI tools).

**Delivered in later phases**

- Email verification and password-reset flows.
- Optional OCR for scanned PDFs and richer metadata extraction.
- Cross-encoder reranking and streaming-history summarisation.
- Analytics dashboards and usage insight.

---

## Architecture

```mermaid
flowchart LR
    U[Browser] --> FE[Next.js 16]
    FE -->|/api rewrite| API[FastAPI]
    API --> PG[(PostgreSQL)]
    API --> RD[(Redis)]
    API --> CH[(ChromaDB)]
    API --> FS[(File storage)]
    W[Celery worker] --> PG
    W --> RD
    W --> CH
    W --> AI[LLM / embeddings]
```

Deep dive: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — layering, ER
diagram, RAG design, prompt-injection defences, auth/session model and ADRs.

### Repository layout

The backend tree below is paired with `frontend/` (Next.js 16 App Router):
landing and auth routes, a protected app shell, dashboard, library, document
viewer, chat, collections, AI tools and settings, plus shared API/GraphQL/SSE
clients.

```
docmind/
├── backend/
│   ├── app/
│   │   ├── api/v1/        # REST: auth, upload, SSE, health
│   │   ├── graphql/       # Strawberry schema, context, router
│   │   ├── core/          # config, database, security, logging
│   │   ├── models/        # SQLAlchemy models
│   │   ├── schemas/       # Pydantic v2 schemas
│   │   ├── middleware/    # request context, error handling
│   │   ├── workers/       # Celery application
│   │   └── main.py
│   ├── migrations/        # Alembic revisions
│   ├── tests/
│   ├── requirements.txt
│   ├── pyproject.toml
│   └── Dockerfile
├── docs/
├── docker-compose.yml
└── README.md
```

---

## Technology stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.12+, FastAPI, Strawberry GraphQL, Pydantic v2, SQLAlchemy 2 (async), Alembic |
| Data | PostgreSQL 16, Redis 7, ChromaDB 1.5 |
| AI | Configurable LLM and embedding providers (OpenAI default), modular RAG |
| Background jobs | Celery + Redis |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, TanStack Query, Zustand, React Markdown, Lucide |
| Infrastructure | Docker, Docker Compose, Nginx (Phase 11), GitHub Actions |

---

## Quick start

### Prerequisites

- Docker Desktop (recommended), or
- Python 3.12+ and a PostgreSQL 16 instance for a local run.

### Option A — full stack with Docker

```bash
docker compose up --build
```

Compose ships development defaults, so no `.env` is required to boot. Create one
only to override credentials or ports (see [Environment variables](#environment-variables)).

Then apply migrations:

```bash
docker compose exec backend alembic upgrade head
```

| Service | URL |
| --- | --- |
| Web app | http://localhost:3000 |
| API | http://localhost:8000 |
| GraphQL / GraphiQL | http://localhost:8000/graphql |
| Swagger UI | http://localhost:8000/docs |
| Readiness | http://localhost:8000/api/v1/health |
| ChromaDB | http://localhost:8001 |

### Option B — backend locally

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r backend/requirements-dev.txt
```

The backend runs with built-in defaults. Create a `.env` only when you need to
override the database URL, CORS origins or AI credentials.

PostgreSQL is the production target, but the backend also runs against SQLite
for local development and tests. For a dependency-free start:

```bash
# backend/.env is also read; this overrides DATABASE_URL for the shell
export DATABASE_URL="sqlite+aiosqlite:///./docmind.db"   # PowerShell: $env:DATABASE_URL="..."

cd backend
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs, or verify:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/api/v1/health
```

Redis and Celery are only needed when ingestion runs in the background. For a
local run without Docker, set `INGESTION_EAGER=true` to process PDFs inline and
`EMBEDDING_PROVIDER=deterministic` with `VECTOR_STORE_BACKEND=memory` to index
without an API key or ChromaDB. Production uses Chroma and a real embedding
provider.

### Option C - frontend locally

The Next.js app proxies `/api/*` and `/graphql` to FastAPI, so the browser only
talks to one origin and refresh cookies stay first-party.

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. By default the proxy targets
`http://localhost:8000`; set `API_INTERNAL_URL` to another origin when needed.
Production uses `npm run build` followed by `npm start`.

### Useful commands

```bash
# Apply / roll back migrations
alembic upgrade head
alembic downgrade -1

# Create a new migration after changing models
alembic revision --autogenerate -m "describe change"

# Run the API
uvicorn app.main:app --reload

# Run the worker
celery -A app.workers.celery_app worker --loglevel=INFO

# Frontend (from frontend/)
npm run dev
npm run build
npm run typecheck
```

---

## Environment variables

The application boots with safe defaults. Only the values below are worth
setting in a local `.env` (git-ignored, never pushed); everything else is
derived or has a working default in `app/core/config.py`.

| Variable | When needed | Notes |
| --- | --- | --- |
| `SECRET_KEY` | **production** | Required, min 32 chars. Local default is rejected in production. |
| `ENVIRONMENT` | optional | `local`, `test`, `staging`, `production`. Production rejects `DEBUG=true`. |
| `DATABASE_URL` | optional | Defaults to PostgreSQL; `sqlite+aiosqlite:///…` is supported for dev/tests. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Docker | Initialise the Compose database. |
| `REDIS_URL` | optional | Celery broker and rate-limit counters. |
| `CHROMA_HOST` / `CHROMA_PORT` | optional | Local default `localhost:8001`; Compose overrides to `chroma:8000`. |
| `VECTOR_STORE_BACKEND` | optional | `chroma` (default) or `memory`; memory is for tests/offline dev only. |
| `EMBEDDING_PROVIDER` | optional | `openai` (default), `sentence_transformers`, or `deterministic` for offline dev/tests. |
| `LLM_PROVIDER` | optional | `openai` (default), `azure_openai`, `ollama`, or `extractive` for offline dev/tests. |
| `OPENAI_API_KEY` | Phase 4+ | Server-side only; required for OpenAI embeddings and OpenAI/Azure chat. Never exposed to the frontend. |
| `OPENAI_BASE_URL` | optional | OpenAI-compatible base URL (defaults to `https://api.openai.com/v1`). |
| `AZURE_OPENAI_ENDPOINT` / `AZURE_OPENAI_DEPLOYMENT` | Azure chat | Required when `LLM_PROVIDER=azure_openai`. |
| `OLLAMA_BASE_URL` | Ollama chat | Defaults to `http://localhost:11434`. |
| `CORS_ORIGINS` | optional | Comma-separated browser origins; defaults to the Next.js dev server. |
| `API_INTERNAL_URL` | frontend | Server-side proxy target for `/api/*` and `/graphql`; defaults to `http://localhost:8000`. |

Tuning knobs — chunk size/overlap, `RETRIEVAL_TOP_K`, similarity threshold,
context/history budgets, token TTLs, DB pool sizes, upload limits, provider and
model names — all have defaults and only need an override for a specific
deployment. They are documented in `backend/app/core/config.py`.

Generate a secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## Database migrations

The initial revision (`0001_initial_schema`) creates ten tables with UUID keys,
foreign keys, cascading deletes, check constraints and covering indexes.

```bash
cd backend
alembic upgrade head          # apply
alembic current               # show current revision
alembic history               # list revisions
alembic downgrade base        # drop everything (dev only)
```

Model changes always ship with a reviewed migration. Migrations are never
auto-applied by the API container.

---

## API

DocMind AI uses a deliberate **hybrid API**:

- **GraphQL** (`POST /graphql`) for application data: documents, collections,
  conversations, search, analytics and AI tools. GraphiQL is available at
  `/graphql` when docs are enabled.
- **REST** (`/api/v1`) where GraphQL is a poor fit: auth cookie lifecycle,
  multipart PDF upload, SSE chat streaming and health probes.

### GraphQL

```bash
curl -X POST http://localhost:8000/graphql \
  -H "Content-Type: application/json" \
  -d '{"query":"{ serviceInfo { name version } }"}'
```

| Type | Operation | Phase | Description |
| --- | --- | --- | --- |
| Query | `serviceInfo`, `health` | ✅ 1 | Service metadata and dependency health |
| Query | `documents`, `document(id)` | ✅ 3 | Paginated, filterable library |
| Query | `conversations` | ✅ 6 | Paginated list with document scope |
| Query | `conversation(id)` | ✅ 6 | History with validated citations |
| Query | `collections` | ✅ 7 | Paginated, searchable collections |
| Query | `search(input)` | ✅ 5 | Hybrid semantic + keyword search |
| Mutation | `renameDocument`, `deleteDocument` | ✅ 3 | Library management |
| Mutation | `createCollection`, `updateCollection`, `deleteCollection` | ✅ 7 | Collections |
| Mutation | `createConversation`, `renameConversation`, `deleteConversation` | ✅ 6 | Chat management |
| Mutation | `summarize`, `compareDocuments`, `extractKeyInformation` | ✅ 7 | Grounded AI tools |
| Mutation | `generateFlashcards`, `generateQuiz` | ✅ 7 | Study tools |

### REST

| Method | Endpoint | Phase | Description |
| --- | --- | --- | --- |
| `GET` | `/health` (root) | ✅ 1 | Liveness, no dependencies |
| `GET` | `/api/v1/health` | ✅ 1 | Readiness with DB latency |
| `POST` | `/api/v1/auth/register` | ✅ 2 | Create account; starts a session |
| `POST` | `/api/v1/auth/login` | ✅ 2 | Access token + refresh cookie |
| `POST` | `/api/v1/auth/refresh` | ✅ 2 | Rotate refresh token |
| `POST` | `/api/v1/auth/logout` | ✅ 2 | Revoke session and clear cookie |
| `GET` | `/api/v1/auth/me` | ✅ 2 | Current user profile |
| `POST` | `/api/v1/documents/upload` | ✅ 3 | Multipart PDF upload |
| `GET` | `/api/v1/documents/{id}/status` | ✅ 3 | Ingestion polling |
| `GET` | `/api/v1/documents/{id}/file` | Phase 9 | Owner-scoped inline PDF stream |
| `GET` | `/api/v1/documents/{id}/pages/{page}` | Phase 9 | Page chunks for citation highlight |
| `POST` | `/api/v1/chat/conversations/{id}/messages` | ✅ 6 | Ask; SSE token stream |

Example readiness response:

```json
{
  "status": "ok",
  "service": "DocMind AI",
  "version": "0.1.0",
  "environment": "local",
  "checks": {
    "database": { "status": "ok", "latency_ms": 1.42, "detail": null }
  }
}
```

Errors:

```json
{
  "error": {
    "code": "not_found",
    "message": "The requested resource was not found.",
    "details": null
  },
  "request_id": "b0f0c3d1e9a24f5c9c1e7b6d2a4f8c10"
}
```

---

## Testing and code quality

```bash
cd backend
pytest                                  # 90 tests, SQLite + in-memory vectors
pytest --cov=app --cov-report=term-missing
ruff check app tests
black --check app tests migrations
mypy app
```

Frontend checks:

```bash
cd frontend
npm run typecheck
npm run build
```

The suite configures `ENVIRONMENT=test` and an in-memory database before the app
is imported, so tests never touch a real database, Redis or an AI provider.

CI (`.github/workflows/ci.yml`) runs lint, formatting, type checks, tests, a
clean PostgreSQL migration cycle and secret scanning on every push and pull
request.

---

## Security

- Passwords are hashed with **Argon2id**; plaintext is never stored or logged.
- Secrets come exclusively from the environment; `SecretStr` prevents accidental
  `repr()` leakage, and production startup rejects the placeholder secret.
- Every document, collection and conversation query is scoped to its owner;
  foreign resources return **404**, not 403.
- Uploads are validated by magic bytes, size and an allow-list — never by the
  client-supplied filename or MIME type alone.
- Retrieved document text is treated as untrusted data. Prompt-injection attempts
  cannot override system rules, and the model has no tools to abuse.
- Citations are built from database records, not generated by the LLM.
- Refresh tokens are hashed at rest, rotated on every use, and re-use revokes the
  whole session family.
- Repeated failed sign-ins lock the account temporarily; Redis adds per-IP rate
  limits without making availability depend on the cache.
- CORS is an explicit allow-list; cookies are `HttpOnly`, `Secure` and
  `SameSite=Lax` in production.
- `.env` files, keys and certificates are git-ignored.

Found a vulnerability? Please open a private security advisory rather than a
public issue.

---

## Roadmap

| Phase | Deliverable | Status |
| --- | --- | --- |
| 1 | Architecture, Docker, schema, migrations, health | ✅ |
| 2 | Auth, users, refresh rotation, lockout, rate limits | ✅ |
| 3 | Uploads, PDF extraction, chunking, async ingestion | ✅ |
| 4 | Embeddings, Chroma indexing, vector cleanup | ✅ |
| 5 | Hybrid retrieval, search API, citation-ready results | ✅ |
| 6 | RAG chat, streaming, conversation persistence | ✅ |
| 7 | Summaries, comparison, extraction, study tools | ✅ |
| 8 | Next.js dashboard, library, chat UI | Complete |
| 9 | PDF viewer and citation navigation | Complete |
| 10 | Hardening, performance, expanded tests | Next |
| 11 | Nginx, CI/CD, deployment guide, screenshots | Planned |

---

## Contributing

1. Fork and create a feature branch: `feat/document-upload`.
2. Follow the existing layering (route → service → repository) and add type hints.
3. Include tests for new behaviour and edge cases.
4. Run `ruff`, `black`, `mypy` and `pytest` before opening a PR.
5. Keep commits focused and descriptive; update docs with behaviour changes.

---

## License

MIT — see [LICENSE](LICENSE).
