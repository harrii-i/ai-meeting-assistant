import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.models.enums import MeetingStatus
from app.schemas.common import ORMModel, PageParams

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
# ISO 639-1/639-3 code, optionally with region (en, en-US, yue). None = auto-detect.
LanguageCode = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")]
ExpectedSpeakers = Annotated[int, Field(ge=1, le=20)]


class MeetingCreate(BaseModel):
    title: Title
    description: Description | None = None
    language: LanguageCode | None = Field(default=None, description="Spoken language; omit for auto-detection")
    expected_speakers: ExpectedSpeakers | None = None


class MeetingUpdate(BaseModel):
    """Partial update. Only fields present in the request are changed; ``null`` clears optional fields."""

    title: Title | None = None
    description: Description | None = None
    language: LanguageCode | None = None
    expected_speakers: ExpectedSpeakers | None = None

    @model_validator(mode="after")
    def _title_not_null(self) -> "MeetingUpdate":
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null")
        return self


class MeetingRead(ORMModel):
    id: uuid.UUID
    title: str
    description: str | None
    original_filename: str | None
    file_size: int | None
    duration: float | None
    language: str | None
    requested_language: str | None
    expected_speakers: int | None
    status: MeetingStatus
    processing_error: str | None
    has_recording: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class MeetingListItem(MeetingRead):
    speaker_count: int
    action_item_count: int
    summary_preview: str | None


class MeetingSort(StrEnum):
    NEWEST = "newest"
    OLDEST = "oldest"
    TITLE = "title"


class MeetingListParams(PageParams):
    q: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    status: list[MeetingStatus] | None = None
    sort: MeetingSort = MeetingSort.NEWEST
