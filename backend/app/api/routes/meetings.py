import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.services import MeetingServiceDep
from app.schemas.common import ApiResponse, Page, error_responses, ok
from app.schemas.meeting import (
    MeetingCreate,
    MeetingListItem,
    MeetingListParams,
    MeetingRead,
    MeetingStats,
    MeetingUpdate,
)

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
