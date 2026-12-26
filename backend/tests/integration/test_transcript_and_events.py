"""Transcript, speakers and audio endpoints; live status events (SSE over Redis pub/sub)."""

import asyncio
import json
import shutil
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.events import meeting_channel, publish_meeting_event
from app.core.redis import get_redis
from app.integrations.storage import get_storage
from app.models import ProcessingJob, User
from app.models.enums import JobStatus, MeetingStatus
from app.processing.engines import FakeSpeechEngine, Transcript
from app.processing.pipeline import JobRunner
from app.schemas.processing import ProcessingStatusRead
from app.services.events import status_events
from tests.integration.helpers import AuthedUser, data, error

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed")

API = "/api/v1/meetings"


@pytest.fixture(scope="module")
def tone(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """A 12-second WAV file's bytes."""
    path = tmp_path_factory.mktemp("media") / "tone.wav"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=12", str(path)],  # noqa: S607
        check=True,
    )
    return path.read_bytes()


async def _upload(client: AsyncClient, user: AuthedUser, audio: bytes) -> tuple[str, uuid.UUID]:
    meeting_id = data(await client.post(API, json={"title": "Sync"}, headers=user.headers))["id"]
    resp = await client.post(
        f"{API}/{meeting_id}/upload", files={"file": ("tone.wav", audio, "audio/wav")}, headers=user.headers
    )
    assert resp.status_code == 202, resp.text
    async with SessionLocal() as s:
        job_id = await s.scalar(select(ProcessingJob.id).where(ProcessingJob.meeting_id == uuid.UUID(meeting_id)))
    assert job_id is not None
    return meeting_id, job_id


class AlternatingSpeakers:
    name = "test"

    def diarize(self, transcript: Transcript, audio: Path, *, expected_speakers: int | None) -> Transcript:
        from dataclasses import replace

        segments = tuple(replace(s, speaker=f"SPEAKER_0{i % 2}") for i, s in enumerate(transcript.segments))
        return replace(transcript, segments=segments)


async def _process(job_id: uuid.UUID, **kwargs: Any) -> JobStatus | None:
    engine = FakeSpeechEngine()
    diarizer = kwargs.pop("diarizer", None)
    return await JobRunner(
        job_id,
        make_session=SessionLocal,
        storage=get_storage(),
        settings=get_settings(),
        speech_engine=lambda: engine,
        diarizer=lambda: diarizer,
        **kwargs,
    ).run()


# --- transcript and speakers ---------------------------------------------------------------------


async def test_transcript_and_speakers(client: AsyncClient, alice: AuthedUser, bob: AuthedUser, tone: bytes) -> None:
    meeting_id, job_id = await _upload(client, alice, tone)
    resp = await client.get(f"{API}/{meeting_id}/transcript", headers=alice.headers)
    assert resp.status_code == 409 and error(resp)["code"] == "TRANSCRIPT_NOT_READY"
    assert data(await client.get(f"{API}/{meeting_id}/speakers", headers=alice.headers)) == []

    assert await _process(job_id, diarizer=AlternatingSpeakers()) is JobStatus.COMPLETED

    transcript = data(await client.get(f"{API}/{meeting_id}/transcript", headers=alice.headers))
    assert transcript["meeting_id"] == meeting_id and transcript["language"] == "en"
    assert transcript["duration"] == pytest.approx(12.0, abs=0.1)
    segments = transcript["segments"]
    assert [s["segment_index"] for s in segments] == [0, 1, 2]
    assert [s["text"] for s in segments] == [f"Placeholder segment {n}." for n in (1, 2, 3)]
    assert segments[0]["start_time"] == 0 and segments[-1]["end_time"] == pytest.approx(12.0, abs=0.1)
    assert [w["word"] for w in segments[0]["words"]] == ["Placeholder", "segment", "1."]
    speakers = transcript["speakers"]
    assert [(s["speaker_identifier"], s["display_name"]) for s in speakers] == [
        ("SPEAKER_00", "Speaker 1"),
        ("SPEAKER_01", "Speaker 2"),
    ]
    by_label = {s["speaker_identifier"]: s["id"] for s in speakers}
    assert [s["speaker_id"] for s in segments] == [
        by_label["SPEAKER_00"],
        by_label["SPEAKER_01"],
        by_label["SPEAKER_00"],
    ]
    assert data(await client.get(f"{API}/{meeting_id}/speakers", headers=alice.headers)) == speakers

    for path in ("transcript", "speakers"):
        resp = await client.get(f"{API}/{meeting_id}/{path}", headers=bob.headers)
        assert resp.status_code == 404 and error(resp)["code"] == "MEETING_NOT_FOUND"


# --- audio ---------------------------------------------------------------------------------------


async def test_audio_streaming_with_ranges(
    client: AsyncClient, alice: AuthedUser, bob: AuthedUser, tone: bytes
) -> None:
    meeting_id, job_id = await _upload(client, alice, tone)
    resp = await client.post(f"{API}/{meeting_id}/audio-url", headers=alice.headers)
    assert resp.status_code == 404 and error(resp)["code"] == "AUDIO_NOT_AVAILABLE"
    assert await _process(job_id) is JobStatus.COMPLETED

    resp = await client.post(f"{API}/{meeting_id}/audio-url", headers=bob.headers)
    assert resp.status_code == 404
    body = data(await client.post(f"{API}/{meeting_id}/audio-url", headers=alice.headers))
    assert body["url"].startswith(f"http://testserver{API}/{meeting_id}/audio?token=")
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC) + timedelta(minutes=55)

    full = await client.get(body["url"])  # no Authorization header: the token is the credential
    assert full.status_code == 200 and full.headers["content-type"] == "audio/wav"
    assert full.headers["accept-ranges"] == "bytes" and full.content[:4] == b"RIFF"
    size = len(full.content)
    assert size == 12 * 16000 * 2 + 44 or abs(size - 12 * 16000 * 2) < 1024  # 12 s, 16 kHz, 16-bit mono

    part = await client.get(body["url"], headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == full.content[100:200]
    assert part.headers["content-range"] == f"bytes 100-199/{size}"


async def test_audio_tokens_are_scoped_and_expire(client: AsyncClient, alice: AuthedUser, tone: bytes) -> None:
    meeting_id, job_id = await _upload(client, alice, tone)
    other_id, other_job = await _upload(client, alice, tone)
    assert await _process(job_id) is JobStatus.COMPLETED
    assert await _process(other_job) is JobStatus.COMPLETED
    url = data(await client.post(f"{API}/{meeting_id}/audio-url", headers=alice.headers))["url"]
    token = url.split("token=", 1)[1]

    # Another meeting's audio, even the same owner's: refused.
    resp = await client.get(f"{API}/{other_id}/audio", params={"token": token})
    assert resp.status_code == 401 and error(resp)["code"] == "INVALID_MEDIA_TOKEN"
    # An access token is not a media token.
    resp = await client.get(f"{API}/{meeting_id}/audio", params={"token": alice.access_token})
    assert resp.status_code == 401 and error(resp)["code"] == "INVALID_MEDIA_TOKEN"
    resp = await client.get(f"{API}/{meeting_id}/audio")
    assert resp.status_code == 422

    settings = get_settings()
    past = datetime.now(UTC) - timedelta(hours=2)
    expired = jwt.encode(
        {"sub": alice.id, "mid": meeting_id, "type": "media", "iat": past, "exp": past + timedelta(hours=1)},
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    resp = await client.get(f"{API}/{meeting_id}/audio", params={"token": expired})
    assert resp.status_code == 401 and error(resp)["code"] == "MEDIA_TOKEN_EXPIRED"

    async with SessionLocal() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(alice.id)).values(is_active=False))
        await s.commit()
    resp = await client.get(url)
    assert resp.status_code == 403


# --- live status ---------------------------------------------------------------------------------


def _parse_sse(text: str) -> list[tuple[str, Any]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if lines:
            events.append((lines["event"], json.loads(lines["data"])))
    return events


async def test_events_stream_of_a_settled_meeting_ends_at_once(
    client: AsyncClient, alice: AuthedUser, bob: AuthedUser
) -> None:
    meeting = data(await client.post(API, json={"title": "No recording"}, headers=alice.headers))
    resp = await client.get(f"{API}/{meeting['id']}/events", headers=alice.headers)
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["cache-control"] == "no-cache"
    [(event, payload)] = _parse_sse(resp.text)
    assert event == "status" and payload["status"] == "pending" and payload["job"] is None

    resp = await client.get(f"{API}/{meeting['id']}/events", headers=bob.headers)
    assert resp.status_code == 404
    assert (await client.get(f"{API}/{meeting['id']}/events")).status_code == 401


def _status(meeting_id: uuid.UUID, status: MeetingStatus) -> ProcessingStatusRead:
    return ProcessingStatusRead(meeting_id=meeting_id, status=status, processing_error=None, duration=None, job=None)


async def test_status_events_follow_notices_and_heartbeats() -> None:
    meeting_id = uuid.uuid4()
    states = [MeetingStatus.QUEUED, MeetingStatus.QUEUED, MeetingStatus.TRANSCRIBING, MeetingStatus.COMPLETED]
    reads = iter(states)

    async def snapshot() -> ProcessingStatusRead:
        return _status(meeting_id, next(reads))

    received: list[str] = []

    async def consume() -> None:
        async for chunk in status_events(meeting_id, snapshot, get_redis(), heartbeat=0.2):
            received.append(chunk)

    task = asyncio.create_task(consume())
    for _ in range(50):
        if received:
            break
        await asyncio.sleep(0.01)
    # A notice wakes the stream (no change yet), then a heartbeat re-reads without one.
    await publish_meeting_event(get_redis(), meeting_id, "queued")
    await asyncio.wait_for(task, timeout=5)

    statuses = [json.loads(c.split("data: ", 1)[1])["status"] for c in received if c.startswith("event: status")]
    assert statuses == ["queued", "transcribing", "completed"]  # unchanged reads are not repeated
    assert ": keep-alive\n\n" in received
    # The subscription is gone once the stream ends.
    assert await get_redis().pubsub_numsub(meeting_channel(meeting_id)) == [(meeting_channel(meeting_id), 0)]


async def test_status_events_report_deletion() -> None:
    async def gone() -> None:
        return None

    chunks = [c async for c in status_events(uuid.uuid4(), gone, get_redis())]
    assert len(chunks) == 1 and chunks[0].startswith("event: deleted")


async def test_upload_and_worker_publish_notices(client: AsyncClient, alice: AuthedUser, tone: bytes) -> None:
    meeting_id = data(await client.post(API, json={"title": "Sync"}, headers=alice.headers))["id"]
    pubsub = get_redis().pubsub()
    await pubsub.subscribe(meeting_channel(meeting_id))
    try:
        resp = await client.post(
            f"{API}/{meeting_id}/upload",
            files={"file": ("t.wav", tone, "audio/wav")},
            headers=alice.headers,
        )
        assert resp.status_code == 202
        async with SessionLocal() as s:
            job_id = await s.scalar(select(ProcessingJob.id).where(ProcessingJob.meeting_id == uuid.UUID(meeting_id)))
        assert job_id is not None

        published: list[str] = []

        async def notify(_meeting: uuid.UUID, status: str) -> None:
            published.append(status)
            await publish_meeting_event(get_redis(), _meeting, status)

        assert await _process(job_id, notify=notify) is JobStatus.COMPLETED
        assert published[0] == "processing" and published[-1] == "completed"
        assert {"transcribing", "aligning", "diarizing"} <= set(published)

        notices: list[str] = []
        deadline = asyncio.get_running_loop().time() + 2
        while len(notices) < len(published) + 1 and asyncio.get_running_loop().time() < deadline:
            # None also stands for the subscribe confirmation, so keep reading until the deadline.
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.1)
            if message is not None:
                notices.append(json.loads(message["data"])["status"])
        assert notices[0] == "queued" and notices[-1] == "completed" and len(notices) == len(published) + 1
    finally:
        await pubsub.unsubscribe()
        await pubsub.aclose()  # type: ignore[no-untyped-call]
