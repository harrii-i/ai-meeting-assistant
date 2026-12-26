import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import JobStatus, MeetingStatus, ProcessingStage
from app.schemas.common import ORMModel

StageState = Literal["pending", "running", "completed", "skipped", "failed"]


class StageRead(BaseModel):
    stage: ProcessingStage
    state: StageState
    seconds: float | None = Field(default=None, description="How long the stage took (or has taken so far)")
    reason: str | None = Field(default=None, description="Why the stage was skipped (state `skipped` only)")


class ProcessingJobRead(ORMModel):
    id: uuid.UUID
    status: JobStatus
    current_stage: ProcessingStage | None
    retry_count: int = Field(description="0 for the first job of a recording, +1 for each retry")
    attempts: int = Field(description="Times a worker started this job (more than 1 after a worker restart)")
    stages: list[StageRead] = Field(description="Every pipeline stage, in order")
    created_at: datetime
    started_at: datetime | None = Field(description="Start of the current attempt")
    completed_at: datetime | None


class ProcessingStatusRead(BaseModel):
    meeting_id: uuid.UUID
    status: MeetingStatus
    processing_error: str | None = Field(description="Why processing failed, in words fit for the user")
    duration: float | None = Field(description="Recording length in seconds, once validated")
    job: ProcessingJobRead | None = Field(description="The latest processing job; null before the first upload")
