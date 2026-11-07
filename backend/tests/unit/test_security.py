import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
import pytest
from argon2 import PasswordHasher

from app.core.config import get_settings
from app.core.security import (
    TokenError,
    TokenExpiredError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_password_async,
    hash_token,
    password_needs_rehash,
    verify_password,
    verify_password_async,
)


def test_password_hash_is_argon2id_and_roundtrips() -> None:
    hashed = hash_password("Correct-horse-1")
    assert hashed.startswith("$argon2id$")
    assert "Correct-horse-1" not in hashed
    assert verify_password("Correct-horse-1", hashed)
    assert not verify_password("wrong-password-1", hashed)
    assert hash_password("Correct-horse-1") != hashed  # random salt
    assert not password_needs_rehash(hashed)


async def test_async_variants_match_sync() -> None:
    hashed = await hash_password_async("Async-pass-1")
    assert await verify_password_async("Async-pass-1", hashed)
    assert not await verify_password_async("nope-1234", hashed)


def test_legacy_bcrypt_hashes_verify_and_need_rehash() -> None:
    legacy = bcrypt.hashpw(b"Legacy-pass-1", bcrypt.gensalt(rounds=4)).decode()
    assert verify_password("Legacy-pass-1", legacy)
    assert not verify_password("Legacy-pass-2", legacy)
    assert password_needs_rehash(legacy)
    # bcrypt silently truncates at 72 bytes; we never accept a truncated match.
    long_legacy = bcrypt.hashpw(b"a1" * 36, bcrypt.gensalt(rounds=4)).decode()
    assert not verify_password("a1" * 40, long_legacy)


def test_weaker_argon2_parameters_need_rehash() -> None:
    weak = PasswordHasher(time_cost=1, memory_cost=8 * 1024, parallelism=1).hash("Weak-params-1")
    assert verify_password("Weak-params-1", weak)
    assert password_needs_rehash(weak)


@pytest.mark.parametrize("bad_hash", ["", "not-a-hash", "$argon2id$garbage", "$2b$12$short"])
def test_malformed_hashes_never_verify(bad_hash: str) -> None:
    assert not verify_password("anything-1", bad_hash)


def test_access_token_roundtrip_and_claims() -> None:
    user_id = uuid.uuid4()
    token, expires_in = create_access_token(user_id)
    assert expires_in == get_settings().access_token_expire_minutes * 60
    assert decode_access_token(token) == user_id
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["type"] == "access" and claims["sub"] == str(user_id)
    assert {"iat", "exp", "jti"} <= claims.keys()


def _encode(payload: dict[str, object], key: str | None = None) -> str:
    settings = get_settings()
    return jwt.encode(payload, key or settings.secret_key, algorithm=settings.jwt_algorithm)


def _claims(**overrides: object) -> dict[str, object]:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": str(uuid.uuid4()),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not None}


def test_expired_access_token_raises_specific_error() -> None:
    with pytest.raises(TokenExpiredError):
        decode_access_token(_encode(_claims(exp=datetime.now(UTC) - timedelta(seconds=1))))


@pytest.mark.parametrize(
    "payload",
    [_claims(type="refresh"), _claims(sub="not-a-uuid"), _claims(sub=None), _claims(exp=None)],
    ids=["wrong-type", "bad-subject", "missing-subject", "missing-exp"],
)
def test_invalid_access_tokens_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(TokenError) as info:
        decode_access_token(_encode(payload))
    assert not isinstance(info.value, TokenExpiredError)


def test_token_signed_with_other_key_or_alg_none_is_rejected() -> None:
    with pytest.raises(TokenError):
        decode_access_token(_encode(_claims(), key="x" * 64))
    unsigned = jwt.encode(_claims(), key=None, algorithm="none")
    with pytest.raises(TokenError):
        decode_access_token(unsigned)


def test_refresh_tokens_are_random_and_hashed() -> None:
    a, b = generate_refresh_token(), generate_refresh_token()
    assert a != b and len(a) >= 60
    assert hash_token(a) == hash_token(a) and len(hash_token(a)) == 64
