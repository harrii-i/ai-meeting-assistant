import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import UploadFile

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.services import MeetingServiceDep, RecordingServiceDep
from app.schemas.common import ApiResponse, Page, error_responses, ok
from app.schemas.meeting import (
    MeetingCreate,
    MeetingListItem,
    MeetingListParams,
    MeetingRead,
    MeetingStats,
    MeetingUpdate,
)
from app.services.media_formats import ACCEPTED_EXTENSIONS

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
