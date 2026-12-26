"""Server-sent events for one meeting's processing status."""

import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

from redis.asyncio import Redis

from app.core.events import meeting_channel
from app.models.enums import MeetingStatus
from app.schemas.processing import ProcessingStatusRead

logger = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 15.0
# Nothing more will happen without a new upload or retry, so the stream ends after reporting these.
SETTLED_STATUSES = frozenset(
    {MeetingStatus.PENDING, MeetingStatus.COMPLETED, MeetingStatus.FAILED, MeetingStatus.CANCELLED}
)


def sse(event: str, payload: object) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"


async def status_events(
    meeting_id: uuid.UUID,
    snapshot: Callable[[], Awaitable[ProcessingStatusRead | None]],
    redis: Redis,
    *,
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    """Yield the current status, then every change, until processing settles or the meeting is deleted.

    The database is re-read on every notice *and* every heartbeat, so a lost notice costs at most
    one heartbeat of delay. Subscribing happens before the first read, so no change is missed.
    """
    pubsub = redis.pubsub()
    await pubsub.subscribe(meeting_channel(meeting_id))
    try:
        last: dict[str, object] | None = None
        while True:
            status = await snapshot()
            if status is None:
                yield sse("deleted", {"meeting_id": str(meeting_id)})
                return
            current = status.model_dump(mode="json")
            if current != last:
                yield sse("status", current)
                last = current
            if status.status in SETTLED_STATUSES:
                return
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=heartbeat)
            if message is None:
                yield ": keep-alive\n\n"
    finally:
        try:
            await pubsub.unsubscribe()
            await pubsub.aclose()  # type: ignore[no-untyped-call]
        except Exception:
            logger.debug("Error closing a pub/sub subscription", exc_info=True)
