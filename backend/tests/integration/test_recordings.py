"""Recording upload: POST /meetings/{id}/upload."""

import json
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any, cast

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.integrations.storage import get_storage
from app.models import Meeting, ProcessingJob
from app.models.enums import JobStatus, MeetingStatus
from app.workers.celery_app import PROCESS_MEETING_TASK, celery_app
from tests.integration.helpers import AuthedUser, data, error

API = "/api/v1/meetings"
MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 2048
WAV = b"RIFF\x24\x08\x00\x00WAVEfmt " + b"\x00" * 2048


async def _create(client: AsyncClient, user: AuthedUser, **fields: object) -> dict[str, Any]:
    resp = await client.post(API, json={"title": "Weekly sync", **fields}, headers=user.headers)
    assert resp.status_code == 201, resp.text
    return data(resp)  # type: ignore[no-any-return]


async def _upload(
    client: AsyncClient,
    user: AuthedUser,
    meeting_id: str,
    content: bytes = MP3,
    filename: str = "standup.mp3",
    content_type: str = "audio/mpeg",
) -> Any:
    return await client.post(
        f"{API}/{meeting_id}/upload", files={"file": (filename, content, content_type)}, headers=user.headers
    )


async def _row(meeting_id: str) -> Meeting:
    async with SessionLocal() as s:
        meeting = await s.get(Meeting, uuid.UUID(meeting_id))
        assert meeting is not None
        return meeting


async def _jobs(meeting_id: str) -> list[ProcessingJob]:
    async with SessionLocal() as s:
        stmt = select(ProcessingJob).where(ProcessingJob.meeting_id == uuid.UUID(meeting_id))
        return list((await s.execute(stmt.order_by(ProcessingJob.created_at))).scalars())


async def _set_status(meeting_id: str, status: MeetingStatus) -> None:
    async with SessionLocal() as s:
        await s.execute(update(Meeting).where(Meeting.id == uuid.UUID(meeting_id)).values(status=status))
        await s.commit()


async def _queued_messages() -> list[dict[str, Any]]:
    """Celery messages waiting on the `transcription` queue (a Redis list under the queue's name)."""
    raw = cast(list[str], await get_redis().lrange("transcription", 0, -1))  # type: ignore[misc]
    return [json.loads(m) for m in raw]


@pytest.fixture
def upload_limit_mb() -> Iterator[None]:
    """Lower the upload limit to 1 MB for one test."""
    settings = get_settings()
    original = settings.max_upload_size_mb
    settings.max_upload_size_mb = 1
    yield
    settings.max_upload_size_mb = original


# --- happy path ----------------------------------------------------------------------------------


async def test_upload_stores_file_creates_job_and_enqueues(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"])
    assert resp.status_code == 202, resp.text
    assert resp.json()["message"] == "Recording uploaded; processing queued"
    body = data(resp)
    assert body["status"] == "queued"
    assert body["has_recording"] is True
    assert body["original_filename"] == "standup.mp3"
    assert body["file_size"] == len(MP3)
    assert body["processing_error"] is None

    row = await _row(meeting["id"])
    assert row.original_file_path is not None
    assert row.original_file_path.startswith(f"meetings/{meeting['id']}/original/")
    assert row.original_file_path.endswith(".mp3") and "standup" not in row.original_file_path
    storage = get_storage()
    assert await storage.size(row.original_file_path) == len(MP3)

    [job] = await _jobs(meeting["id"])
    assert job.status is JobStatus.QUEUED and job.task_id == str(job.id)

    [message] = await _queued_messages()
    assert message["headers"]["task"] == PROCESS_MEETING_TASK
    assert message["headers"]["id"] == str(job.id)

    stats = data(await client.get(f"{API}/stats", headers=alice.headers))
    assert stats["in_progress"] == 1


async def test_upload_accepts_other_formats(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"], WAV, "Board Meeting.WAV", "audio/x-wav")
    assert resp.status_code == 202, resp.text
    assert data(resp)["original_filename"] == "Board Meeting.WAV"


async def test_filename_is_sanitized(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"], filename="../../secret/../call.mp3")
    assert resp.status_code == 202, resp.text
    assert data(resp)["original_filename"] == "call.mp3"


# --- ownership -----------------------------------------------------------------------------------


async def test_cannot_upload_to_someone_elses_meeting(client: AsyncClient, alice: AuthedUser, bob: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await _upload(client, bob, meeting["id"])
    assert resp.status_code == 404 and error(resp)["code"] == "MEETING_NOT_FOUND"
    resp = await _upload(client, alice, str(uuid.uuid4()))
    assert resp.status_code == 404 and error(resp)["code"] == "MEETING_NOT_FOUND"
    assert (await _row(meeting["id"])).original_file_path is None
    assert await _queued_messages() == []


async def test_requires_authentication(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await client.post(f"{API}/{meeting['id']}/upload", files={"file": ("a.mp3", MP3, "audio/mpeg")})
    assert resp.status_code == 401


# --- validation ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "filename", "content_type"),
    [
        (MP3, "notes.txt", "audio/mpeg"),  # extension not accepted
        (MP3, "standup", "audio/mpeg"),  # no extension
        (MP3, "standup.mp3", "text/plain"),  # wrong MIME type
        (b"just some text, really", "standup.mp3", "audio/mpeg"),  # signature mismatch
        (WAV, "standup.mp3", "audio/mpeg"),  # real WAV named .mp3
        (b"%PDF-1.7\n" + b"\x00" * 64, "slides.mp4", "video/mp4"),
        (b"", "empty.mp3", "audio/mpeg"),
    ],
)
async def test_rejects_unsupported_files(
    client: AsyncClient, alice: AuthedUser, content: bytes, filename: str, content_type: str
) -> None:
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"], content, filename, content_type)
    assert resp.status_code == 415, resp.text
    assert error(resp)["code"] == "UNSUPPORTED_RECORDING_FORMAT"
    row = await _row(meeting["id"])
    assert row.original_file_path is None and row.status is MeetingStatus.PENDING
    assert await _jobs(meeting["id"]) == []


async def test_missing_file_part(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await client.post(f"{API}/{meeting['id']}/upload", data={"other": "x"}, headers=alice.headers)
    assert resp.status_code == 422
    err = error(resp)
    assert err["code"] == "VALIDATION_ERROR" and err["details"][0]["loc"] == ["body", "file"]


async def test_requires_content_length(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)

    async def body() -> AsyncIterator[bytes]:  # a streamed body is sent chunked, without Content-Length
        yield b"--x\r\n"

    resp = await client.post(
        f"{API}/{meeting['id']}/upload",
        content=body(),
        headers={**alice.headers, "Content-Type": "multipart/form-data; boundary=x"},
    )
    assert resp.status_code == 411 and error(resp)["code"] == "LENGTH_REQUIRED"


@pytest.mark.usefixtures("upload_limit_mb")
async def test_rejects_oversized_body_before_reading(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"], MP3 + b"\x00" * (2 * 1024 * 1024))
    assert resp.status_code == 413
    err = error(resp)
    assert err["code"] == "RECORDING_TOO_LARGE" and err["details"] == {"max_bytes": 1024 * 1024}


@pytest.mark.usefixtures("upload_limit_mb")
async def test_rejects_oversized_file_within_multipart_allowance(client: AsyncClient, alice: AuthedUser) -> None:
    """Content-Length passes (limit + multipart allowance), but the file itself is over the limit."""
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"], MP3 + b"\x00" * (1024 * 1024))
    assert resp.status_code == 413 and error(resp)["code"] == "RECORDING_TOO_LARGE"
    assert not await get_storage().exists(f"meetings/{meeting['id']}")
    assert (await _row(meeting["id"])).status is MeetingStatus.PENDING


# --- state rules ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (MeetingStatus.QUEUED, "MEETING_PROCESSING"),
        (MeetingStatus.TRANSCRIBING, "MEETING_PROCESSING"),
        (MeetingStatus.COMPLETED, "RECORDING_ALREADY_PROCESSED"),
    ],
)
async def test_conflicting_states(client: AsyncClient, alice: AuthedUser, status: MeetingStatus, code: str) -> None:
    meeting = await _create(client, alice)
    await _set_status(meeting["id"], status)
    resp = await _upload(client, alice, meeting["id"])
    assert resp.status_code == 409 and error(resp)["code"] == code


async def test_second_upload_while_queued_conflicts(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    assert (await _upload(client, alice, meeting["id"])).status_code == 202
    resp = await _upload(client, alice, meeting["id"])
    assert resp.status_code == 409 and error(resp)["code"] == "MEETING_PROCESSING"
    assert len(await _jobs(meeting["id"])) == 1


@pytest.mark.parametrize("status", [MeetingStatus.FAILED, MeetingStatus.CANCELLED])
async def test_reupload_replaces_recording(client: AsyncClient, alice: AuthedUser, status: MeetingStatus) -> None:
    meeting = await _create(client, alice)
    assert (await _upload(client, alice, meeting["id"])).status_code == 202
    first = await _row(meeting["id"])
    assert first.original_file_path is not None
    storage = get_storage()
    processed_key = f"meetings/{meeting['id']}/processed/audio.wav"

    async def _bytes() -> AsyncIterator[bytes]:
        yield b"processed"

    await storage.save(processed_key, _bytes())
    async with SessionLocal() as s:
        await s.execute(
            update(Meeting)
            .where(Meeting.id == first.id)
            .values(status=status, processed_audio_path=processed_key, duration=61.0, processing_error="boom")
        )
        await s.execute(
            update(ProcessingJob).where(ProcessingJob.meeting_id == first.id).values(status=JobStatus.FAILED)
        )
        await s.commit()

    resp = await _upload(client, alice, meeting["id"], WAV, "retake.wav", "audio/wav")
    assert resp.status_code == 202, resp.text
    body = data(resp)
    assert body["original_filename"] == "retake.wav" and body["status"] == "queued"
    assert body["duration"] is None and body["processing_error"] is None

    second = await _row(meeting["id"])
    assert second.original_file_path != first.original_file_path and second.processed_audio_path is None
    assert await storage.exists(second.original_file_path or "")
    assert not await storage.exists(first.original_file_path)
    assert not await storage.exists(processed_key)
    assert [j.status for j in await _jobs(meeting["id"])] == [JobStatus.FAILED, JobStatus.QUEUED]


# --- broker failure ------------------------------------------------------------------------------


async def test_enqueue_failure_marks_meeting_failed(
    client: AsyncClient, alice: AuthedUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise ConnectionError("broker down")

    monkeypatch.setattr(celery_app, "send_task", broken)
    meeting = await _create(client, alice)
    resp = await _upload(client, alice, meeting["id"])
    assert resp.status_code == 503 and error(resp)["code"] == "PROCESSING_UNAVAILABLE"

    row = await _row(meeting["id"])
    assert row.status is MeetingStatus.FAILED and row.processing_error
    assert row.original_file_path is not None and await get_storage().exists(row.original_file_path)
    [job] = await _jobs(meeting["id"])
    assert job.status is JobStatus.FAILED and job.completed_at is not None

    # The meeting can be uploaded to again once the broker is back.
    monkeypatch.undo()
    assert (await _upload(client, alice, meeting["id"])).status_code == 202
