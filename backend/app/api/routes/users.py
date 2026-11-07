from fastapi import APIRouter, Depends, Response

from app.api.auth_cookies import session_response
from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.rate_limit import auth_rate_limit
from app.api.dependencies.services import AuthServiceDep, UserServiceDep
from app.schemas.auth import AuthSession, PasswordChangeRequest
from app.schemas.common import ApiResponse, error_responses, ok
from app.schemas.user import UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=ApiResponse[UserRead],
    summary="Get your profile",
    description="Returns the authenticated user's profile. Never includes password or token data.",
    responses=error_responses(401, 403),
)
async def get_me(user: CurrentUser) -> ApiResponse[UserRead]:
    return ok(UserRead.model_validate(user))


@router.patch(
    "/me",
    response_model=ApiResponse[UserRead],
    summary="Update your profile",
    description="Partial update of editable profile fields (currently `full_name`). Protected fields such as "
    "`id`, `email`, `is_active` and the password are rejected with `422 VALIDATION_ERROR`.",
    responses=error_responses(401, 403, 422),
)
async def update_me(data: UserUpdate, user: CurrentUser, users: UserServiceDep) -> ApiResponse[UserRead]:
    updated = await users.update_profile(user, data)
    return ok(UserRead.model_validate(updated), "Profile updated successfully")


@router.post(
    "/me/password",
    response_model=ApiResponse[AuthSession],
    dependencies=[Depends(auth_rate_limit)],
    summary="Change your password",
    description="Requires the current password. On success every existing session (refresh token) of the user "
    "is revoked — signing out other devices — and a new session is returned for the caller, exactly as from "
    "`/auth/login`. Errors: `INVALID_CURRENT_PASSWORD`, `PASSWORD_UNCHANGED` (400).",
    responses=error_responses(400, 401, 403, 422, 429),
)
async def change_password(
    data: PasswordChangeRequest, response: Response, user: CurrentUser, auth: AuthServiceDep
) -> ApiResponse[AuthSession]:
    return session_response(response, await auth.change_password(user, data), "Password changed successfully")
