"""Local-filesystem storage backend (development / single-host deployments)."""

import asyncio
import hashlib
import os
import shutil
import uuid
from collections.abc import AsyncIterable, AsyncIterator
from pathlib import Path

import aiofiles
import aiofiles.os

from app.integrations.storage.base import (
    ObjectNotFoundError,
    ObjectTooLargeError,
    StorageBackend,
    StoredObject,
    validate_key,
    validate_prefix,
)

_DIR_MODE = 0o700
_FILE_MODE = 0o600


class LocalStorage(StorageBackend):
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)

    def _path(self, key: str) -> Path:
        path = (self.root / validate_key(key)).resolve()
        # Defence in depth on top of key validation (e.g. symlinks).
        if not path.is_relative_to(self.root):
            raise ObjectNotFoundError(key)
        return path

    async def save(self, key: str, chunks: AsyncIterable[bytes], *, max_bytes: int | None = None) -> StoredObject:
        target = self._path(key)
        await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True, mode=_DIR_MODE)
        tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.part")
        digest = hashlib.sha256()
        size = 0
        try:
            async with aiofiles.open(tmp, "wb") as fh:
                async for chunk in chunks:
                    size += len(chunk)
                    if max_bytes is not None and size > max_bytes:
                        raise ObjectTooLargeError(max_bytes)
                    digest.update(chunk)
                    await fh.write(chunk)
            await asyncio.to_thread(os.chmod, tmp, _FILE_MODE)
            await aiofiles.os.replace(tmp, target)  # atomic on the same filesystem
        except BaseException:
            await asyncio.to_thread(tmp.unlink, missing_ok=True)
            raise
        return StoredObject(key=key, size=size, sha256=digest.hexdigest())

    async def open(self, key: str, *, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        path = self._path(key)
        if not await aiofiles.os.path.isfile(path):
            raise ObjectNotFoundError(key)
        async with aiofiles.open(path, "rb") as fh:
            while chunk := await fh.read(chunk_size):
                yield chunk

    async def exists(self, key: str) -> bool:
        return await aiofiles.os.path.isfile(self._path(key))

    async def size(self, key: str) -> int:
        try:
            return (await aiofiles.os.stat(self._path(key))).st_size
        except FileNotFoundError as exc:
            raise ObjectNotFoundError(key) from exc

    async def delete(self, key: str) -> bool:
        try:
            await aiofiles.os.remove(self._path(key))
        except FileNotFoundError:
            return False
        return True

    async def delete_prefix(self, prefix: str) -> int:
        directory = (self.root / validate_prefix(prefix)).resolve()
        if not directory.is_relative_to(self.root) or directory == self.root:
            return 0

        def _remove() -> int:
            if not directory.is_dir():
                return 0
            count = sum(1 for p in directory.rglob("*") if p.is_file())
            shutil.rmtree(directory)
            return count

        return await asyncio.to_thread(_remove)

    def local_path(self, key: str) -> Path | None:
        return self._path(key)
