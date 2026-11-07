from unittest.mock import AsyncMock, patch

from httpx import AsyncClient


async def test_health_reports_real_dependencies(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"
    assert resp.headers["x-request-id"]


async def test_health_is_also_versioned(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/health")).status_code == 200


async def test_health_returns_503_when_a_dependency_fails(client: AsyncClient) -> None:
    with patch("app.api.routes.health.check_redis", AsyncMock(side_effect=ConnectionError("down"))):
        resp = await client.get("/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["redis"] == {"status": "error", "latency_ms": None, "error": "ConnectionError"}
    assert body["checks"]["database"]["status"] == "ok"


async def test_unknown_route_uses_structured_error(client: AsyncClient) -> None:
    resp = await client.get("/does-not-exist", headers={"X-Request-ID": "abc-123"})
    assert resp.status_code == 404
    assert resp.json()["success"] is False
    assert resp.json()["error"] == {
        "code": "NOT_FOUND",
        "message": "Not Found",
        "details": None,
        "request_id": "abc-123",
    }
