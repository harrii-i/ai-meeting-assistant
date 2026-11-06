# API Documentation

Base path: `/api/v1`. Interactive docs: `/docs` (Swagger UI) and `/redoc`; schema at `/api/v1/openapi.json`.

## Conventions

**Authentication.** `Authorization: Bearer <access_token>`. Access tokens are JWTs (HS256, 15 min
by default). Refresh tokens are opaque, rotate on every use, and are delivered as an **httpOnly
cookie** scoped to `/api/v1/auth` (non-browser clients may send `{"refresh_token": "..."}` instead).

**Errors.** Every error uses one shape:

```json
{"error": {"code": "not_found", "message": "Meeting not found", "details": null, "request_id": "9f2c…"}}
```

| Status | `code` |
|---|---|
| 401 | `unauthorized` (with `WWW-Authenticate: Bearer`) |
| 404 | `not_found` — also returned for resources owned by another user |
| 409 | `conflict` |
| 422 | `validation_error` — `details` is a list of `{loc, message, type}` |
| 429 | `rate_limited` — with `Retry-After` header |
| 500 | `internal_error` |

Every response carries `X-Request-ID` (echoed if the client sent a valid one).

**Pagination.** `?page=1&page_size=20` (max 100) →
`{"items": [...], "total": 42, "page": 1, "page_size": 20, "pages": 3}`.

## Health

| Method | Path | Description |
|---|---|---|
| GET | `/health` (also `/api/v1/health`) | 200 when PostgreSQL and Redis respond; 503 with per-dependency status otherwise |

## Auth

Register, login and refresh are rate limited per client IP (default 10 requests / 60 s).

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/auth/register` | `{email, password, full_name}` | 201 `AuthResponse` + refresh cookie |
| POST | `/auth/login` | `{email, password}` | 200 `AuthResponse` + refresh cookie |
| POST | `/auth/refresh` | cookie (or `{refresh_token}`) | 200 `AuthResponse` + **rotated** cookie |
| POST | `/auth/logout` | cookie (or `{refresh_token}`) | 204, revokes token and clears cookie (idempotent) |
| GET | `/auth/me` | — | 200 `UserRead` |

`AuthResponse = {access_token, token_type: "bearer", expires_in, user: {id, email, full_name, created_at}}`

Password rules: 8+ characters, at most 72 bytes (bcrypt limit — rejected, never truncated), at least
one letter and one digit, no leading/trailing whitespace. Emails are case-insensitive.

Refresh-token reuse: presenting an already-rotated token returns 401. If it was rotated more than
10 seconds earlier this is treated as theft and **all** of the user's sessions are revoked; within
10 seconds it's treated as a benign race between tabs.

## Meetings

All endpoints require authentication and only ever touch the caller's meetings.

| Method | Path | Description |
|---|---|---|
| POST | `/meetings` | Create. `{title, description?, language?, expected_speakers?}` → 201 `MeetingRead` (`status: "pending"`) |
| GET | `/meetings` | List. Query: `page`, `page_size`, `q` (title/description, case-insensitive), `status` (repeatable), `sort` = `newest` \| `oldest` \| `title` → `Page[MeetingListItem]` |
| GET | `/meetings/{id}` | `MeetingRead` |
| PATCH | `/meetings/{id}` | Partial update of `title`, `description`, `language`, `expected_speakers`. `null` clears optional fields. Changing `language`/`expected_speakers` while processing → 409 |
| DELETE | `/meetings/{id}` | 204. Hard-deletes the meeting, all dependent rows, and its stored files |

`language` is an ISO 639 code (`en`, `pt-BR`); omit it for automatic detection. `expected_speakers` is 1–20.

`MeetingRead` fields: `id, title, description, original_filename, file_size, duration, language,
requested_language, expected_speakers, status, processing_error, has_recording, created_at,
updated_at, completed_at`. Storage paths and owner IDs are never exposed.

`MeetingListItem` adds `speaker_count`, `action_item_count` and `summary_preview` (first 280
characters of the executive summary) for dashboard cards.

## Coming in later phases

Upload (`/meetings/{id}/upload`), processing (`/process`, `/status`, `/retry`, `/cancel`, SSE stream),
transcripts, speakers, summaries, action items, chat and export.
