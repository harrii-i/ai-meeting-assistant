# API Documentation

Base path: `/api/v1`. Interactive docs: **`/docs`** (Swagger UI) and **`/redoc`**; schema at
**`/openapi.json`**. The OpenAPI schema is generated from the code, so it is the authoritative
reference; this page summarizes conventions and behavior.

## Conventions

### Authentication

`Authorization: Bearer <access_token>` on every protected endpoint.

- **Access token**: JWT (HS256), 15 minutes by default (`ACCESS_TOKEN_EXPIRE_MINUTES`). Claims:
  `sub` (user id), `type: "access"`, `iat`, `exp`, `jti`.
- **Refresh token**: opaque random string (only its SHA-256 hash is stored), 14 days by default,
  **rotated on every use**. Delivered as an `HttpOnly` cookie `refresh_token`, `Path=/api/v1/auth`,
  `SameSite=Lax`, `Secure` when `REFRESH_COOKIE_SECURE=true` (required in production).
  Non-browser clients may instead send `{"refresh_token": "..."}` in the body of `/auth/refresh`
  and `/auth/logout`.

### Response envelope

Successful JSON responses:

```json
{
  "success": true,
  "data": { "id": "0b6f…", "title": "Product Planning Meeting" },
  "message": "Meeting created successfully"
}
```

`message` is `null` when there is nothing to say (e.g. plain reads). `DELETE` returns **204 with no
body**. `/health` is **not** wrapped (it is an infrastructure probe).

Errors:

```json
{
  "success": false,
  "error": {
    "code": "MEETING_NOT_FOUND",
    "message": "Meeting not found",
    "details": null,
    "request_id": "9f2c…"
  }
}
```

Clients should branch on `code` (stable, `UPPER_SNAKE_CASE`), never on `message`. Internal
exception details are never returned. Every response carries `X-Request-ID` (echoed if the client
sent a valid one) so errors can be matched to server logs.

| Status | Codes |
|---|---|
| 400 | `BAD_REQUEST`, `INVALID_CURRENT_PASSWORD`, `PASSWORD_UNCHANGED` |
| 401 | `NOT_AUTHENTICATED`, `INVALID_ACCESS_TOKEN`, `ACCESS_TOKEN_EXPIRED`, `ACCOUNT_UNAVAILABLE`, `INVALID_CREDENTIALS`, `REFRESH_TOKEN_MISSING`, `INVALID_REFRESH_TOKEN`, `REFRESH_TOKEN_REVOKED`, `REFRESH_TOKEN_EXPIRED` — all with `WWW-Authenticate: Bearer` |
| 403 | `ACCOUNT_INACTIVE` |
| 404 | `NOT_FOUND` (unknown route), `MEETING_NOT_FOUND` — also for meetings owned by another user |
| 405 | `METHOD_NOT_ALLOWED` |
| 409 | `EMAIL_ALREADY_REGISTERED`, `MEETING_PROCESSING` |
| 422 | `VALIDATION_ERROR` — `details` is a list of `{loc, message, type}`; submitted values are never echoed |
| 429 | `RATE_LIMITED` — with `Retry-After` header and `details.retry_after` |
| 500 | `INTERNAL_SERVER_ERROR` |

**Unknown fields are rejected.** Request bodies (and the meeting list's query string) reject
unrecognized fields with 422. This is how protected fields (`status`, `is_active`, storage paths,
`user_id`, …) are kept out of client control.

### Pagination

`?page=1&page_size=20` (`page` ≥ 1, `page_size` 1–100). Paginated `data`:

```json
{ "items": [ ... ], "total": 42, "page": 1, "page_size": 20, "pages": 3 }
```

## Health

| Method | Path | Description |
|---|---|---|
| GET | `/health` (also `/api/v1/health`) | 200 when PostgreSQL and Redis respond; 503 with per-dependency status otherwise |

## Auth — `/api/v1/auth`

`register`, `login`, `refresh` (and `POST /users/me/password`) are rate limited per client IP
(default 10 requests / 60 s).

| Method | Path | Auth | Body | Success |
|---|---|---|---|---|
| POST | `/auth/register` | — | `{email, password, full_name}` | 201 `AuthSession` + refresh cookie |
| POST | `/auth/login` | — | `{email, password}` | 200 `AuthSession` + refresh cookie |
| POST | `/auth/refresh` | refresh cookie (or body) | `{refresh_token?}` | 200 `AuthSession` + **rotated** cookie |
| POST | `/auth/logout` | refresh cookie (or body) | `{refresh_token?}` | 200 message; revokes the token, clears the cookie (idempotent) |
| GET | `/auth/me` | Bearer | — | 200 `UserRead` |

```json
// AuthSession (inside "data")
{
  "access_token": "eyJhbGciOi…",
  "token_type": "bearer",
  "expires_in": 900,
  "user": { "id": "…", "email": "user@example.com", "full_name": "Example User",
            "is_active": true, "created_at": "…", "updated_at": "…" }
}
```

**Example — register**

```http
POST /api/v1/auth/register
Content-Type: application/json

{"email": "user@example.com", "password": "SecurePassword123!", "full_name": "Example User"}
```

**Rules**

- Emails are trimmed and lower-cased before storage and lookup (case-insensitive uniqueness).
- Passwords: 8–128 characters, at least one letter and one digit, no leading/trailing whitespace.
  Hashed with **Argon2id**.
- Login returns the same `401 INVALID_CREDENTIALS` for an unknown email, a wrong password and a
  deactivated account, and always performs a hash verification, so neither the body nor the
  timing reveals whether an account exists.
- Registration does reveal an existing email (`409 EMAIL_ALREADY_REGISTERED`); this is inherent
  to sign-up and is mitigated by rate limiting.

**Refresh-token reuse.** Presenting a token that was already *rotated* returns 401. If it was
rotated more than 10 seconds earlier, this is treated as theft and **all** of the user's sessions
are revoked. Within 10 seconds it is treated as a benign race between tabs. Tokens revoked by
logout or a password change are simply rejected (no mass revocation).

**Logout** revokes only that session's refresh token. Access tokens are stateless and remain
valid until they expire (≤ 15 min); clients must discard them.

## Users — `/api/v1/users`

| Method | Path | Body | Success |
|---|---|---|---|
| GET | `/users/me` | — | 200 `UserRead` |
| PATCH | `/users/me` | `{full_name?}` | 200 `UserRead` |
| POST | `/users/me/password` | `{current_password, new_password}` | 200 `AuthSession` + new refresh cookie |

- `PATCH /users/me` accepts only editable profile fields. Sending `id`, `email`, `is_active`,
  `password`, `password_hash`, … returns `422 VALIDATION_ERROR`. Email changes are not supported
  yet (they need an email-verification flow).
- `POST /users/me/password` verifies the current password, stores the new hash, **revokes every
  refresh token of the user** (signing out other devices) and returns a fresh session for the caller.

## Meetings — `/api/v1/meetings`

All endpoints require a Bearer token and only ever touch the caller's meetings. Another user's
meeting yields **`404 MEETING_NOT_FOUND`**, identical to a non-existent id. A malformed UUID in the
path yields `422`.

| Method | Path | Success |
|---|---|---|
| POST | `/meetings` | 201 `MeetingRead` (`status: "pending"`) |
| GET | `/meetings` | 200 `Page[MeetingListItem]` |
| GET | `/meetings/stats` | 200 `MeetingStats` |
| GET | `/meetings/{meeting_id}` | 200 `MeetingRead` |
| PATCH | `/meetings/{meeting_id}` | 200 `MeetingRead` |
| DELETE | `/meetings/{meeting_id}` | 204, no body |
| POST | `/meetings/{meeting_id}/upload` | 202 `MeetingRead` (`status: "queued"`) |

**Create**

```http
POST /api/v1/meetings
Authorization: Bearer <token>
Content-Type: application/json

{"title": "Product Planning Meeting", "description": "Discussion about upcoming product releases", "language": "auto"}
```

- `title`: 1–255 characters (trimmed). `description`: ≤ 5000 characters.
- `language`: ISO 639 code (`en`, `pt-BR`, `yue`); `"auto"`, `""` or omitted = auto-detect
  (stored as `requested_language: null`).
- `expected_speakers` (optional): 1–20, a hint for diarization.

**List** — `GET /api/v1/meetings?page=1&page_size=10&status=completed&search=planning`

| Parameter | Default | Values |
|---|---|---|
| `page` | 1 | ≥ 1 |
| `page_size` | 20 | 1–100 |
| `search` | — | case-insensitive substring of title **or** description; `%` and `_` match literally |
| `status` | — | any `MeetingStatus`; repeat to match several (`?status=queued&status=processing`) |
| `sort_by` | `created_at` | `created_at`, `updated_at`, `title` (case-insensitive) |
| `sort_order` | `desc` | `asc`, `desc` |

Results are ordered with the meeting id as a tie-breaker, so pages never overlap.

**Stats** — `GET /api/v1/meetings/stats`: dashboard aggregates over the caller's meetings, computed
in one query.

```json
{"total": 12, "completed": 7, "in_progress": 2, "failed": 1, "total_duration_seconds": 15840.5}
```

- `in_progress`: `uploading, queued, processing, transcribing, aligning, diarizing, summarizing`.
- `total_duration_seconds`: sum of all recording durations; `0` until a recording has been processed.

**Update** — partial: only fields present are changed; `null` clears optional fields. Editable:
`title`, `description`, `language`, `expected_speakers`. `status`, file metadata, storage paths
and timestamps are system-managed and rejected (422). Changing `language`/`expected_speakers`
while the recording is in the pipeline returns `409 MEETING_PROCESSING`.

**Delete** — hard-deletes the meeting and every dependent row (transcript, speakers, summary,
action items, chat, processing jobs), then removes the meeting's stored files. If the inline file
cleanup fails, it is handed to a retrying background task (`storage.delete_prefix`); the API still
returns 204 because the meeting is already gone and its files are unreachable.

**Upload** — `POST /api/v1/meetings/{meeting_id}/upload`, `multipart/form-data` with one part, `file`.

```bash
curl -X POST http://localhost:8000/api/v1/meetings/<id>/upload \
  -H "Authorization: Bearer <token>" -F "file=@standup.m4a"
```

- Accepted: `.aac .flac .m4a .mkv .mov .mp3 .mp4 .oga .ogg .opus .wav .webm`. The extension, the
  MIME type (`audio/*`, `video/*` or generic) **and** the file's first bytes must agree; the
  contents are checked, not just the name.
- Size limit `MAX_UPLOAD_SIZE_MB` (default 500). A `Content-Length` over the limit is rejected
  before the body is read; the limit is enforced again while the file is stored.
- Allowed while the meeting is `pending`, `failed` or `cancelled`. Uploading again replaces the
  earlier recording and clears anything derived from it (duration, detected language, error).
- On success the file is stored under a generated key, a `processing_jobs` row is created and the
  `transcription.process_meeting` task is queued; the meeting becomes `queued`.

| Status | Code | When |
|---|---|---|
| 404 | `MEETING_NOT_FOUND` | Unknown meeting or someone else's |
| 409 | `MEETING_PROCESSING` | The recording is already queued or being processed |
| 409 | `RECORDING_ALREADY_PROCESSED` | The meeting is `completed`; create a new meeting instead |
| 411 | `LENGTH_REQUIRED` | No `Content-Length` header (chunked bodies are refused) |
| 413 | `RECORDING_TOO_LARGE` | Over the limit; `details.max_bytes` |
| 415 | `UNSUPPORTED_RECORDING_FORMAT` | Unknown extension, non-media MIME type, empty file or contents that don't match the extension; `details.accepted_extensions` |
| 422 | `VALIDATION_ERROR` | No `file` part (`loc: ["body", "file"]`) |
| 503 | `PROCESSING_UNAVAILABLE` | Stored, but the task couldn't be queued; the meeting is `failed` and can be uploaded again |

**`MeetingRead`**: `id, title, description, original_filename, file_size, duration, language,
requested_language, expected_speakers, status, processing_error, has_recording, created_at,
updated_at, completed_at`. Storage paths and the owner id are never exposed.

**`MeetingListItem`** adds `speaker_count`, `action_item_count` and `summary_preview` (first 280
characters of the executive summary) for dashboard cards.

**`MeetingStatus`**: `pending, uploading, queued, processing, transcribing, aligning, diarizing,
summarizing, completed, failed, cancelled`.

## Frontend integration

The web app calls the API only through `frontend/services/api-client.ts`:

| Frontend service | Endpoints |
|---|---|
| `auth-service.ts` | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`; `GET /auth/me` |
| `user-service.ts` | `GET`/`PATCH /users/me`, `POST /users/me/password` |
| `meeting-service.ts` | `GET /meetings`, `GET /meetings/stats`, `POST /meetings`, `GET`/`PATCH`/`DELETE /meetings/{id}`, `POST /meetings/{id}/upload` |
| `health.ts` | `GET /health` (Settings → System) |

- Every request uses `credentials: "include"` (the refresh cookie) and a 15 s timeout.
- `ACCESS_TOKEN_EXPIRED` triggers one shared refresh and a retry; other 401s are surfaced.
- 422 `details` with `loc: ["body", <field>]` are shown next to the matching form field.
- Dashboard statistics (counts and recorded time) come from one `GET /meetings/stats` request.
- Uploads go through `apiUpload` (XMLHttpRequest, for upload progress): no timeout, cancellable,
  and the same one-time refresh on `ACCESS_TOKEN_EXPIRED`.

## Coming in later phases

Processing (`/status`, `/retry`, `/cancel`, SSE stream), transcripts, speakers, audio streaming
(rest of Phase 3), summaries, action items, chat and export.
