"""Meeting status notifications over Redis pub/sub.

Writers (the API after upload/retry/cancel, the worker after every stage) publish a small notice
on the meeting's channel; the SSE endpoint re-reads the status from the database when one arrives.
Notices are hints, never the source of truth, so a lost one only delays an update.
"""

import json
import logging
import uuid

from redis.asyncio import Redis

logger = logging.getLogger(__name__)


def meeting_channel(meeting_id: uuid.UUID | str) -> str:
    return f"meeting-events:{meeting_id}"


async def publish_meeting_event(redis: Redis, meeting_id: uuid.UUID, status: str) -> None:
    """Best effort: a failure is logged and otherwise ignored."""
    try:
        await redis.publish(meeting_channel(meeting_id), json.dumps({"meeting_id": str(meeting_id), "status": status}))
    except Exception:
        logger.warning("Could not publish a meeting event", exc_info=True, extra={"meeting_id": str(meeting_id)})
