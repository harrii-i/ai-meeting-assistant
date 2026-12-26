"""Periodic database housekeeping (default queue, scheduled by Celery beat)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.core.database import standalone_session
from app.services.auth import AuthService
from app.services.processing import ProcessingService
from app.workers.celery_app import STUCK_JOB_GRACE_SECONDS, celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="auth.purge_expired_refresh_tokens",
    # Housekeeping must not inherit the 4-hour transcription limit.
    soft_time_limit=10 * 60,
    time_limit=11 * 60,
)
def purge_expired_refresh_tokens() -> int:
    """Delete refresh tokens past their expiry. Idempotent; safe to run at any time."""
    removed = asyncio.run(_purge(datetime.now(UTC)))
    logger.info("Purged expired refresh tokens", extra={"tokens_removed": removed})
    return removed


async def _purge(now: datetime) -> int:
    async with standalone_session() as session:
        return await AuthService(session).purge_expired_refresh_tokens(now)


@celery_app.task(name="processing.fail_stuck_jobs", soft_time_limit=5 * 60, time_limit=6 * 60)
def fail_stuck_jobs() -> int:
    """Fail jobs still ``running`` well past the task time limit: their worker died without recording it.

    Jobs a live worker holds a lock on are skipped. Runs every 15 minutes on the default queue.
    """
    settings = get_settings()
    older_than = timedelta(seconds=settings.processing_task_time_limit_seconds + STUCK_JOB_GRACE_SECONDS)
    failed = asyncio.run(_fail_stuck(datetime.now(UTC), older_than))
    if failed:
        logger.warning("Failed stuck processing jobs", extra={"jobs_failed": failed})
    return failed


async def _fail_stuck(now: datetime, older_than: timedelta) -> int:
    async with standalone_session() as session:
        return await ProcessingService(session).fail_stuck_jobs(now, older_than)
