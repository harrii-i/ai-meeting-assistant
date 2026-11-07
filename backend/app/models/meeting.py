import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin, enum_column_type, json_default
from app.models.enums import JobStatus, MeetingStatus, ProcessingStage

if TYPE_CHECKING:
    from app.models.user import User


class Meeting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "meetings"
    __table_args__ = (
        Index("ix_meetings_user_id_created_at", "user_id", "created_at"),
        Index("ix_meetings_user_id_status", "user_id", "status"),
        CheckConstraint("file_size IS NULL OR file_size >= 0", name="file_size_non_negative"),
        CheckConstraint("duration IS NULL OR duration >= 0", name="duration_non_negative"),
        CheckConstraint(
            "expected_speakers IS NULL OR expected_speakers BETWEEN 1 AND 20", name="expected_speakers_range"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    # Storage keys (not absolute paths) — resolved through the storage backend.
    original_file_path: Mapped[str | None] = mapped_column(String(1024))
    processed_audio_path: Mapped[str | None] = mapped_column(String(1024))
    original_filename: Mapped[str | None] = mapped_column(String(255))
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    duration: Mapped[float | None]  # seconds
    language: Mapped[str | None] = mapped_column(String(16))  # detected (or confirmed) language
    # Added: user's language choice at upload; NULL = auto-detect.
    requested_language: Mapped[str | None] = mapped_column(String(16))
    # Added: optional diarization hint from the upload form.
    expected_speakers: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[MeetingStatus] = mapped_column(
        enum_column_type(MeetingStatus), default=MeetingStatus.PENDING, server_default=MeetingStatus.PENDING.value
    )
    processing_error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None]

    user: Mapped["User"] = relationship(back_populates="meetings", lazy="raise")

    @property
    def has_recording(self) -> bool:
        return self.original_file_path is not None


class ProcessingJob(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index("ix_processing_jobs_meeting_id_created_at", "meeting_id", "created_at"),
        # At most one active job per meeting — the database-level guard against duplicate processing.
        Index(
            "uq_processing_jobs_active_per_meeting",
            "meeting_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        CheckConstraint("retry_count >= 0", name="retry_count_non_negative"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    task_id: Mapped[str | None] = mapped_column(String(255), index=True)
    status: Mapped[JobStatus] = mapped_column(
        enum_column_type(JobStatus), default=JobStatus.QUEUED, server_default=JobStatus.QUEUED.value
    )
    current_stage: Mapped[ProcessingStage | None] = mapped_column(enum_column_type(ProcessingStage))
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    error_message: Mapped[str | None] = mapped_column(Text)
    # Added: intermediate processing metadata (per-stage timings, model info, detected language...).
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=json_default("{}"))
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
