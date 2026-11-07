import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import bcrypt
import jwt
import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, update

from app.api.dependencies import rate_limit
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_token
from app.models import RefreshToken, User
from tests.integration.helpers import RegisterFn, data, error

API = "/api/v1/auth"


async def _refresh_with(client: AsyncClient, token: str) -> Response:
    """Refresh using exactly ``token`` — clears any cookie a previous response stored."""
    client.cookies.clear()
    resp = await client.post(f"{API}/refresh", json={"refresh_token": token})
    client.cookies.clear()
    return resp


async def _stored_user(email: str) -> User:
    async with SessionLocal() as s:
        return (await s.execute(select(User).where(User.email == email))).scalar_one()


# --- registration ------------------------------------------------------------------------------


async def test_register_returns_session_and_sets_httponly_cookie(client: AsyncClient) -> None:
    resp = await client.post(
        f"{API}/register", json={"email": "  Ada@Example.COM ", "password": "Analytical1", "full_name": " Ada "}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["message"] == "Account created successfully"
    session = data(resp)
    assert session["user"]["email"] == "ada@example.com"
    assert session["user"]["full_name"] == "Ada" and session["user"]["is_active"] is True
    assert session["token_type"] == "bearer" and session["access_token"]
    assert "password" not in resp.text.lower() and "hash" not in resp.text.lower()
    cookie = resp.headers["set-cookie"].lower()
    assert "refresh_token=" in cookie and "httponly" in cookie and "path=/api/v1/auth" in cookie
    assert "samesite=lax" in cookie
    assert resp.headers["cache-control"] == "no-store"
    # Only an Argon2id hash is stored, never the password.
    stored = await _stored_user("ada@example.com")
    assert stored.password_hash.startswith("$argon2id$") and "Analytical1" not in stored.password_hash


async def test_duplicate_email_is_case_insensitive(client: AsyncClient, register_user: RegisterFn) -> None:
    await register_user(email="dup@example.com")
    resp = await client.post(
        f"{API}/register", json={"email": "DUP@example.com", "password": "Another1pw", "full_name": "X"}
    )
    assert resp.status_code == 409
    assert error(resp)["code"] == "EMAIL_ALREADY_REGISTERED"


@pytest.mark.parametrize(
    ("password", "reason"),
    [("short1", "too short"), ("lettersonly", "no digit"), ("12345678", "no letter"), (" Padded123", "whitespace")],
)
async def test_weak_passwords_are_rejected(client: AsyncClient, password: str, reason: str) -> None:
    resp = await client.post(f"{API}/register", json={"email": "p@example.com", "password": password, "full_name": "P"})
    assert resp.status_code == 422, reason
    err = error(resp)
    assert err["code"] == "VALIDATION_ERROR"
    assert password not in str(err)  # the submitted password is never echoed back


async def test_invalid_email_is_rejected(client: AsyncClient) -> None:
    resp = await client.post(
        f"{API}/register", json={"email": "not-an-email", "password": "Valid1234", "full_name": "P"}
    )
    assert resp.status_code == 422 and error(resp)["details"][0]["loc"] == ["body", "email"]


async def test_register_rejects_unknown_fields(client: AsyncClient) -> None:
    resp = await client.post(
        f"{API}/register",
        json={"email": "x@example.com", "password": "Valid1234", "full_name": "X", "is_active": False},
    )
    assert resp.status_code == 422


# --- login ---------------------------------------------------------------------------------------


async def test_login_success_and_uniform_failures(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    ok = await client.post(f"{API}/login", json={"email": user.email.upper(), "password": user.password})
    assert ok.status_code == 200 and data(ok)["user"]["id"] == user.id
    assert "refresh_token=" in ok.headers["set-cookie"]

    wrong_pw = await client.post(f"{API}/login", json={"email": user.email, "password": "Wrong1234"})
    no_user = await client.post(f"{API}/login", json={"email": "ghost@example.com", "password": "Wrong1234"})
    assert wrong_pw.status_code == no_user.status_code == 401
    # Identical body: login must not reveal which emails are registered.
    assert error(wrong_pw)["code"] == error(no_user)["code"] == "INVALID_CREDENTIALS"
    assert error(wrong_pw)["message"] == error(no_user)["message"]


async def test_inactive_account_cannot_log_in_or_use_tokens(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(user.id)).values(is_active=False))
        await s.commit()
    login = await client.post(f"{API}/login", json={"email": user.email, "password": user.password})
    assert login.status_code == 401 and error(login)["code"] == "INVALID_CREDENTIALS"  # no account-state oracle
    me = await client.get(f"{API}/me", headers=user.headers)
    assert me.status_code == 403 and error(me)["code"] == "ACCOUNT_INACTIVE"
    refreshed = await _refresh_with(client, user.refresh_token)
    assert refreshed.status_code == 401 and error(refreshed)["code"] == "ACCOUNT_UNAVAILABLE"


async def test_legacy_bcrypt_hash_is_upgraded_on_login(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    legacy = bcrypt.hashpw(user.password.encode(), bcrypt.gensalt(rounds=4)).decode()
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(user.id)).values(password_hash=legacy))
        await s.commit()
    resp = await client.post(f"{API}/login", json={"email": user.email, "password": user.password})
    assert resp.status_code == 200
    assert (await _stored_user(user.email)).password_hash.startswith("$argon2id$")


# --- access tokens / protected endpoints ---------------------------------------------------------


async def test_me_requires_valid_token(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    me = await client.get(f"{API}/me", headers=user.headers)
    assert me.status_code == 200 and data(me)["email"] == user.email

    missing = await client.get(f"{API}/me")
    assert missing.status_code == 401 and error(missing)["code"] == "NOT_AUTHENTICATED"
    bad = await client.get(f"{API}/me", headers={"Authorization": "Bearer garbage"})
    assert bad.status_code == 401 and bad.headers["www-authenticate"] == "Bearer"
    assert error(bad)["code"] == "INVALID_ACCESS_TOKEN"
    basic = await client.get(f"{API}/me", headers={"Authorization": "Basic dXNlcjpwYXNz"})
    assert basic.status_code == 401


async def test_expired_access_token_is_rejected_with_specific_code(
    client: AsyncClient, register_user: RegisterFn
) -> None:
    user = await register_user()
    settings = get_settings()
    past = datetime.now(UTC) - timedelta(hours=1)
    expired = jwt.encode(
        {"sub": user.id, "type": "access", "iat": past, "exp": past + timedelta(minutes=15)},
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    resp = await client.get(f"{API}/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401 and error(resp)["code"] == "ACCESS_TOKEN_EXPIRED"


async def test_access_token_for_deleted_user_is_rejected(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    async with SessionLocal() as s:
        await s.delete(await s.get(User, uuid.UUID(user.id)))
        await s.commit()
    resp = await client.get(f"{API}/me", headers=user.headers)
    assert resp.status_code == 401 and error(resp)["code"] == "ACCOUNT_UNAVAILABLE"


# --- refresh -------------------------------------------------------------------------------------


async def test_refresh_rotates_token_via_cookie(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    client.cookies.set("refresh_token", user.refresh_token, path="/api/v1/auth")
    resp = await client.post(f"{API}/refresh")
    assert resp.status_code == 200
    new_refresh = resp.cookies["refresh_token"]
    assert new_refresh != user.refresh_token
    new_access = data(resp)["access_token"]
    assert (await client.get(f"{API}/me", headers={"Authorization": f"Bearer {new_access}"})).status_code == 200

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
    resp = await client.post(f"{API}/refresh")
    assert resp.status_code == 401 and error(resp)["code"] == "REFRESH_TOKEN_MISSING"


async def test_invalid_refresh_token_is_401(client: AsyncClient, register_user: RegisterFn) -> None:
    await register_user()
    for token in ["garbage", "x" * 64]:
        resp = await _refresh_with(client, token)
        assert resp.status_code == 401 and error(resp)["code"] == "INVALID_REFRESH_TOKEN"
    # An access token is not a refresh token.
    user = await register_user()
    assert (await _refresh_with(client, user.access_token)).status_code == 401


async def test_refresh_tokens_are_stored_hashed(register_user: RegisterFn) -> None:
    user = await register_user()
    async with SessionLocal() as s:
        hashes = (await s.execute(select(RefreshToken.token_hash))).scalars().all()
    assert user.refresh_token not in hashes and hash_token(user.refresh_token) in hashes


async def test_concurrent_refresh_within_grace_is_rejected_without_revoking_family(
    client: AsyncClient, register_user: RegisterFn
) -> None:
    user = await register_user()
    first = await _refresh_with(client, user.refresh_token)
    assert first.status_code == 200
    replay = await _refresh_with(client, user.refresh_token)
    assert replay.status_code == 401 and error(replay)["code"] == "REFRESH_TOKEN_REVOKED"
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
    assert resp.status_code == 401 and error(resp)["code"] == "REFRESH_TOKEN_EXPIRED"


# --- logout --------------------------------------------------------------------------------------


async def test_logout_revokes_refresh_token_and_clears_cookie(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    client.cookies.set("refresh_token", user.refresh_token, path="/api/v1/auth")
    resp = await client.post(f"{API}/logout")
    assert resp.status_code == 200
    assert resp.json() == {"success": True, "data": None, "message": "Logged out successfully"}
    assert 'refresh_token=""' in resp.headers["set-cookie"] or "max-age=0" in resp.headers["set-cookie"].lower()
    client.cookies.clear()
    assert (await _refresh_with(client, user.refresh_token)).status_code == 401
    # Idempotent, and works without any token.
    assert (await client.post(f"{API}/logout")).status_code == 200


async def test_logout_only_revokes_that_session(client: AsyncClient, register_user: RegisterFn) -> None:
    user = await register_user()
    second = await client.post(f"{API}/login", json={"email": user.email, "password": user.password})
    other_device = second.cookies["refresh_token"]
    client.cookies.clear()
    await client.post(f"{API}/logout", json={"refresh_token": user.refresh_token})
    assert (await _refresh_with(client, other_device)).status_code == 200


async def test_stale_logged_out_token_does_not_end_other_sessions(
    client: AsyncClient, register_user: RegisterFn
) -> None:
    """Replaying a token revoked by *logout* is rejected but is not treated as theft."""
    user = await register_user()
    second = await client.post(f"{API}/login", json={"email": user.email, "password": user.password})
    other_device = second.cookies["refresh_token"]
    client.cookies.clear()
    await client.post(f"{API}/logout", json={"refresh_token": user.refresh_token})

    stale = await _refresh_with(client, user.refresh_token)  # e.g. an old tab, long after logout
    assert stale.status_code == 401 and error(stale)["code"] == "REFRESH_TOKEN_REVOKED"
    assert (await _refresh_with(client, other_device)).status_code == 200


# --- rate limiting -------------------------------------------------------------------------------


async def test_auth_endpoints_are_rate_limited(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth_requests", 3)
    # Pin the limiter's clock mid-window so the test can't straddle a window boundary.
    clock = SimpleNamespace(time=lambda: 1_000_040.0)  # window [1_000_020, 1_000_080)
    monkeypatch.setattr(rate_limit, "time", clock)
    payload = {"email": "rl@example.com", "password": "Whatever1"}
    statuses = [(await client.post(f"{API}/login", json=payload)).status_code for _ in range(4)]
    assert statuses == [401, 401, 401, 429]
    limited = await client.post(f"{API}/login", json=payload)
    assert error(limited)["code"] == "RATE_LIMITED"
    assert limited.headers["retry-after"] == "40"

    # A new window starts a fresh count.
    clock.time = lambda: 1_000_080.0
    assert (await client.post(f"{API}/login", json=payload)).status_code == 401
