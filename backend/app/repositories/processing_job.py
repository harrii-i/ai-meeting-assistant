import uuid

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

    async def active_for_meeting(self, meeting_id: uuid.UUID) -> ProcessingJob | None:
        stmt = select(ProcessingJob).where(
            ProcessingJob.meeting_id == meeting_id, ProcessingJob.status.in_(ACTIVE_JOB_STATUSES)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()
