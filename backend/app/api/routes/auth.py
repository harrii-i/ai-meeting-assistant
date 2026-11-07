from typing import Annotated

from fastapi import APIRouter, Body, Cookie, Depends, Response, status

from app.api.auth_cookies import REFRESH_COOKIE, clear_refresh_cookie, session_response
from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.rate_limit import auth_rate_limit
from app.api.dependencies.services import AuthServiceDep
from app.schemas.auth import AuthSession, LoginRequest, RefreshRequest, RegisterRequest
from app.schemas.common import ApiResponse, MessageResponse, error_responses, ok
from app.schemas.user import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]
OptionalRefreshBody = Annotated[RefreshRequest | None, Body()]

_SESSION_NOTE = (
    "\n\nOn success the response body carries a short-lived **access token** (send it as "
    "`Authorization: Bearer <token>`), and a rotating **refresh token** is set as an "
    "`HttpOnly` cookie scoped to `/api/v1/auth`."
)


@router.post(
    "/register",
    response_model=ApiResponse[AuthSession],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
    summary="Create an account and start a session",
    description="Creates a user with a normalized (trimmed, lower-cased) email and an Argon2id password hash."
    + _SESSION_NOTE,
    responses=error_responses(409, 422, 429),
)
async def register(data: RegisterRequest, response: Response, auth: AuthServiceDep) -> ApiResponse[AuthSession]:
    return session_response(response, await auth.register(data), "Account created successfully")


@router.post(
    "/login",
    response_model=ApiResponse[AuthSession],
    dependencies=[Depends(auth_rate_limit)],
    summary="Log in with email and password",
    description="Wrong email, wrong password and deactivated accounts all return the same "
    "`INVALID_CREDENTIALS` error so the endpoint cannot be used to discover accounts." + _SESSION_NOTE,
    responses=error_responses(401, 422, 429),
)
async def login(data: LoginRequest, response: Response, auth: AuthServiceDep) -> ApiResponse[AuthSession]:
    return session_response(response, await auth.login(data), "Logged in successfully")


@router.post(
    "/refresh",
    response_model=ApiResponse[AuthSession],
    dependencies=[Depends(auth_rate_limit)],
    summary="Rotate the refresh token and issue a new access token",
    description="Reads the refresh token from the `refresh_token` cookie (browsers) or from the JSON body "
    "(non-browser clients). The presented token is revoked and replaced. Replaying an already-rotated "
    "token outside a short grace period is treated as theft and revokes **all** of the user's sessions.",
    responses=error_responses(401, 422, 429),
)
async def refresh(
    response: Response,
    auth: AuthServiceDep,
    cookie_token: RefreshCookie = None,
    body: OptionalRefreshBody = None,
) -> ApiResponse[AuthSession]:
    token = cookie_token or (body.refresh_token if body else None)
    return session_response(response, await auth.refresh(token), "Session refreshed")


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke the current refresh token",
    description="Revokes the refresh token from the cookie (or body) and clears the cookie. Idempotent. "
    "Already-issued access tokens stay valid until they expire (at most `ACCESS_TOKEN_EXPIRE_MINUTES`); "
    "clients should discard theirs.",
    responses=error_responses(422),
)
async def logout(
    response: Response,
    auth: AuthServiceDep,
    cookie_token: RefreshCookie = None,
    body: OptionalRefreshBody = None,
) -> MessageResponse:
    await auth.logout(cookie_token or (body.refresh_token if body else None))
    clear_refresh_cookie(response)
    return MessageResponse(message="Logged out successfully")


@router.get(
    "/me",
    response_model=ApiResponse[UserRead],
    summary="Current user profile",
    description="Returns the authenticated user. Equivalent to `GET /users/me`.",
    responses=error_responses(401, 403),
)
async def me(user: CurrentUser) -> ApiResponse[UserRead]:
    return ok(UserRead.model_validate(user))
