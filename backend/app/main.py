"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.api.routes import health
from app.core.config import get_settings
from app.core.database import engine
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.redis import close_redis

API_DESCRIPTION = """
Backend for the AI Meeting Transcription Assistant.

**Authentication.** Obtain a session from `POST /api/v1/auth/login` (or `/register`). Send the returned
access token as `Authorization: Bearer <token>`. When it expires (`401 ACCESS_TOKEN_EXPIRED`), call
`POST /api/v1/auth/refresh`; the refresh token travels in an HttpOnly cookie.

**Responses.** Successful JSON responses are wrapped as `{"success": true, "data": ..., "message": ...}`.
Errors are `{"success": false, "error": {"code", "message", "details", "request_id"}}`; branch on `code`.
`/health` is unwrapped for infrastructure probes.
"""

OPENAPI_TAGS = [
    {"name": "auth", "description": "Registration, login, token refresh and logout."},
    {"name": "users", "description": "The authenticated user's own profile and password."},
    {"name": "meetings", "description": "Meeting CRUD. Every operation is restricted to the meeting's owner."},
    {"name": "health", "description": "Liveness and dependency (PostgreSQL, Redis) checks."},
]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_redis()
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=API_DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,  # refresh-token cookie
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    # /health at the root for orchestrators; also under /api/v1 for the frontend.
    app.include_router(health.router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
