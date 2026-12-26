"""The processing pipeline (real FFmpeg, fake speech engine) and the status / retry / cancel endpoints."""

import asyncio
import json
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update

from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.integrations.storage import get_storage
from app.models import Meeting, ProcessingJob, TranscriptSegment, TranscriptWord
from app.models.enums import JobStatus, MeetingStatus, ProcessingStage
from app.processing import media, pipeline
from app.processing.engines import Diarizer, FakeSpeechEngine, SpeechEngine, Transcript, get_speech_engine
from app.processing.errors import JobStoppedError, StageSkippedError
from app.processing.pipeline import JobRunner
from app.workers.tasks.maintenance import fail_stuck_jobs
from app.workers.tasks.transcription import process_meeting
from tests.integration.helpers import AuthedUser, data, error

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="FFmpeg is not installed"
)

API = "/api/v1/meetings"


# --- media fixtures (generated once per session with FFmpeg) ---------------------------------------


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)  # noqa: S603, S607


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("media")
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=3"]
    _ffmpeg(*tone, "-c:a", "aac", str(d / "tone.m4a"))
    # lavfi's sine peaks at -18 dBFS: -10 dB more is quiet but within the gain cap; -30 dB more is beyond it.
    _ffmpeg(*tone, "-af", "volume=-10dB", str(d / "quiet.wav"))
    _ffmpeg(*tone, "-af", "volume=-30dB", str(d / "very-quiet.wav"))
    _ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2", str(d / "silent.wav"))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=61", "-ar", "8000", str(d / "long.wav"))
    video = ["-f", "lavfi", "-i", "testsrc=duration=2:size=64x64:rate=5"]
    _ffmpeg(*video, "-c:v", "mpeg4", str(d / "video-only.mp4"))
    _ffmpeg(*video, *tone, "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(d / "video.mp4"))
    (d / "corrupt.mp3").write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 40)
    return d


def _probe_json(path: Path) -> dict[str, Any]:
    out = subprocess.run(  # noqa: S603
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(path)],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return cast(dict[str, Any], json.loads(out))


# --- helpers -------------------------------------------------------------------------------------


@pytest.fixture
def settings() -> Iterator[Settings]:
    """The live settings object; any attribute a test changes is restored afterwards."""
    live = get_settings()
    saved = live.model_dump()
    yield live
    for name, value in saved.items():
        setattr(live, name, value)


async def _upload(client: AsyncClient, user: AuthedUser, path: Path, **fields: object) -> tuple[str, uuid.UUID]:
    resp = await client.post(API, json={"title": path.stem, **fields}, headers=user.headers)
    meeting_id = data(resp)["id"]
    with path.open("rb") as fh:
        resp = await client.post(
            f"{API}/{meeting_id}/upload", files={"file": (path.name, fh.read(), "application/octet-stream")},
            headers=user.headers,
        )  # fmt: skip
    assert resp.status_code == 202, resp.text
    async with SessionLocal() as s:
        job_id = await s.scalar(select(ProcessingJob.id).where(ProcessingJob.meeting_id == uuid.UUID(meeting_id)))
    assert job_id is not None
    return meeting_id, job_id


def _runner(
    job_id: uuid.UUID,
    engine: SpeechEngine | None = None,
    diarizer: Diarizer | None = None,
    settings: Settings | None = None,
) -> JobRunner:
    speech = engine or FakeSpeechEngine()
    return JobRunner(
        job_id,
        make_session=SessionLocal,
        storage=get_storage(),
        settings=settings or get_settings(),
        speech_engine=lambda: speech,
        diarizer=lambda: diarizer,
    )


async def _meeting(meeting_id: str) -> Meeting:
    async with SessionLocal() as s:
        meeting = await s.get(Meeting, uuid.UUID(meeting_id))
        assert meeting is not None
        return meeting


async def _job(job_id: uuid.UUID) -> ProcessingJob:
    async with SessionLocal() as s:
        job = await s.get(ProcessingJob, job_id)
        assert job is not None
        return job


async def _count(model: Any, meeting_id: str) -> int:
    async with SessionLocal() as s:
        if model is TranscriptWord:
            stmt = (
                select(func.count())
                .select_from(TranscriptWord)
                .join(TranscriptSegment, TranscriptWord.segment_id == TranscriptSegment.id)
                .where(TranscriptSegment.meeting_id == uuid.UUID(meeting_id))
            )
        else:
            stmt = select(func.count()).select_from(model).where(model.meeting_id == uuid.UUID(meeting_id))
        return int(await s.scalar(stmt) or 0)


def _processed_files(meeting_id: str) -> list[str]:
    """Storage keys of the meeting's normalized audio files (at most one should ever be left)."""
    root = get_storage().local_path(f"meetings/{meeting_id}/processed")
    assert root is not None
    if not root.is_dir():
        return []
    return sorted(f"meetings/{meeting_id}/processed/{p.name}" for p in root.iterdir() if p.is_file())


async def _status(client: AsyncClient, user: AuthedUser, meeting_id: str) -> dict[str, Any]:
    resp = await client.get(f"{API}/{meeting_id}/status", headers=user.headers)
    assert resp.status_code == 200, resp.text
    return cast(dict[str, Any], data(resp))


def _stages(status: dict[str, Any]) -> dict[str, str]:
    return {s["stage"]: s["state"] for s in status["job"]["stages"]}


# --- the pipeline --------------------------------------------------------------------------------


async def test_full_pipeline(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")

    assert await _runner(job_id).run() is JobStatus.COMPLETED

    meeting = await _meeting(meeting_id)
    assert meeting.status is MeetingStatus.COMPLETED and meeting.completed_at is not None
    assert meeting.duration == pytest.approx(3.0, abs=0.1)
    assert meeting.language == "en" and meeting.processing_error is None
    assert meeting.processed_audio_path is not None
    assert _processed_files(meeting_id) == [meeting.processed_audio_path]
    processed = get_storage().local_path(meeting.processed_audio_path)
    assert processed is not None
    [stream] = _probe_json(processed)["streams"]
    assert (stream["sample_rate"], stream["channels"], stream["codec_name"]) == ("16000", 1, "pcm_s16le")

    assert await _count(TranscriptSegment, meeting_id) == 1  # 3 s of audio, 5 s placeholder segments
    assert await _count(TranscriptWord, meeting_id) == 3

    job = await _job(job_id)
    assert job.status is JobStatus.COMPLETED and job.completed_at is not None and job.current_stage is None
    status = await _status(client, alice, meeting_id)
    assert status["status"] == "completed" and status["duration"] == pytest.approx(3.0, abs=0.1)
    assert status["job"]["attempts"] == 1 and status["job"]["retry_count"] == 0
    assert _stages(status) == {
        "validating": "completed",
        "extracting_audio": "completed",
        "normalizing": "completed",
        "transcribing": "completed",
        "aligning": "completed",
        "diarizing": "skipped",
        "persisting": "completed",
    }
    assert all(s["seconds"] is not None for s in status["job"]["stages"])

    stats = data(await client.get(f"{API}/stats", headers=alice.headers))
    assert stats["completed"] == 1 and stats["total_duration_seconds"] == pytest.approx(3.0, abs=0.1)


async def test_requested_language_and_video_input(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "video.mp4", language="de")
    assert await _runner(job_id).run() is JobStatus.COMPLETED
    meeting = await _meeting(meeting_id)
    assert meeting.language == "de" and meeting.duration == pytest.approx(2.0, abs=0.2)


async def test_quiet_recordings_are_amplified(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "quiet.wav")
    assert await _runner(job_id).run() is JobStatus.COMPLETED
    normalizing = (await _job(job_id)).details["stages"]["normalizing"]
    assert normalizing["peak_db"] == pytest.approx(-28, abs=1) and normalizing["gain_db"] == pytest.approx(27, abs=1)
    processed = get_storage().local_path((await _meeting(meeting_id)).processed_audio_path or "")
    assert processed is not None
    assert await media.peak_db(processed, get_settings()) == pytest.approx(media.TARGET_PEAK_DB, abs=0.6)

    # Gain is capped, so very quiet recordings are raised by at most MAX_GAIN_DB.
    meeting_id, job_id = await _upload(client, alice, media_dir / "very-quiet.wav")
    assert await _runner(job_id).run() is JobStatus.COMPLETED
    assert (await _job(job_id)).details["stages"]["normalizing"]["gain_db"] == media.MAX_GAIN_DB


@pytest.mark.parametrize(
    ("fixture", "message", "failed_stage"),
    [
        ("video-only.mp4", "The recording has no audio track.", "validating"),
        ("corrupt.mp3", media.UNREADABLE, "validating"),
        ("silent.wav", "The recording seems to be silent.", "normalizing"),
    ],
)
async def test_unprocessable_recordings_fail_with_a_reason(
    client: AsyncClient, alice: AuthedUser, media_dir: Path, fixture: str, message: str, failed_stage: str
) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / fixture)
    assert await _runner(job_id).run() is JobStatus.FAILED

    meeting = await _meeting(meeting_id)
    assert meeting.status is MeetingStatus.FAILED and meeting.processing_error == message
    assert meeting.processed_audio_path is None
    assert _processed_files(meeting_id) == []
    job = await _job(job_id)
    assert job.status is JobStatus.FAILED and job.error_message and job.completed_at is not None
    assert _stages(await _status(client, alice, meeting_id))[failed_stage] == "failed"
    assert await _count(TranscriptSegment, meeting_id) == 0


async def test_recordings_over_the_duration_limit_fail(
    client: AsyncClient, alice: AuthedUser, media_dir: Path, settings: Settings
) -> None:
    settings.max_recording_duration_minutes = 1
    meeting_id, job_id = await _upload(client, alice, media_dir / "long.wav")
    assert await _runner(job_id, settings=settings).run() is JobStatus.FAILED
    meeting = await _meeting(meeting_id)
    assert meeting.processing_error == "The recording is longer than the 1-minute limit."
    assert meeting.duration == pytest.approx(61.0, abs=0.2)  # still recorded, so the user sees why


async def test_unavailable_engine_and_unexpected_errors(
    client: AsyncClient, alice: AuthedUser, media_dir: Path, settings: Settings
) -> None:
    settings.transcription_engine = "whisperx"
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    runner = JobRunner(
        job_id,
        make_session=SessionLocal,
        storage=get_storage(),
        settings=settings,
        speech_engine=lambda: get_speech_engine(settings),
        diarizer=lambda: None,
    )
    assert await runner.run() is JobStatus.FAILED
    assert (await _meeting(meeting_id)).processing_error == "Speech recognition isn't available on this server."

    class Broken(FakeSpeechEngine):
        def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
            raise RuntimeError("model exploded")

    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    assert await _runner(job_id, engine=Broken()).run() is JobStatus.FAILED
    assert (await _meeting(meeting_id)).processing_error == pipeline.GENERIC_FAILURE
    assert (await _job(job_id)).error_message == "RuntimeError: model exploded"
    assert _stages(await _status(client, alice, meeting_id))["transcribing"] == "failed"


async def test_speaker_labels_are_persisted(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    class TwoSpeakers:
        name = "test"

        def diarize(self, transcript: Transcript, audio: Path, *, expected_speakers: int | None) -> Transcript:
            from dataclasses import replace

            labels = ["SPEAKER_01", "SPEAKER_00"]
            segments = tuple(replace(s, speaker=labels[i % 2]) for i, s in enumerate(transcript.segments))
            return replace(transcript, segments=segments)

    meeting_id, job_id = await _upload(client, alice, media_dir / "long.wav")
    assert await _runner(job_id, diarizer=TwoSpeakers()).run() is JobStatus.COMPLETED
    async with SessionLocal() as s:
        rows = (
            await s.execute(
                select(TranscriptSegment.segment_index, TranscriptSegment.speaker_id)
                .where(TranscriptSegment.meeting_id == uuid.UUID(meeting_id))
                .order_by(TranscriptSegment.segment_index)
            )
        ).all()
    assert len(rows) == 13  # 61 s / 5 s
    assert rows[0].speaker_id != rows[1].speaker_id and rows[0].speaker_id == rows[2].speaker_id
    listed = data(await client.get(API, headers=alice.headers))["items"]
    assert next(m for m in listed if m["id"] == meeting_id)["speaker_count"] == 2


async def test_optional_stages_are_skipped_not_failed(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    class NoAligner(FakeSpeechEngine):
        def align(self, transcript: Transcript, audio: Path) -> Transcript:
            raise StageSkippedError("word timings aren't available for language 'xx'")

    class Unloadable:
        name = "test"

        def diarize(self, transcript: Transcript, audio: Path, *, expected_speakers: int | None) -> Transcript:
            raise StageSkippedError("the speaker identification model couldn't be loaded")

    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    assert await _runner(job_id, engine=NoAligner(), diarizer=Unloadable()).run() is JobStatus.COMPLETED
    stages = {s["stage"]: s for s in (await _status(client, alice, meeting_id))["job"]["stages"]}
    assert stages["aligning"]["state"] == "skipped"
    assert stages["aligning"]["reason"] == "word timings aren't available for language 'xx'"
    assert stages["diarizing"]["state"] == "skipped"
    assert stages["diarizing"]["reason"] == "the speaker identification model couldn't be loaded"
    assert await _count(TranscriptSegment, meeting_id) > 0
    assert await _count(TranscriptWord, meeting_id) == 0  # segments without word timings


async def test_one_expected_speaker_needs_no_diarizer(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "long.wav", expected_speakers=1)
    assert await _runner(job_id, diarizer=None).run() is JobStatus.COMPLETED
    assert _stages(await _status(client, alice, meeting_id))["diarizing"] == "completed"
    assert (await _job(job_id)).details["stages"]["diarizing"]["engine"] == "single-speaker"
    speakers = data(await client.get(f"{API}/{meeting_id}/speakers", headers=alice.headers))
    assert [s["speaker_identifier"] for s in speakers] == ["SPEAKER_00"]
    async with SessionLocal() as s:
        unlabelled = await s.scalar(
            select(func.count())
            .select_from(TranscriptSegment)
            .where(TranscriptSegment.meeting_id == uuid.UUID(meeting_id), TranscriptSegment.speaker_id.is_(None))
        )
    assert unlabelled == 0


async def test_hitting_the_time_limit_is_recorded(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")

    class Slow(FakeSpeechEngine):
        def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
            time.sleep(1.5)  # runs in a worker thread, as real transcription does
            return super().transcribe(audio, language=language)

    runner = _runner(job_id, engine=Slow())
    runner.deadline_seconds = 1.0
    assert await runner.run() is JobStatus.FAILED

    meeting = await _meeting(meeting_id)
    assert meeting.status is MeetingStatus.FAILED and meeting.processing_error == pipeline.TIMEOUT_FAILURE
    job = await _job(job_id)
    assert job.status is JobStatus.FAILED and "time limit" in (job.error_message or "")
    assert _stages(await _status(client, alice, meeting_id))["transcribing"] == "failed"


def test_the_deadline_falls_inside_the_task_time_limit(settings: Settings) -> None:
    for limit in (4 * 60 * 60, 600, 100):
        settings.processing_task_time_limit_seconds = limit
        deadline = _runner(uuid.uuid4(), settings=settings).deadline_seconds
        assert 0 < deadline < limit
    assert _runner(uuid.uuid4(), settings=settings).deadline_seconds == 50  # half of a very short limit


# --- cancellation, redelivery, takeover ----------------------------------------------------------


async def test_cancel_during_a_stage_stops_before_the_next(
    client: AsyncClient, alice: AuthedUser, media_dir: Path
) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    loop = asyncio.get_running_loop()
    aligned: list[bool] = []

    class CancelledMidway(FakeSpeechEngine):
        def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
            # The user cancels while transcription is under way (this runs in a worker thread).
            cancel = client.post(f"{API}/{meeting_id}/cancel", headers=alice.headers)
            resp = asyncio.run_coroutine_threadsafe(cancel, loop).result(timeout=10)
            assert resp.status_code == 200, resp.text
            return super().transcribe(audio, language=language)

        def align(self, transcript: Transcript, audio: Path) -> Transcript:
            aligned.append(True)
            return super().align(transcript, audio)

    assert await _runner(job_id, engine=CancelledMidway()).run() is None
    assert aligned == []
    meeting = await _meeting(meeting_id)
    assert meeting.status is MeetingStatus.CANCELLED and meeting.processing_error is None
    assert (await _job(job_id)).status is JobStatus.CANCELLED
    assert await _count(TranscriptSegment, meeting_id) == 0
    status = await _status(client, alice, meeting_id)
    assert status["job"]["current_stage"] is None and _stages(status)["transcribing"] == "pending"


async def test_jobs_that_are_not_runnable_are_ignored(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    assert (await client.post(f"{API}/{meeting_id}/cancel", headers=alice.headers)).status_code == 200
    assert await _runner(job_id).run() is None  # cancelled while queued
    assert await _runner(uuid.uuid4()).run() is None  # unknown job (e.g. meeting deleted)
    assert (await _meeting(meeting_id)).status is MeetingStatus.CANCELLED


async def test_a_completed_job_is_not_run_twice(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    assert await _runner(job_id).run() is JobStatus.COMPLETED
    assert await _runner(job_id).run() is None  # duplicate delivery
    assert await _count(TranscriptSegment, meeting_id) == 1


class WorkerCrash(BaseException):
    """Stands in for the worker process dying mid-job."""


async def test_redelivered_job_reuses_normalized_audio(
    client: AsyncClient, alice: AuthedUser, media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")

    class Crashes(FakeSpeechEngine):
        def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
            raise WorkerCrash

    with pytest.raises(WorkerCrash):
        await _runner(job_id, engine=Crashes()).run()
    job = await _job(job_id)
    assert job.status is JobStatus.RUNNING  # nobody recorded the crash

    async def must_not_decode_again(*_args: object) -> None:
        raise AssertionError("the audio should be reused")

    monkeypatch.setattr(media, "extract_audio", must_not_decode_again)
    assert await _runner(job_id).run() is JobStatus.COMPLETED
    status = await _status(client, alice, meeting_id)
    assert status["job"]["attempts"] == 2 and status["status"] == "completed"
    assert await _count(TranscriptSegment, meeting_id) == 1


async def test_a_run_that_was_taken_over_stops_writing(client: AsyncClient, alice: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    first = _runner(job_id)
    assert await first._claim() is not None
    # The task is redelivered while the first run is still alive; the second run takes over.
    assert await _runner(job_id).run() is JobStatus.COMPLETED
    with pytest.raises(JobStoppedError):
        await first._begin(ProcessingStage.VALIDATING)
    assert (await _meeting(meeting_id)).status is MeetingStatus.COMPLETED


async def test_a_run_taken_over_while_normalizing_keeps_the_new_runs_audio(
    client: AsyncClient, alice: AuthedUser, media_dir: Path
) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    storage = get_storage()

    class TakenOverWhileSaving:
        """The first run's storage: while it stores its audio, a redelivered run takes over and completes."""

        def __getattr__(self, name: str) -> Any:
            return getattr(storage, name)

        async def save(self, key: str, chunks: Any, **kwargs: Any) -> Any:
            if "/processed/" in key:
                assert await _runner(job_id).run() is JobStatus.COMPLETED
            return await storage.save(key, chunks, **kwargs)

    first = _runner(job_id)
    first.storage = cast(Any, TakenOverWhileSaving())
    assert await first.run() is None  # stopped: the other run owns the job

    meeting = await _meeting(meeting_id)
    assert meeting.status is MeetingStatus.COMPLETED and meeting.processed_audio_path is not None
    # The stopped run cleans up only its own file, never the audio the completed run recorded.
    assert await storage.exists(meeting.processed_audio_path)
    processed = storage.local_path(meeting.processed_audio_path)
    assert processed is not None and [p.name for p in processed.parent.iterdir()] == [processed.name]


async def test_deleting_the_meeting_mid_run_leaves_no_files(
    client: AsyncClient, alice: AuthedUser, media_dir: Path
) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    loop = asyncio.get_running_loop()

    class DeletedMidway(FakeSpeechEngine):
        def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
            delete = client.delete(f"{API}/{meeting_id}", headers=alice.headers)
            assert asyncio.run_coroutine_threadsafe(delete, loop).result(timeout=10).status_code == 204
            return super().transcribe(audio, language=language)

    assert await _runner(job_id, engine=DeletedMidway()).run() is None
    assert _processed_files(meeting_id) == []


# --- endpoints -----------------------------------------------------------------------------------


async def test_status_before_and_after_upload(
    client: AsyncClient, alice: AuthedUser, bob: AuthedUser, media_dir: Path
) -> None:
    created = data(await client.post(API, json={"title": "Empty"}, headers=alice.headers))
    status = await _status(client, alice, created["id"])
    assert status == {
        "meeting_id": created["id"],
        "status": "pending",
        "processing_error": None,
        "duration": None,
        "job": None,
    }
    meeting_id, _ = await _upload(client, alice, media_dir / "tone.m4a")
    status = await _status(client, alice, meeting_id)
    assert status["status"] == "queued" and status["job"]["status"] == "queued"
    assert set(_stages(status).values()) == {"pending"} and status["job"]["attempts"] == 0

    resp = await client.get(f"{API}/{meeting_id}/status", headers=bob.headers)
    assert resp.status_code == 404 and error(resp)["code"] == "MEETING_NOT_FOUND"


async def test_retry_after_failure(client: AsyncClient, alice: AuthedUser, media_dir: Path, settings: Settings) -> None:
    settings.transcription_engine = "whisperx"  # first attempt fails: no engine
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    first = JobRunner(
        job_id, make_session=SessionLocal, storage=get_storage(), settings=settings,
        speech_engine=lambda: get_speech_engine(settings), diarizer=lambda: None,
    )  # fmt: skip
    assert await first.run() is JobStatus.FAILED
    first_audio = (await _meeting(meeting_id)).processed_audio_path
    assert first_audio is not None and _processed_files(meeting_id) == [first_audio]
    await get_redis().delete("transcription")

    resp = await client.post(f"{API}/{meeting_id}/retry", headers=alice.headers)
    assert resp.status_code == 202, resp.text
    assert resp.json()["message"] == "Processing queued"
    body = data(resp)
    assert body["status"] == "queued" and body["processing_error"] is None

    async with SessionLocal() as s:
        jobs = (await s.scalars(select(ProcessingJob).where(ProcessingJob.meeting_id == uuid.UUID(meeting_id)))).all()
    retry = next(j for j in jobs if j.id != job_id)
    assert retry.status is JobStatus.QUEUED and retry.retry_count == 1
    [message] = await get_redis().lrange("transcription", 0, -1)  # type: ignore[misc]
    assert json.loads(message)["headers"]["id"] == str(retry.id)

    assert await _runner(retry.id).run() is JobStatus.COMPLETED
    status = await _status(client, alice, meeting_id)
    assert status["job"]["id"] == str(retry.id) and status["job"]["retry_count"] == 1
    retried_audio = (await _meeting(meeting_id)).processed_audio_path
    assert retried_audio != first_audio and _processed_files(meeting_id) == [retried_audio]


@pytest.mark.parametrize(
    ("status", "has_recording", "code"),
    [
        (MeetingStatus.PENDING, False, "RECORDING_REQUIRED"),
        (MeetingStatus.FAILED, False, "RECORDING_REQUIRED"),
        (MeetingStatus.QUEUED, True, "MEETING_PROCESSING"),
        (MeetingStatus.TRANSCRIBING, True, "MEETING_PROCESSING"),
        (MeetingStatus.COMPLETED, True, "RECORDING_ALREADY_PROCESSED"),
    ],
)
async def test_retry_conflicts(
    client: AsyncClient, alice: AuthedUser, status: MeetingStatus, has_recording: bool, code: str
) -> None:
    meeting = data(await client.post(API, json={"title": "x"}, headers=alice.headers))
    async with SessionLocal() as s:
        await s.execute(
            update(Meeting)
            .where(Meeting.id == uuid.UUID(meeting["id"]))
            .values(status=status, original_file_path="meetings/x/original/a.mp3" if has_recording else None)
        )
        await s.commit()
    resp = await client.post(f"{API}/{meeting['id']}/retry", headers=alice.headers)
    assert resp.status_code == 409 and error(resp)["code"] == code


async def test_cancel_rules(client: AsyncClient, alice: AuthedUser, bob: AuthedUser, media_dir: Path) -> None:
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    resp = await client.post(f"{API}/{meeting_id}/cancel", headers=bob.headers)
    assert resp.status_code == 404

    resp = await client.post(f"{API}/{meeting_id}/cancel", headers=alice.headers)
    assert resp.status_code == 200 and resp.json()["message"] == "Processing cancelled"
    assert data(resp)["status"] == "cancelled"
    job = await _job(job_id)
    assert job.status is JobStatus.CANCELLED and job.completed_at is not None

    resp = await client.post(f"{API}/{meeting_id}/cancel", headers=alice.headers)
    assert resp.status_code == 409 and error(resp)["code"] == "NOTHING_TO_CANCEL"
    # A cancelled meeting can be retried.
    assert (await client.post(f"{API}/{meeting_id}/retry", headers=alice.headers)).status_code == 202


# --- worker tasks --------------------------------------------------------------------------------


async def test_celery_task_runs_the_pipeline(
    client: AsyncClient, alice: AuthedUser, media_dir: Path, settings: Settings
) -> None:
    settings.transcription_engine = "fake"
    meeting_id, job_id = await _upload(client, alice, media_dir / "tone.m4a")
    # The task calls asyncio.run itself, so run it off this test's event loop.
    assert await asyncio.to_thread(process_meeting.run, str(job_id)) == "completed"
    assert (await _meeting(meeting_id)).status is MeetingStatus.COMPLETED
    assert await asyncio.to_thread(process_meeting.run, "not-a-uuid") is None


async def test_stuck_jobs_are_failed(
    client: AsyncClient, alice: AuthedUser, media_dir: Path, settings: Settings
) -> None:
    stuck_meeting, stuck_job = await _upload(client, alice, media_dir / "tone.m4a")
    _, live_job = await _upload(client, alice, media_dir / "tone.m4a")
    long_ago = datetime.now(UTC) - timedelta(seconds=settings.processing_task_time_limit_seconds + 3600)
    async with SessionLocal() as s:
        await s.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == stuck_job)
            .values(status=JobStatus.RUNNING, started_at=long_ago)
        )
        await s.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == live_job)
            .values(status=JobStatus.RUNNING, started_at=datetime.now(UTC))
        )
        await s.commit()

    assert await asyncio.to_thread(fail_stuck_jobs.run) == 1
    assert (await _job(stuck_job)).status is JobStatus.FAILED
    meeting = await _meeting(stuck_meeting)
    assert meeting.status is MeetingStatus.FAILED and meeting.processing_error
    assert (await _job(live_job)).status is JobStatus.RUNNING
    assert await asyncio.to_thread(fail_stuck_jobs.run) == 0
