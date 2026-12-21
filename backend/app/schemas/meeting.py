import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.models.enums import MeetingStatus
from app.schemas.common import ORMModel, PageParams, RequestModel

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
ExpectedSpeakers = Annotated[int, Field(ge=1, le=20)]


def _auto_means_none(value: object) -> object:
    # "auto" (any case) and "" both mean "detect the language automatically", stored as NULL.
    if isinstance(value, str) and value.strip().lower() in {"auto", ""}:
        return None
    return value


# ISO 639-1/639-3 code, optionally with region (en, en-US, yue). "auto" / null = auto-detect.
LanguageCode = Annotated[
    Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")] | None,
    BeforeValidator(_auto_means_none),
]


class MeetingCreate(RequestModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Product Planning Meeting",
                    "description": "Discussion about upcoming product releases",
                    "language": "auto",
                }
            ]
        }
    )

    title: Title
    description: Description | None = None
    language: LanguageCode = Field(
        default=None, description='Spoken language (ISO 639 code, e.g. "en"); "auto" or omitted for auto-detection'
    )
    expected_speakers: ExpectedSpeakers | None = Field(default=None, description="Optional hint for diarization")


class MeetingUpdate(RequestModel):
    """Partial update. Only fields present in the request are changed; ``null`` clears optional fields.

    Processing status, storage paths, file metadata and timestamps are system-managed
    and cannot be set (unknown fields are rejected with 422).
    """

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"title": "Q3 Roadmap Review", "description": "Updated agenda"}]}
    )

    title: Title | None = None
    description: Description | None = None
    language: LanguageCode = None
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
    file_size: int | None = Field(description="Bytes")
    duration: float | None = Field(description="Seconds")
    language: str | None = Field(description="Detected (or confirmed) spoken language")
    requested_language: str | None = Field(description="Language chosen by the user; null = auto-detect")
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


class MeetingStats(ORMModel):
    """Dashboard aggregates over all of the caller's meetings."""

    total: int = Field(description="All meetings")
    completed: int = Field(description="Meetings whose processing finished")
    in_progress: int = Field(description="Meetings uploading, queued or anywhere in the processing pipeline")
    failed: int = Field(description="Meetings whose processing failed")
    total_duration_seconds: float = Field(description="Sum of all recording durations in seconds (0 when none)")


class MeetingSortField(StrEnum):
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    TITLE = "title"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


class MeetingListParams(PageParams):
    model_config = ConfigDict(extra="forbid")

    search: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = Field(
        default=None, description="Case-insensitive match on title or description"
    )
    status: list[MeetingStatus] | None = Field(default=None, description="Repeat to match any of several statuses")
    sort_by: MeetingSortField = MeetingSortField.CREATED_AT
    sort_order: SortOrder = SortOrder.DESC
