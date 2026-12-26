"""Processing jobs from the API side: queue, report status, retry, cancel, and reap stuck jobs.

The worker side (actually running a job) is ``app.processing.pipeline``. Both lock the meeting row
before the job row, so they never deadlock each other.
"""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError, ServiceUnavailableError
from app.core.events import publish_meeting_event
from app.core.redis import get_redis
from app.models import Meeting, ProcessingJob, User
from app.models.enums import JobStatus, MeetingStatus
from app.processing.stages import PIPELINE_STAGES
from app.repositories.meeting import MeetingRepository
from app.repositories.processing_job import ProcessingJobRepository
from app.schemas.processing import ProcessingJobRead, ProcessingStatusRead, StageRead
from app.services.meeting import ACTIVE_STATUSES
from app.workers.celery_app import PROCESS_MEETING_TASK, celery_app

logger = logging.getLogger(__name__)

RETRYABLE_STATUSES = frozenset({MeetingStatus.FAILED, MeetingStatus.CANCELLED})
ENQUEUE_FAILED_MESSAGE = "Processing couldn't be started. Try again in a moment."
STUCK_JOB_MESSAGE = "Processing stopped unexpectedly. Please try again."
STUCK_JOB_BATCH = 100


def processing_conflict() -> ConflictError:
    return ConflictError("This meeting's recording is already being processed", code="MEETING_PROCESSING")


def already_processed() -> ConflictError:
    return ConflictError(
        "This meeting already has a processed recording. Create a new meeting for another recording.",
        code="RECORDING_ALREADY_PROCESSED",
    )


class ProcessingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.meetings = MeetingRepository(session)
        self.jobs = ProcessingJobRepository(session)

    async def _get(self, user: User, meeting_id: uuid.UUID, *, for_update: bool = False) -> Meeting:
        meeting = await self.meetings.get_for_user(meeting_id, user.id, for_update=for_update)
        if meeting is None:
            raise NotFoundError("Meeting not found", code="MEETING_NOT_FOUND")
        return meeting

    # --- queueing (shared with uploads) ------------------------------------------------------------

    async def add_job(self, meeting: Meeting, *, retry_count: int = 0) -> ProcessingJob:
        """Create a queued job and mark the meeting queued. The caller holds the meeting lock and commits."""
        job_id = uuid.uuid4()
        job = ProcessingJob(
            id=job_id, meeting_id=meeting.id, task_id=str(job_id), status=JobStatus.QUEUED, retry_count=retry_count
        )
        await self.jobs.add(job)
        meeting.status = MeetingStatus.QUEUED
        meeting.processing_error = None
        meeting.completed_at = None
        return job

    @staticmethod
    async def notify(meeting: Meeting) -> None:
        await publish_meeting_event(get_redis(), meeting.id, meeting.status.value)

    async def enqueue(self, meeting: Meeting, job: ProcessingJob) -> None:
        """Send the job to the transcription queue, after its row is committed.

        If the broker is unreachable, the job and meeting are marked failed (so the meeting can be
        retried) and ``503 PROCESSING_UNAVAILABLE`` is raised.
        """
        try:
            # retry=False: never block the request on an unreachable broker.
            await asyncio.to_thread(
                celery_app.send_task, PROCESS_MEETING_TASK, args=(str(job.id),), task_id=job.task_id, retry=False
            )
        except Exception:
            logger.exception(
                "Could not enqueue processing", extra={"meeting_id": str(meeting.id), "job_id": str(job.id)}
            )
            job.status = JobStatus.FAILED
            job.error_message = "Could not enqueue the processing task"
            job.completed_at = datetime.now(UTC)
            meeting.status = MeetingStatus.FAILED
            meeting.processing_error = ENQUEUE_FAILED_MESSAGE
            await self.session.commit()
            await self.notify(meeting)
            raise ServiceUnavailableError(
                "The recording was saved, but processing couldn't be started. Try again in a moment.",
                code="PROCESSING_UNAVAILABLE",
            ) from None
        await self.notify(meeting)

    # --- endpoints ---------------------------------------------------------------------------------

    async def status(self, user: User, meeting_id: uuid.UUID) -> ProcessingStatusRead:
        meeting = await self._get(user, meeting_id)
        job = await self.jobs.latest_for_meeting(meeting.id)
        return ProcessingStatusRead(
            meeting_id=meeting.id,
            status=meeting.status,
            processing_error=meeting.processing_error,
            duration=meeting.duration,
            job=_job_read(job) if job else None,
        )

    async def retry(self, user: User, meeting_id: uuid.UUID) -> Meeting:
        meeting = await self._get(user, meeting_id, for_update=True)
        if meeting.status in ACTIVE_STATUSES:
            raise processing_conflict()
        if meeting.status is MeetingStatus.COMPLETED:
            raise already_processed()
        if meeting.original_file_path is None:
            raise ConflictError("Upload a recording first", code="RECORDING_REQUIRED")
        if meeting.status not in RETRYABLE_STATUSES:
            raise ConflictError("Only failed or cancelled processing can be retried", code="NOTHING_TO_RETRY")
        previous = await self.jobs.latest_for_meeting(meeting.id)
        job = await self.add_job(meeting, retry_count=(previous.retry_count + 1) if previous else 0)
        await self.session.commit()
        logger.info("Processing retried", extra={"meeting_id": str(meeting.id), "job_id": str(job.id)})
        await self.enqueue(meeting, job)
        return meeting

    async def cancel(self, user: User, meeting_id: uuid.UUID) -> Meeting:
        """Cancel queued or running processing. A running worker notices before its next stage and stops."""
        meeting = await self._get(user, meeting_id, for_update=True)
        job = await self.jobs.active_for_meeting(meeting.id, for_update=True)
        if job is None:
            raise ConflictError("This meeting's recording isn't being processed", code="NOTHING_TO_CANCEL")
        job.status = JobStatus.CANCELLED
        job.error_message = "Cancelled by the user"
        job.completed_at = datetime.now(UTC)
        meeting.status = MeetingStatus.CANCELLED
        meeting.processing_error = None
        await self.session.commit()
        logger.info("Processing cancelled", extra={"meeting_id": str(meeting.id), "job_id": str(job.id)})
        await self.notify(meeting)
        return meeting

    # --- housekeeping ------------------------------------------------------------------------------

    async def fail_stuck_jobs(self, now: datetime, older_than: timedelta) -> int:
        """Fail running jobs whose attempt started more than ``older_than`` ago (their worker is gone).

        Rows locked by a live worker are skipped, never waited for.
        """
        failed = 0
        candidates = await self.jobs.running_started_before(now - older_than, limit=STUCK_JOB_BATCH)
        await self.session.rollback()
        for job_id, meeting_id in candidates:
            meeting = (
                await self.session.execute(
                    select(Meeting).where(Meeting.id == meeting_id).with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            job = (
                await self.session.execute(
                    select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if (
                meeting is None
                or job is None
                or job.status is not JobStatus.RUNNING
                or job.started_at is None
                or job.started_at >= now - older_than
            ):
                await self.session.rollback()
                continue
            job.status = JobStatus.FAILED
            job.error_message = "No progress within the task time limit; the worker probably stopped"
            job.completed_at = now
            meeting.status = MeetingStatus.FAILED
            meeting.processing_error = STUCK_JOB_MESSAGE
            await self.session.commit()
            failed += 1
            logger.warning(
                "Failed a stuck processing job", extra={"job_id": str(job_id), "meeting_id": str(meeting_id)}
            )
        return failed


def _job_read(job: ProcessingJob) -> ProcessingJobRead:
    recorded = (job.details or {}).get("stages") or {}
    stages = []
    for stage in PIPELINE_STAGES:
        entry = recorded.get(stage.value) or {}
        state = entry.get("state", "pending")
        seconds = entry.get("seconds")
        if state == "running" and job.status is not JobStatus.RUNNING:
            state = "pending"  # a cancelled/failed run left it mid-stage
        reason = entry.get("reason") if state == "skipped" else None
        stages.append(StageRead(stage=stage, state=state, seconds=seconds, reason=reason))
    return ProcessingJobRead(
        id=job.id,
        status=job.status,
        current_stage=job.current_stage if job.status is JobStatus.RUNNING else None,
        retry_count=job.retry_count,
        attempts=int((job.details or {}).get("attempts", 0)),
        stages=stages,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )
