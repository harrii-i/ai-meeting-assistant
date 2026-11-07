"""Test environment.

The environment is set before any app module is imported so settings, the
engine and storage all point at test resources:

- PostgreSQL database ``meeting_assistant_test`` (never the dev database),
- Redis db 15,
- a throwaway storage directory.

Unit tests (``tests/unit``) need none of these services. Integration tests
(``tests/integration``) use real PostgreSQL and Redis; see that package's conftest.
"""

import os
import tempfile

os.environ.update(
    {
        "APP_ENV": "test",
        "SECRET_KEY": "test-secret-key-that-is-long-enough-for-hs256-signing",
        "DATABASE_URL": os.environ.get(
            "TEST_DATABASE_URL", "postgresql+asyncpg://postgres@localhost:5433/meeting_assistant_test"
        ),
        "REDIS_URL": os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"),
        "CORS_ORIGINS": "http://testserver",
        "LOCAL_STORAGE_PATH": tempfile.mkdtemp(prefix="meeting-assistant-test-storage-"),
        "RATE_LIMIT_AUTH_REQUESTS": "1000",
    }
)

# Safety net: refuse to run destructive fixtures against anything but a *_test database.
if not os.environ["DATABASE_URL"].rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("Tests must use a database whose name ends in '_test' (set TEST_DATABASE_URL).")
