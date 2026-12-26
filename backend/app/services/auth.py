"""Authentication: registration, login, refresh-token rotation, logout and password changes."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, UnauthorizedError
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    generate_refresh_token,
    hash_password_async,
    hash_token,
    password_needs_rehash,
    verify_password_async,
)
from app.models import RefreshToken, User
from app.repositories.user import RefreshTokenRepository, UserRepository
from app.schemas.auth import LoginRequest, PasswordChangeRequest, RegisterRequest

logger = logging.getLogger(__name__)

# A rotated token presented again within this window is treated as a benign race
# (e.g. two tabs refreshing at once) rather than theft.
REUSE_GRACE_PERIOD = timedelta(seconds=10)

# Rows deleted per transaction when purging expired refresh tokens.
PURGE_BATCH_SIZE = 5000


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime


@dataclass(frozen=True, slots=True)
class AuthResult:
    user: User
    tokens: IssuedTokens


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.tokens = RefreshTokenRepository(session)

    async def register(self, data: RegisterRequest) -> AuthResult:
        if await self.users.get_by_email(data.email):
            raise _email_taken()
        user = User(email=data.email, password_hash=await hash_password_async(data.password), full_name=data.full_name)
        try:
            await self.users.add(user)
        except IntegrityError as exc:  # concurrent registration with the same email
            await self.session.rollback()
            raise _email_taken() from exc
        tokens, _ = await self._issue_tokens(user)
        await self.session.commit()
        logger.info("User registered", extra={"user_id": str(user.id)})
        return AuthResult(user, tokens)

    async def login(self, data: LoginRequest) -> AuthResult:
        user = await self.users.get_by_email(data.email)
        # Always run the hash check so response time doesn't reveal whether the email exists.
        valid = await verify_password_async(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
        # Inactive accounts get the same answer as bad credentials: no account-state oracle.
        if user is None or not valid or not user.is_active:
            raise UnauthorizedError("Invalid email or password", code="INVALID_CREDENTIALS")
        if password_needs_rehash(user.password_hash):
            # Transparent upgrade of legacy bcrypt (or weaker Argon2) hashes.
            user.password_hash = await hash_password_async(data.password)
        tokens, _ = await self._issue_tokens(user)
        await self.session.commit()
        return AuthResult(user, tokens)

    async def refresh(self, raw_token: str | None) -> AuthResult:
        if not raw_token:
            raise UnauthorizedError("Refresh token missing", code="REFRESH_TOKEN_MISSING")
        now = datetime.now(UTC)
        record = await self.tokens.get_by_hash_for_update(hash_token(raw_token))
        if record is None:
            raise UnauthorizedError("Invalid refresh token", code="INVALID_REFRESH_TOKEN")

        if record.revoked_at is not None:
            # Only a *rotated* token (one that was exchanged for a successor) indicates theft when
            # replayed. Tokens revoked by logout or a password change are simply dead: a stale tab
            # presenting one must not sign the user out everywhere.
            rotated = record.replaced_by_id is not None
            if rotated and now - record.revoked_at > REUSE_GRACE_PERIOD:
                # A rotated token was replayed: assume it leaked and end every session for this user.
                logger.warning("Refresh token reuse detected", extra={"user_id": str(record.user_id)})
                await self.tokens.revoke_all_for_user(record.user_id, now)
                await self.session.commit()
            raise UnauthorizedError("Refresh token has been revoked", code="REFRESH_TOKEN_REVOKED")

        if record.expires_at <= now:
            raise UnauthorizedError("Refresh token expired", code="REFRESH_TOKEN_EXPIRED")

        user = await self.users.get(record.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Account unavailable", code="ACCOUNT_UNAVAILABLE")

        tokens, new_record = await self._issue_tokens(user)
        record.revoked_at = now
        record.replaced_by_id = new_record.id
        await self.session.commit()
        return AuthResult(user, tokens)

    async def logout(self, raw_token: str | None) -> None:
        """Idempotent: unknown or already-revoked tokens are ignored."""
        if not raw_token:
            return
        record = await self.tokens.get_by_hash_for_update(hash_token(raw_token))
        if record is not None and record.revoked_at is None:
            record.revoked_at = datetime.now(UTC)
            await self.session.commit()

    async def change_password(self, user: User, data: PasswordChangeRequest) -> AuthResult:
        """Verify the current password, set the new one and replace every session.

        All existing refresh tokens are revoked (signing out other devices) and a
        fresh session is issued for the caller.
        """
        if not await verify_password_async(data.current_password, user.password_hash):
            # 400 rather than 401: the caller *is* authenticated; a 401 would make
            # clients try to refresh/log out instead of showing a form error.
            raise AppError("Current password is incorrect", code="INVALID_CURRENT_PASSWORD")
        if data.new_password == data.current_password:
            raise AppError("New password must be different from the current password", code="PASSWORD_UNCHANGED")
        user.password_hash = await hash_password_async(data.new_password)
        await self.tokens.revoke_all_for_user(user.id, datetime.now(UTC))
        tokens, _ = await self._issue_tokens(user)
        await self.session.commit()
        logger.info("Password changed", extra={"user_id": str(user.id)})
        return AuthResult(user, tokens)

    async def purge_expired_refresh_tokens(self, now: datetime, *, batch_size: int = PURGE_BATCH_SIZE) -> int:
        """Delete every refresh token that expired before ``now``; returns how many were removed.

        Every refresh inserts a new row and revokes the old one, so without this the table
        grows without bound. Only *expired* tokens are deleted: a revoked token is kept until
        its natural expiry, so replaying a rotated token still triggers reuse detection for as
        long as that token could otherwise have been used. Deletes run in short, separately
        committed batches so a large backlog never holds long locks.
        """
        removed = 0
        while True:
            deleted = await self.tokens.delete_expired(now, limit=batch_size)
            await self.session.commit()
            removed += deleted
            if deleted < batch_size:
                return removed

    async def _issue_tokens(self, user: User) -> tuple[IssuedTokens, RefreshToken]:
        settings = get_settings()
        access_token, expires_in = create_access_token(user.id)
        raw_refresh = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)
        record = await self.tokens.add(
            RefreshToken(user_id=user.id, token_hash=hash_token(raw_refresh), expires_at=expires_at)
        )
        return IssuedTokens(access_token, expires_in, raw_refresh, expires_at), record


def _email_taken() -> ConflictError:
    return ConflictError("An account with this email already exists", code="EMAIL_ALREADY_REGISTERED")
