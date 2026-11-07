import uuid
from datetime import datetime
from typing import Annotated

from pydantic import ConfigDict, EmailStr, StringConstraints, model_validator

from app.schemas.common import ORMModel, RequestModel

FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class UserRead(ORMModel):
    """Public view of a user. Never includes the password hash or token data."""

    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserUpdate(RequestModel):
    """Profile fields a user may change themselves.

    Protected fields (id, email, is_active, password hash, timestamps) are not
    accepted: sending them is a 422. Passwords change via ``POST /users/me/password``.
    """

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"full_name": "Ada Lovelace"}]})

    full_name: FullName | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> "UserUpdate":
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("full_name cannot be null")
        return self
