"""Meeting management. Every operation is scoped to the requesting user."""

import asyncio
import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.integrations.storage import StorageBackend, StorageError, meeting_prefix
from app.models import Meeting, User
from app.models.enums import MeetingStatus
from app.repositories.meeting import MeetingRepository
from app.schemas.common import Page
from app.schemas.meeting import (
    MeetingCreate,
    MeetingListItem,
    MeetingListParams,
    MeetingRead,
    MeetingStats,
    MeetingUpdate,
)
from app.workers.tasks.storage import delete_prefix as delete_prefix_task

logger = logging.getLogger(__name__)

# While a recording is in the pipeline, the inputs that drive processing are frozen.
ACTIVE_STATUSES = frozenset(
    {
        MeetingStatus.UPLOADING,
        MeetingStatus.QUEUED,
        MeetingStatus.PROCESSING,
        MeetingStatus.TRANSCRIBING,
        MeetingStatus.ALIGNING,
        MeetingStatus.DIARIZING,
        MeetingStatus.SUMMARIZING,
    }
)
PROCESSING_INPUT_FIELDS = frozenset({"language", "expected_speakers"})


class MeetingService:
    def __init__(self, session: AsyncSession, storage: StorageBackend) -> None:
        self.session = session
        self.storage = storage
        self.meetings = MeetingRepository(session)

    async def create(self, user: User, data: MeetingCreate) -> Meeting:
        meeting = Meeting(
            user_id=user.id,
            title=data.title,
            description=data.description or None,
            requested_language=data.language,
            expected_speakers=data.expected_speakers,
            status=MeetingStatus.PENDING,
        )
        await self.meetings.add(meeting)
        await self.session.commit()
        return meeting

    async def get(self, user: User, meeting_id: uuid.UUID, *, for_update: bool = False) -> Meeting:
        meeting = await self.meetings.get_for_user(meeting_id, user.id, for_update=for_update)
        if meeting is None:
            # Same response whether it doesn't exist or belongs to someone else.
            raise NotFoundError("Meeting not found", code="MEETING_NOT_FOUND")
        return meeting

    async def list(self, user: User, params: MeetingListParams) -> Page[MeetingListItem]:
        rows, total = await self.meetings.list_for_user(user.id, params)
        items = [
            MeetingListItem(
                **MeetingRead.model_validate(meeting).model_dump(),
                speaker_count=speakers,
                action_item_count=actions,
                summary_preview=preview,
            )
            for meeting, speakers, actions, preview in rows
        ]
        return Page[MeetingListItem].build(items, total, params)

    async def stats(self, user: User) -> MeetingStats:
        total, completed, in_progress, failed, duration = await self.meetings.stats_for_user(user.id, ACTIVE_STATUSES)
        return MeetingStats(
            total=total,
            completed=completed,
            in_progress=in_progress,
            failed=failed,
            total_duration_seconds=duration,
        )

    async def update(self, user: User, meeting_id: uuid.UUID, data: MeetingUpdate) -> Meeting:
        meeting = await self.get(user, meeting_id, for_update=True)
        changes = data.model_dump(exclude_unset=True)
        if PROCESSING_INPUT_FIELDS & changes.keys() and meeting.status in ACTIVE_STATUSES:
            raise ConflictError(
                "Language and speaker count can't be changed while the recording is being processed",
                code="MEETING_PROCESSING",
            )

        if "title" in changes:
            meeting.title = changes["title"]
        if "description" in changes:
            meeting.description = changes["description"] or None
        if "language" in changes:
            meeting.requested_language = changes["language"]
        if "expected_speakers" in changes:
            meeting.expected_speakers = changes["expected_speakers"]
        await self.session.commit()
        return meeting

    async def delete(self, user: User, meeting_id: uuid.UUID) -> None:
        """Hard delete: database rows (cascading) first, then the meeting's stored files.

        Files are removed only after the commit, so a failed transaction never
        leaves a meeting pointing at deleted recordings. If inline file removal
        fails, the cleanup is handed to a retrying background task; if even that
        can't be enqueued, the storage prefix is logged at ERROR for manual cleanup.
        Storage keys are namespaced by meeting id, so leftover files are never
        reachable through the API once the row is gone.
        """
        meeting = await self.get(user, meeting_id, for_update=True)
        await self.meetings.delete(meeting)
        await self.session.commit()
        prefix = meeting_prefix(meeting_id)
        try:
            removed = await self.storage.delete_prefix(prefix)
        except (StorageError, OSError):
            logger.warning("Inline storage cleanup failed; deferring", exc_info=True, extra={"storage_prefix": prefix})
            await self._schedule_cleanup(prefix)
        else:
            logger.info("Meeting deleted", extra={"meeting_id": str(meeting_id), "files_removed": removed})

    @staticmethod
    async def _schedule_cleanup(prefix: str) -> None:
        try:
            # retry=False: never block the request on an unreachable broker.
            await asyncio.to_thread(delete_prefix_task.apply_async, args=(prefix,), retry=False)
        except Exception:
            logger.exception(
                "Could not schedule storage cleanup; manual cleanup required", extra={"storage_prefix": prefix}
            )
