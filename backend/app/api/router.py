"""Aggregates all versioned API routers under /api/v1."""

from fastapi import APIRouter

from app.api.routes import auth, health, meetings, users

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(meetings.router)
