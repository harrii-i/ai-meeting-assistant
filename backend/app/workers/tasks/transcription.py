"""Recording processing (``transcription`` queue, consumed by the transcription worker)."""

import asyncio
import logging
import uuid

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.database import standalone_sessionmaker
from app.core.events import publish_meeting_event
from app.integrations.storage import get_storage
from app.models.enums import JobStatus
from app.processing.engines import get_diarizer, get_speech_engine
from app.processing.pipeline import JobRunner
from app.workers.celery_app import PROCESS_MEETING_TASK, celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name=PROCESS_MEETING_TASK)
def process_meeting(job_id: str) -> str | None:
    """Run one processing job end to end. Safe to deliver more than once: see ``JobRunner``.

    No Celery retries: failures are recorded on the job and the user retries from the app.
    """
    try:
        parsed = uuid.UUID(job_id)
    except ValueError:
        logger.error("Ignoring processing task with an invalid job id", extra={"job_id": job_id})
        return None
    status = asyncio.run(run_job(parsed))
    return status.value if status else None


async def run_job(job_id: uuid.UUID) -> JobStatus | None:
    settings = get_settings()
    # A client per run: each task has its own event loop, and clients are bound to theirs.
    redis = Redis.from_url(settings.redis_url)

    async def notify(meeting_id: uuid.UUID, status: str) -> None:
        await publish_meeting_event(redis, meeting_id, status)

    try:
        async with standalone_sessionmaker() as make_session:
            runner = JobRunner(
                job_id,
                make_session=make_session,
                storage=get_storage(),
                settings=settings,
                speech_engine=lambda: get_speech_engine(settings),
                diarizer=lambda: get_diarizer(settings),
                notify=notify,
            )
            return await runner.run()
    finally:
        await redis.aclose()
