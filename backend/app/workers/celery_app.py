"""Celery application factory.

The worker shares the backend package so tasks can reuse services and settings.
Document ingestion tasks are registered here from Phase 3 onwards.
"""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "docmind",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_default_queue="docmind",
    broker_connection_retry_on_startup=True,
    result_expires=3600,
)


@celery_app.task(name="app.ping")
def ping() -> str:
    """Trivial task used by container health checks to verify the worker."""
    return "pong"
