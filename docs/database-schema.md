# Database Schema

PostgreSQL. All schema changes go through Alembic (`backend/migrations/`).
Initial revision: `12e4b1f8f72c_initial_schema`.

## Conventions

- **UUID primary keys** (`gen_random_uuid()` server default + Python-side `uuid4`).
- `created_at` / `updated_at` are `timestamptz` with `now()` defaults; `updated_at` bumps on every ORM update.
- **Enums** are `VARCHAR` + named `CHECK` constraints (not native PG enums) so new values are a simple migration.
- Constraint names are deterministic (`pk_`, `fk_`, `uq_`, `ix_`, `ck_` + table/columns).
- Child rows are removed by `ON DELETE CASCADE` from `meetings` / `users`. Optional references
  (speaker, source segment) use `ON DELETE SET NULL` and are indexed.
- Audio/video are **never** stored in the database — only storage keys (see Storage below).

## Entity relationships

```text
users ─┬─< refresh_tokens
       ├─< meetings ─┬─< processing_jobs
       │             ├─< speakers ──────────────┐
       │             ├─< transcript_segments >──┘ (speaker_id, SET NULL)
       │             │        └─< transcript_words
       │             ├── meeting_summaries (1:1)
       │             ├─< action_items  (→ speakers, → transcript_segments; SET NULL)
       │             └─< chat_messages
       └─< chat_messages
```

## Tables

Columns marked **(+)** were added beyond the original specification; the reason is given.

### users
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| email | varchar(320) | unique; `CHECK (email = lower(email))` — stored normalized |
| password_hash | varchar(255) | bcrypt (cost 12) |
| full_name | varchar(200) | |
| is_active **(+)** | bool | disable accounts without deleting data |
| created_at, updated_at | timestamptz | |

### refresh_tokens **(+)**
Needed for real logout, rotation and stolen-token detection.

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK → users (CASCADE) | indexed |
| token_hash | varchar(64) | SHA-256 of the opaque token; unique. Raw tokens are never stored |
| expires_at | timestamptz | |
| revoked_at | timestamptz null | |
| replaced_by_id | uuid FK → refresh_tokens null | set on rotation; distinguishes a benign concurrent refresh from replay |
| created_at | timestamptz | |

### meetings
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK → users (CASCADE) | owner |
| title | varchar(255) | |
| description | text null | |
| original_file_path | varchar(1024) null | storage **key** |
| processed_audio_path | varchar(1024) null | storage key |
| original_filename | varchar(255) null | display only — never trusted |
| file_size | bigint null | `>= 0` |
| duration | float null | seconds, `>= 0` |
| language | varchar(16) null | detected/confirmed language |
| requested_language **(+)** | varchar(16) null | user's choice at upload; NULL = auto-detect |
| expected_speakers **(+)** | smallint null | diarization hint, 1–20 |
| status | varchar(32) | `pending, uploading, queued, processing, transcribing, aligning, diarizing, summarizing, completed, failed, cancelled` (**cancelled** added for cancellation support) |
| processing_error | text null | |
| created_at, updated_at, completed_at | timestamptz | |

Indexes: `(user_id, created_at)`, `(user_id, status)`.

### processing_jobs
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| meeting_id | uuid FK → meetings (CASCADE) | |
| task_id | varchar(255) null | Celery task id; indexed |
| status | varchar(32) | `queued, running, completed, failed, cancelled` |
| current_stage | varchar(32) null | `validating, extracting_audio, normalizing, detecting_language, transcribing, aligning, diarizing, persisting, summarizing, extracting_action_items` |
| retry_count | int | `>= 0` |
| error_message | text null | |
| details **(+)** | jsonb | intermediate processing metadata (stage timings, model info) |
| started_at, completed_at, created_at | timestamptz | |

**Partial unique index** `uq_processing_jobs_active_per_meeting` on `meeting_id WHERE status IN ('queued','running')`
— the database itself prevents duplicate concurrent processing of a meeting.

### speakers
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| meeting_id | uuid FK → meetings (CASCADE) | |
| speaker_identifier | varchar(64) | stable diarization label (`SPEAKER_00`); unique per meeting |
| display_name | varchar(100) | user-editable |
| created_at, updated_at | timestamptz | |

### transcript_segments
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| meeting_id | uuid FK → meetings (CASCADE) | |
| speaker_id | uuid FK → speakers (SET NULL) null | indexed |
| segment_index **(+)** | int | explicit order; unique per meeting |
| start_time, end_time | float | seconds; `start >= 0`, `end >= start` |
| text | text | current (possibly edited) text |
| original_text **(+)** | text null | machine output preserved on first edit — edit traceability |
| confidence | float null | 0–1 |
| search_vector **(+)** | tsvector, generated | `to_tsvector('simple', text)`, GIN-indexed; transcript search & chat retrieval |
| created_at, updated_at | timestamptz | |

Indexes: `(meeting_id, start_time)` for playback sync / range loading; GIN on `search_vector`.

### transcript_words
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| segment_id | uuid FK → transcript_segments (CASCADE) | |
| word_index **(+)** | int | order within segment; unique per segment |
| word | text | |
| start_time, end_time | float null | null when the aligner couldn't place the token |
| confidence | float null | 0–1 |

### meeting_summaries
One per meeting (`meeting_id` unique). `executive_summary` text; `key_points`, `decisions`,
`unresolved_questions` are JSONB arrays (structured items with transcript references).
**(+)** `llm_provider`, `llm_model` record provenance.

### action_items
`description`, `assigned_speaker_id` (→ speakers, SET NULL), `deadline`, `status`
(`pending, in_progress, completed`), `source_segment_id` (→ transcript_segments, SET NULL).
`deadline` is **free text exactly as stated** in the meeting ("by Friday") — never converted
into an invented calendar date.

### chat_messages
`meeting_id`, `user_id`, `role` (`user, assistant`), `content`, `citations` (JSONB array of
segment references with timestamps). Indexed on `(meeting_id, created_at)`.

## Storage keys

Files live in the storage backend under `meetings/<meeting_id>/…`. Deleting a meeting removes
its rows (cascade) and then everything under that prefix.

## Retention

- Meeting deletion is a **hard delete** of rows and files.
- Deleting a user cascades to all of their meetings, transcripts and chat history.
- Expired/revoked refresh tokens are inert; a periodic cleanup task is planned (Phase 8).
