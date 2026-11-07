"""Authentication dependencies.

``get_current_user`` proves *who* is calling (valid, unexpired access token for
an existing user). ``get_current_active_user`` additionally requires the account
to be active and is what protected routes use (via ``CurrentUser``).
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies.database import DbSession
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import TokenError, TokenExpiredError, decode_access_token
from app.models import User
from app.repositories.user import UserRepository

_bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login or /auth/refresh")


async def get_current_user(
    session: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication required", code="NOT_AUTHENTICATED")
    try:
        user_id = decode_access_token(credentials.credentials)
    except TokenExpiredError as exc:
        # Distinct code so clients know to call /auth/refresh and retry.
        raise UnauthorizedError("Access token expired", code="ACCESS_TOKEN_EXPIRED") from exc
    except TokenError as exc:
        raise UnauthorizedError("Invalid access token", code="INVALID_ACCESS_TOKEN") from exc
    user = await UserRepository(session).get(user_id)
    if user is None:
        raise UnauthorizedError("Account unavailable", code="ACCOUNT_UNAVAILABLE")
    return user


async def get_current_active_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_active:
        raise ForbiddenError("This account has been deactivated", code="ACCOUNT_INACTIVE")
    return user


CurrentUser = Annotated[User, Depends(get_current_active_user)]
