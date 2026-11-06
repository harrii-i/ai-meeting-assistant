from functools import lru_cache

from app.core.config import get_settings
from app.integrations.storage.base import (
    InvalidStorageKeyError,
    ObjectNotFoundError,
    ObjectTooLargeError,
    StorageBackend,
    StorageError,
    StoredObject,
    meeting_prefix,
)
from app.integrations.storage.local import LocalStorage


@lru_cache
def get_storage() -> StorageBackend:
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalStorage(settings.local_storage_path)
    raise ValueError(f"Unsupported STORAGE_BACKEND: {settings.storage_backend}")  # pragma: no cover


__all__ = [
    "InvalidStorageKeyError",
    "LocalStorage",
    "ObjectNotFoundError",
    "ObjectTooLargeError",
    "StorageBackend",
    "StorageError",
    "StoredObject",
    "get_storage",
    "meeting_prefix",
]
