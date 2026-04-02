from __future__ import annotations

from celery import Celery

from app.config import settings


celery_app = Celery(
    "document_pipeline",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
)

celery_app.autodiscover_tasks(["app"])
