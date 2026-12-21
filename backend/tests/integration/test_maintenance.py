"""Periodic housekeeping: purging expired refresh tokens."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.database import SessionLocal, standalone_session
from app.core.security import generate_refresh_token, hash_token
from app.models import RefreshToken, User
from app.services.auth import AuthService
from app.workers.celery_app import celery_app
from app.workers.tasks.maintenance import purge_expired_refresh_tokens
from tests.integration.helpers import AuthedUser, data


async def _add_token(user_id: str, *, expires_at: datetime, revoked_at: datetime | None = None) -> uuid.UUID:
    async with SessionLocal() as s:
        token = RefreshToken(
            user_id=uuid.UUID(user_id),
            token_hash=hash_token(generate_refresh_token()),
            expires_at=expires_at,
            revoked_at=revoked_at,
        )
        s.add(token)
        await s.commit()
        return token.id


async def _token_ids() -> set[uuid.UUID]:
    async with SessionLocal() as s:
        return set((await s.scalars(select(RefreshToken.id))).all())


async def test_purge_deletes_only_expired_tokens_in_batches(client: AsyncClient, alice: AuthedUser) -> None:
    now = datetime.now(UTC)
    live_session = await _token_ids()  # Alice's token from registration
    expired = {await _add_token(alice.id, expires_at=now - timedelta(days=d)) for d in range(1, 6)}
    # Revoked but not yet expired: must survive, so replaying it still triggers reuse detection.
    revoked_unexpired = await _add_token(alice.id, expires_at=now + timedelta(days=1), revoked_at=now)

    async with SessionLocal() as s:
        removed = await AuthService(s).purge_expired_refresh_tokens(now, batch_size=2)  # 2 + 2 + 1

    assert removed == len(expired)
    assert await _token_ids() == live_session | {revoked_unexpired}
    # The live session is untouched.
    client.cookies.set("refresh_token", alice.refresh_token)
    assert data(await client.post("/api/v1/auth/refresh"))["user"]["email"] == alice.email


async def test_purge_with_nothing_expired_is_a_no_op(alice: AuthedUser) -> None:
    before = await _token_ids()
    async with SessionLocal() as s:
        assert await AuthService(s).purge_expired_refresh_tokens(datetime.now(UTC)) == 0
    assert await _token_ids() == before


def _run_purge_task() -> int:
    result: int = purge_expired_refresh_tokens.apply().get()
    return result


async def test_purge_task_runs_end_to_end() -> None:
    """The Celery task itself, run eagerly in a separate thread as a worker would run it.

    The task calls ``asyncio.run`` (its own event loop and engine via ``standalone_session``);
    running it on the test's thread would tear down the test suite's event loop.
    """
    async with standalone_session() as s:
        user = User(email="task@example.com", password_hash="x", full_name="Task")
        s.add(user)
        await s.flush()
        for days in (1, 2, -1):  # two expired, one live
            s.add(
                RefreshToken(
                    user_id=user.id,
                    token_hash=hash_token(generate_refresh_token()),
                    expires_at=datetime.now(UTC) - timedelta(days=days),
                )
            )
        await s.commit()

    assert await asyncio.to_thread(_run_purge_task) == 2
    async with SessionLocal() as s:
        assert await s.scalar(select(func.count()).select_from(RefreshToken)) == 1
    assert await asyncio.to_thread(_run_purge_task) == 0  # idempotent


def test_purge_is_scheduled_daily_on_the_default_queue() -> None:
    entry = celery_app.conf.beat_schedule["purge-expired-refresh-tokens"]
    assert entry["task"] == purge_expired_refresh_tokens.name
    assert entry["task"] in celery_app.tasks
    assert "queue" not in entry.get("options", {})  # default queue, never the transcription workers
