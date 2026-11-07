import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    TokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("Correct-horse-1")
    assert hashed != "Correct-horse-1"
    assert verify_password("Correct-horse-1", hashed)
    assert not verify_password("wrong-password-1", hashed)


def test_password_over_72_bytes_is_rejected_not_truncated() -> None:
    with pytest.raises(ValueError, match="72 bytes"):
        hash_password("a1" * 40)
    assert not verify_password("a1" * 40, hash_password("a1" * 36))


def test_access_token_roundtrip() -> None:
    user_id = uuid.uuid4()
    token, expires_in = create_access_token(user_id)
    assert expires_in == get_settings().access_token_expire_minutes * 60
    assert decode_access_token(token) == user_id


def _encode(payload: dict[str, object], key: str | None = None) -> str:
    settings = get_settings()
    return jwt.encode(payload, key or settings.secret_key, algorithm=settings.jwt_algorithm)


@pytest.mark.parametrize(
    "payload",
    [
        {
            "sub": str(uuid.uuid4()),
            "type": "refresh",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        {
            "sub": str(uuid.uuid4()),
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) - timedelta(seconds=1),
        },
        {
            "sub": "not-a-uuid",
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        {"type": "access", "iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(minutes=5)},
    ],
    ids=["wrong-type", "expired", "bad-subject", "missing-subject"],
)
def test_invalid_access_tokens_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(TokenError):
        decode_access_token(_encode(payload))


def test_token_signed_with_other_key_is_rejected() -> None:
    payload = {
        "sub": str(uuid.uuid4()),
        "type": "access",
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    with pytest.raises(TokenError):
        decode_access_token(_encode(payload, key="x" * 64))


def test_refresh_tokens_are_random_and_hashed() -> None:
    a, b = generate_refresh_token(), generate_refresh_token()
    assert a != b and len(a) >= 60
    assert hash_token(a) == hash_token(a) and len(hash_token(a)) == 64
