import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.services import MeetingServiceDep
from app.schemas.common import Page
from app.schemas.meeting import MeetingCreate, MeetingListItem, MeetingListParams, MeetingRead, MeetingUpdate

router = APIRouter(prefix="/meetings", tags=["meetings"])


@router.post("", response_model=MeetingRead, status_code=status.HTTP_201_CREATED, summary="Create a meeting")
async def create_meeting(data: MeetingCreate, user: CurrentUser, meetings: MeetingServiceDep) -> MeetingRead:
    return MeetingRead.model_validate(await meetings.create(user, data))


@router.get("", response_model=Page[MeetingListItem], summary="List, search, filter and sort your meetings")
async def list_meetings(
    params: Annotated[MeetingListParams, Query()], user: CurrentUser, meetings: MeetingServiceDep
) -> Page[MeetingListItem]:
    return await meetings.list(user, params)


@router.get("/{meeting_id}", response_model=MeetingRead, summary="Get a meeting")
async def get_meeting(meeting_id: uuid.UUID, user: CurrentUser, meetings: MeetingServiceDep) -> MeetingRead:
    return MeetingRead.model_validate(await meetings.get(user, meeting_id))


@router.patch("/{meeting_id}", response_model=MeetingRead, summary="Update meeting details")
async def update_meeting(
    meeting_id: uuid.UUID, data: MeetingUpdate, user: CurrentUser, meetings: MeetingServiceDep
) -> MeetingRead:
    return MeetingRead.model_validate(await meetings.update(user, meeting_id, data))


@router.delete(
    "/{meeting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a meeting and all its data and files",
)
async def delete_meeting(meeting_id: uuid.UUID, user: CurrentUser, meetings: MeetingServiceDep) -> None:
    await meetings.delete(user, meeting_id)
