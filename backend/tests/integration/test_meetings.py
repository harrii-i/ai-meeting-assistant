import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.core.database import SessionLocal
from app.integrations.storage import get_storage
from app.models import Meeting, MeetingSummary, Speaker
from app.models.enums import MeetingStatus
from tests.conftest import AuthedUser, RegisterFn

API = "/api/v1/meetings"


@pytest.fixture
async def alice(register_user: RegisterFn) -> AuthedUser:
    return await register_user(email="alice@example.com")


@pytest.fixture
async def bob(register_user: RegisterFn) -> AuthedUser:
    return await register_user(email="bob@example.com")


async def _create(client: AsyncClient, user: AuthedUser, **fields: object) -> dict[str, object]:
    resp = await client.post(API, json={"title": "Weekly sync", **fields}, headers=user.headers)
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


async def test_create_and_get(client: AsyncClient, alice: AuthedUser) -> None:
    created = await _create(
        client, alice, title="  Sprint planning ", description="Q3", language="en", expected_speakers=4
    )
    assert created["title"] == "Sprint planning"
    assert created["status"] == "pending"
    assert created["requested_language"] == "en" and created["language"] is None
    assert created["expected_speakers"] == 4
    assert created["has_recording"] is False
    assert "original_file_path" not in created and "user_id" not in created

    got = await client.get(f"{API}/{created['id']}", headers=alice.headers)
    assert got.status_code == 200 and got.json() == created


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 256},
        {"title": "ok", "language": "English"},
        {"title": "ok", "expected_speakers": 0},
        {"title": "ok", "expected_speakers": 21},
        {},
    ],
)
async def test_create_validation(client: AsyncClient, alice: AuthedUser, payload: dict[str, object]) -> None:
    resp = await client.post(API, json=payload, headers=alice.headers)
    assert resp.status_code == 422


async def test_requires_authentication(client: AsyncClient) -> None:
    assert (await client.get(API)).status_code == 401
    assert (await client.post(API, json={"title": "x"})).status_code == 401
    assert (await client.get(f"{API}/{uuid.uuid4()}")).status_code == 401


async def test_ownership_is_enforced_on_every_operation(
    client: AsyncClient, alice: AuthedUser, bob: AuthedUser
) -> None:
    meeting = await _create(client, alice)
    url = f"{API}/{meeting['id']}"

    # Bob sees a 404 — indistinguishable from a meeting that doesn't exist.
    assert (await client.get(url, headers=bob.headers)).status_code == 404
    assert (await client.patch(url, json={"title": "hijacked"}, headers=bob.headers)).status_code == 404
    assert (await client.delete(url, headers=bob.headers)).status_code == 404
    assert (await client.get(API, headers=bob.headers)).json()["total"] == 0

    # Alice's meeting is untouched.
    still = await client.get(url, headers=alice.headers)
    assert still.status_code == 200 and still.json()["title"] == "Weekly sync"


async def test_unknown_and_malformed_ids(client: AsyncClient, alice: AuthedUser) -> None:
    assert (await client.get(f"{API}/{uuid.uuid4()}", headers=alice.headers)).status_code == 404
    assert (await client.get(f"{API}/not-a-uuid", headers=alice.headers)).status_code == 422


async def test_list_pagination_search_filter_sort(client: AsyncClient, alice: AuthedUser) -> None:
    titles = ["Alpha review", "beta planning", "Gamma retro", "Delta 100% done", "Epsilon_review"]
    ids = [(await _create(client, alice, title=t))["id"] for t in titles]

    page1 = (await client.get(API, params={"page_size": 2}, headers=alice.headers)).json()
    assert page1["total"] == 5 and page1["pages"] == 3 and len(page1["items"]) == 2
    assert [m["title"] for m in page1["items"]] == ["Epsilon_review", "Delta 100% done"]  # newest first
    page3 = (await client.get(API, params={"page_size": 2, "page": 3}, headers=alice.headers)).json()
    assert [m["title"] for m in page3["items"]] == ["Alpha review"]

    oldest = (await client.get(API, params={"sort": "oldest"}, headers=alice.headers)).json()
    assert oldest["items"][0]["title"] == "Alpha review"
    by_title = (await client.get(API, params={"sort": "title"}, headers=alice.headers)).json()
    assert [m["title"] for m in by_title["items"]] == sorted(titles, key=str.lower)

    search = (await client.get(API, params={"q": "REVIEW"}, headers=alice.headers)).json()
    assert {m["title"] for m in search["items"]} == {"Alpha review", "Epsilon_review"}
    # LIKE wildcards in the query are treated literally.
    assert (await client.get(API, params={"q": "100%"}, headers=alice.headers)).json()["total"] == 1
    assert (await client.get(API, params={"q": "n_r"}, headers=alice.headers)).json()["total"] == 1

    async with SessionLocal() as s:
        await s.execute(update(Meeting).where(Meeting.id == ids[0]).values(status=MeetingStatus.COMPLETED))
        await s.execute(update(Meeting).where(Meeting.id == ids[1]).values(status=MeetingStatus.FAILED))
        await s.commit()
    filtered = (
        await client.get(API, params=[("status", "completed"), ("status", "failed")], headers=alice.headers)
    ).json()
    assert {m["title"] for m in filtered["items"]} == {"Alpha review", "beta planning"}

    assert (await client.get(API, params={"page_size": 101}, headers=alice.headers)).status_code == 422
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
    item = (await client.get(API, headers=alice.headers)).json()["items"][0]
    assert item["speaker_count"] == 3
    assert item["action_item_count"] == 0
    assert item["summary_preview"].startswith("We agreed to ship v2.")
    assert len(item["summary_preview"]) == 280


async def test_partial_update(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice, description="old", expected_speakers=3)
    url = f"{API}/{meeting['id']}"
    resp = await client.patch(url, json={"title": "Renamed"}, headers=alice.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Renamed" and body["description"] == "old" and body["expected_speakers"] == 3
    assert body["updated_at"] >= meeting["updated_at"]

    cleared = (
        await client.patch(url, json={"description": None, "expected_speakers": None}, headers=alice.headers)
    ).json()
    assert cleared["description"] is None and cleared["expected_speakers"] is None
    assert (await client.patch(url, json={"title": None}, headers=alice.headers)).status_code == 422


async def test_processing_inputs_frozen_while_processing(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    async with SessionLocal() as s:
        await s.execute(update(Meeting).where(Meeting.id == meeting["id"]).values(status=MeetingStatus.TRANSCRIBING))
        await s.commit()
    url = f"{API}/{meeting['id']}"
    assert (await client.patch(url, json={"language": "de"}, headers=alice.headers)).status_code == 409
    assert (await client.patch(url, json={"title": "Still renamable"}, headers=alice.headers)).status_code == 200


async def _read_all(chunks: AsyncIterator[bytes]) -> bytes:
    return b"".join([c async for c in chunks])


async def test_delete_removes_rows_and_files(client: AsyncClient, alice: AuthedUser) -> None:
    meeting = await _create(client, alice)
    other = await _create(client, alice, title="Keep me")
    storage = get_storage()

    async def one(data: bytes) -> AsyncIterator[bytes]:
        yield data

    await storage.save(f"meetings/{meeting['id']}/original/rec.wav", one(b"audio"))
    await storage.save(f"meetings/{other['id']}/original/rec.wav", one(b"keep"))
    async with SessionLocal() as s:
        s.add(Speaker(meeting_id=uuid.UUID(str(meeting["id"])), speaker_identifier="SPEAKER_00", display_name="S1"))
        await s.commit()

    resp = await client.delete(f"{API}/{meeting['id']}", headers=alice.headers)
    assert resp.status_code == 204
    assert (await client.get(f"{API}/{meeting['id']}", headers=alice.headers)).status_code == 404
    assert not await storage.exists(f"meetings/{meeting['id']}/original/rec.wav")
    assert await _read_all(storage.open(f"meetings/{other['id']}/original/rec.wav")) == b"keep"
    async with SessionLocal() as s:
        assert await s.get(Meeting, uuid.UUID(str(other["id"]))) is not None
        remaining = (await s.execute(Speaker.__table__.select())).all()
        assert remaining == []  # cascaded
