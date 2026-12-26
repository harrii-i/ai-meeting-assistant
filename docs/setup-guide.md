# Setup Guide

Two supported ways to run the stack locally: **native** (no Docker) or **Docker Compose**.

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11+ | 3.12 in Docker; 3.13 verified natively |
| Node.js | 22+ | npm 10+ |
| PostgreSQL | 14+ | Native option only (`initdb`, `pg_ctl` on PATH) |
| Redis | 6+ | Native option only |
| Docker + Compose v2 | — | Docker option only |
| FFmpeg (with `ffprobe`) | 6+ | Transcription worker and its tests (`brew install ffmpeg`); without it the pipeline tests are skipped |
| Disk | ~5 GB free | Only for real speech recognition: the ML venv (~3 GB) plus model downloads (~1 GB for `small`) |
| Hugging Face token | — | Only for speaker identification: see [Speech models](#speech-models-transcription-worker) |

## 1. Configure environment

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'   # paste into SECRET_KEY
```

The backend reads the root `.env` (and `backend/.env` if present). Next.js reads
`frontend/.env.local`:

```bash
echo "NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1" > frontend/.env.local
```

If ports 3000/8000 are already in use on your machine, pick others and keep
`CORS_ORIGINS` (backend) and `NEXT_PUBLIC_API_URL` (frontend) consistent.

## 2a. Native setup (no Docker)

```bash
# PostgreSQL: a project-local cluster on :5433 (data in .devdata/, trust auth, no password)
infrastructure/scripts/dev-postgres.sh start      # also creates meeting_assistant + meeting_assistant_test

# Redis: use any local Redis; the default .env uses db 1 (tests use db 15)
redis-cli ping

# Backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/alembic upgrade head                    # apply database migrations
.venv/bin/uvicorn app.main:app --reload --port 8000

# Celery worker (separate terminal)
cd backend
.venv/bin/celery -A app.workers.celery_app:celery_app worker -Q default --loglevel=INFO

# Transcription worker — processes uploaded recordings (separate terminal; needs FFmpeg).
# Quick start: TRANSCRIPTION_ENGINE=fake in .env gives a placeholder transcript with the main venv.
# Real speech recognition needs the ML venv: see "Speech models" below.
cd backend
.venv/bin/celery -A app.workers.celery_app:celery_app worker -Q transcription --concurrency=1 --loglevel=INFO

# Celery beat — schedules periodic tasks such as the daily refresh-token purge (separate terminal;
# optional in development, run exactly one in any shared deployment)
cd backend
.venv/bin/celery -A app.workers.celery_app:celery_app beat --loglevel=INFO

# Frontend (separate terminal)
cd frontend
npm install
npm run dev -- -p 3000
```

### Speech models (transcription worker)

The API and the tests never import the speech packages, so they live in a separate venv used
only by the transcription worker:

```bash
cd backend
python3.13 -m venv .venv-ml          # Python 3.10–3.13 (WhisperX)
.venv-ml/bin/pip install -r requirements-dev.txt -r requirements-worker-ml.txt

# With TRANSCRIPTION_ENGINE=whisperx (the default) in .env:
.venv-ml/bin/celery -A app.workers.celery_app:celery_app worker -Q transcription --concurrency=1 --loglevel=INFO
```

- **Models** download on the first job into the Hugging Face / torch caches (`~/.cache`): Whisper
  `WHISPER_MODEL` (default `small`, ~500 MB) and the alignment model for the detected language.
  On CPU use `WHISPER_COMPUTE_TYPE=int8`; with an NVIDIA GPU, `WHISPER_DEVICE=cuda` and
  `float16`. Expect roughly 0.3× real time for `small` on an Apple M2 CPU.
- **Speaker identification** needs a Hugging Face account: accept the terms of
  [`pyannote/speaker-diarization-community-1`](https://huggingface.co/pyannote/speaker-diarization-community-1),
  create a read token, and set `HUGGINGFACE_TOKEN` in `.env`. Without it, transcripts are
  produced without speakers and the stage shows as skipped.
- **Smoke test** (real models, macOS `say` voices): `.venv-ml/bin/pytest -m ml tests/ml`. It is
  excluded from the normal test run.
- **python.org Python on macOS** ships without CA certificates, so model downloads fail with
  `CERTIFICATE_VERIFY_FAILED`. Run "Install Certificates.command" from the Python folder in
  Applications, or `export SSL_CERT_FILE=$(.venv-ml/bin/python -m certifi)`.
- A torchcodec warning about FFmpeg at startup is harmless: audio reaches pyannote in memory.

Open http://localhost:3000 — you are sent to **Sign in**. Create an account on
**Register**; you land on the dashboard. **Settings → System** shows the API as Healthy
and PostgreSQL and Redis as Connected.

## 2b. Docker Compose

```bash
docker compose up --build
```

| Service | Host port |
|---|---|
| frontend | 3000 |
| backend | 8000 |
| postgres | 5433 |
| redis | 6380 |

Migrations run automatically via the one-shot `migrate` service before the API, worker and beat
(periodic-task scheduler) start. The `transcription-worker` image includes FFmpeg and the speech
packages (CPU torch); downloaded models are kept in the `speech-models` volume. For a quick try
without models, set `TRANSCRIPTION_ENGINE=fake` in `.env`.

> **Verification status:** the compose file and Dockerfiles have been syntax-checked
> but not yet executed — Docker was not available on the machine where Phase 0
> was built. The native setup above is fully verified.

## 3. Verify

```bash
curl -s localhost:8000/health | python3 -m json.tool       # {"status": "ok", ...}

# Celery round-trip (worker must be running)
cd backend && .venv/bin/python -c "from app.workers.tasks.system import ping; print(ping.delay().get(timeout=10))"
```

## 4. Checks

GitHub Actions (`.github/workflows/ci.yml`) runs all of the checks below on every pull request and
push to `main`, in four parallel jobs: backend, frontend, end-to-end and Docker Compose (build and
boot). To run them locally:

```bash
# Backend (needs the dev Postgres on :5433 and Redis running — tests use real services)
cd backend
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy app tests
.venv/bin/pytest                    # everything (unit + integration)
.venv/bin/pytest tests/unit         # fast, no services needed
.venv/bin/pytest tests/integration  # real Postgres (meeting_assistant_test) + Redis db 15

# Frontend
cd frontend
npm run lint && npm run typecheck   # ESLint + strict tsc
npm test                            # Vitest unit + component tests (jsdom, fetch mocked)
npm run build                       # production build
```

### End-to-end tests (Playwright)

E2E tests drive a real browser against a real API and **create users and meetings**, so run
them against a disposable database and dedicated ports (here API 8020, web 3020):

```bash
# 1. Disposable database, migrated
createdb -h localhost -p 5433 -U postgres meeting_assistant_e2e
cd backend
DATABASE_URL=postgresql+asyncpg://postgres@localhost:5433/meeting_assistant_e2e .venv/bin/alembic upgrade head

# 2. API for the E2E run (CORS for the E2E frontend; rate limit raised — the suite signs up many users)
DATABASE_URL=postgresql+asyncpg://postgres@localhost:5433/meeting_assistant_e2e \
CORS_ORIGINS=http://localhost:3020 REDIS_URL=redis://localhost:6379/14 RATE_LIMIT_AUTH_REQUESTS=10000 \
  .venv/bin/uvicorn app.main:app --port 8020

# 3. Transcription worker with the placeholder engine (needs FFmpeg; same database and Redis db)
DATABASE_URL=postgresql+asyncpg://postgres@localhost:5433/meeting_assistant_e2e \
REDIS_URL=redis://localhost:6379/14 TRANSCRIPTION_ENGINE=fake \
  .venv/bin/celery -A app.workers.celery_app:celery_app worker -Q transcription --concurrency=1

# 4. Frontend built against that API
cd ../frontend
NEXT_PUBLIC_API_URL=http://localhost:8020/api/v1 npm run build && npx next start -p 3020

# 5. Run (PW_CHANNEL=chrome uses installed Chrome; otherwise `npx playwright install chromium` once)
BASE_URL=http://localhost:3020 E2E_API_URL=http://localhost:8020/api/v1 PW_CHANNEL=chrome npm run test:e2e
```

Integration tests **drop and recreate** the schema of `meeting_assistant_test` (override with
`TEST_DATABASE_URL`); the suite refuses to run against a database whose name doesn't end in
`_test`, so the development database is never touched.

API docs while the backend runs: http://localhost:8000/docs, http://localhost:8000/redoc,
http://localhost:8000/openapi.json. Migration commands: see
[database-schema.md](database-schema.md#migrations).

## Troubleshooting

- **`SECRET_KEY must be set`** — the backend refuses to start without a ≥32-char key.
- **Health shows `database: error`** — check `DATABASE_URL` and that Postgres is
  listening (`pg_isready -h localhost -p 5433`).
- **"Can't reach MeetScribe" / "API unreachable"** — `NEXT_PUBLIC_API_URL` is baked in at build
  time; rebuild/restart the frontend after changing it, and make sure the frontend
  origin is listed in `CORS_ORIGINS` (exact scheme, host and port).
- **Signed out on every reload** — the refresh cookie isn't reaching the API. Frontend and API
  must be *same-site* (e.g. `localhost:3000` + `localhost:8000`, or `app.example.com` +
  `api.example.com`); for cross-site deployments set `REFRESH_COOKIE_SAMESITE=none` and
  `REFRESH_COOKIE_SECURE=true` (HTTPS). Mixing `localhost` and `127.0.0.1` makes them cross-site.
- **Processing fails with "Speech recognition isn't available on this server."** — the worker
  runs in a venv without the speech packages. Start it from `.venv-ml`, or set
  `TRANSCRIPTION_ENGINE=fake`.
- **A meeting stays "Queued"** — no transcription worker is consuming the `transcription` queue
  (it needs `-Q transcription`), or it uses a different `REDIS_URL` from the API.
- **`429 Too many attempts`** while testing — auth endpoints are rate limited per IP
  (`RATE_LIMIT_AUTH_REQUESTS`, default 10/min).
