# MeetScribe — AI Meeting Transcription Assistant

Turns meeting recordings into searchable transcripts with speaker diarization,
word-level timestamps, AI summaries, decisions, action items and grounded Q&A.

> **Status:** under active, phased development. See
> [docs/implementation-plan.md](docs/implementation-plan.md) for what is built and verified.

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 16 (App Router), TypeScript (strict), Tailwind v4, shadcn/ui, TanStack Query, Zustand |
| API | FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic |
| Data | PostgreSQL, Redis |
| Background | Celery (separate `default` and `transcription` queues) |
| Speech | WhisperX + pyannote.audio (transcription worker, Phase 3) |
| LLM | Provider-independent abstraction (Phase 5) |

## Repository layout

```text
frontend/         Next.js app
backend/          FastAPI app, Celery workers, Alembic migrations, tests
infrastructure/   Docker and helper scripts
docs/             Architecture, API, schema, setup, plan
```

## Quick start

See **[docs/setup-guide.md](docs/setup-guide.md)**. Short version (native):

```bash
cp .env.example .env               # set SECRET_KEY
infrastructure/scripts/dev-postgres.sh start
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
cd ../frontend && npm install && npm run dev   # http://localhost:3000 → register
```

Or: `docker compose up --build`.

## Backend at a glance (Phase 1)

- REST API under `/api/v1`: `auth` (register, login, refresh, logout, me), `users/me`
  (profile, password), `meetings` (CRUD, search, filter, sort, pagination), `health`.
- JWT access tokens + rotating refresh tokens in an HttpOnly cookie; Argon2id password hashing.
- Strict per-user ownership: other users' meetings are indistinguishable from non-existent ones.
- Responses: `{"success": true, "data", "message"}`; errors: `{"success": false, "error": {"code", ...}}`.
- API docs at http://localhost:8000/docs, `/redoc`, `/openapi.json`.
- Schema managed only by Alembic: `cd backend && .venv/bin/alembic upgrade head`.
- Tests: `cd backend && .venv/bin/pytest` (unit + integration against real Postgres and Redis).

## Frontend at a glance (Phase 2)

- Sign up, sign in, sign out; sessions persist across reloads (HttpOnly refresh cookie,
  in-memory access token, automatic refresh).
- Dashboard with real statistics and recent meetings; meetings list with server-side search,
  status filter, sorting and pagination; meeting details; create / edit / delete.
- Settings: profile, password, light/dark/system theme, system status.
- Responsive from phone to desktop. Tests: `cd frontend && npm test` (Vitest) and
  `npm run test:e2e` (Playwright, see the setup guide).

## Documentation

- [Architecture](docs/architecture.md)
- [API](docs/api-documentation.md)
- [Database schema](docs/database-schema.md)
- [Setup](docs/setup-guide.md)
- [Implementation plan](docs/implementation-plan.md)

## Third-party model access

- **pyannote.audio** diarization models are gated on Hugging Face: you must accept
  their terms and provide `HUGGINGFACE_TOKEN`. Without it, transcription will work
  but speakers will not be separated.
- **LLM features** need `LLM_PROVIDER`, `LLM_API_KEY` and `LLM_MODEL`. Transcript
  excerpts are sent to the configured provider; recordings are never uploaded to it.
