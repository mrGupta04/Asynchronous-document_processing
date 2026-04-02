from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any
from uuid import UUID

from celery import Task

from app.celery_app import celery_app
from app.database import SessionLocal
from app.models import Document, JobStatus, ProcessingJob
from app.services.document_service import extract_keywords, guess_category
from app.services.progress_service import is_latest_job, update_job_state_and_publish

logger = logging.getLogger(__name__)


def _read_document_content(path: Path) -> str:
    if not path.exists():
        return ""

    text_suffixes = {".txt", ".md", ".csv", ".json", ".log"}
    if path.suffix.lower() in text_suffixes:
        return path.read_text(encoding="utf-8", errors="ignore")

    return f"Binary document {path.name}. Text extraction mocked for this file type."


def _build_structured_output(document: Document, raw_text: str) -> dict[str, Any]:
    title = Path(document.filename).stem.replace("_", " ").strip().title()
    category = guess_category(document.filename)
    trimmed = " ".join(raw_text.strip().split())
    summary = trimmed[:280] if trimmed else f"No textual content detected in {document.filename}."
    keywords = extract_keywords(raw_text) if raw_text else []

    return {
        "title": title,
        "category": category,
        "summary": summary,
        "extracted_keywords": keywords,
        "status": "ready_for_review",
        "metadata": {
            "filename": document.filename,
            "file_type": document.content_type or "unknown",
            "size_bytes": document.file_size,
        },
        "parsed_text_preview": trimmed[:700],
    }


def _emit_stage(
    *,
    db,
    document: Document,
    job: ProcessingJob,
    status: JobStatus,
    stage: str,
    progress: int,
    event_type: str,
    error_message: str | None = None,
) -> None:
    update_job_state_and_publish(
        db,
        document=document,
        job=job,
        status=status,
        stage=stage,
        progress=progress,
        event_type=event_type,
        error_message=error_message,
    )


@celery_app.task(name="app.tasks.process_document_task", bind=True)
def process_document_task(self: Task, document_id: str, job_id: str) -> dict[str, Any]:
    db = SessionLocal()
    try:
        doc_uuid = UUID(document_id)
        job_uuid = UUID(job_id)
        document = db.get(Document, doc_uuid)
        job = db.get(ProcessingJob, job_uuid)

        if document is None or job is None:
            return {"ok": False, "message": "Document or job not found."}

        if not is_latest_job(db, document.id, job.id):
            return {"ok": True, "message": "Superseded job skipped."}

        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.processing,
            stage="job_started",
            progress=10,
            event_type="job_started",
        )
        time.sleep(0.8)

        if not is_latest_job(db, document.id, job.id):
            return {"ok": True, "message": "Superseded job skipped after start."}

        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.processing,
            stage="document_parsing_started",
            progress=22,
            event_type="document_parsing_started",
        )
        time.sleep(0.8)

        raw_text = _read_document_content(Path(document.storage_path))
        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.processing,
            stage="document_parsing_completed",
            progress=40,
            event_type="document_parsing_completed",
        )
        time.sleep(0.7)

        if not is_latest_job(db, document.id, job.id):
            return {"ok": True, "message": "Superseded job skipped before extraction."}

        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.processing,
            stage="field_extraction_started",
            progress=55,
            event_type="field_extraction_started",
        )
        time.sleep(0.8)

        structured = _build_structured_output(document, raw_text)
        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.processing,
            stage="field_extraction_completed",
            progress=78,
            event_type="field_extraction_completed",
        )
        time.sleep(0.6)

        document.extracted_output = structured
        document.reviewed_output = structured
        document.title = structured.get("title")
        document.category = structured.get("category")
        document.summary = structured.get("summary")
        db.add(document)
        db.commit()
        db.refresh(document)

        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.processing,
            stage="final_result_stored",
            progress=92,
            event_type="final_result_stored",
        )
        time.sleep(0.5)

        _emit_stage(
            db=db,
            document=document,
            job=job,
            status=JobStatus.completed,
            stage="job_completed",
            progress=100,
            event_type="job_completed",
        )

        return {"ok": True, "message": "Processing complete."}

    except Exception as exc:  # noqa: BLE001
        logger.exception("Job failed for document %s", document_id)
        try:
            document = db.get(Document, UUID(document_id))
            job = db.get(ProcessingJob, UUID(job_id))
            if document and job:
                _emit_stage(
                    db=db,
                    document=document,
                    job=job,
                    status=JobStatus.failed,
                    stage="job_failed",
                    progress=min(job.progress, 95),
                    event_type="job_failed",
                    error_message=str(exc),
                )
        finally:
            db.close()
        raise
    finally:
        if db.is_active:
            db.close()
