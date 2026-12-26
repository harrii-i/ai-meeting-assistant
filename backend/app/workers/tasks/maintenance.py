"""Periodic database housekeeping (default queue, scheduled by Celery beat)."""

import asyncio
import logging
from datetime import UTC, datetime

from app.core.database import standalone_session
from app.services.auth import AuthService
from app.workers.celery_app import celery_app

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
