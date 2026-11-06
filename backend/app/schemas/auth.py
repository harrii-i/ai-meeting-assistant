from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

from app.core.security import BCRYPT_MAX_BYTES
from app.schemas.user import UserRead


def _normalize_email(value: str) -> str:
    return value.strip().lower()


def _validate_password(value: str) -> str:
    if len(value.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise ValueError(f"Password must be at most {BCRYPT_MAX_BYTES} bytes")
    if value.strip() != value:
        raise ValueError("Password must not start or end with whitespace")
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Password must contain at least one letter and one number")
    return value


Email = Annotated[EmailStr, AfterValidator(_normalize_email)]
NewPassword = Annotated[str, Field(min_length=8), AfterValidator(_validate_password)]


class RegisterRequest(BaseModel):
    email: Email
    password: NewPassword
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class LoginRequest(BaseModel):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=256)]


class RefreshRequest(BaseModel):
    """Non-browser clients may send the refresh token in the body; browsers use the httpOnly cookie."""

    refresh_token: str | None = Field(default=None, max_length=512)


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - token type, not a secret
    expires_in: int = Field(description="Access token lifetime in seconds")
    user: UserRead
