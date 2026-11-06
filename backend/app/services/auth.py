"""Authentication: registration, login, refresh-token rotation and logout."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import RefreshToken, User
from app.repositories.user import RefreshTokenRepository, UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest

logger = logging.getLogger(__name__)

# A rotated token presented again within this window is treated as a benign race
# (e.g. two tabs refreshing at once) rather than theft.
REUSE_GRACE_PERIOD = timedelta(seconds=10)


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
            raise ConflictError("An account with this email already exists")
        user = User(email=data.email, password_hash=hash_password(data.password), full_name=data.full_name)
        try:
            await self.users.add(user)
        except IntegrityError as exc:  # concurrent registration with the same email
            await self.session.rollback()
            raise ConflictError("An account with this email already exists") from exc
        tokens, _ = await self._issue_tokens(user)
        await self.session.commit()
        logger.info("User registered", extra={"user_id": str(user.id)})
        return AuthResult(user, tokens)

    async def login(self, data: LoginRequest) -> AuthResult:
        user = await self.users.get_by_email(data.email)
        # Always run bcrypt so response time doesn't reveal whether the email exists.
        valid = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
        if user is None or not valid or not user.is_active:
            raise UnauthorizedError("Invalid email or password")
        tokens, _ = await self._issue_tokens(user)
        await self.session.commit()
        return AuthResult(user, tokens)

    async def refresh(self, raw_token: str | None) -> AuthResult:
        if not raw_token:
            raise UnauthorizedError("Refresh token missing")
        now = datetime.now(UTC)
        record = await self.tokens.get_by_hash_for_update(hash_token(raw_token))
        if record is None:
            raise UnauthorizedError("Invalid refresh token")

        if record.revoked_at is not None:
            benign_race = record.replaced_by_id is not None and now - record.revoked_at <= REUSE_GRACE_PERIOD
            if not benign_race:
                # A revoked token was replayed: assume it leaked and end every session for this user.
                logger.warning("Refresh token reuse detected", extra={"user_id": str(record.user_id)})
                await self.tokens.revoke_all_for_user(record.user_id, now)
                await self.session.commit()
            raise UnauthorizedError("Refresh token has been revoked")

        if record.expires_at <= now:
            raise UnauthorizedError("Refresh token expired")

        user = await self.users.get(record.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Account unavailable")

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

    async def _issue_tokens(self, user: User) -> tuple[IssuedTokens, RefreshToken]:
        settings = get_settings()
        access_token, expires_in = create_access_token(user.id)
        raw_refresh = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)
        record = await self.tokens.add(
            RefreshToken(user_id=user.id, token_hash=hash_token(raw_refresh), expires_at=expires_at)
        )
        return IssuedTokens(access_token, expires_in, raw_refresh, expires_at), record
