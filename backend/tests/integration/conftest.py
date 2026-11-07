"""Integration fixtures: real PostgreSQL (schema built by the real migrations) and Redis."""

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.database import engine
from app.core.redis import get_redis
from app.main import app
from app.models import Base
from tests.integration.helpers import AuthedUser, RegisterFn, data

BACKEND_DIR = Path(__file__).resolve().parents[2]


def run_alembic(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )


@pytest.fixture(scope="session", autouse=True)
async def _database_schema() -> AsyncIterator[None]:
    """Build the schema with the real migrations — and prove they reverse cleanly."""
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    run_alembic("upgrade", "head")
    run_alembic("downgrade", "base")
    run_alembic("upgrade", "head")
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
        session = data(resp)
        refresh = resp.cookies["refresh_token"]
        client.cookies.clear()  # each test decides explicitly which cookie it sends
        return AuthedUser(session["user"]["id"], email.lower(), password, session["access_token"], refresh)

    return _register


@pytest.fixture
async def alice(register_user: RegisterFn) -> AuthedUser:
    return await register_user(email="alice@example.com")


@pytest.fixture
async def bob(register_user: RegisterFn) -> AuthedUser:
    return await register_user(email="bob@example.com")
