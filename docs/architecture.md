# Architecture

**MeetScribe — AI Meeting Transcription Assistant.** This document describes the system *as
built* (Phases 0–2), plus what has been assessed for Phase 3. Anything not yet built is marked
**planned**.

Related: [API](api-documentation.md) · [Database schema](database-schema.md) ·
[Setup](setup-guide.md) · [Implementation plan](implementation-plan.md)

## 1. Status

| Phase | Scope | Status |
|---|---|---|
| 0 | Monorepo, FastAPI + Next.js skeletons, Postgres/Redis, Celery, Docker Compose | ✅ Built and verified |
| 1 | Backend foundation: schema, auth, users, meetings, storage, tests | ✅ Built and verified (159 backend tests incl. later hardening) |
| 2 | Frontend foundation: shell, auth, dashboard, meetings, settings | ✅ Built and verified (65 unit/component + 16 E2E tests) |
| 3 | Upload, FFmpeg, WhisperX, alignment, diarization, worker, live status, transcript view | Built — all [five slices](implementation-plan.md#phase-3--transcription-engine), real WhisperX and pyannote verified locally; awaiting CI |
| 4–8 | Playback, AI insights, chat, export, production readiness | Planned |

## 2. System overview

```text
                ┌──────────────────────────────────────────────┐
 Browser ─────► │ Next.js 16 frontend (App Router)             │
                │ TanStack Query · Zustand · RHF + Zod          │
                └───────────────┬──────────────────────────────┘
                                │ REST /api/v1  (JSON envelope)
                                │ Authorization: Bearer <access JWT>
                                │ HttpOnly refresh cookie (Path=/api/v1/auth)
                                ▼
                ┌──────────────────────────────────────────────┐
                │ FastAPI API (async)                          │
                │ routes → services → repositories → models    │
                └──────┬──────────────────┬────────────────────┘
                       │ SQLAlchemy 2      │ enqueue only
                       │ (asyncpg)         ▼
                       ▼            ┌────────────┐
                ┌────────────┐      │   Redis    │  broker · results · rate limits
                │ PostgreSQL │◄─┐   └─────┬──────┘
                └────────────┘  │         │
                                │   ┌─────┴──────────────┬───────────────────────────┐
                                │   ▼                    ▼                           │
                                │ default worker      transcription worker           │
                                └─ (housekeeping:     FFmpeg → WhisperX → alignment  │
                                    storage cleanup)  → pyannote → persist           │
                                        │                    │                       │
                                        └──────► Storage abstraction ◄───────────────┘
                                                 (local disk now; S3-compatible later)
```

| Component | Code | Runs as | Responsibility |
|---|---|---|---|
| Frontend | `frontend/` | Next.js standalone server | UI, session handling, all user workflows |
| API | `backend/app` | `uvicorn app.main:app` | Auth, authorization, CRUD, validation, job orchestration (planned) |
| Default worker | `backend/app/workers` | `celery -A app.workers.celery_app:celery_app worker -Q default` | Housekeeping (deferred storage cleanup, refresh-token purge, stuck-job reaper, ping) |
| Beat | `backend/app/workers/celery_app.py` | `celery -A app.workers.celery_app:celery_app beat` (exactly one) | Schedules periodic tasks onto the default queue |
| Transcription worker | `backend/app/processing`, `Dockerfile.worker` | `celery … worker -Q transcription --concurrency=1` (image with FFmpeg) | Runs the processing pipeline; speech models from 3.3, never imported by the API |
| PostgreSQL | — | 14+ (dev cluster in `.devdata/`) | Source of truth for all application state |
| Redis | — | 6+ | Celery broker/results, auth rate limiting |
| Storage | `backend/app/integrations/storage` | in-process library | Recordings and derived files, addressed by keys |

### Local ports

| Service | Native dev | Docker Compose |
|---|---|---|
| Frontend | 3000 | 3000 |
| API | 8000 (`/docs`, `/redoc`, `/openapi.json`) | 8000 |
| PostgreSQL | 5433 (`infrastructure/scripts/dev-postgres.sh`) | 5433 → 5432 |
| Redis | 6379, db 1 (tests: db 15) | 6380 → 6379 |

## 3. Repository layout

```text
ai-meeting-assistant/
  backend/                 FastAPI app, Celery workers, Alembic migrations, pytest suites
  frontend/                Next.js app, Vitest suites, Playwright E2E
  infrastructure/scripts/  dev-postgres.sh (project-local Postgres without Docker)
  docs/                    architecture, API, schema, setup, implementation plan
  docker-compose.yml       postgres, redis, migrate (one-shot), backend, worker, frontend
  .env.example             all configuration, documented
  storage/                 local recording storage (git-ignored)
  .devdata/                local Postgres cluster + logs (git-ignored)
```

## 4. Backend

### 4.1 Layering

```text
backend/app/
  main.py                    app factory: middleware, exception handlers, routers, OpenAPI metadata
  api/
    router.py                mounts every /api/v1 router
    routes/                  thin HTTP handlers: parse → call service → wrap in envelope
      health.py auth.py users.py meetings.py
    dependencies/
      database.py            DbSession — one AsyncSession per request
      auth.py                get_current_user, get_current_active_user, CurrentUser
      services.py            service factories (AuthServiceDep, UserServiceDep, MeetingServiceDep)
      rate_limit.py          Redis fixed-window limiter
    auth_cookies.py          refresh-cookie handling shared by auth and user routes
  core/
    config.py                Settings from env / .env (pydantic-settings); validates SECRET_KEY etc.
    database.py              async engine (pooled; NullPool in tests), session factory, DB health check
    security.py              Argon2id hashing, JWT access tokens, refresh-token primitives
    errors.py                AppError hierarchy + centralized exception handlers
    logging.py               human-readable in dev, JSON lines in production
    middleware.py            request IDs (X-Request-ID) + access log (pure ASGI)
    redis.py                 shared async Redis client
  models/                    SQLAlchemy ORM: base + mixins, enums, user, meeting, transcript, insights
  schemas/                   Pydantic request/response models: common (envelope, pagination), auth, user, meeting
  repositories/              SQLAlchemy queries: user.py, meeting.py
  services/                  business rules + transaction boundaries: auth.py, user.py, meeting.py
  integrations/storage/      StorageBackend interface + LocalStorage
  workers/                   Celery app; tasks: system.ping, storage.delete_prefix
backend/migrations/          Alembic (async env; reads DATABASE_URL from settings)
backend/tests/unit/          no services needed: security, schemas, storage
backend/tests/integration/   real PostgreSQL + Redis: auth, users, meetings, database, migrations, OpenAPI, health
```

**Rules**

- Route handlers contain no business logic and no queries.
- Services own the unit of work and call `commit()`. The request-scoped session rolls back
  anything uncommitted when a handler raises.
- `MeetingRepository` has no unscoped `get`: every meeting query takes the owner's id.
- Request schemas forbid unknown fields (`extra="forbid"`), so protected columns (`status`,
  `user_id`, `is_active`, storage paths) cannot be set through a payload.
- ORM relationships are `lazy="raise"`: async code must load them explicitly (`selectinload`).
- The schema is managed only by Alembic, never by `create_all()`.
- ML code lives only in the transcription worker (`app/processing/speech_models.py`, imported on
  first use); the API image and the test venv have no torch/WhisperX.

### 4.2 Request lifecycle

```text
request ─► RequestContextMiddleware (request id, access log)
        ─► CORS (credentials allowed for CORS_ORIGINS)
        ─► route ─► dependencies (DbSession, CurrentUser, rate limit, service)
                 ─► service (rules, commit) ─► repository (queries) ─► PostgreSQL
        ─► envelope {success, data, message}
errors ─► AppError / validation / HTTP / unhandled ─► {success: false, error: {code, message, details, request_id}}
```

Unexpected exceptions are logged with the request id and returned as
`500 INTERNAL_SERVER_ERROR` without internal details. Validation errors never echo submitted
values (so passwords never appear in responses).

### 4.3 Data model

All tables were created by the initial migration (`12e4b1f8f72c_initial_schema`), including
those that later phases will fill. Conventions: UUID primary keys, `timestamptz` timestamps,
enums stored as `VARCHAR` + named `CHECK` constraints, deterministic constraint names.

```text
users ─┬─< refresh_tokens
       ├─< meetings ─┬─< processing_jobs           (at most one active job per meeting — partial unique index)
       │             ├─< speakers                  (unique speaker_identifier per meeting)
       │             ├─< transcript_segments       (ordered by segment_index; generated tsvector + GIN index)
       │             │        └─< transcript_words (word_index order; nullable times/confidence)
       │             ├── meeting_summaries (1:1)
       │             ├─< action_items
       │             └─< chat_messages
       └─< chat_messages
```

| Table | Used since | Purpose |
|---|---|---|
| `users` | Phase 1 | Accounts; email stored lower-case (CHECK), Argon2id hash, `is_active` |
| `refresh_tokens` | Phase 1 | SHA-256 of each refresh token, expiry, revocation, `replaced_by_id` (rotation chain) |
| `meetings` | Phase 1 | Title, description, requested/detected language, file metadata, `status`, timestamps |
| `processing_jobs`, `speakers`, `transcript_segments`, `transcript_words` | Phase 3 (planned) | Transcription pipeline output |
| `meeting_summaries`, `action_items`, `chat_messages` | Phases 5–6 (planned) | AI insights and chat |

`MeetingStatus`: `pending, uploading, queued, processing, transcribing, aligning, diarizing,
summarizing, completed, failed, cancelled`. Full column reference:
[database-schema.md](database-schema.md).

### 4.4 Authentication and security

| Concern | Implementation |
|---|---|
| Passwords | Argon2id (argon2-cffi defaults), hashed in a worker thread so the event loop isn't blocked. Legacy bcrypt hashes still verify and are upgraded on next login. Policy: 8–128 chars, a letter and a digit, no leading/trailing whitespace. |
| Access token | JWT HS256, 15 min (`ACCESS_TOKEN_EXPIRE_MINUTES`). Claims: `sub`, `type=access`, `iat`, `exp`, `jti`. Returned in the response body, sent as `Authorization: Bearer`. |
| Refresh token | 64-char random opaque token; only its SHA-256 is stored. 14 days. HttpOnly cookie, `Path=/api/v1/auth`, `SameSite=Lax`, `Secure` required in production. **Rotated on every use.** |
| Reuse detection | Replaying a *rotated* token more than 10 s later is treated as theft and revokes all of the user's sessions. Tokens revoked by logout or password change are simply rejected. |
| Password change | Verifies the current password, revokes every refresh token, issues a new session for the caller. |
| Login privacy | Unknown email, wrong password and deactivated account all return the same `INVALID_CREDENTIALS`, and a hash is always verified (timing-equalized). |
| Rate limiting | Register, login, refresh and password change: 10 requests / 60 s per client IP (Redis fixed window; fails open if Redis is down). |
| Media tokens | `<audio>` can't send an `Authorization` header, so `POST /meetings/{id}/audio-url` returns a URL with a JWT (`type=media`, claims `sub` + `mid`, 1 h) in the query string. It only plays that meeting's audio, and the owner must still be active. Query strings would put tokens in access logs, so the API image runs uvicorn with `--no-access-log` and relies on the app's `app.access` log, which records the path without the query. |
| Authorization | Every meeting operation is scoped to the owner. Another user's meeting returns `404 MEETING_NOT_FOUND`, identical to a non-existent id. |
| Dependencies | `get_current_user` (valid token, user exists) → `get_current_active_user` (`403 ACCOUNT_INACTIVE`). Expired tokens return a distinct `ACCESS_TOKEN_EXPIRED` so clients know to refresh. |

### 4.5 API surface (implemented)

| Area | Endpoints |
|---|---|
| Health | `GET /health`, `GET /api/v1/health` (unwrapped; 503 when a dependency is down) |
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`; `GET /auth/me` |
| Users | `GET`/`PATCH /users/me`, `POST /users/me/password` |
| Meetings | `POST /meetings`, `GET /meetings` (page, page_size ≤ 100, search, repeated status, sort_by, sort_order), `GET /meetings/stats`, `GET`/`PATCH`/`DELETE /meetings/{id}` |
| Recordings | `POST /meetings/{id}/upload` (multipart; signature-checked; creates a processing job and queues `transcription.process_meeting`) |
| Processing | `GET /meetings/{id}/status`, `GET /meetings/{id}/events` (SSE), `POST /meetings/{id}/retry`, `POST /meetings/{id}/cancel` |
| Transcript | `GET /meetings/{id}/transcript`, `GET /meetings/{id}/speakers`, `POST /meetings/{id}/audio-url`, `GET /meetings/{id}/audio?token=` (Range) |

Responses use `{success, data, message}`; errors use stable `UPPER_SNAKE_CASE` codes. Details
and examples: [api-documentation.md](api-documentation.md).

### 4.6 Storage

- `StorageBackend` interface: `save` (streaming, atomic write via temp file + rename, optional
  size limit, returns size + SHA-256), `open` (streaming), `exists`, `size`, `delete`,
  `delete_prefix`, `local_path`.
- `LocalStorage` (only backend today): root from `LOCAL_STORAGE_PATH`, directories `0700`,
  files `0600`.
- Objects are addressed by **keys** (`meetings/<meeting_id>/…`), never absolute paths, so
  database rows stay portable to S3-compatible storage. Keys are validated against path
  traversal, with a second resolved-path check against symlink escapes.
- Nothing in storage is served statically. The processed audio is streamed by
  `GET /meetings/{id}/audio` (Range requests, media token), never the original upload.

### 4.7 Background processing

- Celery app `meeting_assistant`, JSON serialization, `acks_late` +
  `reject_on_worker_lost` (redelivery if a worker dies), prefetch 1, time limits from settings.
- Queues: `default` and `transcription` (tasks named `transcription.*`). The API enqueues
  `transcription.process_meeting` by name (`send_task`) on upload and retry, so it never imports
  worker code. Redis `visibility_timeout` is set above the task time limit: with `acks_late`, a
  shorter one would re-deliver long transcriptions to a second worker while the first still runs.
- Tasks today: `system.ping` (connectivity check), `storage.delete_prefix` (retrying cleanup
  used when inline file deletion fails, with exponential backoff and up to 10 retries) and
  `auth.purge_expired_refresh_tokens` (deletes expired refresh tokens in batches of 5,000; revoked
  tokens are kept until they expire so replay detection still works).
- `processing.fail_stuck_jobs` (every 15 min): fails jobs still `running` more than the task time
  limit + 15 min after their attempt started — their worker died without recording it. Rows a live
  worker has locked are skipped.
- Periodic tasks are scheduled by a single `celery beat` process (`beat_schedule` in
  `celery_app.py`): the token purge runs daily at 03:30 UTC.

### 4.7.1 Processing pipeline

`transcription.process_meeting(job_id)` runs `app.processing.pipeline.JobRunner`:

| Stage | Meeting status | What happens |
|---|---|---|
| `validating` | `processing` | ffprobe: has an audio stream, duration > 0 and ≤ `MAX_RECORDING_DURATION_MINUTES`; stores `duration` |
| `extracting_audio` | `processing` | ffmpeg: first audio track → 16 kHz mono 16-bit WAV (video dropped) |
| `normalizing` | `processing` | Peak level ≤ −60 dBFS → fails as silent; quiet audio raised to a −1 dBFS peak (≤ +30 dB); stored as `meetings/<id>/processed/<run_id>.wav` (one file per run, so a stopped run never touches another's audio) |
| `transcribing` | `transcribing` | Speech engine; stores the (detected or requested) `language` |
| `aligning` | `aligning` | Word timestamps; `skipped` (segments kept, no words) when the language has no alignment model |
| `diarizing` | `diarizing` | Speaker labels; one expected speaker labels everything without a model; `skipped` (with a reason) when no Hugging Face token is set or the model can't load |
| `persisting` | (unchanged) | Replaces segments, words and speakers and completes job + meeting, in one transaction |

- **Engines** sit behind `SpeechEngine` / `Diarizer` protocols (`app/processing/engines.py`).
  `TRANSCRIPTION_ENGINE=fake` gives a deterministic placeholder transcript (tests, E2E).
  `whisperx` (`app/processing/speech_models.py`) runs faster-whisper with VAD batching, then
  wav2vec2 alignment; pyannote `speaker-diarization-community-1` runs when `HUGGINGFACE_TOKEN` is
  set. Models load on first use and stay cached in the worker process (one job at a time). The
  weights are downloaded into `HF_HOME` / `TORCH_HOME` / `NLTK_DATA` (`/models`, a volume in
  Compose). Without the packages installed, the job fails with "Speech recognition isn't
  available on this server."
- **Speakers** are assigned per segment, to whoever talks most during it (nearest turn if none
  overlaps), and renumbered by first appearance: `SPEAKER_00` is "Speaker 1".
- **Optional stages** (alignment, diarization) raise `StageSkippedError`; the job continues and
  the stage is recorded as `skipped` with a user-facing `reason`.
- **Job ownership.** A run claims the job by writing a fresh `run_id` into `processing_jobs.details`.
  Before and after every stage it locks the meeting and job rows and checks the job is still
  `running` under that `run_id`; otherwise (cancelled, meeting deleted, or a redelivered run took
  over) it stops without writing and removes any file it stored but didn't record.
- **No long transactions.** FFmpeg and the engines run with no transaction open.
- **Restart.** A redelivered job reuses the stored normalized audio; transcription runs again.
- **Failures.** Expected ones (no audio, silent, unreadable, too long) give a specific
  `processing_error`; anything else a generic one, with the exception kept on the job. No automatic
  retries — `POST /meetings/{id}/retry`.
- **Cancellation** is cooperative: the API marks the job `cancelled`; the worker notices at the next
  stage boundary, so a stage under way finishes but nothing it produced is kept.
- **Lock order** everywhere (API and worker): meeting row, then job row.
- `details.stages` records each stage's state, duration and facts (format, peak level, gain,
  segment counts); `GET /meetings/{id}/status` reports it.
- **Live status.** After every change the worker publishes a small notice on Redis channel
  `meeting-events:<id>`. `GET /meetings/{id}/events` subscribes first, then re-reads the status
  from the database on each notice and every 15 s (a lost notice costs one heartbeat), sends
  `status` events only when something changed, and ends once processing settles (`deleted` if
  the meeting is removed). Upload, retry and cancel publish too.
- Tasks that touch the database run `asyncio.run` per task, so they use
  `core.database.standalone_session()` / `standalone_sessionmaker()` (a private, unpooled engine)
  instead of the API's pooled engine, whose connections are bound to one event loop.

### 4.8 Data deletion policy

- **Meeting delete:** hard delete. Rows go first in one transaction (dependent rows via
  `ON DELETE CASCADE`), then the storage prefix `meetings/<id>/`. If that fails, the cleanup is
  handed to `storage.delete_prefix`; if even that can't be enqueued, the prefix is logged at
  ERROR. Leftover files are never reachable through the API.
- **User delete:** no endpoint yet; accounts are deactivated via `is_active`. In the database,
  deleting a user cascades to everything they own. Files are outside the database, so a future
  account-deletion feature must remove each meeting's storage prefix first.

## 5. Frontend

### 5.1 Structure

```text
frontend/
  app/
    layout.tsx, providers.tsx      root layout; Theme → Query → Auth providers, Toaster, TooltipProvider
    page.tsx                       "/" → dashboard or login depending on the session
    (auth)/login, (auth)/register  split-screen auth layout; GuestGuard
    (app)/layout.tsx               Suspense → AuthGuard → AppShell for every signed-in page
    (app)/dashboard, meetings, meetings/[meetingId], upload, settings
    (app)/error.tsx, not-found.tsx
  components/
    layout/      app shell, sidebar, mobile drawer, header, breadcrumbs, header search, user menu
    auth/        login/register forms, password input, guards, connection error, root redirect
    dashboard/   statistics overview/cards, recent meetings
    meetings/    card, list (+ skeleton), filters, pagination, create/edit dialog, delete dialog,
                 actions menu, detail view, overview, not-found
    settings/    profile, password, appearance
    shared/      page header, empty/error/loading states, status badge, form field, option select, logo
    system/      system status (health check)
    ui/          shadcn/ui components on Base UI primitives
  services/      api-client.ts (the only code that calls fetch) + auth/user/meeting/health services
  hooks/         use-auth, use-user, use-meetings, use-meeting-list-params (URL state), use-debounced-callback
  providers/     query-provider, auth-provider (session bootstrap), theme-provider
  stores/        auth-store.ts (Zustand: access token + session status only)
  lib/           constants, query keys, Zod schemas, error mapping, formatting, redirect safety
  types/         API, auth, user and meeting types mirroring the backend schemas
  tests/         Vitest + Testing Library        e2e/  Playwright
```

### 5.2 Routes

| Route | Access | Content |
|---|---|---|
| `/` | any | Redirects to `/dashboard` or `/login` |
| `/login`, `/register` | signed out | Forms with client validation mirroring backend rules; signed-in users are sent to `?next=` |
| `/dashboard` | signed in | Welcome, statistics, recent meetings, upload / new-meeting actions |
| `/meetings` | signed in | Search, status filter, sort, pagination (all in the URL), create/edit/delete |
| `/meetings/[meetingId]` | signed in | Metadata, description, recording upload (pending/failed/cancelled) or processing notice, disabled future tabs, edit/delete |
| `/upload` | signed in | Recording (drag-and-drop), title, language, speaker count; creates the meeting, uploads with progress, opens it |
| `/settings` | signed in | Profile, appearance (light/dark/system), password, account, system status |

### 5.3 Session handling

The refresh cookie belongs to the API origin and is invisible to the Next.js server, so
sessions are managed in the browser:

```text
page load      ──► AuthProvider: POST /auth/refresh (cookie) ─► access token in memory + user in query cache
                                                            ├─► 401: signed out
                                                            └─► network error: "Can't reach MeetScribe" + retry
login/register ──► data.access_token + user; Set-Cookie refresh_token
API calls      ──► Authorization: Bearer <token>   (memory only — never localStorage)
401 ACCESS_TOKEN_EXPIRED ──► one shared refresh (single-flight) ──► retry the request once
refresh fails  ──► session cleared as "expired" ──► toast + /login?next=<current page>
logout         ──► POST /auth/logout ──► clear session and the whole query cache
```

- Guards are UX, not security: `AuthGuard` waits for the bootstrap before deciding (no redirect
  loops); `GuestGuard` only follows same-app `next` paths. The backend authorizes every call.
- Frontend and API must be same-site for `SameSite=Lax`; cross-site deployments need
  `REFRESH_COOKIE_SAMESITE=none` + `REFRESH_COOKIE_SECURE=true`.

### 5.4 State and data fetching

- **Server data lives only in TanStack Query.** Hierarchical keys (`lib/query-keys.ts`):
  `["meetings", "list", params]`, `["meetings", "count", statuses]`, `["meetings", "detail", id]`
  (with `…, "status"`, `"transcript"` and `"audio"` nested under it), `["user", "me"]`. Mutations write the detail cache and invalidate list/count queries; deleting
  removes the detail entry (the detail view stops observing first, so nothing refetches a
  deleted meeting).
- 4xx errors are not retried; network/5xx errors get two retries.
- **Zustand** holds only `{status, accessToken, sessionExpired}`.
- **URL** holds meeting-list filters, so they survive reloads and back/forward.
- **Live processing** (`hooks/use-processing.ts`): while a meeting is in the pipeline, the detail
  page reads `GET /meetings/{id}/events` with `fetch` (`apiStream`: Bearer header, one refresh on
  `ACCESS_TOKEN_EXPIRED`) and copies each status into the status and meeting caches. A dropped
  stream reconnects with backoff (2 s, 4 s, … ≤ 10 s); after three failures it polls
  `GET /status` every 3 s. When processing settles, the meeting, lists and stats are refreshed.
- Dashboard statistics come from one `GET /meetings/stats` request (key `["meetings", "stats"]`,
  invalidated by every meeting mutation). "Recorded time" shows the summed duration, or "—" until
  a recording has been processed.

### 5.5 API client

`services/api-client.ts`: base URL from `NEXT_PUBLIC_API_URL`; `credentials: "include"`;
15 s timeout; envelope unwrapping (`apiData`); every failure becomes an `ApiError` carrying
`status`, `code`, `details` and `requestId` (`NETWORK_ERROR` / `TIMEOUT` when no response);
422 field errors are mapped onto form fields (`lib/errors.ts`).

### 5.6 Rendering and UI

- `cacheComponents` is enabled. Pages are Server Components that render client "views";
  anything reading the URL or session sits behind `<Suspense>`, so routes prerender a static
  shell (the meeting detail route is partially prerendered).
- Design system: shadcn/ui ("base-nova", Base UI primitives), Tailwind v4 tokens, Geist font,
  Lucide icons, light/dark/system themes (next-themes, persisted per browser).
- Every data view has loading (skeleton), empty, error (with retry; connectivity-specific copy)
  and not-found states.
- Responsive: persistent sidebar at ≥1024 px, drawer navigation below; verified free of
  horizontal overflow at 390, 820 and 1440 px.

## 6. Configuration

All settings come from environment variables (root `.env`, documented in `.env.example`).
The backend refuses to start without a `SECRET_KEY` of at least 32 characters, and requires
`REFRESH_COOKIE_SECURE=true` in production. `NEXT_PUBLIC_API_URL` is baked into the frontend
build. Speech settings (`TRANSCRIPTION_ENGINE`, `WHISPER_*`, `HUGGINGFACE_TOKEN`) are read by the
transcription worker only.

## 7. Quality and testing

| Suite | Tool | Scope | Result |
|---|---|---|---|
| Backend unit | pytest | security, schemas, storage, cleanup task, recording formats, speaker assignment, engine selection | 102 pass |
| Backend integration | pytest + real Postgres/Redis | auth, users, meetings, stats, ownership, DB constraints, migrations (up/down/up + `alembic check`), OpenAPI, token purge, recording upload, processing pipeline (real FFmpeg, fake engine, skipped stages), status/retry/cancel, stuck-job reaper, live status events, transcript/speakers, audio streaming and media tokens | 159 pass |
| Real speech models (opt-in) | pytest `-m ml` in `.venv-ml` | WhisperX transcription + alignment and pyannote speaker labels on a synthetic two-voice conversation (pyannote needs `HUGGINGFACE_TOKEN`) | 2 pass, local only |
| Frontend unit/component | Vitest + Testing Library | API client (refresh, retry, timeout, uploads, streams), SSE parsing, validation, forms, guards, dashboard, meetings, upload, live progress, polling fallback, cancel/retry, transcript, settings | 87 pass |
| End-to-end | Playwright + real API and a fake-engine worker on a disposable DB | auth flows, token refresh, cross-user access, CRUD, search/filter/sort/pagination, upload → live progress → transcript with playable audio, failure and retry, settings, responsive | 20 pass |
| Static checks | ruff, mypy `--strict`, ESLint, tsc strict, `next build` | — | clean |

Integration tests refuse to run against any database whose name doesn't end in `_test`.

**CI** (`.github/workflows/ci.yml`) runs every suite above on each pull request and push to `main`,
in four parallel jobs: backend (Postgres + Redis service containers), frontend, end-to-end (API on
8020 and web on 3020, as in the setup guide) and Docker Compose (builds every image, boots the stack
and checks that the API, frontend, both workers and beat are up). The backend job installs FFmpeg so
the pipeline tests run for real.

## 8. Key decisions

| Decision | Rationale |
|---|---|
| Async SQLAlchemy + asyncpg | Non-blocking API under concurrent uploads and polling |
| Enums as `VARCHAR` + `CHECK` | Adding a status later is a simple constraint change |
| Access JWT in memory + rotating HttpOnly refresh cookie | XSS can't read the refresh token; the stored hash allows revocation and reuse detection |
| Argon2id off the event loop | Memory-hard hashing without blocking the server |
| One response envelope with stable error codes | One shape for clients; branch on `code`, never on messages |
| 404 for other users' resources | Doesn't reveal what exists |
| Storage keys, not paths | Portable between local disk and S3-compatible storage |
| Separate Celery queues | Transcription can move to GPU hosts without touching the API |
| Client-side session in the frontend | The session cookie lives on the API origin; guards are UX, the API is the boundary |
| Filters in the URL, server data in TanStack Query | Shareable/back-button-safe state; no duplicated server data |
| Postgres full-text search before vector search | Covers search/retrieval without new infrastructure |
| SSE read with `fetch`, DB as the source of truth | Bearer auth works; notices only say "look again", so none can be stale or out of order |
| Media token in the audio URL | `<audio>` can't send headers; a short, meeting-scoped token beats a long-lived cookie |

## 9. Speech-model environment

| Item | Value |
|---|---|
| Development machine | Apple M2, 8 GB RAM, no CUDA → CPU inference, `int8`, `small` model as the default |
| Packages | `requirements-worker-ml.txt`: whisperx 3.8.6, faster-whisper 1.2.1, pyannote.audio 4.2.0, torch/torchaudio 2.8.0 (CPU wheels in the worker image). Python 3.10–3.13; local ML venv on 3.13, worker image on 3.12 |
| FFmpeg | 9.1 (Homebrew) locally; Debian's package in the worker image |
| Measured | 12 s two-voice clip: 3.4 s transcription + 0.5 s alignment with models loaded (about 0.3× real time); 45 s on the first run including downloads |
| Model downloads | Whisper `small` and the wav2vec2 alignment model for the detected language, fetched on first use; pyannote additionally needs `HUGGINGFACE_TOKEN` and the model's terms accepted |

## 10. Known limitations (current)

- Access tokens can't be revoked before they expire (≤ 15 min), as is standard for stateless JWTs.
- No account deletion or email change; accounts are deactivated via `is_active`.
- Rate limiting is per client IP; behind a proxy it needs trusted `X-Forwarded-For` handling.
- Signed-in pages render on the client, so hard reloads show a brief loader.
- Docker is not installed on the development machine; the Compose stack is built and booted only
  in CI.
- Speaker identification needs several seconds of speech per voice: on very short recordings two
  voices can be merged into one speaker.
- The transcription worker image (torch, WhisperX, pyannote) is large and is built only in CI.
- Speakers are per segment: a segment where two people talk is labelled with the dominant one.
- torchcodec can't load FFmpeg 9 on macOS. This is harmless because the worker passes audio to
  pyannote in memory, and the Docker image's Debian FFmpeg is supported anyway.
