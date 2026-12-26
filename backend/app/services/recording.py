"""Recording upload: validate, store, and queue the meeting for processing.

The upload runs in three steps so a slow upload never holds a database transaction:

1. ``ensure_can_upload`` checks ownership and state, then ends its transaction.
2. ``attach`` streams the file to storage under a fresh key, checking its signature first.
3. ``attach`` then locks the meeting row, re-checks the state (it may have changed during the
   upload), points the meeting at the new file, creates the processing job and commits.
   Only after the commit is the job enqueued and any replaced file deleted.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile

from app.core.config import Settings, get_settings
from app.core.errors import (
    AppError,
    ConflictError,
    LengthRequiredError,
    NotFoundError,
    PayloadTooLargeError,
    ServiceUnavailableError,
    UnsupportedMediaTypeError,
)
from app.integrations.storage import ObjectTooLargeError, StorageBackend, StorageError, meeting_prefix
from app.models import Meeting, ProcessingJob, User
from app.models.enums import JobStatus, MeetingStatus
from app.repositories.meeting import MeetingRepository
from app.repositories.processing_job import ProcessingJobRepository
from app.services.media_formats import (
    ACCEPTED_EXTENSIONS,
    SIGNATURE_BYTES,
    container_for_extension,
    display_filename,
    extension_of,
    is_acceptable_mime_type,
    sniff_container,
)
from app.services.meeting import ACTIVE_STATUSES
from app.workers.celery_app import PROCESS_MEETING_TASK, celery_app

logger = logging.getLogger(__name__)

UPLOAD_CHUNK_BYTES = 1024 * 1024
# Room for multipart boundaries and part headers on top of the file itself.
MULTIPART_OVERHEAD_BYTES = 64 * 1024
ENQUEUE_FAILED_MESSAGE = "Processing couldn't be started. Upload the recording again in a moment."


class RecordingService:
    def __init__(self, session: AsyncSession, storage: StorageBackend, settings: Settings | None = None) -> None:
        self.session = session
        self.storage = storage
        self.settings = settings or get_settings()
        self.meetings = MeetingRepository(session)
        self.jobs = ProcessingJobRepository(session)

    @property
    def max_bytes(self) -> int:
        return self.settings.max_upload_size_bytes

    def _too_large(self) -> PayloadTooLargeError:
        return PayloadTooLargeError(
            f"Recordings can be at most {self.settings.max_upload_size_mb} MB",
            code="RECORDING_TOO_LARGE",
            details={"max_bytes": self.max_bytes},
        )

    def check_content_length(self, header: str | None) -> None:
        """Reject oversized bodies before reading them. The real limit is enforced while storing."""
        if header is None:
            raise LengthRequiredError()
        try:
            length = int(header)
        except ValueError:
            raise AppError("Invalid Content-Length header", code="INVALID_CONTENT_LENGTH") from None
        if length > self.max_bytes + MULTIPART_OVERHEAD_BYTES:
            raise self._too_large()

    async def ensure_can_upload(self, user: User, meeting_id: uuid.UUID) -> None:
        meeting = await self._get(user, meeting_id)
        self._check_uploadable(meeting)
        # End the read transaction so no connection is held while the file streams in.
        await self.session.commit()

    async def attach(self, user: User, meeting_id: uuid.UUID, file: UploadFile) -> Meeting:
        filename = display_filename(file.filename)
        extension = extension_of(filename)
        container = container_for_extension(filename)
        if container is None or not is_acceptable_mime_type(file.content_type):
            raise UnsupportedMediaTypeError(
                f"Unsupported file type. Upload one of: {', '.join(ACCEPTED_EXTENSIONS)}",
                code="UNSUPPORTED_RECORDING_FORMAT",
                details={"accepted_extensions": list(ACCEPTED_EXTENSIONS)},
            )
        head = await file.read(SIGNATURE_BYTES)
        if not head:
            raise UnsupportedMediaTypeError("The file is empty", code="UNSUPPORTED_RECORDING_FORMAT")
        if sniff_container(head) is not container:
            raise UnsupportedMediaTypeError(
                f"The file's contents don't match a {extension} recording",
                code="UNSUPPORTED_RECORDING_FORMAT",
                details={"accepted_extensions": list(ACCEPTED_EXTENSIONS)},
            )

        key = f"{meeting_prefix(meeting_id)}/original/{uuid.uuid4().hex}{extension}"
        try:
            stored = await self.storage.save(key, _chunks(head, file), max_bytes=self.max_bytes)
        except ObjectTooLargeError:
            raise self._too_large() from None

        try:
            meeting, job, replaced = await self._commit_upload(user, meeting_id, key, filename, stored.size)
        except BaseException:
            await self.session.rollback()
            await self._discard(key)
            raise
        logger.info(
            "Recording uploaded",
            extra={"meeting_id": str(meeting_id), "job_id": str(job.id), "bytes": stored.size},
        )
        for old_key in replaced:
            await self._discard(old_key)
        await self._enqueue(meeting, job)
        return meeting

    async def _commit_upload(
        self, user: User, meeting_id: uuid.UUID, key: str, filename: str, size: int
    ) -> tuple[Meeting, ProcessingJob, list[str]]:
        meeting = await self._get(user, meeting_id, for_update=True)
        self._check_uploadable(meeting)
        replaced = [k for k in (meeting.original_file_path, meeting.processed_audio_path) if k]

        meeting.original_file_path = key
        meeting.original_filename = filename
        meeting.file_size = size
        # Everything derived from a previous recording no longer applies.
        meeting.processed_audio_path = None
        meeting.duration = None
        meeting.language = None
        meeting.processing_error = None
        meeting.completed_at = None
        meeting.status = MeetingStatus.QUEUED

        job_id = uuid.uuid4()
        job = ProcessingJob(id=job_id, meeting_id=meeting.id, task_id=str(job_id), status=JobStatus.QUEUED)
        try:
            await self.jobs.add(job)
        except IntegrityError:
            # The partial unique index allows one active job per meeting; the row lock and
            # state check above should make this unreachable.
            raise self._processing_conflict() from None
        await self.session.commit()
        return meeting, job, replaced

    async def _enqueue(self, meeting: Meeting, job: ProcessingJob) -> None:
        try:
            # retry=False: never block the request on an unreachable broker.
            await asyncio.to_thread(
                celery_app.send_task, PROCESS_MEETING_TASK, args=(str(job.id),), task_id=job.task_id, retry=False
            )
        except Exception:
            logger.exception(
                "Could not enqueue processing", extra={"meeting_id": str(meeting.id), "job_id": str(job.id)}
            )
            now = datetime.now(UTC)
            job.status = JobStatus.FAILED
            job.error_message = "Could not enqueue the processing task"
            job.completed_at = now
            meeting.status = MeetingStatus.FAILED
            meeting.processing_error = ENQUEUE_FAILED_MESSAGE
            await self.session.commit()
            raise ServiceUnavailableError(
                "The recording was saved, but processing couldn't be started. Try again in a moment.",
                code="PROCESSING_UNAVAILABLE",
            ) from None

    async def _get(self, user: User, meeting_id: uuid.UUID, *, for_update: bool = False) -> Meeting:
        meeting = await self.meetings.get_for_user(meeting_id, user.id, for_update=for_update)
        if meeting is None:
            raise NotFoundError("Meeting not found", code="MEETING_NOT_FOUND")
        return meeting

    @staticmethod
    def _processing_conflict() -> ConflictError:
        return ConflictError("This meeting's recording is already being processed", code="MEETING_PROCESSING")

    def _check_uploadable(self, meeting: Meeting) -> None:
        if meeting.status in ACTIVE_STATUSES:
            raise self._processing_conflict()
        if meeting.status is MeetingStatus.COMPLETED:
            raise ConflictError(
                "This meeting already has a processed recording. Create a new meeting for another recording.",
                code="RECORDING_ALREADY_PROCESSED",
            )

    async def _discard(self, key: str) -> None:
        try:
            await self.storage.delete(key)
        except (StorageError, OSError):
            # Keys are namespaced by meeting, so the file is unreachable and goes with the meeting.
            logger.warning("Could not delete stored recording", exc_info=True, extra={"storage_key": key})


async def _chunks(head: bytes, file: UploadFile) -> AsyncIterator[bytes]:
    yield head
    while chunk := await file.read(UPLOAD_CHUNK_BYTES):
        yield chunk
