from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from uuid import UUID

from redis import Redis
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document, JobStatus, ProcessingJob

logger = logging.getLogger(__name__)

_redis_client: Redis | None = None


def _get_redis_client() -> Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


def publish_progress_event(payload: dict) -> None:
    try:
        redis_client = _get_redis_client()
        redis_client.publish(settings.redis_pubsub_channel, json.dumps(payload, default=str))
    except Exception:  # noqa: BLE001
        logger.exception("Failed to publish progress event")


def update_job_state_and_publish(
    db: Session,
    *,
    document: Document,
    job: ProcessingJob,
    status: JobStatus,
    stage: str,
    progress: int,
    event_type: str,
    error_message: str | None = None,
) -> dict:
    now = datetime.now(UTC)

    job.status = status
    job.stage = stage
    job.progress = progress
    job.error_message = error_message

    document.status = status
    document.error_message = error_message

    if status == JobStatus.processing and job.started_at is None:
        job.started_at = now
    if status in (JobStatus.completed, JobStatus.failed):
        job.completed_at = now

    db.add(job)
    db.add(document)
    db.commit()
    db.refresh(job)
    db.refresh(document)

    payload = {
        "event_type": event_type,
        "timestamp": now.isoformat(),
        "document_id": str(document.id),
        "job_id": str(job.id),
        "status": status.value,
        "stage": stage,
        "progress": progress,
        "attempt": job.attempt,
        "error_message": error_message,
    }
    publish_progress_event(payload)
    return payload


def is_latest_job(db: Session, document_id: UUID, job_id: UUID) -> bool:
    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.document_id == document_id)
        .order_by(ProcessingJob.attempt.desc(), ProcessingJob.created_at.desc())
        .first()
    )
    if latest_job is None:
        return False
    return latest_job.id == job_id
