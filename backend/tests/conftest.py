"""Shared fixtures.

Tests run against REAL PostgreSQL and Redis (the `meeting_assistant_test`
database and Redis db 15) so persistence, constraints and migrations are
genuinely exercised. Environment is set before any app module is imported.
"""

import os
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]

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

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.database import engine
from app.core.redis import get_redis
from app.main import app
from app.models import Base


def _alembic(*args: str) -> None:
    subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
        env=os.environ.copy(),
    )


@pytest.fixture(scope="session", autouse=True)
async def _database_schema() -> AsyncIterator[None]:
    """Build the schema with the real migrations — and prove they reverse cleanly."""
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    _alembic("upgrade", "head")
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    yield


@pytest.fixture(autouse=True)
async def _clean_state() -> AsyncIterator[None]:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    await get_redis().flushdb()
    yield


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        yield c


@dataclass
class AuthedUser:
    id: str
    email: str
    password: str
    access_token: str
    refresh_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


RegisterFn = Callable[..., Awaitable[AuthedUser]]


@pytest.fixture
def register_user(client: AsyncClient) -> RegisterFn:
    counter = {"n": 0}

    async def _register(email: str | None = None, password: str = "Sup3rSecret!", **extra: Any) -> AuthedUser:
        counter["n"] += 1
        email = email or f"user{counter['n']}@example.com"
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": f"User {counter['n']}", **extra},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        refresh = resp.cookies["refresh_token"]
        client.cookies.clear()  # each test decides explicitly which cookie it sends
        return AuthedUser(body["user"]["id"], email.lower(), password, body["access_token"], refresh)

    return _register
