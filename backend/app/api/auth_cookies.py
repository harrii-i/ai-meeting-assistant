"""Refresh-token cookie handling and session response building, shared by auth and user routes.

The refresh token lives only in an HttpOnly cookie scoped to ``/api/v1/auth`` so
browser JavaScript can never read it and it is sent only to the refresh/logout
endpoints. The short-lived access token is returned in the JSON body.
"""

from datetime import UTC, datetime

from fastapi import Response

from app.core.config import get_settings
from app.schemas.auth import AuthSession
from app.schemas.common import ApiResponse, ok
from app.schemas.user import UserRead
from app.services.auth import AuthResult

REFRESH_COOKIE = "refresh_token"


def _cookie_path() -> str:
    return f"{get_settings().api_v1_prefix}/auth"


def session_response(response: Response, result: AuthResult, message: str) -> ApiResponse[AuthSession]:
    settings = get_settings()
    max_age = int((result.tokens.refresh_expires_at - datetime.now(UTC)).total_seconds())
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=result.tokens.refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path=_cookie_path(),
    )
    response.headers["Cache-Control"] = "no-store"
    session = AuthSession(
        access_token=result.tokens.access_token,
        expires_in=result.tokens.expires_in,
        user=UserRead.model_validate(result.user),
    )
    return ok(session, message)


def clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=_cookie_path(),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
    )
