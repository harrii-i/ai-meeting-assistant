import uuid

from sqlalchemy import CheckConstraint, Computed, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Speaker(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "speakers"
    __table_args__ = (UniqueConstraint("meeting_id", "speaker_identifier"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    speaker_identifier: Mapped[str] = mapped_column(String(64))  # stable diarization label, e.g. SPEAKER_00
    display_name: Mapped[str] = mapped_column(String(100))  # user-editable


class TranscriptSegment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        # Added: explicit ordering key; unique per meeting.
        UniqueConstraint("meeting_id", "segment_index"),
        Index("ix_transcript_segments_meeting_id_start_time", "meeting_id", "start_time"),
        Index("ix_transcript_segments_search_vector", "search_vector", postgresql_using="gin"),
        CheckConstraint("start_time >= 0", name="start_time_non_negative"),
        CheckConstraint("end_time >= start_time", name="end_after_start"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    speaker_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("speakers.id", ondelete="SET NULL"), index=True)
    segment_index: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[float]  # seconds
    end_time: Mapped[float]
    text: Mapped[str] = mapped_column(Text)
    # Added: machine output preserved on first user edit (edit traceability).
    original_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None]
    # Added: full-text search over segment text. 'simple' config = language-agnostic.
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', coalesce(text, ''))", persisted=True)
    )


class TranscriptWord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "transcript_words"
    __table_args__ = (
        UniqueConstraint("segment_id", "word_index"),
        CheckConstraint("start_time IS NULL OR end_time IS NULL OR end_time >= start_time", name="end_after_start"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
    )

    segment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("transcript_segments.id", ondelete="CASCADE"))
    word_index: Mapped[int] = mapped_column(Integer)  # Added: ordering within the segment
    word: Mapped[str] = mapped_column(Text)
    # Nullable: the aligner can't timestamp every token (e.g. numerals).
    start_time: Mapped[float | None]
    end_time: Mapped[float | None]
    confidence: Mapped[float | None]
