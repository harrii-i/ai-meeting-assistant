import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.core.database import SessionLocal
from app.integrations.storage import StorageError, get_storage
from app.models import Meeting, MeetingSummary, Speaker
from app.models.enums import MeetingStatus
from app.services.meeting import ACTIVE_STATUSES
from app.workers.tasks import storage as storage_tasks
from tests.integration.helpers import AuthedUser, data, error

API = "/api/v1/meetings"


async def _create(client: AsyncClient, user: AuthedUser, **fields: object) -> dict[str, Any]:
    resp = await client.post(API, json={"title": "Weekly sync", **fields}, headers=user.headers)
    assert resp.status_code == 201, resp.text
    return data(resp)  # type: ignore[no-any-return]


async def _list(client: AsyncClient, user: AuthedUser, params: Any = None) -> dict[str, Any]:
    resp = await client.get(API, params=params, headers=user.headers)
    assert resp.status_code == 200, resp.text
    return data(resp)  # type: ignore[no-any-return]


async def _set_status(meeting_id: object, status: MeetingStatus) -> None:
    async with SessionLocal() as s:
        await s.execute(update(Meeting).where(Meeting.id == meeting_id).values(status=status))
        await s.commit()


# --- create / retrieve ---------------------------------------------------------------------------


async def test_create_and_get(client: AsyncClient, alice: AuthedUser) -> None:
    resp = await client.post(
        API,
        json={"title": "  Sprint planning ", "description": "Q3", "language": "en", "expected_speakers": 4},
        headers=alice.headers,
    )
    assert resp.status_code == 201 and resp.json()["message"] == "Meeting created successfully"
    created = data(resp)
    assert created["title"] == "Sprint planning"
    assert created["status"] == "pending"
    assert created["requested_language"] == "en" and created["language"] is None
    assert created["expected_speakers"] == 4
    assert created["has_recording"] is False and created["completed_at"] is None
    # Internal fields are never exposed.
    assert not {"original_file_path", "processed_audio_path", "user_id"} & created.keys()

    got = await client.get(f"{API}/{created['id']}", headers=alice.headers)
    assert got.status_code == 200 and data(got) == created


async def test_create_with_language_auto(client: AsyncClient, alice: AuthedUser) -> None:
    created = await _create(
        client, alice, title="Product Planning Meeting", description="Upcoming releases", language="auto"
    )
    assert created["requested_language"] is None and created["status"] == "pending"


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 256},
        {"title": "ok", "language": "English"},
        {"title": "ok", "expected_speakers": 0},
        {"title": "ok", "expected_speakers": 21},
        {"title": "ok", "status": "completed"},
        {"title": "ok", "user_id": str(uuid.uuid4())},
        {},
    ],
)
async def test_create_validation(client: AsyncClient, alice: AuthedUser, payload: dict[str, object]) -> None:
    resp = await client.post(API, json=payload, headers=alice.headers)
    assert resp.status_code == 422 and error(resp)["code"] == "VALIDATION_ERROR"


async def test_requires_authentication(client: AsyncClient) -> None:
    mid = uuid.uuid4()
    for method, url in [("GET", API), ("POST", API), ("GET", f"{API}/{mid}"), ("PATCH", f"{API}/{mid}"),
                        ("DELETE", f"{API}/{mid}")]:  # fmt: skip
        resp = await client.request(method, url, json={"title": "x"} if method in {"POST", "PATCH"} else None)
        assert resp.status_code == 401, (method, url)


async def test_unknown_and_malformed_ids(client: AsyncClient, alice: AuthedUser) -> None:
    missing = await client.get(f"{API}/{uuid.uuid4()}", headers=alice.headers)
    assert missing.status_code == 404 and error(missing)["code"] == "MEETING_NOT_FOUND"
    for bad in ["not-a-uuid", "123", "00000000-0000-0000-0000-00000000000g"]:
        for method in ("GET", "PATCH", "DELETE"):
            resp = await client.request(
                method, f"{API}/{bad}", json={"title": "x"} if method == "PATCH" else None, headers=alice.headers
            )
            assert resp.status_code == 422 and error(resp)["details"][0]["loc"] == ["path", "meeting_id"]


# --- authorization (critical) --------------------------------------------------------------------


async def test_cross_user_access_is_blocked(client: AsyncClient, alice: AuthedUser, bob: AuthedUser) -> None:
    alice_meeting = await _create(client, alice, title="Alice private")
    bob_meeting = await _create(client, bob, title="Bob private")
    url = f"{API}/{bob_meeting['id']}"
    nonexistent = await client.get(f"{API}/{uuid.uuid4()}", headers=alice.headers)

    # Alice tries to read, update and delete Bob's meeting.
    attempts = [
        await client.get(url, headers=alice.headers),
        await client.patch(url, json={"title": "hijacked"}, headers=alice.headers),
        await client.delete(url, headers=alice.headers),
    ]
    for resp in attempts:
        assert resp.status_code == 404
        # Indistinguishable from a meeting that doesn't exist (only request_id differs).
        assert {**error(resp), "request_id": None} == {**error(nonexistent), "request_id": None}

    # Lists are scoped to the owner.
    assert [m["id"] for m in (await _list(client, alice))["items"]] == [alice_meeting["id"]]
    assert [m["id"] for m in (await _list(client, bob))["items"]] == [bob_meeting["id"]]

    # Bob's meeting is untouched.
    still = await client.get(url, headers=bob.headers)
    assert still.status_code == 200 and data(still)["title"] == "Bob private"


# --- listing -------------------------------------------------------------------------------------


async def test_list_pagination(client: AsyncClient, alice: AuthedUser) -> None:
    for i in range(5):
        await _create(client, alice, title=f"Meeting {i}")
    page1 = await _list(client, alice, {"page_size": 2})
    assert (page1["total"], page1["pages"], page1["page"], page1["page_size"]) == (5, 3, 1, 2)
    assert [m["title"] for m in page1["items"]] == ["Meeting 4", "Meeting 3"]  # newest first by default
    page3 = await _list(client, alice, {"page_size": 2, "page": 3})
    assert [m["title"] for m in page3["items"]] == ["Meeting 0"]
    beyond = await _list(client, alice, {"page_size": 2, "page": 9})
    assert beyond["items"] == [] and beyond["total"] == 5

    for bad in ({"page_size": 101}, {"page_size": 0}, {"page": 0}, {"page": "x"}):
        assert (await client.get(API, params=bad, headers=alice.headers)).status_code == 422


async def test_list_sorting(client: AsyncClient, alice: AuthedUser) -> None:
    titles = ["beta", "Alpha", "gamma"]
    ids = [(await _create(client, alice, title=t))["id"] for t in titles]

    async def order(**params: str) -> list[str]:
        return [m["title"] for m in (await _list(client, alice, params))["items"]]

    assert await order() == ["gamma", "Alpha", "beta"]
    assert await order(sort_by="created_at", sort_order="desc") == ["gamma", "Alpha", "beta"]
    assert await order(sort_by="created_at", sort_order="asc") == ["beta", "Alpha", "gamma"]
    assert await order(sort_by="title", sort_order="asc") == ["Alpha", "beta", "gamma"]  # case-insensitive
    assert await order(sort_by="title", sort_order="desc") == ["gamma", "beta", "Alpha"]

    await client.patch(f"{API}/{ids[0]}", json={"description": "touched"}, headers=alice.headers)
    assert (await order(sort_by="updated_at", sort_order="desc"))[0] == "beta"

    for bad in ({"sort_by": "status"}, {"sort_order": "sideways"}, {"sort": "newest"}, {"q": "legacy"}):
        resp = await client.get(API, params=bad, headers=alice.headers)
        assert resp.status_code == 422, bad


async def test_list_search(client: AsyncClient, alice: AuthedUser) -> None:
    for title in ["Product planning", "Design REVIEW", "Delta 100% done", "Epsilon_review", "Retro"]:
        await _create(client, alice, title=title)
    await _create(client, alice, title="Standup", description="We discussed planning for Q3")

    async def titles(search: str) -> set[str]:
        return {m["title"] for m in (await _list(client, alice, {"search": search}))["items"]}

    assert await titles("review") == {"Design REVIEW", "Epsilon_review"}
    assert await titles("planning") == {"Product planning", "Standup"}  # title or description
    # LIKE wildcards are matched literally.
    assert await titles("100%") == {"Delta 100% done"}
    assert await titles("n_r") == {"Epsilon_review"}
    assert await titles("nothing matches") == set()
    assert (await _list(client, alice, {"search": "  "}))["total"] == 6  # blank search = no filter


async def test_list_filter_by_status(client: AsyncClient, alice: AuthedUser) -> None:
    done = await _create(client, alice, title="Done")
    failed = await _create(client, alice, title="Failed")
    await _create(client, alice, title="Pending")
    await _set_status(done["id"], MeetingStatus.COMPLETED)
    await _set_status(failed["id"], MeetingStatus.FAILED)

    completed = await _list(client, alice, {"status": "completed"})
    assert [m["title"] for m in completed["items"]] == ["Done"] and completed["total"] == 1
    either = await _list(client, alice, [("status", "completed"), ("status", "failed")])
    assert {m["title"] for m in either["items"]} == {"Done", "Failed"}
    combined = await _list(client, alice, {"status": "completed", "search": "don", "page": 1, "page_size": 10})
    assert combined["total"] == 1
    assert (await client.get(API, params={"status": "bogus"}, headers=alice.headers)).status_code == 422


async def test_list_includes_dashboard_aggregates(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    async with SessionLocal() as s:
        mid = uuid.UUID(str(meeting["id"]))
        s.add_all(
            [
                Speaker(meeting_id=mid, speaker_identifier=f"SPEAKER_0{i}", display_name=f"Speaker {i + 1}")
                for i in range(3)
            ]
        )
        s.add(MeetingSummary(meeting_id=mid, executive_summary="We agreed to ship v2. " * 30))
        await s.commit()
    item = (await _list(client, alice))["items"][0]
    assert item["speaker_count"] == 3
    assert item["action_item_count"] == 0
    assert item["summary_preview"].startswith("We agreed to ship v2.")
    assert len(item["summary_preview"]) == 280


# --- stats ---------------------------------------------------------------------------------------


async def _set_duration(meeting_id: object, seconds: float) -> None:
    async with SessionLocal() as s:
        await s.execute(update(Meeting).where(Meeting.id == meeting_id).values(duration=seconds))
        await s.commit()


async def test_stats_for_a_new_user_are_zero(client: AsyncClient, alice: AuthedUser) -> None:
    resp = await client.get(f"{API}/stats", headers=alice.headers)
    assert resp.status_code == 200, resp.text
    assert data(resp) == {"total": 0, "completed": 0, "in_progress": 0, "failed": 0, "total_duration_seconds": 0}


async def test_stats_count_every_status_and_sum_durations(
    client: AsyncClient, alice: AuthedUser, bob: AuthedUser
) -> None:
    # One meeting in every status: the in-progress count must cover exactly the pipeline statuses.
    by_status: dict[MeetingStatus, str] = {}
    for status in MeetingStatus:
        meeting = await _create(client, alice, title=f"In {status.value}")
        await _set_status(meeting["id"], status)
        by_status[status] = meeting["id"]
    await _set_duration(by_status[MeetingStatus.COMPLETED], 1800.5)
    await _set_duration(by_status[MeetingStatus.FAILED], 600)

    # Bob's meetings never leak into Alice's numbers.
    bobs = await _create(client, bob, title="Bob's")
    await _set_status(bobs["id"], MeetingStatus.COMPLETED)
    await _set_duration(bobs["id"], 9999)

    stats = data(await client.get(f"{API}/stats", headers=alice.headers))
    assert stats == {
        "total": len(MeetingStatus),
        "completed": 1,
        "in_progress": len(ACTIVE_STATUSES),
        "failed": 1,
        "total_duration_seconds": 2400.5,
    }
    assert data(await client.get(f"{API}/stats", headers=bob.headers))["total"] == 1


async def test_stats_requires_authentication(client: AsyncClient) -> None:
    resp = await client.get(f"{API}/stats")
    assert resp.status_code == 401
    assert error(resp)["code"] == "NOT_AUTHENTICATED"


# --- update --------------------------------------------------------------------------------------


async def test_partial_update(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice, description="old", expected_speakers=3)
    url = f"{API}/{meeting['id']}"
    resp = await client.patch(url, json={"title": "Renamed"}, headers=alice.headers)
    assert resp.status_code == 200 and resp.json()["message"] == "Meeting updated successfully"
    body = data(resp)
    assert body["title"] == "Renamed" and body["description"] == "old" and body["expected_speakers"] == 3
    assert body["updated_at"] > meeting["updated_at"]

    cleared = data(
        await client.patch(url, json={"description": None, "expected_speakers": None}, headers=alice.headers)
    )
    assert cleared["description"] is None and cleared["expected_speakers"] is None
    assert (await client.patch(url, json={"title": None}, headers=alice.headers)).status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "completed"},
        {"original_file_path": "/etc/passwd"},
        {"processed_audio_path": "x"},
        {"user_id": "00000000-0000-0000-0000-000000000000"},
        {"processing_error": "x"},
        {"completed_at": "2026-01-01T00:00:00Z"},
    ],
)
async def test_system_managed_fields_cannot_be_updated(
    client: AsyncClient, alice: AuthedUser, payload: dict[str, object]
) -> None:
    meeting = await _create(client, alice)
    resp = await client.patch(f"{API}/{meeting['id']}", json=payload, headers=alice.headers)
    assert resp.status_code == 422
    assert data(await client.get(f"{API}/{meeting['id']}", headers=alice.headers)) == meeting


async def test_processing_inputs_frozen_while_processing(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    await _set_status(meeting["id"], MeetingStatus.TRANSCRIBING)
    url = f"{API}/{meeting['id']}"
    frozen = await client.patch(url, json={"language": "de"}, headers=alice.headers)
    assert frozen.status_code == 409 and error(frozen)["code"] == "MEETING_PROCESSING"
    assert (await client.patch(url, json={"title": "Still renamable"}, headers=alice.headers)).status_code == 200


# --- delete --------------------------------------------------------------------------------------


async def _one(payload: bytes) -> AsyncIterator[bytes]:
    yield payload


async def test_delete_removes_rows_and_files(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    other = await _create(client, alice, title="Keep me")
    storage = get_storage()
    await storage.save(f"meetings/{meeting['id']}/original/rec.wav", _one(b"audio"))
    await storage.save(f"meetings/{other['id']}/original/rec.wav", _one(b"keep"))
    async with SessionLocal() as s:
        s.add(Speaker(meeting_id=uuid.UUID(str(meeting["id"])), speaker_identifier="SPEAKER_00", display_name="S1"))
        await s.commit()

    resp = await client.delete(f"{API}/{meeting['id']}", headers=alice.headers)
    assert resp.status_code == 204 and resp.content == b""
    assert (await client.get(f"{API}/{meeting['id']}", headers=alice.headers)).status_code == 404
    assert (await client.delete(f"{API}/{meeting['id']}", headers=alice.headers)).status_code == 404
    assert not await storage.exists(f"meetings/{meeting['id']}/original/rec.wav")
    assert b"".join([c async for c in storage.open(f"meetings/{other['id']}/original/rec.wav")]) == b"keep"
    async with SessionLocal() as s:
        assert await s.get(Meeting, uuid.UUID(str(other["id"]))) is not None
        assert (await s.execute(Speaker.__table__.select())).all() == []  # cascaded


async def test_delete_defers_cleanup_when_storage_fails(
    client: AsyncClient, alice: AuthedUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    meeting = await _create(client, alice)

    async def broken_delete_prefix(prefix: str) -> int:
        raise StorageError("disk unavailable")

    scheduled: list[tuple[object, ...]] = []
    monkeypatch.setattr(get_storage(), "delete_prefix", broken_delete_prefix)
    monkeypatch.setattr(storage_tasks.delete_prefix, "apply_async", lambda args, retry: scheduled.append(tuple(args)))

    resp = await client.delete(f"{API}/{meeting['id']}", headers=alice.headers)
    assert resp.status_code == 204  # the meeting is gone even though files weren't removed inline
    assert scheduled == [(f"meetings/{meeting['id']}",)]
    assert (await client.get(f"{API}/{meeting['id']}", headers=alice.headers)).status_code == 404


async def test_delete_succeeds_even_if_cleanup_cannot_be_scheduled(
    client: AsyncClient, alice: AuthedUser, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    meeting = await _create(client, alice)

    async def broken_delete_prefix(prefix: str) -> int:
        raise OSError("disk unavailable")

    def broker_down(*_: object, **__: object) -> None:
        raise ConnectionError("broker unreachable")

    monkeypatch.setattr(get_storage(), "delete_prefix", broken_delete_prefix)
    monkeypatch.setattr(storage_tasks.delete_prefix, "apply_async", broker_down)

    resp = await client.delete(f"{API}/{meeting['id']}", headers=alice.headers)
    assert resp.status_code == 204
    assert any("manual cleanup required" in r.getMessage() for r in caplog.records)
