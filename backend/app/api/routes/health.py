"""Health checks: liveness plus real dependency connectivity (PostgreSQL, Redis)."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from app import __version__
from app.core.config import get_settings
from app.core.database import check_database
from app.core.redis import check_redis

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

CHECK_TIMEOUT_SECONDS = 3.0


class DependencyCheck(BaseModel):
    status: Literal["ok", "error"]
    latency_ms: float | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    checks: dict[str, DependencyCheck]


async def _run_check(name: str, check: Callable[[], Awaitable[None]]) -> DependencyCheck:
    started = time.perf_counter()
    try:
        await asyncio.wait_for(check(), timeout=CHECK_TIMEOUT_SECONDS)
    except Exception as exc:  # report, don't raise: health must always answer
        logger.warning("Health check failed: %s", name, exc_info=exc)
        # Don't leak connection strings / internals; the class name is enough to triage.
        return DependencyCheck(status="error", error=type(exc).__name__)
    return DependencyCheck(status="ok", latency_ms=round((time.perf_counter() - started) * 1000, 2))


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service and dependency health",
    description="Checks PostgreSQL and Redis connectivity. Not wrapped in the API envelope (infrastructure probe).",
    responses={503: {"model": HealthResponse, "description": "At least one dependency is unavailable"}},
)
async def health(response: Response) -> HealthResponse:
    db, redis = await asyncio.gather(_run_check("database", check_database), _run_check("redis", check_redis))
    checks = {"database": db, "redis": redis}
    healthy = all(c.status == "ok" for c in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if healthy else "degraded",
        version=__version__,
        environment=get_settings().app_env,
        checks=checks,
    )
