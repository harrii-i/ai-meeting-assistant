import uuid

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class SpeakerRead(ORMModel):
    id: uuid.UUID
    speaker_identifier: str = Field(description="Stable diarization label, e.g. SPEAKER_00")
    display_name: str


class WordRead(BaseModel):
    word: str
    start_time: float | None = Field(description="Seconds; null when the aligner couldn't place the word")
    end_time: float | None
    confidence: float | None


class SegmentRead(BaseModel):
    id: uuid.UUID
    segment_index: int
    start_time: float
    end_time: float
    text: str
    confidence: float | None
    speaker_id: uuid.UUID | None
    words: list[WordRead]


class TranscriptRead(BaseModel):
    meeting_id: uuid.UUID
    language: str | None
    duration: float | None
    speakers: list[SpeakerRead]
    segments: list[SegmentRead]


class AudioUrlRead(BaseModel):
    url: str = Field(description="Streams the processed audio (16 kHz mono WAV, supports Range); expires")
    expires_at: str
