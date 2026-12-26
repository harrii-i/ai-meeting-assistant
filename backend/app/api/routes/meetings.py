import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, StreamingResponse
from starlette.datastructures import UploadFile

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.database import DbSession
from app.api.dependencies.services import (
    MeetingServiceDep,
    ProcessingServiceDep,
    RecordingServiceDep,
    TranscriptServiceDep,
)
from app.core.database import SessionLocal
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.redis import get_redis
from app.core.security import TokenError, TokenExpiredError, decode_media_token
from app.repositories.user import UserRepository
from app.schemas.common import ApiResponse, Page, error_responses, ok
from app.schemas.meeting import (
    MeetingCreate,
    MeetingListItem,
    MeetingListParams,
    MeetingRead,
    MeetingStats,
    MeetingUpdate,
)
from app.schemas.processing import ProcessingStatusRead
from app.schemas.transcript import AudioUrlRead, SpeakerRead, TranscriptRead
from app.services.events import status_events
from app.services.media_formats import ACCEPTED_EXTENSIONS
from app.services.processing import ProcessingService

router = APIRouter(prefix="/meetings", tags=["meetings"], responses=error_responses(401, 403))

_OWNERSHIP_NOTE = (
    " Only the owner can access a meeting: another user's meeting returns `404 MEETING_NOT_FOUND`, "
    "exactly like a meeting that does not exist."
)


@router.post(
    "",
    response_model=ApiResponse[MeetingRead],
    status_code=status.HTTP_201_CREATED,
    summary="Create a meeting",
    description="Creates a meeting owned by the caller with status `pending`. Recordings are attached in a "
    "later step (upload endpoint, Phase 3).",
    responses=error_responses(422),
)
async def create_meeting(
    data: MeetingCreate, user: CurrentUser, meetings: MeetingServiceDep
) -> ApiResponse[MeetingRead]:
    meeting = await meetings.create(user, data)
    return ok(MeetingRead.model_validate(meeting), "Meeting created successfully")


@router.get(
    "",
    response_model=ApiResponse[Page[MeetingListItem]],
    summary="List, search, filter and sort your meetings",
    description="Paginated list of the caller's meetings. `search` matches title or description "
    "(case-insensitive); `status` may be repeated (`?status=queued&status=processing`); sort with "
    "`sort_by` (`created_at`, `updated_at`, `title`) and `sort_order` (`asc`, `desc`). Unknown query "
    "parameters are rejected.",
    responses=error_responses(422),
)
async def list_meetings(
    params: Annotated[MeetingListParams, Query()], user: CurrentUser, meetings: MeetingServiceDep
) -> ApiResponse[Page[MeetingListItem]]:
    return ok(await meetings.list(user, params))


# Registered before "/{meeting_id}" so "stats" is never parsed as a meeting id.
@router.get(
    "/stats",
    response_model=ApiResponse[MeetingStats],
    summary="Dashboard statistics for your meetings",
    description="Counts of all, completed, in-progress and failed meetings, plus the total recorded duration "
    "in seconds, computed in one query over the caller's meetings only. `in_progress` covers every status from "
    "`uploading` through `summarizing`.",
)
async def meeting_stats(user: CurrentUser, meetings: MeetingServiceDep) -> ApiResponse[MeetingStats]:
    return ok(await meetings.stats(user))


@router.get(
    "/{meeting_id}",
    response_model=ApiResponse[MeetingRead],
    summary="Get a meeting",
    description="Returns one meeting." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 422),
)
async def get_meeting(
    meeting_id: uuid.UUID, user: CurrentUser, meetings: MeetingServiceDep
) -> ApiResponse[MeetingRead]:
    return ok(MeetingRead.model_validate(await meetings.get(user, meeting_id)))


@router.patch(
    "/{meeting_id}",
    response_model=ApiResponse[MeetingRead],
    summary="Update meeting details",
    description="Partial update of `title`, `description`, `language` and `expected_speakers`. Status, file "
    "and storage fields are system-managed and rejected. `language`/`expected_speakers` cannot change while "
    "the recording is being processed (`409 MEETING_PROCESSING`)." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 409, 422),
)
async def update_meeting(
    meeting_id: uuid.UUID, data: MeetingUpdate, user: CurrentUser, meetings: MeetingServiceDep
) -> ApiResponse[MeetingRead]:
    meeting = await meetings.update(user, meeting_id, data)
    return ok(MeetingRead.model_validate(meeting), "Meeting updated successfully")


@router.delete(
    "/{meeting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a meeting and all its data and files",
    description="Permanently deletes the meeting, all dependent rows (transcript, speakers, summary, action "
    "items, chat, jobs) and its stored files. Returns `204` with no body." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 422),
)
async def delete_meeting(meeting_id: uuid.UUID, user: CurrentUser, meetings: MeetingServiceDep) -> Response:
    await meetings.delete(user, meeting_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{meeting_id}/upload",
    response_model=ApiResponse[MeetingRead],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload the meeting's recording and queue it for processing",
    description="Multipart upload with one part, `file`. Accepted formats: "
    + ", ".join(f"`{ext}`" for ext in ACCEPTED_EXTENSIONS)
    + ". The extension, the MIME type and the file's signature must agree (`415 UNSUPPORTED_RECORDING_FORMAT`). "
    "Files larger than `MAX_UPLOAD_SIZE_MB` are rejected with `413 RECORDING_TOO_LARGE`, before upload when the "
    "`Content-Length` header already exceeds it. Allowed while the meeting is `pending`, `failed` or `cancelled`; "
    "uploading again replaces the earlier recording. Returns the meeting with status `queued`. "
    "`409 MEETING_PROCESSING` while a recording is being processed, `409 RECORDING_ALREADY_PROCESSED` once it is "
    "`completed`, `503 PROCESSING_UNAVAILABLE` if the file was stored but processing couldn't be queued (the meeting "
    "is then `failed`)." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 409, 411, 413, 415, 422, 503),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary", "description": "The recording"}},
                    }
                }
            },
        }
    },
)
async def upload_recording(
    meeting_id: uuid.UUID, request: Request, user: CurrentUser, recordings: RecordingServiceDep
) -> ApiResponse[MeetingRead]:
    # Cheap checks first, so a large body is never read for a request that would fail anyway.
    recordings.check_content_length(request.headers.get("content-length"))
    await recordings.ensure_can_upload(user, meeting_id)
    async with request.form(max_files=1, max_fields=5) as form:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise RequestValidationError([{"loc": ("body", "file"), "msg": "Field required", "type": "missing"}])
        meeting = await recordings.attach(user, meeting_id, file)
    return ok(MeetingRead.model_validate(meeting), "Recording uploaded; processing queued")


@router.get(
    "/{meeting_id}/status",
    response_model=ApiResponse[ProcessingStatusRead],
    summary="Processing status of the meeting's recording",
    description="The meeting's status and error, plus its latest processing job with every pipeline stage in order "
    "(`pending`, `running`, `completed`, `skipped` or `failed`, with timings). `job` is null before the first "
    "upload." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 422),
)
async def processing_status(
    meeting_id: uuid.UUID, user: CurrentUser, processing: ProcessingServiceDep
) -> ApiResponse[ProcessingStatusRead]:
    return ok(await processing.status(user, meeting_id))


@router.post(
    "/{meeting_id}/retry",
    response_model=ApiResponse[MeetingRead],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Process the uploaded recording again",
    description="For a `failed` or `cancelled` meeting: queues a new processing job for the stored recording and "
    "returns the meeting with status `queued`. `409 MEETING_PROCESSING` while processing, `409 "
    "RECORDING_ALREADY_PROCESSED` once completed, `409 RECORDING_REQUIRED` with no recording, `503 "
    "PROCESSING_UNAVAILABLE` if the job couldn't be queued." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 409, 422, 503),
)
async def retry_processing(
    meeting_id: uuid.UUID, user: CurrentUser, processing: ProcessingServiceDep
) -> ApiResponse[MeetingRead]:
    meeting = await processing.retry(user, meeting_id)
    return ok(MeetingRead.model_validate(meeting), "Processing queued")


@router.post(
    "/{meeting_id}/cancel",
    response_model=ApiResponse[MeetingRead],
    summary="Cancel processing",
    description="Cancels queued or running processing and returns the meeting with status `cancelled`. A running "
    "worker stops before its next stage, so a stage already under way finishes first, but nothing it produces is "
    "kept. The recording stays; retry or upload again later. `409 NOTHING_TO_CANCEL` if nothing is being "
    "processed." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 409, 422),
)
async def cancel_processing(
    meeting_id: uuid.UUID, user: CurrentUser, processing: ProcessingServiceDep
) -> ApiResponse[MeetingRead]:
    meeting = await processing.cancel(user, meeting_id)
    return ok(MeetingRead.model_validate(meeting), "Processing cancelled")


@router.get(
    "/{meeting_id}/events",
    response_class=StreamingResponse,
    summary="Live processing status (server-sent events)",
    description="A `text/event-stream` of `status` events, each the same object as `GET /status`: the current "
    "status first, then one per change, with a `: keep-alive` comment every 15 s. The stream ends once the meeting "
    "is `pending`, `completed`, `failed` or `cancelled`; a `deleted` event ends it if the meeting is deleted. Needs "
    "the usual Bearer token, so browsers read it with `fetch` (not `EventSource`)." + _OWNERSHIP_NOTE,
    responses={200: {"content": {"text/event-stream": {}}}, **error_responses(404, 422)},
)
async def processing_events(
    meeting_id: uuid.UUID, user: CurrentUser, processing: ProcessingServiceDep, session: DbSession
) -> StreamingResponse:
    await processing.status(user, meeting_id)  # 404 before the stream starts
    await session.commit()  # don't hold the request's connection for the life of the stream

    async def snapshot() -> ProcessingStatusRead | None:
        async with SessionLocal() as s:
            try:
                return await ProcessingService(s).status(user, meeting_id)
            except NotFoundError:
                return None

    return StreamingResponse(
        status_events(meeting_id, snapshot, get_redis()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/{meeting_id}/transcript",
    response_model=ApiResponse[TranscriptRead],
    summary="The meeting's transcript",
    description="Segments in order, each with its words (word timestamps may be null where the aligner couldn't "
    "place a word) and speaker id, plus the meeting's speakers. `409 TRANSCRIPT_NOT_READY` until processing has "
    "completed." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 409, 422),
)
async def get_transcript(
    meeting_id: uuid.UUID, user: CurrentUser, transcripts: TranscriptServiceDep
) -> ApiResponse[TranscriptRead]:
    return ok(await transcripts.transcript(user, meeting_id))


@router.get(
    "/{meeting_id}/speakers",
    response_model=ApiResponse[list[SpeakerRead]],
    summary="The meeting's speakers",
    description="Speakers found by diarization (empty when speakers weren't identified)." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 422),
)
async def list_speakers(
    meeting_id: uuid.UUID, user: CurrentUser, transcripts: TranscriptServiceDep
) -> ApiResponse[list[SpeakerRead]]:
    return ok(await transcripts.speakers(user, meeting_id))


@router.post(
    "/{meeting_id}/audio-url",
    response_model=ApiResponse[AudioUrlRead],
    summary="A short-lived URL for playing the meeting's audio",
    description="`<audio>` elements can't send an Authorization header, so this returns a URL carrying a token "
    "valid for one hour and for this meeting's audio only. `404 AUDIO_NOT_AVAILABLE` before the recording has "
    "been processed." + _OWNERSHIP_NOTE,
    responses=error_responses(404, 422),
)
async def audio_url(
    meeting_id: uuid.UUID, request: Request, user: CurrentUser, transcripts: TranscriptServiceDep
) -> ApiResponse[AudioUrlRead]:
    token, expires_at = await transcripts.audio_token(user, meeting_id)
    url = request.url_for("stream_audio", meeting_id=str(meeting_id)).include_query_params(token=token)
    return ok(AudioUrlRead(url=str(url), expires_at=expires_at.isoformat()))


@router.get(
    "/{meeting_id}/audio",
    name="stream_audio",
    response_class=FileResponse,
    summary="Stream the meeting's processed audio",
    description="16 kHz mono WAV with `Range` support (`206 Partial Content`), authorized by the `token` from "
    "`POST /audio-url` rather than a Bearer header. `401 INVALID_MEDIA_TOKEN` / `MEDIA_TOKEN_EXPIRED`.",
    responses={
        200: {"content": {"audio/wav": {}}},
        206: {"description": "Partial content"},
        **error_responses(401, 403, 404, 422),
    },
)
async def stream_audio(
    meeting_id: uuid.UUID,
    session: DbSession,
    transcripts: TranscriptServiceDep,
    token: Annotated[str, Query(description="Media token from POST /audio-url")],
) -> FileResponse:
    try:
        user_id = decode_media_token(token, meeting_id)
    except TokenExpiredError:
        raise UnauthorizedError("This audio link has expired", code="MEDIA_TOKEN_EXPIRED") from None
    except TokenError:
        raise UnauthorizedError("Invalid audio link", code="INVALID_MEDIA_TOKEN") from None
    user = await UserRepository(session).get(user_id)
    if user is None or not user.is_active:
        raise ForbiddenError("This account can't access this audio", code="ACCOUNT_INACTIVE")
    path = await transcripts.audio_path(user_id, meeting_id)
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "private, max-age=3600"})
