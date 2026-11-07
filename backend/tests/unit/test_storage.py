import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.integrations.storage import InvalidStorageKeyError, LocalStorage, ObjectNotFoundError, ObjectTooLargeError


async def _chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for p in parts:
        yield p


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "root")


async def test_save_open_size_delete(storage: LocalStorage) -> None:
    stored = await storage.save("meetings/m1/original/a.wav", _chunks(b"abc", b"def"))
    assert stored.size == 6 and len(stored.sha256) == 64
    assert await storage.exists("meetings/m1/original/a.wav")
    assert await storage.size("meetings/m1/original/a.wav") == 6
    assert b"".join([c async for c in storage.open("meetings/m1/original/a.wav", chunk_size=4)]) == b"abcdef"
    path = storage.local_path("meetings/m1/original/a.wav")
    assert path is not None and oct(path.stat().st_mode & 0o777) == "0o600"
    assert await storage.delete("meetings/m1/original/a.wav") is True
    assert await storage.delete("meetings/m1/original/a.wav") is False


async def test_delete_prefix_removes_only_that_meeting(storage: LocalStorage) -> None:
    await storage.save("meetings/m1/a.wav", _chunks(b"1"))
    await storage.save("meetings/m1/sub/b.wav", _chunks(b"2"))
    await storage.save("meetings/m2/c.wav", _chunks(b"3"))
    assert await storage.delete_prefix("meetings/m1") == 2
    assert not await storage.exists("meetings/m1/a.wav")
    assert await storage.exists("meetings/m2/c.wav")
    assert await storage.delete_prefix("meetings/missing") == 0


async def test_size_limit_aborts_and_leaves_nothing_behind(storage: LocalStorage) -> None:
    with pytest.raises(ObjectTooLargeError):
        await storage.save("meetings/m1/big.bin", _chunks(b"x" * 6, b"y" * 6), max_bytes=10)
    assert not await storage.exists("meetings/m1/big.bin")
    leftovers = list((storage.root / "meetings" / "m1").iterdir())
    assert leftovers == []


@pytest.mark.parametrize(
    "key", ["../escape.txt", "/etc/passwd", "meetings/../../x", "meetings//x", "meetings/./x", "", "a\\b", ".hidden"]
)
async def test_path_traversal_and_bad_keys_are_rejected(storage: LocalStorage, key: str) -> None:
    with pytest.raises(InvalidStorageKeyError):
        await storage.save(key, _chunks(b"x"))


async def test_missing_object(storage: LocalStorage) -> None:
    with pytest.raises(ObjectNotFoundError):
        _ = [c async for c in storage.open("meetings/nope.wav")]
    with pytest.raises(ObjectNotFoundError):
        await storage.size("meetings/nope.wav")


def test_deferred_cleanup_task_deletes_prefix() -> None:
    """The Celery task used when inline cleanup fails (run eagerly, no broker needed)."""
    from app.integrations.storage import get_storage
    from app.workers.tasks.storage import delete_prefix

    storage = get_storage()
    asyncio.run(storage.save("meetings/abc/original/a.wav", _chunks(b"x")))
    asyncio.run(storage.save("meetings/abc/processed/b.wav", _chunks(b"y")))
    assert delete_prefix.apply(args=("meetings/abc",)).get() == 2
    assert not asyncio.run(storage.exists("meetings/abc/original/a.wav"))
    assert delete_prefix.apply(args=("meetings/abc",)).get() == 0  # idempotent
