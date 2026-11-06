"""Storage abstraction for recordings, processed audio and exports.

Objects are addressed by *keys* (``meetings/<id>/original/<file>``), never by
absolute paths, so the database stays portable between local disk and an
S3-compatible backend.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from pathlib import Path

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$")


class StorageError(Exception):
    """Base error for storage operations."""


class InvalidStorageKeyError(StorageError):
    pass


class ObjectNotFoundError(StorageError):
    pass


class ObjectTooLargeError(StorageError):
    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"Object exceeds the maximum size of {max_bytes} bytes")
        self.max_bytes = max_bytes


@dataclass(frozen=True, slots=True)
class StoredObject:
    key: str
    size: int
    sha256: str


def validate_key(key: str) -> str:
    """Reject anything that could escape the storage root (``..``, absolute paths, odd chars)."""
    if len(key) > 1024 or not _KEY_PATTERN.match(key) or any(part in {".", ".."} for part in key.split("/")):
        raise InvalidStorageKeyError(f"Invalid storage key: {key!r}")
    return key


def validate_prefix(prefix: str) -> str:
    return validate_key(prefix.rstrip("/"))


class StorageBackend(ABC):
    @abstractmethod
    async def save(self, key: str, chunks: AsyncIterable[bytes], *, max_bytes: int | None = None) -> StoredObject:
        """Stream ``chunks`` to ``key``. Writes are atomic: on any failure nothing is left behind."""

    @abstractmethod
    def open(self, key: str, *, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        """Stream the object's bytes. Raises ObjectNotFoundError."""

    @abstractmethod
    async def exists(self, key: str) -> bool: ...

    @abstractmethod
    async def size(self, key: str) -> int: ...

    @abstractmethod
    async def delete(self, key: str) -> bool:
        """Delete one object. Returns False if it didn't exist."""

    @abstractmethod
    async def delete_prefix(self, prefix: str) -> int:
        """Delete every object under ``prefix/``. Returns the number deleted."""

    @abstractmethod
    def local_path(self, key: str) -> Path | None:
        """Filesystem path for tools like ffmpeg, or None for remote backends (callers must download)."""


def meeting_prefix(meeting_id: object) -> str:
    return f"meetings/{meeting_id}"
