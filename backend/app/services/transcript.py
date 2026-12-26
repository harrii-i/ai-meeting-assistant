"""Reading a meeting's transcript, speakers and processed audio. Scoped to the owner."""

import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.core.security import create_media_token
from app.integrations.storage import StorageBackend
from app.models import Meeting, Speaker, TranscriptSegment, TranscriptWord, User
from app.models.enums import MeetingStatus
from app.repositories.meeting import MeetingRepository
from app.schemas.transcript import SegmentRead, SpeakerRead, TranscriptRead, WordRead


class TranscriptService:
    def __init__(self, session: AsyncSession, storage: StorageBackend) -> None:
        self.session = session
        self.storage = storage
        self.meetings = MeetingRepository(session)

    async def _get(self, user_id: uuid.UUID, meeting_id: uuid.UUID) -> Meeting:
        meeting = await self.meetings.get_for_user(meeting_id, user_id)
        if meeting is None:
            raise NotFoundError("Meeting not found", code="MEETING_NOT_FOUND")
        return meeting

    async def speakers(self, user: User, meeting_id: uuid.UUID) -> list[SpeakerRead]:
        meeting = await self._get(user.id, meeting_id)
        return await self._speakers(meeting.id)

    async def _speakers(self, meeting_id: uuid.UUID) -> list[SpeakerRead]:
        rows = (
            await self.session.scalars(
                select(Speaker).where(Speaker.meeting_id == meeting_id).order_by(Speaker.speaker_identifier)
            )
        ).all()
        return [SpeakerRead.model_validate(s) for s in rows]

    async def transcript(self, user: User, meeting_id: uuid.UUID) -> TranscriptRead:
        meeting = await self._get(user.id, meeting_id)
        if meeting.status is not MeetingStatus.COMPLETED:
            raise ConflictError("The transcript isn't ready yet", code="TRANSCRIPT_NOT_READY")
        segments = (
            await self.session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.meeting_id == meeting.id)
                .order_by(TranscriptSegment.segment_index)
            )
        ).all()
        words: dict[uuid.UUID, list[WordRead]] = defaultdict(list)
        word_rows = await self.session.execute(
            select(TranscriptWord)
            .join(TranscriptSegment, TranscriptWord.segment_id == TranscriptSegment.id)
            .where(TranscriptSegment.meeting_id == meeting.id)
            .order_by(TranscriptWord.segment_id, TranscriptWord.word_index)
        )
        for word in word_rows.scalars():
            words[word.segment_id].append(
                WordRead(word=word.word, start_time=word.start_time, end_time=word.end_time, confidence=word.confidence)
            )
        return TranscriptRead(
            meeting_id=meeting.id,
            language=meeting.language,
            duration=meeting.duration,
            speakers=await self._speakers(meeting.id),
            segments=[
                SegmentRead(
                    id=s.id,
                    segment_index=s.segment_index,
                    start_time=s.start_time,
                    end_time=s.end_time,
                    text=s.text,
                    confidence=s.confidence,
                    speaker_id=s.speaker_id,
                    words=words.get(s.id, []),
                )
                for s in segments
            ],
        )

    async def audio_token(self, user: User, meeting_id: uuid.UUID) -> tuple[str, datetime]:
        meeting = await self._get(user.id, meeting_id)
        self._audio_key(meeting)
        return create_media_token(user.id, meeting.id)

    async def audio_path(self, user_id: uuid.UUID, meeting_id: uuid.UUID) -> Path:
        meeting = await self._get(user_id, meeting_id)
        key = self._audio_key(meeting)
        path = self.storage.local_path(key)
        if path is None or not await self.storage.exists(key):
            raise NotFoundError("Audio not available", code="AUDIO_NOT_AVAILABLE")
        return path

    @staticmethod
    def _audio_key(meeting: Meeting) -> str:
        if meeting.processed_audio_path is None:
            raise NotFoundError("This meeting's audio isn't available yet", code="AUDIO_NOT_AVAILABLE")
        return meeting.processed_audio_path
