import pytest
from httpx import AsyncClient

from tests.integration.helpers import AuthedUser, data, error

API = "/api/v1/users/me"


async def test_get_profile(client: AsyncClient, alice: AuthedUser) -> None:
    resp = await client.get(API, headers=alice.headers)
    assert resp.status_code == 200
    profile = data(resp)
    assert profile["id"] == alice.id and profile["email"] == alice.email
    assert set(profile) == {"id", "email", "full_name", "is_active", "created_at", "updated_at"}


async def test_profile_requires_authentication(client: AsyncClient) -> None:
    assert (await client.get(API)).status_code == 401
    assert (await client.patch(API, json={"full_name": "X"})).status_code == 401


async def test_update_full_name(client: AsyncClient, alice: AuthedUser) -> None:
    before = data(await client.get(API, headers=alice.headers))
    resp = await client.patch(API, json={"full_name": "  Alice Liddell "}, headers=alice.headers)
    assert resp.status_code == 200 and resp.json()["message"] == "Profile updated successfully"
    after = data(resp)
    assert after["full_name"] == "Alice Liddell"
    assert after["updated_at"] > before["updated_at"]
    assert data(await client.get(API, headers=alice.headers))["full_name"] == "Alice Liddell"


async def test_empty_patch_is_a_noop(client: AsyncClient, alice: AuthedUser) -> None:
    before = data(await client.get(API, headers=alice.headers))
    after = data(await client.patch(API, json={}, headers=alice.headers))
    assert after == before


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "evil@example.com"},
        {"is_active": False},
        {"id": "00000000-0000-0000-0000-000000000000"},
        {"password_hash": "x"},
        {"password": "NewPassw0rd"},
        {"full_name": ""},
        {"full_name": None},
        {"full_name": "x" * 201},
    ],
)
async def test_protected_or_invalid_fields_are_rejected(
    client: AsyncClient, alice: AuthedUser, payload: dict[str, object]
) -> None:
    resp = await client.patch(API, json=payload, headers=alice.headers)
    assert resp.status_code == 422 and error(resp)["code"] == "VALIDATION_ERROR"
    profile = data(await client.get(API, headers=alice.headers))
    assert profile["email"] == alice.email and profile["is_active"] is True and profile["id"] == alice.id


async def test_change_password_rotates_all_sessions(client: AsyncClient, alice: AuthedUser) -> None:
    other_device = await client.post("/api/v1/auth/login", json={"email": alice.email, "password": alice.password})
    other_refresh = other_device.cookies["refresh_token"]
    client.cookies.clear()

    resp = await client.post(
        f"{API}/password",
        json={"current_password": alice.password, "new_password": "Brand-new-pass-9"},
        headers=alice.headers,
    )
    assert resp.status_code == 200
    new_session = data(resp)
    assert new_session["access_token"] and "refresh_token=" in resp.headers["set-cookie"]
    client.cookies.clear()

    # Every previous refresh token is revoked; the new one works.
    for old in (alice.refresh_token, other_refresh):
        assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": old})).status_code == 401
        client.cookies.clear()
    fresh = resp.cookies["refresh_token"]
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": fresh})).status_code == 200
    client.cookies.clear()

    old_login = await client.post("/api/v1/auth/login", json={"email": alice.email, "password": alice.password})
    assert old_login.status_code == 401
    new_login = await client.post("/api/v1/auth/login", json={"email": alice.email, "password": "Brand-new-pass-9"})
    assert new_login.status_code == 200


async def test_change_password_errors(client: AsyncClient, alice: AuthedUser) -> None:
    wrong = await client.post(
        f"{API}/password",
        json={"current_password": "Not-my-pass-1", "new_password": "Brand-new-pass-9"},
        headers=alice.headers,
    )
    assert wrong.status_code == 400 and error(wrong)["code"] == "INVALID_CURRENT_PASSWORD"

    same = await client.post(
        f"{API}/password",
        json={"current_password": alice.password, "new_password": alice.password},
        headers=alice.headers,
    )
    assert same.status_code == 400 and error(same)["code"] == "PASSWORD_UNCHANGED"

    weak = await client.post(
        f"{API}/password",
        json={"current_password": alice.password, "new_password": "weak"},
        headers=alice.headers,
    )
    assert weak.status_code == 422

    unauthenticated = await client.post(
        f"{API}/password", json={"current_password": alice.password, "new_password": "Brand-new-pass-9"}
    )
    assert unauthenticated.status_code == 401
