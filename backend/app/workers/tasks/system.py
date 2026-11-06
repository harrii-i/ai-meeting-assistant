"""Lightweight tasks that run on the default queue."""

from app.workers.celery_app import celery_app


@celery_app.task(name="system.ping")
def ping() -> str:
    """Round-trip check used to verify broker + worker connectivity."""
    return "pong"
