"""Database-level guarantees (constraints the API relies on)."""

import uuid
from collections.abc import AsyncGenerator
from typing import cast

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import SessionLocal, check_database, get_db_session
from app.core.security import hash_password
from app.models import Meeting, ProcessingJob, RefreshToken, Speaker, TranscriptSegment, User
from app.models.enums import JobStatus, MeetingStatus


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
        hit = await s.scalar(
            select(func.count()).where(
                TranscriptSegment.search_vector.op("@@")(func.plainto_tsquery("simple", "backend"))
            )
        )
        assert hit == 1


async def test_database_connection() -> None:
    await check_database()
    async with SessionLocal() as s:
        assert await s.scalar(text("SELECT current_database()")) == "meeting_assistant_test"


async def test_unique_email_constraint() -> None:
    async with SessionLocal() as s:
        s.add(User(email="same@example.com", password_hash="x", full_name="A"))
        await s.commit()
        s.add(User(email="same@example.com", password_hash="y", full_name="B"))
        with pytest.raises(IntegrityError, match="uq_users_email"):
            await s.commit()


async def test_meeting_requires_existing_user() -> None:
    async with SessionLocal() as s:
        s.add(Meeting(user_id=uuid.uuid4(), title="Orphan"))
        with pytest.raises(IntegrityError, match="fk_meetings_user_id_users"):
            await s.commit()


async def test_meeting_defaults() -> None:
    _, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        meeting = await s.get(Meeting, meeting_id)
        assert meeting is not None
        assert meeting.status is MeetingStatus.PENDING
        assert meeting.created_at.tzinfo is not None and meeting.updated_at.tzinfo is not None
        assert meeting.completed_at is None


async def test_user_meeting_relationships() -> None:
    user_id, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        user = (
            await s.execute(select(User).where(User.id == user_id).options(selectinload(User.meetings)))
        ).scalar_one()
        assert [m.id for m in user.meetings] == [meeting_id]
        meeting = (
            await s.execute(select(Meeting).where(Meeting.id == meeting_id).options(selectinload(Meeting.user)))
        ).scalar_one()
        assert meeting.user.id == user_id


async def test_relationships_never_lazy_load() -> None:
    """lazy="raise": an un-loaded relationship fails loudly instead of doing hidden I/O."""
    user_id, _ = await _user_and_meeting()
    async with SessionLocal() as s:
        user = await s.get(User, user_id)
        assert user is not None
        with pytest.raises(Exception, match="lazy='raise'"):
            _ = user.meetings


async def test_deleting_user_cascades_to_owned_data() -> None:
    """Documented deletion policy: a user's meetings and everything under them go with the user."""
    user_id, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        s.add(Speaker(meeting_id=meeting_id, speaker_identifier="SPEAKER_00", display_name="S"))
        s.add(RefreshToken(user_id=user_id, token_hash="h" * 64, expires_at=func.now()))
        await s.commit()
    _, other_meeting = await _user_and_meeting()

    async with SessionLocal() as s:
        await s.delete(await s.get(User, user_id))
        await s.commit()
        assert await s.get(Meeting, meeting_id) is None
        assert await s.scalar(select(func.count()).select_from(Speaker)) == 0
        assert await s.scalar(select(func.count()).select_from(RefreshToken)) == 0
        assert await s.get(Meeting, other_meeting) is not None


async def test_transaction_rollback_discards_changes() -> None:
    user_id, meeting_id = await _user_and_meeting()
    async with SessionLocal() as s:
        meeting = await s.get(Meeting, meeting_id)
        assert meeting is not None
        meeting.title = "Changed"
        s.add(Meeting(user_id=user_id, title="Second"))
        await s.flush()
        await s.rollback()
    async with SessionLocal() as s:
        assert (await s.get(Meeting, meeting_id)).title == "M"  # type: ignore[union-attr]
        assert await s.scalar(select(func.count()).select_from(Meeting)) == 1


async def test_failed_request_rolls_back_its_transaction() -> None:
    """The request-scoped session rolls back when the handler raises (no partial writes)."""
    user_id, _ = await _user_and_meeting()
    gen = cast(AsyncGenerator[AsyncSession, None], get_db_session())
    session = await anext(gen)
    session.add(Meeting(user_id=user_id, title="Half-done"))
    await session.flush()
    with pytest.raises(RuntimeError):
        await gen.athrow(RuntimeError("handler failed"))
    async with SessionLocal() as s:
        assert await s.scalar(select(func.count()).select_from(Meeting).where(Meeting.title == "Half-done")) == 0
