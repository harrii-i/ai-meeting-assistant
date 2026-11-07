"""Database-level guarantees (constraints the API relies on)."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import Meeting, ProcessingJob, TranscriptSegment, User
from app.models.enums import JobStatus


async def _user_and_meeting() -> tuple[uuid.UUID, uuid.UUID]:
    async with SessionLocal() as s:
        user = User(email=f"{uuid.uuid4().hex}@example.com", password_hash=hash_password("Passw0rd!"), full_name="U")
        s.add(user)
        await s.flush()
        meeting = Meeting(user_id=user.id, title="M")
        s.add(meeting)
        await s.commit()
        return user.id, meeting.id


async def test_email_must_be_lowercase() -> None:
    async with SessionLocal() as s:
        s.add(User(email="Mixed@Example.com", password_hash="x", full_name="U"))
        with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
            await s.commit()


async def test_only_one_active_processing_job_per_meeting() -> None:
    _, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        s.add(ProcessingJob(meeting_id=meeting_id, status=JobStatus.RUNNING))
        await s.commit()
        s.add(ProcessingJob(meeting_id=meeting_id, status=JobStatus.QUEUED))
        with pytest.raises(IntegrityError, match="uq_processing_jobs_active_per_meeting"):
            await s.commit()
    async with SessionLocal() as s:  # finished jobs don't count
        s.add_all([ProcessingJob(meeting_id=meeting_id, status=JobStatus.FAILED) for _ in range(2)])
        await s.commit()


async def test_segment_times_are_validated() -> None:
    _, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        s.add(TranscriptSegment(meeting_id=meeting_id, segment_index=0, start_time=5.0, end_time=4.0, text="x"))
        with pytest.raises(IntegrityError, match="ck_transcript_segments_end_after_start"):
            await s.commit()


async def test_invalid_enum_value_rejected_by_database() -> None:
    _, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        from sqlalchemy import text

        with pytest.raises(IntegrityError, match="ck_meetings_meetingstatus"):
            await s.execute(text("UPDATE meetings SET status = 'bogus' WHERE id = :id"), {"id": meeting_id})


async def test_segment_full_text_vector_is_generated() -> None:
    _, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        seg = TranscriptSegment(
            meeting_id=meeting_id, segment_index=0, start_time=0, end_time=1, text="Deploy the backend Friday"
        )
        s.add(seg)
        await s.commit()
        from sqlalchemy import func, select

        hit = await s.scalar(
            select(func.count()).where(
                TranscriptSegment.search_vector.op("@@")(func.plainto_tsquery("simple", "backend"))
            )
        )
        assert hit == 1
