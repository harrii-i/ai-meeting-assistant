"""Domain enumerations shared by models, schemas and services."""

from enum import StrEnum


class MeetingStatus(StrEnum):
    PENDING = "pending"  # created, no recording yet
    UPLOADING = "uploading"
    QUEUED = "queued"
    PROCESSING = "processing"  # validation / extraction / normalization
    TRANSCRIBING = "transcribing"
    ALIGNING = "aligning"
    DIARIZING = "diarizing"
    SUMMARIZING = "summarizing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProcessingStage(StrEnum):
    VALIDATING = "validating"
    EXTRACTING_AUDIO = "extracting_audio"
    NORMALIZING = "normalizing"
    DETECTING_LANGUAGE = "detecting_language"
    TRANSCRIBING = "transcribing"
    ALIGNING = "aligning"
    DIARIZING = "diarizing"
    PERSISTING = "persisting"
    SUMMARIZING = "summarizing"
    EXTRACTING_ACTION_ITEMS = "extracting_action_items"


class ActionItemStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
