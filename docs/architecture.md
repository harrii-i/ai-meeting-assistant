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
backend/app/
  main.py                      app factory: middleware, exception handlers, routers, OpenAPI metadata
  api/
    router.py                  mounts all /api/v1 routers
    routes/                    thin HTTP handlers: parse → call service → wrap response
      health.py auth.py users.py meetings.py
    dependencies/              FastAPI dependencies
      database.py              DbSession (one AsyncSession per request)
      auth.py                  get_current_user, get_current_active_user, CurrentUser
      services.py              service factories (AuthServiceDep, UserServiceDep, MeetingServiceDep)
      rate_limit.py            Redis fixed-window limiter
    auth_cookies.py            refresh-cookie handling shared by auth and user routes
  core/
    config.py                  environment-driven Settings (pydantic-settings)
    database.py                async engine, pooling, session factory, DB health check
    security.py                Argon2id hashing, JWT access tokens, refresh-token primitives
    errors.py                  AppError hierarchy + centralized exception handlers
    logging.py middleware.py   structured logging, request IDs, access log
    redis.py                   shared async Redis client
  models/                      SQLAlchemy ORM (base/mixins, enums, user, meeting, transcript, insights)
  schemas/                     Pydantic request/response models (common envelope + pagination, auth, user, meeting)
  repositories/                SQLAlchemy queries (user.py, meeting.py); meeting queries always take an owner id
  services/                    business rules + transaction boundaries (auth.py, user.py, meeting.py)
  integrations/storage/        StorageBackend interface + local implementation
  workers/                     Celery app + tasks (system ping, storage cleanup)
backend/migrations/            Alembic (async env, reads DATABASE_URL from settings)
backend/tests/unit             no services needed (security, schemas, storage)
backend/tests/integration      real PostgreSQL + Redis (API, database, migrations, OpenAPI)
```

Mapping to the Phase 1 handoff's target tree: `core/exceptions.py` → `core/errors.py`;
`db/session.py` + `db/base.py` → `core/database.py` + `models/base.py`;
`*_repository.py` / `*_service.py` → `repositories/<name>.py` / `services/<name>.py`;
`utils/pagination.py` → `schemas/common.py` (`PageParams`, `Page`). There is no `db/init_db.py`:
the schema is created only by Alembic, never by `create_all()`.

Rules:
- Route handlers contain no business logic and no queries.
- Services own the unit of work and call `commit()`; the request-scoped session rolls back
  anything uncommitted when a handler raises.
- `MeetingRepository` has no unscoped `get`: every meeting query filters by `user_id`. A meeting
  owned by someone else is reported as **404**, not 403, so ids can't be probed for existence.
- Request schemas forbid unknown fields, so protected columns can't be set through a payload.
- Relationships are `lazy="raise"`: async code must load them explicitly (`selectinload`), so no
  hidden I/O happens on attribute access.
- ML code lives only in the transcription worker; the API image has no torch/WhisperX.

## Key decisions

| Decision | Rationale |
|---|---|
| Async SQLAlchemy + asyncpg | Non-blocking API under concurrent uploads/polling |
| Enums stored as `VARCHAR` + `CHECK` (not native PG enums) | Adding a status later is a simple constraint change in Alembic |
| Access JWT (15 min) in memory + rotating opaque refresh token in an HttpOnly cookie | XSS can't read the refresh token; the DB-stored hash allows logout, revocation and reuse detection |
| Argon2id (argon2-cffi defaults, RFC 9106 low-memory profile), hashed in a worker thread | Memory-hard hashing without blocking the event loop. Legacy bcrypt hashes still verify and are upgraded to Argon2id on next login |
| Fixed-window rate limiting in Redis | No extra dependency; fails open with a logged warning if Redis is down |
| Envelope `{success, data, message}` / `{success: false, error: {code, …}}` | One shape for clients to handle; stable codes to branch on; request ID correlates with logs |
| 404 for other users' meetings | Doesn't leak existence of resources |
| Separate Celery queues (`default`, `transcription`) | Transcription can move to GPU hosts without touching the API |
| Storage behind `StorageBackend` interface, keys not paths | Local disk for dev, S3-compatible for production; DB rows stay portable |
| Postgres full-text search before vector search | Meets search/retrieval needs without new infrastructure; embeddings when justified |

## Data deletion policy

- **Meeting delete** (API): hard delete. Rows go first (dependent rows via `ON DELETE CASCADE`),
  in one transaction; then the storage prefix `meetings/<id>/` is removed. A storage failure
  enqueues the retrying `storage.delete_prefix` task; if even that can't be enqueued, the prefix
  is logged at ERROR for manual cleanup. Orphaned files are never reachable through the API.
- **User delete**: there is no endpoint in Phase 1 (accounts are deactivated with `is_active`).
  At the database level, deleting a user cascades to refresh tokens, meetings and everything
  beneath them. Because stored files are outside the database, a future account-deletion
  feature must delete each meeting through `MeetingService` (or schedule the storage cleanup per
  meeting) before deleting the user row.

## Authentication flow (for the Phase 2 frontend)

```text
login/register ──► { data.access_token, expires_in } + Set-Cookie: refresh_token (HttpOnly, Path=/api/v1/auth)
API calls       ──► Authorization: Bearer <access_token>   (keep it in memory only — not localStorage)
401 ACCESS_TOKEN_EXPIRED ──► POST /auth/refresh (credentials: "include") ──► retry the original request once
app start / reload       ──► POST /auth/refresh to restore the session silently (cookie survives reloads)
refresh fails (401)      ──► clear in-memory state, redirect to /login
logout                   ──► POST /auth/logout (credentials: "include"), drop the access token
```

- Serialize refreshes in the client (single in-flight promise): concurrent refreshes with the
  same cookie are tolerated for 10 seconds, but sending one is cleaner.
- The frontend and API must be same-site (e.g. `app.example.com` / `api.example.com`) for
  `SameSite=Lax` cookies to be sent on `fetch`; otherwise use `SameSite=None; Secure`
  (`REFRESH_COOKIE_SAMESITE=none`, `REFRESH_COOKIE_SECURE=true`).
- CORS already allows credentials for the origins in `CORS_ORIGINS`.

## Response conventions

- Success: `{"success": true, "data": …, "message": …}`; lists put
  `{"items": [...], "total", "page", "page_size", "pages"}` in `data`.
- `DELETE` returns 204 with no body. `/health` is not wrapped.
- Errors: `{"success": false, "error": {code, message, details, request_id}}` with standard HTTP
  status codes. See [api-documentation.md](api-documentation.md).
- Long-running work returns job information immediately (never holds a request open).
