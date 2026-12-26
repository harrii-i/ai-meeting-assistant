"""Pipeline stage order and the meeting status shown during each stage.

Kept free of heavy imports: the API reads it to report progress.
"""

from app.models.enums import MeetingStatus, ProcessingStage

# Language detection happens inside transcription, so it has no stage of its own.
PIPELINE_STAGES: tuple[ProcessingStage, ...] = (
    ProcessingStage.VALIDATING,
    ProcessingStage.EXTRACTING_AUDIO,
    ProcessingStage.NORMALIZING,
    ProcessingStage.TRANSCRIBING,
    ProcessingStage.ALIGNING,
    ProcessingStage.DIARIZING,
    ProcessingStage.PERSISTING,
)

# Meeting status while a stage runs. Persisting keeps the previous one (it's quick).
STAGE_MEETING_STATUS: dict[ProcessingStage, MeetingStatus | None] = {
    ProcessingStage.VALIDATING: MeetingStatus.PROCESSING,
    ProcessingStage.EXTRACTING_AUDIO: MeetingStatus.PROCESSING,
    ProcessingStage.NORMALIZING: MeetingStatus.PROCESSING,
    ProcessingStage.TRANSCRIBING: MeetingStatus.TRANSCRIBING,
    ProcessingStage.ALIGNING: MeetingStatus.ALIGNING,
    ProcessingStage.DIARIZING: MeetingStatus.DIARIZING,
    ProcessingStage.PERSISTING: None,
}
