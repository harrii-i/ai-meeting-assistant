from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from httpx import Response


@dataclass
class AuthedUser:
    id: str
    email: str
    password: str
    access_token: str
    refresh_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


RegisterFn = Callable[..., Awaitable[AuthedUser]]


def data(resp: Response) -> Any:
    """Unwrap a success envelope, asserting its shape."""
    body = resp.json()
    assert body["success"] is True, body
    return body["data"]


def error(resp: Response) -> dict[str, Any]:
    """Return the ``error`` object of a failure envelope, asserting its shape."""
    body = resp.json()
    assert body["success"] is False, body
    assert set(body["error"]) == {"code", "message", "details", "request_id"}
    return body["error"]  # type: ignore[no-any-return]
