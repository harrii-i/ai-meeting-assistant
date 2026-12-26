import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProcessingJob
from app.models.enums import JobStatus

ACTIVE_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING)


class ProcessingJobRepository:
    """Jobs are only ever reached through a meeting the caller already owns."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, job: ProcessingJob) -> ProcessingJob:
        self.session.add(job)
        await self.session.flush()
        return job

    async def active_for_meeting(self, meeting_id: uuid.UUID, *, for_update: bool = False) -> ProcessingJob | None:
        stmt = select(ProcessingJob).where(
            ProcessingJob.meeting_id == meeting_id, ProcessingJob.status.in_(ACTIVE_JOB_STATUSES)
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def latest_for_meeting(self, meeting_id: uuid.UUID) -> ProcessingJob | None:
        stmt = (
            select(ProcessingJob)
            .where(ProcessingJob.meeting_id == meeting_id)
            .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def running_started_before(self, cutoff: datetime, *, limit: int) -> Sequence[tuple[uuid.UUID, uuid.UUID]]:
        """(job id, meeting id) of running jobs whose current attempt began before ``cutoff``. Not locked."""
        stmt = (
            select(ProcessingJob.id, ProcessingJob.meeting_id)
            .where(ProcessingJob.status == JobStatus.RUNNING, ProcessingJob.started_at < cutoff)
            .order_by(ProcessingJob.started_at)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).tuples().all()
