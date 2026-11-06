# Architecture

## Components

```text
 Browser ──► Next.js frontend (App Router, TanStack Query)
                 │  REST /api/v1 (JSON, Bearer access token, httpOnly refresh cookie)
                 ▼
            FastAPI API ──────────► PostgreSQL (all metadata, transcripts, summaries)
                 │  enqueue only      ▲
                 ▼                    │
              Redis (broker, rate limits, cache)
                 │
       ┌─────────┴───────────┐
       ▼                     ▼
 default worker        transcription worker (Phase 3, own image, CPU or GPU)
 (LLM, exports,        ffmpeg → WhisperX → alignment → pyannote diarization
  housekeeping)
       │                     │
       └──────► Storage abstraction (local disk now, S3-compatible later)
```

| Component | Deployable unit | Responsibility |
|---|---|---|
| `frontend/` | Node (standalone Next.js) | UI, auth flow, upload, playback, transcript, chat |
| `backend/app` (API) | `backend/Dockerfile` | Auth, authorization, CRUD, upload intake, job orchestration, status |
| `backend/app/workers` (default queue) | same image, `celery worker -Q default` | LLM calls, exports, housekeeping |
| transcription worker | separate ML image (Phase 3) | Heavy inference; never imported by the API |

## Backend layering

```text
api/routes        thin HTTP handlers: parse → call service → shape response
api/dependencies  auth (current user), DB session, ownership lookups, rate limits
services          business logic and transaction boundaries (commit here)
repositories      SQLAlchemy queries; always scoped by owner where applicable
models            SQLAlchemy ORM (UUID PKs, timestamps, constraints)
schemas           Pydantic request/response models
integrations      external systems behind interfaces (storage, LLM, ASR)
workers           Celery app + tasks
core              config, database, redis, security, errors, logging, middleware
```

Rules:
- Route handlers contain no business logic and no queries.
- Every meeting-scoped query filters by `user_id`. A meeting owned by someone
  else is reported as **404**, not 403, so IDs can't be probed for existence.
- ML code lives only in the transcription worker; the API image has no torch/WhisperX.

## Key decisions

| Decision | Rationale |
|---|---|
| Async SQLAlchemy + asyncpg | Non-blocking API under concurrent uploads/polling |
| Enums stored as `VARCHAR` + `CHECK` (not native PG enums) | Adding a status later is a simple constraint change in Alembic |
| Access JWT (15 min) in memory + rotating opaque refresh token in httpOnly cookie | XSS can't read the refresh token; DB-stored hash allows logout/revocation and reuse detection |
| bcrypt, 72-byte limit enforced at validation | Never silently truncate passwords |
| Fixed-window rate limiting in Redis | No extra dependency; fails open with a logged warning if Redis is down |
| Structured error envelope `{"error": {code, message, details, request_id}}` | One shape for clients to handle; request ID correlates with logs |
| Separate Celery queues (`default`, `transcription`) | Transcription can move to GPU hosts without touching the API |
| Storage behind `StorageBackend` interface | Local disk for dev, S3-compatible for production |
| Postgres full-text search before vector search | Meets search/retrieval needs without new infrastructure; embeddings when justified |

## Response conventions

- Single resources are returned directly; lists use
  `{"items": [...], "total", "page", "page_size", "pages"}`.
- Errors use the envelope above with standard HTTP status codes.
- Long-running work returns job information immediately (never holds a request open).
