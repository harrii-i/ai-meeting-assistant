# Implementation Plan & Progress

Phases are implemented and verified one at a time. A box is ticked only when the
item is implemented **and** verified.

## Phase 0 — Project initialization ✅

- [x] Monorepo, Git (`main`)
- [x] Next.js 16 (App Router, TS strict, Tailwind v4, shadcn/ui, TanStack Query, Zustand, Lucide)
- [x] FastAPI app factory, structured errors, request IDs, CORS, logging
- [x] PostgreSQL + Redis connectivity (`/health` checks both for real)
- [x] Celery app + default-queue worker (ping round-trip verified)
- [x] Frontend page calling the backend (verified in Chrome via Playwright)
- [x] Docker Compose + Dockerfiles (syntax-checked; **not executed** — Docker unavailable)
- [x] Setup documentation

## Phase 1 — Backend foundation ✅

- [x] Layered backend: routes → services → repositories → models, Pydantic schemas, core utilities
- [x] Async SQLAlchemy 2 + asyncpg, pooled engine, per-request session with rollback on error
- [x] SQLAlchemy models for the full schema, User ↔ Meeting relationships, Alembic initial migration
      (up/down/up verified, `alembic check` clean, applied to the dev database)
- [x] Argon2id password hashing (off the event loop), legacy bcrypt verification with upgrade on login
- [x] Auth: register / login / refresh (rotating, revocable, reuse detection) / logout / me
- [x] Users: `GET`/`PATCH /users/me`, `POST /users/me/password` (revokes all sessions)
- [x] `get_current_user` / `get_current_active_user` dependencies; distinct expired-token code
- [x] Rate limiting on auth endpoints (Redis fixed window)
- [x] Meeting CRUD with pagination, search, status filter, `sort_by`/`sort_order`, dashboard aggregates
- [x] Ownership enforcement on every meeting operation (404 for other users' meetings)
- [x] Unknown/protected request fields rejected (422)
- [x] Response envelope `{success, data, message}` and error envelope with stable `UPPER_SNAKE` codes
- [x] Meeting deletion with deferred, retrying storage cleanup (Celery `storage.delete_prefix`)
- [x] Storage abstraction (local backend; S3-ready interface; atomic writes; traversal-safe keys)
- [x] OpenAPI: descriptions, examples, error responses and bearer auth on every operation;
      `/docs`, `/redoc`, `/openapi.json`
- [x] 152 tests (57 unit, 95 integration against real Postgres/Redis); ruff + mypy --strict clean

Known limitations (accepted for Phase 1):
- Access tokens can't be revoked before expiry (≤ 15 min) — standard for stateless JWTs.
- No account deletion or email-change endpoint; accounts are deactivated via `is_active`.
- Rate limiting is per client IP; behind a proxy it needs trusted `X-Forwarded-For` handling (Phase 8).
- Docker Compose files are syntax-checked but not executed here (Docker unavailable).

## Phase 2 — Frontend foundation ✅

- [x] App shell: persistent sidebar (desktop), drawer navigation (tablet/mobile), header with
      breadcrumbs, quick search and user menu; light/dark/system theme
- [x] Register / login (React Hook Form + Zod mirroring backend rules, password visibility,
      server field errors), logout
- [x] Session: in-memory access token, HttpOnly refresh cookie, restore on load, single-flight
      refresh + retry on `ACCESS_TOKEN_EXPIRED`, expiry → sign-in with `?next=`; client route guards
- [x] Centralized API client: envelope unwrapping, typed `ApiError` codes, timeout, network errors
- [x] Dashboard: welcome, real statistics (total / completed / in progress from list totals;
      recorded time shown as unavailable), recent meetings, loading/empty/error states
- [x] Meetings: server-side debounced search, status filter (incl. "In progress" group), five sort
      orders, pagination; URL-persisted state; create / edit / delete
- [x] Meeting details: metadata, intentional "workspace ready" state, future tabs disabled,
      not-found for missing/foreign/malformed ids
- [x] Settings: profile (name), appearance, password change (backend supports it), account, system status
- [x] Upload page: intentional "coming soon" state (uploads are Phase 3)
- [x] 64 Vitest unit/component tests; 16 Playwright E2E tests against the real API (incl. token
      refresh, cross-user access, desktop/tablet/mobile overflow checks); ESLint + tsc + build clean

Known limitations:
- Signed-in pages render on the client (the session cookie belongs to the API origin), so
  there is a brief loader on hard reloads.
- On a fresh visit without a session, the session probe logs a 401 in the browser console.
- ~~Total recording duration needs an aggregate endpoint~~ — added (`GET /meetings/stats`, see below);
  it shows real values once processing (Phase 3) fills in durations.
- Upload UI arrives with the upload endpoint in Phase 3.

## Hardening before Phase 3

- [x] `GET /meetings/stats`: dashboard counts and total recorded time in one query (replaces three
      list requests); "Recorded time" card shows real data once durations exist
- [x] Daily purge of expired refresh tokens (`auth.purge_expired_refresh_tokens`, batched), Celery
      beat process (native + Compose), index on `refresh_tokens.expires_at` (migration `b7d42e9a1c35`)
- [x] Verified locally: 159 backend tests, 65 Vitest, 16 Playwright E2E; purge run through a real
      worker; beat loads the schedule
- [ ] CI (`.github/workflows/ci.yml`: backend, frontend, E2E, Docker Compose build + boot) — written
      and YAML-checked; ticked after its first green run on GitHub (it is also the first execution
      of the Compose stack)

## Phase 3 — Transcription engine
ffprobe/ffmpeg validation & extraction, normalization, WhisperX + pyannote worker
(separate image/queue), staged status, retries, cancellation, SSE status stream.

## Phase 4 — Interactive transcript
Player, sync/highlight/auto-scroll, editing, speaker renaming, search, export.

## Phase 5 — AI meeting intelligence
LLM provider abstraction, structured summaries, decisions, action items.

## Phase 6 — AI meeting chat
Chunking, retrieval (Postgres FTS first), grounded answers with timestamp citations.

## Phase 7 — Export and polish
TXT / PDF / DOCX / SRT / VTT / JSON exports, accessibility, responsiveness.

## Phase 8 — Production readiness
Security review, S3 storage, monitoring, backups, deployment docs.
