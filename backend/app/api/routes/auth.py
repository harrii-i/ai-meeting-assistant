from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Cookie, Depends, Response, status

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.rate_limit import auth_rate_limit
from app.api.dependencies.services import AuthServiceDep
from app.core.config import get_settings
from app.schemas.auth import AuthResponse, LoginRequest, RefreshRequest, RegisterRequest
from app.schemas.user import UserRead
from app.services.auth import AuthResult

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]


def _cookie_path() -> str:
    return f"{get_settings().api_v1_prefix}/auth"


def _respond(response: Response, result: AuthResult) -> AuthResponse:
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
    return AuthResponse(
        access_token=result.tokens.access_token,
        expires_in=result.tokens.expires_in,
        user=UserRead.model_validate(result.user),
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
    summary="Create an account and start a session",
)
async def register(data: RegisterRequest, response: Response, auth: AuthServiceDep) -> AuthResponse:
    return _respond(response, await auth.register(data))


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(auth_rate_limit)],
    summary="Log in with email and password",
)
async def login(data: LoginRequest, response: Response, auth: AuthServiceDep) -> AuthResponse:
    return _respond(response, await auth.login(data))


@router.post(
    "/refresh",
    response_model=AuthResponse,
    dependencies=[Depends(auth_rate_limit)],
    summary="Rotate the refresh token and issue a new access token",
    description="Reads the refresh token from the httpOnly cookie, or from the body for non-browser clients.",
)
async def refresh(
    response: Response,
    auth: AuthServiceDep,
    cookie_token: RefreshCookie = None,
    body: Annotated[RefreshRequest | None, Body()] = None,
) -> AuthResponse:
    token = cookie_token or (body.refresh_token if body else None)
    return _respond(response, await auth.refresh(token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke the current refresh token")
async def logout(
    response: Response,
    auth: AuthServiceDep,
    cookie_token: RefreshCookie = None,
    body: Annotated[RefreshRequest | None, Body()] = None,
) -> None:
    await auth.logout(cookie_token or (body.refresh_token if body else None))
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=_cookie_path(),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
    )


@router.get("/me", response_model=UserRead, summary="Current user profile")
async def me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)
