"""Storage housekeeping tasks (default queue)."""

import asyncio
import logging

from app.integrations.storage import get_storage
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="storage.delete_prefix",
    autoretry_for=(Exception,),
    retry_backoff=30,  # 30s, 60s, 120s, ... capped below
    retry_backoff_max=60 * 60,
    retry_jitter=True,
    max_retries=10,
)
def delete_prefix(prefix: str) -> int:
    """Delete every stored object under ``prefix``. Idempotent: an empty prefix deletes nothing.

    Used when the inline cleanup after deleting a meeting fails, so files are
    retried instead of being orphaned.
    """
    removed = asyncio.run(get_storage().delete_prefix(prefix))
    logger.info("Deferred storage cleanup finished", extra={"storage_prefix": prefix, "files_removed": removed})
    return removed
