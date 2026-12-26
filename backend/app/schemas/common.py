import math
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

T = TypeVar("T")

# Whitespace-trimmed, non-empty strings.
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RequestModel(BaseModel):
    """Base for request bodies: unknown fields are rejected (422), never silently ignored.

    This is what stops clients from setting protected fields such as ``status``,
    ``is_active`` or storage paths by adding them to a payload.
    """

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Response envelope
# ---------------------------------------------------------------------------


class ApiResponse(BaseModel, Generic[T]):
    """Envelope for every successful JSON response (except ``/health``)."""

    success: Literal[True] = True
    data: T
    message: str | None = None


class MessageResponse(BaseModel):
    """Envelope for successful operations that return no resource."""

    success: Literal[True] = True
    data: None = None
    message: str


def ok(data: T, message: str | None = None) -> ApiResponse[T]:
    return ApiResponse[T](data=data, message=message)


class ErrorDetail(BaseModel):
    code: str = Field(examples=["MEETING_NOT_FOUND"])
    message: str = Field(examples=["Meeting not found"])
    details: Any = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    error: ErrorDetail


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses=`` entries documenting the standard error body."""
    descriptions = {
        400: "Invalid request",
        401: "Missing, invalid or expired access token",
        403: "Account inactive or operation not permitted",
        404: "Resource not found (or not owned by the caller)",
        409: "Conflict with the current state of the resource",
        411: "Content-Length header missing",
        413: "Request body too large",
        415: "Unsupported media type",
        422: "Request validation failed",
        429: "Rate limit exceeded",
        503: "A required service is temporarily unavailable",
    }
    return {code: {"model": ErrorResponse, "description": descriptions.get(code, "Error")} for code in status_codes}


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------


class PageParams(BaseModel):
    page: int = Field(1, ge=1, description="1-based page number")
    page_size: int = Field(20, ge=1, le=100, description="Items per page (1-100)")

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int

    @classmethod
    def build(cls, items: list[T], total: int, params: PageParams) -> "Page[T]":
        return cls(
            items=items,
            total=total,
            page=params.page,
            page_size=params.page_size,
            pages=math.ceil(total / params.page_size) if total else 0,
        )
