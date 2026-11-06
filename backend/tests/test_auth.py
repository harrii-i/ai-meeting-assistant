from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, update

from app.api.dependencies import rate_limit
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_token
from app.models import RefreshToken
from tests.conftest import RegisterFn

API = "/api/v1/auth"


async def _refresh_with(client: AsyncClient, token: str) -> Response:
    """Refresh using exactly ``token`` — clears any cookie a previous response stored."""
    client.cookies.clear()
    resp = await client.post(f"{API}/refresh", json={"refresh_token": token})
    client.cookies.clear()
    return resp


async def test_register_returns_session_and_sets_httponly_cookie(client: AsyncClient) -> None:
    resp = await client.post(
        f"{API}/register", json={"email": "  Ada@Example.COM ", "password": "Analytical1", "full_name": " Ada "}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["full_name"] == "Ada"
    assert body["token_type"] == "bearer" and body["access_token"]
    assert "password" not in str(body).lower()
    cookie = resp.headers["set-cookie"].lower()
    assert "refresh_token=" in cookie and "httponly" in cookie and "path=/api/v1/auth" in cookie
    assert resp.headers["cache-control"] == "no-store"


async def test_duplicate_email_is_case_insensitive(client: AsyncClient, register_user: RegisterFn) -> None:
    await register_user(email="dup@example.com")
    resp = await client.post(
        f"{API}/register", json={"email": "DUP@example.com", "password": "Another1pw", "full_name": "X"}
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize(
    ("password", "reason"),
    [
        ("short1", "too short"),
        ("lettersonly", "no digit"),
        ("12345678", "no letter"),
        (" Padded123", "whitespace"),
        ("é1" * 30, "> 72 bytes"),
    ],
)
async def test_weak_or_invalid_passwords_are_rejected(client: AsyncClient, password: str, reason: str) -> None:
    resp = await client.post(f"{API}/register", json={"email": "p@example.com", "password": password, "full_name": "P"})
    assert resp.status_code == 422, reason
    assert resp.json()["error"]["code"] == "validation_error"


async def test_invalid_email_is_rejected(client: AsyncClient) -> None:
    resp = await client.post(
        f"{API}/register", json={"email": "not-an-email", "password": "Valid1234", "full_name": "P"}
    )
    assert resp.status_code == 422


async def test_login_success_and_uniform_failures(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    ok = await client.post(f"{API}/login", json={"email": user.email.upper(), "password": user.password})
    assert ok.status_code == 200 and ok.json()["user"]["id"] == user.id

    wrong_pw = await client.post(f"{API}/login", json={"email": user.email, "password": "Wrong1234"})
    no_user = await client.post(f"{API}/login", json={"email": "ghost@example.com", "password": "Wrong1234"})
    assert wrong_pw.status_code == no_user.status_code == 401
    # Identical message: login must not reveal which emails are registered.
    assert wrong_pw.json()["error"]["message"] == no_user.json()["error"]["message"]


async def test_me_requires_valid_token(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    me = await client.get(f"{API}/me", headers=user.headers)
    assert me.status_code == 200 and me.json()["email"] == user.email

    assert (await client.get(f"{API}/me")).status_code == 401
    bad = await client.get(f"{API}/me", headers={"Authorization": "Bearer garbage"})
    assert bad.status_code == 401 and bad.headers["www-authenticate"] == "Bearer"


async def test_refresh_rotates_token_via_cookie(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    client.cookies.set("refresh_token", user.refresh_token, path="/api/v1/auth")
    resp = await client.post(f"{API}/refresh")
    assert resp.status_code == 200
    new_refresh = resp.cookies["refresh_token"]
    assert new_refresh != user.refresh_token
    assert (
        await client.get(f"{API}/me", headers={"Authorization": f"Bearer {resp.json()['access_token']}"})
    ).status_code == 200

    async with SessionLocal() as s:
        old = (
            await s.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(user.refresh_token)))
        ).scalar_one()
        assert old.revoked_at is not None and old.replaced_by_id is not None


async def test_refresh_accepts_body_token_for_non_browser_clients(
    client: AsyncClient, register_user: RegisterFn
) -> None:
    user = await register_user()
    resp = await _refresh_with(client, user.refresh_token)
    assert resp.status_code == 200


async def test_refresh_without_token_is_401(client: AsyncClient) -> None:
    assert (await client.post(f"{API}/refresh")).status_code == 401


async def test_concurrent_refresh_within_grace_is_rejected_without_revoking_family(
    client: AsyncClient, register_user: RegisterFn
) -> None:
    user = await register_user()
    first = await _refresh_with(client, user.refresh_token)
    assert first.status_code == 200
    replay = await _refresh_with(client, user.refresh_token)
    assert replay.status_code == 401
    # The token issued by the winning refresh is still valid.
    still_ok = await _refresh_with(client, first.cookies["refresh_token"])
    assert still_ok.status_code == 200


async def test_reuse_after_grace_period_revokes_all_sessions(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    rotated = await _refresh_with(client, user.refresh_token)
    newest = rotated.cookies["refresh_token"]
    # Pretend the rotation happened a minute ago, i.e. this is a genuine replay.
    async with SessionLocal() as s:
        await s.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(user.refresh_token))
            .values(revoked_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await s.commit()

    assert (await _refresh_with(client, user.refresh_token)).status_code == 401
    # Theft response: even the newest legitimate token is now dead.
    assert (await _refresh_with(client, newest)).status_code == 401


async def test_expired_refresh_token_is_rejected(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    async with SessionLocal() as s:
        await s.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(user.refresh_token))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await s.commit()
    resp = await _refresh_with(client, user.refresh_token)
    assert resp.status_code == 401


async def test_logout_revokes_refresh_token_and_clears_cookie(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    client.cookies.set("refresh_token", user.refresh_token, path="/api/v1/auth")
    resp = await client.post(f"{API}/logout")
    assert resp.status_code == 204
    assert 'refresh_token=""' in resp.headers["set-cookie"] or "max-age=0" in resp.headers["set-cookie"].lower()
    client.cookies.clear()
    assert (await _refresh_with(client, user.refresh_token)).status_code == 401
    # Idempotent
    assert (await client.post(f"{API}/logout")).status_code == 204


async def test_auth_endpoints_are_rate_limited(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth_requests", 3)
    # Pin the limiter's clock mid-window so the test can't straddle a window boundary.
    clock = SimpleNamespace(time=lambda: 1_000_040.0)  # window [1_000_020, 1_000_080)
    monkeypatch.setattr(rate_limit, "time", clock)
    payload = {"email": "rl@example.com", "password": "Whatever1"}
    statuses = [(await client.post(f"{API}/login", json=payload)).status_code for _ in range(4)]
    assert statuses == [401, 401, 401, 429]
    limited = await client.post(f"{API}/login", json=payload)
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.headers["retry-after"] == "40"

    # A new window starts a fresh count.
    clock.time = lambda: 1_000_080.0
    assert (await client.post(f"{API}/login", json=payload)).status_code == 401
