"""Runs one processing job: validate → extract → normalize → transcribe → align → diarize → persist.

Job state lives in ``processing_jobs``:

- **Claiming.** A run claims a ``queued`` (or, after a worker crash, ``running``) job by writing a
  fresh ``run_id`` into ``details``. Every later write locks the meeting and job rows and checks
  that the job is still ``running`` under that ``run_id``; if not (cancelled, deleted, or taken
  over by a redelivered run) the run stops without writing — ``JobStoppedError``.
- **No long transactions.** Each stage opens a short transaction to record its start and end;
  FFmpeg and the speech engines run with no transaction open.
- **Restart.** If a previous attempt already stored the normalized audio, a redelivered run reuses
  it instead of decoding again. Transcription always runs again: nothing is kept until ``persisting``.
- **Own files.** Each run stores its normalized audio under a key of its own (``run_id``), so a
  stopped run that cleans up after itself can never delete or overwrite the audio of the run that
  took over, or of a newer job for the same meeting.
- **Time limit.** The pipeline stops itself shortly before the task's time limit, so the failure
  is recorded. Celery's soft limit can't do that: its exception is raised by a signal in the main
  thread, which is usually inside the event loop's ``select()`` while a stage runs in a worker
  thread, so it ends ``asyncio.run`` without ever reaching the handlers here.
- **Lock order.** Meeting row, then job row — the same order as the API's upload/retry/cancel.
"""

import asyncio
import logging
import math
import tempfile
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiofiles
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.integrations.storage import StorageBackend, meeting_prefix
from app.models import Meeting, ProcessingJob, Speaker, TranscriptSegment, TranscriptWord
from app.models.enums import JobStatus, MeetingStatus, ProcessingStage
from app.processing import media
from app.processing.engines import Diarizer, SpeechEngine, Transcript, assign_speakers
from app.processing.errors import JobStoppedError, ProcessingFailedError, StageSkippedError
from app.processing.stages import STAGE_MEETING_STATUS

logger = logging.getLogger(__name__)

GENERIC_FAILURE = "Something went wrong while processing the recording. Please try again."
TIMEOUT_FAILURE = "Processing took too long and was stopped. Please try again."
PROCESSED_AUDIO_NAME = "audio.wav"
COPY_CHUNK_BYTES = 1024 * 1024
# How long before the task's hard time limit the pipeline stops itself (Celery's soft limit is 60 s
# before it), leaving time to record the failure.
DEADLINE_MARGIN_SECONDS = 120


@dataclass(frozen=True, slots=True)
class _Claim:
    meeting_id: uuid.UUID
    original_key: str
    processed_key: str | None
    requested_language: str | None
    expected_speakers: int | None
    audio_ready: bool  # a previous attempt finished normalizing and stored the audio


def _now() -> datetime:
    return datetime.now(UTC)


class JobRunner:
    def __init__(
        self,
        job_id: uuid.UUID,
        *,
        make_session: async_sessionmaker[AsyncSession],
        storage: StorageBackend,
        settings: Settings,
        speech_engine: Callable[[], SpeechEngine],
        diarizer: Callable[[], Diarizer | None],
        notify: Callable[[uuid.UUID, str], Awaitable[None]] | None = None,
        deadline_seconds: float | None = None,
    ) -> None:
        self.job_id = job_id
        limit = settings.processing_task_time_limit_seconds
        # Seconds the stages may take in all; by default safely inside the task's time limit.
        self.deadline_seconds = (
            deadline_seconds if deadline_seconds is not None else max(limit - DEADLINE_MARGIN_SECONDS, limit / 2)
        )
        self.make_session = make_session
        self.storage = storage
        self.settings = settings
        self.speech_engine = speech_engine
        self.diarizer = diarizer
        self.notify = notify
        self.run_id = uuid.uuid4().hex
        self.meeting_id: uuid.UUID | None = None
        self._stage: ProcessingStage | None = None
        self._unrecorded_keys: list[str] = []  # stored this run, not yet referenced by the meeting
        self._log = {"job_id": str(job_id), "run_id": self.run_id}

    async def run(self) -> JobStatus | None:
        """Process the job. Returns its final status, or None if this run had nothing to do or was stopped."""
        claim = await self._claim()
        if claim is None:
            return None
        deadline = asyncio.timeout(self.deadline_seconds)
        try:
            async with deadline:
                with tempfile.TemporaryDirectory(
                    prefix=f"job-{self.job_id}-", dir=self.settings.processing_work_dir
                ) as tmp:
                    await self._pipeline(claim, Path(tmp))
        except TimeoutError as exc:
            if not deadline.expired():  # a timeout from something else (e.g. the database), not the deadline
                return await self._fail_unexpectedly(exc)
            logger.warning("Processing hit the time limit", extra=self._log)
            await self._fail(TIMEOUT_FAILURE, f"time limit of {self.deadline_seconds:.0f}s exceeded")
            return JobStatus.FAILED
        except JobStoppedError as stop:
            logger.info("Processing stopped", extra={**self._log, "reason": str(stop)})
            await self._discard_unrecorded()
            return None
        except ProcessingFailedError as failure:
            logger.info("Recording can't be processed", extra={**self._log, "detail": failure.detail})
            await self._fail(failure.user_message, failure.detail, **failure.meeting_updates)
            return JobStatus.FAILED
        except SoftTimeLimitExceeded:
            # Only reaches here if the signal lands while the pipeline's own code runs (see the module docs).
            logger.warning("Processing hit the time limit", extra=self._log)
            await self._fail(TIMEOUT_FAILURE, "soft time limit exceeded")
            return JobStatus.FAILED
        except Exception as exc:
            return await self._fail_unexpectedly(exc)
        return JobStatus.COMPLETED

    async def _fail_unexpectedly(self, exc: Exception) -> JobStatus:
        logger.error("Processing failed unexpectedly", exc_info=exc, extra=self._log)
        await self._fail(GENERIC_FAILURE, f"{type(exc).__name__}: {exc}")
        return JobStatus.FAILED

    # --- stages ----------------------------------------------------------------------------------

    async def _pipeline(self, claim: _Claim, work: Path) -> None:
        if claim.audio_ready and claim.processed_key:
            audio = await self._local_file(claim.processed_key, work / PROCESSED_AUDIO_NAME)
            logger.info("Reusing normalized audio from an earlier attempt", extra=self._log)
        else:
            audio = await self._prepare_audio(claim, work)

        engine = self.speech_engine()
        await self._begin(ProcessingStage.TRANSCRIBING)
        started = time.monotonic()
        transcript = await asyncio.to_thread(engine.transcribe, audio, language=claim.requested_language)
        await self._finish(
            ProcessingStage.TRANSCRIBING,
            started,
            meeting={"language": transcript.language},
            info={"engine": engine.name, "segments": len(transcript.segments)},
        )

        await self._begin(ProcessingStage.ALIGNING)
        started = time.monotonic()
        try:
            transcript = await asyncio.to_thread(engine.align, transcript, audio)
        except StageSkippedError as skip:
            logger.warning("Word alignment skipped", extra={**self._log, "reason": skip.reason}, exc_info=True)
            await self._finish(ProcessingStage.ALIGNING, started, skipped=skip.reason)
        else:
            await self._finish(ProcessingStage.ALIGNING, started)

        await self._begin(ProcessingStage.DIARIZING)
        started = time.monotonic()
        transcript, info, skipped = await self._diarize(transcript, audio, claim.expected_speakers)
        await self._finish(ProcessingStage.DIARIZING, started, info=info, skipped=skipped)

        await self._begin(ProcessingStage.PERSISTING)
        await self._persist(transcript, time.monotonic())

    async def _diarize(
        self, transcript: Transcript, audio: Path, expected_speakers: int | None
    ) -> tuple[Transcript, dict[str, Any] | None, str | None]:
        """Returns the labelled transcript, stage info and a skip reason (None = ran)."""
        if expected_speakers == 1:
            # The owner said one person speaks: label everything without running a model.
            return assign_speakers(transcript, [(0.0, math.inf, "SPEAKER_00")]), {"engine": "single-speaker"}, None
        diarizer = self.diarizer()
        if diarizer is None:
            return transcript, None, "it isn't set up on this server"
        try:
            labelled = await asyncio.to_thread(diarizer.diarize, transcript, audio, expected_speakers=expected_speakers)
        except StageSkippedError as skip:
            logger.warning("Speaker identification skipped", extra={**self._log, "reason": skip.reason}, exc_info=True)
            return transcript, None, skip.reason
        speakers = len({s.speaker for s in labelled.segments if s.speaker})
        return labelled, {"engine": diarizer.name, "speakers": speakers}, None

    async def _prepare_audio(self, claim: _Claim, work: Path) -> Path:
        original = await self._local_file(claim.original_key, work / f"original{Path(claim.original_key).suffix}")

        await self._begin(ProcessingStage.VALIDATING)
        started = time.monotonic()
        info = await media.probe(original, self.settings)
        if info.audio_streams == 0:
            raise ProcessingFailedError("The recording has no audio track.", f"no audio stream ({info.format_name})")
        if info.duration <= 0:
            raise ProcessingFailedError("The recording is empty.", "duration is 0")
        limit_minutes = self.settings.max_recording_duration_minutes
        if info.duration > limit_minutes * 60:
            raise ProcessingFailedError(
                f"The recording is longer than the {limit_minutes}-minute limit.",
                f"duration {info.duration:.1f}s exceeds {limit_minutes} min",
                duration=info.duration,
            )
        await self._finish(
            ProcessingStage.VALIDATING,
            started,
            meeting={"duration": info.duration},
            info={"format": info.format_name, "audio_streams": info.audio_streams},
        )

        await self._begin(ProcessingStage.EXTRACTING_AUDIO)
        started = time.monotonic()
        extracted = work / "extracted.wav"
        await media.extract_audio(original, extracted, self.settings)
        await self._finish(ProcessingStage.EXTRACTING_AUDIO, started)

        await self._begin(ProcessingStage.NORMALIZING)
        started = time.monotonic()
        peak = await media.peak_db(extracted, self.settings)
        if peak <= media.SILENCE_PEAK_DB:
            raise ProcessingFailedError("The recording seems to be silent.", f"peak level {peak} dBFS")
        gain = media.gain_for_peak(peak)
        audio = work / PROCESSED_AUDIO_NAME
        if gain is None:
            extracted.rename(audio)
        else:
            await media.apply_gain(extracted, audio, gain, self.settings)
            extracted.unlink(missing_ok=True)
        key = f"{meeting_prefix(claim.meeting_id)}/processed/{self.run_id}.wav"
        self._unrecorded_keys.append(key)
        await self.storage.save(key, _file_chunks(audio))
        await self._finish(
            ProcessingStage.NORMALIZING,
            started,
            meeting={"processed_audio_path": key},
            info={"peak_db": peak, "gain_db": gain},
        )
        self._unrecorded_keys.remove(key)
        if claim.processed_key and claim.processed_key != key:
            # Audio from an earlier job (e.g. before a retry) that the meeting no longer points at.
            await self._delete_quietly(claim.processed_key)
        return audio

    async def _persist(self, transcript: Transcript, started: float) -> None:
        """Replace the meeting's transcript and complete the job, in one transaction."""
        async with self.make_session() as session:
            job, meeting = await self._lock(session)
            await session.execute(delete(TranscriptSegment).where(TranscriptSegment.meeting_id == meeting.id))
            await session.execute(delete(Speaker).where(Speaker.meeting_id == meeting.id))

            speaker_ids: dict[str, uuid.UUID] = {}
            for segment in transcript.segments:
                if segment.speaker and segment.speaker not in speaker_ids:
                    speaker_ids[segment.speaker] = uuid.uuid4()
            if speaker_ids:
                await session.execute(
                    insert(Speaker),
                    [
                        {
                            "id": sid,
                            "meeting_id": meeting.id,
                            "speaker_identifier": label,
                            "display_name": f"Speaker {n}",
                        }
                        for n, (label, sid) in enumerate(speaker_ids.items(), start=1)
                    ],
                )

            segment_rows: list[dict[str, Any]] = []
            word_rows: list[dict[str, Any]] = []
            for index, segment in enumerate(transcript.segments):
                segment_id = uuid.uuid4()
                segment_rows.append(
                    {
                        "id": segment_id,
                        "meeting_id": meeting.id,
                        "speaker_id": speaker_ids.get(segment.speaker) if segment.speaker else None,
                        "segment_index": index,
                        "start_time": max(segment.start, 0.0),
                        "end_time": max(segment.end, segment.start, 0.0),
                        "text": segment.text.strip(),
                        "confidence": segment.confidence,
                    }
                )
                word_rows.extend(
                    {
                        "id": uuid.uuid4(),
                        "segment_id": segment_id,
                        "word_index": w_index,
                        "word": word.text,
                        "start_time": word.start,
                        "end_time": word.end,
                        "confidence": word.confidence,
                    }
                    for w_index, word in enumerate(segment.words)
                )
            if segment_rows:
                await session.execute(insert(TranscriptSegment), segment_rows)
            if word_rows:
                await session.execute(insert(TranscriptWord), word_rows)

            now = _now()
            self._record_stage(
                job,
                ProcessingStage.PERSISTING,
                "completed",
                seconds=time.monotonic() - started,
                info={"segments": len(segment_rows), "words": len(word_rows), "speakers": len(speaker_ids)},
            )
            job.status = JobStatus.COMPLETED
            job.current_stage = None
            job.completed_at = now
            meeting.status = MeetingStatus.COMPLETED
            meeting.processing_error = None
            meeting.completed_at = now
            await session.commit()
        await self._notify(MeetingStatus.COMPLETED)
        logger.info(
            "Processing completed", extra={**self._log, "segments": len(segment_rows), "speakers": len(speaker_ids)}
        )

    # --- job state -------------------------------------------------------------------------------

    async def _claim(self) -> _Claim | None:
        async with self.make_session() as session:
            meeting_id = await session.scalar(select(ProcessingJob.meeting_id).where(ProcessingJob.id == self.job_id))
            if meeting_id is None:
                logger.info("Job no longer exists; nothing to do", extra=self._log)
                return None
            meeting = await session.get(Meeting, meeting_id, with_for_update=True)
            job = await session.get(ProcessingJob, self.job_id, with_for_update=True)
            if meeting is None or job is None:
                return None
            if job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
                logger.info("Job is %s; nothing to do", job.status.value, extra=self._log)
                return None
            if meeting.original_file_path is None:  # not reachable through the API; fail rather than hang
                job.status = JobStatus.FAILED
                job.error_message = "meeting has no recording"
                job.completed_at = _now()
                meeting.status = MeetingStatus.FAILED
                meeting.processing_error = GENERIC_FAILURE
                await session.commit()
                return None

            details = dict(job.details or {})
            if job.status is JobStatus.RUNNING:
                logger.warning("Taking over a job whose previous run didn't finish", extra=self._log)
            stages = dict(details.get("stages") or {})
            audio_ready = (
                meeting.processed_audio_path is not None
                and (stages.get(ProcessingStage.NORMALIZING.value) or {}).get("state") == "completed"
            )
            details.update(run_id=self.run_id, attempts=int(details.get("attempts", 0)) + 1, stages=stages)
            job.details = details
            job.status = JobStatus.RUNNING
            job.started_at = _now()
            job.error_message = None
            meeting.status = MeetingStatus.PROCESSING
            meeting.processing_error = None
            await session.commit()

            self.meeting_id = meeting.id
            self._log["meeting_id"] = str(meeting.id)
            logger.info("Processing started", extra={**self._log, "attempt": details["attempts"]})
            claim = _Claim(
                meeting_id=meeting.id,
                original_key=meeting.original_file_path,
                processed_key=meeting.processed_audio_path,
                requested_language=meeting.requested_language,
                expected_speakers=meeting.expected_speakers,
                audio_ready=audio_ready,
            )
        await self._notify(MeetingStatus.PROCESSING)
        return claim

    async def _lock(self, session: AsyncSession) -> tuple[ProcessingJob, Meeting]:
        """Lock meeting then job, and check this run still owns the job."""
        meeting = await session.get(Meeting, self.meeting_id, with_for_update=True) if self.meeting_id else None
        job = await session.get(ProcessingJob, self.job_id, with_for_update=True)
        if meeting is None or job is None:
            raise JobStoppedError("the meeting or job was deleted")
        if job.status is not JobStatus.RUNNING:
            raise JobStoppedError(f"the job is {job.status.value}")
        if (job.details or {}).get("run_id") != self.run_id:
            raise JobStoppedError("another run took over the job")
        return job, meeting

    @staticmethod
    def _record_stage(
        job: ProcessingJob,
        stage: ProcessingStage,
        state: str,
        *,
        seconds: float | None = None,
        info: dict[str, Any] | None = None,
    ) -> None:
        details = dict(job.details or {})
        stages = dict(details.get("stages") or {})
        entry: dict[str, Any] = {"state": state}
        if seconds is not None:
            entry["seconds"] = round(seconds, 3)
        if info:
            entry.update(info)
        stages[stage.value] = entry
        details["stages"] = stages
        job.details = details  # a new dict, so SQLAlchemy sees the JSONB change

    async def _begin(self, stage: ProcessingStage) -> None:
        async with self.make_session() as session:
            job, meeting = await self._lock(session)
            self._record_stage(job, stage, "running")
            job.current_stage = stage
            status = STAGE_MEETING_STATUS[stage]
            if status is not None:
                meeting.status = status
            await session.commit()
            current = meeting.status
        await self._notify(current)
        self._stage = stage
        logger.info("Stage started", extra={**self._log, "stage": stage.value})

    async def _finish(
        self,
        stage: ProcessingStage,
        started: float,
        *,
        meeting: dict[str, Any] | None = None,
        info: dict[str, Any] | None = None,
        skipped: str | None = None,
    ) -> None:
        async with self.make_session() as session:
            job, row = await self._lock(session)
            extra = dict(info or {})
            if skipped:
                extra["reason"] = skipped
            self._record_stage(
                job, stage, "skipped" if skipped else "completed", seconds=time.monotonic() - started, info=extra
            )
            for name, value in (meeting or {}).items():
                setattr(row, name, value)
            await session.commit()
            current = row.status
        await self._notify(current)

    async def _fail(self, user_message: str, detail: str, **meeting_updates: Any) -> None:
        try:
            async with self.make_session() as session:
                job, meeting = await self._lock(session)
                if self._stage is not None:
                    self._record_stage(job, self._stage, "failed")
                job.status = JobStatus.FAILED
                job.error_message = detail[:4000]
                job.completed_at = _now()
                meeting.status = MeetingStatus.FAILED
                meeting.processing_error = user_message
                for name, value in meeting_updates.items():
                    setattr(meeting, name, value)
                await session.commit()
            await self._notify(MeetingStatus.FAILED)
        except JobStoppedError as stop:
            logger.info("Job stopped before its failure was recorded", extra={**self._log, "reason": str(stop)})
        finally:
            await self._discard_unrecorded()

    async def _notify(self, status: MeetingStatus) -> None:
        """Tell live listeners the meeting changed (best effort; the database is the source of truth)."""
        if self.notify is None or self.meeting_id is None:
            return
        try:
            await self.notify(self.meeting_id, status.value)
        except Exception:
            logger.warning("Could not publish a status update", exc_info=True, extra=self._log)

    async def _discard_unrecorded(self) -> None:
        for key in self._unrecorded_keys:
            await self._delete_quietly(key)
        self._unrecorded_keys.clear()

    async def _delete_quietly(self, key: str) -> None:
        # Keys are namespaced by meeting, so a file left behind goes when the meeting is deleted.
        try:
            await self.storage.delete(key)
        except Exception:
            logger.warning("Could not delete an unused processed file", exc_info=True, extra={"storage_key": key})

    # --- files -----------------------------------------------------------------------------------

    async def _local_file(self, key: str, fallback: Path) -> Path:
        """A filesystem path for ``key``: the stored file itself, or a copy for remote storage."""
        path = self.storage.local_path(key)
        if path is not None:
            return path
        async with aiofiles.open(fallback, "wb") as out:
            async for chunk in self.storage.open(key):
                await out.write(chunk)
        return fallback


async def _file_chunks(path: Path) -> AsyncIterator[bytes]:
    async with aiofiles.open(path, "rb") as source:
        while chunk := await source.read(COPY_CHUNK_BYTES):
            yield chunk
