"""Celery application.

The API process only *enqueues* tasks through this app; it never imports the
ML stack. Heavy transcription tasks (Phase 3) are routed to a dedicated
``transcription`` queue consumed by a separately deployed worker image.
"""

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

# Task names the API enqueues by name (``send_task``), so it never imports worker code.
PROCESS_MEETING_TASK = "transcription.process_meeting"
# Running jobs older than the task time limit plus this grace are failed by the reaper.
STUCK_JOB_GRACE_SECONDS = 15 * 60

celery_app = Celery(
    "meeting_assistant",
    broker=settings.broker_url,
    backend=settings.result_backend,
    include=[
        "app.workers.tasks.system",
        "app.workers.tasks.storage",
        "app.workers.tasks.maintenance",
        "app.workers.tasks.transcription",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,  # re-deliver if a worker dies mid-task
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # long-running tasks: don't hoard
    task_time_limit=settings.processing_task_time_limit_seconds,
    task_soft_time_limit=settings.processing_task_time_limit_seconds - 60,
    result_expires=60 * 60 * 24,
    broker_connection_retry_on_startup=True,
    # With acks_late, Redis re-delivers a task whose worker hasn't acknowledged it within the
    # visibility timeout (default 1 h) — even if that worker is still running it. Transcriptions
    # can run for hours, so the timeout must outlast the task time limit.
    broker_transport_options={"visibility_timeout": settings.processing_task_time_limit_seconds + 30 * 60},
    task_default_queue="default",
    task_routes={
        "transcription.*": {"queue": "transcription"},
    },
    # Periodic tasks. Requires exactly one `celery beat` process (see docker-compose.yml).
    beat_schedule={
        "purge-expired-refresh-tokens": {
            "task": "auth.purge_expired_refresh_tokens",
            "schedule": crontab(hour=3, minute=30),  # daily, UTC
        },
        "fail-stuck-processing-jobs": {
            "task": "processing.fail_stuck_jobs",
            "schedule": crontab(minute="*/15"),
        },
    },
)
