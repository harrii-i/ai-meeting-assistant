"""Shared fixtures.

Tests run against REAL PostgreSQL and Redis (the `meeting_assistant_test`
database and Redis db 15) so persistence, constraints and migrations are
genuinely exercised. Environment is set before any app module is imported.
"""

import os
from collections.abc import AsyncIterator

os.environ.update(
    {
        "APP_ENV": "test",
        "SECRET_KEY": "test-secret-key-that-is-long-enough-for-hs256-signing",
        "DATABASE_URL": os.environ.get(
            "TEST_DATABASE_URL", "postgresql+asyncpg://postgres@localhost:5433/meeting_assistant_test"
        ),
        "REDIS_URL": os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"),
        "CORS_ORIGINS": "http://testserver",
    }
)

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.redis import get_redis
from app.main import app


@pytest.fixture(autouse=True)
async def _clean_redis() -> AsyncIterator[None]:
    await get_redis().flushdb()
    yield


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        yield c
