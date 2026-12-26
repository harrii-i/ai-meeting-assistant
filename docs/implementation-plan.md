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
- [x] Docker Compose + Dockerfiles (built and booted in CI since the hardening step)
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
- ~~Docker Compose files are syntax-checked but not executed here~~ — now built and booted in CI.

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

## Hardening before Phase 3 ✅

- [x] `GET /meetings/stats`: dashboard counts and total recorded time in one query (replaces three
      list requests); "Recorded time" card shows real data once durations exist
- [x] Daily purge of expired refresh tokens (`auth.purge_expired_refresh_tokens`, batched), Celery
      beat process (native + Compose), index on `refresh_tokens.expires_at` (migration `b7d42e9a1c35`)
- [x] Verified locally: 159 backend tests, 65 Vitest, 16 Playwright E2E; purge run through a real
      worker; beat loads the schedule
- [x] CI (`.github/workflows/ci.yml`: backend, frontend, E2E, Docker Compose build + boot) — green
      on GitHub (PR #2). Its first run caught a missing runtime dependency: kombu's Redis transport
      imports `packaging`, which only dev installs had (via pytest), so the worker and beat
      containers crashed on start; `packaging` is now in `requirements.txt`. This was also the first
      real execution of the Compose stack.

## Phase 3 — Transcription engine

Goal: upload a recording and get back a timestamped, speaker-labelled transcript, with live
progress, cancel and retry. Out of scope: playback sync and editing (Phase 4), summaries (Phase 5).

Built in five slices. Each one ships on its own branch, with tests and a green CI run, before
the next starts.

### Prerequisites

- [x] Disk space: 54 GB free (the blocker in the 2026-11-07 assessment is resolved)
- [x] FFmpeg with shared libraries: `brew install ffmpeg` (9.1 installed. pyannote's
      `torchcodec` can't load it, which doesn't matter: the worker passes audio in memory)
- [ ] Hugging Face: accept the terms of `pyannote/speaker-diarization-community-1`, set
      `HUGGINGFACE_TOKEN` in `.env` (needed for slice 3.4 only)

### Decisions

| Question | Decision | Why |
|---|---|---|
| Where ffprobe runs | In the worker (`validating` stage), not the API | Keeps FFmpeg out of the API image; the API checks size and file signature only |
| Worker shape | One Celery task `process_meeting(job_id)` on the `transcription` queue, concurrency 1, models loaded once per process | 8 GB RAM, CPU only: one transcription at a time |
| Stale or duplicate tasks | Every write checks that the job is still `running` and matches the task's `job_id`; redelivered tasks restart from the first unfinished stage | `acks_late` redelivers on worker loss; the partial unique index already blocks two active jobs |
| Cancellation | Cooperative: the job is marked `cancelled`, the worker checks between stages and stops; plus a Celery revoke for queued tasks | Killing a process mid-inference can leave partial rows |
| Live status | Worker publishes stage changes to Redis pub/sub; the API relays them as SSE; the browser reads the stream with `fetch` (not `EventSource`) | `EventSource` can't send the `Authorization` header and the access token lives in memory |
| SSE fallback | Polling `GET /status` every 3 s when the stream drops | Proxies and sleeping laptops break long-lived connections |
| No Hugging Face token | Diarization is skipped and the job still completes with unlabelled segments | Transcription is useful without speakers |
| ML in CI | CI uses a fake transcriber/diarizer behind the same interface; a real-model smoke test on a short clip runs locally only (`pytest -m ml`) | Model downloads and CPU inference are too slow and heavy for every PR |
| ML image | Separate `Dockerfile.worker` with CPU-only torch; the API image stays ML-free | Matches the queue split already in place |

### 3.1 Upload ✅

- [x] `POST /meetings/{id}/upload` (multipart, streamed through `storage.save` with the size limit);
      allowed formats by extension, MIME type **and** file signature; replace allowed only when no
      job is active (`pending`, `failed`, `cancelled`; `completed` → `409 RECORDING_ALREADY_PROCESSED`).
      `Content-Length` checked before the body is read; no DB transaction held during the upload
- [x] Creates a `processing_jobs` row and enqueues `transcription.process_meeting` by name after
      commit; if enqueueing fails the job and meeting are marked failed and `503
      PROCESSING_UNAVAILABLE` is returned. Meeting status `pending` → `queued`
- [x] Upload page replaces the "coming soon" state: drag-and-drop, title (filled from the file
      name), language, expected speakers; upload progress and cancel via `XMLHttpRequest`
      (`apiUpload`); the meeting page shows an upload card while `pending`/`failed`/`cancelled`
- [x] Tests: 38 unit (formats, filenames) + 23 integration (size limits, signatures, ownership,
      state conflicts, replace, enqueue failure, real message on the Redis queue); 13 Vitest (upload
      client incl. refresh and cancel, validation, form, meeting panel); 2 E2E. Verified locally:
      220 backend, 78 Vitest, 18 Playwright

### 3.2 Processing engine (FFmpeg, no ML) ✅

- [x] Transcription worker: `transcription.process_meeting(job_id)` runs `JobRunner`
      (`app/processing/pipeline.py`) — stages in order, `current_stage`, per-stage state, timings
      and facts in `details.stages`, `started_at` (per attempt) / `completed_at`
- [x] `validating`: ffprobe — has an audio stream, duration > 0 and ≤
      `MAX_RECORDING_DURATION_MINUTES`; sets `meetings.duration` (lights up "Recorded time")
- [x] `extracting_audio` + `normalizing`: ffmpeg → 16 kHz mono WAV at
      `meetings/<id>/processed/<run_id>.wav`; silent recordings (peak ≤ −60 dBFS) fail; quiet ones are
      raised to a −1 dBFS peak (≤ +30 dB)
- [x] Stage → meeting status mapping; failures set `failed` + a user-safe `processing_error`
      (specific for no audio / silent / unreadable / too long, generic otherwise)
- [x] Speech engine and diarizer interfaces; `TRANSCRIPTION_ENGINE=fake` placeholder engine;
      `persisting` replaces segments, words and speakers in one transaction (moved here from 3.3)
- [x] Job ownership via `run_id` checked under row locks at every stage boundary: cancelled,
      deleted or taken-over runs stop without writing; redelivered jobs reuse the normalized audio
- [x] `GET /meetings/{id}/status`, `POST /meetings/{id}/retry`, `POST /meetings/{id}/cancel`
- [x] Beat task `processing.fail_stuck_jobs` (every 15 min, skips rows a live worker holds)
- [x] Redis `visibility_timeout` above the task time limit (otherwise long jobs are re-delivered
      to a second worker after 1 h)
- [x] `Dockerfile.worker` (FFmpeg) + `transcription-worker` Compose service; CI installs FFmpeg for
      the backend job and checks the new container is running
- [x] Tests: 25 integration with real FFmpeg on generated media — full pipeline, video input,
      gain and its cap, no audio / corrupt / silent / too long, unavailable engine, unexpected
      error, speaker labels, cancel mid-stage, cancelled while queued, duplicate delivery, crash +
      redelivery, takeover, meeting deleted mid-run, status/retry/cancel rules, Celery task, reaper.
      Verified locally: 245 backend tests; a real Celery worker processed an HTTP upload end to end
- [ ] Verified in CI (Docker image build and boot of `transcription-worker` included)

### 3.3 Transcription and alignment (WhisperX) ✅

- [x] `requirements-worker-ml.txt` (whisperx 3.8.6, pyannote.audio 4.2.0, torch 2.8.0; CPU torch
      in the worker image); separate local venv for the ML worker (`backend/.venv-ml`)
- [x] Speech engine interface; WhisperX implementation (`WHISPER_MODEL`, `_DEVICE`,
      `_COMPUTE_TYPE`), models loaded on first use and cached per worker process. Uses
      `requested_language` or detects and stores `meetings.language`
- [x] Alignment for word timestamps; words the aligner can't place keep `NULL` times. No
      alignment model for the language (or it can't be downloaded) → stage skipped with a reason,
      segments kept
- [x] `GET /meetings/{id}/transcript` (segments with words)
- [x] Local smoke test (`speech_models.WhisperXEngine` on a 12 s two-voice clip, Apple Silicon
      CPU, `small`/`int8`): 3.4 s transcription + 0.5 s alignment with models loaded, about
      0.3× real time. The first run took 45 s including model downloads. Output was correct,
      including "$12,000" with word times.

### 3.4 Diarization (pyannote) ✅

- [x] pyannote `speaker-diarization-community-1`. `expected_speakers` is passed as the exact
      speaker count, and 1 skips the model and labels everything as one speaker. Without
      `HUGGINGFACE_TOKEN` the stage is skipped with a reason; a model that can't load (bad
      token, terms not accepted) is also skipped, not failed
- [x] Speakers assigned per segment by the most overlap, or the nearest turn when none overlaps.
      Labels are renumbered by first appearance, so "Speaker 1" speaks first. Words carry no
      speaker (no column).
- [x] `GET /meetings/{id}/speakers`
- [x] Tests: speaker assignment, engine selection, no-token path, model-load failure → skipped
- [x] Real diarization verified (`pytest -m ml`, 2026-12-26): three turns from two synthetic
      voices come out as Speaker 1 / Speaker 2 / Speaker 1. With only ~3.5 s of speech from a
      voice, pyannote merged the two voices into one speaker, so very short recordings may get a
      single speaker. torchcodec doesn't load against FFmpeg 9 on macOS, which is harmless because
      audio is passed in memory

### 3.5 Live status and processing UI ✅

- [x] Worker publishes a notice to Redis on every change; `GET /meetings/{id}/events` (SSE, owner
      only) re-reads the database on each notice and every 15 s, and ends once processing settles
- [x] Meeting page: live stage list, cancel and retry buttons, failure message. The stream is read
      with fetch (to send the Authorization header), reconnects with backoff, and falls back to
      polling every 3 s after three failures
- [x] Transcript tab enabled with a read-only transcript, speakers, and audio; timestamps seek
      (playback sync and editing are Phase 4)
- [x] `GET /meetings/{id}/audio`: streaming of the processed audio with `Range` support. Access
      is by a one-hour media token in the URL (`POST /audio-url`), because `<audio>` can't send
      headers
- [x] E2E: upload → live progress → transcript with playable audio (fake engine), failure and
      retry. Cancel is covered by component and API tests, since the fake worker finishes too
      fast to cancel from a browser
- [x] Docs: architecture, API and setup guide (FFmpeg, Hugging Face, ML venv) updated
- [ ] Verified in CI (e2e job now runs a fake-engine worker; the Docker job builds the ML image)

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
