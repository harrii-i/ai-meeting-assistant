from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.schemas.common import RequestModel
from app.schemas.user import FullName, UserRead


def _normalize_email(value: str) -> str:
    return value.strip().lower()


def _validate_password(value: str) -> str:
    if value.strip() != value:
        raise ValueError("Password must not start or end with whitespace")
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Password must contain at least one letter and one number")
    return value


Email = Annotated[EmailStr, AfterValidator(_normalize_email)]
NewPassword = Annotated[
    str,
    Field(
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
        description=f"{MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters, at least one letter and one number",
    ),
    AfterValidator(_validate_password),
]
# Login/current-password inputs are only length-bounded: policy is enforced when a password is *set*.
ExistingPassword = Annotated[str, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]


class RegisterRequest(RequestModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "user@example.com", "password": "SecurePassword123!", "full_name": "Example User"}]
        }
    )

    email: Email
    password: NewPassword
    full_name: FullName


class LoginRequest(RequestModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"email": "user@example.com", "password": "SecurePassword123!"}]}
    )

    email: Email
    password: ExistingPassword


class RefreshRequest(RequestModel):
    """Non-browser clients may send the refresh token in the body; browsers use the httpOnly cookie."""

    refresh_token: Annotated[str, StringConstraints(max_length=512)] | None = None


class PasswordChangeRequest(RequestModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"current_password": "SecurePassword123!", "new_password": "N3w-Passphrase!"}]}
    )

    current_password: ExistingPassword
    new_password: NewPassword


class AuthSession(BaseModel):
    """``data`` payload of register / login / refresh / password-change responses."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - token type, not a secret
    expires_in: int = Field(description="Access token lifetime in seconds")
    user: UserRead
