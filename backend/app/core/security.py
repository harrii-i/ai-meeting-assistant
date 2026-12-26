"""Password hashing and token primitives.

Passwords are hashed with **Argon2id** (argon2-cffi, RFC 9106 low-memory profile).
Hashes created by the earlier bcrypt implementation are still *verified* so
existing accounts keep working; they are transparently upgraded to Argon2id on
the next successful login (see ``password_needs_rehash``).

Hashing is CPU- and memory-bound, so async code must use the ``*_async``
variants, which run in a worker thread instead of blocking the event loop.
"""

import asyncio
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

# Upper bound on password length: Argon2 has no input limit, but unbounded input
# is a cheap way to make the server do expensive work.
MAX_PASSWORD_LENGTH = 128
MIN_PASSWORD_LENGTH = 8

_hasher = PasswordHasher()  # Argon2id; parameters are encoded in each hash
_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if password_hash.startswith(_BCRYPT_PREFIXES):
        return _verify_legacy_bcrypt(password, password_hash)
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """True for legacy bcrypt hashes and Argon2 hashes made with weaker parameters."""
    if password_hash.startswith(_BCRYPT_PREFIXES):
        return True
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def _verify_legacy_bcrypt(password: str, password_hash: str) -> bool:
    raw = password.encode("utf-8")
    if len(raw) > 72:  # bcrypt ignores bytes past 72; never accept a truncated match
        return False
    try:
        return bcrypt.checkpw(raw, password_hash.encode("ascii"))
    except ValueError:
        return False


async def hash_password_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


async def verify_password_async(password: str, password_hash: str) -> bool:
    return await asyncio.to_thread(verify_password, password, password_hash)


# A valid hash used to keep login timing constant when the user does not exist.
DUMMY_PASSWORD_HASH = hash_password("timing-equaliser-not-a-real-password")


class TokenError(Exception):
    """Raised when an access token is missing, malformed, of the wrong type or expired."""


class TokenExpiredError(TokenError):
    """The token was valid but has expired — clients should refresh."""


def create_access_token(user_id: uuid.UUID, *, extra_claims: dict[str, Any] | None = None) -> tuple[str, int]:
    """Return (token, expires_in_seconds)."""
    settings = get_settings()
    now = datetime.now(UTC)
    expires_in = settings.access_token_expire_minutes * 60
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
        "jti": uuid.uuid4().hex,
    }
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str) -> uuid.UUID:
    """Validate an access token and return the user id it was issued for."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("Token expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
    if payload.get("type") != "access":
        raise TokenError("Wrong token type")
    try:
        return uuid.UUID(payload["sub"])
    except (ValueError, TypeError) as exc:
        raise TokenError("Invalid subject") from exc


MEDIA_TOKEN_TTL = timedelta(hours=1)


def create_media_token(user_id: uuid.UUID, meeting_id: uuid.UUID) -> tuple[str, datetime]:
    """A short-lived token that lets the browser stream one meeting's audio.

    ``<audio src>`` can't send an Authorization header, so the token travels in the URL. It is
    scoped to a single meeting and grants nothing else. Returns (token, expires_at).
    """
    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + MEDIA_TOKEN_TTL
    payload = {"sub": str(user_id), "mid": str(meeting_id), "type": "media", "iat": now, "exp": expires_at}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm), expires_at


def decode_media_token(token: str, meeting_id: uuid.UUID) -> uuid.UUID:
    """Validate a media token for ``meeting_id`` and return the user id it was issued to."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "iat", "sub", "type", "mid"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("Token expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
    if payload.get("type") != "media" or payload.get("mid") != str(meeting_id):
        raise TokenError("Token not valid for this media")
    try:
        return uuid.UUID(payload["sub"])
    except (ValueError, TypeError) as exc:
        raise TokenError("Invalid subject") from exc


def generate_refresh_token() -> str:
    """Opaque, high-entropy refresh token. Only its hash is stored."""
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
